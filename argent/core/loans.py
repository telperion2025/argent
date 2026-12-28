"""Loan operations: amortization schedules, payment recording and posting."""

from __future__ import annotations

import math
import sqlite3
from datetime import date
from typing import Optional

from .validate import check_iso_date, check_cents


def monthly_payment(principal_cents: int, annual_rate: float,
                    term_months: int) -> int:
    """Standard amortizing monthly payment (integer cents)."""
    if term_months <= 0:
        raise ValueError("term must be positive")
    if principal_cents <= 0:
        raise ValueError("principal must be positive")
    if annual_rate <= 0:
        return math.ceil(principal_cents / term_months)
    r = annual_rate / 12.0
    p = principal_cents * r / (1 - (1 + r) ** -term_months)
    return int(round(p))


def _rounding_dust(annual_rate: float, term_months: int) -> int:
    """The most that rounding the monthly payment (by up to half a cent) can
    leave unpaid at the end of the term, in cents."""
    r = annual_rate / 12.0
    growth = math.expm1(term_months * math.log1p(r)) / r if r > 0 else term_months
    return math.ceil(growth / 2)


def _add_months(d: date, n: int) -> date:
    y, m = d.year, d.month - 1 + n
    y += m // 12
    m = m % 12 + 1
    day = min(d.day, [31, 29 if (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)) else 28,
                      31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1])
    return date(y, m, day)


def loan_debt(conn: sqlite3.Connection, as_of: Optional[str] = None) -> int:
    """What is still owed on all loans, now or at the end of a day. A loan
    counts from a month before its first payment. Loans whose balance is in an
    account of their own are left out: that account already counts."""
    total = 0
    for loan in conn.execute(
            "SELECT * FROM loans WHERE debt_account_id IS NULL").fetchall():
        if as_of is not None and as_of < _add_months(
                date.fromisoformat(loan["start_date"]), -1).isoformat():
            continue
        total += loan["principal_cents"] - conn.execute(
            "SELECT COALESCE(SUM(principal_cents), 0) FROM loan_payments "
            "WHERE loan_id = ? AND (? IS NULL OR date <= ?)",
            (loan["id"], as_of, as_of)).fetchone()[0]
    return total


