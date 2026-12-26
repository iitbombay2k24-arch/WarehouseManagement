"""Server-rendered WMS. Forms work without JavaScript or third-party CDNs."""
from html import escape
from urllib.parse import urlencode
from decimal import Decimal as D
from datetime import date
from warehouse import SCHEMA, ACTIONS, NUMBERS, DATES, RELATIONS, fields, label, load, project

GROUPS = {
 'Overview':['dashboard','alerts','reports','history'],
 'Stock':['products','inventory','opening','transfer','adjust','quality','barcode'],
 'Operations':['purchase','receiving','production','dispatch','returns','logistics'],
 'Partners':['suppliers','scorecard','customers','distributors'],
 'Administration':['finance','expenses','workers','attendance','maintenance','company','settings']
}
TITLES = {k:v[0] for k,v in SCHEMA.items()}
TITLES.update(dashboard='Control tower',alerts='Alerts',reports='Reports',history='Activity log',
              inventory='Inventory & batches',barcode='Barcode labels',settings='Account',scorecard='Supplier scorecard')
EDIT = {'products','suppliers','customers','distributors','workers','company','expenses','attendance','maintenance'}
def e(x): return escape(str(x),quote=True)
def num(x): return f'{D(x):,.3f}'.rstrip('0').rstrip('.')
def money(x): return f'₹{D(x):,.2f}'
def link(route,text,style='',**args):
    return f'<a class="{style}" href="/{route}{e("?"+urlencode(args)) if any(args.values()) else ""}">{e(text)}</a>'
def hidden(**values):
    return ''.join(f'<input type="hidden" name="{k}" value="{e(v)}">' for k,v in values.items())
