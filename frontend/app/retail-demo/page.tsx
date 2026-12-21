import type {Metadata} from 'next'
import RetailDemo from '../../src/screens/PublicRetailDemo'
import {requestProductBrand} from '../../src/lib/serverProductBrand'
export async function generateMetadata():Promise<Metadata>{const brand=await requestProductBrand();return {title:'Supermarket cashier demo | '+brand.name,description:'Interactive fictional supermarket training workspace. No account or real transactions.',robots:{index:false,follow:false}}}
export default function RetailDemoPage(){return <RetailDemo/>}
