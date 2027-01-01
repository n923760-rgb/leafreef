'use strict';
// Storefront settings: declarations only; event binding stays in admin.js.
const footerSettings=['about','about_title','order_title','order_steps','tiktok_url','instagram_url','snapchat_url']
  .map(field=>'storefront_'+field);
function drawLaunchReview(review){
  const target=$('launchReviewSummary');if(!target)return;
  if(!review){target.textContent='تعذر تحميل مراجعة الإعدادات المحفوظة.';return;}
  const checks=[
    ['منتجات متاحة للبيع',review.saleable_products>0,` (${review.saleable_products})`],
    ['لا توجد منتجات مفعلة في أقسام مخفية',review.hidden_enabled_products===0,` (${review.hidden_enabled_products??'—'})`],
    ['لا توجد منتجات مفعلة بلا سعر معتمد أو خيار صالح',review.unpriced_enabled_products===0,` (${review.unpriced_enabled_products??'—'})`],
    ['لا توجد منتجات مفعلة نفد مخزونها',review.out_of_stock_enabled_products===0,` (${review.out_of_stock_enabled_products??'—'})`],
    ['مناطق توصيل مفعلة',review.enabled_delivery_zones>0,` (${review.enabled_delivery_zones})`],
    ['جداول توصيل المدن محفوظة',review.delivery_schedule_saved===true,review.cities_using_default_delivery_schedule?` (${review.cities_using_default_delivery_schedule} على الافتراضيات)`:''],
    ['طريقة طلب أو دفع مهيأة',review.configured_methods.length>0,''],
    ['سياسة التوصيل محفوظة',review.delivery_policy_saved,''],
    ['سياسة الاسترجاع محفوظة',review.returns_policy_saved,''],
    ['بوابة استقبال الطلبات',review.checkout_gate_open,''],
    ['استقبال الطلبات مفعّل',review.shop_active_saved,''],
    ['وصف لكل منتج قابل للبيع',review.missing_description_products===0,` (${review.missing_description_products??'—'})`],
    ['صورة لكل منتج قابل للبيع',review.missing_image_products===0,` (${review.missing_image_products??'—'})`],
    ['لا أقسام ظاهرة فارغة',review.empty_visible_categories===0,` (${review.empty_visible_categories??'—'})`],
    ['لا منتجات مفعّلة بلا تتبع مخزون',review.untracked_enabled_products===0,` (${review.untracked_enabled_products??'—'})`]
  ];
  const subscriptions=review.subscription_review;
  if(subscriptions){
    checks.push(['باقات أسبوعية قابلة للعرض',subscriptions.weekly_offers>0,` (${subscriptions.weekly_offers})`],
      ['باقات شهرية قابلة للعرض',subscriptions.monthly_offers>0,` (${subscriptions.monthly_offers})`],
      ['مدن اشتراكات مفعلة',subscriptions.active_cities>0,` (${subscriptions.active_cities})`],
      ['استفسار الاشتراكات ظاهر للعميل',subscriptions.inquiry_visible,''],
      ['بوابة قراءة العقود',subscriptions.admin_read,''],
      ['بوابة تسجيل الاشتراك',subscriptions.enrollment,''],
      ['بوابة التفعيل',subscriptions.activation,''],
      ['بوابة التحصيل',subscriptions.collection,''],
      ['بوابة التجديد',subscriptions.renewal,''],
      ['بوابة إدارة التوصيلات',subscriptions.delivery,'']);
  }
  const blockers=review.launch_blockers||[];
  target.textContent=checks.map(([label,ok,extra])=>`${ok?'✓':'—'} ${label}${extra}`).join('\n')
    +(blockers.length?'\nموانع فتح المتجر: '+blockers.map(b=>b.label+(b.count?` (${b.count})`:'')).join('، '):'\nلا موانع لفتح المتجر.');
}

