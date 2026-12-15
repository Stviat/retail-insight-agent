"""五店合成账本。期间左闭右开，金额全用分，不读取或修改个人账本。

原有三店最后八周直接使用原生成器。向前补足 18 周，再加两家门店。
根据每笔合成支付构造与其金额相等的购物篮。全额退货假定商品重新入库，
部分退款用于补差价，商品仍由顾客持有。两者都在实际退款日记录。
"""

from __future__ import annotations

import csv
import threading
from calendar import monthrange
from collections import Counter
from contextlib import closing
from datetime import date, timedelta
from functools import lru_cache
from itertools import combinations_with_replacement
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from app.ledger import KINDS, days

START = date(2026, 6, 8)
END = date(2026, 12, 7)
_LOCK = threading.Lock()

# 标价与单位进货成本均为分。门店使用同一套商品成本，差异来自选品、成交折扣和支出。
PRODUCTS = [
    ("T01", "茉莉冷泡茶", "茶饮", 1200, 480),
    ("T02", "桂花乌龙", "茶饮", 1800, 705),
    ("T03", "鲜果茶", "茶饮", 2300, 990),
    ("B01", "海盐可颂", "烘焙", 1500, 780),
    ("B02", "红豆吐司", "烘焙", 2600, 1450),
    ("B03", "核桃欧包", "烘焙", 3500, 1960),
    ("B04", "每日面包盒", "烘焙", 4800, 2840),
    ("C01", "手冲咖啡", "咖啡", 2800, 1060),
    ("C02", "挂耳咖啡包", "咖啡", 4200, 2040),
    ("C03", "深焙咖啡豆", "咖啡", 7800, 3710),
    ("C04", "产地精选豆", "咖啡", 11800, 6020),
    ("G01", "曲奇礼袋", "礼盒", 5500, 3600),
    ("G02", "午茶礼盒", "礼盒", 8800, 6040),
    ("G03", "臻选礼盒", "礼盒", 13800, 10380),
    ("G04", "节庆分享盒", "礼盒", 19800, 15400),
]
_CAT = {sku: (price, cost) for sku, _, _, price, cost in PRODUCTS}
# 周内基础单量、平均支付基准（元）、退款间隔、月租（分）、每日人工底薪、
# 每日水电基数、每笔包装配送、平台费率（万分比）、主售商品类别。
STORES = {
    "S01": (12, 94, 11, 300000, 16400, 1800, 168, 82, "BC"),
    "S02": (10, 120, 14, 520000, 20500, 2120, 195, 98, "TC"),
    "S03": (18, 68, 19, 410000, 19800, 2600, 136, 79, "TB"),
    "S04": (21, 158, 9, 1240000, 34300, 4150, 260, 164, "G"),
    "S05": (8, 85, 25, 150000, 11300, 1350, 95, 59, "TCB"),
}


def _bulk(db, folder, table, rows):
    """批量导入内部生成的 CSV，路径参数化。table 只取本模块固定表名。"""
    path = folder / (table + "-more.csv")
    with path.open("w", encoding="utf8", newline="") as stream:
        csv.writer(stream).writerows(rows)
    db.execute(
        f"INSERT INTO {table} SELECT * FROM read_csv("
        "?, header=false, delim=',', all_varchar=true, nullstr='__missing__')",
        [str(path)],
    )


def _add_events(db, folder, original_start):
    db.execute("INSERT INTO stores VALUES ('S04'), ('S05')")
    batches, events = [], []
    for sid, (base, ticket, freq, *_) in STORES.items():
        # 不向原始样本期追加支付或退款。此前 18 周的退款观察在衔接日之前结束。
        stop = original_start if sid in ("S01", "S02", "S03") else END
        serial = int(sid[1:])
        for i, day in enumerate(days(START, stop)):
            batches.extend((sid, day, kind, "") for kind in KINDS)
            week, weekday = divmod(i, 7)
            count = base + (0, -2, 1, -1, 2, 5, 3)[weekday] + ((week * 3 + serial) % 5 - 2)
            # 关店维护的完整空批次，仍然产生固定支出。
            if sid == "S05" and day == date(2026, 9, 8):
                count = 0
            for j in range(count):
                oid = f"{sid}-{day:%m%d}-{j + 1:02d}"
                cents = (ticket + (i * 7 + j * 11 + serial) % 35 - 17) * 100
                events.append((sid, day, "payments", oid, oid, cents))
                if (i * 3 + j + serial) % freq == 0:
                    refund_day = day + timedelta(days=(i + 3 * j + serial) % 9)
                    if refund_day < stop:
                        amount = cents if (week + j) % 3 == 0 else cents // 2
                        events.append((sid, refund_day, "refunds", "R-" + oid, oid, amount))
    _bulk(db, folder, "events", events)
    _bulk(db, folder, "batches", batches)


@lru_cache(maxsize=None)
def _baskets(sid, paid):
    # 优先使用门店主售类别。折扣上限约为标价的 10%，允许一单多个商品或多件同款。
    kinds = STORES[sid][-1]
    choices = []
    for n in range(1, 4):
        for items in combinations_with_replacement(_CAT, n):
            listed = sum(_CAT[sku][0] for sku in items)
            if paid <= listed <= paid * 11 // 10:
                priority = sum(sku[0] in kinds for sku in items) / n
                choices.append((-priority, listed, items))
    if not choices:
        raise ValueError("没有可复原付款金额的合成商品组合")
    return sorted(choices)[:5]


