"""Owner controls on the existing transaction and factory records."""
import json
from datetime import date
from decimal import Decimal
import books
import operations

check=books.check


def norm(value):
    return ''.join(value.casefold().split())


def match_sale(conn,rows,sale,shipment=False,reason=''):
    if sale['kind']!='Sale':
        return
    def similar(party,day,item,grams):
        return (norm(party)==norm(sale['party']) and norm(item)==norm(sale['item'])
                and abs((date.fromisoformat(day)-date.fromisoformat(sale['date'])).days)<=1
                and grams==sale['weight'])
    hits=[]
    for r in books.active(rows).values():
        if r['kind']!='Sale' or sale.get('bill') and r.get('bill')==sale['bill']:
            continue
        if shipment and r.get('shipment'):
            continue
        if similar(r['party'],r['date'],r['item'],r['weight']):
            hits.append('posted '+r['ref'])
    if not shipment and conn.execute("SELECT 1 FROM sqlite_master WHERE name='drafts'").fetchone():
        for (body,) in conn.execute('SELECT body FROM drafts'):
            draft=json.loads(body)
            if draft.get('shipment') and any(similar(draft['party'],draft['date'],x['item'],Decimal(x['qty'])*1000) for x in draft['lines']):
                hits.append('delivery draft '+draft['ref'])
    if hits:
        check(isinstance(reason,str) and 5<=len(reason.strip())<=250,
              'Possible duplicate: '+', '.join(hits[:5])+'. Review the bill or resume the delivery draft. Explain a genuinely separate sale.')
        sale['separateReason']=reason.strip()
        sale['matches']=hits
    state=operations.stored(conn)
    for rule in state.get('pricing',{}).values():
        if norm(rule['party'])==norm(sale['party']) and norm(rule['item'])==norm(sale['item']):
            sale['approvedRate']=rule['rate']
            floor=books.rounded(Decimal(rule['rate'])*sale['weight']/1000)
            if sale['net']<floor:
                check(isinstance(reason,str) and 5<=len(reason.strip())<=250,
                      'Below approved rate. Owner must record a discount reason.')
                sale['discountApproval']=reason.strip()
                sale['shortfall']=floor-sale['net']


def receipts(live,day):
    totals={}
    for r in live.values():
        if r['date']==day and r.get('accountReceipt') and not r.get('noncash') and r['mode']=='Cash':
            who=r.get('collector','Owner')
            totals[who]=totals.get(who,0)+r['amount']
    return totals


def differences(state,live):
    found={}
    def add(k,desc):
        found[k]=dict(title=desc,**state.get('cases',{}).get(k,{}))
    for day,r in state.get('physical',{}).items():
        for label in ['missing','extra']:
            for code in r[label]:
                b=state['cartons'].get(code)
                detail=''
                if b:
                    o=state['orders'][b['order']]
                    grams=sum(p['qty']*o['lines'][p['line']]['grams'] for p in b['parts'])
                    detail=f" · {grams/1000:g} kg · {o['party']} · {b['order']}"
                add(f'{day}/{label}/{code}',day+' · '+label+' '+code+detail)
    for field in ('counts','handovers','employeeCounts'):
        for k,r in state.get(field,{}).items():
            delta=r['expected']-r['actual']
            if delta:
                add(f"{field}/{k}/{r['expected']}/{r['actual']}",f"{k} · {field} · expected ₹{r['expected']/100:.2f}, counted ₹{r['actual']/100:.2f} · {r['note']}")
    return found


def change(state,live,op,field,data,today,name,party,note):
    if op=='price':
        customer=party()
        item=field('item')
        rate=operations.units(field('rate'),100)
        k=norm(customer)+'|'+norm(item)
        state.setdefault('pricing',{})[k]=dict(party=customer,item=item,rate=rate)
        return customer+' · '+item+' ₹'+str(rate/100)
    if op=='visit':
        customer=party()
        due=date.fromisoformat(field('due')).isoformat()
        check(due>=today,'Select today or a later follow-up')
        state.setdefault('visits',[]).append(dict(party=customer,due=due,by=name,day=today,
            status=field('status'),route=field('route'),note=note))
        return customer
    if op=='employeeCount':
        person=field('person')
        expected=receipts(live,today).get(person)
        check(expected is not None,'No cash receipts for employee')
        actual=operations.units(field('actual'),100,True)
        check(expected==actual or note,'Explain handover difference')
        state.setdefault('employeeCounts',{})[today+' '+person]=dict(expected=expected,actual=actual,note=note,by=name)
        return person+' '+str(actual/100)
    k=data['id']
    issue=differences(state,live).get(k)
    check(issue and note,'Select a current issue and give evidence')
    if op=='assign':
        due=date.fromisoformat(field('due')).isoformat()
        check(due>=today,'Check due date')
        record=dict(person=field('person'),due=due,status='Investigating',note=note)
    else:
        check(issue.get('person'),'Assign first')
        record=dict(issue,status='Resolved',resolution=note,resolved=today)
        record.pop('title',None)
    state.setdefault('cases',{})[k]=record
    return k


def before_close(state,live,today,data):
    for who,amount in receipts(live,today).items():
        record=state.get('employeeCounts',{}).get(today+' '+who)
        if who!='Owner' or record:
            check(record and record['expected']==amount,'Count cash for '+who)
    pending={k:r for k,r in differences(state,live).items() if r.get('status')!='Resolved'}
    check(all(v.get('person') for v in pending.values()),'Assign all open differences in Owner review')
    check(not pending or data.get('pending')=='yes','Explicitly approve closing with pending items')
    return pending
