'use strict';
// Order rendering, state and actions; event registration remains in admin.js.
const STATES={new:'جديد',accepted:'مقبول',preparing:'قيد التجهيز',delivering:'خرج للتوصيل',delivered:'تم التسليم',canceled:'ملغي'};
const PAYS={awaiting_payment:'بانتظار الدفع',awaiting_transfer:'بانتظار التحويل',awaiting_confirmation:'بانتظار تأكيد واتساب',paid:'مدفوع',test_paid:'اختبار دفع فقط',refunded:'مسترد',expired:'فاتورة منتهية',canceled:'ملغي',payment_setup_failed:'فشل إعداد الفاتورة'};
const NEXT_PROGRESS={new:['new','accepted','canceled'],accepted:['accepted','preparing','canceled'],preparing:['preparing','delivering','canceled'],delivering:['delivering','delivered','canceled'],delivered:['delivered'],canceled:['canceled']};
function electronicPaymentNeedsReview(o){
  return ['new','accepted','preparing','delivering'].includes(o.fulfilment_status)&&['payment_setup_failed','expired','canceled','refunded'].includes(o.payment_status);
}
function electronicPaymentReviewGuidance(o){
  if(o.method!=='moyasar'||!electronicPaymentNeedsReview(o))return '';
  const guidance={
    payment_setup_failed:'تعذر إعداد الفاتورة. استخدم «استرداد وإلغاء غير المدفوع» للتحقق لدى المزود وتحرير الحجز؛ لا تنشئ طلبًا بديلًا قبل المراجعة.',
    expired:'انتهت صلاحية الفاتورة. فحص الدفع يغلق الطلب ويسوّي الحجز تلقائيًا.',
    canceled:'أُلغيت الفاتورة لدى مزود الدفع. فحص الدفع يغلق الطلب ويسوّي الحجز تلقائيًا.',
    refunded:'سُجّل استرداد الدفع. فحص الدفع يغلق الطلب ويسوّي المخزون أو يسجّل الهدر تلقائيًا.'
  };
  return guidance[o.payment_status]||'';
}
function orderItemsMarkup(raw){
  let lines;try{lines=JSON.parse(raw);}catch{return '<small class="stockWarning">تعذر قراءة أصناف الطلب؛ راجع بياناته قبل التجهيز.</small>';}
  if(!Array.isArray(lines)||!lines.length)return '<small class="stockWarning">أصناف الطلب غير مكتملة؛ راجع بياناته قبل التجهيز.</small>';
  return lines.map(x=>{
    if(!x||typeof x.name!=='string'||!Number.isInteger(x.weight)||x.weight<1||!Number.isInteger(x.quantity)||x.quantity<1||!Array.isArray(x.modifiers??[])||(x.modifiers??[]).some(m=>!m||typeof m.name!=='string'))return '<small class="stockWarning">صنف ببيانات غير مكتملة؛ راجع الطلب قبل التجهيز.</small>';
    const componentLine=(label,items)=>Array.isArray(items)&&items.length?`<br><small>${label}: ${items.map(c=>esc(c.name)+' × '+esc(c.quantity)).join('، ')}</small>`:'';
    return `${esc(x.name)} · ${esc(formatWeight(x.weight,x.unit))}${x.variant_id&&x.variant_id!=='default'?' · '+esc(x.variant_name):''}${x.modifiers?.length?' · '+x.modifiers.map(m=>esc(m.name)).join('، '):''} × ${x.quantity}${componentLine('مكونات أساسية',x.box_contents)}${componentLine('مكونات مختارة',x.box_choices)}`;
  }).join('<br>');
}
function orderTransferMarkup(raw){
  if(!raw||raw==='{}')return '';
  let account;try{account=JSON.parse(raw);}catch{}
  if(!account||typeof account.name!=='string'||typeof account.reference!=='string')return '<small class="stockWarning">تعذر قراءة حساب التحويل المحفوظ؛ راجع الطلب قبل تأكيد التحصيل.</small>';
  return `<small class="miniLine">حساب التحويل: ${esc(account.name)} · ${esc(account.reference)}</small>`;
}
const preparationExcluded=new Set();
const orderActionsPending=new Set(),orderNoteDrafts=new Map();
function orderNoteValue(id){return orderNoteDrafts.get(id)||'';}
function updateOrderDraftBanner(){
  const el=$('orderDraftBanner');el.hidden=!orderNoteDrafts.size;
  $('orderDraftCount').textContent='ملاحظات غير محفوظة على '+orderNoteDrafts.size+' طلب';
  $('discardOrderNotes').disabled=orderActionsPending.size>0;
}
function trackOrderNote(tr){
  const id=tr.dataset.oid;if(orderActionsPending.has(id))return;
  const text=(tr.querySelector('.orderNote')||tr.querySelector('.collectionNote')).value;
  if(text.trim())orderNoteDrafts.set(id,text);else orderNoteDrafts.delete(id);
  tr.querySelector('.orderNoteState').textContent=orderNoteDrafts.has(id)?'ملاحظة غير محفوظة':'';
  updateOrderDraftBanner();
}
function discardOrderNotes(){
  if(orderActionsPending.size||!canDiscardChanges(orderNoteDrafts.size>0,confirm))return;
  orderNoteDrafts.clear();drawOrders();
}
function setOrderBusy(tr,busy){
  tr.querySelectorAll('input,select,button').forEach(el=>el.disabled=busy);
  const closed=['canceled','delivered'].includes(data.orders.find(o=>o.id===tr.dataset.oid)?.fulfilment_status);
  const save=tr.querySelector('.orderSave');if(save)save.disabled=busy||closed;
  const preparation=tr.querySelector('.includePreparation');if(preparation)preparation.disabled=busy||closed;
  if(closed)tr.querySelectorAll('.orderNote,.fulfilment').forEach(el=>el.disabled=true);
}
function beginOrderAction(tr){
  orderActionsPending.add(tr.dataset.oid);setOrderBusy(tr,true);updateOrderDraftBanner();
}
function endOrderAction(tr){
  const id=tr.dataset.oid;
  orderActionsPending.delete(id);updateOrderDraftBanner();setOrderBusy(tr,false);
  document.querySelectorAll('#ordersRows tr[data-oid]').forEach(row=>{if(row!==tr&&row.dataset.oid===id)setOrderBusy(row,false);});
}
async function checkOrderPayment(tr){
  const id=tr.dataset.oid;
  if(orderActionsPending.has(id))return;
  beginOrderAction(tr);
  try{
    const result=await call('/api/admin/orders/'+encodeURIComponent(id)+'/check-payment','POST');
    await refreshAfterSave(result.message);
  }finally{endOrderAction(tr);}
}
async function recoverOrderPayment(tr){
  const id=tr.dataset.oid;
  if(orderActionsPending.has(id))return;
  if(!confirm('سيتحقق النظام لدى مزود الدفع من فاتورة هذا الطلب، ولن يلغيه إن وُجدت مدفوعة. إن ثبت عدم الدفع سيُلغى الطلب ويُحرّر المخزون والكود. متابعة؟'))return;
  beginOrderAction(tr);
  try{
    const url='/api/admin/orders/'+encodeURIComponent(id)+'/recover-payment';
    let result;
    try{
      result=await call(url,'POST',{});
    }catch(e){
      // Legacy orders may have no metadata-linked invoice; only an explicit
      // owner confirmation after a provider-dashboard check may proceed.
      if(!String(e.message).includes('لا توجد فاتورة مرتبطة'))throw e;
      if(!confirm('لا توجد فاتورة مرتبطة برقم الطلب لدى المزود. هل تحققت بنفسك من لوحة مزود الدفع أنه لا توجد فاتورة لهذا الطلب؟'))return;
      result=await call(url,'POST',{confirm_no_provider_invoice:true});
    }
    await refreshAfterSave(result.message||'أُلغي الطلب وحُرّر الحجز');
  }finally{endOrderAction(tr);}
}
function deliverySlotMarkup(o){
  if(!o.delivery_date)return '<p class="micro">موعد التوصيل: طلب قديم بلا موعد محفوظ</p>';
  return `<p><strong>موعد التوصيل:</strong> ${esc(o.delivery_city||o.city||'')} · <span dir="ltr">${esc(o.delivery_date)}</span> · <span dir="ltr">${esc(o.delivery_window_start||'')}–${esc(o.delivery_window_end||'')}</span></p>`;
}
function reservationMarkup(o){
  const unpaid=['awaiting_payment','payment_setup_failed','awaiting_transfer','awaiting_confirmation','expired','canceled'].includes(o.payment_status);
  const open=!['canceled','delivered'].includes(o.fulfilment_status);
  if(!unpaid||!open)return '';
  const deadline=o.reservation_expires_at?new Date(o.reservation_expires_at):null;
  const text=deadline&&Number.isFinite(deadline.getTime())
    ?`<p class="micro">ينتهي حجز الطلب في ${esc(deadline.toLocaleString('ar-SA',{timeZone:'Asia/Riyadh'}))} بتوقيت الرياض إن لم يكتمل الدفع أو التأكيد.</p>`:'';
  return text+'<button type="button" class="button outline extendReservation">تمديد حجز الطلب</button>';
}
async function extendOrderReservation(tr){
  const id=tr.dataset.oid;if(orderActionsPending.has(id))return;
  const answer=prompt('كم دقيقة تريد تمديد حجز الطلب؟ اتركها فارغة للتمديد بالمهلة الافتراضية لطريقة الطلب.','');
  if(answer===null)return;
  const minutes=answer.trim()?Number(answer):null;
  if(minutes!==null&&(!Number.isInteger(minutes)||minutes<1||minutes>10080)){message('أدخل عدد دقائق صحيحًا بين 1 و10080',true);return;}
  beginOrderAction(tr);
  try{
    const result=await call('/api/admin/orders/'+encodeURIComponent(id)+'/extend-reservation','POST',minutes?{minutes}:{});
    await refreshAfterSave(result.message||'تم تمديد حجز الطلب');
  }catch(e){message(e.message,true);}
  finally{endOrderAction(tr);}
}
async function saveOrderRow(tr){
  const id=tr.dataset.oid;if(orderActionsPending.has(id))return;
  const verify_bank_transfer=!!tr.querySelector('.bankVerified')?.checked;
  const confirm_collection=!!tr.querySelector('.manualVerified')?.checked;
  const note=tr.querySelector('.orderNote').value.trim(),fulfilment=tr.querySelector('.fulfilment').value;
  try{
    if(confirm_collection&&note.length<5)throw Error('اكتب كيف تأكدت من استلام المبلغ قبل تأكيد التحصيل');
    if(verify_bank_transfer&&!confirm('هل تحققت من وصول المبلغ إلى الحساب البنكي أو المحفظة؟'))return;
    if(confirm_collection&&!confirm('هل استلمت المبلغ فعلًا؟ الضغط سيُسجل التحصيل يدويًا.'))return;
    if(fulfilment==='canceled'&&!confirm('هل تريد إلغاء الطلب؟'))return;
    beginOrderAction(tr);
    await call('/api/admin/orders/'+encodeURIComponent(id),'PUT',{fulfilment,verify_bank_transfer,confirm_collection,note});
    orderNoteDrafts.delete(id);updateOrderDraftBanner();
    await refreshAfterSave('تم تحديث الطلب وحفظ الأحداث في السجل');
  }catch(e){message(e.message,true);}
  finally{endOrderAction(tr);}
}
function manualOrderMarkup(o){
  const closed=['delivered','canceled'].includes(o.fulfilment_status);
  const pending=o.method==='bank'?o.payment_status==='awaiting_transfer':o.payment_status==='awaiting_confirmation';
  const canCollect=o.fulfilment_status!=='canceled'&&pending;
  const paymentLabel=pending?(o.fulfilment_status==='delivered'?'مسلّم بانتظار التحصيل':'لم يُؤكد التحصيل'):PAYS[o.payment_status]||'حالة التحصيل غير متاحة';
  const phone=String(o.phone||'').replace(/[^0-9]/g,'').replace(/^05/,'9665');
  const contact=/^9665[0-9]{8}$/.test(phone)?`<a class="button primary" target="_blank" rel="noopener noreferrer" href="https://wa.me/${phone}?text=${encodeURIComponent('مرحبًا، بخصوص طلبك من ليف ريف رقم '+o.id)}">تواصل واتساب</a>`:'';
  const collection=canCollect?`<details class="manualCollectionDetails" ${orderNoteDrafts.has(o.id)?'open':''}><summary>تسجيل استلام المبلغ</summary><p class="micro">أكد فقط بعد التحقق من استلام كامل الإجمالي: ${money(o.total)} ر.س. إنهاء الطلب وحده لا يسجّل التحصيل.</p><label for="collection-note-${esc(o.id)}">كيف تحققت من استلام المبلغ؟</label><input id="collection-note-${esc(o.id)}" class="collectionNote" minlength="5" maxlength="250" value="${esc(orderNoteValue(o.id))}" placeholder="مثل: تحويل مطابق في كشف الحساب أو استلام نقدي"><button type="button" class="button outline confirmManualCollection">تأكيد استلام كامل المبلغ</button></details>`:'';
  return `<tr data-oid="${esc(o.id)}"><td class="orderCardCell"><details class="orderCard"><summary><span class="orderCardIdentity"><strong>#${esc(o.id)}</strong><small>${esc(o.customer)}</small></span><span class="orderCardTotal"><strong>${money(o.total)} ر.س</strong><small>${closed?(o.fulfilment_status==='delivered'?'مكتمل':'ملغي'):'طلب مفتوح'}</small></span><span class="statusPill ${o.payment_status==='paid'?'settled':pending?'pending':''}">${esc(paymentLabel)}</span><small class="orderNoteState">${orderNoteDrafts.has(o.id)?'ملاحظة غير محفوظة':''}</small><span class="orderCardPrompt">عرض التفاصيل</span></summary><div class="orderCardBody"><p class="micro">${esc(String(o.created||'').slice(0,16).replace('T',' '))}</p><section><h3>العميل والتوصيل</h3><p dir="ltr" class="orderPhone">${esc(o.phone)}</p><p>${esc(o.city||o.district||'')}</p>${deliverySlotMarkup(o)}<p>${esc(o.address||'العنوان يُنسّق عبر واتساب')}</p>${o.notes?`<p class="orderCustomerNote">${esc(o.notes)}</p>`:''}</section><section><h3>طلب العميل</h3><div>${orderItemsMarkup(o.items_json)}</div><p>المنتجات: ${money(o.subtotal)} ر.س · التوصيل: ${money(o.shipping)} ر.س</p>${o.discount?`<p class="couponSaving">الكود ${esc(o.discount.code)} · ${o.discount.kind==='free_shipping'?'توصيل مجاني':'خصم المنتجات'}: ${money(o.discount.discount_halalas+o.discount.shipping_discount_halalas)} ر.س</p>`:''}<strong>الإجمالي: ${money(o.total)} ر.س</strong>${orderTransferMarkup(o.transfer_account_json)}</section>${reservationMarkup(o)}${collection}<label class="inlineOption"><input type="checkbox" class="includePreparation" ${!preparationExcluded.has(o.id)?'checked':''} ${closed?'disabled':''}> ضمن كشف التجهيز</label><div class="orderButtons">${contact}${!closed?'<button type="button" class="button outline completeManualOrder">إنهاء الطلب</button>':''}${!closed&&!['paid','test_paid'].includes(o.payment_status)?'<button type="button" class="textButton cancelManualOrder">إلغاء الطلب</button>':''}<button type="button" class="button outline orderHistory">سجل الطلب</button></div>${!closed?'<p class="micro">بعد تسليم الطلب، اضغط «إنهاء الطلب» لإزالته من الطلبات المفتوحة. التحصيل يُؤكد بصورة مستقلة.</p>':''}</div></details></td></tr>`;
}
async function confirmManualCollection(tr){
  const id=tr.dataset.oid;if(orderActionsPending.has(id))return;
  const input=tr.querySelector('.collectionNote'),note=input?.value.trim()||'';
  if(note.length<5){message('اكتب كيف تحققت من استلام كامل المبلغ',true);input?.focus();return;}
  const order=data.orders.find(o=>o.id===id);if(!order)return;
  if(!confirm('هل تحققت من استلام كامل مبلغ الطلب: '+money(order.total)+' ر.س؟ سيُحفظ التأكيد في سجل الطلب.'))return;
  beginOrderAction(tr);
  try{
    await call('/api/admin/orders/'+encodeURIComponent(id)+'/confirm-collection','POST',{note});
    orderNoteDrafts.delete(id);updateOrderDraftBanner();
    await refreshAfterSave('تم تأكيد التحصيل وحفظه في سجل الطلب');
  }catch(e){message(e.message,true);}
  finally{endOrderAction(tr);}
}
async function finishManualOrder(tr,cancel=false){
  const id=tr.dataset.oid;if(orderActionsPending.has(id))return;
  if(!confirm(cancel?'إلغاء هذا الطلب؟':'هل تم تسليم الطلب؟'))return;
  beginOrderAction(tr);
  try{
    const url='/api/admin/orders/'+encodeURIComponent(id);
    if(cancel)await call(url,'PUT',{fulfilment:'canceled'});
    else await call(url+'/complete-manual','POST');
    if(cancel){orderNoteDrafts.delete(id);updateOrderDraftBanner();}
    await refreshAfterSave(cancel?'أُلغي الطلب':'تم إنهاء الطلب');
  }catch(e){message(e.message,true);}
  finally{endOrderAction(tr);}
}
function drawOrders(){
  const q=$('orderSearch').value.trim().toLocaleLowerCase('ar');
  const filter=$('orderFilter').value, payment=$('orderPaymentFilter').value;
  const orders=data.orders.filter(o=>{
    const matches=!q||[o.id,o.customer,o.district,o.city,o.phone].some(x=>String(x||'').toLocaleLowerCase('ar').includes(q));
    const payMatch=payment==='all'||(payment==='electronic-review'?electronicPaymentNeedsReview(o):payment==='review'?orderNeedsReview(o):payment==='delivered-unpaid'?(o.fulfilment_status==='delivered'&&['awaiting_payment','awaiting_transfer','awaiting_confirmation','payment_setup_failed','expired','canceled'].includes(o.payment_status)):payment==='pending'?['awaiting_payment','awaiting_transfer','awaiting_confirmation'].includes(o.payment_status):payment==='other'?!['paid','test_paid','awaiting_payment','awaiting_transfer','awaiting_confirmation'].includes(o.payment_status):o.payment_status===payment);
    return matches&&(filter==='all'||o.fulfilment_status===filter)&&payMatch;
  });
  $('resetOrderFilters').disabled=!q&&filter==='all'&&payment==='all';
  $('orderCount').textContent=`عرض ${orders.length} من ${data.orders.length} طلب (جميع المفتوحة والمسلّمة غير المحصّلة وأحدث 250 طلبًا)`;
  $('ordersRows').innerHTML=orders.length?orders.map(o=>{
    if(['whatsapp','bank'].includes(o.method))return manualOrderMarkup(o);
    const payPending=['awaiting_transfer','awaiting_confirmation','awaiting_payment'].includes(o.payment_status);
    const open=!['canceled','delivered'].includes(o.fulfilment_status);
    const options=(NEXT_PROGRESS[o.fulfilment_status]||[o.fulfilment_status]).map(id=>`<option value="${id}" ${o.fulfilment_status===id?'selected':''}>${STATES[id]}</option>`).join('');
    const check=o.method==='bank'&&o.payment_status==='awaiting_transfer'&&open?'<label class="orderAction"><input type="checkbox" class="bankVerified"> وصل مبلغ التحويل</label>':o.method==='whatsapp'&&o.payment_status==='awaiting_confirmation'&&open?'<label class="orderAction"><input type="checkbox" class="manualVerified"> تم تحصيل مبلغ طلب واتساب فعليًا</label>':'';
    return `<tr data-oid="${esc(o.id)}"><td class="orderCardCell"><details class="orderCard"><summary><span class="orderCardIdentity"><strong>#${esc(o.id)}</strong><small>${esc(o.customer)}</small></span><span class="orderCardTotal"><strong>${money(o.total)} ر.س</strong><small>${esc(STATES[o.fulfilment_status]||o.fulfilment_status)}</small></span><span class="statusPill ${o.payment_status==='paid'?'settled':payPending?'pending':o.payment_status==='test_paid'?'test':''}">${esc(PAYS[o.payment_status]||o.payment_status)}</span>${orderNeedsReview(o)?'<small class="stockWarning">يحتاج مراجعة</small>':''}<small class="orderNoteState">${orderNoteDrafts.has(o.id)?'ملاحظة غير محفوظة':''}</small><span class="orderCardPrompt">تفاصيل الطلب والإجراءات</span></summary>
    <div class="orderCardBody"><p class="micro">${esc(String(o.created||'').slice(0,16).replace('T',' '))}</p>
    <section><h3>التوصيل والعميل</h3><p dir="ltr" class="orderPhone">${esc(o.phone)}</p><p>${esc(o.city||'')} — ${esc(o.district)}</p>${deliverySlotMarkup(o)}<p>${esc(o.address)}</p>${o.notes?`<p class="orderCustomerNote">ملاحظة العميل: ${esc(o.notes)}</p>`:''}</section>
    <section><h3>أصناف الطلب</h3><div>${orderItemsMarkup(o.items_json)}</div><p class="micro">${o.discount?`الكود ${esc(o.discount.code)} · الخصم ${money(o.discount.discount_halalas+o.discount.shipping_discount_halalas)} ر.س · `:''}التوصيل: ${money(o.shipping)} ر.س · الإجمالي: ${money(o.total)} ر.س</p></section>
    <section><h3>الدفع</h3><p>${esc(PAYS[o.payment_status]||o.payment_status)}</p>${orderTransferMarkup(o.transfer_account_json)}${check}${electronicPaymentReviewGuidance(o)?`<p class="micro stockWarning">${esc(electronicPaymentReviewGuidance(o))}</p>`:orderNeedsReview(o)?'<p class="micro">راجع الدفع؛ الحجز لم يُحرّر.</p>':''}${o.review_due_at?`<p class="micro">موعد المراجعة: ${esc(new Date(o.review_due_at).toLocaleString('ar-SA'))}</p>`:''}${reservationMarkup(o)}</section>
    <section><h3>تحديث الطلب</h3><label>حالة التجهيز<select class="fulfilment" aria-label="حالة تجهيز الطلب ${esc(o.id)}">${options}</select></label><input class="orderNote" aria-label="ملاحظة الطلب ${esc(o.id)}" maxlength="250" placeholder="ملاحظة للتجهيز أو التحصيل" value="${esc(orderNoteValue(o.id))}" ${!open?'disabled':''}><div class="orderButtons"><button type="button" class="button primary orderSave" ${!open?'disabled':''}>حفظ التحديث</button>${o.method==='moyasar'&&o.has_invoice?'<button type="button" class="button outline checkOrderPayment">فحص الدفع</button>':''}${o.method==='moyasar'&&open&&['awaiting_payment','payment_setup_failed','expired','canceled'].includes(o.payment_status)?'<button type="button" class="button outline recoverOrderPayment">استرداد وإلغاء غير المدفوع</button>':''}${o.method==='moyasar'&&o.payment_status==='paid'&&o.payment_mode!=='test'&&(o.refunded_halalas||0)<o.total?'<button type="button" class="button outline refundOrderPayment">استرداد الدفع</button>':''}${o.refunded_halalas?`<p class="micro">المسترد حتى الآن: ${money(o.refunded_halalas)} ر.س${o.refund_pending_halalas?' · استرداد جارٍ التحقق منه':''}</p>`:''}<button class="button outline orderHistory" type="button">سجل الطلب</button></div></section></div></details></td></tr>`;
  }).join(''):'<tr><td>لا توجد طلبات مطابقة.</td></tr>';
  document.querySelectorAll('#ordersRows tr[data-oid]').forEach(tr=>{if(orderActionsPending.has(tr.dataset.oid))setOrderBusy(tr,true);});updateOrderDraftBanner();
}
async function openOrderHistory(id){
  const result=await call('/api/admin/orders/'+encodeURIComponent(id)+'/history');
  const notificationStates={queued:'في الانتظار',retry:'محاولة مؤجلة',sending:'جارٍ الإرسال',accepted:'قبله مزود واتساب',unknown:'نتيجة غير مؤكدة — تحتاج مراجعة',failed:'تعذر الإرسال',skipped:'تُرك لأن الطلب مغلق'};
  const labels={coupon_applied:'تطبيق كود خصم',owner_whatsapp_notification:'إشعار واتساب للمتجر',order_created:'إنشاء الطلب',invoice_created:'إنشاء فاتورة الدفع',payment_setup_failed:'تعذر إنشاء الفاتورة',invoice_recovered:'العثور على فاتورة مرتبطة',payment_recovery_canceled:'إلغاء بعد ثبوت عدم الدفع',reservation_expired:'انتهاء مهلة حجز الطلب',reservation_extended:'تمديد حجز الطلب',reservation_expiry_deferred:'تأجيل انتهاء الحجز للتحقق',coupon_released:'إعادة استخدام كود الخصم',waste_recorded:'تسجيل هدر مجهّز',payment_refunded:'استرداد الدفع',payment_partially_refunded:'استرداد جزئي للدفع',provider_payment:'تحديث من مزود الدفع',bank_transfer_verified:'تحقق من وصول تحويل',manual_collection_verified:'تحصيل يدوي مؤكّد',fulfilment_changed:'تغيير حالة التجهيز',admin_note:'ملاحظة إدارية'};
  $('historyTitle').textContent='سجل الطلب #'+id;
  $('orderHistoryContent').innerHTML=result.events.length?result.events.map(e=>`<div class="historyEvent"><small>${esc(e.created.slice(0,19).replace('T',' '))}</small><strong>${esc(labels[e.event_type]||e.event_type)}</strong><div>${e.event_type==='coupon_applied'?'خصم محفوظ مع الطلب':esc(e.event_type==='owner_whatsapp_notification'?(notificationStates[e.previous]||''):e.previous)} ${e.event_type!=='coupon_applied'&&e.current&&e.current!==e.previous?'← '+esc(e.event_type==='owner_whatsapp_notification'?(notificationStates[e.current]||'تحتاج مراجعة'):e.current):''}</div>${e.note&&e.event_type!=='owner_whatsapp_notification'?`<p>${esc(e.event_type==='coupon_applied'?couponEventSummary(e.note):e.note)}</p>`:''}</div>`).join(''):'لا يوجد سجل تاريخي للطلب.';
  $('orderHistoryDialog').showModal();
}

