'use strict';
(() => {
  const root=document.getElementById('couponSettings');if(!root)return;
  const el=id=>document.getElementById(id);
  let doc=null,selected=null,busy=false,dirty=false;
  const say=text=>{el('couponStatus').textContent=text;};
  const amount=value=>{if(!/^\d+(\.\d{1,2})?$/.test(value))throw Error('اكتب مبلغًا صحيحًا حتى منزلتين عشريتين');return Math.round(Number(value)*100);};
  function typeUI(){const percent=el('couponKind').value==='percent';el('couponPercentGroup').hidden=!percent;el('couponPercent').required=percent;el('couponCap').disabled=!percent;}
  async function request(path='',method='GET',body){
    const send=async()=>{
      const headers=body?{'Content-Type':'application/json'}:{};
      if(method!=='GET'&&typeof ensureCsrfToken==='function'){const t=await ensureCsrfToken();if(t)headers['X-CSRF-Token']=t;}
      return fetch('/api/admin/coupons'+path,{method,cache:'no-store',headers,body:body?JSON.stringify(body):undefined});
    };
    const response=method!=='GET'&&typeof csrfRetry==='function'?await csrfRetry(send):await send();
    const data=await response.json();if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'تحقق من الكود والنسبة والتاريخ والحدود');return data;
  }
  function edit(item){
    selected=item?.id||null;el('couponForm').reset();
    el('couponCode').value=item?.code||'';el('couponCode').disabled=!!item;
    el('couponKind').value=item?.kind||'percent';el('couponPercent').value=item?.percent||10;
    el('couponMinimum').value=(item?.minimum_halalas||0)/100;
    el('couponCap').value=item?.maximum_discount_halalas==null?'':item.maximum_discount_halalas/100;
    el('couponUses').value=item?.maximum_uses??'';el('couponEnabled').checked=!!item?.enabled;
    el('couponExpiry').value=item?.expires_at?new Date(new Date(item.expires_at).getTime()+3*3600000).toISOString().slice(0,16):'';
    el('couponEditorTitle').textContent=item?'تعديل '+item.code:'كود جديد';dirty=false;typeUI();
  }
  function list(){
    el('couponList').replaceChildren();
    for(const item of doc.items){
      const button=document.createElement('button');button.type='button';button.className='button outline couponListItem';
      const offer=item.kind==='free_shipping'?'توصيل مجاني':'خصم '+item.percent+'٪';
      const state=!item.enabled?'معطّل':item.expires_at&&new Date(item.expires_at)<=new Date()?'منتهي':item.maximum_uses!=null&&item.used>=item.maximum_uses?'مستنفد':'مفعّل';
      button.textContent=item.code+' · '+offer+' · '+state+' · استخدام '+item.used+(item.maximum_uses?' / '+item.maximum_uses:'');
      button.onclick=()=>{if(!busy&&(!dirty||confirm('ترك التعديلات غير المحفوظة؟')))edit(item);};el('couponList').append(button);
    }
    if(!doc.items.length)el('couponList').textContent='لا توجد أكواد خصم بعد.';
    el('couponNew').disabled=doc.items.length>=100||busy;
  }
  async function load(){
    if(busy||dirty&&!confirm('ترك التعديلات غير المحفوظة؟'))return;
    busy=true;el('couponFields').disabled=true;
    try{doc=await request();list();edit(null);say('اختر كودًا للتعديل أو أنشئ كودًا جديدًا.');}
    catch(e){say(e.message);}finally{busy=false;el('couponFields').disabled=!doc;el('couponNew').disabled=!doc||doc.items.length>=100;}
  }
  root.addEventListener('toggle',()=>{if(root.open&&!doc)load();});
  el('couponRefresh').onclick=load;
  el('couponKind').onchange=typeUI;
  el('couponNew').onclick=()=>{if(!busy&&(!dirty||confirm('ترك التعديلات غير المحفوظة؟')))edit(null);};
  el('couponForm').addEventListener('input',()=>{dirty=true;});
  window.addEventListener('beforeunload',event=>{if(dirty){event.preventDefault();event.returnValue='';}});
  el('couponForm').addEventListener('submit',async event=>{
    event.preventDefault();if(busy||!doc)return;
    let body;
    try{
      const percent=el('couponKind').value==='percent';
      body={revision:doc.revision,code:el('couponCode').value.trim().toUpperCase(),kind:el('couponKind').value,
        percent:percent?Number(el('couponPercent').value):0,enabled:el('couponEnabled').checked,
        minimum_halalas:amount(el('couponMinimum').value),
        maximum_discount_halalas:percent&&el('couponCap').value?amount(el('couponCap').value):null,
        maximum_uses:el('couponUses').value?Number(el('couponUses').value):null,
        expires_at:el('couponExpiry').value?new Date(el('couponExpiry').value+':00+03:00').toISOString():null};
    }catch(e){say(e.message);return;}
    busy=true;el('couponFields').disabled=true;say('جارٍ الحفظ…');
    try{doc=await request(selected?'/'+selected:'',selected?'PUT':'POST',body);dirty=false;list();edit(doc.items.find(x=>x.code===body.code));say('حُفظ كود الخصم.');}
    catch(e){say(e.message+' — تعديلاتك باقية. عند التعارض حدّث القائمة.');}
    finally{busy=false;el('couponFields').disabled=false;el('couponNew').disabled=doc.items.length>=100;}
  });
})();
