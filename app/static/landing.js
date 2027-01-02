'use strict';
const arDigits = value => String(value).replace(/\d/g, digit => '٠١٢٣٤٥٦٧٨٩'[Number(digit)]);
function renderLanding(catalog){
  const node=id=>document.getElementById(id),copy=catalog.storefront||{};
  if(document.body?.dataset)document.body.dataset.palette=copy.palette==='olive'?'olive':'fresh';
  if(document.body?.dataset)document.body.dataset.reading=copy.reading_size==='large'?'large':'standard';
  const media = node('landingMedia');
  const ids=copy.featured_ids||[],selected=ids.map(id=>catalog.products.find(p=>p.id===id)).filter(Boolean);
  const safeHeroImage = value => typeof value === 'string' && /^\/media\/[a-f0-9]{32}\.webp$/.test(value);
  const desktop = safeHeroImage(copy.hero_images?.desktop) ? copy.hero_images.desktop : '';
  const mobile = safeHeroImage(copy.hero_images?.mobile) ? copy.hero_images.mobile : '';
  let heroMarkup = '';
  let slides = [];
  if (desktop || mobile) {
    // Owner-selected hero variants stay exact (no catalog photo mix-in).
    const mobileSource = desktop && mobile
      ? `<source media="(max-width: 640px)" srcset="${esc(mobile)}">` : '';
    heroMarkup = `<picture>${mobileSource}<img class="landingPhoto" src="${esc(desktop || mobile)}" alt="خضار طازجة مقطعة" fetchpriority="high"></picture>`;
  } else if (copy.hero_photo_mode !== 'none') {
    const pool = [...selected, ...(catalog.products || [])].filter(item => item && typeof item.image === 'string' && item.image);
    // Lead with a colourful prepared product (real catalog photo) so the hero
    // fills with colour; the rest keep their order in the rotation.
    const heroRank = item => {
      const key = (item.image + ' ' + (item.name || '')).toLowerCase();
      const rank = ['tomato', 'طماطم', 'pepper', 'فلفل رومي', 'carrot', 'جزر', 'chili', 'فلفل حار']
        .findIndex(word => key.includes(word));
      return rank < 0 ? 99 : rank;
    };
    pool.sort((a, b) => heroRank(a) - heroRank(b));
    const seenSrc = new Set();
    slides = [];
    for (const product of pool) {
      if (seenSrc.has(product.image)) continue;
      seenSrc.add(product.image);
      const heroSet = /^\/static\/assets\/[^/]+\.webp$/.test(product.image)
        ? { srcset: product.image.replace(/\.webp$/, '-400.webp') + ' 400w, ' + product.image + ' 720w', sizes: '(max-width:899px) 100vw, 560px' } : {};
      slides.push({ src: product.image, alt: product.name || '', ...heroSet });
    }
    if (slides.length) {
      const first = slides[0];
      const setAttrs = first.srcset ? ` srcset="${esc(first.srcset)}" sizes="${esc(first.sizes)}"` : '';
      heroMarkup = `<img class="landingPhoto heroSlide is-active" src="${esc(first.src)}"${setAttrs} width="400" height="267" alt="${esc(first.alt)}" fetchpriority="high" decoding="async">`;
    } else {
      // Decorative fallback so a fresh storefront with no approved photos is not blank.
      heroMarkup = '<img class="landingPhoto heroSlide is-active" src="/static/assets/pepper-400.webp" width="400" height="400" alt="فلفل أخضر مقطّع" fetchpriority="high" decoding="async">';
    }
  }
  // Choose the source before insertion so the browser never sees a discarded hero image.
  media.innerHTML = heroMarkup;
  media.hidden = !heroMarkup;
  if (media && media.classList && slides.length > 1) media.classList.add('hero-rotator');
  if (media && slides.length > 1 && typeof Image !== 'undefined'
      && !(typeof window !== 'undefined' && typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches)) {
    let active = 0, loading = false;
    const rotate = () => {
      if (loading || (typeof document !== 'undefined' && document.hidden)) return;
      const next = slides[(active + 1) % slides.length];
      if (!next) return;
      loading = true;
      const img = new Image();
      img.className = 'landingPhoto heroSlide';
      img.alt = next.alt || '';
      img.decoding = 'async';
      if (next.srcset) { img.srcset = next.srcset; img.sizes = next.sizes || ''; }
      const reveal = () => {
        const previous = media.querySelector('.heroSlide.is-active');
        media.appendChild(img);
        requestAnimationFrame(() => {
          img.classList.add('is-active');
          if (previous) previous.classList.remove('is-active');
          setTimeout(() => previous?.remove(), 700);
        });
        active = (active + 1) % slides.length;
        loading = false;
      };
      img.onload = reveal;
      img.onerror = () => { loading = false; };
      img.src = next.src;
    };
    setInterval(rotate, 6000);
  }
  const heroActions=node('heroActions');
  const buttonLabel=copy.hero_button?.enabled && typeof copy.hero_button.label==='string' ? copy.hero_button.label.trim() : '';
  heroActions.hidden=!buttonLabel;
  heroActions.innerHTML=buttonLabel
    ? '<a id="heroShopButton" class="button" href="#catalogStart">'+esc(buttonLabel)+'</a>'
    : '';
  node('landingAbout').textContent = copy.about?.trim()
    || 'ليف ريف متجر للخضار المقطّعة وخلطات الطبخ الجاهزة. اختر العبوة وطريقة التجهيز المتاحة حسب وصفتك.';
  node('storeAboutHeading').textContent=copy.about_title||'عن ليف ريف';
  node('storeOrderHeading').textContent=copy.order_title||'كيف أطلب؟';
  const steps=copy.order_steps||[];
  node('defaultOrderSteps').hidden=steps.length>0;
  node('customOrderSteps').hidden=!steps.length;
  node('customOrderSteps').innerHTML=steps.map(step=>`<li>${esc(step)}</li>`).join('');
  const social=copy.social||{};
  for(const platform of ['tiktok','instagram','snapchat']){
    const link=node('storeSocial-'+platform);
    if(social[platform])link.href=social[platform];
    else link.removeAttribute('href');
    link.hidden=!social[platform];
  }
  node('storeSocial').hidden=!Object.keys(social).length;
  node('featuredSection').hidden=!selected.length;
  node('featuredProducts').innerHTML=selected.map(p=>renderProductCard(p,
    `<button class="addBtn featuredProductAction" type="button" data-product="${esc(p.id)}" aria-label="عرض ${esc(p.name)}">عرض المنتج</button>`
  )).join('');
  node('storePolicies').hidden=!copy.delivery_policy&&!copy.returns_policy;
  for(const [key,id] of [['delivery_policy','deliveryPolicy'],['returns_policy','returnsPolicy']]){node(id).hidden=!copy[key];node(id+'Text').textContent=copy[key]||'';}
  if(typeof applySectionLayout==='function')applySectionLayout(copy.sections);
  if(typeof applySectionVisibility==='function')applySectionVisibility(copy.hidden_sections);
  const contact = node('storeContact');
  if (catalog.contact_url) contact.href = catalog.contact_url;
  else contact.removeAttribute('href');
  contact.hidden = !catalog.contact_url;
  renderSubscriptionOffers(catalog);
}

