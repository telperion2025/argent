"""Reports window: Money-style report picker with chart + table views.

Reports:
  - Spending by Category (pie + table, month picker)
  - Cash Flow by Month (grouped bars + table, year picker)
  - Net Worth Over Time (line + table, last N months)
"""

from __future__ import annotations

import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QSplitter, QListWidget, QListWidgetItem, QWidget, QVBoxLayout,
    QHBoxLayout, QLabel, QComboBox, QTabWidget, QTableView, QHeaderView,
    QAbstractItemView, QTableWidget, QTableWidgetItem,
)
from PySide6.QtCharts import (QChart, QChartView, QPieSeries, QBarSeries,
                              QBarSet, QBarCategoryAxis, QValueAxis, QLineSeries)
from PySide6.QtGui import QPainter

from ..core.reports import Reports
from .register_model import cents_to_str

REPORTS = ["Spending by Category", "Cash Flow by Month", "Net Worth Over Time"]
MONTHS = ["January", "February", "March", "April", "May", "June",
          "July", "August", "September", "October", "November", "December"]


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
        for name in REPORTS:
            QListWidgetItem(name, self.report_list)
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

        self.report_list.setCurrentRow(0)

    # ---- Report runners ---------------------------------------------------

    def run_report(self):
        idx = self.report_list.currentRow()
        if idx == 0:
            self._spending()
        elif idx == 1:
            self._cash_flow()
        else:
            self._net_worth()

    def _spending(self):
        month = f"{self.year_combo.currentData()}-{self.month_combo.currentData()}"
        self.month_combo.setVisible(True)
        self.year_combo.setVisible(True)
        self.span_combo.setVisible(False)
        self.heading.setText(f"Spending by Category — {MONTHS[self.month_combo.currentIndex()]} {self.year_combo.currentText()}")
        rows = self.reports.spending_by_category(month + "-01", month + "-31")

        series = QPieSeries()
        for row in rows:
            if row["amount_cents"] > 0:
                slice_ = series.append(row["category"], row["amount_cents"] / 100.0)
                slice_.setLabelVisible(True)
        chart = QChart()
        chart.addSeries(series)
        chart.setTitle("Expenses")
        self.chart_view.setChart(chart)

        self.table.clear()
        self.table.setColumnCount(2)
        self.table.setHorizontalHeaderLabels(["Category", "Amount"])
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            cat = (row["parent"] + " : " + row["category"]) if row["parent"] else row["category"]
            self.table.setItem(i, 0, QTableWidgetItem(cat))
            self.table.setItem(i, 1, QTableWidgetItem(cents_to_str(row["amount_cents"])))
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

    def _cash_flow(self):
        year = self.year_combo.currentData()
        self.month_combo.setVisible(False)
        self.year_combo.setVisible(True)
        self.span_combo.setVisible(False)
        self.heading.setText(f"Cash Flow by Month — {year}")
        data = self.reports.cash_flow(year)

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
        categories = [d["label"] for d in data]
        axis_x = QBarCategoryAxis()
        axis_x.append(categories)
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

        self.table.clear()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["Month", "Income", "Expenses", "Net"])
        self.table.setRowCount(len(data))
        for i, d in enumerate(data):
            self.table.setItem(i, 0, QTableWidgetItem(d["month"]))
            self.table.setItem(i, 1, QTableWidgetItem(cents_to_str(d["income"])))
            self.table.setItem(i, 2, QTableWidgetItem(cents_to_str(d["expenses"])))
            self.table.setItem(i, 3, QTableWidgetItem(cents_to_str(d["net"])))
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

    def _net_worth(self):
        n = self.span_combo.currentData()
        self.month_combo.setVisible(False)
        self.year_combo.setVisible(False)
        self.span_combo.setVisible(True)
        self.heading.setText(f"Net Worth Over Time — last {n} months")
        data = self.reports.net_worth_series(n)

        series = QLineSeries()
        for i, d in enumerate(data):
            # x must be numeric (a category axis maps index -> month label);
            # appending the month string directly raises TypeError
            series.append(i, d["net_worth"] / 100.0)
        chart = QChart()
        chart.addSeries(series)
        axis_x = QBarCategoryAxis()
        axis_x.append([d["month"] for d in data])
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

        self.table.clear()
        self.table.setColumnCount(2)
        self.table.setHorizontalHeaderLabels(["Month", "Net Worth"])
        self.table.setRowCount(len(data))
        for i, d in enumerate(data):
            self.table.setItem(i, 0, QTableWidgetItem(d["month"]))
            self.table.setItem(i, 1, QTableWidgetItem(cents_to_str(d["net_worth"])))
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
