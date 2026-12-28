"""Split a transaction over several categories."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMessageBox, QPushButton, QTableWidget, QVBoxLayout,
)

from ..core.importers import _money_to_cents, ImportError_ as ParseError
from .register_model import cents_to_str
from .widgets import category_combo

FIRST_ROWS = 3


class SplitDialog(QDialog):
    """Amounts are typed the way the total reads: for a withdrawal, a positive
    amount is money spent, and a line can be negative, such as a refund."""

    def __init__(self, repo, total_cents: int, lines=(), parent=None):
        """lines are (category_id, memo, amount_cents), as total_cents signed."""
        super().__init__(parent)
        self.repo = repo
        self.total = total_cents
        self.sign = -1 if total_cents < 0 else 1
        self.splits: list[tuple] = []  # the result
        self.setWindowTitle("Split Transaction")
        self.resize(620, 340)
        v = QVBoxLayout(self)
        v.addWidget(QLabel(
            f"{'Withdrawal' if self.sign < 0 else 'Deposit'} of "
            f"{cents_to_str(abs(total_cents))}. Give each part its category."))
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Category", "Memo", "Amount"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        v.addWidget(self.table)
        row = QHBoxLayout()
        self.left = QLabel()
        add = QPushButton("Add Line")
        add.clicked.connect(lambda: self.add_line())
        row.addWidget(add)
        row.addStretch(1)
        row.addWidget(self.left)
        v.addLayout(row)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        v.addWidget(buttons)
        for line in lines:
            self.add_line(*line)
        while self.table.rowCount() < FIRST_ROWS:
            self.add_line()

    def add_line(self, category_id=None, memo: str = "", cents: int = 0):
        r = self.table.rowCount()
        self.table.insertRow(r)
        amount = QLineEdit(f"{cents * self.sign / 100:.2f}" if cents else "")
        amount.textChanged.connect(self._show_left)
        self.table.setCellWidget(r, 0, category_combo(self.repo, category_id))
        self.table.setCellWidget(r, 1, QLineEdit(memo))
        self.table.setCellWidget(r, 2, amount)
        self._show_left()

    def lines(self) -> list[tuple]:
        """The lines that have an amount. Raises ParseError."""
        found = []
        for r in range(self.table.rowCount()):
            text = self.table.cellWidget(r, 2).text().strip()
            cents = _money_to_cents(text) * self.sign if text else 0
            if cents:
                found.append((self.table.cellWidget(r, 0).currentData(),
                              self.table.cellWidget(r, 1).text().strip(), cents))
        return found

    def _show_left(self):
        try:
            left = (self.total - sum(line[2] for line in self.lines())) * self.sign
        except ParseError:
            self.left.setText("Amounts must be numbers.")
            return
        self.left.setText(f"Left to assign: {cents_to_str(left)}")

    def accept(self):
        try:
            splits = self.lines()
        except ParseError:
            QMessageBox.warning(self, "Split Transaction", "Amounts must be numbers.")
            return
        if len(splits) < 2:
            QMessageBox.warning(self, "Split Transaction",
                                "Enter at least two lines with an amount.")
            return
        if sum(line[2] for line in splits) != self.total:
            QMessageBox.warning(
                self, "Split Transaction",
                "The lines must add up to "
                f"{cents_to_str(abs(self.total))}. {self.left.text()}.")
            return
        self.splits = splits
        super().accept()
