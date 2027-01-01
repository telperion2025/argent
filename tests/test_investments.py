# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Investment tests: cost basis, realized/unrealized gains, prices CSV."""

from argent.core.investments import Investments
from argent.core.repository import Repository
from tests.harness import ArgentTestCase


class InvestCase(ArgentTestCase):
    def setUp(self):
        super().setUp()
        self.repo = Repository(self.conn)
        self.inv = Investments(self.conn)
        self.acct = self.repo.add_account("Broker", "investment", 0)
        self.sec = self.inv.add_security("ACME", "Acme Corp")


class TestTrades(InvestCase):
    def test_buy_sell_average_cost_basis(self):
        self.inv.buy(self.acct, self.sec, "2026-01-05", 10, 5000)
        self.inv.buy(self.acct, self.sec, "2026-02-05", 10, 6000)
        self.inv.sell(self.acct, self.sec, "2026-03-05", 5, 6500)
        h = self.inv.holdings()[0]
        self.assertAlmostEqual(h["units"], 15)
        # avg cost 5500; sold 5 @ 6500 -> realized (6500-5500)*5 = 5000
        self.assertEqual(h["realized"], 5000)
        # remaining cost: 20 units bought at avg 5500, 5 sold -> 15 * 5500
        self.assertEqual(h["cost"], 82500)
        # buy legs withdrew cash from the account
        self.assertEqual(self.repo.account_balance(self.acct),
                         -50000 - 60000 + 5 * 6500)

    def test_holdings_after_full_sell(self):
        self.inv.buy(self.acct, self.sec, "2026-01-05", 10, 5000)
        self.inv.sell(self.acct, self.sec, "2026-02-05", 10, 5500)
        h = self.inv.holdings()[0]
        self.assertAlmostEqual(h["units"], 0)
        self.assertEqual(h["realized"], 5000)
        self.assertEqual(h["cost"], 0)

    def test_dividends(self):
        self.inv.buy(self.acct, self.sec, "2026-01-05", 10, 5000)
        self.inv.dividend(self.acct, self.sec, "2026-02-01", 2500)
        h = self.inv.holdings()[0]
        self.assertEqual(h["income"], 2500)

    def test_market_value_and_totals(self):
        self.inv.buy(self.acct, self.sec, "2026-01-05", 10, 5000)
        self.inv.record_price(self.sec, "2026-01-05", 6000)
        t = self.inv.portfolio_total()
        self.assertEqual(t["market_value"], 60000)
        self.assertEqual(t["cost"], 50000)
        self.assertEqual(t["unrealized"], 10000)
        self.assertTrue(t["priced"])

    def test_holdings_per_account(self):
        other = self.repo.add_account("Broker 2", "investment", 0)
        self.inv.buy(self.acct, self.sec, "2026-01-05", 10, 5000)
        self.inv.buy(other, self.sec, "2026-01-06", 5, 5000)
        self.assertEqual(len(self.inv.holdings(self.acct)), 1)
        self.assertAlmostEqual(self.inv.holdings(self.acct)[0]["units"], 10)
        self.assertAlmostEqual(self.inv.holdings(other)[0]["units"], 5)
        self.assertAlmostEqual(self.inv.holdings()[0]["units"], 15)


class TestPrices(InvestCase):
    def test_latest_price_upsert(self):
        self.inv.record_price(self.sec, "2026-01-05", 5000)
        self.inv.record_price(self.sec, "2026-02-01", 5500)
        self.inv.record_price(self.sec, "2026-02-01", 5600)  # upsert same day
        self.assertEqual(self.inv.latest_price(self.sec), 5600)
        hist = self.inv.price_history(self.sec)
        self.assertEqual(len(hist), 2)  # two distinct dates

    def test_prices_csv_both_orders(self):
        # symbol,price,date
        r1 = self.inv.import_prices_csv("ACME,55.00,2026-01-05")
        # symbol,date,price
        r2 = self.inv.import_prices_csv("ACME,2026-02-01,56.00")
        self.assertEqual(r1["updated"], 1)
        self.assertEqual(r2["updated"], 1)
        sec = next(s for s in self.inv.securities() if s["symbol"] == "ACME")
        self.assertEqual(self.inv.latest_price(sec["id"]), 5600)

    def test_prices_csv_date_without_price_is_valueerror(self):
        # regression: used to raise IndexError
        with self.assertRaises(ValueError):
            self.inv.import_prices_csv("ACME,2026-02-01")
