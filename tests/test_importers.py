# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Importer tests: money parsing, dates, QIF, OFX, CSV."""

from argent.core.importers import (
    parse_qif, parse_ofx, parse_csv, sniff_dialect,
    _money_to_cents, _parse_date, ImportError_,
)
from tests.harness import ArgentTestCase


class TestMoneyParsing(ArgentTestCase):
    def test_money_formats(self):
        self.assertEqual(_money_to_cents("25.00"), 2500)
        self.assertEqual(_money_to_cents("-1,234.56"), -123456)
        self.assertEqual(_money_to_cents("34,50"), 3450)          # decimal comma
        self.assertEqual(_money_to_cents("1.234,56"), 123456)    # mixed
        self.assertEqual(_money_to_cents("R 25.00"), 2500)
        self.assertEqual(_money_to_cents("ZAR 1,000.00"), 100000)
        self.assertEqual(_money_to_cents("1,234"), 123400)      # thousands only
        # negative styles seen on SA/UK statements
        self.assertEqual(_money_to_cents("-R 25.00"), -2500)
        self.assertEqual(_money_to_cents("(1,234.56)"), -123456)
        self.assertEqual(_money_to_cents("1,234.56-"), -123456)
        with self.assertRaises(ImportError_):
            _money_to_cents("abc")

    def test_date_formats(self):
        self.assertEqual(_parse_date("2026-01-05"), "2026-01-05")
        self.assertEqual(_parse_date("5/1/2026", "dmy"), "2026-01-05")
        self.assertEqual(_parse_date("5/1/2026", "mdy"), "2026-05-01")
        self.assertEqual(_parse_date("5/1/2026"), "2026-05-01")  # mdy default
        self.assertEqual(_parse_date("25/1/2026", "dmy"), "2026-01-25")
        self.assertEqual(_parse_date("1/25/2026", "mdy"), "2026-01-25")
        self.assertEqual(_parse_date("'5/1/26", "dmy"), "2026-01-05")
        self.assertEqual(_parse_date("2026.1.5"), "2026-01-05")
        with self.assertRaises(ImportError_):
            _parse_date("25/13/2026", "dmy")
        with self.assertRaises(ImportError_):
            _parse_date("not a date")


class TestQIF(ArgentTestCase):
    def test_basic_bank_qif(self):
        qif = """!Type:Bank
D5/1/2026
T-25.00
PPick n Pay
MGroceries
LFood : Groceries
CX
^
D6/1/2026
T1000.00
PSalary
^
"""
        rows = parse_qif(qif, date_pref="dmy")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["date"], "2026-01-05")
        self.assertEqual(rows[0]["amount_cents"], -2500)
        self.assertEqual(rows[0]["payee"], "Pick n Pay")
        self.assertEqual(rows[0]["category"], "Food : Groceries")
        self.assertEqual(rows[0]["status"], "c")

    def test_cleared_lowercase_c_line(self):
        # regression: 'c'/'C' on the C line was not recognized
        for mark in ("c", "C", "*", "X"):
            rows = parse_qif(f"!Type:Bank\nD5/1/2026\nT-10.00\nPStore\nC{mark}\n^\n",
                             "dmy")
            self.assertEqual(rows[0]["status"], "c", msg=mark)
        rows = parse_qif("!Type:Bank\nD5/1/2026\nT-10.00\nPStore\nCR\n^\n", "dmy")
        self.assertEqual(rows[0]["status"], "r")

    def test_account_sections(self):
        qif = """!Account
NChecking
TBank
^
!Type:Bank
D5/1/2026
T-25.00
PShop
^
"""
        rows = parse_qif(qif, "dmy")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["payee"], "Shop")

    def test_unsupported_type(self):
        with self.assertRaises(ImportError_):
            parse_qif("!Type:Invst\nD5/1/2026\nT-1.00\n^\n", "dmy")

    def test_transfer_category_bracket(self):
        rows = parse_qif(
            "!Type:Bank\nD5/1/2026\nT-100.00\nPMove\nL[Savings]\n^\n", "dmy")
        self.assertEqual(rows[0].get("transfer"), "Savings")
        self.assertEqual(rows[0].get("category", ""), "")


class TestOFX(ArgentTestCase):
    def test_sgm_block(self):
        ofx = """OFXHEADER:100
DATA:OFXSGML

<STMTTRN>
<TRNTYPE>DEBIT
<DTPOSTED>20261105120000
<TRNAMT>250.00
<NAME>Pick n Pay
<MEMO>CARD PURCHASE
</STMTTRN>
<STMTTRN>
<TRNTYPE>CREDIT
<DTPOSTED>20261106
<TRNAMT>1000.00
<NAME>Salary
</STMTTRN>
"""
        rows = parse_ofx(ofx)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["date"], "2026-11-05")
        self.assertEqual(rows[0]["amount_cents"], -25000)  # DEBIT positive -> negative
        self.assertEqual(rows[0]["payee"], "Pick n Pay")
        self.assertEqual(rows[1]["amount_cents"], 100000)

    def test_no_transactions_raises(self):
        with self.assertRaises(ImportError_):
            parse_ofx("OFXHEADER:100\n")


class TestCSV(ArgentTestCase):
    def test_mapping_with_header(self):
        csv_text = "Date,Description,Amount\n5/1/2026,Shop,-25.00\n6/1/2026,Pay,1000\n"
        rows = parse_csv(csv_text, {"date": 0, "payee": 1, "amount": 2},
                         has_header=True, date_pref="dmy")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["amount_cents"], -2500)
        self.assertEqual(rows[1]["amount_cents"], 100000)

    def test_debit_credit_columns(self):
        csv_text = "Date,Out,In\n5/1/2026,25.00,\n6/1/2026,,1000.00\n"
        rows = parse_csv(csv_text, {"date": 0, "debit": 1, "credit": 2},
                         has_header=True, date_pref="dmy")
        self.assertEqual(rows[0]["amount_cents"], -2500)
        self.assertEqual(rows[1]["amount_cents"], 100000)

    def test_sniff(self):
        self.assertEqual(sniff_dialect("a;b;c"), ";")
        self.assertEqual(sniff_dialect("a\tb\tc"), "\t")
        self.assertEqual(sniff_dialect("a,b"), ",")

    def test_empty_csv(self):
        with self.assertRaises(ImportError_):
            parse_csv("", {"date": 0, "amount": 1})

    def test_bad_row_reports_line(self):
        csv_text = "Date,Amount\n5/1/2026,-25.00\n5/1/2026,oops\n"
        with self.assertRaises(ImportError_) as cm:
            parse_csv(csv_text, {"date": 0, "amount": 1}, True, ",", "dmy")
        self.assertIn("Row", str(cm.exception))
