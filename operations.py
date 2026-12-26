"""Stock and close rules. All changes run in the existing accounts transaction."""
from decimal import Decimal
from datetime import date, datetime
import json
import re
import books

check = books.check


def units(value, scale=1000, zero=False):
    raw = str(value or '0')
    check(re.fullmatch(r'\d{1,9}(\.\d{1,3})?',raw), 'Check quantity or amount')
    n = Decimal(raw)*scale
    check(n == int(n) and (zero or n>0),'Check quantity, amount and precision')
    return int(n)


def prorate(cost,part,total):
    return books.rounded(Decimal(cost)*part/total)


def stored(conn):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='factory'").fetchone():
        return {}
    r=conn.execute("SELECT body FROM factory WHERE id=1").fetchone()
    return json.loads(r[0]) if r else {}


def open_day(state,day):
    check(day>max(state.get('closed',{}),default=''),'Day locked. Reopen the latest close first.')


def guard(conn,row,rows):
    state=stored(conn)
    open_day(state,row['date'])
    if row['kind']=='Void':
        original=rows[row['link']-1]
        open_day(state,original['date'])
        check(not any(str(original['id']) in batch.get('inputs',{}) for batch in state.get('lots',{}).values()),'Purchase used in production')
        check(not original.get('factoryLot') and not original.get('factoryReturn') and not original.get('factoryWriteoff'),'Correct the physical stock record first')
    if row['kind']=='Purchase return':
        check(row['qty']<=materials(state,books.active(rows))[str(row['link'])]['remaining'],'Cannot return consumed materials')


def materials(state,live):
    result={}
    for r in live.values():
        if r['kind']!='Purchase':
            continue
        k=str(r['id'])
        linked=[a for a in live.values() if a.get('link')==r['id']]
        received=r['received']+sum(a['qty'] for a in linked if a['kind']=='Receipt of goods')
        returns=sum(a['qty'] for a in linked if a['kind']=='Purchase return')
        consumed=sum(b.get('inputs',{}).get(k,0) for b in state.get('lots',{}).values())
        result[k]=dict(item=r['item'],unit=r['unit'],ref=r['ref'],remaining=received-returns-consumed,
                       consumed=consumed,qty=r['qty'],net=r['net'])
    return result


def reserved(lot):
    return sum(lot['holds'].values())


def free(lot):
    return lot['grams']-lot['used']-reserved(lot)


def sku(a,b):
    return a.strip().casefold()==b.strip().casefold()


def reserve(state,oid,index,lotid,weight):
    order=state['orders'][oid]
    check(order['status'] in ('Accepted','In progress','Packing'),'Accept the order before reserving')
    check(0<=index<len(order['lines']),'Select an order line')
    x=order['lines'][index]
    lot=state['lots'][lotid]
    check(sku(x['item'],lot['item']),'Product mismatch')
    k=f'{oid}/{index}'
    if not weight:
        check(k in lot['holds'],'No reservation here')
        del lot['holds'][k]
        return
    check(lot['expiry']>=date.today().isoformat(),'Batch expired')
    held=sum(l['holds'].get(k,0) for l in state['lots'].values())
    check(held+weight<=(x['qty']-x['packed'])*x['grams'],'Exceeds unfilled order quantity')
    check(weight<=free(lot),'Insufficient free stock')
    check(weight%x['grams']==0,'Reserve whole packets')
    lot['holds'][k]=lot['holds'].get(k,0)+weight


def issue(state,oid,i,weight):
    x=state['orders'][oid]['lines'][i]
    k=f'{oid}/{i}'
    lots=state['lots']
    matched=[(code,l) for code,l in lots.items() if sku(x['item'],l['item'])]
    if not matched:
        return None
    cost=0
    sources=[]
    for code,l in sorted(matched,key=lambda pair:pair[1]['expiry']):
        n=min(weight,l['holds'].get(k,0))
        if not n:
            continue
        check(l['expiry']>=date.today().isoformat(),'Reserved batch expired')
        before=l['used']
        l['used']+=n
        cost+=prorate(l['direct'],l['used'],l['grams'])-prorate(l['direct'],before,l['grams'])
        l['holds'][k]-=n
        if not l['holds'][k]:
            del l['holds'][k]
        weight-=n
        sources.append([code,n])
    check(not weight,'Reserve enough finished stock for each product before packing')
    return dict(cost=cost,sources=sources)


