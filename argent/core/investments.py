"""Investment operations: securities, prices, holdings with cost basis,
portfolio valuation and price history."""

from __future__ import annotations

import math
import sqlite3
from typing import Optional

from .db import get_setting, set_setting
from .validate import check_iso_date, check_cents, check_price

_EPS = 1e-9  # units are floats

# How the cost of sold units is worked out. Microsoft Money used first in,
# first out for shares and average cost for mutual funds.
GAIN_METHODS = {
    "average": "Weighted average cost",
    "fifo": "First in, first out",
}


def lowest_units(conn: sqlite3.Connection, account_id: int, security_id: int,
                 from_date: str = "", exclude_tx: Optional[int] = None) -> float:
    """The smallest holding at any point from the end of from_date onwards
    (default: over all time), optionally as if one trade did not exist."""
    running = 0.0
    before, after = 0.0, []
    for row in conn.execute(
        """SELECT id, date, units FROM transactions
           WHERE account_id = ? AND security_id = ?
             AND tx_kind IN ('buy', 'sell')
           ORDER BY date, id""", (account_id, security_id)):
        if row["id"] == exclude_tx:
            continue
        running += row["units"]
        if row["date"] <= from_date:
            before = running
        else:
            after.append(running)
    return min([before, *after])


def _take_oldest(lots: list[list[float]], units: float) -> float:
    """Remove units from the oldest lots and return what they cost."""
    cost = 0.0
    while units > _EPS and lots:
        held, paid = lots[0]
        if held <= units + _EPS:
            cost += paid
            units -= held
            lots.pop(0)
        else:
            part = paid * units / held
            cost += part
            lots[0] = [held - units, paid - part]
            units = 0
    return cost


