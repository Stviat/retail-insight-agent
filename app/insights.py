"""合成门店快照和只读经营分解。金额均为分，end 和 cutoff 不含当天。"""

import csv
import threading
from collections import defaultdict
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from app.ledger import KINDS, days, ingest, partition_path
from app.metric_query import query
from app.sample_data import make_export

_BUILD = threading.Lock()
DEMO_START, DEMO_END = date(2026, 10, 12), date(2026, 12, 7)
# 门店按周的基础订单量、客单价（元）、退款频率。最后两周特意保留相反的变化方向。
_PROFILES = {
    "S01": ((11, 12, 13, 12, 14, 15, 10, 12), (94, 95, 96, 95, 94, 99, 91, 95), 11),
    "S02": ((9, 10, 9, 10, 11, 11, 13, 12), (115, 117, 122, 119, 118, 118, 123, 121), 14),
    "S03": ((17, 18, 17, 18, 19, 19, 19, 20), (64, 66, 65, 68, 67, 71, 66, 69), 19),
}


def _series(db, folder):
    """直接批量写入受控的合成快照。真实文件及缺失演示仍由 ledger.ingest 校验导入。"""
    batches = []
    events = []
    for store, (counts, prices, frequency) in _PROFILES.items():
        rows = defaultdict(list)
        for i, day in enumerate(days(DEMO_START, DEMO_END)):
            week, weekday = divmod(i, 7)
            count = counts[week] + (0, -2, 1, -1, 2, 5, 3)[weekday]
            # 保留日内价格变化，门店间的走势不同。
            for j in range(count):
                order = f"{store}-{day:%m%d}-{j + 1:02d}"
                cents = prices[week] * 100 + ((j * 13 + i * 7) % 39 - 19) * 100
                rows[day, "payments"].append((order, order, cents))
                step = 6 if store == "S01" and week == 6 else frequency
                if (j + i * 3) % step == 0:
                    lag = (0, 1, 2, 5, 8)[(j + i) % 5]
                    when = day + timedelta(days=lag)
                    if when < DEMO_END:
                        amount = cents if (j + i) % 3 == 0 else cents // 2
                        rows[when, "refunds"].append((f"R-{order}", order, amount))
        for day in days(DEMO_START, DEMO_END):
            for kind in KINDS:
                part = rows[day, kind]
                batches.append((store, day, kind, ""))
                events.extend((store, day, kind, *row) for row in part)
    # 仅用于程序自身生成的完整样本。保留空日批次，避免零笔退款被当成漏传。
    db.execute("CREATE TABLE stores (store VARCHAR PRIMARY KEY)")
    db.executemany("INSERT INTO stores VALUES (?)", [(store,) for store in _PROFILES])
    db.execute("""CREATE TABLE batches (
        store VARCHAR, day DATE, kind VARCHAR, issue VARCHAR,
        PRIMARY KEY(store, day, kind))""")
    db.execute("""CREATE TABLE events (
        store VARCHAR, day DATE, kind VARCHAR, id VARCHAR, order_id VARCHAR, cents BIGINT,
        PRIMARY KEY(store, kind, id))""")
    # 使用两份受控的本地批量文件，避免逐单跨 Python/DuckDB 绑定数万个参数。
    for table, rows in (("batches", batches), ("events", events)):
        path = folder / (table + ".csv")
        with path.open("w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows(rows)
        db.execute(
            f"""INSERT INTO {table} SELECT * FROM read_csv(
            ?, header=false, delim=',', all_varchar=true, nullstr='__missing__'
        )""",
            [str(path)],
        )
    if db.execute("SELECT count(*), sum(cents) FROM events").fetchone() != (
        len(events),
        sum(row[-1] for row in events),
    ):
        raise ValueError("合成流水校验失败")


def ensure_demo(folder: Path, dataset: str) -> Path:
    """创建独立版本化快照。先在临时目录验证再发布，避免读到未写完的文件。"""
    if dataset=="business":
        from app.business_data import ensure_business
        return ensure_business(Path(folder))
    if dataset not in ("demo", "classic", "gap"):
        raise ValueError("未知演示账本")
    folder = Path(folder)
    target = folder / f"sample-{dataset}-v1.duckdb"
    with _BUILD:
        if target.is_file():
            return target
        folder.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=folder) as tmp:
            root = Path(tmp) / "batches"
            if dataset != "demo":
                make_export(root)
                if dataset == "gap":
                    missing = partition_path(root, "S01", "2026-11-04", "refunds")
                    missing.rename(missing.with_suffix(".absent"))
            stage = Path(tmp) / "snapshot.duckdb"
            with closing(duckdb.connect(str(stage))) as db:
                if dataset == "demo":
                    _series(db, Path(tmp))
                else:
                    ingest(db, root)
                count, invalid = db.execute(
                    "SELECT count(*), count(*) FILTER (WHERE issue <> '') FROM batches"
                ).fetchone()
                if count != (336 if dataset == "demo" else 64) or invalid != int(dataset == "gap"):
                    raise ValueError("合成批次校验失败")
            stage.replace(target)
    return target


def _round_ratio(amount, divisor):
    """按整数分四舍五入，负数在正好半分时远离零。"""
    rounded = (2 * abs(amount) + divisor) // (2 * divisor)
    return rounded if amount >= 0 else -rounded