function subscriptionItemLabel(item){
  return item.name+' · '+item.variant_name+' · '+item.weight+' '+item.unit+' × '+item.quantity+
    (item.modifiers?.length?' · '+item.modifiers.join('، '):'');
}

function subscriptionItems(items){
  const list=document.createElement('ul');
  for(const item of items){
    const row=document.createElement('li');
    row.textContent=subscriptionItemLabel(item);
    list.append(row);
  }
  return list;
}

function renderSubscriptionDeliveryMenus(card, menus){
  const section=document.createElement('div');section.className='subscriptionDeliveryMenus';
  const heading=document.createElement('p');heading.textContent='جدول محتويات التوصيلات';
  section.append(heading);
  menus.forEach((items,index)=>{
    const slot=document.createElement('details');
    slot.open=index===0;
    const label=document.createElement('summary');label.textContent='التوصيل '+(index+1);
    slot.append(label,subscriptionItems(items));section.append(slot);
  });
  card.append(section);
}

function renderSubscriptionSelection(card, selection){
  const group=document.createElement('fieldset');group.className='subscriptionSelection';
  const legend=document.createElement('legend');
  legend.textContent='عدد الخيارات المطلوبة لكل توصيل: '+selection.pick_count;
  const status=document.createElement('p');status.setAttribute('role','status');
  group.append(legend);
  const inputs=selection.choices.map(item=>{
    const label=document.createElement('label');
    const input=document.createElement('input');input.type='checkbox';
    const text=document.createElement('span');text.textContent=subscriptionItemLabel(item);
    label.append(input,text);group.append(label);
    return {input,text:text.textContent};
  });
  function refresh(){
    const selected=inputs.filter(({input})=>input.checked);
    const ready=selected.length===selection.pick_count;
    for(const {input} of inputs)input.disabled=ready&&!input.checked;
    status.textContent='تم اختيار '+selected.length+' من '+selection.pick_count;
  }
  group.addEventListener('change',refresh);
  group.append(status);card.append(group);
  refresh();
  return inputs;
}

