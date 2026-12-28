"""Reading Microsoft Money files and bringing them over."""

import lzma
import struct
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from argent.core.bills import Bills
from argent.core.investments import Investments
from argent.core.jet import PAGE, JetError, JetFile, PasswordError
from argent.core.loans import Loans
from argent.core.money_import import import_money
from argent.core.repository import Repository
from tests.harness import ArgentTestCase

SAMPLE = Path(__file__).parent / "data" / "money2008-pwd.mny.xz"


def cabinet(data: bytes, method: int = 0) -> bytes:
    """A Money backup: a cabinet with one file, as Money writes it."""
    blocks = [data[i:i + 0x8000] for i in range(0, len(data), 0x8000)]
    name = struct.pack("<IIHHHH", len(data), 0, 0, 0, 0, 0) + b"home.mny\0"
    start = 44 + len(name)
    head = struct.pack("<4sIIIIIBBHHHHH", b"MSCF", 0, 0, 0, 44, 0, 3, 1, 1, 1, 0, 0, 0)
    return (head + struct.pack("<IHH", start, len(blocks), method) + name
            + b"".join(struct.pack("<IHH", 0, len(b), len(b)) + b for b in blocks))


class TestJetFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = lzma.decompress(SAMPLE.read_bytes())

    def open(self, data, password="Test12345"):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "x.mny"
            path.write_bytes(data)
            return JetFile(path, password)

    def check(self, money):
        categories = {c["hcat"]: c for c in money.rows("CAT")}
        self.assertEqual(categories[130]["szFull"], "INCOME")
        self.assertEqual(categories[131]["szFull"], "EXPENSE")
        self.assertIn("South African rand",
                      [c["szName"] for c in money.rows("CRNC")])
        self.assertEqual(money.rows("NO_SUCH_TABLE"), [])

    def test_reads_an_encrypted_file(self):
        self.check(self.open(self.data))

    def test_password(self):
        with self.assertRaisesRegex(PasswordError, "is protected"):
            self.open(self.data, "")
        with self.assertRaisesRegex(PasswordError, "does not open"):
            self.open(self.data, "wrong")

    def test_backup(self):
        self.check(self.open(cabinet(self.data)))
        with self.assertRaisesRegex(JetError, "compressed"):
            self.open(cabinet(self.data, method=1))

    def test_other_and_damaged_files(self):
        for data in (b"", b"MSCF", b"x" * 5 * PAGE, self.data[:4 * PAGE],
                     cabinet(self.data)[:5000]):
            with self.subTest(size=len(data)), self.assertRaises(JetError):
                self.open(data)


class FakeMoney:
    """The rows of a Money file, written out by hand."""

    DEFAULTS = {
        "ACCT": dict(at=0, amtOpen=0, hacctRel=None, fClosed=False, fWatch=False,
                     mComment=None, hcrnc=1, fLent=False, dIntRate=None, iPmtMax=-1,
                     frq=-1, cFrqInst=None, dtOpen=None, hcatInterest=None),
        "CAT": dict(hcatParent=None, nLevel=0, fHidden=False),
        "PAY": {},
        "TRN": dict(cs=0, amt=0, hcat=None, lHpay=None, mMemo=None, szId=None,
                    hsec=None, act=-1, frq=-1, cFrqInst=None, grftt=0, hacctLink=None),
        "TRN_SPLIT": {}, "TRN_XFER": {}, "TRN_INV": dict(dPrice=None),
        "SEC": dict(szSymbol=None),
        "SP": dict(hss=None),
        "BILL": dict(dtMax=None),
        "CRNC": {},
    }

    def __init__(self, **tables):
        self.tables = {name: [{**defaults, **row} for row in tables.get(name, [])]
                       for name, defaults in self.DEFAULTS.items()}

    def rows(self, table):
        return self.tables[table]


def day(text):
    return datetime.fromisoformat(text)


def money(units):
    """Ten-thousandths, as the file has them."""
    return round(units * 10000)


CATEGORIES = [
    dict(hcat=130, szFull="INCOME"), dict(hcat=131, szFull="EXPENSE"),
    dict(hcat=1, szFull="Salary", hcatParent=130, nLevel=1),
    dict(hcat=2, szFull="Food", hcatParent=131, nLevel=1),
    dict(hcat=3, szFull="Groceries", hcatParent=2, nLevel=2),
    dict(hcat=4, szFull="Loan Interest", hcatParent=131, nLevel=1),
    dict(hcat=5, szFull="Unused", hcatParent=131, nLevel=1, fHidden=True),
]