def shell(title,content):
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>{e(title)} · Namkeen WMS</title><link rel="stylesheet" href="/index.css">
    <script src="/app.js" defer></script></head><body>{content}</body></html>"""
def login(setup=False,error=''):
    title='Create local administrator' if setup else 'Sign in'
    return shell(title,f"""<main class="login"><section><div class="brand"><b>W</b> Namkeen WMS</div>
    <h1>{title}</h1><p role="alert">{e(error)}</p>
    <form method="post" action="/{'setup' if setup else 'login'}">
    <label>Username<input required name="name" autocomplete="username"></label>
    <label>Password<input required name="password" type="password" autocomplete="{'new' if setup else 'current'}-password"></label>
    <button>{title}</button></form></section></main>""")

def table(cols,rows,actions=None):
    if not rows: return '<p class="empty">No matching records.</p>'
    head=''.join('<th>'+e(c)+'</th>' for c in cols)
    if actions: head+='<th>Actions</th>'
    body=''
    for i,row in enumerate(rows):
        cells=''.join('<td>'+e(x)+'</td>' for x in row)
        if actions: cells+='<td class="actions">'+actions(i)+'</td>'
        body+='<tr>'+cells+'</tr>'
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'

def barcode(text):
    alphabet='0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ-. $/+%*'
    patterns=[0x034,0x121,0x061,0x160,0x031,0x130,0x070,0x025,0x124,0x064,
        0x109,0x049,0x148,0x019,0x118,0x058,0x00D,0x10C,0x04C,0x01C,
        0x103,0x043,0x142,0x013,0x112,0x052,0x007,0x106,0x046,0x016,
        0x181,0x0C1,0x1C0,0x091,0x190,0x0D0,0x085,0x184,0x0C4,0x0A8,0x0A2,0x08A,0x02A,0x094]
    x,bars=12,''
    for ch in '*'+text+'*':
        for i,b in enumerate(f'{patterns[alphabet.index(ch)]:09b}'):
            width=3 if b=='1' else 1
            if not i%2: bars+=f'<rect x="{x}" width="{width}" height="54"/>'
            x+=width
        x+=1
    return f'<svg viewBox="0 0 {x+12} 54" width="{x+12}" role="img" aria-label="{e(text)}">{bars}</svg>'

class View:
    def __init__(self,db,user,csrf):
        self.db,self.user,self.csrf=db,user,csrf
        self.rows=load(db)
        self.stock,self.paid,self.received,self.returned=project(self.rows)
        self.rev=db.execute('SELECT COALESCE(MAX(id),0) FROM history').fetchone()[0]
        self.alerts=[]
        for r in self.of('products'):
            available=sum(x['available'] for x in self.stock.values() if x['product']==r['id'])
            if available<=D(r['minimum']):
                self.alerts.append(['Reorder',self.desc(r['id']),num(available)+' kg available'])
        for r in self.stock.values():
            if r['onHand'] and r['expiry']<date.today().isoformat():
                self.alerts.append(['Expired',self.desc(r['product']),r['batch']+' · '+r['location']])
        for r in self.rows.values():
            if r.get('status')=='Held': self.alerts.append(['Quality hold',self.desc(r['id']),r['reason']])
            if 'due' in r and r['due']<date.today().isoformat() and self.status(r) not in ('Completed','Received','Shipped'):
                self.alerts.append(['Overdue',self.desc(r['id']),r['due']])
    def of(self,k):
        return [r for r in self.rows.values() if r['kind']==k]
    def desc(self,key):
        r=self.rows[key]
        title=r.get('name') or r.get('equipment') or TITLES[r['kind']]
        if r.get('sku'): title=r['sku']+' · '+title
        if r['kind']=='purchase': title+=' · '+self.rows[r['product']]['sku']
        if r['kind']=='dispatch': title+=' · '+self.rows[r['buyer']]['name']
        return '#'+key+' '+title
    def lotname(self,x):
        return self.desc(x['product'])+' / '+x['batch']+' / '+x['location']
    def status(self,r):
        if r['kind']=='purchase':
            n=self.received[r['id']]
            return 'Received' if n==D(r['qty']) else 'Partial' if n else 'Open'
        return r.get('status','')
    def post(self,route,op,text,key=''):
        return f'<form method="post" action="/{route}">'+hidden(csrf=self.csrf,rev=self.rev,op=op,id=key)+f'<button class="small">{e(text)}</button></form>'
    def form(self,k,old):
        inputs=''
        for f in fields(k):
            opts=None
            if f in RELATIONS:
                opts=[(r['id'],self.desc(r['id'])) for r in self.rows.values() if r['kind'] in RELATIONS[f]]
                if k in ('returns','logistics'): opts=[o for o in opts if self.rows[o[0]]['status']=='Shipped']
                if k=='receiving': opts=[o for o in opts if self.status(self.rows[o[0]])!='Received']
                if k=='logistics': opts=[o for o in opts if o[0] not in {ship['dispatch'] for ship in self.of('logistics')}]
                if k=='returns': opts=[o for o in opts if self.returned[o[0]]<D(self.rows[o[0]]['qty'])]
                if k=='finance': opts=[o for o in opts if self.paid[o[0]]<D(self.rows[o[0]]['amount'])]
            if f=='source':
                opts=[(key,self.lotname(v)+' · '+num(v['available'])+' kg available') for key,v in self.stock.items()
                      if k not in ('production','dispatch') or v['available']>0]
            if f=='direction': opts=[(x,x) for x in ('Increase','Decrease')]
            value=old.get(f,'')
            if opts is not None:
                if not opts:
                    other={'source':'inventory','invoice':'finance','buyer':'customers'}.get(f,(RELATIONS.get(f) or ['products'])[0])
                    if f=='invoice': other='purchase'
                    return f'<p>No eligible {e(label(f).lower())} records. '+link(other,'Open '+TITLES[other])+'</p>'
                input_html=f'<select name="{f}" required><option value="">Select…</option>'+''.join(
                    f'<option value="{e(key)}" {"selected" if key==value else ""}>{e(title)}</option>' for key,title in opts)+'</select>'
            else:
                attr='type="date"' if f in DATES else 'type="text" maxlength="160"'
                if f in NUMBERS:
                    attr='type="number" min="0" step="'+('0.01' if f in ('amount','price','hours') else '0.001')+'"'
                input_html=f'<input required {attr} name="{f}" value="{e(value)}">'
            inputs+=f'<label>{e(label(f))}{input_html}</label>'
        return f'<form class="entry" method="post" action="/{k}">'+hidden(csrf=self.csrf,rev=self.rev,op='edit' if old else 'add',id=old.get('id',''))+inputs+'<div><button>Save</button> '+link(k,'Cancel')+'</div></form>'
    def dataset(self,k):
        ids=[]
        if k=='inventory':
            return ['Product','Batch','Bin','Expiry','On hand (kg)','Reserved','Held','Available'],[
                [self.desc(x['product']),x['batch'],x['location'],x['expiry']]+[num(x[v]) for v in ('onHand','reserved','held','available')] for x in self.stock.values()],ids
        if k=='alerts': return ['Type','Record','Detail'],self.alerts,ids
        if k=='history':
            return ['Time','User','Change','Record','Details'],list(self.db.execute('SELECT at,actor,action,record,details FROM history ORDER BY id DESC')),ids
        if k=='scorecard':
            result=[]
            for s in self.of('suppliers'):
                orders=[r for r in self.of('purchase') if r['supplier']==s['id']]
                result.append([s['name'],len(orders),sum(self.status(o)=='Received' for o in orders),
                               num(sum(self.received[o['id']] for o in orders)),money(sum(D(o['amount']) for o in orders))])
            return ['Supplier','Orders','Complete','Received (kg)','Ordered'],result,ids
        if k=='reports':
            return ['Order','Party','Status','Order value','Paid','Balance'],[
                [self.desc(r['id']),self.desc(r.get('supplier') or r['buyer']),self.status(r),money(r['amount']),
                 money(self.paid[r['id']]),money(D(r['amount'])-self.paid[r['id']])] for r in self.rows.values() if r['kind'] in ('purchase','dispatch')],ids
        cols=['ID']+[label(f) for f in fields(k)]
        if k in ACTIONS or k=='purchase': cols.append('Status')
        if k=='purchase': cols.append('Received (kg)')
        if k=='dispatch': cols.append('Returned (kg)')
        cols.append('Recorded')
        result=[]
        for r in reversed(self.of(k)):
            row=['#'+r['id']]
            for f in fields(k):
                v=r[f]
                if f in RELATIONS: v=self.desc(v)
                if f=='source': v=self.lotname(self.stock[v])
                if f in ('amount','price'): v=money(v)
                row.append(v)
            if self.status(r): row.append(self.status(r))
            if k=='purchase': row.append(num(self.received[r['id']]))
            if k=='dispatch': row.append(num(self.returned[r['id']]))
            result.append(row+[r['created']])
            ids.append(r['id'])
        return cols,result,ids

    def dashboard(self):
        cards=''
        for key,title in [('onHand','On hand'),('available','Available'),('reserved','Reserved'),('held','On hold')]:
            amount=sum(v[key] for v in self.stock.values())
            cards+=f'<a href="/inventory"><span>{title}</span><strong>{num(amount)} <small>kg</small></strong></a>'
        intro=''
        if not self.of('products'):
            intro='<section class="intro"><h2>Set up your warehouse</h2><p>Add a product, then enter opening stock or receive a purchase order.</p>'+link('products','Add first product','button',new=1)+'</section>'
        elif not self.stock:
            intro='<section>'+link('opening','Enter opening stock','button',new=1)+'</section>'
        tasks=[
            ('purchase','Orders awaiting receipt',sum(self.status(o)!='Received' for o in self.of('purchase'))),
            ('dispatch','Orders awaiting dispatch',sum(o['status']=='Reserved' for o in self.of('dispatch'))),
            ('maintenance','Open maintenance jobs',sum(o['status']=='Open' for o in self.of('maintenance'))),
            ('alerts','Alerts to review',len(self.alerts))]
        queue=''.join(f'<a class="row" href="/{route}">{title}<b>{count} ›</b></a>' for route,title,count in tasks)
        activity=list(self.db.execute('SELECT at,action,record FROM history ORDER BY id DESC LIMIT 6'))
        return intro+f'<div class="cards">{cards}</div><div class="twocol"><section><h2>Work queue</h2>{queue}</section><section><h2>Recent activity</h2>'+table(['Time','Action','ID'],activity)+'</section></div><section><h2>Inventory by lot</h2>'+table(*self.dataset('inventory')[:2])+'</section>'
    def module(self,k,q):
        if k=='dashboard': return self.dashboard()
        if k=='settings':
            return '<section><h2>Change password</h2><form method="post" action="/settings">'+hidden(csrf=self.csrf,rev=self.rev,op='password')+'<label>Current password<input required type="password" name="current"></label><label>New password · at least 12 characters<input minlength="12" required type="password" name="password"></label><button>Update password</button></form></section>'
        if k=='barcode':
            tags=''.join(f'<section class="tag"><h2>{e(r["name"])}</h2>{barcode(r["sku"])}<p>{e(r["sku"])}</p></section>' for r in self.of('products') if not q.get('id') or q['id']==r['id'])
            return tags or '<section>'+link('products','Add a product to generate labels','button',new=1)+'</section>'
        if q.get('delete'):
            key=q['delete']
            if key in self.rows and self.rows[key]['kind']==k:
                return '<section><h2>Remove '+e(self.desc(key))+'?</h2><p>Linked records cannot be removed.</p>'+self.post(k,'delete','Confirm removal',key)+' '+link(k,'Cancel')+'</section>'
        if k in SCHEMA and ('new' in q or 'edit' in q):
            old=self.rows.get(q.get('edit'),{})
            if old.get('kind',k)!=k: raise ValueError('Invalid record.')
            return '<section><h2>'+('Edit record' if old else 'New record')+'</h2>'+self.form(k,old)+'</section>'
        cols,rows,ids=self.dataset(k)
        term=q.get('q','').strip()
        indices=[i for i,r in enumerate(rows) if term.lower() in ' '.join(map(str,r)).lower()]
        def buttons(i):
            key=ids[indices[i]]
            r=self.rows[key]
            html=''
            if k in EDIT: html+=link(k,'Edit','small',edit=key)
            if k in ACTIONS and r['status']==ACTIONS[k][0]: html+=self.post(k,'advance',ACTIONS[k][1],key)
            if k in EDIT or k=='purchase' or (k=='dispatch' and r['status']=='Reserved'):
                html+=link(k,'Remove','small danger',delete=key)
            if k=='products': html+=link('barcode','Label','small',id=key)
            return html
        tools=f'<form action="/{k}"><input type="search" name="q" placeholder="Filter records" aria-label="Filter records" value="{e(term)}"><button class="small">Search</button></form>'
        if term: tools+=link(k,'Clear')
        tools+=link('export/'+k,'Export CSV','small',q=term)
        if k in SCHEMA and (k!='company' or not rows): tools+=link(k,'Add record','button',new=1)
        if k=='inventory': tools+=link('opening','Enter stock','button',new=1)
        if k=='products': tools+=link('import','Import CSV','small')
        if k=='reports': tools+=link('backup','Download all records','small')
        summary=''
        if k in ('reports','finance'):
            def balance(t): return money(sum(D(r['amount'])-self.paid[r['id']] for r in self.of(t)))
            expenses=money(sum(D(r['amount']) for r in self.of('expenses')))
            summary=f'<section>Open sales balance <b>{balance("dispatch")}</b> · Purchase balance <b>{balance("purchase")}</b> · Expenses <b>{expenses}</b><p>Based on order totals and posted payments. Returns do not automatically issue credits.</p></section>'
        action=buttons if ids and k in EDIT|set(ACTIONS)|{'purchase'} else None
        return summary+'<section><div class="tools">'+tools+'</div>'+table(cols,[rows[i] for i in indices],action)+'</section>'
    def page(self,k,q,error=''):
        nav=''
        for group,routes in GROUPS.items():
            nav+=f'<h3>{group}</h3>'+''.join(link(r,TITLES[r]+(f' ({len(self.alerts)})' if r=='alerts' else ''),'active' if k==r else '') for r in routes)
        if k=='import':
            content='<section><h2>Import products</h2><p>Paste CSV, including the header. All rows must be valid and SKUs unique.</p><form method="post" action="/import">'+hidden(csrf=self.csrf,rev=self.rev,op='import')+'<textarea name="csv" required rows="8" aria-label="Product CSV">sku,name,category,price,minimum\n</textarea><button>Import products</button> '+link('products','Cancel')+'</form></section>'
        else: content=self.module(k,q)
        title=TITLES.get(k,'Product import')
        message=f'<p role="alert">{e(error)}</p>' if error else ('<p class="success">Changes saved.</p>' if q.get('saved')==str(self.rev) else '')
        return shell(title,f"""<aside><div class="brand"><b>W</b> Namkeen WMS</div>{nav}</aside>
        <main><header><div><small>WAREHOUSE MANAGEMENT</small><h1>{e(title)}</h1></div>
        <div class="tools">{e(self.user)} <button class="small" id="print">Print</button>{self.post('logout','logout','Sign out')}</div></header>
        {message}{content}</main>""")


