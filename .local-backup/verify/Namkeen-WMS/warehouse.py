"""Warehouse records and inventory rules. Quantities are kg, amounts are INR."""
from decimal import Decimal
from datetime import date, datetime
from collections import defaultdict
import json
import re

# One definition drives the forms, validation, reports and exports.
SCHEMA = {
    'products': ('Products', 'sku name category price minimum'),
    'suppliers': ('Suppliers', 'name contact phone'),
    'customers': ('Customers', 'name contact phone'),
    'distributors': ('Distributors', 'name region phone'),
    'purchase': ('Purchase orders', 'supplier product qty amount due'),
    'receiving': ('Receiving', 'purchase batch location qty expiry'),
    'opening': ('Opening stock', 'product batch location qty expiry'),
    'production': ('Production', 'source consumed product batch location qty expiry'),
    'transfer': ('Bin transfers', 'source location qty'),
    'adjust': ('Stock corrections', 'source direction qty reason'),
    'quality': ('Quality holds', 'source qty reason'),
    'dispatch': ('Sales & dispatch', 'buyer source qty amount due'),
    'returns': ('Returns', 'dispatch qty reason'),
    'logistics': ('Shipments', 'dispatch carrier tracking'),
    'finance': ('Payments', 'invoice amount reference'),
    'expenses': ('Expenses', 'category amount reason'),
    'maintenance': ('Maintenance', 'equipment reason due'),
    'workers': ('Staff', 'name role phone'),
    'attendance': ('Attendance', 'worker day hours'),
    'company': ('Company profile', 'name address phone registration'),
}
LABEL = dict(sku='SKU', qty='Quantity (kg)', consumed='Input (kg)', amount='Amount (₹)',
             price='Price per kg (₹)', minimum='Reorder level (kg)', source='Stock lot',
             batch='Batch number', location='Destination bin', buyer='Customer or distributor',
             registration='Registration number', due='Due date', invoice='Order', expiry='Expiry date',
             reference='Payment reference', worker='Staff member', purchase='Purchase order',
             product='Product', dispatch='Sales order', day='Work date')
RELATIONS = dict(product=['products'], supplier=['suppliers'], buyer=['customers','distributors'],
                 worker=['workers'], purchase=['purchase'], dispatch=['dispatch'], invoice=['purchase','dispatch'])
ACTIONS = {'quality':('Held','Release','Released'), 'dispatch':('Reserved','Ship','Shipped'),
           'maintenance':('Open','Complete','Completed'),'logistics':('In transit','Deliver','Delivered')}
NUMBERS = {'qty','consumed','price','minimum','hours','amount'}
DATES = {'day','due','expiry'}
D = Decimal
ZERO = D(0)

def require(ok, message):
    if not ok:
        raise ValueError(message)

def fields(kind):
    return SCHEMA[kind][1].split()

def label(key):
    return LABEL.get(key,key.capitalize())

def clean(kind, form):
    values = {}
    for k in fields(kind):
        v = form.get(k,'').strip()
        require(0 < len(v) <= 160, f'Enter {label(k)} (up to 160 characters).')
        if k in NUMBERS:
            places = 2 if k in ('amount','price','hours') else 3
            require(re.fullmatch(r'\d{1,10}(?:\.\d{1,'+str(places)+'})?',v), f'Check {label(k)}.')
            require(D(v)>0 or k in ('price','minimum'), 'Quantity or amount must be positive.')
            if k=='hours': require(D(v)<=24,'Hours cannot exceed 24.')
        if k in DATES:
            date.fromisoformat(v)
            if k=='day': require(v<=date.today().isoformat(),'Attendance cannot be in the future.')
        if k=='direction': require(v in ['Increase','Decrease'],'Select a correction direction.')
        if k=='sku':
            v=v.upper()
            require(re.fullmatch(r'[A-Z0-9./+% $-]{1,32}',v),'Enter a Code 39 compatible SKU (up to 32 characters).')
        if k in ('batch','location'): v=v.upper()
        values[k]=v
    return values

