"""Loans window: loan list, amortization schedule, payment recording."""

from __future__ import annotations

import datetime

from PySide6.QtCore import Qt, QDate
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QPushButton,
    QTableWidget, QTableWidgetItem, QMessageBox, QHeaderView,
    QDialogButtonBox, QFormLayout, QLineEdit, QDateEdit, QAbstractItemView,
)

from ..core.loans import Loans, monthly_payment
from ..core.repository import Repository
from ..core.importers import _money_to_cents, ImportError_ as ParseError
from .register_model import cents_to_str
from .widgets import account_combo, select

SCHEDULE_COLS = ["#", "Date", "Payment", "Interest", "Principal", "Remaining Balance"]


class LoanDialog(QDialog):
    def __init__(self, repo: Repository, parent=None, loan=None):
        super().__init__(parent)
        self.setWindowTitle("Edit Loan" if loan else "New Loan")
        form = QFormLayout(self)
        self.name = QLineEdit()
        self.name.setPlaceholderText("e.g. Home Loan")
        self.principal = QLineEdit()
        self.principal.setPlaceholderText("e.g. 850000.00")
        self.rate = QLineEdit()
        self.rate.setPlaceholderText("e.g. 10.5 for 10.5% per year")
        self.term = QLineEdit()
        self.term.setPlaceholderText("Months, e.g. 240")
        self.start = QLineEdit(datetime.date.today().isoformat())
        self.account = account_combo(repo, none_label="(no account)")
        if loan:
            self.name.setText(loan["name"])
            self.principal.setText(f"{loan['principal_cents'] / 100:.2f}")
            self.rate.setText(f"{loan['annual_rate'] * 100:.10g}")
            self.term.setText(str(loan["term_months"]))
            self.start.setText(loan["start_date"])
            select(self.account, loan["account_id"])
        form.addRow("Name:", self.name)
        form.addRow("Principal:", self.principal)
        form.addRow("Annual rate %:", self.rate)
        form.addRow("Term (months):", self.term)
        form.addRow("First payment date:", self.start)
        form.addRow("Pay from account:", self.account)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def values(self):
        return {
            "name": self.name.text().strip(),
            "principal": self.principal.text().strip(),
            "rate": self.rate.text().strip(),
            "term": self.term.text().strip(),
            "start": self.start.text().strip(),
            "account_id": self.account.currentData(),
        }


