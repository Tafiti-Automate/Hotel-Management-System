// Fictional catalogue; never used by a live selling endpoint.
export const sampleProducts=[
 {sku:'DEMO-001',barcode:'10000001',name:'Fresh milk 1L',price:4500},
 {sku:'DEMO-002',barcode:'10000002',name:'Sugar 1kg',price:5000},
 {sku:'DEMO-003',barcode:'10000003',name:'Cooking oil 3L',price:28500},
 {sku:'DEMO-004',barcode:'10000004',name:'Bread 600g',price:5000},
 {sku:'DEMO-005',barcode:'10000005',name:'Rice 5kg',price:22000},
 {sku:'DEMO-006',barcode:'10000006',name:'Mineral water 500ml',price:1000}
] as const
export type Product=typeof sampleProducts[number]
export type Basket=Record<string,number>
export function addDemoProduct(basket:Basket,sku:string):Basket{
 if(!sampleProducts.some(p=>p.sku===sku))return basket
 return {...basket,[sku]:Math.min(999,(basket[sku]||0)+1)}
}
export function changeDemoQuantity(basket:Basket,sku:string,quantity:number):Basket{
 if(!sampleProducts.some(p=>p.sku===sku)||!Number.isInteger(quantity)||quantity<0||quantity>999)return basket
 const next={...basket}
 if(quantity===0)delete next[sku];else next[sku]=quantity
 return next
}
export function demoTotals(basket:Basket){
 return sampleProducts.reduce((total,p)=>({items:total.items+(basket[p.sku]||0),amount:total.amount+p.price*(basket[p.sku]||0)}),{items:0,amount:0})
}