function drawContentReadinessList(){
  const target=$('contentReadinessList');if(!target)return;
  const categories=(data.categories||[]).filter(c=>!c.archived&&c.enabled!==0);
  const ids=new Set(categories.map(c=>c.id));
  const visible=(data.products||[]).filter(p=>!p.archived&&p.enabled&&p.price_approved&&p.price_halalas>0&&ids.has(p.cat));
  const rows=[];
  visible.forEach(p=>{
    const needs=[];
    if(!String(p.description||'').trim())needs.push('وصفاً');
    if(!p.image)needs.push('صورة');
    if(needs.length)rows.push({type:'product',id:p.id,label:p.name+' — يحتاج '+needs.join(' و')});
  });
  categories.filter(c=>!visible.some(p=>p.cat===c.id)).forEach(c=>rows.push({type:'category',id:c.id,label:'قسم فارغ: '+c.name}));
  const shown=rows.slice(0,12);
  target.innerHTML=shown.map(row=>row.type==='product'
    ?`<li><button type="button" class="textButton readinessLink" data-readiness-product="${esc(row.id)}">${esc(row.label)}</button></li>`
    :`<li><span class="micro">${esc(row.label)}</span></li>`).join('')
    +(rows.length>shown.length?`<li><span class="micro">و${rows.length-shown.length} عناصر أخرى</span></li>`:'')
    +(!rows.length?'<li><span class="micro">لا توجد عناصر ناقصة حالياً.</span></li>':'');
}

