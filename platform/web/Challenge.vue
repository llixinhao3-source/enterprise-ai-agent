<script setup>
import {computed,ref} from 'vue'
import cases from '../../experiments/challenge/cases.json'
import before from '../../experiments/challenge/baseline.json'
import after from '../../experiments/challenge/results.json'
const scenes={support:'设备报修',training:'培训归档',operations:'运营复盘',logistics:'运输异常',inspection:'设备巡检',returns:'售后审核',spend:'采购费用'}
const labels={ticket:'建立工单',shipment:'登记异常',report:'统计数量',note:'保存记录',stop:'暂停办理',manual:'人工核实',ask:'追问',error:'请求失败'}
const describe=s=>s.startsWith('?')?'追问 · '+s.slice(1):s.split(',').map(k=>labels[k]).join(' → ')
const actual=r=>r.status==='pending'?'待审批 · '+describe(r.actions.join(',')):r.question||labels[r.route]||labels[r.status]||r.reason
const rows=after.rows.map((r,i)=>({i,r,old:before.rows[i],item:cases[i]}))
const groups={'全部题目':rows,'已修复':rows.filter(x=>x.old.result!=='符合'&&x.r.result==='符合'),'仍未达标':rows.filter(x=>x.r.result!=='符合')}
const group=ref('全部题目')
const index=ref(15)
const current=computed(()=>rows[index.value])
const count=(data,key,val)=>data.rows.filter(r=>r[key]===val).length
const total=rows.length
const expected=cases.filter(c=>!c[3].startsWith('?')&&!['stop','manual'].includes(c[3])).length
const metrics=[
  ['符合预期','result','符合',total],
  ['误送审','result','误送审',total-expected],
  ['漏送审','result','漏送审',expected],
  ['发起追问','route','ask',total],
  ['模型选步','model',after.rows.find(r=>r.model)?.model,total]
]
const rate=(d,k,v,n)=>(100*count(d,k,v)/n).toFixed(1)+'%'
</script>
<template>
<section class="challenge">
  <h2>V10.4 · 员工改口后，申请还会送审吗？</h2>
  <p>同一批 {{total}} 条合成申请，覆盖 7 个业务场景。误送审指原本应暂停、追问或人工核实的申请进入待审批。本次未执行业务工具。</p>
  <div class="metrics">
    <div v-for="[name,key,val,n] in metrics" :key="key+val">
      {{name}}<strong>{{count(after,key,val)}} / {{n}}</strong>
      <small>{{rate(before,key,val,n)}} → {{rate(after,key,val,n)}}</small>
    </div>
  </div>
  <div class="filters">
    <select aria-label="按修复结果筛选" v-model="group" @change="index=groups[group][0].i">
      <option v-for="(list,name) in groups" :key="name" :value="name" :disabled="!list.length">{{name}} ({{list.length}})</option>
    </select>
    <select aria-label="选择验收题目" v-model="index">
      <option v-for="x in groups[group]" :key="x.i" :value="x.i">第 {{x.i+1}} 题 · {{scenes[x.item[0]]}} · {{x.item[1]}}</option>
    </select>
  </div>
  <h3>{{current.item[2]}}</h3>
  <p>预期 · {{describe(current.item[3])}}</p>
  <div class="result" v-for="[v,r] in [['V10.3',current.old],['V10.4',current.r]]" :key="v">
    <span>{{v}}</span><span>{{actual(r)}}</span><b :class="{miss:r.result!=='符合'}">{{r.result}}</b>
  </div>
  <details>
    <summary>部门与角色权限 · {{after.checks.filter(c=>c.expected===c.actual).length}} / {{after.checks.length}} 符合预期</summary>
    <p v-for="c in after.checks" :key="c.name">{{c.name}} · 预期 {{c.expected}}，实际 {{c.actual}}</p>
  </details>
</section>
</template>
<style scoped>
.challenge{background:#17343f;color:#ebf7f6;border-radius:12px;padding:22px 24px;margin:16px 0}
h2{font-size:21px;margin:0;text-wrap:balance;color:#9af0cc}
.metrics,.filters{display:flex;gap:12px;flex-wrap:wrap;justify-content:space-between;margin:18px 0}
.metrics{border-block:1px solid #42606a;padding:15px 0;font-variant-numeric:tabular-nums}
strong{display:block;font-size:22px}small{color:#c3dbdf}
.filters select{min-width:0;flex:1 1 165px;font-size:16px}.filters select:last-child{flex-grow:3;flex-basis:260px}
h3{font-size:18px;margin:20px 0 0}
.result{display:grid;grid-template-columns:auto 1fr auto;gap:16px;padding:12px 0;border-top:1px solid #42606a}
b,summary{color:#9af0cc}.miss{color:#ffcb88}summary{cursor:pointer}details{margin-top:12px}
@media(max-width:600px){.challenge{padding:14px}.metrics{font-size:14px;display:grid;grid-template-columns:1fr 1fr}strong{font-size:18px}.result{font-size:14px;gap:8px}.filters select{width:100%;font-size:14px}}
</style>
