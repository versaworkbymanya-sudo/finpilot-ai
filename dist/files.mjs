import {extractText, readCSV, sheetInvoices} from './engine.mjs';
import * as pdfjs from './vendor/pdf/pdf.mjs';

const here=new URL('.',import.meta.url);
const url=path=>new URL(path,here).href;
pdfjs.GlobalWorkerOptions.workerSrc=url('vendor/pdf/pdf.worker.mjs');
const vendorOCR=url('vendor/ocr/');
let worker;
let notify=()=>{};
function getOCR() {
  if(worker) return worker;
  let timeout;
  let pending;
  worker=new Promise((resolve,reject)=>{
    timeout=setTimeout(()=>reject(new Error('OCR took too long to start. Try a smaller or clearer scan.')),15000);
    pending=globalThis.Tesseract.createWorker('eng',1,{
      corePath:vendorOCR+'tesseract-core-lstm.js',
      workerPath:vendorOCR+'worker.min.js',
      workerBlobURL:false,
      langPath:vendorOCR.slice(0,-1),
      cacheMethod:'none',
      errorHandler:error=>reject(new Error('OCR could not start: '+String(error).slice(0,200))),
      logger:message=>{
        const text=message.status==='recognizing text'?'Reading scan':message.status;
        if(text)notify(text.replace(/^./,letter=>letter.toUpperCase())+' · '+Math.round((message.progress??0)*100)+'%');
      }
    });
    pending.then(resolve,reject);
  }).catch(error=>{
    worker=null;
    pending?.then(active=>active.terminate(),()=>{});
    throw error;
  }).finally(()=>clearTimeout(timeout));
  return worker;
}
export async function closeOCR() {
  if(!worker)return;
  const active=worker;worker=null;
  try {await (await active).terminate();} catch {}
}
async function ocr(input,page) {
  const recognize=await getOCR();
  let timer;
  try {
    const {data}=await Promise.race([recognize.recognize(input),new Promise((_,reject)=>{
      timer=setTimeout(()=>reject(new Error('OCR timed out. Try a smaller or clearer file.')),30000);
    })]);
    return {page,text:data.text,confidence:data.confidence,method:'OCR'};
  } catch(error) {
    await closeOCR();
    throw error;
  } finally {clearTimeout(timer);}
}
function canvas(width,height) {
  const output=document.createElement('canvas'); output.width=width;output.height=height;
  return output;
}
async function imagePages(file) {
  const bmp=await createImageBitmap(file);
  const scale=Math.min(1,2400/Math.max(bmp.width,bmp.height));
  const el=canvas(Math.round(bmp.width*scale),Math.round(bmp.height*scale));
  el.getContext('2d',{alpha:false}).drawImage(bmp,0,0,el.width,el.height);
  bmp.close();
  try {return [await ocr(el,1)];}
  finally {el.width=0;el.height=0;}
}
function textLines(items) {
  const lines=[];
  for(const item of items) {
    if(!item.str?.trim()) continue;
    const y=item.transform[5];
    let line=lines.find(x=>Math.abs(x.y-y)<3);
    if(!line) {line={y,parts:[]};lines.push(line);}
    line.parts.push({x:item.transform[4],text:item.str.trim()});
  }
  return lines.sort((a,b)=>b.y-a.y).map(line=>line.parts.sort((a,b)=>a.x-b.x).map(part=>part.text).join(' ')).join('\n');
}
async function pdfPages(buffer) {
  const loading=pdfjs.getDocument({
    data:new Uint8Array(buffer), cMapUrl:url('vendor/pdf/cmaps/'), cMapPacked:true, wasmUrl:url('vendor/pdf/wasm/'),
    standardFontDataUrl:url('vendor/pdf/standard_fonts/'), isEvalSupported:false, stopAtErrors:true
  });
  const pages=[];
  try {
    const pdf=await loading.promise;
    if(pdf.numPages>30) throw new Error('The demo accepts PDFs of up to 30 pages.');
    for(let n=1;n<=pdf.numPages;n++) {
      notify('Reading page '+n+' of '+pdf.numPages);
      const page=await pdf.getPage(n);
      try {
        const content=await page.getTextContent();
        const text=textLines(content.items);
        if(text.replace(/\s/g,'').length>=60) pages.push({page:n,text,method:'PDF text',confidence:null});
        else {
          const original=page.getViewport({scale:1});
          const viewport=page.getViewport({scale:Math.min(2.6,2200/Math.max(original.width,original.height))});
          const raster=canvas(Math.ceil(viewport.width),Math.ceil(viewport.height));
          try {
            await page.render({canvasContext:raster.getContext('2d',{alpha:false}),viewport}).promise;
            pages.push(await ocr(raster,n));
          } finally {raster.width=0;raster.height=0;}
        }
      } finally {page.cleanup();}
    }
    return pages;
  } finally {await loading.destroy();}
}
function xml(text) {
  const doc=new DOMParser().parseFromString(text,'text/xml');
  if(doc.querySelector('parsererror')) throw new Error('An Excel worksheet is damaged.');
  return doc;
}
const elements=(node,tag)=>Array.from(node.getElementsByTagNameNS('*',tag));
function column(address) {
  return [...(address.match(/^[A-Z]+/)?.[0]??'A')].reduce((n,c)=>n*26+c.charCodeAt(0)-64,0)-1;
}
export async function readWorkbook(data) {
  const zip=await globalThis.JSZip.loadAsync(data);
  const manifest=zip.file('xl/workbook.xml'), rel=zip.file('xl/_rels/workbook.xml.rels');
  if(!manifest||!rel) throw new Error('This file is not a supported Excel workbook.');
  const catalog=xml(await manifest.async('string'));
  const strings=zip.file('xl/sharedStrings.xml');
  const lookup=strings?elements(xml(await strings.async('string')),'si').map(row=>elements(row,'t').map(item=>item.textContent).join('')):[];
  const relations=new Map(elements(xml(await rel.async('string')),'Relationship').map(node=>[node.getAttribute('Id'),node.getAttribute('Target')]));
  const sheets=[];
  for(const sheet of elements(catalog,'sheet')) {
    const target=relations.get(sheet.getAttribute('r:id'));
    if(!target)continue;
    const path=target.startsWith('/')?target.slice(1):'xl/'+target;
    const entry=zip.file(path);
    if(!entry)continue;
    const rows=elements(xml(await entry.async('string')),'row').map(row=>{
      const values=[];
      for (const cell of elements(row,'c')) {
        const index=column(cell.getAttribute('r')??'A1');
        const type=cell.getAttribute('t');
        const value=elements(cell,'v')[0]?.textContent??'';
        values[index]=type==='s'?(lookup[Number(value)]??''):type==='inlineStr'?elements(cell,'t').map(t=>t.textContent).join(''):value;
      }
      return values;
    }).filter(row=>row.some(value=>String(value??'').trim()));
    if(rows.length>1) sheets.push({name:sheet.getAttribute('name')||'Sheet',rows});
  }
  if(!sheets.length) throw new Error('The workbook contains no populated data sheets.');
  return sheets;
}
function legacySheets(buffer) {
  const XLSX=globalThis.XLSX;
  const bytes=new Uint8Array(buffer);
  if(![0xd0,0xcf,0x11,0xe0].every((value,i)=>bytes[i]===value) && ![0x09,0x02,0x04,0x08].includes(bytes[0])) throw new Error('This file is not a supported .xls workbook.');
  const book=XLSX.read(buffer,{type:'array',sheetRows:25001});
  return book.SheetNames.map(name=>{
    const rows=XLSX.utils.sheet_to_json(book.Sheets[name],{header:1,raw:true,defval:'',blankrows:false});
    if(rows.length>25000) throw new Error('Legacy Excel worksheets can contain at most 25,000 rows in the demo.');
    return {name,rows};
  });
}
export async function readFile(file,change=()=>{}) {
  notify=change;
  const start=performance.now(), ext=file.name.split('.').pop().toLowerCase();
  let hash=null;
  try {
    if(!['pdf','png','jpg','jpeg','xlsx','xls','csv'].includes(ext)) throw new Error('Choose a PDF, JPG, PNG, XLSX, XLS or CSV file.');
    if(file.size>20*1024*1024) throw new Error('This file exceeds the 20 MB limit.');
    const buffer=await file.arrayBuffer();
    hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',buffer)),x=>x.toString(16).padStart(2,'0')).join('');
    let records;
    if(ext==='csv') records=sheetInvoices(readCSV(new TextDecoder().decode(buffer)),'CSV');
    else if(ext==='xlsx'||ext==='xls') {
      const sheets=ext==='xlsx'?await readWorkbook(buffer):legacySheets(buffer);
      records=[];
      for(const sheet of sheets) {
        try {records.push(...sheetInvoices(sheet.rows,sheet.name));}
        catch(error) {records.push({fields:{},items:[],evidence:{},readError:sheet.name+': '+error.message});}
      }
    } else {
      const pages=ext==='pdf'?await pdfPages(buffer):await imagePages(file);
      const extracted=extractText(pages);
      records=[{...extracted,previewText:pages.map(page=>page.text).join('\n\n').slice(0,12000)}];
    }
    if(!records.length) throw new Error('No populated invoice rows were found.');
    return records.map((input,index)=>({...input,hash:records.length===1?hash:hash+':'+index,filename:file.name,format:ext.toUpperCase(),readMs:Math.round((performance.now()-start)/records.length)}));
  } catch (error) {
    return [{filename:file.name,format:ext.toUpperCase(),fields:{},items:[],evidence:{},hash,readMs:Math.round(performance.now()-start),readError:error?.name==='PasswordException'?'This PDF is password protected. Unlock a synthetic copy first.':error?.message||'This document could not be read.'}];
  }
}
