"""Local business dictionary and reply intent. No SQL, prompts, prices or amounts here."""

import re

DEFINITIONS = {
    "cash": "当期净收款 = 本期顾客实付 − 本期实际发生的退款。哪天退钱，就在哪天扣，即使订单更早就支付了。净收款还没有扣进货、房租等成本，不能当作利润。",
    "order": "订单净额 = 本期顾客实付 − 这批订单截至观察日发生的退款。即使之后才退款，也归回原订单的支付日。",
    "basis": "两种口径都从本期顾客实付中扣退款，区别在于按哪一天归属。净收款看退款发生日，订单净额看原订单支付日，并计入截至观察日的后续退款。",
    "difference": "这里把“净额”理解为订单净额。净收款看钱在哪天退回，订单净额看退的是哪天支付的订单。跨周退款会让两个数字不同。两者都还没有扣除经营成本。",
    "paid": "顾客实付是统计期内支付成功的金额合计，按支付日归集，不扣退款。",
    "orders": "支付订单数按本期付款的订单编号去重统计。后续退款不抹掉原始的支付记录。",
    "ticket": "实付客单价 = 顾客实付总额 ÷ 支付订单数。按订单而非人数计算，不扣退款。零订单时没有可算的客单价。",
    "cutoff": "退款观察截止日是统计后续退款的最后一天，包含当天。它影响订单净额，不改变当期净收款。统计结束日仍限定哪些订单属于本期。",
    "gaps": "暂不可报表示有必需的流水批次缺失或未通过校验。漏传不能当成零笔。只缺退款批次时，仍可查看顾客实付。",
    "profit": "利润需要收入和成本费用。当前账本只有支付和退款，缺少进货成本、房租等数据，无法据此计算利润。",
    "net": "净额有两种口径。看这段时间实际进出的钱，选当期净收款。看这段时间支付的订单最终剩下多少钱，选订单净额。",
}
# Ask about a definition without issuing an order to recompute or edit a report.
MEANING = re.compile(
    r"什么意思|什么含义|是什么|是啥|啥意思|含义|指什么|指的?是|定义|咋算|怎么算|如何算|"
    r"怎么(?:计算|理解|得来|得出|来的|扣|统计|区分|入账|记)|如何(?:计算|理解|扣|统计|区分|入账)|"
    r"计算(?:方法|公式|方式|规则)|解释(?:一下|下)?|说说|给我讲|什么(?:基础|依据|标准|口径|时间|日期)|"
    r"按(?:什么|哪天|哪一天|哪个|哪种)|在哪(?:天|个|里)扣|从哪.{0,5}扣|为啥要扣|有什么用|啥含义|何时扣|"
    r"区别|有何不同|有什么不同|有啥不同|有什么不一样|差别|差异|一样吗|怎么回事|什么是|什么叫|啥叫|何为|含不含退款|包括退款吗|扣(?:了|除)?退款吗"
)
CASH = re.compile("净收款|净收(?:入|金额)|实际收退|资金流|现金净|cash_net", re.I)
ORDER = re.compile("订单净额|订单净收|订单口径|按原支付|原订单归属|原支付订单|order_net", re.I)
PAID = re.compile("实付|支付金额|支付总额|收款总额|支付合计|不扣退款|paid", re.I)
COUNT = re.compile("订单数|订单量|多少(?:个|笔|张)?(?:支付)?订单|几(?:个|笔|张)订单|多少单|几单")
TICKET = re.compile("客单价|每单平均|平均每单|平均订单金额|单均实付")
REFUND = re.compile(r"退款|退回|扣退款|退钱|退了|退掉|退货款")
MEAN = re.compile("平均|店均|各店均值|均摊|平均值|每店均|每家店大概")
PROFIT = re.compile("挣了?|赚了?|盈亏|盈利|利润|毛利|净利")
NUMBER = re.compile(
    r"多少|几笔|几单|几块|几元|合计|合起来|加起来|总计|共计|一共|总共|总和|总额|分别|各自|"
    r"各[是有为]|各店|每家|每个店|列出|报个数|数值|查一下|算一下|算下|查询|看看|给我看|告诉我|是什么数"
)
EDIT = re.compile(
    "生成|导出|报告|周报|报表|汇报|简报|备注|待核事项|批注|置顶|改成|换成|切换|改为|删掉|删除|改看|移除|取消|暂停|继续执行|保留|只看|只查"
)
# More specific analytic questions should not be flattened to a total.
ANALYSIS = re.compile(
    r"趋势|走势|逐日|按天|按日|每天|每日|日均|每周|各周|分解|归因|为什么|为啥|原因|变化|变动|环比|"
    r"增加|减少|下降|上升|下滑|涨|跌|增长|哪家|哪间|排名|最多|最少|最高|最低|差额|差多少|相差|差了|"
    r"明细|对比|对照|比较|分析|较上期|比上期|与上期|和上期|前一周|上次|昨天和|退款率|占比|比例|数量|最大|最小"
)


