# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Account and transaction operations (repository layer)."""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Optional

from .validate import check_iso_date, check_cents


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

    ACCOUNT_TYPES = ("checking", "savings", "credit", "investment")

    def add_account(self, name: str, type_: str, start_balance_cents: int = 0) -> int:
        name = name.strip()
        if not name:
            raise ValueError("account name required")
        if type_ not in self.ACCOUNT_TYPES:
            raise ValueError(f"invalid account type: {type_!r}")
        check_cents(start_balance_cents, "opening balance")
        try:
            cur = self.conn.execute(
                "INSERT INTO accounts (name, type, start_balance_cents) VALUES (?, ?, ?)",
                (name, type_, start_balance_cents),
            )
        except sqlite3.IntegrityError as e:
            raise ValueError(f"account name already in use: {name}") from e
        self.conn.commit()
        return cur.lastrowid

    def delete_account(self, account_id: int) -> None:
        """Delete an account and all its transactions. Loans, bills and
        transfer legs that reference it are detached (kept, unlinked)."""
        self.conn.execute(
            "UPDATE loans SET account_id = NULL WHERE account_id = ?",
            (account_id,),
        )
        self.conn.execute(
            "UPDATE transactions SET transfer_account_id = NULL "
            "WHERE transfer_account_id = ?",
            (account_id,),
        )
        # surviving transfer legs in OTHER accounts point at legs
        # that are about to be cascade-deleted: clear the cross-link
        self.conn.execute(
            "UPDATE transactions SET transfer_pair_id = NULL "
            "WHERE transfer_pair_id IN "
            "  (SELECT id FROM transactions WHERE account_id = ?)",
            (account_id,),
        )
        # bills attached to this account would block the delete too
        self.conn.execute(
            "UPDATE bills SET account_id = NULL WHERE account_id = ?",
            (account_id,),
        )
        self.conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
        self.conn.commit()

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

    def find_or_create_payee(self, name: str, category_id: Optional[int] = None,
                             commit: bool = True) -> int:
        name = name.strip()
        if not name:
            raise ValueError("Payee name required")
        row = self.conn.execute("SELECT id FROM payees WHERE name = ?", (name,)).fetchone()
        if row:
            if category_id is not None:
                self.conn.execute(
                    "UPDATE payees SET last_category_id = ? WHERE id = ?",
                    (category_id, row["id"]),
                )
                if commit:
                    self.conn.commit()
            return row["id"]
        cur = self.conn.execute(
            "INSERT INTO payees (name, last_category_id) VALUES (?, ?)",
            (name, category_id),
        )
        if commit:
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
        commit: bool = True,
    ) -> int:
        check_cents(amount_cents)
        # a malformed date would silently poison every report (all queries
        # rely on strict ISO 'YYYY-MM-DD' string comparison)
        check_iso_date(date_iso, "transaction date")
        if status not in ("n", "c", "r"):
            raise ValueError(f"invalid status: {status!r}")
        payee_text = payee_text.strip()
        try:
            # Auto-categorize from the payee's last used category
            if category_id is None and payee_text:
                category_id = self.payee_last_category(payee_text)
            payee_id = None
            if payee_text:
                payee_id = self.find_or_create_payee(
                    payee_text, category_id, commit=False)
            cur = self.conn.execute(
                """INSERT INTO transactions
                   (account_id, date, payee_id, payee_text, memo, status,
                    amount_cents, category_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (account_id, date_iso, payee_id, payee_text, memo, status,
                 amount_cents, category_id),
            )
        except Exception:
            # payee creation must not survive a failed insert (e.g. bad
            # account id). A caller driving a batch passes commit=False and
            # owns the rollback for the whole batch.
            if commit:
                self.conn.rollback()
            raise
        if commit:
            self.conn.commit()
        return cur.lastrowid

    def set_status(self, transaction_id: int, status: str) -> None:
        if status not in ("n", "c", "r"):
            raise ValueError(f"invalid status: {status!r}")
        self.conn.execute(
            "UPDATE transactions SET status = ? WHERE id = ?", (status, transaction_id)
        )
        self.conn.commit()

    def delete_transaction(self, transaction_id: int) -> None:
        """Delete a transaction. If it is one leg of a transfer, the other
        leg survives as a plain transaction (cross-links cleared) — otherwise
        its transfer_pair_id reference would block the delete."""
        pair = self.conn.execute(
            "SELECT transfer_pair_id FROM transactions WHERE id = ?",
            (transaction_id,),
        ).fetchone()
        if pair and pair["transfer_pair_id"]:
            self.conn.execute(
                "UPDATE transactions SET transfer_pair_id = NULL, "
                "transfer_account_id = NULL WHERE id = ?",
                (pair["transfer_pair_id"],),
            )
        self.conn.execute(
            "DELETE FROM transactions WHERE id = ?", (transaction_id,)
        )
        self.conn.commit()

    def update_transaction(self, transaction_id: int, date_iso: str,
                          payee_text: str, amount_cents: int,
                          category_id: Optional[int], memo: str = "") -> None:
        """Edit a plain transaction (not transfers or investment trades)."""
        check_cents(amount_cents)
        check_iso_date(date_iso, "transaction date")
        row = self.conn.execute(
            "SELECT transfer_account_id, security_id FROM transactions "
            "WHERE id = ?", (transaction_id,),
        ).fetchone()
        if row is None:
            raise ValueError("transaction not found")
        if row["transfer_account_id"] is not None or row["security_id"] is not None:
            raise ValueError("transfers and investment trades cannot be edited here")
        payee_text = payee_text.strip()
        try:
            payee_id = None
            if payee_text:
                payee_id = self.find_or_create_payee(
                    payee_text, category_id, commit=False)
            self.conn.execute(
                """UPDATE transactions
                   SET date = ?, payee_id = ?, payee_text = ?, memo = ?,
                       amount_cents = ?, category_id = ?
                   WHERE id = ?""",
                (date_iso, payee_id, payee_text, memo, amount_cents,
                 category_id, transaction_id),
            )
        except Exception:
            self.conn.rollback()
            raise
        self.conn.commit()

    def find_category_by_path(self, path: str) -> Optional[int]:
        """Match 'Parent : Child' or 'Child' against existing categories."""
        if not path:
            return None
        parts = [p.strip() for p in path.split(":")]
        if len(parts) == 2:
            row = self.conn.execute(
                """SELECT c.id FROM categories c
                   JOIN categories p ON c.parent_id = p.id
                   WHERE c.name = ? AND p.name = ?""",
                (parts[1], parts[0]),
            ).fetchone()
            return row["id"] if row else None
        row = self.conn.execute(
            "SELECT id FROM categories WHERE name = ?", (path.strip(),)
        ).fetchone()
        return row["id"] if row else None

    def import_transactions(self, account_id: int, rows: list[dict],
                            skip_duplicates: bool = True) -> dict:
        """Bulk import parsed statement rows. Skips exact duplicates already in
        the account (same date, payee, amount) unless skip_duplicates is
        False. Returns counts."""
        imported = skipped = 0
        # One transaction for the whole file: a bad row rolls back every row
        # before it, plus any payee/account side effects those rows created.
        with self.conn:
            for r in rows:
                payee = (r.get("payee") or "").strip()
                dup = None
                if skip_duplicates:
                    dup = self.conn.execute(
                        """SELECT 1 FROM transactions
                           WHERE account_id = ? AND date = ? AND amount_cents = ?
                             AND (payee_text = ? OR (payee_id IS NOT NULL AND payee_id IN
                                (SELECT id FROM payees WHERE name = ?)))
                           LIMIT 1""",
                        (account_id, r["date"], r["amount_cents"], payee, payee),
                    ).fetchone()
                if dup:
                    skipped += 1
                    continue
                amount = r["amount_cents"]
                target_name = (r.get("transfer") or "").strip()
                target = (self.conn.execute(
                    "SELECT id FROM accounts WHERE name = ?", (target_name,)
                ).fetchone() if target_name else None)
                target_id = target["id"] if target else None
                if target_name and (target_id is None
                                    or target_id == account_id):
                    # A QIF L[Account] marker whose target does not exist (or
                    # points at the imported account itself) must not sink
                    # silently into a plain transaction.
                    if target_id is None:
                        raise ValueError(
                            f"Transfer account {target_name!r} does not exist. "
                            "Create the account first, then import.")
                    raise ValueError(
                        f"Cannot transfer to and from {target_name!r}.")
                if target_id is not None and amount != 0:
                    # QIF L[Account] markers become real linked transfers.
                    # A withdrawal leaves the imported account; a deposit
                    # arrives in it.
                    if amount < 0:
                        from_id, to_id = account_id, target_id
                    else:
                        from_id, to_id = target_id, account_id
                    self.add_transfer(
                        from_id, to_id, r["date"], abs(amount),
                        memo=r.get("memo", ""), commit=False)
                else:
                    category_id = self.find_category_by_path(r.get("category") or "")
                    if category_id is None and payee:
                        category_id = self.payee_last_category(payee)
                    self.add_transaction(
                        account_id=account_id,
                        date_iso=r["date"],
                        payee_text=payee,
                        amount_cents=amount,
                        category_id=category_id,
                        memo=r.get("memo", ""),
                        status=r.get("status", "c"),
                        commit=False,
                    )
                imported += 1
        return {"imported": imported, "skipped": skipped}

    def add_transfer(self, from_account: int, to_account: int, date_iso: str,
                     amount_cents: int, memo: str = "",
                     commit: bool = True) -> tuple[int, int]:
        """Create a linked transfer: a withdrawal in one account and a matching
        deposit in the other. Returns (withdrawal_tx_id, deposit_tx_id)."""
        if from_account == to_account:
            raise ValueError("cannot transfer to the same account")
        check_cents(amount_cents, "transfer amount", positive=True)
        check_iso_date(date_iso, "transfer date")
        frm = self.conn.execute(
            "SELECT name FROM accounts WHERE id = ?", (from_account,)).fetchone()
        to = self.conn.execute(
            "SELECT name FROM accounts WHERE id = ?", (to_account,)).fetchone()
        if frm is None or to is None:
            raise ValueError("transfer accounts must both exist")
        try:
            out_id = self.conn.execute(
                """INSERT INTO transactions
                   (account_id, date, payee_text, memo, status, amount_cents,
                    transfer_account_id)
                   VALUES (?, ?, ?, ?, 'n', ?, ?)""",
                (from_account, date_iso, f"Transfer to {to['name']}", memo,
                 -amount_cents, to_account),
            ).lastrowid
            in_id = self.conn.execute(
                """INSERT INTO transactions
                   (account_id, date, payee_text, memo, status, amount_cents,
                    transfer_account_id, transfer_pair_id)
                   VALUES (?, ?, ?, ?, 'n', ?, ?, ?)""",
                (to_account, date_iso, f"Transfer from {frm['name']}", memo,
                 amount_cents, from_account, out_id),
            ).lastrowid
            self.conn.execute(
                "UPDATE transactions SET transfer_pair_id = ? WHERE id = ?",
                (in_id, out_id),
            )
        except Exception:
            if commit:
                self.conn.rollback()
            raise
        if commit:
            self.conn.commit()
        return out_id, in_id

    def unreconciled(self, account_id: int) -> list[sqlite3.Row]:
        """Transactions not yet reconciled, oldest first."""
        return self.conn.execute(
            """SELECT t.*, p.name AS payee_name, c.name AS category_name
               FROM transactions t
               LEFT JOIN payees p ON t.payee_id = p.id
               LEFT JOIN categories c ON t.category_id = c.id
               WHERE t.account_id = ? AND t.status != 'r'
               ORDER BY t.date, t.id""",
            (account_id,),
        ).fetchall()

    def mark_reconciled(self, transaction_ids: list[int]) -> None:
        self.conn.executemany(
            "UPDATE transactions SET status = 'r' WHERE id = ?",
            [(i,) for i in transaction_ids],
        )
        self.conn.commit()

    def clear_reconciled(self, account_id: int) -> int:
        """Undo reconciliation for an account ('r' -> 'c'). Returns count."""
        cur = self.conn.execute(
            "UPDATE transactions SET status = 'c' "
            "WHERE account_id = ? AND status = 'r'",
            (account_id,),
        )
        self.conn.commit()
        return cur.rowcount

    # ---- Misc ------------------------------------------------------------

    def securities_value(self) -> int:
        """Market value of all open positions at their latest prices (0 if
        no prices recorded)."""
        row = self.conn.execute(
            """SELECT COALESCE(SUM(h.units * p.price_cents), 0) AS v
               FROM (SELECT security_id, SUM(units) AS units
                     FROM transactions
                     WHERE security_id IS NOT NULL
                       AND tx_kind IN ('buy', 'sell')
                     GROUP BY security_id) h
               JOIN (SELECT p1.security_id, p1.price_cents
                     FROM prices p1
                     WHERE p1.date = (SELECT MAX(date) FROM prices
                                      WHERE security_id = p1.security_id)) p
                 ON p.security_id = h.security_id"""
        ).fetchone()
        return int(round(row["v"]))

    def net_worth(self) -> int:
        # balances are signed: debt on a credit card is negative, so a
        # positive credit balance (money owed to you) is an asset.
        # Securities count at their latest price. Archived accounts are
        # included here AND in the net-worth history series, consistently.
        return (sum(self.account_balance(acct["id"])
                    for acct in self.accounts(include_archived=True))
                + self.securities_value())


def today_iso() -> str:
    return date.today().isoformat()
