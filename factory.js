(()=>{
const mobile=document.body.hasAttribute('data-staff')
let edited=false
const esc=x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const money=p=>'₹'+(p/100).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2})
const date=()=>{const d=new Date();return new Date(d-d.getTimezoneOffset()*60000).toISOString().slice(0,10)}
const $=id=>document.getElementById(id),vals=Object.values
const btn=(a,t,main=false)=>`<button type="button" data-act="${esc(a)}" class="${main?'primary':''}">${esc(t)}</button>`
const input=(k,t,v='',extra='required')=>`<label>${t}<input name="${k}" value="${esc(v)}" ${extra}></label>`
const num=(k,t,v='',step='1')=>input(k,t,v,`required type="number" min="0" step="${step}"`)
const sum=(a,f)=>a.reduce((s,x)=>s+f(x),0)
const boxWeight=b=>sum(b.parts,p=>p.qty*S.orders[b.order].lines[p.line].grams)
const boxText=b=>b.parts.map(p=>{const x=S.orders[b.order].lines[p.line];return `${esc(x.item)} · ${p.qty} × ${x.grams} g`}).join('<br>')
const who=b=>S.orders[b.order].party
const kg=g=>+(g/1000).toFixed(3)+' kg'
const form=(op,body,label)=>`<form data-op="${op}">${body}<button class="primary">${esc(label)}</button></form>`
const card=(title,body)=>`<section><h3>${esc(title)}</h3>${body}</section>`
const check=(k,v,t)=>`<label class="check"><input type="checkbox" name="${k}" value="${esc(v)}">${t}</label>`
const stats=a=>`<div class="stats">${a.map(([k,v])=>`<div>${k}<strong>${esc(v)}</strong></div>`).join('')}</div>`
let S,root,tab='',busy=false,selected='',day=date(),camera,token
const customers=()=>`<label>Retailer<input name="party" required autocomplete="off" list="fc-names" placeholder="Search name or location" value="${esc(selected)}"></label><datalist id="fc-names">${S.customers.map(c=>`<option value="${esc(c.name)}">`).join('')}</datalist>`
async function api(payload){
 const result=await fetch(mobile?'/staff-api':'/accounts/factory',{method:payload?'POST':'GET',cache:'no-store',headers:{'X-Warehouse':'books','Content-Type':'application/json',...(mobile?{Authorization:'Bearer '+sessionStorage.getItem('staffKey')}:{})},body:payload&&JSON.stringify(payload)})
 if(result.status===403&&mobile){sessionStorage.removeItem('staffKey');throw Error('Sign in with your staff key.')}
 const json=await result.json()
 if(!result.ok)throw Error(json.error||'Request failed')
 return json
}
function line(){
 return `<div class="fc-item grid">${input('item','Product','','required list="fc-items"')}${num('grams','Packet g',450)}${num('size','Packets / carton',20)}${num('qty','Total packets',20)}${num('rate','Selling ₹/kg','','0.01')}<span></span>${btn('remove','Remove')}</div>`
}
function update(){
 let total=0,g=0
 for(const row of root.querySelectorAll('.fc-item')){
  const x=Object.fromEntries(Array.from(row.querySelectorAll('input'),i=>[i.name,+i.value]))
  const weight=x.qty*x.grams
  total+=Math.round(weight*x.rate/10);g+=weight
  row.querySelector('span').textContent=x.size?Math.floor(x.qty/x.size)+' full + '+x.qty%x.size+' loose · '+kg(weight):''
 }
 if($('orderTotal'))$('orderTotal').textContent=kg(g)+' · '+money(total)
 const f=root.querySelector('[data-op=collect]')
 if(f){
  const value=S.customers.find(c=>c.name===f.elements.party.value)
  const bal=n=>money(Math.abs(n))+(n<0?' credit':' due')
  $('previewDue').textContent=value?'Current '+bal(value.balance)+' → after receipt '+bal(value.balance-Math.round(+f.elements.amount.value*100)):'Choose a retailer'
 }
}
function order(){
 const items=Array.from(new Set([...Object.keys(S.catalog),...(mobile?[]:DataManager.getProducts().map(x=>x.name))]))
 return form('order',`<div class="grid">${customers()}${input('due','Delivery date',date(),'required type=date')}${input('route','Route / market')}${input('note','Instructions','','')}</div>
 <datalist id="fc-items">${items.map(n=>`<option value="${esc(n)}">`).join('')}</datalist>
 <div id="orderLines">${line()}</div>${btn('add','+ Product')} <strong id="orderTotal"></strong><p>Confirm packet sizes and agreed customer prices before sending.</p>`,'Send to production')
}
function orders(){
 const demand={}
 const body=vals(S.orders).reverse().map(o=>{
 const lines=o.lines.map(x=>{
  const name=x.item+' · '+x.grams+' g'
  demand[name]=(demand[name]||0)+x.qty-x.packed-sum(vals(S.lots||{}),l=>l.holds[o.id+'/'+o.lines.indexOf(x)]||0)/x.grams
  return `<p>${esc(name)} · ${x.packed}/${x.qty} packed · ${kg(x.qty*x.grams)} · ₹${x.rate}/kg</p>`
 }).join('')
 const action={'New':'Accept','Accepted':'Start production','In progress':'Start packing'}[o.status]
 let controls=''
 if(['Owner','Production'].includes(S.role)){
  if(action)controls=btn('stage:'+o.id,action,true)
  if(o.status==='Packing')controls=form('pack',`<p>Enter packets per carton. Use one product or combine products. Repeat for remaining cartons.</p><div class="grid">${input('batch','Batch ID')}${num('count','Identical cartons',1)}${o.lines.map((x,i)=>num('parts',esc(x.item)+' · '+(x.qty-x.packed)+' left',i===o.lines.findIndex(y=>y.qty>y.packed)?Math.min(x.size,x.qty-x.packed):0)).join('')}</div><input type="hidden" name="id" value="${o.id}">`,'Confirm packed output')
 }
 return card(o.id+' · '+o.party,`<b>${o.status}</b> · Due ${o.due} · ${esc(o.route)} · ${esc(o.by)} ${esc(o.note)}${lines}${reservations(o)}${controls}`)
 }).join('')
 return card('Remaining production',Object.entries(demand).filter(([,n])=>n).map(([k,n])=>`<p>${esc(k)} · ${n} packets</p>`).join('')||'No pending packets')+body
}
function handovers(payments){
 if(!S.handovers)return ''
 const trips=[...new Set(payments.filter(x=>x.trip&&x.mode==='Cash').map(x=>x.trip))]
 return trips.map(id=>{
  const amount=sum(payments.filter(x=>x.trip===id&&x.mode==='Cash'),x=>x.amount)
  const prior=S.handovers[day+' '+id]
  return form('handover',`<h3>${id} · ${esc(S.routes[id])} · ${money(amount)}</h3>
  ${prior?'Handed over '+money(prior.actual)+' · Difference '+money(prior.actual-amount)+' · '+esc(prior.note):'Count driver cash'}
  ${hidden('day',day)}${hidden('trip',id)}<div class="grid">${num('actual','Driver cash ₹','','0.01')}${input('note','Reason if different','','')}</div>`,'Save driver count')
 }).join('')
}
function receipts(){
 const payments=S.receipts.filter(r=>r.date===day)
 const cash=sum(payments,x=>x.mode==='Cash'?x.amount:0)
 const count=S.counts?.[day]
 return form('collect',`<div class="grid">${customers()}${num('amount','Amount received ₹','','0.01')}${input('date','Received on',date(),'required type=date')}<label>Mode<select name="mode"><option>Cash</option><option>UPI</option><option>Bank</option><option>Cheque</option></select></label>${input('note','Reference / note','','')}<label>Collection trip<select name="trip"><option value="">Independent visit</option>${Object.entries(S.routes).reverse().map(([id,n])=>`<option value="${id}">${id} · ${esc(n)}</option>`).join('')}</select></label></div><h3 id="previewDue"></h3><p>Oldest dues first. Any extra stays as credit for future bills.</p>`,'Record collection')+
 handovers(payments)+
 dayInput()+stats([['Account receipts',money(sum(payments,x=>x.amount))],['Cash to hand in',money(cash)],['Non-cash',money(sum(payments,x=>x.amount)-cash)]])+
 (S.counts?form('reconcile',`<h3>Cash handover · account collections only</h3>${count?`Counted ${money(count.actual)} · Difference ${money(count.actual-cash)} · ${esc(count.note)}`:''}<input type="hidden" name="day" value="${day}"><div class="grid">${num('actual','Cash counted ₹','','0.01')}${input('note','Reason if different','','')}</div>`,'Save count'):'')+
 payments.map(r=>card(r.ref+' · '+r.party,`<b>${money(r.amount)} · ${r.mode}</b> · ${esc(r.collector)} · ${esc(r.note)}<p>${r.applied.map(a=>esc(a.ref)+' '+money(a.amount)).join(' · ')} · Remaining credit ${money(r.amount-sum(r.applied,a=>a.amount))}</p>`)).join('')+
 card('Retailer accounts',S.customers.map(c=>`<div class="row">${btn('party:'+c.name,c.name)} ${money(Math.abs(c.balance))} ${c.balance<0?'credit':'due'} ${c.balance&&S.counts?btn('allocate:'+c.name,'Match credit'):''}</div>`).join(''))
}
function labels(){
 return card('Carton labels',`${btn('select','Select unprinted')} ${btn('print','Print selected',true)}<p>Reprint uses the same carton ID. Check the label preview before printing.</p>`+
 vals(S.cartons).reverse().map(b=>check('label',b.id,`${b.id} · ${esc(who(b))} · ${b.order} · ${boxText(b)} · ${kg(boxWeight(b))} · ${b.status} · Prints ${b.prints}`)).join(''))
}
function shipments(){
 const ready=vals(S.cartons).filter(b=>b.status==='Ready')
 const retailers=[...new Set(ready.map(who))]
 return (ready.length?form('trip',`<div class="grid">${input('vehicle','Vehicle')}${input('driver','Driver')}${input('route','Route')}</div>
 <details open><summary>Select retailers and ready cartons</summary><input id="stopSearch" placeholder="Search retailers">${retailers.map(n=>`<div class="stop" data-name="${esc(n)}">${check('stop',n,'<b>'+esc(n)+'</b>')}${ready.filter(b=>who(b)===n).map(b=>check('ids',b.id,b.order+' · '+b.id+' · '+boxText(b)+' · '+kg(boxWeight(b)))).join('')}</div>`).join('')}</details>`,'Create shipment'):'')+
 vals(S.trips).reverse().map(t=>{
  const list=t.ids.map(id=>S.cartons[id]),loaded=list.filter(b=>b.status!=='Assigned')
  const stops=[...new Set(list.map(who))]
  return card(t.id+' · '+t.vehicle+' · '+t.route,`<p>${esc(t.driver)} · ${t.status} · ${loaded.length}/${list.length} cartons · ${kg(sum(loaded,boxWeight))} loaded</p>
  ${t.status==='Loading'?form('scan',`<input name="id" type="hidden" value="${t.id}">${input('code','Scan or type carton ID')}${btn('camera:'+t.id,'Camera')}`,'Load carton'):''}
  ${stops.map(n=>{
   const stop=list.filter(b=>who(b)===n)
   return `<h4>${esc(n)} · ${kg(sum(stop,boxWeight))}</h4>${stop.map(b=>`<p>${b.id} · ${boxText(b)} · ${b.status} ${b.status==='Loaded'?btn('unload:'+t.id+':'+b.id,'Unload'):''}</p>`).join('')}
   ${stop.some(b=>b.status==='In transit')?btn('deliver:'+t.id+':'+n,'Confirm delivery',true)+btn('reject:'+t.id+':'+n,'Return to factory')+(stop.length>1?btn('partial:'+t.id+':'+n,'Partial delivery'):''):''}`
  }).join('')}
  ${t.status==='Loading'?btn('depart:'+t.id,'Confirm departure',true):''}`)
 }).join('')
}
const dayInput=()=>`<input id="day" type="date" value="${day}">`

