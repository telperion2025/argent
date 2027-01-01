# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Repository tests: balances, transfers, import dedup, net worth, deletes."""

from argent.core.repository import Repository
from argent.core.investments import Investments
from argent.core.bills import Bills
from argent.core.loans import Loans
from tests.harness import ArgentTestCase


class TestRepository(ArgentTestCase):
    def setUp(self):
        super().setUp()
        self.repo = Repository(self.conn)
        self.acct = self.repo.add_account("Checking", "checking", 10000)
        self.other = self.repo.add_account("Savings", "savings", 0)

    def test_balance_and_add(self):
        self.repo.add_transaction(self.acct, "2026-01-05", "Shop", -2500, None)
        self.repo.add_transaction(self.acct, "2026-01-06", "Pay", 50000, None)
        self.assertEqual(self.repo.account_balance(self.acct), 10000 - 2500 + 50000)

    def test_auto_categorization_from_payee_memory(self):
        food = self.cat_id("Groceries")
        self.repo.add_transaction(self.acct, "2026-01-05", "Pick n Pay",
                                  -2500, food)
        # same payee again with no category -> remembered category applied
        tx = self.repo.add_transaction(self.acct, "2026-01-07", "Pick n Pay",
                                       -1000, None)
        row = self.conn.execute(
            "SELECT category_id FROM transactions WHERE id = ?", (tx,)).fetchone()
        self.assertEqual(row["category_id"], food)
        # a new category on reuse updates the payee's memory
        dining = self.cat_id("Dining Out")
        self.repo.add_transaction(self.acct, "2026-01-08", "Pick n Pay",
                                  -500, dining)
        self.assertEqual(self.repo.payee_last_category("Pick n Pay"), dining)

    def test_add_transfer_links_legs(self):
        out_id, in_id = self.repo.add_transfer(self.acct, self.other,
                                              "2026-01-10", 5000, "save")
        out = self.conn.execute(
            "SELECT * FROM transactions WHERE id = ?", (out_id,)).fetchone()
        inn = self.conn.execute(
            "SELECT * FROM transactions WHERE id = ?", (in_id,)).fetchone()
        self.assertEqual(out["amount_cents"], -5000)
        self.assertEqual(inn["amount_cents"], 5000)
        self.assertEqual(out["transfer_pair_id"], in_id)
        self.assertEqual(inn["transfer_pair_id"], out_id)
        self.assertEqual(out["transfer_account_id"], self.other)
        self.assertEqual(inn["transfer_account_id"], self.acct)
        # same-account and non-positive transfers rejected
        with self.assertRaises(ValueError):
            self.repo.add_transfer(self.acct, self.acct, "2026-01-10", 500)
        with self.assertRaises(ValueError):
            self.repo.add_transfer(self.acct, self.other, "2026-01-10", 0)

    def test_import_dedup(self):
        rows = [{"date": "2026-01-05", "payee": "Shop", "amount_cents": -2500,
                 "memo": "", "category": "", "status": "c"}]
        first = self.repo.import_transactions(self.acct, rows)
        second = self.repo.import_transactions(self.acct, rows)
        self.assertEqual(first, {"imported": 1, "skipped": 0})
        self.assertEqual(second, {"imported": 0, "skipped": 1})

    def test_import_transfer_unknown_account_rejected(self):
        # regression: L[Nowhere] used to sink silently into a plain tx
        rows = [{"date": "2026-01-05", "payee": "Move", "amount_cents": 700,
                 "memo": "", "category": "", "status": "c", "transfer": "Nowhere"}]
        with self.assertRaises(ValueError) as cm:
            self.repo.import_transactions(self.acct, rows)
        self.assertIn("Nowhere", str(cm.exception))
        # atomic: nothing was imported, no payee side effect survived
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM transactions").fetchone()[0], 0)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM payees").fetchone()[0], 0)

    def test_import_transfer_to_self_rejected(self):
        rows = [{"date": "2026-01-05", "payee": "Move", "amount_cents": 700,
                 "memo": "", "category": "", "status": "c",
                 "transfer": "Checking"}]
        with self.assertRaises(ValueError):
            self.repo.import_transactions(self.acct, rows)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM transactions").fetchone()[0], 0)

    def test_import_category_path_and_payee_memory(self):
        rows = [{"date": "2026-01-05", "payee": "Spar", "amount_cents": -1200,
                 "memo": "", "category": "Food : Groceries", "status": "c"}]
        self.repo.import_transactions(self.acct, rows)
        tx = self.conn.execute(
            "SELECT category_id FROM transactions").fetchone()
        self.assertEqual(tx["category_id"], self.cat_id("Groceries"))
        self.assertEqual(self.repo.payee_last_category("Spar"),
                         self.cat_id("Groceries"))

    def test_net_worth_includes_securities_at_latest_price(self):
        inv = self.repo.add_account("Broker", "investment", 0)
        invops = Investments(self.conn)
        sec = invops.add_security("ACME")
        invops.buy(inv, sec, "2026-01-05", 10, 5000)      # 10 @ R50 = 50000 out
        invops.record_price(sec, "2026-01-05", 5200)
        invops.record_price(sec, "2026-02-01", 5500)      # latest
        self.assertEqual(self.repo.securities_value(), 10 * 5500)
        self.assertEqual(self.repo.net_worth(),
                         10000 - 50000 + 10 * 5500)  # checking + broker cash + MV
        # and it is an int, not a float
        self.assertIsInstance(self.repo.net_worth(), int)

    def test_delete_account_with_transfers_bills_and_loans(self):
        # regression: FK references used to block deletion or dangle
        b = Bills(self.conn)
        bill_id = b.add_bill("Rent", "bill", "Landlord", 5000, 1,
                             self.acct, self.cat_id("Rent/Mortgage"))
        Loans(self.conn).add_loan("Car", 100000, 0.10, 60, "2026-01-01",
                                 self.acct)
        self.repo.add_transfer(self.other, self.acct, "2026-01-02", 7000)

        # the repository handles all detaching in one production call
        self.repo.delete_account(self.acct)

        self.assertEqual(len(self.repo.accounts()), 1)
        # surviving transfer leg has no dangling pair/account references
        leg = self.conn.execute(
            "SELECT * FROM transactions WHERE account_id = ?", (self.other,)
        ).fetchone()
        # the surviving leg is the withdrawal side of the transfer
        self.assertEqual(leg["amount_cents"], -7000)
        self.assertIsNone(leg["transfer_pair_id"])
        self.assertIsNone(leg["transfer_account_id"])
        # bill still exists, just unlinked
        self.assertEqual(
            self.conn.execute("SELECT account_id FROM bills WHERE id=?",
                              (bill_id,)).fetchone()["account_id"], None)

    def test_delete_transfer_leg_unlinks_survivor(self):
        # regression: deleting one leg hit an FK violation (or left the
        # survivor wrongly excluded from reports as a "transfer")
        out_id, in_id = self.repo.add_transfer(self.acct, self.other,
                                              "2026-01-10", 5000)
        self.repo.delete_transaction(out_id)
        survivor = self.conn.execute(
            "SELECT * FROM transactions WHERE id = ?", (in_id,)).fetchone()
        self.assertIsNotNone(survivor)
        self.assertIsNone(survivor["transfer_pair_id"])
        self.assertIsNone(survivor["transfer_account_id"])
        # the survivor now counts in reports as a plain deposit
        from argent.core.reports import Reports
        rows = Reports(self.conn).spending_by_category("2026-01-01", "2026-01-31")
        self.assertEqual(len(rows), 0)  # positive amount: not spending; but
        inc = Reports(self.conn).cash_flow(2026)
        self.assertEqual(inc[0]["income"], 5000)

    def test_foreign_keys_enforced_after_connect(self):
        # makes the account-deletion regression test meaningful
        import sqlite3
        pragma = self.conn.execute("PRAGMA foreign_keys").fetchone()[0]
        self.assertEqual(pragma, 1)
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "INSERT INTO transactions (account_id, date, amount_cents) "
                "VALUES (9999, '2026-01-01', -100)")

    def test_reconcile_helpers(self):
        t1 = self.repo.add_transaction(self.acct, "2026-01-05", "A", -2500, None)
        t2 = self.repo.add_transaction(self.acct, "2026-01-06", "B", 5000, None)
        self.assertEqual(len(self.repo.unreconciled(self.acct)), 2)
        self.repo.mark_reconciled([t1])
        self.assertEqual(len(self.repo.unreconciled(self.acct)), 1)
        self.assertEqual(self.repo.unreconciled(self.acct)[0]["id"], t2)
