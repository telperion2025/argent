"""Account and transaction operations (repository layer)."""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Optional


class Repository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    # ---- Accounts -------------------------------------------------------

    def accounts(self, include_archived: bool = False) -> list[sqlite3.Row]:
        sql = "SELECT * FROM accounts"
        if not include_archived:
            sql += " WHERE archived = 0"
        sql += " ORDER BY name"
        return self.conn.execute(sql).fetchall()

    def add_account(self, name: str, type_: str, start_balance_cents: int = 0) -> int:
        cur = self.conn.execute(
            "INSERT INTO accounts (name, type, start_balance_cents) VALUES (?, ?, ?)",
            (name.strip(), type_, start_balance_cents),
        )
        self.conn.commit()
        return cur.lastrowid

    def account_balance(self, account_id: int) -> int:
        row = self.conn.execute(
            """SELECT COALESCE(SUM(amount_cents), 0) AS s
               FROM transactions WHERE account_id = ?""",
            (account_id,),
        ).fetchone()
        start = self.conn.execute(
            "SELECT start_balance_cents FROM accounts WHERE id = ?",
            (account_id,),
        ).fetchone()
        return start["start_balance_cents"] + row["s"]

    # ---- Categories / payees --------------------------------------------

    def categories(self) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT c.*, p.name AS parent_name FROM categories c "
            "LEFT JOIN categories p ON c.parent_id = p.id ORDER BY c.income, c.name"
        ).fetchall()

    def find_or_create_payee(self, name: str, category_id: Optional[int] = None) -> int:
        name = name.strip()
        if not name:
            raise ValueError("Payee name required")
        row = self.conn.execute("SELECT id FROM payees WHERE name = ?", (name,)).fetchone()
        if row:
            return row["id"]
        cur = self.conn.execute(
            "INSERT INTO payees (name, last_category_id) VALUES (?, ?)",
            (name, category_id),
        )
        self.conn.commit()
        return cur.lastrowid

    def payee_last_category(self, payee_name: str) -> Optional[int]:
        row = self.conn.execute(
            "SELECT last_category_id FROM payees WHERE name = ?", (payee_name.strip(),)
        ).fetchone()
        return row["last_category_id"] if row else None

    # ---- Transactions ---------------------------------------------------

    def transactions_for(self, account_id: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            """SELECT t.*, p.name AS payee_name, c.name AS category_name
               FROM transactions t
               LEFT JOIN payees p  ON t.payee_id = p.id
               LEFT JOIN categories c ON t.category_id = c.id
               WHERE t.account_id = ?
               ORDER BY t.date, t.id""",
            (account_id,),
        ).fetchall()

    def add_transaction(
        self,
        account_id: int,
        date_iso: str,
        payee_text: str,
        amount_cents: int,
        category_id: Optional[int],
        memo: str = "",
        status: str = "n",
    ) -> int:
        if not isinstance(amount_cents, int):
            raise ValueError("amount_cents must be an integer")
        # Auto-categorize from the payee's last used category
        if category_id is None and payee_text.strip():
            category_id = self.payee_last_category(payee_text)
        payee_id = None
        if payee_text.strip():
            payee_id = self.find_or_create_payee(payee_text, category_id)
        cur = self.conn.execute(
            """INSERT INTO transactions
               (account_id, date, payee_id, payee_text, memo, status,
                amount_cents, category_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (account_id, date_iso, payee_id, payee_text.strip(), memo, status,
             amount_cents, category_id),
        )
        self.conn.commit()
        return cur.lastrowid

    def set_status(self, transaction_id: int, status: str) -> None:
        self.conn.execute(
            "UPDATE transactions SET status = ? WHERE id = ?", (status, transaction_id)
        )
        self.conn.commit()

    def delete_transaction(self, transaction_id: int) -> None:
        self.conn.execute("DELETE FROM transactions WHERE id = ?", (transaction_id,))
        self.conn.commit()

    # ---- Misc ------------------------------------------------------------

    def net_worth(self) -> int:
        total = 0
        for acct in self.accounts():
            bal = self.account_balance(acct["id"])
            if acct["type"] == "credit":
                total -= bal  # balances are negative for credit cards
            else:
                total += bal
        return total


def today_iso() -> str:
    return date.today().isoformat()
