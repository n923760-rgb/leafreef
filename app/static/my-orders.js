'use strict';
(function () {
  const $ = id => document.getElementById(id);
  const history = window.LeafreefOrdersHistory;
  const fulfilmentStates = {new: 'استلمنا طلبك — بانتظار قبول المتجر', accepted: 'قُبل طلبك',
    preparing: 'طلبك قيد التجهيز', delivering: 'طلبك خرج للتوصيل', delivered: 'تم تسليم طلبك', canceled: 'أُلغي طلبك'};
  const paymentStates = {paid: 'مدفوع', test_paid: 'دفعة اختبار', refunded: 'مسترد', expired: 'فاتورة منتهية',
    canceled: 'ملغي', awaiting_payment: 'بانتظار الدفع', awaiting_transfer: 'بانتظار التحقق من التحويل',
    awaiting_confirmation: 'بانتظار تأكيد المتجر', payment_setup_failed: 'تعذر تجهيز الدفع'};
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };

  function card(entry, order) {
    const article = el('article', 'pageSection myOrderCard');
    const head = el('div', 'myOrderHead');
    head.append(el('h2', '', 'طلب #' + entry.ref));
    if (entry.saved_at) {
      head.append(el('small', 'micro', new Date(entry.saved_at).toLocaleDateString('ar-SA')));
    }
    article.append(head);
    if (order) {
      article.append(el('p', '', fulfilmentStates[order.fulfilment] || 'حالة الطلب قيد المراجعة'));
      const meta = [];
      if (paymentStates[order.status]) meta.push(paymentStates[order.status]);
      if (Number.isSafeInteger(order.total)) meta.push('الإجمالي ' + formatCustomerMoney(order.total));
      if (Array.isArray(order.items) && order.items.length) {
        meta.push(order.items.map(item => String(item.name || 'منتج') + ' × ' + String(item.quantity || 0)).join('، '));
      }
      if (meta.length) article.append(el('p', 'micro', meta.join(' · ')));
    } else {
      // Expired/invalid tracking links degrade to a removable card.
      article.append(el('p', 'micro', 'تعذّر جلب حالة هذا الطلب؛ قد يكون رابط المتابعة منتهيًا. يمكنك حذفه من القائمة.'));
    }
    const actions = el('div', 'pageActions');
    const track = el('a', 'btnPrimary', 'متابعة الطلب');
    track.href = '/status?ref=' + encodeURIComponent(entry.ref) + '&token=' + encodeURIComponent(entry.token);
    actions.append(track);
    if (order && order.fulfilment !== 'canceled' && Array.isArray(order.items) && order.items.length) {
      const repeat = el('a', 'btnGhost', 'إعادة الطلب');
      repeat.href = '/?repeat=' + encodeURIComponent(entry.ref) + '&token=' + encodeURIComponent(entry.token);
      actions.append(repeat);
    }
    const remove = el('button', 'btnGhost', 'حذف من القائمة');
    remove.type = 'button';
    remove.addEventListener('click', () => { history.forget(entry.ref); render(); });
    actions.append(remove);
    article.append(actions);
    return article;
  }

  async function render() {
    const list = $('myOrdersList'), empty = $('myOrdersEmpty'), loading = $('myOrdersLoading');
    const entries = history ? history.read() : [];
    list.replaceChildren();
    empty.hidden = entries.length > 0;
    loading.hidden = entries.length === 0;
    if (!entries.length) return;
    const results = await Promise.all(entries.map(async entry => {
      try {
        const response = await fetch('/api/orders/' + encodeURIComponent(entry.ref) +
          '?token=' + encodeURIComponent(entry.token), {cache: 'no-store'});
        if (!response.ok) return null;
        return await response.json();
      } catch { return null; }
    }));
    loading.hidden = true;
    entries.forEach((entry, index) => list.append(card(entry, results[index])));
  }
  render();
})();
