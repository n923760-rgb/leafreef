'use strict';
// Administration input, catalog and report helpers. No network or startup side effects.
function toHalalas(value,required=false){
  const txt=String(value??'').trim();
  if(!txt){if(required)throw Error('أدخل المبلغ المطلوب');return null;}
  if(!/^\d+(\.\d{1,2})?$/.test(txt))throw Error('المبلغ غير صالح؛ استخدم ريالًا وهللات (منزلتين كحد أقصى)');
  return Math.round(Number(txt)*100);
}
function weightValue(value,unit){
  const text=String(value??'').trim();let n;
  if(unit==='كجم'){
    if(!/^\d+(?:\.\d{1,3})?$/.test(text))throw Error('أدخل الوزن بالكيلوجرام حتى ثلاث خانات عشرية');
    const [whole,fraction='']=text.split('.');n=Number(whole)*1000+Number(fraction.padEnd(3,'0'));
  }else{
    if(!/^\d+(?:\.0+)?$/.test(text))throw Error('أدخل وزنًا صحيحًا بالجرام أو عددًا صحيحًا');
    n=Number(text);
  }
  if(!Number.isSafeInteger(n)||n<1||n>50000)throw Error('الوزن من 1 جرام إلى 50 كجم، أو عدد صحيح للبوكس');
  return n;
}
function formatWeight(weight,unit){return unit==='جم'&&weight>=1000?(weight/1000)+' كجم':weight+' '+unit;}
function weightEditor(weight,unit){const kg=unit!=='بوكس'&&weight>=1000;return {unit:unit==='بوكس'?'بوكس':kg?'كجم':'جم',value:kg?weight/1000:weight};}
function weightLimits(input,unit){input.min=unit==='كجم'?'0.001':'1';input.max=unit==='كجم'?'50':'50000';input.step=unit==='كجم'?'0.001':'1';input.dataset.unit=unit;}
function changeWeightUnit(input,unit){
  const previous=input.dataset.unit||'جم';
  if(input.value&&previous!=='بوكس'&&unit!=='بوكس'){
    try{const grams=weightValue(input.value,previous);input.value=unit==='كجم'?grams/1000:grams;}catch{}
  }
  weightLimits(input,unit);
}
function productDescriptionDraft(name,weight,unit){const title=String(name).trim();if(title.length<2)throw Error('أدخل اسم المنتج أولًا');return title+'. '+(unit==='بوكس'?'العبوة الأساسية: ':'وزن العبوة الأساسية: ')+formatWeight(weight,unit)+'.';}

function catalogNameKey(value){
  return String(value??'').normalize('NFKC').replace(/[\u064b-\u065f\u0670\u0640]/g,'').replace(/[أإآٱ]/g,'ا').replace(/ى/g,'ي').replace(/\s+/g,' ').trim().toLocaleLowerCase('ar');
}
function catalogDuplicateMatches(products,draft){
  if(!draft?.name||!draft?.cat||!draft?.unit||!Number.isInteger(draft.weight)||draft.weight<1)return [];
  const name=catalogNameKey(draft.name);
  if(!name)return [];
  return products.filter(p=>p.id!==draft.id&&p.cat===draft.cat&&p.unit===draft.unit&&p.weight===draft.weight&&catalogNameKey(p.name)===name);
}
function catalogDuplicateCount(products){
  const groups=new Map();
  for(const p of products){
    if(p.archived||!p.name||!p.cat||!p.unit||!Number.isInteger(p.weight)||p.weight<1)continue;
    const key=JSON.stringify([p.cat,p.unit,p.weight,catalogNameKey(p.name)]);
    groups.set(key,(groups.get(key)||0)+1);
  }
  return [...groups.values()].reduce((total,n)=>total+Math.max(0,n-1),0);
}
function catalogContentSummary(categories,products){const active=categories.filter(c=>!c.archived&&c.enabled!==0),ids=new Set(active.map(c=>c.id)),visible=products.filter(p=>!p.archived&&p.enabled&&p.price_approved&&p.price_halalas>0&&ids.has(p.cat));return {missingDescriptions:visible.filter(p=>!String(p.description||'').trim()).length,missingPhotos:visible.filter(p=>!p.image).length,emptyCategories:active.filter(c=>!visible.some(p=>p.cat===c.id)).length,duplicateProducts:catalogDuplicateCount(products.filter(p=>categories.some(c=>c.id===p.cat&&!c.archived)))};}
function inventoryStatus(p){
  const o=p.options||{},entries=[...(o.package_mode==='explicit'?[]:[{name:'العبوة الأساسية',stock:o.stock}]),...(o.variants||[]).filter(v=>v.enabled)];
  return entries.filter(v=>Number.isInteger(v.stock)&&v.stock>=0&&v.stock<=5).map(v=>({name:v.name,stock:v.stock,empty:v.stock===0}));
}
function productPreviewMarkup(v){
  return `<div class="previewProductCard">${v.image?`<img src="${esc(v.image)}" alt="معاينة صورة المنتج">`:''}<h3>${esc(v.name||'اسم المنتج')}</h3><p>${esc(v.category)} · ${esc(v.weight)} ${esc(v.unit)}</p><strong>${v.price?esc(v.price)+' ر.س':'السعر غير محدد'}</strong><p>${esc(v.description||'لا يوجد وصف بعد')}</p><small>معاينة للتعديلات الحالية قبل الحفظ</small></div>`;
}
function preparationSummary(orders){
  const groups=new Map(),deliverySlots=new Map();let orderCount=0,invalid=0;
  for(const o of orders){
    if(['delivered','canceled'].includes(o.fulfilment_status))continue;
    orderCount++;const slot=o.delivery_date?`${o.delivery_city||''} ${o.delivery_date} ${o.delivery_window_start||''}–${o.delivery_window_end||''}`.trim():'بلا موعد محفوظ';deliverySlots.set(slot,(deliverySlots.get(slot)||0)+1);let lines;try{lines=JSON.parse(o.items_json);if(!Array.isArray(lines))throw Error();}catch{invalid++;continue;}
    for(const x of lines){
      if(!x||!Number.isInteger(x.quantity)||x.quantity<1||!Number.isInteger(x.weight)||x.weight<1||!x.name){invalid++;continue;}
      const rawMods=x.modifiers??[];if(!Array.isArray(rawMods)||rawMods.some(m=>!m||typeof m.name!=='string')){invalid++;continue;}
      const mods=rawMods.map(m=>({id:m.id||'',name:m.name||''})).sort((a,b)=>a.id.localeCompare(b.id));
      const key=JSON.stringify([x.id,x.name,x.weight,x.unit,x.variant_id||'default',x.variant_name||'',mods]);
      if(!groups.has(key))groups.set(key,{name:x.name,weight:x.weight,unit:x.unit,variant:x.variant_id&&x.variant_id!=='default'?x.variant_name||'':'',modifiers:mods.map(m=>m.name).join('، '),quantity:0});
      groups.get(key).quantity+=x.quantity;
    }
  }
  return {rows:[...groups.values()],orderCount,invalid,deliverySlots:[...deliverySlots].sort().map(([slot,count])=>({slot,count}))};
}

