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
import {basis,decision,modelRows,breakdown} from './impact.mjs'
test('confirmed switch keeps full costs and exposes the break-even point',()=>{
  const m=basis(b,true)
  assert.equal(calculate(m,60,160,40).net,408)
  assert.equal(calculate(m,60,160,40).roi,170)
  assert.match(decision(m,60,[160,40]),/22.23/)
  assert.match(decision(m,10,[160,40]),/尚未回本/)
  assert.match(report(d[0],60,[[160,80],[160,40]],true),/确认已解决净收益环比变化　¥472.00/)
  assert.equal(b.pairs,60)
  assert.match(decision(basis(d[1].months[1],true),60,[0,0]),/未节省/)
})
test('attribution, intervention and unknowns survive report export',()=>{
  const lines=breakdown(b,60,[160,40]).join('\n')
  for(const s of ['¥408.00','170.0%','33/45','6/45','12/15','42/45','¥0.5000'])assert.ok(lines.includes(s))
  assert.match(modelRows(d[2].months[1])[0][2],/缺/)
  assert.match(breakdown({...b,models:null},60,[0,0]).join('\n'),/跨部门/)
  assert.match(decision({...b,unknown:1},60,[0,0]),/缺少计价/)
})
test('an hourly value of 21 changes the decision depending on resolution evidence',()=>{
  assert.equal(calculate(b,21,160,40).net,12)
  assert.equal(calculate(basis(b,true),21,160,40).net.toFixed(2),'-13.20')
  assert.match(decision(basis(b,true),21,[160,40]),/尚未回本/)
})
