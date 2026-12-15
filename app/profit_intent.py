"""Local language for the synthetic operating statement. No access to stores or dates.

The planner supplies the scope. Simulation inputs are changes in percent, monthly
rent in yuan, and additional monthly payroll in yuan, never entries to be saved.
"""

import re
import unicodedata
from decimal import Decimal, InvalidOperation

_RENT = r"月租(?:金)?|房租|租金|店租|租赁费"
_STAFF = r"(?:月人工|人工(?:成本|费用|费)?|月薪|月工资|工资|薪资|薪水|人力成本)"
_TICKET = r"客单价|每单实付|单均实付|平均订单金额"
_ORDERS = r"订单数量|订单数|订单量|支付单量|单量|订单笔数|支付笔数"
_FIELD = re.compile(
    rf"(?P<ticket_pct>{_TICKET})|(?P<orders_pct>{_ORDERS})|"
    rf"(?P<rent_yuan>{_RENT})|(?P<staff_yuan>{_STAFF})"
)
_HIRE = re.compile(
    r"(?:招聘|再招|新招|多招|多请|增聘|雇|请一|聘请|增加|加一|新增|多一|招一|招个|增员).{0,9}?"
    r"(?:员工|人手|店员|店长|人|兼职|收银员|服务员)"
)
_PROFIT = re.compile(
    r"利润|毛利|净利|挣|赚|盈利|赢利|亏|结余|收益|损益|经营盈余|盈余|扣完(?:了)?(?:成本|租金|工资|各项花费).{0,8}剩"
)
_CHANGE = r"提高|提升|增长|增加|上升|上涨|涨|多|减少|降低|下降|下滑|下跌|下调|调低|缩减|降|跌|减|少|加|上调"
_SET = r"改成|调为|改为|降为|降成|涨为|换成|谈成|变成|变为|设为|设置为|设置成|设成|(?:调整|调|改|降|降低|跌|涨|提高|提|谈|设|降价|减|减少|增加|加|下调|上调)(?:到|至)|->|→"
_HYPOTHESIS = re.compile(
    r"如果|要是|假如|假设|假定|试算|模拟|调成|推演|改为|调至|变为|改成|变成|降到|降至|涨到|涨至|提高到|谈到|设为|会怎样|会怎么|会有什么|是否划算|值得吗|还能赚|能省多少|保本|回本|覆盖工资"
)
_MONEY = r"[+−\-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_AMOUNT = re.compile(rf"(?P<amount>{_MONEY})(?P<scale>万|千|[kw])?(?:块钱|元|块)?", re.I)
_PCT = re.compile(rf"(?P<change>{_CHANGE})?(?:了|约|大约)?(?P<pct>{_MONEY})(?:%|个点)")
_OPEN_SHOP = re.compile(r"(?:开|开设|开张|筹备|开一家|拓|开个).{0,7}(?:店|分店)|选址")
_OTHER = r"水电|营销|平台费|配送费|运费|广告|人工单价|成本率|进价|客流|客单量|商品成本|进货成本|退款率|退货率|折扣|毛利率|销量|价格|售价"
_LIMITS = "金额须为 0 到 1,000,000 元，变化率须为 −100% 到 500%，最多两位小数。"


def _clarify(msg):
    return {"reply": "clarify", "message": msg}


def _value(raw, pct=False):
    x = Decimal(raw.replace(",", "").replace("−", "-"))
    if (
        not x.is_finite()
        or x < (-100 if pct else 0)
        or x > (500 if pct else 1_000_000)
        or x.as_tuple().exponent < -2
    ):
        raise ValueError
    return int(x) if x == int(x) else float(x)


def _money(m):
    raw = m["amount"]
    x = _value(raw)
    scale = (m["scale"] or "").lower()
    if scale:
        return _value(str(Decimal(str(x)) * (10000 if scale in ("万", "w") else 1000)))
    return x


