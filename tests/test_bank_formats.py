"""Statement layouts of South African banks.

Each sample follows a published example, with invented transactions:
  FNB history, historical, interim, Absa, Absa Business Integrator, Standard
  Bank statement of account: example files at
  https://finworks.biz/bank-import-formats-catered-for/
  FNB statement, Standard Bank HIST: tests of the npm package
  @xpcoffee/bank-schema-parser
  Nedbank: the column order described on the FINWorks page. No example file
  was found, so its date style is not known and several are tried.
The last tests are about layouts in general, not about a bank.
"""

import unittest

from argent.core.csv_layout import check_signs, find_layout, plain_csv
from argent.core.importers import ImportError_, _parse_date, parse_csv


def read(text):
    text = plain_csv(text)
    layout = find_layout(text)
    left_out = []
    rows = parse_csv(text, layout.columns, layout.has_header,
                     layout.delimiter, "dmy", layout.top, left_out)
    return rows, layout, left_out


def brief(rows):
    return [(r["date"], r["payee"], r["amount_cents"]) for r in rows]


WANT = [("2026-02-10", "SHOP 12", -4574),
        ("2026-02-11", "INTEREST", 55000),
        ("2026-02-12", "#SERVICE FEES", -6800)]


class TestFNB(unittest.TestCase):
    def test_transaction_history(self):
        rows, _, left_out = read(
            "ACCOUNT TRANSACTION HISTORY,,,\n,,,\n"
            "Name:,A,PERSON,\nAccount:,123456789,[Business Account],\n"
            "Balance:,936.26,936.26,\n,,,\n"
            "Date,Amount,Balance,Description\n"
            "2026/02/10,-45.74,454.26,SHOP 12\n"
            "2026/02/11,550,1004.26,INTEREST\n"
            "2026/02/12,-68,936.26,#SERVICE FEES\n")
        self.assertEqual(brief(rows), WANT)
        self.assertEqual(check_signs(rows), "right")
        self.assertEqual(left_out, [])

    def test_transaction_history_with_spaces(self):
        rows, _, _ = read(
            "ACCOUNT TRANSACTION HISTORY\n\nName:, A, PERSON\n"
            "Account:, 123456789, [Current]\nBalance:, 10.00, 10.00\n\n"
            "Date, Amount, Balance, Description\n"
            "2019/08/01, -438.00, 82875.21, \"GYM, 4003863716\"\n")
        self.assertEqual(brief(rows), [("2019-08-01", "GYM, 4003863716", -43800)])

    def test_historical(self):
        rows, layout, _ = read(
            "ACCOUNT TRANSACTION HISTORY,,,,,\n"
            "FOR ACCOUNT NUMBER 123456789,,,,,\n"
            "Date,SERVICE FEE,Amount,DESCRIPTION,CHEQUE NUMBER,Balance\n"
            "2026/02/10,0,-45.74,SHOP 12,0,454.26\n"
            "2026/02/11,0,550,INTEREST,0,1004.26\n"
            "2026/02/12,0,-68,#SERVICE FEES,0,936.26\n")
        self.assertEqual(brief(rows), WANT)
        self.assertNotIn("fee", layout.columns)
        self.assertEqual(layout.fee_ignored, "")

    def test_interim(self):
        for d in ("2026/02/1", "2026021"):  # the example, FNB's specification
            with self.subTest(d):
                rows, _, _ = read(
                    "Interim Statement,,,,,\nInterim Statement Date,2026/02/14,,,,\n"
                    "Account Nickname,Mine,,,,\nAccount Number,123456789,,,,\n"
                    "Opening Balance,500.00,,,,\n"
                    "Effective Date,Description,Reference,Service Fee,Amount,Balance\n"
                    f"{d}0,SHOP 12,REF-4,0,-45.74,454.26\n"
                    f"{d}1,INTEREST,,0,550,1004.26\n"
                    f"{d}2,#SERVICE FEES,,0,-68,936.26\n")
                self.assertEqual(brief(rows), WANT)
                self.assertEqual(rows[0]["memo"], "REF-4")

    STATEMENT = (
        "2,123456789,'A PERSON','CURRENT'\n"
        "3,12,'{}','{}',500.00,423.21,0.00\n"
        "4,'Summary',1,2,3\n5,'Transactions'\n"
        "5,'Number','Date','Description1','Description2','Description3',"
        "'Amount','Balance','Accrued Charges'\n"
        "5,1,'28 Dec',\"POS\",\"SHOP 12\",\"CARD 4\",-45.74,454.26,0.00\n"
        "5,2,'2 Jan',\"FEES\",\"\",\"\",-31.05,423.21,\n"
        "6,'END'\n")

    def test_statement_dates_take_their_year_from_the_period(self):
        for period in (("12 December 2025", "11 January 2026"),
                       ("2025/12/12", "2026/01/11")):
            with self.subTest(period):
                rows, _, _ = read(self.STATEMENT.format(*period))
                self.assertEqual(brief(rows), [("2025-12-28", "SHOP 12", -4574),
                                               ("2026-01-02", "FEES", -3105)])
                self.assertEqual(rows[0]["memo"], "POS CARD 4")

    def test_statement_without_a_usable_period_is_refused(self):
        for period in (("", ""), ("1 March 2026", "31 March 2026")):
            with self.subTest(period), self.assertRaises(ImportError_):
                read(self.STATEMENT.format(*period))


