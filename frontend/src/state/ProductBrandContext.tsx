'use client'
import {createContext,useContext,useEffect,useState,type ReactNode} from 'react'
import {usePathname} from 'next/navigation'
import {productBrand,type ProductBrand,type ProductBrandId} from '../lib/productBrand'

const ProductBrandContext=createContext<ProductBrand>(productBrand('tafiti'))
export function ProductBrandProvider({children}:{children:ReactNode}) {
  const [brandId,setBrandId]=useState<ProductBrandId|null>(null)
  const pathname=usePathname()
  const brand=productBrand(brandId)
  useEffect(()=>{
    let active=true
    const controller=new AbortController()
    const apply=(value:unknown)=>{
      if(!active)return
      const resolved=productBrand(value)
      document.documentElement.dataset.productBrand=resolved.id
      setBrandId(resolved.id)
    }
    const timeout=setTimeout(()=>controller.abort(),5000)
    // Each host retrieves its own trusted public presentation setting at runtime.
    // No localStorage cache, query parameter, or user-controlled brand override.
    void fetch('/product-brand',{cache:'no-store',credentials:'same-origin',signal:controller.signal})
      .then(response=>{if(!response.ok)throw Error('Unable to load product branding.');return response.json()})
      .then(result=>apply(result?.brand))
      .catch(()=>apply('tafiti'))
      .finally(()=>clearTimeout(timeout))
    return ()=>{active=false;clearTimeout(timeout);controller.abort()}
  },[])
  useEffect(()=>{
    if(brandId===null)return
    document.documentElement.dataset.productBrand=brand.id
    document.title=(pathname==='/retail-demo'?'Supermarket cashier demo | ':'')+brand.name
  },[brandId,brand.id,brand.name,pathname])
  // Do not flash another edition's login or navigation while loading the brand.
  if(brandId===null)return <div className="erp-boot-screen" role="status" aria-label="Loading business workspace"><span aria-hidden="true"/></div>
  return <ProductBrandContext.Provider value={brand}>{children}</ProductBrandContext.Provider>
}
export function useProductBrand(){return useContext(ProductBrandContext)}
