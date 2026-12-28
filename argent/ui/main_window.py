"""Main window: Money-style layout with account list on the left and the
checkbook register on the right, plus a new-transaction form and dialogs.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QSplitter, QTreeWidget, QTreeWidgetItem, QTableView, QHeaderView,
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QComboBox,
    QPushButton, QMessageBox, QDialog, QFormLayout, QDialogButtonBox, QMenu,
    QFileDialog,
)

from .. import __version__
from ..core import files
from ..core.db import backup_database, connect
from ..core.undo import UndoStack
from ..core.bills import Bills
from ..core.repository import Repository
from ..core.importers import _money_to_cents, ImportError_ as ParseError
from .register_model import RegisterModel, cents_to_str
from .budget_window import BudgetWindow
from .categories_dialog import CategoriesDialog
from .reports_window import ReportsWindow
from .import_dialog import ImportDialog
from .portfolio_window import PortfolioWindow
from .loans_window import LoansWindow
from .reconcile_dialog import ReconcileDialog
from .bills_window import BillsWindow
from .split_dialog import SplitDialog
from .widgets import category_combo, category_label, date_edit, iso_date
from .help_window import HelpWindow, manual_path

ACCOUNT_TYPE_LABELS = {
    "checking": "Checking", "savings": "Savings", "credit": "Credit Card",
    "cash": "Cash", "investment": "Investment",
    "asset": "Asset (such as a house)", "liability": "Liability (something owed)"}


class NewAccountDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("New Account")
        form = QFormLayout(self)
        self.name = QLineEdit()
        self.type = QComboBox()
        self.type.addItems(ACCOUNT_TYPE_LABELS.values())
        self.start = QLineEdit("0.00")
        form.addRow("Account name:", self.name)
        form.addRow("Type:", self.type)
        form.addRow("Opening balance:", self.start)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def values(self):
        key = list(ACCOUNT_TYPE_LABELS)[self.type.currentIndex()]
        try:
            cents = _money_to_cents(self.start.text())
        except ParseError:
            cents = None
        return self.name.text(), key, cents


class MainWindow(QMainWindow):
    def __init__(self, db_path, conn=None, session=None):
        """session is the running app; without one (in tests) the commands
        that open other files are left out."""
        super().__init__()
        self.setWindowTitle(
            f"Argent: {Path(db_path).stem}" if session else "Argent")
        self.resize(1100, 650)
        self.path = str(db_path)
        self.session = session
        self.conn = conn or connect(db_path)
        self.undo_stack = UndoStack(self.conn)
        self.repo = Repository(self.conn)
        self.current_account_id = None
        self.model = None

        self._build_menu()
        self._build_ui()
        self._reload_accounts()
        if session is not None:
            # once the window shows, and again for an app that stays open
            QTimer.singleShot(0, self, self.enter_bills)
            self.bill_timer = QTimer(self)
            self.bill_timer.timeout.connect(self.enter_bills)
            self.bill_timer.start(60 * 60 * 1000)

    # ---- UI construction -------------------------------------------------

    def _build_menu(self):
        file_menu = self.menuBar().addMenu("&File")
        if self.session is not None:
            act_new = file_menu.addAction("New File…")
            act_new.triggered.connect(self.session.new_file)
            act_open = file_menu.addAction("Open…")
            act_open.setShortcut(QKeySequence.Open)
            act_open.triggered.connect(self.session.open_other)
            act_money = file_menu.addAction("Open Microsoft Money File…")
            act_money.triggered.connect(self.session.import_money)
            file_menu.addSeparator()
        act_new_acct = file_menu.addAction("New Account…")
        act_new_acct.triggered.connect(self.new_account)
        act_del_acct = file_menu.addAction("Delete Account…")
        act_del_acct.triggered.connect(self.delete_account)
        file_menu.addSeparator()
        act_import = file_menu.addAction("Import…")
        act_import.triggered.connect(self.import_file)
        file_menu.addSeparator()
        act_backup = file_menu.addAction("Save Backup Copy…")
        act_backup.triggered.connect(self.save_backup)
        act_restore = file_menu.addAction("Restore from Backup…")
        act_restore.triggered.connect(self.restore_backup)
        file_menu.addSeparator()
        act_quit = file_menu.addAction("Quit")
        act_quit.triggered.connect(self.close)

        edit_menu = self.menuBar().addMenu("&Edit")
        self.act_undo = edit_menu.addAction("Undo")
        self.act_undo.setShortcut(QKeySequence.Undo)
        self.act_undo.setEnabled(False)
        self.act_undo.triggered.connect(self.undo)

        account_menu = self.menuBar().addMenu("&Account")
        act_recon = account_menu.addAction("Reconcile Account…")
        act_recon.triggered.connect(self.reconcile_account)
        act_unrecon = account_menu.addAction("Clear Reconciliation…")
        act_unrecon.triggered.connect(self.clear_reconciliation)

        account_menu.addSeparator()
        self.act_close = account_menu.addAction("Close Account")
        self.act_close.triggered.connect(self.close_account)
        account_menu.aboutToShow.connect(self._update_close_action)
        self.act_show_closed = account_menu.addAction("Show Closed Accounts")
        self.act_show_closed.setCheckable(True)
        self.act_show_closed.toggled.connect(self._reload_accounts)

        bills_menu = self.menuBar().addMenu("&Bills")
        act_bills = bills_menu.addAction("Bills & Deposits…")
        act_bills.triggered.connect(self.show_bills)

        budget_menu = self.menuBar().addMenu("&Budget")
        act_budget = budget_menu.addAction("View Budget…")
        act_budget.triggered.connect(self.show_budget)
        act_cats = budget_menu.addAction("Categories…")
        act_cats.triggered.connect(self.manage_categories)

        invest_menu = self.menuBar().addMenu("&Investing")
        act_portfolio = invest_menu.addAction("Portfolio…")
        act_portfolio.triggered.connect(self.show_portfolio)

        loans_menu = self.menuBar().addMenu("&Loans")
        act_loans = loans_menu.addAction("Loans…")
        act_loans.triggered.connect(self.show_loans)

        reports_menu = self.menuBar().addMenu("&Reports")
        act_reports = reports_menu.addAction("Reports…")
        act_reports.triggered.connect(self.show_reports)

        help_menu = self.menuBar().addMenu("&Help")
        if manual_path() is not None:
            act_manual = help_menu.addAction("User Manual")
            act_manual.setShortcut(QKeySequence.HelpContents)
            act_manual.triggered.connect(self.show_manual)
        act_about = help_menu.addAction("About Argent")
        act_about.triggered.connect(self.show_about)

    def _build_ui(self):
        splitter = QSplitter(Qt.Horizontal)

        # Left: account list (Money's blue left bar, simplified)
        self.account_tree = QTreeWidget()
        self.account_tree.setHeaderLabel("Accounts")
        self.account_tree.setFixedWidth(240)
        self.account_tree.itemSelectionChanged.connect(self._on_account_selected)
        splitter.addWidget(self.account_tree)

        # Right: register + entry form
        right = QWidget()
        v = QVBoxLayout(right)

        self.title_label = QLabel("Select an account")
        f = self.title_label.font()
        f.setPointSize(16)
        f.setBold(True)
        self.title_label.setFont(f)
        v.addWidget(self.title_label)

        self.table = QTableView()
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableView.NoEditTriggers)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._register_menu)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        v.addWidget(self.table)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)

        # New transaction form
        form = QHBoxLayout()
        self.date_edit = date_edit()
        self.payee_edit = QLineEdit()
        self.payee_edit.setPlaceholderText("Payee")
        self.category_combo = QComboBox()
        self.amount_edit = QLineEdit()
        self.amount_edit.setPlaceholderText("Amount (e.g. -12.50)")
        self.direction = QComboBox()
        self.direction.addItems(["Withdrawal", "Deposit"])
        self.transfer_combo = QComboBox()
        self.transfer_combo.addItem("—", None)
        for a in self.repo.accounts():
            self.transfer_combo.addItem(self._transfer_label(a["name"]), a["id"])
        self.transfer_combo.setToolTip("Select an account to make this a transfer")
        self.direction.currentIndexChanged.connect(self._refresh_transfer_labels)
        btn_add = QPushButton("Add")
        btn_add.clicked.connect(self.add_transaction)
        btn_split = QPushButton("Split…")
        btn_split.setToolTip("Divide the amount over several categories")
        btn_split.clicked.connect(self.add_split)
        for w in (self.date_edit, self.payee_edit, self.category_combo,
                  self.amount_edit, self.direction, self.transfer_combo,
                  btn_split, btn_add):
            form.addWidget(w)
        for combo in (self.category_combo, self.transfer_combo):
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(10)  # leave room for the payee
        self.amount_edit.setMinimumWidth(90)
        self.payee_edit.setMinimumWidth(150)
        form.setStretchFactor(self.payee_edit, 1)
        v.addLayout(form)

        self.setCentralWidget(splitter)
        self.statusBar().showMessage("Ready")

    # ---- Undo and window -------------------------------------------------

    @contextmanager
    def _undoable(self, label: str):
        """Changes made inside the block can be undone as one step."""
        try:
            with self.undo_stack.step(label):
                yield
        finally:
            self._update_undo()

    def _update_undo(self):
        label = self.undo_stack.label()
        self.act_undo.setEnabled(label is not None)
        self.act_undo.setText(f"Undo {label}" if label else "Undo")

    def undo(self):
        label = self.undo_stack.undo()
        self._refresh_all()
        self._update_undo()
        if label:
            self.statusBar().showMessage(f"Undone: {label}", 10000)

    def _refresh_all(self):
        """Show the file again after its contents were replaced."""
        if self.conn.execute("SELECT 1 FROM accounts WHERE id = ?",
                             (self.current_account_id,)).fetchone() is None:
            self._clear_register()
        self._reload_accounts()
        self._on_account_selected()

    def _clear_register(self):
        self.current_account_id = None
        self.table.setModel(None)

    def closeEvent(self, event):
        if self.session is not None:
            self.session.finish()
        super().closeEvent(event)

    def show_manual(self):
        self.manual = HelpWindow(manual_path(), self)
        self.manual.show()

    def show_about(self):
        QMessageBox.about(
            self, "About Argent",
            f"<b>Argent {__version__}</b><br>A personal finance manager.<br><br>"
            f"Your data is in one file on this computer:<br>{self.path}<br><br>"
            "Built with Python and Qt for Python (LGPL).")

    # ---- Slots -----------------------------------------------------------

    def _transfer_label(self, account_name: str) -> str:
        prefix = ("Transfer to " if self.direction.currentIndex() == 0
                  else "Transfer from ")
        return prefix + account_name

    def _refresh_transfer_labels(self):
        """Keep the transfer combo wording in sync with Deposit/Withdrawal."""
        current = self.transfer_combo.currentData()
        self.transfer_combo.blockSignals(True)
        for i in range(1, self.transfer_combo.count()):
            acct_id = self.transfer_combo.itemData(i)
            row = self.conn.execute(
                "SELECT name FROM accounts WHERE id = ?", (acct_id,)
            ).fetchone()
            if row:
                self.transfer_combo.setItemText(i, self._transfer_label(row["name"]))
        idx = self.transfer_combo.findData(current)
        self.transfer_combo.setCurrentIndex(max(idx, 0))
        self.transfer_combo.blockSignals(False)

    def _reload_accounts(self):
        self.account_tree.clear()
        self._acct_items = {}
        group = QTreeWidgetItem(self.account_tree, ["Open accounts"])
        group.setFirstColumnSpanned(True)
        groups = {0: group}
        for acct in self.repo.accounts(self.act_show_closed.isChecked()):
            if acct["archived"] and 1 not in groups:
                groups[1] = QTreeWidgetItem(self.account_tree, ["Closed accounts"])
                groups[1].setFirstColumnSpanned(True)
            bal = self.repo.account_balance(acct["id"])
            item = QTreeWidgetItem(groups[acct["archived"]], [
                f"{acct['name']}   ({cents_to_str(bal)})"
            ])
            item.setData(0, Qt.UserRole, acct["id"])
            self._acct_items[acct["id"]] = item
        self.account_tree.expandAll()
        if self.current_account_id is None:
            self.title_label.setText(
                "Select an account" if self._acct_items
                else "Welcome. Choose File → New Account… to begin.")
        # keep the current account selected across reloads
        if self.current_account_id in self._acct_items:
            self.account_tree.setCurrentItem(self._acct_items[self.current_account_id])
        self._reload_categories()
        current = self.transfer_combo.currentData()
        self.transfer_combo.blockSignals(True)
        self.transfer_combo.clear()
        self.transfer_combo.addItem("—", None)
        for a in self.repo.accounts():
            self.transfer_combo.addItem(self._transfer_label(a["name"]), a["id"])
        idx = self.transfer_combo.findData(current)
        self.transfer_combo.setCurrentIndex(max(idx, 0))
        self.transfer_combo.blockSignals(False)

    def _reload_categories(self):
        self.category_combo.clear()
        self.category_combo.addItem("Uncategorized", None)
        for cat in self.repo.categories():
            self.category_combo.addItem(category_label(cat), cat["id"])

    def _on_account_selected(self):
        items = self.account_tree.selectedItems()
        if not items:
            return
        acct_id = items[0].data(0, Qt.UserRole)
        if acct_id is None:
            return
        self.current_account_id = acct_id
        acct = self.conn.execute(
            "SELECT name, type FROM accounts WHERE id = ?", (acct_id,)
        ).fetchone()
        self.title_label.setText(
            f"{acct['name']} — {ACCOUNT_TYPE_LABELS[acct['type']]}"
        )
        self.model = RegisterModel(self.repo, acct_id)
        self.table.setModel(self.model)
        self.table.resizeColumnsToContents()
        bal = cents_to_str(self.repo.account_balance(acct_id))
        self.statusBar().showMessage(f"Balance: {bal}")

    def add_split(self):
        self.add_transaction(split=True)

    def add_transaction(self, _checked=False, split=False):
        if self.current_account_id is None:
            QMessageBox.information(self, "Argent", "Select an account first.")
            return
        payee = self.payee_edit.text().strip()
        amount_text = self.amount_edit.text().strip()
        if not payee or not amount_text:
            QMessageBox.warning(self, "Argent", "Enter a payee and an amount.")
            return
        try:
            cents = _money_to_cents(amount_text)
        except ParseError:
            QMessageBox.warning(self, "Argent", "Amount must be a number.")
            return
        if self.direction.currentIndex() == 0 and cents > 0:
            cents = -cents
        if self.direction.currentIndex() == 1 and cents < 0:
            cents = -cents
        to_account = self.transfer_combo.currentData()
        splits = None
        if split:
            if to_account is not None:
                QMessageBox.warning(self, "Argent", "A transfer cannot be split.")
                return
            dlg = SplitDialog(self.repo, cents, parent=self)
            if not dlg.exec():
                return
            splits = dlg.splits
        try:
            if to_account is not None and to_account != self.current_account_id:
                # Honour the Withdrawal/Deposit selector: a withdrawal leaves
                # the selected account, a deposit arrives in it.
                if self.direction.currentIndex() == 0:
                    from_id, to_id = self.current_account_id, to_account
                else:
                    from_id, to_id = to_account, self.current_account_id
                with self._undoable("Add Transfer"):
                    self.repo.add_transfer(
                        from_account=from_id,
                        to_account=to_id,
                        date_iso=iso_date(self.date_edit),
                        amount_cents=abs(cents),
                        memo=payee,
                    )
                self.transfer_combo.setCurrentIndex(0)
            elif to_account == self.current_account_id:
                QMessageBox.warning(self, "Argent",
                                    "Choose a different account to transfer to.")
                return
            else:
                with self._undoable("Add Transaction"):
                    self.repo.add_transaction(
                        account_id=self.current_account_id,
                        date_iso=iso_date(self.date_edit),
                        payee_text=payee,
                        amount_cents=cents,
                        category_id=self.category_combo.currentData(),
                        memo="",
                        splits=splits,
                    )
        except ValueError as e:
            QMessageBox.warning(self, "Argent", str(e))
            return
        self.payee_edit.clear()
        self.amount_edit.clear()
        self._on_account_selected()
        self._reload_accounts()

    def _register_menu(self, pos):
        """Right-click on the register: delete a transaction."""
        if self.current_account_id is None or self.model is None:
            return
        idx = self.table.indexAt(pos)
        tx_id = self.model.tx_id_at(idx.row()) if idx.isValid() else None
        if tx_id is None:
            return
        menu = QMenu(self)
        act_delete = menu.addAction("Delete Transaction…")
        act_edit = menu.addAction("Edit Transaction…")
        chosen = menu.exec(self.table.viewport().mapToGlobal(pos))
        if chosen == act_delete:
            self._delete_transaction(tx_id)
        elif chosen == act_edit:
            self._edit_transaction(tx_id)

    def _delete_transaction(self, tx_id: int):
        question = "Delete this transaction?"
        other = self.conn.execute(
            """SELECT a.name FROM transactions t
               JOIN accounts a ON a.id = t.transfer_account_id
               WHERE t.id = ? AND t.transfer_pair_id IS NOT NULL""", (tx_id,)
        ).fetchone()
        if other:
            question = (
                f"This is one side of a transfer with {other['name']}. "
                f"Delete this side only?\n\nThe other side stays in "
                f"{other['name']} as an ordinary transaction and will count "
                "as income or spending. Delete it there too if the transfer "
                "never happened.")
        if QMessageBox.question(
            self, "Argent", question, QMessageBox.Yes | QMessageBox.No,
        ) != QMessageBox.Yes:
            return
        try:
            with self._undoable("Delete Transaction"):
                self.repo.delete_transaction(tx_id)
        except ValueError as e:
            QMessageBox.warning(self, "Argent", f"Cannot delete: {e}")
            return
        self._on_account_selected()
        self._reload_accounts()

    def _edit_transaction(self, tx_id: int):
        """Edit a plain transaction (transfers and trades excluded)."""
        row = self.conn.execute(
            "SELECT * FROM transactions WHERE id = ?", (tx_id,)).fetchone()
        if row is None:
            return
        if row["transfer_account_id"] is not None or row["security_id"] is not None:
            QMessageBox.information(
                self, "Argent",
                "Transfers and investment trades cannot be edited here.")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Edit Transaction")
        form = QFormLayout(dlg)
        when = date_edit(row["date"])
        payee_edit = QLineEdit(row["payee_text"])
        amount_edit = QLineEdit(f"{row['amount_cents'] / 100:.2f}")
        splits = self.repo.splits_of(tx_id)
        category = category_combo(self.repo, row["category_id"])

        def show_split():
            if category.itemData(0) != "split":
                category.insertItem(0, "Split", "split")
            category.setCurrentIndex(0)

        def edit_split():
            nonlocal splits
            try:
                cents = _money_to_cents(amount_edit.text().strip())
            except ParseError:
                QMessageBox.warning(dlg, "Argent", "Amount must be a number.")
                return
            lines = splits or [(category.currentData(), "", cents)]
            split = SplitDialog(self.repo, cents, lines, dlg)
            if split.exec():
                splits = split.splits
                show_split()

        if splits:
            show_split()
        btn_split = QPushButton("Split…")
        btn_split.clicked.connect(edit_split)
        category_row = QHBoxLayout()
        category_row.addWidget(category, 1)
        category_row.addWidget(btn_split)
        memo_edit = QLineEdit(row["memo"] or "")
        form.addRow("Date:", when)
        form.addRow("Payee:", payee_edit)
        form.addRow("Amount:", amount_edit)
        form.addRow("Category:", category_row)
        form.addRow("Memo:", memo_edit)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        form.addRow(buttons)
        while dlg.exec():
            try:
                cents = _money_to_cents(amount_edit.text().strip())
            except ParseError:
                QMessageBox.warning(dlg, "Argent", "Amount must be a number.")
                continue
            keep_split = category.currentData() == "split"
            if keep_split and sum(line[2] for line in splits) != cents:
                QMessageBox.warning(
                    dlg, "Argent", "The split lines do not add up to the amount any "
                    "more. Click Split… to change them, or choose a single category.")
                continue
            try:
                with self._undoable("Edit Transaction"):
                    self.repo.update_transaction(
                        tx_id, iso_date(when), payee_edit.text(), cents,
                        None if keep_split else category.currentData(),
                        memo_edit.text(),
                        replace_splits=True,
                        splits=splits if keep_split else None,
                    )
            except ValueError as e:
                QMessageBox.warning(dlg, "Argent", str(e))
                continue
            self._on_account_selected()
            self._reload_accounts()
            return

    def save_backup(self):
        """Snapshot the open database to a chosen file (safe while open)."""
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Backup", "", "Argent file (*.money)"
        )
        if not path:
            return
        if not path.endswith(".money"):
            path += ".money"
        try:
            backup_database(self.conn, path)
            files.make_private(path)
        except (sqlite3.Error, OSError, ValueError) as e:
            QMessageBox.warning(self, "Argent", f"Backup failed: {e}")
            return
        self.statusBar().showMessage(f"Backup saved: {path}", 10000)

    def restore_backup(self):
        from .session import RestoreDialog
        dlg = RestoreDialog(Path(self.path), self)
        if not dlg.exec() or dlg.chosen is None:
            return
        try:
            before = files.restore_open_file(self.conn, self.path, dlg.chosen)
        except (files.OpenError, sqlite3.Error, OSError, ValueError) as e:
            QMessageBox.warning(self, "Argent", f"The backup was not restored. {e}")
            return
        self.undo_stack.clear()
        self._refresh_all()
        self._update_undo()
        QMessageBox.information(
            self, "Argent",
            "The backup is restored. What you had before is kept in:\n"
            f"{before}")

    def reconcile_account(self):
        if self.current_account_id is None:
            QMessageBox.information(
                self, "Argent", "Select an account to reconcile first."
            )
            return
        with self._undoable("Reconcile"):
            dlg = ReconcileDialog(self.repo, self.current_account_id, self)
            dlg.exec()
        self._on_account_selected()

    def clear_reconciliation(self):
        if self.current_account_id is None:
            QMessageBox.information(
                self, "Argent", "Select an account first.")
            return
        if QMessageBox.question(
            self, "Argent",
            "Mark all reconciled transactions in this account as cleared again?",
            QMessageBox.Yes | QMessageBox.No,
        ) == QMessageBox.Yes:
            with self._undoable("Clear Reconciliation"):
                n = self.repo.clear_reconciled(self.current_account_id)
            self._on_account_selected()
            QMessageBox.information(
                self, "Argent", f"{n} transaction(s) marked cleared.")

    def show_bills(self):
        with self._undoable("Bills Changes"):
            dlg = BillsWindow(self.repo, self)
            dlg.exec()
        self._reload_accounts()
        if self.current_account_id is not None:
            self._on_account_selected()

    def enter_bills(self):
        """Enter the bills that are set to be entered by themselves."""
        if QApplication.activeModalWidget() is not None:
            return  # e.g. the Bills window is open; the next hour will do
        try:
            with self._undoable("Automatic Bills"):
                names = Bills(self.conn).enter_automatic()
        except (sqlite3.Error, ValueError) as e:
            self.statusBar().showMessage(f"Bills were not entered: {e}")
            return
        if names:
            self._refresh_all()
            self.statusBar().showMessage(
                f"Entered automatically: {', '.join(names)}")

    def show_loans(self):
        with self._undoable("Loans Changes"):
            dlg = LoansWindow(self.repo, self)
            dlg.exec()
        self._reload_accounts()

    def show_portfolio(self):
        with self._undoable("Portfolio Changes"):
            dlg = PortfolioWindow(self.repo, self)
            dlg.exec()
        self._reload_accounts()

    def import_file(self):
        with self._undoable("Import"):
            dlg = ImportDialog(self.repo, self)
            dlg.exec()
        self._reload_accounts()
        if self.current_account_id is not None:
            self._on_account_selected()

    def show_reports(self):
        with self._undoable("Report Changes"):
            dlg = ReportsWindow(self.repo, self)
            dlg.exec()

    def show_budget(self):
        with self._undoable("Budget Changes"):
            dlg = BudgetWindow(self.repo, self)
            dlg.exec()
        self._reload_accounts()

    def manage_categories(self):
        with self._undoable("Category Changes"):
            dlg = CategoriesDialog(self.repo, self)
            dlg.exec()
        self._reload_categories()

    def new_account(self):
        dlg = NewAccountDialog(self)
        while dlg.exec():
            name, type_, cents = dlg.values()
            if not name:
                QMessageBox.warning(dlg, "Argent", "Enter an account name.")
                continue
            if cents is None:
                QMessageBox.warning(dlg, "Argent", "Opening balance must be a number.")
                continue
            try:
                with self._undoable("New Account"):
                    self.repo.add_account(name, type_, cents)
            except ValueError as e:
                QMessageBox.warning(dlg, "Argent", str(e))
                continue
            self._reload_accounts()
            return

    def _update_close_action(self):
        row = self.conn.execute("SELECT archived FROM accounts WHERE id = ?",
                                (self.current_account_id,)).fetchone()
        self.act_close.setEnabled(row is not None)
        self.act_close.setText(
            "Reopen Account" if row and row["archived"] else "Close Account")

    def close_account(self):
        """Hide the selected account from lists, or bring it back. Its
        transactions stay and its balance still counts."""
        acct_id = self.current_account_id
        if acct_id is None:
            return
        archived = self.conn.execute("SELECT archived FROM accounts WHERE id = ?",
                                     (acct_id,)).fetchone()["archived"]
        with self._undoable("Reopen Account" if archived else "Close Account"):
            self.repo.set_archived(acct_id, not archived)
        if not archived and not self.act_show_closed.isChecked():
            self._clear_register()
        self._reload_accounts()

    def delete_account(self):
        items = self.account_tree.selectedItems()
        if not items or items[0].data(0, Qt.UserRole) is None:
            QMessageBox.information(self, "Argent", "Select an account to delete.")
            return
        acct_id = items[0].data(0, Qt.UserRole)
        # warn about what will be detached before confirming
        loans = self.conn.execute(
            "SELECT COUNT(*) AS n FROM loans WHERE account_id = ?", (acct_id,)
        ).fetchone()["n"]
        bills = self.conn.execute(
            "SELECT COUNT(*) AS n FROM bills "
            "WHERE account_id = ? OR transfer_account_id = ?", (acct_id, acct_id)
        ).fetchone()["n"]
        warn = ""
        if loans or bills:
            warn = (f"\n\n{loans} loan(s) and {bills} bill(s) are linked to "
                    "this account and will be detached (kept, but no longer "
                    "posting to it).")
        ok = QMessageBox.question(
            self, "Argent",
            "Delete this account and all its transactions?" + warn,
            QMessageBox.Yes | QMessageBox.No,
        )
        if ok == QMessageBox.Yes:
            try:
                with self._undoable("Delete Account"):
                    self.repo.delete_account(acct_id)
            except Exception as e:
                QMessageBox.warning(self, "Argent", f"Could not delete account: {e}")
                return
            self._clear_register()
            self._reload_accounts()
