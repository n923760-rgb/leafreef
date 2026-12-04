'use strict';
// Shared catalog presentation and search for the storefront and landing page.
// Package eligibility is shared by catalog, product details and cart.
function legacyDefaultAvailable(p){return p.options?.package_mode!=='explicit'&&p.legacy_default!==false;}
function availablePackages(p){
  const o=p.options||{},variants=(o.variants||[]).filter(v=>v.enabled&&Number.isInteger(v.price_halalas)&&v.price_halalas>0);
  return legacyDefaultAvailable(p)?[{id:'default',name:'العبوة الأساسية',weight:p.weight,price_halalas:p.price_halalas,stock:o.stock},...variants]:variants;
}
function catalogPriceInfo(p){
  const o=p.options||{};
  const packages=availablePackages(p);
  const prices=[];
  for(const pack of packages){
    if(pack.stock===0||!Number.isInteger(pack.price_halalas)||pack.price_halalas<=0)continue;
    const mods=(o.modifiers||[]).filter(m=>m.enabled&&(!m.variant_ids?.length||m.variant_ids.includes(pack.id))&&Number.isInteger(m.extra_halalas)&&m.extra_halalas>=0);
    if(mods.length)prices.push(...mods.map(m=>pack.price_halalas+m.extra_halalas));
    else prices.push(pack.price_halalas);
  }
  return prices.length?{price:Math.min(...prices),variable:new Set(prices).size>1}:{price:p.price_halalas,variable:false};
}
function catalogPriceMarkup(p){
  const info=catalogPriceInfo(p);
  return info.price>0?(info.variable?'<small>يبدأ من</small> ':'')+formatCustomerMoney(info.price):'<small>السعر غير محدد</small>';
}
function weightLabel(weight,unit){return unit==='بوكس'?weight+' بوكس':weight>=1000?new Intl.NumberFormat('ar-SA',{maximumFractionDigits:3}).format(weight/1000)+' كجم':weight+' جم';}
function catalogPackageLabel(product){
  const packages=availablePackages(product);
  const weights=[...new Set(packages.map(p=>p.weight).filter(w=>Number.isFinite(w)&&w>0))];
  if(weights.length>1)return 'أحجام عبوات متعددة';
  if(weights.length===1)return weightLabel(weights[0],product.unit)+' / عبوة';
  return 'اختر العبوة';
}
function renderProductCard(product, action){
  const id=esc(product.id),name=esc(product.name);
  const photo=product.image
    ? `<img src="${esc(product.image)}" loading="lazy" alt="">`
    : `<span class="pEmoji" aria-hidden="true">${esc(product.emoji||'🌿')}</span>`;
  return `<article class="product">
    <button type="button" class="pImage" data-product="${id}" aria-label="تفاصيل ${name}">${photo}</button>
    <div class="productBody">
      <h3><button type="button" class="productName" data-product="${id}">${name}</button></h3>
      <p class="weightLabel">${esc(catalogPackageLabel(product))}</p>
      <div class="pBottom"><span class="price">${catalogPriceMarkup(product)}</span>${action}</div>
    </div>
  </article>`;
}

function normalizeSearch(value){
  return String(value).normalize('NFKD')
    .replace(/[ً-ٰٟـ]/g,'').replace(/[أإآٱ]/g,'ا').replace(/ى/g,'ي')
    .replace(/[٠-٩۰-۹]/g,digit=>String(digit.charCodeAt(0)-(digit<='٩'?0x660:0x6f0)))
    .toLocaleLowerCase('ar').replace(/(\p{L})(?=\d)|(\d)(?=\p{L})/gu,'$& ')
    .replace(/[^\p{L}\p{N}]+/gu,' ').trim();
}

function searchCatalogProducts(products,categories,query){
  if(!query)return products;
  const tokens=query.split(' ');
  const includesTokens=text=>{
    const words=text.split(' ');
    return tokens.every(token=>/^\d+$/.test(token)?words.includes(token):text.includes(token));
  };
  const categoryNames=new Map(categories.map(category=>[category.id,category.name]));
  const matches=[];
  for(const product of products){
    const name=normalizeSearch(product.name);
    let rank;
    if(name===query)rank=0;
    else if(includesTokens(name))rank=name.includes(query)?1:2;
    else{
      const packages=availablePackages(product).filter(pack=>pack.stock!==0&&pack.price_halalas>0);
      const packNames=packages.flatMap(pack=>[pack.name,weightLabel(pack.weight,product.unit)]);
      const prepNames=(product.options?.modifiers||[]).filter(prep=>prep.enabled&&
        packages.some(pack=>!prep.variant_ids?.length||prep.variant_ids.includes(pack.id))).map(prep=>prep.name);
      const details=normalizeSearch([name,product.description,categoryNames.get(product.cat),...packNames,...prepNames].join(' '));
      const code=normalizeSearch(product.id);
      if(!includesTokens(details)&&!(code===query||code.startsWith(query+' ')))continue;
      rank=3;
    }
    matches.push({product,rank});
  }
  return matches.sort((left,right)=>left.rank-right.rank).map(match=>match.product);
}
