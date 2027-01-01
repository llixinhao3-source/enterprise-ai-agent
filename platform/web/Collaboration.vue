<script setup>
import {computed,ref} from 'vue'
import data from '../../experiments/collaboration/results.json'
const compared=data.paired.rows
const first=compared.findIndex(r=>r.verification && !r.verification.passed)
const index=ref(first>=0?first:Math.max(0,compared.findIndex(r=>r.verification||r.status==='error')))
const current=computed(()=>compared[index.value])
const runs={single:'单模型',paired:'双模型'}
const labels={retriever:'检索制度',planner:'拟定主动作',reviewer:'前置复核',selector:'模型选步',auditor:'规则审计',verifier:'独立模型核对'}
const names={ticket:'建立工单',note:'保存笔记',shipment:'登记运输异常',report:'统计数量'}
const plan=list=>list?.map(a=>names[a]).join(' → ')||'暂停'
function download(){
  const link=document.createElement('a')
  link.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}))
  link.download='collaboration.json'
  link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),1000)
}
</script>
<template>
<details class="paired">
  <summary>V10.1 · 多一次模型核对，能减少误判吗？</summary>
  <p>Qwen2.5 3B 选择步骤，规则审计通过后，双模型组再交给 Qwen2.5-VL 3B 核对文本。核对模型可以暂停计划，没有审批权。</p>
  <div class="comparison">
    <div v-for="(label,key) in runs" :key="key">
      {{label}}　<strong>{{data[key].correct}} / {{data.cases.length}} 正确</strong>
      <p>已计量 {{data[key].calls}} 次 · {{data[key].totals.tokens}} tokens<br>请求耗时中位数 {{(data[key].median_ms/1000).toFixed(2)}} 秒 · 错误 {{data[key].errors}} 次</p>
    </div>
  </div>
  <p class="gold" v-if="!compared.some(r=>r.verification)">本轮没有收到有效的第二模型核对结论。双模型组仅正确暂停了 4 道负例，另有 {{data.paired.unknown_calls}} 笔用量未知。暂不建议启用。</p>
  <label>选择合成测试题
    <select v-model="index"><option v-for="(row,i) of compared" :value="i" :key="i">第 {{i+1}} 题 · {{row.status==='error'?'请求失败':row.verification?'已独立核对':'未进入独立核对'}} · {{row.correct?'正确':'未通过'}}</option></select>
  </label>
  <div aria-live="polite">
    <h3>{{data.cases[index][1]}}</h3>
    <p>预期　{{plan(data.cases[index][2])}}</p>
    <p v-for="(label,key) in runs" :key="key">{{label}}　<b :class="data[key].rows[index].correct?'mint':'gold'">{{data[key].rows[index].status==='error'?'请求失败':plan(data[key].rows[index].actual)}}</b>　{{data[key].rows[index].reason}}</p>
    <div v-for="s in current.stages" :key="s.stage" class="step">
      <span>{{labels[s.stage]}}</span><span>{{s.usage[0]?.model}} {{s.stage==='verifier'?current.verification?.decision:s.stage==='selector'?current.choice:''}}</span>
      <small>{{s.ms}} ms</small>
    </div>
    <p>{{current.stages.length?"以上为双模型组的阶段记录。":"本题未返回任务，缺少阶段记录。"}}服务错误计为未通过，用量未知时不计入已计量次数。仅测试送审计划，未执行工具。</p>
  </div>
  <button class="link" @click="download">下载两组逐题结果 ↓</button>
</details>
</template>
<style scoped>
.paired{background:#17343f;padding:20px 24px;border-radius:12px;margin:16px 0}
summary{font-size:19px;color:#9af0cc;font-weight:650}
.comparison{display:flex;gap:8%;margin-top:20px;flex-wrap:wrap}
h3{margin:20px 0 0}.step{display:grid;grid-template-columns:1fr 2fr auto;border-top:1px solid #42606a;padding:10px 0;gap:12px;overflow-wrap:anywhere}
small{font-variant-numeric:tabular-nums}.link{padding-left:0}
@media(max-width:600px){.paired{padding:14px}.step{font-size:14px;grid-template-columns:1fr auto}.step span:nth-child(2):not(:empty){grid-row:2;grid-column:1/-1;color:#9af0cc}.step small{grid-column:2;grid-row:1}}
</style>
