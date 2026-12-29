/** Presentation-only feedback for known required form contracts. The backend
 * still validates business rules and authorization. Do not mark optional defaults required. */
import { normalizeContactEmail } from '../../lib/contactValidation'
import { normalizeUgandaPhone } from '../../lib/ugandaPhone'

export function isPhoneField(entity:string,key:string):boolean {return key==='phone'||key==='contact'&&['employees','branches'].includes(entity)}
type Target={entity:string;preset?:string;newEmployee?:boolean}
type Field={key:string;label:string;type:string}
const requiredFields:Readonly<Record<string,readonly string[]>>={
 items:['name','majorGroup','category','taxTreatment','uom'],
 categories:['name'],
 uoms:['name','abbr'],
 itemUnits:['item','role','unit','conversionFactor'],
 locations:['name','branch'],
 suppliers:['name','phone','email'],
 supplierItems:['supplier','article','price'],
 departments:['name'],
 employees:['firstName','lastName'],
 reorderRules:['item'],
 storeRequisitions:['purpose'],
}
export function fieldRequired(target:Target,key:string):boolean{
 return (requiredFields[target.entity]||[]).includes(key)
  ||(target.entity==='categories'&&target.preset==='itemGroup'&&key==='parent')
  ||(target.entity==='employees'&&target.newEmployee===true&&['branch','department','designation'].includes(key))
}
export function validateVisibleFields(target:Target,fields:readonly Field[],values:Record<string,unknown>,optionsFor:(field:Field)=>readonly string[]|undefined):Record<string,string>{
 const errors:Record<string,string>={}
 for(const field of fields){
  // Employee registration employment identity is validated separately by ID.
  if(target.entity==='employees'&&target.newEmployee&&['branch','department','designation'].includes(field.key))continue
  const value=values[field.key],missing=value==null||String(value).trim()===''
  if(fieldRequired(target,field.key)&&missing){
   errors[field.key]=field.type==='select'?'Select an option.':field.type==='number'?'Enter a number.':'Complete this required field.'
   continue
  }
  if(missing)continue
  try {
   if(isPhoneField(target.entity,field.key))normalizeUgandaPhone(value)
   if(field.key==='email')normalizeContactEmail(value)
  }catch(error){errors[field.key]=error instanceof Error?error.message:'Enter a valid contact detail.'}
  if(field.type==='number'&&!Number.isFinite(Number(value)))errors[field.key]='Enter a valid number.'
  if(field.type==='select'){
   const options=optionsFor(field)
   if(options&&!options.includes(String(value)))errors[field.key]='Select a value from the available options.'
  }
 }
 return errors
}
export function firstInvalidPage(pages:readonly (readonly Field[])[],errors:Record<string,string>):number{
 return pages.findIndex(page=>page.some(field=>Boolean(errors[field.key])))
}
