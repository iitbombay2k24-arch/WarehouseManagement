import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import json
import subprocess
import io
import zipfile
import books


class Journal(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = patch.object(books, "DB", Path(tmp.name)/"journal.db")
        db.start()
        self.addCleanup(db.stop)

    def post(self, kind, **kw):
        n = len(books.journal())
        data = dict(revision=n, kind=kind, date="2025-02-01", party="Shop", item="Mix",
                    qty="100", unit="Pack", grams="500", rate="60", ref=str(n+1), mode="Cash")
        data.update(kw)
        return books.journal(data)[-1]

    def report(self, view, start="2025-01-01", end="2025-12-31"):
        return json.loads(subprocess.check_output(
            ["node","-e", "const report=require('./js/views/books');process.stdout.write(JSON.stringify(report(...JSON.parse(require('fs').readFileSync(0,'utf8')))))"],
            input=json.dumps([books.journal(),view,start,end]).encode(),cwd=Path(__file__).parent))

    def test_business(self):
        self.post("Sale", cost="2000")
        self.post("Sale", qty="25", rate="150", unit="kg", cost="1100")
        self.post("Sale return", link="1", qty="50")
        self.post("Collection", link="1", amount="1000",date="2025-03-01")
        self.post("Advance",amount="750")
        self.post("Apply advance",amount="500",advance="5",link="2")
        self.post("Expense",category="Rent",amount="500", paid="100")
        self.post("Labour",qty="2",unit="Day",rate="500",overtime="100",deductions="50")
        self.post("Wage advance",amount="400")
        self.post("Apply wage advance",advance="9",link="8",amount="400")
        self.post("Wage payment",link="8",amount="650")
        self.post("Production",qty="50")
        summary=self.report("Overview")
        self.assertEqual([r[1] for r in summary["cards"]],[6750,50,135,0,1750,5000,1550,1050])
        self.assertEqual(self.report("Profit & cost")["cards"][-1][1],3100)
        self.assertEqual(self.report("Labour")["cards"][-1][1],21)
        self.assertEqual(self.report("Cash flow")["cards"][2][1],600)
        self.assertEqual(self.report("Overview","2025-03-01")["cards"][4][1],1000)
        self.assertEqual(self.report("Overview",end="2025-02-28")["cards"][5][1],6000)
        self.assertEqual(self.report("Ledger")["tables"][0]["data"][-1][-1],5000)

    def test_returns(self):
        self.post("Purchase",received="10",gst="5",discount="100")
        with self.assertRaises(ValueError):
            self.post("Purchase return",link="1",qty="20")
        self.post("Receipt of goods",link="1",qty="90")
        ret=self.post("Purchase return",link="1",qty="20")
        self.assertEqual(ret["amount"],123900)
        with self.assertRaises(ValueError):
            self.post("Void",link="2",note="incorrect")
        self.post("Supplier payment",link="1",amount="4956")
        self.assertEqual(self.report("Purchases")["cards"][2][1],0)
        with self.assertRaises(ValueError):
            self.post("Supplier payment",link="1",amount="1")

    def test_safeguards(self):
        self.post("Sale",source="SO 1")
        for bad in [dict(source="SO 1"),dict(ref="1"),dict(qty="-1"),dict(revision=0),dict(grams="")]:
            with self.assertRaises(ValueError):
                self.post("Sale",**bad)
        self.assertEqual(self.report("Profit & cost")["cards"][-1][1],"Incomplete")
        self.post("Collection",link="1",amount="100")
        with self.assertRaises(ValueError):
            self.post("Void",link="1",note="error")
        self.post("Void",link="2",note="error")
        self.post("Void",link="1",note="error")
        self.assertEqual(self.report("Overview")["cards"][0][1],0)

    def test_excel(self):
        with zipfile.ZipFile(io.BytesIO(books.workbook([["=A1","A&B",100]]))) as z:
            self.assertIsNone(z.testzip())
            self.assertIn(b"A&amp;B",z.read("xl/worksheets/sheet1.xml"))

    def test_refunds_and_backup(self):
        self.post("Sale")
        self.post("Collection",link="1",amount="6000")
        with self.assertRaises(ValueError):
            self.post("Sale return",link="1",qty="10")
        self.post("Sale return",link="1",qty="10",refund="600")
        self.assertEqual(self.report("Cash flow")["cards"][2][1],5400)
        self.assertEqual(self.report("Ledger")["tables"][0]["data"][-1][-1],0)
        with self.assertRaises(ValueError):
            self.post("Void",link="2",note="error")
        self.assertTrue(books.journal(attachment="backup").startswith(b"SQLite format 3"))
