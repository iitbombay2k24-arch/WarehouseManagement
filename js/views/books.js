/* Journal amounts stay in paise until display. No prices are inferred from the catalogue. */
function businessReport(rows, view, from, to, party='', product='') {
    const sum=(a,f)=>a.reduce((s,r)=>s+(f(r)||0),0)
    const rupees=n=>n/100
    const rate=(p,g)=>g>0 ? Math.round(p*1000/g)/100 : '—'
    const voids=new Set(rows.filter(r=>r.kind==='Void').map(r=>r.link))
    const active=rows.filter(r=>!voids.has(r.id)&&r.kind!=='Void'&&r.date<=to)
    const byId=new Map(active.map(r=>[r.id,r]))
    const links=new Map()
    for(const r of active) for(const key of [r.link,r.advance]) if(key){
        if(!links.has(key)) links.set(key,[])
        links.get(key).push(r)
    }
    const linked=r=>links.get(r.id)||[]
    const returned=r=>r.kind.endsWith('return')
    const sign=r=>returned(r)?-1:1
    const paid=r=>r.factoryWriteoff?r.amount:(r.paid||0)+sum(linked(r),x=>returned(x)?-(x.refund||0):x.amount)
    const balance=r=>r.amount-paid(r)-sum(linked(r),x=>returned(x)&&x.amount)
    const status=r=>!balance(r)?'Settled':paid(r)?'Partial':'Unpaid'
    const filtered=r=>(!party||r.party===party)&&(!product||(r.item||byId.get(r.link)?.item)===product)
    const period=active.filter(r=>r.date>=from&&filtered(r)).sort((a,b)=>b.date.localeCompare(a.date)||b.id-a.id)
    const kinds=(...ks)=>period.filter(r=>ks.includes(r.kind))
    const sales=kinds('Sale','Sale return'), purchases=kinds('Purchase','Purchase return')
    const net=(list,key)=>sum(list,r=>sign(r)*r[key])
    const revenue=net(sales,'net'), grams=net(sales,'weight')
    const expenses=kinds('Labour','Expense'), wages=kinds('Labour')
    const total=list=>sum(list,r=>r.amount)
    const bills=active.filter(r=>r.due&&filtered(r))
    const customer=r=>['Sale','Opening due'].includes(r.kind)
    const advances=active.filter(r=>r.kind==='Advance'&&filtered(r))
    const outstanding=sum(bills.filter(customer),balance)-sum(advances,balance)
    const cash=r=>r.noncash?0:r.refund?(r.kind==='Sale return'?-r.refund:r.refund):['Collection','Advance'].includes(r.kind)?r.amount:
        ['Supplier payment','Wage advance','Wage payment','Expense payment'].includes(r.kind)?-r.amount:-(r.paid||0)
    const collected=r=>!r.noncash&&['Collection','Advance'].includes(r.kind)?r.amount:0
    const inflow=sum(period,r=>Math.max(0,cash(r))), outflow=sum(period,r=>Math.max(0,-cash(r)))
    const output=sum(kinds('Production'),r=>r.weight)
    const missing=sales.some(r=>r.cost===undefined), cost=net(sales,'cost')
    const groups=(list,fn)=>{
        const grouped=new Map()
        for(const row of list){
            const key=fn(row)
            if(!grouped.has(key))grouped.set(key,[])
            grouped.get(key).push(row)
        }
        return Array.from(grouped)
    }
    const tables=[]
    function add(title,head,data,ids=[]){tables.push({title,head:head.split('|'),data,ids})}
    let cards=[['Net sales',rupees(revenue)],['Sold · kg',grams/1000,'kg'],['Realised per kg',rate(revenue,grams)],['Net purchases',rupees(net(purchases,'net'))],
        ['Collected',rupees(sum(period,collected))],['Customer balance',rupees(outstanding)],['Expenses incl. labour',rupees(total(expenses))],['Labour',rupees(total(wages))]]
    if(view==='Overview'){
        add('Monthly comparison · ₹','Month|Net sales|Sold kg|₹/kg|Purchases|Collected|Expenses|Labour|Net cash',
            groups(period,r=>r.date.slice(0,7)).map(([m,a])=>{
                const s=a.filter(x=>sales.includes(x)), g=net(s,'weight'), n=net(s,'net')
                return [m,rupees(n),g/1000,rate(n,g),rupees(net(a.filter(x=>purchases.includes(x)),'net')),rupees(sum(a,collected)),rupees(total(a.filter(x=>expenses.includes(x)))),rupees(total(a.filter(x=>wages.includes(x)))),rupees(sum(a,cash))]
            }))
    }
    if(['Overview','Rate per kg','Sales','Purchases'].includes(view)){
        const buy=view==='Purchases', list=buy?purchases:sales
        if(buy) cards=[['Net purchases',rupees(net(list,'net'))],['Supplier payments',rupees(total(kinds('Supplier payment')))],['Supplier balance',rupees(sum(bills.filter(r=>['Purchase','Opening payable'].includes(r.kind)),balance))]]
        else if(view!=='Overview') cards=cards.slice(0,3)
        for(const [key,label] of [['item',buy?'Material':'Product'],['party',buy?'Supplier':'Customer']]){
            const data=groups(list,r=>r[key]).map(([name,a])=>{
                const weighted=a.filter(r=>r.weight!==undefined), g=net(weighted,'weight')
                const rates=weighted.filter(r=>!returned(r)).map(r=>rate(r.net,r.weight))
                return [name,g/1000,rupees(net(a,'net')),rate(net(weighted,'net'),g),rates.length?Math.min(...rates):'—',rates.length?Math.max(...rates):'—']
            }).sort((a,b)=>b[2]-a[2])
            add(label+' ranking · by net value',label+'|Net kg|Net ₹|Avg ₹/kg|Low ₹/kg|High ₹/kg',data)
        }
        if(view!=='Overview'){
            add(buy?'Purchase register':'Sales register','Date|Reference|Party|Item|Qty|Unit|₹/unit|Kg|Net ₹/kg|Discount ₹|Net ₹|GST ₹|Total ₹|Paid ₹|Due ₹|Status'+(buy?'|Received qty':''),
                list.map(r=>{
                    const s=sign(r), p=byId.get(r.link)||r
                    return [r.date,r.ref,r.party,r.item,s*r.qty/1000,r.unit,rupees(p.rate),r.weight?s*r.weight/1000:'—',rate(r.net,r.weight),rupees(s*r.discount),rupees(s*r.net),rupees(s*r.tax),rupees(s*r.amount),s>0?rupees(paid(r)):'—',s>0?rupees(balance(r)):'—',s>0?status(r):'Return',...(buy?[s>0?(r.received+sum(linked(r),x=>x.kind==='Receipt of goods'&&x.qty))/1000:'—']:[])]
                }),list)
            if(buy){
                const receipts=kinds('Receipt of goods')
                add('Additional deliveries','Date|Reference|Supplier|Item|Qty|Unit',receipts.map(r=>[r.date,r.ref,r.party,r.item,r.qty/1000,r.unit]),receipts)
            }
        }
    }
    if(['Collections','Cash flow','Payments'].includes(view)){
        const list=period.filter(r=>view==='Collections'?collected(r):view==='Payments'?cash(r)<0:cash(r))
        cards=[['Received',rupees(inflow)],['Paid out',rupees(outflow)],['Net cash movement',rupees(inflow-outflow)],['Customer balance',rupees(outstanding)]]
        if(view==='Collections')cards=[['Collected',rupees(sum(list,collected))],['Account receipts',rupees(total(list.filter(x=>x.accountReceipt)))],['Manual advances',rupees(total(kinds('Advance').filter(x=>!x.accountReceipt)))],['Customer balance',rupees(outstanding)]]
        add('By payment method','Mode|In ₹|Out ₹',groups(list,r=>r.mode).map(([mode,a])=>[mode,rupees(sum(a,r=>Math.max(0,cash(r)))),rupees(sum(a,r=>Math.max(0,-cash(r))))]))
        add('Cash transactions','Date|Type|Party|Reference|Mode|In ₹|Out ₹|Note',list.map(r=>[r.date,r.kind,r.party,r.ref,r.mode,rupees(Math.max(0,cash(r))),rupees(Math.max(0,-cash(r))),r.note]),list)
    }
    if(view==='GST summary'){
        const outputTax=net(sales,'tax'), purchaseTax=net(purchases,'tax')
        cards=[['Sales GST',rupees(outputTax)],['Purchase GST',rupees(purchaseTax)],
            ['Sales before GST',rupees(revenue)],['Purchases before GST',rupees(net(purchases,'net'))]]
        const lines=kinds('Sale','Purchase','Sale return','Purchase return')
        add('GST review · posted bills and returns · no filing submitted',
            'Date|Type|Party|Reference|Taxable ₹|GST ₹|Total ₹',
            lines.map(r=>[r.date,r.kind,r.party,r.ref, ...['net','tax','amount'].map(k=>rupees(sign(r)*r[k]))]),lines)
    }
    if(view==='Balances'){
        const open=[...bills,...advances,...active.filter(r=>r.kind==='Wage advance'&&filtered(r))].filter(balance)
        cards=[['Customer net due',rupees(outstanding)],['Unused advances',rupees(sum(advances,balance))],['Supplier due',rupees(sum(bills.filter(r=>['Purchase','Opening payable'].includes(r.kind)),balance))],['Unpaid costs',rupees(sum(bills.filter(r=>['Expense','Labour'].includes(r.kind)),balance))]]
        add('Outstanding as of '+to,'Party|Type|Reference|Due date|Overdue|Balance ₹',open.map(r=>{
            const days=(Date.parse(to)-Date.parse(r.due))/86400000
            return [r.party,r.kind,r.ref,r.due||'—',!r.due?'Credit':days<=0?'Current':days<=30?'1–30':days<=60?'31–60':days<=90?'61–90':'90+',rupees(balance(r))]
        }),open)
    }
    if(view==='Ledger'){
        cards=[]
        for(const [name,types] of [['Customers',['Sale','Sale return','Opening due','Collection','Advance']],['Suppliers',['Purchase','Purchase return','Opening payable','Supplier payment']]]){
            const list=active.filter(r=>types.includes(r.kind)&&filtered(r)).sort((a,b)=>a.date.localeCompare(b.date)||a.id-b.id)
            const delta=r=>(returned(r)||r.kind==='Advance'||cash(r)?-1:1)*r.amount+(r.refund||0)
            const data=[]
            for(const [person,a] of groups(list,r=>r.party)){
                let running=sum(a.filter(x=>x.date<from),delta)
                data.push([person,'','Opening balance','','',rupees(running)])
                for(const r of a.filter(x=>x.date>=from)){
                    running+=delta(r)
                    data.push([person,r.date,r.kind,r.ref,rupees(delta(r)),rupees(running)])
                }
            }
            add(name,'Party|Date|Type|Reference|Change ₹|Balance ₹',data)
        }
    }
    if(['Expenses','Labour'].includes(view)){
        const list=view==='Labour'?wages:expenses
        cards=[['Booked',rupees(total(list))],['Paid against entries',rupees(sum(list,paid))],['Pending',rupees(sum(list,balance))],['Labour per kg produced',rate(total(wages),output)]]
        add('Cost breakdown','Category|Booked ₹|Paid ₹|Pending ₹',groups(list,r=>r.category).map(([cat,a])=>[cat,rupees(total(a)),rupees(sum(a,paid)),rupees(sum(a,balance))]))
        add('Expense register','Date|Category|Payee|Ref|Amount ₹|Paid ₹|Due ₹|Note',list.map(r=>[r.date,r.category,r.party,r.ref,rupees(r.amount),rupees(paid(r)),rupees(balance(r)),r.note]),list)
        if(view==='Labour')add('Wage calculations','Worker|Qty|Basis|Rate ₹|Overtime ₹|Deductions ₹|Applied advance ₹|Net ₹',wages.map(r=>[r.party,r.qty/1000,r.unit,rupees(r.rate),rupees(r.overtime),rupees(r.deductions),rupees(sum(linked(r),x=>x.advance&&x.amount)),rupees(r.amount)]),wages)
    }
    if(view==='Profit & cost'){
        cards=[['Net sales',rupees(revenue)],['Direct cost',missing?'Incomplete':rupees(cost)],['Expenses',rupees(total(expenses))],['Operating profit',missing?'Incomplete':rupees(revenue-cost-total(expenses))]]
        add('Operating result · excluding GST','Line|₹',[['Net sales',rupees(revenue)],['Direct cost of goods sold',missing?'Missing costs':rupees(cost)],['Gross profit',missing?'—':rupees(revenue-cost)],...groups(expenses,r=>r.category).map(([cat,a])=>[cat,rupees(total(a))]),['Operating profit',missing?'—':rupees(revenue-cost-total(expenses))]])
        add('Unit economics','Metric|Value',[['Output kg',output/1000],['Labour ₹/kg produced',rate(total(wages),output)],['Direct cost ₹/kg sold',missing?'—':rate(cost,grams)],['Total cost incl. period expenses ₹/kg sold',missing?'—':rate(cost+total(expenses),grams)]])
        if(missing)add('Sales missing direct costs','Date|Reference|Party',sales.filter(r=>r.cost===undefined).map(r=>[r.date,r.ref,r.party]))
    }
    if(view==='History'){
        cards=[]
        const history=rows.filter(r=>r.date>=from&&r.date<=to&&filtered(r)).reverse()
        add('Posting history','ID|Date|Type|Reference|Party|Item|Qty|Amount ₹|Source|Note|Recorded UTC',history.map(r=>[r.id,r.date,voids.has(r.id)?r.kind+' · void':r.kind,r.ref||('#'+(r.link||r.id)),r.party||'',r.item||'',r.qty?r.qty/1000:r.weight?r.weight/1000:'',r.amount===undefined?'':rupees(r.amount),r.source||'',r.note,r.created]),history)
    }
    return {cards,tables,voids,active,balance,linked}
}
if(typeof module!=='undefined') module.exports=businessReport

