"""Portfolio window: holdings with cost basis, market value and gain/loss,
price update (manual or CSV) and a price history chart per security."""

from __future__ import annotations

from PySide6.QtCore import Qt, QDate
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QPushButton,
    QTableWidget, QTableWidgetItem, QMessageBox, QHeaderView, QFileDialog,
    QInputDialog, QDialogButtonBox, QTabWidget, QAbstractItemView, QSplitter,
    QListWidget, QListWidgetItem, QWidget,
)
from PySide6.QtCharts import QChart, QChartView, QLineSeries, QBarCategoryAxis, QValueAxis
from PySide6.QtGui import QPainter, QColor
from PySide6.QtWidgets import QDateEdit, QFormLayout, QLineEdit

from ..core.investments import GAIN_METHODS, Investments
from ..core.repository import Repository
from ..core.importers import _money_to_cents, _price_to_cents, ImportError_ as ParseError
from .register_model import cents_to_str, price_to_str
from .widgets import select

COLUMNS = ["Symbol", "Name", "Units", "Last Price", "Market Value",
           "Cost Basis", "Unrealized G/L", "Realized G/L", "Dividends"]


def units_str(u: float) -> str:
    return f"{u:,.6f}".rstrip("0").rstrip(".") if u else ""


class TradeDialog(QDialog):
    def __init__(self, inv: Investments, kind: str, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.inv = inv
        titles = {"buy": "Buy Security", "sell": "Sell Security", "dividend": "Record Dividend"}
        self.setWindowTitle(titles[kind])
        form = QFormLayout(self)
        self.symbol = QComboBox()
        for s in inv.securities():
            self.symbol.addItem(f"{s['symbol']} — {s['name']}" if s["name"] else s["symbol"], s["id"])
        self.symbol_edit = QLineEdit()
        self.symbol_edit.setPlaceholderText("New symbol (optional)")
        self.date = QDateEdit()
        self.date.setDisplayFormat("yyyy-MM-dd")
        self.date.setDate(QDate.currentDate())
        self.date.setCalendarPopup(True)
        self.units = QLineEdit()
        self.units.setPlaceholderText("10" if kind != "dividend" else "")
        self.price = QLineEdit()
        self.price.setPlaceholderText("Price per unit" if kind != "dividend" else "")
        self.fee = QLineEdit("0.00")
        self.amount = QLineEdit()
        self.amount.setPlaceholderText("Dividend amount")
        form.addRow("Date:", self.date)
        form.addRow("Security:", self.symbol)
        form.addRow("or new symbol:", self.symbol_edit)
        if kind != "dividend":
            form.addRow("Units:", self.units)
            form.addRow("Price per unit:", self.price)
            form.addRow("Fee:", self.fee)
        else:
            form.addRow("Amount:", self.amount)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def values(self):
        return {
            "date": self.date.date().toString("yyyy-MM-dd"),
            "security_id": self.symbol.currentData(),
            "new_symbol": self.symbol_edit.text().strip(),
            "units": self.units.text().strip(),
            "price": self.price.text().strip(),
            "fee": self.fee.text().strip(),
            "amount": self.amount.text().strip(),
        }



class PortfolioWindow(QDialog):
    def __init__(self, repo: Repository, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.inv = Investments(repo.conn)
        self.setWindowTitle("Portfolio")
        self.resize(960, 600)

        v = QVBoxLayout(self)

        top = QHBoxLayout()
        top.addWidget(QLabel("Account:"))
        self.account_combo = QComboBox()
        inv_accounts = [a for a in repo.accounts() if a["type"] == "investment"]
        self.account_combo.addItem("All investment accounts", None)
        for a in inv_accounts:
            self.account_combo.addItem(a["name"], a["id"])
        self.account_combo.currentIndexChanged.connect(self.reload)
        top.addWidget(self.account_combo)
        for label, kind in [("Buy…", "buy"), ("Sell…", "sell"), ("Dividend…", "dividend")]:
            btn = QPushButton(label)
            btn.clicked.connect(lambda _=False, k=kind: self.trade(k))
            top.addWidget(btn)
        btn_price = QPushButton("Update Prices…")
        btn_price.clicked.connect(self.update_prices)
        top.addWidget(btn_price)
        top.addStretch(1)
        top.addWidget(QLabel("Share gains:"))
        self.method_combo = QComboBox()
        for key, label in GAIN_METHODS.items():
            self.method_combo.addItem(label, key)
        select(self.method_combo, self.inv.gain_method())
        self.method_combo.currentIndexChanged.connect(self.change_method)
        top.addWidget(self.method_combo)
        v.addLayout(top)

        self.tabs = QTabWidget()
        self.table = QTableWidget()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tabs.addTab(self.table, "Holdings")

        # price history chart tab
        hist = QWidget()
        hv = QHBoxLayout(hist)
        self.sec_list = QListWidget()
        self.sec_list.currentRowChanged.connect(self.draw_history)
        hv.addWidget(self.sec_list)
        self.chart_view = QChartView()
        self.chart_view.setRenderHint(QPainter.Antialiasing)
        hv.addWidget(self.chart_view)
        self.tabs.addTab(hist, "Price History")
        v.addWidget(self.tabs)

        self.total_label = QLabel("")
        f = self.total_label.font()
        f.setBold(True)
        self.total_label.setFont(f)
        v.addWidget(self.total_label)

        self.reload()

    def change_method(self):
        """Applies to the whole file and to past sales too."""
        self.inv.set_gain_method(self.method_combo.currentData())
        self.reload()

    def _account_id(self):
        return self.account_combo.currentData()

    def reload(self):
        rows = self.inv.holdings(self._account_id())
        self.table.setColumnCount(len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setRowCount(len(rows))
        for i, h in enumerate(rows):
            price = h["last_price"]
            vals = [
                h["symbol"], h["name"], units_str(h["units"]),
                price_to_str(price) if price is not None else "—",
                cents_to_str(h["market_value"]) if h["market_value"] is not None else "—",
                cents_to_str(h["cost"]) if h["cost"] else "",
                cents_to_str(h["unrealized"]) if h["unrealized"] else "",
                cents_to_str(h["realized"]) if h["realized"] else "",
                cents_to_str(h["income"]) if h["income"] else "",
            ]
            for c, val in enumerate(vals):
                item = QTableWidgetItem(val)
                if c in (3, 4, 5, 6, 7, 8):
                    item.setTextAlignment(int(Qt.AlignRight | Qt.AlignVCenter))
                negative = ((c == 6 and h["unrealized"] < 0)
                            or (c == 7 and h["realized"] < 0))
                if negative:
                    item.setForeground(QColorRed())
                self.table.setItem(i, c, item)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

        t = self.inv.portfolio_total(self._account_id())
        self.total_label.setText(
            f"Market value: {cents_to_str(t['market_value'])}   "
            f"Cost: {cents_to_str(t['cost'])}   "
            f"Unrealized: {cents_to_str(t['unrealized'])}   "
            f"Realized: {cents_to_str(t['realized'])}   "
            f"Dividends: {cents_to_str(t['income'])}"
            + ("" if t["priced"] else "   (enter prices to value the portfolio)")
        )

        self.sec_list.clear()
        for s in self.inv.securities():
            QListWidgetItem(s["symbol"], self.sec_list)
        self.draw_history()

    def draw_history(self):
        row = self.sec_list.currentItem()
        self.chart_view.setChart(QChart())  # empty
        if row is None:
            return
        sym = row.text()
        sec = next((s for s in self.inv.securities() if s["symbol"] == sym), None)
        if sec is None:
            return
        hist = list(reversed(self.inv.price_history(sec["id"])))
        if not hist:
            return
        series = QLineSeries()
        for i, h in enumerate(hist):
            # x must be numeric; the category axis maps index -> date label
            series.append(i, h["price_cents"] / 100.0)
        chart = QChart()
        chart.addSeries(series)
        axis_x = QBarCategoryAxis()
        axis_x.append([h["date"] for h in hist])
        chart.addAxis(axis_x, Qt.AlignBottom)
        series.attachAxis(axis_x)
        axis_y = QValueAxis()
        vals = [h["price_cents"] / 100.0 for h in hist]
        lo, hi = min(vals), max(vals)
        if lo == hi:
            lo, hi = lo - 1, hi + 1
        axis_y.setRange(lo * 0.95 if lo > 0 else lo * 1.05,
                        hi * 1.05 if hi > 0 else hi * 0.95)
        chart.addAxis(axis_y, Qt.AlignLeft)
        series.attachAxis(axis_y)
        chart.setTitle(f"{sym} price history")
        self.chart_view.setChart(chart)

    def trade(self, kind):
        accounts = [a for a in self.repo.accounts() if a["type"] == "investment"]
        if not accounts:
            QMessageBox.information(
                self, "Portfolio",
                "Create an investment account first (File → New Account…)."
            )
            return
        names = [a["name"] for a in accounts]
        if len(accounts) > 1:
            name, ok = QInputDialog.getItem(self, "Account", "Account:", names)
            if not ok:
                return
        else:
            name, ok = names[0], True
        account = next(a for a in accounts if a["name"] == name)

        dlg = TradeDialog(self.inv, kind, self)
        while dlg.exec():
            vals = dlg.values()
            # validate the numbers BEFORE creating any security, so a failed
            # trade cannot leave an orphan security behind
            try:
                if kind == "dividend":
                    amount = _money_to_cents(vals["amount"])
                    if amount <= 0:
                        raise ValueError
                else:
                    units = float(vals["units"])
                    price = _price_to_cents(vals["price"])
                    fee = _money_to_cents(vals["fee"] or "0")
                    if units <= 0 or price <= 0:
                        raise ValueError
            except (ValueError, ParseError):
                QMessageBox.warning(dlg, "Portfolio", "Enter valid numbers.")
                continue
            sec_id = vals["security_id"]
            created_now = False
            if vals["new_symbol"]:
                sec_id = self.inv.add_security(vals["new_symbol"], "")
                created_now = True
            if sec_id is None:
                QMessageBox.warning(dlg, "Portfolio", "Choose or enter a security.")
                continue
            try:
                if kind == "dividend":
                    self.inv.dividend(account["id"], sec_id, vals["date"], amount)
                elif kind == "buy":
                    self.inv.buy(account["id"], sec_id, vals["date"], units, price, fee)
                else:
                    self.inv.sell(account["id"], sec_id, vals["date"], units, price, fee)
            except ValueError as e:
                QMessageBox.warning(dlg, "Portfolio", str(e))
                # only clean up a security THIS attempt created; a
                # pre-existing (even if unused) one must survive
                if created_now:
                    self.inv.delete_security_if_unused(sec_id)
                continue
            # also record the traded price
            if kind != "dividend":
                self.inv.record_price(sec_id, vals["date"], price)
            self.reload()
            return

    def update_prices(self):
        mode, ok = QInputDialog.getItem(
            self, "Update Prices",
            "Update one price or import a prices CSV (symbol,date,price)?",
            ["Single price…", "Import CSV, dates day/month/year…",
             "Import CSV, dates month/day/year (US)…"],
        )
        if not ok:
            return
        if mode == "Single price…":
            secs = [s["symbol"] for s in self.inv.securities()]
            if not secs:
                QMessageBox.information(self, "Prices", "No securities yet.")
                return
            sym, ok = QInputDialog.getItem(self, "Prices", "Security:", secs)
            if not ok:
                return
            sec = next(s for s in self.inv.securities() if s["symbol"] == sym)
            price_txt, ok = QInputDialog.getText(
                self, "Prices", f"Latest price for {sym}:", QLineEdit.Normal,
                price_to_str(self.inv.latest_price(sec["id"]) or 0),
            )
            if not ok or not price_txt.strip():
                return
            try:
                price = _price_to_cents(price_txt)
            except ParseError:
                QMessageBox.warning(self, "Prices", "Price must be a number.")
                return
            if price < 0:
                QMessageBox.warning(self, "Prices", "Price cannot be negative.")
                return
            self.inv.record_price(sec["id"], _today(), price)
        else:
            path, _ = QFileDialog.getOpenFileName(
                self, "Prices CSV", "", "CSV (*.csv *.txt);;All files (*)"
            )
            if not path:
                return
            try:
                with open(path, encoding="utf-8-sig", errors="replace") as f:
                    text = f.read()
            except OSError as e:
                QMessageBox.warning(self, "Prices", f"Cannot read file: {e}")
                return
            try:
                result = self.inv.import_prices_csv(
                    text, date_pref="mdy" if "(US)" in mode else "dmy")
            except ValueError as e:
                QMessageBox.warning(self, "Prices", str(e))
                return
            QMessageBox.information(
                self, "Prices", f"Updated {result['updated']} prices."
            )
        self.reload()


def _today():
    import datetime
    return datetime.date.today().isoformat()


def QColorRed():
    return QColor("firebrick")
