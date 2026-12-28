# Argent — User Manual

*Argent is a personal finance manager for macOS, modelled on Microsoft Money
Plus Sunset. This manual covers everything the app can do, in depth: every
menu, every dialog field, every rule the program enforces, a hands-on
tutorial that takes you from an empty file to a fully set-up, reconciled,
budgeted money file, and a troubleshooting guide.*

*Written for Argent V0.19.0 — detailed edition 5.*

*What this edition adds: opening Microsoft Money's own files, splitting a
transaction, bills of every frequency that can enter themselves, a choice of
how share gains are worked out, loans in net worth, reports of your own, and
closed accounts.*

---

## Quick start (five minutes)

If you read nothing else, read this.

![The main window](../screenshots/01-main-window.png)

1. **Open Argent.** The first time, it creates your file in
   *Documents → Argent*; after that it opens the file you used last.

2. **Create an account**: File → New Account… → name it, pick
   **Checking**, type today's *actual* bank balance as the opening
   balance, OK.
3. **Record spending**: click the account, fill the bottom form
   (date, payee, amount, Withdrawal/Deposit), **Add**.
4. **Prove it**: when your statement arrives, Account →
   Reconcile Account… → type the statement balance, tick the rows you
   see on the statement, and when the difference says **0.00** press
   Finish Reconcile.
5. **Relax about mistakes**: Edit → Undo takes back what you just did, and
   Argent backs your file up every day (Section 15).

That's the whole core loop — record, reconcile, back up. Everything
else in this manual (budgets, bills, loans, investments, reports) hangs
off it.

---

---

## Contents