function subscriptionInquiryEstimate(plan, destination){
  const fee=plan.delivery_included===true?0:destination?.fee_halalas;
  if(!Number.isSafeInteger(fee)||fee<0||!Number.isSafeInteger(plan.price_halalas)||
     plan.price_halalas<0||!Number.isSafeInteger(plan.deliveries)||plan.deliveries<1)return null;
  const shipping=fee*plan.deliveries,total=plan.price_halalas+shipping;
  return Number.isSafeInteger(shipping)&&Number.isSafeInteger(total)?{fee,shipping,total}:null;
}

function renderSubscriptionInquiry(card, plan, cities, contact, price, deliveryTerms){
  const inputs=plan.selection?renderSubscriptionSelection(card,plan.selection):[];
  const label=document.createElement('label');label.className='subscriptionCity';
  label.append('مدينة التوصيل');
  const city=document.createElement('select');
  const placeholder=new Option('اختر المدينة','');
  placeholder.disabled=true;
  city.add(placeholder);
  for(const entry of cities)city.add(new Option(entry.city,entry.id));
  city.value='';
  label.append(city);

  const estimate=document.createElement('div');estimate.className='subscriptionEstimate';
  estimate.setAttribute('role','status');
  estimate.setAttribute('aria-atomic','true');
  const estimateNote=document.createElement('p');
  const breakdown=document.createElement('dl');
  const costFields=[
    ['رسوم التوصيل لكل مرة','fee'],
    ['مجموع التوصيل','shipping'],
    ['الإجمالي التقديري للفترة','total'],
  ].map(([label,key])=>{
    const row=document.createElement('div');
    const term=document.createElement('dt');term.textContent=label;
    const amount=document.createElement('dd');
    row.append(term,amount);breakdown.append(row);
    return {label,key,amount};
  });
  estimate.append(estimateNote,breakdown);
  const explanation=document.createElement('p');explanation.className='subscriptionInquiryNote';
  explanation.textContent='هذا استفسار فقط، لا ينشئ التزامًا ولا يتطلب الدفع. نؤكد التفاصيل والأسعار والمواعيد معك.';
  const link=document.createElement('a');link.className='button outline';
  link.target='_blank';link.rel='noopener noreferrer';
  link.textContent='استفسر عن البوكس';
  function refreshInquiry(){
    const destination=cities.find(entry=>entry.id===city.value);
    const selected=inputs.filter(({input})=>input.checked);
    const amounts=destination?subscriptionInquiryEstimate(plan,destination):null;
    estimateNote.hidden=Boolean(amounts);
    breakdown.hidden=!amounts;
    const message=!destination?(plan.delivery_included?'اختر المدينة للتأكد من التغطية.':'اختر المدينة لمعرفة تكلفة البوكس مع التوصيل.'):
      'رسوم التوصيل والإجمالي يحتاجان إلى تأكيد عند التواصل.';
    if(!amounts&&estimateNote.textContent!==message)estimateNote.textContent=message;
    const costLines=amounts?costFields.map(({label,key,amount})=>{
      const value=formatCustomerMoney(amounts[key]);
      if(amount.textContent!==value)amount.textContent=value;
      return label+': '+value;
    }):[];
    const ready=Boolean(destination)&&selected.length===(plan.selection?.pick_count??0);
    link.setAttribute('aria-disabled',String(!ready));
    if(!ready){
      link.setAttribute('role','button');
      link.removeAttribute('href');
      return;
    }
    link.removeAttribute('role');
    const lines=[
      'مرحبًا، أرغب بالاستفسار عن باقة '+plan.name+' ('+plan.id+')',
      'مدينة التوصيل: '+destination.city,
      'سعر الباقة المعروض: '+price,
      'عدد التوصيلات: '+arDigits(plan.deliveries)+' · '+deliveryTerms,
    ];
    if(amounts)lines.push(...costLines);
    else lines.push('رسوم التوصيل والإجمالي يحتاجان إلى تأكيد.');
    if(selected.length)lines.push('اختيارات كل توصيل:',...selected.map(item=>item.text));
    lines.push('أرغب بتأكيد التفاصيل والأسعار والمواعيد قبل تأكيد البوكس.');
    link.href=contact+'?text='+encodeURIComponent(lines.join('\n'));
  }
  card.append(label,estimate,explanation,link);
  card.addEventListener('change',refreshInquiry);
  refreshInquiry();
}

