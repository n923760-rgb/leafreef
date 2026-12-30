'use strict';
(function () {
  const $ = id => document.getElementById(id);
  const token = new URLSearchParams(location.search).get('token') || '';
  const money = halalas => (Number(halalas) / 100).toFixed(2) + ' ر.س';
  const statusLabels = {pending: 'بانتظار سداد الدورة الأولى', active: 'نشط',
    paused: 'متوقف مؤقتًا', canceled: 'ملغى', completed: 'مكتمل'};
  const deliveryLabels = {scheduled: 'مجدولة', preparing: 'قيد التجهيز',
    delivering: 'قيد التوصيل', delivered: 'تم التوصيل', canceled: 'ملغاة',
    skipped: 'تم تخطيها'};
  const text = (tag, value, cls) => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    el.textContent = value == null ? '' : String(value);
    return el;
  };

  async function api(path, options) {
    const response = await fetch(path, {
      credentials: 'same-origin', referrerPolicy: 'no-referrer',
      headers: {Accept: 'application/json', 'Content-Type': 'application/json'},
      ...options,
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || 'تعذّر إتمام العملية');
    return data;
  }
  const base = '/api/subscription/customer/' + encodeURIComponent(token);

  function render(view) {
    $('subStatus').textContent = '';
    const summary = $('subSummary');
    summary.hidden = false;
    summary.replaceChildren(
      text('h2', view.plan_name),
      text('p', `الحالة: ${statusLabels[view.status] || view.status} · ${view.cadence === 'weekly' ? 'أسبوعي' : 'شهري'} · ${view.city_name || ''}`),
      text('p', `رصيدك: ${money(view.credit_halalas)}`),
    );
    if (view.cancel_effective_date) {
      summary.append(text('p', `الإلغاء سيسري بتاريخ ${view.cancel_effective_date}`));
    }
    if (view.invoice_url) {
      const link = text('a', 'ادفع الدورة الأولى الآن', 'btnPrimary');
      link.href = view.invoice_url;
      summary.append(link);
    }
    const cycles = $('subCycles');
    cycles.replaceChildren();
    (view.cycles || []).forEach(cycle => {
      const card = text('section', '', 'customerCard');
      card.append(text('h3', `الدورة ${cycle.index + 1}: ${cycle.start_date} إلى ${cycle.end_date}`));
      card.append(text('p', `المستحق ${money(cycle.due_halalas)} · المدفوع ${money(cycle.paid_halalas)} · المتبقي ${money(cycle.balance_halalas)}`));
      (cycle.deliveries || []).forEach(delivery => {
        const row = text('div', '', 'deliveryRow');
        const label = `${delivery.date}${delivery.window_start ? ` · ${delivery.window_start}–${delivery.window_end}` : ''} · ${deliveryLabels[delivery.status] || delivery.status}`;
        row.append(text('span', label));
        if (delivery.status === 'scheduled' && ['active', 'paused'].includes(view.status)) {
          const btn = text('button', 'تخطي هذه التوصيلة', 'btnGhost');
          btn.type = 'button';
          btn.addEventListener('click', async () => {
            const policyText = view.skip_policy === 'credit'
              ? 'ستُضاف قيمة التوصيلة إلى رصيدك.' : 'ستُستبدل التوصيلة بموعد لاحق متاح.';
            if (!confirm(`تخطي توصيلة ${delivery.date}؟ ${policyText}`)) return;
            await act('/skip', {delivery_id: delivery.id, confirmed: true});
          });
          row.append(btn);
        }
        card.append(row);
      });
      cycles.append(card);
    });
    const actions = $('subActions');
    actions.hidden = ['canceled', 'completed'].includes(view.status);
    $('pauseBtn').hidden = view.status !== 'active';
    $('pauseMode').hidden = view.status !== 'active';
    $('resumeBtn').hidden = view.status !== 'paused';
    if (view.terms_text) {
      $('subTerms').hidden = false;
      $('subTermsText').textContent = view.terms_text;
    }
  }

  async function act(path, body) {
    try {
      $('subStatus').textContent = 'جارٍ التنفيذ…';
      const result = await api(base + path, {method: 'POST', body: JSON.stringify(body)});
      render(result.view);
      $('subStatus').textContent = 'تم التنفيذ.';
    } catch (error) {
      $('subStatus').textContent = error.message;
    }
  }

  $('pauseBtn').addEventListener('click', () => {
    if (confirm('إيقاف الاشتراك مؤقتًا؟')) {
      act('/pause', {mode: $('pauseMode').value, confirmed: true});
    }
  });
  $('resumeBtn').addEventListener('click', () => {
    if (confirm('استئناف الاشتراك وإزاحة المواعيد بمقدار فترة الإيقاف؟')) {
      act('/resume', {confirmed: true});
    }
  });
  $('cancelBtn').addEventListener('click', () => {
    if (confirm('إلغاء الاشتراك من نهاية الدورة المدفوعة الحالية؟')) {
      act('/cancel', {confirmed: true});
    }
  });

  if (!token) {
    $('subStatus').textContent = 'رابط الاشتراك غير مكتمل؛ افتح الرابط الذي وصلك من المتجر.';
    return;
  }
  api(base).then(render).catch(error => {
    $('subStatus').textContent = error.message;
  });
})();
