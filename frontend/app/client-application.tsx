'use client'

import { useEffect, useState } from 'react'
import {useProductBrand} from '../src/state/ProductBrandContext'
import App from '../src/App'
import { AppProvider } from '../src/state/AppContext'

export default function ClientApplication() {
  const brand=useProductBrand()
  const [mounted, setMounted] = useState(false)

  useEffect(() => setMounted(true), [])

  if (!mounted) return <div className="erp-boot-screen" role="status" aria-label={'Loading '+brand.name}>
    <span aria-hidden="true" />
  </div>

  return <AppProvider><App /></AppProvider>
}
