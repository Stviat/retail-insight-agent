"""Cross-module tests for the five-store ledger, scope changes and what-if requests."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import planner
from app import workbench

BASE = dict(
    dataset="business",
    stores=["S01", "S02", "S03"],
    start="2026-11-23",
    end="2026-11-30",
    cutoff="2026-12-07",
    metric="cash_net",
    view="compare",
)


class BusinessAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.client = TestClient(workbench.create_app(Path(folder.name)))
        cls.addClassCleanup(cls.client.close)

    def plan(self, text, scope=BASE):
        with patch.object(planner, "_invoke", side_effect=AssertionError("local routing required")):
            d = planner.plan(text, scope, "offline-fixture")
        self.assertEqual(d["usage"]["calls"], 0)
        return d

    def trial(self, changes, scope=None):
        return self.client.post(
            "/api/scenario", json=dict(scope=scope or dict(BASE, stores=["S01"]), changes=changes)
        )

    def test_dialogue(self):
        first = self.plan("S1一家店一周能让我赚多少钱")
        self.assertEqual((first["reply"], first["scope"]["stores"]), ("profit:balance", ["S01"]))
        next_ = self.plan("那第二家呢", first["scope"])
        self.assertEqual(next_["scope"]["stores"], ["S02"])
        self.assertEqual(next_["scope"]["view"], "profit")
        full = self.plan("比较全部五家店利润", next_["scope"])
        self.assertEqual(full["scope"]["stores"], ["S01", "S02", "S03", "S04", "S05"])
        self.assertEqual(self.plan("为什么 S04 亏损", full["scope"])["reply"], "profit:why")
        self.assertEqual(self.plan("S1一个月赚多少")["scope"]["start"], "2026-11-01")
        self.assertEqual(
            self.plan("如果开第四家店需要关注哪些成本")["scope"]["stores"], BASE["stores"]
        )

    def test_time_normalization(self):
        weekly = self.plan("S01过去半年每周能挣多少钱")
        self.assertEqual(weekly["reply"], "profit:weekly")
        self.assertEqual(
            (weekly["scope"]["start"], weekly["scope"]["end"]), ("2026-06-08", "2026-12-07")
        )
        self.assertEqual(self.plan("S1平均每天赚多少钱")["reply"], "profit:daily")
        self.assertEqual(self.plan("S1上周能赚多少")["scope"]["start"], "2026-11-23")
        self.assertEqual(self.plan("S01工资和房租各多少")["reply"], "profit:expenses")
        self.assertEqual(self.plan("S01毛利和经营结余多少")["reply"], "profit:outline")

    def test_confirmation_for_rent(self):
        m = self.plan("月租从3000元改为2500元")
        self.assertEqual(m["status"], "clarify")
        self.assertEqual(m["scenario"], {"rent_yuan": 2500})
        one = self.plan("S1月租从3000元谈到2500元")
        self.assertEqual(one["status"], "ready")
        self.assertEqual(one["from_rent_yuan"], 3000)
        self.assertEqual(one["scope"]["start"], BASE["start"])
        self.assertEqual(self.plan("S01 月租改为 2500 元")["scenario"]["rent_yuan"], 2500)

    def test_trial_never_trusts_user_amounts(self):
        for changes in [
            {"rent_yuan": -1},
            {"staff_yuan": 0.001},
            {"orders_pct": -101},
            {"ticket_pct": 510},
            {"rent_yuan": True},
            {"balance_cents": 10000},
            {"orders_pct": "20"},
        ]:
            self.assertEqual(self.trial(changes).status_code, 422)
        self.assertEqual(self.trial({"staff_yuan": 4000}, BASE).status_code, 422)
        self.assertEqual(
            self.trial({"ticket_pct": 20}, dict(BASE, dataset="demo")).status_code, 422
        )

    def test_trial_does_not_mutate(self):
        orig = self.trial({}).json()["cases"][0]
        self.assertEqual(orig["base_cents"], 49354)
        self.assertEqual(orig["estimate"]["delta_cents"], 0)
        est = self.trial({"rent_yuan": 2500}).json()["cases"][0]["estimate"]
        self.assertEqual((est["balance_cents"], est["monthly_saving_cents"]), (61020, 50000))
        self.assertEqual(self.trial({}).json()["cases"][0], orig)
        self.assertEqual(
            len(self.trial({"orders_pct": -5, "ticket_pct": 10}, BASE).json()["cases"]), 3
        )

    def test_item_evidence(self):
        v = self.client.post("/api/step", json=dict(scope=BASE, store="S01")).json()["result"]
        c = v["profit"]["current"]
        self.assertTrue(c["complete"])
        self.assertGreater(len(c["lines"]), 0)
        self.assertEqual(sum(t["paid_cents"] for t in c["lines"]), c["paid_cents"])
        self.assertEqual(sum(t["cost_cents"] for t in c["lines"]), c["cost_before_cents"])
        self.assertEqual(c["net_cents"], v["basis"]["order_cents"])
        self.assertNotEqual(c["net_cents"], v["current"]["cents"])
        self.assertEqual(c["gross_cents"] - c["expenses_cents"], 49354)


if __name__ == "__main__":
    unittest.main()
