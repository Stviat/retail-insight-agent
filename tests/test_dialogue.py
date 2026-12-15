"""Regression coverage for conversational intents; deliberately never contacts a provider."""

import unittest
from unittest.mock import patch

from app import planner

BASE = dict(
    dataset="demo",
    stores=["S01", "S02"],
    start="2026-11-23",
    end="2026-11-30",
    cutoff="2026-12-07",
    metric="cash_net",
    view="compare",
)


class DialogueTests(unittest.TestCase):
    def setUp(self):
        self.remote = patch.object(
            planner, "_invoke", side_effect=AssertionError("unexpected model")
        )
        self.remote.start()
        self.addCleanup(self.remote.stop)

    def local(self, text, scope=BASE):
        before = {**scope, "stores": list(scope["stores"])}
        r = planner.plan(text, scope, "no-network-test")
        self.assertEqual(scope, before)
        self.assertEqual(r["engine"], "local", text)
        self.assertEqual(r["usage"]["calls"], 0, text)
        return r

    def test_what_is_not_a_query(self):
        for text, topic in [
            ("扣除退款是在什么基础上扣的", "basis"),
            ("这笔报表里退款怎么扣", "basis"),
            ("净收款是什么意思", "cash"),
            ("净收款和净额有什么区别", "difference"),
            ("订单净额和净收款有什么不同", "difference"),
            ("什么叫实付", "paid"),
            ("客单价怎么算", "ticket"),
            ("为什么暂不可报", "gaps"),
            ("观察截止日是什么意思", "cutoff"),
            ("原支付订单归属是什么意思", "order"),
            ("利润是什么", "profit"),
            ("净额指什么", "net"),
        ]:
            for view in ("report", "compare", "bridge"):
                s = dict(BASE, view=view)
                r = self.local(text, s)
                self.assertEqual((r["reply"], r["status"], r["scope"]), (topic, "explain", s), text)

    def test_three_and_contextual_average(self):
        for q in (
            "三家的净收款是多少",
            "3 家店一共净收款多少元",
            "三个店的净收款分别是多少",
            "所有门店净收款合计",
        ):
            r = self.local(q)
            self.assertEqual(r["reply"], "amount")
            self.assertEqual(r["scope"]["stores"], ["S01", "S02", "S03"])
            for text in ("那平均呢", "平均每家店净收款多少"):
                avg = self.local(text, r["scope"])
                self.assertEqual(avg["reply"], "mean")
                self.assertEqual(avg["scope"], r["scope"])

    def test_average_cannot_expand_the_selected_set(self):
        for stores in (["S02"], ["S01", "S03"]):
            s = dict(BASE, stores=stores)
            r = self.local("平均每家店能赚多少钱", s)
            self.assertEqual((r["reply"], r["scope"]), ("earnings_mean", s))
            self.assertIn("利润", r["message"])
            self.assertIn("成本", r["message"])
            self.assertEqual(self.local("平均每家店的净收款是多少", s)["scope"], s)

    def test_unknown_store_is_never_invented(self):
        s = dict(BASE, dataset="gap", start="2026-11-02", end="2026-11-09", cutoff="2026-11-16")
        for q in ("三家店的净收款是多少", "三家的净收款是多少", "S04 的净收款", "4家店净收款合计"):
            self.assertEqual(planner.plan(q, s)["status"], "clarify")

    def test_short_followup_and_period(self):
        self.assertEqual(self.local("那第二家呢")["scope"]["stores"], ["S02"])
        self.assertEqual(self.local("S01 呢")["reply"], "amount")
        r = self.local("上期的净收款是多少")
        self.assertEqual((r["scope"]["start"], r["scope"]["end"]), ("2026-11-16", "2026-11-23"))
        self.assertEqual(r["reply"], "amount")

    def test_distinguish_calculations(self):
        for q, t in [
            ("顾客实付合计", "amount"),
            ("一共几单", "orders"),
            ("客单价是多少", "ticket"),
            ("实际退款总额多少", "refund"),
            ("净收款最高的是哪家", "high"),
            ("这三家订单净额分别是多少", "amount"),
            ("净收款和订单净额各是多少", "both"),
            ("较上期净收款减少多少", "delta"),
        ]:
            self.assertEqual(self.local(q)["reply"], t, q)

    def test_protect_rejected_requests(self):
        for q in ["库存多少", "毛利润有多少", "预测下周实付", "本月净利润"]:
            self.assertEqual(planner.plan(q, BASE)["status"], "unsupported")
        self.assertEqual(planner.plan("销售扣退款剩多少", BASE)["status"], "clarify")
        self.assertEqual(planner.plan("净额是多少", BASE)["status"], "clarify")
        self.assertEqual(
            planner.plan("查看净收款 no-network-test", BASE, "no-network-test")["status"], "error"
        )

    def test_task_edits_and_bridge_keep_working(self):
        for q, kind in [
            ("只看第一家，重点分析退款", "refunds"),
            ("退款优先，做成周报", "report"),
            ("展示上周的订单净额趋势", "trend"),
            ("两个口径为什么差了20元", "bridge"),
        ]:
            d = planner.plan(q, BASE)
            self.assertEqual(d["status"], "ready", q)
            self.assertEqual(d["scope"]["view"], kind, q)
        r = planner.plan("添加备注：净收款是什么意思", BASE)
        self.assertEqual(r["note"], "净收款是什么意思")
        self.assertEqual(r["scope"]["view"], "report")


if __name__ == "__main__":
    unittest.main()