def _items(payments):
    for store, d, oid, cents in payments:
        options = _baskets(store, cents)
        idx = (d.toordinal() + int(oid.rsplit("-", 1)[-1]) * 7) % len(options)
        _, total, basket = options[idx]
        # 按标价比例累计取整，末行吸收分位尾差，确保合计等于支付流水。
        subtotal = allocated = 0
        for sku, qty in Counter(basket).items():
            price, cost = _CAT[sku]
            subtotal += price * qty
            cumulative = (subtotal * cents + total // 2) // total
            actual = cumulative - allocated
            yield store, oid, sku, qty, price * qty - actual, actual, cost * qty
            allocated = cumulative


def _daily_rent(monthly, d):
    n = monthrange(d.year, d.month)[1]
    return (monthly * d.day + n // 2) // n - (monthly * (d.day - 1) + n // 2) // n


def _expenses(payments):
    counts, amounts = Counter(), Counter()
    for sid, d, _, cents in payments:
        counts[sid, d] += 1
        amounts[sid, d] += cents
    for sid, (base, _, _, monthly, basic, utility, delivery, rate, _) in STORES.items():
        for d in days(START, END):
            n = counts[sid, d]
            overtime = max(0, n - base) * 690
            weekend = 2400 if d.weekday() >= 5 and n else 0
            labor = basic + weekend + overtime
            power = utility + 21 * n + (480 if 6 <= d.month <= 8 else 0)
            # 周五与周六固定推广投放，不重复列入已在实付中扣除的商品优惠。
            marketing = (1200 + base * 135) if n and d.weekday() in (4, 5) else 0
            # 支付日计费，不随退货回退，配送和包装按支付订单数计入。
            fees = (amounts[sid, d] * rate + 5000) // 10000
            yield (
                sid,
                d,
                monthly,
                _daily_rent(monthly, d),
                labor,
                power,
                marketing,
                fees,
                delivery * n,
            )


def _add_costs(db, folder):
    db.execute("""CREATE TABLE products(
       sku VARCHAR PRIMARY KEY, name VARCHAR, category VARCHAR,
       list_cents BIGINT, unit_cost_cents BIGINT)""")
    db.execute("""CREATE TABLE items(
       store VARCHAR, order_id VARCHAR, sku VARCHAR, qty INTEGER,
       discount_cents BIGINT, paid_cents BIGINT, cost_cents BIGINT,
       PRIMARY KEY(store,order_id,sku))""")
    db.execute("""CREATE TABLE expenses(
       store VARCHAR, day DATE, monthly_rent_cents BIGINT, rent_cents BIGINT, labor_cents BIGINT,
       utilities_cents BIGINT, marketing_cents BIGINT, platform_cents BIGINT, delivery_cents BIGINT,
       PRIMARY KEY(store,day))""")
    db.execute("""CREATE TABLE refund_costs(
       store VARCHAR, event_id VARCHAR, restocked BOOLEAN, reversal_cents BIGINT,
       PRIMARY KEY(store,event_id))""")
    payments = db.execute("""SELECT store,day,order_id,cents FROM events
        WHERE kind='payments' ORDER BY store,day,order_id""").fetchall()
    _bulk(db, folder, "products", PRODUCTS)
    _bulk(db, folder, "items", _items(payments))
    _bulk(db, folder, "expenses", _expenses(payments))
    db.execute("""INSERT INTO refund_costs
        WITH totals AS (SELECT store,order_id,sum(paid_cents) paid,sum(cost_cents) AS item_cost
                        FROM items GROUP BY store,order_id)
        SELECT r.store,r.id,r.cents=t.paid,
               CASE WHEN r.cents=t.paid THEN t.item_cost ELSE 0 END
        FROM events r JOIN totals t USING(store,order_id) WHERE r.kind='refunds'""")
    wrong = db.execute("""SELECT count(*) FROM events e LEFT JOIN
        (SELECT store,order_id,sum(paid_cents) paid FROM items GROUP BY store,order_id) i
        USING(store,order_id) WHERE e.kind='payments' AND i.paid IS DISTINCT FROM e.cents""").fetchone()[
        0
    ]
    days_count = len(STORES) * (END - START).days
    if wrong or db.execute("SELECT count(*) FROM expenses").fetchone()[0] != days_count:
        raise ValueError("逐单实付或费用覆盖异常")
    if db.execute("SELECT count(*) FROM batches").fetchone()[0] != days_count * len(KINDS):
        raise ValueError("批次覆盖异常")
    if (
        db.execute("SELECT count(*) FROM refund_costs").fetchone()[0]
        != db.execute("SELECT count(*) FROM events WHERE kind='refunds'").fetchone()[0]
    ):
        raise ValueError("退款成本缺失")


def ensure_business(folder: Path) -> Path:
    """生成独立只读快照。新库验证完整并关闭后再发布，保留所有既有账本。"""
    from app.insights import DEMO_START, _series

    root = Path(folder)
    target = root / "sample-business-v1.duckdb"
    with _LOCK:
        if target.is_file():
            return target
        root.mkdir(exist_ok=True, parents=True)
        with TemporaryDirectory(dir=root) as tmp:
            stage = Path(tmp) / "business.duckdb"
            with closing(duckdb.connect(str(stage))) as db:
                _series(db, Path(tmp))
                _add_events(db, Path(tmp), DEMO_START)
                _add_costs(db, Path(tmp))
            stage.replace(target)
    return target
