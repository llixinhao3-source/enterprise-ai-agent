<script setup>
import {computed,ref} from 'vue'
import data from '../../experiments/inference/results.json'
import cases from '../../experiments/routing/cases.json'
import drill from '../../experiments/inference/failover.json'
const selected=ref(2)
const run=computed(()=>data.runs[selected.value])
const stats=computed(()=>run.value.summary)
const misses=computed(()=>run.value.rows.filter(row=>!row.correct))
const names={ticket:'开工单',note:'存纪要',report:'统计',shipment:'登记运输异常'}
const steps=list=>list?.map(k=>names[k]||k).join(' → ')||'暂缓'
const title=r=>({a:'固定 A',b:'固定 B',adaptive:'分流'})[r.mode]+' · '+r.workers+' 并发'
function save(){
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([JSON.stringify({cases,...data,drill},null,2)],{type:'application/json'}))
  a.download='inference.json'
  a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
</script>
<template>
<details class="inference">
  <summary>模型分流验收 · 本机实测</summary>
  <h2>同样 16 道题，分流比固定 A 多送对 1 单</h2>
  <p>第 9 题要求保存纪要并统计总数。固定 A 暂缓了请求，分流后 B 提交了完整计划。仍有 4 单被误拦，建议保留人工复核。</p>
  <div class="grid">
    <button v-for="(r,i) in data.runs" :key="i" :aria-pressed="i===selected" @click="selected=i">
      {{title(r)}}<strong>{{r.summary.correct}} / 16</strong>
      {{r.summary.errors}} 次失败 · {{r.summary.seconds.toFixed(2)}} 秒
    </button>
  </div>
  <div aria-live="polite">
    <h3>{{title(run)}} · 明细</h3>
    <div class="metrics">
      <span>正例送对 <b>{{stats.positive}} / 12</b></span>
      <span>规则拦截 <b>{{stats.negative}} / 4</b></span>
      <span>P95 延迟 <b>{{(stats.latency.p95_ms/1000).toFixed(2)}} 秒</b></span>
      <span>输入 / 输出 <b>{{stats.input}} / {{stats.output}}</b></span>
    </div>
    <p>按示例单价估算 ¥{{stats.known_cny}}，另有 {{stats.unknown}} 单费用未知。每组仅跑一轮，加载模型可能影响耗时。</p>
    <div v-for="r in misses" :key="r.case" class="miss">
      <b>第 {{r.case}} 题</b><span>{{cases[r.case-1][1]}}</span>
      <span>预期{{steps(r.expected)}}</span><strong>{{r.error?'请求失败 · 409':r.route.alias.toUpperCase()+' · '+steps(r.actual)}}</strong>
    </div>
  </div>
  <p>A 为 Qwen2.5 3B，B 为 Qwen2.5-VL 3B，仅输入文字。负例在调用模型前拦截。全部为模拟业务，未执行工具。</p>
  <details>
    <summary>限流后切换模型，同一笔报修会怎样？</summary>
    <p>独立演练将每条路由限制为每分钟 1 次，连续提交三次投影仪报修。</p>
    <ol>
      <li>首选模型不存在，返回 {{drill.jobs[0].usage[0].refused[0].status}}。路由 A 备用模型接手，送审。</li>
      <li>A 已达上限，转给 B。B 暂缓了同一请求，需人工核对。</li>
      <li>两条路由都达到上限，返回 HTTP {{drill.third_status}}，未生成新任务。</li>
    </ol>
  </details>
  <button class="link" @click="save">下载题目与逐次结果 ↓</button>
</details>
</template>
<style scoped>
.inference{padding:20px 24px;background:#17343f;border:0;border-radius:12px;margin:14px 0;font-variant-numeric:tabular-nums}
summary{color:#9af0cc;font-weight:650;font-size:19px}
details details summary{font-size:16px}
h2{margin:18px 0 8px;font-size:23px;text-wrap:balance}
p,ol{line-height:1.65;color:#c2dce0}
.grid,.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}
.grid button{text-align:left;padding:14px;background:#102a35;color:#c2dce0;border:1px solid #41616b;font-size:14px}
.grid button[aria-pressed=true]{background:#204e4b;border-color:#9af0cc;color:#afffdf}
.grid strong,.metrics b{display:block;color:white;font-size:22px;margin:5px 0}
.metrics{color:#c2dce0;font-size:14px}
.metrics b{font-size:17px}
.miss{display:grid;grid-template-columns:5em 2fr 1.3fr 10em;gap:6px;border-top:1px solid #385965;padding:10px 0;font-size:15px}
.miss strong{color:#ffcf90;text-align:right}
.link{margin-top:12px}
@media(max-width:820px){.inference{padding:14px}.grid,.metrics{grid-template-columns:repeat(2,1fr)}.grid button{padding:9px;font-size:13px}.miss{grid-template-columns:auto 1fr;font-size:14px}.miss span:nth-child(3){grid-column:1/-1}.miss strong{grid-column:1/-1;text-align:left}h2{font-size:18px}}
</style>
