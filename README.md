# Argent — V0.19.0

Argent — a personal finance manager for macOS, modelled on Microsoft Money Plus Sunset.

## What Argent does
- Accounts: checking, savings, credit card, cash, investment, asset and
  liability (create, close, delete, opening balances)
- Opens Microsoft Money files (File → Open Microsoft Money File…): `.mny` with
  or without a password, and uncompressed `.mbf` backups, into a new file
- Transaction register with running balance (Money-style Deposit/Withdrawal columns)
- Two-level categories (Income/Expenses, seeded with common defaults)
- Split transactions over several categories
- Payee memory: reuses the last category used for the same payee (auto-categorization)
- Cleared/reconciled status marks (C/R)
- Single-file SQLite database (`.money` document, money stored as integer cents)
- Monthly budget grid: Budgeted / Actual / Variance per category, editable in place,
  over-budget variance in red, "Copy Previous Month's Budgets" action
- Expense and income totals shown separately
- Category manager: add, rename, delete categories (in-use categories protected)
- Reports window (Reports → Reports…) with chart + data tabs:
  - Spending by Category: pie chart + table for a chosen month
  - Cash Flow by Month: income vs expenses bar chart per month for a chosen year
  - Net Worth Over Time: line chart for the last 6/12/24 months
  - reports of your own: period, accounts, categories and grouping, saved in
    the file; every report exports as CSV
  (transfers excluded from spending and cash flow; credit balances and loans
  subtracted in net worth)
- Import (File → Import…): QIF, OFX/QFX bank statements and CSV with:
  - live preview of parsed transactions before import
  - CSV column-mapping guessed from the names or the contents, header on/off,
    debit/credit columns, and a check against the bank's running balance
  - QIF categories matched to your category tree; OFX DEBIT amounts normalised
  - duplicate detection (same date/payee/amount, or same transfer, skipped on
    re-import; identical rows within one file are kept)
  - QIF split transactions, and QIF files that cover several accounts
  - tolerant money parsing: `-1,234.56`, `34,50`, `R 1 500,25`, `+12.5`
  - cleared status on imported transactions
- Investing (Investing → Portfolio…):
  - investment accounts alongside banking accounts
  - buy / sell / dividend recording with fees; cash impact reflected in the register
  - holdings with cost basis (weighted average, or first in first out), market value, unrealized and realized
    gain/loss, and dividend totals
  - price update: single manual price or a prices CSV (symbol,date,price)
  - price history chart per security
  - automatic database migration from V0.4 files (new columns + account type)
- Account reconciliation (Account → Reconcile Account…): check off the
  transactions that appear on your bank statement; the difference vs the
  statement's ending balance shows live; finishing marks them reconciled (R)
- Transfers: pick "Transfer to <account>" in the entry form and Add creates
  linked transactions in both accounts (excluded from spending/cash flow)