def initialize(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS admin(name TEXT PRIMARY KEY,salt BLOB,digest BLOB);
    CREATE TABLE IF NOT EXISTS records(id INTEGER PRIMARY KEY AUTOINCREMENT,kind TEXT,data TEXT,created TEXT);
    CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY,at TEXT,actor TEXT,action TEXT,record INTEGER,details TEXT);
    """)

def now():
    return datetime.now().astimezone().isoformat(timespec='seconds')

def load(db):
    return {str(i):dict(json.loads(data),kind=k,created=t,id=str(i)) for i,k,data,t in db.execute(
        'SELECT id,kind,data,created FROM records ORDER BY id')}

def lot(product,batch,location):
    return '|'.join([product,batch,location])

def project(rows):
    stock={}
    paid=defaultdict(Decimal)
    received=defaultdict(Decimal)
    returned=defaultdict(Decimal)
    unique=set()
    expiry={}
    def once(*keys):
        require(keys not in unique,'Duplicate record. Check the identifier or existing entry.')
        unique.add(keys)
    def deposit(product,batch,location,qty,end):
        require('|' not in batch+location,'Use a bin and batch without |.')
        require(expiry.setdefault((product,batch),end)==end,'Batch expiry does not match.')
        key=lot(product,batch,location)
        line=stock.setdefault(key,dict(product=product,batch=batch,location=location,
                     expiry=end,onHand=ZERO,reserved=ZERO,held=ZERO))
        line['onHand']+=qty
        return line
    for r in rows.values():
        k=r['kind']
        for field in fields(k):
            if field in RELATIONS:
                require(rows.get(r[field],{}).get('kind') in RELATIONS[field], 'Required linked record is missing.')
        if k=='products': once(k,r['sku'])
        if k=='company': once(k)
        if k=='attendance': once(k,r['worker'],r['day'])
        if k=='finance':
            once(k,r['reference'])
            key=r['invoice']
            paid[key]+=D(r['amount'])
            require(paid[key]<=D(rows[key]['amount']),'Payment exceeds outstanding amount.')
        if k=='logistics':
            once(k,r['dispatch'])
            require(rows[r['dispatch']]['status']=='Shipped','Ship this order first.')
        qty=D(r.get('qty','0'))
        if k=='receiving':
            po=rows[r['purchase']]
            received[po['id']]+=qty
            require(received[po['id']]<=D(po['qty']),'Receipt exceeds remaining purchase quantity.')
            deposit(po['product'],r['batch'],r['location'],qty,r['expiry'])
        if k in ('opening','production'):
            deposit(r['product'],r['batch'],r['location'],qty,r['expiry'])
        if k=='returns':
            order=rows[r['dispatch']]
            require(order['status']=='Shipped','Only shipped orders can be returned.')
            returned[order['id']]+=qty
            require(returned[order['id']]<=D(order['qty']),'Return exceeds shipped quantity.')
            stock[order['source']]['onHand']+=qty
            if r['status']=='Held': stock[order['source']]['held']+=qty
        if 'source' in r:
            require(r['source'] in stock,'Stock lot is missing or in use.')
            line=stock[r['source']]
            if k=='quality' and r['status']=='Held': line['held']+=qty
            if k=='adjust': line['onHand']+=qty if r['direction']=='Increase' else -qty
            if k=='dispatch':
                if r['status']=='Reserved': line['reserved']+=qty
                else: line['onHand']-=qty
            if k=='transfer':
                require(r['location']!=line['location'],'Choose another destination bin.')
                line['onHand']-=qty
                deposit(line['product'],line['batch'],r['location'],qty,line['expiry'])
            if k=='production':
                require(r['product']!=line['product'],'Select a different output product.')
                line['onHand']-=D(r['consumed'])
            require(line['onHand']>=line['reserved']+line['held'],'Insufficient available stock or a dependent movement exists.')
    for line in stock.values():
        free=line['onHand']-line['reserved']-line['held']
        line['available']=free if line['expiry']>=date.today().isoformat() else ZERO
    return stock,paid,received,returned

ACTIONS['returns']=('Held','Release','Released')

def change(db,actor,form):
    # Caller holds a write transaction. Replay before committing so invalid changes roll back.
    rows=load(db)
    kind=form.get('kind')
    require(kind in SCHEMA,'Unknown module.')
    op=form['op']
    key=form.get('id','')
    old=rows.get(key)
    if op!='add': require(old and old['kind']==kind,'Record no longer exists.')
    stamp=now()
    if op=='delete':
        require(not any(key==r[f] for r in rows.values() for f in fields(r['kind']) if f in RELATIONS),
                'This record is in use. Remove dependent records first.')
        require(kind in ('products','suppliers','customers','distributors','workers','maintenance','company','expenses','attendance') or
                (kind=='dispatch' and old['status']=='Reserved') or kind=='purchase','Use a stock correction for posted movements.')
        db.execute('DELETE FROM records WHERE id=?',(key,))
        data=old
    else:
        if op=='advance':
            require(kind in ACTIONS and old['status']==ACTIONS[kind][0],'Action unavailable.')
            data={f:old[f] for f in fields(kind)}
            data['status']=ACTIONS[kind][2]
        else:
            require(op=='add' or (op=='edit' and kind in ('products','suppliers','customers','distributors','workers','company','expenses','attendance','maintenance')), 'Action unavailable.')
            data=clean(kind,form)
            if kind in ACTIONS: data['status']=old['status'] if old and op=='edit' else ACTIONS[kind][0]
        if kind in ('production','dispatch') and op in ('advance','add'):
            line=project(rows)[0].get(data['source'])
            require(line and line['expiry']>=date.today().isoformat(),'Choose an unexpired lot.')
        if op=='add':
            key=str(db.execute('INSERT INTO records(kind,data,created) VALUES(?,?,?)',(kind,json.dumps(data),stamp)).lastrowid)
        else:
            db.execute('UPDATE records SET data=? WHERE id=?',(json.dumps(data),key))
    project(load(db))
    db.execute('INSERT INTO history(at,actor,action,record,details) VALUES(?,?,?,?,?)',
               (stamp,actor,op+' '+kind,key,json.dumps(data,ensure_ascii=False)))
    return key