1. [Quick reference](#1-quick-reference)
2. [Starting Argent](#2-starting-argent)
3. [The main window](#3-the-main-window)
4. [Accounts](#4-accounts)
5. [Transactions and the register](#5-transactions-and-the-register)
6. [Transfers between accounts](#6-transfers-between-accounts)
7. [Categories and payees](#7-categories-and-payees)
8. [Reconciliation](#8-reconciliation)
9. [Importing bank statements](#9-importing-bank-statements)
10. [Budgets](#10-budgets)
11. [Bills and deposits](#11-bills-and-deposits)
12. [Loans](#12-loans)
13. [Investments](#13-investments)
14. [Reports](#14-reports)
15. [Undo and backups](#15-undo-and-backups)
16. [Money amounts and dates](#16-money-amounts-and-dates)
17. [The monthly rhythm](#17-the-monthly-rhythm)
18. [Recipes: the awkward cases](#18-recipes-the-awkward-cases)
19. [For the family tech supporter](#19-for-the-family-tech-supporter)
20. [Moving from Microsoft Money](#20-moving-from-microsoft-money)
21. [Tutorial: your first hour in Argent](#21-tutorial-your-first-hour-in-argent)
22. [Troubleshooting](#22-troubleshooting)
23. [Frequently asked questions](#23-frequently-asked-questions)
24. [Glossary](#24-glossary)

Appendices:

- [A. The starter category tree](#appendix-a-the-starter-category-tree)
- [B. Every integrity guard, catalogued](#appendix-b-every-integrity-guard-catalogued)
- [C. Inside a .money file](#appendix-c-inside-a-money-file)
- [D. Deliberately missing, on purpose](#appendix-d-deliberately-missing-on-purpose)

---

## 1. Quick reference

| I want to… | Do this |
|---|---|
| Enter a transaction | Select the account; fill the bottom form (date, payee, amount, Withdrawal/Deposit); **Add** |
| Fix a mistake | Right-click the register row → **Edit Transaction…** |
| Delete a transaction | Right-click the register row → **Delete Transaction** |
| Move money between accounts | Same form, but pick the other account in the **Transfer** selector |
| Divide one payment over several categories | Same form, then **Split…** instead of **Add** |
| Prove I match the bank | **Account → Reconcile Account…** |
| Bring in bank history | **File → Import…** |
| Bring in my Microsoft Money file | **File → Open Microsoft Money File…** |
| Plan my spending | **Budget → View Budget…** |
| Automate debit orders / salary | **Bills → Bills & Deposits…** |
| Track a car loan or bond | **Loans → Loans…** |
| Track shares/unit trusts | **Investing → Portfolio…** (on an investment account) |
| See the whole picture | **Reports → Reports…** |
| Put an old account out of sight | **Account → Close Account** |
| Take back the last change | **Edit → Undo** |
| Go back to an earlier day | **File → Restore from Backup…** |
| Make a copy for another disk | **File → Save Backup Copy…** |

Every window also closes with the standard **Esc** key; every dialog's
default button activates with **Return**. These are the usual macOS/Qt
conventions.

---

## 2. Starting Argent

### What a money file is

Argent keeps everything — accounts, transactions, budgets, loans, bills,
securities, prices — in a single data file ending in `.money`. The file is a
plain SQLite database:

- it is created automatically the first time you name it;
- copying that one file is a *complete* backup of all your data;
- opening an older file written by an earlier version of Argent migrates it
  automatically (new tables and columns are added on open).

### Launching

Open **Argent** from Applications. It opens the file you used last; the
first time, it creates *Documents → Argent → argent.money*. You can also
double-click a `.money` file, or use **File → Open…** and **File → New
File…**. Argent works on one file at a time, and refuses to open a file that
another copy of Argent has open.

If you run it from the source code instead, from the repository checkout:

```bash
cd argent          # the repository root (the package is argent/)
pip install PySide6
python3 -m argent ~/Documents/finances.money
```

Or, if you installed the package (`pip install .`):

```bash
argent ~/Documents/finances.money
```

The only thing Argent remembers outside the file is which file you used
last — the file *is* the document. If that file has been moved or is damaged,
Argent says so and offers your backups; it never starts an empty file in its
place.

> **Tip:** keep the `.money` file somewhere that is backed up (Documents,
> iCloud Drive, Dropbox). Because sync services upload file *snapshots*,
> close Argent before walking away from the Mac if the file is synced —
> see [Troubleshooting](#22-troubleshooting).

### What is intentionally absent

- **No bank connection.** Argent never talks to the internet. Statements
  arrive as files you import (Section 9). This matches how Money Plus
  Sunset itself was used after Microsoft retired its online services, and
  it is a permanent design decision, not a missing feature.
- **No multi-currency.** One file, one money unit. Amounts are numbers;
  you decide what currency the file means. (In practice: a South African
  file means rand everywhere.)
- **No "remember me" of anything beyond the file itself** — no cloud
  accounts, no telemetry, nothing transmitted.

---

## 3. The main window

The window is titled **Argent** and divides into three areas.

### The account tree (left, "Accounts")

A single-column list of your accounts, sorted by name; closed ones appear
only if you ask for them (Section 4). Selecting an
account loads it into the register; the account's name and type appear as
the big bold heading above the register, and its balance appears in the
**status bar** at the bottom of the window. When no account is selected
the heading reads "Select an account".

The tree is 240 pixels wide on the left, matching Money's blue sidebar in
spirit. It refreshes automatically whenever something changes a balance.

### The register (right, top)

A QTableView grid with alternating row colours and these columns:

| Column | Meaning |
|---|---|
| **Num** | Transaction number (insertion order) |
| **Date** | The transaction's date, `YYYY-MM-DD` |
| **Payee** | Who the money went to / came from; transfers show `Transfer to X` / `Transfer from X` |
| **Category** | The category assigned (blank if none) |
| **Memo** | Your note; bill postings show e.g. `Loan payment #3` |
| **C** | Reconciliation status: blank / **C** / **R** |
| **Deposit** | Money in (positive amounts) |
| **Withdrawal** | Money out (negative amounts) |
| **Balance** | Running balance, starting from the account's opening balance |

Column widths are draggable. Rows cannot be edited by double-click —
deliberately, so you never change a number by accident — use the
right-click menu instead (Section 5).

### The entry form (bottom)

A single horizontal row of controls, from left to right:

1. **Date** — a date picker with a calendar popup, defaults to today.
2. **Payee** — free text ("Payee" placeholder).
3. **Category** — a drop-down of your categories (blank = let the payee
   memory decide).
4. **Amount** — free text in any of the accepted money formats
   (Section 16).
5. **Withdrawal / Deposit** — direction selector; this decides the sign.
6. **Transfer** — drop-down: "—" for an ordinary transaction, or another
   account's name (shown as "Transfer to X" / "Transfer from X" to match
   the direction) to record a linked transfer.
7. **Split…** — like Add, but first divides the amount over several
   categories (Section 5).
8. **Add** — commits the transaction.

If you click **Add** with an account selected but no payee or amount,
Argent tells you; it never creates half-filled rows.

### The menu bar

| Menu | Items |
|---|---|
| **File** | New File… · Open… · Open Microsoft Money File… · — · New Account… · Delete Account… · — · Import… · — · Save Backup Copy… · Restore from Backup… · — · Quit |
| **Edit** | Undo |
| **Account** | Reconcile Account… · Clear Reconciliation… · — · Close Account · Show Closed Accounts |
| **Bills** | Bills & Deposits… |
| **Budget** | View Budget… · Categories… |
| **Investing** | Portfolio… |
| **Loans** | Loans… |
| **Reports** | Reports… |
| **Help** | User Manual · About Argent |

Every feature window is modal: when it is open, the main window waits.
Closing a feature window refreshes the account tree and register
automatically, so balances you created in the Loans window, say, are
already reflected when you come back.

---

## 4. Accounts

### Creating an account

**File → New Account…** opens a small form with three fields:

- **Account name** — any text, but unique. Argent refuses a duplicate
  name (the message names the clash).
- **Type** — a drop-down of the account types:

  | Type | Use it for | How the balance behaves |
  |---|---|---|
  | **Checking** | Current/cheque account | Positive = money you have |
  | **Savings** | Savings account | Positive = money you have |
  | **Credit** | Credit card | Negative = money you owe; a card in credit (bank owes *you*) shows positive and counts as an asset in net worth |
  | **Cash** | Your wallet | Positive = money you have |
  | **Investment** | Brokerage/share account | Holds cash + securities; the securities are valued at their latest recorded price |
  | **Asset** | A house, a car, money lent to someone | What it is worth |
  | **Liability** | Something you owe that is not in the Loans window | Negative = money you owe |

- **Opening balance** — the balance on the day you *start using Argent*,
  before any transactions are recorded. It can be negative (a credit card
  carrying debt). Leave `0.00` if you plan to import your bank history
  instead.

Click **OK**. If the name is empty or the opening balance isn't a number,
Argent tells you and keeps the dialog open.

> **What "opening balance" means for reconciliation:** the number should be
> your *actual balance* on the day of the first transaction you will enter
> or import. The register's Balance column starts from it, and the first
> reconciliation checks against it.

### Deleting an account

**File → Delete Account…** (with the account selected in the tree).
Argent first surveys everything that references the account and warns you
about it before you confirm:

- **all the account's transactions are deleted with it** — including
  securities trades recorded in it;
- **loans and bills linked to it are not deleted** — their account link is
  cleared, and they survive unlinked (they just no longer post anywhere
  until you point them at a new account);
- **transfers to/from it:** the legs *inside* the deleted account vanish;
  the matching legs in *other* accounts survive as ordinary transactions
  with the transfer marking removed.

**Edit → Undo** brings the account back if you change your mind
(Section 15).

An account that a loan from Microsoft Money keeps its balance in cannot be
deleted before the loan.

### Closing an account

To put an account out of sight and keep its history, select it and choose
**Account → Close Account**. It leaves the account list and the drop-downs.
Its balance still counts in net worth and its transactions in reports, so
bring the balance to zero first. **Account → Show Closed Accounts** lists the
closed ones as well; select one and choose **Reopen Account** to bring it back.

### Working order suggestion

Create accounts in the order the money flows: checking first (most
transactions reference it), then savings, then the credit card, then the
broker. The tutorial (Section 21) does exactly this.

---

## 5. Transactions and the register

### Entering a transaction

With an account selected, fill the bottom form:

1. **Date.** Defaults to today; click the field for a calendar, or type.
   Invalid dates are refused (there is no "30 February").
2. **Payee.** Free text — a shop, a person, "ATM withdrawal". The name
   becomes a *payee* the first time you use it.
3. **Category** *(optional)*. Leave blank and two things can happen:
   - if you've used this payee before with a category, that category is
     applied automatically (payee memory — see Section 7);
   - if the payee is new too, the transaction is simply uncategorized
     (spending reports group these into "Uncategorized").
4. **Amount.** Any accepted format (Section 16): `850.40`, `850,40`,
   `R 850.40`. Don't worry about the sign.
5. **Withdrawal / Deposit.** The direction *is* the sign: Withdrawal
   stores a negative amount, Deposit a positive one. If you type an
   amount that already carries a minus (`-R 25.00`), Argent flips it to
   match the direction — Withdrawal + `-25` is a withdrawal of R25, not a
   negative withdrawal.
6. **Transfer selector** on "—" for an ordinary transaction; see Section 6
   otherwise.
7. **Add.** The row appears immediately and the running balance, the
   status bar and the account tree update.

### Splitting a transaction

One payment often covers several things: a supermarket slip with food and
petrol, or a salary with tax taken off. Fill in the form with the whole amount
and click **Split…** instead of **Add**. Give each part its category, a memo if
you like, and its amount. **Left to assign** counts down to 0.00, and OK
accepts the split only when it gets there.

Type the parts the way the total reads: for a withdrawal, a plain amount is
money spent. A part can be negative, such as a discount on the slip or the
tax in a salary. Transfers cannot be split.

The register shows **Split** as the category. Reports and budgets count every
part under its own category.

### The reconciliation status column ("C")

The **C** column tells you where each transaction stands in the
statement cycle:

| Shows | Meaning | Who sets it |
|---|---|---|
| *blank* | New; never seen on a statement | default for typed transactions |
| **C** | Cleared: seen on a statement, statement not yet balanced | default for imports; also the result of Clear Reconciliation |
| **R** | Reconciled: locked into a *finished* statement | set by Finish Reconcile |

The distinction matters: **C** means "I've seen it", **R** means "I've
proven it". Reconciliation works from the last **R** balance
(Section 8), so don't hand-edit **R** markers — use Clear Reconciliation
to undo a whole statement instead.

### Editing a transaction

Right-click any register row → **Edit Transaction…** A form opens with
five editable fields — Date (calendar picker), Payee, Amount, Category
(drop-down with every category; pick "Uncategorized" to clear), Memo —
plus OK/Cancel. The dialog *stays open* if something is wrong (bad
amount, impossible date) so you can fix it in place; it closes only when
the edit is valid.

**Split…** next to the category divides the transaction, or opens the parts
it already has. To undo a split, choose a single category. If you change the
amount of a split transaction, change its parts to match.

Two kinds of rows cannot be edited here, and Argent tells you so:

- **transfer legs** — change the amount in one account and the other
  account's copy would silently disagree; edit transfers by deleting the
  legs and re-entering, or by deleting just one leg (the survivor becomes
  an ordinary transaction you *can* edit);
- **investment trades** — the portfolio recomputes gains/losses from
  them, so they are managed only in the Portfolio window.

### Deleting a transaction

Right-click → **Delete Transaction**. Argent asks once; **Edit →
Undo** takes it back. If the row was one leg of a
transfer, the question names the other account: the leg there survives as an
ordinary transaction and counts as income or spending until you delete it
too. A buy whose units were sold later cannot be deleted before that sale.

### Sign conventions, once and for all

- Expenses are stored negative, income positive, in every account.
- The Deposit/Withdrawal columns in the register just display the two
  sides of the sign — one is always blank.
- A credit card purchase is a *withdrawal on the card* (more debt); paying
  the card is a *transfer from checking to the card* (Section 6), not an
  expense — otherwise you'd count the purchase twice.

---

## 6. Transfers between accounts

A transfer is money moving *between your own accounts*. Argent represents
it as two linked rows — a withdrawal leg in the account the money leaves
and a deposit leg in the account it arrives at — and every report and
budget excludes both, because moving your own money is neither income nor
expense.

### Recording one

1. Select either account involved.
2. Fill the entry form as usual: date, payee (a label like "Monthly
   saving" — this lands in the memo of both legs), amount.
3. In the **Transfer** selector, choose the *other* account. The selector's
   wording follows your direction choice: entries read "Transfer to
   AccountName" while Withdrawal is selected, "Transfer from AccountName"
   while Deposit is selected.
4. **Withdrawal** means the money leaves the selected account;
   **Deposit** means it arrives. Whichever account you start from, the
   legs end up in the right places.
5. **Add.** The register immediately shows the leg in this account; click
   the other account to see its matching leg.

Guards: you cannot transfer an account to itself (choose a different
account); the amount must be positive (the direction carries the sign);
and a transfer's legs cannot be edited in place (see Section 5) — delete
and re-enter if it's wrong.

### Transfers created by import

A QIF statement line categorised as `[Savings]` (the Money/Quicken
transfer notation) is recognised on import and becomes the same linked
pair — **provided an account named `Savings` already exists**. If it
doesn't, the import is refused with "Transfer account 'Savings' does not
exist. Create the account first, then import." — nothing is imported
(imports are all-or-nothing, Section 9). This is deliberate: a transfer to
nowhere would corrupt both accounts.

### Paying a credit card = a transfer

This is the one transfer everyone makes monthly: select `ABSA Current`,
amount 1000.00, direction **Withdrawal**, Transfer selector → `VISA
Card`. The card's debt shrinks by R1,000 and checking drops by R1,000;
net worth doesn't move; no expense is recorded anywhere (the purchase on
the card already was the expense).

---

## 7. Categories and payees

Open with **Budget → Categories…**

![The Categories window](../screenshots/10-categories.png)

### The two-level structure

Like Money, categories are used as a parent (*Food*) and children
(*Food : Groceries*). The dialog lists every category with its
parent and income/expense flag. Three rules govern the structure:

- prefer **leaf** categories (no children) for transactions and budgets. A
  parent can be assigned too; the budget then shows it on a row of its own;
- every category is flagged **income** or **expense** — this decides which
  side of the Cash Flow report it lands on and how budget variance is
  computed;
- the list ships with a starter set modelled on Money's; prune and extend
  to taste.

### Add / Rename / Delete

- **Add** — type a name; if you want it under a parent, the dialog offers
  the parents. Duplicate names (at the same level) are refused with a
  message rather than a crash.
- **Rename** — changes the name everywhere it appears; transactions,
  budgets and payee memories follow automatically.
- **Delete** — refused, with a message listing *why*, if the category is
  in use by: transactions, split history, budgets, payee memories, bills,
  or subcategories. This is a data-integrity guard: deleting a category
  that history points at would orphan that history. Reassign the
  transactions first (Edit Transaction or import category mapping), then
  delete.

### Payee memory (how categorisation mostly does itself)

You never manage payees directly:

1. The first time you type "Pick n Pay" with category *Food : Groceries*,
   Argent stores that association.
2. The next transaction for "Pick n Pay" with a blank category
   automatically gets *Food : Groceries*.
3. Using the same payee with a *different* category updates the memory —
   the newest choice wins.

If a mis-categorised transaction is the payee memory's fault, fix the
transaction *and* immediately re-enter a correct one for the same payee,
so the memory re-learns.

---

## 8. Reconciliation

Reconciliation is the monthly proof that Argent agrees with the bank.
Done properly, it is the single strongest guarantee a personal finance
app can give you.

### The model

Each statement you balance:

```
starting point  =  opening balance  +  sum of all transactions already marked R
difference      =  statement balance  −  (starting point + sum of ticked items)
```

Argent needs a readable statement balance before it finishes. Finish only
when the difference is exactly **0.00**; every ticked
transaction becomes **R**. The next reconciliation starts from the *new*
last-reconciled point, so statement #2, #3 and beyond stay arithmetically
correct — this was a classic bug in early personal-finance apps, and
Argent guards it.

### Step by step

![The Reconcile dialog](../screenshots/09-reconcile.png)

1. Select the account, then **Account → Reconcile Account…**
2. The dialog is titled "Reconcile &lt;account&gt;". Type the
   **statement ending balance** exactly as the bank printed it (any money
   format; e.g. `12345.67`).
3. The table lists every *unreconciled* transaction — status blank or C —
   oldest first, in five columns: ✔ (tick), Date, Payee, Deposit,
   Withdrawal.
4. Tick everything that appears on the paper/PDF statement. Two helpers:
   - **Check All** ticks every row (then untick the few strays) — handy
     when you've imported the whole statement;
     the button toggles to untick-all once every row is ticked.
   - The **summary line** recalculates live as you tick: it shows the
     statement balance, the starting balance, the ticked total and the
     **difference**.
5. Read the difference:
   - **0.00** → press **Finish Reconcile**. All ticked rows become **R**.
   - **Non-zero** → the difference is *exactly* what's unexplained. Hunt:
     a missing transaction of that amount (add it, it appears in the
     dialog), a duplicate (untick it), or a mistyped amount (close the
     dialog, edit the transaction, reopen). You can close and reopen the
     dialog as often as you like; ticking isn't stored until you finish.

### Undoing a reconciliation

**Account → Clear Reconciliation…** reverts *every* **R** in the account
to **C** — the whole account goes back to "cleared, unproven", and the
next reconciliation again starts from the opening balance. Use it when
you balanced against a wrong statement figure or ticked the wrong rows.
It never deletes anything; your work is to re-tick.

### Recommended habit

1. Import the statement (or type it) → rows arrive as **C**.
2. Reconcile, tick, difference 0.00, finish → **R**.
3. Back up. A reconciled-and-backed-up month is set in stone.

---

## 9. Importing bank statements

**File → Import…** brings in history from files. Three formats are
understood; the parser is picked from the file's shape, and a live
preview shows the parsed rows before anything touches your data.

### Before you import

1. **Choose the account** the statement belongs to (top of the dialog).
2. **Pick the file.** South African banks typically offer QIF and/or CSV
   downloads; OFX is the international standard.

### Per format

**QIF** (Quicken Interchange Format — what Money exported)
- Records of `D` date / `T` amount / `P` payee / `M` memo / `L` category
  lines.
- Dates: choose the **date order** — *Day/Month-Year* (the South African
  default, e.g. `5/1/2026` = 5 January) or *Month/Day-Year*
  (American). `'5/1'26` quoted, dotted (`2026.1.5`) and ISO dates are
  also recognised.
- A `^`-terminated record with `T` but no `D` (or vice versa) is refused
  with a message naming the record.
- `L[Account]` categories become linked transfers, if the account exists
  (Section 6). `L` plain categories are matched against your tree by
  `Parent : Child` name.
- Cleared marks (`C`/`c`/`R`) on `C` lines are respected.
- Split records (`S`/`E`/`$` lines) keep one category per line in reports
  and budgets. A split line that is a transfer becomes a transfer of its own.
- A file that covers several accounts (`!Account` sections) sends each
  transaction to the Argent account of the same name; the preview lists
  them. All of them must exist first. A file with one account goes to the
  account you chose, whatever the file calls it.
- Two-digit years more than ten years ahead are read as 19xx.

**OFX** (SGML statements)
- `<STMTTRN>` blocks: `DTPOSTED`, `TRNAMT`, `NAME`, `MEMO`, `TRNTYPE`.
- DEBIT-positive conventions are normalised (a debit becomes a negative
  amount regardless of the bank's sign habits).
- Timezone suffixes on dates are stripped; impossible dates
  (`20261345`) are refused, not guessed.
- It's one statement per file — import into the matching account.

**CSV** (plain spreadsheet export)
- Argent finds the table by itself: account details above it are passed
  over, and a file without column names is read by what its columns hold.
- It then **maps the columns** for you. Check the result in the preview
  (Section "CSV mapping" below).
- The delimiter (comma/semicolon/tab) is sniffed automatically.
- Dates may also be written `20260105`, `05Jan2026` or `5 January 2026`.
- Lines that only state a balance or a total are left out, and listed under
  the preview.
- If the file has a running balance, Argent compares the amounts with it and
  says so under the preview. If the balance shows that the file writes money
  out as a plus, the amounts are turned round.

#### CSV mapping

For each available field, choose which column holds it:

| Field | Column should contain |
|---|---|
| Date | the date (order per the date-order picker) |
| Payee | the counterparty name |
| Amount | a single signed amount column |
| *or* Debit + Credit | two columns; debits may be all positive or all negative |
| Memo | your bank's reference/description |
| Category | optional; matched by name against your tree |
| Fee on top of the amount | charges the bank takes in addition to the amount. Argent chooses it only if the running balance shows that they are extra, and says so if it cannot tell |
| Balance | the bank's running balance, only used to check the amounts |

**"The table starts with column names"** is ticked if the first line of the
table names the columns (`Date, Description, Amount`) and is not a
transaction.

### The Skip-duplicates guard

On by default. A row that *exactly* matches an existing transaction —
same date, same amount, and the same payee or (for transfers) the same
other account — is counted and skipped. This makes
re-importing the same statement (or importing overlapping date ranges)
harmless: the summary reads "Imported 0, 12 duplicates skipped".

Two identical same-day transactions in one file (e.g. two ATM withdrawals)
are both imported: each existing transaction accounts for only one row. Turn
the guard off only to import rows that Argent wrongly takes for ones you
already have — with it off, every row is imported, duplicates and all.

### Atomicity: all or nothing

The import runs as **one database transaction**: if any single row is bad
(an unparseable amount, an impossible date, a transfer naming a missing
account), the whole file is refused, a message names the problem, and
**nothing** is imported — no partial months, no orphaned payees. Fix the
cause and import again. The import dialog shows the error inline:
"Nothing was imported: …".

### After the import

Imported transactions arrive with status **C** — cleared, awaiting
reconciliation. The register refreshes automatically. Your next
reconciliation (Section 8) is then mostly **Check All** + difference 0.00.

---

### South African bank CSV vocabulary

Every bank lays out its CSV file differently. These layouts have been tested,
with samples made after published examples and not with a real statement:

| Bank | Layouts read without any mapping | Based on |
|---|---|---|
| FNB | Transaction history, historical and interim downloads; the statement CSV whose lines start with a number (it dates transactions `25 Sep`, and Argent takes the year from the statement period) | published examples |
| Absa | `Date, Description, Amount, Balance`; Business Integrator | published examples |
| Standard Bank | The CSV whose lines start with `HIST`; the statement of account | published examples |
| Nedbank | Four lines of account details, then date, description, amount and balance without column names | a description only; the date style was not stated |
| Capitec, Discovery Bank | No example was found. Argent uses the column names and the running balance, so check the preview | nothing yet |

For any other file, these are the typical pairings:

| The bank's column header | Map it to Argent's | Notes |
|---|---|---|
| `Trn Date` / `Transaction Date` / `Date` | Date | Set the date order to **Day/Month-Year** |
| `Description` / `Narrative` / `Details` | Payee (and/or Memo) | Descriptions often read `POS PURCHASE 06/11 PICK N PAY 4471`; the payee ends up with the full string — the preview shows exactly what you'll get |
| `Amount` (one signed column) | Amount | Negative for debits in most exports — check one row in the preview |
| `Debit` + `Credit` (two columns) | Debit / Credit | Map both; Argent combines them |
| `Balance` | Balance | Only used to check the amounts; Argent computes its own |

Two habits that prevent 90% of import trouble:

1. **Always read the preview** — every column's parse is visible before
   anything imports, and imports are atomic: a wrong mapping is
   refused or visible, never silently wrong.
2. **Check one known transaction** — the salary. You know its date and
   amount; if the preview shows it correctly, the mapping is almost
   certainly right.

If the bank offers **OFX or QIF as well as CSV, prefer OFX, then QIF**: there
are no columns to map, and OFX dates cannot be misread.

---

## 10. Budgets

**Budget → View Budget…**

### The grid

![The Budget window](../screenshots/02-budget.png)

Pick **month and year** at the top. The grid shows one row per
*budgetable* category and three columns. Those are the categories without
subcategories, plus any parent that has a budget or transactions that month:

| Column | Meaning | Editable? |
|---|---|---|
| **Budgeted** | Your plan for the month | **Yes — in place** |
| **Actual** | What really happened, from transactions in that month | No |
| **Variance** | Expenses: budget − actual (positive = under budget). Income: actual − budget | No |

- Typing into a Budgeted cell commits immediately; `0` clears the budget.
- Amounts accept all money formats, including decimal commas (`4,000` =
  R4,000.00 — this was a real bug class once; typing `150,00` now
  correctly means R150.00).
- **Over-budget expense rows show in red** with an Over/Under marker.
- Totals are kept separate, like Money: an expense block and an income
  block, each with its own Budgeted/Actual/Variance totals.

### Copy Previous Month's Budgets

One click clones *every* budget line from the previous month into the
month shown. The usual monthly rhythm: open the new month, copy, tweak a
line or two, done. (Copying a month onto itself, or copying a month that
has no budgets, changes nothing.)

### What counts toward "Actual"

- Only transactions **assigned to that category** in that calendar month
  (including future-dated ones — budget as you plan).
- **Transfers never count** — money moved to savings is not spending.
- Investment trades count in the *investment account's* cash; budget for
  them only if you track such spending via a category (trades carry no
  category).

A **How this works** button in the window summarises the variance rules
whenever you forget the sign conventions.

---

## 11. Bills and deposits

**Bills → Bills & Deposits…** tracks everything that repeats — rent, debit
orders, insurance, a salary deposit, a monthly transfer to savings.

![The Bills & Deposits window](../screenshots/07-bills.png)

### Creating one: **New Bill / Deposit…**

| Field | Meaning |
|---|---|
| **Name**, **Payee** | Leave the payee empty if it is the same as the name |
| **Type** | *Bill* takes money out, *deposit* puts money in |
| **Amount** | A positive number, and next to it whether it varies (below) |
| **How often** | Only once, daily, weekly, every other week, twice a month, every four weeks, monthly, every other month, every three or four months, twice a year, yearly, every other year |
| **Next due** | The next date; the later ones follow from it |
| **Last one on or before** | Tick it for a bill that ends |
| **Account** | Where it posts |
| **Transfer to or from** | Another account of yours, for a transfer |
| **Category** | Applied to the posted transactions, which also feeds your budget Actuals |
| **Enter it for me** | See *Automatic entry* |

A day that a month does not have (the 31st, say) falls on that month's last
day. *Twice a month* means the day you give and the one 15 days from it.

**Amounts that vary.** For a water bill, choose *Varies*. Argent then asks for
the actual amount when you pay it. The amount in the list is the one you
typed, or, if you choose *estimate*, the average of the last payments (1 to
12, as you choose).

**Automatic entry.** Tick **Enter it for me** for a debit order that always
goes off. Argent enters it by itself the given number of days before it is
due, when it opens and every hour while it is open, and says so in the
status bar. Occurrences it missed while it was closed are entered too, on their own
dates. **Edit → Undo** takes them back. A bill that varies is entered with
its expected amount.

### Changing one

Select it and click **Edit Selected…**, or double-click it. What was already
paid stays as it is. A new date or frequency applies from the next
occurrence. To see bills that are further away, or that have ended, choose
**All bills** at the top right; the list otherwise covers the next 45 days.

### Due-date semantics (important)

- A missed occurrence **stays in the list as overdue**, in red, until you
  pay or skip it. If you missed several months, they come up one at a time,
  oldest first. Months from before you created the bill are never overdue.
- **Pay Selected posts the transaction on its due date**, not on today.
  History stays truthful — last month's debit order lands on the first of
  last month even if you clicked on the ninth.
- **A paid occurrence cannot be paid twice.** After posting, the item's
  next due moves on, and paying *that* posted occurrence again is
  refused with "bill is due 2027-01-05, not 2026-12-05"-style messages.
  This guard is deliberate: a double-posted debit order is exactly the
  silent corruption a finance app must never allow.
- **Skip Selected** advances one occurrence without posting (use when a
  debit order bounced or was waived). Skipping is reversible
  in spirit — the item simply rolls forward.
- Selecting several items and pressing **Pay Selected** posts them all,
  continuing past failures, and summarises what posted and what didn't.
- Deleting a bill removes the reminder —
  its already-posted transactions are ordinary rows and stay.
- A bill with **no account** is tracked (it appears in the list) but
  cannot post — assign an account when you want it writing transactions.

### The recommended rhythm

On payday: open Bills & Deposits, check the upcoming list against your
bank's real debit orders, **Pay** the ones that have gone off, **Skip**
any that didn't, and reconcile at month end as usual.

---

## 12. Loans

**Loans → Loans…** tracks amortizing loans — a car loan, a personal loan,
a home loan with fixed term.

![The Loans window with its schedule](../screenshots/08-loans.png)

### New Loan…

- **Name** (e.g. "Car")
- **Principal** — the original amount borrowed.
- **Annual interest rate** — as a percentage number: `10.5` means 10.5% a
  year. Internally it's divided by 12 for the monthly rate.
- **Term** — months (60 = five years).
- **Start date** — when the first period begins.
- **Pay from account** — optional; if set, each recorded payment
  also writes a withdrawal transaction (memo "Loan payment #n") so your
  bank balance reflects it.

The window's loan selector shows each loan's remaining balance. Selecting
a loan shows:

- a **summary** — balance, monthly payment, payments made/remaining,
  interest paid and interest still to come;
- the **remaining schedule** — payment number, due date, payment,
  interest, principal, declining balance, one row per upcoming month.

**Edit Loan…** changes any of these, for example when the interest rate moves.
Payments already recorded keep their interest and principal; the schedule is
worked out again from the balance.

### Loans and net worth

What you still owe on every loan is subtracted from net worth, from one month
before the first payment. So recording a payment lowers net worth only by its
interest. Versions before V0.19 left loans out, so your net worth is lower
now than it was there. If you also keep the same debt in a credit card or
liability account, it would count twice: keep it in one place.

A loan brought over from a Microsoft Money file has an account of its own
that holds the balance. It counts there, once, and a payment appears as a
transfer to that account plus the interest.

### How the numbers work

- The **monthly payment** comes from the standard amortizing formula
  (`P·r / (1 − (1+r)^−n)`) — cross-checked against the closed form.
- Each due date advances one calendar month from the start, clamped to
  month ends (a loan starting 31 January has payments on the 28th/29th of
  February, the 31st of March…).
- Interest each period = balance × monthly rate, rounded down to the
  cent; the rest of the payment is principal.
- The **last payment absorbs rounding dust**: what rounding leaves unpaid
  at the end of the term goes into the final payment — never a phantom 61st
  row. After extra principal, the last payment is simply smaller.
- If the interest for one month exceeds the configured payment, the
  schedule stops rather than pretending the loan amortizes.

### Recording a payment: **Record Payment…**

1. Enter the **date** (today unless you change it) and the payment amount.
   If the amount differs from the schedule's payment
   (rate changes, bank rounding), that's fine — the split is recomputed
   from the *actual* amount.
2. Optionally enter **extra principal** (leave blank or 0 for none).
   Extra principal is applied *after* that month's interest, directly to
   the balance, and shortens the loan: the payment stays the same, the
   term shrinks.
3. The payment is recorded with its number and date, and (if linked)
   posted to the account as a withdrawal.

Guards, in the order you'll meet them:

| Situation | Result |
|---|---|
| Payment smaller than the month's interest | Refused: "payment does not cover this month's interest" |
| Payment exactly pays off the loan | Loan closes; balance 0; further payments refused |
| Payment **larger** than payoff | **Capped at the exact payoff** (interest + balance). The account is debited only for what the loan absorbed. |
| Paying a closed loan | Refused: "loan already paid off" |

The schedule regenerates from the current balance each time, so extra
principal is reflected instantly.

### Deleting a loan

**Delete** removes the loan and its schedule from the list. Payments
already posted to accounts are ordinary transactions and stay. If you
delete by accident, restore a backup (Section 15).

---

## 13. Investments

**Investing → Portfolio…** tracks securities — shares, ETFs, unit trusts —
inside **investment-type accounts**.

![The Portfolio window](../screenshots/06-portfolio.png)

### First: the account

Create an **Investment** account (Section 4). Its opening balance is the
*uninvested cash* in the brokerage. Money flowing in/out of the
brokerage is ordinary transactions or transfers, as with any account.

### Recording trades

Select the account at the top of the Portfolio window.

- **Buy…** — units (any decimal, e.g. `12.5`), **price per unit**, fee
  (default 0.00), date. Cash leaves the account by
  `units × price + fee`.
- **Sell…** — same fields. You cannot sell more units than you held in
  that account on the date of the sale; the guard tells you how many. Proceeds
  `units × price − fee` return as cash.
- **Dividend…** — a cash amount into the account (no units).

Prices per unit can have up to six decimals (`1.2345`), as unit trusts
do; only the total is rounded to cents.

All trades carry the date you enter — Argent never silently re-dates
them. Guards: units and price must be positive, fees non-negative, and
selling into negative holdings is refused outright rather than allowed
to poison the cost basis.

### Prices

Securities are valued at their **latest recorded price** (for net worth,
holdings and reports).

- **Update Prices…** — enter one security's price by hand, or import a
  CSV: `symbol,price` (dated today) or `symbol,price,date`, either column
  order (`symbol,date,price` also detected), any money format per price.
  Pick day/month or month/day for dates like `03/04/2026`. Prices with a
  decimal comma need quotes or semicolon-separated columns; otherwise
  `12,50` is ambiguous and the file is refused.
  A genuine header row (`symbol,price,date`) is skipped; a *malformed*
  first data row is an error, not a header. Existing prices for the same
  date are updated (not duplicated). The whole file is one transaction —
  a bad row rejects the batch.
- The **price-history chart** plots the selected security over its
  recorded dates.

### The holdings grid

Per security: units held, average cost basis, current market value,
**unrealized** gain/loss (would you win or lose if you sold now) and
**realized** gain/loss (what you actually banked on past sells). Each
gain/loss column colours red independently when negative.

### How gains are worked out

When you sell part of a holding, its cost depends on which units you count as
sold. **Share gains**, at the top right of the Portfolio window, offers both
usual methods:

- **Weighted average cost** — every unit costs the average of what you paid.
  This is how a new file starts, and how earlier versions worked.
- **First in, first out** — the oldest units are sold first, at what they
  cost.

Example: you buy 10 at R100 and later 10 at R200, then sell 10 at R300. By
average cost (R150) the gain is R1,500; by first in, first out it is R2,000.
The units you keep make up the difference when you sell them.

The choice applies to the whole file, past sales included, and changes
nothing else: you can switch back and forth. First in, first out is counted in each
account separately. Ask which method your tax authority accepts.

**Net worth** (Section 14) automatically includes the market value of all
holdings at latest prices, in every account, closed or not.

---

## 14. Reports

**Reports → Reports…** — three standard reports and those you make
yourself, each with a **chart tab** and a
**data tab** (the raw numbers). Parameter pickers adapt per report:
month+year for spending, year for cash flow, and month ranges
("Last 6 / 12 / 24 months") for net worth.

### Spending by Category (pie)

![Spending by Category report](../screenshots/03-spending-by-category.png)

- **What it answers:** where did the money go?
- **Parameters:** month.
- **Rules:** transfers and income are excluded; refunds reduce their
  category's total.
  Uncategorised withdrawals are gathered into an **"Uncategorized"**
  slice so nothing hides. Expense categories by their nature; the pie
  is shares of the total spend.
- **Data tab:** Category | Amount.

### Cash Flow (grouped bars)

![Cash Flow report](../screenshots/04-cash-flow.png)

- **What it answers:** income vs expenses, month by month.
- **Parameters:** year.
- **Rules:** per calendar month, the category decides the side: a refund
  into an expense category lowers expenses, and a withdrawal from an income
  category lowers income. Uncategorised amounts go by their sign; transfers
  excluded.
- **Data tab:** Month | Income | Expenses | Net.

### Net Worth (line)

![Net Worth report](../screenshots/05-net-worth.png)

- **What it answers:** what am I worth, over time?
- **Parameters:** Last 6 / 12 / 24 months.
- **Rules:** month-end snapshots at **real calendar month ends**
  (not "day 31 of a 30-day month"); all accounts signed (credit-card
  debt subtracts, a card in credit adds); **plus** securities at latest
  price, **minus** what is owed on loans (Section 12). Closed accounts are
  included.
- **Data tab:** Month | Net Worth.
- Negative net worth is charted properly (the axis follows the data
  below zero).

### Reports of your own

**New…** makes a report the way you want it and keeps it in the list:

- **Shows** — spending, cash flow or net worth;
- **Period** — this or last month or year, the last 6, 12 or 24 months, which
  move along with the calendar, or fixed dates of your own;
- **One line for each** (spending) — subcategory, main category or payee;
- **Only these accounts**, **Only these categories** — tick what to include. Tick nothing to
  include everything. A category brings its subcategories along. A net worth
  report on some accounts leaves out the loans of the Loans window.

**Edit…** and **Delete…** work on your own reports; the standard three always
stay.

**Export as CSV…** saves the table of any report as a file that a spreadsheet
opens.

All figures derive from the same integer-cents store as the register —
a report can never disagree with the register by a rounding cent.

---

## 15. Undo and backups

### Undo

**Edit → Undo** takes back the last change, up to ten in a row. The menu
says what it will undo, e.g. *Undo Delete Account*. Everything done in one
visit to a window (Bills, Loans, Budget, Portfolio, Categories, Import,
Reconcile) is one step. Undo works until you quit; after that, use a backup.

### Automatic backups

Argent backs up your file by itself, in the folder **Argent Backups** next to
it:

- the first time you open it each day, before anything changes. The last 30
  of these are kept, and the first of every month for good;
- each time you quit.

They protect you from mistakes and from a damaged file, but they are on the
same disk. For a lost or broken Mac you need Time Machine, or a copy on
another disk:

### A copy for another disk

**File → Save Backup Copy…**

- You choose the destination path; Argent appends `.money` if you forget
  the extension. A good habit: `finances-2026-11-29.money`.
- The copy is written with SQLite's **backup API** — a consistent
  snapshot that is **safe to take while the app is open and the file in
  use**. No need to close anything.
- The status bar confirms "Backup saved: …". If the write fails (disk
  full, permissions), you get an error, not silence. The file you have open
  cannot be its own backup.

### Restoring

**File → Restore from Backup…** lists the automatic backups; pick one, or
choose **Other File…** for a copy you made yourself. Argent keeps what you had
before in the backup folder, so a restore can itself be taken back. If your
file cannot be opened at all, Argent offers the same list when it starts.

To only look at a backup, open it with **File → Open…**, then open your own
file again afterwards. Old files opened by
newer Argent versions migrate on open, so a year-old backup still opens
in today's version.

### Who can read your file

Only your own user account on the Mac: Argent sets this on the file and its
backups. The file is not encrypted, so also turn on FileVault (System
Settings → Privacy & Security, or System Preferences → Security & Privacy on
macOS 12), and take care where you send copies.

---

## 16. Money amounts and dates

### Amount formats, everywhere

Every amount field — entry form, dialogs, budget cells, reconcile
statement balance, loan prompts, bill amounts, trade prices, import
files — accepts the same formats:

| You type | Understood as |
|---|---|
| `150` | R150.00 |
| `150.00` | R150.00 |
| `150,00` | R150.00 (decimal comma) |
| `1 500.00` or `1,500.00` or `1.500,00` | R1,500.00 / R1,500.00 / R1.500,00 (thousands handled) |
| `R 150` / `ZAR 150` | R150.00 |
| `-R 25.00` / `(1,234.56)` / `1,234.56-` | negative R25.00 / R1,234.56 / R1,234.56 |

The parser is exact (decimal arithmetic, half-up rounding to the cent) —
never binary floating-point — so `1,234.56` is precisely 123456 cents.
Amounts are stored as integer cents: **no rounding drift, ever**, and the
register, budget actuals and every report necessarily agree to the cent.

The Deposit/Withdrawal (or Bill/Deposit) selector decides the *sign*;
typed minus signs are honoured to match the selector.

### Dates

- Everywhere: real calendar dates in `YYYY-MM-DD`, validated — `2026-02-30`
  and `2026-13-01` are refused, not guessed into something else.
- QIF/CSV import dates are parsed per your chosen day/month order;
  dotted (`2026.1.5`), quoted (`'5/1'26`) and ISO forms are recognised.
- OFX dates with impossible components (`20261345`) are refused.

---

## 17. The monthly rhythm

Features are easy; habits are the hard part. This section sequences
everything into the routine Argent was designed around. Money's own
workflow, adapted.

### Daily (30 seconds)

- Type the day's card/cash spending into the account's entry form, or
  import nothing yet — just record as you go. The payee memory means
  most rows need only date, payee, amount, Add.
- Anything you're unsure about, type a memo. Future-you reconciling at
  month end will thank you.

### Weekly (5 minutes)

- **File → Import…** the week's bank statement into the matching
  account (dedup on — overlapping weeks are harmless).
- Scan the preview for payees the bank mangles (card machine names);
  fix categories via Edit Transaction on the strays. The payee memory
  learns each fix.
- Enter any transfers you made (card payment, savings sweep) — remember
  the Transfer selector, so they don't pollute spending.

### Monthly (30–45 minutes, the heart of it)

1. **Bills → Bills & Deposits…** — reconcile the reminder list against
   reality: **Pay** what went off, **Skip** what didn't (bounced debit
   orders happen), **Edit** what changed (insurance repriced), **New** for anything new.
2. **File → Import…** the final statement of the month.
3. **Account → Reconcile Account…** for each active account: statement
   balance in, Check All, untick strays, difference **0.00**, Finish.
4. **Loans → Loans…** — Record Payment for the bond/car (extra
   principal if you're ahead of schedule; the schedule shortens live).
5. **Investing → Portfolio…** — Update Prices for your holdings (paste
   the month-end CSV). Net worth now reflects reality.
6. **Budget → View Budget…** — read last month's variance; **Copy
   Previous Month's Budgets** into the new month; adjust.
7. **Reports → Reports…** — three questions: did spending match the
   pie? is net income (saving rate) positive and stable? is net worth
   on the line you expect?
8. **File → Save Backup Copy…** — name it with the month
   (`finances-2026-11.money`). A reconciled month is now set in stone.

### Yearly

- Annual subscriptions/policies: create yearly bills for them, so they
  do not surprise you.
- Re-read Insurance and Bank Charges categories for creep; prune the
  category tree of things you never use.
- Archive old statement files; keep the `.money` backups forever
  (they're small).

### If you fall behind

Don't binge-reconcile three months in one sitting. Do one month per
session, in order: each statement needs its own reconciliation pass so
the "last reconciled balance" chain stays intact. The difference
arithmetic does the checking; your job is just to close one statement
before opening the next.

---

## 18. Recipes: the awkward cases

The reference chapters explain mechanisms. This chapter is for the
situations that actually make someone open a manual. Each recipe states
the right move and why it's right *for this program*.

### A refund from a shop

**Record it as a Deposit with the same expense category as the
original purchase** — e.g. deposit, Pick n Pay, *Food : Groceries*.

Why: expense categories sum signed amounts, so the refund *subtracts*
from the month's spending. Budget Actual goes down by the refund,
the spending report's Groceries slice shrinks — exactly true. Do **not**
categorise it as income: it isn't income, and it would inflate your
saving rate on the Cash Flow report.

### A salary increase

**Edit the salary deposit** and change its amount (Section 11). What was
already posted keeps the old amount, which was correct at the time.

### An annual premium (insurance, licences, school fees paid yearly)

Create the bill with **How often** set to *Yearly* and the next date it falls
due. It appears in the list 45 days ahead; **All bills** shows it all year.
The spending report will show the spike in that month, which is honest.

### The bank changes the debit order date

**Edit the bill** and set **Next due** to the new date. The occurrences
already posted are ordinary transactions and stay.

### A debit order bounced / was reversed

Two sub-cases:

- **You paid it via Pay Selected and the bank later reversed it:**
  right-click the posted transaction in the register → Delete
  Transaction. The bill's next due has already rolled forward, so next
  month happens normally. (The occurrence is "spent" from the bill's
  perspective, but the money is back in your account and the register
  is the truth.)
- **You skip it on purpose this month:** select the bill → **Skip
  Selected**. The due date rolls forward and no transaction is written.

### Correcting a categorisation mistake in old history

Right-click → Edit Transaction… fixes any ordinary transaction, any
time, reconciled or not. Reports and budget actuals recompute from the
data, so last month's pie can be corrected today. If the wrong payee
*memory* caused it, make the edit, then enter one more correct
transaction for the same payee so the memory re-learns (Section 7).

### Year end

**There is no year-end closing process — deliberately.** Nothing needs
"closing": budgets are per-month, reconciliation is per-statement, and
the net-worth chart simply keeps rolling. Recommended at each year
boundary:

1. a backup named with the year (`finances-2026.money`) — your yearly
   archive point;
2. skim the category tree for things you never used (Section 7);
3. glance at the Cash Flow report for the full year — the annual
   saving rate is the single number worth knowing.

### Handing the file to an accountant

The `.money` file is a plain SQLite database (Appendix C) — any
accountant (or you) can open it read-only with any SQLite tool and see
every transaction. The Reports window's data tabs (Category | Amount,
Month | Income | Expenses | Net, Month | Net Worth) can be saved for a
spreadsheet with **Export as CSV…**.

---

## 19. For the family tech supporter

This software was built as a gift, which means someone specific gets
the support calls. This section is for that person. Five minutes of
reading here saves an hour of guessing on the phone.

### First questions to ask (in this order)

1. **"What does the status bar say?"** — balance of the selected
   account. If the number looks right for that account, the data is
   probably fine and it's a display/perception issue.
2. **"What exactly did you do just before it went wrong?"** — the app
   refuses rather than guesses (Appendix B), so there is almost always
   a message on screen. Ask them to read it verbatim; every message
   this program produces is in the Troubleshooting table (Section 22).
3. **"Can you still open the file?"** — if yes, **File → Save Backup
   Copy…** immediately, before anything else. Now nothing that follows
   can make it worse.

### Remote diagnosis kit

- **The version**: the manual header names the version the docs match;
   `git log -1` or `grep version pyproject.toml` in the checkout.
- **The test suite** (safe on a copy, no Qt needed for core tests):
   `python3 run_tests.py` — a green run rules out data corruption in
   the program logic.
- **A single-number health check** (read-only, Section Appendix C):
   sum of all transactions, to compare against expectations.
- **The file itself**: a `.money` file copied via email/iCloud is a
   complete snapshot — you can open the copy on your own Mac and see
   exactly what they see, without touching theirs.

### The repair toolkit, in order of preference

1. **Edit Transaction / Delete Transaction** — most problems are one
   row. Refusals (transfer legs, trades) always come with a message
   naming the reason.
2. **Clear Reconciliation** — for statement-level mistakes; nothing is
   deleted, the whole account just goes back to "cleared" and one fresh
   reconcile fixes it.
3. **Restore a backup** — backups are complete files; rename over the
   working file with Argent closed. Their cadence (Section 17, step 8)
   determines how much is lost.
4. **Start a fresh file with today's balances** — the honest last
   resort; the Section 20 "fresh start" advice applies to recovery
   too. History is nice; *correct going forward* is what matters.

### Standing advice to give the user

- "Reconcile and back up monthly; everything else is optional."
- "When the app refuses, it's telling you what it needs — read the
  box."
- "Never edit the file with anything except Argent."

---

## 20. Moving from Microsoft Money

Argent reads Money's own files, so Money does not need to be installed.

### Bringing over a Money file

1. Copy your `.mny` file to the Mac.
2. **File → Open Microsoft Money File…** and choose it. If it has a password,
   Argent asks for it.
3. Choose a name for the new Argent file. Argent fills it, opens it and tells
   you what came over and what needs your attention.

The Money file is only read, never changed. Argent was tested with files of
Money 2001, 2002, 2004, 2005 and Plus (2008, Sunset). An `.mbf` backup works if it is not
compressed; otherwise restore it in Money first and use the `.mny` file.

### What comes over

- **Accounts** with their opening balances and closed accounts as closed. An
  investment account and its cash account become one account.
- **Transactions** with payees, memos, numbers (in the memo), cleared and
  reconciled marks, splits and transfers. Void ones come over as 0.00.
  A transfer inside a split becomes a transfer of its own.
- **Categories**, in place of the starter tree.
- **Investments**: securities you traded, trades, dividends and prices. Share
  counts are Money's, which already include share splits.
- **Loans** with monthly payments, and the payments made so far.
- **Bills and deposits**. None of them enters itself until you turn that on. In an
  old file they are long overdue: delete the ones you no longer need, and
  edit the next due date of the others.

Argent compares each account's balance with the Money file and names any
account where they differ. Check a few balances and holdings in Money
yourself before you rely on the new file.

### What does not

- Budgets, Money's saved reports, attachments and online settings.
- Employee stock options. Argent names the ones it left out.
- Scheduled investment purchases, and scheduled payments of a loan: record
  those in the Loans window.
- The categories of a *scheduled* transaction that is split; it comes over
  with its total.
- Several currencies: amounts come over unconverted, with a warning.

### If the file cannot be read

Export from Money instead: **File → Export**, *Loose QIF*, one account at a
time. Then, in Argent:

1. **Create every account first**, with an opening balance of `0.00` — the
   QIF history *is* the balance history. Transfers name their other account
   as `[Name]`, and an account that is missing refuses the import.
2. **File → Import…**, choose the account and the QIF file, and check the date
   order in the preview (Money exports US-style `m/d/yyyy` unless you changed
   it). Leave dedup on.
3. Repeat for each account. Categories are matched by name (`Parent : Child`).

Investments, loans and bills do not come over this way; enter them by hand.

### Splitting the difference (the honest advice)

You do not need ten years of history in Argent. Two good options:

- **Everything** — bring over the Money file as above.
- **Fresh start** — create accounts with *today's* opening balances,
  reconcile the first statement, and let the old Money file sit
  untouched as an archive. Most people choose this after seeing how
  much of old history they never look at.

---

## 21. Tutorial: your first hour in Argent

This tutorial builds a realistic file from scratch and exercises every
feature, including the guards. Follow it in order. Expected balances are
given at each step so you can check as you go.

### Step 1 — Start a file and create accounts

```bash
python3 -m argent ~/Documents/tutorial.money
```

Create three accounts (**File → New Account…**):

| Name | Type | Opening balance | Why |
|---|---|---|---|
| `ABSA Current` | Checking | 12,500.00 | day-to-day |
| `Capitec Savings` | Savings | 45,000.00 | emergency fund |
| `VISA Card` | Credit | -3,200.00 | what you owe — negative |

After the third one, click through the tree: the heading shows each
account's name and type, and the status bar shows its balance. If the
card shows −R3,200.00 and current shows R12,500.00, you're consistent
with the bank.

### Step 2 — Enter a week of spending

With `ABSA Current` selected, fill the bottom form (date, payee, amount,
direction) and press **Add** for each row:

| Date | Payee | Amount | Direction | Category |
|---|---|---|---|---|
| today − 5 | Pick n Pay | 850.40 | Withdrawal | Food : Groceries |
| today − 5 | Shell | 900.00 | Withdrawal | Transport : Fuel |
| today − 3 | Spar | 210.55 | Withdrawal | *(leave blank — watch it auto-fill)* |
| today − 2 | Salary Co | 28,000.00 | Deposit | Income : Salary |
| today | Netflix | 99.00 | Withdrawal | Entertainment |

The *Spar* row shows the flip side of **payee memory**: Spar is a
*different* payee from Pick n Pay, so its category stays blank (new
payee, no memory yet). Now type *Pick n Pay* once more (R100,
Withdrawal): the category fills itself in. That's the memory at work;
delete the extra row afterwards (right-click → Delete Transaction).

Fix a mistake on purpose: right-click the Shell row → **Edit
Transaction…**, change 900.00 to 90.00, OK. The balance column below that
row gains R810.00.

Register balance after this step: 12,500.00 + 28,000.00 − 850.40 − 90.00 −
210.55 − 99.00 − 100.00 = **R39,150.05** (the R100 probe row included;
R39,050.05 if you deleted it).

### Step 3 — Record a transfer

Move R2,000.00 from current to savings:

1. Select `ABSA Current`.
2. Payee `Monthly saving`, amount `2000`, direction **Withdrawal**.
3. Transfer selector → `Transfer to Capitec Savings`.
4. **Add.**

Click `Capitec Savings`: the matching deposit is there, labelled
`Transfer from ABSA Current`. Now open **Reports → Reports…**, Spending
by Category for this month: `Monthly saving` appears **nowhere** —
transfers are not spending. That's the whole point of recording them as
transfers.

Balances: current **R37,150.05** (or R36,050.05), savings
**R47,000.00**. Net worth is unchanged.

### Step 4 — Categories and a budget

**Budget → Categories…** — browse the starter tree; add
`Kids : School fees` if you like (Add, pick the parent, name it).

Then **Budget → View Budget…**, pick this month, and type into
Budgeted cells (click a cell, type, Enter): Groceries `4,000`, Fuel
`2,500`, Entertainment `300`, and under Income: Salary `28,000`.
Actual/Variance fill in as you type.

Now spend more on purpose: enter a grocery transaction of R500.00
(Pick n Pay, Withdrawal). Reopen the Budget window: Groceries' variance
has dropped by R500 and the row is on its way to red; push Actual past
Budgeted and the row shows red Over-budget. Delete the probe row.

Press **Copy Previous Month's Budgets** and switch months: the clone
appears instantly — that's your monthly rhythm.

### Step 5 — The credit card

Select `VISA Card` and enter: payee `Webers`, amount 740.00,
**Withdrawal**, category `Food : Dining Out`. The balance drops to
**−R3,940.00** (you owe more).

Pay the card: select `ABSA Current`, payee `Card payment`, amount
`1000`, **Withdrawal**, Transfer selector → `Transfer to VISA Card`.
Check both accounts: current −R1,000, card now **−R2,940.00**. No expense
was recorded — the dinner was the expense, this is just money moved.

### Step 6 — Reconcile

**Account → Reconcile Account…** on `ABSA Current`. From your bank
statement (imaginary in this tutorial), the ending balance is:

```
12,500.00 + 28,000.00 − 850.40 − 90.00 − 210.55 − 99.00 − 2,000.00 − 1,000.00
= 36,150.05
```

Type `36150.05` as the statement balance (or whatever matches what
you've actually entered — add up your register's Balance on the last
row and use that). Tick the rows (or **Check All**). The difference
reads **0.00**; press **Finish Reconcile**. Every ticked row now shows
**R**.

To see the undo hatch: **Account → Clear Reconciliation…** — every **R**
reverts to **C**, nothing deleted. Reconcile again to restore.

### Step 7 — Bills

**Bills → Bills & Deposits…** → **New Bill / Deposit…**:

- *Rent*: bill, payee `Landlord`, 11,500.00, day 1, account
  `ABSA Current`, category `Home : Rent`.
- *Salary*: deposit, payee `Salary Co`, 28,000.00, day 25, account
  `ABSA Current`.

The list shows the next occurrence of each. Select
*Rent* → **Pay Selected**: the transaction appears in `ABSA Current`
**on its due date**, and the list moves on to next month, so the same
occurrence cannot be paid twice.

Try **Skip Selected** on *Salary*: its due date rolls forward a month,
no transaction written.

### Step 8 — A loan

**Loans → Loans…** → New Loan…: `Car`, principal `180,000.00`, rate
`10.5`, term `60`, start date `2026-06-01`, post to `ABSA Current`.
Select it: the schedule shows 60 numbered payments, balance declining to
zero — the final payment absorbs the rounding dust, no phantom row 61.
The monthly payment is about **R3,868.90**; note the summary line's
interest-paid/interest-to-come totals.

**Record Payment…**: accept the schedule payment (or type it), leave
extra principal blank. The payment posts to `ABSA Current` as
`Loan payment #1`.

Now **Record Payment…** with `999999` — a wild overpayment. Instead of
taking R999,999 out of your account, Argent **caps the payment at the
exact payoff**: check the loan (balance 0, closed) and the account (only
the payoff amount left it). This is the V0.15.2 guard doing its job.

### Step 9 — An investment

Create an **Investment** account `Broker`, opening balance `20,000.00`
(the cash waiting to be invested). **Investing → Portfolio…**, select
`Broker`:

1. **Buy…**: security `ALSI`, units `100`, price per unit `180.00`, fee
   `100.00`. Cash drops by R18,100.00.
2. **Update Prices…**: import a CSV file with
   `symbol,price` then `ALSI,187.50` (or type it by hand).
3. The holdings grid: 100 units, cost R18,100.00, market value
   R18,750.00, **unrealized +R650.00**, cash ≈ R1,900.00.
4. **Sell…** `500` units — refused: "cannot sell 500 units: only 100
   held in this account". Sell `50` at `187.50` to see realized gain
   (+R325.00) appear in its own column, coloured independently.

Check **Reports → Net Worth**: the broker's market value is in, the
credit card subtracts, and so does whatever is still owed on loans (the
car loan was paid off in Step 8).

### Step 10 — Read your position

**Reports → Reports…**:

- **Spending by Category** (this month): your pie; "Uncategorized"
  slices any unassigned withdrawals — never silent.
- **Cash Flow** (this year): income vs expense bars; the Net column is
  your saving rate.
- **Net Worth** (Last 12 months): the line; hover the data tab for exact
  month-end figures.

### Step 11 — Import a real statement

Ask your bank for a QIF or CSV export. **File → Import…**, choose
`ABSA Current`, pick the file, check the preview (CSV: verify the column
mapping and the day/month order; QIF: verify the date order), leave
**Skip duplicates** on, **Import**. The summary reports imported and
skipped counts. Import the *same file again*: "Imported 0" — the dedup
guard held. Then reconcile as in Step 6.

### Step 12 — Back up

**File → Save Backup Copy…**, save as
`tutorial-2026-11-29.money`. Open it with a second launch to prove it
works:

```bash
python3 -m argent ~/Documents/tutorial-2026-11-29.money
```

Everything is there — accounts, budget, loan, securities, reports.

You've now used every feature. Delete `tutorial.money` when satisfied and
start your real file exactly the same way.

---

## 22. Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| **"Select an account first."** | The entry form needs an account selected in the tree. Click one. |
| **"Amount must be a number."** | The amount didn't parse — check for stray characters; formats are in Section 16. |
| **"Enter a payee and an amount."** | Both fields are required for a transaction. |
| **"Choose a different account to transfer to."** | The Transfer selector is on the account you're already in. |
| **"Transfer account 'X' does not exist. Create the account first, then import."** | A QIF `[X]` line names an account you haven't created. Create it (exact name), re-import. |
| **Reconcile difference won't reach 0.00** | The difference *is* the unexplained amount. Look for a missing/extra transaction of exactly that size, or a mistyped statement balance. Ticking is not stored until Finish — close, fix, reopen freely. |
| **Reconcile wrong from statement #2 on** | Did someone hand-edit **R** rows? Clear Reconciliation and redo from the last good statement. |
| **"bill is due YYYY-MM-DD, not YYYY-MM-DD"** | Pay Selected uses the *next* occurrence's date. If you skipped or already paid, that date has moved. |
| **"bill is inactive"** | The bill was deactivated; reactivate or delete it. |
| **"payment does not cover this month's interest"** | The loan's monthly interest exceeds the amount entered; check the schedule's interest column. |
| **"loan already paid off"** | Balance is zero — nothing more to record. |
| **"cannot sell N units: only M held"** | Selling is capped at what the account held on the sale date. |
| **"units from this buy were sold later"** | Delete the sale first, then the buy. |
| **"This file covers several accounts…"** | Create an account for each name in the QIF file, or export one account at a time. |
| **Category won't delete** | It's in use (transactions, splits, budgets, payee memories, bills, subcategories); the message lists what blocks it. Reassign first. |
| **Account won't delete** | Survey the warning: loans/bills detach automatically, transfers partially survive — read Section 4 and back up first. |
| **Budget shows a 100× too-large amount** | You typed `150,00` in an older version; V0.14 fixed the decimal-comma budget cells — check the version, then correct the cell. |
| **Two Macs, one synced file** | Close Argent on one machine before opening on the other; let sync settle in between. Never run two copies on one file at once. |
| **A backup won't open** | It's a complete file — open it directly (`python3 -m argent backup.money`). If it was interrupted mid-write, use the previous backup. |
| **"… is damaged and cannot be read"** | Choose **Restore from Backup…** in the message. The damaged file is kept in the backup folder. |
| **"… is not at … any more"** | The file was moved or renamed. Choose **Open Another File…** and find it. |
| **"… is already open in another Argent window"** | Use the window that is open, or quit it first. |
| **"… was last used with a newer version"** | Install the latest Argent. |
| **"Something went wrong"** | The last action was cancelled and your saved data is safe. The message names a log file to send to whoever helps you. |

For the person who helps: the test suite (`python3 run_tests.py`) is the
fastest health check of the program itself.

---

## 23. Frequently asked questions

**Where is my data?**
In the one `.money` file you started the app with. Copy it, and you've
copied everything: accounts, transactions, budgets, loans, bills,
securities, prices, categories, payees.

**Can I use it on two Macs?**
Yes — but never simultaneously on a synced file (Section 22). One Mac
at a time, sync in between.

**A transfer appears in both accounts — is it double-counted?**
No. The legs are linked and excluded from spending, cash flow and
budget figures. Net worth counts the money once, wherever it sits.

**I deleted one leg of a transfer. What happened to the other?**
It survives as an ordinary transaction (no longer marked as a
transfer). Check both accounts; prefer Clear Reconciliation → re-enter
when cleaning up a bad transfer.

**Why is my budget red?**
For expense categories, variance = budget − actual; red means
overspent this month.

**Does Argent track VAT/tax?**
No. It's a personal money manager in Money's image, not a tax tool.

**Can I track a foreign-currency account?**
You can type amounts in any currency, but a file is single-currency in
practice — no conversion (Section 2).

**Does Argent connect to my bank?**
No, permanently by design. Import statements — that is how Money Plus
Sunset itself was used.

**Why do imported transactions show C and typed ones blank?**
Imports come from a statement (the bank has seen them: cleared). Typed
rows are yours until a statement confirms. Reconciliation promotes both
to R.

**What happens to old files in new versions?**
They migrate on open (tables/columns added). Back up first anyway;
never edit a `.money` file with another tool.

**Why is my net worth lower after the update to V0.19?**
Because what you owe on loans now counts (Section 12).

**Can I have more than two category levels?**
No — Money had two (parent and child), and Argent matches. Use the
payee/memo for finer detail.

**Something feels wrong in a report.**
Check the rules in Section 14 first (transfers excluded, Uncategorized
slice, signed accounts, real month ends) — they're all deliberate and
Money-like. If a number genuinely disagrees with the register, that's a
bug: run the suite and report it.

---

## 24. Glossary

| Term | Meaning |
|---|---|
| **Account** | A pot of money, or something you own or owe |
| **Opening balance** | The account's balance the day you start using Argent |
| **Register** | The transaction grid for one account |
| **Payee** | The counterparty on a transaction; remembered with its last category |
| **Category** | Two-level income/expense classification (`Food : Groceries`) |
| **Split** | Dividing one transaction across categories (Section 5) |
| **Transfer** | Money moving between your accounts; two linked legs; never income/expense |
| **Cleared (C)** | Seen on a statement; statement not yet balanced |
| **Reconciled (R)** | Proven against a finished statement |
| **Reconciliation** | The monthly matching exercise against the bank statement |
| **Bill / Deposit** | A repeating item that posts a transaction |
| **Occurrence** | One due date of a bill/deposit |
| **Amortization** | A loan paying interest-first, principal rest, balance declining to zero |
| **Average cost basis** | Weighted-average purchase cost of a holding |
| **First in, first out** | Counting the oldest units as sold first |
| **Unrealized gain/loss** | What a holding would gain/lose if sold at the latest price |
| **Realized gain/loss** | Gain/loss actually banked on past sells |
| **Net worth** | All account balances (signed) + securities at latest price − what is owed on loans |
| **Variance** | Budget vs actual: expenses budget−actual, income actual−budget |
| **Dedup** | The import guard that skips rows exactly matching existing transactions |
| **Atomic** | All-or-nothing: an operation either fully happens or not at all |

---

## Appendix A: The starter category tree

Every new money file is seeded with this tree (the exact names — rename
freely, but imports match by these names). A category with children is
a parent: it organises; prefer the **leaves** for transactions and budgets.

**Expense categories**

```
Expenses                    (parent)
  Bank Charges
  Entertainment             (leaf — has no children, so it can be
                             assigned directly; add children like
                             Subscriptions if you want finer control)
  Food
  Health
  Home
  Personal
  Transport
  Uncategorized
Food
  Dining Out
  Groceries
Home
  Insurance
  Rent/Mortgage
  Utilities
Transport
  Fuel
  Vehicle
```

**Income categories**

```
Income                      (parent)
  Interest Income
  Other Income
  Salary
```

Two-level maximum, like Money. The `Expenses` parents exist so you can
hang new children (`Expenses : Gifts`) without crowding the top level;
the `Food :`, `Home :` and `Transport :` groups exist because those are
where the monthly money actually goes.

---

## Appendix B: Every integrity guard, catalogued

Argent's design philosophy: *the program refuses, it never guesses.*
This is the complete catalogue of what it will not do, in the order you
might meet it. Each of these was once a real bug in some personal
finance app; each has a regression test.

### Accounts

| Refusal | Why |
|---|---|
| Duplicate account name | Two accounts with the same name would make transfer targets ambiguous |
| Empty account name | |
| Invalid account type | Only the types in Section 4 exist |
| Deleting an account that holds the balance of a loan from Money | The loan would lose what is owed |
| Deleting an account | Allowed, but warns first: transactions go with it; loans/bills detach and survive; transfer legs in *other* accounts survive as plain rows |

### Transactions

| Refusal | Why |
|---|---|
| Invalid date (`2026-02-30`, `20260115`, `2026-W03-1`) | Every report compares ISO date strings; a malformed date silently poisons months |
| Non-integer cents | Money is stored as exact integer cents; floats would drift |
| Split parts that do not add up to the transaction | Reports would disagree with the register |
| Invalid status (only blank/C/R allowed) | Status drives reconciliation math |
| Editing a transfer leg | One side would silently disagree with the other |
| Editing an investment trade | Holdings/gains are derived from trades |
| Zero/negative transfer amount | Direction carries the sign |
| Transfer to the same account | Meaningless; refused outright |

### Transfers and deletion

| Behaviour | Why |
|---|---|
| Deleting one transfer leg leaves the other as a plain transaction | The survivor must not dangle; it's yours to keep or delete |
| Account deletion unlinks transfer pairs crossing the boundary | Otherwise the survivor references a deleted row |

### Import (all-or-nothing: one bad row refuses the whole file)

| Refusal | Why |
|---|---|
| Unparseable amounts (`abc`, `1e999`) | Exact Decimal parsing; infinity/huge exponents rejected, not silently stored |
| Impossible OFX dates (`20261345`) | See dates, above |
| QIF transfer to a missing account | A transfer to nowhere corrupts both balances; create the account first |
| QIF transfer to the imported account itself | Self-transfer is refused in the manual flow too |
| QIF record with `T` but no `D` (or vice versa) | A money movement without a date (or vice versa) is unusable |
| Unsupported QIF types (`!Type:Invst`) | Refused rather than half-imported |

### Bills

| Refusal | Why |
|---|---|
| Posting an occurrence that was already paid | The double-posted debit order — the classic silent corruption |
| Posting at any date other than the next due date | `last_posted` must never regress, or occurrences get skipped |
| Posting a bill that has ended | Nothing is due any more |
| Automatic entry without an account; a transfer to the same account; an end before the due date | It could never post correctly |
| Bill with no account | Nothing to post to |
| Day-of-month outside 1–31 | Clamped to month ends when the day doesn't exist |

### Loans

| Refusal | Why |
|---|---|
| Payment below the month's interest | The balance would *grow* while "paying" |
| Payment larger than payoff | **Capped at the exact payoff** (interest + balance): the excess would otherwise vanish from the account with no record |
| Payment on a paid-off loan | Nothing left to pay |
| Negative principal/rate/term | Nonsense input |
| Lowering the principal below what was already paid off | The balance would be negative |
| Impossible start date | Dates, above |
| Unknown loan id | APIs refuse rather than silently doing nothing |

### Investments

| Refusal | Why |
|---|---|
| Selling more units than held (per account, on the sale date), or deleting a buy that was sold | Negative holdings would poison the cost basis forever |
| Zero/negative units or price; negative fee | Trades must be real |
| Negative price on manual update | A negative valuation breaks net worth |
| Prices CSV: malformed first data row | Treated as an error, not silently skipped as a "header" |
| Prices CSV: unquoted decimal comma | `12,50` would be stored as 12.00 |
| Bad price row in a CSV batch | Whole batch refused, securities created for earlier rows removed |

### Budgets

| Refusal | Why |
|---|---|
| Month not `YYYY-MM` (`2026-1`, `2026-0`) | The month string is matched by prefix everywhere; a sloppy month matches the wrong rows |
| Copying a month onto itself, or an empty month | Would wipe the budget lines |

### Categories

| Refusal | Why |
|---|---|
| Deleting a category in use (transactions, splits, budgets, payee memories, bills, subcategories) | History would orphan; the message lists what blocks you |
| Duplicate names at the same level | Category matching is by name |

### Reconciliation

| Guard | Why |
|---|---|
| Starts from the last reconciled balance, not the opening balance | Statement #2+ would never balance otherwise |
| Clear Reconciliation only downgrades R → C | Never deletes; the redo is a fresh pass |
| Blank or unreadable statement balance refused | There would be nothing to check against |
| Difference shown live | You finish only at exactly 0.00 |

---

## Appendix C: Inside a .money file

For the curious (and for your peace of mind): a `.money` file is a
single **SQLite database** — an open, documented, thirty-year-old
format readable by hundreds of tools. Nothing proprietary, nothing
encrypted, nothing hidden. If Argent vanished tomorrow, your data
would still be trivially recoverable.

### The tables

| Table | Holds |
|---|---|
| `accounts` | name, type, opening balance, archived flag |
| `transactions` | the register: date, payee, memo, status (n/c/r), **signed integer cents**, category, transfer links, security/units/trade-kind for investments |
| `categories` | two-level tree, income flag |
| `payees` | names + last-category memory |
| `splits` | split lines per transaction (category, memo, cents) |
| `budgets` | one row per category per `YYYY-MM` |
| `securities` | symbols |
| `prices` | one price per security per date (cents, with a fraction where the quote has one) |
| `loans`, `loan_payments` | loan terms and the payments actually made |
| `bills` | recurring items: frequency, dates, automatic entry, last-posted date |
| `saved_reports` | the reports you made |
| `settings` | choices kept in the file, such as how share gains are worked out |

### The invariants the schema itself enforces

- every amount is an **integer number of cents**; only prices per unit may
  hold fractions of a cent, and `units × price` is rounded to whole cents;
- every date is a strict `YYYY-MM-DD` string, validated at the boundary
  before it is ever stored;
- `status` is constrained to `n`/`c`/`r` by the database itself;
- foreign keys are **on** (account, category, payee references), so a
  transaction can never point at a nonexistent account;
- transfer legs cross-link each other, which is what lets every report
  exclude them as a pair.

### Migrations

Opening an older file with a newer Argent adds whatever tables/columns
the new version needs, automatically, on open — the original V0.1 files
still open today. There is no way back: V0.18 refuses a file that V0.19
has opened (and you have backups — Section 15).

### Looking inside (optional, safe if read-only)

Any SQLite browser (or Python, which is built into macOS) can inspect
the file while Argent is closed:

```bash
python3 -c "import sqlite3; \
  c = sqlite3.connect('finances.money'); \
  print(c.execute('SELECT SUM(amount_cents) FROM transactions').fetchone())"
```

That prints the signed sum of every transaction in the file — one
number that happens to be a decent single-file health check.

---

## Appendix D: Deliberately missing, on purpose

A list of things you might look for, won't find, and should know were
left out consciously — with the workaround for each. (Everything here
is a deliberate decision at the time of writing, not an oversight.)

| Not in Argent | Workaround / rationale |
|---|---|
| **Register search or filter** | Scroll, or narrow by date via a report's data tab. (Planned for a future version.) |
| **Printing reports** | Export as CSV and print from a spreadsheet. |
| **Recording a share split** | There is no command for it. Sell all units and buy the new number back at the new price; the gain up to then then counts as realized. |
| **Automatic price downloads** | Paste or type month-end prices (Section 13); no internet, ever — by design. |
| **Multi-currency** | One file, one currency; one file per currency if you truly need both. |
| **Password / encryption on the file** | The file is unencrypted by design (recoverable forever); protect it with FileVault, as you protect everything else on the Mac. |
| **Searchable payee autocomplete** | Payees are free text; the memory auto-categorises but doesn't autocomplete names yet. |
| **Running the same file on two Macs at once** | Don't — one at a time (Section 22). |

*End of manual.*