function renderSubscriptionOffers(catalog){
  const root=document.getElementById('subscriptionOffers');
  if(!root)return;
  const banner=document.getElementById('subscriptionBanner');
  if(banner)banner.hidden=true;
  const offers=catalog.subscription_offers;
  const cards=document.getElementById('subscriptionPlanCards');
  const contact=catalog.contact_url;
  const cities=catalog.cities??(catalog.zones??[]).filter(zone=>!zone.district);
  cards.replaceChildren();
  root.hidden=true;
  if(!catalog.shop_active||offers?.mode!=='inquiry'||!Array.isArray(offers.plans)||!offers.plans.length||
     !cities.length||typeof contact!=='string'||!/^https:\/\/wa\.me\/9665[0-9]{8}$/.test(contact))return;
  document.getElementById('subscriptionOffersTitle').textContent=offers.headline;
  document.getElementById('subscriptionOffersIntro').textContent=offers.description;
  const cadences=new Set();
  for(const plan of offers.plans){
    const availableCities=plan.city_ids?cities.filter(city=>plan.city_ids.includes(city.id)):cities;
    if(!availableCities.length)continue;
    const card=document.createElement('article');card.className='subscriptionPlan';
    const title=document.createElement('h3');title.textContent=plan.name;
    title.id='subscription-plan-'+plan.id;
    title.tabIndex=-1;
    const desc=document.createElement('p');desc.textContent=plan.description;
    const price=document.createElement('strong');price.className='subscriptionPlanPrice';
    price.textContent=formatCustomerMoney(plan.price_halalas)+(plan.cadence==='daily'?' / يوم':plan.cadence==='weekly'?' / أسبوع':' / شهر');
    const summary=document.createElement('div');summary.className='subscriptionPlanSummary';
    const deliveries=document.createElement('p');
    deliveries.textContent='عدد التوصيلات: '+arDigits(plan.deliveries);
    const deliveryTerms=plan.delivery_included?'شامل التوصيل':'التوصيل يُحسب حسب المدينة';
    const terms=document.createElement('p');terms.textContent=deliveryTerms;
    summary.append(price,deliveries,terms);
    card.append(title,desc,summary);
    if(Array.isArray(plan.contents)&&plan.contents.length){
      const heading=document.createElement('p');heading.textContent='محتويات كل توصيل:';
      card.append(heading,subscriptionItems(plan.contents));
    }
    if(plan.delivery_menus?.length)renderSubscriptionDeliveryMenus(card,plan.delivery_menus);
    renderSubscriptionInquiry(card,plan,availableCities,contact,price.textContent,deliveryTerms);
    const share=document.createElement('button');
    share.type='button';share.className='textButton subscriptionShare';
    share.textContent='نسخ رابط البوكس';
    share.setAttribute('aria-label','نسخ رابط البوكس — '+plan.name);
    share.addEventListener('click',()=>copyStorefrontLink('plan',plan.id,'تم نسخ رابط البوكس'));
    card.append(share);cards.append(card);
    cadences.add(plan.cadence);
  }
  root.hidden=!cards.children.length;
  if(banner&&!root.hidden&&offers.banner_enabled===true){
    const weekly=cadences.has('weekly'),monthly=cadences.has('monthly');
    document.getElementById('subscriptionBannerLabel').textContent=weekly&&monthly?
      'بوكسات أسبوعية أو شهرية':weekly?'بوكسات أسبوعية':'بوكسات شهرية';
    banner.hidden=false;
  }
}
