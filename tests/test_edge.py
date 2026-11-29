"""Edge-case tests: adversarial and boundary inputs across all modules."""

import datetime
import sqlite3

from moneyclone.core.budgets import Budgets
from moneyclone.core.bills import Bills
from moneyclone.core.db import connect
from moneyclone.core.importers import (
    parse_qif, parse_ofx, parse_csv, _money_to_cents, ImportError_,
)
from moneyclone.core.investments import Investments
from moneyclone.core.loans import Loans, monthly_payment
from moneyclone.core.repository import Repository
from moneyclone.core.reports import Reports
from tests.harness import ArgentTestCase


class TestEdgeMoney(ArgentTestCase):
    def test_extremes(self):
        self.assertEqual(_money_to_cents("0"), 0)
        self.assertEqual(_money_to_cents("0.00"), 0)
        self.assertEqual(_money_to_cents("-0.00"), 0)
        self.assertEqual(_money_to_cents(".50"), 50)
        self.assertEqual(_money_to_cents("-.50"), -50)
        self.assertEqual(_money_to_cents("  R 0.00  "), 0)
        self.assertEqual(_money_to_cents("999999999999.99"), 99999999999999)
        self.assertEqual(_money_to_cents("-ZAR1,234.56"), -123456)
        with self.assertRaises(ImportError_):
            _money_to_cents("")
        with self.assertRaises(ImportError_):
            _money_to_cents("R")
        with self.assertRaises(ImportError_):
            _money_to_cents("1.2.3")


class TestEdgeDates(ArgentTestCase):
    def test_invalid_dates_rejected(self):
        from moneyclone.core.importers import _parse_date
        for bad in ("0/0/2026", "32/1/2026", "1/32/2026", "2026-13-01",
                    "2026-02-30", "", "   "):
            with self.assertRaises(ImportError_, msg=bad):
                _parse_date(bad, "dmy")

    def test_two_digit_century(self):
        from moneyclone.core.importers import _parse_date
        self.assertEqual(_parse_date("1/1/26", "dmy"), "2026-01-01")
        self.assertEqual(_parse_date("31/12/99", "dmy"), "2099-12-31")

    def test_date_rollover_formats(self):
        from moneyclone.core.importers import _parse_date
        # separators: - / . '
        self.assertEqual(_parse_date("2026/01/05"), "2026-01-05")
        self.assertEqual(_parse_date("2026.01.05"), "2026-01-05")


class TestEdgeQIF(ArgentTestCase):
    def test_record_missing_date_dropped(self):
        # regression: a T with no D was appended and crashed import (KeyError)
        qif = "!Type:Bank\nT-25.00\nPShop\n^\nD5/1/2026\nPOk\nT-10.00\n^\n"
        rows = parse_qif(qif, "dmy")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["payee"], "Ok")

    def test_record_missing_amount_dropped(self):
        qif = "!Type:Bank\nD5/1/2026\nPShop\n^\n"
        self.assertEqual(parse_qif(qif, "dmy"), [])

    def test_empty_and_header_only(self):
        self.assertEqual(parse_qif("", "dmy"), [])
        self.assertEqual(parse_qif("!Option:D\n!ClearAutoSwitch\n", "dmy"), [])

    def test_long_line_and_unicode(self):
        payee = "Café " + "x" * 500
        rows = parse_qif(f"!Type:Bank\nD5/1/2026\nT-1.00\nP{payee}\n^\n", "dmy")
        self.assertEqual(rows[0]["payee"], payee)


class TestEdgeOFX(ArgentTestCase):
    def test_missing_amount_raises(self):
        with self.assertRaises(ImportError_):
            parse_ofx("<STMTTRN><DTPOSTED>20261105<NAME>X</STMTTRN>")

    def test_bad_date_raises(self):
        with self.assertRaises(ImportError_):
            parse_ofx("<STMTTRN><DTPOSTED>notadate<TRNAMT>1.00</STMTTRN>")

    def test_timezone_suffix(self):
        rows = parse_ofx(
            "<STMTTRN><DTPOSTED>20261105120000.000[-2:GMT+2]<TRNAMT>-10.50"
            "<NAME>Cafe</STMTTRN>")
        self.assertEqual(rows[0]["date"], "2026-11-05")
        self.assertEqual(rows[0]["amount_cents"], -1050)


