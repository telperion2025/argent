# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Loan tests: payment formula, amortization, extra principal, payoff."""

import datetime

from argent.core.loans import Loans, monthly_payment
from tests.harness import ArgentTestCase


class TestMonthlyPayment(ArgentTestCase):
    def test_closed_form_cross_check(self):
        # 850k @ 10.5% over 240 months
        principal, rate, term = 85000000, 0.105, 240
        r = rate / 12
        expected = principal * r / (1 - (1 + r) ** -term)
        self.assertAlmostEqual(
            monthly_payment(principal, rate, term) / expected, 1.0, places=3)

    def test_zero_interest(self):
        self.assertEqual(monthly_payment(120000, 0.0, 12), 10000)

    def test_bad_inputs(self):
        with self.assertRaises(ValueError):
            monthly_payment(0, 0.1, 12)
        with self.assertRaises(ValueError):
            monthly_payment(1000, 0.1, 0)


class TestSchedule(ArgentTestCase):
    def setUp(self):
        super().setUp()
        self.loans = Loans(self.conn)
        self.loan = self.loans.add_loan("Home", 12000000, 0.12, 12, "2026-01-01")

    def test_schedule_amortizes_exactly(self):
        sched = self.loans.schedule(self.loan)
        self.assertEqual(len(sched), 12)
        self.assertEqual(sched[0]["number"], 1)
        self.assertEqual(sched[-1]["balance"], 0)
        self.assertEqual(sum(r["principal"] for r in sched), 12000000)
        # due dates advance monthly
        self.assertEqual(sched[1]["date"], "2026-02-01")
        self.assertEqual(sched[11]["date"], "2026-12-01")

    def test_record_payment_and_shortening(self):
        pmt = monthly_payment(12000000, 0.12, 12)
        n = self.loans.record_payment(self.loan, "2026-01-01", pmt, 100000)
        self.assertEqual(n, 1)  # returns the payment number
        sched = self.loans.schedule(self.loan)
        self.assertEqual(sched[0]["number"], 2)
        self.assertLess(len(sched), 12)  # extra principal shortened the term

    def test_payment_below_interest_rejected(self):
        with self.assertRaises(ValueError):
            self.loans.record_payment(self.loan, "2026-01-01", 1000)

    def test_paid_off_guard(self):
        pmt = monthly_payment(12000000, 0.12, 12)
        n = 0
        while self.loans.balance(self.loan) > 0:
            self.loans.record_payment(self.loan, "2026-01-01", pmt, 0)
            n += 1
            self.assertLessEqual(n, 14)
        self.assertLessEqual(n, 13)  # at most one rounding-dust payment extra
        with self.assertRaises(ValueError):
            self.loans.record_payment(self.loan, "2027-01-01", pmt)

    def test_payment_posts_to_linked_account(self):
        import sqlite3
        self.conn.execute("INSERT INTO accounts (name, type) VALUES ('C', 'checking')")
        acct = self.conn.execute("SELECT id FROM accounts").fetchone()["id"]
        loan2 = self.loans.add_loan("Car", 1000000, 0.0, 10, "2026-01-01", acct)
        pmt = monthly_payment(1000000, 0.0, 10)
        self.loans.record_payment(loan2, "2026-01-01", pmt)
        tx = self.conn.execute(
            "SELECT * FROM transactions WHERE account_id = ?", (acct,)).fetchone()
        self.assertEqual(tx["amount_cents"], -pmt)
        self.assertIn("Loan payment #1", tx["memo"])

    def test_overpayment_capped_at_payoff(self):
        # regression: an overpayment used to debit the linked account for the
        # full entered amount while the loan only absorbed interest+balance,
        # silently swallowing the excess.
        import sqlite3
        self.conn.execute("INSERT INTO accounts (name, type) VALUES ('C', 'checking')")
        acct = self.conn.execute("SELECT id FROM accounts").fetchone()["id"]
        loan = self.loans.add_loan("Car", 500000, 0.0, 10, "2026-01-01", acct)
        self.loans.record_payment(loan, "2026-01-01", 400000)
        # balance is now 100000; user "pays" 99999999
        self.loans.record_payment(loan, "2026-02-01", 99999999)
        pay = self.conn.execute(
            "SELECT payment_cents, principal_cents FROM loan_payments "
            "WHERE loan_id = ? ORDER BY number DESC LIMIT 1", (loan,)).fetchone()
        self.assertEqual(pay["payment_cents"], 100000)   # capped at payoff
        self.assertEqual(pay["principal_cents"], 100000)
        self.assertEqual(self.loans.balance(loan), 0)
        # the linked account only lost what the loan actually absorbed
        tx = self.conn.execute(
            "SELECT SUM(amount_cents) AS s FROM transactions "
            "WHERE account_id = ?", (acct,)).fetchone()
        self.assertEqual(tx["s"], -500000)
        # paying a closed loan still errors
        with self.assertRaises(ValueError):
            self.loans.record_payment(loan, "2026-03-01", 1)

    def test_add_months_short_months(self):
        from argent.core.loans import _add_months
        self.assertEqual(_add_months(datetime.date(2026, 1, 31), 1),
                         datetime.date(2026, 2, 28))
        self.assertEqual(_add_months(datetime.date(2024, 1, 31), 1),
                         datetime.date(2024, 2, 29))  # leap year
        self.assertEqual(_add_months(datetime.date(2026, 11, 30), 3),
                         datetime.date(2027, 2, 28))
