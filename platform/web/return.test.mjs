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

import {breakEven} from './return.mjs'
test('break-even hourly rate includes loss without extrapolation',()=>{
  const result=estimate({timed:3,saved:30},{known_cny:'2'},80,15,3)
  assert.equal(breakEven(result,30,3),40)
  assert.equal(breakEven(result,-1,3),null)
  assert.equal(breakEven(null,30,3),null)
})

import {pairedNet,compareBatch} from './return.mjs'
import {readFileSync} from 'node:fs'
const evidence=JSON.parse(readFileSync(new URL('../../experiments/economics/results.json',import.meta.url)))
const inputs={hourly:60,manual:6,check:1,overhead:10}

test('paired estimate respects missing costs, zero costs and time lost',()=>{
  const pair={count:1,manual:10,assisted:12,planning_cny:'0'}
  assert.equal(pairedNet(pair,60),-2)
  assert.equal(pairedNet({...pair,count:0},60),null)
  assert.equal(pairedNet({...pair,planning_cny:null},60),null)
  assert.equal(pairedNet(pair,''),null)
})

test('same cohort reconciles and counts every delegated task and rework once',()=>{
  const out=compareBatch(evidence.runs,'',inputs)
  assert.deepEqual(out.plans.map(p=>p.minutes),[324,104,138,78])
  assert.equal(out.plans[1].delegated,10)
  assert.equal(out.plans[3].total,88.004593)
  assert.equal(out.limit,25.995407)
  for(const p of out.plans.slice(2)){
    const s=evidence.runs[p.key].summary
    assert.equal(p.fee,Number(s.known_cny))
    assert.equal(p.correct,s.correct)
    assert.equal(p.calls,s.calls)
  }
  const byScene=[...new Set(evidence.cases.map(r=>r[0]))].map(scene=>compareBatch(evidence.runs,scene,inputs))
  assert.equal(byScene.reduce((n,r)=>n+r.n,0),54)
  assert.equal(byScene.reduce((n,r)=>n+r.plans[3].minutes,0),78)
})

test('withhold invalid inputs, missing prices and unpaired evidence',()=>{
  const runs=structuredClone(evidence.runs)
  assert.equal(compareBatch(runs,'',{...inputs,hourly:''}),null)
  assert.equal(compareBatch(runs,'',{...inputs,check:-1}),null)
  runs.hybrid.rows.find(r=>r.usage).usage.estimated_cny=null
  const result=compareBatch(runs,'',inputs)
  assert.equal(result.plans[3].total,null)
  assert.equal(result.limit,null)
  runs.model.rows.reverse()
  assert.equal(compareBatch(runs,'',inputs),null)
})
