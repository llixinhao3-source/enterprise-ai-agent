<script setup>
import SemanticReport from './SemanticReport.vue'
import Coordination from './Coordination.vue'
import IntentEvidence from './IntentEvidence.vue'
import Selection from './Selection.vue'
import Dispatch from './Dispatch.vue'
import {ref,nextTick} from 'vue'
import Walkthrough from './Walkthrough.vue'
import dispatchRows from '../../experiments/dispatch/results.json'
import Learning from './Learning.vue'
import Confirmation from './Confirmation.vue'
import Challenge from './Challenge.vue'
import Hybrid from './Hybrid.vue'
import Scheduling from './Scheduling.vue'
import Collaboration from "./Collaboration.vue"
const page=ref(0)
const monthly=ref(null)
async function show(n,target,options){
  page.value=n
  await nextTick()
  window.scrollTo(0,0)
  if(target){
    if(target==='impact')monthly.value.selectScope(options.index,options.resolved)
    const panel=document.querySelector('.'+target)
    if(panel){
      if(target==='studioTrace')panel.closest('.studio').open=true
      panel.open=true
      await nextTick()
      panel.querySelector('summary').focus({preventScroll:true})
      panel.scrollIntoView()
      return
    }
  }
  if(n)document.getElementById('sectionTitle').focus()
  else document.querySelector('.journey h1').focus({preventScroll:true})
}
import Industry from "./Industry.vue"
import Strategy from "./Strategy.vue"
import Economics from "./Economics.vue"
import SceneCheck from "./SceneCheck.vue"
import Regression from "./Regression.vue"
import Inference from "./Inference.vue"
import Reliability from "./Reliability.vue"
import diagnostics from '../../experiments/diagnostics/results.json'
import recovery from '../../experiments/scheduler/results.json'
import receipts from '../../experiments/connectors/receipts.json'
import Studio from './Studio.vue'
import example from '../../business/studio_example.json'
import Delivery from './Delivery.vue'
import templates from '../../experiments/delivery/samples.json'
import impactSample from '../../experiments/impact/results.json'
import Impact from './Impact.vue'
import Operations from './Operations.vue'
import samples from '../../experiments/value/results.json'
import record from '../../experiments/diagnosis/results.json'
import config from '../../business/scenarios.json'
const scenes=Object.fromEntries(Object.entries(config).map(([k,v])=>[k,v.title]))
const busy=ref(false)
async function run(fn){
  busy.value=true
  try{await fn()}finally{busy.value=false}
}
async function api(path,body){
  if(path==='/solution-delivery'){
    if(!body)return structuredClone(templates)
    const t=templates[body.scene]
    const match=t.checks.find(x=>x.approvals===body.approvals&&x.extra.length===body.extra.length&&x.extra.every(k=>body.extra.includes(k)))
    const result={...structuredClone(match),samples:body.samples,target:body.target}
    if(body.action==='save'&&!result.blockers.length){
      result.revision=++t.expected
      t.history.unshift({...result,total:0,done:0,failed:0,state:'样本不足'})
    }
    return result
  }
  if(body){
    const sample=Object.values(samples).find(r=>r.period===body.period)
    const item=sample.diagnosis.items.find(x=>x.job===body.job)
    item.cause=body.cause
    item.revision++
    if(body.cause==='planner'){
      item.included=true
      item.case_revision++
    }
    return {saved:true}
  }
  const period=new URL(path,'https://demo.invalid').searchParams.get('period')||samples.complete.period
  return structuredClone(Object.values(samples).find(r=>r.period===period)||{...samples.empty,period})
}

</script>
<template>
<main class="wrap">
  <Walkthrough v-show="page===0" @more="show"/>
  <div v-show="page!==0" class="sectionHead">
    <button class="link back" @click="show(0)">← 返回演示</button>
    <h1 id="sectionTitle" tabindex="-1">{{['','审批与成本','工程验证','更多业务案例'][page]}}</h1>
  </div>
  <div v-show="page===1">
  <p>模拟部门有两位审批人。选择业务模板，配置流程并检查交付条件。下方运营分析使用独立的模拟月报。</p>
  <Studio :diagnostics="diagnostics" :recovery="recovery" :samples="receipts" role="admin" :example="example" phrase="帮我申请10月12日使用光学望远镜两个小时"/>
  <Impact ref="monthly" :sample="impactSample"/>
  <Delivery :offline="true" :api="api" :busy="busy" :run="run"/>
  <Operations :offline="true" :api="api" :busy="busy" :run="run" :scenes="scenes"/>
  </div>
  <div v-show="page===2">
    <p>各项实验使用各自标注的模型、题集和临时环境，与首页工单分开统计。</p>
  <SemanticReport/>
  <Coordination/>
  <IntentEvidence/>
  <Selection/>
  <Dispatch :rows="dispatchRows" offline/>
  <Learning/>
  <Confirmation/>
  <Challenge/>
  <Hybrid/>
  <Scheduling/>
  <Collaboration/>
  <Strategy :scenes="scenes"/>
  <Economics :scenes="scenes"/>
  <SceneCheck :scenes="scenes"/>
  <Regression/>
  <Inference/>
  <Reliability/>
  <details class="replay">
    <summary>查看本地模型实测 · 为什么答对更多仍被拦截？</summary>
    <p>独立实测记录，与下方临时输入无关。设备报修的 4 道固定题加上第 4 号任务的脱敏题「会议室电脑故障，请提交报修工单。」预期仅执行主动作。</p>
    <div v-for="r in record.results" :key="r.prompt">
      <b>{{r.model}} · {{r.prompt}}　{{r.correct}} / {{record.size}} 正确</b>
      <p v-for="m in r.misses" :key="m.number">第 {{m.number}} 题 · 预期{{m.expected}}，实际{{m.actual}}</p>
    </div>
    <strong class="gold">第 3 题仅咨询报修流程，候选却建议办理。灰度和发布均被拦截。</strong>
  </details>
  </div>
  <div v-show="page===3"><Industry/></div>
</main>
</template>
<style>
body{margin:0}
.back{margin:20px 0 6px;padding-left:0}
#sectionTitle{outline:none;margin:0;font-size:18px}
.sectionHead{display:flex;align-items:center;justify-content:space-between;position:sticky;top:0;z-index:5;background:#10232b;border-bottom:1px solid #40606a}
.sectionHead .back{margin:4px 0;min-height:44px}
.impact,.studioTrace{scroll-margin-top:62px}
button:focus-visible,summary:focus-visible{outline:2px solid #9af0cc;outline-offset:3px}
::selection{background:#9af0cc;color:#10232b}
</style>