def definition(q):
    # The report can be the subject of a question rather than an edit target.
    if EDIT.search(re.sub(r"(周报|报告|报表)(?:里|中|上|的)", "", q)):
        return None
    if re.search(r"为什么|为啥", q) and re.search(r"差|降|多|少|增长|升高|扣这", q):
        return None
    if re.search(r"为什么|为何", q) and re.search(r"不可报|缺失|缺口|漏传", q):
        return "gaps"
    if not MEANING.search(q):
        return None
    if re.search(r"暂不可报|缺口|漏传|缺批次", q):
        return "gaps"
    if re.search(r"截止日|观察日|观察期|观察到哪天", q):
        return "cutoff"
    cash, order = bool(CASH.search(q)), bool(ORDER.search(q))
    if (cash and "净额" in q) or (cash and order) or "两种口径" in q:
        return "difference"
    if PROFIT.search(q):
        return "profit"
    if TICKET.search(q):
        return "ticket"
    if COUNT.search(q):
        return "orders"
    if order:
        return "order"
    if cash:
        return "cash"
    if REFUND.search(q) or "扣除" in q:
        return "basis"
    if PAID.search(q):
        return "paid"
    if "净额" in q:
        return "net"
    return None


def lookup(q, metric):
    """Return an answer mode, or defer complex tasks to the existing planner."""
    if EDIT.search(q):
        return None
    has_value = metric in ("cash_net", "order_net", "paid") or bool(
        CASH.search(q) or PAID.search(q)
    )
    if (
        CASH.search(q)
        and ORDER.search(q)
        and NUMBER.search(q)
        and not re.search("趋势|逐日|明细", q)
    ):
        return "both"
    if has_value and not re.search(
        "增长|变化|下降|减少|涨|跌|增加|降幅|增幅|退款率|同比|客单价|订单数|趋势|最近|环比", q
    ):
        if re.search("最高|最低|最多|最少", q) and not re.search("退款|退了", q):
            return "high" if re.search("最高|最多", q) else "low"
    if (
        has_value
        and re.search("较上期|比上期|比上周|环比", q)
        and re.search("多少|差额", q)
        and not re.search("哪家|最高|最多|百分|幅度|率", q)
    ):
        return "delta"
    if ANALYSIS.search(q):
        return None
    if PROFIT.search(q):
        if re.search("利润|毛利|净利", q):
            return None
        return "earnings_mean" if MEAN.search(q) else "earnings"
    if (
        has_value
        and re.search(r"净收款|实付|订单净额|支付金额|订单数|客单价", q)
        and re.search(r"(?:呢|是多少|几元|的净收款|的实付|的订单净额)[?。!]*$", q)
    ):
        if metric != "ambiguous" and not (COUNT.search(q) or TICKET.search(q)):
            return "mean" if MEAN.search(q) else "amount"
    if not (
        NUMBER.search(q)
        or MEAN.search(q)
        or q.rstrip("？?。")
        in {"净收款", "订单净额", "客单价", "顾客实付", "订单数", "支付金额", "退款金额"}
    ):
        return None
    if TICKET.search(q):
        return "ticket"
    if COUNT.search(q):
        return "orders_mean" if MEAN.search(q) else "orders"
    if metric == "keep" and re.search(r"销售额|营业额|毛收入|收益|营收|开支|流水笔数", q):
        return None
    if metric == "ambiguous" or ("净额" in q and not ORDER.search(q) and not CASH.search(q)):
        return None
    if REFUND.search(q) and not (CASH.search(q) or PAID.search(q) or ORDER.search(q)):
        if re.search(r"扣|减|剩|净额|净收", q):
            return None
        return "refund_mean" if MEAN.search(q) else "refund"
    if metric in ("paid", "cash_net", "order_net") or CASH.search(q) or PAID.search(q):
        return "mean" if MEAN.search(q) else "amount"
    # Short references apply to the selected metric, not an inferred new business field.
    if re.fullmatch(
        r"(?:[那再这很么个所请问各店门家的呢是有为钱元值]|所以|帮我|看下|查一下|算一下|算算|给我|看看|算下|当前|现在|这几|选中|所选|全部|所有|[一二三123]家|每家|一共|多少|合计|总共|总计|加起来|平均|均值|总数|总额|分别|各自|[，,。？?])+",
        q,
    ):
        return "mean" if MEAN.search(q) else "amount"
    return None
