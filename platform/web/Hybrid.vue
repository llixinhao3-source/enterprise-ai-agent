<script setup>
import {computed,ref} from 'vue'
import data from '../../experiments/hybrid/results.json'
import previous from '../../experiments/scheduling/results.json'
const index=ref(25)
const row=computed(()=>data.rows[index.value])
const routes={rules:'规则拟单',model:'模型辅助',stop:'暂停办理',ask:'补充信息'}
const scenes={support:'报修',training:'培训',operations:'复盘',logistics:'运输',inspection:'巡检',returns:'售后',spend:'采购'}
const actions={note:'保存记录',ticket:'建立工单',report:'统计数量',shipment:'登记异常'}
const old=computed(()=>previous.selective.rows[index.value])
const groups=['original','new'].map(k=>data.rows.filter(r=>r.group===k))
</script>
<template>
<section class="hybrid">
  <h2>V10.3 · 这张单还缺什么？</h2>
  <p>先检查办理意图和必填项。明确的申请由规则拟单，遇到需要辨别的表述再调用模型。所有拟单仍需审批。</p>
  <div class="scores">
    <div v-for="(g,i) in groups" :key="i">{{i?'新增跨行业题':'原题复测'}}<strong>{{g.filter(r=>r.correct).length}} / {{g.length}}</strong></div>
    <div>模型选步<strong>{{data.rows.filter(r=>r.selection).length}} 次</strong></div>
  </div>
  <select v-model="index" aria-label="选择业务回放">
    <option v-for="(r,i) in data.rows" :value="i" :key="i">第 {{i+1}} 题 · {{scenes[r.scene]}} · {{routes[r.route]}}</option>
  </select>
  <h3>{{row.text}}</h3>
  <p class="answer">{{row.question || (row.actions.length ? row.actions.map(a=>actions[a]).join(' → ')+' · 待审批' : row.reason)}}</p>
  <p v-if="row.actions.length">{{row.reason}} · {{row.correct?'步骤符合预期':'步骤未达预期'}}</p>
  <p v-if="old">V10.2 同题 · {{old.reason || '待审批'}}</p>
  <small>本地合成样本回放。新增题包括 3 次送审、6 次追问、3 次暂停。结果仅覆盖当前样本。</small>
</section>
</template>
<style scoped>
.hybrid{background:#17343f;color:#ebf7f6;border-radius:12px;padding:22px 24px;margin:16px 0}
h2{font-size:21px;text-wrap:balance;margin:0;color:#9af0cc}
.scores{display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px;border-block:1px solid #42606a;padding:14px 0;margin:18px 0}
strong{display:block;font-size:24px;font-variant-numeric:tabular-nums}
select{width:100%;min-width:0;font-size:16px}h3{font-size:18px;margin:20px 0 0}
.answer{color:#9af0cc;font-size:18px;font-weight:650}
small{display:block;color:#c3dbdf;line-height:1.65;border-top:1px solid #42606a;padding-top:12px}
@media(max-width:600px){.hybrid{padding:14px}.scores{font-size:13px}strong{font-size:19px}}
</style>