def _normalize(q):
    q = re.sub(r"\s+", "", unicodedata.normalize("NFKC", q))
    q = q.replace("¥", "").replace("￥", "").replace("−", "-")
    q = re.sub(r"([0-9]+(?:\.[0-9]+)?)个百分点", r"\1个点", q)
    q = re.sub(r"百分之([+\-]?\d+(?:\.\d+)?)", r"\1%", q)
    return q


def _trial(q, fields, hire):
    """An unsupported change never silently disappears from a mixed scenario."""
    out = {"reply": "scenario", "scenario": {}}
    changes = out["scenario"]
    if (
        hire
        and re.search(
            r"(?:[二两三四五六七八九十]|[2-9]|[1-9]\d+)(?:名|个|位)?(?:员工|人手|店员|人|兼职|收银员|服务员)",
            q,
        )
        and not re.search("合计|总共|一共|总计", q)
    ):
        return _clarify("涉及多人，请直接填写每月新增人工支出的合计金额。")
    if re.search(rf"(?:{_OTHER})(?:[也再都的要]?)(?:{_CHANGE}|{_SET}|[-+0-9])", q):
        return _clarify("试算支持客单价、订单量、目标月租和新增月人工。请只调整这些条件。")
    if re.search(
        r"按年|年租|日租|周租|时薪|日薪|年薪|周薪|/(?:日|天|年|周)|每(?:天|周)(?:的)?(?:工资|人工)|(?:工资|人工)(?:每周|每天)",
        q,
    ):
        return _clarify("请换算成每月金额，分别给出目标月租或新增月人工。")

    for i, f in enumerate(fields):
        key = f.lastgroup
        part = q[f.end() : fields[i + 1].start() if i + 1 < len(fields) else None]
        part = re.sub(
            r"^(?:如果|假设|从每月|每月|为每月|每个月|一个月|每月为|按月|:|的|是|为|=|水平|金额|费用|变化|调整幅度|约|原来|原本)+",
            "",
            part,
        )
        # Never infer one field from the number following a different field.
        if key.endswith("_pct"):
            if re.match(rf"(?:{_SET})", part):
                return _clarify("请给出相对当前值的变化百分比，例如客单价提高 10%，订单量下降 5%。")
            m = _PCT.match(part)
            if not m:
                # A preceding verb is also natural, e.g. 降低订单量5%。
                if re.match(rf"(?:{_CHANGE}|[+\-\d.])", part):
                    return _clarify("客单价和订单量请写变化百分比，例如客单价 +10%，订单量 -5%。")
                continue
            sign = m["change"] or ""
            before = q[: f.start()]
            prefix = re.search(rf"({_CHANGE})(?:了|一下)?$", before)
            if not sign and prefix:
                sign = prefix[1]
            value = m["pct"]
            if sign and re.search(r"减|降|少|跌|下|低|缩", sign):
                if value.startswith("+"):
                    return _clarify("方向与符号冲突，请确认变化是增加还是减少。")
                value = "-" + value.lstrip("-")
            elif sign and value.startswith("-"):
                return _clarify("方向与符号冲突，请确认变化是增加还是减少。")
            if re.match(
                r"(?:或|和|再|到|~|至|[-+])(?:提高|降低|下调|上调)?[+-]?\d", part[m.end() :]
            ):
                return _clarify("同一指标请只给一个变化率，可以分两次试算。")
            x = _value(value, True)
        else:
            if re.match(rf"(?:{_CHANGE}|{_SET}|从|由)?{_MONEY}%", part):
                return _clarify("房租请输入调整后的月租金额，人工请输入每月新增金额。")
            if key == "rent_yuan":
                initial = re.match(r"(?:从|由)?(?:每个月|每月)?", part)
                a = _AMOUNT.match(part, initial.end())
                to = None
                if a:
                    to = re.match(
                        rf"[,，]?(?:每月|一个月|/月)?(?:{_SET}|到|至|变|改)(?:每月)?",
                        part[a.end() :],
                    )
                if to:
                    b = _AMOUNT.match(part, a.end() + to.end())
                    if not b:
                        return _clarify("请写明调整后的月租金额。")
                    out["from_rent_yuan"] = _money(a)
                    x = _money(b)
                    end = b.end()
                else:
                    if re.match("从|由", part):
                        return _clarify("请同时写清原月租和目标月租，或只给目标月租。")
                    goal = re.match(rf"(?:{_SET})(?:每月)?", part)
                    if not goal and re.match(rf"(?:{_CHANGE}|[+\-])", part):
                        return _clarify("请直接给出调整后的月租，例如“房租降到 2500 元”。")
                    target = _AMOUNT.match(part, goal.end()) if goal else a
                    if not target:
                        if goal or re.match("从|由", part):
                            return _clarify("请提供月租目标金额。")
                        continue
                    x = _money(target)
                    end = target.end()
            else:
                if not hire and (
                    re.match(rf"({_SET}|降|减|下调)", part)
                    or re.search("降低|减少|削减", q[max(0, f.start() - 5) : f.start()])
                ):
                    return _clarify("目前人工试算只支持新增的月支出，请说明每月额外增加多少钱。")
                head = re.match(
                    r"(?:每月|增加|新增|提高|额外|上涨|涨|多|支出|支付|加|需|预算|费用|为|是|:|按|大约|约|=)*",
                    part,
                )
                target = _AMOUNT.match(part, head.end())
                if not target:
                    prior = re.search(
                        rf"({_MONEY}(?:万|千|[kw])?(?:元|块钱|块)?)$", q[: f.start()], re.I
                    )
                    if not prior:
                        continue
                    target = _AMOUNT.match(prior[1])
                    end = 0
                else:
                    end = target.end()
                x = _money(target)
            if end and re.match(r"[%\d.万千kKeE]|(?:至|到|或|-|,)\d", part[end:]):
                return _clarify(_LIMITS)
        if key in changes and changes[key] != x:
            return _clarify("同一指标出现多个设定，请保留一个值。")
        changes[key] = x

    if len(re.findall(r"%|个点", q)) != sum(k.endswith("_pct") for k in changes):
        return _clarify("请把每个变化率写在对应指标后面，例如客单价提高 10%、订单量降低 5%。")
    if hire and "staff_yuan" not in changes:
        out["message"] = (
            "尚未指定新增月人工。请在试算面板输入每月新增工资和相关人工支出合计，再看每日保本额。"
        )
    elif not changes and not re.fullmatch(
        r"(?:打开|看看|查看|做|做个|请|帮我|我要|我想|开始|进行)?(?:假设分析|情景试算|经营试算|试算|模拟|模拟一下|试算面板)(?:一下|面板)?[?。!]*",
        q,
    ):
        return _clarify("请明确试算条件，例如“月租降到 2500 元”或“客单价提高 10%，订单量下降 5%”。")
    return out


