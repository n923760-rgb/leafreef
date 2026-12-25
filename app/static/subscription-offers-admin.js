'use strict';
(() => {
  const el=id=>document.getElementById(id);
  const root=el('subscriptionOffersSettings');
  if(!root)return;
  const url='/api/admin/subscription-offers';
  const fields=el('subscriptionOffersFields'),list=el('subscriptionOffersList');
  let doc=null,busy=false,dirty=false,choices=[],cities=[];
  let visiblePlanIds;
  const status=message=>{el('subscriptionOffersStatus').textContent=message;};
  const deliveryLimit=cadence=>cadence==='daily'?1:cadence==='weekly'?7:28;
  function legacyDeliveryAllowed(plan,previous){
    const norm=item=>item?{...item,purchase_type:item.purchase_type||'one_time',badge:item.badge||'',image:item.image||''}:null;
    const current=norm(plan),legacy=norm(previous);
    return current?.cadence==='monthly'&&legacy?.cadence==='monthly'&&
      legacy.deliveries>deliveryLimit(legacy.cadence)&&
      (sameValue(current,legacy)||sameValue(current,{...legacy,enabled:false}));
  }
  async function loadVisiblePlans(){
    try{
      const catalog=await call('/api/catalog');
      const plans=catalog.cities?.length?catalog.subscription_offers?.plans:[];
      return new Set((plans||[]).map(plan=>plan.id));
    }catch{return null;}
  }
  async function copyPlanLink(id){
    if(dirty){status('احفظ تعديلات الباقات أولًا.');return;}
    if(!visiblePlanIds){status('تعذّر التحقق من ظهور الباقات. حدّث القائمة وحاول مرة أخرى.');return;}
    if(!visiblePlanIds.has(id)){status('هذه الباقة غير ظاهرة للعملاء حاليًا.');return;}
    try{
      await navigator.clipboard.writeText(storefrontLink('plan',id));
      status('تم نسخ رابط الباقة.');
    }catch{status('تعذّر نسخ الرابط من المتصفح.');}
  }
  function contentRow(container,line={},label='منتج لكل توصيل'){
    const row=document.createElement('fieldset');
    row.className='subscriptionContentRow';
    row.innerHTML='<legend></legend><label>المنتج والعبوة والتجهيز<select data-choice required></select></label>'+
      '<label>الكمية<input data-quantity type="number" min="1" max="30" step="1" required></label>'+
      '<button type="button" class="button outline">إزالة المنتج</button>';
    row.querySelector('legend').textContent=label;
    const select=row.querySelector('select');
    const key=item=>JSON.stringify([item.product_id,item.variant_id,item.modifier_id||'']);
    const add=(value,label)=>{const option=document.createElement('option');option.value=value;option.textContent=label;select.append(option);};
    add('','اختر المنتج والعبوة');
    for(const item of choices)add(key(item),item.label);
    if(line.product_id&&!choices.some(item=>key(item)===key(line)))add(key(line),'خيار غير متاح — '+line.product_id);
    select.value=line.product_id?key(line):'';
    row.querySelector('input').value=line.quantity??1;
    row.querySelector('button').onclick=()=>{row.remove();dirty=true;};
    container.append(row);
  }
  function renderDeliveryMenus(row, menus){
    const enabled=row.querySelector('[data-rotate]');
    const section=row.querySelector('[data-rotation]');
    const list=row.querySelector('[data-delivery-menus]');
    const deliveries=row.querySelector('[data-field=deliveries]');
    const cadence=row.querySelector('[data-field=cadence]');
    const add=row.querySelector('[data-add-menu]');
    function appendMenu(lines){
      const menu=document.createElement('details');
      menu.className='appearanceGroup';
      menu.innerHTML='<summary></summary><div data-menu-contents></div>'+
        '<button type="button" class="button secondary" data-add-item>+ منتج لهذا التوصيل</button>';
      menu.firstElementChild.textContent='التوصيل '+(list.children.length+1);
      const contents=menu.querySelector('[data-menu-contents]');
      lines.forEach(line=>contentRow(contents,line));
      menu.querySelector('[data-add-item]').onclick=()=>{
        if(contents.children.length>=12){status('الحد الأقصى 12 منتجًا لكل توصيل.');return;}
        contentRow(contents);dirty=true;
        contents.lastElementChild.querySelector('select').focus();
      };
      list.append(menu);
      return menu;
    }
    menus.forEach(appendMenu);
    enabled.checked=menus.length>0;
    function sync(){
      section.hidden=!enabled.checked;
      section.disabled=!enabled.checked;
      add.disabled=list.children.length>=Math.min(Number(deliveries.value),deliveryLimit(cadence.value));
      row.querySelector('[data-remove-menu]').disabled=!list.lastElementChild;
    }
    enabled.addEventListener('change',sync);
    deliveries.addEventListener('input',sync);
    cadence.addEventListener('change',sync);
    add.onclick=()=>{
      const menu=appendMenu([]);
      menu.open=true;dirty=true;
      menu.querySelector('[data-add-item]').focus();
      sync();
    };
    row.querySelector('[data-remove-menu]').onclick=()=>{
      list.lastElementChild?.remove();
      dirty=true;sync();
    };
    sync();
  }
  function renderCityCoverage(row, cityIds){
    const restrict=row.querySelector('[data-restrict-cities]');
    const group=row.querySelector('[data-plan-cities]');
    const cityOptions=[...cities];
    for(const id of cityIds){
      if(!cities.some(city=>city.id===id))cityOptions.push({id,city:'مدينة غير موجودة ('+id+')',enabled:false});
    }
    for(const city of cityOptions){
      const label=document.createElement('label');label.className='inlineOption';
      const checkbox=document.createElement('input');
      checkbox.type='checkbox';checkbox.value=city.id;checkbox.checked=cityIds.includes(city.id);
      label.append(checkbox,city.city+(city.enabled?'':' (غير مفعّلة)'));
      group.append(label);
    }
    restrict.checked=cityIds.length>0;
    function syncCoverage(){group.hidden=!restrict.checked;group.disabled=!restrict.checked;}
    restrict.addEventListener('change',syncCoverage);
    syncCoverage();
  }
  function updatePlanOrderControls(){
    for(const row of list.children){
      row.querySelector('[data-plan-up]').disabled=!row.previousElementSibling;
      row.querySelector('[data-plan-down]').disabled=!row.nextElementSibling;
    }
  }
  function movePlan(row, direction){
    const sibling=direction==='up'?row.previousElementSibling:row.nextElementSibling;
    if(!sibling)return;
    if(direction==='up')list.insertBefore(row,sibling);
    else list.insertBefore(sibling,row);
    dirty=true;
    updatePlanOrderControls();
    const button=row.querySelector('[data-plan-'+direction+']');
    const opposite=row.querySelector(direction==='up'?'[data-plan-down]':'[data-plan-up]');
    (button.disabled?opposite:button).focus();
    status('ترتيب الباقة الآن '+(Array.from(list.children).indexOf(row)+1)+' من '+list.children.length+'. احفظ الترتيب.');
  }
  function renderContributionEstimate(row){
    const estimate=document.createElement('details');
    estimate.className='appearanceGroup';
    estimate.dataset.contributionEstimate='';
    estimate.innerHTML='<summary>حاسبة هامش المساهمة</summary>'+
      '<p class="micro">أدخل التكلفة الفعلية لكل توصيل. هذه الأرقام للتقدير ولا تُحفظ.</p>'+
      '<label>عدد المشتركين المتوقع<input data-estimate-count type="number" min="1" max="10000" value="1"></label>'+
      '<label>تكلفة المنتجات لكل توصيل (ر.س)<input data-estimate-cost type="number" min="0" max="10000" step="0.01"></label>'+
      '<label>تكلفة التجهيز لكل توصيل (ر.س)<input data-estimate-cost type="number" min="0" max="10000" step="0.01"></label>'+
      '<label>تكلفة التغليف لكل توصيل (ر.س)<input data-estimate-cost type="number" min="0" max="10000" step="0.01"></label>'+
      '<label>تكلفة التوصيل الفعلية لكل توصيل (ر.س)<input data-estimate-cost type="number" min="0" max="10000" step="0.01"></label>'+
      '<p class="micro">الحساب يعتمد على سعر الباقة المعروض. أدخل صفرًا للتكلفة غير المنطبقة.</p>'+
      '<div role="status"><p data-estimate-state>أكمل حقول الحاسبة لعرض التقدير.</p>'+
      '<dl data-estimate-results hidden>'+
      '<dt>إيراد الباقات في الفترة</dt><dd data-estimate-revenue></dd>'+
      '<dt>التكلفة المتغيرة في الفترة</dt><dd data-estimate-total-cost></dd>'+
      '<dt>هامش المساهمة في الفترة</dt><dd data-estimate-contribution></dd>'+
      '<dt>نسبة هامش المساهمة</dt><dd data-estimate-rate></dd></dl></div>'+
      '<p class="micro">الهامش قبل المصاريف الثابتة والضرائب ورسوم الدفع والهدر غير المحتسب.</p>';
    const price=row.querySelector('[data-field=price_halalas]');
    const deliveries=row.querySelector('[data-field=deliveries]');
    const cadence=row.querySelector('[data-field=cadence]');
    const count=estimate.querySelector('[data-estimate-count]');
    const costs=Array.from(estimate.querySelectorAll('[data-estimate-cost]'));
    const state=estimate.querySelector('[data-estimate-state]');
    const results=estimate.querySelector('[data-estimate-results]');
    const rateFormat=new Intl.NumberFormat('ar-SA',{style:'percent',maximumFractionDigits:1});
    function refreshContribution(){
      const valid=[price,deliveries,count,...costs].every(input=>input.value!==''&&input.validity.valid) &&
        deliveries.valueAsNumber<=deliveryLimit(cadence.value);
      results.hidden=!valid;
      state.hidden=valid;
      if(!valid)return;
      const customers=count.valueAsNumber;
      const revenue=Math.round(price.valueAsNumber*100)*customers;
      const costPerDelivery=costs.reduce((sum,input)=>sum+Math.round(input.valueAsNumber*100),0);
      const totalCost=costPerDelivery*deliveries.valueAsNumber*customers;
      const contribution=revenue-totalCost;
      estimate.querySelector('[data-estimate-revenue]').textContent=formatCustomerMoney(revenue);
      estimate.querySelector('[data-estimate-total-cost]').textContent=formatCustomerMoney(totalCost);
      estimate.querySelector('[data-estimate-contribution]').textContent=formatCustomerMoney(contribution);
      estimate.querySelector('[data-estimate-rate]').textContent=rateFormat.format(contribution/revenue);
    }
    row.addEventListener('input',refreshContribution);
    row.addEventListener('change',refreshContribution);
    price.closest('label').after(estimate);
    refreshContribution();
  }
  function openPlan(row){
    for(const other of list.children){
      other.querySelector('[data-plan-editor]').open=other===row;
    }
  }
  function revealControl(control){
    const row=control.closest('[data-plan-id]');
    if(row)openPlan(row);
    for(let parent=control.parentElement;parent;parent=parent.parentElement){
      if(parent.tagName==='DETAILS')parent.open=true;
    }
    control.focus();
  }
  function planRow(plan,source=null){
    const row=document.createElement('fieldset');
    row.className='appearanceGroup';
    row.dataset.planId=plan.id;
    row.innerHTML='<legend>باقة اشتراك</legend><details data-plan-editor class="appearanceGroup"><summary data-plan-summary></summary>'+
      '<label>اسم الباقة<input data-field="name" maxlength="80" required></label>'+
      '<div role="group" aria-label="ترتيب عرض الباقة">'+
      '<button type="button" class="button outline" data-plan-up>نقل للأعلى</button> '+
      '<button type="button" class="button outline" data-plan-down>نقل للأسفل</button></div>'+
      '<label>محتويات الباقة وتفاصيلها<textarea data-field="description" maxlength="400" required></textarea>'+
      '<label>نوع البوكس<select data-field="cadence"><option value="daily">بوكس اليوم (يومي)</option><option value="weekly">بوكس الأسبوع (أسبوعي)</option><option value="monthly">بوكس الشهر (شهري)</option></select></label>'+
      '<label>نوع الشراء<select data-field="purchase_type"><option value="one_time">مرة واحدة</option><option value="recurring">متكرر (استفسار عبر واتساب)</option></select></label>'+
      '<label>وسم ترويجي (اختياري)<input data-field="badge" maxlength="30" placeholder="مثال: الأكثر طلباً"></label>'+
      '<label>صورة البوكس (اختياري)<input data-field="image" maxlength="500" placeholder="/static/assets/box.webp" pattern="/?(static/assets|media)/[A-Za-z0-9_.-]+\\.(webp|jpg|jpeg|png)" dir="ltr"></label>'+
      '<div class="boxImageEditor"><label>رفع صورة البوكس<input type="file" accept="image/jpeg,image/png,image/webp" data-box-image-file></label>'+
      '<span class="micro" data-box-image-state aria-live="polite"></span>'+
      '<img class="boxImagePreview" data-box-image-preview alt="معاينة صورة البوكس" hidden></div>'+
      '<label>عدد التوصيلات في الفترة<input data-field="deliveries" type="number" min="1" max="31" step="1" required></label>'+
      '<p class="micro" data-delivery-limit aria-live="polite"></p>'+
      '<label>إجمالي السعر (ر.س)<input data-field="price_halalas" type="number" min="0.01" max="10000" step="0.01" required></label>'+
      '<label class="inlineOption"><input type="checkbox" data-field="delivery_included"> السعر شامل التوصيل</label>'+
      '<label class="inlineOption"><input type="checkbox" data-field="enabled"> إظهار الباقة</label>'+
      '<div data-contents></div><button type="button" class="button secondary" data-add-content>+ منتج لكل توصيل</button>'+
      '<details data-plan-advanced class="appearanceGroup"><summary>خيارات متقدمة للباقة</summary>'+
      '<label class="inlineOption"><input type="checkbox" data-restrict-cities> تخصيص مدن التوصيل لهذه الباقة</label>'+
      '<fieldset data-plan-cities hidden disabled><legend>مدن التوصيل لهذه الباقة</legend></fieldset>'+
      '<label class="inlineOption"><input type="checkbox" data-flexible> العميل يختار من قائمة منتجات</label>'+
      '<fieldset data-selection hidden disabled><legend>اختيارات العميل في كل توصيل</legend>'+
      '<label>عدد الخيارات المطلوبة<input data-pick-count type="number" min="1" max="6" step="1" required></label>'+
      '<div data-choices></div><button type="button" class="button secondary" data-add-choice>+ خيار للعميل</button></fieldset>'+
      '<label class="inlineOption"><input type="checkbox" data-rotate> محتويات مختلفة لكل توصيل</label>'+
      '<fieldset data-rotation hidden disabled><legend>جدول محتويات التوصيلات</legend>'+
      '<div data-delivery-menus></div><button type="button" class="button secondary" data-add-menu>+ إضافة توصيل</button>'+
      '<button type="button" class="button outline" data-remove-menu>إزالة التوصيل الأخير</button></fieldset></details>'+
      '<button type="button" class="button secondary" data-duplicate-plan>تكرار الباقة</button>'+
      '<button type="button" class="button secondary" data-share-plan>نسخ رابط الباقة</button>'+
      '<button type="button" class="button outline" data-delete-plan>حذف الباقة</button>'+
      '<button type="button" class="button primary full" data-save-plan>حفظ هذه الباقة</button></details>';
    for(const input of row.querySelectorAll('[data-field]')){
      const key=input.dataset.field;
      if(input.type==='checkbox')input.checked=plan[key]===true;
      else if(key==='purchase_type')input.value=plan[key]||'one_time';
      else if(key==='badge'||key==='image')input.value=plan[key]||'';
      else input.value=key==='price_halalas'?money(plan[key]):(plan[key]??'');
    }
    const editor=row.querySelector('[data-plan-editor]');
    const summary=row.querySelector('[data-plan-summary]');
    const imageInput=row.querySelector('[data-field=image]');
    const imageFile=row.querySelector('[data-box-image-file]');
    const imagePreview=row.querySelector('[data-box-image-preview]');
    const imageState=row.querySelector('[data-box-image-state]');
    const syncImagePreview=()=>{
      const src=imageInput?.value.trim();
      if(src&&imagePreview){imagePreview.src=src;imagePreview.hidden=false;}
      else if(imagePreview){imagePreview.hidden=true;imagePreview.removeAttribute('src');}
    };
    syncImagePreview();
    imageInput?.addEventListener('change',syncImagePreview);
    imageFile?.addEventListener('change',async()=>{
      const file=imageFile.files&&imageFile.files[0];
      if(!file)return;
      imageState.textContent='جارٍ رفع الصورة…';imageFile.disabled=true;
      try{
        const form=new FormData();form.append('image',file);
        const result=await call('/api/admin/subscription-offers/image','POST',form);
        if(!result||typeof result.image!=='string')throw Error('تعذّر رفع الصورة.');
        imageInput.value=result.image;syncImagePreview();imageFile.value='';dirty=true;
        imageState.textContent='تم رفع الصورة — احفظ البوكس لتثبيتها.';
      }catch(error){imageState.textContent=error.message||'تعذّر رفع الصورة.';}
      finally{imageFile.disabled=false;}
    });
    const cadenceControl=row.querySelector('[data-field=cadence]');
    const deliveryControl=row.querySelector('[data-field=deliveries]');
    const deliveryHint=row.querySelector('[data-delivery-limit]');
    deliveryHint.id='delivery-limit-'+plan.id;
    deliveryControl.setAttribute('aria-describedby',deliveryHint.id);
    function refreshDeliveryLimit(){
      const limit=deliveryLimit(cadenceControl.value);
      const count=Number(deliveryControl.value);
      const previous=doc?.offers.plans.find(item=>item.id===plan.id);
      const legacy=previous?.cadence==='monthly'&&cadenceControl.value==='monthly'&&
        previous.deliveries>limit&&previous.deliveries===count;
      deliveryControl.setAttribute('aria-invalid',String(count>limit&&!legacy));
      const message=cadenceControl.value==='daily'?'بوكس اليوم يقبل توصيلة واحدة فقط.':'الحد الأقصى '+limit+(limit===7?' توصيلات':' توصيلة')+' في الفترة.';
      const next=legacy?message+' باقة قديمة: يمكن إبقاؤها دون تغيير أو إيقافها، ويجب تصحيح العدد قبل تعديلها.':
        count>limit?message+' قلّل عدد التوصيلات قبل الحفظ.':message;
      if(deliveryHint.textContent!==next)deliveryHint.textContent=next;
    }
    row.addEventListener('input',refreshDeliveryLimit);
    row.addEventListener('change',refreshDeliveryLimit);
    refreshDeliveryLimit();
    function refreshPlanSummary(){
      const name=row.querySelector('[data-field=name]').value.trim()||'بوكس جديد';
      const cadenceValue=row.querySelector('[data-field=cadence]').value;
      const cadence=cadenceValue==='daily'?'يومي':cadenceValue==='weekly'?'أسبوعي':'شهري';
      const enabled=row.querySelector('[data-field=enabled]').checked?'مفعّل':'مخفي';
      summary.textContent=name+' · '+cadence+' · '+enabled;
    }
    summary.addEventListener('click',event=>{
      event.preventDefault();
      if(busy)return;
      if(editor.open)editor.open=false;
      else openPlan(row);
    });
    row.addEventListener('input',refreshPlanSummary);
    row.addEventListener('change',refreshPlanSummary);
    refreshPlanSummary();
    row.querySelector('[data-save-plan]').onclick=()=>saveOnePlan(row);
    row.querySelector('[data-duplicate-plan]').onclick=()=>duplicatePlan(row);
    row.querySelector('[data-share-plan]').onclick=()=>copyPlanLink(plan.id);
    row.querySelector('[data-plan-up]').onclick=()=>movePlan(row,'up');
    row.querySelector('[data-plan-down]').onclick=()=>movePlan(row,'down');
    row.querySelector('[data-delete-plan]').onclick=()=>{
      if(confirm('حذف الباقة من القائمة؟')){row.remove();dirty=true;updatePlanOrderControls();}
    };
    const contents=row.querySelector('[data-contents]');
    (plan.contents||[]).forEach(line=>contentRow(contents,line));
    row.querySelector('[data-add-content]').onclick=()=>{
      if(contents.children.length>=30){status('الحد الأقصى 30 سطرًا للباقة.');return;}
      contentRow(contents);dirty=true;
      contents.lastElementChild.querySelector('select').focus();
    };
    const flexible=row.querySelector('[data-flexible]');
    const selection=row.querySelector('[data-selection]');
    const choiceRows=row.querySelector('[data-choices]');
    flexible.checked=Boolean(plan.selection);
    row.querySelector('[data-pick-count]').value=plan.selection?.pick_count??1;
    (plan.selection?.choices||[]).forEach(line=>contentRow(choiceRows,line,'خيار للعميل'));
    const toggleSelection=()=>{selection.hidden=!flexible.checked;selection.disabled=!flexible.checked;};
    flexible.addEventListener('change',toggleSelection);
    toggleSelection();
    row.querySelector('[data-add-choice]').onclick=()=>{
      if(choiceRows.children.length>=24){status('الحد الأقصى 24 خيارًا للباقة.');return;}
      contentRow(choiceRows,{},'خيار للعميل');dirty=true;
      choiceRows.lastElementChild.querySelector('select').focus();
    };
    renderContributionEstimate(row);
    renderCityCoverage(row,plan.city_ids||[]);
    renderDeliveryMenus(row,plan.delivery_menus||[]);
    if(source)source.after(row);
    else list.append(row);
    return row;
  }
  function readContents(container){
    return Array.from(container.children,entry=>{
      const [product_id,variant_id,modifier_id]=JSON.parse(entry.querySelector('select').value);
      return {product_id,variant_id,modifier_id,quantity:Number(entry.querySelector('input').value)};
    });
  }
  function validControls(scope){
    for(const control of scope.querySelectorAll('input,textarea,select')){
      if(control.closest('[data-contribution-estimate]')||!control.willValidate||control.validity.valid)continue;
      revealControl(control);
      const label=control.closest('label')?.textContent.trim()||control.getAttribute('aria-label')||'الحقل المطلوب';
      status('راجع '+label+': '+control.validationMessage);
      control.reportValidity();
      return false;
    }
    return true;
  }
  function validPlanStructure(row,allowLegacy=true){
    const cadence=row.querySelector('[data-field=cadence]');
    const deliveries=row.querySelector('[data-field=deliveries]');
    if(Number(deliveries.value)>deliveryLimit(cadence.value)){
      const previous=doc?.offers.plans.find(item=>item.id===row.dataset.planId);
      let allowed=false;
      if(allowLegacy&&previous){
        try{allowed=legacyDeliveryAllowed(readPlan(row),previous);}catch{}
      }
      if(!allowed){
        status(cadence.value==='daily'?'بوكس اليوم يقبل توصيلة واحدة فقط.':
          cadence.value==='weekly'?'الباقة الأسبوعية تسمح بسبعة توصيلات كحد أقصى.':
          'الباقة الشهرية تسمح بـ 28 توصيلة كحد أقصى. صحّح العدد قبل الحفظ.');
        revealControl(deliveries);return false;
      }
    }
    if(row.querySelector('[data-restrict-cities]').checked&&!row.querySelector('[data-plan-cities] input:checked')){
      status('اختر مدينة واحدة على الأقل للباقة.');
      revealControl(row.querySelector('[data-restrict-cities]'));
      return false;
    }
    if(row.querySelector('[data-rotate]').checked){
      const menus=Array.from(row.querySelector('[data-delivery-menus]').children);
      if(menus.length!==Number(row.querySelector('[data-field=deliveries]').value)||
         menus.some(menu=>!menu.querySelector('[data-menu-contents]').children.length)){
        status('أضف قائمة منتجات لكل توصيل حسب العدد المحدد.');
        revealControl(row.querySelector('[data-rotate]'));
        return false;
      }
    }
    if(row.querySelector('[data-flexible]').checked &&
       row.querySelector('[data-choices]').children.length<Number(row.querySelector('[data-pick-count]').value)){
      status('أضف خيارات بعدد الاختيارات المطلوبة على الأقل.');
      revealControl(row.querySelector('[data-add-choice]'));
      return false;
    }
    return true;
  }
  function readPlan(row){
    const get=key=>row.querySelector('[data-field="'+key+'"]');
    return {id:row.dataset.planId,name:get('name').value.trim(),description:get('description').value.trim(),
      cadence:get('cadence').value,deliveries:Number(get('deliveries').value),
      price_halalas:Math.round(Number(get('price_halalas').value)*100),
      delivery_included:get('delivery_included').checked,enabled:get('enabled').checked,
      purchase_type:get('purchase_type')?.value||'one_time',badge:(get('badge')?.value||'').trim(),image:(get('image')?.value||'').trim(),
      city_ids:row.querySelector('[data-restrict-cities]').checked?
        Array.from(row.querySelectorAll('[data-plan-cities] input:checked'),input=>input.value):[],
      contents:readContents(row.querySelector('[data-contents]')),
      selection:row.querySelector('[data-flexible]').checked?{
        pick_count:Number(row.querySelector('[data-pick-count]').value),
        choices:readContents(row.querySelector('[data-choices]'))
      }:null,
      delivery_menus:row.querySelector('[data-rotate]').checked?
        Array.from(row.querySelectorAll('[data-menu-contents]'),readContents):[]};
  }
  function sameValue(a,b){
    if(a===b)return true;
    if(!a||!b||typeof a!=='object'||typeof b!=='object')return false;
    if(Array.isArray(a)!==Array.isArray(b))return false;
    const keys=Object.keys(a);
    return keys.length===Object.keys(b).length&&keys.every(key=>
      Object.prototype.hasOwnProperty.call(b,key)&&sameValue(a[key],b[key]));
  }
  function readOfferSettings(){
    return {enabled:el('subscriptionOffersEnabled').checked,
      banner_enabled:el('subscriptionBannerEnabled').checked,headline:el('subscriptionOffersHeadline').value.trim(),
      description:el('subscriptionOffersDescription').value.trim()};
  }
  async function persistOffers(offers,{progress,done,bulk=false}){
    busy=true;fields.disabled=true;status(progress);
    try{
      doc=await call(url+'?revision='+encodeURIComponent(doc.revision),'PUT',offers);
      visiblePlanIds=await loadVisiblePlans();
      if(bulk)render();
      else dirty=hasPendingOffers();
      status(done+(!bulk&&dirty?' توجد تعديلات أخرى غير محفوظة.':''));
    }catch(error){status(error.message);}
    finally{busy=false;fields.disabled=false;}
  }
  function hasPendingOffers(){
    try{
      return !sameValue(Array.from(list.children,readPlan),doc.offers.plans)||
        el('subscriptionOffersEnabled').checked!==doc.offers.enabled||
        el('subscriptionBannerEnabled').checked!==Boolean(doc.offers.banner_enabled)||
        el('subscriptionOffersHeadline').value.trim()!==doc.offers.headline||
        el('subscriptionOffersDescription').value.trim()!==doc.offers.description;
    }catch{return true;}
  }
  async function saveOnePlan(row){
    if(busy||!doc||!validControls(row)||!validPlanStructure(row))return;
    let plan;
    try{plan=readPlan(row);}
    catch{status('تعذّر قراءة محتويات الباقة. راجع المنتجات المختارة وحاول مرة أخرى.');return;}
    const plans=doc.offers.plans.slice();
    const index=plans.findIndex(item=>item.id===plan.id);
    if(index<0){
      if(plans.length>=20){status('يمكن إضافة 20 باقة كحد أقصى.');return;}
      plans.push(plan);
    }else plans[index]=plan;
    const offers={...doc.offers,plans};
    if(offers.enabled&&!plans.some(item=>item.enabled)){
      status('لا يمكن إخفاء آخر باقة ظاهرة. أوقف عرض القسم واحفظ الإعدادات أولًا.');return;
    }
    if(offers.enabled&&plan.enabled&&!confirm('اعتماد ظهور هذه الباقة للعملاء للاستفسار فقط؟'))return;
    await persistOffers(offers,{progress:'جارٍ حفظ هذه الباقة…',done:'تم حفظ هذه الباقة.'});
  }
  function duplicatePlan(row){
    if(list.children.length>=20){status('يمكن إضافة 20 باقة كحد أقصى.');return;}
    if(!validControls(row)||!validPlanStructure(row,false))return;
    const plan=readPlan(row);
    const name='نسخة من '+[...plan.name].slice(0,72).join('');
    const copy=planRow({...plan,id:crypto.randomUUID(),name,enabled:false},row);
    dirty=true;
    updatePlanOrderControls();
    openPlan(copy);
    copy.querySelector('[data-field=name]').focus();
    status('أُضيفت نسخة مخفية. عدّلها ثم احفظ الباقات.');
  }
  function render(){
    el('subscriptionOffersEnabled').checked=doc.offers.enabled;
    el('subscriptionBannerEnabled').checked=doc.offers.banner_enabled===true;
    el('subscriptionOffersHeadline').value=doc.offers.headline;
    el('subscriptionOffersDescription').value=doc.offers.description;
    list.replaceChildren();
    doc.offers.plans.forEach(plan=>planRow(plan));
    updatePlanOrderControls();
    dirty=false;
  }
  async function load(){
    if(busy||dirty&&!confirm('تجاهل تعديلات الباقات غير المحفوظة؟'))return;
    busy=true;fields.disabled=true;
    try{
      [doc,choices,cities,visiblePlanIds]=await Promise.all([
        call(url),call(url+'/choices'),call(url+'/cities'),loadVisiblePlans(),
      ]);
      render();status('تم تحميل الباقات.');
    }
    catch(error){status(error.message);}
    finally{busy=false;fields.disabled=!doc;}
  }
  el('subscriptionOfferAdd').onclick=()=>{
    if(list.children.length>=20){status('يمكن إضافة 20 باقة كحد أقصى.');return;}
    planRow({id:crypto.randomUUID(),cadence:'weekly',deliveries:1,enabled:false,delivery_included:false,purchase_type:'one_time',badge:'',image:''});
    dirty=true;
    updatePlanOrderControls();
    openPlan(list.lastElementChild);
    list.lastElementChild.querySelector('input').focus();
  };
  fields.addEventListener('input',event=>{
    if(!event.target.closest('[data-contribution-estimate]'))dirty=true;
  });
  el('subscriptionOfferSettingsSave').onclick=async()=>{
    if(busy||!doc||!validControls(el('subscriptionOfferDisplaySettings')))return;
    const offers={...doc.offers,...readOfferSettings()};
    if(offers.enabled&&!offers.plans.some(plan=>plan.enabled)){
      status('احفظ باقة مفعّلة أولًا، ثم فعّل عرض الاشتراكات.');
      el('subscriptionOffersEnabled').focus();return;
    }
    if(offers.enabled&&!confirm('اعتماد ظهور الباقات المفعلة للعملاء للاستفسار فقط؟'))return;
    await persistOffers(offers,{progress:'جارٍ حفظ إعدادات العرض…',done:'تم حفظ إعدادات العرض.'});
  };
  el('subscriptionOffersSave').onclick=async()=>{
    if(busy||!doc)return;
    if(!validControls(fields)||!Array.from(list.children).every(row=>validPlanStructure(row)))return;
    let plans;
    try{plans=Array.from(list.children,readPlan);}
    catch{status('تعذّر قراءة محتويات الباقة. راجع المنتجات المختارة وحاول مرة أخرى.');return;}
    const offers={...readOfferSettings(),plans};
    if(offers.enabled&&!plans.some(plan=>plan.enabled)){
      status('فعّل باقة واحدة على الأقل، أو أوقف إظهار قسم الاشتراكات قبل الحفظ.');
      revealControl(el('subscriptionOffersEnabled'));return;
    }
    if(offers.enabled&&!confirm('اعتماد ظهور الباقات المفعلة للعملاء للاستفسار فقط؟'))return;
    await persistOffers(offers,{progress:'جارٍ حفظ الباقات…',done:'تم حفظ الباقات. لا تُنشأ اشتراكات أو مدفوعات تلقائية.',bulk:true});
  };
  root.addEventListener('toggle',()=>{if(root.open&&!doc)load();});
  el('subscriptionOffersRefresh').onclick=load;
  window.addEventListener('beforeunload',event=>{if(dirty){event.preventDefault();event.returnValue='';}});
})();
