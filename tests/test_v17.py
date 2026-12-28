"""Regressions for the V0.17 codebase review: data loss, wrong figures and
missing checks. Dates are fixed, so results do not depend on the clock."""

import datetime
import os
import sqlite3

from argent.core import db
from argent.core.bills import Bills
from argent.core.budgets import Budgets
from argent.core.importers import (
    ImportError_, _money_to_cents, _parse_date, _price_to_cents,
    parse_csv, parse_ofx, parse_qif,
)
from argent.core.investments import Investments
from argent.core.loans import Loans, monthly_payment
from argent.core.reports import Reports
from argent.core.repository import Repository
from tests.harness import ArgentTestCase


class V17Case(ArgentTestCase):
    def setUp(self):
        super().setUp()
        self.repo = Repository(self.conn)
        self.chq = self.repo.add_account("Cheque", "checking")
        self.sav = self.repo.add_account("Savings", "savings")

    def balances(self):
        return (self.repo.account_balance(self.chq),
                self.repo.account_balance(self.sav))


class TestDataLoss(V17Case):
    def test_copying_an_empty_month_keeps_the_budget(self):
        b = Budgets(self.conn)
        b.set_budget(self.cat_id("Groceries"), "2026-02", 9000)
        self.assertEqual(b.copy_budget("2026-01", "2026-02"), 0)
        self.assertEqual(b.totals("2026-02")["expenses"]["budgeted"], 9000)

    def test_backup_onto_the_open_file_is_refused(self):
        link = os.path.join(self._tmp.name, "link.money")
        os.symlink(self.db_path, link)
        for path in (self.db_path, link):
            with self.subTest(path=path), self.assertRaises(ValueError):
                db.backup_database(self.conn, path)

    def test_backup_is_complete(self):
        path = os.path.join(self._tmp.name, "copy.money")
        db.backup_database(self.conn, path)
        copy = db.connect(path)
        self.addCleanup(copy.close)
        self.assertEqual(len(Repository(copy).accounts()), 2)

    def _old_file(self):
        """A file whose accounts table predates investment accounts."""
        path = os.path.join(self._tmp.name, "old.money")
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
        conn.executescript(db.SCHEMA.replace(", 'investment'", ""))
        conn.execute("INSERT INTO accounts (name, type) VALUES ('Old', 'checking')")
        conn.execute("INSERT INTO transactions (account_id, date, amount_cents) "
                     "VALUES (1, '2026-01-01', -1000)")
        conn.commit()
        return path, conn

    def test_interrupted_migration_keeps_accounts(self):
        path, conn = self._old_file()

        def deny_rename(action, *_):
            return (sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_ALTER_TABLE
                    else sqlite3.SQLITE_OK)
        conn.set_authorizer(deny_rename)
        with self.assertRaises(sqlite3.DatabaseError):
            db._migrate(conn)
        conn.close()
        reopened = db.connect(path)
        self.addCleanup(reopened.close)
        self.assertEqual([a["name"] for a in Repository(reopened).accounts()], ["Old"])
        Repository(reopened).add_account("Broker", "investment")
        self.assertEqual(reopened.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_accounts_stranded_by_older_versions_are_recovered(self):
        path, conn = self._old_file()
        conn.executescript(
            "PRAGMA foreign_keys = OFF;"
            "CREATE TABLE accounts_new AS SELECT * FROM accounts;"
            "DROP TABLE accounts;")
        conn.close()
        reopened = db.connect(path)
        self.addCleanup(reopened.close)
        self.assertEqual(Repository(reopened).account_balance(1), -1000)


class TestTransferImport(V17Case):
    CHQ = "!Type:Bank\nD2026-01-05\nT-100.00\nPMove\nL[Savings]\n^\n"
    SAV = "!Type:Bank\nD2026-01-05\nT100.00\nPMove\nL[Cheque]\n^\n"

    def test_reimport_and_other_side_add_nothing(self):
        for acct, text, want in ((self.chq, self.CHQ, 1), (self.chq, self.CHQ, 0),
                                 (self.sav, self.SAV, 0)):
            r = self.repo.import_transactions(acct, parse_qif(text))
            self.assertEqual(r["imported"], want)
        self.assertEqual(self.balances(), (-10000, 10000))

    def test_two_identical_transfers_both_import(self):
        rows = parse_qif(self.CHQ + self.CHQ)
        self.assertEqual(self.repo.import_transactions(self.chq, rows)["imported"], 2)
        self.assertEqual(self.repo.import_transactions(self.chq, rows)["skipped"], 2)
        self.assertEqual(self.balances(), (-20000, 20000))


class TestMultiAccountQif(V17Case):
    @staticmethod
    def section(name, body):
        return f"!Account\nN{name}\nTBank\n^\n!Type:Bank\n{body}"

    def text(self, second="Savings"):
        return (self.section("Cheque", "D2026-01-05\nT-100.00\nPMove\nL[Savings]\n^\n"
                                       "D2026-01-06\nT-5.00\nPShop\n^\n")
                + self.section(second, "D2026-01-05\nT100.00\nPMove\nL[Cheque]\n^\n"
                                       "D2026-01-07\nT1.00\nPInterest\n^\n"))

    def test_rows_go_to_their_own_account(self):
        # the transfer appears on both sides of the file but happened once,
        # whether or not duplicates are skipped
        for skip in (True, False):
            with self.subTest(skip_duplicates=skip):
                self.conn.execute("DELETE FROM transactions")
                self.conn.commit()
                self.repo.import_transactions(
                    self.chq, parse_qif(self.text()), skip_duplicates=skip)
                self.assertEqual(self.balances(), (-10500, 10100))

    def test_unknown_account_refuses_the_file(self):
        with self.assertRaises(ValueError):
            self.repo.import_transactions(self.chq, parse_qif(self.text("Nope")))
        self.assertEqual(self.balances(), (0, 0))

    def test_single_account_file_goes_to_the_chosen_account(self):
        rows = parse_qif(self.section("Bank's own name", "D2026-01-06\nT-5\nPShop\n^\n"))
        self.repo.import_transactions(self.chq, rows)
        self.assertEqual(self.balances(), (-500, 0))


class TestSplits(V17Case):
    QIF = ("!Type:Bank\nD2026-01-05\nT-100.00\nPStore\nLFood:Groceries\n"
           "SFood:Groceries\nEveg\n$-60.00\nSHealth\n$-30.00\n^\n")

    def imported(self):
        self.repo.import_transactions(self.chq, parse_qif(self.QIF))
        return self.repo.transactions_for(self.chq)[0]

    def test_split_reaches_reports_and_budget(self):
        tx = self.imported()
        self.assertEqual((tx["amount_cents"], tx["is_split"]), (-10000, 1))
        want = {"Groceries": 6000, "Health": 3000, "Uncategorized": 1000}
        rows = Reports(self.conn).spending_by_category("2026-01-01", "2026-01-31")
        self.assertEqual({r["category"]: r["amount_cents"] for r in rows}, want)
        self.assertEqual(Reports(self.conn).cash_flow(2026)[0]["expenses"], 10000)
        actual = {r["name"]: r["actual"] for r in Budgets(self.conn).budget_rows("2026-01")}
        self.assertEqual((actual["Groceries"], actual["Health"]), (-6000, -3000))
        again = self.repo.import_transactions(self.chq, parse_qif(self.QIF))
        self.assertEqual(again, {"imported": 0, "skipped": 1})

    def test_editing_a_split(self):
        tx = self.imported()["id"]
        health = self.cat_id("Health")

        def lines():
            return self.conn.execute("SELECT COUNT(*) FROM splits").fetchone()[0]
        self.repo.update_transaction(tx, "2026-01-06", "Shop", -10000, None)
        self.assertEqual(lines(), 3)
        with self.assertRaises(ValueError):
            self.repo.update_transaction(tx, "2026-01-06", "Shop", -9000, None)
        self.repo.update_transaction(tx, "2026-01-06", "Shop", -9000, health,
                                     replace_splits=True)
        self.assertEqual(lines(), 0)
        self.assertEqual(Reports(self.conn).cash_flow(2026)[0]["expenses"], 9000)

    def test_transfer_inside_a_split(self):
        text = ("!Type:Bank\nD2026-01-05\nT-100.00\nPStore\n"
                "SHealth\n$-60.00\nS[Savings]\n$-40.00\n^\n")
        for want in (2, 0):
            r = self.repo.import_transactions(self.chq, parse_qif(text))
            self.assertEqual(r["imported"], want)
        self.assertEqual(self.balances(), (-10000, 4000))
        self.assertEqual(Reports(self.conn).cash_flow(2026)[0]["expenses"], 6000)

    def test_split_must_add_up(self):
        with self.assertRaises(ValueError):
            self.repo.add_transaction(self.chq, "2026-01-05", "X", -100, None,
                                      splits=[(None, "", -50)])


class TestParsing(ArgentTestCase):
    def amounts(self, *debits):
        text = "date,debit,credit\n" + "".join(
            f"2026-01-05,{d},\n" for d in debits) + "2026-01-06,,20.00\n"
        return [r["amount_cents"] for r in parse_csv(
            text, {"date": 0, "debit": 1, "credit": 2})]

    def test_debit_column_sign_conventions(self):
        self.assertEqual(self.amounts("50.00", "1.00"), [-5000, -100, 2000])
        self.assertEqual(self.amounts("-50.00", "-1.00"), [-5000, -100, 2000])
        # a negative among positive debits is a reversal
        self.assertEqual(self.amounts("50.00", "-1.00"), [-5000, 100, 2000])

    def test_money_spaces_and_minus(self):
        self.assertEqual(_money_to_cents("R\u00a01\u00a0500,25"), 150025)
        self.assertEqual(_money_to_cents("1\u202f500,25"), 150025)
        self.assertEqual(_money_to_cents("\u2212 50.00"), -5000)

    def test_prices_keep_fractions_of_a_cent(self):
        for text, want in (("1.2345", 123.45), ("1,2345", 123.45),
                           ("0,123", 12.3), ("1,234", 123400), ("55.00", 5500)):
            with self.subTest(text=text):
                self.assertEqual(_price_to_cents(text), want)
        with self.assertRaises(ImportError_):
            _price_to_cents("1e999")

    def test_two_digit_years(self):
        self.assertEqual(_parse_date("01/02/99", "dmy"), "1999-02-01")
        self.assertEqual(_parse_date("01/02/26", "dmy"), "2026-02-01")

    def test_ofx_entities(self):
        row = parse_ofx("<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20260105<TRNAMT>-5\n"
                        "<NAME>M&amp;S</STMTTRN>")[0]
        self.assertEqual(row["payee"], "M&S")


class TestReportsAndCategories(V17Case):
    def test_refund_reduces_spending_everywhere(self):
        groc = self.cat_id("Groceries")
        self.repo.add_transaction(self.chq, "2026-01-05", "Shop", -50000, groc)
        self.repo.add_transaction(self.chq, "2026-01-06", "Shop", 20000, groc)
        rows = Reports(self.conn).spending_by_category("2026-01-01", "2026-01-31")
        self.assertEqual([r["amount_cents"] for r in rows], [30000])
        month = Reports(self.conn).cash_flow(2026)[0]
        self.assertEqual((month["income"], month["expenses"]), (0, 30000))
        self.assertEqual(
            Budgets(self.conn).totals("2026-01")["expenses"]["actual"], 30000)

    def test_budget_survives_a_new_subcategory(self):
        health = self.cat_id("Health")
        b = Budgets(self.conn)
        b.set_budget(health, "2026-01", 9000)
        self.repo.add_transaction(self.chq, "2026-01-05", "Dr", -7000, health)
        before = b.totals("2026-01")
        self.repo.add_category("Dentist", health)
        self.assertEqual(b.totals("2026-01"), before)

    def test_duplicate_categories_refused_at_every_level(self):
        gifts = self.repo.add_category("Gifts")
        food = self.cat_id("Food")
        for call in (lambda: self.repo.add_category("Gifts"),
                     lambda: self.repo.add_category(" Groceries ", food),
                     lambda: self.repo.rename_category(gifts, "Income"),
                     lambda: self.repo.add_category("  ")):
            with self.assertRaises(ValueError):
                call()
        self.repo.rename_category(gifts, "Gifts")  # its own name is fine
        self.repo.add_category("Gifts", food)      # another level is fine


class TestLoanSchedule(V17Case):
    def test_last_payment_is_never_doubled(self):
        loans = Loans(self.conn)
        for principal in (100000, 1234567, 25000000):
            for rate in (0.0, 0.03, 0.105, 0.18):
                for term in (3, 12, 60, 240):
                    with self.subTest(principal=principal, rate=rate, term=term):
                        loan = loans.add_loan("L", principal, rate, term, "2026-01-01")
                        rows = loans.schedule(loan)
                        pmt = monthly_payment(principal, rate, term)
                        self.assertEqual(len(rows), term)
                        self.assertEqual(rows[-1]["balance"], 0)
                        self.assertLess(rows[-1]["payment"], pmt * 1.25)

    def test_last_payment_after_extra_principal(self):
        loans = Loans(self.conn)
        loan = loans.add_loan("L", 10000000, 0.105, 60, "2026-01-01")
        pmt = monthly_payment(10000000, 0.105, 60)
        loans.record_payment(loan, "2026-01-01", pmt, 500000)
        self.assertLess(loans.schedule(loan)[-1]["payment"], pmt * 1.05)

    def test_bad_input_refused(self):
        loans = Loans(self.conn)
        loan = loans.add_loan("L", 1000000, 0.12, 12, "2026-01-01", self.chq)
        with self.assertRaises(ValueError):
            loans.record_payment(loan, "2026-01-01", 90000, -50000)
        self.assertEqual(self.repo.account_balance(self.chq), 0)
        for rate in (float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                loans.add_loan("L", 1000000, rate, 12, "2026-01-01")


class TestOverdueBills(V17Case):
    def setUp(self):
        super().setUp()
        self.bills = Bills(self.conn)
        self.bill = self.bills.add_bill("Rent", "bill", "L", 100, 1, self.chq, None)
        self.conn.execute("UPDATE bills SET created_at = '2026-01-15 12:00:00'")
        self.conn.commit()

    def due(self, *today):
        return [(b["due"], b["days_away"])
                for b in self.bills.upcoming(45, datetime.date(*today))]

    def test_missed_bill_stays_until_paid_or_skipped(self):
        self.assertEqual(self.due(2026, 1, 20), [("2026-02-01", 12)])
        self.assertEqual(self.due(2026, 3, 5), [("2026-02-01", -32)])
        self.bills.post(self.bill, datetime.date(2026, 2, 1))
        self.assertEqual(self.due(2026, 3, 5), [("2026-03-01", -4)])
        self.assertEqual(self.bills.skip(self.bill, datetime.date(2026, 3, 5)), "2026-03-01")
        self.assertEqual(self.due(2026, 3, 5), [("2026-04-01", 27)])

    def test_later_occurrence_cannot_jump_an_overdue_one(self):
        with self.assertRaises(ValueError):
            self.bills.post(self.bill, datetime.date(2026, 3, 1))


class TestInvestments(V17Case):
    def setUp(self):
        super().setUp()
        self.inv = Investments(self.conn)
        self.broker = self.repo.add_account("Broker", "investment")
        self.sec = self.inv.add_security("FUND")

    def prices(self):
        return [(r["date"], r["price_cents"]) for r in self.inv.price_history(self.sec)]

    def test_fractional_price(self):
        self.inv.buy(self.broker, self.sec, "2026-01-05", 10000, 123.45)
        self.inv.record_price(self.sec, "2026-01-05", 123.45)
        self.assertEqual(self.repo.account_balance(self.broker), -1234500)
        self.assertEqual(self.inv.holdings()[0]["market_value"], 1234500)
        self.assertEqual(self.repo.net_worth(), 0)
        kind = self.conn.execute(
            "SELECT DISTINCT typeof(amount_cents) FROM transactions").fetchone()[0]
        self.assertEqual(kind, "integer")
        with self.assertRaises(ValueError):
            self.inv.record_price(self.sec, "2026-01-05", float("nan"))

    def test_price_csv_dates_and_decimal_commas(self):
        self.inv.import_prices_csv("FUND,03/04/2026,10.00")
        self.assertEqual(self.prices()[0], ("2026-04-03", 1000))
        self.inv.import_prices_csv("FUND,03/04/2027,10.00", date_pref="mdy")
        self.assertEqual(self.prices()[0], ("2027-03-04", 1000))
        self.inv.import_prices_csv('FUND,2028-01-01,"12,50"')
        self.assertEqual(self.prices()[0], ("2028-01-01", 1250))
        self.inv.import_prices_csv("symbol;date;price\nFUND;2029-01-01;12,75")
        self.assertEqual(self.prices()[0], ("2029-01-01", 1275))
        with self.assertRaises(ValueError):
            self.inv.import_prices_csv("FUND,2030-01-01,12,50")

    def test_backdated_sale_needs_units_on_that_date(self):
        self.inv.buy(self.broker, self.sec, "2026-02-01", 10, 100)
        with self.assertRaises(ValueError):
            self.inv.sell(self.broker, self.sec, "2026-01-15", 5, 100)
        self.inv.sell(self.broker, self.sec, "2026-03-01", 8, 100)
        with self.assertRaises(ValueError):  # 8 of the 10 are sold in March
            self.inv.sell(self.broker, self.sec, "2026-02-15", 5, 100)
        self.inv.sell(self.broker, self.sec, "2026-02-15", 2, 100)

    def test_buy_that_was_sold_cannot_be_deleted(self):
        buy = self.inv.buy(self.broker, self.sec, "2026-01-05", 10, 100)
        sell = self.inv.sell(self.broker, self.sec, "2026-01-06", 10, 100)
        with self.assertRaises(ValueError):
            self.repo.delete_transaction(buy)
        self.repo.delete_transaction(sell)
        self.repo.delete_transaction(buy)
        self.assertEqual(self.inv.holdings(), [])
