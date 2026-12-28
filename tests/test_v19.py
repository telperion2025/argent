"""The features of V0.19: bills, splits, loans, share gains, saved reports."""

import unittest
from datetime import date

from argent.core.bills import Bills
from argent.core.investments import Investments
from argent.core.loans import Loans
from argent.core.reports import ReportOptions, Reports
from argent.core.repository import Repository
from tests.harness import ArgentTestCase


class V19TestCase(ArgentTestCase):
    def setUp(self):
        super().setUp()
        self.repo = Repository(self.conn)
        self.acct = self.repo.add_account("Cheque", "checking", 100000)
        self.other = self.repo.add_account("Savings", "savings")


class TestBillSchedules(V19TestCase):
    def setUp(self):
        super().setUp()
        self.bills = Bills(self.conn)

    def add(self, frequency, start, **more):
        more.setdefault("amount_cents", 1000)
        return self.bills.add_bill("B", "bill", "P", day_of_month=None,
                                   account_id=self.acct, category_id=None,
                                   frequency=frequency, start_date=start, **more)

    def dates(self, bill_id, count):
        """The next due dates, paying each on the way."""
        out = []
        for _ in range(count):
            due = self.bills.oldest_unposted(self.bills._get(bill_id))
            out.append(due and due.isoformat())
            if due is None:
                break
            self.bills.post(bill_id, due)
        return out

    def test_every_frequency(self):
        for frequency, start, expected in [
            ("once", "2024-01-31", ["2024-01-31", None]),
            ("daily", "2024-02-28", ["2024-02-28", "2024-02-29", "2024-03-01"]),
            ("weekly", "2024-01-29", ["2024-01-29", "2024-02-05"]),
            ("biweekly", "2024-01-29", ["2024-01-29", "2024-02-12"]),
            ("four_weeks", "2024-01-29", ["2024-01-29", "2024-02-26"]),
            ("semimonthly", "2024-01-31",
             ["2024-01-31", "2024-02-16", "2024-02-29", "2024-03-16"]),
            ("monthly", "2024-01-31", ["2024-01-31", "2024-02-29", "2024-03-31"]),
            ("two_months", "2024-12-31", ["2024-12-31", "2025-02-28", "2025-04-30"]),
            ("quarterly", "2024-11-30", ["2024-11-30", "2025-02-28", "2025-05-30"]),
            ("four_months", "2024-10-01", ["2024-10-01", "2025-02-01"]),
            ("semiannual", "2024-08-31", ["2024-08-31", "2025-02-28", "2025-08-31"]),
            ("yearly", "2024-02-29", ["2024-02-29", "2025-02-28"]),
            ("two_years", "2024-02-29", ["2024-02-29", "2026-02-28", "2028-02-29"]),
        ]:
            with self.subTest(frequency):
                self.assertEqual(self.dates(self.add(frequency, start), len(expected)),
                                 expected)

    def test_end_date(self):
        bill = self.add("monthly", "2024-01-10", end_date="2024-02-20")
        self.assertEqual(self.dates(bill, 3), ["2024-01-10", "2024-02-10", None])
        self.assertEqual(self.bills.upcoming(45, date(2024, 3, 1)), [])
        [ended] = self.bills.upcoming(None, date(2024, 3, 1))
        self.assertEqual((ended["due"], ended["days_away"]), (None, None))
        with self.assertRaisesRegex(ValueError, "ended"):
            self.bills.post(bill, date(2024, 3, 10))

    def test_automatic_entry(self):
        self.add("weekly", "2024-01-01", auto_days=3)
        self.add("weekly", "2024-01-01")
        self.assertEqual(self.bills.enter_automatic(date(2024, 1, 11)), ["B"] * 2)
        self.assertEqual(self.bills.enter_automatic(date(2024, 1, 11)), [])
        self.assertEqual(self.bills.enter_automatic(date(2024, 1, 12)), ["B"])
        self.assertEqual([r["date"] for r in self.repo.transactions_for(self.acct)],
                         ["2024-01-01", "2024-01-08", "2024-01-15"])

    def test_estimated_and_actual_amounts(self):
        bill = self.add("monthly", "2024-01-10", estimate_from=2)
        for month, actual in ((1, 1200), (2, 2000), (3, 3000)):
            self.bills.post(bill, date(2024, month, 10), actual)
        [row] = self.bills.upcoming(45, date(2024, 4, 1))
        self.assertEqual((row["amount_cents"], row["varies"]), (-2500, True))
        self.bills.post(bill, date(2024, 4, 10))
        self.assertEqual(self.repo.account_balance(self.acct), 100000 - 6200 - 2500)

    def test_transfer(self):
        bill = self.add("monthly", "2024-01-10", transfer_account_id=self.other)
        self.bills.post(bill, date(2024, 1, 10))
        self.assertEqual(self.repo.account_balance(self.acct), 99000)
        self.assertEqual(self.repo.account_balance(self.other), 1000)
        self.repo.delete_account(self.other)
        self.assertIsNone(self.bills._get(bill)["transfer_account_id"])

    def test_editing(self):
        bill = self.add("monthly", "2024-01-31")
        self.bills.post(bill, date(2024, 1, 31))
        self.bills.update_bill(bill, name="Rent", amount_cents=2000)
        self.assertEqual(self.dates(bill, 2), ["2024-02-29", "2024-03-31"])
        self.bills.update_bill(bill, frequency="weekly")
        self.assertEqual(self.dates(bill, 2), ["2024-04-30", "2024-05-07"])
        self.bills.update_bill(bill, start_date="2024-08-01")
        self.assertEqual(self.dates(bill, 1), ["2024-08-01"])
        for bad in (dict(frequency="hourly"), dict(end_date="2024-01-01"),
                    dict(account_id=None, auto_days=1), dict(estimate_from=13),
                    dict(transfer_account_id=self.acct), dict(amount_cents=0)):
            with self.subTest(bad), self.assertRaises(ValueError):
                self.bills.update_bill(bill, **bad)
        self.assertEqual(self.bills._get(bill)["name"], "Rent")


