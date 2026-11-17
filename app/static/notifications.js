'use strict';
(() => {
  const root=document.getElementById('whatsappNotifications');if(!root)return;
  const labels={queued:'في الانتظار',retry:'إعادة محاولة مؤجلة',sending:'جارٍ الإرسال',accepted:'قبله مزود واتساب',unknown:'النتيجة غير مؤكدة — تحتاج مراجعة',failed:'تعذر الإرسال',skipped:'تُرك لأن الطلب مغلق'};
  let busy=false;
  async function load(){
    if(busy)return;busy=true;document.getElementById('refreshNotifications').disabled=true;
    const state=document.getElementById('notificationStatus'),list=document.getElementById('notificationList');
    try{
      const response=await fetch('/api/admin/notifications/whatsapp',{cache:'no-store'});
      if(!response.ok)throw Error('تعذر تحديث حالة الإشعارات؛ حاول مجددًا');
      const data=await response.json();
      state.textContent=data.enabled?(data.configured?'الإشعارات مفعلة في إعدادات الخادم.':'إعدادات مزود واتساب غير مكتملة؛ الإشعارات محفوظة لحين إكمالها.'):'الإشعارات التلقائية غير مفعلة في إعدادات الخادم.';
      list.replaceChildren();
      for(const item of data.items){
        const row=document.createElement('p');row.className='micro';
        row.textContent='#'+item.id+' · '+(labels[item.state]||'حالة تحتاج مراجعة')+' · المحاولات '+item.attempt;
        list.append(row);
      }
      if(!data.items.length)list.textContent='لا توجد إشعارات مسجلة بعد.';
    }catch(error){state.textContent=error.message;}
    finally{busy=false;document.getElementById('refreshNotifications').disabled=false;}
  }
  root.addEventListener('toggle',()=>{if(root.open)load();});
  document.getElementById('refreshNotifications').onclick=load;
})();
