export const AGENTS = ['Document Intelligence','Invoice Validation','Duplicate Detection','PO Matching','GST Checks','Accounting','Reporting & Exceptions'];
export const DEFAULTS = {
  tolerance: 1, poTolerance: 1, retention: 30,
  rates: [0, 5, 12, 18, 28], ruleVersion: 'DEMO-INR-1', effectiveDate: '2026-01-01',
  vendors: [
    {name:'Meridian Office Supply', gstin:'23AAAAA1000A1Z1', account:'6100 · Office supplies'},
    {name:'Indigo Cloud Services', gstin:'27BBBBB2000B1Z2', account:'6200 · Software & services'},
    {name:'Kaveri Printworks', gstin:'23CCCCC3000C1Z3', account:'6300 · Printing services'}
  ],
  accounts: {expense:'6000 · Operating expenses',asset:'1500 · Equipment',cgst:'1310 · Input CGST',sgst:'1320 · Input SGST',igst:'1330 · Input IGST',payable:'2100 · Accounts payable'},
  orders: [
    {number:'PO-2401', vendor:'Meridian Office Supply', items:[{description:'Desk organizers',quantity:10,received:10,unitPrice:1200}]},
    {number:'PO-2402', vendor:'Indigo Cloud Services', items:[{description:'Cloud subscription',quantity:1,received:1,unitPrice:25000}]},
    {number:'PO-2403', vendor:'Kaveri Printworks', items:[{description:'Printed brochures',quantity:20,received:20,unitPrice:500}]}
  ]
};