class TestSplitsByHand(V19TestCase):
    def test_add_change_and_remove(self):
        food, fuel = self.cat_id("Groceries"), self.cat_id("Fuel")
        tx = self.repo.add_transaction(
            self.acct, "2024-01-01", "Shop", -1000, None,
            splits=[(food, "a", -700), (fuel, "b", -300)])
        reports = Reports(self.conn)

        def spent():
            return {r["category"]: r["amount_cents"] for r in
                    reports.spending_by_category("2024-01-01", "2024-01-31")}
        self.assertEqual(spent(), {"Groceries": 700, "Fuel": 300})
        self.repo.update_transaction(tx, "2024-01-01", "Shop", -1200, None,
                                     splits=[(food, "a", -1300), (fuel, "b", 100)])
        self.assertEqual(spent(), {"Groceries": 1300, "Fuel": -100})
        with self.assertRaisesRegex(ValueError, "add up"):
            self.repo.update_transaction(tx, "2024-01-01", "Shop", -1200, None,
                                         splits=[(food, "", -1), (fuel, "", -2)])
        self.repo.update_transaction(tx, "2024-01-01", "Shop", -1200, fuel,
                                     replace_splits=True)
        self.assertEqual(spent(), {"Fuel": 1200})


class TestLoans(V19TestCase):
    def test_loan_lowers_net_worth(self):
        loans = Loans(self.conn)
        before = self.repo.net_worth()
        loan = loans.add_loan("Car", 1200000, 0.12, 12, "2024-01-31", self.acct)
        self.assertEqual(self.repo.net_worth(), before - 1200000)
        loans.record_payment(loan, "2024-01-31", 106619)
        # what the payment costs is its interest
        self.assertEqual(self.repo.net_worth(), before - 1200000 - 12000)
        series = Reports(self.conn).net_worth_series(4, "2024-02-15")
        self.assertEqual([p["net_worth"] for p in series],
                         [100000, 100000 - 1200000] + [100000 - 1212000] * 2)

    def test_editing(self):
        loans = Loans(self.conn)
        loan = loans.add_loan("Car", 1200000, 0.12, 12, "2024-01-31", self.acct)
        loans.record_payment(loan, "2024-01-31", 106619)
        loans.update_loan(loan, "Van", 1300000, 0.10, 24, "2024-01-15")
        self.assertEqual(loans.balance(loan), 1300000 - 94619)
        self.assertEqual(loans.schedule(loan)[0]["date"], "2024-02-15")
        self.assertEqual(loans.payments(loan)[0]["interest_cents"], 12000)
        with self.assertRaisesRegex(ValueError, "paid off"):
            loans.update_loan(loan, "Van", 90000, 0.10, 24, "2024-01-15")


