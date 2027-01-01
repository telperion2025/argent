# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Edge-case tests: adversarial and boundary inputs across all modules."""

import datetime
import os
import sqlite3

from argent.core.budgets import Budgets
from argent.core.bills import Bills
from argent.core.db import connect
from argent.core.importers import (
    parse_qif, parse_ofx, parse_csv, _money_to_cents, ImportError_,
)
from argent.core.investments import Investments
from argent.core.loans import Loans, monthly_payment
from argent.core.repository import Repository
from argent.core.reports import Reports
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
        from argent.core.importers import _parse_date
        for bad in ("0/0/2026", "32/1/2026", "1/32/2026", "2026-13-01",
                    "2026-02-30", "", "   "):
            with self.assertRaises(ImportError_, msg=bad):
                _parse_date(bad, "dmy")

    def test_two_digit_century(self):
        from argent.core.importers import _parse_date
        self.assertEqual(_parse_date("1/1/26", "dmy"), "2026-01-01")
        self.assertEqual(_parse_date("31/12/99", "dmy"), "2099-12-31")

    def test_date_rollover_formats(self):
        from argent.core.importers import _parse_date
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

    def test_known_limitation_import_dedup_identical_rows(self):
        # KNOWN DEFECT (by design for now): two legitimately identical
        # same-day transactions (two identical coffees) — the second is
        # skipped by the import dedup. If this is ever fixed, delete this
        # test and assert both rows import.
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

    def test_known_limitation_double_interest_same_month(self):
        # KNOWN DEFECT (by design for now): interest accrues per recorded
        # payment, so paying twice within a month charges interest twice.
        # If per-calendar-month accrual is added, delete this test.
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

    def test_oversell_rejected(self):
        # fixed V0.11: selling more than held now raises instead of
        # silently producing negative units
        sec = self.inv.add_security("X")
        self.inv.buy(self.acct, sec, "2026-01-01", 5, 1000)
        with self.assertRaises(ValueError):
            self.inv.sell(self.acct, sec, "2026-01-02", 8, 1000)
        h = self.inv.holdings()[0]
        self.assertAlmostEqual(h["units"], 5)  # unchanged

    def test_trade_input_validation(self):
        sec = self.inv.add_security("X")
        for bad in (
            lambda: self.inv.buy(self.acct, sec, "2026-01-01", 0, 1000),
            lambda: self.inv.buy(self.acct, sec, "2026-01-01", -5, 1000),
            lambda: self.inv.buy(self.acct, sec, "2026-01-01", 5, 0),
            lambda: self.inv.buy(self.acct, sec, "2026-01-01", 5, -100),
            lambda: self.inv.buy(self.acct, sec, "2026-01-01", 5, 1000, -50),
            lambda: self.inv.buy(self.acct, sec, "20260115", 5, 1000),
            lambda: self.inv.buy(self.acct, sec, "2026-W03-1", 5, 1000),
            lambda: self.inv.sell(self.acct, sec, "2026-01-01", 1, 1000),
            lambda: self.inv.dividend(self.acct, sec, "2026-01-01", 0),
            lambda: self.inv.dividend(self.acct, sec, "2026-01-01", -5),
            lambda: self.inv.record_price(sec, "not-a-date", 100),
            lambda: self.inv.record_price(sec, "2026-01-01", -100),
        ):
            with self.assertRaises(ValueError):
                bad()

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


