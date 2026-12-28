"""Bills & Deposits window: upcoming recurring items with Pay Now."""

from __future__ import annotations

import datetime
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QTableWidget, QTableWidgetItem,
    QPushButton, QMessageBox, QHeaderView, QDialogButtonBox, QFormLayout,
    QLineEdit, QComboBox, QInputDialog, QCheckBox, QSpinBox,
)

from ..core.bills import FREQUENCIES, MAX_ESTIMATE, Bills
from ..core.repository import Repository
from ..core.importers import _money_to_cents, ImportError_ as ParseError
from .register_model import cents_to_str
from .widgets import account_combo, category_combo, date_edit, iso_date, select

COLS = ["Due", "In", "Name", "Payee", "Account", "How Often", "Amount"]
WITHIN_DAYS = 45


class BillDialog(QDialog):
    """Everything about one bill or deposit."""

    def __init__(self, repo: Repository, bill=None, due: Optional[str] = None,
                 parent=None):
        super().__init__(parent)
        self.setWindowTitle("Edit Bill / Deposit" if bill else "New Bill / Deposit")
        b = dict(bill) if bill else {}
        form = QFormLayout(self)
        self.name = QLineEdit(b.get("name", ""))
        self.kind = QComboBox()
        self.kind.addItem("Bill (money out)", "bill")
        self.kind.addItem("Deposit (money in)", "deposit")
        select(self.kind, b.get("kind"))
        self.payee = QLineEdit(b.get("payee", ""))
        self.payee.setPlaceholderText("Same as the name")
        self.amount = QLineEdit(f"{b['amount_cents'] / 100:.2f}" if b else "")
        self.varies = QComboBox()
        self.varies.addItem("The same each time", (0, None))
        self.varies.addItem("Varies: ask me when I pay it", (1, None))
        for n in range(1, MAX_ESTIMATE + 1):
            self.varies.addItem(
                "Varies: estimate from the last payment" if n == 1 else
                f"Varies: estimate from the last {n} payments", (1, n))
        choices = [self.varies.itemData(i) for i in range(self.varies.count())]
        self.varies.setCurrentIndex(
            [tuple(c) for c in choices].index((b["varies"], b["estimate_from"]))
            if b else 0)
        self.frequency = QComboBox()
        for key, f in FREQUENCIES.items():
            self.frequency.addItem(f.label, key)
        select(self.frequency, b.get("frequency", "monthly"))
        self.due = date_edit(due or "")
        self.ends = QCheckBox("Last one on or before")
        self.end = date_edit(b.get("end_date") or "")
        self.ends.toggled.connect(self.end.setEnabled)
        self.end.setEnabled(False)
        self.ends.setChecked(bool(b.get("end_date")))
        self.account = account_combo(repo, b.get("account_id"),
                                     "(none)" if b and not b["account_id"] else "")
        self.transfer = account_combo(repo, b.get("transfer_account_id"),
                                      "(not a transfer)")
        self.category = category_combo(repo, b.get("category_id"), "(none)")
        self.transfer.currentIndexChanged.connect(
            lambda: self.category.setEnabled(self.transfer.currentData() is None))
        self.category.setEnabled(self.transfer.currentData() is None)
        self.auto = QCheckBox("Enter it for me, this many days before it is due:")
        self.auto_days = QSpinBox()
        self.auto_days.setRange(0, 365)
        self.auto.toggled.connect(self.auto_days.setEnabled)
        self.auto_days.setEnabled(False)
        if b.get("auto_days") is not None:
            self.auto.setChecked(True)
            self.auto_days.setValue(b["auto_days"])
        form.addRow("Name:", self.name)
        form.addRow("Type:", self.kind)
        form.addRow("Payee:", self.payee)
        form.addRow("Amount:", self.amount)
        form.addRow("", self.varies)
        form.addRow("How often:", self.frequency)
        form.addRow("Next due:", self.due)
        form.addRow(self.ends, self.end)
        form.addRow("Account:", self.account)
        form.addRow("Transfer to or from:", self.transfer)
        form.addRow("Category:", self.category)
        form.addRow(self.auto, self.auto_days)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def values(self) -> dict:
        """Arguments for add_bill or update_bill. Raises ParseError."""
        varies, estimate = self.varies.currentData()
        name = self.name.text().strip()
        return {
            "name": name, "kind": self.kind.currentData(),
            "payee": self.payee.text().strip() or name,
            "amount_cents": _money_to_cents(self.amount.text()),
            "varies": varies, "estimate_from": estimate,
            "frequency": self.frequency.currentData(),
            "start_date": iso_date(self.due),
            "end_date": iso_date(self.end) if self.ends.isChecked() else None,
            "account_id": self.account.currentData(),
            "transfer_account_id": self.transfer.currentData(),
            "category_id": self.category.currentData(),
            "auto_days": self.auto_days.value() if self.auto.isChecked() else None,
        }


