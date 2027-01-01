# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Investment operations: securities, prices, holdings with average cost basis,
portfolio valuation and price history."""

from __future__ import annotations

import sqlite3
from typing import Optional

from .validate import check_iso_date, check_cents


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

    def record_price(self, security_id: int, date_iso: str, price_cents: int,
                     commit: bool = True) -> None:
        check_iso_date(date_iso, "price date")
        check_cents(price_cents, "price")
        if price_cents < 0:
            raise ValueError("price cannot be negative")
        self.conn.execute(
            """INSERT INTO prices (security_id, date, price_cents)
               VALUES (?, ?, ?)
               ON CONFLICT (security_id, date)
               DO UPDATE SET price_cents = excluded.price_cents""",
            (security_id, date_iso, price_cents),
        )
        if commit:
            self.conn.commit()

    def latest_price(self, security_id: int) -> Optional[int]:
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

    def import_prices_csv(self, text: str) -> dict:
        """CSV columns: symbol,date,price (date optional, defaults to today).
        Prices in any of the importer's money formats."""
        from .importers import _money_to_cents, _parse_date, ImportError_
        import datetime
        today = datetime.date.today().isoformat()

        def _is_date(s: str) -> bool:
            try:
                _parse_date(s)
                return True
            except Exception:
                return False

        updated = 0
        lines = [l for l in text.splitlines() if l.strip()]
        # One transaction for the whole file: a bad row must not leave earlier
        # prices — or securities created for them — behind.
        with self.conn:
            for i, line in enumerate(lines):
                parts = [p.strip() for p in line.split(",")]
                if len(parts) < 2:
                    raise ValueError(f"Price row {i + 1}: expected symbol,price[,date]")
                symbol = parts[0].upper()
                if _is_date(parts[1]):
                    # symbol,date,price order
                    if len(parts) < 3:
                        raise ValueError(f"Price row {i + 1}: date given but no price")
                    date_txt, price_txt = parts[1], parts[2]
                else:
                    # symbol,price,date order (date optional)
                    price_txt = parts[1]
                    date_txt = parts[2] if len(parts) > 2 else ""
                try:
                    price = _money_to_cents(price_txt)
                    date_iso = _parse_date(date_txt) if date_txt else today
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
                     units: float, price_cents_per_unit: int, fee_cents: int) -> None:
        check_iso_date(date_iso, "trade date")
        check_cents(price_cents_per_unit, "price", positive=True)
        check_cents(fee_cents, "fee")
        if fee_cents < 0:
            raise ValueError("fee cannot be negative")
        if units <= 0:
            raise ValueError("units must be positive")

    def buy(self, account_id: int, security_id: int, date_iso: str,
            units: float, price_cents_per_unit: int, fee_cents: int = 0,
            memo: str = "") -> int:
        """Record a buy: cash out = units*price + fee (amount_cents negative)."""
        self._check_trade(account_id, security_id, date_iso, units,
                          price_cents_per_unit, fee_cents)
        total = int(round(units * price_cents_per_unit)) + fee_cents
        return self._invest_tx(account_id, security_id, date_iso, abs(units),
                               "buy", -total, memo)

    def sell(self, account_id: int, security_id: int, date_iso: str,
             units: float, price_cents_per_unit: int, fee_cents: int = 0,
             memo: str = "") -> int:
        self._check_trade(account_id, security_id, date_iso, units,
                          price_cents_per_unit, fee_cents)
        held = self.conn.execute(
            """SELECT COALESCE(SUM(units), 0) AS u FROM transactions
               WHERE account_id = ? AND security_id = ?
                 AND tx_kind IN ('buy', 'sell')""",
            (account_id, security_id),
        ).fetchone()["u"]
        if units > held + 1e-9:
            raise ValueError(
                f"cannot sell {units} units: only {held:g} held in this account")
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

    def holdings(self, account_id: Optional[int] = None) -> list[dict]:
        """Open positions with average cost basis, market value and gain/loss."""
        sql = """SELECT t.security_id, s.symbol, s.name, t.date, t.units,
                        t.tx_kind, t.amount_cents
                 FROM transactions t
                 JOIN securities s ON t.security_id = s.id
                 WHERE t.security_id IS NOT NULL"""
        params: tuple = ()
        if account_id is not None:
            sql += " AND t.account_id = ?"
            params = (account_id,)
        sql += " ORDER BY t.date, t.id"
        positions: dict[int, dict] = {}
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
            if kind == "buy":
                p["units"] += units
                p["cost"] += -amount
            elif kind == "sell":
                units_sold = abs(units)
                if p["units"] > 0:
                    avg = p["cost"] / p["units"]
                    sold_cost = avg * units_sold
                    p["cost"] -= sold_cost
                    p["realized"] += amount - sold_cost  # proceeds minus allocated cost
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