class TestV11Fixes(ArgentTestCase):
    """Regressions for the external-review findings fixed in V0.11."""

    def setUp(self):
        super().setUp()
        self.repo = Repository(self.conn)
        self.acct = self.repo.add_account("A", "checking", 0)
        self.other = self.repo.add_account("B", "savings", 0)

    def test_fromisoformat_surprises_rejected(self):
        # date.fromisoformat accepts '20260115' and ISO weeks like '2026-W03-1';
        # both would silently break every LIKE 'YYYY-MM%' report
        for bad in ("20260115", "2026-W03-1", "2026015", "2026-1-05",
                    "2026-01-5", "2026-01-05T00:00"):
            with self.assertRaises(ValueError, msg=bad):
                self.repo.add_transaction(self.acct, bad, "X", -100, None)

    def test_transfer_validates_date_and_accounts(self):
        with self.assertRaises(ValueError):
            self.repo.add_transfer(self.acct, self.other, "2026W115", 500)
        with self.assertRaises(ValueError):
            self.repo.add_transfer(self.acct, self.other, "2026-01-05", 0)
        with self.assertRaises(ValueError):
            self.repo.add_transfer(self.acct, 999, "2026-01-05", 500)
        with self.assertRaises(ValueError):
            self.repo.add_transfer(999, self.other, "2026-01-05", 500)

    def test_clear_reconciled(self):
        t1 = self.repo.add_transaction(self.acct, "2026-01-05", "A", -2500, None)
        self.repo.mark_reconciled([t1])
        self.assertEqual(len(self.repo.unreconciled(self.acct)), 0)
        n = self.repo.clear_reconciled(self.acct)
        self.assertEqual(n, 1)
        self.assertEqual(len(self.repo.unreconciled(self.acct)), 1)
        # only 'r' touched; a 'c' row stays 'c'
        self.repo.set_status(t1, "c")
        self.repo.mark_reconciled([t1])
        self.repo.set_status(
            self.repo.add_transaction(self.acct, "2026-01-06", "B", 100, None),
            "c")
        self.repo.clear_reconciled(self.acct)
        rows = {r["id"]: r["status"] for r in self.repo.unreconciled(self.acct)}
        self.assertEqual(rows[t1], "c")

    def test_net_worth_includes_archived_consistently(self):
        # regression: 'now' excluded archived accounts but the history
        # chart included them (R10,000 vs R60,000 for the same month)
        archived = self.repo.add_account("Old", "checking", 50000)
        self.conn.execute("UPDATE accounts SET archived = 1 WHERE id = ?",
                          (archived,))
        self.conn.commit()
        nw_now = self.repo.net_worth()
        series = Reports(self.conn).net_worth_series(1, end_date="2026-11-28")
        self.assertEqual(nw_now, series[0]["net_worth"])

    def test_backup_and_restore(self):
        # the File > Save Backup Copy flow, tested at the core level
        import sqlite3
        self.repo.add_transaction(self.acct, "2026-01-05", "X", -1234, None)
        backup_path = os.path.join(self._tmp.name, "backup.money")
        dest = sqlite3.connect(backup_path)
        with dest:
            self.conn.backup(dest)
        dest.close()
        restored = connect(backup_path)
        bal = restored.execute(
            "SELECT start_balance_cents FROM accounts WHERE id = ?",
            (self.acct,)).fetchone()["start_balance_cents"]
        n = restored.execute("SELECT COUNT(*) AS n FROM transactions").fetchone()["n"]
        restored.close()
        self.assertEqual(bal, 0)
        self.assertEqual(n, 1)

    def test_bill_post_at_due_date(self):
        # pay_selected now posts at the displayed due date, not today
        b = Bills(self.conn)
        self.conn.execute(
            "INSERT INTO accounts (name, type) VALUES ('C2', 'checking')")
        acct2 = self.conn.execute(
            "SELECT id FROM accounts WHERE name='C2'").fetchone()["id"]
        bid = b.add_bill("Rent", "bill", "L", 5000, 5, acct2, None)
        b.post(bid, when=datetime.date(2026, 6, 5))
        tx = self.conn.execute(
            "SELECT * FROM transactions WHERE account_id = ?", (acct2,)).fetchone()
        self.assertEqual(tx["date"], "2026-06-05")


