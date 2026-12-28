"""Account and transaction operations (repository layer)."""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Optional

from .investments import lowest_units
from .loans import loan_debt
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

    ACCOUNT_TYPES = ("checking", "savings", "credit", "investment",
                     "cash", "asset", "liability")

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
            self.conn.rollback()
            raise ValueError(f"account name already in use: {name}") from e
        self.conn.commit()
        return cur.lastrowid

    def set_archived(self, account_id: int, archived: bool) -> None:
        """Close an account, which only hides it from lists, or reopen it."""
        self.conn.execute("UPDATE accounts SET archived = ? WHERE id = ?",
                          (int(archived), account_id))
        self.conn.commit()

    def delete_account(self, account_id: int) -> None:
        """Delete an account and all its transactions. Loans, bills and
        transfer legs that reference it are detached (kept, unlinked). An
        account that holds what is owed on a loan cannot be deleted."""
        loan = self.conn.execute(
            "SELECT name FROM loans WHERE debt_account_id = ?", (account_id,)
        ).fetchone()
        if loan:
            raise ValueError(f"it holds the balance of the loan {loan['name']!r}. "
                             "Delete the loan first.")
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
            "UPDATE bills SET account_id = NULL, auto_days = NULL, "
            "transfer_account_id = NULL WHERE account_id = ?",
            (account_id,),
        )
        self.conn.execute(
            "UPDATE bills SET transfer_account_id = NULL "
            "WHERE transfer_account_id = ?", (account_id,))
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

    def _check_category_name(self, name: str, parent_id: Optional[int],
                             own_id: Optional[int] = None) -> str:
        name = name.strip()
        if not name:
            raise ValueError("category name required")
        # UNIQUE (name, parent_id) does not cover top-level categories: SQL
        # treats every NULL parent as different. IS compares NULLs as equal.
        if self.conn.execute(
            "SELECT 1 FROM categories WHERE name = ? AND parent_id IS ? "
            "AND id IS NOT ?", (name, parent_id, own_id),
        ).fetchone():
            raise ValueError("A category with that name already exists there.")
        return name

    def add_category(self, name: str, parent_id: Optional[int] = None,
                     income: bool = False) -> int:
        """Add a category. A subcategory takes its parent's income flag."""
        name = self._check_category_name(name, parent_id)
        if parent_id is not None:
            parent = self.conn.execute(
                "SELECT income FROM categories WHERE id = ?", (parent_id,)
            ).fetchone()
            if parent is None:
                raise ValueError("parent category not found")
            income = parent["income"]
        cur = self.conn.execute(
            "INSERT INTO categories (name, parent_id, income) VALUES (?, ?, ?)",
            (name, parent_id, int(income)),
        )
        self.conn.commit()
        return cur.lastrowid

    def rename_category(self, category_id: int, name: str) -> None:
        row = self.conn.execute(
            "SELECT parent_id FROM categories WHERE id = ?", (category_id,)
        ).fetchone()
        if row is None:
            raise ValueError("category not found")
        name = self._check_category_name(name, row["parent_id"], category_id)
        self.conn.execute(
            "UPDATE categories SET name = ? WHERE id = ?", (name, category_id))
        self.conn.commit()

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
            """SELECT t.*, p.name AS payee_name, c.name AS category_name,
                      EXISTS (SELECT 1 FROM splits s
                              WHERE s.transaction_id = t.id) AS is_split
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
        splits: Optional[list[tuple[Optional[int], str, int]]] = None,
    ) -> int:
        """splits, if given, is a list of (category_id, memo, amount_cents)
        that adds up to amount_cents and replaces the single category."""
        check_cents(amount_cents)
        if splits:
            self._check_splits(splits, amount_cents)
            category_id = None
        # a malformed date would silently poison every report (all queries
        # rely on strict ISO 'YYYY-MM-DD' string comparison)
        check_iso_date(date_iso, "transaction date")
        if status not in ("n", "c", "r"):
            raise ValueError(f"invalid status: {status!r}")
        payee_text = payee_text.strip()
        try:
            # Auto-categorize from the payee's last used category
            if category_id is None and payee_text and not splits:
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
            tx_id = cur.lastrowid
            self._insert_splits(tx_id, splits)
        except Exception:
            # payee creation must not survive a failed insert (e.g. bad
            # account id). A caller driving a batch passes commit=False and
            # owns the rollback for the whole batch.
            if commit:
                self.conn.rollback()
            raise
        if commit:
            self.conn.commit()
        return tx_id

    @staticmethod
    def _check_splits(splits, amount_cents: int) -> None:
        for _, _, cents in splits:
            check_cents(cents, "split amount")
        if sum(cents for _, _, cents in splits) != amount_cents:
            raise ValueError("split amounts must add up to the transaction")

    def _insert_splits(self, transaction_id: int, splits) -> None:
        self.conn.executemany(
            "INSERT INTO splits (transaction_id, category_id, memo, amount_cents) "
            "VALUES (?, ?, ?, ?)", [(transaction_id, *line) for line in splits or []])

    def splits_of(self, transaction_id: int) -> list[tuple[Optional[int], str, int]]:
        """Split lines as add_transaction takes them; empty if not split."""
        return [(r["category_id"], r["memo"] or "", r["amount_cents"])
                for r in self.conn.execute(
                    "SELECT * FROM splits WHERE transaction_id = ? ORDER BY id",
                    (transaction_id,))]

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
        its transfer_pair_id reference would block the delete. A buy whose
        units were sold since cannot be deleted."""
        pair = self.conn.execute(
            "SELECT * FROM transactions WHERE id = ?", (transaction_id,),
        ).fetchone()
        if pair and pair["tx_kind"] == "buy":
            args = (self.conn, pair["account_id"], pair["security_id"])
            left = lowest_units(*args, exclude_tx=transaction_id)
            # an already negative holding (older files) must stay repairable
            if left < -1e-9 and left < lowest_units(*args):
                raise ValueError(
                    "units from this buy were sold later. "
                    "Delete the sale first, then the buy.")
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
                          category_id: Optional[int], memo: str = "",
                          replace_splits: bool = False,
                          splits: Optional[list[tuple[Optional[int], str, int]]] = None,
                          ) -> None:
        """Edit a plain transaction (not transfers or investment trades).
        A split transaction keeps its split lines, and so its amount, unless
        new splits are given (see add_transaction) or replace_splits is set:
        then category_id applies to the whole amount."""
        check_cents(amount_cents)
        check_iso_date(date_iso, "transaction date")
        row = self.conn.execute(
            "SELECT transfer_account_id, security_id, amount_cents, "
            "EXISTS (SELECT 1 FROM splits WHERE transaction_id = transactions.id) "
            "AS is_split FROM transactions WHERE id = ?", (transaction_id,),
        ).fetchone()
        if row is None:
            raise ValueError("transaction not found")
        if row["transfer_account_id"] is not None or row["security_id"] is not None:
            raise ValueError("transfers and investment trades cannot be edited here")
        if splits:
            self._check_splits(splits, amount_cents)
            replace_splits, category_id = True, None
        if row["is_split"] and not replace_splits:
            if amount_cents != row["amount_cents"]:
                raise ValueError(
                    "the amount of a split transaction cannot be changed. "
                    "Change the split lines, or choose a single category.")
            category_id = None
        payee_text = payee_text.strip()
        try:
            if replace_splits:
                self.conn.execute(
                    "DELETE FROM splits WHERE transaction_id = ?",
                    (transaction_id,))
                self._insert_splits(transaction_id, splits)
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

    def _account_by_name(self, name: str) -> Optional[int]:
        row = self.conn.execute(
            "SELECT id FROM accounts WHERE name = ?", (name,)).fetchone()
        return row["id"] if row else None

    def _find_imported(self, account_id: int, row: dict, payee: str,
                       target_id: Optional[int], used: set[int],
                       after_id: int) -> Optional[int]:
        """A transaction that already records this statement row, ignoring
        the ids in used and any id up to after_id."""
        for match in self.conn.execute(
            """SELECT id FROM transactions
               WHERE account_id = ? AND date = ? AND amount_cents = ? AND id > ?
                 AND ((transfer_account_id IS NOT NULL AND transfer_account_id IS ?)
                      OR ((transfer_account_id IS NULL OR ? IS NULL)
                          AND (payee_text = ? OR payee_id IN
                               (SELECT id FROM payees WHERE name = ?))))
               ORDER BY id""",
            (account_id, row["date"], row["amount_cents"], after_id,
             target_id, target_id, payee, payee)):
            if match["id"] not in used:
                return match["id"]
        return None

    def import_transactions(self, account_id: int, rows: list[dict],
                            skip_duplicates: bool = True) -> dict:
        """Bulk import parsed statement rows. Unless skip_duplicates is False,
        skips rows already in the account: same date and amount, and the same
        payee or (for transfers) the same other account. Each existing
        transaction accounts for one row, so two identical purchases in one
        file both import. Returns counts.

        If the file names several accounts, each row goes to the account of
        that name; otherwise all rows go to account_id."""
        imported = skipped = 0
        multi_account = len({r["account"] for r in rows if r.get("account")}) > 1
        last_id = self.conn.execute(
            "SELECT COALESCE(MAX(id), 0) AS n FROM transactions").fetchone()["n"]
        # ids of transactions that rows of this file already account for
        used: set[int] = set()
        # One transaction for the whole file: a bad row rolls back every row
        # before it, plus any payee/account side effects those rows created.
        with self.conn:
            for r in rows:
                own_id = account_id
                if multi_account and r.get("account"):
                    own_id = self._account_by_name(r["account"])
                    if own_id is None:
                        raise ValueError(
                            f"This file covers several accounts, and "
                            f"{r['account']!r} does not exist. "
                            "Create the account first, then import.")
                payee = (r.get("payee") or "").strip()
                amount = r["amount_cents"]
                target_name = (r.get("transfer") or "").strip()
                target_id = None
                if target_name:
                    # A QIF L[Account] marker whose target does not exist (or
                    # points at the imported account itself) must not sink
                    # silently into a plain transaction.
                    target_id = self._account_by_name(target_name)
                    if target_id is None:
                        raise ValueError(
                            f"Transfer account {target_name!r} does not exist. "
                            "Create the account first, then import.")
                    if target_id == own_id:
                        raise ValueError(
                            f"Cannot transfer to and from {target_name!r}.")
                # The other side of a transfer may come from this same file
                # (several accounts), so that match does not depend on
                # skip_duplicates.
                if skip_duplicates or target_id is not None:
                    match = self._find_imported(
                        own_id, r, payee, target_id, used,
                        after_id=0 if skip_duplicates else last_id)
                    if match is not None:
                        used.add(match)
                        skipped += 1
                        continue
                if target_id is not None and amount != 0:
                    # QIF L[Account] markers become real linked transfers.
                    # A withdrawal leaves the imported account; a deposit
                    # arrives in it.
                    from_id, to_id = ((own_id, target_id) if amount < 0
                                      else (target_id, own_id))
                    out_id, in_id = self.add_transfer(
                        from_id, to_id, r["date"], abs(amount),
                        memo=r.get("memo", ""), commit=False)
                    used.add(out_id if amount < 0 else in_id)
                else:
                    category_id = self.find_category_by_path(r.get("category") or "")
                    used.add(self.add_transaction(
                        account_id=own_id,
                        date_iso=r["date"],
                        payee_text=payee,
                        amount_cents=amount,
                        category_id=category_id,
                        memo=r.get("memo", ""),
                        status=r.get("status", "c"),
                        commit=False,
                        splits=[(self.find_category_by_path(l["category"]),
                                 l["memo"], l["amount_cents"])
                                for l in r.get("splits") or []],
                    ))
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
        # What is owed on loans counts as debt, unless an account holds it.
        return (sum(self.account_balance(acct["id"])
                    for acct in self.accounts(include_archived=True))
                + self.securities_value()
                - loan_debt(self.conn))


def today_iso() -> str:
    return date.today().isoformat()
