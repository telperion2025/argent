"""The windows of the features of V0.19, driven offscreen."""

import csv
import lzma
import os
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from tests.test_money_import import SAMPLE, FakeMoney
from tests.test_ui_session import SessionTestCase


def run(action):
    """A dialog's exec: fill it in with action, then press OK."""
    def fake(dlg):
        action(dlg)
        dlg.accept()
        return dlg.result()
    return fake


class TestWindows(SessionTestCase):
    def setUp(self):
        super().setUp()
        self.win = self.start("Cheque", "Savings")
        self.conn, self.repo = self.win.conn, self.win.repo
        self.cheque, self.savings = (a["id"] for a in self.repo.accounts())
        self.win._reload_accounts()
        self.win.account_tree.setCurrentItem(self.win._acct_items[self.cheque])

    def category(self, name):
        return self.conn.execute("SELECT id FROM categories WHERE name = ?",
                                 (name,)).fetchone()["id"]

    def test_split_in_the_entry_form_and_editor(self):
        from PySide6.QtWidgets import QDialog, QMessageBox, QPushButton
        from argent.ui.split_dialog import SplitDialog
        food, fuel = self.category("Groceries"), self.category("Fuel")

        def fill(*lines):
            def action(dlg):
                dlg.table.setRowCount(0)
                for cat, text in lines:
                    dlg.add_line(cat)
                    dlg.table.cellWidget(dlg.table.rowCount() - 1, 2).setText(text)
            return action
        self.win.payee_edit.setText("Shop")
        self.win.amount_edit.setText("100")
        with patch.object(SplitDialog, "exec", run(fill((food, "120"), (fuel, "-20")))):
            self.win.add_split()
        [tx] = self.repo.transactions_for(self.cheque)
        self.assertEqual(tx["amount_cents"], -10000)
        self.assertEqual(self.repo.splits_of(tx["id"]),
                         [(food, "", -12000), (fuel, "", 2000)])

        with patch.object(QMessageBox, "warning") as warn:
            dlg = SplitDialog(self.repo, -10000, [(food, "", -4000)])
            dlg.accept()
            self.assertIn("two lines", warn.call_args.args[2])
            dlg.table.cellWidget(1, 2).setText("50")
            self.assertEqual(dlg.left.text(), "Left to assign: 10.00")
            dlg.accept()
            self.assertIn("add up", warn.call_args.args[2])
            dlg.table.cellWidget(1, 2).setText("x")
            dlg.accept()
        self.assertEqual(dlg.result(), QDialog.Rejected)

        def edit(dlg):  # the editor, whose Split… button opens the split
            with patch.object(SplitDialog, "exec",
                              run(fill((food, "60"), (fuel, "40")))):
                next(b for b in dlg.findChildren(QPushButton)
                     if b.text() == "Split…").click()
        with patch.object(QDialog, "exec", run(edit)):
            self.win._edit_transaction(tx["id"])
        self.assertEqual(self.repo.splits_of(tx["id"]),
                         [(food, "", -6000), (fuel, "", -4000)])
        self.win.undo()
        self.assertEqual(self.repo.splits_of(tx["id"])[0], (food, "", -12000))

    def test_bills(self):
        from PySide6.QtWidgets import QInputDialog, QMessageBox
        from argent.ui.bills_window import BillDialog, BillsWindow
        from argent.ui.widgets import select
        w = BillsWindow(self.repo)
        soon = (date.today() + timedelta(days=100)).isoformat()

        def new(dlg):
            dlg.name.setText("Water")
            dlg.amount.setText("250")
            select(dlg.frequency, "quarterly")
            dlg.due.setDate(date.fromisoformat(soon))
            dlg.varies.setCurrentIndex(1)
            select(dlg.account, self.cheque)
        with patch.object(BillDialog, "exec", run(new)):
            w.new_bill()
        self.assertEqual(w.table.rowCount(), 0)  # not within 45 days
        w.view.setCurrentIndex(1)
        self.assertEqual([w.table.item(0, c).text() for c in (0, 2, 5, 6)],
                         [soon, "Water", "Every three months", "about -250.00"])
        w.table.selectRow(0)
        with patch.object(QInputDialog, "getText", return_value=("260.50", True)), \
                patch.object(QMessageBox, "information"):
            w.pay_selected()
        self.assertEqual(self.repo.account_balance(self.cheque), -26050)
        due = w._rows[0]["due"]

        def edit(dlg):
            self.assertEqual(dlg.values()["start_date"], due)
            dlg.name.setText("Water and sewer")
            dlg.auto.setChecked(True)
            dlg.auto_days.setValue(5)
        w.table.selectRow(0)
        with patch.object(BillDialog, "exec", run(edit)):
            w.edit_selected()
        self.assertEqual((w._rows[0]["name"], w._rows[0]["due"], w._rows[0]["auto_days"]),
                         ("Water and sewer", due, 5))

    def test_renaming_a_paid_one_time_bill_does_not_restart_it(self):
        from argent.core.bills import Bills
        from argent.ui.bills_window import BillDialog, BillsWindow
        bills = Bills(self.conn)
        bill = bills.add_bill("Once", "bill", "P", 100, None, self.cheque, None,
                              frequency="once", start_date="2024-01-01")
        bills.post(bill, date(2024, 1, 1))
        w = BillsWindow(self.repo)
        w.view.setCurrentIndex(1)
        self.assertEqual(w.table.item(0, 0).text(), "Ended")
        w.table.selectRow(0)
        with patch.object(BillDialog, "exec", run(lambda d: d.name.setText("Done"))):
            w.edit_selected()
        self.assertEqual((w._rows[0]["name"], w._rows[0]["due"]), ("Done", None))

    def test_automatic_bills_are_entered_and_can_be_undone(self):
        from argent.core.bills import Bills
        today = date.today().isoformat()
        with self.win._undoable("Bill"):
            Bills(self.conn).add_bill("Rent", "bill", "", 5000, None, self.cheque, None,
                                      start_date=today, auto_days=0)
        self.win.enter_bills()
        self.assertEqual(self.repo.account_balance(self.cheque), -5000)
        self.assertIn("Rent", self.win.statusBar().currentMessage())
        self.assertEqual(self.win.act_undo.text(), "Undo Automatic Bills")
        self.win.enter_bills()
        self.assertEqual(self.repo.account_balance(self.cheque), -5000)

    def test_edit_loan(self):
        from argent.ui.loans_window import LoanDialog, LoansWindow
        w = LoansWindow(self.repo)
        w.loans.add_loan("Car", 1200000, 0.125, 12, "2024-01-31", self.cheque)
        w.reload_loans()

        def edit(dlg):
            self.assertEqual(dlg.values(), {
                "name": "Car", "principal": "12000.00", "rate": "12.5", "term": "12",
                "start": "2024-01-31", "account_id": self.cheque})
            dlg.term.setText("24")
        with patch.object(LoanDialog, "exec", run(edit)):
            w.edit_loan()
        self.assertEqual(w.loans.loans()[0]["term_months"], 24)
        self.assertEqual(w.table.rowCount(), 24)

    def test_share_gain_choice(self):
        from argent.ui.portfolio_window import PortfolioWindow
        broker = self.repo.add_account("Broker", "investment")
        w = PortfolioWindow(self.repo)
        sec = w.inv.add_security("ABC")
        w.inv.buy(broker, sec, "2024-01-01", 1, 1000, 0)
        w.inv.buy(broker, sec, "2024-01-02", 1, 2000, 0)
        w.inv.sell(broker, sec, "2024-01-03", 1, 3000, 0)
        w.reload()
        self.assertEqual(w.table.item(0, 7).text(), "15.00")
        w.method_combo.setCurrentIndex(1)
        self.assertEqual(w.table.item(0, 7).text(), "20.00")
        self.assertEqual(PortfolioWindow(self.repo).method_combo.currentData(), "fifo")

    def test_reports(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        from argent.ui.reports_window import ReportDialog, ReportsWindow
        from argent.ui.widgets import select
        self.repo.add_transaction(self.cheque, date.today().isoformat(), "Shop",
                                  -123456, self.category("Groceries"))
        self.repo.add_transaction(self.savings, date.today().isoformat(), "Cafe",
                                  -100, None)
        w = ReportsWindow(self.repo)
        self.assertFalse(w.btn_edit.isEnabled())

        def new(dlg):
            dlg.name.setText("By payee")
            select(dlg.group, "payee")
            dlg.accounts.item(0).setCheckState(Qt.Checked)
        with patch.object(ReportDialog, "exec", run(new)):
            w.new_report()
        self.assertEqual(w.report_list.count(), 4)
        self.assertIn("By payee", w.heading.text())
        out = self.dir / "report"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(out), "")):
            w.export()
        with open(f"{out}.csv", newline="", encoding="utf-8-sig") as f:
            self.assertEqual(list(csv.reader(f)),
                             [["Payee", "Amount"], ["Shop", "1234.56"]])
        for kind in ("cash_flow", "net_worth"):
            def edit(dlg):
                self.assertEqual(dlg.accounts.chosen(), [self.cheque])
                select(dlg.kind, kind)
                select(dlg.period, "last_24_months")
            with patch.object(ReportDialog, "exec", run(edit)):
                w.edit_report()
            self.assertEqual(w.table.rowCount(), 24)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            w.delete_report()
        self.assertEqual(w.report_list.count(), 3)
        self.assertEqual(w.report_list.currentRow(), 0)

    def test_closing_an_account(self):
        self.win.close_account()
        self.assertEqual(list(self.win._acct_items), [self.savings])
        self.win.act_show_closed.setChecked(True)
        self.win.account_tree.setCurrentItem(self.win._acct_items[self.cheque])
        self.win._update_close_action()
        self.assertEqual(self.win.act_close.text(), "Reopen Account")
        self.win.close_account()
        self.assertEqual(len(self.repo.accounts()), 2)