class Loans:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    # ---- Loans --------------------------------------------------------------

    def add_loan(self, name: str, principal_cents: int, annual_rate: float,
                 term_months: int, start_date: str,
                 account_id: Optional[int] = None,
                 debt_account_id: Optional[int] = None,
                 interest_category_id: Optional[int] = None) -> int:
        """debt_account_id is for loans brought in from Microsoft Money: the
        account that holds what is owed. Payments then move the principal to
        it and record the interest in interest_category_id."""
        name = self._check(name, principal_cents, annual_rate, term_months,
                           start_date)
        cur = self.conn.execute(
            """INSERT INTO loans (name, principal_cents, annual_rate,
               term_months, start_date, account_id, debt_account_id,
               interest_category_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (name, principal_cents, annual_rate, term_months,
             start_date, account_id, debt_account_id, interest_category_id),
        )
        self.conn.commit()
        return cur.lastrowid

    def update_loan(self, loan_id: int, name: str, principal_cents: int,
                    annual_rate: float, term_months: int, start_date: str,
                    account_id: Optional[int] = None) -> None:
        """Change a loan's terms. Payments already recorded keep the split
        between interest and principal they were recorded with."""
        name = self._check(name, principal_cents, annual_rate, term_months,
                           start_date)
        loan = self._get(loan_id)
        paid = loan["principal_cents"] - self.balance(loan_id)
        if loan["debt_account_id"] is None and principal_cents < paid:
            raise ValueError("the principal is less than what has been paid off")
        self.conn.execute(
            """UPDATE loans SET name = ?, principal_cents = ?, annual_rate = ?,
               term_months = ?, start_date = ?, account_id = ? WHERE id = ?""",
            (name, principal_cents, annual_rate, term_months, start_date,
             account_id, loan_id))
        self.conn.commit()

    @staticmethod
    def _check(name: str, principal_cents: int, annual_rate: float,
               term_months: int, start_date: str) -> str:
        if not name.strip():
            raise ValueError("loan name required")
        check_cents(principal_cents, "principal", positive=True)
        if not math.isfinite(annual_rate) or annual_rate < 0:
            raise ValueError("annual rate must be zero or a positive number")
        if term_months <= 0:
            raise ValueError("term must be positive")
        check_iso_date(start_date, "loan start date")
        return name.strip()

    def _get(self, loan_id: int) -> sqlite3.Row:
        row = self.conn.execute(
            "SELECT * FROM loans WHERE id = ?", (loan_id,)).fetchone()
        if row is None:
            raise ValueError("loan not found")
        return row

    def loans(self) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM loans ORDER BY name").fetchall()

    def payments(self, loan_id: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM loan_payments WHERE loan_id = ? ORDER BY number",
            (loan_id,),
        ).fetchall()

    # ---- Balance --------------------------------------------------------------

    def balance(self, loan_id: int) -> int:
        row = self._get(loan_id)
        if row["debt_account_id"] is not None:
            return -self.conn.execute(
                "SELECT start_balance_cents + (SELECT COALESCE(SUM(amount_cents), 0) "
                "FROM transactions WHERE account_id = accounts.id) "
                "FROM accounts WHERE id = ?", (row["debt_account_id"],)).fetchone()[0]
        paid = self.conn.execute(
            "SELECT COALESCE(SUM(principal_cents), 0) AS s "
            "FROM loan_payments WHERE loan_id = ?",
            (loan_id,),
        ).fetchone()
        return row["principal_cents"] - paid["s"]

    # ---- Amortization ------------------------------------------------------------

    def schedule(self, loan_id: int, from_payment: Optional[int] = None) -> list[dict]:
        """Remaining amortization schedule: one row per upcoming payment with
        interest/principal split and remaining balance. Extra principal paid
        earlier shortens the schedule (same payment, term shrinks)."""
        loan = self._get(loan_id)
        if from_payment is not None and from_payment < 1:
            raise ValueError("from_payment must be positive")
        balance = self.balance(loan_id)
        r = loan["annual_rate"] / 12.0
        pmt = monthly_payment(loan["principal_cents"], loan["annual_rate"],
                              loan["term_months"])
        start = date.fromisoformat(loan["start_date"])
        made = self.conn.execute(
            "SELECT COUNT(*) AS n FROM loan_payments WHERE loan_id = ?",
            (loan_id,),
        ).fetchone()["n"]
        dust = _rounding_dust(loan["annual_rate"], loan["term_months"])
        rows = []
        number = made + 1
        while balance > 0:
            interest = int(balance * r)
            principal = min(pmt - interest, balance)
            if principal <= 0:  # rate too high for payment; guard against infinite loop
                break
            # what rounding alone leaves over at the end of the term goes into
            # the final payment instead of producing a dust row. Anything else
            # is a real, smaller last payment and keeps its own row.
            if (number >= loan["term_months"]
                    and 0 < balance - principal <= min(dust, principal)):
                principal = balance
            due = _add_months(start, made + len(rows))
            rows.append({
                "number": number,
                "date": due.isoformat(),
                "payment": interest + principal,
                "interest": interest,
                "principal": principal,
                "balance": balance - principal,
            })
            balance -= principal
            number += 1
            if len(rows) > 1200:  # safety
                break
        if from_payment is not None:
            rows = [r for r in rows if r["number"] >= from_payment]
        return rows

    # ---- Payments ------------------------------------------------------------

    def record_payment(self, loan_id: int, date_iso: str, amount_cents: int,
                       extra_principal_cents: int = 0) -> int:
        """Record a loan payment. Interest is computed on the current balance;
        extra principal shortens the loan. Returns the payment number."""
        loan = self._get(loan_id)
        check_iso_date(date_iso, "payment date")
        check_cents(amount_cents, "payment amount", positive=True)
        check_cents(extra_principal_cents, "extra principal")
        if extra_principal_cents < 0:
            raise ValueError("extra principal cannot be negative")
        balance = self.balance(loan_id)
        if balance <= 0:
            raise ValueError("loan already paid off")
        r = loan["annual_rate"] / 12.0
        interest = int(balance * r)
        # cap the payment at the exact payoff amount (interest + balance):
        # otherwise an overpayment would debit the linked account for more
        # than the loan can absorb, and the excess would vanish.
        payoff = interest + balance
        total = min(amount_cents + extra_principal_cents, payoff)
        principal = total - interest
        if principal <= 0:
            raise ValueError("payment does not cover this month's interest")
        nxt = self.conn.execute(
            "SELECT COALESCE(MAX(number), 0) + 1 AS n FROM loan_payments "
            "WHERE loan_id = ?",
            (loan_id,),
        ).fetchone()["n"]
        try:
            self.conn.execute(
                """INSERT INTO loan_payments
                   (loan_id, date, payment_cents, interest_cents,
                    principal_cents, number)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (loan_id, date_iso, total, interest, principal, nxt))
            self._post_payment(loan, date_iso, interest, principal,
                               f"Loan payment #{nxt}")
        except Exception:
            self.conn.rollback()
            raise
        self.conn.commit()
        return nxt

    def _post_payment(self, loan: sqlite3.Row, date_iso: str, interest: int,
                      principal: int, memo: str) -> None:
        account, debt = loan["account_id"], loan["debt_account_id"]

        def post(account_id, cents, category_id=None):
            self.conn.execute(
                """INSERT INTO transactions
                   (account_id, date, payee_text, memo, status, amount_cents,
                    category_id)
                   VALUES (?, ?, ?, ?, 'c', ?, ?)""",
                (account_id, date_iso, loan["name"], memo, cents, category_id))

        if debt is None:
            if account is not None:
                post(account, -(interest + principal))
        elif account is None:
            post(debt, principal)
        else:
            from .repository import Repository
            Repository(self.conn).add_transfer(
                account, debt, date_iso, principal, memo=memo, commit=False)
            if interest:
                post(account, -interest, loan["interest_category_id"])
