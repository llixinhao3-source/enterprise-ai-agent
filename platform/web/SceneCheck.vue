<script setup>
import {computed,ref} from 'vue'
import data from '../../experiments/scenes/results.json'
import fixed from '../../business/plan_cases.json'
import previous from '../../experiments/routing/cases.json'
import added from '../../experiments/regression/holdout.json'
defineProps(['scenes'])
const chosen=ref('training')
const record=computed(()=>data.scenes[chosen.value])
const questions=computed(()=>[...fixed,...previous,...added].filter(r=>r[0]===chosen.value))
const count=Object.values(data.scenes).filter(r=>!r.reasons.length).length
const steps=['影子对照','临时发布','回滚后']
const phase=ref(0)
const sample=computed(()=>record.value.lifecycle?.[phase.value])
function download(){
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}))
  a.download='scenes.json'
  a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
</script>
<template>
<details class="scenecheck">
  <summary>分场景发布验收 · V9.4</summary>
  <h2>运输异常通过验收，培训归档保留原版</h2>
  <p>4 个场景中有 {{count}} 个通过。每个场景单独验收，候选版须全部答对，且 P95 耗时不超过 15 秒。</p>
  <div class="matrix">
    <div class="row labels"><span>业务场景</span><span>现行 v1</span><span>候选 v3</span><span>结论</span></div>
    <button v-for="(r,key) in data.scenes" :key="key" class="row" :aria-pressed="key===chosen" @click="chosen=key;phase=0">
      <b>{{scenes[key]}}</b>
      <span v-for="item in r.results" :key="item.prompt">{{item.correct}} / {{r.size}}</span>
      <b :class="{warn:r.reasons.length}">{{r.reasons.length?'暂缓':'通过'}}　›</b>
    </button>
  </div>
  <section aria-live="polite">
    <h3>{{scenes[chosen]}} · {{record.reasons.join('，')||'发布与回滚实测'}}</h3>
    <p>候选版 P95 为 {{(record.results[1].p95_ms/1000).toFixed(2)}} 秒。常规路由调用 {{record.results[1].routes.a||0}} 次，复杂路由调用 {{record.results[1].routes.b||0}} 次。</p>
    <template v-if="sample">
      <div class="phases">
        <button v-for="(step,i) in steps" :key="step" :aria-pressed="phase===i" @click="phase=i">{{step}}</button>
      </div>
      <p>同一笔请求 · {{previous.find(r=>r[0]===chosen&&r[2]?.length>1)[1]}}</p>
      <strong>采用 {{sample.prompt}} · {{sample.model}} · {{sample.choice}}</strong>
      <p>在临时部门中完成，已回滚。切换阶段仅回放记录。</p>
    </template>
    <template v-else>
      <div class="miss" v-for="m in record.results[1].misses" :key="m.number">
        <b>{{questions[m.number-1][1]}}</b>
        <p>预期{{m.expected}}　候选{{m.actual}}</p>
      </div>
      <p class="warn">发布请求已被拒绝，保留 v1。</p>
    </template>
  </section>
  <p>本机双模型 · 54 道模拟业务题，每题对照两次。包含历史错题，仅用于回归验收。</p>
  <button class="link" @click="download">下载四个场景的验收记录 ↓</button>
</details>
</template>
<style scoped>
.scenecheck{padding:20px 24px;background:#17343f;border:0;border-radius:12px;margin:14px 0;font-variant-numeric:tabular-nums}
summary{color:#9af0cc;font-size:19px;font-weight:650}
h2{font-size:23px;line-height:1.4;margin:18px 0 8px;text-wrap:balance}
h3{font-size:18px;margin:18px 0 8px}
p{color:#c2dce0;line-height:1.6;margin:8px 0}
.matrix{margin:14px 0}
.row{display:grid;grid-template-columns:1.4fr 1fr 1fr .9fr;align-items:center;gap:8px;padding:12px 16px;width:100%;text-align:left}
.row>:last-child{text-align:right}
.labels{color:#bed8dc;font-size:14px}
button.row{border:0;border-top:1px solid #41616b;border-radius:0;background:transparent;color:#f3fafb;font-size:16px}
button.row:hover{background:#234652}
button.row[aria-pressed=true]{background:#204e4b;box-shadow:inset 3px 0 #9af0cc}
.row b:last-child,strong{color:#9af0cc}
.row b.warn,.warn{color:#ffcf90}
.miss{padding:12px 0;border-top:1px solid #41616b;line-height:1.55}
.miss p{margin:3px 0 0}
section{padding-bottom:8px;border-bottom:1px solid #41616b}
.phases{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0}
.phases button[aria-pressed=true]{color:#9af0cc;border-color:#9af0cc;background:#204e4b}
@media(max-width:640px){.scenecheck{padding:14px}.row,button.row{font-size:14px;gap:4px;padding:12px 7px;grid-template-columns:1.3fr 1fr 1fr .85fr}.row b:last-child{white-space:nowrap}h2{font-size:18px}h3{font-size:16px}.phases button{padding:8px;font-size:14px}}
</style>
