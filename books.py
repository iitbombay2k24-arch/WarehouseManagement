"""Local business journal. Amounts are integer paise and quantities are thousandths."""
import base64
import io
import json
import re
import sqlite3
import zipfile
from contextlib import closing
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from xml.sax.saxutils import escape

DB = Path.home() / ".namkeen-wms" / "accounts.sqlite3"
MODES = ("Cash", "UPI", "Bank", "Cheque")
BILLS = ("Sale", "Purchase", "Labour", "Expense", "Opening due", "Opening payable")
LINKS = {
    "Collection": ("Sale", "Opening due"),
    "Supplier payment": ("Purchase", "Opening payable"),
    "Wage payment": ("Labour",),
    "Expense payment": ("Expense",),
    "Sale return": ("Sale",),
    "Purchase return": ("Purchase",),
    "Receipt of goods": ("Purchase",),
    "Apply advance": ("Sale", "Opening due"),
    "Apply wage advance": ("Labour",),
}
ADVANCES = {"Apply advance": "Advance", "Apply wage advance": "Wage advance"}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def rounded(value):
    return int(Decimal(value).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def active(rows):
    voided = {r["link"] for r in rows if r["kind"] == "Void"}
    return {r["id"]: r for r in rows if r["kind"] != "Void" and r["id"] not in voided}


def validate(data, rows):
    def field(key, required=True):
        value = data.get(key, "")
        check(isinstance(value, str) and len(value) <= 300, "Invalid " + key)
        value = " ".join(value.split())
        check(value or not required, "Enter " + key)
        return value

    def number(key, scale=100, optional=False):
        raw = field(key, not optional) or "0"
        check(re.fullmatch(r"\d{1,10}(\.\d{1,3})?", raw), "Invalid " + key)
        n = Decimal(raw) * scale
        check(n == int(n) and (optional or n > 0), "Check precision or value of " + key)
        return int(n)

    def day(key):
        return date.fromisoformat(field(key)).isoformat()

    k = field("kind")
    r = dict(id=len(rows)+1, kind=k, date=day("date"), note=field("note", False),
             created=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    check(r["date"] <= date.today().isoformat(), "Posting date cannot be in the future")
    live = active(rows)
    source = field("source", False)
    if source:
        check(not any(x.get("source") == source for x in live.values()), "Source already posted")
        r["source"] = source
    if k == "Void":
        target = int(field("link"))
        check(target in live and r["note"], "Select an active record and give a reason")
        if live[target]["kind"] in ("Receipt of goods", "Sale return", "Purchase return"):
            check(not any(x.get("link") == live[target]["link"] and x["id"] > target
                          and x["kind"] in ("Sale return","Purchase return") for x in live.values()),
                  "Reverse later returns first")
        if "link" in live[target]:
            check(not any(x.get("link") == live[target]["link"] and x["id"] > target
                          and x.get("refund") for x in live.values()), "Reverse linked refunds first")
        check(not any(target in (x.get("link"), x.get("advance")) for x in live.values()),
              "Void linked transactions first")
        r.update(link=target, party=live[target].get("party", ""))
        return r
    if k in LINKS:
        key = int(field("link"))
        parent = live.get(key)
        check(parent and parent["kind"] in LINKS[k], "Select a valid bill")
        check(not parent.get('factoryWriteoff'), 'Stock write-offs have no cash payment')
        check(parent["date"] <= r["date"], "Transaction predates bill")
        r.update(link=key, party=parent["party"], ref=parent["ref"])
        children = [x for x in live.values() if x.get("link") == key]
        if k.endswith("return") or k == "Receipt of goods":
            qty = number("qty", 1000)
            prior = [x for x in children if x["kind"] == k]
            total = qty + sum(x["qty"] for x in prior)
            check(parent["unit"] not in ("Pack","Piece","Box","g") or qty % 1000 == 0, "Enter whole units")
            limit = parent["qty"]
            if k == "Purchase return":
                limit = parent["received"] + sum(x["qty"] for x in children if x["kind"] == "Receipt of goods" and x["date"] <= r["date"])
            if k == "Receipt of goods":
                total += parent["received"]
            check(total <= limit, "Quantity exceeds remaining quantity")
            r.update(qty=qty, item=parent["item"], unit=parent["unit"])
            if k == "Receipt of goods":
                return r
            for name in ("net", "tax", "cost", "weight", "discount"):
                if name in parent:
                    r[name] = rounded(Decimal(parent[name])*total/parent["qty"]) - sum(x[name] for x in prior)
            r["amount"] = r["net"] + r["tax"]
        else:
            r["amount"] = number("amount")
            if k in ADVANCES:
                adv = live.get(int(field("advance")))
                check(adv and adv["kind"] == ADVANCES[k] and adv["party"] == r["party"]
                      and adv["date"] <= r["date"], "Choose an earlier advance for the same party")
                r["advance"] = adv["id"]
                used = sum(x["amount"] for x in live.values() if x.get("advance") == adv["id"])
                check(used+r["amount"] <= adv["amount"], "Exceeds available advance")
        used = sum(x.get("amount", 0)-x.get("refund", 0) for x in children)
        if k.endswith("return"):
            refund = max(0, used + r["amount"] - parent["amount"])
            check(number("refund",optional=True) == refund,
                  f"Enter the exact refund of ₹{refund/100:.2f} after money has changed hands")
            if refund:
                check(all(x["date"] <= r["date"] for x in children), "Refund predates a linked payment")
                r["refund"] = refund
    elif k in BILLS or k in ("Advance", "Wage advance", "Production"):
        if k == "Production":
            r.update(item=field("item"), weight=number("qty", 1000))
            return r
        r.update(party=field("party"), ref=field("ref"))
        check(not any(x["kind"] == k and x.get("ref","").casefold() == r["ref"].casefold()
                      and (k == "Sale" or x["party"].casefold() == r["party"].casefold()) for x in live.values()),
              "Duplicate reference. Use a unique line reference for each product.")
        if k in BILLS:
            r["due"] = day("due") if data.get("due") else r["date"]
            check(r["due"] >= r["date"], "Due date precedes posting")
        if k in ("Sale", "Purchase"):
            unit = field("unit")
            check(unit in (("kg","Pack","Box","g") if k == "Sale" else ("kg","Pack","Box","g","L","Piece")), "Invalid unit")
            qty = number("qty", 1000)
            check(unit not in ("Piece","Pack","Box","g") or qty % 1000 == 0, "Enter whole units")
            rate = number("rate")
            discount = number("discount", optional=True)
            net = rounded(Decimal(qty)*rate/1000)-discount
            gst = number("gst", optional=True)
            check(net > 0 and gst <= 10000, "Check discount and GST")
            tax = rounded(Decimal(net)*gst/10000)
            r.update(item=field("item"), unit=unit, qty=qty, rate=rate, discount=discount,
                     net=net, tax=tax, amount=net+tax)
            if unit in ("kg","Pack","Box","g"):
                r["weight"] = qty if unit == "kg" else qty//1000 if unit=="g" else qty//1000 * number("grams", 1)
            if k == "Purchase":
                r["received"] = number("received", 1000, True)
                check(unit not in ("Pack","Piece") or r["received"] % 1000 == 0, "Enter whole units")
                check(r["received"] <= qty, "Received quantity exceeds purchase")
            elif data.get("cost"):
                r["cost"] = number("cost", optional=True)
        elif k == "Labour":
            r.update(category="Labour", qty=number("qty",1000), rate=number("rate"),
                     unit=field("unit"), overtime=number("overtime",optional=True),
                     deductions=number("deductions",optional=True))
            check(r["unit"] in ("Day","Hour","Month","kg"), "Invalid wage basis")
            r["amount"] = rounded(Decimal(r["qty"])*r["rate"]/1000)+r["overtime"]-r["deductions"]
        else:
            r["amount"] = number("amount")
            if k == "Expense":
                r["category"] = field("category")
                check(r["category"].lower() not in ("labour","labor","wages & labour","salary","wages"),
                      "Use Labour for wages and salaries")
        if k in ("Labour","Expense"):
            r["paid"] = number("paid", optional=True)
            check(r["paid"] <= r["amount"], "Payment exceeds expense")
    else:
        raise ValueError("Unknown entry")
    if k in ("Collection","Supplier payment","Wage payment","Expense payment","Advance","Wage advance") or r.get("paid") or r.get("refund"):
        r["mode"] = field("mode")
        check(r["mode"] in MODES, "Choose a payment method")
    check(0 < r["amount"] <= 10**13, "Amount out of range")
    if k in LINKS:
        check(used + r["amount"] + parent.get("paid",0) - r.get("refund",0) <= parent["amount"], "Exceeds outstanding balance")
    return r


def journal(data=None, attachment=None):
    if data is None and attachment is None and not DB.exists():
        return []
    DB.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DB)) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS entries(id INTEGER PRIMARY KEY, body TEXT, file BLOB)")
        if attachment == "backup":
            return conn.serialize()
        if attachment:
            result = conn.execute("SELECT file FROM entries WHERE id=?", (attachment,)).fetchone()
            check(result and result[0], "No attachment")
            return result[0]
        if data is not None:
            conn.execute("BEGIN IMMEDIATE")
        rows = [json.loads(x[0]) for x in conn.execute("SELECT body FROM entries ORDER BY id")]
        if data is not None:
            check(data.get("revision") == len(rows), "Records changed. Refresh and check before posting.")
            r = validate(data, rows)
            import operations
            operations.guard(conn,r,rows)
            import review
            review.match_sale(conn,rows,r,reason=data.get('approvalReason',''))
            blob = None
            if data.get("file"):
                blob = base64.b64decode(data["file"], validate=True)
                check(len(blob) <= 2000000 and blob.startswith((b"%PDF",b"\xff\xd8\xff",b"\x89PNG")), "Use PDF, JPEG or PNG up to 2 MB")
                r["file"] = "pdf" if blob.startswith(b"%") else "png" if blob.startswith(b"\x89") else "jpg"
            conn.execute("INSERT INTO entries VALUES (?,?,?)", (r["id"],json.dumps(r),blob))
            rows.append(r)
        return rows


