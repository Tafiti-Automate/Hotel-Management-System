import test from 'node:test'
import assert from 'node:assert/strict'
import { formWizardPages } from './formWizard.ts'

const fields = (keys) => keys.map((key) => ({ key }))

test('supplier quotations use three complete, logically grouped pages', () => {
  const pages = formWizardPages('supplierItems', fields([
    'supplier', 'article', 'unit', 'supplierSku',
    'quotationReference', 'quotationValidUntil', 'price', 'currency',
    'effectiveFrom', 'minimumOrder', 'leadTime', 'lastQuoted', 'status',
  ]))

  assert.deepEqual(pages.map((page) => page.map((field) => field.key)), [
    ['supplier', 'article', 'unit', 'supplierSku'],
    ['quotationReference', 'quotationValidUntil', 'price', 'currency'],
    ['effectiveFrom', 'minimumOrder', 'leadTime', 'lastQuoted', 'status'],
  ])
  assert.equal(pages.length, 3)
  assert.ok(pages.every((page) => page.length > 1))
})

test('other long forms retain four fields per page', () => {
  assert.deepEqual(
    formWizardPages('suppliers', fields(['a', 'b', 'c', 'd', 'e', 'f', 'g'])).map((page) => page.length),
    [4, 3],
  )
})


test('new employee wizard groups personal and employment fields and reserves access and review steps',()=>{
 const keys=['firstName','lastName','email','contact','branch','department','designation','gender','dateJoined','address']
 const pages=formWizardPages('employees',fields(keys),true)
 assert.deepEqual(pages.map(page=>page.map(f=>f.key)),[['firstName','lastName','gender','contact','email','address'],['branch','department','designation','dateJoined'],[],[]])
 assert.equal(formWizardPages('employees',fields(keys),false).length,3)
})
