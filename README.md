# Money Clone — V0.2 (Budgets)

A Python clone of Microsoft Money Plus Sunset for macOS.

## What V0.2 does
- Accounts: checking, savings, credit card (create/delete, opening balances)
- Transaction register with running balance (Money-style Deposit/Withdrawal columns)
- Two-level categories (Income/Expenses, seeded with common defaults)
- Payee memory: reuses the last category used for the same payee (auto-categorization)
- Cleared/reconciled status marks (C/R)
- Single-file SQLite database (`.money` document, money stored as integer cents)
- Monthly budget grid: Budgeted / Actual / Variance per category, editable in place,
  over-budget variance in red, "Copy Previous Month's Budgets" action
- Expense and income totals shown separately
- Category manager: add, rename, delete categories (in-use categories protected)

## Run it (macOS)

```bash
pip3 install PySide6
cd money-clone
python3 -m moneyclone ~/Documents/money.money
```

The database file is created automatically on first run; existing V0.1 databases
are migrated automatically (the budgets table is added on open).

## Layout
```
moneyclone/
  __main__.py            entry point
  core/db.py             schema, connection, category seeding
  core/repository.py     account/transaction/payee operations
  core/budgets.py        monthly budgets, actuals, variance
  ui/register_model.py   Qt table model for the register
  ui/main_window.py      main window: account tree, register, entry form
  ui/budget_window.py    budget grid window (Money-style variance view)
  ui/categories_dialog.py category manager
```

## Roadmap
- V0.3 reports and charts (QtCharts)
- V0.4 import: QIF, OFX, CSV with column mapping
- V0.5 investing: portfolio, holdings, price history
- V0.6 loans: amortization, payment posting
