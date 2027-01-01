<script setup>
import {computed,ref} from 'vue'
import {metrics,calculate,money,note,report,valid} from './impact.mjs'
const props=defineProps(['api','busy','run','sample'])
const data=ref(props.sample),period=ref(props.sample?.period||''),index=ref(0)
const rate=ref(''),fees=ref([])
function reset(){
  rate.value=props.sample?60:''
  fees.value=props.sample?[[160,80],[160,40]]:[['',''],['','']]
}
reset()
const dept=computed(()=>data.value?.departments[index.value])
const columns=computed(()=>dept.value.months.map((m,i)=>metrics(m,rate.value,...fees.value[i])))
const amounts=computed(()=>dept.value.months.map((m,i)=>calculate(m,rate.value,...fees.value[i])))
const delta=computed(()=>amounts.value.some(x=>x.net===null)?null:amounts.value[1].net-amounts.value[0].net)
const ready=computed(()=>[rate.value,...fees.value.flat()].every(valid))
async function load(){
  const result=await props.api('/operations/impact'+(period.value?'?period='+period.value:''))
  data.value=result;period.value=result.period;index.value=0;reset()
}
function download(){
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([report(dept.value,rate.value,fees.value,!!props.sample)],{type:'text/plain;charset=utf-8'}))
  a.download='impact-'+data.value.period+'.txt';a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
</script>
<template>
<details class="impact" :open="!!sample" @toggle="e=>{if(e.target.open&&!data&&!busy)run(load)}">
  <summary>V10.7 · 部门 AI 投入与收益</summary>
  <form v-if="!sample" @submit.prevent="run(load)">
    <input type="month" v-model="period" aria-label="报告月份" min="2000-01" max="2099-12" required>
    <button :disabled="busy">加载月报</button>
  </form>
  <template v-if="data">
    <p>{{sample?'合成示例 · 金额均为可调整的假设':'按部门授权查看 · 参数只在本地使用'}}。切换部门会重置估算参数。</p>
    <div class="tabs">
      <button v-for="(d,i) in data.departments" :key="d.department" :aria-pressed="i===index" @click="()=>{if(i!==index){index=i;reset()}}">{{d.department}}</button>
    </div>
    <p v-if="dept.unavailable">该部门数据暂不可用。</p>
    <template v-else>
      <div class="headline">
        <div>{{data.period}} 估算净收益<strong>{{money(amounts[1].net)}}</strong></div>
        <div>较上月变化<strong>{{money(delta)}}</strong></div>
        <div>本月估算 ROI<strong>{{columns[1].at(-1)[1]}}</strong></div>
      </div>
      <p class="reason" v-if="!ready">请填写非负工时单价和两个月的费用。无费用时填 0。</p>
      <p v-else-if="delta===null" class="reason">缺少配对工时或模型计价，暂停对应月份的收益估算。</p>
      <p v-else-if="amounts[1].net<0" class="reason">当月估算净收益为负，请检查辅助工时和额外返工费。</p>
      <label>工时单价（元/小时）<input type="number" min="0" step="any" v-model.number="rate"></label>
      <div class="row"><span>成本假设（元）</span><b v-for="m in dept.months" :key="m.period">{{m.period}}</b></div>
      <div class="row" v-for="(title,k) in ['其他投入','额外返工费']" :key="title">
        <span>{{title}}</span><input v-for="(m,i) in dept.months" :key="m.period" :aria-label="m.period+title" type="number" step="any" min="0" v-model.number="fees[i][k]">
      </div>
      <div class="row" v-for="([title,value],j) in columns[0]" :key="title"><span>{{title}}</span><span>{{value}}</span><b>{{columns[1][j][1]}}</b></div>
      <small>{{note}}</small>
      <button class="primary" :disabled="!ready" @click="download">下载管理月报</button>
    </template>
  </template>
</details>
</template>
<style scoped>
.impact{background:#17343f;padding:22px 24px;border-radius:12px;color:#ebf7f6;margin:18px 0}
summary{color:#9af0cc;font-size:21px;cursor:pointer;font-weight:650}
.tabs,form,.headline,label{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:16px 0}
.tabs button{background:#244854;color:#ebf7f6;overflow-wrap:anywhere;max-width:100%}
.tabs button[aria-pressed=true]{background:#9af0cc;color:#12313a}
.headline{justify-content:space-between;padding-block:16px;border-block:1px solid #42606a}
strong{display:block;font-size:25px;color:#9af0cc}.reason{color:#ffcb88}
.row{display:grid;grid-template-columns:1.3fr 1fr 1fr;gap:8px;border-top:1px solid #42606a;padding:10px 0;align-items:center;overflow-wrap:anywhere}
.row>:not(:first-child){text-align:right}.row input{width:100%}
input{min-width:0;max-width:100%;width:145px}small{display:block;color:#c3dbdf;line-height:1.7;margin:14px 0}
.impact{font-variant-numeric:tabular-nums}
@media(max-width:650px){.impact{padding:14px}.row{font-size:13px;gap:4px}.row input{padding:6px 3px}.headline{font-size:14px}strong{font-size:19px}.tabs button{padding:9px}.tabs{gap:5px}}
</style>
