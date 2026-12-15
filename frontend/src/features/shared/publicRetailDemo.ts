// Pure, browser-memory-only training state. No operational API or storage.
export const products=[
 ['Grocery','Rice 1kg',4500],['Grocery','Sugar 1kg',5000],['Grocery','Maize flour 2kg',7000],
 ['Grocery','Cooking oil 1L',8500],['Grocery','Salt 500g',1500],['Grocery','Dry beans 1kg',6000],
 ['Drinks','Water 500ml',1000],['Drinks','Orange soda 330ml',2000],['Drinks','Mango juice 1L',6500],
 ['Drinks','Milk 1L',4500],['Drinks','Tea leaves 100g',3500],['Drinks','Coffee 100g',14500],
 ['Household','Laundry soap 600g',4500],['Household','Washing powder 1kg',9500],
 ['Household','Toilet tissue 4 rolls',6000],['Household','Dishwashing liquid 500ml',5500],
 ['Personal care','Bath soap 100g',2500],['Personal care','Toothpaste 100g',5500],
 ['Personal care','Toothbrush medium',3000],['Personal care','Shampoo 250ml',9500],
 ['Snacks','Bread 600g',5000],['Snacks','Biscuits 200g',3500],['Snacks','Potato crisps 50g',2500],
 ['Snacks','Chocolate bar 45g',3500],
].map(([category,name,price],index)=>({category:String(category),name:String(name),price:Number(price),sku:'DEMO-'+String(index+1).padStart(3,'0'),barcode:String(10000001+index)}))
export type Product=typeof products[number]
export type Line={sku:string;quantity:number}
export type Receipt={id:string;lines:Line[];total:number;tender:number;change:number}
export type State={open:boolean;opening:number;basket:Line[];receipts:Receipt[];stock:Record<string,number>;closing:number|null;notice:string}
export type Action=
 |{type:'open';amount:string}|{type:'add';sku:string}|{type:'quantity';sku:string;quantity:number}
 |{type:'clear'}|{type:'pay';amount:string}|{type:'close';amount:string}|{type:'reset'}
export const initial=():State=>({open:false,opening:0,basket:[],receipts:[],stock:Object.fromEntries(products.map(p=>[p.sku,100])),closing:null,notice:'Open a training till to begin.'})
export function amount(value:string):number|null{
 if(!/^\d{1,9}$/.test(value))return null
 const n=Number(value);return Number.isSafeInteger(n)?n:null
}
export function total(lines:Line[]):number{return lines.reduce((sum,l)=>sum+(products.find(p=>p.sku===l.sku)?.price||0)*l.quantity,0)}
export const sales=(s:State)=>s.receipts.reduce((sum,r)=>sum+r.total,0)
export const expected=(s:State)=>s.opening+sales(s)
export function reduce(s:State,a:Action):State{
 const say=(notice:string)=>({...s,notice})
 if(a.type==='reset')return initial()
 if(a.type==='open'){
  const n=amount(a.amount)
  if(s.open||s.closing!==null||n===null)return say('Enter a valid opening float or reset a closed till.')
  return {...s,open:true,opening:n,notice:'Training till opened.'}
 }
 if(!s.open)return say('Open the training till first.')
 if(a.type==='clear')return {...s,basket:[],notice:'Basket cleared.'}
 if(a.type==='add'||a.type==='quantity'){
  const p=products.find(x=>x.sku===a.sku)
  if(!p)return say('Unknown sample product.')
  const old=s.basket.find(l=>l.sku===p.sku)?.quantity||0
  const q=a.type==='add'?old+1:a.quantity
  if(!Number.isInteger(q)||q<0||q>s.stock[p.sku])return say('Quantity exceeds available fictional stock.')
  const lines=s.basket.filter(l=>l.sku!==p.sku)
  const basket=q===0?lines:old?s.basket.map(l=>l.sku===p.sku?{...l,quantity:q}:l):[...lines,{sku:p.sku,quantity:q}]
  return {...s,basket,notice:q?p.name+' added or updated.':p.name+' removed.'}
 }
 if(a.type==='pay'){
  const n=amount(a.amount),due=total(s.basket)
  if(!s.basket.length||n===null||n<due||due<=0)return say('Enter enough fictional cash to complete the basket.')
  if(s.receipts.length>=200)return say('Training receipt limit reached. Close and reset the demonstration.')
  if(s.basket.some(l=>l.quantity>s.stock[l.sku]))return say('Sample stock is insufficient.')
  const receipt={id:'TRAINING-'+String(s.receipts.length+1).padStart(4,'0'),lines:s.basket.map(l=>({...l})),total:due,tender:n,change:n-due}
  const stock={...s.stock};for(const l of s.basket)stock[l.sku]-=l.quantity
  return {...s,basket:[],stock,receipts:[...s.receipts,receipt],notice:'Simulated sale complete. No real transaction recorded.'}
 }
 if(a.type==='close'){
  const n=amount(a.amount)
  if(s.basket.length)return say('Clear or complete the current basket before closing.')
  if(n===null)return say('Enter a valid counted cash amount.')
  return {...s,open:false,closing:n,notice:'Training till closed. Review the simulated variance.'}
 }
 return s
}