_DEFS = [
    (r"毛利率", "毛利率是毛利润占订单净额的比例。订单净额不为正时，暂不报告百分比。"),
    (r"毛利", "毛利润等于订单净额减去已售商品净成本，尚未扣除房租、人工等经营费用。"),
    (r"房租|租金|月租|店租", "月租按所在自然月的实际天数分摊，一段时间只扣这段期间对应的租金。"),
    (r"工资|人工|薪资", "人工费用包含账本中的基础用工和临时排班，按实际入账的日期汇总。"),
    (
        r"商品成本|进货成本|进货价|销售成本|成本冲回",
        "已售商品净成本等于已售商品的原始成本减去退货入库冲回。仅退款未入库时不冲回成本。",
    ),
    (
        r"利润|结余|盈亏|盈利|收益",
        "经营结余等于订单净额减去已售商品净成本和经营费用。样例未覆盖所有税费，这个数不能直接当作税后净利润。",
    ),
    (
        r"期间费用|经营费用|运营费用|总费用",
        "本账本的期间费用包括房租、人工、水电、营销、平台、包装配送六项，不含已售商品成本。",
    ),
    (
        r"总成本|成本|费用",
        "这里总成本指已售商品净成本与期间经营费用之和。折扣和对应退款反映在订单净额中，不再重复扣除。",
    ),
]
_LINES = [
    (
        r"商品明细|商品列表|商品结构|商品清单|商品构成|商品分类|折扣明细|按商品|按品类|哪些商品|商品单价|进货价|标价|每件商品|商品数据",
        "products",
    ),
    (r"毛利率", "margin"),
    (r"毛利", "gross"),
    (r"商品成本|进货成本|销售成本|销货成本|成本冲回|成本回冲|已售成本|货品成本", "cogs"),
    (_RENT, "rent"),
    (_STAFF, "labor"),
    (r"水电|水费|电费", "utilities"),
    (r"推广费|促销费|营销|广告费", "marketing"),
    (r"平台费|手续费|平台抽成|平台服务费", "platform"),
    (r"配送|运费|包装", "delivery"),
    (r"经营费用|运营费用|期间费用|运营支出|经营支出|费用明细|费用合计|总费用|各项费用", "expenses"),
    (r"成本|花销|总支出|开支", "cost"),
]


