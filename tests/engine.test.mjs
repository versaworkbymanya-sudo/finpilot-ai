import assert from 'node:assert/strict';
import {test} from 'node:test';
import fs from 'node:fs';
import {DEFAULTS, extractText, readCSV, sheetInvoices, runInvoice, reviewInvoice, journalRows, minor} from '../dist/engine.mjs';
import {example,starterRecords} from '../dist/demo.mjs';
import {toCSV,toExcel,toPDF} from '../dist/exports.mjs';
import {createRequire} from 'node:module';

const require=createRequire(import.meta.url);
globalThis.JSZip=require('../dist/vendor/jszip.min.js');
globalThis.PDFLib=require('../dist/vendor/pdf-lib.min.js');
const workbookLib=require('../dist/vendor/xlsx.full.min.js');
const sample=name=>fs.readFileSync(new URL('../dist/samples/'+name,import.meta.url));

test('labelled structured data, split results and balanced approved drafts',()=>{
  const cases=JSON.parse(sample('labelled-invoice-cases.json'));
  const records=[], subsets={development:{total:0,passed:0},evaluation:{total:0,passed:0}};
  let hits=0, flags=0, positive=0, journals=0, balanced=0, fieldsCompared=0, fieldsCorrect=0;
  for(const row of cases){
    const input=sheetInvoices([Object.keys(row.values),Object.values(row.values)])[0];
    const record=runInvoice(input,records,DEFAULTS);
    records.push(record);
    const subset=subsets[row.split];
    subset.total++;
    if(record.status===row.expects)subset.passed++;
    if(row.label==='duplicate')positive++;
    if(record.duplicate){flags++;if(row.label==='duplicate')hits++;}
    if(record.journal.length){
      journals++;
      if(record.journal.reduce((total,line)=>total+minor(line.debit)-minor(line.credit),0)===0)balanced++;
    }
    for(const [field,header] of Object.entries({vendor:'Vendor',vendorGST:'Supplier GSTIN',buyer:'Buyer',buyerGST:'Buyer GSTIN',number:'Invoice Number',date:'Invoice Date',po:'PO Number',place:'Place of supply',currency:'Currency',taxable:'Taxable Amount',rate:'GST Rate',cgst:'CGST',sgst:'SGST',igst:'IGST',total:'Invoice Total'})){
      const truth=row.values[header];
      fieldsCompared++;
      if((record.fields[field]??'')===truth)fieldsCorrect++;
    }
  }
  assert.equal(cases.length,110);
  for(const split of Object.values(subsets))assert.equal(split.total,split.passed);
  assert.equal(hits,flags);assert.equal(hits,positive);
  assert.equal(journals,50);assert.equal(journals,balanced);
  assert.equal(fieldsCompared,fieldsCorrect);
  console.log('Structured case measurements',JSON.stringify({subsets,hits,flags,positive,journals,balanced,fieldsCompared,fieldsCorrect}));
});

test('exception holds, corrections, approval and export',()=>{
  const input=example({number:'TEST-1',total:14500});
  const invalid=runInvoice(input,[],DEFAULTS);
  assert.equal(invalid.status,'Needs review');
  assert.throws(()=>reviewInvoice(invalid,'approve',''));
  const requested=reviewInvoice(invalid,'correct','Confirm the invoice total.');
  assert.equal(requested.status,'Correction requested');
  const fixed=runInvoice({...input,fields:{...input.fields,total:14160}},[requested],DEFAULTS,requested);
  assert.equal(fixed.id,requested.id);
  assert.ok(fixed.activity.length>invalid.activity.length);
  assert.equal(fixed.status,'Draft ready');
  assert.throws(()=>journalRows(fixed));
  const approved=reviewInvoice(fixed,'approve','Confirmed');
  assert.equal(approved.status,'Approved');
  assert.equal(journalRows(approved).length,4);
  assert.throws(()=>reviewInvoice(approved,'reject','reason'));
});