function drawPaymentReadiness(reason){
  const checkbox=$('cfg-moyasar_active');
  const configured=['test_configured','live_configured'].includes(reason);
  const messages={
    manual_backend:'الدفع الإلكتروني غير متاح في وضع الطلبات اليدوية الحالي.',
    preview_backend:'الدفع الإلكتروني غير متاح في وضع المعاينة الحالي.',
    missing_configuration:'إعدادات مزود الدفع غير مكتملة على الخادم.',
    live_blocked:'الدفع الحقيقي مقفل من إعدادات الخادم.',
    test_configured:'إعدادات الدفع التجريبي موجودة؛ لا تعني نجاح اختبار المزود.',
    live_configured:'إعدادات الدفع الحقيقي موجودة؛ لا تعني تأهيل المزود أو اعتماد التشغيل.',
    unknown_configuration:'إعدادات مزود الدفع غير معروفة؛ راجع الخادم.'
  };
  checkbox.disabled=!configured&&!checkbox.checked;
  $('paymentReadinessNote').textContent=messages[reason]||'تعذّر التحقق من جاهزية إعدادات الدفع.';
}
function drawConfig(){const review=data.launch_review||{};const content=catalogContentSummary(data.categories||[],data.products||[]);$('contentReadiness').textContent=(review.missing_description_products??content.missingDescriptions)+' منتجات قابلة للبيع تحتاج وصفًا · '+(review.missing_image_products??content.missingPhotos)+' تحتاج صورة · '+(review.empty_visible_categories??content.emptyCategories)+' أقسام ظاهرة فارغة · '+(review.untracked_enabled_products??0)+' مفعّلة بلا تتبع مخزون'+(content.duplicateProducts?' · '+content.duplicateProducts+' نسخ منتجات محتملة التكرار':'');const c=data.config;$('cfg-storefront_hero_photo_mode').value=c.storefront_hero_photo_mode==='none'?'none':'legacy';for(const key of ['storefront_delivery_policy','storefront_returns_policy','storefront_privacy_policy','storefront_terms','shipping_note'])if($('cfg-'+key))$('cfg-'+key).value=c[key]||'';for(const key of footerSettings)$('cfg-'+key).value=c[key]||'';if($('featuredProductChoices')){let selected=[];try{selected=JSON.parse(c.storefront_featured_ids||'[]');}catch{}$('featuredProductChoices').innerHTML=(data.products||[]).filter(p=>!p.archived).map(p=>`<label class="inlineOption"><input type="checkbox" name="featuredProduct" id="cfg-featured-${esc(p.id)}" value="${esc(p.id)}" ${selected.includes(p.id)?'checked':''}> ${esc(p.name)}</label>`).join('');}for(const [key,fallback] of Object.entries({storefront_headline:'العشاء يبدأ من هنا.',storefront_subtitle:'خضار مغسولة ومقطّعة، جاهزة للطبق الذي تفكر فيه الآن.',storefront_footnote:'الصور توضيحية · تعليمات الحفظ على العبوة',storefront_promo_title:'',storefront_promo_text:''}))$('cfg-'+key).value=c[key]||fallback;$('cfg-storefront_promo_enabled').checked=c.storefront_promo_enabled==='1';$('storefrontCopyPreview').hidden=true;$('cfg-announcement_text').value=c.announcement_text||'';$('cfg-announcement_enabled').checked=c.announcement_enabled==='1';$('cfg-reviewMinutes').value=Number(c.pending_review_minutes)||0;$('cfg-reservationMoyasarMinutes').value=Number(c.reservation_expiry_moyasar_minutes)||30;$('cfg-reservationBankMinutes').value=Number(c.reservation_expiry_bank_minutes)||180;$('cfg-reservationWhatsappMinutes').value=Number(c.reservation_expiry_whatsapp_minutes)||120;$('cfg-maxActiveUnpaidPerPhone').value=Number(c.max_active_unpaid_orders_per_phone)||2;$('cfg-maxOrdersPerPhonePerDay').value=Number(c.max_orders_per_phone_per_day)||5;['whatsapp'].forEach(k=>$('cfg-'+k).value=c[k]||'');$('cfg-minimum').value=money(Number(c.minimum_halalas)||0);['shop_active','whatsapp_active','bank_active','moyasar_active'].forEach(k=>$('cfg-'+k).checked=c[k]==='1');
  drawPaymentReadiness(data.electronic_payment_readiness);
  drawLaunchReview(data.launch_review);
  drawContentReadinessList();
  $('cfg-shop_active').disabled=!data.launch_gate_open;
  $('launchGateNote').textContent=data.launch_gate_open?'بوابة استقبال الطلبات متاحة تقنيًا، لكن لا تفتح المتجر قبل اعتماد الأسعار والتوصيل والدفع.':'استقبال الطلبات مقفل من إعدادات الخادم. تبقى لوحة الإدارة قابلة للتجربة وإدخال الأسعار دون بيع فعلي.';
}

function previewStorefrontCopy(){
  const title=$('cfg-storefront_headline').value.trim()||'العشاء يبدأ من هنا.';
  const subtitle=$('cfg-storefront_subtitle').value.trim()||'خضار مغسولة ومقطّعة، جاهزة للطبق الذي تفكر فيه الآن.';
  const footnote=$('cfg-storefront_footnote').value.trim()||'الصور توضيحية · تعليمات الحفظ على العبوة';
  const promoTitle=$('cfg-storefront_promo_title').value.trim();
  const promoText=$('cfg-storefront_promo_text').value.trim();
  const promoEnabled=$('cfg-storefront_promo_enabled').checked&&!!promoTitle;
  $('storefrontCopyPreview').textContent=title+' — '+subtitle+(promoEnabled?' | العرض: '+promoTitle+(promoText?' — '+promoText:''):'')+' | '+footnote;
  $('storefrontCopyPreview').hidden=false;
}

