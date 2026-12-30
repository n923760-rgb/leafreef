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
    ['طريقة طلب أو دفع مهيأة',review.configured_methods.length>0,''],
    ['سياسة التوصيل محفوظة',review.delivery_policy_saved,''],
    ['سياسة الاسترجاع محفوظة',review.returns_policy_saved,''],
    ['بوابة استقبال الطلبات',review.checkout_gate_open,''],
    ['استقبال الطلبات مفعّل',review.shop_active_saved,'']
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
  target.textContent=checks.map(([label,ok,extra])=>`${ok?'✓':'—'} ${label}${extra}`).join('\n');
}
function drawPaymentReadiness(reason){
  const checkbox=$('cfg-moyasar_active');
  const configured=['test_configured','live_configured'].includes(reason);
  const messages={
    manual_backend:'الدفع الإلكتروني غير متاح في وضع الطلبات اليدوية الحالي.',
    missing_configuration:'إعدادات مزود الدفع غير مكتملة على الخادم.',
    live_blocked:'الدفع الحقيقي مقفل من إعدادات الخادم.',
    test_configured:'إعدادات الدفع التجريبي موجودة؛ لا تعني نجاح اختبار المزود.',
    live_configured:'إعدادات الدفع الحقيقي موجودة؛ لا تعني تأهيل المزود أو اعتماد التشغيل.',
    unknown_configuration:'إعدادات مزود الدفع غير معروفة؛ راجع الخادم.'
  };
  checkbox.disabled=!configured&&!checkbox.checked;
  $('paymentReadinessNote').textContent=messages[reason]||'تعذّر التحقق من جاهزية إعدادات الدفع.';
}
function drawConfig(){const content=catalogContentSummary(data.categories||[],data.products||[]);$('contentReadiness').textContent=content.missingDescriptions+' منتجات تحتاج وصفًا · '+content.missingPhotos+' تحتاج صورة · '+content.emptyCategories+' أقسام ظاهرة فارغة'+(content.duplicateProducts?' · '+content.duplicateProducts+' نسخ منتجات محتملة التكرار':'');const c=data.config;$('cfg-storefront_hero_photo_mode').value=c.storefront_hero_photo_mode==='none'?'none':'legacy';for(const key of ['storefront_delivery_policy','storefront_returns_policy','shipping_note'])if($('cfg-'+key))$('cfg-'+key).value=c[key]||'';for(const key of footerSettings)$('cfg-'+key).value=c[key]||'';if($('featuredProductChoices')){let selected=[];try{selected=JSON.parse(c.storefront_featured_ids||'[]');}catch{}$('featuredProductChoices').innerHTML=(data.products||[]).filter(p=>!p.archived).map(p=>`<label class="inlineOption"><input type="checkbox" name="featuredProduct" id="cfg-featured-${esc(p.id)}" value="${esc(p.id)}" ${selected.includes(p.id)?'checked':''}> ${esc(p.name)}</label>`).join('');}for(const [key,fallback] of Object.entries({storefront_headline:'العشاء يبدأ من هنا.',storefront_subtitle:'خضار مغسولة ومقطّعة، جاهزة للطبق الذي تفكر فيه الآن.',storefront_footnote:'الصور توضيحية · تعليمات الحفظ على العبوة',storefront_promo_title:'',storefront_promo_text:''}))$('cfg-'+key).value=c[key]||fallback;$('cfg-storefront_promo_enabled').checked=c.storefront_promo_enabled==='1';$('storefrontCopyPreview').hidden=true;$('cfg-announcement_text').value=c.announcement_text||'';$('cfg-announcement_enabled').checked=c.announcement_enabled==='1';$('cfg-reviewMinutes').value=Number(c.pending_review_minutes)||0;$('cfg-reservationMoyasarMinutes').value=Number(c.reservation_expiry_moyasar_minutes)||30;$('cfg-reservationBankMinutes').value=Number(c.reservation_expiry_bank_minutes)||180;$('cfg-reservationWhatsappMinutes').value=Number(c.reservation_expiry_whatsapp_minutes)||120;$('cfg-maxActiveUnpaidPerPhone').value=Number(c.max_active_unpaid_orders_per_phone)||2;$('cfg-maxOrdersPerPhonePerDay').value=Number(c.max_orders_per_phone_per_day)||5;['whatsapp'].forEach(k=>$('cfg-'+k).value=c[k]||'');$('cfg-minimum').value=money(Number(c.minimum_halalas)||0);['shop_active','whatsapp_active','bank_active','moyasar_active'].forEach(k=>$('cfg-'+k).checked=c[k]==='1');
  drawPaymentReadiness(data.electronic_payment_readiness);
  drawLaunchReview(data.launch_review);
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
  b.disabled=true;try{const featured=[...document.querySelectorAll('input[name=featuredProduct]:checked')].map(x=>x.value);if(featured.length>6)throw Error('اختر ستة منتجات مميزة كحد أقصى');const body={storefront_delivery_policy:$('cfg-storefront_delivery_policy').value.trim(),storefront_returns_policy:$('cfg-storefront_returns_policy').value.trim(),shipping_note:$('cfg-shipping_note').value.trim(),storefront_featured_ids:featured,storefront_headline:$('cfg-storefront_headline').value.trim(),storefront_subtitle:$('cfg-storefront_subtitle').value.trim(),storefront_footnote:$('cfg-storefront_footnote').value.trim(),storefront_promo_title:$('cfg-storefront_promo_title').value.trim(),storefront_promo_text:$('cfg-storefront_promo_text').value.trim(),storefront_promo_enabled:$('cfg-storefront_promo_enabled').checked,announcement_text:$('cfg-announcement_text').value.trim(),announcement_enabled:$('cfg-announcement_enabled').checked,shop_active:$('cfg-shop_active').checked,whatsapp:$('cfg-whatsapp').value.trim(),whatsapp_active:$('cfg-whatsapp_active').checked,bank_active:$('cfg-bank_active').checked,moyasar_active:$('cfg-moyasar_active').checked,minimum_halalas:toHalalas($('cfg-minimum').value,true),pending_review_minutes:Number($('cfg-reviewMinutes').value),reservation_expiry_moyasar_minutes:Number($('cfg-reservationMoyasarMinutes').value),reservation_expiry_bank_minutes:Number($('cfg-reservationBankMinutes').value),reservation_expiry_whatsapp_minutes:Number($('cfg-reservationWhatsappMinutes').value),max_active_unpaid_orders_per_phone:Number($('cfg-maxActiveUnpaidPerPhone').value),max_orders_per_phone_per_day:Number($('cfg-maxOrdersPerPhonePerDay').value)};
    for(const key of footerSettings)body[key]=$('cfg-'+key).value.trim();
    body.storefront_hero_photo_mode=$('cfg-storefront_hero_photo_mode').value||'legacy';
    await call('/api/admin/config','PUT',body);editState.settings=false;$('settingsSaveState').textContent='';await refreshAfterSave('حُفظت الإعدادات');
  }catch(ex){message(ex.message,true)}finally{b.disabled=false;}
}
