'use client'
import {createContext, useContext, type ReactNode} from 'react'
import {productBrand, type ProductBrand, type ProductBrandId} from '../lib/productBrand'

const ProductBrandContext = createContext<ProductBrand>(productBrand('tafiti'))
export function ProductBrandProvider({brandId, children}:{brandId:ProductBrandId; children:ReactNode}) {
  return <ProductBrandContext.Provider value={productBrand(brandId)}>{children}</ProductBrandContext.Provider>
}
export function useProductBrand() { return useContext(ProductBrandContext) }