- Bills & Deposits (Bills → Bills & Deposits…): recurring items, from
  daily to every other year, once, or until an end date; amounts that vary, with an
  estimate from past payments; automatic entry; transfers; editing;
  due dates, a 45-day upcoming view that keeps missed items as overdue, Pay Now (posts to the account with the
  bill's category), skip or delete; day-of-month clamped for short months
- Loans (Loans → Loans…):
  - loan creation: principal, annual rate, term, first payment date
  - remaining amortization schedule: payment, interest/principal split,
    running balance
  - payment recording with interest-first split; extra toward principal
    shortens the loan
  - editing the terms; what is owed counts in net worth
  - payments post to a linked account as withdrawals (or track standalone)
  - summary: balance, monthly payment, payments made/remaining,
    interest paid and still to come

## Install the Mac app

Every pull request and version tag builds a disk image for Apple silicon and
one for Intel Macs (Actions → mac-app → Artifacts). Pushing a tag such as
`v0.18.0` also puts both in a draft release. The app needs macOS 12 or later
and nothing else. It is not signed with an Apple developer certificate, so the
first start needs an extra step, which the disk image explains.

## Run from source

```bash
pip3 install PySide6
cd argent            # the repository root (the package is argent/)
python3 -m argent ~/Documents/argent.money
```

The database file is created automatically on first run. Without a file name,
Argent opens the last file used. Existing V0.1 databases
are migrated automatically (the budgets table is added on open).

## Layout
```
argent/
  __main__.py            entry point
  core/db.py             schema, connection, category seeding
  core/files.py          opening checks, permissions, automatic backups, restore
  core/jet.py            reads the tables of a Microsoft Money file
  core/money_import.py   turns them into an Argent file
  core/undo.py           undo by snapshot
  ui/session.py          the running app: open file, lock, errors
  ui/help_window.py      the manual inside the app
  core/repository.py     account/transaction/payee operations
  core/budgets.py        monthly budgets, actuals, variance
  ui/register_model.py   Qt table model for the register
  ui/main_window.py      main window: account tree, register, entry form
  ui/budget_window.py    budget grid window (Money-style variance view)
  ui/categories_dialog.py category manager
  core/reports.py       spending, cash flow, net worth queries
  ui/reports_window.py  reports window with QtCharts visualisations
  core/importers.py     QIF / OFX / CSV parsers
  core/csv_layout.py    finds the table and its columns in a bank's CSV
  ui/import_dialog.py   import dialog with preview and CSV column mapping
  core/investments.py   securities, prices, holdings with avg cost basis
  ui/portfolio_window.py portfolio window: holdings, trades, price history
  core/loans.py         amortization, payment recording and posting
  ui/loans_window.py    loans window: list, schedule, payment recording
  core/bills.py         recurring bills/deposits, due dates, posting
  ui/bills_window.py    bills & deposits window
  ui/reconcile_dialog.py account reconciliation
```

## Screenshots

Generated from a seeded demo database with PySide6 running offscreen
(`QT_QPA_PLATFORM=offscreen`); the database itself is not committed.

| | |
|---|---|
| [![Main window](screenshots/01-main-window.png)](screenshots/01-main-window.png) | [![Budget](screenshots/02-budget.png)](screenshots/02-budget.png) |
| [![Spending by category](screenshots/03-spending-by-category.png)](screenshots/03-spending-by-category.png) | [![Cash flow](screenshots/04-cash-flow.png)](screenshots/04-cash-flow.png) |
| [![Net worth](screenshots/05-net-worth.png)](screenshots/05-net-worth.png) | [![Portfolio](screenshots/06-portfolio.png)](screenshots/06-portfolio.png) |
| [![Bills](screenshots/07-bills.png)](screenshots/07-bills.png) | [![Loans](screenshots/08-loans.png)](screenshots/08-loans.png) |
| [![Reconcile](screenshots/09-reconcile.png)](screenshots/09-reconcile.png) | [![Categories](screenshots/10-categories.png)](screenshots/10-categories.png) |

## Roadmap import: QIF, OFX, CSV with column mapping
- V0.5 investing: portfolio, holdings, price history
- V0.6 loans: amortization, payment posting

## User manual

A full user manual — including a hands-on tutorial that walks through every
feature — lives in [`manuals/argent-user-manual.md`](manuals/argent-user-manual.md).

## Testing

Run the full harness (core unit tests + compile check of every source file):

    python3 run_tests.py

- `--core` runs only the stdlib unit tests under `tests/` (no Qt needed).
- `--ui` byte-compiles all sources, catching syntax errors even without PySide6 installed.
- V0.19.0 the features of Money that were missing. Opens Microsoft Money files
  directly, passwords included (`core/jet.py`, `core/money_import.py`). Bills
  of every frequency Money has, once or until a date, with amounts that vary,
  automatic entry, transfers and editing. Splitting transactions by hand.
  Share gains by weighted average cost (as before) or first in, first out.
  Editing loans, and **net worth now subtracts what is owed on them**. Reports
  of your own, and CSV export. Cash, asset and liability accounts, and closing
  accounts. Files opened by this version cannot be opened by V0.18 any more.
  Tests in tests/test_v19.py, test_ui_v19.py and test_money_import.py.
- V0.18.0 release readiness. Automatic backups: at the first opening of each
  day and whenever Argent closes, with File → Restore from Backup…. Edit →
  Undo for the last ten changes. Damaged, foreign, locked, missing and
  newer-version files are explained, with a way back, instead of ending in a
  traceback; a lost file is never silently replaced by an empty one. Data
  files and backups are readable by their owner only. Two copies of Argent
  cannot open one file. File → New File… and Open…, the last file reopens,
  the manual is in the Help menu, and unexpected errors are shown and logged.
  Statements in the older Windows encoding import correctly. CSV files from
  FNB, Absa, Standard Bank and Nedbank are read as those banks lay them out:
  account details above the table, no column names, dates such as `20260105`
  and `05Jan2026`, balance lines; amounts are compared with the bank's running
  balance (`core/csv_layout.py`, tests/test_bank_formats.py). The Mac app is
  built and tested on macOS by GitHub Actions (`packaging/`).
- V0.17.0 codebase-review fixes. The test harness imports the renamed package
  again (the whole suite failed to load since V0.16.0). Data loss: copying an
  empty month no longer wipes the current budget; re-imported QIF transfers
  are recognised; a backup onto the open file is refused (it used to hang);
  the pre-V0.5 migration is atomic, and files it left without accounts are
  repaired on open. Imports: negative debit columns, multi-account QIF files,
  QIF splits, identical rows in one file, non-breaking spaces, two-digit years
  before 2000, OFX entities; price CSVs read dates as day/month by default
  and reject ambiguous decimal commas. Figures: refunds reduce spending and
  cash flow; the category manager shows all levels; parent-category budgets
  stay visible; the loan schedule no longer doubles the last payment; missed
  bills stay listed as overdue; unit prices keep fractions of a cent; trades
  and loan payments have a date. Checks: duplicate top-level categories,
  blank or unreadable statement balances, negative extra principal and
  deleting a buy whose units were sold are refused; deleting one side of a
  transfer explains the consequence. Regression tests in tests/test_v17.py.
- V0.16.0: the app is Argent everywhere, including on disk. The Python package
  is renamed `moneyclone` → `argent` (imports, entry point, tests); launch with
  `python3 -m argent`. Documentation refers to the app as Argent throughout.
- V0.15.2: a loan payment larger than the exact payoff amount is now capped at
  interest + outstanding balance. Previously the
  full entered amount was debited from the linked account while the loan only
  absorbed the payoff, silently swallowing the excess. Regression test added.
- V0.15.1: a QIF `L[Account]` marker naming an account that does not exist (or
  the imported account itself) now aborts the import with a clear error instead
  of silently becoming a plain transaction; the import dialog shows the error
  instead of crashing. Two regression tests added.
- V0.15 data-integrity pass: money parsing now uses `Decimal` (correct half-up
  rounding, no `OverflowError` on `inf`/huge exponents); integer cents are
  validated at every write boundary; transaction/price imports are atomic and
  QIF `L[Account]` transfers become linked transfers; OFX rejects impossible
  dates; bill posting requires an active bill's actual due date and cannot post
  twice; budget month queries validate `YYYY-MM`; loan APIs reject missing ids
  and honour `from_payment`; `set_status` validates its value. UI: the transfer
  direction selector now reverses the legs (and relabels the combo), category
  deletion guards budget/split history, negative single prices warn instead of
  crashing, and gain/loss colouring checks each column's own sign. Added 15
  regression tests.
- V0.14 offscreen-Qt fixes: budget cells no longer strip commas before parsing
  (typing `R150,00` used to persist R15,000.00 — 100x too much); the reconcile
  dialog blocks `itemChanged` while loading rows and guards missing checkbox
  items, so multi-row reconciliations no longer throw in Qt slots. Both have
  permanent regression tests in `tests/test_ui_smoke.py`.
- V0.13: portability + CI. The flag-rejection test now derives the repo root
  from __file__ (was a hardcoded path — the suite was red on a clean
  checkout). GitHub Actions workflow runs the whole harness on every push,
  with PySide6 installed and QT_QPA_PLATFORM=offscreen. New
  tests/test_ui_smoke.py: offscreen Qt smoke tests that construct every
  window and dialog and exercise form entry (skips where PySide6 is
  absent, runs in CI). Negative net-worth chart axis fixed (portfolio's
  logic adopted). Prices CSV: only genuine header rows are skipped — a
  malformed first data row is now an error. Trade failure cleanup only
  deletes a security created by the failed attempt. add_root handles
  duplicate names.
- V0.12 second-review fixes: chart Y axes get explicit data-derived ranges
  (previously the default 0-10 could clip values); budget edits update the
  model in place instead of a mid-commit reload; failed trades no longer
  leave orphan securities (validated first, cleaned up on failure); prices
  CSV read is inside the error handler and a standard header row is skipped;
  bad price rows now raise ValueError (previously an uncaught ImportError_);
  Pay Selected continues past failures; import has a Skip-duplicates toggle
  and uses csv.reader for the header preview; register rows can be edited
  (right-click > Edit Transaction…); account deletion is now a tested
  repository method used by both UI and tests; category add/rename handle
  duplicate names gracefully; invalid account types get their own message;
  net-worth series uses real month-end dates; run_tests.py rejects unknown
  flags; pyproject.toml added (pip-installable, `argent` entry point).
- V0.11 external-review fixes: strict ISO date validation at the persistence
  boundary (date.fromisoformat surprises like 20260115 and 2026-W03-1 are
  rejected; transfers, trades, loan payments and price records now validate
  dates too); zero/negative-unit and oversell trades rejected; both line
  charts fixed (QLineSeries.append was given a string — TypeError);
  duplicate account names and in-use category deletions show warnings
  instead of crashing; bills post at their due date; account deletion warns
  about detached loans/bills; Account > Clear Reconciliation undoes a
  reconciliation; net worth now includes archived accounts consistently
  with the history chart; File > Save Backup Copy snapshots the open file;
  test harness refuses to report success on zero tests and --core --ui now
  errors; UI phase honestly labelled COMPILE (it never ran UI code);
  known-defect tests renamed test_known_limitation_*; MIT LICENSE added.
- V0.10 edge-testing pass: 46 edge tests added (tests/test_edge.py) covering
  adversarial amounts, invalid dates, missing QIF fields, overselling shares,
  overpayment, zero/one-payment loans, bill edge cases, empty portfolios,
  inverted date ranges, duplicate account names, self-copy budgets.
  Two more bugs found: invalid ISO dates (2026-13-01) passed the date parser;
  copy-budget onto the same month wiped the budgets. Manual amount entry in
  every UI field now uses the SA-aware money parser (12,50 = R12.50).
- V0.9 fixes: delete-transaction (right-click in register) now unlinks the surviving transfer leg; reconcile dialog reads amounts from data not display text (zero-amount rows crashed); negative amount styles "-R 25.00", "(1,234.56)", "1,234.56-" parse; cancelling the loan extra-principal prompt aborts the payment; FK enforcement covered by a test.
- V0.8 adds a permanent regression suite covering all bugs found in earlier
  review passes (register layout, account deletion FKs, net worth with
  securities, payee memory, cash-flow/uncategorized, invalid dates, QIF
  `!Account`/cleared marks) plus the new fixes (reconcile-from-last-statement
  balance, transfer-pair cleanup on account delete, bill skip, ZAR parsing,
  amortization dust).
