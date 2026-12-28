"""Statement importers: QIF, OFX and CSV.

Each parser returns a list of dicts:
    {"date": "YYYY-MM-DD", "payee": str, "amount_cents": int (signed),
     "memo": str, "category": str (QIF only, may be ""), "status": "n"|"c"}
QIF rows may also carry "transfer" (target account name), "account" (the
account the file says the row belongs to) and "splits" (a list of
{"category", "memo", "amount_cents"} that adds up to amount_cents).
"""

from __future__ import annotations

import csv
import html
import io
import re
from datetime import date as _date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Optional


class ImportError_(Exception):
    pass


def _money_to_decimal(value: str, price: bool = False) -> Decimal:
    """Parse a money string. Handles 'R 25.00', '-1,234.56', '-R 25.00',
    '(1,234.56)' and '1,234.56-' (negative styles), European '34,50' (decimal
    comma) and mixed '1.234,56'. price=True also reads '1,2345' as a decimal:
    unit prices can have more than two decimals, amounts cannot."""
    # \s covers the non-breaking spaces some banks use as thousands separators
    s = re.sub(r"\s", "", value).replace("\u2212", "-")  # typographic minus
    # "150.00Cr" is money in, "150.00Dr" money out
    marker = re.search(r"(cr|dr)$", s, re.IGNORECASE)
    if marker:
        amount = _money_to_decimal(s[:-2], price)
        return -abs(amount) if marker.group().lower() == "dr" else amount
    neg = (s.startswith("-") or s.startswith("(")
           or s.endswith("-") or s.endswith(")"))
    v = s.lstrip("-(").rstrip("-)")
    v = v.replace("ZAR", "").replace("R", "")  # ZAR first: R alone eats the ZA
    v = v.replace("$", "").lstrip("+")
    if "," in v and "." in v:
        # both separators: the last one is the decimal point
        if v.rfind(",") > v.rfind("."):
            v = v.replace(".", "").replace(",", ".")
        else:
            v = v.replace(",", "")
    elif "," in v:
        # comma only: decimal comma if one or two digits follow the last comma
        head, tail = v.rsplit(",", 1)
        if len(tail) <= 2 or (price and (len(tail) != 3 or head == "0")):
            v = v.replace(",", ".")
        else:
            v = v.replace(",", "")
    # Decimal avoids binary-float surprises such as 1.005 -> 100 cents, and
    # gives us a finite-value check instead of letting inf/1e309 escape as an
    # uncaught OverflowError from int(round(...)).
    try:
        amount = Decimal(v)
    except (InvalidOperation, ValueError):
        raise ImportError_(f"Cannot parse amount: {value!r}")
    if not amount.is_finite():
        raise ImportError_(f"Cannot parse amount: {value!r}")
    return -amount if neg else amount


def _money_to_cents(value: str) -> int:
    """Parse a money string into whole cents, rounding half away from zero."""
    amount = _money_to_decimal(value)
    try:
        return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except (InvalidOperation, OverflowError, ValueError):
        raise ImportError_(f"Cannot parse amount: {value!r}")