class Investments:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    # ---- Securities --------------------------------------------------------

    def add_security(self, symbol: str, name: str = "", commit: bool = True) -> int:
        symbol = symbol.strip().upper()
        if not symbol:
            raise ValueError("security symbol required")
        row = self.conn.execute(
            "SELECT id FROM securities WHERE symbol = ?", (symbol,)
        ).fetchone()
        if row:
            return row["id"]
        cur = self.conn.execute(
            "INSERT INTO securities (symbol, name) VALUES (?, ?)",
            (symbol, name.strip()),
        )
        if commit:
            self.conn.commit()
        return cur.lastrowid

    def securities(self) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM securities ORDER BY symbol"
        ).fetchall()

    # ---- Prices -------------------------------------------------------------

    def record_price(self, security_id: int, date_iso: str, price_cents: int | float,
                     commit: bool = True) -> None:
        check_iso_date(date_iso, "price date")
        check_price(price_cents)
        self.conn.execute(
            """INSERT INTO prices (security_id, date, price_cents)
               VALUES (?, ?, ?)
               ON CONFLICT (security_id, date)
               DO UPDATE SET price_cents = excluded.price_cents""",
            (security_id, date_iso, price_cents),
        )
        if commit:
            self.conn.commit()

    def latest_price(self, security_id: int) -> Optional[int | float]:
        row = self.conn.execute(
            "SELECT price_cents FROM prices WHERE security_id = ? "
            "ORDER BY date DESC LIMIT 1",
            (security_id,),
        ).fetchone()
        return row["price_cents"] if row else None

    def price_history(self, security_id: int, limit: int = 90) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT date, price_cents FROM prices WHERE security_id = ? "
            "ORDER BY date DESC LIMIT ?",
            (security_id, limit),
        ).fetchall()

    def import_prices_csv(self, text: str, date_pref: str = "dmy") -> dict:
        """CSV columns: symbol,date,price (date optional, defaults to today).
        Prices in any of the importer's money formats. date_pref ('dmy' or
        'mdy') decides dates like 03/04/2026, as in the statement importer."""
        from .importers import _price_to_cents, _parse_date, ImportError_
        import csv
        import datetime
        import re
        today = datetime.date.today().isoformat()

        def _is_date(s: str) -> bool:
            try:
                _parse_date(s, date_pref)
                return True
            except Exception:
                return False

        updated = 0
        # a decimal comma only fits in a semicolon/tab file or in quotes, so
        # either separator wins over the comma wherever it appears
        delimiter = next((d for d in (";", "\t") if d in text), ",")
        lines = [row for row in csv.reader(text.splitlines(), delimiter=delimiter,
                                           skipinitialspace=True)
                 if any(p.strip() for p in row)]
        # One transaction for the whole file: a bad row must not leave earlier
        # prices — or securities created for them — behind.
        with self.conn:
            for i, line in enumerate(lines):
                parts = [p.strip() for p in line]
                if len(parts) < 2:
                    raise ValueError(f"Price row {i + 1}: expected symbol,price[,date]")
                symbol = parts[0].upper()
                if _is_date(parts[1]):
                    # symbol,date,price order
                    if len(parts) < 3:
                        raise ValueError(f"Price row {i + 1}: date given but no price")
                    date_txt, price_txt = parts[1], parts[2]
                    if (delimiter == "," and len(parts) > 3
                            and re.fullmatch(r"\d{1,2}", parts[3])):
                        # "ABC,2026-01-01,12,50" would be stored as 12.00
                        raise ValueError(
                            f"Price row {i + 1}: is the price {parts[2]} or "
                            f"{parts[2]},{parts[3]}? Quote decimal commas or "
                            "separate the columns with semicolons.")
                else:
                    # symbol,price,date order (date optional)
                    price_txt = parts[1]
                    date_txt = parts[2] if len(parts) > 2 else ""
                try:
                    price = _price_to_cents(price_txt)
                    date_iso = _parse_date(date_txt, date_pref) if date_txt else today
                except (ImportError_, OverflowError) as e:
                    header_words = {"symbol", "price", "date", "close", "value",
                                    "name", "open", "high", "low"}
                    if (i == 0 and updated == 0
                            and any(p.lower() in header_words for p in parts)):
                        # a genuine "symbol,price,date"-style header row — skip it
                        continue
                    # anything else (including a malformed first data row)
                    # is an error, not a header
                    raise ValueError(f"Price row {i + 1}: {e}") from e
                sec_id = self.add_security(symbol, commit=False)
                self.record_price(sec_id, date_iso, price, commit=False)
                updated += 1
        return {"updated": updated}

    def delete_security_if_unused(self, security_id: int) -> bool:
        """Remove a security that has no transactions and no prices (used to
        clean up a security created by a trade that then failed validation)."""
        txs = self.conn.execute(
            "SELECT COUNT(*) AS n FROM transactions WHERE security_id = ?",
            (security_id,)).fetchone()["n"]
        prices = self.conn.execute(
            "SELECT COUNT(*) AS n FROM prices WHERE security_id = ?",
            (security_id,)).fetchone()["n"]
        if txs or prices:
            return False
        self.conn.execute("DELETE FROM securities WHERE id = ?", (security_id,))
        self.conn.commit()
        return True

    # ---- Transactions ---------------------------------------------------------

    def _check_trade(self, account_id: int, security_id: int, date_iso: str,
                     units: float, price_cents_per_unit: int | float,
                     fee_cents: int) -> None:
        check_iso_date(date_iso, "trade date")
        check_price(price_cents_per_unit, positive=True)
        check_cents(fee_cents, "fee")
        if fee_cents < 0:
            raise ValueError("fee cannot be negative")
        if not math.isfinite(units) or units <= 0:
            raise ValueError("units must be a positive number")

    def buy(self, account_id: int, security_id: int, date_iso: str,
            units: float, price_cents_per_unit: int | float, fee_cents: int = 0,
            memo: str = "") -> int:
        """Record a buy: cash out = units*price + fee (amount_cents negative)."""
        self._check_trade(account_id, security_id, date_iso, units,
                          price_cents_per_unit, fee_cents)
        total = int(round(units * price_cents_per_unit)) + fee_cents
        return self._invest_tx(account_id, security_id, date_iso, abs(units),
                               "buy", -total, memo)

    def sell(self, account_id: int, security_id: int, date_iso: str,
             units: float, price_cents_per_unit: int | float, fee_cents: int = 0,
             memo: str = "") -> int:
        self._check_trade(account_id, security_id, date_iso, units,
                          price_cents_per_unit, fee_cents)
        # a backdated sale needs the units on its own date, and must not take
        # units that a later sale already used
        held = lowest_units(self.conn, account_id, security_id, date_iso)
        if units > held + _EPS:
            raise ValueError(
                f"cannot sell {units} units: only {max(held, 0):g} "
                f"held in this account on {date_iso}")
        total = int(round(units * price_cents_per_unit)) - fee_cents
        return self._invest_tx(account_id, security_id, date_iso, -abs(units),
                               "sell", total, memo)

    def dividend(self, account_id: int, security_id: int, date_iso: str,
                 amount_cents: int, memo: str = "") -> int:
        check_iso_date(date_iso, "dividend date")
        check_cents(amount_cents, "dividend amount", positive=True)
        return self._invest_tx(account_id, security_id, date_iso, 0.0,
                                "dividend", abs(amount_cents), memo)

    def _invest_tx(self, account_id, security_id, date_iso, units, kind,
                   amount_cents, memo) -> int:
        cur = self.conn.execute(
            """INSERT INTO transactions
               (account_id, date, payee_text, memo, status, amount_cents,
                security_id, units, tx_kind)
               VALUES (?, ?, '', ?, 'c', ?, ?, ?, ?)""",
            (account_id, date_iso, memo, amount_cents, security_id, units, kind),
        )
        self.conn.commit()
        return cur.lastrowid

    # ---- Holdings -------------------------------------------------------------

    def gain_method(self) -> str:
        """The file's choice from GAIN_METHODS."""
        return get_setting(self.conn, "gain_method", "average")

    def set_gain_method(self, method: str) -> None:
        if method not in GAIN_METHODS:
            raise ValueError(f"unknown gain method: {method!r}")
        set_setting(self.conn, "gain_method", method)

    def holdings(self, account_id: Optional[int] = None) -> list[dict]:
        """Open positions with cost basis, market value and gain/loss, by the
        file's gain method."""
        fifo = self.gain_method() == "fifo"
        sql = """SELECT t.account_id, t.security_id, s.symbol, s.name, t.date,
                        t.units, t.tx_kind, t.amount_cents, t.basis_cents
                 FROM transactions t
                 JOIN securities s ON t.security_id = s.id
                 WHERE t.security_id IS NOT NULL"""
        params: tuple = ()
        if account_id is not None:
            sql += " AND t.account_id = ?"
            params = (account_id,)
        sql += " ORDER BY t.date, t.id"
        positions: dict[int, dict] = {}
        # first in, first out: [units, cost] of each buy not sold yet, oldest
        # first. A sale can only use units of its own account.
        lots: dict[tuple[int, int], list[list[float]]] = {}
        for row in self.conn.execute(sql, params):
            p = positions.setdefault(row["security_id"], {
                "security_id": row["security_id"],
                "symbol": row["symbol"],
                "name": row["name"],
                "units": 0.0,
                "cost": 0,          # total cost basis in cents
                "realized": 0,      # realized gain/loss in cents
                "income": 0,        # dividends in cents
            })
            kind, units, amount = row["tx_kind"], row["units"] or 0.0, row["amount_cents"]
            basis = row["basis_cents"]
            queue = lots.setdefault((row["account_id"], row["security_id"]), [])
            if kind == "buy":
                cost = -amount if basis is None else basis
                p["units"] += units
                p["cost"] += cost
                queue.append([units, cost])
            elif kind == "sell":
                units_sold = abs(units)
                if p["units"] > 0:
                    if fifo:
                        sold_cost = _take_oldest(queue, units_sold)
                    else:
                        sold_cost = p["cost"] / p["units"] * units_sold
                    p["cost"] -= sold_cost
                    # units moved out without cash are not a sale
                    if basis is None:
                        p["realized"] += amount - sold_cost
                p["units"] -= units_sold
            elif kind == "dividend":
                p["income"] += amount
        out = []
        for p in positions.values():
            if abs(p["units"]) < 1e-9 and p["realized"] == 0 and p["income"] == 0:
                continue
            price = self.latest_price(p["security_id"])
            mv = int(round(p["units"] * price)) if price is not None else None
            p["last_price"] = price
            p["market_value"] = mv
            p["unrealized"] = (mv - p["cost"]) if (mv is not None and p["units"] > 0) else 0
            out.append(p)
        out.sort(key=lambda x: x["symbol"])
        return out

    def portfolio_total(self, account_id: Optional[int] = None) -> dict:
        mv = cost = unrealized = realized = income = 0
        priced = False
        for h in self.holdings(account_id):
            if h["market_value"] is not None:
                mv += h["market_value"]
                priced = True
            cost += h["cost"]
            unrealized += h["unrealized"]
            realized += h["realized"]
            income += h["income"]
        return {"market_value": mv, "cost": cost, "unrealized": unrealized,
                "realized": realized, "income": income, "priced": priced}
