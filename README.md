# Money Clone — V0.1 (Register Core)

A Python clone of Microsoft Money Plus Sunset for macOS.

## What V0.1 does
- Accounts: checking, savings, credit card (create/delete, opening balances)
- Transaction register with running balance (Money-style Deposit/Withdrawal columns)
- Two-level categories (Income/Expenses, seeded with common defaults)
- Payee memory: reuses the last category used for the same payee (auto-categorization)
- Cleared/reconciled status marks (C/R)
- Single-file SQLite database (`.money` document, money stored as integer cents)

## Run it (macOS)

```bash
pip3 install PySide6
cd money-clone
python3 -m moneyclone ~/Documents/money.money
```

The database file is created automatically on first run.

## Layout
```
moneyclone/
  __main__.py            entry point
  core/db.py             schema, connection, category seeding
  core/repository.py     account/transaction/payee operations
  ui/register_model.py   Qt table model for the register
  ui/main_window.py      main window: account tree, register, entry form
```

## Roadmap
- V0.2 categories + budgets (variance views)
- V0.3 reports and charts (QtCharts)
- V0.4 import: QIF, OFX, CSV with column mapping
- V0.5 investing: portfolio, holdings, price history
- V0.6 loans: amortization, payment posting