def workbook(rows):
    """One worksheet, with user text always written as literal inline strings."""
    out = io.BytesIO()
    ns = "http://schemas.openxmlformats.org/"
    rel = ns+"officeDocument/2006/relationships"
    main = ns+"spreadsheetml/2006/main"
    def relation(kind, path):
        return f'<Relationships xmlns="{ns}package/2006/relationships"><Relationship Id="rId1" Type="{rel}/{kind}" Target="{path}"/></Relationships>'
    def cell(v):
        if type(v) in (int,float):
            return f'<c><v>{v}</v></c>'
        return '<c t="inlineStr"><is><t>'+escape(str(v))+'</t></is></c>'
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", f'<Types xmlns="{ns}package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        z.writestr("_rels/.rels", relation("officeDocument","xl/workbook.xml"))
        z.writestr("xl/_rels/workbook.xml.rels", relation("worksheet","worksheets/sheet1.xml"))
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{main}" xmlns:r="{rel}"><sheets><sheet name="Report" sheetId="1" r:id="rId1"/></sheets></workbook>')
        content = ''.join('<row>'+''.join(map(cell,row))+'</row>' for row in rows)
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="{main}"><cols><col min="1" max="30" width="22" customWidth="1"/></cols><sheetData>{content}</sheetData></worksheet>')
    return out.getvalue()
