"""Database layer: schema creation and connection management.

Money is stored as integer cents in SQLite to avoid floating-point errors.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Optional

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS accounts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    type        TEXT NOT NULL CHECK (type IN ('checking', 'savings', 'credit', 'investment',
                                                'cash', 'asset', 'liability')),
    start_balance_cents INTEGER NOT NULL DEFAULT 0,  -- opening balance
    notes       TEXT DEFAULT '',
    archived    INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS categories (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    parent_id   INTEGER REFERENCES categories(id),
    income      INTEGER NOT NULL DEFAULT 0,   -- 1 = income category
    UNIQUE (name, parent_id)
);

CREATE TABLE IF NOT EXISTS payees (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    last_category_id INTEGER REFERENCES categories(id)
);

CREATE TABLE IF NOT EXISTS transactions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id      INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    date            TEXT NOT NULL,               -- ISO 'YYYY-MM-DD'
    payee_id        INTEGER REFERENCES payees(id),
    payee_text      TEXT NOT NULL DEFAULT '',    -- free text if no payee record
    memo            TEXT DEFAULT '',
    status          TEXT NOT NULL DEFAULT 'n' CHECK (status IN ('n', 'c', 'r')),  -- none/cleared/reconciled
    amount_cents    INTEGER NOT NULL,            -- signed: + deposit, - withdrawal
    category_id     INTEGER REFERENCES categories(id),
    transfer_account_id INTEGER REFERENCES accounts(id),  -- if set, this is one leg of a transfer
    transfer_pair_id INTEGER REFERENCES transactions(id), -- other leg of a transfer
    security_id   INTEGER,                                 -- set for investment transactions
    units         REAL,                                    -- units bought (positive) / sold (negative)
    tx_kind       TEXT CHECK (tx_kind IN ('buy', 'sell', 'dividend') OR tx_kind IS NULL),
    basis_cents   INTEGER,                                 -- shares that moved without cash: their cost
    bill_id       INTEGER REFERENCES bills(id) ON DELETE SET NULL, -- the bill it was posted from
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS splits (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    transaction_id  INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    category_id     INTEGER REFERENCES categories(id),
    memo            TEXT DEFAULT '',
    amount_cents    INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS budgets (
    category_id  INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    month        TEXT NOT NULL,                -- 'YYYY-MM'
    amount_cents INTEGER NOT NULL,
    PRIMARY KEY (category_id, month)
);

CREATE TABLE IF NOT EXISTS securities (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol      TEXT NOT NULL UNIQUE,
    name        TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS prices (
    security_id INTEGER NOT NULL REFERENCES securities(id) ON DELETE CASCADE,
    date        TEXT NOT NULL,
    price_cents INTEGER NOT NULL,             -- may hold a fraction of a cent (REAL)
    PRIMARY KEY (security_id, date)
);

CREATE TABLE IF NOT EXISTS loans (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL,
    principal_cents INTEGER NOT NULL,
    annual_rate     REAL NOT NULL,               -- e.g. 0.105 = 10.5%
    term_months     INTEGER NOT NULL,
    start_date      TEXT NOT NULL,               -- first payment month ('YYYY-MM-DD')
    account_id      INTEGER REFERENCES accounts(id),  -- account payments post to
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    debt_account_id INTEGER REFERENCES accounts(id),  -- account that holds the balance owed, if any
    interest_category_id INTEGER REFERENCES categories(id)  -- used with debt_account_id
);

CREATE TABLE IF NOT EXISTS loan_payments (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    loan_id         INTEGER NOT NULL REFERENCES loans(id) ON DELETE CASCADE,
    date            TEXT NOT NULL,               -- 'YYYY-MM-DD'
    payment_cents   INTEGER NOT NULL,           -- total paid this month
    interest_cents  INTEGER NOT NULL,           -- interest portion
    principal_cents INTEGER NOT NULL,           -- principal portion (incl. extra)
    number          INTEGER NOT NULL,           -- payment sequence (1-based)
    UNIQUE (loan_id, number)
);

CREATE TABLE IF NOT EXISTS bills (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL,
    kind            TEXT NOT NULL DEFAULT 'bill' CHECK (kind IN ('bill', 'deposit')),
    payee           TEXT NOT NULL DEFAULT '',
    amount_cents    INTEGER NOT NULL,
    day_of_month    INTEGER NOT NULL CHECK (day_of_month BETWEEN 1 AND 31),
    account_id      INTEGER REFERENCES accounts(id),  -- account it posts to
    category_id     INTEGER REFERENCES categories(id),
    active          INTEGER NOT NULL DEFAULT 1,
    last_posted     TEXT DEFAULT '',                 -- last occurrence paid or skipped
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    frequency       TEXT NOT NULL DEFAULT 'monthly',  -- see bills.FREQUENCIES
    start_date      TEXT,                            -- first due date; NULL = monthly from created_at
    end_date        TEXT,                            -- no occurrence after this date
    auto_days       INTEGER,                         -- enter by itself N days before; NULL = never
    varies          INTEGER NOT NULL DEFAULT 0,      -- 1 = the amount is an estimate
    estimate_from   INTEGER,                         -- average of the last N payments; NULL = fixed
    transfer_account_id INTEGER REFERENCES accounts(id)  -- the other account, for a transfer
);

CREATE TABLE IF NOT EXISTS settings (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS saved_reports (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    options     TEXT NOT NULL                        -- JSON, see reports.ReportOptions
);

CREATE INDEX IF NOT EXISTS idx_tx_account_date ON transactions(account_id, date, id);
CREATE INDEX IF NOT EXISTS idx_tx_payee ON transactions(payee_id);
CREATE INDEX IF NOT EXISTS idx_splits_tx ON splits(transaction_id);
"""

