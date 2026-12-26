"""Real HTTP form submissions against a fresh temporary warehouse, never the working database."""
import csv
import http.client
import io
import re
import sqlite3
import tempfile
import threading
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode
from contextlib import closing
import server
from views import TITLES, SCHEMA
from warehouse import initialize, load, project, D

class Quiet(server.APIServer):
    def log_message(self,*args): pass

class Page(HTMLParser):
    def __init__(self,html):
        super().__init__()
        self.forms=[]
        self.links=[]
        self.feed(html)
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='select': self.select=a['name']
        if tag=='option' and 'selected' in a: self.forms[-1][1][self.select]=a['value']
        if tag=='a': self.links.append(a['href'])
        if tag=='form': self.forms.append([a.get('action'),{}])
        if tag in ('input','select','textarea') and a.get('name'):
            self.forms[-1][1][a['name']]=a.get('value','')

class Workflow(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr,server,'DB_FILE',server.DB_FILE)
        server.DB_FILE=Path(tmp.name)/'test.db'
        self.db=sqlite3.connect(server.DB_FILE)
        self.addCleanup(self.db.close)
        initialize(self.db)
        self.http=server.WMSServer(('127.0.0.1',0),Quiet)
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        threading.Thread(target=self.http.serve_forever,args=(.01,),daemon=True).start()
        self.cookie=''
        self.password='temporary test only'
        self.request('/setup',dict(name='tester',password=self.password),303)
    def request(self,path,data=None,want=200):
        with closing(http.client.HTTPConnection(*self.http.server_address,timeout=6)) as client:
            client.request('POST' if data is not None else 'GET',path,
                urlencode(data) if data is not None else None,{'Cookie':self.cookie,'Content-Type':'application/x-www-form-urlencoded'})
            resp=client.getresponse()
            text=resp.read().decode('utf-8-sig')
            if resp.getheader('Set-Cookie'): self.cookie=resp.getheader('Set-Cookie').split(';')[0]
            self.assertEqual(resp.status,want,(path, re.findall('<p role="alert">(.*?)</p>',text)))
            return text
    def submit(self,path,op='add',want=303,key=None,**values):
        forms=Page(self.request(path)).forms
        options=[(url,data) for url,data in forms if data.get('op')==op and (key is None or data.get('id')==key)]
        self.assertTrue(options,(path,op))
        url,data=options[0]
        self.assertTrue(set(values)<=data.keys(),(data.keys(),values.keys()))
        self.request(url,{**data,**values},want)
        return str(self.db.execute('SELECT MAX(id) FROM records').fetchone()[0])
    def add(self,k,want=303,**kw):
        return self.submit('/'+k+'?new=1',want=want,**kw)
    def product(self,sku='RAW'):
        return self.add('products',sku=sku,name='Test '+sku,category='Food',price='2.25',minimum='1')
    def stock(self): return project(load(self.db))[0]
    def test_blank_routes_and_exports(self):
        self.assertFalse(load(self.db))
        nav=Page(self.request('/dashboard')).links
        for k in TITLES:
            self.assertIn('/'+k,nav)
            html=self.request('/'+k)
            self.assertNotIn('Mega Mart',html)
            if k in SCHEMA: self.request('/'+k+'?new=1')
        for k in server.EXPORTS:
            self.assertEqual(len(list(csv.reader(io.StringIO(self.request('/export/'+k))))),1)
        self.assertFalse(load(self.db))
        self.request('/.env',want=404)
        self.request('/warehouse.db',want=404)
        self.request('/api/all',want=404)
        self.request('/index.css')
        self.request('/app.js')
    def test_access_and_stale_submission(self):
        self.request('/products',{'csrf':'wrong'},403)
        url,data=Page(self.request('/products?new=1')).forms[-1]
        self.product()
        self.request(url,data,422)
        self.submit('/settings','password',current=self.password,password='second test pass')
        self.request('/login',dict(name='tester',password=self.password),401)
        self.request('/login',dict(name='tester',password='second test pass'),303)
        self.submit('/dashboard','logout')
        self.request('/export/products',want=401)
        self.assertIn('Sign in',self.request('/products'))
    def test_import_export_and_persistence(self):
        header='sku,name,category,price,minimum\n'
        row='FOOD,=test,Goods,10,2\n'
        self.submit('/import','import',422,csv=header+row+row)
        self.assertFalse(load(self.db))
        self.submit('/import','import',csv=header+row)
        self.assertIn("'=test",self.request('/export/products?q=FOOD'))
        self.assertIn('No matching',self.request('/products?q=none'))
        self.assertIn('<svg',self.request('/barcode'))
        with closing(sqlite3.connect(server.DB_FILE)) as db:
            initialize(db)
            self.assertEqual(len(load(db)),1)
    def test_full_flow(self):
        raw=self.product()
        finished=self.product('FIN')
        supplier=self.add('suppliers',name='Vendor',contact='Procurement',phone='123')
        customer=self.add('customers',name='Customer',contact='Store',phone='234')
        due='2099-01-01'
        po=self.add('purchase',supplier=supplier,product=raw,qty='10',amount='80',due=due)
        self.submit('/products?delete='+raw,'delete',422)
        receipt=dict(purchase=po,batch='R',location='A',expiry=due)
        self.add('receiving',qty='6',**receipt)
        self.add('receiving',422,qty='5',**receipt)
        self.add('receiving',qty='4',**receipt)
        self.assertIn('Received',self.request('/purchase'))
        self.assertIn('₹80.00',self.request('/scorecard'))
        self.add('finance',invoice=po,amount='40',reference='PAY1')
        self.add('finance',422,invoice=po,amount='41',reference='PAY2')
        self.add('finance',invoice=po,amount='40',reference='PAY2')
        source=raw+'|R|A'
        self.add('production',source=source,consumed='6',product=finished,batch='P',location='B',qty='5',expiry=due)
        self.assertEqual(self.stock()[source]['available'],4)
        self.add('transfer',source=source,location='C',qty='2')
        self.add('adjust',source=source,direction='Decrease',qty='0.25',reason='Loss')
        self.assertEqual(self.stock()[source]['onHand'],D('1.75'))
        lot=finished+'|P|B'
        self.add('quality',source=lot,qty='2',reason='Inspect')
        sale=dict(buyer=customer,source=lot,amount='100',due=due)
        self.add('dispatch',422,qty='4',**sale)
        self.submit('/quality','advance')
        order=self.add('dispatch',qty='4',**sale)
        self.assertEqual(self.stock()[lot]['reserved'],4)
        self.submit('/dispatch','advance')
        self.assertEqual(self.stock()[lot]['onHand'],1)
        self.add('logistics',dispatch=order,carrier='Road',tracking='TRACK')
        self.submit('/logistics','advance')
        self.add('returns',dispatch=order,qty='1',reason='Check')
        self.assertEqual(self.stock()[lot]['available'],1)
        self.add('returns',422,dispatch=order,qty='4',reason='Duplicate')
        self.submit('/returns','advance')
        self.assertEqual(self.stock()[lot]['available'],2)
        self.add('finance',invoice=order,amount='100',reference='SALE')
        self.assertIn('₹100.00',self.request('/reports'))
        self.assertIn('advance dispatch',self.request('/history'))
        for k in TITLES: self.request('/'+k)
    def test_expiry_and_reservation_cancel(self):
        product=self.product()
        for batch,end in [('OLD','2001-01-01'),('NEW','2099-01-01')]:
            self.add('opening',product=product,batch=batch,location='A',qty='2.5',expiry=end)
        self.assertIn('Expired',self.request('/alerts'))
        party=self.add('distributors',name='D',region='West',phone='123')
        order=dict(buyer=party,qty='1',amount='10',due='2099-01-01')
        self.add('dispatch',422,source=product+'|OLD|A',**order)
        key=self.add('dispatch',source=product+'|NEW|A',**order)
        self.submit('/dispatch?delete='+key,'delete')
        self.assertEqual(self.stock()[product+'|NEW|A']['available'],D('2.5'))
    def test_admin_and_editable_forms(self):
        worker=self.add('workers',name='Staff',role='Picker',phone='123')
        self.add('attendance',worker=worker,day='2025-01-01',hours='8')
        self.add('attendance',422,worker=worker,day='2025-01-01',hours='9')
        self.add('maintenance',equipment='Rack',reason='Repair',due='2025-01-01')
        self.submit('/maintenance','advance')
        self.add('company',name='Warehouse',address='Local',phone='123',registration='Reg')
        key=self.add('expenses',amount='12',category='Travel',reason='Freight')
        self.submit('/expenses?edit='+key,'edit',amount='15')
        self.assertIn('₹15.00',self.request('/reports'))
        self.submit('/expenses?delete='+key,'delete')
        self.assertNotIn('₹15.00',self.request('/reports'))
        self.product()
        self.add('suppliers',name='S',contact='Buyer',phone='123')
        self.add('customers',name='C',contact='Buyer',phone='123')
        self.add('distributors',name='D',region='West',phone='123')
        for key,r in list(load(self.db).items()):
            k=r['kind']
            self.submit('/'+k+'?edit='+key,'edit')
        self.assertEqual(self.db.execute('pragma integrity_check').fetchone()[0],'ok')

    def test_links_search_and_export(self):
        import json
        self.product()
        self.add('suppliers',name='S',contact='Buyer',phone='123')
        self.add('customers',name='C',contact='Buyer',phone='123')
        self.add('distributors',name='D',region='West',phone='123')
        self.add('workers',name='Staff',role='Picker',phone='123')
        checked=set()
        pending=['/'+name for name in TITLES]
        while pending:
            url=pending.pop()
            if url in checked: continue
            checked.add(url)
            html=self.request(url)
            if url.startswith('/export/') or url=='/backup': continue
            page=Page(html)
            for target,parts in page.forms:
                if 'q' in parts:
                    self.request(target+'?q=NoSuchRecord')
                else:
                    self.assertIn(parts.get('op'),['logout','edit','add','advance','delete','import','password'])
                    self.assertIn('csrf',parts)
            pending.extend(p for p in page.links if p not in checked)
        snapshot=json.loads(self.request('/backup'))
        self.assertEqual(len(snapshot['records']),5)
        self.assertNotIn('digest',snapshot)
        self.assertIn('/barcode?id=1',checked)
        self.assertTrue(all('/export/'+k in checked for k in server.EXPORTS))
        print('Distinct GET targets checked:',len(checked))
    def test_double_submit_and_linked_deletion(self):
        from concurrent.futures import ThreadPoolExecutor
        url,data=Page(self.request('/products?new=1')).forms[-1]
        data.update(sku='ONLY',name='Test',category='Food',price='10',minimum='1')
        def send():
            with closing(http.client.HTTPConnection(*self.http.server_address,timeout=5)) as c:
                c.request('POST',url,urlencode(data),{'Cookie':self.cookie})
                r=c.getresponse()
                r.read()
                return r.status
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(lambda _:send(),range(2))),[303,422])
        self.assertEqual(len(load(self.db)),1)
        self.add('opening',product='1',batch='B',location='A',qty='1',expiry='2099-01-01')
        self.submit('/products?delete=1','delete',422)
        self.assertEqual(len(load(self.db)),2)
    def test_each_removal_and_invalid_stock(self):
        for k,params in [('products',dict(sku='A',name='Food',category='Test',price=1,minimum=0)),
                         ('suppliers',dict(name='S',contact='P',phone='123')),
                         ('customers',dict(name='C',contact='P',phone='123')),
                         ('distributors',dict(name='D',region='West',phone='123')),
                         ('company',dict(name='Org',registration='Reg',phone='1',address='Local')),
                         ('maintenance',dict(equipment='Rack',reason='Inspect',due='2099-01-01'))]:
            key=self.add(k,**params)
            self.submit('/'+k+'?delete='+key,'delete')
            self.assertNotIn(key,load(self.db))
        worker=self.add('workers',name='Person',role='Staff',phone='1')
        att=self.add('attendance',worker=worker,day='2025-01-01',hours='8')
        self.submit('/attendance?delete='+att,'delete')
        self.submit('/workers?delete='+worker,'delete')
        product=self.product()
        supplier=self.add('suppliers',name='S',contact='C',phone='1')
        po=self.add('purchase',supplier=supplier,product=product,qty='1',amount='5',due='2099-01-01')
        self.submit('/purchase?delete='+po,'delete')
        self.add('opening',422,product=product,batch='A',location='X',qty='-1',expiry='2099-01-01')
        self.assertEqual(self.stock(),{})

