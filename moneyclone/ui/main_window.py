"""Main window: Money-style layout with account list on the left and the
checkbook register on the right, plus a new-transaction form and dialogs.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt, QDate
from PySide6.QtWidgets import (
    QMainWindow, QSplitter, QTreeWidget, QTreeWidgetItem, QTableView, QHeaderView,
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QDateEdit, QComboBox,
    QPushButton, QMessageBox, QDialog, QFormLayout, QDialogButtonBox,
)

from ..core.db import connect
from ..core.repository import Repository
from .register_model import RegisterModel, cents_to_str
from .budget_window import BudgetWindow
from .categories_dialog import CategoriesDialog
from .reports_window import ReportsWindow
from .import_dialog import ImportDialog
from .portfolio_window import PortfolioWindow
from .loans_window import LoansWindow

ACCOUNT_TYPE_LABELS = {"checking": "Checking", "savings": "Savings", "credit": "Credit Card", "investment": "Investment"}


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
            cents = int(round(float(self.start.text().replace(",", "") or "0") * 100))
        except ValueError:
            cents = None
        return self.name.text(), key, cents


class MainWindow(QMainWindow):
    def __init__(self, db_path):
        super().__init__()
        self.setWindowTitle("Money")
        self.resize(1100, 650)
        self.conn = connect(db_path)
        self.repo = Repository(self.conn)
        self.current_account_id = None

        self._build_menu()
        self._build_ui()
        self._reload_accounts()

    # ---- UI construction -------------------------------------------------

    def _build_menu(self):
        file_menu = self.menuBar().addMenu("&File")
        act_new_acct = file_menu.addAction("New Account…")
        act_new_acct.triggered.connect(self.new_account)
        act_del_acct = file_menu.addAction("Delete Account…")
        act_del_acct.triggered.connect(self.delete_account)
        file_menu.addSeparator()
        act_import = file_menu.addAction("Import…")
        act_import.triggered.connect(self.import_file)
        file_menu.addSeparator()
        act_quit = file_menu.addAction("Quit")
        act_quit.triggered.connect(self.close)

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
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        v.addWidget(self.table)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)

        # New transaction form
        form = QHBoxLayout()
        self.date_edit = QDateEdit()
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setDate(QDate.currentDate())
        self.date_edit.setCalendarPopup(True)
        self.payee_edit = QLineEdit()
        self.payee_edit.setPlaceholderText("Payee")
        self.category_combo = QComboBox()
        self.amount_edit = QLineEdit()
        self.amount_edit.setPlaceholderText("Amount (e.g. -12.50)")
        self.direction = QComboBox()
        self.direction.addItems(["Withdrawal", "Deposit"])
        btn_add = QPushButton("Add")
        btn_add.clicked.connect(self.add_transaction)
        for w in (self.date_edit, self.payee_edit, self.category_combo,
                  self.amount_edit, self.direction, btn_add):
            form.addWidget(w)
        v.addLayout(form)

        self.setCentralWidget(splitter)
        self.statusBar().showMessage("Ready")

    # ---- Slots -----------------------------------------------------------

    def _reload_accounts(self):
        self.account_tree.clear()
        self._acct_items = {}
        group = QTreeWidgetItem(self.account_tree, ["Banking"])
        group.setFirstColumnSpanned(True)
        for acct in self.repo.accounts():
            bal = self.repo.account_balance(acct["id"])
            item = QTreeWidgetItem(group, [
                f"{acct['name']}   ({cents_to_str(bal)})"
            ])
            item.setData(0, Qt.UserRole, acct["id"])
            self._acct_items[acct["id"]] = item
        self.account_tree.expandAll()
        self._reload_categories()

    def _reload_categories(self):
        self.category_combo.clear()
        self.category_combo.addItem("Uncategorized", None)
        for cat in self.repo.categories():
            label = (cat["parent_name"] + " : " + cat["name"]) if cat["parent_name"] else cat["name"]
            self.category_combo.addItem(label, cat["id"])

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

    def add_transaction(self):
        if self.current_account_id is None:
            QMessageBox.information(self, "Money", "Select an account first.")
            return
        payee = self.payee_edit.text().strip()
        amount_text = self.amount_edit.text().strip()
        if not payee or not amount_text:
            QMessageBox.warning(self, "Money", "Enter a payee and an amount.")
            return
        try:
            cents = int(round(float(amount_text) * 100))
        except ValueError:
            QMessageBox.warning(self, "Money", "Amount must be a number.")
            return
        if self.direction.currentIndex() == 0 and cents > 0:
            cents = -cents
        if self.direction.currentIndex() == 1 and cents < 0:
            cents = -cents
        self.repo.add_transaction(
            account_id=self.current_account_id,
            date_iso=self.date_edit.date().toString("yyyy-MM-dd"),
            payee_text=payee,
            amount_cents=cents,
            category_id=self.category_combo.currentData(),
            memo="",
        )
        self.payee_edit.clear()
        self.amount_edit.clear()
        self._on_account_selected()
        self._reload_accounts()

    def show_loans(self):
        dlg = LoansWindow(self.repo, self)
        dlg.exec()
        self._reload_accounts()

    def show_portfolio(self):
        dlg = PortfolioWindow(self.repo, self)
        dlg.exec()
        self._reload_accounts()

    def import_file(self):
        dlg = ImportDialog(self.repo, self)
        dlg.exec()
        self._reload_accounts()
        if self.current_account_id is not None:
            self._on_account_selected()

    def show_reports(self):
        dlg = ReportsWindow(self.repo, self)
        dlg.exec()

    def show_budget(self):
        dlg = BudgetWindow(self.repo, self)
        dlg.exec()
        self._reload_accounts()

    def manage_categories(self):
        dlg = CategoriesDialog(self.repo, self)
        dlg.exec()
        self._reload_categories()

    def new_account(self):
        dlg = NewAccountDialog(self)
        while dlg.exec():
            name, type_, cents = dlg.values()
            if not name:
                QMessageBox.warning(dlg, "Money", "Enter an account name.")
                continue
            if cents is None:
                QMessageBox.warning(dlg, "Money", "Opening balance must be a number.")
                continue
            self.repo.add_account(name, type_, cents)
            self._reload_accounts()
            return

    def delete_account(self):
        items = self.account_tree.selectedItems()
        if not items or items[0].data(0, Qt.UserRole) is None:
            QMessageBox.information(self, "Money", "Select an account to delete.")
            return
        acct_id = items[0].data(0, Qt.UserRole)
        ok = QMessageBox.question(
            self, "Money",
            "Delete this account and all its transactions?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if ok == QMessageBox.Yes:
            try:
                # clear references that would block deletion (loans, transfers)
                self.conn.execute(
                    "UPDATE loans SET account_id = NULL WHERE account_id = ?",
                    (acct_id,),
                )
                self.conn.execute(
                    "UPDATE transactions SET transfer_account_id = NULL "
                    "WHERE transfer_account_id = ?",
                    (acct_id,),
                )
                self.conn.execute("DELETE FROM accounts WHERE id = ?", (acct_id,))
                self.conn.commit()
            except Exception as e:
                self.conn.rollback()
                QMessageBox.warning(self, "Money", f"Could not delete account: {e}")
                return
            self.current_account_id = None
            self.title_label.setText("Select an account")
            self.table.setModel(None)
            self._reload_accounts()


def run(db_path: str) -> None:
    from PySide6.QtWidgets import QApplication
    app = QApplication(sys.argv)
    win = MainWindow(db_path)
    win.show()
    sys.exit(app.exec())
