"""Bill groups, draft storage and proof versions in the local accounts database."""
import base64
import json
import os
import subprocess
import tempfile
import re
from decimal import Decimal
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import books
import operations
import review

check = books.check
SEEDS = Path(__file__).with_name('customers.txt').read_text(encoding='utf8').splitlines()


def clean(value):
    check(isinstance(value, str) and len(value) <= 250, 'Invalid field')
    return ' '.join(value.split())


def key(name):
    return ''.join(name.casefold().split())


def upload(encoded):
    raw = base64.b64decode(encoded, validate=True)
    check(0 < len(raw) <= 12000000, 'Each photo must be under 12 MB')
    for magic, ext in [(b'%PDF-', 'pdf'), (b'\xff\xd8\xff', 'jpg'), (b'\x89PNG\r\n\x1a\n', 'png')]:
        if raw.startswith(magic):
            return ext, raw
    raise ValueError('Choose JPEG, PNG or PDF')


def scan(encoded):
    ext,raw=upload(encoded)
    check(ext!='pdf','Choose a photo to scan')
    script=Path(__file__).with_name('bill_scan.ps1').read_text(encoding='utf8')
    with tempfile.TemporaryDirectory() as directory:
        image=Path(directory)/('bill.'+ext)
        image.write_bytes(raw)
        try:
            result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],
                env={**os.environ,'WMS_SCAN_PATH':str(image)},capture_output=True,timeout=25,
                check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        except (OSError,subprocess.SubprocessError) as error:
            raise ValueError('Windows OCR unavailable. Enter details manually.') from error
        return result.stdout.decode('utf-8-sig').strip()


def insert(conn, rows, fields, **extra):
    row = books.validate(fields, rows)
    row.update(extra)
    reason=row.pop('approvalReason','')
    review.match_sale(conn,rows,row,row.get('shipment'),reason)
    operations.guard(conn,row,rows)
    conn.execute('INSERT INTO entries VALUES (?,?,NULL)', (row['id'], json.dumps(row)))
    rows.append(row)
    return row


def post(conn, rows, bill, group):
    kind, party, ref = bill['kind'], clean(bill['party']), clean(bill['ref'])
    check(kind in ('Sale','Purchase') and party and ref, 'Enter a party and bill number')
    check(0 < len(bill['lines']) <= 100, 'Add 1–100 items')
    live = books.active(rows).values()
    check(not any(x['kind']==kind and key(x.get('invoice',x.get('ref','')))==key(ref)
                  and (kind=='Sale' or key(x['party'])==key(party)) for x in live), 'Bill number already posted')
    amount = bill.get('payment') or '0'
    check(re.fullmatch(r'\d{1,10}(\.\d{1,2})?',amount), 'Check payment amount')
    remaining = int(Decimal(amount)*100)
    for i, line in enumerate(bill['lines'],1):
        fields = {k:line.get(k,'') for k in ('item','qty','rate','unit','grams','gst','discount','cost')}
        fields.update(kind=kind,party=party,date=bill['date'],due=bill.get('due',''),
                      ref=ref if i==1 else f'{ref} / {i}',note=bill.get('note',''),received=line['qty'])
        row = insert(conn,rows,fields,bill=group,invoice=ref,billIndex=i-1,stock=bill.get('stock') is True,
                     shipment=bill.get('shipment',''),approvalReason=bill.get('approvalReason',''))
        paid = min(remaining,row['amount'])
        if paid:
            insert(conn,rows,dict(kind='Collection' if kind=='Sale' else 'Supplier payment',
                   date=bill['date'],link=str(row['id']),amount=str(Decimal(paid)/100),
                   mode=bill['mode'],note=ref),paymentBill=group)
            remaining -= paid
    check(not remaining, 'Payment exceeds bill total')


def settle(conn, rows, data):
    live = list(books.active(rows).values())
    amount = data['amount']
    check(re.fullmatch(r'\d{1,10}(\.\d{1,2})?',amount), 'Enter a payment amount')
    remaining = int(Decimal(amount)*100)
    check(remaining > 0, 'Enter a positive amount')
    for entry in live:
        if entry.get('bill','r'+str(entry['id'])) != data['owner'] or entry['kind'] not in ('Sale','Purchase'):
            continue
        used = sum(x.get('amount',0)-x.get('refund',0) for x in live if x.get('link')==entry['id'])
        paid = min(remaining,entry['amount']-used)
        if paid:
            insert(conn,rows,dict(kind='Collection' if entry['kind']=='Sale' else 'Supplier payment',
                   date=data['date'],link=str(entry['id']),amount=str(Decimal(paid)/100),
                   mode=data['mode'],note=data.get('note','')),paymentBill=data['owner'])
            remaining -= paid
    check(not remaining, 'Payment exceeds bill balance')


def allocate(conn, rows, party):
    """Match customer funds oldest first without moving cash again."""
    live = sorted((x for x in books.active(rows).values() if x.get('party')==party),
                  key=lambda x:(x['date'],x['id']))
    used = {}
    for row in live:
        for field in ('link','advance'):
            if field in row:
                k=row[field]
                used[k]=used.get(k,0)+row.get('amount',0)-row.get('refund',0)
    for credit in live:
        if credit['kind']!='Advance' or not credit.get('accountReceipt'):
            continue
        available=credit['amount']-used.get(credit['id'],0)
        for bill in live:
            if not available:
                break
            if bill['kind'] not in ('Sale','Opening due'):
                continue
            k=bill['id']
            paid=min(available,bill['amount']-used.get(k,0))
            if paid>0:
                insert(conn,rows,dict(kind='Apply advance',date=max(credit['date'],bill['date']),
                       link=str(k),advance=str(credit['id']),amount=str(Decimal(paid)/100),
                       note=credit['ref']),automatic=True)
                used[k]=used.get(k,0)+paid
                available-=paid