class TestEdgeCSV(ArgentTestCase):
    def test_short_rows(self):
        csv_text = "Date,Amount\n5/1/2026,-25.00\n,only-one-col\n"
        with self.assertRaises(ImportError_):
            parse_csv(csv_text, {"date": 0, "amount": 1}, True, ",", "dmy")

    def test_row_with_blank_amount_cell(self):
        # blank amount, no debit/credit mapped -> treated as 0
        csv_text = "Date,Amount\n5/1/2026,\n"
        rows = parse_csv(csv_text, {"date": 0, "amount": 1}, True, ",", "dmy")
        self.assertEqual(rows[0]["amount_cents"], 0)

    def test_semicolon_sniff(self):
        csv_text = "Date;Amount\n5/1/2026;-25.00\n"
        rows = parse_csv(csv_text, {"date": 0, "amount": 1}, True, ";", "dmy")
        self.assertEqual(rows[0]["amount_cents"], -2500)


class TestEdgeRepository(ArgentTestCase):
    def setUp(self):
        super().setUp()
        self.repo = Repository(self.conn)
        self.acct = self.repo.add_account("A", "checking", 0)

    def test_invalid_date_rejected(self):
        # a bad date would poison every report (string-compare queries)
        for bad in ("2026-13-25", "not-a-date", "2026-2-30", ""):
            with self.assertRaises(ValueError):
                self.repo.add_transaction(self.acct, bad, "X", -100, None)

    def test_invalid_status_rejected(self):
        with self.assertRaises(ValueError):
            self.repo.add_transaction(self.acct, "2026-01-01", "X", -100,
                                      None, status="z")

    def test_float_amount_rejected(self):
        with self.assertRaises(ValueError):
            self.repo.add_transaction(self.acct, "2026-01-01", "X", -100.5, None)

    def test_empty_and_duplicate_account_names(self):
        with self.assertRaises(ValueError):
            self.repo.add_account("   ", "checking")
        with self.assertRaises(ValueError):
            self.repo.add_account("A", "savings")  # duplicate

    def test_whitespace_payee_normalized(self):
        food = self.cat_id("Groceries")
        self.repo.add_transaction(self.acct, "2026-01-01", "  Spar  ",
                                  -100, food)
        row = self.conn.execute(
            "SELECT payee_text FROM transactions").fetchone()
        self.assertEqual(row["payee_text"], "Spar")

    def test_zero_amount_transaction_allowed(self):
        self.repo.add_transaction(self.acct, "2026-01-01", "X", 0, None)
        self.assertEqual(self.repo.account_balance(self.acct), 0)

    def test_identical_legitimate_rows_dedup_limitation(self):
        # two identical coffees on one statement: second is skipped by the
        # import dedup (same date/payee/amount). Documented limitation.
        row = {"date": "2026-01-05", "payee": "Coffee", "amount_cents": -2800,
               "memo": "", "category": "", "status": "c"}
        r = self.repo.import_transactions(self.acct, [row, dict(row)])
        self.assertEqual(r, {"imported": 1, "skipped": 1})


class TestEdgeBudgets(ArgentTestCase):
    def setUp(self):
        super().setUp()
        self.b = Budgets(self.conn)

    def test_invalid_month_rejected(self):
        food = self.cat_id("Groceries")
        for bad in ("2026-13", "2026-1", "26-01", "202601", "garbage", ""):
            with self.assertRaises(ValueError, msg=bad):
                self.b.set_budget(food, bad, 1000)
        with self.assertRaises(ValueError):
            self.b.copy_budget("2026-13", "2026-01")

    def test_copy_to_self_is_noop(self):
        food = self.cat_id("Groceries")
        self.b.set_budget(food, "2026-01", 5000)
        self.b.copy_budget("2026-01", "2026-01")
        row = self.conn.execute(
            "SELECT amount_cents FROM budgets WHERE category_id=?", (food,)
        ).fetchone()
        self.assertEqual(row["amount_cents"], 5000)

    def test_budget_on_parent_category_hidden(self):
        # budgets set on a parent are stored but never shown (leaf-only view)
        food = self.cat_id("Food")
        self.b.set_budget(food, "2026-01", 5000)
        names = [r["name"] for r in self.b.budget_rows("2026-01")]
        self.assertNotIn("Food", names)


