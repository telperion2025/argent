# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Report queries: spending by category, monthly cash flow, net worth series."""

from __future__ import annotations

import sqlite3
from typing import Optional


class Reports:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    # ---- Spending by category ---------------------------------------------

    def spending_by_category(self, start: str, end: str) -> list[sqlite3.Row]:
        """Expense totals per category between dates inclusive ('YYYY-MM-DD').
        Excludes transfers and income categories."""
        return self.conn.execute(
            """SELECT COALESCE(c.name, 'Uncategorized') AS category,
                      COALESCE(p.name, '') AS parent,
                      COALESCE(-SUM(t.amount_cents), 0) AS amount_cents
               FROM transactions t
               LEFT JOIN categories c ON t.category_id = c.id
               LEFT JOIN categories p ON c.parent_id = p.id
               WHERE t.date BETWEEN ? AND ?
                 AND t.amount_cents < 0
                 AND t.transfer_account_id IS NULL
                 AND t.tx_kind IS NULL
                 AND (c.income = 0 OR c.income IS NULL)
               GROUP BY t.category_id
               ORDER BY amount_cents DESC""",
            (start, end),
        ).fetchall()

    # ---- Cash flow ----------------------------------------------------------

    def cash_flow(self, year: int) -> list[dict]:
        """Income, expenses and net per month for one year."""
        months = []
        for m in range(1, 13):
            month = f"{year}-{m:02d}"
            inc = self.conn.execute(
                """SELECT COALESCE(SUM(t.amount_cents), 0) AS s
                   FROM transactions t
                   LEFT JOIN categories c ON t.category_id = c.id
                   WHERE t.date LIKE ? AND t.amount_cents > 0
                     AND t.transfer_account_id IS NULL
                     AND t.tx_kind IS NULL
                     AND (c.income = 1 OR t.category_id IS NULL)""",
                (month + "%",),
            ).fetchone()["s"]
            exp = self.conn.execute(
                """SELECT COALESCE(-SUM(t.amount_cents), 0) AS s
                   FROM transactions t
                   LEFT JOIN categories c ON t.category_id = c.id
                   WHERE t.date LIKE ? AND t.amount_cents < 0
                     AND t.transfer_account_id IS NULL
                     AND t.tx_kind IS NULL
                     AND (c.income = 0 OR t.category_id IS NULL)""",
                (month + "%",),
            ).fetchone()["s"]
            months.append({
                "month": month,
                "label": f"{m:02d}",
                "income": inc,
                "expenses": exp,
                "net": inc - exp,
            })
        return months

    # ---- Net worth ----------------------------------------------------------

    def net_worth_series(self, months: int, end_date: Optional[str] = None) -> list[dict]:
        """Net worth at the end of each of the last N months (oldest first).
        end_date is 'YYYY-MM-DD'; defaults to today."""
        import calendar
        import datetime
        if end_date is None:
            end_date = datetime.date.today().isoformat()
        anchor = datetime.date.fromisoformat(end_date)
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
                """SELECT COALESCE(SUM(h.units * p.price_cents), 0) AS v
                   FROM (SELECT security_id, SUM(units) AS units
                         FROM transactions
                         WHERE security_id IS NOT NULL
                           AND tx_kind IN ('buy', 'sell')
                           AND date <= ?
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
            for acct in self.conn.execute("SELECT id, type, start_balance_cents FROM accounts"):
                s = self.conn.execute(
                    "SELECT COALESCE(SUM(amount_cents), 0) AS s FROM transactions "
                    "WHERE account_id = ? AND date <= ?",
                    (acct["id"], as_of),
                ).fetchone()["s"]
                # balances are signed: credit debt is negative
                total += acct["start_balance_cents"] + s
            series.append({"month": month, "net_worth": total})
        return series

    # ---- Net worth now (for the report header) ------------------------------

    def net_worth_today(self) -> int:
        from .repository import Repository
        return Repository(self.conn).net_worth()
