"""Budget operations: monthly budget per category, actuals and variance."""

from __future__ import annotations

import re
import sqlite3
from typing import Optional

from .db import TX_LINES
from .validate import check_cents

_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _check_month(month: str) -> None:
    if not _MONTH_RE.match(month):
        raise ValueError(f"invalid month: {month!r} (expected YYYY-MM)")


class Budgets:
    """Budget queries and updates over the same connection as Repository."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    # ---- Mutations ---------------------------------------------------------

    def set_budget(self, category_id: int, month: str, amount_cents: int) -> None:
        """month is 'YYYY-MM'. amount_cents <= 0 removes the budget."""
        _check_month(month)
        check_cents(amount_cents, "budget amount")
        if amount_cents <= 0:
            self.conn.execute(
                "DELETE FROM budgets WHERE category_id = ? AND month = ?",
                (category_id, month),
            )
        else:
            self.conn.execute(
                """INSERT INTO budgets (category_id, month, amount_cents)
                   VALUES (?, ?, ?)
                   ON CONFLICT (category_id, month)
                   DO UPDATE SET amount_cents = excluded.amount_cents""",
                (category_id, month, amount_cents),
            )
        self.conn.commit()

    def copy_budget(self, from_month: str, to_month: str) -> int:
        """Replace one month's budget lines with another's. Returns copied count.
        If from_month has none, to_month is left untouched."""
        _check_month(from_month)
        _check_month(to_month)
        available = self.conn.execute(
            "SELECT COUNT(*) AS n FROM budgets WHERE month = ?",
            (from_month,)).fetchone()["n"]
        if from_month == to_month or not available:
            # copying a month onto itself, or copying an empty month, must
            # not wipe the target
            return available
        self.conn.execute("DELETE FROM budgets WHERE month = ?", (to_month,))
        cur = self.conn.execute(
            "INSERT INTO budgets (category_id, month, amount_cents) "
            "SELECT category_id, ?, amount_cents FROM budgets WHERE month = ?",
            (to_month, from_month),
        )
        self.conn.commit()
        return cur.rowcount

    # ---- Queries -----------------------------------------------------------

    def budgeted_categories(self) -> list[sqlite3.Row]:
        """Leaf categories (no children) that can carry budgets."""
        return self.conn.execute(
            """SELECT c.id, c.name, c.income, p.name AS parent_name
               FROM categories c
               LEFT JOIN categories p ON c.parent_id = p.id
               WHERE NOT EXISTS (SELECT 1 FROM categories ch WHERE ch.parent_id = c.id)
               ORDER BY c.income, c.parent_id, c.name"""
        ).fetchall()

    def budget_rows(self, month: str) -> list[dict]:
        """One row per budgetable category: budgeted, actual, variance."""
        _check_month(month)  # '2026-0' used to match both January and February
        rows = []
        leaves = {c["id"] for c in self.budgeted_categories()}
        for cat in self.conn.execute(
            """SELECT c.id, c.name, c.income, p.name AS parent_name
               FROM categories c
               LEFT JOIN categories p ON c.parent_id = p.id
               ORDER BY c.income, c.parent_id, c.name"""
        ).fetchall():
            b = self.conn.execute(
                "SELECT amount_cents FROM budgets WHERE category_id = ? AND month = ?",
                (cat["id"], month),
            ).fetchone()
            a = self.conn.execute(
                f"""SELECT COALESCE(SUM(t.amount_cents), 0) AS s
                   FROM {TX_LINES} t
                   WHERE t.category_id = ? AND t.date LIKE ?""",
                (cat["id"], month + "%"),
            ).fetchone()
            # a parent category gets a row only if money is recorded on it,
            # e.g. from before it gained its first subcategory
            if cat["id"] not in leaves and b is None and a["s"] == 0:
                continue
            budgeted = b["amount_cents"] if b else 0
            actual = a["s"]  # expenses are negative
            if cat["income"]:
                variance = actual - budgeted
            else:
                variance = budgeted + actual  # budget positive, actual negative
            rows.append({
                "category_id": cat["id"],
                "name": cat["name"],
                "parent": cat["parent_name"] or "",
                "income": bool(cat["income"]),
                "budgeted": budgeted,
                "actual": actual,
                "variance": variance,
            })
        return rows

    def totals(self, month: str) -> dict:
        """Expense and income totals kept separate (Money shows them apart)."""
        exp = {"budgeted": 0, "actual": 0, "variance": 0}
        inc = {"budgeted": 0, "actual": 0, "variance": 0}
        for row in self.budget_rows(month):
            if row["budgeted"] or row["actual"]:
                bucket = inc if row["income"] else exp
                bucket["budgeted"] += row["budgeted"]
                bucket["actual"] += row["actual"] if row["income"] else -row["actual"]
                bucket["variance"] += row["variance"]
        return {"expenses": exp, "income": inc}
