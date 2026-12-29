import test from 'node:test'
import assert from 'node:assert/strict'
import {normalizeContactEmail,normalizeContactPhone} from '../../lib/contactValidation.ts'

test('local and explicit international contacts receive canonical format',()=>{
  for(const [raw,canonical] of [['0701 234 567','+256701234567'],['00256701234567','+256701234567'],['+44 20 7946 0958','+442079460958'],['00254712345678','+254712345678'],['+1 (202) 555-0123','+12025550123'],['','']]){
    assert.equal(normalizeContactPhone(raw),canonical)
  }
  for(const raw of ['123','ABC0701234567','++256701234567','+99900000000','442079460958','070123456789','٠٧٠١٢٣٤٥٦٧']){
    assert.throws(()=>normalizeContactPhone(raw))
  }
  assert.throws(()=>normalizeContactPhone('',true))
})
test('emails preserve their address while rejecting malformed values',()=>{
  assert.equal(normalizeContactEmail('  guest+visit@example.org '),'guest+visit@example.org')
  assert.equal(normalizeContactEmail(''),'')
  for(const raw of ['not-an-email','someone@@example.com','a..b@example.com','someone@example-.com','foo,bar@example.org']){
    assert.throws(()=>normalizeContactEmail(raw))
  }
})