async function saveSettings(){const b=$('saveSettings');if(b.disabled)return;if($('cfg-shop_active').checked&&!confirm('تفعيل المتجر سيتيح استقبال الطلبات الحقيقية وفق الأسعار والتوصيل اللذين ضبطتهما. هل تأكدت من البيانات؟'))return;
  b.disabled=true;try{const featured=[...document.querySelectorAll('input[name=featuredProduct]:checked')].map(x=>x.value);if(featured.length>6)throw Error('اختر ستة منتجات مميزة كحد أقصى');const body={storefront_delivery_policy:$('cfg-storefront_delivery_policy').value.trim(),storefront_returns_policy:$('cfg-storefront_returns_policy').value.trim(),storefront_privacy_policy:$('cfg-storefront_privacy_policy').value.trim(),storefront_terms:$('cfg-storefront_terms').value.trim(),shipping_note:$('cfg-shipping_note').value.trim(),storefront_featured_ids:featured,storefront_headline:$('cfg-storefront_headline').value.trim(),storefront_subtitle:$('cfg-storefront_subtitle').value.trim(),storefront_footnote:$('cfg-storefront_footnote').value.trim(),storefront_promo_title:$('cfg-storefront_promo_title').value.trim(),storefront_promo_text:$('cfg-storefront_promo_text').value.trim(),storefront_promo_enabled:$('cfg-storefront_promo_enabled').checked,announcement_text:$('cfg-announcement_text').value.trim(),announcement_enabled:$('cfg-announcement_enabled').checked,shop_active:$('cfg-shop_active').checked,launch_override_reason:$('cfg-launch_override_reason')?.value.trim()||'',whatsapp:$('cfg-whatsapp').value.trim(),whatsapp_active:$('cfg-whatsapp_active').checked,bank_active:$('cfg-bank_active').checked,moyasar_active:$('cfg-moyasar_active').checked,minimum_halalas:toHalalas($('cfg-minimum').value,true),pending_review_minutes:Number($('cfg-reviewMinutes').value),reservation_expiry_moyasar_minutes:Number($('cfg-reservationMoyasarMinutes').value),reservation_expiry_bank_minutes:Number($('cfg-reservationBankMinutes').value),reservation_expiry_whatsapp_minutes:Number($('cfg-reservationWhatsappMinutes').value),max_active_unpaid_orders_per_phone:Number($('cfg-maxActiveUnpaidPerPhone').value),max_orders_per_phone_per_day:Number($('cfg-maxOrdersPerPhonePerDay').value)};
    for(const key of footerSettings)body[key]=$('cfg-'+key).value.trim();
    body.storefront_hero_photo_mode=$('cfg-storefront_hero_photo_mode').value||'legacy';
    await call('/api/admin/config','PUT',body);editState.settings=false;$('settingsSaveState').textContent='';await refreshAfterSave('حُفظت الإعدادات');
  }catch(ex){message(ex.message,true)}finally{b.disabled=false;}
}

