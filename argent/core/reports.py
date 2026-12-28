"""Report queries: spending by category, monthly cash flow, net worth series,
and the reports a user has customised and saved."""

from __future__ import annotations

import calendar
import json
import sqlite3
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Optional

from .db import TX_LINES
from .loans import loan_debt
from .validate import check_iso_date

KINDS = {
    "spending": "Spending",
    "cash_flow": "Cash Flow by Month",
    "net_worth": "Net Worth Over Time",
}
PERIODS = {
    "this_month": "This month",
    "last_month": "Last month",
    "this_year": "This year",
    "last_year": "Last year",
    "last_6_months": "Last 6 months",
    "last_12_months": "Last 12 months",
    "last_24_months": "Last 24 months",
    "custom": "Custom dates",
}
GROUPS = {
    "category": "Subcategory",
    "main": "Main category",
    "payee": "Payee",
}
# the starter tree keeps the main categories one level below these
_ROOTS = ("Expenses", "Income")


@dataclass
class ReportOptions:
    """What a report shows. accounts and categories are ids, or None for
    all; a category includes its subcategories."""
    kind: str = "spending"
    period: str = "this_month"
    start: Optional[str] = None  # for a custom period
    end: Optional[str] = None
    group: str = "category"
    accounts: Optional[list[int]] = None
    categories: Optional[list[int]] = None

    def check(self) -> None:
        if self.kind not in KINDS or self.period not in PERIODS \
                or self.group not in GROUPS:
            raise ValueError("unknown report option")
        if self.period == "custom":
            check_iso_date(self.start, "start date")
            check_iso_date(self.end, "end date")
            if self.end < self.start:
                raise ValueError("the end date is before the start date")

    def dates(self, today: Optional[date] = None) -> tuple[str, str]:
        """First and last day, both included."""
        if self.period == "custom":
            return self.start, self.end
        today = today or date.today()
        first = today.replace(day=1)
        if self.period == "this_month":
            start, end = first, _month_end(today)
        elif self.period == "last_month":
            end = first - timedelta(days=1)
            start = end.replace(day=1)
        elif self.period in ("this_year", "last_year"):
            year = today.year - (self.period == "last_year")
            start, end = date(year, 1, 1), date(year, 12, 31)
        else:
            back = int(self.period.split("_")[1]) - 1
            y, m = divmod(today.year * 12 + today.month - 1 - back, 12)
            start, end = date(y, m + 1, 1), _month_end(today)
        return start.isoformat(), end.isoformat()


