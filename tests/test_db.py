# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Database schema, seeding and migration tests."""

import sqlite3

from tests.harness import ArgentTestCase
from argent.core.db import connect, _migrate, _seed_categories


class TestSchema(ArgentTestCase):
    def test_schema_created(self):
        tables = {r["name"] for r in self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        for t in ("accounts", "categories", "payees", "transactions", "splits",
                  "budgets", "securities", "prices", "loans", "loan_payments",
                  "bills"):
            self.assertIn(t, tables)

    def test_default_categories_seeded(self):
        n = self.conn.execute("SELECT COUNT(*) AS n FROM categories").fetchone()["n"]
        self.assertGreater(n, 10)
        self.assertIsNotNone(self.cat_id("Groceries"))
        self.assertIsNotNone(self.cat_id("Income"))

    def test_seeding_idempotent(self):
        _seed_categories(self.conn)  # must not duplicate
        n = self.conn.execute("SELECT COUNT(*) AS n FROM categories").fetchone()["n"]
        rows = self.conn.execute(
            "SELECT name FROM categories WHERE name='Groceries'").fetchall()
        self.assertEqual(len(rows), 1)


class TestMigration(ArgentTestCase):
    def test_migration_from_pre_v05_schema(self):
        # simulate a V0.4-era database: no security columns, no investment type
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript("""
            CREATE TABLE accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                type TEXT NOT NULL CHECK (type IN ('checking', 'savings', 'credit')),
                start_balance_cents INTEGER NOT NULL DEFAULT 0,
                notes TEXT DEFAULT '',
                archived INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            CREATE TABLE transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
                date TEXT NOT NULL,
                payee_id INTEGER,
                payee_text TEXT NOT NULL DEFAULT '',
                memo TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'n',
                amount_cents INTEGER NOT NULL,
                category_id INTEGER,
                transfer_account_id INTEGER,
                transfer_pair_id INTEGER,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            CREATE TABLE categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                parent_id INTEGER REFERENCES categories(id),
                income INTEGER NOT NULL DEFAULT 0,
                UNIQUE (name, parent_id)
            );
            CREATE TABLE payees (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                last_category_id INTEGER REFERENCES categories(id)
            );
        """)
        conn.execute(
            "INSERT INTO accounts (name, type) VALUES ('Old', 'checking')")
        conn.execute(
            "INSERT INTO transactions (account_id, date, amount_cents) "
            "VALUES (1, '2026-01-01', -1000)")
        conn.commit()

        _migrate(conn)
        _seed_categories(conn)

        cols = {r["name"] for r in conn.execute("PRAGMA table_info(transactions)")}
        self.assertIn("security_id", cols)
        self.assertIn("units", cols)
        self.assertIn("tx_kind", cols)
        # investment type now allowed on the rebuilt accounts table
        conn.execute(
            "INSERT INTO accounts (name, type) VALUES ('Broker', 'investment')")
        # data survived
        n = conn.execute("SELECT COUNT(*) AS n FROM transactions").fetchone()["n"]
        self.assertEqual(n, 1)
        bal = conn.execute(
            "SELECT start_balance_cents AS s FROM accounts WHERE id=1"
        ).fetchone()["s"]
        self.assertEqual(bal, 0)