class TestEdgeLoans(ArgentTestCase):
    def setUp(self):
        super().setUp()
        self.loans = Loans(self.conn)

    def test_add_loan_validation(self):
        for bad in (
            {"name": "", "p": 1000, "r": 0.1, "t": 12, "d": "2026-01-01"},
            {"name": "L", "p": 0, "r": 0.1, "t": 12, "d": "2026-01-01"},
            {"name": "L", "p": 1000, "r": -0.1, "t": 12, "d": "2026-01-01"},
            {"name": "L", "p": 1000, "r": 0.1, "t": 0, "d": "2026-01-01"},
            {"name": "L", "p": 1000, "r": 0.1, "t": 12, "d": "not-a-date"},
        ):
            with self.assertRaises(ValueError, msg=bad["name"] or bad["d"]):
                self.loans.add_loan(bad["name"], bad["p"], bad["r"],
                                    bad["t"], bad["d"])

    def test_overpayment_pays_off_exactly(self):
        loan = self.loans.add_loan("L", 100000, 0.10, 12, "2026-01-01")
        n = self.loans.record_payment(loan, "2026-01-01",
                                      5000, 10_000_000)  # absurd extra
        self.assertEqual(n, 1)
        self.assertEqual(self.loans.balance(loan), 0)
        self.assertEqual(self.loans.schedule(loan), [])  # nothing left
        with self.assertRaises(ValueError):  # already paid off
            self.loans.record_payment(loan, "2026-02-01", 1000, 0)

    def test_zero_rate_schedule_exact(self):
        loan = self.loans.add_loan("L", 100000, 0.0, 10, "2026-01-01")
        sched = self.loans.schedule(loan)
        self.assertEqual(len(sched), 10)
        self.assertEqual(sum(r["interest"] for r in sched), 0)
        self.assertEqual(sched[-1]["balance"], 0)

    def test_single_payment_loan(self):
        loan = self.loans.add_loan("L", 100000, 0.0, 1, "2026-01-01")
        sched = self.loans.schedule(loan)
        self.assertEqual(len(sched), 1)
        self.assertEqual(sched[0]["principal"], 100000)

    def test_paying_twice_same_month_charges_interest_twice(self):
        # documented behaviour: interest accrues per recorded payment
        loan = self.loans.add_loan("L", 120000, 0.12, 12, "2026-01-01")
        self.loans.record_payment(loan, "2026-01-15", 11000, 0)
        self.loans.record_payment(loan, "2026-01-20", 11000, 0)
        paid = self.loans.payments(loan)
        # 1% of balance each time: 1200 then 1% of 110200 = 1102
        self.assertEqual(sum(p["interest_cents"] for p in paid), 1200 + 1102)
        self.assertEqual(self.loans.balance(loan),
                         120000 - (22000 - 1200 - 1102))


class TestEdgeBills(ArgentTestCase):
    def setUp(self):
        super().setUp()
        self.bills = Bills(self.conn)

    def _bill(self, day=5, kind="bill", amount=1000, name="B"):
        import sqlite3
        self.conn.execute("INSERT INTO accounts (name, type) VALUES ('C', 'checking')")
        acct = self.conn.execute("SELECT id FROM accounts").fetchone()["id"]
        bid = self.bills.add_bill(name, kind, "P", amount, day, acct, None)
        return bid, acct

    def test_add_bill_validation(self):
        with self.assertRaises(ValueError):
            self.bills.add_bill("  ", "bill", "P", 100, 5, None, None)
        with self.assertRaises(ValueError):
            self.bills.add_bill("B", "bill", "P", -100, 5, None, None)
        with self.assertRaises(ValueError):
            self.bills.add_bill("B", "bill", "P", 100, 0, None, None)

    def test_post_without_account_raises(self):
        bid = self.bills.add_bill("B", "bill", "P", 100, 5, None, None)
        with self.assertRaises(ValueError):
            self.bills.post(bid, datetime.date(2026, 1, 5))

    def test_upcoming_zero_window_includes_due_today(self):
        bid, acct = self._bill(day=20)
        rows = self.bills.upcoming(within_days=0, today=datetime.date(2026, 6, 20))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["days_away"], 0)

    def test_upcoming_zero_window_excludes_tomorrow(self):
        bid, acct = self._bill(day=21)
        rows = self.bills.upcoming(within_days=0, today=datetime.date(2026, 6, 20))
        self.assertEqual(rows, [])

    def test_last_posted_in_future(self):
        bid, acct = self._bill(day=5)
        self.conn.execute("UPDATE bills SET last_posted='2026-12-05' WHERE id=?",
                          (bid,))
        b = self.conn.execute("SELECT * FROM bills WHERE id=?", (bid,)).fetchone()
        due = self.bills.next_due(b, datetime.date(2026, 6, 20))
        self.assertEqual(due, datetime.date(2027, 1, 5))

    def test_skip_never_active_bill(self):
        bid, acct = self._bill(day=5)
        self.bills.set_active(bid, False)
        self.assertEqual(self.bills.upcoming(45, datetime.date(2026, 6, 1)), [])


