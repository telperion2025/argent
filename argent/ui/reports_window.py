"""Reports window: Money-style report picker with chart + table views.

Reports:
  - Spending by Category (pie + table, month picker)
  - Cash Flow by Month (grouped bars + table, year picker)
  - Net Worth Over Time (line + table, last N months)
  - the reports the user customised and saved, listed below these
"""

from __future__ import annotations

import csv
import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QLineEdit, QMessageBox,
    QPushButton, QSplitter, QListWidget, QListWidgetItem, QWidget, QVBoxLayout,
    QHBoxLayout, QLabel, QComboBox, QTabWidget, QHeaderView,
    QAbstractItemView, QTableWidget, QTableWidgetItem,
)
from PySide6.QtCharts import (QChart, QChartView, QPieSeries, QBarSeries,
                              QBarSet, QBarCategoryAxis, QValueAxis, QLineSeries)
from PySide6.QtGui import QPainter

from ..core.reports import GROUPS, KINDS, PERIODS, ReportOptions, Reports
from .register_model import cents_to_str
from .widgets import category_label, date_edit, iso_date, select

REPORTS = ["Spending by Category", "Cash Flow by Month", "Net Worth Over Time"]
MONTHS = ["January", "February", "March", "April", "May", "June",
          "July", "August", "September", "October", "November", "December"]


class CheckList(QListWidget):
    """A list to tick items in. Nothing ticked stands for everything."""

    def __init__(self, items, chosen):
        super().__init__()
        self.setMaximumHeight(150)
        for label, key in items:
            item = QListWidgetItem(label, self)
            item.setData(Qt.UserRole, key)
            item.setCheckState(Qt.Checked if key in (chosen or ()) else Qt.Unchecked)

    def chosen(self):
        items = (self.item(i) for i in range(self.count()))
        return [i.data(Qt.UserRole) for i in items
                if i.checkState() == Qt.Checked] or None


