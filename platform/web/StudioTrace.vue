<script setup>
import {computed,ref,watch} from 'vue'
const props=defineProps({rows:Array,offline:Boolean})
defineEmits(['refresh'])
const query=ref(''), chosen=ref(''), alertsOnly=ref(false), cursor=ref(null)
const alarms=computed(()=>props.rows.filter(r=>r.alert))
const matches=computed(()=>{
  const term=query.value.trim().toLowerCase()
  return [...(alertsOnly.value?alarms.value:props.rows)]
    .filter(r=>[r.id,r.title,'#'+r.job,r.state,...r.calls].some(x=>x.toLowerCase().includes(term)))
    .sort((a,b)=>Number(!!b.alert)-Number(!!a.alert))
})
const row=computed(()=>matches.value.find(r=>r.id===chosen.value)||matches.value[0])
const steps=computed(()=>row.value?.timeline||[])
watch(()=>row.value?.id,()=>{cursor.value=null})
const duration=s=>s==null?'未知':s===0?'不足 1 秒':s<60?s+' 秒':s<3600?Math.floor(s/60)+' 分钟':(s/3600).toFixed(1)+' 小时'
</script>
<template>
<details class="studioTrace">
  <summary><b>任务诊断</b>　<span :class="{warn:alarms.length}">{{alarms.length}} 条告警</span></summary>
  <div class="traceBar">
    <input v-model="query" aria-label="查找申请或追踪编号" placeholder="申请名称、单号或 Trace ID">
    <button type="button" :aria-pressed="alertsOnly" @click="alertsOnly=!alertsOnly">只看告警</button>
    <button v-if="!offline" type="button" @click="$emit('refresh')">刷新诊断</button>
  </div>
  <small>{{offline?'合成申请回放 · 模型用量及单价为示例':'当前部门最多 100 条申请，待审批优先 · 刷新后更新'}} · 匹配 {{matches.length}} 条</small>
  <p v-if="!row" role="status">{{rows.length?'没有符合筛选条件的申请。':'提交申请后即可查看执行记录。'}}</p>
  <div v-else class="traceBody">
    <div class="caseList" aria-label="申请记录">
      <button v-for="r in matches" :key="r.id" :aria-pressed="r.id===row.id" @click="chosen=r.id">
        <b>#{{r.job}}　{{r.title}}</b>
        <span :class="{warn:r.alert}">{{r.state}}</span>
      </button>
    </div>
    <article>
      <header><b>#{{row.job}} {{row.title}}</b><strong :class="{warn:row.alert}">{{row.state}}</strong></header>
      <p v-if="row.hint" class="remedy">{{row.hint}}</p>
      <div class="usage">
        <span>审批等待 <b>{{duration(row.wait)}}</b></span>
        <template v-if="row.usage.enabled">
          <span>输入 / 输出 Token <b>{{row.usage.input??'未知'}} / {{row.usage.output??'未知'}}</b></span>
          <span>预审估算 <b>{{row.usage.cny==null?'未知':'¥'+row.usage.cny}}</b></span>
        </template>
        <span v-else>未启用模型预审</span>
      </div>
      <div class="traceBar">
        <b>执行记录</b>
        <button @click="cursor=cursor===null?1:null">{{cursor===null?'逐步回放':'查看全部'}}</button>
        <button v-if="cursor!==null" :disabled="cursor>=steps.length" @click="cursor++">下一步</button>
      </div>
      <ol aria-live="polite">
        <li v-for="(step,i) in steps.slice(0,cursor??steps.length)" :key="i">
          <span>{{step.label}}</span><b v-if="step.ms!=null">{{step.ms}} ms</b>
          <time v-if="step.at">{{step.at}} UTC</time>
        </li>
      </ol>
      <div class="traceId">Trace ID　{{row.id}}</div>
      <div v-for="id in row.calls" :key="id" class="traceId">模型调用　{{id}}</div>
    </article>
  </div>
</details>
</template>
<style scoped>
.studioTrace{padding:16px 0;border-top:1px solid #52707b;overflow-wrap:anywhere}
summary{font-size:18px}
.traceBar,.usage,header,li{display:flex;align-items:center;gap:8px 14px;flex-wrap:wrap}
.traceBar{margin:16px 0 10px}
input::placeholder{color:#b6cfd7}
input{min-width:0;flex:1 1 220px}
button,input{min-height:44px}
.traceBody{display:grid;grid-template-columns:minmax(185px,28%) minmax(0,1fr);gap:20px;margin-top:18px}
.caseList{max-height:460px;overflow:auto}
.caseList button{display:grid;width:100%;text-align:left;gap:5px;margin:0 0 8px;padding:12px;white-space:normal}
button[aria-pressed=true]{background:#163f42;color:#e8fff6;border-color:#9af0cc;box-shadow:inset 3px 0 #9af0cc}
article{min-width:0;padding:18px;background:#10232b;border-radius:8px}
header{font-size:18px;justify-content:space-between}
strong,.caseList span,.usage b{color:#9af0cc}
.warn,.caseList .warn{color:#ffd488}
.remedy{border-left:3px solid #ffd488;padding:6px 12px;line-height:1.6}
.usage{margin-top:12px;font-size:14px;color:#bfd6dd}
ol{list-style:none;margin:0 0 12px;padding:0}
li{padding:10px 0;border-bottom:1px solid #31515b;font-size:15px}
li:before{content:'';width:7px;height:7px;background:#9af0cc;border-radius:50%}
time{margin-left:auto}
time,.traceId{font-size:13px;color:#b6cfd7;font-variant-numeric:tabular-nums}
.traceId{user-select:all}
@media(max-width:760px){.traceBody{display:block}.caseList{max-height:184px;margin-bottom:12px}.caseList button{display:flex;flex-wrap:wrap;justify-content:space-between;font-size:14px}.traceBar input{flex-basis:100%}article{padding:12px}time{width:100%;margin-left:20px}.traceBar button{padding:8px;font-size:14px}}
</style>
