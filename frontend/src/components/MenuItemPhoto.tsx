import { useEffect, useRef, useState } from 'react'
import { Icon } from './Icon'
import { readBackendPayload, captureSessionGuard } from '../lib/api'
import { uploadedProductPhoto } from '../features/shared/retailProductImages'
import type { Row } from '../lib/data'

/** Registered hotel photos only. No external requests, generic dish photos or persisted browser cache. */
export default function MenuItemPhoto({item,variant='card'}:{item:Row;variant?:'card'|'thumb'|'detail'}){
  const id=String(item.id??''),revision=String(item.photo_revision??''),key=id+':'+revision
  const ref=useRef<HTMLSpanElement>(null)
  const [photo,setPhoto]=useState<{key:string;src:string|null}|null>(null)
  const icon=/drink|beer|wine|cocktail|juice|coffee|beverage/i.test(String(item.category??''))?'local_bar':'restaurant_menu'
  useEffect(()=>{
    if(!id||!revision)return
    let active=true,started=false
    const current=captureSessionGuard()
    const request=()=>{
      if(started||!active||!current())return
      started=true
      void readBackendPayload<{photo_thumbnail?:string|null;photo_revision?:string}>('hospitality-menu-photo/'+encodeURIComponent(id))
        .then(result=>{if(active&&current())setPhoto({key,src:result.photo_revision===revision?uploadedProductPhoto(result.photo_thumbnail):null})})
        .catch(()=>{if(active&&current())setPhoto({key,src:null})})
    }
    const observer=typeof IntersectionObserver==='undefined'?null:new IntersectionObserver(entries=>{
      if(entries.some(e=>e.isIntersecting)){observer?.disconnect();request()}
    },{rootMargin:'100px'})
    if(observer&&ref.current)observer.observe(ref.current);else request()
    return()=>{active=false;observer?.disconnect()}
  },[id,revision,key])
  const src=photo?.key===key?photo.src:null
  return <span ref={ref} className={'axis-menu-photo axis-menu-photo-'+variant+(src?' has-photo':'')} title={src?'Registered menu photograph':revision?'Menu photograph unavailable':'No photograph registered'}>
    {src?<img src={src} alt="" loading="lazy" decoding="async" onError={()=>setPhoto({key,src:null})}/>:<Icon name={icon} size={variant==='thumb'?18:30}/>}
  </span>
}
