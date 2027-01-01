# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Budget window: monthly budget grid with Budgeted / Actual / Variance columns,
Money-style. Budget cells are editable directly in the grid.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QAbstractTableModel, QModelIndex, Signal
from PySide6.QtGui import QFont, QColor
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QPushButton,
    QTableView, QHeaderView, QMessageBox,
)

from ..core.budgets import Budgets
from ..core.importers import _money_to_cents, ImportError_ as ParseError
from .register_model import cents_to_str

COLUMNS = ["Category", "Budgeted", "Actual", "Variance", "Status"]

MONTHS = ["January", "February", "March", "April", "May", "June",
          "July", "August", "September", "October", "November", "December"]


class BudgetTableModel(QAbstractTableModel):
    # emitted after a successful in-place edit so the window can refresh totals
    edited = Signal()

    def __init__(self, budgets: Budgets, month: str, parent=None):
        super().__init__(parent)
        self.budgets = budgets
        self.month = month
        self._rows = []
        self.reload()

    def reload(self):
        self.beginResetModel()
        self._rows = self.budgets.budget_rows(self.month)
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return len(self._rows)

    def columnCount(self, parent=QModelIndex()):
        return len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return COLUMNS[section]
        return None

    def flags(self, index):
        base = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        if index.column() == 1:  # Budgeted is editable
            base |= Qt.ItemIsEditable
        return base

    def data(self, index, role=Qt.DisplayRole):
        r, c = index.row(), index.column()
        row = self._rows[r]
        if role == Qt.DisplayRole or role == Qt.EditRole:
            if c == 0:
                label = (row["parent"] + " : " + row["name"]) if row["parent"] else row["name"]
                return label
            if c == 1:
                if role == Qt.EditRole:
                    return f"{row['budgeted'] / 100:.2f}" if row["budgeted"] else ""
                return cents_to_str(row["budgeted"]) if row["budgeted"] else ""
            if c == 2:  # Actual (positive number, expense or income)
                actual = row["actual"] if row["income"] else -row["actual"]
                return cents_to_str(actual) if actual else ""
            if c == 3:
                return cents_to_str(row["variance"]) if row["variance"] else ""
            if c == 4:
                if not row["budgeted"] and not row["actual"]:
                    return ""
                if row["income"]:
                    return "Below" if row["variance"] < 0 else "Above"
                return "Over" if row["variance"] < 0 else "Under"
        if role == Qt.TextAlignmentRole and c in (1, 2, 3, 4):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        if role == Qt.ForegroundRole and c in (3, 4) and row["variance"] < 0:  # expenses over budget; income below
            return QColor("firebrick")
        if role == Qt.FontRole and c == 4 and row["variance"] < 0:
            f = QFont()
            f.setBold(True)
            return f
        return None

    def setData(self, index, value, role=Qt.EditRole):
        if role != Qt.EditRole or index.column() != 1:
            return False
        row = self._rows[index.row()]
        # _money_to_cents already handles decimal commas and thousands
        # separators. Stripping commas here turns "R150,00" into R15,000.00.
        value = str(value).strip()
        if not value:
            cents = 0
        else:
            try:
                cents = _money_to_cents(value)
            except ParseError:
                return False
            if cents < 0:
                return False
        self.budgets.set_budget(row["category_id"], self.month, cents)
        # update the row in place and notify — a full reload() here runs
        # mid-commit and can crash or reset the editor in other rows
        row["budgeted"] = cents
        if row["income"]:
            row["variance"] = row["actual"] - cents
        else:
            row["variance"] = cents + row["actual"]
        self.dataChanged.emit(index.sibling(index.row(), 1),
                              index.sibling(index.row(), 4))
        self.edited.emit()
        return True


class BudgetWindow(QDialog):
    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.budgets = Budgets(repo.conn)
        self.setWindowTitle("Budget")
        self.resize(640, 560)

        v = QVBoxLayout(self)

        bar = QHBoxLayout()
        bar.addWidget(QLabel("Month:"))
        self.month_combo = QComboBox()
        self.year_combo = QComboBox()
        now = __import__("datetime").date.today()
        for i, m in enumerate(MONTHS, 1):
            self.month_combo.addItem(m, f"{i:02d}")
        self.month_combo.setCurrentIndex(now.month - 1)
        for y in range(now.year - 3, now.year + 3):
            self.year_combo.addItem(str(y), y)
        self.year_combo.setCurrentText(str(now.year))
        self.month_combo.currentIndexChanged.connect(self.reload)
        self.year_combo.currentIndexChanged.connect(self.reload)
        bar.addWidget(self.month_combo)
        bar.addWidget(self.year_combo)
        bar.addStretch(1)
        btn_copy = QPushButton("Copy Previous Month's Budgets")
        btn_copy.clicked.connect(self.copy_previous)
        btn_help = QPushButton("How this works")
        btn_help.clicked.connect(self.show_help)
        bar.addWidget(btn_copy)
        bar.addWidget(btn_help)
        v.addLayout(bar)

        self.table = QTableView()
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        v.addWidget(self.table)

        self.total_label = QLabel("")
        f = self.total_label.font()
        f.setBold(True)
        self.total_label.setFont(f)
        v.addWidget(self.total_label)

        self.model = None
        self.reload()

    def _month(self) -> str:
        return f"{self.year_combo.currentData()}-{self.month_combo.currentData()}"

    def reload(self):
        self.model = BudgetTableModel(self.budgets, self._month())
        self.model.edited.connect(self._refresh_totals)
        self.table.setModel(self.model)
        self._refresh_totals()

    def _refresh_totals(self):
        t = self.budgets.totals(self._month())
        e, i = t["expenses"], t["income"]
        self.total_label.setText(
            f"Expenses — Budgeted: {cents_to_str(e['budgeted'])}   "
            f"Actual: {cents_to_str(e['actual'])}   "
            f"Variance: {cents_to_str(e['variance'])}     |     "
            f"Income — Budgeted: {cents_to_str(i['budgeted'])}   "
            f"Actual: {cents_to_str(i['actual'])}   "
            f"Variance: {cents_to_str(i['variance'])}"
        )

    def copy_previous(self):
        month = self._month()
        y = int(month[:4])
        m = int(month[5:7])
        if m == 1:
            prev = f"{y - 1}-12"
        else:
            prev = f"{y}-{m - 1:02d}"
        n = self.budgets.copy_budget(prev, month)
        if n == 0:
            QMessageBox.information(
                self, "Budget", f"No budgets found in {prev} to copy."
            )
        self.reload()

    def show_help(self):
        QMessageBox.information(
            self, "Budget",
            "Edit the Budgeted column directly (type an amount, press Enter).\n\n"
            "Actual is the sum of this month's transactions per category.\n"
            "For expenses, Variance = Budgeted - Actual: positive means you are "
            "under budget, negative (red) means over.\n\n"
            "Copy Previous Month's Budgets duplicates all budget lines, "
            "overwriting any you have entered for this month."
        )