class TestV12Fixes(ArgentTestCase):
    """Regressions for the second external review (V0.12)."""

    def setUp(self):
        super().setUp()
        self.repo = Repository(self.conn)
        self.acct = self.repo.add_account("A", "checking", 0)
        self.other = self.repo.add_account("B", "savings", 0)

    def test_delete_account_is_a_production_function(self):
        # the UI used to inline this SQL; now both call repo.delete_account
        self.repo.add_transfer(self.acct, self.other, "2026-01-02", 7000)
        Loans(self.conn).add_loan("Car", 100000, 0.10, 60, "2026-01-01",
                                  self.acct)
        Bills(self.conn).add_bill("Rent", "bill", "L", 5000, 1, self.acct, None)
        self.repo.delete_account(self.acct)
        self.assertEqual([a["name"] for a in self.repo.accounts()], ["B"])
        leg = self.conn.execute(
            "SELECT * FROM transactions WHERE account_id = ?", (self.other,)
        ).fetchone()
        # the deposit leg (in B) survives, unlinked
        self.assertEqual(leg["amount_cents"], 7000)
        self.assertIsNone(leg["transfer_pair_id"])
        self.assertIsNone(self.conn.execute(
            "SELECT account_id FROM loans").fetchone()["account_id"])
        self.assertIsNone(self.conn.execute(
            "SELECT account_id FROM bills").fetchone()["account_id"])

    def test_add_account_invalid_type_message(self):
        with self.assertRaises(ValueError) as cm:
            self.repo.add_account("C", "current")
        self.assertIn("type", str(cm.exception))

    def test_update_transaction(self):
        food = self.cat_id("Groceries")
        tx = self.repo.add_transaction(self.acct, "2026-01-05", "Spar",
                                       -2500, food, "old")
        self.repo.update_transaction(tx, "2026-01-06", "Checkers", -3000,
                                    self.cat_id("Dining Out"), "new memo")
        row = self.conn.execute(
            "SELECT * FROM transactions WHERE id = ?", (tx,)).fetchone()
        self.assertEqual(row["date"], "2026-01-06")
        self.assertEqual(row["payee_text"], "Checkers")
        self.assertEqual(row["amount_cents"], -3000)
        self.assertEqual(row["category_id"], self.cat_id("Dining Out"))
        self.assertEqual(row["memo"], "new memo")
        self.assertEqual(self.repo.account_balance(self.acct), -3000)

    def test_update_transaction_validation(self):
        tx = self.repo.add_transaction(self.acct, "2026-01-05", "S", -2500, None)
        with self.assertRaises(ValueError):  # bad date
            self.repo.update_transaction(tx, "20260115", "S", -2500, None)
        with self.assertRaises(ValueError):  # transfer
            out_id, _ = self.repo.add_transfer(self.acct, self.other,
                                                "2026-01-02", 5000)
            self.repo.update_transaction(out_id, "2026-01-02", "S", -5000, None)
        with self.assertRaises(ValueError):  # nonexistent
            self.repo.update_transaction(99999, "2026-01-02", "S", -5000, None)

    def test_import_duplicates_user_controllable(self):
        row = {"date": "2026-01-05", "payee": "Coffee", "amount_cents": -2800,
               "memo": "", "category": "", "status": "c"}
        r = self.repo.import_transactions(self.acct, [row])
        self.assertEqual(r, {"imported": 1, "skipped": 0})
        r = self.repo.import_transactions(self.acct, [row], skip_duplicates=True)
        self.assertEqual(r, {"imported": 0, "skipped": 1})
        r = self.repo.import_transactions(self.acct, [row], skip_duplicates=False)
        self.assertEqual(r, {"imported": 1, "skipped": 0})

    def test_prices_csv_with_header_row(self):
        inv = Investments(self.conn)
        r = inv.import_prices_csv(
            "symbol,date,price\nACME,2026-01-05,55.00\nACME,2026-02-01,56.00\n")
        self.assertEqual(r["updated"], 2)

    def test_prices_csv_bad_row_is_valueerror(self):
        # regression: a bad row raised the UI-uncaught ImportError_
        inv = Investments(self.conn)
        with self.assertRaises(ValueError):
            inv.import_prices_csv("ACME,55.00\nBAD ROW,nope\n")

    def test_prices_csv_malformed_first_row_is_not_a_header(self):
        # regression: a bad FIRST data row (e.g. missing date column) was
        # silently skipped as a "header", returning updated=0 with no error
        inv = Investments(self.conn)
        with self.assertRaises(ValueError):
            inv.import_prices_csv("ACME,not-a-price\n")

    def test_prices_csv_real_headers_still_skipped(self):
        inv = Investments(self.conn)
        for header in ("symbol,date,price", "Symbol,Price,Date",
                       "symbol,close,date"):
            r = inv.import_prices_csv(header + "\nACME,2026-01-05,55.00\n")
            self.assertEqual(r["updated"], 1, msg=header)

    def test_delete_security_if_unused(self):
        inv = Investments(self.conn)
        sec = inv.add_security("ORPHAN")
        self.assertTrue(inv.delete_security_if_unused(sec))
        self.assertEqual(inv.securities(), [])
        sec2 = inv.add_security("KEPT")
        inv.record_price(sec2, "2026-01-01", 1000)
        self.assertFalse(inv.delete_security_if_unused(sec2))
        self.assertEqual(len(inv.securities()), 1)

    def test_net_worth_series_uses_real_month_ends(self):
        from argent.core.reports import Reports
        self.repo.add_transaction(self.acct, "2026-02-28", "Edge", -1000, None)
        series = Reports(self.conn).net_worth_series(2, end_date="2026-02-28")
        # the Feb 28 transaction must count in February (real last day, not -31)
        self.assertEqual(series[-1]["net_worth"], -1000)

    def test_run_tests_rejects_unknown_flags(self):
        import subprocess, sys
        from pathlib import Path
        repo_root = str(Path(__file__).resolve().parents[1])
        r = subprocess.run(
            [sys.executable, "run_tests.py", "--bogus"],
            cwd=repo_root, capture_output=True, text=True)  # portable root
        self.assertEqual(r.returncode, 2)
        self.assertIn("Unknown", r.stdout)


