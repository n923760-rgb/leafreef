'use strict';
// Cart selection and pricing model. Storage, events and rendering stay in shop.js.
function decodeKey(key){const [pid,vid='default',mid='']=key.split('|');return {pid,vid,mid};}
function choiceKey(pid,vid='default',mid=''){return vid==='default'&&!mid?pid:[pid,vid,mid].join('|');}
function toProduct(id){return app.catalog?.products.find(p=>p.id===decodeKey(id).pid);}
function opts(p){return {stock:null,variants:[],modifiers:[],...(p.options||{})};}
function hasOptions(p){const o=opts(p);return availablePackages(p).length>1||o.modifiers.some(m=>m.enabled);}
function legacyDefaultAvailable(p){const o=opts(p);return o.package_mode!=='explicit'&&p.legacy_default!==false;}
function availablePackages(p){const o=opts(p),variants=o.variants.filter(v=>v.enabled&&Number.isInteger(v.price_halalas)&&v.price_halalas>0);return legacyDefaultAvailable(p)?[{id:'default',stock:o.stock},...variants]:variants;}
function firstAvailablePackage(p){return availablePackages(p).find(v=>v.stock!==0)||null;}
function resolveChoice(key){
  const {pid,vid,mid}=decodeKey(key),p=toProduct(pid);if(!p||!p.enabled)return null;
  const o=opts(p),v=vid==='default'&&legacyDefaultAvailable(p)?{id:'default',name:'العبوة الأساسية',weight:p.weight,price_halalas:p.price_halalas,stock:o.stock}:o.variants.find(v=>v.id===vid&&v.enabled&&v.price_halalas>0);
  const m=mid?o.modifiers.find(m=>m.id===mid&&m.enabled):null;
  if(!v||mid&&!m||m?.variant_ids?.length&&!m.variant_ids.includes(vid))return null;
  return {...p,id:key,product_id:pid,variant_id:vid,modifier_ids:mid?[mid]:[],weight:v.weight,stock:v.stock,price_halalas:v.price_halalas+(m?.extra_halalas||0),choice_label:[vid!=='default'?v.name:'',m?.name||''].filter(Boolean).join(' · ')};
}
function storedQty(key){const raw=app.cart[key],q=typeof raw==='object'&&raw?raw.qty:raw;return Number.isInteger(q)&&q>0&&q<=30?q:0;}
function cartItems(){return Object.keys(app.cart).filter(key=>Number.isInteger(storedQty(key))&&storedQty(key)>0).map(key=>{
  const selected=resolveChoice(key),raw=app.cart[key],qty=storedQty(key),p=selected||{...(toProduct(key)||{name:'منتج غير متاح',weight:0,unit:'جم'}),id:key,price_halalas:0};
  const expected=typeof raw==='object'?raw.unit_halalas:p.price_halalas;
  const demand=Object.keys(app.cart).filter(k=>decodeKey(k).pid===decodeKey(key).pid&&decodeKey(k).vid===decodeKey(key).vid).reduce((n,k)=>n+(storedQty(k)||0),0);
  return {p,qty,available:!!selected&&p.price_halalas>0&&(p.stock==null||demand<=p.stock),price_changed:expected!==p.price_halalas};
});}
function cartBlocked(){return cartItems().some(x=>!x.available||x.price_changed);}
const count=()=>cartItems().reduce((a,x)=>a+x.qty,0);
const subtotal=()=>cartItems().reduce((a,x)=>a+x.qty*x.p.price_halalas,0);