def _price_to_cents(value: str) -> int | float:
    """Parse a price per unit into cents, keeping fractions of a cent (to six
    decimals): R1.2345 is 123.45. Whole-cent prices stay integers."""
    try:
        cents = (_money_to_decimal(value, price=True) * 100).quantize(
            Decimal("0.000001"), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        raise ImportError_(f"Cannot parse amount: {value!r}")
    return int(cents) if cents == cents.to_integral_value() else float(cents)


_MONTHS = ("january", "february", "march", "april", "may", "june", "july",
           "august", "september", "october", "november", "december")


def _parse_date(raw: str, prefer: Optional[str] = None) -> str:
    """Parse a date in common QIF/CSV formats into ISO. prefer: 'dmy' or 'mdy'."""
    raw = raw.strip().strip("'")
    raw = re.sub(r"[T ]\d{1,2}:\d{2}.*$", "", raw)  # a time of day
    m = re.match(r"^(\d{1,2})[-/ ]?([A-Za-z]{3,9})[-/ ]?(\d{4}|\d{2})$", raw)
    if m:  # 5 Jan 2026, 05Jan2026, 05-January-26
        name = m.group(2).lower()
        if name == "sept":
            name = "sep"
        for number, month in enumerate(_MONTHS, 1):
            if month.startswith(name):
                raw = f"{m.group(1)}/{number}/{m.group(3)}"
                prefer = "dmy"
    m = (re.match(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$", raw)
         or re.match(r"^((?:19|20)\d{2})(\d{2})(\d{2})$", raw))
    if m:
        y, mo, d = m.groups()
        try:
            _date(int(y), int(mo), int(d))
        except ValueError:
            raise ImportError_(f"Invalid date: {raw!r}")
        return f"{int(y):04d}-{int(mo):02d}-{int(d):02d}"
    m = re.match(r"^(\d{1,2})[-/.'](\d{1,2})[-/.'](\d{2,4})$", raw)
    if m:
        a, b, y = m.groups()
        y = int(y)
        if y < 100:
            # two-digit years: this century unless that is over ten years off
            y += 2000
            if y > _date.today().year + 10:
                y -= 100
        if prefer == "dmy":
            d, mo = a, b
        else:
            mo, d = a, b
        # if the first number can't be a month, it must be the day
        if int(a) > 12:
            d, mo = a, b
        elif int(b) > 12:
            mo, d = a, b
        elif prefer is None:
            mo, d = a, b  # default to US-style mdy
        mo, d = int(mo), int(d)
        if not (1 <= mo <= 12 and 1 <= d <= 31):
            raise ImportError_(f"Invalid date: {raw!r}")
        try:
            _date(y, mo, d)  # calendar-correct (rejects Feb 30 etc.)
        except ValueError:
            raise ImportError_(f"Invalid date: {raw!r}")
        return f"{y:04d}-{mo:02d}-{d:02d}"
    raise ImportError_(f"Cannot parse date: {raw!r}")


# ---- QIF ------------------------------------------------------------------

def _qif_category(value: str) -> dict:
    """A QIF category is "Parent:Child", or "[Account]" for a transfer."""
    if value.startswith("["):
        return {"transfer": value.strip("[]")}
    return {"category": re.sub(r"\s*:\s*", " : ", value)}


def _expand_splits(row: dict) -> list[dict]:
    """Turn a split record into rows that can be stored. Lines that transfer
    money become transfers of their own; the others stay together as one
    split transaction. The rows always add up to the record's total."""
    lines = row.pop("splits", None)
    if not lines:
        return [row]
    base = {k: v for k, v in row.items() if k not in ("category", "transfer")}
    rest = row["amount_cents"] - sum(l["amount_cents"] for l in lines)
    if rest:
        lines.append({"category": "", "memo": "", "amount_cents": rest})
    out = []
    plain = [l for l in lines if not l.get("transfer")]
    if len(plain) == 1:
        out.append({**base, "category": plain[0]["category"],
                    "memo": plain[0]["memo"] or base.get("memo", ""),
                    "amount_cents": plain[0]["amount_cents"]})
    elif plain:
        out.append({**base, "splits": plain,
                    "amount_cents": sum(l["amount_cents"] for l in plain)})
    for l in lines:
        if l.get("transfer"):
            out.append({**base, "transfer": l["transfer"],
                        "memo": l["memo"] or base.get("memo", ""),
                        "amount_cents": l["amount_cents"]})
    return out


def parse_qif(text: str, date_pref: Optional[str] = None) -> list[dict]:
    """Parse a QIF file body (bank transactions). Only !Type:Bank lines supported."""
    rows = []
    current: dict = {}
    in_account_section = False
    account = ""  # named by the latest !Account section

    def finish():
        if current.get("amount_cents") is not None and current.get("date"):
            if account:
                current["account"] = account
            rows.extend(_expand_splits(current))

    for line in text.splitlines():
        line = line.rstrip("\n")
        if not line.strip():
            continue
        if line.startswith("^"):
            if in_account_section:
                continue
            finish()
            current = {}
            continue
        if line.startswith("!"):
            directive = line.lower()
            if directive.startswith("!account"):
                in_account_section = True
            elif directive.startswith("!type:"):
                in_account_section = False
                kind = line.split(":", 1)[1].strip().lower()
                if kind not in ("bank", "ccard", "cash", "oth a", "oth l"):
                    raise ImportError_(f"Unsupported QIF type: {kind} (only bank/credit/cash)")
            # other ! directives (!Option, !ClearAutoSwitch…) are headers: skip
            continue
        if in_account_section:
            # lines inside an !Account section (N name, T type, D description,
            # L description, / balances, $ balance) are account metadata.
            # After a list of accounts, the last one named is the one whose
            # transactions follow.
            if line[0] == "N":
                account = line[1:].strip()
            continue
        code, value = line[0], line[1:].strip()
        if code == "D":
            current["date"] = _parse_date(value, date_pref)
        elif code == "T":
            current["amount_cents"] = _money_to_cents(value)
        elif code == "P":
            current["payee"] = value
        elif code == "M":
            current["memo"] = value
        elif code == "L":
            current.update(_qif_category(value))
        elif code == "S":
            current.setdefault("splits", []).append(
                {"memo": "", "amount_cents": 0, **_qif_category(value)})
        elif code == "E" and current.get("splits"):
            current["splits"][-1]["memo"] = value
        elif code == "$" and current.get("splits"):
            current["splits"][-1]["amount_cents"] = _money_to_cents(value)
        elif code == "C":
            v = value.upper()
            if v.startswith(("X", "*", "C")):
                current["status"] = "c"
            elif v.startswith("R"):
                current["status"] = "r"
    finish()
    for r in rows:
        r.setdefault("payee", "")
        r.setdefault("memo", "")
        r.setdefault("category", "")
        r.setdefault("status", "n")
    return rows


# ---- OFX -------------------------------------------------------------------

_TRN_RE = re.compile(r"<STMTTRN>(.*?)</STMTTRN>", re.DOTALL | re.IGNORECASE)
_TAG_RE = {
    "date": re.compile(r"<DTPOSTED>([^<\r\n]+)", re.IGNORECASE),
    "amount": re.compile(r"<TRNAMT>([^<\r\n]+)", re.IGNORECASE),
    "payee": re.compile(r"<NAME>([^<\r\n]+)", re.IGNORECASE),
    "memo": re.compile(r"<MEMO>([^<\r\n]+)", re.IGNORECASE),
    "type": re.compile(r"<TRNTYPE>([^<\r\n]+)", re.IGNORECASE),
}


def parse_ofx(text: str) -> list[dict]:
    """Parse bank statement transactions out of an OFX (SGML or XML) file."""
    rows = []
    for block in _TRN_RE.findall(text):
        def grab(key):
            m = _TAG_RE[key].search(block)
            # OFX escapes &, < and > even in its SGML form
            return html.unescape(m.group(1)).strip() if m else ""
        raw_date = grab("date")
        # DTPOSTED is like 20261105120000 or 20261105
        raw_date = raw_date.split("[")[0].strip()
        m = re.match(r"^(\d{4})(\d{2})(\d{2})", raw_date)
        if not m:
            raise ImportError_(f"Cannot parse OFX date: {raw_date!r}")
        y, mo, d = (int(g) for g in m.groups())
        try:
            _date(y, mo, d)  # reject 20261345 etc. before it reaches the DB
        except ValueError:
            raise ImportError_(f"Cannot parse OFX date: {raw_date!r}")
        date_iso = f"{y:04d}-{mo:02d}-{d:02d}"
        amount = _money_to_cents(grab("amount"))
        # DBIT amounts are positive in OFX but are withdrawals
        ttype = grab("type").upper()
        if ttype == "DEBIT" and amount > 0:
            amount = -amount
        rows.append({
            "date": date_iso,
            "payee": grab("payee") or grab("memo"),
            "memo": grab("memo"),
            "amount_cents": amount,
            "category": "",
            "status": "c",
        })
    if not rows:
        raise ImportError_("No transactions found in OFX file (no <STMTTRN> blocks)")
    return rows


# ---- CSV -------------------------------------------------------------------

# Lines that state a balance instead of a transaction. Banks put them among
# the transactions, sometimes with the balance in the amount column.
_BALANCE_LINE = re.compile(
    r"^\W*((open(ing)?|clos(e|ing))\s+balance"
    r"|balance\s+(b/?f|c/?f|b/forward|c/forward|(brought|carried)\s+forward))\b",
    re.IGNORECASE)
_SUMMARY_WORDS = re.compile(r"\b(balance|totals?)\b", re.IGNORECASE)


def sniff_dialect(sample: str) -> str:
    counts = {d: sample.count(d) for d in (",", ";", "\t", "|")}
    return max(counts, key=counts.get) or ","


def read_csv_rows(text: str, delimiter: str) -> list[list[str]]:
    """The lines of a CSV file that hold anything, with their cells trimmed."""
    reader = csv.reader(io.StringIO(text), delimiter=delimiter,
                        skipinitialspace=True)
    rows = [[c.strip() for c in r] for r in reader]
    return [r for r in rows if any(r)]


def _is_positive(amount: str) -> bool:
    try:
        return _money_to_cents(amount) > 0
    except ImportError_:
        return False


def _is_negative(amount: str) -> bool:
    try:
        return _money_to_cents(amount) < 0
    except ImportError_:
        return False


def _is_nil(amount: str) -> bool:
    try:
        return not amount or _money_to_cents(amount) == 0
    except ImportError_:
        return False


def parse_csv(
    text: str,
    mapping: dict,
    has_header: bool = True,
    delimiter: Optional[str] = None,
    date_pref: Optional[str] = None,
    top: int = 0,
    left_out: Optional[list] = None,
) -> list[dict]:
    """Parse CSV with a column mapping: keys date, payee, amount, memo, category
    mapped to 0-based column indices. 'debit'/'credit' alternative to 'amount'.
    'fee' is a charge that comes on top of the amount; 'balance' is the bank's
    running balance, returned as "balance_cents".

    top is the line where the table starts, not counting blank lines; what is
    above it is ignored. Lines that state a balance or a total are not
    transactions: they are added to left_out, if given."""
    delimiter = delimiter or sniff_dialect(text[:2000])
    rows_raw = read_csv_rows(text, delimiter)[top:]
    if not rows_raw:
        raise ImportError_("CSV file is empty")
    if has_header:
        rows_raw = rows_raw[1:]
    out = []

    def cell(row, key):
        idx = mapping.get(key)
        if idx is None or idx < 0 or idx >= len(row):
            return ""
        return row[idx].strip()

    def not_a_transaction(row):
        if _BALANCE_LINE.match(cell(row, "payee") or cell(row, "memo")):
            return True
        try:
            _parse_date(cell(row, "date"), date_pref)
            return False
        except ImportError_:
            return (all(_is_nil(cell(row, k))
                        for k in ("amount", "debit", "credit", "fee"))
                    or any(_SUMMARY_WORDS.search(c) for c in row))

    # Some banks write debits as negative numbers. If none is positive, that
    # is the file's convention; a negative among positives is a reversal.
    debit_sign = 1
    if not any(_is_positive(cell(r, "debit")) for r in rows_raw):
        debit_sign = -1
    # Fees are a cost whichever way they are written.
    fee_sign = 1 if any(_is_negative(cell(r, "fee")) for r in rows_raw) else -1
    # Where only money in is marked, as in "150.00Cr", the rest is money out.
    marks = {cell(r, "amount")[-2:].lower() for r in rows_raw}
    unmarked_sign = -1 if "cr" in marks and "dr" not in marks else 1
    for i, row in enumerate(rows_raw):
        if not_a_transaction(row):
            if left_out is not None:
                left_out.append(row)
            continue
        try:
            def col(key):
                return cell(row, key)
            date_iso = _parse_date(col("date"), date_pref)
            amount_txt = col("amount")
            if amount_txt:
                cents = _money_to_cents(amount_txt)
                if amount_txt[-2:].lower() != "cr":
                    cents *= unmarked_sign
            else:
                debit = _money_to_cents(col("debit") or "0")
                credit = _money_to_cents(col("credit") or "0")
                cents = credit - debit_sign * debit
            cents += fee_sign * _money_to_cents(col("fee") or "0")
            parsed = {
                "date": date_iso,
                "payee": col("payee") or col("memo"),
                "memo": col("memo"),
                "amount_cents": cents,
                "category": col("category"),
                "status": "c",
            }
            if col("balance"):
                parsed["balance_cents"] = _money_to_cents(col("balance"))
            out.append(parsed)
        except ImportError_ as e:
            raise ImportError_(f"Row {i + 1}: {e}")
    return out