if(typeof window!=='undefined') (()=>{
const esc=v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'","&#39;")
const fmt=v=>typeof v==='number'?v.toLocaleString('en-IN',{maximumFractionDigits:3}):esc(v)
const money=v=>typeof v==='number'?'₹'+v.toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2}):esc(v)
const iso=d=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')
const today=()=>iso(new Date())
const views=['Overview','Sales','Rate per kg','Purchases','Collections','Payments','Balances','Ledger','Expenses','Labour','Profit & cost','Cash flow','History','GST summary']
const links={'Collection':['Sale','Opening due'],'Supplier payment':['Purchase','Opening payable'],'Expense payment':['Expense'],'Wage payment':['Labour'],'Sale return':['Sale'],'Purchase return':['Purchase'],'Receipt of goods':['Purchase'],'Apply advance':['Sale','Opening due'],'Apply wage advance':['Labour']}
const kinds=['Sale','Purchase','Collection','Expense','Labour','Supplier payment','Expense payment','Wage payment','Advance','Apply advance','Wage advance','Apply wage advance','Sale return','Purchase return','Receipt of goods','Production','Opening due','Opening payable']
let rows=[],view='Overview',from='0001-01-01',to=today(),party='',product='',report,root,dialog
const option=(v,label,chosen)=>`<option value="${esc(v)}" ${v===chosen?'selected':''}>${esc(label)}</option>`
const opts=(a,v)=>a.map(x=>option(x,x,v)).join('')
const unique=a=>[...new Set(a.filter(Boolean))].sort()
const btn=(action,text,primary=false)=>`<button type="button" data-do="${action}" class="btn ${primary?'btn-primary':'btn-outline'}">${esc(text)}</button>`
const err=e=>window.showToast(esc(e.message),'danger')
async function api(path='',data,blob=false){
    const response=await fetch('/accounts'+path,{cache:'no-store',headers:{'X-Warehouse':'books','Content-Type':'application/json'},...(data?{method:'POST',body:JSON.stringify(data)}:{})})
    if(!response.ok) throw Error((await response.json().catch(()=>({}))).error||'Start the updated local Python server and open localhost.')
    return blob?response.blob():response.json()
}
function save(blob,name){
    const a=document.createElement('a')
    a.href=URL.createObjectURL(blob); a.download=name; a.click()
    setTimeout(()=>URL.revokeObjectURL(a.href),10000)
}
function draw(){
    report=businessReport(rows,view,from,to,party,product)
    const period=`${from==='0001-01-01'?'Beginning':from} to ${to}${party?' · '+party:''}${product?' · '+product:''}`
    const max=Math.max(1,...(report.tables[0]?.data||[]).map(r=>Number(r[1])||0))
    root.innerHTML=`
    <div class="bk-line"><div><small>BUSINESS REPORTS &nbsp; / &nbsp; INR</small><h1 class="page-title">${esc(view)}</h1></div>
    <div class="bk-line bk-ui">${btn('refresh','Refresh')}${btn('backup','Backup')}${btn('excel','Excel')}${btn('print','Print / PDF')}${btn('new','+ New entry',true)}</div></div>
    <nav class="bk-ui">${views.map((v,i)=>btn('view'+i,v,v===view)).join('')}</nav>
    <div class="bk-line bk-ui bk-tools">
    <select aria-label="Period" id="bk-range">${opts(['Period','Today','Yesterday','This week','This month','This year','All dates'])}</select>
    ${['from','to'].map((x,i)=>`<label>${i?'To':'From'} <input type="date" id="bk-${x}" max="${today()}" value="${i?to:from==='0001-01-01'?'':from}"></label>`).join('')}
    ${!['Overview','Profit & cost'].includes(view)?`<div class="bill-find"><input id="bk-party" aria-label="Party" value="${esc(party)}" placeholder="Search parties"></div>`:''}
    ${['Sales','Rate per kg','Purchases'].includes(view)?`<select id="bk-product" aria-label="Product">${option('','All products',product)+opts(unique(rows.map(r=>r.item)),product)}</select>`:''}
    ${btn('reset','Clear')}</div>
    <p>${esc(period)} · Net values exclude GST. Balances and settlement status include activity through the end date.</p>
    <div class="bk-cards">${report.cards.map(([k,v,u])=>`<article>${esc(k)}<strong>${u?fmt(v):money(v)}</strong></article>`).join('')}</div>
    <div class="bk-line bk-ui">${kinds.slice(0,5).map(k=>btn('add'+k,'+ '+k)).join('')}${btn('review','Review warehouse entries')}</div>
    <p class="bk-ui">Only posted entries count. Review and confirm existing records before including them. Financial entries leave warehouse stock unchanged.</p>
    ${report.tables.map(t=>`<section><h2>${esc(t.title)} <small>${t.data.length}</small></h2>
    ${t.data.length?`<div class="bk-scroll"><table><thead><tr>${t.head.map(h=>`<th>${esc(h)}</th>`).join('')}${t.ids.length?'<th class="bk-ui">Details</th>':''}</tr></thead><tbody>
    ${t.data.map((a,i)=>`<tr>${a.map((v,j)=>`<td>${fmt(v)}${view==='Overview'&&t===report.tables[0]&&j===1?`<div class="bk-bar" style="width:${Math.max(0,100*v/max)}%"></div>`:''}</td>`).join('')}${t.ids[i]?`<td class="bk-ui">${btn('detail'+t.ids[i].id,'#'+t.ids[i].id)}</td>`:''}</tr>`).join('')}
    </tbody></table></div>`:'<p>No matching entries.</p>'}</section>`).join('')}
    <dialog></dialog>`
    dialog=root.querySelector('dialog')
    const filter=root.querySelector('#bk-party')
    if(filter)billing.search(filter,view==='Purchases'?billing.suppliers():['Sales','Rate per kg','Collections'].includes(view)?billing.customers():unique([...billing.customers(),...billing.suppliers(),...rows.map(x=>x.party)]),n=>{party=n;draw()})
}
function modal(title,body){
    dialog.innerHTML=`<div class="bk-line"><h2>${esc(title)}</h2>${btn('close','Close')}</div>${body}`
    if(!dialog.open)dialog.showModal()
}
function choices(){
    const data=[]
    function take(a,k,prefix,label,fields){
        a.forEach(x=>data.push({k,label:label(x),values:{source:prefix+' '+x.id,ref:x.id,...fields(x)}}))
    }
    take(DataManager.getDispatchOrders(),'Sale','SO',x=>x.customer,x=>({party:x.customer}))
    take(DataManager.getPurchaseOrders(),'Purchase','PO',x=>x.supplier+' · estimate '+(x.value||x.total||''),x=>({party:x.supplier}))
    take(DataManager.getReceiving(),'Receipt of goods','GRN',x=>x.supplier,x=>({note:x.id}))
    take(DataManager.getExpenses().filter(x=>x.status==='Approved'),'Expense','EXP',x=>x.category+' · '+x.description,x=>({amount:x.amount,category:x.category,note:x.description}))
    take(DataManager.getAttendance().filter(x=>Number(x.hours)>0),'Labour','ATT',x=>x.worker+' · '+x.hours+' hours',x=>({party:x.worker,qty:x.hours,rate:DataManager.getWorkers().find(w=>w.name===x.worker)?.hourlyRate,unit:'Hour'}))
    for(const x of data) if(x.k==='Expense'&&/wage|labou?r|salary/i.test(x.values.category)){
        x.k='Labour';Object.assign(x.values,{qty:1,unit:'Day',rate:x.values.amount})
    }
    return data.filter(x=>!report.active.some(r=>r.source===x.values.source)&&!rows.some(r=>r.source===x.values.source&&!report.voids.has(r.id)))
}
function review(payroll=false){
    const a=choices()
    if(payroll&&!a.some(x=>x.k==='Labour'))return form('Labour')
    const entries=a.map((x,i)=>({ ...x,i })).filter(x=>!payroll||x.k==='Labour')
    modal('Review warehouse entries',`<p>Includes sample data. Choose only verified records. Supply the actual date, quantities and price. For payroll choose either attendance or an existing wage expense for the same work.</p>${entries.map(x=>`<div class="bk-line bk-review"><span>${esc(x.values.source)} · ${esc(x.label)}</span>${btn('use'+x.i,x.k)}</div>`).join('')||'No unposted records.'}`)
}
function form(kind,defaults={}){
    if(!defaults.source&&['Purchase','Sale'].includes(kind))return billing.go(kind)
    const val=(k,v='')=>esc(defaults[k]??v)
    const input=(name,title,type='text',required=true,extra='',value='')=>`<label>${title}<input name="${name}" type="${type}" ${required?'required':''} ${extra} value="${val(name,value)}"></label>`
    const num=(name,title,req=true,step='0.01')=>input(name,title,'number',req,`min="0" step="${step}"`)
    const select=(name,title,options)=>`<label>${title}<select required name="${name}">${options}</select></label>`
    const list=(key,values)=>`<datalist id="bk-${key}">${opts(unique(values))}</datalist>`
    const date=input('date','Posting date','date',true,`max="${today()}"`,defaults.source?'':today())
    const parties=[...DataManager.getCustomers().map(c=>c.name),...DataManager.getWorkers().map(w=>w.name),...DataManager.getPurchaseOrders().map(o=>o.supplier),...rows.map(r=>r.party)]
    const items=[...DataManager.getProducts().map(p=>p.name),...rows.map(r=>r.item)]
    const info=businessReport(rows,'History','0001-01-01',today())
    function bills(key,title,types){
        return select(key,title,option('','Select…')+info.active.filter(x=>types.includes(x.kind)&&(info.balance(x)>0||kind==='Receipt of goods'||kind.endsWith('return'))).map(x=>option(String(x.id),`#${x.id} · ${x.party} · ${x.ref} · ${x.item||''} · ₹${info.balance(x)/100} open`,String(defaults[key]))).join(''))
    }
    const sale=kind==='Sale', buy=kind==='Purchase', wage=kind==='Labour', expense=kind==='Expense'
    const qty=num('qty','Quantity',true,'0.001')
    let body=date
    if(kind==='Void')body+=`<input type="hidden" name="link" value="${val('link')}">`
    else if(links[kind]){
        body+=bills('link','Linked entry',links[kind])
        if(kind.startsWith('Apply'))body+=bills('advance','Available advance',[kind==='Apply advance'?'Advance':'Wage advance'])
        body+=kind.endsWith('return')||kind==='Receipt of goods'?qty:num('amount','Amount ₹')
        if(kind.endsWith('return'))body+=num('refund','Refund paid or received ₹ (if settled)',false)
    }else{
        if(kind!=='Production'){
            body+=input('party',wage?'Worker':'Party / payee','text',true,'list="bk-names"')+list('names',parties)+input('ref','Unique reference / invoice line')
            if(!kind.includes('advance')&&kind!=='Advance')body+=input('due','Due date (optional)','date',false)
        }
        if(sale||buy||kind==='Production')body+=input('item','Product / material','text',true,'list="bk-items"')+list('items',items)
        if(sale||buy||wage){
            body+=qty+select('unit','Unit',opts(wage?['Day','Hour','Month','kg']:buy?['kg','Pack','Piece','L']:['kg','Pack'],defaults.unit))+num('rate','Rate per unit ₹')
            if(wage)body+=num('overtime','Overtime ₹',false)+num('deductions','Deductions excl. advances ₹',false)
            else body+=num('grams','Grams per pack',false,'1')+num('discount','Total discount ₹',false)+num('gst','GST %',false)+(buy?num('received','Received quantity',false,'0.001'):num('cost','Total direct cost ₹ (for profit)',false))
        }else if(kind==='Production')body+=num('qty','Output kg',true,'0.001')
        else{
            if(expense)body+=input('category','Category','text',true,'list="bk-cat"')+list('cat',['Rent','Fuel & transport','Packaging','Maintenance','Utilities','Production','Office','Other',...rows.map(x=>x.category)])
            body+=num('amount','Amount ₹')
        }
        if(expense||wage)body+=num('paid','Paid now ₹',false)
    }
    if(['Collection','Advance','Wage advance','Expense','Labour'].includes(kind)||kind.endsWith('payment')||kind.endsWith('return'))body+=select('mode','Payment mode',opts(['Cash','UPI','Bank','Cheque']))
    body+=input('note',kind==='Void'?'Reason for reversal':'Notes / payment reference','text',kind==='Void')
    if(kind!=='Void')body+='<label>Bill or receipt · up to 2 MB<input name="attachment" type="file" accept=".jpg,.jpeg,.pdf,.png"></label>'
    const hint=sale?'Post completed sales only. Enter the rate before GST. Direct cost excludes items already posted in Expenses or Labour. Record the collection separately.':buy?'Post billed purchases only. Use Receipt of goods for later deliveries. Record payment separately.':wage?'Enter standard hours or days and any extra overtime pay. Apply wage advances separately.':expense?'Post wages and salaries through Labour. Avoid repeating purchase costs.':kind==='Void'?'Reverses this entry in all reports. History retains the original.':''
    modal(defaults.source?'Confirm '+defaults.source:'Post entry',`<form><div class="bk-fields">${defaults.source||kind==='Void'?`<input type="hidden" name="kind" value="${esc(kind)}"><strong>${esc(kind)}</strong>`:select('kind','Entry type',opts(kinds,kind))}${body}</div><p>${hint}</p><strong id="bk-preview"></strong><p role="alert"></p><button class="btn btn-primary">Post ${esc(kind)}</button></form>`)
    const f=dialog.querySelector('form')
    if(f.elements.party&&['Sale','Advance','Opening due','Purchase','Opening payable'].includes(kind)){
        f.elements.party.removeAttribute('list')
        billing.search(f.elements.party,['Purchase','Opening payable'].includes(kind)?billing.suppliers():billing.customers())
    }
    if(links[kind]){
        const menu=f.elements.link
        const search=document.createElement('input')
        search.placeholder='Search name or bill'
        menu.before(search)
        const options=Array.from(menu.options).slice(1)
        const setOptions=items=>{
            menu.replaceChildren(menu.options[0],...items)
            search.nextElementSibling?.classList.contains('bill-options')&&search.nextElementSibling.remove()
            billing.search(search,items.map(o=>o.textContent),n=>{menu.value=items.find(o=>o.textContent===n)?.value||''})
        }
        setOptions(options)
        search.addEventListener('input',()=>{menu.value=''})
        menu.addEventListener('change',()=>{search.value=''})
        if(links[kind].includes('Sale')||links[kind].includes('Purchase')){
            const customer=links[kind].includes('Sale')
            const filter=document.createElement('input')
            filter.placeholder=customer?'Filter by customer':'Filter by supplier'
            search.before(filter)
            billing.search(filter,customer?billing.customers():billing.suppliers(),n=>{
                menu.value='';search.value=''
                const items=options.filter(o=>!n||rows[+o.value-1].party===n)
                setOptions(items)
                menu.options[0].textContent=items.length?'Select…':'No eligible bills'
            })
        }
    }
    f.elements.kind.onchange=()=>form(f.elements.kind.value)
    function preview(){
        const d=Object.fromEntries(new FormData(f))
        if(!d.rate&&!(sale||buy||wage))return
        if(f.elements.grams){
            f.elements.grams.parentElement.hidden=d.unit!=='Pack'
            f.elements.grams.required=d.unit==='Pack'
        }
        const net=Math.round(d.rate*d.qty*100)/100-(+d.discount||0)+(+d.overtime||0)-(+d.deductions||0)
        const kg=d.unit==='Pack'?d.qty*d.grams/1000:d.unit==='kg'?+d.qty:0
        dialog.querySelector('#bk-preview').textContent='Total '+money(net*(1+(+d.gst||0)/100))+(kg&&!wage?' · '+fmt(kg)+' kg · '+money(net/kg)+'/kg net':'')
    }
    preview(); f.oninput=preview
    f.onsubmit=async e=>{
        e.preventDefault()
        const submit=f.querySelector('button')
        submit.disabled=true
        try{
            const data=Object.fromEntries(new FormData(f)), file=data.attachment
            delete data.attachment
            if(file?.size){
                if(file.size>2000000)throw Error('Maximum file size is 2 MB')
                data.file=await new Promise((resolve,reject)=>{
                    const reader=new FileReader()
                    reader.onload=()=>resolve(reader.result.split(',')[1]); reader.onerror=reject; reader.readAsDataURL(file)
                })
            }
            rows=await api('',{...data,source:defaults.source||'',revision:rows.length})
            dialog.close()
            party=product='';from='0001-01-01';to=today()
            view=sale?'Sales':buy?'Purchases':wage?'Labour':expense?'Expenses':kind==='Collection'?'Collections':'History'
            draw();window.showToast('Posted entry #'+rows.length,'success')
        }catch(error){f.querySelector('[role=alert]').textContent=error.message;submit.disabled=false}
    }
}