class ReportDialog(QDialog):
    """Customise a report."""

    def __init__(self, repo, name: str = "", options: ReportOptions = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Customise Report")
        o = options or ReportOptions()
        self.form = form = QFormLayout(self)
        self.name = QLineEdit(name)
        self.kind = _choices(KINDS, o.kind)
        self.period = _choices(PERIODS, o.period)
        self.start = date_edit(o.start or "")
        self.end = date_edit(o.end or "")
        self.group = _choices(GROUPS, o.group)
        self.accounts = CheckList(
            [(a["name"], a["id"]) for a in repo.accounts(include_archived=True)],
            o.accounts)
        self.categories = CheckList(
            [(category_label(c), c["id"]) for c in repo.categories()], o.categories)
        form.addRow("Name:", self.name)
        form.addRow("Shows:", self.kind)
        form.addRow("Period:", self.period)
        form.addRow("From:", self.start)
        form.addRow("To:", self.end)
        form.addRow("One line for each:", self.group)
        form.addRow("Only these accounts:", self.accounts)
        form.addRow("Only these categories:", self.categories)
        note = QLabel("Tick nothing to include everything. A category includes "
                      "its subcategories.")
        note.setWordWrap(True)
        form.addRow(note)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.kind.currentIndexChanged.connect(self._show_fields)
        self.period.currentIndexChanged.connect(self._show_fields)
        self._show_fields()

    def _show_fields(self):
        kind = self.kind.currentData()
        custom = self.period.currentData() == "custom"
        self.form.setRowVisible(self.start, custom)
        self.form.setRowVisible(self.end, custom)
        self.form.setRowVisible(self.group, kind == "spending")
        self.form.setRowVisible(self.categories, kind != "net_worth")

    def options(self) -> ReportOptions:
        kind, period = self.kind.currentData(), self.period.currentData()
        custom = period == "custom"
        return ReportOptions(
            kind, period,
            iso_date(self.start) if custom else None,
            iso_date(self.end) if custom else None,
            self.group.currentData(), self.accounts.chosen(),
            self.categories.chosen() if kind != "net_worth" else None)


def _choices(labels: dict, selected: str) -> QComboBox:
    combo = QComboBox()
    for key, label in labels.items():
        combo.addItem(label, key)
    select(combo, selected)
    return combo


class ReportsWindow(QDialog):
    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.reports = Reports(repo.conn)
        self.setWindowTitle("Reports")
        self.resize(950, 620)

        splitter = QSplitter(Qt.Horizontal)

        # Left: report picker (Money style)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.addWidget(QLabel("Reports"))
        self.report_list = QListWidget()
        self._fill_list()
        self.report_list.currentRowChanged.connect(self.run_report)
        lv.addWidget(self.report_list)

        param = QHBoxLayout()
        self.month_combo = QComboBox()
        self.year_combo = QComboBox()
        self.span_combo = QComboBox()
        now = datetime.date.today()
        for i, m in enumerate(MONTHS, 1):
            self.month_combo.addItem(m, f"{i:02d}")
        self.month_combo.setCurrentIndex(now.month - 1)
        for y in range(now.year - 5, now.year + 2):
            self.year_combo.addItem(str(y), y)
        self.year_combo.setCurrentText(str(now.year))
        self.span_combo.addItem("Last 6 months", 6)
        self.span_combo.addItem("Last 12 months", 12)
        self.span_combo.addItem("Last 24 months", 24)
        self.month_combo.currentIndexChanged.connect(self.run_report)
        self.year_combo.currentIndexChanged.connect(self.run_report)
        self.span_combo.currentIndexChanged.connect(self.run_report)
        param.addWidget(self.month_combo)
        param.addWidget(self.year_combo)
        param.addWidget(self.span_combo)
        lv.addLayout(param)
        actions = QHBoxLayout()
        for label, slot in (("New…", self.new_report), ("Edit…", self.edit_report),
                            ("Delete…", self.delete_report)):
            button = QPushButton(label)
            button.clicked.connect(slot)
            actions.addWidget(button)
        self.btn_edit, self.btn_delete = (actions.itemAt(1).widget(),
                                          actions.itemAt(2).widget())
        lv.addLayout(actions)
        export = QPushButton("Export as CSV…")
        export.clicked.connect(self.export)
        lv.addWidget(export)
        lv.addStretch(1)
        splitter.addWidget(left)

        # Right: chart tab + table tab
        self.tabs = QTabWidget()
        self.chart_view = QChartView()
        self.chart_view.setRenderHint(QPainter.Antialiasing)
        self.table = QTableWidget()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tabs.addTab(self.chart_view, "Chart")
        self.tabs.addTab(self.table, "Data")
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(1, 1)

        v = QVBoxLayout(self)
        v.addWidget(splitter)
        self.heading = QLabel("")
        f = self.heading.font()
        f.setPointSize(13)
        f.setBold(True)
        self.heading.setFont(f)
        v.insertWidget(0, self.heading)

        self.run_report()

    # ---- Customised reports ------------------------------------------------

    def _fill_list(self, current: int = 0):
        """List the reports and select one: a row, or a saved report's id
        negated."""
        self.report_list.blockSignals(True)
        self.report_list.clear()
        self.saved = self.reports.saved()
        for name in REPORTS + [name for _, name, _ in self.saved]:
            QListWidgetItem(name, self.report_list)
        for i, (report_id, _, _) in enumerate(self.saved, len(REPORTS)):
            if report_id == -current:
                current = i
        self.report_list.setCurrentRow(current)
        self.report_list.blockSignals(False)

    def _current_saved(self):
        """(id, name, options) of the selected report, None for a built-in one."""
        i = self.report_list.currentRow() - len(REPORTS)
        return self.saved[i] if 0 <= i < len(self.saved) else None

    def new_report(self):
        self._edit(ReportDialog(self.repo, parent=self))

    def edit_report(self):
        report = self._current_saved()
        if report is not None:
            self._edit(ReportDialog(self.repo, *report[1:], parent=self), report[0])

    def _edit(self, dlg: ReportDialog, report_id=None):
        while dlg.exec():
            try:
                saved = self.reports.save(dlg.name.text(), dlg.options(), report_id)
            except ValueError as e:
                QMessageBox.warning(dlg, "Reports", str(e))
                continue
            self._fill_list(-saved)
            self.run_report()
            return

    def delete_report(self):
        report = self._current_saved()
        if report is None:
            return
        if QMessageBox.question(
            self, "Reports", f"Delete the report “{report[1]}”?",
            QMessageBox.Yes | QMessageBox.No,
        ) == QMessageBox.Yes:
            self.reports.delete(report[0])
            self._fill_list()
            self.run_report()

    def export(self):
        """Save the report's table as a CSV file."""
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Report", f"{self.report_list.currentItem().text()}.csv",
            "CSV (*.csv)")
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"
        t = self.table
        rows = [[t.horizontalHeaderItem(c).text() for c in range(t.columnCount())]]
        # numbers without thousands separators, which a spreadsheet can add up
        rows += [[t.item(r, 0).text()]
                 + [t.item(r, c).text().replace(",", "") for c in range(1, t.columnCount())]
                 for r in range(t.rowCount())]
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                csv.writer(f).writerows(rows)
        except OSError as e:
            QMessageBox.warning(self, "Reports", f"The report was not saved: {e}")

    # ---- Report runners ---------------------------------------------------

    def run_report(self):
        saved = self._current_saved()
        self.btn_edit.setEnabled(saved is not None)
        self.btn_delete.setEnabled(saved is not None)
        idx = self.report_list.currentRow()
        self.month_combo.setVisible(idx == 0)
        self.year_combo.setVisible(idx in (0, 1))
        self.span_combo.setVisible(idx == 2)
        if saved is not None:
            _, name, options = saved
            self.heading.setText(f"{name} — {options.dates()[0]} to {options.dates()[1]}")
            if options.kind == "spending":
                self._spending(self.reports.spending(options), GROUPS[options.group])
            elif options.kind == "cash_flow":
                self._cash_flow(self.reports.cash_flow_between(
                    *options.dates(), options.accounts, options.categories))
            else:
                self._net_worth(self.reports.net_worth(options))
        elif idx == 0:
            month = f"{self.year_combo.currentData()}-{self.month_combo.currentData()}"
            self.heading.setText(f"Spending by Category — {self.month_combo.currentText()} "
                                 f"{self.year_combo.currentText()}")
            self._spending(self.reports.spending(ReportOptions(
                period="custom", start=month + "-01", end=month + "-31")), "Category")
        elif idx == 1:
            year = self.year_combo.currentData()
            self.heading.setText(f"Cash Flow by Month — {year}")
            self._cash_flow(self.reports.cash_flow(year))
        else:
            n = self.span_combo.currentData()
            self.heading.setText(f"Net Worth Over Time — last {n} months")
            self._net_worth(self.reports.net_worth_series(n))

    def _fill_table(self, headers: list[str], rows: list[list[str]]):
        self.table.clear()
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, text in enumerate(row):
                self.table.setItem(r, c, QTableWidgetItem(text))
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

    def _spending(self, rows, group: str):
        series = QPieSeries()
        for label, cents in rows:
            if cents > 0:
                slice_ = series.append(label.split(" : ")[-1], cents / 100.0)
                slice_.setLabelVisible(True)
        chart = QChart()
        chart.addSeries(series)
        chart.setTitle("Expenses")
        self.chart_view.setChart(chart)
        self._fill_table([group, "Amount"],
                         [[label, cents_to_str(cents)] for label, cents in rows])

    def _cash_flow(self, data):
        long = len({d["month"][:4] for d in data}) > 1  # labels need the year
        income_set = QBarSet("Income")
        expense_set = QBarSet("Expenses")
        for d in data:
            income_set.append(d["income"] / 100.0)
            expense_set.append(d["expenses"] / 100.0)
        series = QBarSeries()
        series.append(income_set)
        series.append(expense_set)
        chart = QChart()
        chart.addSeries(series)
        categories = [d["month"] if long else d["label"] for d in data]
        axis_x = QBarCategoryAxis()
        axis_x.append(categories)
        if len(data) > 12:
            axis_x.setLabelsAngle(-90)
        chart.addAxis(axis_x, Qt.AlignBottom)
        series.attachAxis(axis_x)
        axis_y = QValueAxis()
        vals = [v for d in data for v in (d["income"] / 100.0, d["expenses"] / 100.0)]
        # refunds can push a month's expenses below zero
        axis_y.setRange(min(min(vals) * 1.1, 0),
                        max(vals) * 1.1 if max(vals) > 0 else 10)
        chart.addAxis(axis_y, Qt.AlignLeft)
        series.attachAxis(axis_y)
        chart.setTitle("Income vs Expenses")
        self.chart_view.setChart(chart)

        self._fill_table(
            ["Month", "Income", "Expenses", "Net"],
            [[d["month"], *(cents_to_str(d[k]) for k in ("income", "expenses", "net"))]
             for d in data])

    def _net_worth(self, data):
        series = QLineSeries()
        for i, d in enumerate(data):
            # x must be numeric (a category axis maps index -> month label);
            # appending the month string directly raises TypeError
            series.append(i, d["net_worth"] / 100.0)
        chart = QChart()
        chart.addSeries(series)
        axis_x = QBarCategoryAxis()
        axis_x.append([d["month"] for d in data])
        if len(data) > 12:
            axis_x.setLabelsAngle(-90)
        chart.addAxis(axis_x, Qt.AlignBottom)
        series.attachAxis(axis_x)
        axis_y = QValueAxis()
        vals = [d["net_worth"] / 100.0 for d in data]
        lo, hi = min(vals), max(vals)
        if lo == hi:
            lo, hi = lo - 10, hi + 10
        axis_y.setRange(lo * 0.95 if lo > 0 else lo * 1.05,
                        hi * 1.05 if hi > 0 else hi * 0.95)
        chart.addAxis(axis_y, Qt.AlignLeft)
        series.attachAxis(axis_y)
        chart.setTitle("Net Worth")
        self.chart_view.setChart(chart)

        self._fill_table(["Month", "Net Worth"],
                         [[d["month"], cents_to_str(d["net_worth"])] for d in data])
