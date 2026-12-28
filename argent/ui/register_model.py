"""Qt table model for the transaction register."""

from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, Qt, QModelIndex
from PySide6.QtGui import QFont, QColor

COLUMNS = ["Num", "Date", "Payee", "Category", "Memo", "C", "Deposit", "Withdrawal", "Balance"]
STATUS_MARK = {"n": "", "c": "C", "r": "R"}


def cents_to_str(cents: int) -> str:
    return f"{cents / 100:,.2f}"


def price_to_str(cents: int | float) -> str:
    """A unit price: at least two decimals, up to six if it has them."""
    whole, _, frac = f"{cents / 100:,.6f}".partition(".")
    return f"{whole}.{frac.rstrip('0').ljust(2, '0')}"


class RegisterModel(QAbstractTableModel):
    def __init__(self, repo, account_id: int, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.account_id = account_id
        self._rows = []
        self.reload()

    def reload(self):
        self.beginResetModel()
        self._rows = self.repo.transactions_for(self.account_id)
        self._balances = self._compute_balances()
        self.endResetModel()

    def _compute_balances(self):
        acct = next(
            (a for a in self.repo.accounts(include_archived=True)
             if a["id"] == self.account_id), None
        )
        running = acct["start_balance_cents"] if acct else 0
        balances = []
        for row in self._rows:
            running += row["amount_cents"]
            balances.append(running)
        return balances

    def tx_id_at(self, row: int):
        """Transaction id for a display row, or None (empty/edit rows)."""
        if 0 <= row < len(self._rows):
            return self._rows[row]["id"]
        return None

    # Qt model plumbing ---------------------------------------------------

    def rowCount(self, parent=QModelIndex()):
        return len(self._rows) + 1  # +1 empty row for new entry

    def columnCount(self, parent=QModelIndex()):
        return len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return COLUMNS[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        r, c = index.row(), index.column()
        if r < len(self._rows):
            return self._data_existing(r, c, role)
        return None

    def _data_existing(self, r, c, role):
        row = self._rows[r]
        amt = row["amount_cents"]
        if role == Qt.DisplayRole or role == Qt.EditRole:
            if c == 0:
                return str(r + 1)
            if c == 1:
                return row["date"]
            if c == 2:
                return row["payee_name"] or row["payee_text"]
            if c == 3:
                if row["is_split"]:
                    return "Split"
                return row["category_name"] or "Uncategorized"
            if c == 4:
                return row["memo"]
            if c == 5:
                return STATUS_MARK.get(row["status"], "")
            if c == 6:  # Deposit
                return cents_to_str(amt) if amt > 0 else ""
            if c == 7:  # Withdrawal
                return cents_to_str(-amt) if amt < 0 else ""
            if c == 8:
                return cents_to_str(self._balances[r])
        if role == Qt.TextAlignmentRole and c in (0, 5, 6, 7, 8):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        if role == Qt.FontRole and c == 5:
            f = QFont()
            f.setBold(True)
            return f
        if role == Qt.ForegroundRole and c == 8 and self._balances[r] < 0:
            return QColor("firebrick")
        return None
