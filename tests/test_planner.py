"""Independent planner checks. Provider replies are simulated. No network or credentials."""

import json
from unittest import TestCase
from unittest.mock import patch

from app import planner


def scope(**updates):
    result = dict(
        dataset="demo",
        stores=["S01", "S02"],
        start="2026-11-23",
        end="2026-11-30",
        cutoff="2026-12-07",
        metric="cash_net",
        view="compare",
    )
    return result | updates


def reply(name="run_analysis", args=None):
    if args is None:
        args = dict(view="trend", metric="keep", evidence="")
    fn = dict(name=name, arguments=json.dumps(args, ensure_ascii=False))
    return dict(
        choices=[
            dict(
                finish_reason="tool_calls",
                message=dict(tool_calls=[dict(type="function", id="test", function=fn)]),
            )
        ],
        usage=dict(total_tokens=444),
    )


class PlannerTests(TestCase):
    def ask(self, prompt, initial=None, **updates):
        res = planner.plan(prompt, initial or scope())
        self.assertEqual(res["status"], "ready", res)
        self.assertEqual(res["scope"], (initial or scope()) | updates)
        self.assertEqual(res["usage"], dict(calls=0, tokens=None))
        return res

    def test_compare_focus_and_restore(self):
        base = scope()
        self.ask("对比两家门店上周的净收款，哪家下降最多？", base)
        focus = self.ask(
            "先不用分析第二家店了，只看第一家，重点分析退款", base, stores=["S01"], view="refunds"
        )
        self.assertEqual(base, scope())
        self.ask("恢复全部", focus["scope"], stores=["S01", "S02", "S03"])
        self.ask("只看 S02 和 S03", stores=["S02", "S03"])
        self.ask("再加上S03", stores=["S01", "S02", "S03"])

    def test_plan_and_edit(self):
        res = self.ask("生成周报，退款分析提前，只保留第一家门店", stores=["S01"], view="report")
        self.assertEqual(res["report_first"], "refunds")
        edited = self.ask(
            "把退款分析提前，删除第二家门店的内容，最后补上需要关注的问题。",
            stores=["S01"],
            view="report",
        )
        self.assertEqual(edited["report_first"], "refunds")
        edited = self.ask("摘要置顶，备注：别忘了复查 S03 库存", view="report")
        self.assertEqual(edited["report_first"], "summary")
        self.assertEqual(edited["note"], "别忘了复查 S03 库存")
        self.assertEqual(self.ask("清空备注", view="report")["note"], "")

    def test_classic(self):
        base = scope(dataset="classic", start="2026-11-02", end="2026-11-09", cutoff="2026-11-16")
        self.ask("上周 S01 两种口径为什么差 20 元？", base, view="bridge", stores=["S01"])
        self.ask("退款观察截止日改为11月9日，含当天", base, cutoff="2026-11-10")
        self.ask("观察到11月9日前", base, cutoff="2026-11-09")
        self.ask(
            "改为11月9日到15日按日看", base, start="2026-11-09", end="2026-11-16", view="trend"
        )
        self.ask("改到 2026-11-09 至 2026-11-15", base, start="2026-11-09", end="2026-11-16")
        self.ask("改成按原订单归属", base, metric="order_net")
        self.ask("只看实付，不扣退款", base, metric="paid")
        self.ask("按退款实际发生日", base | dict(metric="paid"), metric="cash_net")
        for text in [
            "把观察日改为11月3日",
            "改为S03",
            "比较三家店",
            "上上周",
            "改为11月31日",
            "只看 S89",
        ]:
            self.assertEqual(planner.plan(text, base)["status"], "clarify", text)

    def test_week_and_period(self):
        self.ask("最近两周的净收款趋势", start="2026-11-16", view="trend")
        self.ask("改成本周", start="2026-11-30", end="2026-12-07")
        self.ask("对比上周和上上周", view="compare")
        self.ask("按日列出顾客实付", view="trend", metric="paid")

    def test_explicit_metric_leaves_dual_view(self):
        base = scope(view="bridge")
        self.ask("改按原支付订单算", base, view="compare", metric="order_net")
        self.ask("只看实付金额", base, view="compare", metric="paid")
        self.ask("为什么两种口径差了 20 元？", base)
        note = self.ask("增加待核事项：核实库存和客流", base, view="report")
        self.assertEqual(note["note"], "核实库存和客流")

    def test_store_and_time_do_not_expand_by_accident(self):
        self.ask("只看第三家店", stores=["S03"])
        self.ask("去掉第三家店")
        self.ask("不要全部店，只保留第一家", stores=["S01"])
        self.ask("优先看退款，第一家店", stores=["S01"], view="refunds")
        self.ask("S01 2026-11-23 到 2026-11-29", stores=["S01"])
        self.ask("S01 S03 11月23日至29日 周报", stores=["S01", "S03"], view="report")
        self.assertEqual(planner.plan("看9999年12月31日实付", scope())["status"], "clarify")

    def test_dont_guess(self):
        for prompt in [
            "上周销售扣掉退款",
            "S01上周收的钱扣掉退款",
            "S02上周卖了多少钱",
            "前者",
            "后者",
            "你好",
            "去掉第一家、第二家",
            "上周收款减本周退款",
            "只看第4家门店",
            "11月31日",
        ]:
            self.assertEqual(planner.plan(prompt, scope())["status"], "clarify", prompt)
        for prompt in ["上周毛利润", "门店库存多少", "预测下周实付"]:
            self.assertEqual(planner.plan(prompt, scope())["status"], "unsupported")
        self.assertEqual(planner.plan("S01上周销售额", scope())["scope"]["stores"], ["S01"])

    def test_one_native_tool_call(self):
        with patch.object(planner, "_invoke", return_value=reply()) as call:
            res = planner.plan("看一看最近起伏", scope(), "offline-fixture")
        self.assertEqual(res["status"], "ready")
        self.assertEqual(res["scope"], scope(view="trend"))
        self.assertEqual(res["usage"], dict(calls=1, tokens=444))
        self.assertEqual(res["engine"], "deepseek")
        call.assert_called_once()

    def test_unsafe_or_incomplete_call_is_never_run(self):
        bad = reply(args=dict(metric="keep", view="compare", evidence="", stores=["S03"]))
        empty = reply()
        empty["choices"][0]["message"]["tool_calls"] = []
        many = reply()
        many["choices"][0]["message"]["tool_calls"] *= 2
        wrong = reply()
        wrong["choices"][0]["finish_reason"] = "length"
        duplicate = reply()
        duplicate["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"] = (
            '{"view":"compare","view":"report","metric":"keep","evidence":""}'
        )
        for data in [bad, empty, many, wrong, duplicate, reply("not_authorized"), {}]:
            with patch.object(planner, "_invoke", return_value=data) as call:
                res = planner.plan("只看S02", scope(), "offline-fixture")
            self.assertEqual(res["status"], "error")
            self.assertEqual(res["scope"], scope())
            call.assert_called_once()

    def test_budget_and_privacy(self):
        with patch.object(planner, "_invoke", side_effect=TimeoutError) as call:
            self.assertEqual(
                planner.plan("只看第一家", scope(), "offline-fixture")["status"], "error"
            )
            self.assertEqual(
                planner.plan("offline-fixture", scope(), "offline-fixture")["status"], "error"
            )
            self.assertEqual(
                planner.plan("毛利多少", scope(), "offline-fixture")["status"], "unsupported"
            )
            call.assert_called_once()
        with patch.object(planner, "_invoke", return_value=reply()) as call:
            self.assertEqual(
                planner.plan("周报备注：核查张三店铺", scope(), "offline-fixture")["note"],
                "核查张三店铺",
            )
            self.assertNotIn("张三", call.call_args[0][0])

    def test_cannot_invent_metric_or_scope(self):
        with patch.object(
            planner,
            "_invoke",
            return_value=reply(args=dict(metric="order_net", view="compare", evidence="订单净额")),
        ):
            for q in ["只看 S02", "销售扣除退款"]:
                res = planner.plan(q, scope(), "offline-fixture")
                self.assertEqual(res["status"], "clarify")
                self.assertEqual(res["scope"]["metric"], "cash_net")
            r = planner.plan("生成 S01 订单净额周报", scope(), "offline-fixture")
            self.assertEqual(r["scope"], scope(stores=["S01"], metric="order_net", view="report"))

    def test_other_native_tools(self):
        for tool, args, status in [
            ("clarify_scope", dict(reason="metric"), "clarify"),
            ("unsupported_request", {}, "unsupported"),
        ]:
            with patch.object(planner, "_invoke", return_value=reply(tool, args)):
                res = planner.plan("算一算这次", scope(), "offline-fixture")
                self.assertEqual(res["status"], status)
