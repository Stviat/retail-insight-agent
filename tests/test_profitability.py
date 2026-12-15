"""Small order cohorts that distinguish discounts, cross-week refunds and restocking."""

import json
import shutil
import unittest
from calendar import monthrange
from contextlib import closing
from copy import deepcopy
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from app.business_data import ensure_business
from app.profitability import _prorate, profit, simulate

WEEK = ("2026-11-23", "2026-11-30", "2026-12-07")


def fixture(db):
    db.execute("""
        CREATE TABLE stores AS SELECT 'S01' store UNION ALL SELECT 'S02';
        CREATE TABLE batches AS
          SELECT store, d::DATE AS day, kind, '' AS issue FROM stores
          CROSS JOIN generate_series('2026-11-16'::DATE,'2026-12-06'::DATE,INTERVAL '1 day') t(d)
          CROSS JOIN (VALUES ('payments'),('refunds')) t2(kind);

        CREATE TABLE events (store VARCHAR, day DATE, kind VARCHAR, id VARCHAR,
                            order_id VARCHAR, cents BIGINT);
        INSERT INTO events VALUES
            ('S01','2026-11-20','payments','P','P',10000),
            ('S01','2026-11-23','payments','A','A',20000),
            ('S01','2026-11-24','payments','B','B',10000),
            ('S01','2026-11-25','refunds','R1','P',3000),
            ('S01','2026-11-27','refunds','R2','B',10000),
            ('S01','2026-11-30','refunds','R3','A',3000),
            ('S01','2026-12-03','refunds','R4','A',2000),
            ('S02','2026-11-23','payments','A','A',10000),
            ('S02','2026-11-30','refunds','R3','A',10000);

        CREATE TABLE products(sku VARCHAR, name VARCHAR, category VARCHAR, list_cents BIGINT, unit_cost_cents BIGINT);
        INSERT INTO products VALUES ('x','X','I',7200,3000),('y','Y','I',6000,2500),('z','Z','II',10000,5000);
        CREATE TABLE items(store VARCHAR, order_id VARCHAR, sku VARCHAR, qty INT,
                          discount_cents BIGINT,paid_cents BIGINT,cost_cents BIGINT);
        INSERT INTO items VALUES
            ('S01','P','z',1,0,10000,5000),
            ('S01','A','x',2,400,14000,6000),
            ('S01','A','y',1,0,6000,2500),
            ('S01','B','z',1,0,10000,5000),
            ('S02','A','z',1,0,10000,5000);
        CREATE TABLE refund_costs(store VARCHAR,event_id VARCHAR,restocked BOOLEAN,reversal_cents BIGINT);
        INSERT INTO refund_costs VALUES
            ('S01','R1',false,0), ('S01','R2',true,5000),
            ('S01','R3',false,0), ('S01','R4',false,0), ('S02','R3',true,5000);

        CREATE TABLE expenses AS
          SELECT store, d::DATE AS day, 30000 AS monthly_rent_cents, 1000 AS rent_cents,
                 1000 AS labor_cents, 100 AS utilities_cents, 200 AS marketing_cents,
                 100 AS platform_cents, 100 AS delivery_cents
          FROM stores CROSS JOIN
            generate_series('2026-11-16'::DATE,'2026-11-29'::DATE,INTERVAL '1 day') t(d)
    """)


class ProfitabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.book = Path(tmp.name) / "book.duckdb"
        with closing(duckdb.connect(str(cls.book))) as db:
            fixture(db)
        cls.result = profit(cls.book, "S01", *WEEK)
        cls.sheet = cls.result["current"]

    def test_balance_from_order_cohort(self):
        s = self.sheet
        self.assertTrue(s["complete"])
        self.assertEqual(
            (s["paid_cents"], s["refund_cents"], s["net_cents"]), (30000, 15000, 15000)
        )
        self.assertEqual((s["orders"], sum(p["discount_cents"] for p in s["products"])), (2, 400))
        self.assertEqual([r["event_id"] for r in s["returns"]], ["R2", "R3", "R4"])
        self.assertEqual(
            (s["cost_before_cents"], s["reversal_cents"], s["cogs_cents"]), (13500, 5000, 8500)
        )
        self.assertEqual(
            (s["gross_cents"], s["expenses_cents"], s["balance_cents"]), (6500, 17500, -11000)
        )
        self.assertEqual(len(s["daily"]), 7)
        prev = self.result["previous"]
        self.assertEqual(
            (prev["end"], prev["cutoff"], prev["net_cents"]), ("2026-11-23", "2026-11-30", 7000)
        )
        self.assertEqual(self.result["delta_cents"], 4500)
        json.dumps(self.result, allow_nan=False)

    def test_store_keys_and_cutoffs(self):
        other = profit(self.book, "S02", *WEEK)["current"]
        self.assertEqual((other["net_cents"], other["cogs_cents"], other["gross_cents"]), (0, 0, 0))
        r = profit(self.book, "S01", *WEEK[:2], "2026-11-30")["current"]
        self.assertEqual((r["net_cents"], r["cogs_cents"]), (20000, 8500))
        self.assertEqual([t["event_id"] for t in r["returns"]], ["R2"])

    def test_zero_orders_still_incurs_costs(self):
        r = profit(self.book, "S01", "2026-11-16", "2026-11-17", "2026-11-17")
        self.assertTrue(r["current"]["complete"])
        self.assertEqual(r["current"]["balance_cents"], -2500)
        self.assertIsNone(r["previous"])
        self.assertIsNone(r["delta_cents"])
        self.assertIsNone(simulate(r["current"], staff_yuan=100)["break_even_daily_cents"])

    def test_bad_input(self):
        for store, dates in [
            ("unknown", WEEK),
            ("S01", (WEEK[1], WEEK[0], WEEK[2])),
            ("S01", (WEEK[0], WEEK[1], WEEK[0])),
            ("S01", ("2026-04-31", WEEK[1], WEEK[2])),
            ("S01", ("2022-01-01", WEEK[1], WEEK[2])),
        ]:
            with self.subTest(store=store, dates=dates), self.assertRaises(ValueError):
                profit(self.book, store, *dates)

    def test_missing_data_never_reported_as_zero(self):
        for sql in [
            "DELETE FROM items WHERE order_id='B'",
            "DELETE FROM expenses WHERE store='S01' AND day='2026-11-28'",
            "UPDATE expenses SET labor_cents=NULL",
            "DELETE FROM products WHERE sku='y'",
            "DELETE FROM refund_costs WHERE store='S01' AND event_id='R3'",
            "UPDATE refund_costs SET reversal_cents=100 WHERE event_id='R4'",
            "UPDATE refund_costs SET reversal_cents=6000 WHERE event_id='R2'",
            "INSERT INTO refund_costs VALUES ('S01','R4',false,0)",
            "UPDATE batches SET issue='缺批' WHERE day='2026-12-02' AND kind='refunds'",
            "DROP TABLE items",
        ]:
            with self.subTest(sql=sql):
                path = self.book.with_name("partial.duckdb")
                shutil.copyfile(self.book, path)
                with closing(duckdb.connect(str(path))) as db:
                    db.execute(sql)
                missing = profit(path, "S01", *WEEK)
                s = missing["current"]
                self.assertFalse(s["complete"])
                self.assertTrue(s["gaps"])
                self.assertIsNone(s["balance_cents"])
                self.assertIsNone(missing["delta_cents"])
                with self.assertRaises(ValueError):
                    simulate(s)

    def test_rent_and_staff(self):
        s = self.sheet
        original = deepcopy(s)
        self.assertEqual(simulate(s)["delta_cents"], 0)
        r = simulate(s, rent_yuan=150, staff_yuan=300)
        self.assertEqual(r["monthly_saving_cents"], 15000)
        self.assertEqual(r["rent_cents"], 3500)
        self.assertEqual(r["staff_cents"], 7000)
        self.assertEqual(r["delta_cents"], -3500)
        # Contribution = 6500 - 700 - 700 = 5100 cents from 30000 paid cents.
        self.assertEqual(r["break_even_daily_cents"], 5883)
        self.assertEqual(original, s)

    def test_new_five_store_ledger(self):
        book = ensure_business(self.book.parent / "stores")
        observed = []
        for store in ("S01", "S02", "S03", "S04", "S05"):
            period = profit(book, store, *WEEK)
            s = period["current"]
            self.assertTrue(s["complete"], s["gaps"])
            self.assertEqual(sum(x["paid_cents"] for x in s["products"]), s["paid_cents"])
            self.assertEqual(sum(x["cents"] for x in s["returns"]), s["refund_cents"])
            self.assertEqual(
                s["balance_cents"], s["net_cents"] - s["cogs_cents"] - s["expenses_cents"]
            )
            self.assertEqual(simulate(s)["delta_cents"], 0)
            observed.append(s["balance_cents"])
        self.assertEqual(observed, [49354, 247123, 128269, -23984, 104757])
        first = profit(book, "S01", *WEEK)["current"]
        self.assertEqual(simulate(first, rent_yuan=2500)["balance_cents"], 61020)
        self.assertEqual(simulate(first, ticket_pct=10, orders_pct=-5)["balance_cents"], 62370)
        self.assertEqual(simulate(first, staff_yuan=3000)["break_even_daily_cents"], 27429)
        full = profit(book, "S01", "2026-06-08", "2026-12-07", "2026-12-07")
        self.assertIsNone(full["previous"])
        self.assertEqual(len(full["current"]["daily"]), 182)
        self.assertEqual(simulate(full["current"], rent_yuan=3000)["delta_cents"], 0)

    def test_compound_and_bounds(self):
        r = simulate(self.sheet, ticket_pct=10, orders_pct=-5)
        self.assertEqual(r["paid_cents"], 31350)
        self.assertEqual(r["refund_cents"], 15675)
        self.assertEqual(r["cogs_cents"], 8883)
        self.assertEqual(r["delivery_cents"], 665)
        self.assertEqual(simulate(self.sheet, ticket_pct=12)["delivery_cents"], 700)
        self.assertEqual(r["gross_cents"], 6792)
        self.assertEqual(r["balance_cents"], r["gross_cents"] - r["expenses_cents"])
        self.assertEqual(simulate(self.sheet, orders_pct=-100)["balance_cents"], -16100)
        for kwargs in (
            dict(ticket_pct=-101),
            dict(orders_pct=501),
            dict(staff_yuan=True),
            dict(ticket_pct=float("nan")),
            dict(orders_pct=float("inf")),
            dict(rent_yuan="12.345"),
            dict(staff_yuan=-2),
            dict(rent_yuan=1000001),
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                simulate(self.sheet, **kwargs)

    def test_calendar_rent_conserves_cents(self):
        for y, m in ((2024, 2), (2026, 2), (2026, 11), (2026, 12)):
            days = monthrange(y, m)[1]
            for cents in (1, 15151, 300000):
                self.assertEqual(
                    sum(_prorate(cents, date(y, m, i + 1)) for i in range(days)), cents
                )


if __name__ == "__main__":
    unittest.main()