const hidden=(k,v)=>`<input type="hidden" name="${k}" value="${esc(v)}">`
function batches(){
 const fields=input('batch','Unique batch ID')+input('item','Product name','','required list="product-options"')+num('output','Usable kg','','0.001')+input('expiry','Valid through','','required type=date')
 const materials=Object.entries(S.materials).filter(([,r])=>r.remaining>0)
 const products=Object.keys(S.catalog).map(n=>`<option value="${esc(n)}">`).join('')
 return `<datalist id="product-options">${products}</datalist>`+
 card('Finished stock',`<p>For products with a batch, reserve stock before packing. Use the exact product name. Products without batches still use manual costing.</p>`+
 Object.entries(S.lots).map(([code,l])=>{
  const held=sum(vals(l.holds),v=>v)
  return `<details><summary>${esc(code)} · ${esc(l.item)} · ${kg(l.grams-l.used-held)} free · ${kg(held)} reserved · ${l.expiry<date()?'Expired':l.expiry}</summary>
  ${stats([['Output',kg(l.grams)],['Issued',kg(l.used)],['Wastage',kg(l.waste)],['Direct materials',money(l.direct)],['Labour',money(l.labour)],['Overhead',money(l.overhead)],['Direct / kg',money(l.direct*1000/l.grams)],['Full / kg',money(l.full*1000/l.grams)]])}
  ${batchDifference(l)}
  ${Object.entries(l.inputs).map(([k,n])=>`<p>${esc(S.materials[k]?.item)} · ${n/1000} ${esc(S.materials[k]?.unit)} · ${esc(S.materials[k]?.ref)}</p>`).join('')}
  ${Object.entries(l.holds).map(([k,n])=>`<p>${esc(k)} · ${kg(n)}</p>`).join('')}</details>`
 }).join(''))+
 (S.role==='Owner'?`<details><summary>Enter opening stock</summary>${form('opening','<div class="grid">'+fields+num('direct','Total direct value ₹')+'</div>','Record opening stock')}</details>`:'')+
 form('batch',`<h3>Record production</h3><div class="grid">${fields}${num('waste','Wastage kg',0,'0.001')}${num('labour','Allocated labour ₹',0,'0.01')}${num('overhead','Allocated overhead ₹',0,'0.01')}</div>
 <p>Enter total labour and overhead already booked in Expenses for full costing. Only consumed purchase costs go into the sales bill.</p>
 <h4>Received materials and packaging used</h4><div class="grid">${materials.map(([k,r])=>num('material-'+k,esc(r.item+' · '+r.ref+' · '+r.remaining/1000+' '+r.unit+' available'),0,'0.001')).join('')||'Record received purchases first.'}</div>`,'Save production batch')
}
function reservations(o){
 if(!S.lots||!['Accepted','In progress','Packing'].includes(o.status))return ''
 return o.lines.map((x,i)=>{
  const k=o.id+'/'+i
  const lots=Object.entries(S.lots).filter(([,l])=>l.item.trim().toLowerCase()===x.item.trim().toLowerCase())
  const held=sum(lots,([,l])=>l.holds[k]||0)/x.grams
  const needed=x.qty-x.packed-held
  const common=hidden('id',o.id)+hidden('index',i)
  const options=lots.map(([code,l])=>{
   const n=Math.floor((l.grams-l.used-sum(vals(l.holds),v=>v))/x.grams)
   return n>0&&l.expiry>=date()?`<option value="${esc(code)}">${esc(code)} · ${n} packets available</option>`:''
  }).join('')
  return `<div><strong>${esc(x.item)} · ${held} reserved · ${needed} still needed</strong>
  ${lots.filter(([,l])=>l.holds[k]).map(([code,l])=>form('release',common+hidden('lot',code),'Release '+code+' · '+l.holds[k]/x.grams+' packets')).join('')}
  ${needed&&options?form('reserve',common+`<div class="grid"><label>Batch<select name="lot">${options}</select></label>${num('packets','Reserve packets',needed)}</div>`,'Reserve stock'):needed?' · Add stock in Batches':''}</div>`
 }).join('')
}
function returns(){
 return card('Carton returns',`<p>Hold returned food for inspection. Account credit applies only to amounts already settled. Choose refund only if cash or bank funds actually left.</p>`)+
 vals(S.cartons).filter(b=>['Delivered','Return hold','Released','Scrapped'].includes(b.status)).reverse().map(b=>{
  const info=boxText(b)+' · '+kg(boxWeight(b))+' · '+esc(b.reason||'')
  const id=hidden('id',b.id)
  let action=''
  if(b.status==='Delivered')action=form('return',id+`<div class="grid">${input('note','Reason')}<label>Excess paid<select name="resolution"><option>Credit</option><option>Refund</option></select></label><label>Refund mode<select name="mode"><option>Cash</option><option>Bank</option><option>UPI</option></select></label></div>`,'Receive and credit carton')
  if(b.status==='Return hold')action=form('dispose',id+`<div class="grid"><label>Inspection<select name="decision"><option>Scrap</option><option>Release</option></select></label>${input('expiry','Valid through if released','','type=date')}${input('note','Inspection and reason')}${b.parts.map((p,i)=>p.cost===undefined?num('value'+i,'Direct cost ₹ · '+esc(S.orders[b.order].lines[p.line].item),'','0.01'):'').join('')}</div>`,'Confirm disposition')
  const replacement=b.status==='Delivered'?'':b.replacement?'Replacement · '+esc(b.replacement):form('replacement',id+input('due','Replacement delivery date',date(),'required type=date'),'Create replacement order')
  return card(b.id+' · '+who(b)+' · '+b.status,info+action+esc(b.inspection)+replacement)
 }).join('')+
 card('Replacement orders','Replacement orders reuse the original prices. Confirm the returned goods and credit before shipping again.')
}
function locking(){
 const snapshot=S.closed[day]
 if(snapshot)return card('Closed · '+snapshot.time,stats([['Sales',money(snapshot.sales)],['Costs',money(snapshot.cost)],['Expenses',money(snapshot.expenses)],['Result',money(snapshot.result)]])+esc(snapshot.note)+' · '+esc(snapshot.status||'Closed')+(S.locked===day?form('reopen',hidden('day',day)+input('note','Reason to reopen'),'Reopen day'):''))
 return day===date()?form('close',`<h3>Owner approval</h3><p>Confirm counts, costs and bills. Closing locks this date and earlier dates. Reopening requires a reason.</p>${input('note','Closing note')}${vals(S.issues).some(i=>i.status!=='Resolved')?check('pending','yes','Approve closing with assigned pending items'):''}`,'Approve and lock day'):''
}