function preparationCopyText(report,copiedAt=''){
  if(!report||report.invalid||!Array.isArray(report.rows)||!report.rows.length)return '';
  const oneLine=value=>String(value??'').replace(/[\u0000-\u001f\u007f-\u009f\u2028-\u202e\u2066-\u2069]/g,' ').replace(/\s+/g,' ').trim();
  return [
    'Leaf reef — كشف تجهيز داخلي',
    ...(copiedAt?['وقت النسخ: '+oneLine(copiedAt)]:[]),
    'الطلبات المفتوحة المختارة: '+report.orderCount,
    'بنود التجهيز: '+report.rows.length,
    ...(Array.isArray(report.deliverySlots)&&report.deliverySlots.length?['مواعيد التوصيل: '+report.deliverySlots.map(x=>x.slot+' ('+x.count+')').join(' · ')]:[]),
    ...report.rows.map((x,i)=>(i+1)+'. '+oneLine(x.name)+' — '+oneLine(formatWeight(x.weight,x.unit))+(x.variant?' — '+oneLine(x.variant):'')+(x.modifiers?' — '+oneLine(x.modifiers):'')+' × '+x.quantity+' عبوة'),
    'تنبيه: هذا كشف من الطلبات المحمّلة حاليًا، وليس سجلًا نهائيًا لكل الطلبات. حدّث الطلبات وراجع الاستثناءات قبل التجهيز.'
  ].join('\n');
}
function orderNeedsReview(o,now=Date.now()){
 if(!['new','accepted'].includes(o.fulfilment_status))return false;
 if(['payment_setup_failed','expired','canceled','refunded'].includes(o.payment_status))return true;
 return ['awaiting_transfer','awaiting_confirmation','awaiting_payment'].includes(o.payment_status)&&!!o.review_due_at&&Number.isFinite(Date.parse(o.review_due_at))&&Date.parse(o.review_due_at)<=now;
}
function validationMessage(detail){
 if(typeof detail==='string')return detail;
 if(detail&&typeof detail.message==='string')return detail.message;
 if(!Array.isArray(detail))return 'تعذر تنفيذ الطلب؛ حاول مرة أخرى';
 const labels={name:'الاسم',owner:'اسم المستفيد',reference:'الآيبان أو رقم جوال المحفظة',weight:'الوزن',price_halalas:'السعر',extra_halalas:'زيادة التجهيز',stock:'الكمية',cat:'القسم',sort:'الترتيب',pending_review_minutes:'مدة مراجعة الطلب',reservation_expiry_moyasar_minutes:'مهلة حجز الدفع الإلكتروني',reservation_expiry_bank_minutes:'مهلة حجز التحويل البنكي',reservation_expiry_whatsapp_minutes:'مهلة حجز واتساب',max_active_unpaid_orders_per_phone:'حد الطلبات غير المدفوعة لكل جوال',max_orders_per_phone_per_day:'حد طلبات الجوال اليومي',minimum_halalas:'الحد الأدنى للطلب',customer:'اسم المستلم',phone:'الجوال',weekdays:'أيام التوصيل',windows:'نوافذ التوصيل',daily_capacity:'السعة اليومية',cutoff_time:'وقت القطع',capacity:'سعة النافذة',start:'بداية النافذة',end:'نهاية النافذة',city:'المدينة',address:'العنوان',whatsapp:'رقم واتساب',enabled:'التوفر'};
 const fields=[...new Set(detail.map(e=>labels[(e.loc||[]).filter(x=>typeof x==='string').at(-1)]||'الحقول المطلوبة'))];
 return 'راجع البيانات: '+fields.slice(0,4).join('، ');
}
