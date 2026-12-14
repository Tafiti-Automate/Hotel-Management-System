import {test} from 'node:test'
import assert from 'node:assert/strict'
import {sameAuthority} from './sessionAuthority.ts'
test('authority compares normalized grants and identity context',()=>{
 const base={id:'one',role:'Cashier',branchId:'a',departmentId:'d',isSuperuser:false,isStaff:true,permissions:['a','b']}
 assert.equal(sameAuthority(base,{...base,permissions:['b','a','a']}),true)
 for(const patch of [{id:'two'},{branchId:'b'},{departmentId:'e'},{permissions:['a']},{role:'Bartender'},{isStaff:false},{isSuperuser:true}]){
  assert.equal(sameAuthority(base,{...base,...patch}),false)
 }
})
