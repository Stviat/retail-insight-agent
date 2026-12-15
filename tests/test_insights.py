"""Regression tests for the synthetic retail analysis; never contact a model."""

import json
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from app.insights import _effects, analyze, ensure_demo
from app.sample_data import CUTOFF, END, START


class InsightsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name)
        cls.demo, cls.classic, cls.gap = [
            ensure_demo(cls.root, key) for key in ("demo", "classic", "gap")
        ]

    def test_original_order_evidence_is_store_scoped(self):
        result = analyze(self.classic, "S01", START, END, CUTOFF, "cash_net")
        rows = result["basis"]["lines"]
        self.assertEqual(
            [
                (r["event_id"], r["payment_day"], r["payment_cents"], r["refund_cents"])
                for r in rows
            ],
            [("R1", "2026-10-31", 10000, 3000), ("R2", "2026-11-03", 20000, 5000)],
        )
        self.assertEqual(
            analyze(self.classic, "S02", START, END, CUTOFF, "cash_net")["basis"]["lines"], []
        )
        self.assertEqual(
            analyze(self.gap, "S01", START, END, CUTOFF, "cash_net")["basis"]["lines"], []
        )

    def test_snapshots_are_separate_and_reusable(self):
        self.assertEqual(len({self.demo, self.classic, self.gap}), 3)
        for key in ("demo", "classic", "gap"):
            path = getattr(self, key)
            before = path.stat().st_mtime_ns
            self.assertEqual(path, ensure_demo(self.root, key))
            self.assertEqual(path.stat().st_mtime_ns, before)
        with self.assertRaises(ValueError):
            ensure_demo(self.root, "other")

    def test_series_is_complete_with_no_orphan_or_excess_refunds(self):
        with closing(duckdb.connect(str(self.demo), read_only=True)) as db:
            totals = db.execute("""
                SELECT COUNT(DISTINCT store), COUNT(DISTINCT day), COUNT(*),
                       COUNT(*) FILTER (WHERE issue <> '') FROM batches
            """).fetchone()
            self.assertEqual(totals, (3, 56, 336, 0))
            invalid = db.execute("""
                SELECT r.order_id FROM events r
                LEFT JOIN events p ON r.order_id=p.order_id AND r.store=p.store
                      AND p.kind='payments' AND p.day<=r.day
                WHERE r.kind='refunds'
                GROUP BY r.order_id HAVING max(p.cents) IS NULL OR sum(r.cents)>max(p.cents)
            """).fetchall()
            self.assertFalse(invalid)

    def test_reconcile_all_three_stores(self):
        for metric in ("cash_net", "paid", "order_net"):
            deltas = []
            for store in ("S01", "S02", "S03"):
                result = analyze(self.demo, store, "2026-11-23", "2026-11-30", "2026-12-07", metric)
                self.assertEqual(result["previous"]["cutoff_exclusive"], "2026-11-30")
                for period in (result["current"], result["previous"]):
                    self.assertTrue(period["complete"])
                    self.assertEqual(len(period["days"]), 7)
                    self.assertEqual(sum(d["cents"] for d in period["days"]), period["cents"])
                    self.assertEqual(
                        sum(e["signed_cents"] for e in period["entries"]), period["cents"]
                    )
                self.assertEqual(
                    result["paid_cents"] - (result["refund_cents"] or 0), result["current"]["cents"]
                )
                self.assertEqual(len(result["effects"]), 2 if metric == "paid" else 3)
                delta = result["current"]["cents"] - result["previous"]["cents"]
                self.assertEqual(delta, result["delta_cents"])
                self.assertEqual(delta, sum(e["cents"] for e in result["effects"]))
                basis = result["basis"]
                self.assertEqual(
                    sum(e["cents"] for e in basis["lines"]),
                    basis["cash_cents"] - basis["order_cents"],
                )
                self.assertEqual(len(basis["lines"]), len({r["event_id"] for r in basis["lines"]}))
                json.dumps(result, allow_nan=False)
                deltas.append(delta)
            self.assertLess(deltas[0], 0)
            self.assertGreater(deltas[1], 0)
            self.assertEqual(min(deltas), deltas[0])

    def test_cross_week_difference_and_previous_gap(self):
        a = analyze(self.classic, "S01", START, END, CUTOFF, "cash_net")
        self.assertEqual(
            (
                a["current"]["cents"],
                a["paid_cents"],
                a["refund_cents"],
                a["orders"],
                a["avg_cents"],
            ),
            (17000, 20000, 3000, 1, 20000),
        )
        b = a["basis"]
        self.assertEqual(
            (b["cash_cents"], b["order_cents"], b["difference_cents"]), (17000, 15000, 2000)
        )
        self.assertEqual(
            [(r["event_id"], r["cents"], r["event_day"], r["bucket"]) for r in b["lines"]],
            [("R1", -3000, "2026-11-05", "2026-11-05"), ("R2", 5000, "2026-11-10", "2026-11-03")],
        )
        self.assertIsNone(a["delta_cents"])
        self.assertEqual(a["effects"], [])
        earlier = analyze(self.classic, "S01", START, END, "2026-11-10", "order_net")
        self.assertEqual(earlier["current"]["cents"], 20000)
        self.assertEqual(earlier["basis"]["difference_cents"], -3000)
        self.assertEqual([e["event_id"] for e in earlier["basis"]["lines"]], ["R1"])

    def test_missing_refunds_do_not_block_gross(self):
        for metric in ("order_net", "cash_net", "paid"):
            a = analyze(self.gap, "S01", START, END, CUTOFF, metric)
            self.assertEqual(a["current"]["cents"], 20000 if metric == "paid" else None)
            self.assertEqual(a["paid_cents"], 20000)
            self.assertIsNone(a["refund_cents"])
            self.assertFalse(a["effects"])
            b = a["basis"]
            self.assertEqual([g["day"] for g in b["gaps"]], ["2026-11-04"])
            self.assertIsNone(b["difference_cents"])
            self.assertFalse(b["lines"])

    def test_never_extrapolate_past_last_batch(self):
        a = analyze(self.classic, "S01", START, END, "2026-11-17", "cash_net")
        self.assertEqual(a["current"]["cents"], 17000)
        self.assertIsNone(a["basis"]["order_cents"])
        self.assertIsNone(a["basis"]["difference_cents"])
        self.assertEqual(a["basis"]["gaps"][0]["day"], "2026-11-16")

    def test_no_orders_and_refund_only_week(self):
        a = analyze(self.classic, "S01", END, CUTOFF, CUTOFF, "cash_net")
        self.assertEqual(a["current"]["cents"], -5000)
        self.assertEqual([r["cents"] for r in a["effects"]], [-20000, 0, -2000])
        b = analyze(self.classic, "S02", END, CUTOFF, CUTOFF, "cash_net")
        self.assertIsNone(b["avg_cents"])
        self.assertIsNone(b["change_percent"])
        self.assertEqual(b["delta_cents"], 0)
        self.assertEqual([r["cents"] for r in b["effects"]], [0, 0, 0])

    def test_fractional_cent_split(self):
        # 3 -> 1 orders, 100/3 cents per order. Volume rounds to -67 cents.
        rows = _effects(
            dict(paid_cents=41, orders=1, refund_cents=3),
            dict(paid_cents=100, orders=3, refund_cents=9),
            -53,
            "order_net",
        )
        self.assertEqual([r["cents"] for r in rows], [-67, 8, 6])

    def test_invalid_parameters(self):
        for store, start, end, cutoff, metric in (
            ("S12", START, END, CUTOFF, "paid"),
            ("S01", START, END, CUTOFF, "profit"),
            ("S01", START, END, START, "cash_net"),
            ("S01", START, END, "2028-02-03", "cash_net"),
        ):
            with self.assertRaises(ValueError):
                analyze(self.classic, store, start, end, cutoff, metric)


if __name__ == "__main__":
    unittest.main()
