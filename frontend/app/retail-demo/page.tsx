import type {Metadata} from 'next'
import RetailDemo from '../../src/screens/PublicRetailDemo'
export const metadata:Metadata={title:'Supermarket cashier demo | Tafiti AXIS',description:'Interactive fictional supermarket training workspace. No account or real transactions.',robots:{index:false,follow:false}}
export default function RetailDemoPage(){return <RetailDemo/>}
