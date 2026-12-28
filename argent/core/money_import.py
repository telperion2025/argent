"""Bring a Microsoft Money file into a new Argent file.

What the columns mean was worked out from Money's own sample file and from
the notes of the sunriise project (https://sunriise.sourceforge.net). The
tables used:

  ACCT       accounts; an investment account keeps its cash in a second
             account, named by hacctRel
  TRN        transactions, scheduled ones included; grftt holds the flags
  TRN_SPLIT  which transactions are lines of a split
  TRN_XFER   the two sides of each transfer
  TRN_INV    units and price of a trade; act in TRN says what kind it is
  SP, SEC    prices and securities
  BILL       bills and deposits; the details are in a scheduled TRN row

Amounts are in ten-thousandths. In an investment account they are the change
in the value of the shares, so a purchase is positive.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional

from .bills import Bills
from .jet import JetFile
from .loans import Loans

_TRADE, _VOID, _SCHEDULED = 0x10, 0x100, 0x200000
_NOT_REAL = 0x4000 | ~0x1FFFFF  # a loan's payment form, and scheduled entries

_CASH, _INVESTMENT, _LOAN = 2, 5, 6
_ACCOUNT_TYPES = {0: "checking", 1: "credit", _CASH: "cash", 3: "asset",
                  4: "liability", _INVESTMENT: "investment", _LOAN: "liability"}

# TRN.act
_IN = {1: "Buy", 12: "Shares added", 16: "Shares added", 32: "Shares transferred in"}
_REINVEST = {9: "Reinvested dividend", 10: "Reinvested interest",
             27: "Reinvested capital gain", 29: "Reinvested capital gain"}
_OUT = {2: "Sell", 30: "Redeemed", 13: "Shares removed", 33: "Shares transferred out"}
_INCOME = {3: "Dividend", 4: "Interest", 8: "Return of capital",
           24: "Capital gain distribution", 26: "Capital gain distribution"}
_OPTIONS = range(17, 24)  # employee stock options granted, vested, expired

# (TRN.frq, TRN.cFrqInst): a unit of time and how often in it
_FREQUENCIES = {
    (0, 1): "once", (1, 1): "daily", (2, 1): "weekly", (2, 0.5): "biweekly",
    (2, 0.25): "four_weeks", (3, 2): "semimonthly", (3, 1): "monthly",
    (3, 0.5): "two_months", (4, 1): "quarterly", (3, 0.25): "four_months",
    (5, 2): "semiannual", (5, 1): "yearly", (5, 0.5): "two_years",
}


@dataclass
class Summary:
    accounts: int = 0
    transactions: int = 0
    securities: int = 0
    bills: int = 0
    loans: int = 0
    notes: list[str] = field(default_factory=list)  # what needs attention


def _cents(amount: Optional[int]) -> int:
    """Ten-thousandths to cents, halves away from zero."""
    amount = amount or 0
    return (abs(amount) + 50) // 100 * (1 if amount >= 0 else -1)


def _iso(when) -> Optional[str]:
    return when.date().isoformat() if when is not None else None


def import_money(money: JetFile, conn: sqlite3.Connection) -> Summary:
    """Fill an Argent file that has no accounts yet. All or nothing."""
    if conn.execute("SELECT 1 FROM accounts LIMIT 1").fetchone():
        raise ValueError("a Money file can only be brought into a new file")
    copy = sqlite3.connect(":memory:")
    conn.commit()
    conn.backup(copy)
    try:
        return _Import(money, conn).run()
    except BaseException:
        conn.rollback()
        copy.backup(conn)
        raise
    finally:
        copy.close()


class _Import:
    def __init__(self, money: JetFile, conn: sqlite3.Connection):
        self.conn = conn
        self.rows = {t: money.rows(t) for t in (
            "ACCT", "CAT", "PAY", "TRN", "TRN_SPLIT", "TRN_XFER", "TRN_INV",
            "SEC", "SP", "BILL", "CRNC")}
        self.summary = Summary()
        self.acct = {a["hacct"]: a for a in self.rows["ACCT"]}
        self.trn = {t["htrn"]: t for t in self.rows["TRN"]}
        self.inv = {i["htrn"]: i for i in self.rows["TRN_INV"]}
        self.payee = {p["hpay"]: (p["szFull"] or "").strip()
                      for p in self.rows["PAY"]}
        self.partner = {}
        for x in self.rows["TRN_XFER"]:
            if x["htrnFrom"] in self.trn and x["htrnLink"] in self.trn:
                self.partner[x["htrnFrom"]] = x["htrnLink"]
                self.partner[x["htrnLink"]] = x["htrnFrom"]
        self.children = defaultdict(list)
        self.parent = {}
        for s in sorted(self.rows["TRN_SPLIT"], key=lambda s: s["iSplit"] or 0):
            if s["htrn"] in self.trn and s["htrnParent"] in self.trn:
                self.children[s["htrnParent"]].append(self.trn[s["htrn"]])
                self.parent[s["htrn"]] = s["htrnParent"]
        self.account_id: dict[int, int] = {}   # hacct -> Argent id
        self.category_id: dict[int, int] = {}
        self.security_id: dict[int, int] = {}
        self.new_id: dict[int, int] = {}       # htrn of a transfer side -> id
        self.left_out: dict[str, int] = defaultdict(int)

    def run(self) -> Summary:
        self._accounts()
        self._categories()
        self._securities()
        for t in sorted(self.rows["TRN"], key=lambda t: (_iso(t["dt"]) or "", t["htrn"])):
            if t["htrn"] not in self.parent:
                self._transaction(t)
        self._link_transfers()
        self._payees()
        self._check_balances()
        self.conn.commit()
        self._loans()
        self._bills()
        self._notes()
        return self.summary

    # ---- Accounts, categories, securities -----------------------------------

    def _accounts(self):
        merged = {a["hacctRel"]: a["hacct"] for a in self.rows["ACCT"]
                  if a["at"] == _INVESTMENT and a["hacctRel"] in self.acct
                  and self.acct[a["hacctRel"]]["at"] == 0}
        names: set[str] = set()
        for a in self.rows["ACCT"]:
            if a["hacct"] in merged or a["fWatch"]:
                continue
            kind = _ACCOUNT_TYPES.get(a["at"], "checking")
            if kind == "checking" and "saving" in (a["szFull"] or "").lower():
                kind = "savings"
            if a["at"] == _LOAN and a["fLent"]:
                kind = "asset"
            opening = _cents(a["amtOpen"])
            if a["at"] == _INVESTMENT:
                opening += sum(_cents(self.acct[cash]["amtOpen"])
                               for cash, main in merged.items() if main == a["hacct"])
            self.account_id[a["hacct"]] = self.conn.execute(
                "INSERT INTO accounts (name, type, start_balance_cents, notes, archived) "
                "VALUES (?, ?, ?, ?, ?)",
                (_unique(a["szFull"] or "Account", names), kind, opening,
                 a["mComment"] or "", int(a["fClosed"]))).lastrowid
        for cash, main in merged.items():
            if main in self.account_id:
                self.account_id[cash] = self.account_id[main]
        self.summary.accounts = len(names)

    def _categories(self):
        roots = {r["income"]: r["id"] for r in self.conn.execute(
            "SELECT id, income FROM categories WHERE parent_id IS NULL")}
        self.conn.execute("DELETE FROM categories WHERE parent_id IN (SELECT id "
                          "FROM categories WHERE parent_id IS NOT NULL)")
        self.conn.execute("DELETE FROM categories WHERE parent_id IS NOT NULL")
        used = {t["hcat"] for t in self.rows["TRN"]}
        waiting = sorted(self.rows["CAT"], key=lambda c: c["nLevel"] or 0)
        used |= {c["hcatParent"] for c in waiting if c["hcat"] in used}
        income = {}
        # Money files uncategorised amounts under its two roots, which are
        # therefore left out of category_id
        parents: dict[int, int] = {}
        names: dict[int, set[str]] = defaultdict(set)
        for c in waiting:
            if c["hcatParent"] is None:
                income[c["hcat"]] = int((c["szFull"] or "").upper() == "INCOME")
                parents[c["hcat"]] = roots[income[c["hcat"]]]
                continue
            if c["hcatParent"] not in parents or (
                    c.get("fHidden") and c["hcat"] not in used):
                continue
            income[c["hcat"]] = income[c["hcatParent"]]
            parent = parents[c["hcatParent"]]
            parents[c["hcat"]] = self.category_id[c["hcat"]] = self.conn.execute(
                "INSERT INTO categories (name, parent_id, income) VALUES (?, ?, ?)",
                (_unique(c["szFull"] or "Category", names[parent]), parent,
                 income[c["hcat"]])).lastrowid

    def _securities(self):
        """Securities that were traded, with their prices. Share splits need no
        change: the units in the file already include them."""
        traded = {t["hsec"] for t in self.rows["TRN"] if t["hsec"] is not None
                  and t["act"] not in _OPTIONS
                  and self._ordinary(t)}
        symbols: set[str] = set()
        for s in self.rows["SEC"]:
            if s["hsec"] in traded:
                symbol = (s["szSymbol"] or s["szFull"] or "SECURITY").strip().upper()
                self.security_id[s["hsec"]] = self.conn.execute(
                    "INSERT INTO securities (symbol, name) VALUES (?, ?)",
                    (_unique(symbol, symbols), (s["szFull"] or "").strip())).lastrowid
        prices = {}
        for p in sorted(self.rows["SP"], key=lambda p: p["hsp"]):
            if p["hsec"] in self.security_id and p["dt"] is not None and p["dPrice"]:
                prices[p["hsec"], _iso(p["dt"])] = p["dPrice"]
        for t in sorted(self.rows["TRN"], key=lambda t: _iso(t["dt"]) or ""):
            price = self.inv.get(t["htrn"], {}).get("dPrice")
            if t["hsec"] in self.security_id and price and self._ordinary(t):
                prices.setdefault((t["hsec"], _iso(t["dt"])), price)
        self.conn.executemany(
            "INSERT INTO prices (security_id, date, price_cents) VALUES (?, ?, ?)",
            [(self.security_id[sec], day, round(price * 100, 6))
             for (sec, day), price in prices.items()])
        self.summary.securities = len(self.security_id)

    # ---- Transactions ---------------------------------------------------------

    def _ordinary(self, t: dict) -> bool:
        """Has happened, in an account that is brought over."""
        return (not (t["grftt"] or 0) & _NOT_REAL and t["dt"] is not None
                and t["hacct"] in self.account_id)

    def _payee_of(self, t: dict) -> str:
        key = t.get("lHpay", t.get("hpay"))
        return self.payee.get(key, "")

    def _insert(self, t: dict, cents: int, memo: str = "", category=None,
                splits=(), **extra) -> int:
        """extra are further columns. t can be the parent of the row meant."""
        number = (t["szId"] or "").split()
        memo = memo or t["mMemo"] or ""
        if number:
            memo = f"No. {number[-1]} {memo}".strip()
        columns = {
            "account_id": self.account_id[t["hacct"]], "date": _iso(t["dt"]),
            "payee_text": self._payee_of(t), "memo": memo,
            "status": {1: "c", 2: "r"}.get(t["cs"], "n"), "amount_cents": cents,
            "category_id": self.category_id.get(category), **extra}
        tx_id = self.conn.execute(
            f"INSERT INTO transactions ({', '.join(columns)}) "
            f"VALUES ({', '.join('?' * len(columns))})",
            tuple(columns.values())).lastrowid
        self.conn.executemany(
            "INSERT INTO splits (transaction_id, category_id, memo, amount_cents) "
            "VALUES (?, ?, ?, ?)", [(tx_id, *line) for line in splits])
        self.summary.transactions += 1
        return tx_id

    def _transaction(self, t: dict):
        if not self._ordinary(t):
            return
        if (t["grftt"] or 0) & _VOID:
            self._insert(t, 0, f"VOID {t['mMemo'] or ''}".strip(), t["hcat"])
        elif t["hsec"] is not None and (
                (t["grftt"] or 0) & _TRADE or t["htrn"] in self.inv):
            self._trade(t)
        elif t["htrn"] in self.children:
            self._split(t)
        elif t["htrn"] in self.partner:
            self._transfer_side(t, t)
        else:
            self._insert(t, _cents(t["amt"]), category=t["hcat"])

    def _split(self, t: dict):
        """Lines that move money to another account become transfers of their
        own, as they do when a QIF file is imported."""
        total, lines = _cents(t["amt"]), []
        for child in self.children[t["htrn"]]:
            cents = _cents(child["amt"])
            total -= cents
            if child["htrn"] in self.partner:
                self._transfer_side(child, t)
            elif cents:
                lines.append((self.category_id.get(child["hcat"]),
                              child["mMemo"] or "", cents))
        if total:
            lines.append((None, "", total))
        if len(lines) == 1:
            category, memo, cents = lines[0]
            tx_id = self._insert(t, cents, memo)
            self.conn.execute("UPDATE transactions SET category_id = ? WHERE id = ?",
                              (category, tx_id))
        elif lines:
            self._insert(t, sum(line[2] for line in lines), splits=lines)

    def _transfer_side(self, t: dict, whole: dict):
        """One side of a transfer. whole is t, or the split t is a line of."""
        other = self.trn[self.partner[t["htrn"]]]
        here = self.account_id[whole["hacct"]]
        there = self.account_id.get(other["hacct"])
        if here == there:
            return  # between an investment account and its own cash
        tx_id = self._insert(whole, _cents(t["amt"]), t["mMemo"] or "")
        if there is None:
            return  # the other account was not brought over
        self.conn.execute(
            "UPDATE transactions SET transfer_account_id = ? WHERE id = ?",
            (there, tx_id))
        self.new_id[t["htrn"]] = tx_id
        if not self._payee_of(whole):
            name = self.conn.execute("SELECT name FROM accounts WHERE id = ?",
                                     (there,)).fetchone()["name"]
            self.conn.execute(
                "UPDATE transactions SET payee_text = ? WHERE id = ?",
                (f"Transfer {'to' if (t['amt'] or 0) < 0 else 'from'} {name}", tx_id))

    def _link_transfers(self):
        for htrn, tx_id in self.new_id.items():
            other = self.new_id.get(self.partner[htrn])
            self.conn.execute(
                "UPDATE transactions SET transfer_pair_id = ? WHERE id = ?",
                (other, tx_id))
            if other is None:  # e.g. the other side was void
                self.conn.execute("UPDATE transactions SET transfer_account_id = NULL "
                                  "WHERE id = ?", (tx_id,))

    def _trade(self, t: dict):
        act, value = t["act"], _cents(t["amt"])
        detail = self.inv.get(t["htrn"], {})
        security = self.security_id.get(t["hsec"])
        units = detail.get("qty") or 0
        # an activity not in the tables, such as an adjustment to match a
        # statement, goes by its sign
        arrives = act in _IN or act not in _OUT and units > 0 and value >= 0
        units = abs(units)
        paid = t["htrn"] in self.partner
        if paid:
            # cash that came from, or went to, another account passes through
            # this one; nothing is added if it was the account's own cash
            self._transfer_side(t, t)

        def add(kind, label, cents, held=None, basis=None):
            self._insert(t, cents, " ".join(filter(None, (label, t["mMemo"]))),
                         security_id=security, units=held, tx_kind=kind,
                         basis_cents=basis)

        if act in _INCOME and paid:
            add("dividend", _INCOME[act], -value)
        elif act in _REINVEST and units:
            add("dividend", _REINVEST[act], abs(value))
            add("buy", _REINVEST[act], -abs(value), units)
        elif units and act not in _OPTIONS:
            label = {**_IN, **_OUT}.get(act, "")
            if arrives:
                add("buy", label, -value if paid else 0, units,
                    basis=None if paid else abs(value))
            else:
                add("sell", label, -value if paid else 0, -units,
                    basis=None if paid else 0)
        else:
            if paid and value:
                self._insert(t, -value, category=t["hcat"])
            if units or value:  # left out, but the cash above is right
                name = next((s["szFull"] for s in self.rows["SEC"]
                             if s["hsec"] == t["hsec"]), "")
                self.left_out[name or "a security"] += 1

    def _payees(self):
        """Payees with the category last used for each."""
        self.conn.execute(
            """INSERT INTO payees (name, last_category_id)
               SELECT payee_text, category_id FROM (
                   SELECT payee_text, category_id, ROW_NUMBER() OVER (
                       PARTITION BY payee_text
                       ORDER BY category_id IS NULL, date DESC, id DESC) AS n
                   FROM transactions
                   WHERE payee_text != '' AND transfer_account_id IS NULL)
               WHERE n = 1""")
        self.conn.execute(
            "UPDATE transactions SET payee_id = "
            "(SELECT id FROM payees WHERE name = payee_text)")

    def _check_balances(self):
        """Every account must end up with the balance it has in Money."""
        expected: dict[int, int] = defaultdict(int)
        for hacct, account_id in self.account_id.items():
            expected[account_id] += _cents(self.acct[hacct]["amtOpen"])
        for t in self.rows["TRN"]:
            if (self._ordinary(t) and t["htrn"] not in self.parent
                    and not (t["grftt"] or 0) & _VOID
                    and self.acct[t["hacct"]]["at"] != _INVESTMENT):
                expected[self.account_id[t["hacct"]]] += _cents(t["amt"])
        for r in self.conn.execute(
                """SELECT id, name, start_balance_cents + COALESCE((SELECT
                   SUM(amount_cents) FROM transactions WHERE account_id = accounts.id),
                   0) AS balance FROM accounts"""):
            if r["balance"] != expected[r["id"]]:
                self.summary.notes.append(
                    f"{r['name']}: the balance is {r['balance'] / 100:,.2f} here and "
                    f"{expected[r['id']] / 100:,.2f} in Money. Please check it.")

    # ---- Loans and bills ----------------------------------------------------

    def _loans(self):
        loans = Loans(self.conn)
        self.loan_accounts = set()
        for a in self.rows["ACCT"]:
            if a["at"] != _LOAN or a["fLent"] or a["fClosed"]:
                continue
            payments = sorted(
                (t for t in self.rows["TRN"] if t["hacct"] == a["hacct"]
                 and self._ordinary(t) and t["htrn"] not in self.parent
                 and (t["amt"] or 0) > 0),
                key=lambda t: (_iso(t["dt"]), t["htrn"]))
            opened = payments[0]["dt"] if payments else a["dtOpen"]
            principal, term = -_cents(a["amtOpen"]), a["iPmtMax"] or 0
            monthly = _FREQUENCIES.get((a["frq"], a["cFrqInst"])) == "monthly"
            if principal <= 0 or term <= 0 or not monthly or opened is None:
                self.summary.notes.append(
                    f"{a['szFull']} is an account only: Argent's Loans window needs a "
                    "loan with an opening balance and monthly payments.")
                continue
            source = [self.trn[self.partner[t["htrn"]]]["hacct"]
                      for t in payments if t["htrn"] in self.partner]
            loan = loans.add_loan(
                a["szFull"], principal, (a["dIntRate"] or 0) / 100, term, _iso(opened),
                self.account_id.get(source[-1]) if source else None,
                self.account_id[a["hacct"]], self.category_id.get(a["hcatInterest"]))
            self.loan_accounts.add(a["hacct"])
            for number, t in enumerate(payments, 1):
                interest = self._interest(t, a["hcatInterest"])
                self.conn.execute(
                    "INSERT INTO loan_payments (loan_id, date, payment_cents, "
                    "interest_cents, principal_cents, number) VALUES (?, ?, ?, ?, ?, ?)",
                    (loan, _iso(t["dt"]), _cents(t["amt"]) + interest, interest,
                     _cents(t["amt"]), number))
            self.conn.commit()
            self.summary.loans += 1

    def _interest(self, payment: dict, category: Optional[int]) -> int:
        """Interest paid along with some principal: another line of the same
        split, in the paying account or in the loan account itself."""
        lines = self.children.get(payment["htrn"], [])
        if payment["htrn"] in self.partner:
            whole = self.parent.get(self.partner[payment["htrn"]])
            lines = lines + self.children.get(whole, [])
        return sum(-_cents(l["amt"]) for l in lines
                   if category is not None and l["hcat"] == category)

    def _bills(self):
        bills = Bills(self.conn)
        if self.rows["BILL"]:
            found = [self.trn[b["lHtrn"]] | {"until": b["dtMax"]}
                     for b in self.rows["BILL"] if b["lHtrn"] in self.trn]
        else:  # Money 2001 and older
            receiving = {x["htrnLink"] for x in self.rows["TRN_XFER"]}
            found = [t | {"until": None} for t in self.rows["TRN"]
                     if (t["grftt"] or 0) & _SCHEDULED and (t["frq"] or -1) >= 0
                     and t["htrn"] not in self.parent and t["htrn"] not in receiving]
        whole = []
        for t in found:
            name = self._payee_of(t) or t["mMemo"] or "Transfer"
            account = self.account_id.get(t["hacct"])
            frequency = _FREQUENCIES.get((t["frq"], t["cFrqInst"]), "once")
            lines = self.children.get(t["htrn"], [])
            if any(l["hacctLink"] in self.loan_accounts for l in lines):
                self.summary.notes.append(
                    f"Bill “{name}” pays a loan. Record its payments in the Loans "
                    "window instead.")
                continue
            if account is None or t["dt"] is None or not _cents(t["amt"]) \
                    or t["hsec"] is not None:
                self.summary.notes.append(
                    f"Bill “{name}” has no account or amount, or is an investment. "
                    "Add it by hand if you need it.")
                continue
            if lines:
                whole.append(name)
            other = self.account_id.get(t["hacctLink"])
            until = _iso(t["until"])
            due = _iso(t["dt"])
            bills.add_bill(
                name, "bill" if t["amt"] < 0 else "deposit", name,
                abs(_cents(t["amt"])), None, account,
                None if lines else self.category_id.get(t["hcat"]),
                frequency=frequency, start_date=due,
                end_date=until if until and due <= until < "2200" else None,
                transfer_account_id=other if other != account else None)
            self.summary.bills += 1
        if whole:
            self.summary.notes.append(
                "These bills were split over categories in Money and have one amount "
                f"without a category here: {', '.join(sorted(set(whole)))}.")
        if self.summary.bills:
            self.summary.notes.append(
                "No bill is entered automatically until you turn that on for it, "
                "so that an old file does not fill up with years of payments.")

    def _notes(self):
        notes = self.summary.notes
        if self.left_out:
            notes.append(
                "Stock options and other special investment entries were left out: "
                + ", ".join(f"{name} ({n})" for name, n in self.left_out.items()) + ".")
        codes = {c["hcrnc"]: c["szIsoCode"] for c in self.rows["CRNC"]}
        used = defaultdict(list)
        for hacct in self.account_id:
            used[self.acct[hacct]["hcrnc"]].append(self.acct[hacct]["szFull"])
        if len(used) > 1:
            notes.append("Argent has one currency per file, and these accounts use "
                         "different ones. Amounts were not converted: " + "; ".join(
                             f"{codes.get(c, 'unknown')}: {', '.join(names)}"
                             for c, names in used.items()) + ".")
        notes.append("Budgets, saved reports and attachments stay in the Money file, "
                     "which was not changed.")


def _unique(name: str, taken: set[str]) -> str:
    name = name.strip()
    candidate, n = name, 1
    while candidate in taken:
        n += 1
        candidate = f"{name} ({n})"
    taken.add(candidate)
    return candidate