class TestV15Fixes(ArgentTestCase):
    """Regressions for the third external review (V0.15)."""

    def setUp(self):
        super().setUp()
        self.repo = Repository(self.conn)
        self.acct = self.repo.add_account("Checking", "checking", 0)
        self.other = self.repo.add_account("Savings", "savings", 0)

    def test_integer_cents_enforced_at_every_boundary(self):
        groc = self.cat_id("Groceries")
        inv = Investments(self.conn)
        sec = inv.add_security("X")
        loan = Loans(self.conn).add_loan(
            "Car", 100000, 0.10, 12, "2026-01-01", self.acct)
        bad_calls = [
            lambda: self.repo.add_account("Bad", "checking", 1.5),
            lambda: Budgets(self.conn).set_budget(groc, "2026-01", 1.5),
            lambda: Bills(self.conn).add_bill(
                "Bad", "bill", "P", 100.5, 1, self.acct, None),
            lambda: Loans(self.conn).add_loan(
                "Bad", 100.5, 0.10, 12, "2026-01-01", self.acct),
            lambda: inv.buy(self.acct, sec, "2026-01-01", 1, 1000, 0.5),
            lambda: inv.record_price(sec, "2026-01-01", 1.5),
            lambda: Loans(self.conn).record_payment(
                loan, "2026-01-01", 10000, 0.5),
        ]
        for call in bad_calls:
            with self.subTest(call=call):
                with self.assertRaises(ValueError):
                    call()
        for table, column in (
            ("accounts", "start_balance_cents"),
            ("budgets", "amount_cents"),
            ("bills", "amount_cents"),
            ("loans", "principal_cents"),
            ("loan_payments", "principal_cents"),
            ("transactions", "amount_cents"),
            ("prices", "price_cents"),
        ):
            types = [r["t"] for r in self.conn.execute(
                f"SELECT typeof({column}) AS t FROM {table} "
                f"WHERE {column} IS NOT NULL")]
            self.assertTrue(all(t == "integer" for t in types),
                            f"{table}.{column}: {types}")

    def test_money_parser_uses_decimal_rounding_and_rejects_nonfinite(self):
        self.assertEqual(_money_to_cents("1.005"), 101)
        self.assertEqual(_money_to_cents("0.145"), 15)
        for bad in ("inf", "-inf", "Infinity", "1e309", "NaN"):
            with self.subTest(bad=bad), self.assertRaises(ImportError_):
                _money_to_cents(bad)

    def test_ofx_rejects_calendar_invalid_date(self):
        ofx = ("<OFX><BANKTRANLIST><STMTTRN>"
               "<DTPOSTED>20261345</DTPOSTED><TRNAMT>-1.00</TRNAMT>"
               "<NAME>Bad Date</NAME></STMTTRN></BANKTRANLIST></OFX>")
        with self.assertRaises(ImportError_):
            parse_ofx(ofx)

    def test_import_transactions_is_atomic(self):
        rows = [
            {"date": "2026-01-05", "payee": "First", "amount_cents": -100,
             "memo": "", "category": "", "status": "c"},
            {"date": "2026-01-06", "payee": "Second", "amount_cents": -200,
             "memo": "", "category": "", "status": "c"},
            {"date": "2026-02-30", "payee": "Third", "amount_cents": -300,
             "memo": "", "category": "", "status": "c"},
        ]
        with self.assertRaises(ValueError):
            self.repo.import_transactions(self.acct, rows)
        self.assertEqual(self.repo.transactions_for(self.acct), [])
        names = [r["name"] for r in self.conn.execute("SELECT name FROM payees")]
        self.assertNotIn("First", names)
        self.assertNotIn("Second", names)

    def test_failed_add_transaction_does_not_leave_orphan_payee(self):
        with self.assertRaises(Exception):
            self.repo.add_transaction(9999, "2026-01-01", "GhostPayee",
                                      -100, None)
        self.assertIsNone(self.conn.execute(
            "SELECT id FROM payees WHERE name = 'GhostPayee'").fetchone())

    def test_prices_csv_is_atomic(self):
        inv = Investments(self.conn)
        with self.assertRaises(ValueError):
            inv.import_prices_csv(
                "ACME,2026-01-05,10.00\nBADROW,nope\n")
        self.assertEqual(inv.securities(), [])
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) AS n FROM prices").fetchone()["n"], 0)

    def test_qif_transfer_marker_becomes_a_linked_transfer(self):
        qif = ("!Type:Bank\nD5/1/2026\nT-100.00\nPTransfer\n"
               "L[Savings]\n^\n")
        rows = parse_qif(qif, "dmy")
        self.assertEqual(rows[0]["transfer"], "Savings")
        result = self.repo.import_transactions(self.acct, rows)
        self.assertEqual(result, {"imported": 1, "skipped": 0})
        txs = self.conn.execute("SELECT * FROM transactions").fetchall()
        self.assertEqual(len(txs), 2)
        self.assertTrue(all(t["transfer_pair_id"] is not None for t in txs))
        self.assertEqual(self.repo.account_balance(self.acct), -10000)
        self.assertEqual(self.repo.account_balance(self.other), 10000)

    def test_bill_post_guards(self):
        bills = Bills(self.conn)
        bid = bills.add_bill("Rent", "bill", "L", 5000, 5, self.acct, None)
        bills.post(bid, when=datetime.date(2026, 6, 5))
        for when in (datetime.date(2026, 6, 5), datetime.date(2026, 6, 1)):
            with self.subTest(when=when), self.assertRaises(ValueError):
                bills.post(bid, when=when)
        self.assertEqual(self.conn.execute(
            "SELECT last_posted FROM bills WHERE id = ?", (bid,)
        ).fetchone()["last_posted"], "2026-06-05")
        bills.set_active(bid, False)
        with self.assertRaises(ValueError):
            bills.post(bid, when=datetime.date(2026, 7, 5))

    def test_status_and_month_validation(self):
        tx = self.repo.add_transaction(self.acct, "2026-01-05", "S", -100, None)
        with self.assertRaises(ValueError):
            self.repo.set_status(tx, "x")
        budgets = Budgets(self.conn)
        with self.assertRaises(ValueError):
            budgets.budget_rows("2026-0")
        with self.assertRaises(ValueError):
            budgets.totals("2026-0")

    def test_loan_balance_and_schedule_argument(self):
        loans = Loans(self.conn)
        loan = loans.add_loan("Car", 100000, 0.0, 4, "2026-01-01")
        with self.assertRaises(ValueError):
            loans.balance(9999)
        self.assertEqual([r["number"] for r in loans.schedule(loan)],
                         [1, 2, 3, 4])
        self.assertEqual(
            [r["number"] for r in loans.schedule(loan, from_payment=3)],
            [3, 4])


class TestEdgeDB(ArgentTestCase):
    def test_connect_twice_idempotent(self):
        import os
        self.conn.close()
        c2 = connect(self.db_path)
        n = c2.execute("SELECT COUNT(*) AS n FROM categories").fetchone()["n"]
        c2.close()
        self.assertGreater(n, 10)
