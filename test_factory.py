import unittest
from uuid import uuid4
import test_billing
import billing
import books
import factory


class Workflow(unittest.TestCase):
    def setUp(self):
        test_billing.DailyBills.setUp(self)
        self.today=factory.date.today().isoformat()

    def get(self):
        return billing.handle(staff=factory.OWNER)

    def send(self, op, user=factory.OWNER, **fields):
        state=self.get()
        return billing.handle(dict(version=state['version'],revision=state['revision'],op=op,
                                   token=str(uuid4()),**fields),staff=user)

    def order(self,party):
        x=dict(item='Sev',size='20',qty='20',grams='450',rate='120')
        self.send('order',party=party,due=self.today,route='A',lines=[x,dict(x,item='Mix')])
        oid=list(self.get()['orders'])[-1]
        for _ in range(3):
            self.send('stage',id=oid)
        self.send('pack',id=oid,batch='B1',parts=[10,10],count='2')

    def test_trip(self):
        self.order('Anil Kirana')
        self.order('Ajay Rathod')
        codes=list(self.get()['cartons'])
        with self.assertRaises(ValueError):
            self.send('physical',codes=' '.join(codes[1:]))
        self.send('physical',codes=' '.join(codes[1:]),note='Missing carton')
        self.assertEqual(self.get()['physical'][self.today]['missing'],codes[:1])
        self.send('trip',ids=codes,vehicle='Truck',driver='Driver',route='A')
        trip='TR000001'
        with self.assertRaises(ValueError):
            self.send('depart',id=trip)
        for code in codes:
            self.send('scan',id=trip,code=code)
        with self.assertRaises(ValueError):
            self.send('scan',id=trip,code=codes[0])
        self.send('depart',id=trip)
        self.send('deliver',id=trip,party='Anil Kirana')
        with self.assertRaises(ValueError):
            self.send('deliver',id=trip,party='Anil Kirana')
        self.send('reject',id=trip,party='Ajay Rathod',note='Closed shop')
        self.assertEqual(self.get()['trips'][trip]['status'],'Closed')
        held=[b for b in self.get()['cartons'].values() if b['status']=='Return hold']
        self.assertEqual([b['reason'] for b in held],['Closed shop']*2)
        state=billing.handle()
        self.assertEqual(len(state['drafts']),1)
        owner,bill=next(iter(state['drafts'].items()))
        self.assertEqual([float(l['qty']) for l in bill['lines']],[9,9])
        bill['lines'][0]['qty']='50'
        with self.assertRaises(ValueError):
            billing.handle(dict(version=state['version'],revision=len(state['rows']),action='post',
                         owner=owner,bill=bill,files=[self.file]))

    def test_collections(self):
        for ref,amount in [('A','100'),('B','500')]:
            books.journal(dict(kind='Opening due',party='Anil Kirana',date=self.today,amount=amount,ref=ref,revision=len(books.journal())))
        fields=dict(party='Anil Kirana',amount='150',mode='Cash',date=self.today)
        self.send('collect',**fields)
        rows=self.get()['rows']
        self.assertEqual([x['amount'] for x in rows if x.get('automatic')],[10000,5000])
        self.assertEqual(factory.balance(books.active(rows),'Anil Kirana'),45000)
        self.send('collect',**dict(fields,amount='550'))
        self.assertEqual(factory.balance(books.active(self.get()['rows']),'Anil Kirana'),-10000)
        state=billing.handle()
        billing.handle(dict(action='post',owner=self.owner,files=[self.file],version=state['version'],
            revision=len(state['rows']),bill=dict(self.bill,party='Anil Kirana')))
        self.assertEqual(factory.balance(books.active(self.get()['rows']),'Anil Kirana'),17900)
        self.assertEqual(sum(x['amount'] for x in self.get()['rows'] if x.get('automatic')),70000)
        with self.assertRaises(ValueError):
            self.send('reconcile',day=self.today,actual='650')
        self.send('reconcile',day=self.today,actual='650',note='Awaiting handover')
        self.assertEqual(self.get()['counts'][self.today]['expected'],70000)

    def test_permissions_and_retries(self):
        sales=('Test','Sales')
        with self.assertRaises(ValueError):
            self.send('depart',user=sales,id='TR000001')
        data=dict(op='collect',version=0,revision=0,token='same',party='Anil Kirana',date=self.today,amount='100',mode='Cash')
        for _ in range(2):
            billing.handle(data,staff=sales)
        self.assertEqual(len(self.get()['rows']),1)
        self.assertNotIn('rows',billing.handle(staff=sales))
        self.assertNotIn('customers',billing.handle(staff=('Test','Production')))
