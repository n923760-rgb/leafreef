'use strict';
function renderLanding(catalog){
  const node=id=>document.getElementById(id),copy=catalog.storefront||{};
  if(document.body?.dataset)document.body.dataset.palette=copy.palette==='olive'?'olive':'fresh';
  if(document.body?.dataset)document.body.dataset.reading=copy.reading_size==='large'?'large':'standard';
  const journeySteps=(copy.journey_steps||[]).filter(step=>typeof step==='string'&&step.trim());
  const journeyVisible=copy.journey_enabled===true&&journeySteps.length>0;
  node('preparationJourney').hidden=!journeyVisible;
  node('journeyTitle').textContent=copy.journey_title?.trim()||'رحلة التجهيز';
  node('journeySteps').innerHTML=journeyVisible?journeySteps.map((step,index)=>{const image=copy.journey_images?.['journey-'+(index+1)];return `<li>${typeof image==='string'&&/^\/media\/[a-f0-9]{32}\.webp$/.test(image)?`<img class="journeyPhoto" src="${esc(image)}" alt="" loading="lazy" width="320" height="180">`:''}${esc(step)}</li>`;}).join(''):'';
  const media = node('landingMedia');
  const ids=copy.featured_ids||[],selected=ids.map(id=>catalog.products.find(p=>p.id===id)).filter(Boolean);
  const photographedProduct = copy.hero_photo_mode === 'none' ? null : (
    selected.find(product => product.image) || catalog.products.find(product => product.image));
  media.hidden = !photographedProduct;
  media.innerHTML = photographedProduct
    ? `<img class="landingPhoto" src="${esc(photographedProduct.image)}" alt="${esc(photographedProduct.name)}" fetchpriority="high">`
    : '';
  if(copy.hero_images&&Object.keys(copy.hero_images).length){
    const safe=value=>typeof value==='string'&&/^\/media\/[a-f0-9]{32}\.webp$/.test(value);
    const desktop=safe(copy.hero_images.desktop)?copy.hero_images.desktop:'';
    const mobile=safe(copy.hero_images.mobile)?copy.hero_images.mobile:'';
    if(desktop||mobile){
      media.hidden=false;
      media.innerHTML='<picture>'+(mobile&&desktop?'<source media="(max-width: 640px)" srcset="'+esc(mobile)+'">':'')+'<img class="landingPhoto" src="'+esc(desktop||mobile)+'" alt="" fetchpriority="high"></picture>';
    }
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
    `<button class="addBtn" type="button" data-product="${esc(p.id)}" aria-label="عرض ${esc(p.name)}">عرض المنتج</button>`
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

  const link=document.createElement('a');link.className='button outline';
  link.target='_blank';link.rel='noopener noreferrer';
  link.textContent='استفسر عن الباقة';
  function refreshInquiry(){
    const destination=cities.find(entry=>entry.id===city.value);
    const selected=inputs.filter(({input})=>input.checked);
    const ready=Boolean(destination)&&selected.length===(plan.selection?.pick_count??0);
    link.setAttribute('aria-disabled',String(!ready));
    if(!ready){
      link.removeAttribute('href');
      return;
    }
    const lines=[
      'مرحبًا، أرغب بالاستفسار عن باقة '+plan.name+' ('+plan.id+')',
      'مدينة التوصيل: '+destination.city,
      'سعر الباقة المعروض: '+price,
      'عدد التوصيلات: '+plan.deliveries+' · '+deliveryTerms,
    ];
    if(selected.length)lines.push('اختيارات كل توصيل:',...selected.map(item=>item.text));
    link.href=contact+'?text='+encodeURIComponent(lines.join('\n'));
  }
  card.append(label,link);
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
    const price=document.createElement('strong');
    price.textContent=formatCustomerMoney(plan.price_halalas)+(plan.cadence==='weekly'?' / أسبوع':' / شهر');
    const deliveries=document.createElement('p');
    const deliveryTerms=plan.delivery_included?'شامل التوصيل':'التوصيل يُحدد عند التواصل';
    deliveries.textContent='عدد التوصيلات: '+plan.deliveries+' · '+deliveryTerms;
    card.append(title,desc,price,deliveries);
    if(Array.isArray(plan.contents)&&plan.contents.length){
      const heading=document.createElement('p');heading.textContent='محتويات كل توصيل:';
      card.append(heading,subscriptionItems(plan.contents));
    }
    if(plan.delivery_menus?.length)renderSubscriptionDeliveryMenus(card,plan.delivery_menus);
    renderSubscriptionInquiry(card,plan,availableCities,contact,price.textContent,deliveryTerms);
    const share=document.createElement('button');
    share.type='button';share.className='textButton subscriptionShare';
    share.textContent='نسخ رابط الباقة';
    share.setAttribute('aria-label','نسخ رابط '+plan.name);
    share.addEventListener('click',()=>copyStorefrontLink('plan',plan.id,'تم نسخ رابط الباقة'));
    card.append(share);cards.append(card);
    cadences.add(plan.cadence);
  }
  root.hidden=!cards.children.length;
  if(banner&&!root.hidden&&offers.banner_enabled===true){
    const weekly=cadences.has('weekly'),monthly=cadences.has('monthly');
    document.getElementById('subscriptionBannerLabel').textContent=weekly&&monthly?
      'اشتراكات أسبوعية أو شهرية':weekly?'اشتراكات أسبوعية':'اشتراكات شهرية';
    banner.hidden=false;
  }
}