class TestMoneyImport(ArgentTestCase):
    def run_import(self, **tables):
        tables.setdefault("CAT", CATEGORIES)
        tables.setdefault("CRNC", [dict(hcrnc=1, szIsoCode="ZAR")])
        self.summary = import_money(FakeMoney(**tables), self.conn)
        self.repo = Repository(self.conn)
        self.assertEqual(
            self.conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.accounts = {a["name"]: a for a in self.repo.accounts(True)}

    def balance(self, name):
        return self.repo.account_balance(self.accounts[name]["id"])

    def register(self, name):
        return [(r["date"], r["payee_text"], r["amount_cents"], r["category_name"],
                 r["status"]) for r in
                self.repo.transactions_for(self.accounts[name]["id"])]

    def test_accounts_and_transactions(self):
        self.run_import(
            ACCT=[dict(hacct=1, szFull="Cheque", amtOpen=money(100)),
                  dict(hacct=2, szFull="Old Savings", amtOpen=None, fClosed=True),
                  dict(hacct=3, szFull="Car", at=3, amtOpen=money(5000)),
                  dict(hacct=4, szFull="Watch", at=5, fWatch=True)],
            PAY=[dict(hpay=7, szFull="Shop")],
            TRN=[dict(htrn=1, hacct=1, dt=day("2020-01-05"), amt=money(-12.34),
                      lHpay=7, hcat=3, cs=2, szId="  101", mMemo="milk"),
                 dict(htrn=2, hacct=1, dt=day("2020-01-06"), amt=money(50), hcat=130),
                 dict(htrn=3, hacct=1, dt=day("2020-01-07"), amt=money(-9),
                      grftt=0x100),
                 dict(htrn=4, hacct=1, dt=day("2020-01-08"), amt=money(-9),
                      grftt=0x200000)])
        self.assertEqual({n: a["type"] for n, a in self.accounts.items()},
                         {"Cheque": "checking", "Old Savings": "savings", "Car": "asset"})
        self.assertEqual(self.accounts["Old Savings"]["archived"], 1)
        self.assertEqual(self.register("Cheque"), [
            ("2020-01-05", "Shop", -1234, "Groceries", "r"),
            ("2020-01-06", "", 5000, None, "n"),
            ("2020-01-07", "", 0, None, "n")])  # void; the scheduled one is no row
        self.assertEqual(self.balance("Cheque"), 13766)
        memo = self.conn.execute("SELECT memo FROM transactions").fetchone()["memo"]
        self.assertEqual(memo, "No. 101 milk")
        names = {c["name"] for c in self.repo.categories()}
        self.assertIn("Groceries", names)
        self.assertNotIn("Unused", names)
        self.assertEqual(self.repo.payee_last_category("Shop"), self.cat_id("Groceries"))

    def test_splits_and_transfers(self):
        self.run_import(
            ACCT=[dict(hacct=1, szFull="Cheque"), dict(hacct=2, szFull="Savings")],
            TRN=[dict(htrn=1, hacct=1, dt=day("2020-02-01"), amt=money(100), grftt=0x20),
                 dict(htrn=2, hacct=1, dt=day("2020-02-01"), amt=money(150), hcat=1,
                      grftt=0x40),
                 dict(htrn=3, hacct=1, dt=day("2020-02-01"), amt=money(-20), hcat=3,
                      grftt=0x40),
                 dict(htrn=4, hacct=1, dt=day("2020-02-01"), amt=money(-30),
                      grftt=0x42, hacctLink=2),
                 dict(htrn=5, hacct=2, dt=day("2020-02-01"), amt=money(30),
                      grftt=0x6, hacctLink=1)],
            TRN_SPLIT=[dict(htrn=h, htrnParent=1, iSplit=i)
                       for i, h in enumerate((2, 3, 4))],
            TRN_XFER=[dict(htrnFrom=4, htrnLink=5)])
        self.assertEqual((self.balance("Cheque"), self.balance("Savings")),
                         (10000, 3000))
        split = self.conn.execute("SELECT id FROM transactions WHERE amount_cents = 13000"
                                  ).fetchone()["id"]
        self.assertEqual(self.repo.splits_of(split),
                         [(self.cat_id("Salary"), "", 15000),
                          (self.cat_id("Groceries"), "", -2000)])
        pair = self.conn.execute(
            "SELECT a.id FROM transactions a JOIN transactions b "
            "ON a.transfer_pair_id = b.id AND b.transfer_pair_id = a.id").fetchall()
        self.assertEqual(len(pair), 2)

    def test_investments(self):
        """An investment account and its cash become one account."""
        def trade(n, when, act, amt, **more):
            return [dict(htrn=n, hacct=1, dt=day(when), amt=money(amt), act=act,
                         hsec=9, grftt=0x12, **more),
                    dict(htrn=n + 100, hacct=2, dt=day(when), amt=money(-amt),
                         grftt=0x6)]
        self.run_import(
            ACCT=[dict(hacct=1, szFull="Broker", at=5, hacctRel=2),
                  dict(hacct=2, szFull="Broker (Cash)", hacctRel=1, amtOpen=money(1000))],
            SEC=[dict(hsec=9, szFull="Acme", szSymbol="acm"),
                 dict(hsec=8, szFull="Never held")],
            TRN=trade(1, "2020-01-01", 1, 105) + trade(2, "2020-02-01", 2, -80)
            + trade(3, "2020-03-01", 3, -7)
            + [dict(htrn=4, hacct=1, dt=day("2020-04-01"), amt=money(60), act=12,
                    hsec=9, grftt=0x10),
               dict(htrn=5, hacct=1, dt=day("2020-05-01"), amt=money(12), act=9,
                    hsec=9, grftt=0x10),
               dict(htrn=6, hacct=1, dt=day("2020-06-01"), amt=0, act=17,
                    hsec=9, grftt=0x10)],
            TRN_XFER=[dict(htrnFrom=n, htrnLink=n + 100) for n in (1, 2, 3)],
            TRN_INV=[dict(htrn=1, qty=10, dPrice=10), dict(htrn=2, qty=5, dPrice=16),
                     dict(htrn=4, qty=5), dict(htrn=5, qty=1, dPrice=12),
                     dict(htrn=6, qty=3)],
            SP=[dict(hsp=1, hsec=9, dt=day("2020-07-01"), dPrice=20.0)])
        self.assertEqual(self.balance("Broker"), 100000 - 10500 + 8000 + 700)
        inv = Investments(self.conn)
        [held] = inv.holdings()
        self.assertEqual((held["symbol"], held["units"]), ("ACM", 11))
        self.assertEqual(held["realized"], 8000 - 5250)
        self.assertEqual(held["cost"], 5250 + 6000 + 1200)
        self.assertEqual(held["income"], 700 + 1200)
        self.assertEqual(held["market_value"], 22000)
        self.assertIn("Acme (1)", " ".join(self.summary.notes))  # the option

    def test_loan(self):
        self.run_import(
            ACCT=[dict(hacct=1, szFull="Cheque", amtOpen=money(5000)),
                  dict(hacct=2, szFull="Home Loan", at=6, amtOpen=money(-12000),
                       dIntRate=12.0, iPmtMax=12, frq=3, cFrqInst=1, hcatInterest=4)],
            TRN=[dict(htrn=1, hacct=1, dt=day("2020-01-31"), amt=money(-1066.19),
                      grftt=0x20),
                 dict(htrn=2, hacct=1, dt=day("2020-01-31"), amt=money(-946.19),
                      grftt=0x42, hacctLink=2),
                 dict(htrn=3, hacct=1, dt=day("2020-01-31"), amt=money(-120), hcat=4,
                      grftt=0x40),
                 dict(htrn=4, hacct=2, dt=day("2020-01-31"), amt=money(946.19),
                      grftt=0x6),
                 dict(htrn=5, hacct=2, dt=day("2020-02-29"), amt=money(1066.19),
                      grftt=0x4000)],
            TRN_SPLIT=[dict(htrn=2, htrnParent=1, iSplit=0),
                       dict(htrn=3, htrnParent=1, iSplit=1)],
            TRN_XFER=[dict(htrnFrom=2, htrnLink=4)])
        loans = Loans(self.conn)
        [loan] = loans.loans()
        self.assertEqual(loans.balance(loan["id"]), 1200000 - 94619)
        [paid] = loans.payments(loan["id"])
        self.assertEqual((paid["interest_cents"], paid["principal_cents"]),
                         (12000, 94619))
        self.assertEqual(loans.schedule(loan["id"])[0]["date"], "2020-02-29")
        # the debt is in its account and is not counted again
        self.assertEqual(self.repo.net_worth(), 500000 - 106619 - 1200000 + 94619)
        loans.record_payment(loan["id"], "2020-02-29", 106619)
        self.assertEqual(self.balance("Cheque"), 500000 - 2 * 106619)

    def test_bills(self):
        def bill(n, amt, frq, inst, **more):
            return dict(htrn=n, hacct=1, dt=day("2020-01-31"), amt=money(amt), frq=frq,
                        cFrqInst=inst, grftt=0x200000, lHpay=7, **more)
        self.run_import(
            ACCT=[dict(hacct=1, szFull="Cheque"), dict(hacct=2, szFull="Savings")],
            PAY=[dict(hpay=7, szFull="Someone")],
            TRN=[bill(1, -99, 3, 1, hcat=3), bill(2, 500, 2, 0.5, hcat=1),
                 bill(3, -40, 5, 1, hacctLink=2)],
            BILL=[dict(lHtrn=1, dtMax=day("2020-06-30")),
                  dict(lHtrn=2, dtMax=day("2200-12-31")), dict(lHtrn=3)])
        rows = {b["amount_cents"]: b for b in Bills(self.conn).bills()}
        self.assertEqual([(b["kind"], b["frequency"], b["end_date"], b["auto_days"],
                           b["transfer_account_id"]) for b in rows.values()],
                         [("bill", "monthly", "2020-06-30", None, None),
                          ("deposit", "biweekly", None, None, None),
                          ("bill", "yearly", None, None, self.accounts["Savings"]["id"])])
        self.assertEqual(self.balance("Cheque"), 0)

    def test_failure_leaves_the_file_as_it_was(self):
        with self.assertRaises(KeyError):
            self.run_import(ACCT=[dict(hacct=1, szFull="Cheque")],
                            CAT=[dict(hcat=1)])
        self.assertEqual(Repository(self.conn).accounts(), [])
        self.assertTrue(self.cat_id("Groceries"))

    def test_only_into_a_new_file(self):
        Repository(self.conn).add_account("Mine", "checking")
        with self.assertRaisesRegex(ValueError, "new file"):
            self.run_import()
