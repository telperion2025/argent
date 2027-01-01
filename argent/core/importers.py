# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Statement importers: QIF, OFX and CSV.

Each parser returns a list of dicts:
    {"date": "YYYY-MM-DD", "payee": str, "amount_cents": int (signed),
     "memo": str, "category": str (QIF only, may be ""), "status": "n"|"c"}
"""

from __future__ import annotations

import csv
import io
import re
from datetime import date as _date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Optional


class ImportError_(Exception):
    pass


def _money_to_cents(value: str) -> int:
    """Parse a money string into cents. Handles 'R 25.00', '-1,234.56',
    '-R 25.00', '(1,234.56)' and '1,234.56-' (negative styles), European
    '34,50' (decimal comma) and mixed '1.234,56'."""
    s = value.strip()
    neg = (s.startswith("-") or s.startswith("(")
           or s.endswith("-") or s.endswith(")"))
    v = s.lstrip("-(").rstrip("-)").strip()
    v = v.replace("ZAR", "").replace("R", "")  # ZAR first: R alone eats the ZA
    v = v.replace(" ", "").replace("$", "").lstrip("+")
    if "," in v and "." in v:
        # both separators: the last one is the decimal point
        if v.rfind(",") > v.rfind("."):
            v = v.replace(".", "").replace(",", ".")
        else:
            v = v.replace(",", "")
    elif "," in v:
        # comma only: decimal comma if one or two digits follow the last comma
        tail = v.rsplit(",", 1)[1]
        if len(tail) <= 2:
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
    try:
        cents = int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except (InvalidOperation, OverflowError, ValueError):
        raise ImportError_(f"Cannot parse amount: {value!r}")
    return -cents if neg else cents


def _parse_date(raw: str, prefer: Optional[str] = None) -> str:
    """Parse a date in common QIF/CSV formats into ISO. prefer: 'dmy' or 'mdy'."""
    raw = raw.strip().strip("'")
    m = re.match(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$", raw)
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
            y += 2000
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

def parse_qif(text: str, date_pref: Optional[str] = None) -> list[dict]:
    """Parse a QIF file body (bank transactions). Only !Type:Bank lines supported."""
    rows = []
    current: dict = {}
    in_account_section = False
    for line in text.splitlines():
        line = line.rstrip("\n")
        if not line.strip():
            continue
        if line.startswith("^"):
            if in_account_section:
                continue
            if current.get("amount_cents") is not None and current.get("date"):
                rows.append(current)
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
            # L description, / balances, $ balance) are account metadata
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
            # QIF category may be "Parent:Child" or "[Account]" for transfers
            if value.startswith("["):
                current["transfer"] = value.strip("[]")
            else:
                current["category"] = re.sub(r"\s*:\s*", " : ", value)
        elif code == "C":
            v = value.upper()
            if v.startswith(("X", "*", "C")):
                current["status"] = "c"
            elif v.startswith("R"):
                current["status"] = "r"
    if current.get("amount_cents") is not None and current.get("date"):
        rows.append(current)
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
            return m.group(1).strip() if m else ""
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

def sniff_dialect(sample: str) -> str:
    counts = {d: sample.count(d) for d in (",", ";", "\t", "|")}
    return max(counts, key=counts.get) or ","


def parse_csv(
    text: str,
    mapping: dict,
    has_header: bool = True,
    delimiter: Optional[str] = None,
    date_pref: Optional[str] = None,
) -> list[dict]:
    """Parse CSV with a column mapping: keys date, payee, amount, memo, category
    mapped to 0-based column indices. 'debit'/'credit' alternative to 'amount'."""
    delimiter = delimiter or sniff_dialect(text[:2000])
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows_raw = [r for r in reader if any(c.strip() for c in r)]
    if not rows_raw:
        raise ImportError_("CSV file is empty")
    if has_header:
        rows_raw = rows_raw[1:]
    out = []
    for i, row in enumerate(rows_raw):
        try:
            def col(key):
                idx = mapping.get(key)
                if idx is None or idx < 0 or idx >= len(row):
                    return ""
                return row[idx].strip()
            date_iso = _parse_date(col("date"), date_pref)
            amount_txt = col("amount")
            if amount_txt:
                cents = _money_to_cents(amount_txt)
            else:
                debit = _money_to_cents(col("debit") or "0")
                credit = _money_to_cents(col("credit") or "0")
                cents = credit - debit
            out.append({
                "date": date_iso,
                "payee": col("payee"),
                "memo": col("memo"),
                "amount_cents": cents,
                "category": col("category"),
                "status": "c",
            })
        except ImportError_ as e:
            raise ImportError_(f"Row {i + 1}: {e}")
    return out
