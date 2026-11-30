import {AGENTS, DEFAULTS, FIELD, runInvoice, reviewInvoice, journalRows, extractText, amount, normalDate} from './engine.mjs';
import {starterRecords} from './demo.mjs';
import {readFile,closeOCR} from './files.mjs';
import {toCSV,toExcel,toPDF,download} from './exports.mjs';

const app=document.querySelector('#app'), toast=document.querySelector('#toast');
const STORAGE='finpilot-demo-v1';
let existing;
try {existing=JSON.parse(localStorage.getItem(STORAGE)??'null');} catch {}
let config=existing?.config??structuredClone(DEFAULTS);
let records=existing?.records??starterRecords(config);
const cutoff=Date.now()-config.retention*86400000;
records=records.filter(record=>record.format==='DEMO'||Date.parse(record.updated)>=cutoff);
let working=false, batch=[], menu=false, query='', filter='', toastTimer;
const previews=new Map();
const glyph={
 dashboard:'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
 upload:'<path d="M12 16V4m-5 5 5-5 5 5M4 15v5h16v-5"/>',
 file:'<path d="M7 3h7l4 4v14H6V3zM14 3v5h4M9 12h6m-6 4h6"/>',
 check:'<path d="M21 11v1a9 9 0 1 1-5-8M8 11l3 3 9-9"/>',
 activity:'<path d="M3 12h4l3-7 4 14 3-7h4"/>',
 book:'<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 3v18m3-12h5m-5 4h5"/>',
 chart:'<path d="M4 4v16h17M8 16v-4m5 4V8m5 8v-6"/>',
 settings:'<circle cx="12" cy="12" r="3"/><path d="M12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M5 19l2-2M17 7l2-2"/><circle cx="12" cy="12" r="7"/>',
 shield:'<path d="m12 3 7 3v6c0 4-3 7-7 9-4-2-7-5-7-9V6z"/><path d="m9 12 2 2 4-4"/>',
 chevron:'<path d="m9 6 6 6-6 6"/>', download:'<path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/>',
 clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
 money:'<path d="M6 5h12M6 9h12M8 5a5 5 0 0 1 0 10H6l9 5"/>',
 alert:'<path d="M12 3 2 20h20zM12 9v4m0 3v.3"/>',
 stack:'<rect x="3" y="3" width="12" height="14" rx="2"/><path d="M18 7h3v14H8v-2"/>',
 menu:'<path d="M4 6h16M4 12h16M4 18h16"/>',close:'<path d="m6 6 12 12M18 6 6 18"/>',
 play:'<path d="m8 5 12 7-12 7z"/>', info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-8v.2"/>'
};
const icon=name=>'<svg class="icon" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+glyph[name]+'</svg>';
const esc=x=>String(x??'').replace(/[<>&"']/g,c=>({'<':'&lt;','>':'&gt;','&':'&amp;','"':'&quot;',"'":'&#39;'}[c]));
const action=(id,label,options={})=>'<button type="button" class="btn '+(options.css??'')+'" data-action="'+id+'"'+(options.disabled?' disabled':'')+(options.value?' data-value="'+esc(options.value)+'"':'')+'>'+(options.icon?icon(options.icon):'')+esc(label)+'</button>';
const jump=(page,label,options={})=>action('go',label,{...options,value:page});
const cash=value=>value==null?'—':new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR',minimumFractionDigits:0,maximumFractionDigits:2}).format(value);
const time=value=>new Date(value).toLocaleString('en-IN',{dateStyle:'medium',timeStyle:'short'});
const badge=status=>'<span class="badge '+({Approved:'ok','Draft ready':'ready','Needs review':'review','Correction requested':'review',Failed:'bad',Rejected:'bad',pass:'ok',fail:'bad',review:'review',Matched:'ok',Routed:'info',Completed:'ok',Review:'review',Paused:'info',Processing:'info',Unmatched:'review','Partially matched':'review'}[status]??'')+'">'+esc(({pass:'Passed',fail:'Failed',review:'Review','n/a':'N/A'}[status]??status))+'</span>';
const pending=()=>records.filter(r=>['Draft ready','Needs review','Correction requested','Failed'].includes(r.status));
const exceptions=()=>pending().filter(r=>r.status!=='Draft ready');
const sorted=()=>[...records].reverse();
const table=(headers,rows)=>'<div class="table-wrap"><table class="table"><thead><tr>'+headers.map(x=>'<th scope="col">'+esc(x)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(cell=>'<td>'+cell+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
const box=(title,body,caption='',actionHtml='')=>'<section class="panel"><header class="panel-head"><div><h2>'+esc(title)+'</h2>'+(caption?'<p>'+esc(caption)+'</p>':'')+'</div>'+actionHtml+'</header>'+body+'</section>';
const empty=label=>'<div class="empty"><span class="tile-icon">'+icon('file')+'</span>'+esc(label)+'</div>';
const heading=(title,caption,act='')=>'<header class="page-title"><div><h1>'+esc(title)+'</h1><p>'+esc(caption)+'</p></div><div class="actions">'+act+'</div></header>';
const recordLink=r=>'<button class="linkbtn" data-action="go" data-value="invoice/'+esc(r.id)+'">'+esc(r.fields.number||r.filename)+'</button>';
const pages=[
 ['dashboard','Overview','dashboard'],['upload','Upload invoices','upload'],['invoices','Invoice register','file'],
 ['reviews','Approval centre','check'],['activity','Agent activity','activity'],['journal','Accounting drafts','book'],
 ['reports','Reports & analytics','chart'],['settings','Configuration','settings'],['project','About the project','info']
];
function route() {return location.hash.slice(1)||'dashboard';}
function go(path) {
  menu=false;
  if(route()===path) render();
  else location.hash=path;
}
function remember(){
  try {localStorage.setItem(STORAGE,JSON.stringify({records,config}));}
  catch {message('Browser storage is full or unavailable. Recent changes are available until you close this page.');}
}
function message(text) {
  toast.replaceChildren(Object.assign(document.createElement('div'),{textContent:text}));
  clearTimeout(toastTimer);toastTimer=setTimeout(()=>toast.replaceChildren(),5400);
}
function invoiceTable(list,includeType=false) {
  if(!list.length)return empty('No invoices match this view.');
  return table(['Invoice','Supplier','Date','Amount','Status',...(includeType?['Source']:[])],
    list.map(r=>[recordLink(r),esc(r.fields.vendor||'—'),esc(r.fields.date||'—'),'<b>'+cash(r.fields.total)+'</b>',badge(r.status),...(includeType?[esc(r.format)]:[])]));
}
function chart() {
  const keys=[...new Set(records.filter(r=>r.fields.currency==='INR').map(r=>r.fields.date?.slice(0,7)).filter(x=>/^\d{4}-(?:0[1-9]|1[0-2])$/.test(x)))].sort().slice(-6);
  if(!keys.length)return empty('Upload an invoice with a date to see the trend.');
  const data=keys.map(key=>{
    const items=records.filter(r=>r.fields.currency==='INR'&&r.fields.date?.startsWith(key));
    return {key,received:items.reduce((s,r)=>s+(r.fields.total||0),0),approved:items.filter(r=>r.status==='Approved').reduce((s,r)=>s+(r.fields.total||0),0)};
  });
  const max=Math.max(1,...data.map(row=>row.received));
  return '<div class="axis" role="img" aria-label="'+esc(data.map(row=>row.key+' received '+cash(row.received)+' approved '+cash(row.approved)).join(', '))+'">'+data.map(x=>'<div class="bar-col"><i class="bar" title="'+cash(x.received)+' received" style="height:'+Math.max(1,100*x.received/max)+'%"></i><i class="bar approved" title="'+cash(x.approved)+' approved" style="height:'+Math.max(1,100*x.approved/max)+'%"></i></div>').join('')+'</div><div class="axis-label">'+keys.map(key=>'<span>'+new Date(key+'-01').toLocaleDateString('en-IN',{month:'short',year:'2-digit',timeZone:'UTC'})+'</span>').join('')+'</div>';
}
const legend='<div class="legend"><span><i></i>Received</span><span><i class="soft"></i>Approved</span></div>';
function dashboard() {
  const open=pending(), approved=records.filter(r=>r.status==='Approved');
  const kpis=[
    ['Total invoices',records.length,'Documents in this workspace','file',''],
    ['Invoice value',cash(records.reduce((sum,r)=>sum+(r.fields.currency==='INR'?r.fields.total||0:0),0)),'Extracted invoice totals','money','purple'],
    ['Awaiting review',open.length,exceptions().length+' with exceptions','clock','amber'],
    ['Approved',approved.length,'Ready for journal export','check','green']
  ];
  const checks=[
    ['Duplicate flags',records.filter(r=>r.duplicate&&r.status!=='Rejected').length,'stack','purple'],
    ['PO discrepancies',exceptions().filter(r=>['Unmatched','Partially matched'].includes(r.poStatus)).length,'file','amber'],
    ['GST checks to review',exceptions().filter(r=>r.checks.some(c=>c.agent===4&&['fail','review'].includes(c.status))).length,'shield',''],
    ['Other validation issues',exceptions().filter(r=>r.checks.some(c=>c.agent<=1&&['fail','review'].includes(c.status))).length,'alert','amber']
  ];
  return '<section class="banner"><div><div class="sub">Accounts payable workspace</div><h1>Invoice operations</h1><p>Process invoices, review exceptions and prepare approved journal entries in one workspace.</p></div><div class="banner-actions">'+action('demo','Run sample batch',{icon:'play',css:'bannerGhost',disabled:working})+jump('upload','Upload invoices',{icon:'upload',css:'light'})+'</div></section>'+
    '<div class="section-heading"><h2>Workspace overview</h2></div><div class="kpis">'+kpis.map(([label,value,description,g,color])=>'<article class="kpi"><div class="kpi-top">'+label+'<span class="tile-icon '+color+'">'+icon(g)+'</span></div><strong>'+value+'</strong><small>'+description+'</small></article>').join('')+'</div>'+
    '<div class="grid2">'+box('Invoice value trend',chart(),'Received and approved totals by invoice month',legend)+box('Exception queue','<div class="queue">'+checks.map(([label,count,g,color])=>'<div class="queue-row"><div class="queue-info"><span class="tile-icon '+color+'">'+icon(g)+'</span><strong>'+label+'</strong></div>'+badge(String(count))+'</div>').join('')+'</div>','',jump('reviews','Review queue',{css:'small'}))+'</div>'+
    '<div class="section-space">'+box('Recent invoices',invoiceTable(sorted().slice(0,5)),'',jump('invoices','View register',{css:'small'}))+'</div>';
}
function upload() {
  const links=[['clean-invoice.pdf','PDF'],['total-mismatch.pdf','Mismatch PDF'],['scanned-invoice.pdf','Scanned PDF'],['invoice-scan.png','PNG'],['invoice-photo.jpg','JPG'],['invoice-template.xlsx','Excel XLSX'],['invoice-legacy.xls','Excel XLS'],['invoice-template.csv','CSV']];
  return heading('Upload invoices','Process one invoice or a batch of mixed document types.',action('demo','Run sample batch',{icon:'play',disabled:working}))+
    '<div class="notice">'+icon('shield')+' Use fictional documents in this portfolio demo. Processing and invoice records stay in your browser.</div>'+
    box('Add files','<div id="drop" class="upload"><span class="tile-icon">'+icon('upload')+'</span><h3>Drag your invoices here</h3><p>PDF, scanned PDF, JPG, PNG, XLSX, XLS or CSV</p><input id="files" class="file-input" type="file" accept=".pdf,.jpg,.jpeg,.png,.xlsx,.xls,.csv" aria-label="Select invoice files" multiple '+(working?'disabled':'')+'>'+action('pick','Choose files',{css:'primary',disabled:working})+'<small>Up to 20 MB per file and 30 pages per PDF. You can select multiple PDFs and images together.</small></div>')+
    (batch.length?'<div class="section-space">'+box('Current batch','<div id="batch-live" aria-live="polite">'+batchHtml()+'</div>',working?'Processing files in sequence.':'Select an invoice number to inspect its results.')+'</div>':'')+
    '<div class="section-space">'+box('Sample files','<div class="pad help-links">'+links.map(([file,label])=>'<a class="btn small" href="samples/'+file+'" download>'+icon('download')+label+'</a>').join('')+'</div>','Download fictional uploads or run a sample batch above.')+'</div>';
}
function batchHtml(){
  return table(['File','Processing status','Invoices'],batch.map(row=>[esc(row.filename),badge(row.status)+(row.detail?' <small>'+esc(row.detail)+'</small>':''),row.results.length?'<div class="row-links">'+row.results.map(recordLink).join('')+'</div>':'—']));
}
function list() {
  return heading('Invoice register','Search all uploaded invoices and inspect their source fields and checks.',jump('upload','Upload invoices',{icon:'upload',css:'primary'}))+
    box('Invoices','<div id="register-results">'+filterTable()+'</div>','', '<div class="filter"><input id="register-query" aria-label="Search invoices" placeholder="Search invoice or supplier" value="'+esc(query)+'"><select id="register-filter" aria-label="Filter by status">'+['','Draft ready','Needs review','Correction requested','Approved','Rejected','Failed'].map(val=>'<option value="'+val+'"'+(val===filter?' selected':'')+'>'+(val||'All statuses')+'</option>').join('')+'</select></div>');
}
function filterTable(){
  const needle=query.trim().toLowerCase();
  const hits=sorted().filter(r=>(!filter||filter===r.status)&&(!needle||[r.fields.number,r.filename,r.fields.vendor].some(x=>String(x??'').toLowerCase().includes(needle))));
  return invoiceTable(hits,true);
}
function itemTable(items) {
  return items.length?table(['Description','Quantity','Unit price','Taxable value','GST','Source'],items.map(item=>[esc(item.description),esc(item.quantity??'—'),cash(item.unitPrice),cash(item.taxable),esc(item.rate==null?'—':item.rate+'%'),esc(item.source||'—')])):empty('No line items were confirmed.');
}
function journalTable(r){
  const rows=r.journal.map(line=>[esc(line.account),cash(line.debit),cash(line.credit)]);
  rows.push(['<b>Total</b>','<b>'+cash(r.journal.reduce((s,x)=>s+x.debit,0))+'</b>','<b>'+cash(r.journal.reduce((s,x)=>s+x.credit,0))+'</b>']);
  return table(['Account','Debit','Credit'],rows);
}
function notes(r) {
  return r.activity.length?table(['Time','Agent or reviewer','Status','Action'],[...r.activity].reverse().map(log=>[esc(time(log.time)),esc(log.agent),badge(log.state),'<div style="white-space:normal;min-width:200px">'+esc(log.message)+'</div>'])):empty('No activity recorded.');
}
const checksView=r=>'<div class="pad" style="padding-top:0">'+r.checks.map(c=>'<div class="check-card"><div class="check-title"><h3>'+esc(c.name)+'</h3>'+badge(c.status)+'</div><p>'+esc(c.note)+'</p></div>').join('')+(r.duplicate?'<div class="check-card"><p>Match score '+r.duplicate.score+'% · '+recordLink({fields:{number:r.duplicate.number},id:r.duplicate.id,filename:'View matching record'})+'</p></div>':'')+'</div>';
function source(r) {
  const preview=previews.get(r.id);
  let html=preview?(r.format==='PDF'?'<iframe class="doc-preview" title="Original invoice PDF" src="'+esc(preview)+'"></iframe>':['JPG','JPEG','PNG'].includes(r.format)?'<img class="doc-preview" alt="Original invoice scan" src="'+esc(preview)+'">':''):'';
  if(r.previewText)html+='<details class="details"><summary>Extracted document text</summary><pre class="mono">'+esc(r.previewText)+'</pre></details>';
  if(!html)html='<p class="muted">Source references are shown alongside extracted values.</p>';
  return '<div class="pad">'+html+'</div>';
}
function invoiceDetails(id) {
  const r=records.find(x=>x.id===id);
  if(!r)return heading('Invoice unavailable','The record is no longer in this browser workspace.',jump('invoices','Invoice register'));
  const final=['Approved','Rejected'].includes(r.status);
  const available=(!final?jump('edit/'+id,'Correct invoice',{css:'small'}):'')+(r.status==='Approved'?action('journal-export','Export journal CSV',{value:id,css:'primary',icon:'download'}):'');
  const controls=final?(r.decision?'<div class="pad"><p>'+esc(r.decision.actor)+' · '+esc(time(r.decision.time))+'</p><p class="muted">'+esc(r.decision.note||r.status)+'</p></div>':''):
    '<form id="review-form" class="review-form" data-id="'+esc(r.id)+'"><label class="field">Reviewer note<textarea name="note" rows="2" maxlength="700" placeholder="Required for rejection or correction requests"></textarea></label><div class="actions"><button type="submit" name="decision" value="approve" class="btn primary" '+(r.status==='Draft ready'?'':'disabled')+'>Approve journal</button><button type="submit" name="decision" value="correct" class="btn">Request correction</button><button type="submit" name="decision" value="reject" class="btn danger">Reject invoice</button></div></form>';
  const fields='<div class="record-fields">'+Object.entries(FIELD).map(([key,label])=>{
    const val=r.fields[key], info=r.evidence[key];
    const display=['taxable','cgst','sgst','igst','charges','total'].includes(key)?cash(val):(val===0||val?esc(val):'—');
    return '<div class="datum"><small>'+esc(label)+'</small><b>'+display+'</b>'+(info?'<small class="source" title="'+esc(info.text)+'">'+esc(info.source)+' · '+esc(info.method)+(Number.isFinite(info.confidence)?' · '+Math.round(info.confidence)+'% OCR':'')+'</small>':'')+'</div>';
  }).join('')+'</div>';
  return heading(r.fields.number||r.filename,(r.fields.vendor||'Supplier unconfirmed')+' · '+r.format+' · '+r.filename,badge(r.status)+available)+
    '<div class="grid2">'+box('Extracted fields',fields,'Source and OCR confidence are shown where available.')+box('Workflow checks',checksView(r),'Rule version '+r.ruleVersion+' · '+r.duration+' ms')+'</div>'+
    '<div class="section-space">'+box('Invoice line items',itemTable(r.items))+'</div>'+
    '<div class="grid2">'+box('Human review',controls)+box('Draft journal',r.journal.length?journalTable(r):empty('A draft is generated after all blocking checks are resolved.'),r.classification||'')+'</div>'+
    '<div class="section-space">'+box('Source preview',source(r))+'</div><div class="section-space">'+box('Audit history',notes(r))+'</div>';
}
function edit(id){
  const r=records.find(x=>x.id===id);
  if(!r||['Approved','Rejected'].includes(r.status))return invoiceDetails(id);
  const values=r.items.map(item=>[item.description,item.quantity,item.unitPrice,item.taxable,item.rate??''].join(' | ')).join('\n');
  return heading('Correct invoice',r.fields.number||r.filename,jump('invoice/'+id,'Back to invoice'))+
    box('Invoice fields','<form id="edit-form" class="pad" data-id="'+esc(id)+'"><div class="forms">'+Object.entries(FIELD).map(([key,label])=>'<label class="field">'+esc(label)+'<input name="'+key+'" value="'+esc(r.fields[key])+'" '+(['date','dueDate'].includes(key)?'placeholder="YYYY-MM-DD"':'')+'></label>').join('')+'</div><div class="section-space"><label class="field">Line items<textarea name="items" rows="5" placeholder="Desk organizers | 10 | 1200 | 12000 | 18">'+esc(values)+'</textarea></label><small>One item per line. Enter description | quantity | unit price | taxable value | GST rate.</small></div><div class="actions section-space"><button class="btn primary" type="submit">Save and run checks</button></div></form>','Reviewers can compare the source and confirm or correct extracted values.');
}
function reviews(){
  const list=pending().reverse();
  const cards=[['Drafts ready',list.filter(r=>r.status==='Draft ready').length],['Exceptions',exceptions().length],['Approved',records.filter(r=>r.status==='Approved').length],['Rejected',records.filter(r=>r.status==='Rejected').length]];
  return heading('Approval centre','Review balanced drafts and resolve or reject exceptions.')+'<div class="kpis">'+cards.map(([title,value])=>'<article class="kpi"><div class="kpi-top">'+title+'</div><strong>'+value+'</strong></article>').join('')+'</div>'+
    '<div class="section-space">'+box('Review queue',list.length?table(['Invoice','Supplier','Finding','Amount','Status'],list.map(r=>[recordLink(r),esc(r.fields.vendor||'—'),esc(r.checks.find(c=>['fail','review'].includes(c.status))?.name||'Ready for approval'),cash(r.fields.total),badge(r.status)])):empty('The review queue is clear.'))+'</div>';
}
function activity(){
  const log=sorted().flatMap(r=>[...r.activity].reverse().map(entry=>({entry,r}))).sort((a,b)=>b.entry.time.localeCompare(a.entry.time));
  return heading('Agent activity','Trace each check, exception route and review decision.')+box('Workflow trace',log.length?table(['Time','Invoice','Agent or reviewer','State','Finding'],log.slice(0,120).map(({entry:l,r})=>[esc(time(l.time)),recordLink(r),esc(l.agent),badge(l.state),'<div style="white-space:normal;min-width:220px">'+esc(l.message)+'</div>'])):empty('No processing activity yet.'),'Latest 120 events. Each invoice keeps its complete history.');
}
function journal(){
  const list=sorted().filter(r=>r.journal.length);
  return heading('Accounting drafts','Inspect balanced draft journals and export approved entries.')+box('Drafts and approved journals',list.length?table(['Invoice','Supplier','Amount','Status','Export'],list.map(r=>[recordLink(r),esc(r.fields.vendor),cash(r.fields.total),badge(r.status),action('journal-export','Export CSV',{value:r.id,disabled:r.status!=='Approved',css:'small',icon:'download'})])):empty('No journal drafts yet.'))+
    '<p class="footer-note">Journal exports are for review and simulation. Approval is recorded in this browser workspace.</p>';
}
function reports(){
  const vendors=new Map();
  for(const r of records) if(r.fields.vendor&&r.fields.total!=null&&r.fields.currency==='INR'){const old=vendors.get(r.fields.vendor)||{count:0,total:0,approved:0};old.count++;old.total+=r.fields.total;if(r.status==='Approved')old.approved+=r.fields.total;vendors.set(r.fields.vendor,old);}
  const processing=records.filter(r=>r.readMs!=null);
  const average=processing.length?Math.round(processing.reduce((sum,r)=>sum+r.duration,0)/processing.length)+' ms':'—';
  return heading('Reports & analytics','Track invoice totals, supplier activity and exceptions.')+
    box('Download reports','<div class="actions pad">'+['CSV','Excel','JSON','PDF'].map(format=>action('report',format,{value:format,icon:'download'})).join('')+'</div>','Exports include invoice metadata and check results. Approved accounting lines are available in Accounting drafts.')+
    '<div class="grid2">'+box('Invoice value trend',chart(),'Received and approved totals by month',legend)+box('Processing overview',table(['Metric','Result'],[['Processed upload records',String(processing.length)],['Average processing time',average],['Current exceptions',String(exceptions().length)],['Duplicate flags',String(records.filter(r=>r.duplicate).length)]]))+'</div>'+
    '<div class="section-space">'+box('Supplier totals',vendors.size?table(['Supplier','Invoices','Invoice value','Approved value'],[...vendors].sort((a,b)=>b[1].total-a[1].total).map(([name,v])=>[esc(name),String(v.count),cash(v.total),cash(v.approved)])):empty('No supplier values available.'))+'</div>';
}
function settings(){
  const number=(key,label)=>'<label class="field">'+label+'<input type="number" min="0" step="'+(key==='retention'?'1':'0.01')+'" name="'+key+'" required value="'+esc(config[key])+'"></label>';
  const json=(key,label)=>'<label class="field">'+label+'<textarea name="'+key+'" rows="7" required>'+esc(JSON.stringify(config[key],null,2))+'</textarea></label>';
  return heading('Configuration','Manage the synthetic registers and thresholds for this demo.')+
    box('Workflow rules','<form class="pad" id="settings-form"><div class="forms">'+number('tolerance','Invoice tolerance (₹)')+number('poTolerance','PO unit price tolerance (₹)')+number('retention','Local retention (days)')+
    '<label class="field">Rule version<input name="ruleVersion" value="'+esc(config.ruleVersion)+'" required></label><label class="field">Rule effective date<input type="date" name="effectiveDate" value="'+esc(config.effectiveDate)+'" required></label><label class="field">Demo GST rates (%)<input name="rates" value="'+esc(config.rates.join(', '))+'" required></label></div>'+
    '<p class="footer-note">Rules use a synthetic demonstration configuration. Changes apply to new or rechecked invoices.</p><div class="setting-grid section-space">'+json('vendors','Vendor master (JSON)')+json('orders','Purchase orders and receipts (JSON)')+json('accounts','Chart of accounts (JSON)')+
    '<div class="notice"><b>Demo access</b><br>Visitors have a private browser workspace with sample reviewer actions. The local Python edition supports configured reviewer, accountant and administrator access.</div></div><button class="btn primary" type="submit">Save configuration</button></form>')+
    '<div class="section-space">'+box('Demo workspace','<div class="pad"><p>Reload the fictional starter records and clear the current browser workspace.</p><div class="actions section-space">'+action('reset','Reset demo data',{css:'danger',disabled:working})+'</div></div>')+'</div>';
}
function project(){
  const nodes=AGENTS.map((name,i)=>[name,['Extracts header fields and line items from documents or spreadsheets.','Recalculates amounts and verifies required fields.','Compares file fingerprints and invoice references.','Checks PO vendor, items and receipts.','Applies versioned demo tax rules.','Builds balanced draft journal lines.','Routes findings and prepares reports.'][i]]);
  return heading('About FinPilot AI','A placement portfolio project by Manya Shah.')+
    box('Accounts payable workflow','<div class="pad"><p>FinPilot AI takes invoices from document extraction through validation, duplicate and purchase-order matching, configured GST checks and draft accounting. Every journal export follows an approval.</p><div class="workflow">'+nodes.map(([name,note])=>'<article><strong>'+esc(name)+'</strong><small>'+esc(note)+'</small></article>').join('')+'</div></div>')+
    '<div class="section-space">'+box('Portfolio documentation','<div class="pad actions"><a class="btn" href="evaluation.html">Evaluation results</a><a class="btn" href="backend.html">Connected workspace</a><a class="btn" href="architecture.html">Architecture</a><a class="btn" href="walkthrough.html">Demo video</a><a class="btn" href="https://github.com/versaworkbymanya-sudo/finpilot-ai">Python &amp; site source</a><a class="btn" href="samples/labelled-invoice-cases.json" download>'+icon('download')+' Labelled test data</a><a class="btn" href="samples/reference-registers.json" download>'+icon('download')+' Reference registers</a></div>','The public edition runs in your browser. The companion Python edition uses LangGraph and Streamlit.')+'</div>';
}
function render(){
  const path=route(), [page,id]=path.split('/');
  const active=page==='invoice'||page==='edit'?'invoices':page;
  const title=pages.find(x=>x[0]===active)?.[1]??'Overview';
  const views={dashboard,upload,invoices:list,reviews,activity,journal,reports,settings,project,invoice:()=>invoiceDetails(id),edit:()=>edit(id)};
  app.innerHTML='<div class="shell '+(menu?'menu-open':'')+'"><aside class="sidebar" aria-label="Sidebar"><div class="brand"><img class="brand-img" src="favicon.svg" alt=""><div><strong>FinPilot AI</strong><small>Finance Operations</small></div>'+(menu?'<button type="button" class="icon-btn menu-close" aria-label="Close navigation" data-action="menu">'+icon('close')+'</button>':'')+'</div><div class="nav-title">Workspace</div><nav class="nav" aria-label="Workspace">'+pages.slice(0,7).map(([path,text,g])=>nav(path,text,g,active)).join('')+'</nav><div class="nav-title">Project</div><nav class="nav" aria-label="Project">'+pages.slice(7).map(([path,text,g])=>nav(path,text,g,active)).join('')+'</nav><div class="bottom"><div class="profile"><div class="avatar">MS</div><div><strong>Manya Shah</strong><small>Project creator</small></div></div></div></aside><div><header class="topbar"><div class="crumb">'+action('menu',menu?'Close menu':'Menu',{css:'small menu-toggle',icon:menu?'close':'menu'})+'<span class="workspace">Workspace</span><span class="crumb-sep">'+icon('chevron')+'</span><b>'+esc(title)+'</b></div><span class="bubble">'+icon('shield')+' Portfolio demo</span></header><main id="main" class="page" tabindex="-1">'+(views[page]??dashboard)()+'<p class="footer-note">FinPilot AI · Accounts payable portfolio demo</p></main></div></div>';
}
function nav(path,text,g,active) {
  return '<button type="button" data-action="go" data-value="'+path+'" class="'+(path===active?'active':'')+'"'+(path===active?' aria-current="page"':'')+'>'+icon(g)+esc(text)+(path==='reviews'&&pending().length?'<span class="count">'+pending().length+'</span>':'')+'</button>';
}
function updateBatch(){
  const current=document.querySelector('#batch-live');
  if(current)current.innerHTML=batchHtml();
}
function keepPreview(file,r){
  if(!['PDF','JPG','JPEG','PNG'].includes(r.format))return;
  previews.set(r.id,URL.createObjectURL(file));
}
async function process(files){
  if(working||!files.length)return;
  working=true;batch=files.map(file=>({filename:file.name,status:'Queued',results:[],detail:''}));
  go('upload');render();
  try {
    for(const [index,file] of files.entries()){
      const row=batch[index];
      row.status='Processing';updateBatch();
      let inputs;
      try {inputs=await readFile(file,detail=>{row.detail=detail;updateBatch();});}
      catch(error){inputs=[{filename:file.name,format:file.name.split('.').pop().toUpperCase(),fields:{},readError:error.message}];}
      for(const input of inputs){
        const record=runInvoice(input,records,config);
        records.push(record);row.results.push(record);if(file.size<=20*1024*1024)keepPreview(file,record);
      }
      row.detail='';
      row.status=row.results.every(r=>r.status==='Failed')?'Failed':row.results.some(r=>r.status!=='Draft ready')?'Needs review':'Completed';
      remember();updateBatch();
    }
    message('Batch finished. '+batch.flatMap(row=>row.results).length+' invoice records processed.');
  } finally {await closeOCR();working=false;render();}
}
async function sampleBatch(){
  const names=['clean-invoice.pdf','total-mismatch.pdf','scanned-invoice.pdf','invoice-scan.png','invoice-photo.jpg','invoice-template.xlsx','invoice-legacy.xls','invoice-template.csv'];
  if(working)return;
  go('upload');message('Loading the fictional sample batch…');
  try {
    const files=await Promise.all(names.map(async name=>{
      const response=await fetch('samples/'+name);
      if(!response.ok)throw new Error('Sample unavailable: '+name);
      const blob=await response.blob();
      return new File([blob],name,{type:blob.type});
    }));
    await process(files);
  } catch(error){message(error.message);}
}
const reportHeaders=['Invoice number','Supplier','Invoice date','Currency','Taxable amount','Invoice total','Status','Duplicate','PO status','Processing time (ms)','Findings'];
function reportRows(){
  return [reportHeaders,...records.map(r=>[
    r.fields.number,r.fields.vendor,r.fields.date,r.fields.currency,r.fields.taxable,r.fields.total,r.status,
    r.duplicate?.note??'',r.poStatus,r.duration,r.checks.filter(c=>['fail','review'].includes(c.status)).map(c=>c.name+' — '+c.note).join(' | ')
  ])];
}
async function exportReport(format) {
  if(format==='CSV')download(toCSV(reportRows()),'finpilot-invoice-report.csv','text/csv;charset=utf-8');
  else if(format==='Excel')download(await toExcel(reportRows()),'finpilot-invoice-report.xlsx');
  else if(format==='PDF')download(await toPDF(records),'finpilot-invoice-report.pdf','application/pdf');
  else if(format==='JSON') {
    const report=records.map(({fields,status,checks,duplicate,poStatus,duration,ruleVersion,decision})=>({fields,status,checks,duplicate,poStatus,duration,ruleVersion,decision}));
    download(JSON.stringify(report,null,2),'finpilot-invoice-report.json','application/json');
  }
  message(format+' report downloaded.');
}
app.addEventListener('click',async event=>{
  const button=event.target.closest('[data-action]');
  if(!button)return;
  const {action:target,value}=button.dataset;
  try {
    if(target==='go')go(value);
    else if(target==='menu'){menu=!menu;render();}
    else if(target==='pick')document.querySelector('#files')?.click();
    else if(target==='demo')await sampleBatch();
    else if(target==='report')await exportReport(value);
    else if(target==='journal-export'){
      const r=records.find(r=>r.id===value), rows=journalRows(r);
      download(toCSV([['Invoice number','Date','Account','Debit INR','Credit INR'],...rows]),'approved-journal-'+String(r.fields.number).replace(/[^A-Za-z0-9_-]/g,'_')+'.csv','text/csv;charset=utf-8');
      message('Approved journal exported.');
    } else if(target==='reset'&&window.confirm('Clear this browser workspace and reload the starter data?')){
      for(const url of previews.values())URL.revokeObjectURL(url);
      previews.clear();config=structuredClone(DEFAULTS);records=starterRecords(config);batch=[];remember();go('dashboard');message('Demo data restored.');
    }
  } catch(error){message(error.message);}
});
app.addEventListener('input',event=>{
  if(event.target.id!=='register-query')return;
  query=event.target.value;
  document.querySelector('#register-results').innerHTML=filterTable();
});
app.addEventListener('change',event=>{
  if(event.target.id==='files')void process([...event.target.files]);
  if(event.target.id==='register-filter'){filter=event.target.value;document.querySelector('#register-results').innerHTML=filterTable();}
});
app.addEventListener('dragover',event=>{
  const area=event.target.closest('#drop');if(!area)return;
  event.preventDefault();if(!working)area.classList.add('drag');
});
app.addEventListener('dragleave',event=>event.target.closest('#drop')?.classList.remove('drag'));
app.addEventListener('drop',event=>{
  const area=event.target.closest('#drop');if(!area)return;
  event.preventDefault();area.classList.remove('drag');void process([...event.dataTransfer.files]);
});
app.addEventListener('submit',event=>{
  event.preventDefault();
  const form=event.target,data=Object.fromEntries(new FormData(form));
  try {
    if(form.id==='review-form'){
      const index=records.findIndex(r=>r.id===form.dataset.id);
      records[index]=reviewInvoice(records[index],event.submitter.value,data.note);
      remember();render();message('Review decision saved.');
    } else if(form.id==='edit-form'){
      const index=records.findIndex(r=>r.id===form.dataset.id),r=records[index];
      const {items:lineText,...fieldValues}=data;
      const fields=Object.fromEntries(Object.entries(fieldValues).map(([key,value])=>[key,
        ['taxable','rate','cgst','sgst','igst','charges','total'].includes(key)?amount(value):['date','dueDate'].includes(key)?normalDate(value):value.trim()
      ]));
      const items=lineText.trim()?extractText([{page:1,text:lineText.trim().split(/\r?\n/).map(line=>'Item: '+line).join('\n'),method:'Manual review'}]).items.map(item=>({...item,source:'Manual review'})):[];
      if(items.length!==lineText.split(/\r?\n/).filter(line=>line.trim()).length)throw new Error('Check each line item uses the five-column format shown below.');
      const evidence=Object.fromEntries(Object.entries(fields).filter(([,value])=>value!=null&&value!=='').map(([key,value])=>[key,{source:'Manual review',text:String(value),method:'Reviewed',confidence:null}]));
      const time=new Date().toISOString();
      const prior={...r,activity:[...r.activity,{time,agent:'Demo reviewer',state:'Completed',message:'Confirmed or corrected the invoice fields. Restarted workflow checks.'}]};
      records[index]=runInvoice({...r,fields,items,evidence,readError:null,conflicts:[]},records,config,prior);
      remember();go('invoice/'+r.id);message('Updated fields checked.');
    } else if(form.id==='settings-form'){
      const vendors=JSON.parse(data.vendors),orders=JSON.parse(data.orders),accounts=JSON.parse(data.accounts);
      const rates=data.rates.split(',').map(x=>amount(x.trim()));
      if(Number(data.retention)<1)throw new Error('Set retention to at least one day.');
      if(!rates.length||rates.some(x=>x==null||x<0||x>100))throw new Error('Enter valid GST rates separated by commas.');
      if(!Array.isArray(vendors)||vendors.some(v=>typeof v?.name!=='string'||typeof v?.account!=='string'))throw new Error('Each vendor requires a name and account.');
      if(!Array.isArray(orders)||orders.some(po=>!po?.number||!po.vendor||!Array.isArray(po.items)||po.items.some(item=>!item?.description||!Number.isFinite(item.quantity)||!Number.isFinite(item.unitPrice))))throw new Error('Check PO numbers, vendors and line details.');
      if(!accounts||Object.keys(DEFAULTS.accounts).some(key=>typeof accounts[key]!=='string'||!accounts[key].trim()))throw new Error('Supply every account in the chart of accounts.');
      config={...config,...data,tolerance:Number(data.tolerance),poTolerance:Number(data.poTolerance),retention:Number(data.retention),vendors,orders,accounts,rates};
      remember();render();message('Configuration saved.');
    }
  } catch(error){message(error.message);}
});
window.addEventListener('hashchange',()=>{menu=false;render();window.scrollTo(0,0);document.querySelector('#main')?.focus({preventScroll:true});});
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&menu){menu=false;render();}});
render();remember();
