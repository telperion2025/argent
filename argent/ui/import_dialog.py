"""Import dialog: choose account + file, preview, CSV column mapping, import."""

from __future__ import annotations

import csv
import os

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QPushButton,
    QTableWidget, QTableWidgetItem, QFileDialog, QMessageBox, QCheckBox,
    QHeaderView, QGroupBox, QFormLayout, QAbstractItemView, QDialogButtonBox,
)

from ..core.csv_layout import Layout, check_signs, find_layout, plain_csv
from ..core.importers import parse_qif, parse_ofx, parse_csv, ImportError_
from ..core.repository import Repository

FIELDS = ["date", "payee", "amount", "debit", "credit", "memo", "category",
          "fee", "balance"]
FIELD_LABELS = {
    "date": "Date", "payee": "Payee", "amount": "Amount",
    "debit": "or Debit column", "credit": "or Credit column",
    "memo": "Memo", "category": "Category",
    "fee": "Fee on top of the amount", "balance": "Balance (to check against)",
}


def decode_statement(data: bytes) -> str:
    """Banks export UTF-8 or the older Windows encoding, without saying which."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def statement_kind(path: str, text: str) -> str:
    """"qif", "ofx" or "csv", by what the file holds and then by its name."""
    start = text[:2000].lstrip().upper()
    ext = path.lower().rsplit(".", 1)[-1]
    if start.startswith(("!TYPE:", "!ACCOUNT", "!OPTION")) or ext == "qif":
        return "qif"
    if "<OFX>" in start or start.startswith("OFXHEADER") or ext in ("ofx", "qfx"):
        return "ofx"
    return "csv"


class ImportDialog(QDialog):
    def __init__(self, repo: Repository, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.setWindowTitle("Import")
        self.resize(860, 560)

        v = QVBoxLayout(self)

        top = QHBoxLayout()
        top.addWidget(QLabel("Account:"))
        self.account_combo = QComboBox()
        for acct in repo.accounts():
            self.account_combo.addItem(acct["name"], acct["id"])
        top.addWidget(self.account_combo)
        self.date_order = QComboBox()
        self.date_order.addItem("Dates: Day/Month/Year (SA, UK)", "dmy")
        self.date_order.addItem("Dates: Month/Day/Year (US)", "mdy")
        top.addWidget(self.date_order)
        self.dedup_check = QCheckBox("Skip duplicates")
        self.dedup_check.setChecked(True)
        self.dedup_check.setToolTip(
            "Skip rows that exactly match an existing transaction "
            "(same date, payee and amount).")
        top.addWidget(self.dedup_check)
        self.pick_btn = QPushButton("Choose file…")
        self.pick_btn.clicked.connect(self.pick_file)
        top.addWidget(self.pick_btn)
        self.file_label = QLabel("No file selected")
        v.addLayout(top)

        # CSV mapping controls (hidden until a CSV is loaded)
        self.mapping_group = QGroupBox("CSV column mapping")
        form = QFormLayout(self.mapping_group)
        self.header_check = QCheckBox("The table starts with column names")
        self.header_check.setChecked(True)
        self.header_check.stateChanged.connect(self.reparse)
        self.date_order.currentIndexChanged.connect(self.reparse)
        form.addRow(self.header_check)
        self.mapping_combos: dict[str, QComboBox] = {}
        for field in FIELDS:
            combo = QComboBox()
            combo.currentIndexChanged.connect(self.reparse)
            self.mapping_combos[field] = combo
            form.addRow(FIELD_LABELS[field], combo)
        v.addWidget(self.mapping_group)
        self.mapping_group.setVisible(False)

        self.preview = QTableWidget()
        self.preview.setEditTriggers(QAbstractItemView.NoEditTriggers)
        v.addWidget(self.preview)

        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        v.addWidget(self.status_label)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        buttons.button(QDialogButtonBox.Ok).setText("Import")
        buttons.accepted.connect(self.do_import)
        buttons.rejected.connect(self.reject)
        v.addWidget(buttons)

        self._text = ""
        self._kind = None
        self._rows = []
        self._layout = Layout()

    # ---- File picking and parsing ------------------------------------------

    def pick_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import file", "",
            "Statements (*.qif *.ofx *.qfx *.csv *.txt);;All files (*)",
        )
        if not path:
            return
        try:
            with open(path, "rb") as f:
                self._text = decode_statement(f.read())
        except OSError as e:
            QMessageBox.warning(self, "Import", f"Cannot read file: {e}")
            return
        self.file_label.setText(os.path.basename(path))
        self._kind = statement_kind(path, self._text)
        self._load()

    def _load(self):
        self.mapping_group.setVisible(self._kind == "csv")
        if not self._text.strip():
            self._text = ""
            self._show_error("The file is empty")
            return
        if self._kind == "csv":
            try:
                self._text = plain_csv(self._text)
                self._layout = find_layout(self._text,
                                           self.date_order.currentData())
            except (ImportError_, csv.Error) as e:
                self._text = ""
                self._show_error(e)
                return
            self._fill_csv_columns()
        self.reparse()

    def _fill_csv_columns(self):
        """Offer the file's columns, and start from the ones that fit."""
        self.header_check.blockSignals(True)
        self.header_check.setChecked(self._layout.has_header)
        self.header_check.blockSignals(False)
        for field, combo in self.mapping_combos.items():
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("(none)", -1)
            for i, name in enumerate(self._layout.names):
                combo.addItem(f"{i + 1}: {name}" if name else f"Column {i + 1}", i)
            combo.setCurrentIndex(self._layout.columns.get(field, -1) + 1)
            combo.blockSignals(False)

    def _show_error(self, error):
        self._rows = []
        self.status_label.setText(f"Error: {error}")
        self.preview.setRowCount(0)

    def reparse(self):
        if not self._text:
            return
        left_out = []
        notes = []
        try:
            if self._kind == "qif":
                self._rows = parse_qif(self._text, date_pref=self.date_order.currentData())
            elif self._kind == "ofx":
                self._rows = parse_ofx(self._text)
            else:
                mapping = {
                    f: c.currentData() for f, c in self.mapping_combos.items()
                }
                self._rows = parse_csv(
                    self._text, mapping,
                    has_header=self.header_check.isChecked(),
                    delimiter=self._layout.delimiter,
                    date_pref=self.date_order.currentData(),
                    top=self._layout.top,
                    left_out=left_out,
                )
                notes = self._check_csv(mapping, left_out)
        except (ImportError_, csv.Error) as e:
            self._show_error(e)
            return
        self._render_preview(notes)

    def _check_csv(self, mapping: dict, left_out: list) -> list[str]:
        """What to tell the user about how the CSV file was read."""
        notes = []
        signs = check_signs(self._rows)
        if signs == "reversed":
            for row in self._rows:
                row["amount_cents"] = -row["amount_cents"]
            notes.append("The bank writes money out as a plus in this file. "
                         "Argent turned the amounts round, and they now agree "
                         "with the bank's running balance.")
        elif signs == "right":
            notes.append("The amounts agree with the bank's running balance.")
        if left_out:
            shown = "; ".join(" ".join(c for c in row if c)
                              for row in left_out[:3])
            more = f"; and {len(left_out) - 3} more" if len(left_out) > 3 else ""
            notes.append(f"Left out because they are not transactions: "
                         f"{shown}{more}.")
        if self._layout.fee_ignored and mapping["fee"] < 0:
            notes.append(
                f"The column \"{self._layout.fee_ignored}\" is not counted. If "
                "the bank takes those charges on top of the amounts, choose it "
                f"under \"{FIELD_LABELS['fee']}\".")
        return notes

    def _render_preview(self, notes=()):
        self.preview.setColumnCount(5)
        self.preview.setHorizontalHeaderLabels(
            ["Date", "Payee", "Amount", "Memo", "Category"]
        )
        self.preview.setRowCount(len(self._rows))
        for i, r in enumerate(self._rows):
            amt = r["amount_cents"]
            self.preview.setItem(i, 0, QTableWidgetItem(r["date"]))
            self.preview.setItem(i, 1, QTableWidgetItem(r.get("payee", "")))
            self.preview.setItem(i, 2, QTableWidgetItem(f"{amt / 100:,.2f}"))
            self.preview.setItem(i, 3, QTableWidgetItem(r.get("memo", "")))
            category = r.get("category", "")
            if r.get("splits"):
                category = "Split: " + ", ".join(
                    l["category"] or "Uncategorized" for l in r["splits"])
            elif r.get("transfer"):
                category = f"[{r['transfer']}]"
            self.preview.setItem(i, 4, QTableWidgetItem(category))
        self.preview.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        status = f"{len(self._rows)} transactions ready to import"
        accounts = sorted({r["account"] for r in self._rows if r.get("account")})
        if len(accounts) > 1:
            status += (f". The file covers {len(accounts)} accounts, and each "
                       "transaction goes to the account of the same name: "
                       + ", ".join(accounts))
        self.status_label.setText("\n".join([status, *notes]))

    def do_import(self):
        account_id = self.account_combo.currentData()
        if not self._rows or account_id is None:
            QMessageBox.information(
                self, "Import", "Choose a file with transactions to import first."
            )
            return
        try:
            result = self.repo.import_transactions(
                account_id, self._rows,
                skip_duplicates=self.dedup_check.isChecked())
        except (ValueError, ImportError_) as e:
            QMessageBox.warning(
                self, "Import",
                f"Nothing was imported:\n{e}\n\n"
                "Fix the problem and import again (the whole file "
                "is imported in one step).")
            return
        QMessageBox.information(
            self, "Import",
            f"Imported {result['imported']} transactions "
            f"({result['skipped']} duplicates skipped)."
        )
        self.accept()
