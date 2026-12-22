import {useState} from 'react'
import {Package} from 'lucide-react'
import {referenceProductTile,uploadedProductPhoto,type ProductImageInfo} from '../features/shared/retailProductImages'
import atlas1 from './retail-product-assets/reference-1.webp'
import atlas2 from './retail-product-assets/reference-2.webp'
import atlas3 from './retail-product-assets/reference-3.webp'
import atlas4 from './retail-product-assets/reference-4.webp'
import './retail-product-image.css'
const atlases=[atlas1.src,atlas2.src,atlas3.src,atlas4.src]
export default function RetailProductImage({product}:{product:ProductImageInfo}){
 const uploaded=uploadedProductPhoto(product.photo_thumbnail),[failed,setFailed]=useState<string|null>(null)
 const tile=referenceProductTile(product)
 if(uploaded&&uploaded!==failed)return <span className="retail-product-media" data-photo-source="uploaded" title="Registered product photo"><img src={uploaded} alt="" loading="lazy" decoding="async" onError={()=>setFailed(uploaded)}/></span>
 if(tile){
  const {sheet,columns,col,row}=tile
  return <span className="retail-product-media" data-photo-source="reference" title="Reference image — actual package may differ"><span className="retail-product-reference" aria-hidden="true" style={{backgroundImage:'url('+atlases[sheet]+')',backgroundSize:columns*100+'% '+columns*100+'%',backgroundPosition:col*100/(columns-1)+'% '+row*100/(columns-1)+'%'}}/></span>
 }
 return <span className="retail-product-media retail-product-missing" data-photo-source="missing" title="No product photo registered"><Package size={24} aria-hidden="true"/></span>
}