function visits(){
 const customersByDue=S.customers.filter(c=>c.balance>0).map(c=>{
  const v=S.visits.filter(x=>x.party===c.name).at(-1)
  return {...c,v,priority:(v?.due<=date()?2:0)+(c.overdue?1:0)}
 }).sort((a,b)=>b.priority-a.priority||b.balance-a.balance)
 return form('visit',`<h3>Record visit</h3><div class="grid">${customers()}${input('route','Route')}<label>Outcome<select name="status"><option>Promised payment</option><option>Visit again</option><option>Shop closed</option><option>Partial payment</option><option>Paid</option></select></label>${input('due','Follow-up date',date(),'required type=date')}${input('note','Notes','','')}</div><p>Visit notes never change balances. Record money under Collections.</p>`,'Save visit')+
 card('Priority visits · overdue or promised dates first',`<input id="visitSearch" placeholder="Search customer or route">`+customersByDue.map(c=>`<div class="visit"><h4>${esc(c.name)} · ${money(c.balance)} ${c.priority?' · Priority':''}</h4>
 Last payment ${c.last||'—'} · ${c.overdue?'Overdue':'Open'}<br>${c.v?esc([c.v.route,c.v.status,c.v.due,c.v.note].join(' · ')):''}
 ${btn('follow:'+c.name,'Visit')}${btn('receive:'+c.name,'Collect')}</div>`).join(''))+
 card('Visit history',S.visits.slice().reverse().map(v=>`<p>${esc([v.day,v.party,v.route,v.by,v.status,v.note,'Next '+v.due].join(' · '))}</p>`).join(''))
}
function ownerReview(){
 const open=Object.entries(S.issues).filter(([,r])=>r.status!=='Resolved')
 const report=businessReport(S.rows,'Overview',date(),date())
 const profit=businessReport(S.rows,'Profit & cost',date(),date()).cards.at(-1)[1]
 const todayEvents=S.events.filter(e=>e.time.startsWith(date()))
 const receipts=S.receipts.filter(r=>r.date===date())
 const orders=vals(S.orders).filter(x=>x.date===date())
 const staff=new Set([...todayEvents.map(e=>e.by),...receipts.map(r=>r.collector)])
 const alerts=report.active.filter(r=>r.kind==='Sale'&&(r.shortfall||r.matches||r.cost===undefined))
 const drafts=vals(S.trips).flatMap(t=>Object.entries(t.bills).filter(([,id])=>S.drafts.includes(id)).map(([n])=>t.id+' · '+n))
 const issues=open.map(([id,r])=>card(r.title,hidden('issue',id)+
 (r.person?`<p>${esc(r.person)} · Due ${r.due} · ${esc(r.note)}</p>`+form('resolve',hidden('id',id)+input('note','Resolution / evidence reference'),'Confirm resolution'):'')+
 form('assign',hidden('id',id)+`<div class="grid">${input('person','Responsible employee',r.person)}${input('due','Follow-up',r.due||date(),'required type=date')}${input('note','Investigation note')}</div>`,'Assign follow-up'))).join('')
 return card('Daily summary · '+date(),stats([['Open differences',open.length],['Pending bills',drafts.length],['Orders',orders.length],['Operating result',typeof profit==='number'?money(100*profit):profit],...report.cards.map(([title,v,u])=>[title,u||typeof v!=='number'?v:money(v*100)])])+btn('summary','Print daily summary')+btn('tab:Daily close','Review closing'))+
 card('Delivery drafts · '+drafts.length,drafts.map(esc).join('<br>')+' <a href="#bills">Open Daily Bills → Drafts</a>')+
 card('Employee activity today',Array.from(staff,n=>`<p><b>${esc(n)}</b> · ${orders.filter(o=>o.by===n).length} orders · ${S.visits.filter(v=>v.by===n&&v.day===date()).length} visits · ${money(sum(receipts.filter(x=>x.collector===n),x=>x.amount))} received · ${todayEvents.filter(x=>x.by===n&&x.op==='pack').length} packing runs · ${todayEvents.filter(x=>x.by===n&&x.op==='deliver').length} full stops</p>`).join('')||'No activity yet')+
 card('Cash by collector · account receipts only',Object.entries(S.expectedCash).map(([n,v])=>{
 const counted=S.employeeCounts[date()+' '+n]
 return form('employeeCount',hidden('person',n)+`<strong>${esc(n)} · ${money(v)} expected</strong> ${counted?'Counted '+money(counted.actual):''}<div class="grid">${num('actual','Cash handed over ₹','','0.01')}${input('note','Reason for difference','','')}</div>`,'Save handover')
 }).join('')||'No cash receipts')+issues+
 card('Resolved differences',vals(S.issues).filter(x=>x.status==='Resolved').map(r=>`<p>${esc([r.title,r.person,r.resolution,r.resolved].join(' · '))}</p>`).join('')||'None')+
 card('Sales review · all dates',alerts.map(x=>`<p>${esc([x.date,x.party,x.ref,x.item,x.matches?.join(', '),x.separateReason,x.shortfall?'Below rate by '+money(x.shortfall):'',x.discountApproval,x.cost===undefined?'Cost missing':''].filter(Boolean).join(' · '))}</p>`).join('')||'No exceptions')
}
function prices(){
 return form('price',`<div class="grid">${customers()}${input('item','Product','','list="rate-items" required')}<datalist id="rate-items">${Object.keys(S.catalog).map(k=>`<option value="${esc(k)}">`).join('')}</datalist>${num('rate','Approved minimum ₹/kg','','0.01')}</div>`,'Set approved rate')+
 card('Retailer prices',vals(S.pricing).map(r=>`<p>${esc(r.party)} · ${esc(r.item)} · ${money(r.rate)}/kg</p>`).join('')||'No rates set')
}

