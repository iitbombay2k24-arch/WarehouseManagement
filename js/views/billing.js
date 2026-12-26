window.installBilling=function({api,esc,money,today,save,reportPage,linkedEntry}){
let state,root,next='',page='Today',selected='',filterDate='',db,groups,customerNames=[],supplierNames=[]
const norm=s=>s.toLowerCase().replace(/\s/g,'')
const owner=r=>r.bill||'r'+r.id
const sum=(list,f)=>list.reduce((n,x)=>n+f(x),0)
const total=list=>sum(list,x=>x.amount)
const cash=n=>money(n/100)
const el=id=>document.getElementById(id)
const btn=(code,label,primary=false)=>`<button type="button" class="btn ${primary?'btn-primary':'btn-outline'}" data-bill="${esc(code)}">${esc(label)}</button>`
const opts=(values,v)=>values.map(x=>`<option ${x===v?'selected':''}>${esc(x)}</option>`).join('')
const input=(key,label,value='',type='text',extra='')=>`<label>${label}<input name="${key}" type="${type}" value="${esc(value)}" ${extra}></label>`
const distinct=a=>Array.from(new Map(a.filter(Boolean).map(n=>[norm(n),n])).values())
const warning=e=>{const box=el('bill-error');if(box){box.textContent=e.message;box.scrollIntoView({block:'nearest'})}else window.showToast(esc(e.message),'danger')}
function names(data){
 const recent=data.rows.filter(x=>x.kind==='Sale').reverse().map(x=>x.party)
 customerNames=distinct([...recent,...data.customers.map(c=>c.name),...DataManager.getCustomers().map(x=>x.name)])
 supplierNames=distinct([...data.rows.filter(x=>x.kind==='Purchase').reverse().map(x=>x.party),...DataManager.getPurchaseOrders().map(x=>x.supplier)])
}
function search(field,values,choose){
 const list=document.createElement('div')
 list.className='bill-options';list.hidden=true;list.setAttribute('role','listbox')
 field.autocomplete='off';field.setAttribute('role','combobox');field.after(list)
 let index=-1,items=[]
 function hide(){list.hidden=true;field.setAttribute('aria-expanded','false')}
 function pick(n){field.value=n;hide();choose?.(n)}
 function display(all){
  const tokens=field.value.trim().toLowerCase().split(/\s+/)
  items=values.filter(v=>all||tokens.every(t=>norm(v).includes(t)))
  index=-1;list.replaceChildren()
  items.forEach(n=>{
   const b=document.createElement('button');b.type='button';b.textContent=n;b.setAttribute('role','option')
   b.onmousedown=e=>e.preventDefault();b.onclick=()=>pick(n);list.append(b)
  })
  if(!items.length)list.textContent='No match'
  list.hidden=false;field.setAttribute('aria-expanded','true')
 }
 field.onfocus=()=>{field.select();display(true)}
 field.oninput=()=>{display(false);if(!field.value)choose?.('')}
 field.onblur=()=>setTimeout(hide,170)
 field.onkeydown=e=>{
  if(e.key==='Escape')hide()
  if(e.key==='Enter'&&!list.hidden){e.preventDefault();if(items.length)pick(items[Math.max(0,index)])}
  if(['ArrowDown','ArrowUp'].includes(e.key)&&items.length){
   e.preventDefault();index=(index+(e.key==='ArrowUp'?-1:1)+items.length)%items.length
   Array.from(list.children).forEach((b,i)=>b.setAttribute('aria-selected',String(i===index)))
   list.children[index].scrollIntoView({block:'nearest'})
  }
 }
}
const proofs=id=>state.proofs.filter(x=>x.owner===id)
const docs=(id,list=[])=>[...proofs(id),...list.filter(x=>x.file).map(x=>({legacy:true,id:x.id,ext:x.file,current:!proofs(id).length}))]
async function load(){
 state=await api('/bills');names(state)
 db=businessReport(state.rows,'Overview','0001-01-01',today())
 groups=new Map()
 for(const x of db.active.filter(x=>['Sale','Purchase','Labour','Expense'].includes(x.kind))){
  if(!groups.has(owner(x)))groups.set(owner(x),[])
  groups.get(owner(x)).push(x)
 }
}
async function commit(payload){
 await api('/bills',{...payload,revision:state.rows.length,version:state.version})
 await load()
}
const tabs=['Today','All bills','Purchases','Sales','Missing proof','Drafts','Customers','Stock movements']
const head=title=>`<div class="bk-line"><h1 class="page-title">${esc(title)}</h1><div class="bk-line">${btn('Purchase','+ Purchase bill',true)}${btn('Sale','+ Sales bill',true)}</div></div>
<nav>${tabs.map(t=>btn('tab:'+t,t,t===page)).join('')}</nav>`
const table=(headers,rows)=>rows.length?`<div class="bk-scroll"><table><thead><tr>${headers.split('|').map(h=>`<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.map(r=>`<tr>${r.map(c=>`<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`:'<p>No matching records.</p>'
const cards=values=>`<div class="bk-cards">${values.map(([k,v])=>`<article>${esc(k)}<strong>${v}</strong></article>`).join('')}</div>`
function movement(data){
 const totals=new Map()
 for(const x of data.active){
  const source=x.kind.endsWith('return')?data.active.find(y=>y.id===x.link):x
  if(!source?.stock)continue
  const label=x.item+' · '+(x.weight?'kg':x.unit)
  const qty=(x.weight||x.qty)*(source.kind==='Purchase'?1:-1)*(source===x?1:-1)
  totals.set(label,(totals.get(label)||0)+qty)
 }
 return table('Stock item|Net change',Array.from(totals,([k,v])=>[esc(k),v/1000]))
}
function draw(){
 resetMedia('')
 let body=''
 if(page==='Today'){
  const d=businessReport(state.rows,'Overview',today(),today())
  body=cards(d.cards.map(([k,v,u])=>[k,u?v:money(v)]))+'<p>Today · '+today()+' · Sales and purchases exclude GST. Bill totals below include GST.</p>'
 }
 if(page==='Stock movements')body='<p>Net change from opted-in bills and returns. Opening stock is excluded.</p>'+movement(db)
 else if(page==='Drafts')body=table('Date|Type|Party|Bill|Action',Object.entries(state.drafts).map(([k,d])=>[esc(d.date),esc(d.kind),esc(d.party),esc(d.ref),btn('draft:'+k,'Resume')]))
 else body+=`<div class="bk-line"><div class="bill-find"><input id="bill-filter" placeholder="${page==='Purchases'?'Find supplier':'Search by name or location'}" value="${esc(selected)}"></div>${btn('clear','Clear')}${btn('customer','+ Customer')}${btn('ledger','Ledger')}${btn('balances','Outstanding')}</div><div id="bill-list"></div>`
 root.innerHTML=head(page==='Today'?'Daily bills':page)+body+'<dialog></dialog>'
 if(!el('bill-filter'))return
 if(['Sales','Purchases','All bills'].includes(page)){
  const filters=el('bill-filter').parentElement.parentElement
  filters.insertAdjacentHTML('beforeend',input('day','Bill date ',filterDate,'date','id="bill-day"')+btn('today','Today only'))
  el('bill-day').onchange=e=>{filterDate=e.target.value;register()}
 }
 const choices=['Customers','Sales'].includes(page)?customerNames:page==='Purchases'?supplierNames:distinct([...customerNames,...supplierNames,...db.active.map(x=>x.party)])
 search(el('bill-filter'),choices,n=>{selected=n;register()})
 register()
}
function register(){
 const target=el('bill-list')
 let html=''
 if(page==='Customers'){
  if(!selected){
   target.innerHTML=`<section><h2>${customerNames.length} customers</h2><div class="bk-line">${customerNames.map(n=>btn('profile:'+n,n)).join('')}</div></section>`
   return
  }
  const profile=state.customers.find(c=>c.name===selected)
  const stats=businessReport(state.rows,'Overview','0001-01-01',today(),selected)
  const last=stats.active.filter(x=>x.party===selected).map(x=>x.date).sort().pop()
  html=`<section><h2>${esc(selected)}</h2><p>${esc(profile?.phone)} ${esc(profile?.address)} · Last activity ${last||'—'}</p>${btn('edit','Edit contact')} ${btn('report','Sales history')} ${btn('collections','Collections')}
  ${cards([0,1,2,4,5].map(i=>{const [k,v,u]=stats.cards[i];return [k,u?v:money(v)]}))}
  ${table(stats.tables[1].head.join('|'),stats.tables[1].data.map(r=>r.map(esc)))}</section>`
 }
 const bills=[]
 for(const [id,list] of Array.from(groups).reverse()){
  const r=list[0],proof=docs(id,list).some(p=>p.current)
  if(el('bill-day')&&filterDate&&r.date!==filterDate)continue
  if((page==='Today'&&r.date!==today())||(page==='Missing proof'&&proof)||(selected&&r.party!==selected))continue
  if((page==='Sales'||page==='Customers')&&r.kind!=='Sale'||page==='Purchases'&&r.kind!=='Purchase')continue
  bills.push([r.date,esc(r.kind),esc(r.ref),esc(r.party),list.length,cash(total(list)),cash(sum(list,db.balance)),btn('open:'+id,proof?'View bill':'Add proof')])
 }
 target.innerHTML=html+`<section><h2>${bills.length} bills · ${bills.filter(r=>r[7].includes('Add proof')).length} missing proof</h2>${table('Date|Type|Bill|Party|Items|Total|Due|Proof',bills)}</section>`
}
function contact(edit,field){
 const dialog=root.querySelector('dialog'),name=edit?selected:field?.value||''
 const customer=state.customers.find(c=>c.name===name)
 dialog.innerHTML=`<h2>${edit?'Edit customer':'Add customer'}</h2><form><div class="bk-fields">${input('name','Name',name,'text',edit?'readonly':'required')}${input('phone','Mobile',customer?.phone,'tel')}${input('address','Address',customer?.address)}</div><p role="alert"></p><button class="btn btn-primary">Save customer</button> ${btn('cancel','Cancel')}</form>`
 dialog.showModal()
 dialog.querySelector('form').onsubmit=async e=>{
  e.preventDefault();const data=Object.fromEntries(new FormData(e.target))
  try{
   await commit({action:'customer',edit:edit?name:'',...data});dialog.close()
   const saved=data.name.trim().replace(/\s+/g,' ')
   if(field){field.value=saved;field.nextElementSibling.remove();search(field,customerNames)}
   else{page='Customers';selected=saved;draw()}
  }catch(error){dialog.querySelector('p').textContent=error.message}
 }
}

let uploads=[],currentId,urls=[],pending=0
function resetMedia(id){
 urls.forEach(url=>URL.revokeObjectURL(url));urls=[];uploads=[];currentId=id
}
function url(blob){const u=URL.createObjectURL(blob);urls.push(u);return u}
function media(){
 return `<section><h2>Bill proof</h2><p>Add a clear photo or PDF to post. Save a draft if the bill is not available yet.</p>
 <div class="bk-line"><label class="btn btn-outline">Take photo<input hidden type="file" accept="image/*" capture="environment" id="camera"></label>
 <label class="btn btn-outline">Upload photos / PDF<input hidden type="file" accept="image/jpeg,image/png,application/pdf" multiple id="photos"></label>
 <label><input type="checkbox" id="replace"> Replace previous proof and keep history</label></div>
 <div id="thumbnails"></div><div id="existing"></div></section>`
}
function thumbnails(){
 el('thumbnails').innerHTML=uploads.map((x,i)=>`<div class="bk-line">${x.image?`<img src="${x.small}" width="90" alt="Bill photo">`:'PDF'}${esc(x.file.name)}${btn('preview:'+i,'Preview')}${x.image&&el('lines')?btn('scan:'+i,'Scan photo'):''}${btn('remove:'+i,'Remove')}</div>`).join('')
}
async function compressed(file){
 const bitmap=await createImageBitmap(file)
 const c=document.createElement('canvas')
 const scale=Math.min(1,2400/Math.max(bitmap.width,bitmap.height))
 c.width=Math.max(1,Math.round(bitmap.width*scale));c.height=Math.max(1,Math.round(bitmap.height*scale))
 const ctx=c.getContext('2d')
 ctx.fillStyle='white';ctx.fillRect(0,0,c.width,c.height);ctx.drawImage(bitmap,0,0,c.width,c.height)
 bitmap.close()
 return new Promise(resolve=>c.toBlob(resolve,'image/jpeg',0.89))
}
async function scan(index){
 const dialog=root.querySelector('dialog')
 dialog.innerHTML='<p>Reading photo with Windows OCR…</p>'
 dialog.showModal()
 try{
  const {text}=await api('/scan',{image:await read(uploads[index].scan)})
  const ref=text.match(/(?:invoice|bill)\s*(?:no\.?|number|#)\s*[:#-]?\s*([A-Z0-9/-]+)/i)?.[1]
  const date=text.match(/\b(\d{1,2})[./-](\d{1,2})[./-](20\d\d)\b/)
  const party=(kind==='Sale'?customerNames:supplierNames).find(n=>norm(text).includes(norm(n)))
  const lines=[]
  for(const row of text.split(/\r?\n/)){
   const m=row.trim().match(/^([a-z][a-z .-]*?)\s+(\d+(?:\.\d+)?)\s*(kg|pack|box|g|l|piece)?\s+(?:x\s*)?(\d+(?:\.\d+)?)(?:\s+[\d.,]+)?$/i)
   if(!m||/total|discount|gst|bill|invoice|tax/i.test(m[1]))continue
   const unit=['kg','Pack','Box','g','L','Piece'].find(x=>x.toLowerCase()===m[3]?.toLowerCase())||'kg'
   lines.push({item:m[1],qty:m[2],unit,rate:m[4]})
  }
  const hints={ref,party,date:date&&date[3]+'-'+date[2].padStart(2,'0')+'-'+date[1].padStart(2,'0')}
  dialog.innerHTML=`<h2>Review scan</h2><p>Check the original before saving. Only blank fields will be filled. Verify every quantity, unit and price.</p>
  <pre style="white-space:pre-wrap">${esc(text||'No text found')}</pre><p>${esc(Object.values(hints).filter(Boolean).join(' · '))}</p>
  ${lines.map(x=>`<p>${esc(x.item)} · ${x.qty} ${x.unit} × ₹${x.rate}</p>`).join('')}
  <button type="button" class="btn btn-primary" id="apply-scan">Use suggestions</button> ${btn('cancel','Close')}`
  el('apply-scan').onclick=()=>{
   for(const [k,value] of Object.entries(hints)){
    const field=el('bill-meta').querySelector('[name="'+k+'"]')
    if(value&&!field.value)field.value=value
   }
   if(lines.length&&Array.from(root.querySelectorAll('.bill-item input')).every(f=>!f.value)){
    el('lines').replaceChildren();lines.forEach(line)
   }
   dialog.close()
  }
 }catch(e){dialog.close();throw e}
}
function read(blob){
 return new Promise((resolve,reject)=>{
  const reader=new FileReader()
  reader.onload=()=>resolve(reader.result.split(',')[1]);reader.onerror=()=>reject(Error('Could not read file'))
  reader.readAsDataURL(blob)
 })
}
async function files(){
 if(pending)throw Error('Please wait for the photos to finish loading')
 if(sum(uploads,x=>x.file.size)>35000000)throw Error('Upload up to 35 MB at a time')
 return {files:await Promise.all(uploads.map(x=>read(x.file))),replace:el('replace').checked}
}
function bindMedia(list=[]){
 const id=currentId
 el('existing').innerHTML=docs(id,list).map(p=>btn((p.legacy?'legacy:':'photo:')+p.id+':'+p.ext,(p.current?'View':'Previous')+' '+p.ext.toUpperCase()+' · '+(p.created||'original'))).join(' ')
 for(const field of [el('camera'),el('photos')])field.onchange=async()=>{
  pending++
  try{
   for(const file of Array.from(field.files)){
    if(file.size>12000000)throw Error('Choose files up to 12 MB each')
    const image=file.type!=='application/pdf'
    const scan=image?await compressed(file):null
    if(id===currentId)uploads.push({file,image,url:url(file),scan,small:scan?url(scan):''})
   }
  }catch(e){warning(Error('Use readable JPEG, PNG or PDF files up to 12 MB each'))}
  finally{pending--;field.value='';if(id===currentId)thumbnails()}
 }
}
function preview(src,pdf,name){
 const d=root.querySelector('dialog')
 d.innerHTML=`<div class="bk-line">${btn('cancel','Close')}<a href="${src}" download="${esc(name)}">Download original</a>${pdf?'':btn('zoom','Zoom')+btn('rotate','Rotate')}</div>
 <div style="overflow:auto;height:65vh">${pdf?`<iframe title="Bill PDF" src="${src}" width="100%" height="100%"></iframe>`:`<img alt="Proof" src="${src}" style="width:100%;max-width:none">`}</div>`
 d.showModal()
}
function detail(id){
 const list=groups.get(id)
 if(!list)return draw()
 resetMedia(id)
 const r=list[0],due=sum(list,db.balance)
 root.innerHTML=`<div class="bk-line"><h1 class="page-title">${esc(r.kind+' · '+r.ref)}</h1>${btn('back','Back')}</div>
 <p>${esc(r.party)} · ${r.date} · ${esc(r.note)}</p>
 ${cards([['Bill total',cash(total(list))],['Balance due',cash(sum(list,db.balance))]])}
 ${due&&['Sale','Purchase'].includes(r.kind)?btn('settle',r.kind==='Sale'?'Record collection':'Pay supplier',true):''}
 ${table('Item|Qty|Unit|Rate|Discount|GST|Total|Due|Actions',list.map(x=>[esc(x.item||x.category),x.qty?x.qty/1000:'—',esc(x.unit),x.rate?cash(x.rate):'—',cash(x.discount||0),cash(x.tax||0),cash(x.amount),cash(db.balance(x)),btn('line:'+x.id,'Payments / returns')]))}
 ${media()}<p id="bill-error" role="alert"></p>${btn('proof','Save proof',true)}<dialog></dialog>`
 bindMedia(list)
}
function payment(){
 const id=currentId,list=groups.get(id),d=root.querySelector('dialog')
 d.innerHTML=`<h2>${esc(list[0].party)} · ${esc(list[0].ref)}</h2><form>
 <div class="bk-fields">${input('date','Payment date',today(),'date')}${input('amount','Amount ₹',sum(list,db.balance)/100,'number','required min="0.01" step="0.01"')}
 <label>Payment mode<select name="mode">${opts(['Cash','UPI','Bank','Cheque'])}</select></label>${input('note','Reference')}</div>
 <p role="alert"></p><button class="btn btn-primary">Save payment</button> ${btn('cancel','Cancel')}</form>`
 d.showModal()
 d.querySelector('form').onsubmit=async e=>{
  e.preventDefault()
  const submit=e.target.querySelector('button')
  submit.disabled=true
  try{
   await commit({action:'settle',owner:id,...Object.fromEntries(new FormData(e.target))})
   d.close();detail(id)
  }catch(error){d.querySelector('p').textContent=error.message;submit.disabled=false}
 }
}
function line(d={}){
 const row=document.createElement('div')
 row.className='bill-item'
 const num=(n,t,step='0.01')=>input(n,t,d[n],'number',`min="0" step="${step}"`)
 row.innerHTML=input('item','Product',d.item,'text','list="catalog"')+num('qty','Quantity','0.001')+
 `<label>Unit<select name="unit">${opts(['kg','Pack','Box','g',...(kind==='Purchase'?['L','Piece']:[])],d.unit)}</select></label>`+
 num('grams','Grams/unit','1')+num('rate','₹ per unit')+num('discount','Discount ₹')+num('gst','GST %')+(kind==='Sale'?num('cost','Direct cost ₹'):'')+
 '<strong></strong>'+btn('delete','Remove')
 el('lines').append(row);calculate()
}
let kind
function fieldData(container){
 return Object.fromEntries(Array.from(container.querySelectorAll('[name]')).map(f=>[f.name,f.value]))
}
function calculate(){
 let amount=0,grams=0
 for(const row of root.querySelectorAll('.bill-item')){
  const d=fieldData(row),pack=['Pack','Box'].includes(d.unit)
  row.querySelector('[name=grams]').parentElement.hidden=!pack
  const net=Math.round(d.qty*d.rate*100)-Math.round(d.discount*100)
  const gross=net+Math.round(net*d.gst/100)
  amount+=gross;grams+=d.qty*(pack?+d.grams:d.unit==='kg'?1000:d.unit==='g'?1:0)
  row.querySelector('strong').textContent=cash(gross)
 }
 const due=amount-Math.round(el('payment').value*100)
 el('totals').innerHTML=cards([['Total incl. GST',cash(amount)],['Weight · kg',Math.round(grams)/1000],['Balance',cash(due)],['Status',due<0?'Overpaid':!due?'Paid':amount===due?'Credit':'Partial']])
 return amount
}
function editor(type,id='b'+crypto.randomUUID()){
 kind=type;resetMedia(id)
 const d=state.drafts[id]||{},sale=kind==='Sale'
 root.innerHTML=`<div class="bk-line"><h1 class="page-title">${sale?'Sales':'Purchase'} bill</h1>${btn('back','Back')}</div>
 <section id="bill-meta"><div class="bk-fields">${input('date','Bill date',d.date||today(),'date')}${input('ref','Bill number',d.ref)}
 <div class="bill-find">${input('party',sale?'Customer':'Supplier',d.party,'text','id="bill-party" placeholder="Type a name or location"')}${sale?btn('create','+ Customer'):''}</div>
 ${input('due','Due date (optional)',d.due,'date')}${input('note','Notes',d.note)}</div></section>
 <datalist id="catalog">${opts(distinct([...DataManager.getProducts().map(x=>x.name),...state.rows.map(x=>x.item)]))}</datalist>
 <section><h2>Items</h2><div id="lines"></div>${btn('more','+ Add item')}<p>Use the price before GST for the selected unit. Discount and direct cost apply to the whole line.</p></section>
 <section><div class="bk-line">${input('payment',sale?'Collected now ₹':'Paid now ₹',d.payment,'number','id="payment" min="0" step="0.01"')}${btn('full','Pay in full')}<label>Mode <select id="mode">${opts(['Cash','UPI','Bank','Cheque'],d.mode)}</select></label></div>
 <div id="totals"></div><label><input type="checkbox" id="movement" ${d.stock?'checked':''}> Record inventory movement from this bill</label><p>Leave unchecked for stock already recorded. Purchases represent goods received. Bill movements are tracked separately from warehouse opening counts.</p></section>
 ${media()}<p id="bill-error" role="alert"></p><div class="bk-line">${btn('draft','Save draft')}${btn('post','Save bill',true)}${btn('another','Save & add another')}</div><dialog></dialog>`
 search(el('bill-party'),sale?customerNames:supplierNames)
 if(sale)el('bill-meta').insertAdjacentHTML('beforeend',input('approvalReason','Owner explanation for a separate similar sale or approved discount',d.approvalReason))
 for(const item of d.lines||[{}])line(item)
 if(d.shipment){
  root.querySelectorAll('[name=cost]').forEach(x=>{if(x.value)x.readOnly=true})
  root.querySelectorAll('[name=party],[name=date],[name=item],[name=qty],[name=rate],[name=unit],#movement,[data-bill=delete],[data-bill=more],[data-bill=create]').forEach(x=>x.disabled=true)
  el('bill-meta').insertAdjacentHTML('afterbegin','<p>Delivery '+esc(d.shipment)+' · quantities and prices come from scanned cartons. Add bill proof and record only new payments.</p>')
 }
 el('lines').oninput=calculate;el('payment').oninput=calculate;bindMedia()
}
async function submit(action){
 const bill={kind,...fieldData(el('bill-meta')),lines:Array.from(root.querySelectorAll('.bill-item'),fieldData),payment:el('payment').value,mode:el('mode').value,stock:el('movement').checked}
 await commit({action:action==='draft'?'draft':'post',owner:currentId,bill,...await files()})
 window.showToast(action==='draft'?'Draft saved':'Bill posted','success')
 selected=filterDate='';page=action==='draft'?'Drafts':'All bills'
 if(action==='another')editor(kind);else draw()
}

async function click(code,b){
 const colon=code.indexOf(':'),a=colon<0?code:code.slice(0,colon),v=code.slice(colon+1)
 if(a==='tab'){page=v;selected=filterDate='';draw()}
 if(a==='today'){filterDate=today();draw()}
 if(a==='settle')payment()
 if(a==='back')draw()
 if(a==='Sale'||a==='Purchase')editor(a)
 if(a==='draft'&&colon>=0)return editor(state.drafts[v].kind,v)
 if(['draft','post','another'].includes(a))await submit(a)
 if(a==='open')detail(v)
 if(a==='line')linkedEntry(+v)
 if(a==='profile'){selected=v;draw()}
 if(a==='clear'){selected=filterDate='';draw()}
 if(a==='customer'||a==='edit'||a==='create')contact(a==='edit',el('bill-party'))
 if(a==='more')line()
 if(a==='delete'&&el('lines').children.length>1){b.closest('.bill-item').remove();calculate()}
 if(a==='full'){el('payment').value=calculate()/100;calculate()}
 if(a==='remove'){uploads.splice(+v,1);thumbnails()}
 if(a==='scan')await scan(+v)
 if(a==='preview'){const x=uploads[v];preview(x.url,!x.image,x.file.name)}
 if(a==='cancel')root.querySelector('dialog').close()
 if(a==='photo'||a==='legacy'){
  const [id,ext]=v.split(':')
  const blob=await api((a==='legacy'?'/file/':'/proof/')+id,null,true)
  preview(url(blob.slice(0,blob.size,ext==='pdf'?'application/pdf':'image/'+ext)),ext==='pdf','proof-'+id+'.'+ext)
 }
 if(a==='zoom'||a==='rotate'){
  const image=root.querySelector('dialog img')
  if(a==='zoom')image.style.width=image.style.width==='100%'?'200%':'100%'
  else image.style.rotate=((parseInt(image.style.rotate)||0)+90)+'deg'
 }
 if(a==='proof'){
  await commit({action:'proof',owner:currentId,...await files()})
  detail(currentId);window.showToast('Proof saved','success')
 }
 const reports={ledger:'Ledger',report:'Sales',balances:'Balances',collections:'Collections'}
 if(reports[a])reportPage(reports[a],selected)
}
window.renderBills=()=>'<div id="books" class="billing">Loading bills…</div>'
window.initBills=async()=>{
 root=el('books')
 let busy=false
 root.onclick=async e=>{
  const b=e.target.closest('[data-bill]')
  if(!b||busy)return
  busy=true
  try{await click(b.dataset.bill,b)}catch(error){warning(error)}finally{busy=false}
 }
 try{
  await load()
  if(!root.isConnected)return
  const action=next;next='';page='Today';selected=filterDate=''
  if(action.startsWith('open:')){page='All bills';detail(action.slice(5))}
  else if(['Sale','Purchase'].includes(action))editor(action)
  else{if(tabs.includes(action))page=action;draw()}
 }catch(e){root.textContent='Daily Bills needs the updated Python server on localhost. '+e.message}
}
function go(action){next=action;location.hash='bills'}
document.addEventListener('click',e=>{
 const shortcut=e.target.closest('[data-open-bills]')
 if(shortcut)go(shortcut.dataset.openBills)
})
const routes={Purchase:'Purchase',Dispatch:'Sale',Customers:'Customers',Dashboard:'Today',Inventory:'Stock movements',Expenses:'Missing proof',HR:'Missing proof'}
for(const [name,action] of Object.entries(routes)){
 const old=window['render'+name]
 if(!old)continue
 window['render'+name]=(...args)=>{
  if(name==='Inventory')setTimeout(async()=>{
   const box=el('movement-summary')
   if(box)try{box.innerHTML=movement(businessReport(await api(),'Overview','0001-01-01',today()))}catch{box.textContent='Unavailable'}
  })
  return `<div class="bk-shortcut"><button class="btn btn-primary" data-open-bills="${action}">${action==='Purchase'?'+ Purchase bill':action==='Sale'?'+ Sales bill':action==='Customers'?'Customer directory':action==='Today'?'Daily bills':action}</button><button class="btn btn-outline" data-open-bills="All bills">Bill register</button></div>`+
  (name==='Inventory'?'<details><summary>Inventory movements from bills · separate from opening counts</summary><div id="movement-summary"></div></details>':'')+old(...args)
 }
}
return {go,owner,search,names,customers:()=>customerNames,suppliers:()=>supplierNames}
}
