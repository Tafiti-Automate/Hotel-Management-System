import test from 'node:test'
import assert from 'node:assert/strict'
import {queueKey,quantityTotal,validQueue,priceText,barHeight} from './retailLabels.ts'
test('label queue preserves exact code text, allows individual and bounded bulk copies',()=>{
 const a={offer:'unit-a',code:'000123',quantity:1},b={offer:'unit-b',code:'AX-1234567890',quantity:199}
 assert.notEqual(queueKey(a),queueKey({...a,code:'123'}))
 assert.equal(quantityTotal([a,b]),200)
 assert.equal(validQueue([a]),true)
 assert.equal(validQueue([a,b]),true)
 assert.equal(validQueue([a,{...b,quantity:200}]),false)
 for(const quantity of [0,-1,1.5,NaN])assert.equal(validQueue([{...a,quantity}]),false)
 assert.equal(validQueue([]),false)
 assert.equal(priceText('6500.00'),'UGX 6,500.00')
 assert.equal(priceText(null),'')
 assert.equal(barHeight(30),10)
})