function daily(){
 const physical=S.physical[day]
 const boxes=vals(S.cartons)
 const packed=boxes.filter(b=>b.date===day),out=boxes.filter(b=>S.trips[b.trip]?.departure===day)
 const delivered=boxes.filter(b=>b.delivered===day)
 const open=vals(S.trips).flatMap(t=>Object.entries(t.bills).filter(([,id])=>S.drafts.includes(id)).map(([name])=>esc(t.id+' · '+name)))
 const business=businessReport(S.rows,'Overview',day,day)
 const profit=businessReport(S.rows,'Profit & cost',day,day)
 const result=profit.cards.at(-1)[1]
 const kgSum=list=>kg(sum(list,boxWeight))
 return dayInput()+locking()+stats([['Packed',kgSum(packed)],['Departed',kgSum(out)],['Delivered',kgSum(delivered)],
 ['In transit now',kgSum(boxes.filter(b=>b.status==='In transit'))],
 ['On hand now',kgSum(boxes.filter(b=>['Ready','Assigned','Loaded'].includes(b.status)))],
 ['Return hold',kgSum(boxes.filter(b=>b.status==='Return hold'))],
 ...business.cards.map(([title,v,u])=>[title,u||typeof v!=='number'?v:money(v*100)]),['Operating result',typeof result==='number'?money(result*100):result]])+
 card('Delivered bills awaiting posting',open.join('<br>')||'No pending drafts')+
 (physical?card('Factory count',`Expected ${physical.expected} · Counted ${physical.actual} · Missing ${physical.missing.join(', ')||'none'} · Extra ${physical.extra.join(', ')||'none'} · ${esc(physical.note)}`):'')+
 (day===date()?form('physical',`<h3>Count tracked cartons at the factory</h3><p>Include ready, assigned and loaded cartons before departure. Exclude return hold and loose packets.</p><label>Scan or paste IDs, one per line<textarea name="codes" rows="4"></textarea></label>${input('note','Explanation for differences','','')}`,'Compare and save count'):'')+
 '<p>Factory quantities cover tracked cartons. Financial figures cover posted bills. Unposted deliveries are excluded from revenue.</p><a href="#bills">Daily Bills → Drafts</a> · <a href="#business">Sales, cost and rate reports</a>'+
 card('Product sales',business.tables[1].data.map(a=>`<p>${esc(a[0])} · ${a[1]} kg · ₹${a[2]} · ₹${a[3]}/kg</p>`).join('')||'No posted sales')
}
const screens={'New order':order,'Production':orders,'Cartons':labels,'Shipments':shipments,'Collections':receipts,'Daily close':daily,'Activity':()=>card('Activity',[...S.events].reverse().map(e=>`<p>${esc(e.time+' · '+e.by+' · '+e.op+' · '+e.target+' '+e.note)}</p>`).join(''))}
Object.assign(screens,{Batches:batches,Returns:returns,'Owner review':ownerReview,'Rate controls':prices,Visits:visits})
function render(){
 edited=false
 const tabs={Sales:['New order','Production','Collections','Visits'],Production:['Production','Batches','Cartons'],Dispatch:['Shipments','Cartons'],Accounts:['Collections','Activity','Visits'],Owner:Object.keys(screens)}[S.role]
 if(!tabs.includes(tab))tab=S.role==='Owner'?'Owner review':tabs[0]
 root.innerHTML=`<div class="row"><h2>Factory & collections</h2><span>${esc(S.user)} · ${S.role}</span>${btn('refresh','Refresh')}${mobile?btn('logout','Sign out'):''}</div><nav>${tabs.map(t=>btn('tab:'+t,t,t===tab)).join('')}</nav><div id="fc-msg" role="status"></div>${screens[tab]()}<dialog id="fc-camera"><video autoplay playsinline></video>${btn('close','Close')}</dialog>`
 token=crypto.randomUUID()
 update()
}
function notify(message){
 const slot=$('fc-msg')
 if(slot){slot.textContent=message;slot.scrollIntoView({block:'nearest'})}
}
async function refresh(){
 S=await api()
 render()
}
async function post(fields){
 if(busy)return
 busy=true
 root.setAttribute('aria-busy','true')
 try{
  const response=await api({...fields,version:S.version,revision:S.revision,token})
  if(fields.op==='order')tab='Production'
  if(fields.op==='collect')selected=fields.party
  await refresh()
  notify('Saved · '+fields.op)
  if(fields.op==='scan')root.querySelector('input[value="'+fields.id+'"]')?.form?.elements.code.focus()
  return response
 }catch(e){notify(e.message)}finally{busy=false;root.removeAttribute('aria-busy')}
}
function print(ids,patterns){
 const pane=document.createElement('div');pane.id='print-cartons'
 pane.innerHTML=ids.map(id=>{
  const b=S.cartons[id]
  return `<article><b>YASH NAMKEEN · ${esc(who(b))}</b><br>${boxText(b)}<br>Net ${kg(boxWeight(b))} · ${esc(b.batch)}<br>${b.order} · ${b.date}<svg></svg></article>`
 }).join('')
 document.body.append(pane)
 try{
  pane.querySelectorAll('svg').forEach((s,i)=>{
   const id=ids[i],pattern=patterns?.[id]
   if(!pattern)return JsBarcode(s,id,{format:'CODE128',width:2,height:52,margin:24})
   let x=12
   for(const letter of pattern){
    const width=letter.toLowerCase().charCodeAt(0)-96
    if(letter===letter.toUpperCase()){
     const bar=document.createElementNS(s.namespaceURI,'rect')
     bar.setAttribute('x',x);bar.setAttribute('width',width);bar.setAttribute('height',32);s.append(bar)
    }
    x+=width
   }
   s.setAttribute('viewBox','0 0 '+(x+12)+' 32')
   s.setAttribute('width','70mm')
   s.after(id)
  })
  window.print()
 }finally{pane.remove()}
}
async function scan(id){
 if(!window.BarcodeDetector||!navigator.mediaDevices)throw Error('Camera scanning unavailable. Use a scanner or type the carton ID.')
 const reader=new BarcodeDetector({formats:['code_128']})
 const dialog=$('fc-camera'),video=dialog.querySelector('video')
 const stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:'environment'}})
 dialog.onclose=()=>stream.getTracks().forEach(t=>t.stop())
 dialog.showModal();video.srcObject=stream
 try{
  await video.play()
  while(dialog.open&&dialog.isConnected){
   const codes=await reader.detect(video)
   if(codes.length&&dialog.open){dialog.close();await post({op:'scan',id,code:codes[0].rawValue});break}
   await new Promise(resolve=>setTimeout(resolve,250))
  }
 }finally{dialog.close();stream.getTracks().forEach(t=>t.stop())}
}
function batchDifference(lot){
 const inputs=Object.entries(lot.inputs)
 if(!inputs.length)return ''
 const weights=inputs.map(([id,n])=>({kg:n,g:n/1000})[S.materials[id]?.unit])
 if(weights.some(n=>n===undefined))return '<p>Mixed units · check input weights separately.</p>'
 const difference=weights.reduce((a,b)=>a+b,0)-lot.grams-lot.waste
 return difference?'<p role="status">Check yield · input less output and recorded waste = '+(difference/1000).toFixed(3)+' kg. Review process loss and added ingredients.</p>':'<p>Input matches output and recorded waste.</p>'
}
async function action(e){
 const target=e.target.closest('[data-act]')
 if(!target||busy)return
 const [op,id,...rest]=target.dataset.act.split(':')
 const checked=n=>Array.from(root.querySelectorAll('[name="'+n+'"]:checked'),i=>i.value)
 if(op==='tab'){tab=id;selected='';await refresh()}
 if(op==='refresh')await refresh()
 if(op==='summary')window.print()
 if(op==='follow'||op==='receive'){selected=[id,...rest].join(':');tab=op==='follow'?'Visits':'Collections';render();root.scrollIntoView()}
 if(op==='logout'){sessionStorage.removeItem('staffKey');location.reload()}
 if(op==='add'){$('orderLines').insertAdjacentHTML('beforeend',line());update()}
 if(op==='remove'&&$('orderLines').children.length>1){target.closest('.fc-item').remove();update()}
 if(op==='party'){selected=[id,...rest].join(':');render();root.querySelector('[name=amount]').focus()}
 if(op==='allocate')await post({op,party:[id,...rest].join(':')})
 if(op==='select')root.querySelectorAll('[name=label]').forEach(i=>i.checked=!S.cartons[i.value].prints)
 if(op==='print'){
  const ids=checked('label')
  const result=await post({op,ids,browserBarcode:!!window.JsBarcode})
  if(result)print(ids,result.patterns)
 }
 if(op==='camera')await scan(id)
 if(op==='reject'||op==='partial'){
  const party=rest.join(':')
  const dialog=document.createElement('dialog')
  dialog.style.cssText='width:min(90vw,420px);padding:22px;border:0;border-radius:16px'
  dialog.innerHTML=`<form style="display:grid;gap:14px">
   <strong>${op==='reject'?'Return entire stop':'Partial delivery'} · ${esc(party)}</strong>
   ${op==='partial'?'<label>Refused carton IDs, separated by spaces<input name="codes" required pattern=".*[a-zA-Z0-9].*"></label>':''}
   <label>Reason for return<input name="reason" required maxlength="300" autocomplete="off"></label>
   <button type="submit" class="btn btn-primary">Confirm return</button>
   <button type="button" class="btn btn-outline">Cancel</button></form>`
  document.body.append(dialog)
  dialog.onclose=()=>dialog.remove()
  dialog.querySelector('[type=button]').onclick=()=>dialog.close()
  dialog.querySelector('form').onsubmit=async event=>{
   event.preventDefault()
   const f=event.target.elements,note=f.reason.value.trim()
   if(!note){f.reason.value='';f.reason.reportValidity();return}
   const fields={op,id,party,note}
   if(op==='partial')fields.refused=f.codes.value.trim().toUpperCase().split(/[\s,]+/)
   dialog.close()
   await post(fields)
  }
  dialog.showModal()
  return
 }
 if(op==='close')$('fc-camera').close()
 if(['stage','unload','depart','deliver'].includes(op)){
  const party=rest.join(':')
  if(['depart','deliver'].includes(op)&&!confirm('Confirm '+op+' '+id+' '+party+'?'))return
  await post({op,id,party,code:party,note:''})
 }
}
function bind(){
 root.onclick=e=>action(e).catch(e=>notify(e.message))
 root.oninput=e=>{
  edited=true
  const f=e.target
  if(f.id==='visitSearch')root.querySelectorAll('.visit').forEach(x=>x.hidden=!x.textContent.toLowerCase().includes(f.value.toLowerCase()))
  if(f.id==='stopSearch')root.querySelectorAll('.stop').forEach(el=>el.hidden=!el.dataset.name.toLowerCase().includes(f.value.toLowerCase()))
  if(f.name==='stop')f.closest('.stop').querySelectorAll('[name=ids]').forEach(c=>c.checked=f.checked)
  if(f.name==='item'&&f.closest('.fc-item')&&Object.hasOwn(S.catalog,f.value)){
   const x=S.catalog[f.value],row=f.closest('.fc-item')
   for(const k of ['size','grams','rate'])row.querySelector('[name='+k+']').value=x[k]
   row.querySelector('[name=qty]').value=x.size
  }
  if(tab==='New order'&&['item','party'].includes(f.name)){
   for(const row of root.querySelectorAll('.fc-item')){
    const rule=vals(S.pricing).find(r=>r.party===f.form.elements.party.value&&r.item===row.querySelector('[name=item]').value)
    if(rule)row.querySelector('[name=rate]').value=rule.rate/100
   }
  }
  update()
 }
 root.onchange=e=>{if(e.target.id==='day'){day=e.target.value||date();render()}}
 root.onsubmit=e=>{
  e.preventDefault()
  const f=e.target,d=new FormData(f),op=f.dataset.op
  if(op==='login'){sessionStorage.setItem('staffKey',d.get('key').trim());start();return}
  const fields={...Object.fromEntries(d),op}
  if(op==='order')fields.lines=Array.from(root.querySelectorAll('.fc-item'),r=>Object.fromEntries(Array.from(r.querySelectorAll('input'),i=>[i.name,i.value])))
  if(op==='trip')fields.ids=d.getAll('ids')
  if(op==='pack')fields.parts=d.getAll('parts')
  if(op==='batch')fields.inputs=Object.fromEntries([...d].filter(([k])=>k.startsWith('material-')).map(([k,v])=>[k.slice(9),v]))
  if(['return','dispose','replacement','close','reopen'].includes(op)&&!confirm('Confirm '+op+'?'))return
  post(fields)
 }
}
async function start(){
 root=$('factory');bind()
 try{await refresh()}catch(e){
  root.innerHTML='<p>'+esc(e.message)+'</p>'+(mobile?form('login',input('key','Staff access key','','required type=password'),'Sign in'):btn('refresh','Retry'))
 }
}
setInterval(async()=>{
 if(!root?.isConnected||!S||busy||edited||document.hidden||!['Production','Shipments'].includes(tab)||$('fc-camera')?.open)return
 const before=S
 try{
  const fresh=await api()
  if(before===S&&!busy&&!edited&&root.isConnected&&(fresh.version!==S.version||fresh.revision!==S.revision)){
   S=fresh;render();notify('Updated from the factory server')
  }
 }catch{if(root.isConnected)notify('Connection lost. Refresh to reconnect.')}
},15000)
if(mobile)start()
else{
 window.renderFactory=()=>'<div id="factory">Loading…</div>'
 window.initFactory=start
 for(const [n,t] of Object.entries({Production:'Production',Barcode:'Cartons',Dispatch:'Shipments',Customers:'Collections',Finance:'Collections',Dashboard:'Daily close'})){
  const old=window['render'+n]
  if(old)window['render'+n]=(...args)=>`<div class="bk-shortcut"><a href="#factory" data-factory="${t}">Open factory · ${t} →</a></div>`+old(...args)
 }
 document.addEventListener('click',e=>{if(e.target.dataset.factory)tab=e.target.dataset.factory})
}
})()
