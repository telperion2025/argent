"""Reconcile dialog: check off transactions that appear on the bank statement;
when the difference reaches zero, finish to mark them reconciled."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QTableWidget,
    QTableWidgetItem, QPushButton, QDialogButtonBox, QHeaderView,
    QAbstractItemView, QMessageBox,
)

from ..core.repository import Repository
from ..core.importers import _money_to_cents, ImportError_ as ParseError
from .register_model import cents_to_str


def _parse_amount(txt: str):
    """Statement balance entry -> cents, or None if blank/unreadable."""
    txt = txt.strip()
    if not txt:
        return None
    try:
        return _money_to_cents(txt)
    except ParseError:
        return None


class ReconcileDialog(QDialog):
    def __init__(self, repo: Repository, account_id: int, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.account_id = account_id
        acct = repo.conn.execute(
            "SELECT name, start_balance_cents FROM accounts WHERE id = ?",
            (account_id,),
        ).fetchone()
        self.account_name = acct["name"]
        # reconcile FROM the last reconciled balance: opening balance plus
        # everything already marked reconciled. Starting from the plain
        # opening balance made the difference wrong from statement #2 on.
        reconciled = repo.conn.execute(
            "SELECT COALESCE(SUM(amount_cents), 0) AS s FROM transactions "
            "WHERE account_id = ? AND status = 'r'",
            (account_id,),
        ).fetchone()["s"]
        self.start_cents = acct["start_balance_cents"] + reconciled
        self.setWindowTitle(f"Reconcile {self.account_name}")
        self.resize(760, 520)

        v = QVBoxLayout(self)

        top = QHBoxLayout()
        top.addWidget(QLabel("Statement ending balance:"))
        self.statement_edit = QLineEdit()
        self.statement_edit.setPlaceholderText("e.g. 12345.67")
        self.statement_edit.textChanged.connect(self.refresh_summary)
        top.addWidget(self.statement_edit)
        top.addStretch(1)
        self.check_all_btn = QPushButton("Check All")
        self.check_all_btn.clicked.connect(self.check_all)
        top.addWidget(self.check_all_btn)
        v.addLayout(top)

        self.table = QTableWidget()
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(
            ["✔", "Date", "Payee", "Deposit", "Withdrawal"]
        )
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        v.addWidget(self.table)
        self.table.itemChanged.connect(lambda _i: self.refresh_summary())

        self.summary = QLabel("")
        f = self.summary.font()
        f.setBold(True)
        self.summary.setFont(f)
        v.addWidget(self.summary)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        buttons.button(QDialogButtonBox.Ok).setText("Finish Reconcile")
        buttons.accepted.connect(self.finish)
        buttons.rejected.connect(self.reject)
        v.addWidget(buttons)

        self._load()

    def _load(self):
        rows = self.repo.unreconciled(self.account_id)
        # itemChanged fires as each checkbox is inserted; refresh_summary()
        # would then inspect rows whose checkbox item does not exist yet.
        self.table.blockSignals(True)
        self.table.setRowCount(len(rows))
        self._tx_ids = []
        self._amounts = []  # signed cents per row: the display text is not
                           # round-trippable (zero-amount rows show no number)
        for i, r in enumerate(rows):
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            chk.setCheckState(Qt.Unchecked)
            self.table.setItem(i, 0, chk)
            self.table.setItem(i, 1, QTableWidgetItem(r["date"]))
            self.table.setItem(i, 2, QTableWidgetItem(
                r["payee_name"] or r["payee_text"]))
            amt = r["amount_cents"]
            self.table.setItem(i, 3, QTableWidgetItem(
                cents_to_str(amt) if amt > 0 else ""))
            self.table.setItem(i, 4, QTableWidgetItem(
                cents_to_str(-amt) if amt < 0 else ""))
            self._tx_ids.append(r["id"])
            self._amounts.append(r["amount_cents"])
        self.table.blockSignals(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.refresh_summary()

    def check_all(self):
        state = Qt.Checked
        if all(self.table.item(r, 0).checkState() == Qt.Checked
               for r in range(self.table.rowCount())):
            state = Qt.Unchecked
        for r in range(self.table.rowCount()):
            self.table.item(r, 0).setCheckState(state)

    def _checked_sum(self) -> int:
        total = 0
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 0)
            if item is not None and item.checkState() == Qt.Checked:
                total += self._row_amount(r)
        return total

    def _row_amount(self, r: int) -> int:
        return self._amounts[r]

    def refresh_summary(self):
        statement = _parse_amount(self.statement_edit.text())
        checked = self._checked_sum()
        cleared = self.start_cents + checked
        if statement is None:
            self.summary.setText(
                f"Checked total: {cents_to_str(cleared)}   "
                f"Enter the statement ending balance to see the difference."
            )
            return
        diff = statement - cleared
        if diff == 0:
            self.summary.setText(
                f"Balance agrees with the statement ({cents_to_str(statement)}). "
                f"Ready to finish."
            )
        else:
            self.summary.setText(
                f"Statement: {cents_to_str(statement)}   "
                f"Cleared: {cents_to_str(cleared)}   "
                f"Difference: {cents_to_str(diff)}"
            )

    def finish(self):
        statement = _parse_amount(self.statement_edit.text())
        cleared = self.start_cents + self._checked_sum()
        if statement is None:
            QMessageBox.warning(
                self, "Reconcile",
                "Enter the statement ending balance as a number, "
                "so the checked transactions can be compared with it.")
            return
        if statement != cleared:
            ok = QMessageBox.question(
                self, "Reconcile",
                f"The balance still differs from the statement by "
                f"{cents_to_str(statement - cleared)}.\n"
                f"Reconcile the checked transactions anyway?",
                QMessageBox.Yes | QMessageBox.No,
            )
            if ok != QMessageBox.Yes:
                return
        ids = [self._tx_ids[r] for r in range(self.table.rowCount())
               if self.table.item(r, 0).checkState() == Qt.Checked]
        if not ids:
            QMessageBox.information(
                self, "Reconcile", "No transactions checked."
            )
            return
        self.repo.mark_reconciled(ids)
        self.accept()
