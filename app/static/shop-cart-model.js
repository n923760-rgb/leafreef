'use strict';
// Cart selection and pricing model. Storage, events and rendering stay in shop.js.
function decodeKey(key){const [pid,vid='default',mid='']=key.split('|');return {pid,vid,mid};}
function choiceKey(pid,vid='default',mid=''){return vid==='default'&&!mid?pid:[pid,vid,mid].join('|');}
function toProduct(id){return app.catalog?.products.find(p=>p.id===decodeKey(id).pid);}
function opts(p){return {stock:null,variants:[],modifiers:[],...(p.options||{})};}
function hasOptions(p){const o=opts(p);return availablePackages(p).length>1||o.modifiers.some(m=>m.enabled);}
function firstAvailablePackage(p){return availablePackages(p).find(v=>v.stock!==0)||null;}
// Customized box cart key: box-<plan>#<pid~vid~mid>,... (sorted). The plain
// box-<plan> key stays for boxes without a selection.
function boxChoiceKey(planId,choices){
  const parts=(choices||[]).map(c=>[c.product_id,c.variant_id||'default',c.modifier_id||''].join('~')).sort();
  return 'box-'+planId+(parts.length?'#'+parts.join(','):'');
}
function parseBoxKey(key){
  if(typeof key!=='string'||!key.startsWith('box-')||key.includes('|'))return null;
  const [base,rest]=key.split('#');
  const choices=rest?rest.split(',').filter(Boolean).map(part=>{
    const [product_id,variant_id='default',modifier_id='']=part.split('~');
    return {product_id,variant_id,modifier_id};
  }):[];
  return {planId:base.slice(4),choices};
}
function boxPlan(key){
  const parsed=parseBoxKey(key);
  if(!parsed)return null;
  const plans=app.catalog?.subscription_offers?.plans;
  if(!Array.isArray(plans))return null;
  const plan=plans.find(item=>item.id===parsed.planId&&item.cart_enabled);
  return plan||null;
}
function boxChoicesValid(plan,choices){
  const selection=plan?.selection;
  if(!selection)return choices.length===0;
  if(choices.length!==selection.pick_count)return false;
  const allowed=new Set((selection.choices||[]).map(c=>[c.product_id,c.variant_id||'default',c.modifier_id||''].join('~')));
  const keys=choices.map(c=>[c.product_id,c.variant_id||'default',c.modifier_id||''].join('~'));
  return new Set(keys).size===keys.length&&keys.every(k=>allowed.has(k));
}
function resolveChoice(key){
  const box=boxPlan(key);
  if(box){
    const {choices}=parseBoxKey(key);
    if(!boxChoicesValid(box,choices))return null;
    const names=choices.map(c=>(box.selection?.choices||[]).find(x=>x.product_id===c.product_id&&(x.variant_id||'default')===c.variant_id&&(x.modifier_id||'')===c.modifier_id)?.name).filter(Boolean);
    return {name:box.name,id:key,product_id:'box-'+box.id,variant_id:'default',modifier_ids:[],weight:1,unit:'بوكس',stock:null,
      price_halalas:box.price_halalas,choice_label:names.length?'مكونات مختارة: '+names.join('، '):(box.badge||'بوكس يومي'),
      is_box:true,box_choices:choices,box_plan:box};
  }
  const {pid,vid,mid}=decodeKey(key),p=toProduct(pid);if(!p||!p.enabled)return null;
  const o=opts(p),v=availablePackages(p).find(v=>v.id===vid);
  const m=mid?o.modifiers.find(m=>m.id===mid&&m.enabled):null;
  if(!v||mid&&!m||m?.variant_ids?.length&&!m.variant_ids.includes(vid))return null;
  return {...p,id:key,product_id:pid,variant_id:vid,modifier_ids:mid?[mid]:[],weight:v.weight,stock:v.stock,price_halalas:v.price_halalas+(m?.extra_halalas||0),choice_label:[vid!=='default'?v.name:'',m?.name||''].filter(Boolean).join(' · ')};
}
function storedQty(key){const raw=app.cart[key],q=typeof raw==='object'&&raw?raw.qty:raw;return Number.isInteger(q)&&q>0&&q<=30?q:0;}
function cartPackageQuantity(key, excluded=[]){
  const {pid,vid}=decodeKey(key);
  let quantity=0;
  for(const other of Object.keys(app.cart)){
    if(excluded.includes(other))continue;
    const choice=decodeKey(other);
    if(choice.pid===pid&&choice.vid===vid)quantity+=storedQty(other);
  }
  return quantity;
}
function quantityLimit(key,selection,increase=1){
  if(!selection||selection.price_halalas<=0)return 'الخيار غير متاح';
  if(selection.stock===0)return 'نفدت الكمية';
  if(selection.is_box&&storedQty(key)+increase>5)return 'الحد الأقصى ٥ بوكسات من النوع نفسه';
  if(storedQty(key)+increase>30)return 'الحد الأقصى 30 عبوة';
  if(selection.stock!=null&&cartPackageQuantity(key)+increase>selection.stock)return 'وصلت للكمية المتاحة';
  return '';
}
function cartItems(){
  // Aggregate demand once, including all preparation choices of the same package.
  const demandByPackage=new Map(),lines=[];
  for(const key of Object.keys(app.cart)){
    const qty=storedQty(key);if(!qty)continue;
    const {pid,vid}=decodeKey(key),packageKey=JSON.stringify([pid,vid]);
    lines.push({key,qty,packageKey});
    demandByPackage.set(packageKey,(demandByPackage.get(packageKey)||0)+qty);
  }
  return lines.map(({key,qty,packageKey})=>{
    const selected=resolveChoice(key),raw=app.cart[key],p=selected||{...(toProduct(key)||{name:'منتج غير متاح',weight:0,unit:'جم'}),id:key,price_halalas:0};
    const expected=typeof raw==='object'?raw.unit_halalas:p.price_halalas;
    const packageDemand=demandByPackage.get(packageKey);
    const stockExcess=selected?.stock==null?0:Math.max(0,packageDemand-selected.stock);
    return {p,qty,packageDemand,stockExcess,previous_unit_halalas:expected,
      available:!!selected&&p.price_halalas>0&&!stockExcess,price_changed:expected!==p.price_halalas};
  });
}
function cartBlocked(){return cartItems().some(x=>!x.available||x.price_changed);}
const count=()=>cartItems().reduce((a,x)=>a+x.qty,0);
const subtotal=()=>cartItems().reduce((a,x)=>a+x.qty*x.p.price_halalas,0);

