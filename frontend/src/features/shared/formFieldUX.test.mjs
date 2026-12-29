import test from 'node:test'
import assert from 'node:assert/strict'
import {fieldRequired,validateVisibleFields,firstInvalidPage} from './formFieldUX.ts'
const field=(key,type='text')=>({key,label:key,type})
const opts=f=>f.key==='article'?['Valid article']:f.key==='supplier'?['Valid supplier']:f.key==='unit'?['Box','Piece']:undefined
test('required field feedback is conservative, and explicit zero is not blank',()=>{
 assert.equal(fieldRequired({entity:'items'},'uom'),true)
 assert.equal(fieldRequired({entity:'items'},'sku'),false)
 assert.equal(fieldRequired({entity:'categories',preset:'majorGroup'},'parent'),false)
 assert.equal(fieldRequired({entity:'categories',preset:'itemGroup'},'parent'),true)
 const fields=[field('price','number'),field('unit','select'),field('supplierSku')]
 assert.deepEqual(validateVisibleFields({entity:'supplierItems'},fields,{price:0,unit:'',supplierSku:''},opts),{})
 assert.deepEqual(validateVisibleFields({entity:'supplierItems'},fields,{price:'  ',unit:'free text'},opts),{price:'Enter a number.',unit:'Select a value from the available options.'})
})
test('validation blocks typed non-options and locates first invalid wizard page',()=>{
 const first=[field('supplier','select'),field('article','select')],second=[field('price','number')]
 const values={supplier:'Valid supplier',article:'Typed but not selected',price:'2.50'}
 const errors=validateVisibleFields({entity:'supplierItems'},[...first,...second],values,opts)
 assert.deepEqual(errors,{article:'Select a value from the available options.'})
 assert.equal(firstInvalidPage([first,second],errors),0)
 assert.equal(firstInvalidPage([first,second],{price:'Enter a number.'}),1)
 assert.equal(firstInvalidPage([first,second],{}),-1)
 assert.deepEqual(validateVisibleFields({entity:'supplierItems'},[...first,...second],{...values,article:'Valid article'},opts),{})
})
test('employee property/department/title retain existing ID-based validation; hidden inputs stay out',()=>{
 const fields=[field('firstName'),field('lastName'),field('branch','select'),field('department','select'),field('designation')]
 assert.deepEqual(validateVisibleFields({entity:'employees',newEmployee:true},fields,{firstName:'QA',lastName:'Person',branch:'',department:'',designation:''},()=>[]),{})
 assert.deepEqual(validateVisibleFields({entity:'employees'},[field('firstName')],{firstName:''},opts),{firstName:'Complete this required field.'})
 assert.deepEqual(validateVisibleFields({entity:'storeRequisitions'},[field('purpose')],{purpose:'Stock for kitchen'},opts),{})
})
test('invalid contact inputs are field-specific and contact person names are not telephone numbers',()=>{
 const supplier={entity:'suppliers'}
 assert.deepEqual(Object.keys(validateVisibleFields(supplier,[field('phone'),field('email'),field('contact')],{phone:'abc',email:'not-mail',contact:'Sarah Example'},opts)),['phone','email'])
 assert.deepEqual(validateVisibleFields(supplier,[field('phone'),field('email'),field('contact')],{phone:'0701234567',email:'sarah@example.org',contact:'Sarah Example'},opts),{})
 assert.deepEqual(validateVisibleFields({entity:'employees'},[field('contact'),field('email')],{contact:'',email:''},opts),{})
})
