import {test} from 'node:test'
import assert from 'node:assert/strict'
import {percentile,maxLayoutShiftWindow,summarizeEvidence} from '../../../scripts/ux-evidence.mjs'
test('percentile handles empty sample and sorts observations',()=>{
 assert.equal(percentile([],.95),null)
 assert.equal(percentile([9,1,3,2],.95),9)
 assert.equal(percentile([9,1,3,2],.5),2)
})
test('layout shift groups within observed session windows rather than accumulating all shifts',()=>{
 assert.equal(maxLayoutShiftWindow([{time:0,value:.1},{time:500,value:.2},{time:2000,value:.1}]).toFixed(2),'0.30')
})
test('evidence summary identifies outstanding defects',()=>{
 assert.deepEqual(summarizeEvidence([{metrics:{horizontalOverflowPx:3,unmappedIcons:1},accessibility:[{}]}]),{scenarios:1,scenariosWithOverflow:1,scenariosWithUnmappedIcons:1,scenariosWithAccessibilityFindings:1})
})