class PaymentDialog(QDialog):
    def __init__(self, loan_name: str, payment_cents: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Record Payment: {loan_name}")
        form = QFormLayout(self)
        self.date = QDateEdit()
        self.date.setDisplayFormat("yyyy-MM-dd")
        self.date.setDate(QDate.currentDate())
        self.date.setCalendarPopup(True)
        self.amount = QLineEdit(f"{payment_cents / 100:.2f}")
        self.extra = QLineEdit()
        self.extra.setPlaceholderText("Blank for none")
        form.addRow("Date:", self.date)
        form.addRow("Payment amount:", self.amount)
        form.addRow("Extra toward principal:", self.extra)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def values(self):
        return {
            "date": self.date.date().toString("yyyy-MM-dd"),
            "amount": self.amount.text().strip(),
            "extra": self.extra.text().strip(),
        }


class LoansWindow(QDialog):
    def __init__(self, repo: Repository, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.loans = Loans(repo.conn)
        self.setWindowTitle("Loans")
        self.resize(780, 560)

        v = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("Loan:"))
        self.loan_combo = QComboBox()
        self.loan_combo.currentIndexChanged.connect(self.reload)
        top.addWidget(self.loan_combo)
        btn_new = QPushButton("New Loan…")
        btn_new.clicked.connect(self.new_loan)
        btn_edit = QPushButton("Edit Loan…")
        btn_edit.clicked.connect(self.edit_loan)
        btn_delete = QPushButton("Delete Loan…")
        btn_delete.clicked.connect(self.delete_loan)
        btn_pay = QPushButton("Record Payment…")
        btn_pay.clicked.connect(self.record_payment)
        for b in (btn_new, btn_edit, btn_delete, btn_pay):
            top.addWidget(b)
        top.addStretch(1)
        v.addLayout(top)

        self.summary = QLabel("")
        f = self.summary.font()
        f.setBold(True)
        self.summary.setFont(f)
        v.addWidget(self.summary)

        self.table = QTableWidget()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        v.addWidget(self.table)

        self.reload_loans()

    def _loan_id(self):
        return self.loan_combo.currentData()

    def reload_loans(self):
        self.loan_combo.blockSignals(True)
        self.loan_combo.clear()
        for loan in self.loans.loans():
            bal = self.loans.balance(loan["id"])
            self.loan_combo.addItem(f"{loan['name']} ({cents_to_str(bal)})", loan["id"])
        self.loan_combo.blockSignals(False)
        self.reload()

    def reload(self):
        loan_id = self._loan_id()
        if loan_id is None:
            self.table.setRowCount(0)
            self.summary.setText("No loans yet — create one with New Loan…")
            return
        loan = next(l for l in self.loans.loans() if l["id"] == loan_id)
        bal = self.loans.balance(loan_id)
        sched = self.loans.schedule(loan_id)
        pmt = monthly_payment(loan["principal_cents"], loan["annual_rate"],
                              loan["term_months"])
        paid = self.loans.payments(loan_id)
        total_interest = sum(p["interest_cents"] for p in paid)
        upcoming_interest = sum(r["interest"] for r in sched)
        self.summary.setText(
            f"Balance: {cents_to_str(bal)}   Monthly payment: {cents_to_str(pmt)}   "
            f"Payments made: {len(paid)}   Remaining: {len(sched)}   "
            f"Interest paid so far: {cents_to_str(total_interest)}   "
            f"Interest still to come: {cents_to_str(upcoming_interest)}"
        )
        self.table.setColumnCount(len(SCHEDULE_COLS))
        self.table.setHorizontalHeaderLabels(SCHEDULE_COLS)
        self.table.setRowCount(len(sched))
        for i, r in enumerate(sched):
            vals = [str(r["number"]), r["date"], cents_to_str(r["payment"]),
                    cents_to_str(r["interest"]), cents_to_str(r["principal"]),
                    cents_to_str(r["balance"])]
            for c, val in enumerate(vals):
                item = QTableWidgetItem(val)
                if c != 1:
                    item.setTextAlignment(int(Qt.AlignRight | Qt.AlignVCenter))
                self.table.setItem(i, c, item)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

    def new_loan(self):
        self._edit(LoanDialog(self.repo, self), self.loans.add_loan)

    def edit_loan(self):
        loan_id = self._loan_id()
        if loan_id is None:
            return
        loan = next(l for l in self.loans.loans() if l["id"] == loan_id)
        self._edit(LoanDialog(self.repo, self, loan),
                   lambda *values: self.loans.update_loan(loan_id, *values))
        select(self.loan_combo, loan_id)

    def _edit(self, dlg: LoanDialog, save):
        while dlg.exec():
            v = dlg.values()
            try:
                principal = _money_to_cents(v["principal"])
                rate = float(v["rate"]) / 100.0
                term = int(v["term"])
                if not v["name"] or principal <= 0 or term <= 0 or rate < 0:
                    raise ValueError
            except (ValueError, ParseError):
                QMessageBox.warning(dlg, "Loans", "Enter valid loan details.")
                continue
            try:
                save(v["name"], principal, rate, term, v["start"], v["account_id"])
            except ValueError as e:
                QMessageBox.warning(dlg, "Loans", str(e))
                continue
            self.reload_loans()
            return

    def delete_loan(self):
        loan_id = self._loan_id()
        if loan_id is None:
            return
        if QMessageBox.question(
            self, "Loans", "Delete this loan and its payment history?",
            QMessageBox.Yes | QMessageBox.No,
        ) == QMessageBox.Yes:
            self.conn_delete(loan_id)
            self.reload_loans()

    def conn_delete(self, loan_id):
        self.repo.conn.execute("DELETE FROM loans WHERE id = ?", (loan_id,))
        self.repo.conn.commit()

    def record_payment(self):
        loan_id = self._loan_id()
        if loan_id is None:
            return
        loan = next(l for l in self.loans.loans() if l["id"] == loan_id)
        pmt = monthly_payment(loan["principal_cents"], loan["annual_rate"],
                              loan["term_months"])
        dlg = PaymentDialog(loan["name"], pmt, self)
        while dlg.exec():
            v = dlg.values()
            try:
                amount = _money_to_cents(v["amount"])
                extra = _money_to_cents(v["extra"]) if v["extra"] else 0
            except ParseError:
                QMessageBox.warning(dlg, "Loans", "Amounts must be numbers.")
                continue
            try:
                self.loans.record_payment(loan_id, v["date"], amount, extra)
            except ValueError as e:
                QMessageBox.warning(dlg, "Loans", str(e))
                continue
            self.reload_loans()
            return
