"""Bills & Deposits window: upcoming recurring items with Pay Now."""

from __future__ import annotations

import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QTableWidget, QTableWidgetItem,
    QPushButton, QMessageBox, QHeaderView, QDialogButtonBox, QFormLayout,
    QLineEdit, QComboBox, QInputDialog,
)

from ..core.bills import Bills
from ..core.repository import Repository
from ..core.importers import _money_to_cents, ImportError_ as ParseError
from .register_model import cents_to_str

COLS = ["Due", "In", "Name", "Payee", "Account", "Amount"]


class BillsWindow(QDialog):
    def __init__(self, repo: Repository, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.bills = Bills(repo.conn)
        self.setWindowTitle("Bills & Deposits")
        self.resize(720, 480)

        v = QVBoxLayout(self)
        top = QHBoxLayout()
        btn_new = QPushButton("New Bill / Deposit…")
        btn_new.clicked.connect(self.new_bill)
        btn_pay = QPushButton("Pay Selected")
        btn_pay.clicked.connect(self.pay_selected)
        btn_skip = QPushButton("Skip Selected")
        btn_skip.clicked.connect(self.skip_selected)
        btn_delete = QPushButton("Delete Selected…")
        btn_delete.clicked.connect(self.delete_selected)
        for b in (btn_new, btn_pay, btn_skip, btn_delete):
            top.addWidget(b)
        top.addStretch(1)
        v.addLayout(top)

        self.table = QTableWidget()
        self.table.setColumnCount(len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        v.addWidget(self.table)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

        self.summary = QLabel("")
        v.addWidget(self.summary)
        self.reload()

    def reload(self):
        rows = self.bills.upcoming(within_days=45)
        self._rows = rows
        self.table.setRowCount(len(rows))
        for i, b in enumerate(rows):
            acct = next((a["name"] for a in self.repo.accounts()
                         if a["id"] == b["account_id"]), "—")
            overdue = b["days_away"] < 0
            wait = (f"{-b['days_away']}d overdue" if overdue
                    else f"{b['days_away']}d")
            vals = [b["due"], wait, b["name"], b["payee"],
                    acct, cents_to_str(b["amount_cents"])]
            for c, val in enumerate(vals):
                item = QTableWidgetItem(val)
                if c in (5,):
                    item.setTextAlignment(int(Qt.AlignRight | Qt.AlignVCenter))
                if overdue and c in (0, 1):
                    item.setForeground(QColor("firebrick"))
                self.table.setItem(i, c, item)
        n_overdue = sum(b["days_away"] < 0 for b in rows)
        total_out = sum(b["amount_cents"] for b in rows if b["amount_cents"] < 0)
        total_in = sum(b["amount_cents"] for b in rows if b["amount_cents"] > 0)
        self.summary.setText(
            f"Upcoming (45 days): {len(rows)} items   "
            + (f"Overdue: {n_overdue}   " if n_overdue else "") +
            f"Bills: {cents_to_str(-total_out)}   "
            f"Deposits: {cents_to_str(total_in)}   "
            f"Net: {cents_to_str(total_in + total_out)}"
        )

    def _selected(self) -> list[dict]:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        return [self._rows[r] for r in rows]

    def new_bill(self):
        accounts = self.repo.accounts()
        if not accounts:
            QMessageBox.information(self, "Bills", "Create an account first.")
            return
        name, ok = QInputDialog.getText(self, "New Bill / Deposit", "Name:")
        if not ok or not name.strip():
            return
        kind, ok = QInputDialog.getItem(
            self, "New Bill / Deposit", "Type:", ["Bill (money out)", "Deposit (money in)"]
        )
        if not ok:
            return
        payee, ok = QInputDialog.getText(
            self, "New Bill / Deposit", "Payee:", QLineEdit.Normal, name.strip()
        )
        if not ok:
            return
        amount_txt, ok = QInputDialog.getText(
            self, "New Bill / Deposit", "Amount (always positive):"
        )
        if not ok or not amount_txt.strip():
            return
        day_txt, ok = QInputDialog.getText(
            self, "New Bill / Deposit", "Day of month (1-31):"
        )
        if not ok or not day_txt.strip():
            return
        account, ok = QInputDialog.getItem(
            self, "New Bill / Deposit", "Post to account:",
            [a["name"] for a in accounts],
        )
        if not ok:
            return
        categories = ["(none)"] + [
            ((c["parent_name"] + " : " if c["parent_name"] else "") + c["name"])
            for c in self.repo.categories()
        ]
        cat_label, ok = QInputDialog.getItem(
            self, "New Bill / Deposit", "Category:", categories
        )
        if not ok:
            return
        try:
            amount = _money_to_cents(amount_txt)
            day = int(day_txt)
        except (ValueError, ParseError):
            QMessageBox.warning(self, "Bills", "Amount and day must be numbers.")
            return
        acct_id = next(a["id"] for a in accounts if a["name"] == account)
        cat_id = None
        if cat_label != "(none)":
            cat_id = self.repo.find_category_by_path(cat_label.replace(" : ", ":"))
        kind_key = "bill" if kind.startswith("Bill") else "deposit"
        try:
            self.bills.add_bill(name.strip(), kind_key, payee.strip(), amount,
                                day, acct_id, cat_id)
        except ValueError as e:
            QMessageBox.warning(self, "Bills", str(e))
            return
        self.reload()

    def pay_selected(self):
        sel = self._selected()
        if not sel:
            QMessageBox.information(self, "Bills", "Select a bill to pay.")
            return
        posted, errors = 0, []
        for b in sel:
            try:
                # post at the displayed due date, not today's date
                due = datetime.date.fromisoformat(b["due"])
                self.bills.post(b["id"], when=due)
                posted += 1
            except ValueError as e:
                errors.append(f"{b['name']}: {e}")
        # continue past failures instead of stopping after the first one
        if errors:
            QMessageBox.warning(self, "Bills",
                                "\n".join(errors))
        if posted:
            QMessageBox.information(
                self, "Bills", f"Posted {posted} item(s) to their accounts."
            )
        self.reload()

    def skip_selected(self):
        # skips the displayed occurrence only; the bill stays active
        sel = self._selected()
        if not sel:
            return
        for b in sel:
            self.bills.skip(b["id"])
        self.reload()

    def delete_selected(self):
        sel = self._selected()
        if not sel:
            return
        if QMessageBox.question(
            self, "Bills", f"Delete {len(sel)} item(s)?",
            QMessageBox.Yes | QMessageBox.No,
        ) == QMessageBox.Yes:
            for b in sel:
                self.bills.delete(b["id"])
            self.reload()