export const FIELD = {vendor:'Supplier', vendorGST:'Supplier GSTIN', buyer:'Buyer', buyerGST:'Buyer GSTIN', number:'Invoice number', date:'Invoice date', dueDate:'Due date', po:'Purchase order', place:'Place of supply code', currency:'Currency', taxable:'Taxable amount', rate:'GST rate (%)', cgst:'CGST', sgst:'SGST', igst:'IGST', charges:'Other charges', total:'Invoice total'};
const aliases = {
  vendor:['supplier name','vendor name','seller name','supplier','vendor','seller','billed by','bill from'],
  vendorGST:['supplier gstin','vendor gstin','seller gstin','supplier gst','gstin'], buyer:['buyer name','customer name','bill to','buyer','customer'],
  buyerGST:['buyer gstin','customer gstin','recipient gstin','buyer gst'], number:['invoice number','invoice no','invoice #','invoice id','bill number','bill no'],
  date:['invoice date','bill date','dated','date'], dueDate:['due date','payment due'], po:['purchase order number','purchase order','po number','po no','po #','po'],
  place:['place of supply code','place of supply','supply state'], currency:['currency'], taxable:['total taxable value','taxable amount','taxable value','net amount','subtotal','sub total'],
  rate:['gst rate','tax rate','gst %'], cgst:['cgst','central gst'], sgst:['sgst','state gst'], igst:['igst','integrated gst'], charges:['other charges','shipping charges','round off','rounding','freight'],
  total:['grand total','total payable','amount payable','invoice total','total amount','amount due','total']
};
const moneyFields = new Set(['taxable','rate','cgst','sgst','igst','charges','total']);
const keys = Object.keys(FIELD);
const slug = value => String(value ?? '').trim().toLowerCase().replace(/[^a-z0-9]/g,'');
const norm = slug;
const tagMap = new Map(Object.entries(aliases).flatMap(([key, values])=>[key,FIELD[key],...values].map(value=>[slug(value),key])));
export const minor = value => Math.round(Number(value) * 100);
export const amount = value => value == null || value === '' || !/^-?\d+(?:\.\d+)?$/.test(String(value).replace(/(?:INR|Rs\.?|₹|%)|[\s,]/gi,'')) ? null : Number(String(value).replace(/(?:INR|Rs\.?|₹|%)|[\s,]/gi,''));
export function normalDate(raw) {
  if (raw == null || raw === '') return '';
  const value = String(raw).trim();
  if (/^\d{5}(?:\.0+)?$/.test(value)) return new Date(Date.UTC(1899,11,30) + Number(value)*86400000).toISOString().slice(0,10);
  if (/^\d{4}[\/-]\d{1,2}[\/-]\d{1,2}$/.test(value)) return value.split(/[\/-]/).map(x=>x.padStart(2,'0')).join('-');
  const indian = /^(\d{1,2})[.\/-](\d{1,2})[.\/-](\d{2}|\d{4})$/.exec(value);
  if (indian) return [indian[3].length===2?'20'+indian[3]:indian[3],indian[2].padStart(2,'0'),indian[1].padStart(2,'0')].join('-');
  if (/\d/.test(value) && /[A-Za-z]/.test(value) && /\d{4}/.test(value)) {
    const date = new Date(value); if (Number.isFinite(+date)) return date.toISOString().slice(0,10);
  }
  return value;
}
function placeCode(value) {
  const trimmed = String(value??'').trim();
  if (/^\d{1,2}(?:\b|\s)/.test(trimmed)) return trimmed.match(/^\d{1,2}/)[0].padStart(2,'0');
  const places = {'madhyapradesh':'23','maharashtra':'27','gujarat':'24','delhi':'07','karnataka':'29','rajasthan':'08','tamilnadu':'33','telangana':'36','uttarpradesh':'09','westbengal':'19','haryana':'06','kerala':'32','punjab':'03','odisha':'21','bihar':'10','andhrapradesh':'37','chhattisgarh':'22','jharkhand':'20','assam':'18','goa':'30','uttarakhand':'05','chandigarh':'04','himachalpradesh':'02','jammuandkashmir':'01','ladakh':'38','sikkim':'11','arunachalpradesh':'12','nagaland':'13','manipur':'14','mizoram':'15','tripura':'16','meghalaya':'17','dadraandnagarhavelianddamananddiu':'26','andamanandnicobarislands':'35','puducherry':'34','lakshadweep':'31'};
  return places[norm(trimmed)] ?? trimmed;
}
function fieldValue(key,value) {
  const str=String(value ?? '').trim();
  if (moneyFields.has(key)) return amount(str);
  if (key === 'date' || key === 'dueDate') return normalDate(str);
  if (key === 'place') return placeCode(str);
  if (key === 'vendorGST' || key === 'buyerGST') return str.toUpperCase().replace(/\s/g,'');
  if (key === 'currency') return str.toUpperCase().replace('₹','INR');
  return str;
}
const labelPattern = Object.entries(aliases).flatMap(([key,values])=>values.map(label=>[key,label])).sort((a,b)=>b[1].length-a[1].length);
function matchField(line) {
  for (const [key,label] of labelPattern) {
    const re = new RegExp('^'+label.replace(/ /g,'[ ._-]*').replace(/#/g,'[#]')+'\\.?\\s*(?:[:=：]\\s*|\\s+)(.+)$','i');
    const found=line.match(re);
    if (found && (!moneyFields.has(key) || amount(found[1])!==null)) return [key,found[1]];
  }
  return null;
}
function lineItem(line) {
  const parts=line.replace(/^item\s*[:=]\s*/i,'').split(/\s*\|\s*/).map(x=>x.trim());
  if (parts.length>=4 && parts[0] && parts.slice(1,4).every(x=>amount(x)!==null)) {
    return {description:parts[0],quantity:amount(parts[1]),unitPrice:amount(parts[2]),taxable:amount(parts[3]),rate:amount(parts[4])};
  }
  const tail=line.replace(/^\d+\s+/,'').match(/^(.+?)\s+([\d,.]+)\s+[₹]?([\d,.]+)\s+[₹]?([\d,.]+)(?:\s+([\d.]+)\s*%)?$/);
  if (!tail || !/[a-zA-Z]/.test(tail[1])) return null;
  return {description:tail[1],quantity:amount(tail[2]),unitPrice:amount(tail[3]),taxable:amount(tail[4]),rate:amount(tail[5])};
}
export function extractText(pages) {
  const fields={}, evidence={}, items=[];
  let inItems = false;
  for (const page of pages) {
    const lines=page.text.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
    for (const [index,line] of lines.entries()) {
      const match = matchField(line);
      if (match) {
        const [key,value] = match;
        if (fields[key]==null || fields[key]==='') {
          fields[key]=fieldValue(key,value);
          evidence[key]={source:'Page '+page.page,text:line,confidence:page.confidence??null,method:page.method};
        }
        continue;
      }
      if (/^(?:item|description|particulars|sr\.? no).*\b(?:qty|quantity)\b/i.test(line)) inItems=true;
      const item = (/^item\s*[:=]/i.test(line) || inItems) ? lineItem(line) : null;
      if (item) items.push({...item,source:'Page '+page.page+' · line '+(index+1)});
    }
  }
  if (!fields.currency && pages.some(p=>/₹|\bINR\b|\bRs\./i.test(p.text))) fields.currency='INR';
  return {fields, evidence, items};
}
export function readCSV(text) {
  const normalized=text.replace(/^\uFEFF/,'');
  const first=normalized.split(/\r?\n/)[0]??'';
  const delimiter=first.includes('\t')?'\t':(!first.includes(',')&&first.includes(';'))?';':',';
  const rows=[]; let row=[],value='',quoted=false;
  for (let i=0;i<normalized.length;i++) {
    const c=normalized[i];
    if (c==='"' && quoted && normalized[i+1]==='"') { value+='"'; i++; }
    else if (c==='"' && (quoted || value==='')) quoted=!quoted;
    else if (c===delimiter && !quoted) {row.push(value);value='';}
    else if ((c==='\r'||c==='\n') && !quoted) {
      if (c==='\r' && normalized[i+1]==='\n') i++;
      row.push(value); if(row.some(x=>x.trim())) rows.push(row);row=[];value='';
    } else value+=c;
  }
  if (quoted) throw new Error('A CSV field has an unclosed quotation mark.');
  row.push(value); if(row.some(x=>x.trim())) rows.push(row);
  return rows;
}
const itemKey = value => ({description:'description',item:'description',itemdescription:'description',product:'description',quantity:'quantity',qty:'quantity',unitprice:'unitPrice',unitrate:'unitPrice',price:'unitPrice',lineamount:'taxable',linetotal:'taxable',itemtaxable:'taxable',itemtaxrate:'rate',linegstrate:'rate'}[slug(value)]);
export function sheetInvoices(rows, label='Sheet') {
  if(rows.length<2) throw new Error('The file has no invoice data rows.');
  const headers=rows[0].map(value=>({field:tagMap.get(slug(value)),item:itemKey(value)}));
  if(!headers.some(header=>header.field==='number') || !headers.some(header=>header.field==='vendor')) throw new Error('Include Invoice Number and Vendor columns. See the sample CSV.');
  const groups=new Map();
  for(const [index,row] of rows.slice(1).entries()) {
    if (!row.some(value=>String(value??'').trim())) continue;
    const fields={},evidence={},item={};
    for(const [col,{field,item:part}] of headers.entries()) {
      const value=row[col];
      if(value==null||String(value).trim()==='') continue;
      if(field) {
        fields[field]=fieldValue(field,value);
        evidence[field]={source:label+' · row '+(index+2),method:'Structured cell',text:String(value),confidence:null};
      }
      if(part) item[part]=part==='description'?String(value):amount(value);
    }
    const key = fields.number ? norm(fields.vendor)+'/'+norm(fields.number) : 'row:'+index;
    if(!groups.has(key)) groups.set(key,{fields:{},evidence:{},items:[],conflicts:[]});
    const current=groups.get(key);
    for(const field of keys) {
      if(fields[field]==null||fields[field]==='') continue;
      if(current.fields[field]!=null && current.fields[field]!==fields[field]) current.conflicts.push(FIELD[field]+' differs across rows.');
      else {current.fields[field]=fields[field];current.evidence[field]=evidence[field];}
    }
    if(item.description || Object.keys(item).length) current.items.push({...item,source:label+' · row '+(index+2)});
  }
  return [...groups.values()];
}
function addCheck(record,agent,name,status,note) {
  record.checks.push({agent,name,status,note});
}
const blocking = record => record.checks.some(check=>check.status==='fail'||check.status==='review');
const dateValid = value => /^\d{4}-\d\d-\d\d$/.test(value??'') && Number.isFinite(Date.parse(value)) && new Date(value).toISOString().slice(0,10)===value;
const rupees = value => '₹'+Number(value).toLocaleString('en-IN',{maximumFractionDigits:2});
const gstin = /^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][0-9A-Z]Z[0-9A-Z]$/;
function similar(a,b) {
  if (!a || !b) return 0;
  let row=Array.from({length:b.length+1},(_,i)=>i);
  for (let i=1;i<=a.length;i++) {
    const next=[i];
    for(let j=1;j<=b.length;j++) next[j]=Math.min(row[j]+1,next[j-1]+1,row[j-1]+(a[i-1]!==b[j-1]?1:0));
    row=next;
  }
  return 1-row.at(-1)/Math.max(a.length,b.length);
}
function likelyVariant(a,b) {
  a=norm(a).slice(0,100); b=norm(b).slice(0,100);
  if (similar(a,b)<0.72) return false;
  const digits=text=>text.replace(/[^0-9]/g,'');
  const left=digits(a), right=digits(b);
  if (left&&left===right) return true;
  if (a.length!==b.length) return false;
  const changed=[...a].map((char,index)=>char===b[index]?-1:index).filter(index=>index>=0);
  const [i,j]=changed;
  if (changed.length===2 && j===i+1 && a[i]===b[j] && a[j]===b[i]) return true;
  return changed.length===1 && ['0o','1il','2z','5s','8b'].some(group=>group.includes(a[i])&&group.includes(b[i]));
}
function duplicate(record, history) {
  const f=record.fields;
  const candidates=history.filter(other=>other.id!==record.id && !['Rejected','Failed'].includes(other.status));
  for(const other of candidates) {
    const o=other.fields;
    if(record.hash && record.hash===other.hash) return {note:'Identical file fingerprint',id:other.id,score:100,number:o.number};
    if(!f.vendor || !f.number || !o.vendor || !o.number) continue;
    const sameVendor=(f.vendorGST && f.vendorGST===o.vendorGST)||norm(f.vendor)===norm(o.vendor);
    if(sameVendor && norm(f.number)===norm(o.number)) return {note:'Vendor and normalized invoice number match',id:other.id,score:100,number:o.number};
    if(sameVendor && f.total!=null && o.total!=null && minor(f.total)===minor(o.total) && dateValid(f.date) && f.date===o.date && likelyVariant(f.number,o.number)) return {note:'Same vendor, date and total with a similar invoice number',id:other.id,score:85,number:o.number};
  }
  return null;
}
function validation(record,config) {
  const f=record.fields,items=record.items,i=1,tolerance=minor(config.tolerance);
  const missing=['vendor','number','date','taxable','total'].filter(key=>f[key]==null||f[key]==='');
  addCheck(record,i,'Required fields',missing.length?'fail':'pass',missing.length?'Missing '+missing.map(key=>FIELD[key]).join(', '):'All required header fields are present.');
  const dates=dateValid(f.date)&&(!f.dueDate||(dateValid(f.dueDate)&&f.dueDate>=f.date));
  addCheck(record,i,'Dates',dates?'pass':'fail',dates?'Invoice and any due date are consistent.':'Check the invoice date and due date.');
  if (f.currency && f.currency!=='INR') addCheck(record,i,'Currency','review','The demo accounting rules are configured for INR.');
  if (!f.currency) addCheck(record,i,'Currency','review','Currency could not be confirmed. Select INR if it matches the source.');
  const numeric=['taxable','cgst','sgst','igst','total'].filter(key=>f[key]!=null);
  if(numeric.some(key=>!Number.isFinite(f[key])||f[key]<0||f[key]>1e10)) addCheck(record,i,'Amounts','fail','An amount is negative, invalid or exceeds the supported range.');
  record.expected=f.taxable==null?null:(minor(f.taxable)+['cgst','sgst','igst','charges'].reduce((sum,key)=>sum+minor(f[key]??0),0))/100;
  const totalOK=f.total!=null&&record.expected!=null&&Math.abs(minor(f.total)-minor(record.expected))<=tolerance;
  addCheck(record,i,'Invoice total',totalOK?'pass':'fail',record.expected==null||f.total==null?'A total is missing.':'Calculated '+rupees(record.expected)+' · invoice '+rupees(f.total)+'.');
  if (items.length) {
    const matches=items.every(item=>item.description && Number.isFinite(item.quantity)&&item.quantity>0&&Number.isFinite(item.unitPrice)&&item.unitPrice>=0&&Number.isFinite(item.taxable)&&Math.abs(minor(item.quantity*item.unitPrice)-minor(item.taxable))<=tolerance);
    const sum=items.reduce((value,item)=>value+minor(item.taxable??0),0);
    addCheck(record,i,'Line-item arithmetic',matches&&f.taxable!=null&&Math.abs(sum-minor(f.taxable))<=tolerance?'pass':'fail','Line items total '+rupees(sum/100)+' before tax.');
  } else addCheck(record,i,'Line-item arithmetic','review','No itemized rows could be confirmed. Add the line items from the source.');
}
function poCheck(record, config) {
  const f=record.fields, i=3;
  if(!f.po) {record.poStatus='Unavailable'; addCheck(record,i,'Purchase order','n/a','No PO number supplied. The demo allows non-PO invoices.');return;}
  const po=config.orders.find(order=>norm(order.number)===norm(f.po));
  if(!po) {record.poStatus='Unmatched';addCheck(record,i,'Purchase order','review','Purchase order '+f.po+' is absent from the demo register.');return;}
  const failed=[], invoiceItems=record.items;
  if(norm(po.vendor)!==norm(f.vendor)) failed.push('vendor differs');
  const used=new Set();
  for(const item of invoiceItems) {
    const index=po.items.findIndex((other,index)=>!used.has(index)&&norm(other.description)===norm(item.description));
    if(index<0) {failed.push('unmatched item '+item.description);continue;}
    used.add(index);
    const row=po.items[index];
    if(item.quantity>row.quantity || (row.received!=null && item.quantity>row.received)) failed.push('quantity exceeds ordered or received for '+item.description);
    if(Math.abs(minor(row.unitPrice)-minor(item.unitPrice))>minor(config.poTolerance)) failed.push('unit price differs for '+item.description);
  }
  if(!invoiceItems.length) failed.push('invoice lines unavailable');
  record.poStatus=failed.length?'Partially matched':'Matched';
  addCheck(record,i,'Purchase order',failed.length?'review':'pass',failed.length?failed.join('; '):'Vendor, invoice items, unit prices and available receipts match '+po.number+'.');
}
function gstCheck(record, config) {
  const f=record.fields,i=4,taxes=['cgst','sgst','igst'];
  if (dateValid(f.date)&&f.date<config.effectiveDate) addCheck(record,i,'Rule effective date','review','The invoice predates the configured rule set.');
  const present=taxes.some(key=>(f[key]??0)>0);
  const missing=[!f.vendorGST&&'supplier GSTIN',!f.buyerGST&&'buyer GSTIN',!/^\d\d$/.test(f.place??'')&&'place of supply code'].filter(Boolean);
  const format=[f.vendorGST,f.buyerGST].filter(Boolean).every(value=>gstin.test(value));
  addCheck(record,i,'GSTIN and place of supply',!format?'fail':present&&missing.length?'review':present?'pass':'n/a',!format?'A GSTIN does not match the configured format.':present&&missing.length?'Confirm '+missing.join(', ')+'.':present?'GSTIN format and place of supply are available.':'No positive GST was recorded.');
  const vendor=config.vendors.find(row=>norm(row.name)===norm(f.vendor));
  if(vendor?.gstin&&f.vendorGST&&vendor.gstin!==f.vendorGST) addCheck(record,i,'Vendor GSTIN','review','Supplier GSTIN differs from the vendor master.');
  if(!present && f.rate==null) {addCheck(record,i,'GST amounts','review','Confirm the tax treatment or supply an explicit 0% rate.');return;}
  if(f.taxable==null) {addCheck(record,i,'GST amounts','review','Confirm the taxable amount before applying the configured rules.');return;}
  const rates=record.items.map(item=>item.rate);
  const lineRates=rates.length>0&&rates.every(Number.isFinite);
  if(!lineRates&&f.rate==null) {addCheck(record,i,'GST amounts','review','GST rate was not extracted.');return;}
  const configured=(lineRates?rates:[f.rate]).every(rate=>config.rates.includes(rate));
  const expected=lineRates?record.items.reduce((sum,item)=>sum+minor((item.taxable??0)*item.rate/100),0):minor(f.taxable*f.rate/100);
  const outOfState=Boolean(f.vendorGST&&f.place&&f.vendorGST.slice(0,2)!==f.place);
  const cgst=minor(f.cgst??0),sgst=minor(f.sgst??0),igst=minor(f.igst??0);
  const byType=!present || (outOfState ? cgst===0&&sgst===0 : igst===0&&Math.abs(cgst-sgst)<=minor(config.tolerance));
  const ok=configured&&byType&&Math.abs(cgst+sgst+igst-expected)<=minor(config.tolerance);
  addCheck(record,i,'GST amounts',ok?'pass':'review',!configured?'One or more rates are outside the configured demonstration rules.':!byType?'The GST split differs from the configured place-of-supply check.':'Calculated GST '+rupees(expected/100)+' · invoice GST '+rupees((cgst+sgst+igst)/100)+'.');
}
function draft(record,config) {
  const f=record.fields;
  const base=(minor(f.taxable)+minor(f.charges??0))/100;
  if(base<0) {addCheck(record,5,'Journal balance','fail','The base amount plus charges is negative.');return;}
  const asset=record.items.some(item=>/\b(laptop|machinery|equipment|server)\b/i.test(item.description));
  const vendor=config.vendors.find(row=>norm(row.name)===norm(f.vendor));
  const account=asset?config.accounts.asset:vendor?.account||config.accounts.expense;
  const lines=[{account,debit:base,credit:0}];
  for(const key of ['cgst','sgst','igst']) if(f[key]>0) lines.push({account:config.accounts[key],debit:f[key],credit:0});
  const rounding=minor(f.total)-minor(record.expected);
  if(rounding) lines.push({account:'6990 · Invoice rounding',debit:Math.max(0,rounding)/100,credit:Math.max(0,-rounding)/100});
  lines.push({account:config.accounts.payable+' / '+f.vendor,debit:0,credit:f.total});
  const balanced=lines.reduce((sum,line)=>sum+minor(line.debit)-minor(line.credit),0)===0;
  addCheck(record,5,'Journal balance',balanced?'pass':'fail',balanced?'Debits and credits balance to the paise.':'The draft journal is out of balance.');
  if(balanced) {
    record.journal=lines;
    record.classification=asset?'Equipment keyword matched. Confirm capitalization during review.':vendor?.account?'Account from the demo vendor master.':'Default operating expense account. Confirm classification during review.';
  }
}
export function runInvoice(input, history, config, prior) {
  const started=performance.now();
  const now=new Date().toISOString();
  const record={
    ...input, id:prior?.id??crypto.randomUUID(), fields:{...input.fields},items:input.items??[], evidence:input.evidence??{},
    created:prior?.created??input.demoDate??now, updated:now, activity:[...(prior?.activity??[])], checks:[], journal:[],
    duplicate:null,poStatus:'Pending', status:'Processing', decision:null, ruleVersion:config.ruleVersion
  };
  const trace=(index,state,message)=>record.activity.push({time:new Date().toISOString(),agent:AGENTS[index],state,message});
  const unreadable=input.readError || !Object.values(record.fields).some(value=>value!=null&&value!=='');
  if(unreadable) {
    record.status='Failed';
    addCheck(record,0,'Extract document','fail',input.readError||'No usable invoice fields were found.');
    trace(0,'Failed',record.checks[0].note);
    trace(6,'Routed','Manual correction or a clearer document is required.');
    record.duration=Math.round(performance.now()-started)+(input.readMs??0);
    return record;
  }
  const lowEvidence=Object.values(record.evidence).some(item=>Number.isFinite(item.confidence)&&item.confidence<70);
  addCheck(record,0,'Extract document',lowEvidence?'review':'pass',lowEvidence?'At least one field came from a low-confidence OCR page. Confirm the extracted values.':'Extracted '+Object.keys(record.fields).length+' fields and '+record.items.length+' line items.');
  for(const conflict of new Set(input.conflicts??[])) addCheck(record,0,'Spreadsheet consistency','review',conflict);
  trace(0,lowEvidence?'Review':'Completed',record.checks[0].note);
  const step=(index,run,summary)=>{
    run(); const checks=record.checks.filter(check=>check.agent===index);
    trace(index,checks.some(check=>['fail','review'].includes(check.status))?'Review':'Completed',summary??checks.map(check=>check.note).join(' '));
  };
  step(1,()=>validation(record,config));
  step(2,()=>{
    record.duplicate=duplicate(record,history);
    addCheck(record,2,'Duplicate check',record.duplicate?'review':'pass',record.duplicate?record.duplicate.note+' · '+(record.duplicate.number||record.duplicate.id):'No exact or probable match in this workspace.');
  });
  step(3,()=>poCheck(record,config));
  step(4,()=>gstCheck(record,config));
  if(!blocking(record)) step(5,()=>draft(record,config));
  else trace(5,'Paused','Draft generation is paused until the findings are resolved.');
  record.status=record.journal.length&&!blocking(record)?'Draft ready':'Needs review';
  trace(6,'Routed',record.status==='Draft ready'?'Draft ready for human approval.':'Sent to the exception queue.');
  record.duration=Math.round(performance.now()-started)+(input.readMs??0);
  return record;
}
export function reviewInvoice(record,action,note,actor='Demo reviewer') {
  if(!['Draft ready','Needs review','Failed','Correction requested'].includes(record.status)) throw new Error('This invoice has already reached a final decision.');
  if(action==='approve'&&(record.status!=='Draft ready'||!record.journal.length||blocking(record)||record.journal.reduce((sum,line)=>sum+minor(line.debit)-minor(line.credit),0)!==0)) throw new Error('Only a balanced draft that passed its checks can be approved.');
  if(!['approve','reject','correct'].includes(action)) throw new Error('Unknown review action.');
  if(action!=='approve'&&!note.trim()) throw new Error('Enter a reason for this review decision.');
  const status={approve:'Approved',reject:'Rejected',correct:'Correction requested'}[action];
  const time=new Date().toISOString();
  return {...record,status,updated:time,decision:{status,note,actor,time},activity:[...record.activity,{time,agent:actor,state:status,message:note||'Balanced draft approved for export.'}]};
}
export function journalRows(record) {
  if (record.status!=='Approved'||!record.journal.length) throw new Error('Approve the draft before exporting journal entries.');
  return record.journal.map(line=>[record.fields.number,record.fields.date,line.account,line.debit.toFixed(2),line.credit.toFixed(2)]);
}