class TestMoneyFile(SessionTestCase):
    def import_money(self, source, password=("", False)):
        from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox
        shown = []
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(source), "")), \
                patch.object(QFileDialog, "getSaveFileName",
                             return_value=(str(self.dir / "home"), "")), \
                patch.object(QInputDialog, "getText", return_value=password), \
                patch.object(QMessageBox, "exec", lambda b: shown.append(b.text())), \
                patch.object(QMessageBox, "warning",
                             lambda *args: shown.append(args[2])):
            self.session.import_money()
        return shown

    def sample(self):
        source = self.dir / "old.mny"
        source.write_bytes(lzma.decompress(SAMPLE.read_bytes()))
        return source

    def test_opens_as_a_new_file(self):
        self.start("Mine")
        money = FakeMoney(ACCT=[dict(hacct=1, szFull="Cheque", amtOpen=10000)],
                          CAT=[dict(hcat=131, szFull="EXPENSE")])
        with patch.object(self.session, "_read_money", return_value=money):
            [text] = self.import_money(self.dir / "old.mny")
        self.assertIn("Accounts: 1", text)
        self.assertEqual(self.session.path, self.dir / "home.money")
        self.assertEqual(self.accounts(), ["Cheque"])
        # it does not replace a file that exists
        with patch.object(self.session, "_read_money", return_value=money):
            [text] = self.import_money(self.dir / "old.mny")
        self.assertIn("already exists", text)

    def test_password(self):
        self.start()
        self.assertEqual(self.import_money(self.sample()), [])  # cancelled
        self.assertEqual(self.session.path, self.path)
        with patch("argent.core.money_import.import_money",
                   side_effect=TypeError("odd")) as used, \
                self.assertLogs(level="ERROR"):
            [text] = self.import_money(self.sample(), ("Test12345", True))
        used.assert_called_once()
        self.assertIn("could not be brought over", text)
        self.assertEqual(self.session.path, self.path)
        self.assertEqual([p for p in os.listdir(self.dir) if "home" in p], [])

    def test_not_a_money_file(self):
        self.start()
        other = Path(self.dir) / "x.mny"
        other.write_text("hello")
        [text] = self.import_money(other)
        self.assertIn("not a Microsoft Money file", text)


if __name__ == "__main__":
    unittest.main()