test('distinct invoice sequences, normalized and fuzzy duplicates, file hashes',()=>{
  const old=runInvoice({...example({number:'VEN-01234'}),hash:'abc'},[],DEFAULTS);
  assert.equal(runInvoice(example({number:'VEN-01235'}),[old],DEFAULTS).duplicate,null);
  assert.equal(runInvoice(example({number:'ven01234'}),[old],DEFAULTS).duplicate.score,100);
  assert.equal(runInvoice(example({number:'VEN-O1234'}),[old],DEFAULTS).duplicate.score,85);
  assert.equal(runInvoice(example({number:'VEN-01243'}),[old],DEFAULTS).duplicate.score,85);
  assert.match(runInvoice({...example({number:'OTHER-9901'}),hash:'abc'},[old],DEFAULTS).duplicate.note,/fingerprint/);
});

test('PO / receipt mismatch, unavailable / unmatched and GST routing',()=>{
  assert.equal(runInvoice(example(),[],DEFAULTS).poStatus,'Matched');
  assert.equal(runInvoice(example({po:'PO-404'}),[],DEFAULTS).poStatus,'Unmatched');
  assert.equal(runInvoice(example({po:''}),[],DEFAULTS).poStatus,'Unavailable');
  const local=structuredClone(DEFAULTS);
  local.orders[0].items[0].received=2;
  assert.equal(runInvoice(example(),[],local).poStatus,'Partially matched');
  const wrongGST=runInvoice(example({cgst:0,sgst:0,igst:2160}),[],DEFAULTS);
  assert.ok(wrongGST.checks.some(c=>c.agent===4&&c.status==='review'));
  const past=runInvoice(example({date:'2025-12-29'}),[],DEFAULTS);
  assert.ok(past.checks.some(c=>c.name==='Rule effective date'&&c.status==='review'));
});

test('text parser, OCR confidence and unreadable input',()=>{
  const text='Vendor: Example\nInvoice Number: AB-104\nInvoice Date: 25/11/2026\nCurrency: INR\nTaxable Value: 120\nGST Rate: 0\nGrand Total: 120\nDescription Qty Unit price Amount\nWidget 2 60 120 0%';
  const input=extractText([{text,page:1,method:'OCR',confidence:45}]);
  assert.deepEqual(input.items.map(i=>i.taxable),[120]);
  assert.equal(input.fields.date,'2026-11-25');
  assert.equal(input.evidence.total.confidence,45);
  assert.equal(runInvoice(input,[],DEFAULTS).status,'Needs review');
  assert.equal(runInvoice({fields:{},readError:'Invalid upload'},[],DEFAULTS).status,'Failed');
});

test('structured CSV, grouped line rows, repeated field differences, legacy Excel',()=>{
  assert.deepEqual(readCSV('\uFEFF"a","b"\r\n"comm,a","say ""hi"""'),[['a','b'],['comm,a','say "hi"']]);
  assert.throws(()=>readCSV('x,y\n"bad'));
  assert.equal(sheetInvoices(readCSV(sample('invoice-template.csv').toString())).length,2);
  const same=sheetInvoices([['Vendor','Invoice number','Invoice total','Item description','Quantity','Unit price','Line amount'],['AB','ABC',2,'Product A',1,1,1],['AB','ABC',3,'Product B',1,1,1]]);
  assert.equal(same.length,1);assert.equal(same[0].items.length,2);assert.equal(same[0].conflicts.length,1);
  const workbook=workbookLib.read(sample('invoice-legacy.xls'),{type:'buffer'});
  const rows=workbookLib.utils.sheet_to_json(workbook.Sheets[workbook.SheetNames[0]],{header:1});
  assert.equal(sheetInvoices(rows)[0].fields.number,'DEMO-1009');
});

test('export report formats round trip and spreadsheet formula text is neutralized',async()=>{
  assert.deepEqual(readCSV(toCSV([['Hello, India','=1+1',12]])),[['Hello, India',"'=1+1",'12']]);
  const xlsx=await toExcel([['Supplier','Amount'],['A & B',99]]);
  const book=workbookLib.read(await xlsx.arrayBuffer(),{type:'array'});
  assert.deepEqual(workbookLib.utils.sheet_to_json(book.Sheets.Invoices,{header:1}),[['Supplier','Amount'],['A & B',99]]);
  const report=await toPDF(starterRecords());
  const pdf=await globalThis.PDFLib.PDFDocument.load(report);
  assert.ok(pdf.getPageCount()>=1);
});
