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
