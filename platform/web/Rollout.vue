<script setup>
import {computed,ref} from 'vue'
const props=defineProps(['data','request','busy'])
const latest=computed(()=>props.data.rollout.history[0])
const active=computed(()=>latest.value?.state==='active')
const stats=computed(()=>props.data.rollout.stats)
const ready=computed(()=>props.data.check&&!props.data.check.stale&&!props.data.check.reasons.length)
const percent=ref(0), labels=ref({})
const state={active:'运行中',stopped:'已停止',reverted:'已自动回退'}
const mode=n=>n?n+'% 员工灰度':'影子对照'
function start(){
  props.request('/rollout',{action:'start',trial:active.value?latest.value.id:null,
    run:props.data.check.id,percent:percent.value},'已开启新批次')
}
function review(row){
  props.request('/verdict',{trial:latest.value.id,sample:row.id,expected:labels.value[row.id]},'复核结果已记录')
}
</script>
<template>
<section class="rollout">
  <div class="line">
    <h3>灰度与影子对照</h3>
    <small v-if="latest">批次 #{{latest.id}} · {{mode(latest.percent)}} · {{state[latest.state]}}</small>
  </div>
  <p v-if="latest?.reason" class="gold" role="alert">{{latest.reason}}，已恢复基线。请重新评测后再试。</p>
  <div v-if="ready" class="controls">
    <select aria-label="新批次范围" v-model="percent" :disabled="busy">
      <option v-for="n in [0,10,25,50]" :key="n" :value="n" :disabled="n>0&&!data.rollout.named">{{mode(n)}}</option>
    </select>
    <button :disabled="busy||active&&latest.percent===percent" @click="start">{{active?'切换批次':'启动对照'}}</button>
    <button v-if="active" :disabled="busy" @click="request('/rollout',{action:'stop',trial:latest.id},'已停止对照')">停止对照</button>
  </div>
  <button v-else-if="active" :disabled="busy" @click="request('/rollout',{action:'stop',trial:latest.id},'已停止对照')">停止对照</button>
  <small v-if="ready">影子模式只采用基线。灰度按员工固定分组。每次对照额外调用一次规划模型，切换批次会重新统计。</small>
  <small v-else-if="!latest">通过下方同题评测后可启动对照。员工灰度需要具名账号。</small>
  <template v-if="stats">
    <p>最近 {{stats.recent.length}} 次对照 · {{stats.differences}} 次分歧 · {{stats.served}} 次采用候选 · {{stats.reviewed}} 次已复核</p>
    <div class="metrics">
      <div v-for="(side,i) in stats.sides" :key="i">
        <small>{{i?'候选':'基线'}} · {{(i?latest.target:latest.base).model}} / {{(i?latest.target:latest.base).prompt}}</small>
        <strong>{{stats.reviewed?side.correct+' / '+stats.reviewed+' 复核正确':'等待复核'}}</strong>
        <small>P95 {{side.p95==null?'—':Math.round(side.p95)+' ms'}} · 已知估算 ¥{{side.known_cny}}<span v-if="side.unknown"> · {{side.unknown}} 次未知</span></small>
      </div>
    </div>
    <div class="sample" v-for="row in stats.recent" :key="row.id">
      <span>{{row.job?'任务 #'+row.job:'未关联任务'}} · {{row.job?(row.served?'采用候选':'采用基线'):'未采用'}}</span>
      <span>基线 {{row.pair[0].choice}} · 候选 {{row.pair[1].choice||'未返回'}}</span>
      <small v-if="row.expected">预期 {{row.expected}}</small>
      <div v-else-if="active&&row.job" class="controls">
        <select v-model="labels[row.id]" aria-label="任务预期动作" :disabled="busy">
          <option disabled :value="undefined">选择预期</option>
          <option v-for="v in data.choices" :key="v">{{v}}</option>
        </select>
        <button :disabled="busy||!labels[row.id]" @click="review(row)">确认复核</button>
      </div>
      <small v-else>未复核</small>
    </div>
    <small v-if="active">请先按编号核对任务原文。复核提交后不可修改，确认误放行将立即停止对照。</small>
    <details>
      <summary>回退条件与最近批次</summary>
      <p>本批最近 {{latest.limits.window}} 次中至少复核 {{latest.limits.min_reviews}} 次，候选正确率落后至少 {{latest.limits.max_drop_points}} 个百分点时回退。候选调用失败、超过 {{latest.limits.max_candidate_ms/1000}} 秒或确认误放行也会回退。</p>
      <p v-for="t in data.rollout.history" :key="t.id">#{{t.id}} · {{t.at}} UTC · {{mode(t.percent)}} · {{t.target.model}} / {{t.target.prompt}} · {{state[t.state]}} {{t.reason}}</p>
    </details>
  </template>
</section>
</template>
<style scoped>
.rollout{border-block:1px solid #42606a;padding:14px 0;margin-bottom:18px}
h3{font-size:17px;margin:4px 0}
.controls,.sample{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.controls{margin:8px 0}
select,.controls{max-width:100%;min-width:0;width:auto}
.metrics{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin-bottom:10px}
.metrics div{background:#102b34;border-radius:9px;padding:14px}
strong{display:block;font-size:20px;margin:6px 0;color:#95c5ff}
.metrics div+div strong{color:#9af0cc}
.gold{color:#ffdb92}
.sample{justify-content:space-between;border-bottom:1px solid #385965;padding:10px 0;font-size:14px}
details{margin-top:14px}
@media(max-width:720px){.metrics{grid-template-columns:1fr}.sample{align-items:start;flex-direction:column}}
</style>