DEFAULT_CATEGORIES = [
    # (name, parent, income)
    ("Income", None, 1),
    ("Salary", "Income", 1),
    ("Interest Income", "Income", 1),
    ("Other Income", "Income", 1),
    ("Expenses", None, 0),
    ("Food", "Expenses", 0),
    ("Groceries", "Food", 0),
    ("Dining Out", "Food", 0),
    ("Home", "Expenses", 0),
    ("Utilities", "Home", 0),
    ("Rent/Mortgage", "Home", 0),
    ("Insurance", "Home", 0),
    ("Transport", "Expenses", 0),
    ("Fuel", "Transport", 0),
    ("Vehicle", "Transport", 0),
    ("Health", "Expenses", 0),
    ("Personal", "Expenses", 0),
    ("Entertainment", "Expenses", 0),
    ("Bank Charges", "Expenses", 0),
    ("Uncategorized", "Expenses", 0),
]


# One row per categorised amount: a split transaction contributes its split
# lines, any other transaction contributes itself. Category totals must read
# from this, never from transactions.category_id alone.
TX_LINES = """(
    SELECT t.date, t.account_id, t.payee_text, t.transfer_account_id, t.tx_kind,
           t.category_id, t.amount_cents
    FROM transactions t
    WHERE NOT EXISTS (SELECT 1 FROM splits s WHERE s.transaction_id = t.id)
    UNION ALL
    SELECT t.date, t.account_id, t.payee_text, t.transfer_account_id, t.tx_kind,
           s.category_id, s.amount_cents
    FROM splits s JOIN transactions t ON s.transaction_id = t.id
)"""


# Raise this when a change makes files unreadable for earlier versions.
SCHEMA_VERSION = 2


def connect(db_path: str | Path) -> sqlite3.Connection:
    """Open (creating if needed) the Money file and ensure the schema exists."""
    conn = sqlite3.connect(str(db_path))
    try:
        prepare(conn)
    except BaseException:
        conn.close()
        raise
    return conn


def prepare(conn: sqlite3.Connection) -> None:
    """Bring an open database up to the current schema."""
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    _migrate(conn)
    _seed_categories(conn)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def backup_database(conn: sqlite3.Connection, path: str | Path,
                    into: Optional[sqlite3.Connection] = None) -> None:
    """Snapshot the open database to another file (safe while in use). If
    that file is open already, pass its connection as into."""
    source = conn.execute("PRAGMA database_list").fetchone()[2]
    # SQLite would wait forever for its own lock if source and target were the
    # same file. samefile also sees through symlinks and hard links.
    if source and os.path.exists(path) and os.path.samefile(source, path):
        raise ValueError("choose a different file: that is the file you have open")
    dest = into or sqlite3.connect(str(path))
    try:
        conn.backup(dest)
    finally:
        if into is None:
            dest.close()


