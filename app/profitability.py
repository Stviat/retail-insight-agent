"""只读门店经营测算。以支付订单归属收退和商品成本，所有金额均为整数分。"""

from calendar import monthrange
from collections import defaultdict
from contextlib import closing
from datetime import date
from decimal import Decimal, InvalidOperation

import duckdb

from app.ledger import days
from app.metric_query import period

EXPENSES = (
    "rent_cents",
    "labor_cents",
    "utilities_cents",
    "marketing_cents",
    "platform_cents",
    "delivery_cents",
)
COST_TABLES = {"items", "products", "refund_costs", "expenses"}
ASSUMPTIONS = (
    "实付按客单价和订单量的变化倍数相乘。假设退款、商品净成本和平台费随实付同比例变化，包装配送费随订单量变化，"
    "其余费用固定，月租和新增人工按自然日分摊。保本额仅覆盖新增人工，按原贡献率向上取整到分。"
    "未计税费、折旧等，不代表实际净利润或预测。"
)


def _prorate(monthly, d):
    # 相邻累计值相减，让每天的份额在整月合计时精确回到原月额。
    n = monthrange(d.year, d.month)[1]

    def cumulative(k):
        return (monthly * k + n // 2) // n

    return cumulative(d.day) - cumulative(d.day - 1)


def _amounts(*values):
    return all(type(x) is int and x >= 0 for x in values)


def _window(start, end, cutoff):
    first, last, until = map(date.fromisoformat, (start, end, cutoff))
    if not first < last <= until or (until - first).days > 366:
        raise ValueError("需满足起始日早于结束日，观察范围最长 366 天且覆盖整个统计期间。")
    return first, last, until


def _expense_rows(db, s, store, first, last):
    rows = db.execute(
        """SELECT day, monthly_rent_cents, rent_cents, labor_cents, utilities_cents,
                  marketing_cents, platform_cents, delivery_cents
           FROM expenses WHERE store = ? AND day >= ? AND day < ? ORDER BY day""",
        [store, first, last],
    ).fetchall()
    if [r[0] for r in rows] != list(days(first, last)):
        s["gaps"].append("费用日账缺失或重复，不能按零支出处理。")
        return
    for d, monthly, *amounts in rows:
        if not _amounts(monthly, *amounts) or _prorate(monthly, d) != amounts[0]:
            s["gaps"].append(f"{d} 费用字段或租金分摊不完整，请核对日账。")
            return
    for d, monthly, *amounts in rows:
        s["daily"].append(
            dict(day=str(d), monthly_rent_cents=monthly, **dict(zip(EXPENSES, amounts)))
        )
    for name in EXPENSES:
        s[name] = sum(r[name] for r in s["daily"])
    s["expenses_cents"] = sum(s[name] for name in EXPENSES)
    rates = {r["monthly_rent_cents"] for r in s["daily"]}
    if len(rates) == 1:
        s["monthly_rent_cents"] = rates.pop()


def _sold(db, s, store, first, last, payments):
    """先按订单校验，再按商品展示。避免将多行商品和多笔退款直接相连产生重复。"""
    rows = db.execute(
        """SELECT i.order_id, i.sku, p.name, p.category, i.qty, i.discount_cents,
                  i.paid_cents, i.cost_cents, p.list_cents, p.unit_cost_cents
           FROM items i
           JOIN events e ON e.store=i.store AND e.order_id=i.order_id AND e.kind='payments'
           LEFT JOIN products p ON p.sku=i.sku
           WHERE i.store=? AND e.day >= ? AND e.day < ?
           ORDER BY i.order_id, i.sku""",
        [store, first, last],
    ).fetchall()
    by_order = defaultdict(int)
    cost = defaultdict(int)
    seen = set()
    products = {}
    for oid, sku, name, category, qty, discount, paid, amount, price, unit in rows:
        if (
            not (sku and name and category)
            or not _amounts(qty, discount, paid, amount, price, unit)
            or qty == 0
            or price * qty - discount != paid
            or unit * qty != amount
            or (oid, sku) in seen
        ):
            s["gaps"].append(f"订单 {oid} 商品、折扣或成本无法核对。")
            return None
        seen.add((oid, sku))
        by_order[oid] += paid
        cost[oid] += amount
        # Retain itemised proof only for short windows to bound the UI payload.
        if (last - first).days <= 31:
            s["lines"].append(
                dict(
                    order_id=oid,
                    sku=sku,
                    name=name,
                    qty=qty,
                    discount_cents=discount,
                    paid_cents=paid,
                    cost_cents=amount,
                    unit_cost_cents=unit,
                    list_cents=price,
                )
            )
        r = products.setdefault(
            sku,
            dict(
                sku=sku,
                name=name,
                category=category,
                list_cents=price,
                unit_cost_cents=unit,
                qty=0,
                discount_cents=0,
                paid_cents=0,
                cost_cents=0,
            ),
        )
        r["qty"] += qty
        r["discount_cents"] += discount
        r["paid_cents"] += paid
        r["cost_cents"] += amount
    if by_order != payments:
        s["gaps"].append("订单商品明细缺失或与支付流水金额不一致。")
        return None
    s["products"] = sorted(products.values(), key=lambda r: (-r["paid_cents"], r["sku"]))
    s["cost_before_cents"] = sum(cost.values())
    return cost


def _reversals(db, s, store, first, last, until, payments, cost, refunds):
    rows = db.execute(
        """SELECT r.id, c.restocked, c.reversal_cents
           FROM events r
           JOIN events p ON p.store=r.store AND p.order_id=r.order_id AND p.kind='payments'
           LEFT JOIN refund_costs c ON c.store=r.store AND c.event_id=r.id
           WHERE r.store=? AND r.kind='refunds'
             AND p.day>=? AND p.day<? AND r.day>=p.day AND r.day<?
           ORDER BY r.day, r.id""",
        [store, first, last, until],
    ).fetchall()
    returned = defaultdict(int)
    events = []
    if len(rows) != len(refunds) or {r[0] for r in rows} != set(refunds):
        s["gaps"].append("退款记录或对应成本记录重复、缺失。")
        return
    for eid, restocked, reversal in rows:
        r = refunds[eid]
        oid = r["order_id"]
        amount = -r["signed_cents"]
        returned[oid] += amount
        # 合成账本约定，只有整单退回并重新入库才能冲回整单成本。
        if (
            type(restocked) is not bool
            or not _amounts(amount, reversal)
            or returned[oid] > payments[oid]
            or (restocked and amount != payments[oid])
            or reversal != (cost[oid] if restocked else 0)
        ):
            s["gaps"].append(f"退款 {eid} 金额或退货入库成本无法核对。")
            return
        events.append(
            dict(
                order_id=oid,
                event_id=eid,
                day=r["event_day"],
                cents=amount,
                restocked=restocked,
                reversal_cents=reversal,
            )
        )
    s["returns"] = events
    s["reversal_cents"] = sum(r["reversal_cents"] for r in events)
    s["cogs_cents"] = s["cost_before_cents"] - s["reversal_cents"]
    s["gross_cents"] = s["net_cents"] - s["cogs_cents"]


def _sheet(db, store, first, last, until, tables):
    s = dict(
        store=store,
        start=str(first),
        end=str(last),
        cutoff=str(until),
        days=(last - first).days,
        complete=False,
        gaps=[],
        orders=None,
        products=[],
        lines=[],
        daily=[],
        returns=[],
        paid_cents=None,
        refund_cents=None,
        net_cents=None,
        cost_before_cents=None,
        reversal_cents=None,
        cogs_cents=None,
        gross_cents=None,
        expenses_cents=None,
        monthly_rent_cents=None,
        balance_cents=None,
        **dict.fromkeys(EXPENSES),
    )
    if not COST_TABLES.issubset(tables):
        s["gaps"].append("当前账本缺少商品成本或费用表，暂不能核算经营结余。")
        return s
    result = period(db, store, first, last, until, "order_net", "period", True)
    if not result["complete"]:
        for gap in result["gaps"]:
            kind = "支付" if gap["kind"] == "payments" else "退款"
            s["gaps"].append(f"{gap['day']} {kind}批次异常，{gap['reason']}。")
        return s
    _expense_rows(db, s, store, first, last)
    entries = result["entries"]
    payments = {r["order_id"]: r["signed_cents"] for r in entries if r["kind"] == "payments"}
    refunds = {r["event_id"]: r for r in entries if r["kind"] == "refunds"}
    if len(payments) + len(refunds) != len(entries) or not _amounts(*payments.values()):
        s["gaps"].append("支付或退款流水重复、金额无效。")
        return s
    s["orders"] = len(payments)
    s["paid_cents"] = sum(payments.values())
    s["net_cents"] = result["cents"]
    s["refund_cents"] = s["paid_cents"] - s["net_cents"]
    cost = _sold(db, s, store, first, last, payments)
    if cost is not None:
        _reversals(db, s, store, first, last, until, payments, cost, refunds)
    if not s["gaps"]:
        s["balance_cents"] = s["gross_cents"] - s["expenses_cents"]
        s["complete"] = True
    return s


def profit(dbpath, store, start, end, cutoff):
    """单店只读查询。上期与本期等长，观察截止日同步前移。"""
    first, last, until = _window(start, end, cutoff)
    span = last - first
    if first.toordinal() <= span.days:
        raise ValueError("无法回溯到对照期。")
    with closing(duckdb.connect(str(dbpath), read_only=True)) as db:
        db.execute("BEGIN")
        if not db.execute("SELECT 1 FROM stores WHERE store=?", [store]).fetchone():
            raise ValueError("未知门店。")
        tables = {row[0] for row in db.execute("SHOW TABLES").fetchall()}
        current = _sheet(db, store, first, last, until, tables)
        earliest = db.execute("SELECT min(day) FROM batches WHERE store=?", [store]).fetchone()[0]
        previous = None
        if earliest and first - span >= earliest:
            previous = _sheet(db, store, first - span, first, until - span, tables)
        db.execute("COMMIT")
    delta = None
    if current["complete"] and previous and previous["complete"]:
        delta = current["balance_cents"] - previous["balance_cents"]
    return dict(current=current, previous=previous, delta_cents=delta)


def _hundredths(value, label, low=0, high=1000000):
    if type(value) not in (int, float, Decimal, str):
        raise ValueError(f"{label}需为数值。")
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        raise ValueError(f"{label}需为数值。") from None
    if not amount.is_finite() or not low <= amount <= high:
        raise ValueError(f"{label}应在 {low} 到 {high} 之间。")
    if amount != amount.quantize(Decimal("0.01")):
        raise ValueError(f"{label}最多两位小数。")
    return int(amount * 100)


def simulate(sheet, rent_yuan=None, ticket_pct=0, orders_pct=0, staff_yuan=0):
    """在单店快照上做静态敏感性分析。无写入，所有模拟均从原账本重算。"""
    if not sheet.get("complete") or sheet.get("balance_cents") is None:
        raise ValueError("当前成本或交易数据不完整，暂不能试算。")
    first, last, _ = _window(sheet["start"], sheet["end"], sheet["cutoff"])
    span = (last - first).days
    rent = sheet["monthly_rent_cents"] if rent_yuan is None else _hundredths(rent_yuan, "月租")
    extra = _hundredths(staff_yuan, "新增月人工")
    ticket = _hundredths(ticket_pct, "客单价变化", -100, 500)
    orders = _hundredths(orders_pct, "订单数变化", -100, 500)
    factor = (10000 + ticket) * (10000 + orders)

    def scaled(name):
        return (sheet[name] * factor + 50000000) // 100000000

    rent_due = (
        sheet["rent_cents"]
        if rent_yuan is None
        else sum(_prorate(rent, d) for d in days(first, last))
    )
    savings = None
    if sheet["monthly_rent_cents"] is not None:
        savings = sheet["monthly_rent_cents"] - rent
    staff = sum(_prorate(extra, d) for d in days(first, last))
    paid = scaled("paid_cents")
    refund = scaled("refund_cents")
    net = paid - refund
    items = scaled("cogs_cents")
    gross = net - items
    costs = dict(
        rent_cents=rent_due,
        labor_cents=sheet["labor_cents"] + staff,
        utilities_cents=sheet["utilities_cents"],
        marketing_cents=sheet["marketing_cents"],
        platform_cents=scaled("platform_cents"),
        delivery_cents=(sheet["delivery_cents"] * (10000 + orders) + 5000) // 10000,
    )
    expenses = sum(costs.values())
    balance = gross - expenses
    # 为新增排班保本而需要的额外日均实付，按原实付中扣除退款、商品净成本、平台和配送费用后的贡献率折算。
    contribution = sheet["gross_cents"] - sheet["platform_cents"] - sheet["delivery_cents"]
    daily = None
    if staff == 0:
        daily = 0
    elif contribution > 0 and sheet["paid_cents"] > 0:
        denominator = contribution * span
        daily = (staff * sheet["paid_cents"] + denominator - 1) // denominator
    return dict(
        paid_cents=paid,
        refund_cents=refund,
        net_cents=net,
        cogs_cents=items,
        gross_cents=gross,
        expenses_cents=expenses,
        balance_cents=balance,
        delta_cents=balance - sheet["balance_cents"],
        monthly_rent_cents=rent,
        monthly_saving_cents=savings,
        staff_cents=staff,
        break_even_daily_cents=daily,
        assumptions=ASSUMPTIONS,
        **costs,
    )