def _figures(paid, selected, metric):
    if not paid["complete"]:
        return dict(orders=None, avg_cents=None, paid_cents=None, refund_cents=None)
    count = len({r["order_id"] for r in paid["entries"]})
    gross = paid["cents"]
    return dict(
        paid_cents=gross,
        refund_cents=gross - selected["cents"]
        if metric != "paid" and selected["complete"]
        else None,
        orders=count,
        avg_cents=_round_ratio(gross, count) if count else None,
    )


def _effects(now, prior, delta, metric):
    """先变订单数，再变客单价。使用未舍入的均值；价差吸收分位尾差。"""
    if delta is None:
        return []
    gross_delta = now["paid_cents"] - prior["paid_cents"]
    if prior["orders"] and now["orders"]:
        volume = _round_ratio(
            (now["orders"] - prior["orders"]) * prior["paid_cents"], prior["orders"]
        )
    else:
        # 无法比较客单价时不虚构价格变化，全部实付变动归到订单增减。
        volume = gross_delta
    result = [
        dict(label="订单数变化", cents=volume),
        dict(label="客单价变化", cents=gross_delta - volume),
    ]
    if metric != "paid":
        result.append(dict(label="退款变化", cents=prior["refund_cents"] - now["refund_cents"]))
    if sum(row["cents"] for row in result) != delta:
        raise ValueError("分解与指标差额不一致")
    return result


def _basis(cash, order):
    """逐笔核对当期净收款减订单净额。两边都计入的退款相抵。"""
    gaps = {(g["day"], g["kind"]): g for g in cash["gaps"] + order["gaps"]}
    output = dict(
        cash_cents=cash["cents"],
        order_cents=order["cents"],
        difference_cents=None,
        lines=[],
        gaps=list(gaps.values()),
    )
    if gaps:
        return output
    left, right = [
        {r["event_id"]: r for r in data["entries"] if r["kind"] == "refunds"}
        for data in (cash, order)
    ]
    for event in left.keys() ^ right.keys():
        row = left.get(event) or right[event]
        output["lines"].append(
            {
                **{key: row[key] for key in ("event_id", "order_id", "event_day", "bucket")},
                "cents": row["signed_cents"] * (1 if event in left else -1),
                "label": "仅计入当期净收款" if event in left else "仅计入订单净额",
            }
        )
    output["lines"].sort(key=lambda row: (row["event_day"], row["event_id"]))
    output["difference_cents"] = cash["cents"] - order["cents"]
    if sum(row["cents"] for row in output["lines"]) != output["difference_cents"]:
        raise ValueError("退款明细与口径差额不一致")
    return output


def analyze(dbpath, store: str, start: str, end: str, cutoff: str, metric: str) -> dict:
    """单店分析。上期与本期等长，退款观察截止日同步向前移动相同天数。"""
    if metric not in ("paid", "cash_net", "order_net"):
        raise ValueError("未知指标")
    first, last, until = map(date.fromisoformat, (start, end, cutoff))
    if not first < last <= until or (until - first).days > 366:
        raise ValueError("要求 start < end ≤ cutoff，最远观察 366 天")
    with closing(duckdb.connect(str(dbpath), read_only=True)) as db:
        reports = {
            code: query(
                db,
                store,
                first,
                last,
                until,
                code,
                grain="day",
                compare=code in ("paid", metric),
                details=True,
            )
            for code in ("paid", "cash_net", "order_net")
        }
        reconciliation = _basis(reports["cash_net"]["current"], reports["order_net"]["current"])
        if reconciliation["lines"]:
            # Scope the lookup by both store and transaction. This also finds
            # orders paid before the start of a cash-flow reporting period.
            rows = db.execute(
                """
                SELECT r.id, p.day, p.cents, r.cents
                  FROM events r JOIN events p ON p.store=r.store AND p.order_id=r.order_id
                  JOIN batches b ON p.store=b.store AND p.day=b.day AND b.kind=p.kind
                 WHERE r.store=? AND r.kind='refunds' AND p.kind='payments'
                   AND r.day >= ? AND r.day < ? AND b.issue=''
            """,
                [store, first, until],
            ).fetchall()
            by_event = {eid: (when.isoformat(), gross, refund) for eid, when, gross, refund in rows}
            for line in reconciliation["lines"]:
                origin = by_event.get(line["event_id"])
                if origin:
                    line.update(
                        payment_day=origin[0], payment_cents=origin[1], refund_cents=origin[2]
                    )
    selected = reports[metric]
    current = selected["current"]
    comparison = selected["comparison"]
    previous = comparison["previous"]
    now = _figures(reports["paid"]["current"], current, metric)
    prior = _figures(reports["paid"]["comparison"]["previous"], previous, metric)
    delta = comparison["delta_cents"]
    return dict(
        store=store,
        metric=metric,
        name=selected["name"],
        formula=selected["formula"],
        unit=selected["unit"],
        current=current,
        previous=previous,
        delta_cents=delta,
        change_percent=comparison["change_percent"],
        rate_unavailable_reason=comparison["rate_unavailable_reason"],
        **now,
        previous_figures=prior,
        effects=_effects(now, prior, delta, metric),
        effect_method="按上期实付客单价先算订单数影响，实付差额余项为客单价影响。任一期零单时，实付变化全部计入订单数。"
        + ("退款影响为上期退款减本期退款。" if metric != "paid" else ""),
        basis=reconciliation,
    )