class TestAbsa(unittest.TestCase):
    def test_statement(self):
        rows, _, left_out = read(
            "Date,Description,Amount,Balance\n"
            "20260210,BALANCE B/FORWARD,0,500.00\n"
            "20260210,SHOP 12,-45.74,454.26\n"
            "20260211,INTEREST,550,1004.26\n"
            "20260212,#SERVICE FEES,-68,936.26\n")
        self.assertEqual(brief(rows), WANT)
        self.assertEqual(len(left_out), 1)
        self.assertEqual(check_signs(rows), "right")

    def test_business_integrator(self):
        rows, layout, left_out = read(
            "4012345678,336005,20260210,0,BALANCE B/FORWARD, ,0,0\n"
            "4012345678,336005,20260210,29501,SHOP 12,CASHFOCUS,-45.74,-45.74\n"
            "4012345678,336005,20260211,29502,INTEREST,SETTLEMENT,550,504.26\n"
            "4012345678,336005,20260212,29503,#SERVICE FEES,SETTLEMENT,-68,436.26\n")
        self.assertFalse(layout.has_header)
        self.assertEqual(brief(rows), WANT)
        self.assertEqual(len(left_out), 1)


class TestNedbank(unittest.TestCase):
    ABOVE = ("Statement Enquiry :\nAccount Number :,1234567890\n"
             "Account Description :,Current\nAccount Statement No :,12\n")
    DATES = (("10Feb2026", "11Feb2026", "12Feb2026"),
             ("10/02/2026", "11/02/2026", "12/02/2026"),
             ("2026-02-10", "2026-02-11", "2026-02-12"),
             ("20260210", "20260211", "20260212"))

    def test_both_column_orders(self):
        for days in self.DATES:
            for first in ("", "1000{},"):
                with self.subTest(days=days, first=first):
                    rows, layout, _ = read(self.ABOVE + "".join(
                        first.format(i) + f"{d},{rest}\n"
                        for i, (d, rest) in enumerate(zip(days, (
                            "SHOP 12,-45.74,454.26", "INTEREST,550.00,1004.26",
                            "#SERVICE FEES,-68.00,936.26")))))
                    self.assertFalse(layout.has_header)
                    self.assertEqual(brief(rows), WANT)
                    self.assertEqual(check_signs(rows), "right")

    def test_one_transaction(self):
        rows, _, _ = read(self.ABOVE + "10Feb2026,SHOP 12,-45.74,454.26\n")
        self.assertEqual(brief(rows), WANT[:1])


