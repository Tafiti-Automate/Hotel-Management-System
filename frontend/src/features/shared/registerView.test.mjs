import {test} from 'node:test'
import assert from 'node:assert/strict'
import {normalizeRegisterView,registerViewKey} from './registerView.ts'
test('only explicitly optional columns can be hidden; invalid preferences are normalized',()=>{
 assert.deepEqual(normalizeRegisterView({compact:true,pinFirst:true,hidden:['expiry','sku','expiry','price',null],search:'private guest'},['expiry','batch']),{compact:true,pinFirst:true,hidden:['expiry']})
 assert.deepEqual(normalizeRegisterView({compact:'true',pinFirst:1,hidden:'status'},[]),{compact:false,pinFirst:false,hidden:[]})
})
test('saved register views are scoped by user, property, role and register',()=>{
 const scope=['employee','Cost Controller','hotel','Hotel','operations','admin-articles']
 assert.notEqual(registerViewKey(scope,'Article catalogue'),registerViewKey(scope,'Supplier catalogue'))
 for(let i=0;i<scope.length;i++){const different=scope.slice();different[i]+=' changed';assert.notEqual(registerViewKey(scope,'Article catalogue'),registerViewKey(different,'Article catalogue'))}
})
