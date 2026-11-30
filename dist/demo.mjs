import {DEFAULTS,runInvoice,reviewInvoice} from './engine.mjs';

export function example({vendor=0,number='INV-2608',date='2026-11-24',total,lineTotal,po,items,place,cgst,sgst,igst}={}) {
  const supplier=DEFAULTS.vendors[vendor], order=DEFAULTS.orders[vendor];
  const sourceItems=items??order.items.map(({description,quantity,unitPrice})=>({description,quantity,unitPrice,taxable:lineTotal??quantity*unitPrice,rate:18,source:'Demo invoice'}));
  const taxable=order.items.reduce((sum,item)=>sum+item.quantity*item.unitPrice,0);
  const interstate=vendor===1;
  const fields={vendor:supplier.name,vendorGST:supplier.gstin,buyer:'Bluebird Retail Studio',buyerGST:'23DDDDD4000D1Z4',number,date,
    po:po??order.number,place:place??'23',currency:'INR',taxable,rate:18,cgst:cgst??(interstate?0:taxable*.09),sgst:sgst??(interstate?0:taxable*.09),igst:igst??(interstate?taxable*.18:0),charges:0,total:total??taxable*1.18};
  const evidence=Object.fromEntries(Object.entries(fields).map(([key,value])=>[key,{source:'Page 1',method:'Synthetic invoice',text:String(value),confidence:null}]));
  return {fields,items:sourceItems,evidence,format:'DEMO',filename:number+'.pdf',demoDate:date+'T12:00:00Z'};
}
export function starterRecords(config=DEFAULTS) {
  const records=[];
  const add=(args,action,note)=>{
    let record=runInvoice(example(args),records,config);
    if(action) record=reviewInvoice(record,action,note);
    records.push(record);
  };
  add({number:'INV-2401',date:'2026-10-08'},'approve','Matched the purchase order.');
  add({number:'INV-2402',vendor:1,date:'2026-10-18'},'approve','Confirmed the journal classification.');
  add({number:'INV-2403',vendor:2,date:'2026-10-26'},'approve','Reviewed the invoice and ledger accounts.');
  add({number:'INV-2404',vendor:2,date:'2026-11-06',po:'PO-9999'});
  add({number:'INV-2405',vendor:1,date:'2026-11-14'});
  add({number:'INV-2402',vendor:1,date:'2026-10-18'});
  add({number:'INV-2407',vendor:2,date:'2026-11-19',total:12400},'correct','Confirm the final invoice total against the source.');
  add({number:'INV-2408',date:'2026-11-24'});
  add({number:'INV-2409',vendor:2,date:'2026-11-26'},'approve','Purchase order and quantities verified.');
  return records;
}