class TestStandardBank(unittest.TestCase):
    def test_hist_lines(self):
        rows, _, left_out = read(
            "0,123456789,ACC-NO,0,,,0,0\n"
            ",0,OPEN,500.00,OPEN BALANCE,,0,0\n"
            "HIST,20260210,,-45.74,CARD PURCHASE,SHOP 12,1234,0\n"
            "HIST,20260211,,550,CREDIT,INTEREST,1234,0\n"
            "HIST,20260212,##,-68,#SERVICE FEES,,1234,0\n"
            ",0,CLOSE,936.26,CLOSE BALANCE,,0,0\n")
        self.assertEqual(brief(rows), WANT)
        self.assertEqual(rows[0]["memo"], "CARD PURCHASE")
        self.assertEqual(len(left_out), 1)

    def test_statement_of_account(self):
        rows, _, left_out = read(
            "Statement of Account\n\nAccount Name:,MINE\n\nAccount No:,123\n\n"
            "Currency:,ZAR\n\n"
            "Date,Value Date,Statement Number,Description,Amount,Balance,Type,"
            "Originator Reference,Customer Reference\n"
            ",10/02/2026,Opening Balance,,\"4,500.00\",,,,\n"
            "10/02/2026,10/02/2026,,SHOP 12,-45.74,\"4,454.26\",TRF,,\n"
            "11/02/2026,11/02/2026,,INTEREST,550,\"5,004.26\",RTI,,\n"
            "12/02/2026,12/02/2026,,#SERVICE FEES,-68,\"4,936.26\",TRF,,\n\n"
            ",12/02/2026,Closing Balance,,\"4,936.26\"\n")
        self.assertEqual(brief(rows), WANT)
        self.assertEqual(len(left_out), 2)


class TestLayoutsInGeneral(unittest.TestCase):
    def test_money_in_and_out_with_a_fee_column(self):
        head = "Transaction Date,Description,Money In,Money Out,Fee,Balance\n"
        rows, layout, _ = read(
            head + "".join(f"2026-02-10,Shop {i},,-1.00,,{1000 - i}.00\n"
                           for i in range(30))
            + "2026-02-11,Cash,,-100.00,-10.00,861.00\n"
              "2026-02-12,Pay,500.00,,,1361.00\n")
        self.assertEqual([r["amount_cents"] for r in rows[-2:]], [-11000, 50000])
        # the fee is already in the amount
        rows, layout, _ = read(
            head + "2026-02-10,Cash,,-110.00,-10.00,890.00\n"
                   "2026-02-11,Atm,,-60.00,-10.00,830.00\n")
        self.assertEqual([r["amount_cents"] for r in rows], [-11000, -6000])
        self.assertEqual(layout.fee_ignored, "")
        # nothing shows which it is, so say so
        _, layout, _ = read(
            "Date,Description,Amount,Fee\n2026-02-10,Cash,-100.00,-10.00\n")
        self.assertEqual(layout.fee_ignored, "Fee")
        self.assertNotIn("fee", layout.columns)

    def test_reversed_signs_are_noticed(self):
        text = ("Date,Description,Amount,Balance\n2026-02-10,A,50.00,450.00\n"
                "2026-02-11,B,-20.00,470.00\n2026-02-12,C,30.00,440.00\n")
        self.assertEqual(check_signs(read(text)[0]), "reversed")

    def test_newest_first(self):
        rows, _, _ = read(
            "Date,Description,Amount,Balance\n2026-02-12,C,-30.00,440.00\n"
            "2026-02-11,B,20.00,470.00\n2026-02-10,A,-50.00,450.00\n")
        self.assertEqual(check_signs(rows), "right")

    def test_only_money_in_is_marked(self):
        rows, _, _ = read("Date,Description,Amount\n2026-02-10,A,50.00\n"
                          "2026-02-11,B,\"1,020.00Cr\"\n")
        self.assertEqual([r["amount_cents"] for r in rows], [-5000, 102000])

    def test_unknown_column_names(self):
        rows, layout, _ = read("Datum,Beskrywing,Bedrag\n"
                               "2026-02-10,A,-50.00\n2026-02-11,B,20.00\n")
        self.assertTrue(layout.has_header)
        self.assertEqual([r["amount_cents"] for r in rows], [-5000, 2000])

    def test_a_bad_date_with_an_amount_is_still_refused(self):
        with self.assertRaises(ImportError_):
            read("Date,Description,Amount\n2026-02-10,A,-5.00\n"
                 "2026-02-31,B,-5.00\n")

    def test_dates(self):
        for text in ("5 Jan 2026", "05Jan2026", "05-January-26", "20260105",
                     "2026/01/05 13:45", "2026-01-05T00:00:00"):
            with self.subTest(text):
                self.assertEqual(_parse_date(text, "dmy"), "2026-01-05")
        self.assertEqual(_parse_date("1 Sept 2026"), "2026-09-01")
        for text in ("31Feb2026", "5 Foo 2026", "20261345"):
            with self.subTest(text), self.assertRaises(ImportError_):
                _parse_date(text)


if __name__ == "__main__":
    unittest.main()