function detail(id){
    const x=rows.find(r=>r.id===id)
    const scaled=['discount','amount','net','tax','rate','cost','overtime','deductions','paid','refund']
    const voided=report.voids.has(id)
    modal((voided?'Reversed · ':'')+x.kind+' #'+id,`<dl>${Object.entries(x).filter(([k,v])=>v!==''&&k!=='file').map(([k,v])=>`<dt>${esc(k)}</dt><dd>${scaled.includes(k)?money(v/100):['qty','weight','received'].includes(k)?fmt(v/1000)+(k==='weight'?' kg':''):esc(v)}</dd>`).join('')}</dl>
    <div class="bk-line bk-ui">${btn('print','Print receipt / PDF')}${!voided&&['Sale','Purchase','Expense','Labour'].includes(x.kind)?btn('proof'+id,'Bill proof'):''}${x.file?btn('file'+id,'Download bill'):''}${!voided&&x.kind!=='Void'?btn('void'+id,'Reverse'):''}
    ${!voided?Object.entries(links).filter(([k,types])=>types.includes(x.kind)).map(([k])=>btn('link'+id+'|'+k,k)).join(''):''}</div>`)
}
async function refresh(){
    const target=root
    try{
        const data=await api('/bills')
        billing.names(data)
        const result=data.rows
        if(target!==root||!root.isConnected)return
        rows=result;draw()
    }catch(e){
        target.innerHTML='<h1>Business Reports</h1><p>Cannot connect to the local accounts database. Start the updated server.py and open this app at http://localhost:3000.</p>'+btn('refresh','Retry')
    }
}
function reset(){
    from='0001-01-01'; to=today(); product=party=''
}
function change(e){
    const id=e.target.id, v=e.target.value
    if(!id.startsWith('bk-')||!root.contains(e.target)||dialog.contains(e.target))return
    if(id==='bk-party')return
    if(id==='bk-product')product=v
    if(id==='bk-from')from=v||'0001-01-01'
    if(id==='bk-to')to=v||today()
    if(id==='bk-range'){
        const d=new Date()
        to=today()
        if(v==='Yesterday'){d.setDate(d.getDate()-1);to=iso(d)}
        if(v==='This week')d.setDate(d.getDate()-(d.getDay()+6)%7)
        if(v==='This month')d.setDate(1)
        if(v==='This year')d.setMonth(0,1)
        from=v==='All dates'?'0001-01-01':iso(d)
    }
    if(from>to){if(id==='bk-from')to=from;else from=to}
    draw()
}
async function click(a){
    if(a.startsWith('proof'))billing.go('open:'+billing.owner(rows[+a.slice(5)-1]))
    if(a==='close')dialog.close()
    if(a==='refresh')await refresh()
    if(a==='reset'){reset();draw()}
    if(a==='print')window.print()
    if(a==='backup')save(await api('/backup',null,true),'business-records-'+today()+'.sqlite3')
    if(a==='excel'){
        const data=[[view,from==='0001-01-01'?'Beginning':from,to,party,product],...report.cards.map(c=>c.slice(0,2)),...report.tables.flatMap(t=>[[],[t.title],t.head,...t.data])]
        save(await api('/excel',{rows:data},true),view+'-'+to+'.xlsx')
    }
    if(a==='review')review()
    if(a.startsWith('use')){
        const x=choices()[Number(a.slice(3))]
        form(x.k,x.values)
    }
    if(a.startsWith('view')){view=views[Number(a.slice(4))];party=product='';draw()}
    if(a.startsWith('detail'))detail(+a.slice(6))
    if(a.startsWith('void'))form('Void',{link:a.slice(4)})
    if(a.startsWith('link')){
        const [link,k]=a.slice(4).split('|')
        form(k,{link})
    }
    if(a.startsWith('file')){
        const id=+a.slice(4)
        save(await api('/file/'+id,null,true),'bill-'+id+'.'+rows[id-1].file)
    }
    if(a.startsWith('add'))form(a.slice(3))
    if(a==='new')form(({Purchases:'Purchase',Collections:'Collection',Labour:'Labour',Expenses:'Expense',Payments:'Supplier payment'})[view]||'Sale')
}
window.renderBusiness=()=>'<div id="books">Loading business records…</div>'
let payroll=false,requestedParty='',requestedLine=0
window.initBusiness=()=>{
    root=document.getElementById('books')
    root.onclick=e=>{const a=e.target.closest('[data-do]')?.dataset.do;if(a)click(a).catch(err)}
    root.onchange=change
    reset();party=requestedParty;requestedParty='';refresh().then(()=>{
        if(requestedLine&&root.querySelector('dialog'))detail(requestedLine)
        requestedLine=0
        if(payroll&&root.isConnected&&root.querySelector('dialog'))review(true)
        payroll=false
    })
}
window.showGSTManager=()=>{view='GST summary';location.hash='business'}
window.showAgingReports=()=>{view='Balances';location.hash='business'}
window.processPayroll=()=>{view='Labour';payroll=true;location.hash='business'}
window.exportPayroll=async()=>{
    try{
        const wages=businessReport(await api(),'Labour','0001-01-01',today())
        const data=wages.tables.flatMap(t=>[[t.title],t.head,...t.data,[]])
        save(await api('/excel',{rows:data},true),'Payroll-'+today()+'.xlsx')
    }catch(e){err(e)}
}
const refreshCustomers=window.refreshCustomers
window.refreshCustomers=async()=>{
    refreshCustomers()
    const orders=DataManager.getDispatchOrders()
    const cells=document.querySelectorAll('[data-order-index]')
    try{
        const summary=businessReport(await api(),'Overview','0001-01-01',today())
        for(const cell of cells){
            const order=orders[cell.dataset.orderIndex]
            const sale=summary.active.find(x=>x.kind==='Sale'&&x.source==='SO '+order.id)
            if(sale)cell.textContent=money(sale.amount/100)
        }
    }catch{cells.forEach(cell=>cell.textContent='Unavailable')}
}
async function summaryStrip(){
    const target=document.querySelector('.bk-live')
    if(!target)return
    try{
        const summary=businessReport(await api(),'Overview','0001-01-01',today())
        target.innerHTML='<b>Posted totals · all dates</b>'+summary.cards.map(([title,value,unit])=>
            `<span>${esc(title)} <strong>${unit?fmt(value):money(value)}</strong></span>`).join('')
    }catch{target.textContent='Posted totals unavailable. Open Business Reports for connection details.'}
}
const modules={Reports:'Overview',Dashboard:'Overview',Dispatch:'Sales',Purchase:'Purchases',Customers:'Collections',Finance:'Cash flow',Expenses:'Expenses',HR:'Labour',Receiving:'Purchases',Returns:'Sales',Production:'Profit & cost'}
for(const [name,page] of Object.entries(modules)){
    const render=window['render'+name]
    if(!render)continue
    window['render'+name]=(...args)=>{
        const live=['Dashboard','Finance','Reports'].includes(name)
        if(live)setTimeout(summaryStrip,0)
        return `<div class="bk-shortcut"><a href="#business" data-books="${esc(page)}">Business Reports · ${esc(page)} →</a>${live?'<div class="bk-live">Reading posted totals…</div>':''}<small>Warehouse panels below may include sample data.</small></div>`+render(...args)
    }
}
document.addEventListener('click',e=>{
    const link=e.target.closest('[data-books]')
    if(link)view=link.dataset.books
})
const billing=window.installBilling({api,esc,money,today,save,
    reportPage:(page,name)=>{view=page;requestedParty=name;location.hash='business'},
    linkedEntry:id=>{view='History';requestedLine=id;location.hash='business'}
})
})()
