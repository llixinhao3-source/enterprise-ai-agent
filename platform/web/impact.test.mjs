import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {calculate,report,metrics} from './impact.mjs'
const d=JSON.parse(readFileSync(new URL('../../experiments/impact/results.json',import.meta.url))).departments
const [a,b]=d[0].months
test('same-month paired hours and all costs, without extrapolation',()=>{
  assert.equal(calculate(a,60,160,80).net,-40)
  assert.deepEqual(calculate(b,60,160,40),{saved:720,value:720,model:40,spend:240,net:480,roi:200,unit:2.4})
  assert.match(report(d[0],60,[[160,80],[160,40]],true),/¥520.00/)
})
test('negative savings, missing coverage, pricing and zero spend',()=>{
  assert.ok(calculate(d[1].months[1],60,0,0).net<0)
  assert.equal(calculate(d[2].months[1],60,0,0).net,null)
  assert.equal(calculate({...b,pairs:0},60,0,0).roi,null)
  assert.equal(calculate({...b,known:'0'},60,0,0).roi,null)
  assert.equal(calculate({...b,total:0},60,0,0).unit,null)
  assert.equal(metrics({...b,eligible:0},60,0,0)[0][1],'—')
})
test('blank or invalid parameters block ROI',()=>{
  for(const n of ['',-1,Infinity,NaN,1e10])assert.equal(calculate(b,60,n,0).roi,null)
})
