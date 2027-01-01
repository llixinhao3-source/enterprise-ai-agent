<script setup>
import {computed,ref} from 'vue'
import profiles from '../../business/industries.json'
import records from '../../experiments/industries/workflows.json'
const scene=ref('inspection'),field=ref('request')
const current=computed(()=>profiles[scene.value])
const test=computed(()=>records[scene.value].tests.find(t=>t.field===field.value))
const labels={request:'标准申请',missing:'缺少资料',blocked:'越权请求'}
</script>
<template>
<div class="cases">
  <div class="choices">
    <button v-for="(p,k) in profiles" :key="k" :aria-pressed="scene===k" @click="scene=k"><small>{{p.industry}} · {{p.approvals}} 人审批</small><b>{{p.title}}</b></button>
  </div>
  <div class="trials"><button v-for="(title,k) in labels" :key="k" :aria-pressed="field===k" @click="field=k">{{title}}</button></div>
  <div class="outcome" aria-live="polite">
    <small>{{current.owner}} · {{records[scene].citation}}</small>
    <h3>{{current[field]}}</h3>
    <strong :class="{gold:test.state!=='ready'}">{{({ready:'可提交',ask:'待补充',stop:'已暂停'})[test.state]}}</strong>　{{test.message||current.goal}}
    <p>制度依据 · {{current.source[1]}}</p>
  </div>
</div>
</template>
<style scoped>
.choices,.trials{display:flex;gap:10px;margin:16px 0;flex-wrap:wrap}
.choices button{flex:1;text-align:left}.choices small{display:block}
button[aria-pressed=true]{background:#21494b;border-color:#9af0cc;color:#9af0cc}
.outcome{background:#17343f;border-radius:10px;padding:20px}
h3{font-size:20px;margin:12px 0}
@media(max-width:690px){.choices{display:grid;gap:5px}.choices button{display:flex;align-items:center;justify-content:space-between;font-size:14px}.trials{gap:5px}.trials button{padding:5px;font-size:14px;min-height:44px;flex:1}.outcome{padding:14px}}
</style>
