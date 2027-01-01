# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Report tests: spending, cash flow, net worth series."""

from argent.core.reports import Reports
from argent.core.repository import Repository
from tests.harness import ArgentTestCase


class ReportCase(ArgentTestCase):
    def setUp(self):
        super().setUp()
        self.repo = Repository(self.conn)
        self.reports = Reports(self.conn)
        self.acct = self.repo.add_account("Checking", "checking", 0)
        self.other = self.repo.add_account("Savings", "savings", 0)


class TestSpending(ReportCase):
    def test_exclusions_and_uncategorized(self):
        food = self.cat_id("Groceries")
        self.repo.add_transaction(self.acct, "2026-01-05", "Spar", -2500, food)
        self.repo.add_transaction(self.acct, "2026-01-06", "ATM", -1000, None)
        # excluded: income, transfer, investment tx
        self.repo.add_transaction(self.acct, "2026-01-07", "Salary", 50000,
                                  self.cat_id("Salary"))
        self.repo.add_transfer(self.acct, self.other, "2026-01-08", 5000)
        self.conn.execute(
            "INSERT INTO transactions (account_id, date, payee_text, amount_cents, "
            "security_id, units, tx_kind) VALUES (?, '2026-01-09', '', -10000, "
            "NULL, NULL, 'buy')", (self.acct,))
        rows = {r["category"]: r["amount_cents"]
                for r in self.reports.spending_by_category("2026-01-01", "2026-01-31")}
        self.assertEqual(rows.get("Groceries"), 2500)
        self.assertEqual(rows.get("Uncategorized"), 1000)
        self.assertEqual(len(rows), 2)


class TestCashFlow(ReportCase):
    def test_counts_uncategorized_and_excludes_transfers(self):
        self.repo.add_transaction(self.acct, "2026-01-05", "ATM", -1000, None)
        self.repo.add_transaction(self.acct, "2026-02-05", "Salary", 50000,
                                  self.cat_id("Salary"))
        self.repo.add_transfer(self.acct, self.other, "2026-02-06", 7000)
        months = {m["month"]: m for m in self.reports.cash_flow(2026)}
        self.assertEqual(months["2026-01"]["expenses"], 1000)
        self.assertEqual(months["2026-02"]["income"], 50000)
        self.assertEqual(months["2026-02"]["expenses"], 0)
        self.assertEqual(months["2026-02"]["net"], 50000)


class TestNetWorthSeries(ReportCase):
    def test_series_with_prices_known_by_date(self):
        from argent.core.investments import Investments
        inv = self.repo.add_account("Broker", "investment", 0)
        invops = Investments(self.conn)
        sec = invops.add_security("ACME")
        invops.buy(inv, sec, "2026-01-05", 10, 5000)
        invops.record_price(sec, "2026-01-05", 5500)
        invops.record_price(sec, "2026-02-20", 6000)
        self.repo.add_transaction(self.acct, "2026-02-10", "Pay", 25000, None)
        series = {p["month"]: p["net_worth"] for p in
                  self.reports.net_worth_series(3, end_date="2026-02-28")}
        # Jan: cash -50000 + 10 units @ 5500
        self.assertEqual(series["2026-01"], -50000 + 55000)
        # Feb: cash -50000+25000 + 10 @ 6000
        self.assertEqual(series["2026-02"], -25000 + 60000)

    def test_credit_card_debt_is_negative(self):
        card = self.repo.add_account("Card", "credit", 0)
        self.repo.add_transaction(card, "2026-01-05", "Store", -2500, None)
        series = self.reports.net_worth_series(1, end_date="2026-01-31")
        self.assertEqual(series[0]["net_worth"], -2500)