class TestShareGains(V19TestCase):
    def setUp(self):
        super().setUp()
        self.inv = Investments(self.conn)
        self.broker = self.repo.add_account("Broker", "investment")
        self.sec = self.inv.add_security("ABC")

    def gains(self, account=None):
        [h] = self.inv.holdings(account)
        return h["realized"], h["cost"]

    def test_both_methods(self):
        self.assertEqual(self.inv.gain_method(), "average")
        self.inv.buy(self.broker, self.sec, "2024-01-01", 10, 1000, 0)
        self.inv.buy(self.broker, self.sec, "2024-02-01", 10, 2000, 0)
        self.inv.sell(self.broker, self.sec, "2024-03-01", 15, 3000, 0)
        self.assertEqual(self.gains(), (45000 - 22500, 7500))
        self.inv.set_gain_method("fifo")
        self.assertEqual(self.gains(), (45000 - 20000, 10000))
        # the choice is kept in the file
        self.assertEqual(Investments(self.conn).gain_method(), "fifo")
        self.inv.set_gain_method("average")
        self.assertEqual(self.gains(), (22500, 7500))
        with self.assertRaises(ValueError):
            self.inv.set_gain_method("lifo")

    def test_first_in_is_per_account(self):
        second = self.repo.add_account("Second", "investment")
        self.inv.set_gain_method("fifo")
        self.inv.buy(self.broker, self.sec, "2024-01-01", 10, 1000, 0)
        self.inv.buy(second, self.sec, "2024-02-01", 10, 2000, 0)
        self.inv.sell(second, self.sec, "2024-03-01", 10, 3000, 0)
        self.assertEqual(self.gains(), (10000, 10000))
        self.assertEqual(self.gains(second), (10000, 0))


class TestSavedReports(V19TestCase):
    def setUp(self):
        super().setUp()
        self.reports = Reports(self.conn)
        for acct, when, payee, cents, cat in (
                (self.acct, "2024-01-05", "Shop", -1000, "Groceries"),
                (self.acct, "2024-02-05", "Shop", -500, "Fuel"),
                (self.other, "2024-02-06", "Cafe", -300, "Groceries"),
                (self.acct, "2024-02-07", "Boss", 9000, "Salary")):
            self.repo.add_transaction(acct, when, payee, cents, self.cat_id(cat))

    def options(self, **more):
        return ReportOptions(period="custom", start="2024-01-01", end="2024-02-29", **more)

    def test_filters_and_groups(self):
        rows = self.reports.spending(self.options())
        self.assertEqual([cents for _, cents in rows], [1300, 500])
        self.assertEqual(self.reports.spending(self.options(group="payee")),
                         [("Shop", 1500), ("Cafe", 300)])
        self.assertEqual(self.reports.spending(self.options(accounts=[self.other],
                                                            group="payee")),
                         [("Cafe", 300)])
        food = self.conn.execute("SELECT parent_id FROM categories WHERE name = "
                                 "'Groceries'").fetchone()[0]
        self.assertEqual(self.reports.spending(self.options(categories=[food],
                                                            group="payee")),
                         [("Shop", 1000), ("Cafe", 300)])
        self.assertEqual(sum(c for _, c in self.reports.spending(
            self.options(group="main"))), 1800)

    def test_cash_flow_and_net_worth(self):
        flow = self.reports.cash_flow_between("2024-01-01", "2024-02-29", [self.acct])
        self.assertEqual([(m["month"], m["income"], m["expenses"]) for m in flow],
                         [("2024-01", 0, 1000), ("2024-02", 9000, 500)])
        worth = self.reports.net_worth(self.options(kind="net_worth",
                                                    accounts=[self.other]))
        self.assertEqual([p["net_worth"] for p in worth], [0, -300])

    def test_saving(self):
        options = self.options(group="payee", accounts=[self.acct])
        report = self.reports.save(" Mine ", options)
        self.assertEqual(self.reports.saved(), [(report, "Mine", options)])
        with self.assertRaisesRegex(ValueError, "already"):
            self.reports.save("Mine", ReportOptions())
        self.reports.save("Yours", ReportOptions(), report)
        self.assertEqual(self.reports.saved(), [(report, "Yours", ReportOptions())])
        self.reports.delete(report)
        self.assertEqual(self.reports.saved(), [])
        with self.assertRaises(ValueError):
            self.reports.save("Bad", self.options(kind="other"))
        with self.assertRaises(ValueError):
            self.reports.save("Bad", ReportOptions(period="custom", start="2024-02-01",
                                                   end="2024-01-01"))

    def test_periods(self):
        today = date(2024, 3, 15)
        for period, expected in {
            "this_month": ("2024-03-01", "2024-03-31"),
            "last_month": ("2024-02-01", "2024-02-29"),
            "this_year": ("2024-01-01", "2024-12-31"),
            "last_year": ("2023-01-01", "2023-12-31"),
            "last_6_months": ("2023-10-01", "2024-03-31"),
        }.items():
            self.assertEqual(ReportOptions(period=period).dates(today), expected, period)


class TestAccounts(V19TestCase):
    def test_closing(self):
        self.repo.set_archived(self.acct, True)
        self.assertEqual([a["name"] for a in self.repo.accounts()], ["Savings"])
        self.assertEqual(self.repo.net_worth(), 100000)
        self.repo.set_archived(self.acct, False)
        self.assertEqual(len(self.repo.accounts()), 2)


if __name__ == "__main__":
    unittest.main()
