# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Budget tests."""

from argent.core.budgets import Budgets
from tests.harness import ArgentTestCase


class TestBudgets(ArgentTestCase):
    def setUp(self):
        super().setUp()
        self.b = Budgets(self.conn)
        self.food = self.cat_id("Groceries")

    def test_set_remove_copy(self):
        self.b.set_budget(self.food, "2026-01", 50000)
        self.b.set_budget(self.food, "2026-02", 60000)
        self.assertEqual(self.b.copy_budget("2026-01", "2026-03"), 1)
        rows = {r["month"]: r["amount_cents"] for r in self.conn.execute(
            "SELECT month, amount_cents FROM budgets WHERE category_id=?",
            (self.food,))}
        self.assertEqual(rows, {"2026-01": 50000, "2026-02": 60000,
                                 "2026-03": 50000})
        # zero removes
        self.b.set_budget(self.food, "2026-01", 0)
        self.assertIsNone(self.conn.execute(
            "SELECT 1 FROM budgets WHERE category_id=? AND month='2026-01'",
            (self.food,)).fetchone())

    def test_budget_rows_variance(self):
        import sqlite3
        self.conn.execute("INSERT INTO accounts (name, type) VALUES ('C', 'checking')")
        self.conn.execute(
            "INSERT INTO transactions (account_id, date, payee_text, amount_cents, category_id) "
            "VALUES (1, '2026-01-10', '', -30000, ?)", (self.food,))
        self.b.set_budget(self.food, "2026-01", 50000)
        row = next(r for r in self.b.budget_rows("2026-01")
                   if r["category_id"] == self.food)
        self.assertEqual(row["budgeted"], 50000)
        self.assertEqual(row["actual"], -30000)
        self.assertEqual(row["variance"], 50000 - 30000)  # under budget
        # over budget -> negative variance
        self.b.set_budget(self.food, "2026-01", 20000)
        row = next(r for r in self.b.budget_rows("2026-01")
                   if r["category_id"] == self.food)
        self.assertEqual(row["variance"], 20000 - 30000)

    def test_income_variance_sign(self):
        salary = self.cat_id("Salary")
        self.conn.execute("INSERT INTO accounts (name, type) VALUES ('C', 'checking')")
        self.conn.execute(
            "INSERT INTO transactions (account_id, date, payee_text, amount_cents, category_id) "
            "VALUES (1, '2026-01-10', '', 500000, ?)", (salary,))
        self.b.set_budget(salary, "2026-01", 400000)
        row = next(r for r in self.b.budget_rows("2026-01")
                   if r["category_id"] == salary)
        self.assertEqual(row["variance"], 500000 - 400000)  # above = positive

    def test_totals(self):
        salary = self.cat_id("Salary")
        self.b.set_budget(self.food, "2026-01", 50000)
        self.b.set_budget(salary, "2026-01", 400000)
        t = self.b.totals("2026-01")
        self.assertEqual(t["expenses"]["budgeted"], 50000)
        self.assertEqual(t["income"]["budgeted"], 400000)

    def test_only_leaf_categories_budgetable(self):
        ids = {r["id"] for r in self.b.budgeted_categories()}
        all_ids = {r["id"] for r in self.conn.execute(
            "SELECT id FROM categories")}
        parents = {r["id"] for r in self.conn.execute(
            "SELECT DISTINCT parent_id AS id FROM categories "
            "WHERE parent_id IS NOT NULL")}
        self.assertEqual(ids, all_ids - parents)
