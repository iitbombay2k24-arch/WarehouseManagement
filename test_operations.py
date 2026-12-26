import unittest
from datetime import timedelta,date
import test_factory
import billing
import books
import factory


class Operations(unittest.TestCase):
    setUp=test_factory.Workflow.setUp
    send=test_factory.Workflow.send
    get=test_factory.Workflow.get

    def batch(self):
        books.journal(dict(revision=0,kind='Purchase',date=self.today,party='Mill',item='Besan',unit='kg',qty='30',received='30',rate='72',ref='M1'))
        self.send('batch',item='Sev',batch='B1',output='18',expiry=self.today,inputs={'1':'20'},labour='90',overhead='20',waste='1')
        lot=self.get()['lots']['B1']
        self.assertEqual((lot['full'],lot['direct']),(155000,144000))
        self.assertEqual(self.get()['materials']['1']['remaining'],10000)
        with self.assertRaises(ValueError):
            self.send('batch',item='Sev',batch='B2',output='15',expiry=self.today,inputs={'1':'15'})
        with self.assertRaises(ValueError):
            books.journal(dict(kind='Purchase return',revision=2,date=self.today,link='1',qty='11'))

    def order(self):
        self.send('order',party='Anil Kirana',route='A',due=self.today,lines=[dict(item='Sev',qty='40',size='20',grams='450',rate='120')])
        oid=list(self.get()['orders'])[-1]
        self.send('stage',id=oid)
        return oid

    def pack(self):
        self.batch()
        oid=self.order()
        self.send('reserve',id=oid,index='0',lot='B1',packets='40')
        self.send('stage',id=oid)
        self.send('stage',id=oid)
        self.send('pack',id=oid,count='2',parts=['20'],batch='P1')
        self.assertEqual(len(self.get()['rows']),2)
        ids=list(self.get()['cartons'])
        self.send('trip',ids=ids,vehicle='V',driver='D',route='R')
        for code in ids:
            self.send('scan',id='TR000001',code=code)
        self.send('depart',id='TR000001')
        self.send('partial',id='TR000001',party='Anil Kirana',refused=[ids[1]],note='Damaged')
        state=billing.handle()
        owner,bill=next(iter(state['drafts'].items()))
        self.assertEqual(float(bill['lines'][0]['cost']),720)
        bill['payment']='1080'
        bill['mode']='Cash'
        billing.handle(dict(action='post',version=state['version'],revision=len(state['rows']),bill=bill,owner=owner,files=[self.file]))

    def test_exclusive_reservation(self):
        self.batch()
        a,b=self.order(),self.order()
        self.send('reserve',id=a,index='0',lot='B1',packets='40')
        with self.assertRaises(ValueError):
            self.send('reserve',id=b,index='0',lot='B1',packets='1')
        self.send('release',id=a,index='0',lot='B1')
        self.send('reserve',id=b,index='0',lot='B1',packets='40')

    def test_return(self):
        self.pack()
        self.send('return',id='CT000001',note='Returned unopened',resolution='Credit')
        with self.assertRaises(ValueError):
            self.send('return',id='CT000001',note='Double',resolution='Credit')
        self.assertEqual(factory.balance(books.active(self.get()['rows']),'Anil Kirana'),-108000)
        self.send('dispose',id='CT000001',note='Inspection approved',decision='Release',expiry=self.today)
        self.assertEqual(self.get()['lots']['RT-CT000001-0']['grams'],9000)
        self.send('replacement',id='CT000001',due=self.today)
        self.assertEqual(self.get()['orders']['SO000002']['lines'][0]['qty'],20)
        with self.assertRaises(ValueError):
            self.send('replacement',id='CT000001',due=self.today)
        self.send('dispose',id='CT000002',note='Broken',decision='Scrap')
        self.assertEqual(self.get()['rows'][-1]['amount'],72000)
        with self.assertRaises(ValueError):
            self.send('dispose',id='CT000002',note='Broken',decision='Scrap')

    def test_close(self):
        with self.assertRaises(ValueError):
            self.send('close',note='No count')
        self.send('physical',codes='')
        self.send('reconcile',day=self.today,actual='0')
        self.send('close',note='Verified')
        with self.assertRaises(ValueError):
            self.order()
        with self.assertRaises(ValueError):
            books.journal(dict(kind='Expense',date=self.today,party='ABC',category='Fuel',amount='10',ref='X',revision=0))
        self.send('reopen',day=self.today,note='Correction')
        self.order()

    def test_handover_and_lock(self):
        self.pack()
        self.send('collect',party='Anil Kirana',date=self.today,mode='Cash',amount='25',trip='TR000001')
        self.send('physical',codes='')
        self.send('reconcile',day=self.today,actual='25')
        with self.assertRaises(ValueError):
            self.send('close',note='Driver count missing')
        self.send('handover',day=self.today,trip='TR000001',actual='25')
        self.send('close',note='Handed in')
        with self.assertRaises(ValueError):
            self.send('return',id='CT000001',note='Locked',resolution='Credit')
