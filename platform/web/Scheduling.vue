<script setup>
import {ref,computed} from 'vue'
import prior from '../../experiments/collaboration/results.json'
import data from '../../experiments/scheduling/results.json'
const run=data.selective
const index=ref(run.rows.findIndex(r=>r.schedule?.state==='timeout'))
const row=computed(()=>run.rows[index.value])
const state={held:'暂停',pending:'待审批',error:'请求失败'}
const route={timeout:'核对超时',blocked:'核对模型冷却中',skipped:'常规单步，跳过复核'}
const duration=r=>(r.ms/1000).toFixed(2)+' 秒'
</script>
<template>
<section class="scheduler">
  <h2>V10.2 · 何时需要二次核对？</h2>
  <p>16 次请求均有回执。3 张常规单进入人工审批，1 张核对超时，随后 3 张在冷却期暂停。其余 9 张在核对前暂停。</p>
  <div class="scores">
    <div v-for="[label,result] in [['单模型',prior.single],['全量核对',prior.paired],['按需核对',run]]" :key="label">
      {{label}}<strong>{{result.correct}} / 16</strong>{{result.errors}} 次请求失败
    </div>
  </div>
  <p>同一题集分次运行，按预期送审或暂停才计分。按需组未取得有效的第二模型结论，仍推荐单模型。</p>
  <select aria-label="逐题查看按需核对结果" v-model="index">
    <option v-for="(r,i) in run.rows" :key="r.case" :value="i">第 {{r.case}} 题 · {{route[r.schedule?.state] || '核对前暂停'}}</option>
  </select>
  <h3>{{prior.cases[index][1]}}</h3>
  <p>{{row.schedule?.reasons?.join('、')}}{{row.schedule?.reasons?.length?' · ':''}}{{row.reason || '规则审计已通过，仍需人工审批。'}}</p>
  <div class="receipt" v-for="[label,item] in [['全量核对',prior.paired.rows[index]],['按需核对',row]]" :key="label">
    <span>{{label}} · {{state[item.status]}}</span><span>{{duration(item)}} · {{item.correct?'符合预期':'未达预期'}}</span>
  </div>
</section>
</template>
<style scoped>
.scheduler{background:#17343f;padding:22px 24px;border-radius:12px;margin:16px 0;color:#ebf7f6}
h2{text-wrap:balance;font-size:21px;margin:0;color:#9af0cc}h3{font-size:18px;margin:20px 0 0}
.scores,.receipt{display:flex;flex-wrap:wrap;gap:8px;justify-content:space-between;font-variant-numeric:tabular-nums}
.scores{padding:14px 0;border-block:1px solid #42606a;color:#c3dbdf;font-size:14px}
strong{display:block;font-size:23px;color:white}.scores div:last-child strong{color:#9af0cc}
.receipt{border-top:1px solid #42606a;padding:10px 0;font-size:15px}
select{width:100%;min-width:0;font-size:16px}
@media(max-width:600px){.scheduler{padding:14px}.scores{font-size:12px}strong{font-size:18px}.receipt{font-size:13px}}
</style>
