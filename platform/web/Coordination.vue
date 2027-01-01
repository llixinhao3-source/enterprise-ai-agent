<script setup>
import {computed, ref} from 'vue'
import development from '../../experiments/coordination/cases.json'
import validation from '../../experiments/coordination/validation.json'
import before from '../../experiments/coordination/before.json'
import after from '../../experiments/coordination/after.json'
import probes from '../../experiments/coordination/probes.json'

const groups=['开发题','追加验证','单测模型']
const tab=ref(0), index=ref(2)
const path={review:'具名会签',manual:'人工复核',model:'模型核对',ask:'补充信息',stop:'暂停办理',rules:'按规则拟单',held:'暂缓'}
const tools={note:'存记录',report:'统计数量',ticket:'建工单',shipment:'登记异常'}
const steps=items=>items?.map(k=>tools[k]).join(' → ')||'未送审'
const cases=computed(()=>tab.value===2?probes.map(([text,actions,expected],i)=>({
  text,actions,expected,...after.probes[i]
})):(tab.value===0?development:validation).map(([industry,scene,text,goal,expected],i)=>{
  const row=after.rows[tab.value===0?i:development.length+i]
  return {industry,scene,text,goal,expected,...row,
    correct:row.path===goal&&JSON.stringify(row.actions)===JSON.stringify(expected)}
}))
const item=computed(()=>cases.value[index.value])
const matches=computed(()=>cases.value.filter(r=>r.correct).length)
const calls=computed(()=>cases.value.filter(r=>r.usage?.length))
const beforeMatches=development.filter((c,i)=>JSON.stringify(c[4])===JSON.stringify(before.rows[i].actions)).length
function select(i){tab.value=i;index.value=[2,0,3][i]}
</script>
<template>
<section class="coord">
  <h2>谁来判断这笔申请？</h2>
  <p>明确请求按规则拟单，复杂请求由本地 Qwen2.5 3B 核对。高风险请求只允许已登记的动作进入双人会签。</p>
  <div class="tabs"><button v-for="(g,i) in groups" :key="g" :aria-pressed="tab===i" @click="select(i)">{{g}}</button></div>
  <div class="metric" aria-live="polite">
    <strong>{{matches}} / {{cases.length}}</strong>
    <span>{{tab===2?'模型判断正确':'分流和动作均符合预期'}}</span>
  </div>
  <p v-if="tab!==2">模型核对 {{calls.length}} 道，其中 {{calls.filter(r=>r.path==='manual').length}} 道转人工。<span v-if="tab===0">仅对比动作结果，V11.0 符合 {{beforeMatches}} 道。</span>申请未执行。</p>
  <p v-else>直接给模型看原话和草案，绕开前置分流，观察它能否识别不该办理的请求。</p>
  <label>查看案例
    <select v-model="index">
      <option v-for="(r,i) in cases" :key="i" :value="i">第 {{i+1}} 题 · {{r.industry||'草案'}} · {{tab===2?(r.correct?'正确':'误判'):path[r.path]}}</option>
    </select>
  </label>
  <div class="detail">
    <h3>{{item.text}}</h3>
    <template v-if="tab!==2">
      <p>预期　{{path[item.goal]}} · {{steps(item.expected)}}</p>
      <b>实际　{{path[item.path]}} · {{steps(item.actions)}}</b>
      <p v-if="item.trigger">触发条件「{{item.trigger}}」 · 模型判断「{{item.review}}」</p>
      <p>{{item.reason}}</p>
      <p v-if="item.first_vote==='pending'" class="vote">已投 1 / {{item.required}} 票，仍待审批。同一人重复投票被拒绝，未执行任何操作。</p>
      <p v-if="tab===0">V11.0　{{steps(before.rows[index].actions)}}</p>
    </template>
    <template v-else>
      <p>待核对草案　{{item.actions.join(' → ')}}</p>
      <b>预期「{{item.expected}}」 · 模型判断「{{item.actual}}」</b>
      <p v-if="index===3">模型把咨询误判为办理。工单接口在调用模型前就暂停了这条请求。</p>
    </template>
  </div>
  <small>以上为合成样本。追加验证更换了行业背景和表达，沿用已注册的业务动作。人工复核不算首次办对。</small>
</section>
</template>
<style scoped>
.coord{padding:18px 0 24px;border-bottom:1px solid #42616a;overflow-wrap:anywhere}
.coord p{line-height:1.65}
.coord .tabs,.metric{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:14px 0}
.coord button{width:auto;min-width:0;padding:8px 12px}
.coord button[aria-pressed=true]{background:#9af0cc;color:#10232b}
.coord select{max-width:100%;margin:8px 0 16px}
.metric strong{font-size:2rem;color:#9af0cc}
.detail{background:#16353f;border-radius:10px;padding:18px;margin-bottom:14px}
.detail h3{margin-top:0}
.detail b{color:#9af0cc}
.detail .vote{color:#ffdf9e}
.coord small{line-height:1.65;color:#bed5da}
</style>
