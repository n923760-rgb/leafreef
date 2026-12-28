'use strict';
// Shared catalog presentation and search for the storefront and landing page.
// Package eligibility is shared by catalog, product details and cart.
function legacyDefaultAvailable(p){return p.options?.package_mode!=='explicit'&&p.legacy_default!==false;}
function availablePackages(p){
  const o=p.options||{},variants=(o.variants||[]).filter(v=>v.enabled&&Number.isInteger(v.price_halalas)&&v.price_halalas>0);
  return legacyDefaultAvailable(p)?[{id:'default',name:'العبوة الأساسية',weight:p.weight,price_halalas:p.price_halalas,stock:o.stock},...variants]:variants;
}
function packagePreparations(product,packageId){
  return (product.options?.modifiers||[]).filter(prep=>prep.enabled&&
    (!prep.variant_ids?.length||prep.variant_ids.includes(packageId))&&
    Number.isInteger(prep.extra_halalas)&&prep.extra_halalas>=0);
}
function packagePrices(product,pack){
  if(!Number.isInteger(pack.price_halalas)||pack.price_halalas<=0)return [];
  const preparations=packagePreparations(product,pack.id);
  return preparations.length?preparations.map(prep=>pack.price_halalas+prep.extra_halalas):[pack.price_halalas];
}
// Rank only real catalog options; unavailable and unpriced products stay last.
function catalogAvailablePrice(product){
  if(!product.enabled)return null;
  const prices=availablePackages(product).filter(pack=>pack.stock!==0)
    .flatMap(pack=>packagePrices(product,pack)).filter(price=>Number.isSafeInteger(price)&&price>0);
  return prices.length?Math.min(...prices):null;
}
function refineCatalogProducts(products,order,availableOnly){
  const ranked=products.map(product=>({product,price:catalogAvailablePrice(product)}))
    .filter(item=>!availableOnly||item.price!==null);
  if(order==='price-asc'||order==='price-desc'){
    ranked.sort((a,b)=>{
      if(a.price===null)return b.price===null?0:1;
      if(b.price===null)return -1;
      return order==='price-asc'?a.price-b.price:b.price-a.price;
    });
  }
  return ranked.map(item=>item.product);
}
function catalogPriceInfo(p){
  const packages = availablePackages(p);
  const inStockPrices = packages.filter(pack => pack.stock !== 0)
    .flatMap(pack => packagePrices(p, pack));
  // When sold out, display only prices from approved packages.
  const prices = inStockPrices.length ? inStockPrices : packages.flatMap(pack => packagePrices(p, pack));
  return {price: prices.length ? Math.min(...prices) : null, variable: new Set(prices).size > 1};
}
function packagePriceText(product,pack){
  const prices=packagePrices(product,pack);
  if(!prices.length)return 'السعر غير محدد';
  return (new Set(prices).size>1?'يبدأ من ':'')+formatCustomerMoney(Math.min(...prices));
}
function packageDisplayName(pack){
  return pack.id!=='default'&&pack.name!=='عبوة إضافية'?pack.name||'':'';
}
function catalogPriceMarkup(p){
  const info=catalogPriceInfo(p);
  if (info.price === null) return '<small>السعر غير محدد</small>';
  const prefix = info.variable ? '<small>يبدأ من</small> ' : '';
  return prefix + `<bdi class="productPriceAmount">${formatCustomerMoney(info.price)}</bdi>`;
}
function weightLabel(weight,unit){return unit==='بوكس'?weight+' بوكس':weight>=1000?new Intl.NumberFormat('ar-SA',{maximumFractionDigits:3}).format(weight/1000)+' كجم':weight+' جم';}
function catalogPackageLabel(product){
  const packages = availablePackages(product).filter(pack => pack.stock !== 0);
  const weights = [...new Set(packages.map(pack => pack.weight)
    .filter(weight => Number.isFinite(weight) && weight > 0))].sort((a, b) => a - b);
  if (weights.length === 2) return weights.map(weight => weightLabel(weight, product.unit)).join(' أو ');
  if (weights.length > 2) return 'من ' + weightLabel(weights[0], product.unit)
    + ' إلى ' + weightLabel(weights[weights.length - 1], product.unit);
  if(weights.length===1)return weightLabel(weights[0],product.unit)+' / عبوة';
  return packages.length ? 'اختر العبوة' : '';
}
function renderProductCard(product, action){
  const id=esc(product.id),name=esc(product.name);
  const responsive = typeof product.image === 'string' && /^\/static\/assets\/[^/]+\.webp$/.test(product.image)
    ? ` srcset="${esc(product.image.replace(/\.webp$/, '-400.webp'))} 400w, ${esc(product.image)} 720w" sizes="(max-width:700px) 44vw, 300px"`
    : '';
  const packageLabel = catalogPackageLabel(product);
  const initial = Array.from(String(product.name||'').trim())[0] || 'ل';
  const altText = product.name ? `${product.name}${packageLabel ? ' — ' + packageLabel : ''}` : 'منتج من ليف ريف';
  const photo=product.image
    ? `<img src="${esc(product.image)}"${responsive} loading="lazy" decoding="async" width="400" height="267" alt="${esc(altText)}">`
    : `<span class="pEmoji" aria-hidden="true"><b>${esc(initial)}</b><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M20 4C10 4 4 9 4 17c0 1 .2 2 .6 3C7 12 12 9 18 8c-5 2-9 5-11 12 9 1 15-5 15-14 0-1 0-2-2-2Z"/></svg></span>`;
  return `<article class="product">
    <button type="button" class="pImage" data-product="${id}" aria-label="تفاصيل ${name}">${photo}</button>
    <div class="productBody">
      <h3><button type="button" class="productName" data-product="${id}">${name}</button></h3>
      ${packageLabel ? `<p class="weightLabel">${esc(packageLabel)}</p>` : ''}
      <div class="pBottom">
        <span class="price">${catalogPriceMarkup(product)}</span>
        ${action ? `<div class="productAction">${action}</div>` : ''}
      </div>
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
      const prepNames=packages.flatMap(pack=>packagePreparations(product,pack.id).map(prep=>prep.name));
      const details=normalizeSearch([name,product.description,categoryNames.get(product.cat),...packNames,...prepNames].join(' '));
      const code=normalizeSearch(product.id);
      if(!includesTokens(details)&&!(code===query||code.startsWith(query+' ')))continue;
      rank=3;
    }
    matches.push({product,rank});
  }
  return matches.sort((left,right)=>left.rank-right.rank).map(match=>match.product);
}