def parse(clean):
    """Return one business intent, None for existing workflows, or a specific clarification."""
    if not isinstance(clean, str) or not clean.strip():
        return None
    q = _normalize(clean)
    if re.search(r"备注|批注|待核|取消|退出|重置|清空", q):
        return None
    if re.search(r"周报|日报|报表|报告|汇报|导出|简报", q):
        if _PROFIT.search(q) and not re.search(
            r"改|优先|调|删|挪|顺序|置顶|提前|放|移到|加上|增加|补上", q
        ):
            return {"reply": "balance"}
        return None
    q = re.sub(r"(?:改成|改为|调整为|切换到)(?=本(?:周|月|期|日|季度|年)|上周|上月)", "", q)
    if re.search(
        r"执行sql|删除数据|删除订单|写入|发送邮件|直接发给|修改账本|更改账本|修改数据库", q, re.I
    ):
        return None
    if _OPEN_SHOP.search(q) and re.search(
        "注意|考虑|关注|建议|要点|哪些|重点|看什么|怎么选|该看", q
    ):
        return {"reply": "advice"}
    if re.search("经营建议|成本优化建议|如何扭亏|怎么扭亏|改善经营|门店经营诊断", q):
        return {"reply": "advice"}
    if re.search(r"(?<!毛)利润率|净利率", q) and "毛利率" not in q:
        return _clarify("当前可计算商品毛利率或经营结余。请说明要看哪一项。")
    fields = list(_FIELD.finditer(q))
    hire = bool(_HIRE.search(q) or re.search("增员|新增员工|招聘员工|招聘店员", q))
    explicit = bool(re.search(r"模拟|试算|假设|推演|假如|如果|要是", q))
    if not fields and re.search(rf"(?:{_OTHER}|总成本|成本|利润)(?:{_CHANGE}|{_SET}|[+-])\d", q):
        return _clarify("试算支持客单价、订单量、目标月租和新增月人工。请只调整这些条件。")
    if (
        re.search(
            r"^(?:再|那|再来)?(?:提高|降低|下调|上调|下降|增加|减少|上涨|[+-])\d+(?:\.\d+)?%", q
        )
        and not fields
    ):
        return _clarify("想调整客单价还是订单量？请把指标写在百分比前面。")
    adjustments = bool(
        fields
        and (
            re.search("%|个点", q)
            or re.search(rf"(?:{_SET}|{_CHANGE})(?:到|至|了|每月)?[+-]?\d", q)
            or re.search(rf"(?:{_RENT}|{_STAFF})(?:是|为|=|从|由|:|每月|月薪|约)*[+\-]?\d", q)
            or re.search(r"(?:月租|房租|租金|人工|工资|月薪).{0,6}\d+(?:元|块|万|千)", q)
        )
    )
    if hire or adjustments or explicit or (fields and _HYPOTHESIS.search(q)):
        if (
            explicit
            and not fields
            and not hire
            and not re.search(r"试算|模拟|假设分析|%|个点|盈利|赚|亏|利润|保本", q)
        ):
            return None
        try:
            return _trial(q, fields, hire)
        except (ValueError, InvalidOperation, OverflowError):
            return _clarify(_LIMITS)
    profit = bool(_PROFIT.search(q))
    if re.search(
        "什么意思|什么是|什么叫|是什么|怎么算|怎么计算|如何计算|含义|怎么理解|指的是什么|怎么分摊|代表什么|区别|包含什么|包括什么|包含哪些|包括哪些",
        q,
    ):
        if re.search("期间费用|经营费用|运营费用", q) and "成本" in q:
            return {
                "reply": "definition",
                "message": "期间费用包括房租、人工、水电、营销、平台、包装配送六项。总成本在这六项上再加已售商品净成本。",
            }
        if "毛利" in q and re.search("结余|净利|经营利润", q):
            return {
                "reply": "definition",
                "message": "毛利润等于订单净额减已售商品净成本。再扣房租、人工等经营费用得到经营结余。样例不等于完整税后净利润。",
            }
        for pattern, msg in _DEFS:
            if re.search(pattern, q):
                return {"reply": "definition", "message": msg}
    if re.search("税后|所得税|增值税|纯利润|净利润|税费|折旧|真实利润|真实净利", q):
        return _clarify(
            "合成账本没有完整税费等项目，无法核算税后净利润。可以改查经营结余或毛利润。"
        )
    if (
        re.search("现金流|净收款|实付|订单净额", q)
        and not profit
        and not re.search("成本|租金|房租|工资|人工|月租|支出", q)
    ):
        return None
    line = next((k for pat, k in _LINES if re.search(pat, q)), None)
    if not profit and not line:
        return None
    if (
        re.search(
            "为什么|为啥|原因|怎么回事|哪里亏|花到哪|钱去哪|怎么会|赚得少|赚得这么少|分析一下亏", q
        )
        and profit
    ):
        return {"reply": "why"}
    if re.search(
        "建议|如何改善|怎么改善|怎么省|怎么降低|如何降低|怎么办|怎么提升|如何提升|怎么提高|如何提高",
        q,
    ):
        return {"reply": "advice"}
    if line == "gross" and re.search(r"结余|经营利润|净赚|能赚", q):
        return {"reply": "outline"}
    if not profit and line in (
        "rent",
        "labor",
        "marketing",
        "utilities",
        "delivery",
        "platform",
        "expenses",
    ):
        fees = {"rent", "labor", "marketing", "utilities", "delivery", "platform"}
        if len({k for pat, k in _LINES if k in fees and re.search(pat, q)}) > 1:
            return {"reply": "expenses"}
    if line in ("gross", "margin"):
        return {"reply": line}
    if profit:
        if re.search(
            "排名|排行|谁|哪家|哪一家|哪个店|对比|比较|赚最多|最赚钱|亏最多|最亏|最挣钱|赚得最多|赚的最多",
            q,
        ):
            return {"reply": "rank"}
        if re.search(
            "周均|平均每周|平均一周|平均每星期|每周平均|一周平均|每星期平均|每周(?:平均)?(?:能)?(?:赚|挣|结余|利润|盈利)|平均每个星期",
            q,
        ):
            return {"reply": "weekly"}
        if re.search("平均|店均|每店均值|每家店能|平均每家", q):
            return {"reply": "average"}
        return {"reply": "balance"}
    return {"reply": line}
