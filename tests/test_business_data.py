"""Verify synthetic data against the legacy ledger without activating an API."""

import unittest
from contextlib import closing
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from app.business_data import END, START, STORES, ensure_business
from app.insights import DEMO_START, ensure_demo


class BusinessDataTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.demo = ensure_demo(cls.root, "demo")
        cls.original = cls.demo.read_bytes()
        cls.path = ensure_business(cls.root)
        cls.db = duckdb.connect(str(cls.path), read_only=True)
        cls.addClassCleanup(cls.db.close)

    def test_file_reuse_preserves_old_ledger(self):
        self.assertNotEqual(self.demo, self.path)
        stamp = self.path.stat().st_mtime_ns
        self.assertEqual(ensure_business(self.root), self.path)
        self.assertEqual(self.path.stat().st_mtime_ns, stamp)
        self.assertEqual(self.demo.read_bytes(), self.original)

    def test_preserves_all_legacy_rows(self):
        with closing(duckdb.connect(str(self.demo), read_only=True)) as old:
            for table in ("events", "batches"):
                expected = old.execute(f"SELECT * FROM {table} ORDER BY ALL").fetchall()
                actual = self.db.execute(
                    f"""SELECT * FROM {table}
                    WHERE day >= ? AND store IN ('S01','S02','S03') ORDER BY ALL""",
                    [DEMO_START],
                ).fetchall()
                self.assertEqual(actual, expected)

    def test_store_day_coverage_and_zero_order_day(self):
        self.assertEqual((START, END), (date(2026, 6, 8), date(2026, 12, 7)))
        coverage = self.db.execute("""SELECT store, count(DISTINCT day), count(*),
            min(day), max(day), count(*) FILTER(WHERE issue<>'') FROM batches
            GROUP BY store ORDER BY store""").fetchall()
        self.assertEqual(
            coverage, [(f"S{i:02d}", 182, 364, START, date(2026, 12, 6), 0) for i in range(1, 6)]
        )
        self.assertEqual(
            self.db.execute("""
            SELECT count(*) FROM (SELECT store,day,kind FROM events EXCEPT SELECT store,day,kind FROM batches)
            """).fetchone()[0],
            0,
        )
        self.assertEqual(
            self.db.execute("""
            SELECT count(*) FROM events
            WHERE store='S05' AND day='2026-09-08' AND kind='payments'
            """).fetchone()[0],
            0,
        )
        rent, labor, delivery = self.db.execute("""
            SELECT rent_cents,labor_cents,delivery_cents FROM expenses
            WHERE store='S05' AND day='2026-09-08'""").fetchone()
        self.assertTrue(rent > 0 and labor > 0 and delivery == 0)

    def test_item_lines_and_payment_identity(self):
        self.assertEqual(
            self.db.execute("""
            SELECT count(*) FROM items i LEFT JOIN products p USING(sku)
            WHERE p.sku IS NULL OR i.qty < 1 OR i.discount_cents<0
            OR i.paid_cents <> i.qty * p.list_cents - i.discount_cents
            OR i.cost_cents <> i.qty * p.unit_cost_cents OR i.paid_cents <= 0
        """).fetchone()[0],
            0,
        )
        self.assertEqual(
            self.db.execute("""
            WITH sold AS (
              SELECT store,order_id,sum(paid_cents) AS paid FROM items GROUP BY store,order_id
            ), collected AS (SELECT * FROM events WHERE kind='payments')
            SELECT count(*) FROM sold FULL JOIN collected USING(store,order_id)
            WHERE paid IS DISTINCT FROM cents
        """).fetchone()[0],
            0,
        )
        count, multiple, discount = self.db.execute("""
            SELECT count(*), count(*) FILTER(WHERE qty>1), count(*) FILTER(WHERE discount_cents>0)
            FROM items""").fetchone()
        self.assertGreater(count, 0)
        self.assertGreater(multiple, 0)
        self.assertGreater(discount, 0)

    def test_refund_link_and_inventory_decision(self):
        invalid, restock, partial = self.db.execute("""
            WITH sold AS (
              SELECT store,order_id,sum(paid_cents) AS paid,sum(cost_cents) AS sale_cost
              FROM items GROUP BY store,order_id
            ), refunds AS (SELECT * FROM events WHERE kind='refunds')
            SELECT count(*) FILTER(WHERE sale_cost IS NULL OR event_id IS NULL
              OR r.cents <= 0 OR r.cents > paid OR restocked IS DISTINCT FROM (r.cents=paid)
              OR reversal_cents IS DISTINCT FROM (CASE WHEN restocked THEN sale_cost ELSE 0 END)),
              count(*) FILTER(WHERE restocked),count(*) FILTER(WHERE NOT restocked)
            FROM refunds r FULL JOIN refund_costs c ON r.store=c.store AND r.id=c.event_id
            LEFT JOIN sold s ON s.store=r.store AND s.order_id=r.order_id
        """).fetchone()
        self.assertEqual(invalid, 0)
        self.assertGreater(restock, 0)
        self.assertGreater(partial, 0)
        self.assertEqual(
            self.db.execute("""
            SELECT count(*) FROM events r JOIN events p USING(store, order_id)
            WHERE r.kind='refunds' AND p.kind='payments' AND r.day<p.day
            """).fetchone()[0],
            0,
        )
        self.assertEqual(
            self.db.execute("""
            SELECT count(*) FROM (
              SELECT store, order_id FROM events WHERE kind='refunds'
              GROUP BY store,order_id HAVING count(*)>1
            )""").fetchone()[0],
            0,
        )

    def test_monthly_rent_including_rounding_and_prorated_months(self):
        rows = self.db.execute("""
            SELECT store,month(day),sum(rent_cents),max(monthly_rent_cents),min(monthly_rent_cents)
            FROM expenses GROUP BY store,month(day) ORDER BY ALL
        """).fetchall()
        self.assertEqual(len(rows), 5 * 7)
        for sid, month, total, rent, low in rows:
            self.assertEqual(rent, low)
            self.assertEqual(rent, STORES[sid][3])
            expected = {6: rent - (rent * 7 + 15) // 30, 12: (rent * 6 + 15) // 31}.get(month, rent)
            self.assertEqual(total, expected, (sid, month))
        self.assertEqual(
            self.db.execute("""
            SELECT sum(rent_cents) FROM expenses WHERE store='S01'
             AND day BETWEEN '2026-11-23' AND '2026-11-29'
        """).fetchone()[0],
            70000,
        )

    def test_expenses_have_one_row_per_store_day(self):
        self.assertEqual(self.db.execute("SELECT count(*) FROM expenses").fetchone()[0], 910)
        self.assertEqual(
            self.db.execute("""
            SELECT count(*) FROM (
              SELECT DISTINCT store,day FROM batches EXCEPT SELECT store,day FROM expenses
            )""").fetchone()[0],
            0,
        )
        self.assertEqual(
            self.db.execute("""
            SELECT count(*) FROM expenses WHERE rent_cents <= 0 OR labor_cents < 0
                OR utilities_cents < 0 OR marketing_cents < 0 OR platform_cents < 0
                OR delivery_cents < 0
        """).fetchone()[0],
            0,
        )

    def test_regeneration_is_deterministic(self):
        copy = ensure_business(self.root / "another")
        with closing(duckdb.connect(str(copy), read_only=True)) as rebuilt:
            for table in ("products", "events", "batches", "items", "expenses", "refund_costs"):
                query = f"SELECT * FROM {table} ORDER BY ALL"
                self.assertEqual(
                    self.db.execute(query).fetchall(), rebuilt.execute(query).fetchall(), table
                )


if __name__ == "__main__":
    unittest.main()
