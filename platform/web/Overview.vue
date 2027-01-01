<script setup>
import {computed,ref,watch} from 'vue'
import {basis,calculate,money,pct} from './impact.mjs'
const props=defineProps({report:Object,alerts:Array,sample:Boolean})
defineEmits(['open'])
const index=ref(0),resolved=ref(true)
watch(()=>props.report,()=>{index.value=0})
const dept=computed(()=>props.report.departments[index.value])
const month=computed(()=>dept.value.months[1])
const scoped=computed(()=>basis(month.value,resolved.value))
const results=computed(()=>calculate(scoped.value,props.sample?60:null,props.sample?160:null,props.sample?40:null))
const issues=computed(()=>props.alerts.filter(r=>r.alert))
</script>
<template>
<div class="overview">
  <div class="head">
    <b>{{report.period}} · {{dept.department}}</b>
    <div class="switch" v-if="report.departments.length>1">
      <button v-for="(d,i) in report.departments" :key="d.department" :aria-pressed="index===i" @click="index=i">{{d.department}}</button>
    </div>
  </div>
  <p v-if="dept.unavailable">暂无该部门月报，请稍后重试。</p>
  <template v-else>
    <div class="figures">
      <div>办结率<strong>{{pct(month.done,month.total)}}</strong><small>{{month.done}} / {{month.total}} 笔申请</small></div>
      <div>自动投递成功率<strong>{{pct(month.delivery.automatic,month.delivery.total)}}</strong><small>{{month.delivery.automatic}} / {{month.delivery.total}} 笔投递</small></div>
      <div>已知模型费用<strong>{{money(Number(month.known))}}</strong><small>{{month.unknown?'缺 '+month.unknown+' 次计价':month.calls+' 次调用'}}</small></div>
      <div>{{sample?'估算净收益':'净省工时'}}<strong :class="{gold:sample?results.net<0:results.saved<0}">{{sample?money(results.net):results.saved==null?'—':results.saved+' 分钟'}}</strong><small>{{scoped.pairs}} 笔配对 · {{resolved?'已解决':'全部'}}</small></div>
    </div>
    <div class="head">
      <div class="switch">
        <button :aria-pressed="resolved" @click="resolved=true">确认已解决</button>
        <button :aria-pressed="!resolved" @click="resolved=false">全部配对</button>
      </div>
      <button class="link" @click="$emit('open','impact',{index,resolved})">核对投入与收益 →</button>
    </div>
    <p v-if="month.unknown" class="gold">计价不完整，暂不估算净收益。</p>
    <p v-else-if="sample">每小时按 60 元折算，扣除模型费、其他投入 160 元和额外返工费 40 元。工时折价不代表现金节省。</p>
  </template>
  <div v-if="sample||index===0" class="head alertLine">
    <div><small>{{sample?'独立诊断样本':'本部门申请快照 · 最多 100 笔'}} · {{issues.length}} 条告警</small>
      <div v-if="issues.length">{{issues[0].title}} · {{issues[0].state}}</div>
    </div>
    <button class="link" @click="$emit('open','studioTrace')">查看任务诊断 →</button>
  </div>
</div>
</template>
<style scoped>
.overview{border-block:1px solid #40606a;padding:16px 0;overflow-wrap:anywhere}
.head,.switch{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px}
.switch button{min-height:44px;font-size:14px;padding:8px 12px}
.switch button[aria-pressed=true]{color:#10232b;background:#9af0cc}
.figures{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:20px;margin:20px 0;background:#17343f;padding:22px;border-radius:10px}
.figures strong{display:block;font-size:clamp(21px,2.4vw,32px)}
.alertLine{border-top:1px solid #40606a;padding-top:12px;margin-top:12px}
@media(max-width:690px){.figures{grid-template-columns:1fr 1fr;padding:12px;gap:14px 8px;font-size:14px}.switch button{padding:8px}.overview .link{padding-left:0}}
</style>