// Reallocate a historical order across current package stock. Preparation choices
// of the same package share one stock pool, so each line cannot claim it separately.
function repeatOrderAllocation(items, resolver){
  const lines=[],issues=[],demand=new Map();
  for(const item of items||[]){
    const pid=String(item?.id||''),vid=String(item?.variant_id||'default');
    const key=item?.is_box&&pid.startsWith('box-')
      ? boxChoiceKey(pid.slice(4),Array.isArray(item.box_choices)?item.box_choices:[])
      : choiceKey(pid,vid,String(item?.modifiers?.[0]?.id||''));
    const selection=resolver(key),requested=Math.max(0,Math.min(30,Number(item?.quantity)||0));
    if(!selection||!requested){issues.push(`${item?.name||'منتج'} غير متاح حاليًا`);continue;}
    const packageKey=JSON.stringify([pid,vid]),already=demand.get(packageKey)||0;
    const available=selection.stock==null?requested:Math.max(0,Math.min(requested,Number(selection.stock)-already));
    demand.set(packageKey,already+available);
    if(available<requested)issues.push(`${item.name} — المتاح الآن ${available} فقط`);
    if(available>0)lines.push({key,qty:available,name:selection.name,choice:selection.choice_label,price:selection.price_halalas});
    else issues.push(`${item.name} — نفدت الكمية`);
  }
  return {lines,issues};
}
