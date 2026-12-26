import base64
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import billing
import books


class DailyBills(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        db = patch.object(books, "DB", Path(temp.name)/"test.sqlite")
        db.start()
        self.addCleanup(db.stop)
        self.owner = 'b'+str(uuid.uuid4())
        self.file = base64.b64encode(b'%PDF-1.4 journal fixture').decode()
        self.bill = dict(kind='Sale', party='Ajay Rathod', date='2025-03-01', ref='X1',
                         mode='Cash', payment='30', stock=True, lines=[
                            dict(item='Sev',unit='Box',grams='500',qty='2',rate='50'),
                            dict(item='Mix',unit='g',qty='200',rate='1',discount='10',gst='10')])

    def send(self,action,**extra):
        data=billing.handle()
        billing.handle(dict(action=action,owner=self.owner,version=data['version'],
                         revision=len(data['rows']),bill=self.bill,**extra))
        return billing.handle()

    def test_seed_and_contacts(self):
        names=[x['name'] for x in billing.handle()['customers']]
        self.assertEqual(len(set(names)),72)
        self.assertEqual(names,billing.SEEDS)
        with self.assertRaises(ValueError):
            self.send('customer',name='ajay rathod',phone='',address='')
        updated=self.send('customer',name='Ajay Rathod',edit='Ajay Rathod',phone='123',address='Street')
        self.assertEqual(updated['customers'][0]['phone'],'123')

    def test_atomic(self):
        with self.assertRaises(ValueError):
            self.send('post')
        self.bill['lines'][1]['qty']='-1'
        with self.assertRaises(ValueError):
            self.send('post',files=[self.file])
        self.assertEqual(books.journal(),[])
        self.assertEqual(billing.handle()['proofs'],[])

    def test_draft_and_settlement(self):
        state=self.send('draft',files=[self.file,self.file])
        self.assertEqual(state['rows'],[])
        saved=self.send('post')
        self.assertFalse(saved['drafts'])
        self.assertEqual([x['amount'] for x in saved['rows']],[10000,3000,20900])
        self.assertEqual([x.get('weight') for x in saved['rows']],[1000,None,200])
        with self.assertRaises(ValueError):
            self.send('settle',amount='280',mode='Cash',date='2025-03-02')
        self.assertEqual(len(books.journal()),3)
        paid=self.send('settle',amount='279',mode='UPI',date='2025-03-02')
        self.assertEqual([x['amount'] for x in paid['rows'][-2:]],[7000,20900])
        replaced=self.send('proof',files=[self.file],replace=True)
        self.assertEqual([p['current'] for p in replaced['proofs']],[0,0,1])
        self.assertEqual(billing.handle(photo=1),base64.b64decode(self.file))
        self.owner='b'+str(uuid.uuid4())
        with self.assertRaises(ValueError):
            self.send('post',files=[self.file])

    def test_supplier(self):
        self.bill.update(kind='Purchase',payment='0')
        saved=self.send('post',files=[self.file])
        self.assertEqual(saved['rows'][0]['received'],2000)
        paid=self.send('settle',amount='309',mode='Bank',date='2025-03-02')
        self.assertEqual(paid['rows'][-1]['kind'],'Supplier payment')
