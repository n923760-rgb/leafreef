'use strict';
(function () {
  const $ = id => document.getElementById(id);
  const arDigits = s => String(s).replace(/\d/g, d => '٠١٢٣٤٥٦٧٨٩'[d]);
  const money = halalas => arDigits((Number(halalas) / 100).toFixed(2).replace('.', '٫')) + ' ر.س';
  const safeContact = value => typeof value === 'string' && /^https:\/\/wa\.me\/9665[0-9]{8}$/.test(value) ? value : '';
  const text = (tag, value, cls) => { const el = document.createElement(tag); if (cls) el.className = cls; el.textContent = value == null ? '' : String(value); return el; };
  const cartEligible = plan => Boolean(plan && plan.cart_enabled && plan.cadence === 'daily');
  const cadenceAdverb = c => c === 'daily' ? 'يومياً' : c === 'weekly' ? 'أسبوعياً' : 'شهرياً';
  const cadenceName = c => c === 'daily' ? 'يومية' : c === 'weekly' ? 'أسبوعية' : 'شهرية';
  const cadenceUnit = c => c === 'daily' ? ' / يوم' : c === 'weekly' ? ' / أسبوع' : ' / شهر';
  const itemLabel = item => arDigits([item.name, item.variant_name, `${item.weight} ${item.unit} × ${item.quantity}`, ...(Array.isArray(item.modifiers) ? item.modifiers : [])].filter(Boolean).join(' · '));
  let catalog = null, current = null, selected = new Set(), cityFee = null, contact = '', productImages = new Map();

  function showEmpty(message) {
    $('builder').hidden = true;
    $('subsLoading').hidden = true;
    $('subsEmpty').hidden = false;
    if (message) $('subsEmptyText').textContent = message;
  }

  function renderPlans(plans) {
    const list = $('planList'); list.replaceChildren();
    plans.forEach((plan, index) => {
      const btn = document.createElement('button');
      btn.type = 'button'; btn.className = 'planBtn'; btn.dataset.plan = plan.id;
      btn.setAttribute('aria-pressed', String(index === 0));
      if (typeof plan.image === 'string' && /^\/(?:static\/assets|media)\/[A-Za-z0-9_.-]+\.(?:webp|jpg|jpeg|png)$/.test(plan.image)) {
        const thumb = document.createElement('img'); thumb.className = 'planThumb'; thumb.width = 64; thumb.height = 64; thumb.src = plan.image; thumb.alt = ''; thumb.loading = 'lazy';
        btn.classList.add('hasImage'); btn.append(thumb);
      }
      const head = document.createElement('span'); head.className = 'planBtnHead';
      head.append(text('b', plan.name), text('strong', money(plan.price_halalas) + cadenceUnit(plan.cadence)));
      const deliveryCount = plan.deliveries === 1 ? 'توصيلة واحدة' : plan.deliveries === 2 ? 'توصيلتان' : `${arDigits(plan.deliveries)} توصيلات`;
      const purchase = plan.purchase_type === 'recurring' ? 'متكرر — استفسار عبر واتساب' : 'طلب لمرة واحدة';
      const details = [deliveryCount, purchase, plan.delivery_included ? 'شامل التوصيل' : null].filter(Boolean).join(' · ');
      const contentItems = Array.isArray(plan.contents) ? plan.contents
        : Array.isArray(plan.delivery_menus) ? plan.delivery_menus.flat() : [];
      if (contentItems.length) {
        const grams = contentItems.reduce((sum, item) =>
          sum + (Number(item.weight) || 0) * (Number(item.quantity) || 1), 0);
        const summary = arDigits(contentItems.length) + ' أصناف' +
          (grams > 0 ? ' · نحو ' + arDigits((grams / 1000).toFixed(2).replace(/\.?0+$/, '')) + ' كغ' : '');
        btn.append(text('small', summary, 'planSummary'));
      }
      if (plan.badge) btn.append(text('span', plan.badge, 'planBadge'));
      if (plan.description) btn.append(head, text('span', plan.description, 'planDesc'), text('small', details));
      else btn.append(head, text('small', details));
      btn.addEventListener('click', () => selectPlan(plan.id));
      list.append(btn);
    });
  }

  function renderContents(plan) {
    const list = $('contentsList'); list.replaceChildren();
    const items = [];
    if (Array.isArray(plan.contents)) items.push(...plan.contents);
    else if (Array.isArray(plan.delivery_menus)) items.push(...plan.delivery_menus.flat());
    if (items.length) {
      items.forEach(item => {
        const row = document.createElement('li');
        row.append(text('span', itemLabel(item)));
        list.append(row);
      });
      return;
    }
    const lines = String(plan.description || '').split(/\r?\n/).map(line => line.trim()).filter(Boolean);
    if (lines.length) {
      lines.forEach(line => {
        const row = document.createElement('li');
        row.append(text('span', line));
        list.append(row);
      });
      return;
    }
    list.append(text('li', 'تُحدد المحتويات عند تأكيد البوكس.', 'mutedLine'));
  }

  function eligibleCities(plan) {
    const cities = catalog.cities ?? (catalog.zones ?? []).filter(zone => !zone.district);
    if (!Array.isArray(plan.city_ids) || !plan.city_ids.length) return cities;
    return cities.filter(city => plan.city_ids.includes(city.id));
  }

  function renderCities(plan) {
    const select = $('citySelect'); select.replaceChildren();
    const placeholder = new Option('اختر المدينة', ''); placeholder.disabled = true; placeholder.selected = true;
    select.add(placeholder);
    eligibleCities(plan).forEach(city => {
      const opt = new Option(city.city, city.id); opt.dataset.fee = city.fee_halalas ?? '';
      select.add(opt);
    });
    cityFee = null; select.value = '';
  }

  function renderChoices(plan) {
    const wrap = $('choiceList'); wrap.replaceChildren();
    const choices = Array.isArray(plan.selection?.choices) ? plan.selection.choices : [];
    const title = $('choicesTitle');
    if (title) title.textContent = choices.length ? '٢ · اختر مكوناتك' : '٢ · حدد مدينة التوصيل';
    const note = $('builderNote');
    if (note) note.textContent = choices.length
      ? cartEligible(plan) ? 'اختياراتك ضمن سعر البوكس وتُضاف إلى محتوياته الأساسية. أضفه إلى السلة لإتمام الطلب، أو استفسر عبر واتساب.' : 'اختياراتك ضمن سعر البوكس وتُضاف إلى محتويات البوكس الأساسية. هذا استفسار فقط، لا ينشئ اشتراكاً ملزماً ولا يتطلب دفعاً الآن؛ نؤكد التفاصيل والمواعيد معك عبر واتساب.'
      : 'هذا استفسار فقط، لا ينشئ اشتراكاً ملزماً ولا يتطلب دفعاً الآن؛ نؤكد التفاصيل والمواعيد معك عبر واتساب.';
    selected = new Set();
    if (!choices.length) { wrap.append(text('p', 'هذا البوكس لا يتطلب اختيارات إضافية.', 'mutedLine')); return; }
    choices.forEach((item, index) => {
      const id = item.product_id ? [item.product_id, item.variant_id || 'default', item.modifier_id || ''].join('|') : String(item.id || index);
      const label = document.createElement('label'); label.className = 'choiceCard';
      const input = document.createElement('input'); input.type = 'checkbox'; input.value = id;
      const mark = document.createElement('span'); mark.className = 'choiceMark'; mark.setAttribute('aria-hidden', 'true');
      const imgSrc = productImages.get(item.name);
      if (imgSrc) {
        const img = document.createElement('img'); img.width = 40; img.height = 40;
        img.src = /^\/static\/assets\/[A-Za-z0-9_.-]+\.webp$/.test(imgSrc) ? imgSrc.replace(/\.webp$/, '-96.webp') : imgSrc;
        img.alt = ''; img.loading = 'lazy'; mark.append(img);
      }
      else mark.textContent = String(item.name || '•').trim().charAt(0);
      const body = document.createElement('span'); body.className = 'choiceBody';
      body.append(text('b', item.name), text('small', itemLabel({ ...item, name: '', modifiers: [] }).replace(/^ · /, '')));
      label.append(input, mark, body);
      input.addEventListener('change', () => {
        const pick = plan.selection.pick_count;
        if (input.checked) {
          if (selected.size >= pick) { input.checked = false; return; }
          selected.add(id);
        } else selected.delete(id);
        refreshChoices(plan);
        refresh(plan);
      });
      wrap.append(label);
    });
  }

  function refreshChoices(plan) {
    const pick = Number(plan.selection?.pick_count) || 0;
    if (!pick) return;
    const atMax = selected.size >= pick;
    document.querySelectorAll('#choiceList input[type=checkbox]').forEach(input => {
      input.disabled = atMax && !input.checked;
      input.closest('.choiceCard')?.classList.toggle('isSelected', input.checked);
      input.closest('.choiceCard')?.classList.toggle('isLimit', atMax && !input.checked);
    });
  }

  function estimate(plan, city) {
    if (!city) return null;
    const fee = plan.delivery_included === true ? 0 : Number(city.fee_halalas);
    const planPrice = Number(plan.price_halalas), deliveries = Number(plan.deliveries);
    if (!Number.isSafeInteger(fee) || fee < 0 || !Number.isSafeInteger(planPrice) || planPrice < 0 || !Number.isSafeInteger(deliveries) || deliveries < 1) return null;
    const shipping = fee * deliveries, total = planPrice + shipping;
    return Number.isSafeInteger(shipping) && Number.isSafeInteger(total) ? { shipping, total } : null;
  }

  function refresh(plan) {
    const pick = Number(plan.selection?.pick_count) || 0;
    const status = $('pickStatus');
    status.hidden = !pick;
    if (pick) status.textContent = selected.size === pick ? `اكتمل الاختيار · ${arDigits(selected.size)} من ${arDigits(pick)}` : `مطلوب ${arDigits(pick)} · اخترت ${arDigits(selected.size)}`;
    else status.textContent = '';
    $('planChip').textContent = `${plan.name} · ${money(plan.price_halalas)} ${cadenceAdverb(plan.cadence)}`;
    $('estPlan').textContent = money(plan.price_halalas);
    const city = eligibleCities(plan).find(c => c.id === $('citySelect').value);
    const amounts = estimate(plan, city);
    $('estShip').textContent = amounts ? money(amounts.shipping) : (plan.delivery_included ? 'مشمول' : 'يُحدد بالمدينة');
    $('estTotal').textContent = amounts ? money(amounts.total) : 'بانتظار المدينة';
    const ready = Boolean(city) && selected.size === pick;
    const cartBtn = $('addBoxToCart');
    if (cartBtn && cartEligible(plan)) {
      cartBtn.disabled = selected.size !== pick;
      cartBtn.textContent = pick && selected.size !== pick
        ? `اختر ${arDigits(pick - selected.size)} مكونات للإضافة إلى السلة` : 'أضف إلى السلة';
    }
    const needMore = Math.max(0, pick - selected.size);
    const link = $('inquiryLink'), stickyLink = $('inquiryLinkSticky');
    const cityNote = plan.delivery_included ? 'اختر المدينة للتأكد من التغطية.' : 'اختر المدينة لحساب التوصيل.';
    $('readyNote').textContent = ready ? 'جاهز — نكمل التفاصيل عبر واتساب.' : (!city ? cityNote : `اختر ${arDigits(pick - selected.size)} مكوّناً إضافياً.`);
    const cadenceLabel = cadenceAdverb(plan.cadence);
    const missingCity = plan.delivery_included ? 'اختر المدينة للتأكد من التغطية' : 'اختر المدينة للتوصيل';
    const missing = needMore ? `باقي ${arDigits(needMore)} ${needMore === 1 ? 'مكون' : 'مكونات'}${city ? '' : ' + المدينة'}` : (!city ? missingCity : 'شامل التوصيل التقديري');
    $('stickyPlan').textContent = `${plan.name} · ${cadenceLabel} · ${missing}`;
    $('stickyTotal').textContent = amounts ? money(amounts.total)
      : (plan.delivery_included ? `${money(plan.price_halalas)} · شامل التوصيل` : `${money(plan.price_halalas)} + التوصيل`);
    if (!ready) { [link, stickyLink].forEach(item => { item.removeAttribute('href'); item.setAttribute('aria-disabled', 'true'); }); return; }
    const lines = [
      `مرحبًا، أرغب بالاستفسار عن ${plan.name} (${plan.id})`,
      `مدينة التوصيل: ${city.city}`,
      `سعر البوكس المعروض: ${money(plan.price_halalas)}${cadenceUnit(plan.cadence)}`,
      `نوع الشراء: ${plan.purchase_type === 'recurring' ? 'متكرر (استفسار عبر واتساب)' : 'طلب لمرة واحدة'}`,
      `عدد التوصيلات: ${arDigits(plan.deliveries)} · ${plan.delivery_included ? 'شامل التوصيل' : 'التوصيل يُحسب حسب المدينة'}`,
    ];
    if (amounts) lines.push(`التوصيل: ${money(amounts.shipping)}`, `الإجمالي التقديري: ${money(amounts.total)}`);
    else lines.push('رسوم التوصيل والإجمالي يحتاجان إلى تأكيد.');
    const chosen = Array.from(document.querySelectorAll('#choiceList input:checked')).map(input => input.closest('.choiceCard')?.querySelector('.choiceBody b')?.textContent || '');
    if (chosen.length) lines.push('اختيارات كل توصيل:', ...chosen);
    lines.push('أرغب بتأكيد التفاصيل والأسعار والمواعيد قبل تأكيد البوكس.');
    const href = contact + '?text=' + encodeURIComponent(lines.join('\n'));
    [link, stickyLink].forEach(item => { item.href = href; item.removeAttribute('aria-disabled'); });
  }

  function selectPlan(id) {
    const plans = catalog.subscription_offers.plans;
    current = plans.find(plan => plan.id === id) || plans[0];
    document.querySelectorAll('.planBtn').forEach(btn => btn.setAttribute('aria-pressed', String(btn.dataset.plan === current.id)));
    updateCrate(current);
    const planNote = $('planNote');
    if (planNote) planNote.textContent = current.delivery_included
      ? 'سعر هذا البوكس شامل التوصيل ضمن المدن المتاحة.'
      : 'التوصيل يُحسب حسب المدينة بعد اختيار البوكس.';
    const cartBtn = $('addBoxToCart');
    if (cartBtn) { cartBtn.hidden = !cartEligible(current); cartBtn.dataset.plan = current.id; cartBtn.textContent = 'أضف إلى السلة'; }
    renderContents(current); renderCities(current); renderChoices(current); refreshChoices(current); refresh(current); renderPurchase(current);
  }

  const crateAssets = [
    ['فلفل حار', '/static/assets/chili-96.webp'], ['فلفل', '/static/assets/pepper-96.webp'], ['طماط', '/static/assets/tomato-96.webp'],
    ['جزر', '/static/assets/carrot-96.webp'], ['بصل', '/static/assets/onion-96.webp'], ['ثوم', '/static/assets/garlic-96.webp'],
    ['زنج', '/static/assets/ginger-96.webp'],
  ];
  const crateEmoji = [['بطاط', '🥔'], ['خضار', '🥬'], ['ورق', '🥬'], ['نعناع', '🌿']];
  function planLines(plan) {
    const items = [];
    if (Array.isArray(plan.contents)) items.push(...plan.contents);
    else if (Array.isArray(plan.delivery_menus)) items.push(...plan.delivery_menus.flat());
    if (items.length) return items.map(itemLabel);
    return String(plan.description || '').split(/\r?\n/).map(line => line.trim()).filter(Boolean);
  }
  function updateCrate(plan) {
    const caption = $('crateMiniPlan');
    if (caption) caption.textContent = plan.name || '';
    const slots = $('crateMiniSlots');
    if (!slots) return;
    slots.replaceChildren();
    const lines = planLines(plan).slice(0, 4);
    if (!lines.length) return;
    lines.forEach(line => {
      const slot = document.createElement('span'); slot.className = 'miniSlot filled';
      const asset = crateAssets.find(([word]) => line.includes(word));
      const product = [...productImages.entries()].find(([name]) => name.includes(line.slice(0, 3)));
      const image = asset ? asset[1] : (product ? product[1] : '');
      if (image) {
        const img = document.createElement('img'); img.src = image; img.width = 96; img.height = 96; img.alt = '';
        slot.append(img);
      } else {
        const emoji = crateEmoji.find(([word]) => line.includes(word));
        slot.textContent = emoji ? emoji[1] : String(line).trim().charAt(0);
      }
      slots.append(slot);
    });
  }

  function renderPlanOverview(plans) {
    const names = [...new Set(plans.map(plan => cadenceName(plan.cadence)))];
    const cadenceText = names.length === 1 ? `باقات ${names[0]}` : `باقات ${names.join(' و')}`;
    const cadenceBadge = $('subsCadenceBadge');
    if (cadenceBadge) cadenceBadge.textContent = names.length === 1 ? (names[0] === 'أسبوعية' ? 'أسبوعي' : names[0] === 'يومية' ? 'يومي' : 'شهري') : 'باقات متنوعة';
    const cadenceInfo = $('infoCadenceText');
    if (cadenceInfo) cadenceInfo.textContent = cadenceText;
    const hasChoices = plans.some(plan => Array.isArray(plan.selection?.choices) && plan.selection.choices.length > 0);
    const choicesInfo = $('infoChoicesText');
    if (choicesInfo) choicesInfo.textContent = hasChoices ? 'تختار المكونات المطلوبة لكل بوكس' : 'مكونات كل بوكس موضحة في بطاقته';
    const allIncluded = plans.every(plan => plan.delivery_included === true);
    const anyIncluded = plans.some(plan => plan.delivery_included === true);
    const deliveryInfo = $('infoDeliveryText');
    if (deliveryInfo) deliveryInfo.textContent = allIncluded ? 'شامل التوصيل ضمن المدن المتاحة' : (anyIncluded ? 'التوصيل حسب البوكس والمدينة' : 'يُحسب حسب المدينة');
  }


  // --- In-store subscription purchase (weekly/monthly, first cycle only) ---
  let purchaseQuote = null, purchaseRequestId = '';
  const purchaseEnabled = () => Boolean(catalog?.subscription_purchase?.enabled);
  const purchasable = plan => purchaseEnabled() && plan && ['weekly', 'monthly'].includes(plan.cadence);
  const isoDate = d => d.toISOString().slice(0, 10);
  function defaultDates(plan, anchorValue) {
    const anchor = anchorValue ? new Date(anchorValue + 'T12:00:00') : new Date(Date.now() + 86400000);
    const cycleDays = plan.cadence === 'weekly' ? 7 : 28;
    const dates = [];
    for (let i = 0; i < plan.deliveries; i++) {
      const d = new Date(anchor);
      d.setDate(d.getDate() + Math.floor(i * cycleDays / plan.deliveries));
      dates.push(isoDate(d));
    }
    return {anchor: isoDate(anchor), dates};
  }
  function renderPurchase(plan) {
    const box = $('purchaseBox');
    if (!box) return;
    box.hidden = !purchasable(plan);
    purchaseQuote = null;
    if ($('purchaseSummary')) $('purchaseSummary').hidden = true;
    if ($('purchaseResult')) $('purchaseResult').hidden = true;
    if (!purchasable(plan)) return;
    const method = $('purchaseMethod');
    if (method && !method.options?.length) {
      const labels = {bank: 'تحويل بنكي — تأكيد يدوي', whatsapp: 'تأكيد عبر واتساب', moyasar: 'دفع إلكتروني'};
      (catalog.subscription_purchase.methods || []).forEach(name => {
        const opt = new Option(labels[name] || name, name); method.add(opt);
      });
    }
    const account = $('purchaseAccount');
    if (account && !account.options?.length) {
      (catalog.transfer_accounts || []).forEach(item => {
        const opt = new Option(`${item.name} · ${item.reference}`, item.id); account.add(opt);
      });
    }
    if ($('purchaseAccountRow')) $('purchaseAccountRow').hidden = method?.value !== 'bank';
    const anchorInput = $('purchaseAnchor');
    if (anchorInput && !anchorInput.value) anchorInput.value = defaultDates(plan).anchor;
    renderPurchaseDates(plan);
    loadPurchaseWindows();
  }
  function renderPurchaseDates(plan) {
    const wrap = $('purchaseDates');
    if (!wrap || !purchasable(plan)) return;
    const {dates} = defaultDates(plan, $('purchaseAnchor')?.value);
    wrap.replaceChildren();
    dates.forEach((value, index) => {
      const row = document.createElement('div');
      const label = text('label', `توصيلة ${arDigits(index + 1)}`);
      const input = document.createElement('input');
      input.type = 'date'; input.value = value; input.className = 'purchaseDate';
      input.setAttribute('aria-label', `تاريخ التوصيلة ${index + 1}`);
      row.append(label, input);
      wrap.append(row);
    });
  }
  async function loadPurchaseWindows() {
    const select = $('purchaseWindow');
    const cityId = $('citySelect')?.value;
    if (!select || !cityId || typeof fetch !== 'function') return;
    try {
      const response = await fetch('/api/delivery-options?zone_id=' + encodeURIComponent(cityId),
        {headers: {Accept: 'application/json'}, credentials: 'same-origin'});
      if (!response.ok) return;
      const data = await response.json();
      const windows = data.days?.find(day => day.windows?.length)?.windows || [];
      select.replaceChildren();
      windows.forEach(win => {
        const opt = new Option(`${win.start} – ${win.end}`, `${win.start}|${win.end}`);
        select.add(opt);
      });
    } catch {}
  }
  function purchasePayload() {
    const plan = current;
    const [windowStart, windowEnd] = String($('purchaseWindow')?.value || '').split('|');
    const dates = Array.from(document.querySelectorAll('.purchaseDate')).map(input => input.value);
    const selectedKeys = Array.from(selected).map(key => key.split('|'));
    if (!purchaseRequestId) {
      purchaseRequestId = Array.from(crypto.getRandomValues(new Uint8Array(16)),
        b => b.toString(16).padStart(2, '0')).join('');
    }
    return {
      request_id: purchaseRequestId,
      customer_name: $('purchaseName')?.value?.trim() || '',
      customer_phone: $('purchasePhone')?.value?.trim() || '',
      plan_id: plan.id,
      revision: catalog.subscription_offers.revision || '',
      city_id: $('citySelect')?.value || '',
      anchor: $('purchaseAnchor')?.value || '',
      selected: selectedKeys,
      address: $('purchaseAddress')?.value?.trim() || '',
      window_start: windowStart || '', window_end: windowEnd || '',
      delivery_dates: dates,
      method: $('purchaseMethod')?.value || '',
      transfer_account_id: $('purchaseMethod')?.value === 'bank'
        ? ($('purchaseAccount')?.value || null) : null,
    };
  }
  async function purchasePost(path, payload) {
    const response = await fetch(path, {
      method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', Accept: 'application/json'},
      body: JSON.stringify(payload),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || 'تعذّر إتمام العملية؛ راجع البيانات وحاول مجددًا');
    return data;
  }
  function initPurchase() {
    $('purchaseAnchor')?.addEventListener('change', () => renderPurchaseDates(current));
    $('purchaseMethod')?.addEventListener('change', () => {
      if ($('purchaseAccountRow')) $('purchaseAccountRow').hidden = $('purchaseMethod').value !== 'bank';
      purchaseQuote = null;
    });
    $('citySelect')?.addEventListener('change', loadPurchaseWindows);
    $('purchaseAccepted')?.addEventListener('change', () => {
      if ($('purchaseAccept')) $('purchaseAccept').disabled = !$('purchaseAccepted').checked;
    });
    $('purchaseQuote')?.addEventListener('click', async () => {
      const status = $('purchaseStatus');
      try {
        if (status) status.textContent = 'جارٍ احتساب السعر من المتجر…';
        purchaseQuote = await purchasePost('/api/subscription/purchase/quote', purchasePayload());
        $('purchaseSummary').hidden = false;
        $('purchaseTotal').textContent =
          `إجمالي الدورة الأولى: ${money(purchaseQuote.total_halalas)} (${arDigits(purchaseQuote.deliveries)} توصيلات، ${cadenceAdverb(purchaseQuote.cadence)}). لا يوجد خصم متكرر تلقائي.`;
        $('purchaseTerms').textContent = purchaseQuote.terms_text +
          (purchaseQuote.skip_policy === 'credit'
            ? '\nتخطي توصيلة: تُضاف قيمتها إلى رصيدك.'
            : '\nتخطي توصيلة: تُستبدل بتوصيلة في موعد لاحق متاح.');
        if (status) status.textContent = 'راجع السعر والشروط ثم أكّد الاشتراك.';
      } catch (error) {
        purchaseQuote = null;
        if (status) status.textContent = error.message;
      }
    });
    $('purchaseAccept')?.addEventListener('click', async () => {
      const status = $('purchaseStatus');
      if (!purchaseQuote) { if (status) status.textContent = 'احسب السعر أولاً.'; return; }
      try {
        const result = await purchasePost('/api/subscription/purchase/accept', {
          ...purchasePayload(), accepted: true,
          quote_token: purchaseQuote.quote_token,
          quote_expires: purchaseQuote.quote_expires,
        });
        const box = $('purchaseResult');
        box.replaceChildren();
        box.hidden = false;
        box.append(text('p', `تم إنشاء اشتراكك بانتظار سداد الدورة الأولى (${money(result.total_halalas)}). يُفعّل بعد تأكيد السداد.`));
        if (result.payment_instructions) box.append(text('p', result.payment_instructions));
        if (result.transfer_account) {
          box.append(text('p', `${result.transfer_account.name} · ${result.transfer_account.owner} · ${result.transfer_account.reference}`));
        }
        if (result.whatsapp_url) {
          const link = text('a', 'تأكيد الدفع عبر واتساب', 'btnPrimary');
          link.href = result.whatsapp_url; link.target = '_blank'; link.rel = 'noopener noreferrer';
          box.append(link);
        }
        if (result.invoice_url) {
          const link = text('a', 'ادفع الدورة الأولى الآن', 'btnPrimary');
          link.href = result.invoice_url;
          box.append(link);
        }
        if (result.customer_url) {
          const link = text('a', 'رابط إدارة اشتراكي (احفظه)', 'btnPrimary');
          link.href = result.customer_url;
          box.append(link);
        }
        if (status) status.textContent = 'احتفظ برابط إدارة الاشتراك؛ به تتابع التوصيلات وتتخطى أو توقف أو تلغي.';
        purchaseRequestId = '';
      } catch (error) {
        if (status) status.textContent = error.message;
      }
    });
  }

  function init(data) {
    catalog = data;
    contact = safeContact(data.contact_url);
    productImages = new Map((Array.isArray(data.products) ? data.products : []).filter(product => product && product.name && typeof product.image === 'string' && /^\/static\/assets\/[a-zA-Z0-9_.-]+\.(?:webp|jpg|jpeg|png)$/.test(product.image)).map(product => [product.name, product.image]));
    const offers = data.subscription_offers;
    const cities = data.cities ?? (data.zones ?? []).filter(zone => !zone.district);
    if (!data.shop_active || offers?.mode !== 'inquiry' || !Array.isArray(offers.plans) || !offers.plans.length || !Array.isArray(cities) || !cities.length || (!contact && !data.subscription_purchase?.enabled)) {
      if (contact) { const c = $('subsContact'); c.href = contact; c.hidden = false; const f = $('footerContact'); f.href = contact; f.hidden = false; }
      showEmpty(data.shop_active ? '' : 'المتجر غير مفعّل حالياً.');
      return;
    }
    if (contact) { const f = $('footerContact'); f.href = contact; f.hidden = false; }
    renderPlanOverview(offers.plans);
    $('subsLoading').hidden = true;
    $('subsEmpty').hidden = true;
    $('builder').hidden = false;
    document.body.classList.add('hasBuilder');
    const stickyBar = $('subsSticky');
    if (stickyBar) {
      stickyBar.hidden = false;
      if (typeof document.querySelector === 'function') {
        const actions = document.querySelector('.builderActions');
        const syncSticky = () => {
          stickyBar.hidden = !actions || actions.getBoundingClientRect().bottom > 0;
        };
        if (actions && typeof IntersectionObserver === 'function') {
          new IntersectionObserver(entries => {
            const entry = entries[0];
            stickyBar.hidden = entry.isIntersecting || entry.boundingClientRect.top > 0;
          }, {threshold: 0}).observe(actions);
        } else {
          syncSticky();
          if (window && typeof window.addEventListener === 'function') {
            window.addEventListener('scroll', syncSticky, {passive: true});
            window.addEventListener('resize', syncSticky);
          }
        }
      }
    }
    initPurchase();
    renderPlans(offers.plans);
    const pathMatch = location.pathname.match(/^\/boxes\/([A-Za-z0-9_-]{1,40})\/?$/);
    const requestedId = pathMatch ? pathMatch[1] : '';
    const initialPlan = offers.plans.find(plan => plan.id === requestedId) || offers.plans[0];
    selectPlan(initialPlan.id);
    if (requestedId && initialPlan.id === requestedId) document.title = initialPlan.name + ' | بوكسات ليف ريف';
    $('citySelect').addEventListener('change', () => refresh(current));
    [$('inquiryLink'), $('inquiryLinkSticky')].forEach(item => item.addEventListener('click', event => {
      if (item.getAttribute('aria-disabled') === 'true') event.preventDefault();
    }));
    $('addBoxToCart')?.addEventListener('click', () => {
      if (!cartEligible(current)) return;
      const pick = Number(current.selection?.pick_count) || 0;
      if (selected.size !== pick) return;
      let cart = {};
      try {
        const raw = JSON.parse(localStorage.getItem('leafreef_cart_v3') || '{}');
        if (raw && typeof raw === 'object' && !Array.isArray(raw)) cart = raw;
      } catch {}
      const chosen = Array.from(selected).map(value => {
        const [product_id, variant_id = 'default', modifier_id = ''] = value.split('|');
        return [product_id, variant_id, modifier_id].join('~');
      }).sort();
      const key = 'box-' + current.id + (chosen.length ? '#' + chosen.join(',') : '');
      const previous = cart[key];
      const previousQty = typeof previous === 'object' && previous ? (Number(previous.qty) || 0) : (Number(previous) || 0);
      const qty = Math.min(5, Math.max(0, previousQty) + 1);
      cart[key] = {qty, unit_halalas: current.price_halalas};
      try { localStorage.setItem('leafreef_cart_v3', JSON.stringify(cart)); } catch { return; }
      location.href = '/?cart=1';
    });
  }

  fetch('/api/catalog', { headers: { Accept: 'application/json' }, credentials: 'same-origin' })
    .then(response => { if (!response.ok) throw new Error('catalog'); return response.json(); })
    .then(init)
    .catch(() => showEmpty('تعذّر تحميل البوكسات حالياً. حدّث الصفحة أو تواصل معنا عبر واتساب.'));
})();