// Delivery schedule editor: one form per known city. Values shown for a
// city without a saved entry are the conservative defaults the server is
// already enforcing; saving makes them that city's own settings.
function deliveryWindowRow(win){
  return `<div class="deliveryWindowRow"><label>من<input type="time" class="deliveryWindowStart" dir="ltr" value="${esc(win.start)}" required></label><label>إلى<input type="time" class="deliveryWindowEnd" dir="ltr" value="${esc(win.end)}" required></label><label>سعة النافذة<input type="number" class="deliveryWindowCapacity" min="1" max="200" step="1" value="${Number(win.capacity)||1}" required></label><button type="button" class="textButton deliveryWindowRemove">حذف النافذة</button></div>`;
}
let deliveryScheduleDirty=false;
function drawDeliverySchedule(){
  const box=$('deliveryScheduleRows');if(!box||deliveryScheduleDirty)return;
  const schedule=data.delivery_schedule;
  if(!schedule||!Array.isArray(schedule.cities)||!schedule.cities.length){
    box.innerHTML='<p class="micro">أضف مدينة أولًا من «المدن ورسوم التوصيل» ثم اضبط مواعيدها هنا.</p>';return;
  }
  const names=schedule.weekday_names||[];
  box.innerHTML=schedule.cities.map(entry=>{
    const s=entry.settings;
    const days=names.map((name,day)=>`<label class="inlineOption"><input type="checkbox" class="deliveryWeekday" value="${day}" ${s.weekdays.includes(day)?'checked':''}> ${esc(name)}</label>`).join('');
    return `<fieldset class="deliveryCitySchedule" data-city="${esc(entry.city)}"><legend>${esc(entry.city)}${entry.city_enabled===false?' (مدينة غير مفعّلة)':''}</legend>
    <p class="micro">${entry.configured?'إعداد محفوظ لهذه المدينة.':'يعمل الآن بالافتراضيات المحافظة؛ احفظ بعد مراجعتها.'}</p>
    <label class="inlineOption"><input type="checkbox" class="deliveryEnabled" ${s.enabled?'checked':''}> استقبال حجوزات التوصيل لهذه المدينة</label>
    <div class="deliveryWeekdays" role="group" aria-label="أيام توصيل ${esc(entry.city)}">${days}</div>
    <div class="adminGrid"><div><label>السعة اليومية (طلب)<input type="number" class="deliveryDailyCapacity" min="1" max="500" step="1" value="${Number(s.daily_capacity)||20}" required></label></div>
    <div><label>وقت القطع مساء اليوم السابق (الرياض)<input type="time" class="deliveryCutoff" dir="ltr" value="${esc(s.cutoff_time)}" required></label></div></div>
    <div class="deliveryWindows">${s.windows.map(deliveryWindowRow).join('')}</div>
    <div class="editorActions"><button type="button" class="button outline deliveryWindowAdd">+ إضافة نافذة</button><button type="button" class="button primary deliveryScheduleSave">حفظ جدول ${esc(entry.city)}</button></div></fieldset>`;
  }).join('');
  box.oninput=()=>{deliveryScheduleDirty=true;};
  box.onclick=async event=>{
    const fieldset=event.target.closest?.('.deliveryCitySchedule');if(!fieldset)return;
    if(event.target.closest('.deliveryWindowAdd')){
      const rows=fieldset.querySelector('.deliveryWindows');
      if(rows.children.length>=4){message('أربع نوافذ كحد أقصى لكل مدينة',true);return;}
      rows.insertAdjacentHTML('beforeend',deliveryWindowRow({start:'09:00',end:'12:00',capacity:10}));deliveryScheduleDirty=true;return;
    }
    if(event.target.closest('.deliveryWindowRemove')){
      const row=event.target.closest('.deliveryWindowRow');
      if(fieldset.querySelectorAll('.deliveryWindowRow').length<=1){message('نافذة توصيل واحدة على الأقل',true);return;}
      row.remove();deliveryScheduleDirty=true;return;
    }
    const save=event.target.closest('.deliveryScheduleSave');if(!save||save.disabled)return;
    const body={revision:data.delivery_schedule.revision,city:fieldset.dataset.city,
      enabled:fieldset.querySelector('.deliveryEnabled').checked,
      weekdays:[...fieldset.querySelectorAll('.deliveryWeekday:checked')].map(input=>Number(input.value)),
      windows:[...fieldset.querySelectorAll('.deliveryWindowRow')].map(row=>({
        start:row.querySelector('.deliveryWindowStart').value,
        end:row.querySelector('.deliveryWindowEnd').value,
        capacity:Number(row.querySelector('.deliveryWindowCapacity').value)})),
      daily_capacity:Number(fieldset.querySelector('.deliveryDailyCapacity').value),
      cutoff_time:fieldset.querySelector('.deliveryCutoff').value};
    save.disabled=true;
    try{
      data.delivery_schedule=await call('/api/admin/delivery-schedule','PUT',body);
      deliveryScheduleDirty=false;drawDeliverySchedule();
      $('deliveryScheduleMessage').textContent='حُفظ جدول توصيل '+body.city;
      message('حُفظ جدول توصيل '+body.city);
    }catch(ex){message(ex.message,true);}finally{save.disabled=false;}
  };
}
