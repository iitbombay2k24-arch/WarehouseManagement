from unittest import TestCase
import test_operations, test_factory, billing, books


class Review(TestCase):
    setUp=test_factory.Workflow.setUp
    send=test_factory.Workflow.send
    get=test_factory.Workflow.get
    pack=test_operations.Operations.pack
    batch=test_operations.Operations.batch
    order=test_operations.Operations.order

    def test_duplicate(self):
        self.pack()
        state=billing.handle()
        sale=dict(kind='Sale',party='Anil Kirana',ref='manual2',date=self.today,
                  lines=[dict(item='Sev',qty='9',unit='kg',rate='120',cost='720')])
        payload=dict(action='post',version=state['version'],revision=len(state['rows']),owner=self.owner,bill=sale,files=[self.file])
        with self.assertRaisesRegex(ValueError,'Possible duplicate'):
            billing.handle(payload)
        self.assertEqual(sum(r['net'] for r in books.journal() if r['kind']=='Sale'),108000)
        sale['approvalReason']='Separate delivery D2'
        billing.handle(payload)
        self.assertTrue(books.journal()[-1]['matches'])

    def test_pending(self):
        test_factory.Workflow.order(self,'Anil Kirana')
        self.send('physical',codes='CT000001',note='Missing')
        self.send('collect',party='Anil Kirana',amount='5000',mode='Cash',date=self.today)
        self.send('reconcile',day=self.today,actual='4500',note='Short')
        self.assertEqual(len(self.get()['issues']),2)
        with self.assertRaises(ValueError):
            self.send('close',note='Test')
        for k in self.get()['issues']:
            self.send('assign',id=k,person='Sam',due=self.today,note='Check')
        with self.assertRaises(ValueError):
            self.send('close',note='Test')
        self.send('close',pending='yes',note='Test')
        self.assertEqual(len(self.get()['closed'][self.today]['pending']),2)
        self.send('resolve',id=k,note='Receipt 321')
        self.assertEqual(self.get()['issues'][k]['status'],'Resolved')

    def test_rate(self):
        self.send('price',party='Anil Kirana',item='Sev',rate='130')
        with self.assertRaisesRegex(ValueError,'Below approved'):
            self.send('order',user=('Test','Sales'),party='Anil Kirana',route='A',due=self.today,
                lines=[dict(item='Sev',qty='40',size='20',grams='450',rate='120')])