def handle(data=None, photo=None, staff=None):
    books.DB.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(books.DB)) as conn, conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS entries(id INTEGER PRIMARY KEY, body TEXT, file BLOB);
        CREATE TABLE IF NOT EXISTS profiles(name TEXT PRIMARY KEY, phone TEXT, address TEXT);
        CREATE TABLE IF NOT EXISTS drafts(id TEXT PRIMARY KEY, body TEXT);
        CREATE TABLE IF NOT EXISTS proofs(id INTEGER PRIMARY KEY, owner TEXT, ext TEXT,
             created TEXT, current INTEGER, content BLOB);
        CREATE TABLE IF NOT EXISTS bill_revision(n INTEGER);
        CREATE TABLE IF NOT EXISTS factory(id INTEGER PRIMARY KEY, body TEXT);
        """)
        if photo:
            result=conn.execute('SELECT content FROM proofs WHERE id=?',(photo,)).fetchone()
            check(result,'Proof unavailable')
            return result[0]
        conn.execute('BEGIN IMMEDIATE' if data else 'BEGIN')
        revision=conn.execute('SELECT coalesce(max(n),0) FROM bill_revision').fetchone()[0]
        rows=[json.loads(r[0]) for r in conn.execute('SELECT body FROM entries ORDER BY id')]
        customers={key(n):dict(name=n,phone='',address='') for n in SEEDS}
        for name,phone,address in conn.execute('SELECT * FROM profiles'):
            customers[key(name)]=dict(name=name,phone=phone,address=address)
        for r in rows:
            if r['kind'] in ('Sale','Advance','Opening due'):
                customers.setdefault(key(r['party']),dict(name=r['party'],phone='',address=''))
        if staff:
            import factory
            return factory.process(conn,rows,customers,data,staff,revision)
        if data:
            check(data.get('version')==revision and data.get('revision')==len(rows),'Records changed. Refresh before saving.')
            action=data['action']
            if action=='settle':
                settle(conn,rows,data)
            elif action=='customer':
                name=clean(data['name'])
                check(name and (key(name) not in customers or data.get('edit')==customers[key(name)]['name']==name),'Customer already exists or name missing')
                conn.execute('INSERT OR REPLACE INTO profiles VALUES(?,?,?)',(name,clean(data['phone']),clean(data['address'])))
            else:
                owner=clean(data['owner'])
                existing={r.get('bill','r'+str(r['id'])) for r in rows}
                if action=='proof':
                    check(owner in existing and data.get('files'),'Choose a bill and proof')
                else:
                    check(action in ('draft','post') and re.fullmatch('b[0-9a-f-]{36}',owner)
                          and owner not in existing,'Invalid or already posted bill')
                if data.get('replace') and data.get('files'):
                    conn.execute('UPDATE proofs SET current=0 WHERE owner=?',(owner,))
                for encoded in data.get('files',[]):
                    ext,raw=upload(encoded)
                    conn.execute('INSERT INTO proofs VALUES(NULL,?,?,?,1,?)',
                                 (owner,ext,datetime.now(timezone.utc).isoformat(timespec='seconds'),raw))
                previous=conn.execute('SELECT body FROM drafts WHERE id=?',(owner,)).fetchone()
                if action in ('draft','post'):
                    data['bill'].pop('shipment',None)
                if previous and action in ('post','draft'):
                    original=json.loads(previous[0])
                    if original.get('shipment'):
                        bill=data['bill']
                        check(len(original['lines'])==len(bill['lines']) and all(not a.get('cost') or a['cost']==b.get('cost') for a,b in zip(original['lines'],bill['lines'])),'Calculated batch cost must match delivery')
                        check(all(original[f]==bill[f] for f in ('kind','party','date')) and not bill.get('stock'),
                              'Delivered customer, date and stock movement are fixed')
                        keys=('item','qty','unit','rate')
                        check([[l[k] for k in keys] for l in original['lines']]==[[l[k] for k in keys] for l in bill['lines']],
                              'Product, quantity and price must match delivered cartons')
                        bill['shipment']=original['shipment']
                if action=='draft':
                    conn.execute('INSERT OR REPLACE INTO drafts VALUES(?,?)',(owner,json.dumps(data['bill'])))
                if action=='post':
                    check(conn.execute('SELECT 1 FROM proofs WHERE owner=? AND current=1',(owner,)).fetchone(),
                          'Add a bill photo or PDF, or save as draft.')
                    bill=data['bill']
                    if bill['kind']=='Sale':
                        name=clean(bill['party'])
                        if key(name) in customers:
                            bill['party']=customers[key(name)]['name']
                    post(conn,rows,bill,owner)
                    if bill['kind']=='Sale':
                        allocate(conn,rows,bill['party'])
                    conn.execute('DELETE FROM drafts WHERE id=?',(owner,))
            conn.execute('DELETE FROM bill_revision')
            conn.execute('INSERT INTO bill_revision VALUES(?)',(revision+1,))
            return {'saved':True}
        return dict(version=revision,rows=rows,customers=list(customers.values()),
                    drafts={i:json.loads(body) for i,body in conn.execute('SELECT * FROM drafts')},
                    proofs=[dict(id=i,owner=o,ext=e,created=t,current=c) for i,o,e,t,c in
                            conn.execute('SELECT id,owner,ext,created,current FROM proofs ORDER BY id')])