class TestEdgeInvestments(ArgentTestCase):
    def setUp(self):
        super().setUp()
        self.repo = Repository(self.conn)
        self.inv = Investments(self.conn)
        self.acct = self.repo.add_account("B", "investment", 0)

    def test_empty_symbol_rejected(self):
        with self.assertRaises(ValueError):
            self.inv.add_security("   ")

    def test_sell_more_than_held(self):
        sec = self.inv.add_security("X")
        self.inv.buy(self.acct, sec, "2026-01-01", 5, 1000)
        self.inv.sell(self.acct, sec, "2026-01-02", 8, 1000)  # oversell
        h = self.inv.holdings()[0]
        self.assertAlmostEqual(h["units"], -3)  # tracked, no crash
        # realised only on the 5 covered units
        self.assertEqual(h["realized"], 0)

    def test_fractional_units_and_zero_price(self):
        sec = self.inv.add_security("X")
        self.inv.buy(self.acct, sec, "2026-01-01", 0.5, 1234)
        self.inv.record_price(sec, "2026-01-01", 0)
        h = self.inv.holdings()[0]
        self.assertEqual(h["market_value"], 0)
        self.assertEqual(h["unrealized"], -617)

    def test_dividend_without_holdings(self):
        sec = self.inv.add_security("X")
        self.inv.dividend(self.acct, sec, "2026-01-01", 500)
        h = self.inv.holdings()[0]
        self.assertAlmostEqual(h["units"], 0)
        self.assertEqual(h["income"], 500)

    def test_holdings_empty(self):
        self.assertEqual(self.inv.holdings(), [])
        self.assertEqual(self.inv.portfolio_total(),
                         {"market_value": 0, "cost": 0, "unrealized": 0,
                          "realized": 0, "income": 0, "priced": False})


class TestEdgeReports(ArgentTestCase):
    def setUp(self):
        super().setUp()
        self.repo = Repository(self.conn)
        self.reports = Reports(self.conn)
        self.acct = self.repo.add_account("A", "checking", 0)

    def test_series_of_one_month(self):
        series = self.reports.net_worth_series(1, end_date="2026-01-31")
        self.assertEqual(len(series), 1)
        self.assertEqual(series[0]["month"], "2026-01")

    def test_inverted_range_is_empty(self):
        rows = self.reports.spending_by_category("2026-02-01", "2026-01-01")
        self.assertEqual([dict(r) for r in rows], [])

    def test_empty_year_cash_flow_zeroes(self):
        months = self.reports.cash_flow(1999)
        self.assertEqual(len(months), 12)
        self.assertTrue(all(m["income"] == 0 and m["expenses"] == 0
                            for m in months))

    def test_no_accounts_net_worth(self):
        self.assertEqual(self.repo.net_worth(), 0)

    def test_migration_idempotent_on_reconnect(self):
        # close and reopen: connect() must be safe on a migrated file
        import os
        self.conn.close()
        conn2 = connect(self.db_path)
        conn2.execute("INSERT INTO accounts (name, type) VALUES ('Z2', 'investment')")
        conn2.commit()
        conn2.close()


class TestEdgeDB(ArgentTestCase):
    def test_connect_twice_idempotent(self):
        import os
        self.conn.close()
        c2 = connect(self.db_path)
        n = c2.execute("SELECT COUNT(*) AS n FROM categories").fetchone()["n"]
        c2.close()
        self.assertGreater(n, 10)
