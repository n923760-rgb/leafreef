'use strict';
(function () {
  const $ = id => document.getElementById(id);
  if (!$('subscriptionCompleteSettings')) return;
  let revision = '';
  const status = message => { $('subscriptionCompleteStatus').textContent = message; };

  async function call(path, method, body) {
    const response = await fetch(path, {
      method: method || 'GET', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', Accept: 'application/json'},
      body: body ? JSON.stringify(body) : undefined,
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || 'تعذّر إتمام العملية');
    return data;
  }

  async function loadPolicy() {
    try {
      const data = await call('/api/admin/subscription-complete/policy');
      revision = data.revision;
      $('subscriptionTermsText').value = data.policy.terms_text || '';
      $('subscriptionSkipPolicy').value = data.policy.skip_policy || '';
      $('subscriptionCreditLimit').value = (data.policy.credit_limit_halalas || 0) / 100;
      status(data.purchase_ready
        ? 'سياسة الشراء مكتملة؛ يبقى الشراء مغلقًا حتى تفعيل بوابة البيئة.'
        : 'أكمل نص الشروط وسياسة التخطي قبل فتح شراء الاشتراكات.');
    } catch (error) {
      status(error.message);
    }
  }

  $('subscriptionPolicySave')?.addEventListener('click', async () => {
    try {
      const credit = Math.round(Number($('subscriptionCreditLimit').value || 0) * 100);
      const data = await call('/api/admin/subscription-complete/policy', 'PUT', {
        revision,
        policy: {
          terms_text: $('subscriptionTermsText').value,
          skip_policy: $('subscriptionSkipPolicy').value,
          credit_limit_halalas: credit,
        },
      });
      revision = data.revision;
      status('حُفظت سياسة الاشتراكات.');
    } catch (error) { status(error.message); }
  });

  const contractId = () => $('subscriptionCompleteContract').value.trim();
  async function action(path, body, done) {
    if (!contractId()) { status('أدخل مرجع العقد أولاً.'); return; }
    try {
      const data = await call(
        '/api/admin/subscription-complete/' + encodeURIComponent(contractId()) + path,
        'POST', body);
      status(done(data));
    } catch (error) { status(error.message); }
  }

  $('subscriptionTokenRotate')?.addEventListener('click', () =>
    action('/token/rotate', {confirmed: true},
      data => 'رابط العميل الجديد (يُعرض مرة واحدة): ' + location.origin + data.customer_url));
  $('subscriptionTokenRevoke')?.addEventListener('click', () =>
    action('/token/revoke', {confirmed: true}, () => 'أُلغي رابط العميل.'));
  $('subscriptionAdminPause')?.addEventListener('click', () =>
    action('/pause', {confirmed: true, mode: $('subscriptionPauseMode').value},
      () => 'أُوقف الاشتراك مؤقتًا.'));
  $('subscriptionAdminResume')?.addEventListener('click', () =>
    action('/resume', {confirmed: true},
      data => `استؤنف الاشتراك وأُزيح الجدول ${data.shift_days} يومًا.`));
  $('subscriptionAdminCancel')?.addEventListener('click', () => {
    if (confirm('إلغاء فوري للاشتراك وتوثيق الرصيد غير المستهلك؟')) {
      action('/cancel', {confirmed: true},
        data => `أُلغي الاشتراك؛ الرصيد الموثّق ${(data.credit_halalas / 100).toFixed(2)} ر.س.`);
    }
  });
  $('subscriptionAdminSkip')?.addEventListener('click', () => {
    const deliveryId = $('subscriptionCompleteDelivery').value.trim();
    if (!deliveryId) { status('أدخل مرجع التوصيلة أولاً.'); return; }
    action('/skip', {confirmed: true, delivery_id: deliveryId, reason: 'admin'},
      data => data.policy === 'credit'
        ? `تم التخطي وأُضيف ${(data.credit_halalas / 100).toFixed(2)} ر.س إلى الرصيد.`
        : `تم التخطي والاستبدال بتاريخ ${data.replacement_date}.`);
  });

  loadPolicy();
})();
