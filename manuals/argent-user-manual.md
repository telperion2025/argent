# Argent — User Manual

*Argent is a personal finance manager for macOS, modelled on Microsoft Money
Plus Sunset. This manual covers everything the app can do, ending with a
hands-on tutorial that takes you from an empty file to a fully set-up,
reconciled, budgeted money file.*

---

## Contents

1. [Starting Argent](#1-starting-argent)
2. [The main window](#2-the-main-window)
3. [Accounts](#3-accounts)
4. [Transactions and the register](#4-transactions-and-the-register)
5. [Transfers between accounts](#5-transfers-between-accounts)
6. [Categories and payees](#6-categories-and-payees)
7. [Reconciliation](#7-reconciliation)
8. [Importing bank statements](#8-importing-bank-statements)
9. [Budgets](#9-budgets)
10. [Bills and deposits](#10-bills-and-deposits)
11. [Loans](#11-loans)
12. [Investments](#12-investments)
13. [Reports](#13-reports)
14. [Backing up](#14-backing-up)
15. [Money amounts and dates](#15-money-amounts-and-dates)
16. [Tutorial: your first hour in Argent](#16-tutorial-your-first-hour-in-argent)
17. [Frequently asked questions](#17-frequently-asked-questions)

---

## 1. Starting Argent

Argent keeps everything in a single data file ending in `.money` — a
plain SQLite database. The file is created automatically the first time you
run the app, so all you need is a name and a place for it:

```bash
cd argent                      # the repository checkout
pip install PySide6            # once
python3 -m moneyclone ~/Documents/finances.money
```

If you installed the package (`pip install .`), you can start it with:

```bash
argent ~/Documents/finances.money
```

> **Tip:** keep the `.money` file somewhere that is backed up (Documents,
> iCloud Drive, Dropbox). Copying that one file is a complete backup of all
> your data. See [Backing up](#14-backing-up).

---

## 2. The main window

The window is divided into three areas:

- **Account tree (left):** every account, grouped by type, with its current
  balance. Click an account to display it.
- **Register (right, top):** the account's transactions in a grid —
  number, date, payee, category, memo, status, deposit, withdrawal and a
  running balance.
- **Entry form (bottom):** type a transaction directly into the selected
  account without opening any dialog.

The **menu bar** organises everything else:

| Menu | What's in it |
|---|---|
| **File** | New Account…, Delete Account…, Import…, Save Backup Copy…, Quit |
| **Account** | Reconcile Account…, Clear Reconciliation… |
| **Bills** | Bills & Deposits… |
| **Budget** | View Budget…, Categories… |
| **Investing** | Portfolio… |
| **Loans** | Loans… |
| **Reports** | Reports… |

The **status bar** at the bottom always shows the balance of the selected
account.

## 3. Accounts

### Creating an account

**File → New Account…** Enter:

- **Name** — must be unique.
- **Type** — one of:
  - *Checking* — day-to-day current account
  - *Savings*
  - *Credit* — a credit card; money you owe shows as a negative balance
  - *Investment* — holds securities (see [Investments](#12-investments))
- **Opening balance** — the balance on the day you *start using Argent*,
  before any transactions are recorded. Leave 0.00 if you will import
  history from your bank instead.

### Deleting an account

**File → Delete Account…** This permanently deletes the account *and all
its transactions* — make a backup first (File → Save Backup Copy…).
Argent warns you first, and it detaches anything that referenced the
account:

- loan and bill links to it are cleared (the loans and bills survive,
  unlinked);
- transfer legs in other accounts survive as plain transactions (the
  cross-link is removed so nothing dangles).

A deleted account cannot be recovered except by restoring a backup.

## 4. Transactions and the register

### Entering a transaction

Use the entry form at the bottom of the main window with an account
selected:

1. **Date** — the date picker defaults to today.
2. **Payee** — who the money went to or came from. Argent remembers the
   category you last used with each payee and applies it automatically.
3. **Amount** — a plain number (see [Money amounts](#15-money-amounts-and-dates)).
4. **Withdrawal / Deposit** — choose the direction. The direction decides
   the sign: *Withdrawal* takes money out, *Deposit* puts money in.
5. **Category** (optional) — leave it unset to let the payee memory decide.
6. Press **Enter/Add**. The transaction appears in the register and the
   balance updates immediately.

### The register grid

- The **Balance** column is a running balance from the opening balance.
- The **C** column shows the reconciliation status:
  - *blank* — new, not seen on any statement
  - **C** — cleared (you've seen it, statement not yet balanced)
  - **R** — reconciled (locked into a finished statement — see
    [Reconciliation](#7-reconciliation))

### Editing and deleting

Right-click a register row to open the context menu:

- **Edit Transaction…** opens the transaction for editing (date, payee,
  amount, category, memo). Transfer legs and investment trades cannot be
  edited here — they are managed by the transfers and portfolio windows.
- **Delete Transaction** removes it. If it was one leg of a transfer, the
  other leg survives as an ordinary transaction (with the transfer marking
  removed).

### Notes

- Every date in Argent is a strict calendar date (`YYYY-MM-DD`); typing
  nonsense is rejected rather than guessed at.
- Amounts are stored as exact integer cents — there is no rounding drift,
  ever.

## 5. Transfers between accounts

A transfer moves money between two of your accounts without being income or
an expense — crucially, transfers are excluded from the Spending report and
from budget actuals.

To record one from the entry form:

1. Select the account the money is moving *out of* (or *into* — see below).
2. Fill in payee, amount and date as usual.
3. In the **Transfer** selector, pick the other account instead of leaving
   it on "—".
4. The **Withdrawal/Deposit** direction is honoured from the perspective of
   the selected account: choose *Withdrawal* if the money leaves the
   selected account, *Deposit* if it arrives.

Argent creates two linked legs — a withdrawal in one account and a matching
deposit in the other — and keeps them linked so reports treat them
correctly. You cannot transfer an account to itself.

> **Tip:** on import, a QIF `[Account]` category is recognised as a
> transfer and becomes the same linked pair — provided the target account
> already exists with the same name.

## 6. Categories and payees

Open the category manager with **Budget → Categories…**

- Categories are **two-level**, like Money's: parents (e.g. *Food*) and
  children (e.g. *Food : Groceries*). Only leaf categories can carry
  budgets, transactions or split history.
- Every category is flagged **income** or **expense**; the flag decides how
  variance is computed in budgets and which side of the cash-flow report a
  transaction falls on.
- **Add / Rename / Delete.** A category in use — by transactions, splits,
  budgets, payee memories, bills or subcategories — cannot be deleted;
  Argent tells you exactly which references block it.

You never manage payees directly: a payee is created automatically the
first time you type its name, and Argent remembers the last category used
with it. The next time you type that payee, the category fills itself in.

## 7. Reconciliation

Reconciliation is how you prove your Argent records agree with the bank.

1. Select the account, then **Account → Reconcile Account…**
2. Type the **statement ending balance** from your bank statement.
3. The dialog lists every unreconciled transaction (oldest first), starting
   from your *last reconciled balance* — not your opening balance — so the
   arithmetic is right on your second and later statements too.
4. Tick each transaction that appears on the paper statement (or use
   **Check All** and untick the strays).
5. The summary shows the **difference** between the statement balance and
   your starting balance plus the ticked items:
   - **Difference 0.00** → press **Finish Reconcile**. Every ticked
     transaction is marked **R**.
   - Non-zero → something is missing, doubled, or mistyped. Close the
     dialog, fix it, and reconcile again.

If you ever reconcile by mistake, **Account → Clear Reconciliation…**
un-reconciles the whole account (all **R** markers revert to **C**), so you
can start that statement over. Individual reconciled transactions are left
alone by the register's Delete command only if unlinked — best practice is
to clear the reconciliation first, then edit.

## 8. Importing bank statements

**File → Import…** supports three formats:

- **QIF** (Quicken Interchange Format) — what Money itself exported, and
  what most South African banks still offer.
- **OFX** — the SGML statement format.
- **CSV** — plain spreadsheet exports; Argent asks you to map columns.

### The import flow

1. **Choose the account** the statement belongs to.
2. **Pick the file.** The parser is detected from the file's shape, and a
   live preview shows what will be imported.
3. **For CSV only:** map the columns (date, payee, amount — or separate
   debit/credit columns — memo, category). Argent guesses from the header
   row; check it. Also choose the **date order** (Day/Month-Year, the South
   African default, or Month/Day-Year).
4. **Skip duplicates** (on by default): rows that exactly match an
   existing transaction — same date, payee and amount — are counted and
   skipped, so re-importing the same statement is harmless. Turn it off if
   you genuinely have identical same-day transactions.
5. **Import.** The whole file is imported **in one atomic step**: if any
   row is bad (an unparseable date, a transfer naming an account that
   doesn't exist), *nothing* is imported and you get a message naming the
   problem. Fix the cause and import again.

### Details worth knowing

- Money amounts in any common style are understood: `1,234.56`, `R 25.00`,
  decimal-comma `34,50`, negatives as `-R 25.00`, `(1,234.56)` or
  `1,234.56-`.
- A QIF `L[Account]` category line is recognised as a **transfer** and
  becomes a linked transfer pair — the target account must already exist
  (create it first, then import).
- Imported transactions arrive with status **C** (cleared), ready for your
  next reconciliation.
- Categories in QIF/CSV imports are matched against your category tree by
  name (`Food : Groceries`).

## 9. Budgets

**Budget → View Budget…**

1. Pick the **month and year** at the top.
2. The grid lists every budgetable (leaf) category with three columns:
   - **Budgeted** — what you plan to spend/earn (editable, right in the
     grid; type 0 to clear a budget);
   - **Actual** — what really happened, from the transactions;
   - **Variance** — for expenses, *budget minus spending* (positive is
     good); for income, *income minus budget*.
3. Expense rows that are **over budget show in red** with an Over/Under
   marker.
4. **Copy Previous Month's Budgets** clones last month's figures in one
   click — the usual way to roll forward.

Budgets are per category per month (`YYYY-MM`), stored separately from
transactions; deleting or editing transactions automatically changes the
Actual column next time you open the window.

## 10. Bills and deposits

**Bills → Bills & Deposits…** tracks recurring monthly items — rent,
debit orders, a salary deposit.

- **New Bill / Deposit…** — name, whether it takes money (bill) or brings
  it (deposit), the payee, the amount, the **day of the month** it falls
  due, the account to post to, and an optional category.
- The list shows each item's **next due date**, how many days away it is,
  and its amount. A due date never lingers in the past: if you missed a
  month, Argent shows the next upcoming occurrence.
- **Pay Selected** posts the bill into its account *dated on its due day*
  (not "today"), so history stays truthful. Posting is guarded: you cannot
  post the same occurrence twice, and an inactive bill refuses to post.
  Selecting several items continues past failures and summarises them.
- **Skip Selected** jumps over one occurrence (the due date advances one
  month) — for a debit order that didn't go through this month.
- **Delete Selected…** removes the bill itself. The transactions it already
  posted are ordinary transactions and stay.

> **In-active vs delete:** there is no pause command; delete a bill you no
> longer need. Bills without an account can be tracked but not posted.

## 11. Loans

**Loans → Loans…**

- **New Loan…** — name, principal, **annual** interest rate (e.g. `10.5`
  for 10.5%), term in months, start date, and (optionally) the account to
  post payments to.
- Selecting a loan shows the **full remaining schedule**: payment number,
  due date, payment, interest, principal and declining balance. Extra
  principal paid earlier shortens the schedule — the payment stays the
  same, the term shrinks.
- **Record Payment…** — enter the payment amount; you'll be offered an
  **extra principal** prompt (leave blank for none). Cancelling the extra
  prompt aborts the whole payment. The payment posts to the linked account
  as a withdrawal named "Loan payment #n".
  - Interest is charged monthly on the current balance, before principal.
  - A payment that doesn't cover the month's interest is rejected.
  - **Overpayments are capped at the exact payoff amount**, matching
    Money's behaviour — the final payment debits no more than interest
    plus what you owe.
  - Paying off the loan closes it; further payments are refused.
- **Delete** removes the loan and its schedule. Posted payment
  transactions are ordinary transactions and stay.

## 12. Investments

**Investing → Portfolio…**

Works on **investment-type accounts**. Select one at the top of the
window.

- **Buy…** — units, price per unit, fee, date. Cash leaves the linked
  account.
- **Sell…** — you cannot sell more units than you hold (the guard tells you
  how many you have). Cash returns to the account, less fees.
- **Dividend…** — records a cash dividend into the account.
- **Update Prices…** — either one security's price by hand, or paste a
  CSV (`symbol,price,date` or `symbol,date,price`; a header row is fine).
  Prices are historical: the latest price on record values the portfolio.

The holdings grid shows **units, average cost basis, market value,
unrealized and realized gains/losses**, red-coloured per column when
negative. A price-history chart plots the selected security. Trades always
carry the date you enter — Argent does not silently re-date them.

## 13. Reports

**Reports → Reports…** All reports can be viewed as a chart or as the raw
numbers (tabs).

- **Spending by Category** (pie chart) — where the money went in a chosen
  month or year. Transfers and income are excluded; uncategorized
  withdrawals are gathered into an "Uncategorized" slice so nothing hides.
- **Cash Flow** (bar chart) — income vs expenses side by side, per month,
  for a chosen year. Transfers are excluded.
- **Net Worth** (line chart) — the month-by-month value of everything you
  have: all account balances (signed — credit-card debt counts against
  you) plus securities at their latest price. Month-end snapshots use real
  calendar month ends. Archived accounts are included, consistently with
  the history chart.

## 14. Backing up

**File → Save Backup Copy…** writes a time-stamped copy of your data file
using SQLite's safe backup mechanism — safe *even while the app is open*.
Make it a habit whenever you've entered a batch of data, and always before
deleting an account.

Restoring a backup is simply starting Argent on the backup file
(`python3 -m moneyclone backup-file.money`), or renaming it over your
working file while Argent is closed.

## 15. Money amounts and dates

Every amount field accepts the same flexible formats:

| You type | Understood as |
|---|---|
| `150` | R150.00 |
| `150.00` | R150.00 |
| `150,00` | R150.00 (decimal comma) |
| `1 500.00` / `1,500.00` | R1,500.00 |
| `R 150` / `ZAR 150` | R150.00 |
| `(150.00)` | minus R150.00 |
| `150.00-` | minus R150.00 |

Amounts are parsed exactly (no binary floating-point surprises) and stored
as integer cents. Half-cent inputs round half-up to the nearest cent.

Dates everywhere are real calendar dates and validated — `2026-02-30` is
rejected, not silently turned into March. Imported QIF/OFX/CSV dates are
parsed according to your chosen day/month order.

## 16. Tutorial: your first hour in Argent

This tutorial builds a realistic money file from scratch. Follow it in
order — it exercises nearly every feature.

### Step 1 — Start a file and create accounts

```bash
python3 -m moneyclone ~/Documents/tutorial.money
```

Create three accounts (**File → New Account…**):

1. `ABSA Current` — Checking, opening balance **12,500.00**
   (copy the balance from your real bank statement today).
2. `Capitec Savings` — Savings, opening balance **45,000.00**.
3. `VISA Card` — Credit, opening balance **-3,200.00** (the amount you
   currently owe — negative because it's debt).

Watch the account tree: net worth is already R54,300.00, and the status
bar shows each account's balance as you click it.

### Step 2 — Enter a week of spending

With `ABSA Current` selected, use the entry form:

| Date | Payee | Amount | Direction | Category |
|---|---|---|---|---|
| today − 5 | Pick n Pay | 850.40 | Withdrawal | Food : Groceries |
| today − 5 | Shell | 900.00 | Withdrawal | Transport : Fuel |
| today − 3 | Spar | 210.55 | Withdrawal | Food : Groceries |
| today − 2 | Salary Co | 28,000.00 | Deposit | Income : Salary |
| today | Netflix | 99.00 | Withdrawal | Entertainment : Subscriptions |

Leave the Category blank for *Pick n Pay* and *Spar* on purpose: type
*Pick n Pay* with its category, then next time you type *Pick n Pay* the
category suggests itself — that's the payee memory working.

To fix a mistake: right-click the row → **Edit Transaction…**. Try
changing the Shell amount to 90.00 (a fat-finger 900.00 happens to
everyone) and see the balance adjust.

### Step 3 — Record a transfer

Move R2,000.00 from current to savings: select `ABSA Current`, fill in
payee *Monthly saving*, amount `2000`, direction **Withdrawal**, and in
the Transfer selector choose `Capitec Savings`. Add it.

Now click `Capitec Savings`: you'll see the matching deposit, linked.
Confirm that Reports → Spending by Category does **not** show
"Monthly saving" anywhere — transfers are not spending.

### Step 4 — Create categories and a budget

**Budget → Categories…** — look through the seeded categories and add
anything you want (`Kids : School fees`, for example).

Then **Budget → View Budget…**, pick this month, and set budgets right in
the grid: Groceries 4,000, Fuel 2,500, Subscriptions 300, Salary
28,000. The Actual and Variance columns fill in from Step 2 instantly.
Now deliberately enter one more grocery transaction of 500.00 and reopen
the Budget window: Groceries shows red Over-budget.

### Step 5 — Enter the credit card and pay it

Select `VISA Card` and enter a withdrawal *Webers* 740.00 (dinner) —
the balance goes to −3,940.00 (more debt). Then record paying the card
from the entry form on `ABSA Current`: payee *Card payment*, amount
1,000.00, **Withdrawal**, Transfer selector → `VISA Card`. The card's
balance moves to −2,940.00 and the current account drops by 1,000.00.

### Step 6 — Reconcile against a statement

**Account → Reconcile Account…** with `ABSA Current`. Type the statement
balance that matches what you've recorded so far (opening 12,500.00 +
28,000.00 salary − the spending you entered). Tick the transactions
listed. When **Difference** reads 0.00, press **Finish Reconcile** — the
rows now show **R**. Try reconciling again: the dialog starts from the
*new* last-reconciled balance, not the opening balance, so next month's
statement will balance correctly too.

To see the escape hatch: **Account → Clear Reconciliation…** reverts
every **R** to **C** (nothing is deleted).

### Step 7 — Set up bills

**Bills → Bills & Deposits…** → New:

- *Rent*, bill, payee *Landlord*, 11,500.00, due day 1, account
  `ABSA Current`, category *Home : Rent*.
- *Salary*, deposit, payee *Salary Co*, 28,000.00, due day 25, account
  `ABSA Current`.

The list shows the next due date of each. Select *Rent* and press
**Pay Selected**: a transaction appears on its due date in the current
account. Press Pay Selected *again* — Argent refuses, because that
occurrence is already paid. That guard is deliberate: a double-posted
debit order is exactly the kind of silent corruption a finance app must
never allow.

### Step 8 — Add a loan

**Loans → Loans…** → New Loan…: *Car*, principal 180,000.00, rate
10.5, term 60 months, start 2026-06-01, post to `ABSA Current`. Select it
and read the schedule: 60 payments, the balance declining to zero (the
last payment absorbs the rounding dust — no mythical 61st row).

**Record Payment…** for the first month's amount. Then try a huge one —
999,999.00 — and see it capped at the exact payoff: Argent debits no
more than interest plus what you owe. Money behaved the same way.

### Step 9 — Track an investment

Create an **investment** account `Broker` (opening balance 20,000.00 —
the cash waiting to be invested). **Investing → Portfolio…**, select
`Broker`:

1. **Buy…**: 100 units of `ALSI` at 180.00, fee 100.00.
2. **Update Prices…**: paste
   `ALSI,187.50` (or use the CSV: `symbol,price` + `ALSI,187.50`).
3. The holdings grid now shows market value 18,750.00 and an unrealized
   gain of 650.00 in the right column, with cash of about 1,900.00 left
   in the account.
4. Try to **Sell…** 500 units — refused: you only hold 100.

### Step 10 — Read your position

**Reports → Reports…**:

- **Spending by Category** for this month — your pie.
- **Cash Flow** for this year — income vs expense bars per month.
- **Net Worth** — the line now includes the broker's market value and
  subtracts the credit card and the remaining car loan.

### Step 11 — Import a real statement

Ask your bank for a QIF or CSV export (see [Importing](#8-importing-bank-statements)).
**File → Import…**, choose `ABSA Current`, pick the file, check the
preview (and the CSV column mapping + day/month order), leave **Skip
duplicates** on, and Import. Then reconcile as in Step 6. Import the same
file twice — the second pass skips everything, proving the dedup guard.

### Step 12 — Back up

**File → Save Backup Copy…** before you close. Do this after any big
batch of data entry and before deleting anything.

Congratulations — you've used every major feature. Delete
`tutorial.money` when done and start your real file the same way.

---

## 17. Frequently asked questions

**Where is my data?**
In the one `.money` file you started the app with. Copy it, and you've
copied everything.

**Can I use it on two Macs?**
Yes — but not at the same time on a synced file. Close Argent on one
machine before opening on the other, and let iCloud/Dropbox finish
syncing in between.

**A transfer appears in both accounts — is it double-counted?**
No. The two legs are linked, and transfers are excluded from spending,
cash-flow and budget figures. Net worth counts the money once, wherever
it sits.

**I deleted one leg of a transfer. What happened to the other?**
It survives as an ordinary transaction (deposit or withdrawal), no longer
marked as a transfer. Check both accounts when you delete a leg, and
prefer deleting a transfer from the account it left *and* checking where
it landed.

**Why is my budget red?**
For expense categories, variance is *budgeted minus actual*: red means
you have spent more than you budgeted for the month.

**Can I track a foreign-currency account?**
You can record amounts in any currency, but Argent has a single money
unit with no conversion — one currency per file, in practice.

**Does Argent connect to my bank?**
No, by design (and permanently off the roadmap). Import statements
instead — it matches how Money Plus Sunset itself was used after online
services were retired.

**A bill refuses to post.**
Either that occurrence is already paid, or the bill has no account
assigned. Check the error message — it names the reason.

**My reconciliation difference won't reach zero.**
Something on the statement isn't in Argent yet (or vice versa), or an
amount differs by a cent. The difference shown is exactly what's missing
— look for a transaction of that size, sign included.
