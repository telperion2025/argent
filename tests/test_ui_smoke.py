"""Offscreen Qt smoke tests.

These run ONLY where PySide6 is installed (CI does; the sandbox cannot).
They instantiate every window and dialog — the crash-prone __init__ paths
that byte-compilation cannot check — and exercise non-modal logic.
Modal exec() paths are deliberately avoided.

The suite skips silently when PySide6 is missing, so `run_tests.py` stays
green on machines without Qt while CI exercises the real widgets.
"""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    import PySide6  # noqa: F401
    HAVE_QT = True
except ImportError:
    HAVE_QT = False


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class TestUISmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    @classmethod
    def tearDownClass(cls):
        # Delete every surviving top-level widget WHILE the QApplication is
        # still alive. Letting them die during interpreter shutdown, after
        # Qt has packed up, is a classic source of flaky SIGSEGV exits.
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None:
            for w in app.topLevelWidgets():
                w.deleteLater()
            app.processEvents()

    def setUp(self):
        import tempfile
        from moneyclone.core.db import connect
        from moneyclone.core.repository import Repository
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self._tmp.name, "smoke.money")
        self.conn = connect(self.db_path)
        self.repo = Repository(self.conn)
        self.acct = self.repo.add_account("Smoke Checking", "checking", 10000)
        self.repo.add_transaction(self.acct, "2026-01-05", "Spar", -2500,
                                  self.repo.find_category_by_path("Food : Groceries"))
        self.invest = self.repo.add_account("Smoke Broker", "investment", 0)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def _win(self):
        from moneyclone.ui.main_window import MainWindow
        win = MainWindow(self.db_path)
        self.addCleanup(win.close)
        return win

    def test_main_window_constructs(self):
        win = self._win()
        self.assertEqual(win.windowTitle(), "Argent")

    def test_account_selection_and_register(self):
        win = self._win()
        win._on_account_selected.__self__  # exists
        # select via the item map built by _reload_accounts
        item = win._acct_items[self.acct]
        win.account_tree.setCurrentItem(item)
        self.assertEqual(win.current_account_id, self.acct)
        self.assertIsNotNone(win.table.model())
        self.assertEqual(win.model.rowCount(), 2)  # 1 tx + empty row

    def test_add_transaction_via_form(self):
        win = self._win()
        win.account_tree.setCurrentItem(win._acct_items[self.acct])
        win.payee_edit.setText("Pick n Pay")
        win.amount_edit.setText("12,50")  # SA comma decimal
        win.direction.setCurrentIndex(0)
        win.add_transaction()
        rows = self.repo.transactions_for(self.acct)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[-1]["amount_cents"], -1250)

    def test_budget_window_constructs(self):
        from moneyclone.ui.budget_window import BudgetWindow
        w = BudgetWindow(self.repo)
        w.close()

    def test_budget_edit_decimal_comma(self):
        # the grid must let _money_to_cents handle separators: stripping
        # commas used to turn "R150,00" into R15,000.00 (100x too large)
        from PySide6.QtCore import Qt
        from moneyclone.ui.budget_window import BudgetWindow
        w = BudgetWindow(self.repo)
        idx = w.model.index(0, 1)
        cat_id = w.model._rows[0]["category_id"]
        self.assertTrue(w.model.setData(idx, "R150,00", Qt.EditRole))
        row = self.conn.execute(
            "SELECT amount_cents FROM budgets WHERE category_id = ? AND month = ?",
            (cat_id, w._month())).fetchone()
        self.assertEqual(row["amount_cents"], 15000)
        self.assertTrue(w.model.setData(idx, "1,000", Qt.EditRole))
        row = self.conn.execute(
            "SELECT amount_cents FROM budgets WHERE category_id = ? AND month = ?",
            (cat_id, w._month())).fetchone()
        self.assertEqual(row["amount_cents"], 100000)
        w.close()

    def test_reports_window_all_reports(self):
        from moneyclone.ui.reports_window import ReportsWindow
        w = ReportsWindow(self.repo)
        for row in range(w.report_list.count()):
            w.report_list.setCurrentRow(row)
        w.close()

    def test_portfolio_window(self):
        from moneyclone.ui.portfolio_window import PortfolioWindow
        w = PortfolioWindow(self.repo)
        w.close()

    def test_loans_window(self):
        from moneyclone.ui.loans_window import LoansWindow
        w = LoansWindow(self.repo)
        w.close()

    def test_bills_window(self):
        from moneyclone.ui.bills_window import BillsWindow
        w = BillsWindow(self.repo)
        w.reload()
        w.close()

    def test_import_dialog(self):
        from moneyclone.ui.import_dialog import ImportDialog
        d = ImportDialog(self.repo)
        d.close()

    def test_categories_dialog(self):
        from moneyclone.ui.categories_dialog import CategoriesDialog
        d = CategoriesDialog(self.repo)
        d.close()

    def test_reconcile_dialog(self):
        from moneyclone.ui.reconcile_dialog import ReconcileDialog
        d = ReconcileDialog(self.repo, self.acct)
        d.check_all()
        d.refresh_summary()
        self.assertEqual(len(d._tx_ids), 1)
        d.close()

    def test_reconcile_load_many_rows_no_slot_errors(self):
        # itemChanged fires during _load(); refresh_summary() must not
        # dereference checkbox items for rows that are not populated yet
        import sys
        from moneyclone.ui.reconcile_dialog import ReconcileDialog
        for i in range(4):
            self.repo.add_transaction(self.acct, f"2026-01-{10 + i:02d}",
                                      f"Payee {i}", -100 * (i + 1), None)
        captured = []
        old_hook = sys.excepthook
        sys.excepthook = lambda *args: captured.append(args)
        try:
            d = ReconcileDialog(self.repo, self.acct)
            d.check_all()
            d.refresh_summary()
            self.assertEqual(len(d._tx_ids),
                             len(self.repo.unreconciled(self.acct)))
            d.close()
        finally:
            sys.excepthook = old_hook
        self.assertEqual(captured, [],
                         [f"{a[0].__name__}: {a[1]}" for a in captured])

    def test_transfer_via_form(self):
        other = self.repo.add_account("Smoke Savings", "savings", 0)
        win = self._win()
        win.account_tree.setCurrentItem(win._acct_items[self.acct])
        win.payee_edit.setText("Whatever")
        win.amount_edit.setText("100")
        idx = win.transfer_combo.findData(other)
        win.transfer_combo.setCurrentIndex(idx)
        win.add_transaction()
        self.assertEqual(self.repo.account_balance(other), 10000)

    def test_deposit_direction_reverses_transfer(self):
        other = self.repo.add_account("Smoke Savings", "savings", 10000)
        win = self._win()
        win.account_tree.setCurrentItem(win._acct_items[self.acct])
        win.payee_edit.setText("Money back")
        win.amount_edit.setText("100")
        win.direction.setCurrentIndex(1)  # Deposit: money arrives here
        idx = win.transfer_combo.findData(other)
        win.transfer_combo.setCurrentIndex(idx)
        self.assertIn("Transfer from Smoke Savings",
                      win.transfer_combo.currentText())
        win.add_transaction()
        # 10000 opening - 2500 seeded expense + 10000 deposited transfer
        self.assertEqual(self.repo.account_balance(self.acct), 17500)
        self.assertEqual(self.repo.account_balance(other), 0)

    def test_new_account_dialog_rejects_nonfinite_amount(self):
        from moneyclone.ui.main_window import NewAccountDialog
        dlg = NewAccountDialog()
        dlg.name.setText("Bad")
        dlg.start.setText("inf")
        self.assertIsNone(dlg.values()[2])
        dlg.close()

    def test_category_delete_guards_budget_history(self):
        from unittest.mock import patch
        from PySide6.QtWidgets import QMessageBox
        from moneyclone.core.budgets import Budgets
        from moneyclone.ui.categories_dialog import CategoriesDialog
        cat_id = self.repo.find_category_by_path("Food : Groceries")
        Budgets(self.conn).set_budget(cat_id, "2026-11", 10000)
        d = CategoriesDialog(self.repo)
        d.tree.setCurrentItem(d._items[cat_id])
        with patch.object(QMessageBox, "warning") as warning:
            d.delete()
        warning.assert_called_once()
        self.assertIsNotNone(self.conn.execute(
            "SELECT id FROM categories WHERE id = ?", (cat_id,)).fetchone())
        row = next(r for r in Budgets(self.conn).budget_rows("2026-11")
                   if r["category_id"] == cat_id)
        self.assertEqual(row["budgeted"], 10000)
        d.close()

    def test_negative_price_warns_instead_of_crashing(self):
        from unittest.mock import patch
        from PySide6.QtWidgets import QInputDialog, QMessageBox
        from moneyclone.core.investments import Investments
        from moneyclone.ui.portfolio_window import PortfolioWindow
        inv = Investments(self.conn)
        sec = inv.add_security("ACME")
        w = PortfolioWindow(self.repo)
        with patch.object(QInputDialog, "getItem",
                          side_effect=[("Single price…", True), ("ACME", True)]), \
             patch.object(QInputDialog, "getText",
                          return_value=("-10.00", True)), \
             patch.object(QMessageBox, "warning") as warning:
            w.update_prices()
        warning.assert_called_once()
        self.assertIsNone(inv.latest_price(sec))
        w.close()

    def test_portfolio_red_colour_only_on_negative_column(self):
        from moneyclone.core.investments import Investments
        from moneyclone.ui.portfolio_window import PortfolioWindow
        inv = Investments(self.conn)
        sec = inv.add_security("LOSS")
        inv.buy(self.invest, sec, "2026-01-05", 10, 5000)
        inv.sell(self.invest, sec, "2026-02-05", 10, 4000)
        w = PortfolioWindow(self.repo)
        unrealized = w.table.item(0, 6)
        realized = w.table.item(0, 7)
        self.assertNotEqual(unrealized.foreground().color().name(), "#b22222")
        self.assertEqual(realized.foreground().color().name(), "#b22222")
        w.close()
