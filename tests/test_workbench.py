"""Offline HTTP contracts for the retail workbench. All ledgers are temporary."""

import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import workbench


# Separate fixtures avoid taking expected inputs from the code under test.
DEMO = dict(dataset="demo", stores=["S01", "S02"], start="2026-11-23",
            end="2026-11-30", cutoff="2026-12-07", metric="cash_net", view="compare")
CLASSIC = dict(dataset="classic", stores=["S01", "S02"], start="2026-11-02",
               end="2026-11-09", cutoff="2026-11-16", metric="cash_net", view="bridge")
TEST_VALUE = "offline-private-sentinel"


def tool_reply(**patches):
    args = {"view": "compare", "metric": "keep", "evidence": "", **patches}
    call = {"type": "function", "function": {
        "name": "run_analysis", "arguments": json.dumps(args, ensure_ascii=False)}}
    return {"choices": [{"finish_reason": "tool_calls", "message": {"tool_calls": [call]}}],
            "usage": {"total_tokens": 91}}


class WorkbenchAPI(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "books"
        # The provider cannot be reached even if the host normally has a key.
        self.enterContext(patch.dict(os.environ, {"DEEPSEEK_API_KEY": ""}))
        self.provider = self.enterContext(patch.object(workbench.planner, "_invoke"))
        self.provider.side_effect = AssertionError("Unexpected model request")
        self.client = self.enterContext(TestClient(workbench.create_app(self.root)))

    def plan(self, message, scope=DEMO, *, model=False):
        return self.client.post("/api/plan", json=dict(message=message, scope=scope, use_model=model))

    def step(self, scope=CLASSIC, store="S01"):
        res = self.client.post("/api/step", json=dict(scope=scope, store=store))
        self.assertEqual(res.status_code, 200, res.text[:160])
        self.assertEqual(res.headers["cache-control"], "no-store")
        data = res.json()
        self.assertGreaterEqual(data["ms"], 0)
        self.assertEqual(data["result"]["store"], store)
        self.assertEqual(data["result"]["metric"], scope["metric"])
        return data

    def test_workspace_does_not_serve_private_study_tools(self):
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        for marker in ('id="plan"', 'id="studyBtn"', 'id="studyBar"', '/assets/study.js'):
            self.assertNotIn(marker, page.text)
        self.assertEqual(self.client.get("/assets/study.js").status_code, 404)
        self.assertEqual(self.client.get("/assets/studio.js").status_code, 200)
        self.provider.assert_not_called()

    def test_meta_and_missing_key_never_imply_model_success(self):
        res = self.client.get("/api/meta")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertFalse(data["configured"])
        self.assertEqual(set(data["books"]), {"business", "demo", "classic", "gap"})
        self.assertEqual(data["books"]["business"]["stores"], ["S01","S02","S03","S04","S05"])
        self.assertEqual(data["books"]["business"]["first"], "2026-06-08")
        self.assertEqual(data["books"]["demo"]["stores"], ["S01", "S02", "S03"])
        self.assertNotIn("S03", data["books"]["classic"]["stores"])
        res = self.client.post("/api/plan", json=dict(message="看趋势", scope=DEMO))
        self.assertEqual(res.status_code, 409)
        self.assertIn("DeepSeek", res.json()["detail"])
        self.assertFalse(self.root.exists())
        self.provider.assert_not_called()

    def test_local_only_and_content_type(self):
        self.assertEqual(self.client.get("/api/meta", headers={"Host": "outside.invalid"}).status_code, 403)
        res = self.client.post("/api/step", json=dict(scope=CLASSIC, store="S01"),
                               headers={"Origin": "https://unrelated.invalid"})
        self.assertEqual(res.status_code, 403)
        self.assertEqual(self.client.post("/api/plan", content=b"{}",
                                          headers={"Content-Type": "text/plain"}).status_code, 415)
        self.assertEqual(self.client.get("/api/meta", headers={"Origin": "http://testserver"}).status_code, 200)
        self.assertFalse(self.root.exists())

    def test_invalid_scope_is_rejected_before_execution(self):
        bad = [
            {"dataset": "other"}, {"stores": []}, {"stores": ["S01", "S01"]},
            {"stores": ["S01", "S03"]}, {"stores": "S01"}, {"metric": "profit"},
            {"view": "margins"}, {"start": "2026-11-2"}, {"start": "2026-11-31"},
            {"start": "2026-10-30"}, {"end": CLASSIC["start"]}, {"end": "2026-11-01"},
            {"cutoff": "2026-11-08"}, {"cutoff": "2026-11-17"}, {"extra": True},
        ]
        for changes in bad:
            with self.subTest(changes=changes):
                scope = {**CLASSIC, **changes}
                self.assertEqual(self.plan("按实际收退", scope).status_code, 422)
                response = self.client.post("/api/step", json=dict(scope=scope, store="S01"))
                self.assertEqual(response.status_code, 422)
        single = dict(CLASSIC, stores=["S01"])
        self.assertEqual(self.client.post("/api/step", json=dict(scope=single, store="S02")).status_code, 422)
        self.assertFalse(self.root.exists())
        self.provider.assert_not_called()

    def test_classic_reconciles_and_cache_keys_include_metric_store_and_cutoff(self):
        first = self.step()
        self.assertFalse(first["cached"])
        self.assertEqual(first["result"]["current"]["cents"], 17000)
        self.assertEqual(first["result"]["basis"]["difference_cents"], 2000)
        self.assertEqual([x["cents"] for x in first["result"]["basis"]["lines"]], [-3000, 5000])
        # View changes reuse the immutable data for this same store and scope.
        second = self.step(dict(CLASSIC, view="report", stores=["S01"]))
        self.assertTrue(second["cached"])
        self.assertEqual(first["result"], second["result"])
        for changes, store, cents in [
            ({"metric": "order_net"}, "S01", 15000),
            ({"metric": "order_net", "cutoff": "2026-11-10"}, "S01", 20000),
            ({"start": "2026-11-04"}, "S01", -3000),
            ({"end": "2026-11-05"}, "S01", 20000),
            ({}, "S02", 0)
        ]:
            with self.subTest(changes=changes, store=store):
                d = self.step({**CLASSIC, **changes}, store)
                self.assertFalse(d["cached"])
                self.assertEqual(d["result"]["current"]["cents"], cents)
        self.assertTrue(self.step()["cached"])

    def test_missing_batches_never_reuse_a_different_dataset(self):
        self.assertEqual(self.step()["result"]["current"]["cents"], 17000)
        gap = dict(CLASSIC, dataset="gap")
        miss = self.step(gap)
        self.assertFalse(miss["cached"])
        current = miss["result"]["current"]
        self.assertIsNone(current["cents"])
        self.assertFalse(current["complete"])
        self.assertIsNone(current["entries"])
        self.assertEqual([g["day"] for g in current["gaps"]], ["2026-11-04"])
        self.assertEqual(self.step(dict(gap, metric="paid"))["result"]["current"]["cents"], 20000)
        self.assertEqual(self.step()["result"]["current"]["cents"], 17000)
        self.assertTrue(self.step(gap)["cached"])

    def test_demo_two_store_comparison_and_identity(self):
        one = self.step(DEMO)["result"]
        two = self.step(DEMO, "S02")["result"]
        self.assertLess(one["delta_cents"], 0)
        self.assertGreater(two["delta_cents"], 0)
        for store in (one, two):
            self.assertEqual(store["delta_cents"], sum(item["cents"] for item in store["effects"]))
            self.assertEqual(store["previous"]["start"], "2026-11-16")

    def test_local_plan_narrows_scope_and_clarifies_before_query(self):
        os.environ["DEEPSEEK_API_KEY"] = TEST_VALUE
        d = self.plan("只看第一家，重点分析退款").json()
        self.assertEqual(d["status"], "ready")
        self.assertEqual(d["scope"], dict(DEMO, stores=["S01"], view="refunds"))
        self.assertEqual(d["engine"], "local")
        self.assertEqual(d["usage"]["calls"], 0)
        clarified = self.plan("上周销售扣掉退款还剩多少", d["scope"]).json()
        self.assertEqual(clarified["status"], "clarify")
        self.assertEqual(clarified["scope"]["stores"], ["S01"])
        self.assertIn("退款", clarified["message"])
        answer = self.plan("按原支付日算", clarified["scope"]).json()
        self.assertEqual(answer["status"], "ready")
        self.assertEqual(answer["scope"]["metric"], "order_net")
        self.assertEqual(answer["scope"]["stores"], ["S01"])
        self.assertEqual(self.plan("上周毛利润是多少").json()["status"], "unsupported")
        self.provider.assert_not_called()
        self.assertFalse(self.root.exists())

    def test_model_plan_does_not_write_or_compute_any_amount(self):
        os.environ["DEEPSEEK_API_KEY"] = TEST_VALUE
        self.provider.side_effect = None
        self.provider.return_value = tool_reply(view="report")
        reply = self.plan("只保留 S01，生成周报，退款优先", model=True)
        self.assertEqual(reply.status_code, 200)
        d = reply.json()
        self.assertEqual(d["status"], "ready")
        self.assertEqual(d["scope"], dict(DEMO, stores=["S01"], view="report"))
        self.assertEqual(d["report_first"], "refunds")
        self.assertEqual(d["usage"], {"calls": 1, "tokens": 91})
        self.assertNotIn("result", d)
        self.assertNotIn(TEST_VALUE, reply.text)
        self.provider.assert_called_once()
        self.assertFalse(self.root.exists())

    def test_forged_metric_evidence_requests_clarification(self):
        os.environ["DEEPSEEK_API_KEY"] = TEST_VALUE
        self.provider.side_effect = None
        self.provider.return_value = tool_reply(metric="order_net", evidence="按原支付日算")
        d = self.plan("比较这两家门店", model=True).json()
        self.assertEqual(d["status"], "clarify")
        self.assertEqual(d["scope"]["metric"], "cash_net")
        self.assertFalse(self.root.exists())

    def test_provider_failures_do_not_execute_or_expose_details(self):
        os.environ["DEEPSEEK_API_KEY"] = TEST_VALUE
        self.provider.side_effect = [TimeoutError(TEST_VALUE), {}, tool_reply(amount=123)]
        for _ in range(3):
            res = self.plan("只看 S02，重点分析退款", model=True)
            self.assertEqual(res.status_code, 200)
            self.assertNotIn(TEST_VALUE, res.text)
            d = res.json()
            self.assertEqual(d["status"], "error")
            self.assertEqual(d["scope"], DEMO)
            self.assertNotIn("result", d)
        self.assertFalse(self.root.exists())

    def test_invalid_backend_plan_does_not_cross_ledgers_or_leak_errors(self):
        bad_plans = [
            RuntimeError(TEST_VALUE),
            dict(status="ready", scope=dict(CLASSIC, dataset="gap"), engine="local"),
            dict(status="unknown", scope=CLASSIC, engine="local"),
            dict(status="ready", scope=CLASSIC, engine="forged", message=TEST_VALUE),
        ]
        with patch.object(workbench.planner, "plan", side_effect=bad_plans):
            for _ in bad_plans:
                r = self.plan("上周趋势", CLASSIC)
                self.assertEqual(r.status_code, 502)
                self.assertNotIn(TEST_VALUE, r.text)
        # A failure must release the concurrency slot.
        self.assertEqual(self.plan("只看第一家").json()["status"], "ready")
        self.assertFalse(self.root.exists())

    def test_private_or_malformed_input_is_never_reflected(self):
        os.environ["DEEPSEEK_API_KEY"] = TEST_VALUE
        self.assertNotIn(TEST_VALUE, self.client.get("/api/meta").text)
        for payload in [dict(scope=DEMO, message=TEST_VALUE),
                        dict(scope=DEMO, message=" " * 600 + TEST_VALUE),
                        dict(scope=dict(DEMO, stores=[TEST_VALUE]), message="看趋势"),
                        dict(scope=DEMO, message="看趋势", other=TEST_VALUE)]:
            with self.subTest(keys=list(payload)):
                res = self.client.post("/api/plan", json=payload)
                self.assertEqual(res.status_code, 422)
                self.assertNotIn(TEST_VALUE, res.text)
        self.provider.assert_not_called()

    def test_step_validation_hides_input_and_unexpected_fields(self):
        for payload in [dict(scope=CLASSIC, store="S01", amount=TEST_VALUE),
                        dict(scope=dict(CLASSIC, cutoff=TEST_VALUE), store="S01")]:
            response = self.client.post("/api/step", json=payload)
            self.assertEqual(response.status_code, 422)
            self.assertNotIn(TEST_VALUE, response.text)
        self.assertFalse(self.root.exists())

    def test_bad_data_source_cannot_poison_the_cache(self):
        request = dict(scope=CLASSIC, store="S01")
        with patch.object(workbench.insights, "analyze",
                          side_effect=[ValueError(TEST_VALUE), {"store": "S02", "metric": "cash_net"}]):
            for _ in range(2):
                res = self.client.post("/api/step", json=request)
                self.assertEqual(res.status_code, 503)
                self.assertNotIn(TEST_VALUE, res.text)
        result = self.step()
        self.assertFalse(result["cached"])
        self.assertEqual(result["result"]["current"]["cents"], 17000)


if __name__ == "__main__":
    unittest.main()
