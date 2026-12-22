import test from 'node:test'
import assert from 'node:assert/strict'
import {historicalProductNames,referenceProductTile,uploadedProductPhoto} from './retailProductImages.ts'
test('reference sheets cover exactly the 52 matching historical selling units',()=>{
 const seen=new Set()
 historicalProductNames.forEach((name,i)=>{
  const sku='SMK-H-'+String(i+1).padStart(4,'0')
  const tile=referenceProductTile({name,sku,brand:'',factor:'1.0000'})
  assert.ok(tile,name)
  assert.ok(tile.col>=0&&tile.col<tile.columns&&tile.row>=0&&tile.row<tile.columns)
  seen.add([tile.sheet,tile.row,tile.col].join(':'))
 })
 assert.equal(seen.size,52)
 assert.deepEqual(referenceProductTile({sku:'SMK-H-0052',name:'Breakfast cereal 500g',factor:'1'}),{sheet:3,columns:2,col:1,row:1})
})
test('no generic image is mislabeled as another SKU, branded product or pack factor',()=>{
 const p={sku:'SMK-H-0001',name:'Rice 1kg',factor:'1'}
 assert.ok(referenceProductTile(p))
 for(const patch of [{name:'Sugar 1kg'},{sku:'REG-1'},{brand:'Actual brand'},{factor:'12'},{weighted:true},{sku:'SMK-H-0053'}])assert.equal(referenceProductTile({...p,...patch}),null)
 assert.equal(referenceProductTile({...p,factor:undefined}),null)
})
test('uploaded photos accept only compact jpeg data and never external image URLs',()=>{
 assert.equal(uploadedProductPhoto('data:image/jpeg;base64,/9j/4AAQ=='),'data:image/jpeg;base64,/9j/4AAQ==')
 for(const value of [undefined,null,'https://other.example/x.jpg','data:image/svg+xml;base64,AAAA','data:image/jpeg;base64,','data:image/jpeg;base64,'+'A'.repeat(33000)])assert.equal(uploadedProductPhoto(value),null)
})
