'use strict';
function renderLanding(catalog){
  const node=id=>document.getElementById(id),copy=catalog.storefront||{};
  const media = node('landingMedia');
  const photographedProduct = catalog.products.find(product => product.image);
  media.hidden = !photographedProduct;
  media.innerHTML = photographedProduct
    ? `<img class="landingPhoto" src="${esc(photographedProduct.image)}" alt="${esc(photographedProduct.name)}" fetchpriority="high">`
    : '';
  node('landingAbout').textContent = copy.about?.trim()
    || 'ليف ريف متجر للخضار المقطّعة وخلطات الطبخ الجاهزة. اختر العبوة وطريقة التجهيز المتاحة حسب وصفتك.';
  const ids=copy.featured_ids||[],selected=ids.map(id=>catalog.products.find(p=>p.id===id)).filter(Boolean);
  node('featuredSection').hidden=!selected.length;
  node('featuredProducts').innerHTML=selected.map(p=>`<article class="product"><button type="button" class="pImage" data-product="${esc(p.id)}" aria-label="تفاصيل ${esc(p.name)}">${p.image?`<img src="${esc(p.image)}" loading="lazy" alt="${esc(p.name)}">`:`<span class="pEmoji" aria-hidden="true">${esc(p.emoji||'🌿')}</span>`}</button><div class="productBody"><h3><button class="productName" type="button" data-product="${esc(p.id)}">${esc(p.name)}</button></h3><p class="weightLabel">${weightLabel(p.weight,p.unit)} / عبوة</p><div class="pBottom"><span class="price">${catalogPriceMarkup(p)}</span><button class="addBtn" type="button" data-product="${esc(p.id)}">عرض المنتج</button></div></div></article>`).join('');
  node('storePolicies').hidden=!copy.delivery_policy&&!copy.returns_policy;
  for(const [key,id] of [['delivery_policy','deliveryPolicy'],['returns_policy','returnsPolicy']]){node(id).hidden=!copy[key];node(id+'Text').textContent=copy[key]||'';}
  const contact = node('storeContact');
  if (catalog.contact_url) contact.href = catalog.contact_url;
  else contact.removeAttribute('href');
  contact.hidden = !catalog.contact_url;
}