def _migrate(conn: sqlite3.Connection) -> None:
    """Upgrade databases created by earlier versions of the app."""
    # investment columns (V0.5); shares moved without cash, bills of any
    # frequency and loans with an account of their own (V0.19)
    _add_columns(conn, "transactions", (
        "security_id INTEGER", "units REAL", "tx_kind TEXT", "basis_cents INTEGER",
        "bill_id INTEGER REFERENCES bills(id) ON DELETE SET NULL"))
    _add_columns(conn, "loans", (
        "debt_account_id INTEGER REFERENCES accounts(id)",
        "interest_category_id INTEGER REFERENCES categories(id)"))
    _add_columns(conn, "bills", (
        "frequency TEXT NOT NULL DEFAULT 'monthly'", "start_date TEXT",
        "end_date TEXT", "auto_days INTEGER", "varies INTEGER NOT NULL DEFAULT 0",
        "estimate_from INTEGER",
        "transfer_account_id INTEGER REFERENCES accounts(id)"))
    # accounts: allow 'investment' (V0.5), then cash, asset and liability
    # (V0.19). The CHECK lives in the table definition, so the table must be
    # rebuilt to widen it.
    sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='accounts'"
    ).fetchone()
    if sql and not all(f"'{t}'" in sql["sql"] for t in ("investment", "liability")):
        conn.commit()  # the foreign_keys pragma is ignored inside a transaction
        conn.execute("PRAGMA foreign_keys = OFF")
        try:
            _rebuild_accounts(conn)
        finally:
            conn.execute("PRAGMA foreign_keys = ON")
    else:
        _recover_stranded_accounts(conn)
    conn.commit()


def _add_columns(conn: sqlite3.Connection, table: str, columns: tuple) -> None:
    have = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
    for column in columns if have else ():
        if column.split()[0] not in have:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column}")


def _rebuild_accounts(conn: sqlite3.Connection) -> None:
    """Rebuild accounts with the wider type CHECK, all or nothing: stopping
    halfway must leave the original table in place."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        # left over from an attempt that stopped before the old table was dropped
        conn.execute("DROP TABLE IF EXISTS accounts_new")
        conn.execute("""
            CREATE TABLE accounts_new (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                name        TEXT NOT NULL UNIQUE,
                type        TEXT NOT NULL CHECK (type IN ('checking', 'savings', 'credit', 'investment',
                                                'cash', 'asset', 'liability')),
                start_balance_cents INTEGER NOT NULL DEFAULT 0,
                notes       TEXT DEFAULT '',
                archived    INTEGER NOT NULL DEFAULT 0,
                created_at  TEXT NOT NULL DEFAULT (datetime('now'))
            )""")
        conn.execute("INSERT INTO accounts_new SELECT * FROM accounts")
        conn.execute("DROP TABLE accounts")
        conn.execute("ALTER TABLE accounts_new RENAME TO accounts")
    except BaseException:
        conn.rollback()
        raise
    conn.commit()


def _recover_stranded_accounts(conn: sqlite3.Connection) -> None:
    """Versions before 0.17 could stop between dropping accounts and renaming
    its replacement, leaving every account in accounts_new. Put them back,
    unless accounts were created since (their ids could clash)."""
    stranded = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='accounts_new'"
    ).fetchone()
    if not stranded or conn.execute("SELECT 1 FROM accounts LIMIT 1").fetchone():
        return
    with conn:
        conn.execute("INSERT INTO accounts SELECT * FROM accounts_new")
        conn.execute("DROP TABLE accounts_new")


def _seed_categories(conn: sqlite3.Connection) -> None:
    have = conn.execute("SELECT COUNT(*) AS n FROM categories").fetchone()["n"]
    if have:
        return
    ids: dict[str, int] = {}
    for name, parent, income in DEFAULT_CATEGORIES:
        if parent is None:
            cur = conn.execute(
                "INSERT INTO categories (name, parent_id, income) VALUES (?, NULL, ?)",
                (name, income),
            )
            ids[name] = cur.lastrowid
        else:
            cur = conn.execute(
                "INSERT INTO categories (name, parent_id, income) VALUES (?, ?, ?)",
                (name, ids[parent], income),
            )
            ids[name] = cur.lastrowid
    conn.commit()


# ---- Settings kept in the file ---------------------------------------------

def get_setting(conn: sqlite3.Connection, key: str, default: str) -> str:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute("INSERT INTO settings (key, value) VALUES (?, ?) "
                 "ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, value))
    conn.commit()
