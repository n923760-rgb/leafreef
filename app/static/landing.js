'use strict';
function renderLanding(catalog){
  const node=id=>document.getElementById(id),copy=catalog.storefront||{};
  const media = node('landingMedia');
  const photographedProduct = catalog.products.find(product => product.image);
  media.hidden = !photographedProduct;
  media.innerHTML = photographedProduct
    ? `<img class="landingPhoto" src="${esc(photographedProduct.image)}" alt="${esc(photographedProduct.name)}" fetchpriority="high">`
    : '';
  const about=copy.about||'';
  node('landingAbout').textContent=about;
  node('landingAbout').hidden=!about;
  const cities=catalog.cities??catalog.zones??[];
  const deliveryCities=[...new Set(cities.map(({city})=>city).filter(Boolean))];
  const heroDelivery=node('heroDelivery');
  heroDelivery.textContent=deliveryCities.length?'التوصيل في '+new Intl.ListFormat('ar-SA').format(deliveryCities):'';
  heroDelivery.hidden=!deliveryCities.length;
  node('deliveryOverview').hidden=!cities.length;
  node('deliveryCities').innerHTML=cities.map(c=>
    `<li><span>${esc(c.city)}</span><strong>${esc(money(c.fee_halalas))}</strong></li>`).join('');
  node('landingMinimum').textContent=catalog.minimum_halalas?money(catalog.minimum_halalas):'دون حد أدنى';
  node('landingDeliveryNote').textContent=catalog.shipping_note||'';
  node('landingDeliveryNote').hidden=!catalog.shipping_note;
  const ids=copy.featured_ids||[],selected=ids.map(id=>catalog.products.find(p=>p.id===id)).filter(Boolean);
  node('featuredSection').hidden=!selected.length;
  node('featuredProducts').innerHTML=selected.map(p=>`<article class="product"><button type="button" class="pImage" data-product="${esc(p.id)}" aria-label="تفاصيل ${esc(p.name)}">${p.image?`<img src="${esc(p.image)}" loading="lazy" alt="${esc(p.name)}">`:`<span class="pEmoji" aria-hidden="true">${esc(p.emoji||'🌿')}</span>`}</button><div class="productBody"><h3><button class="productName" type="button" data-product="${esc(p.id)}">${esc(p.name)}</button></h3><p class="weightLabel">${weightLabel(p.weight,p.unit)} / عبوة</p><div class="pBottom"><span class="price">${catalogPriceMarkup(p)}</span><button class="addBtn" type="button" data-product="${esc(p.id)}">عرض المنتج</button></div></div></article>`).join('');
  node('storePolicies').hidden=!copy.delivery_policy&&!copy.returns_policy;
  for(const [key,id] of [['delivery_policy','deliveryPolicy'],['returns_policy','returnsPolicy']]){node(id).hidden=!copy[key];node(id+'Text').textContent=copy[key]||'';}
  node('storeContact').hidden=!catalog.contact_url;
  if(catalog.contact_url)node('storeContact').href=catalog.contact_url;
}