class BillsWindow(QDialog):
    def __init__(self, repo: Repository, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.bills = Bills(repo.conn)
        self.setWindowTitle("Bills & Deposits")
        self.resize(860, 480)

        v = QVBoxLayout(self)
        top = QHBoxLayout()
        btn_new = QPushButton("New Bill / Deposit…")
        btn_new.clicked.connect(self.new_bill)
        btn_edit = QPushButton("Edit Selected…")
        btn_edit.clicked.connect(self.edit_selected)
        btn_pay = QPushButton("Pay Selected")
        btn_pay.clicked.connect(self.pay_selected)
        btn_skip = QPushButton("Skip Selected")
        btn_skip.clicked.connect(self.skip_selected)
        btn_delete = QPushButton("Delete Selected…")
        btn_delete.clicked.connect(self.delete_selected)
        for b in (btn_new, btn_edit, btn_pay, btn_skip, btn_delete):
            top.addWidget(b)
        top.addStretch(1)
        self.view = QComboBox()
        self.view.addItem(f"Next {WITHIN_DAYS} days", WITHIN_DAYS)
        self.view.addItem("All bills", None)
        self.view.currentIndexChanged.connect(self.reload)
        top.addWidget(self.view)
        v.addLayout(top)

        self.table = QTableWidget()
        self.table.setColumnCount(len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.doubleClicked.connect(self.edit_selected)
        v.addWidget(self.table)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

        self.summary = QLabel("")
        v.addWidget(self.summary)
        self.reload()

    def reload(self):
        within = self.view.currentData()
        rows = self.bills.upcoming(within)
        self._rows = rows
        self.table.setRowCount(len(rows))
        accounts = {a["id"]: a["name"]
                    for a in self.repo.accounts(include_archived=True)}
        for i, b in enumerate(rows):
            acct = accounts.get(b["account_id"], "—")
            ended = b["due"] is None
            overdue = not ended and b["days_away"] < 0
            wait = ("" if ended else f"{-b['days_away']}d overdue" if overdue
                    else f"{b['days_away']}d")
            other = accounts.get(b["transfer_account_id"])
            if other:
                acct += (" → " if b["kind"] == "bill" else " ← ") + other
            often = FREQUENCIES[b["frequency"]].label
            if b["auto_days"] is not None:
                often += ", automatic"
            vals = [b["due"] or "Ended", wait, b["name"], b["payee"], acct, often,
                    ("about " if b["varies"] else "") + cents_to_str(b["amount_cents"])]
            for c, val in enumerate(vals):
                item = QTableWidgetItem(val)
                if c == 6:
                    item.setTextAlignment(int(Qt.AlignRight | Qt.AlignVCenter))
                if overdue and c in (0, 1):
                    item.setForeground(QColor("firebrick"))
                self.table.setItem(i, c, item)
        if within is None:
            self.summary.setText(f"{len(rows)} bills and deposits")
            return
        n_overdue = sum(b["days_away"] < 0 for b in rows)
        total_out = sum(b["amount_cents"] for b in rows if b["amount_cents"] < 0)
        total_in = sum(b["amount_cents"] for b in rows if b["amount_cents"] > 0)
        self.summary.setText(
            f"Upcoming ({within} days): {len(rows)} items   "
            + (f"Overdue: {n_overdue}   " if n_overdue else "") +
            f"Bills: {cents_to_str(-total_out)}   "
            f"Deposits: {cents_to_str(total_in)}   "
            f"Net: {cents_to_str(total_in + total_out)}"
        )

    def _selected(self) -> list[dict]:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        return [self._rows[r] for r in rows]

    def new_bill(self):
        if not self.repo.accounts():
            QMessageBox.information(self, "Bills", "Create an account first.")
            return
        self._edit(BillDialog(self.repo, parent=self),
                   lambda v: self.bills.add_bill(day_of_month=None, **v))

    def edit_selected(self):
        sel = self._selected()
        if len(sel) != 1:
            QMessageBox.information(self, "Bills", "Select one bill to edit.")
            return
        bill = next(b for b in self.bills.bills() if b["id"] == sel[0]["id"])
        due = sel[0]["due"] or bill["start_date"]
        dlg = BillDialog(self.repo, bill, due, self)

        def save(values):
            # the due date restarts the schedule, so leave it if it is the same
            if values["start_date"] == due and values["frequency"] == bill["frequency"]:
                del values["start_date"]
            self.bills.update_bill(bill["id"], **values)
        self._edit(dlg, save)

    def _edit(self, dlg: BillDialog, save):
        while dlg.exec():
            try:
                save(dlg.values())
            except (ValueError, ParseError) as e:
                QMessageBox.warning(dlg, "Bills", str(e))
                continue
            self.reload()
            return

    def _ask_amount(self, bill: dict):
        """The actual amount of a bill that varies, or None if cancelled."""
        text = f"{abs(bill['amount_cents']) / 100:.2f}"
        while True:
            text, ok = QInputDialog.getText(
                self, "Bills", f"Actual amount of {bill['name']}, due {bill['due']}:",
                QLineEdit.Normal, text)
            if not ok:
                return None
            try:
                return _money_to_cents(text)
            except ParseError:
                QMessageBox.warning(self, "Bills", "The amount must be a number.")

    def pay_selected(self):
        sel = self._selected()
        if not sel:
            QMessageBox.information(self, "Bills", "Select a bill to pay.")
            return
        posted, errors = 0, []
        for b in sel:
            if b["due"] is None:
                errors.append(f"{b['name']}: this bill has ended")
                continue
            amount = None
            if b["varies"]:
                amount = self._ask_amount(b)
                if amount is None:
                    continue
            try:
                # post at the displayed due date, not today's date
                due = datetime.date.fromisoformat(b["due"])
                self.bills.post(b["id"], due, amount)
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
            if b["due"] is not None:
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