def batch(conn,rows,state,data,field,today):
    from billing import insert
    code=field('batch')
    check(code not in state['lots'] and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/-]{0,59}',code) and code not in ('constructor','prototype'),'Choose a unique batch code')
    grams=units(field('output'))
    expiry=date.fromisoformat(field('expiry')).isoformat()
    check(expiry>=today,'Check expiry')
    item=field('item')
    opening=data['op']=='opening'
    inputs={}
    direct=0
    if opening:
        direct=units(field('direct'),100)
    else:
        inventory=materials(state,books.active(rows))
        for k,v in data['inputs'].items():
            n=units(v,zero=True)
            if not n:
                continue
            r=inventory[k]
            check(n<=r['remaining'],'Material exceeds received balance')
            check(r['unit'] not in ('Box','Pack','Piece','g') or n%1000==0,'Use whole units')
            before=r['consumed']
            direct+=prorate(r['net'],before+n,r['qty'])-prorate(r['net'],before,r['qty'])
            inputs[k]=n
        check(inputs and direct>0,'Select received raw material or packaging from purchases')
        insert(conn,rows,dict(kind='Production',item=item,qty=str(Decimal(grams)/1000),date=today,note=code),factoryLot=code)
    overhead=units(data.get('overhead'),100,True)
    labour=units(data.get('labour'),100,True)
    state['lots'][code]=dict(item=item,grams=grams,used=0,holds={},date=today,expiry=expiry,
        direct=direct,inputs=inputs,labour=labour,overhead=overhead,waste=units(data.get('waste'),zero=True),
        full=direct+labour+overhead,origin='Opening' if opening else 'Production')
    return code


def accept_return(conn,rows,state,box,field,note,today,data):
    from billing import insert,allocate
    check(box['status']=='Delivered' and note,'Choose a delivered carton and give a reason')
    live=books.active(rows)
    party=state['orders'][box['order']]['party']
    owner=state['trips'][box['trip']]['bills'][party]
    lines=[r for r in live.values() if r.get('bill')==owner and r['kind']=='Sale']
    check(lines and all('billIndex' in p for p in box['parts']),'Post the linked delivery bill first. For legacy bills use the sales return register.')
    credit=0
    for part in box['parts']:
        x=state['orders'][box['order']]['lines'][part['line']]
        sale=next((r for r in lines if r.get('billIndex')==part['billIndex']),None)
        check(sale and sale['item']==x['item'],'Invoice line unavailable')
        children=[r for r in books.active(rows).values() if r.get('link')==sale['id']]
        previous=[r for r in children if r['kind']=='Sale return']
        qty=part['qty']*x['grams']
        cumulative=qty+sum(r['qty'] for r in previous)
        check(cumulative<=sale['qty'],'Exceeds remaining sale')
        amount=sum(prorate(sale[f],cumulative,sale['qty']) for f in ('net','tax'))-sum(r['amount'] for r in previous)
        refund=max(0,sum(r['amount']-r.get('refund',0) for r in children)+amount-sale['amount'])
        check(not refund or data.get('resolution') in ('Credit','Refund'),'Choose account credit or actual refund')
        carry=data.get('resolution')=='Credit'
        insert(conn,rows,dict(kind='Sale return',date=today,link=str(sale['id']),qty=str(Decimal(qty)/1000),
            refund=str(Decimal(refund)/100),mode=data.get('mode','Cash'),note=note),
            factoryReturn=box['id'],noncash=carry)
        if carry:
            credit+=refund
    if credit:
        insert(conn,rows,dict(kind='Advance',date=today,ref='RET-'+box['id'],party=party,amount=str(Decimal(credit)/100),
            mode='Cash',note=note),noncash=True,factoryReturn=box['id'],accountReceipt=True,collector='Return credit')
        allocate(conn,rows,party)
    box.update(status='Return hold',returned=today,reason=note)


