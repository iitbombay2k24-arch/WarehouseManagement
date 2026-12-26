"""Order, packing and retailer account operations. Caller owns the SQLite transaction."""
from datetime import date, datetime, timezone
from decimal import Decimal
import json
import re
import uuid
import books
import operations as ops
import review
from billing import clean, key, insert, allocate

check=books.check
ROLES={'Sales':{'order','collect','visit'},'Production':{'stage','pack','print','reserve','release','batch'},
       'Dispatch':{'trip','scan','unload','depart','deliver','print','reject','partial'},
       'Accounts':{'visit','collect','allocate','reconcile','handover'}}
OWNER=('Owner','Owner')


def number(raw):
    raw=str(raw)
    check(re.fullmatch(r'[0-9]{1,6}',raw) and int(raw)>0,'Enter a positive whole quantity')
    return int(raw)


def balance(live, party):
    due=0
    for x in live.values():
        if x.get('party')!=party:
            continue
        if x['kind'] in ('Sale','Opening due'):
            due+=x['amount']
        elif x['kind'] in ('Advance','Collection','Sale return'):
            due-=x['amount']-x.get('refund',0)
    return due


def process(conn,rows,customers,data,staff,rev):
    name,role=staff
    check(staff==OWNER or role in ROLES,'Invalid staff role')
    saved=conn.execute('SELECT body FROM factory WHERE id=1').fetchone()
    state=json.loads(saved[0]) if saved else dict(orders={},cartons={},trips={},events=[],catalog={},counts={})
    orders,boxes,trips=state['orders'],state['cartons'],state['trips']
    state.setdefault('lots',{})
    state.setdefault('closed',{})
    today=date.today().isoformat()
    live=books.active(rows)
    if not data:
        shared=dict(version=rev,revision=len(rows),role=role,user=name,
                    orders=orders,cartons=boxes,trips=trips,catalog=state['catalog'],locked=max(state['closed'],default=''))
        if role in ('Owner','Production'):
            shared.update(lots=state['lots'],materials=ops.materials(state,live))
        if role in ('Owner','Sales','Accounts'):
            shared.update(pricing=state.get('pricing',{}),visits=state.get('visits',[]))
            shared['routes']={k:t['route']+' · '+t['driver'] for k,t in trips.items()}
            shared['customers']=[dict(name=c['name'],balance=balance(live,c['name']),
                last=max((r['date'] for r in live.values() if r.get('party')==c['name'] and r['kind'] in ('Collection','Advance') and not r.get('noncash')),default=''),
                overdue=any(r['due']<today and r['amount']>sum(a.get('amount',0)-a.get('refund',0) for a in live.values() if a.get('link')==r['id']) for r in live.values() if r.get('party')==c['name'] and r['kind'] in ('Sale','Opening due'))) for c in customers.values()]
            shared['receipts']=[dict(x,applied=[{'ref':a['ref'],'amount':a['amount']} for a in live.values()
                    if a.get('advance')==x['id']]) for x in reversed(list(live.values()))
                    if x.get('accountReceipt') and not x.get('noncash') and (role!='Sales' or x['collector']==name)]
        if role=='Sales':
            shared.update(orders={k:v for k,v in orders.items() if v['by']==name},cartons={},trips={})
        if role in ('Owner','Accounts'):
            shared['handovers']=state.get('handovers',{})
            shared['events']=state['events']
            shared['counts']=state['counts']
            shared['drafts']=[o for o, in conn.execute('SELECT id FROM drafts')]
        if role=='Owner':
            shared.update(issues=review.differences(state,live),employeeCounts=state.get('employeeCounts',{}),expectedCash=review.receipts(live,today))
            shared['rows']=rows
            shared['closed']=state['closed']
            shared['physical']=state.get('physical',{})
        return shared

    op=data['op']
    if op not in ('reopen','print','assign','resolve'):
        ops.open_day(state,today)
    check(role=='Owner' or op in ROLES.get(role,set()),'Permission denied')
    token=clean(data['token'])
    check(token,'Missing submission ID')
    if any(e['token']==token for e in state['events']):
        return {'saved':True}
    check(rev==data['version'] and len(rows)==data['revision'],'Another user saved changes. Refresh before continuing.')
    def field(k):
        v=clean(data.get(k,''))
        check(v,'Enter '+k)
        return v
    def party():
        c=customers.get(key(field('party')))
        check(c,'Choose an existing customer')
        return c['name']
    def next_id(prefix,records):
        return prefix+str(len(records)+1).zfill(6)
    target=clean(data.get('id',''))
    note=clean(data.get('note',''))
    if op in ('price','visit','employeeCount','assign','resolve'):
        target=review.change(state,live,op,field,data,today,name,party,note)
    elif op in ('opening','batch'):
        target=ops.batch(conn,rows,state,data,field,today)
    elif op in ('reserve','release'):
        index=int(field('index'))
        lot=field('lot')
        weight=number(data['packets'])*orders[target]['lines'][index]['grams'] if op=='reserve' else 0
        ops.reserve(state,target,index,lot,weight)
        note=f'{lot} · {weight} g'
    elif op=='replacement':
        carton=boxes[target]
        check(carton['status'] in ('Return hold','Scrapped','Released') and not carton.get('replacement'),
              'Only one replacement order per returned carton')
        original=orders[carton['order']]
        oid=next_id('SO',orders)
        lines=[dict(original['lines'][p['line']],qty=p['qty'],packed=0) for p in carton['parts']]
        note='Replacement for '+target
        orders[oid]=dict(id=oid,party=original['party'],lines=lines,due=date.fromisoformat(field('due')).isoformat(),
                         route=original['route'],note=note,by=name,status='New',date=today)
        carton['replacement']=oid
        target=oid
    elif op=='return':
        ops.accept_return(conn,rows,state,boxes[target],field,note,today,data)
        orders[boxes[target]['order']]['status']='Return hold'
    elif op=='dispose':
        ops.dispose(conn,rows,state,boxes[target],field,note,today)
        oid=boxes[target]['order']
        if not any(b['status']=='Return hold' and b['order']==oid for b in boxes.values()):
            orders[oid]['status']='Return processed'
    elif op in ('close','reopen'):
        if op=='close':
            pending=review.before_close(state,live,today,data)
        target=ops.close(conn,state,rows,field,note,today,op)
        if op=='close':
            state['closed'][today].update(pending=pending,status='Pending items' if pending else 'Reconciled')
    elif op=='order':
        target=next_id('SO',orders)
        lines=[]
        for line in data['lines']:
            item=clean(line['item'])
            grams=number(line['grams'])
            size=number(line['size'])
            qty=number(line['qty'])
            rate=clean(line['rate'])
            rule=state.get('pricing',{}).get(review.norm(party())+'|'+review.norm(item))
            if rule and role!='Owner':
                check(ops.units(rate,100)>=rule['rate'],'Below approved rate. Request owner review.')
            check(item and re.fullmatch(r'\d{1,7}(\.\d{1,2})?',rate) and Decimal(rate)>0,'Enter product and ₹ per kg')
            check(qty*grams<=10**10,'Check weight')
            lines.append(dict(item=item,grams=grams,size=size,qty=qty,rate=rate,packed=0))
            state['catalog'][item]=dict(grams=grams,size=size,rate=rate)
        check(0<len(lines)<=50,'Add products')
        orders[target]=dict(id=target,party=party(),lines=lines,due=date.fromisoformat(field('due')).isoformat(),
                            route=field('route'),note=note,by=name,status='New',date=today)
    elif op=='stage':
        order=orders[target]
        transition={'New':'Accepted','Accepted':'In progress','In progress':'Packing'}
        check(order['status'] in transition,'Order cannot advance')
        order['status']=transition[order['status']]
        note=order['status']
    elif op=='pack':
        order=orders[target]
        check(order['status']=='Packing','Order is not in packing')
        count=number(data['count'])
        check(count<=500,'Pack up to 500 cartons at once')
        batch=field('batch')
        parts=[]
        for i,x in enumerate(order['lines']):
            if not data['parts'][i] or str(data['parts'][i])=='0':
                continue
            qty=number(data['parts'][i])
            check(x['packed']+qty*count<=x['qty'],'Exceeds remaining packets')
            x['packed']+=qty*count
            parts.append(dict(line=i,qty=qty))
            if not any(ops.sku(l['item'],x['item']) for l in state['lots'].values()):
                insert(conn,rows,dict(kind='Production',item=x['item'],date=today,
                       qty=str(Decimal(qty*count*x['grams'])/1000),note=target+' '+batch),factoryOrder=target)
        check(parts,'Enter the packet count per carton')
        ids=[]
        for _ in range(count):
            code=next_id('CT',boxes)
            ids.append(code)
            contents=[]
            for p in parts:
                i=p['line']
                issued=ops.issue(state,target,i,p['qty']*order['lines'][i]['grams'])
                contents.append(dict(p,**(issued or {})))
            boxes[code]=dict(id=code,order=target,parts=contents,batch=batch,date=today,status='Ready',prints=0)
        note=batch+' '+ids[0]+' – '+ids[-1]
        if all(x['packed']==x['qty'] for x in order['lines']):
            order['status']='Packed'
    elif op=='print':
        check(data['ids'],'Select cartons')
        patterns={}
        try:
            from reportlab.graphics.barcode.code128 import Code128
        except ImportError:
            check(data.get('browserBarcode'),'Install ReportLab on the server for label printing')
            Code128=None
        for cid in set(data['ids']):
            if Code128:
                barcode=Code128(cid)
                barcode.validate()
                barcode.encode()
                patterns[cid]=barcode.decompose()
            boxes[cid]['prints']+=1
        target=', '.join(data['ids'])
    elif op=='trip':
        ids=list(dict.fromkeys(data['ids']))
        check(ids and all(boxes[c]['status']=='Ready' for c in ids),'Select available cartons')
        target=next_id('TR',trips)
        trips[target]=dict(id=target,driver=field('driver'),vehicle=field('vehicle'),route=field('route'),
                           date=today,ids=ids,status='Loading',bills={})
        for cid in ids:
            boxes[cid].update(status='Assigned',trip=target)
    elif op in ('scan','unload','depart','deliver','reject','partial'):
        trip=trips[target]
        load=[boxes[c] for c in trip['ids']]
        if op in ('scan','unload'):
            code=field('code').upper()
            check(code in trip['ids'] and trip['status']=='Loading','Wrong shipment or carton')
            box=boxes[code]
            check(box['status']==('Assigned' if op=='scan' else 'Loaded'),'Already scanned or invalid state')
            box['status']='Loaded' if op=='scan' else 'Assigned'
            note=code
        elif op=='depart':
            check(trip['status']=='Loading' and all(b['status']=='Loaded' for b in load),'Scan all planned cartons before departure')
            check(all(state['lots'][c]['expiry']>=today for b in load for p in b['parts'] for c,n in p.get('sources',[])),'Expired batch on vehicle')
            trip.update(status='In transit',departure=today)
            for b in load:
                b['status']='In transit'
        else:
            customer=field('party')
            selected=[b for b in load if orders[b['order']]['party']==customer and b['status']=='In transit']
            check(selected,'Stop already closed or invalid')
            if op=='partial':
                refused=set(data['refused'])
                check(note and refused and refused < {b['id'] for b in selected},'Select only refused cartons and record the reason')
                for b in selected:
                    if b['id'] in refused:
                        b.update(status='Return hold',returned=today,reason=note)
                selected=[b for b in selected if b['id'] not in refused]
            if op=='reject':
                check(note,'Enter reason for return to factory')
                for b in selected:
                    b.update(status='Return hold',returned=today,reason=note)
            else:
                grouped={}
                for b in selected:
                    for p in b['parts']:
                        k=(b['order'],p['line'])
                        grouped[k]=grouped.get(k,0)+p['qty']
                    b.update(status='Delivered',delivered=today)
                lines=[]
                for (oid,i),qty in grouped.items():
                    x=orders[oid]['lines'][i]
                    pieces=[p for b in selected if b['order']==oid for p in b['parts'] if p['line']==i]
                    for p in pieces:
                        p['billIndex']=len(lines)
                    cost=str(Decimal(sum(p['cost'] for p in pieces))/100) if all('cost' in p for p in pieces) else ''
                    lines.append(dict(item=x['item'],qty=str(Decimal(qty*x['grams'])/1000),
                                      unit='kg',rate=x['rate'],discount='',gst='',cost=cost,grams=''))
                owner='b'+str(uuid.uuid4())
                draft=dict(kind='Sale',party=customer,ref=target+'-'+str(len(trip['bills'])+1),
                           date=today,note=target+' '+', '.join(sorted({b['order'] for b in selected})),
                           lines=lines,stock=False,shipment=target)
                conn.execute('INSERT INTO drafts VALUES(?,?)',(owner,json.dumps(draft)))
                trip['bills'][customer]=owner
            note=customer+' '+note
            if all(b['status']!='In transit' for b in load):
                trip['status']='Closed'
        for oid in {b['order'] for b in load}:
            if orders[oid]['status']=='Packing':
                continue
            statuses={b['status'] for b in boxes.values() if b['order']==oid}
            orders[oid]['status']='Delivered' if statuses=={'Delivered'} else 'Return hold' if 'Return hold' in statuses else 'In transit' if 'In transit' in statuses else 'Partial' if 'Delivered' in statuses else 'Packed'
    elif op in ('collect','allocate'):
        target=party()
        if op=='collect':
            ref='RC-'+str(len(rows)+1).zfill(6)
            tripid=clean(data.get('trip',''))
            check(not tripid or tripid in trips,'Choose a valid trip')
            receipt=insert(conn,rows,dict(kind='Advance',party=target,ref=ref,date=field('date'),
                           amount=field('amount'),mode=field('mode'),note=note),collector=name,accountReceipt=True,trip=tripid)
            note=ref+' ₹'+str(Decimal(receipt['amount'])/100)
        allocate(conn,rows,target)
    elif op=='physical':
        expected={b['id'] for b in boxes.values() if b['status'] in ('Ready','Assigned','Loaded')}
        codes=data['codes'].upper().replace(',',' ').split()
        check(all(re.fullmatch('CT[0-9]+',c) for c in codes),'Use carton IDs separated by spaces')
        actual=set(codes)
        check(len(actual)==len(codes),'Duplicate carton in physical count')
        check(expected==actual or note,'Explain stock differences before saving')
        target=today
        state.setdefault('physical',{})[today]=dict(ids=sorted(expected),missing=sorted(expected-actual),extra=sorted(actual-expected),
                                       expected=len(expected),actual=len(actual),note=note)
        note=f'{len(expected)} expected, {len(actual)} counted. '+note
    elif op in ('reconcile','handover'):
        target=field('day')
        check(date.fromisoformat(target)<=date.today(),'Cannot count future cash')
        ops.open_day(state,target)
        tripid=field('trip') if op=='handover' else ''
        check(not tripid or tripid in trips,'Trip not found')
        expected=sum(r['amount'] for r in live.values() if r.get('accountReceipt') and not r.get('noncash') and r['date']==target and r['mode']=='Cash' and (not tripid or r.get('trip')==tripid))
        raw=field('actual')
        check(re.fullmatch(r'\d{1,11}(\.\d{1,2})?',raw),'Enter cash counted')
        actual=int(Decimal(raw)*100)
        check(expected==actual or note,'Explain the difference')
        ledger=state.setdefault('handovers',{}) if tripid else state['counts']
        if tripid:
            target+=' '+tripid
        ledger[target]=dict(expected=expected,actual=actual,note=note,by=name)
        note=f'{expected} / {actual} paise '+note
    else:
        raise ValueError('Unknown action')
    state['events'].append(dict(token=token,op=op,target=target,note=note,by=name,time=datetime.now().astimezone().isoformat(timespec='seconds')))
    conn.execute('INSERT OR REPLACE INTO factory VALUES(1,?)',(json.dumps(state),))
    conn.execute('DELETE FROM bill_revision')
    conn.execute('INSERT INTO bill_revision VALUES(?)',(rev+1,))
    return {'saved':True,'patterns':patterns if op=='print' else {}}