def _month_end(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def _months(start: str, end: str) -> list[str]:
    """Every 'YYYY-MM' from one date to another."""
    first = int(start[:4]) * 12 + int(start[5:7]) - 1
    last = int(end[:4]) * 12 + int(end[5:7]) - 1
    return [f"{n // 12:04d}-{n % 12 + 1:02d}" for n in range(first, last + 1)]


class Reports:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    # ---- Saved reports ------------------------------------------------------

    def saved(self) -> list[tuple[int, str, ReportOptions]]:
        """(id, name, options) of each saved report, by name."""
        return [(r["id"], r["name"], ReportOptions(**json.loads(r["options"])))
                for r in self.conn.execute(
                    "SELECT * FROM saved_reports ORDER BY name COLLATE NOCASE")]

    def save(self, name: str, options: ReportOptions,
             report_id: Optional[int] = None) -> int:
        """Save a report, or change the one with that id. Returns its id."""
        name = name.strip()
        if not name:
            raise ValueError("report name required")
        options.check()
        try:
            cur = self.conn.execute(
                "INSERT INTO saved_reports (id, name, options) VALUES (?, ?, ?) "
                "ON CONFLICT (id) DO UPDATE SET name = excluded.name, "
                "options = excluded.options",
                (report_id, name, json.dumps(asdict(options))))
        except sqlite3.IntegrityError as e:
            self.conn.rollback()
            raise ValueError(f"there is already a report named {name!r}") from e
        self.conn.commit()
        return report_id or cur.lastrowid

    def delete(self, report_id: int) -> None:
        self.conn.execute("DELETE FROM saved_reports WHERE id = ?", (report_id,))
        self.conn.commit()

    # ---- Filters ------------------------------------------------------------

    def _with_subcategories(self, ids: list[int]) -> set[int]:
        found, new = set(), set(ids)
        while new:
            found |= new
            new = {r["id"] for r in self.conn.execute(
                "SELECT id, parent_id FROM categories") if r["parent_id"] in new} - found
        return found

    def _filter(self, accounts: Optional[list[int]],
                categories: Optional[list[int]]) -> str:
        """SQL conditions. The ids are integers, so they are safe to write
        into the statement, and there can be more than SQLite has variables."""
        sql = ""
        if accounts is not None:
            sql += f" AND t.account_id IN ({_id_list(accounts)})"
        if categories is not None:
            ids = self._with_subcategories(categories)
            sql += f" AND t.category_id IN ({_id_list(ids)})"
        return sql

    # ---- Spending by category ---------------------------------------------

    def spending_by_category(self, start: str, end: str,
                             accounts: Optional[list[int]] = None,
                             categories: Optional[list[int]] = None) -> list[sqlite3.Row]:
        """Expense totals per category between dates inclusive ('YYYY-MM-DD').
        Refunds (deposits in an expense category) reduce the category's total.
        Excludes transfers, income categories and uncategorised deposits."""
        return self._spending(
            "t.category_id", "COALESCE(c.name, 'Uncategorized')",
            start, end, accounts, categories)

    def _spending(self, group: str, label: str, start: str, end: str,
                  accounts, categories) -> list[sqlite3.Row]:
        return self.conn.execute(
            f"""SELECT {label} AS category,
                      COALESCE(p.name, '') AS parent, c.id AS category_id,
                      -SUM(t.amount_cents) AS amount_cents
               FROM {TX_LINES} t
               LEFT JOIN categories c ON t.category_id = c.id
               LEFT JOIN categories p ON c.parent_id = p.id
               WHERE t.date BETWEEN ? AND ?
                 AND t.transfer_account_id IS NULL
                 AND t.tx_kind IS NULL
                 AND (c.income = 0 OR (c.id IS NULL AND t.amount_cents < 0))
                 {self._filter(accounts, categories)}
               GROUP BY {group}
               HAVING SUM(t.amount_cents) != 0
               ORDER BY amount_cents DESC""",
            (start, end),
        ).fetchall()

    def spending(self, options: ReportOptions,
                 today: Optional[date] = None) -> list[tuple[str, int]]:
        """(label, amount) of each group, largest first."""
        args = (*options.dates(today), options.accounts, options.categories)
        if options.group == "payee":
            return [(r["category"], r["amount_cents"]) for r in self._spending(
                "t.payee_text", "COALESCE(NULLIF(t.payee_text, ''), '(no payee)')", *args)]
        rows = self.spending_by_category(*args)
        if options.group == "category":
            return [(f"{r['parent']} : {r['category']}" if r["parent"]
                     else r["category"], r["amount_cents"]) for r in rows]
        tree = {r["id"]: r for r in self.conn.execute("SELECT * FROM categories")}
        totals: dict[str, int] = defaultdict(int)
        for r in rows:
            cat = tree.get(r["category_id"])
            while cat and cat["parent_id"] and \
                    tree[cat["parent_id"]]["name"] not in _ROOTS:
                cat = tree[cat["parent_id"]]
            totals[cat["name"] if cat else r["category"]] += r["amount_cents"]
        return sorted(((k, v) for k, v in totals.items() if v), key=lambda x: -x[1])

    # ---- Cash flow ----------------------------------------------------------

    def cash_flow(self, year: int) -> list[dict]:
        """Income, expenses and net per month for one year."""
        return self.cash_flow_between(f"{year}-01-01", f"{year}-12-31")

    def cash_flow_between(self, start: str, end: str,
                          accounts: Optional[list[int]] = None,
                          categories: Optional[list[int]] = None) -> list[dict]:
        """Income, expenses and net per month. A category's own type decides
        its side, so a refund lowers expenses and a clawed-back salary lowers
        income. Uncategorised amounts go by their sign."""
        found = {r["month"]: r for r in self.conn.execute(
            f"""SELECT substr(t.date, 1, 7) AS month,
                 COALESCE(SUM(CASE WHEN c.income = 1
                     OR (c.id IS NULL AND t.amount_cents > 0)
                     THEN t.amount_cents END), 0) AS income,
                 COALESCE(-SUM(CASE WHEN c.income = 0
                     OR (c.id IS NULL AND t.amount_cents < 0)
                     THEN t.amount_cents END), 0) AS expenses
               FROM {TX_LINES} t
               LEFT JOIN categories c ON t.category_id = c.id
               WHERE t.date BETWEEN ? AND ?
                 AND t.transfer_account_id IS NULL
                 AND t.tx_kind IS NULL
                 {self._filter(accounts, categories)}
               GROUP BY month""", (start, end))}
        months = []
        for month in _months(start, end):
            inc, exp = ((found[month]["income"], found[month]["expenses"])
                        if month in found else (0, 0))
            months.append({
                "month": month,
                "label": month[5:],
                "income": inc,
                "expenses": exp,
                "net": inc - exp,
            })
        return months

    # ---- Net worth ----------------------------------------------------------

    def net_worth_series(self, months: int, end_date: Optional[str] = None,
                         accounts: Optional[list[int]] = None) -> list[dict]:
        """Net worth at the end of each of the last N months (oldest first).
        end_date is 'YYYY-MM-DD'; defaults to today. With accounts, only what
        is in those counts, and loans tracked without an account do not."""
        only = ("" if accounts is None
                else f" AND account_id IN ({_id_list(accounts)})")
        if end_date is None:
            end_date = date.today().isoformat()
        anchor = date.fromisoformat(end_date)
        # last day of each month ending with anchor's month
        series = []
        y, mth = anchor.year, anchor.month
        points = []
        for _ in range(months):
            points.append((y, mth))
            mth -= 1
            if mth == 0:
                mth = 12
                y -= 1
        for y, mth in reversed(points):
            month = f"{y}-{mth:02d}"
            # the real last day of this month (string-compare-safe and honest)
            last_day = calendar.monthrange(y, mth)[1]
            as_of = f"{month}-{last_day:02d}"
            total = 0
            # securities value as of this month end (latest price on/before it)
            sec = self.conn.execute(
                f"""SELECT COALESCE(SUM(h.units * p.price_cents), 0) AS v
                   FROM (SELECT security_id, SUM(units) AS units
                         FROM transactions
                         WHERE security_id IS NOT NULL
                           AND tx_kind IN ('buy', 'sell')
                           AND date <= ? {only}
                         GROUP BY security_id) h
                   JOIN (SELECT p1.security_id, p1.price_cents
                         FROM prices p1
                         WHERE p1.date = (SELECT MAX(date) FROM prices
                                          WHERE security_id = p1.security_id
                                            AND date <= ?)) p
                     ON p.security_id = h.security_id""",
                (as_of, as_of),
            ).fetchone()["v"]
            total += sec
            if accounts is None:
                total -= loan_debt(self.conn, as_of)
            for acct in self.conn.execute("SELECT id, type, start_balance_cents FROM accounts"):
                if accounts is not None and acct["id"] not in accounts:
                    continue
                s = self.conn.execute(
                    "SELECT COALESCE(SUM(amount_cents), 0) AS s FROM transactions "
                    "WHERE account_id = ? AND date <= ?",
                    (acct["id"], as_of),
                ).fetchone()["s"]
                # balances are signed: credit debt is negative
                total += acct["start_balance_cents"] + s
            series.append({"month": month, "net_worth": total})
        return series

    def net_worth(self, options: ReportOptions,
                  today: Optional[date] = None) -> list[dict]:
        start, end = options.dates(today)
        return self.net_worth_series(len(_months(start, end)), end, options.accounts)

    # ---- Net worth now (for the report header) ------------------------------

    def net_worth_today(self) -> int:
        from .repository import Repository
        return Repository(self.conn).net_worth()


def _id_list(ids) -> str:
    return ",".join(str(int(i)) for i in ids) or "NULL"
