import test from 'node:test'
import assert from 'node:assert/strict'
import {estimate} from './return.mjs'

test('include model costs and losses exactly once',()=>{
  assert.deepEqual(estimate({timed:1,saved:60},{known_cny:'2'},100,18,10),
    {value:100,spend:20,net:70,roi:350})
})
test('more work and zero investment',()=>{
  const result=estimate({timed:2,saved:-6},{known_cny:'0'},100,0,0)
  assert.equal(result.net,-10)
  assert.equal(result.roi,null)
})
test('withhold results when inputs or prices are missing',()=>{
  const valid={timed:1,saved:10}
  for(const [f,m,h] of [[valid,{unknown:1},60],[{timed:0},{},60],[valid,{},''],[valid,{},-1]])
    assert.equal(estimate(f,m,h,0,0),null)
})
