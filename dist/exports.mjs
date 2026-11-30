const esc=value=>String(value??'').replace(/[<>&"']/g,c=>({'<':'&lt;','>':'&gt;','&':'&amp;','"':'&quot;',"'":'&apos;'}[c]));
export function toCSV(rows) {
  return '\uFEFF'+rows.map(row=>row.map(value=>{
    let text=String(value??'');
    if(typeof value==='string'&&/^\s*[=+@-]/.test(text)&&!/^[-+]?\d+(?:\.\d+)?$/.test(text.trim()))text="'"+text;
    return '"'+text.replaceAll('"','""')+'"';
  }).join(',')).join('\r\n');
}
const spreadsheetNS='http://schemas.openxmlformats.org/spreadsheetml/2006/main';
const officeNS='http://schemas.openxmlformats.org/officeDocument/2006/relationships';
const packageNS='http://schemas.openxmlformats.org/package/2006/relationships';
function col(i) {
  return i<26?String.fromCharCode(65+i):col(Math.floor(i/26)-1)+col(i%26);
}
export async function toExcel(rows) {
  const zip=new globalThis.JSZip();
  zip.file('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>');
  zip.file('_rels/.rels','<Relationships xmlns="'+packageNS+'"><Relationship Id="rId1" Type="'+officeNS+'/officeDocument" Target="xl/workbook.xml"/></Relationships>');
  zip.file('xl/workbook.xml','<workbook xmlns="'+spreadsheetNS+'" xmlns:r="'+officeNS+'"><sheets><sheet name="Invoices" sheetId="1" r:id="rId1"/></sheets></workbook>');
  zip.file('xl/_rels/workbook.xml.rels','<Relationships xmlns="'+packageNS+'"><Relationship Id="rId1" Type="'+officeNS+'/worksheet" Target="worksheets/sheet1.xml"/></Relationships>');
  const cells=rows.map((row,index)=>'<row r="'+(index+1)+'">'+row.map((value,j)=>{
    const id=col(j)+(index+1);
    return typeof value==='number'&&Number.isFinite(value)?'<c r="'+id+'"><v>'+value+'</v></c>':'<c r="'+id+'" t="inlineStr"><is><t xml:space="preserve">'+esc(value)+'</t></is></c>';
  }).join('')+'</row>').join('');
  zip.file('xl/worksheets/sheet1.xml','<worksheet xmlns="'+spreadsheetNS+'"><sheetData>'+cells+'</sheetData></worksheet>');
  return zip.generateAsync({type:'blob',mimeType:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'});
}
const clean=value=>String(value??'').replace(/₹/g,'INR ').replace(/[^ -~]/g,' ');
export async function toPDF(records) {
  const {PDFDocument,StandardFonts,rgb}=globalThis.PDFLib;
  const pdf=await PDFDocument.create();
  const normal=await pdf.embedFont(StandardFonts.Helvetica), bold=await pdf.embedFont(StandardFonts.HelveticaBold);
  let page,y;
  function addPage() {
    page=pdf.addPage([595,842]);
    page.drawRectangle({x:0,y:755,width:595,height:87,color:rgb(.09,.15,.27)});
    page.drawText('FinPilot AI  |  Accounts payable report',{x:44,y:800,font:bold,size:20,color:rgb(1,1,1)});
    page.drawText('Portfolio demo - '+new Date().toISOString().slice(0,10),{x:44,y:776,font:normal,size:11,color:rgb(.79,.84,.95)});
    y=724;
  }
  function line(value,font=normal,size=10) {
    const words=clean(value).match(/.{1,95}(?:\s|$)|.{1,95}/g)??[''];
    for(const text of words) {
      if(y<48)addPage();
      page.drawText(text.trim(),{x:44,y,font,size,color:rgb(.11,.17,.26)});
      y-=size+7;
    }
  }
  addPage();
  line('Invoices: '+records.length+'    Approved: '+records.filter(r=>r.status==='Approved').length+'    Open exceptions: '+records.filter(r=>['Needs review','Failed','Correction requested'].includes(r.status)).length,bold,11);
  y-=12;
  for(const record of records) {
    line((record.fields.number||record.filename)+'  |  '+(record.fields.vendor||'Unknown supplier')+'  |  '+record.status,bold,11);
    line('Invoice date: '+(record.fields.date||'-')+'   Amount: '+(record.fields.total==null?'-':'INR '+record.fields.total.toFixed(2))+'   PO: '+record.poStatus);
    for(const check of record.checks.filter(c=>['review','fail'].includes(c.status))) line(check.name+' - '+check.note);
    if(record.decision)line('Review: '+record.decision.actor+' - '+(record.decision.note||record.decision.status));
    y-=10;
  }
  return pdf.save();
}
export function download(value,name,type='text/plain') {
  const link=document.createElement('a');
  const href=URL.createObjectURL(value instanceof Blob?value:new Blob([value],{type}));
  link.href=href;link.download=name;link.click();
  setTimeout(()=>URL.revokeObjectURL(href),1000);
}
