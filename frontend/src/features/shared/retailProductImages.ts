/** Neutral packshot reference art for the specific 52 unbranded imported-history SKUs.
 * A reference is never used for an unrelated or branded article or another pack factor.
 */
export type ProductImageInfo={sku:string;name:string;brand?:string;factor?:string;weighted?:boolean;photo_thumbnail?:string|null}
export const historicalProductNames=[
  "Rice 1kg",
  "Sugar 1kg",
  "Maize flour 2kg",
  "Wheat flour 1kg",
  "Cooking oil 1L",
  "Salt 500g",
  "Dry beans 1kg",
  "Spaghetti 500g",
  "Tea leaves 100g",
  "Instant coffee 100g",
  "Peanut butter 400g",
  "Oats 500g",
  "Drinking water 500ml",
  "Drinking water 1.5L",
  "Orange soda 330ml",
  "Cola 500ml",
  "Mango juice 1L",
  "Pineapple juice 1L",
  "Ginger drink 300ml",
  "Apple juice 250ml",
  "Laundry soap 600g",
  "Washing powder 1kg",
  "Dishwashing liquid 500ml",
  "Toilet tissue 4 rolls",
  "Kitchen paper 2 rolls",
  "Floor cleaner 1L",
  "Scrubbing sponge 2 pack",
  "Garbage bags 10 pack",
  "Bath soap 100g",
  "Toothpaste 100g",
  "Toothbrush medium",
  "Shampoo 250ml",
  "Petroleum jelly 100g",
  "Hand wash 500ml",
  "Sanitary pads 8 pack",
  "Cotton buds 100 pack",
  "Plain biscuits 200g",
  "Crackers 150g",
  "Chocolate bar 45g",
  "Potato crisps 50g",
  "Roasted peanuts 100g",
  "Popcorn 100g",
  "Fruit sweets 100g",
  "Wafer biscuits 120g",
  "UHT milk 1L",
  "UHT milk 500ml",
  "Milk powder 400g",
  "Tomato paste 400g",
  "Canned beans 400g",
  "Canned peas 400g",
  "Mixed fruit jam 450g",
  "Breakfast cereal 500g"
] as const
export function referenceProductTile(product:ProductImageInfo){
 const match=/^SMK-H-(\d{4})$/.exec(product.sku)
 if(!match||product.brand?.trim()||product.weighted||Number(product.factor)!==1)return null
 const i=Number(match[1])-1
 if(i<0||i>=historicalProductNames.length||product.name.trim()!==historicalProductNames[i])return null
 const sheet=Math.floor(i/16),cell=i%16,columns=sheet===3?2:4
 return {sheet,columns,col:cell%columns,row:Math.floor(cell/columns)}
}
export function uploadedProductPhoto(value?:string|null){
 // Only server-generated, bounded JPEG thumbnails are accepted. Never load remote URLs.
 return value&&value.length<=33_000&&/^data:image\/jpeg;base64,[A-Za-z0-9+/]+={0,2}$/.test(value)?value:null
}
export async function prepareProductPhoto(file:File):Promise<string>{
 if(!['image/jpeg','image/png','image/webp'].includes(file.type)||file.size>12_000_000||file.size===0)
  throw new Error('Choose a JPEG, PNG or WebP photo up to 12 MB.')
 const bitmap=await createImageBitmap(file)
 try{
  const scale=Math.min(1,320/Math.max(bitmap.width,bitmap.height))
  const canvas=document.createElement('canvas')
  canvas.width=Math.max(1,Math.round(bitmap.width*scale));canvas.height=Math.max(1,Math.round(bitmap.height*scale))
  const ctx=canvas.getContext('2d')
  if(!ctx)throw new Error('Your browser could not prepare the photo.')
  ctx.fillStyle='#fff';ctx.fillRect(0,0,canvas.width,canvas.height)
  ctx.drawImage(bitmap,0,0,canvas.width,canvas.height)
  return canvas.toDataURL('image/jpeg',.86)
 }finally{bitmap.close()}
}