def dispose(conn,rows,state,box,field,note,today):
    from billing import insert
    choice=field('decision')
    check(box['status']=='Return hold' and note and choice in ('Release','Scrap'),'Select held goods and record inspection result')
    order=state['orders'][box['order']]
    for i,p in enumerate(box['parts']):
        x=order['lines'][p['line']]
        grams=x['grams']*p['qty']
        cost=p.get('cost')
        if cost is None:
            cost=units(field('value'+str(i)),100)
        if choice=='Release':
            expiry=date.fromisoformat(field('expiry')).isoformat()
            check(today<=expiry<=min([state['lots'][c]['expiry'] for c,n in p.get('sources',[])] or [expiry]),'Invalid release expiry')
            code='RT-'+box['id']+'-'+str(i)
            check(code not in state['lots'],'Duplicate release')
            state['lots'][code]=dict(item=x['item'],grams=grams,used=0,holds={},date=today,expiry=expiry,
                direct=cost,inputs={},labour=0,overhead=0,waste=0,full=cost,origin='Inspected return')
        elif cost:
            insert(conn,rows,dict(kind='Expense',date=today,category='Damaged stock',party=order['party'],
                   amount=str(Decimal(cost)/100),ref='LOSS-'+box['id']+'-'+str(i),note=note),
                   factoryWriteoff=box['id'],noncash=True)
    box.update(status='Released' if choice=='Release' else 'Scrapped',inspection=note,disposed=today)


def close(conn,state,rows,field,note,today,op):
    closed=state['closed']
    if op=='reopen':
        day=field('day')
        check(day==max(closed,default='') and note,'Reopen the most recent lock with a reason')
        state.setdefault('priorCloses',[]).append(closed.pop(day))
        return day
    open_day(state,today)
    check(note,'Enter approval note')
    physical=state.get('physical',{}).get(today)
    actual=state['counts'].get(today)
    check(physical and actual,'Count cartons and reconcile account cash first')
    check(physical.get('ids')==onsite(state),'Cartons moved since count. Count again.')
    live=list(books.active(rows).values())
    receipts=[r for r in live if r['date']==today and r.get('accountReceipt') and not r.get('noncash') and r['mode']=='Cash']
    check(actual['expected']==sum(r['amount'] for r in receipts),'Cash changed. Reconcile again.')
    for trip in {x['trip'] for x in receipts if x.get('trip')}:
        handover=state.get('handovers',{}).get(today+' '+trip)
        check(handover and handover['expected']==sum(x['amount'] for x in receipts if x.get('trip')==trip),
              'Record the current cash handover for '+trip)
    check(not any(json.loads(r[0]).get('shipment') for r in conn.execute('SELECT body FROM drafts')),'Post all delivered shipment drafts before closing')
    check(not any(x.get('status')=='In transit' for x in state['cartons'].values()),'Resolve outstanding deliveries before closing')
    entries=[r for r in live if r['date']==today]
    sales=[r for r in entries if r['kind'] in ('Sale','Sale return')]
    check(all('cost' in r for r in sales),'Missing direct sale costs')
    net=sum(r['net']*(1 if r['kind']=='Sale' else -1) for r in sales)
    cost=sum(r['cost']*(1 if r['kind']=='Sale' else -1) for r in sales)
    expense=sum(r['amount'] for r in entries if r['kind'] in ('Expense','Labour'))
    closed[today]=dict(day=today,time=datetime.now().astimezone().isoformat(timespec='seconds'),note=note,
        sales=net,cost=cost,expenses=expense,result=net-cost-expense,cash=actual,physical=physical,revision=len(rows))
    return today


def onsite(state):
    return sorted(b['id'] for b in state['cartons'].values() if b['status'] in ('Ready','Loaded','Assigned'))
