<script setup>
import {computed,ref} from 'vue'
import source from '../../experiments/reliability/results.json'
const round=ref(0)
const all=source.runs
const selected=computed(()=>all.filter(r=>!round.value||r.round===round.value))
const levels=[...new Set(all.map(r=>r.workers))].sort((a,b)=>a-b)
const rounds=[...new Set(all.map(r=>r.round))]
function median(rows,read){
  const ns=rows.map(read).sort((a,b)=>a-b)
  return (ns[Math.floor(ns.length/2)]+ns[Math.floor((ns.length-1)/2)])/2
}
const rows=computed(()=>levels.map(n=>{
  const tests=selected.value.filter(r=>r.workers===n)
  return {n,throughput:median(tests,r=>r.jobs_per_second),tail:median(tests,r=>r.ingress.p95_ms),
    startup:median(tests,r=>r.startup_ms),restart:median(tests,r=>r.restart_ms),
    recovery:median(tests,r=>r.recovery.reclaim_ms)}
}))
const sum=read=>selected.value.reduce((total,r)=>total+read(r),0)
const maxRate=Math.max(...all.map(r=>r.jobs_per_second))
const maxTail=Math.max(...all.map(r=>r.ingress.p95_ms))
function download(){
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([JSON.stringify(source,null,2)],{type:'application/json'}))
  a.download='reliability.json'
  a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
</script>
<template>
<details class="bench">
  <summary>工程验收 · 并发与故障恢复</summary>
  <div class="line controls">
    <small>本机实测 · {{source.arch}} · Python {{source.python}} · SQLite {{source.sqlite}} · 关闭模型</small>
    <div class="tabs" role="group" aria-label="测试轮次">
      <button v-for="n in [0,...rounds]" :key="n" :aria-pressed="round===n" @click="round=n">{{n?'第 '+n+' 轮':'全部'}}</button>
    </div>
  </div>
  <div aria-live="polite">
    <h2>{{sum(r=>r.ingress.requests)}} 次请求，生成 {{sum(r=>r.ready)}} 张待审批任务</h2>
    <p>重复提交 {{sum(r=>r.duplicates)}} 次 · 规划重试 {{sum(r=>r.retries)}} 次 · 审批前写入 {{sum(r=>r.preapproval_writes)}} 张工单</p>
    <div class="charts">
      <div v-for="metric in ['throughput','tail']" :key="metric">
        <h3>{{metric==='throughput'?'规划吞吐量 · 任务/秒':'HTTP 入队 P95 · 毫秒'}}</h3>
        <div class="bar" v-for="r in rows" :key="r.n">
          <span>{{r.n}} 并发</span>
          <progress :aria-label="r.n+' 并发 '+(metric==='tail'?'入队延迟':'规划吞吐')" :class="{tail:metric==='tail'}" :value="r[metric]" :max="metric==='throughput'?maxRate:maxTail"/>
          <b>{{r[metric].toFixed(2)}}</b>
        </div>
      </div>
    </div>
    <small>{{round?'显示本轮实测值。':'各档显示三轮结果的中位数，P95 先逐轮计算。'}}先测入队，再测清空队列。两阶段分别使用同档并发数。</small>
    <h3>中断恢复与部门隔离</h3>
    <p>模拟 {{selected.length}} 次任务落库后进程退出，恢复时新增 {{sum(r=>r.recovery.extra_jobs)}} 张任务。跨部门查询拦截 {{sum(r=>Number(r.isolation.denied_cross_department))}} 次，重复审批拦截 {{sum(r=>r.isolation.duplicate_votes_rejected)}} 次。</p>
    <table>
      <thead><tr><th>并发</th><th>首次启动</th><th>重启</th><th>重新认领</th></tr></thead>
      <tbody><tr v-for="r in rows" :key="r.n"><td>{{r.n}}</td><td>{{r.startup.toFixed(2)}}</td><td>{{r.restart.toFixed(2)}}</td><td>{{r.recovery.toFixed(2)}}</td></tr></tbody>
    </table>
    <p>单位为毫秒。启动计时到首次通过鉴权并读取模板。重新认领从人为设置租约过期后开始，不含实际等待租约的时间。</p>
  </div>
  <div class="line">
    <small>合成请求，仅验证本机队列与审批流程。未测生产容量、模型推理或容器部署耗时。</small>
    <button class="link" @click="download">下载全部原始记录</button>
  </div>
</details>
</template>
<style scoped>
.bench{padding:20px 24px;background:#17343f;border:0;border-radius:12px;margin:14px 0}
summary{font-size:19px;color:#9af0cc;font-weight:650}
.controls{margin:16px 0}
.tabs{display:flex;gap:5px;flex-wrap:wrap}
.tabs button{padding:6px 12px;font-size:14px}
.tabs [aria-pressed=true]{color:#afffdf;border-color:#91eac9;background:#1c4948}
.charts{display:grid;grid-template-columns:1fr 1fr;gap:38px;border-block:1px solid #385965;padding:12px 0;margin:15px 0}
h3{margin:16px 0 10px}
.charts h3{margin-top:0}
.bar{grid-template-columns:4em minmax(0,1fr) 4em}
.bar b{text-align:right}
.tail{accent-color:#95c5ff}
table{border-collapse:collapse;width:100%}
th,td{text-align:right;border-bottom:1px solid #385965;padding:7px 0}
th{color:#c2dce0;font-size:14px}
th:first-child,td:first-child{text-align:left}
@media(max-width:740px){.bench h2{text-wrap:balance;font-size:18px}.bench{padding:14px}.charts{grid-template-columns:1fr;gap:14px}.tabs button{padding:5px 8px}td{font-size:14px}}
</style>
