<script setup>
import {ref,computed,watch} from 'vue'
import rules from '../../business/regression.json'
import Rollout from './Rollout.vue'
const active=computed(()=>d.value?.rollout.history[0]?.state==='active')
const panel=ref(null)
function openCase(target,id){
  scene.value=target
  request('',null,'请先运行同题对照，再决定是否灰度。',id)
}
defineExpose({openCase})
const props=defineProps(['api','busy','run','scenes'])
const d=ref(null), pending=ref(false), scene=ref('support'), job=ref(''), text=ref(''), expected=ref('')
const note=ref(''), running=ref(false)
const check=computed(()=>d.value?.check)
const selected=computed(()=>d.value?.cases.find(c=>c.job===job.value))
const rows=computed(()=>{
  const entries=new Map(d.value.signals.map(r=>[r.job,r.tags.join(' · ')]))
  for(const c of d.value.cases)if(c.text&&!entries.has(c.job))entries.set(c.job,'已收录')
  return Array.from(entries)
})
const guidance=computed(()=>d.value?.signals.find(r=>r.job===job.value)?.tags.map(t=>rules.review[t]).find(Boolean))
function choose(){
  text.value=selected.value?.text||''
  expected.value=selected.value?.expected||''
}
function request(action='',payload,success='',focus=null){
  props.run(async()=>{
    note.value=''
    running.value=action==='/evaluate'
    try{
      const result=await props.api('/improvement/'+scene.value+action,payload,payload?'PUT':'GET')
      if(d.value?.scene!==result.scene)job.value=''
      d.value=result
      if(!rows.value.some(([id])=>id===job.value))job.value=rows.value[0]?.[0]||''
      if(focus){
        if(rows.value.some(([id])=>id===focus))job.value=focus
        else success='案例已更新，请核对任务编号。'
        panel.value.open=true
        panel.value.scrollIntoView({block:'start'})
      }
      choose()
      note.value=success
    }catch(e){
      if(d.value)scene.value=d.value.scene
      throw e
    }finally{running.value=false}
  })
}
watch([pending,()=>props.busy],([open,busy])=>{
  if(open&&!busy){pending.value=false;request()}
})
function save(remove=false){
  request('/case',{job:job.value,revision:selected.value?.revision||0,
    text:remove?'':text.value.trim(),expected:remove?'':expected.value},
    remove?'已移出评测集':'案例已保存，请重新评测')
}
function release(action){
  request('/release',{action,revision:d.value.active.revision,run:action==='promote'?check.value.id:null},
    action==='promote'?'已发布到本场景':'已恢复上一版本')
}
</script>
<template>
<details ref="panel" class="improve" @toggle="e=>pending=e.target.open&&!d">
  <summary>反馈与规划评测</summary>
  <div v-if="d">
    <div class="line">
      <label>业务场景<select v-model="scene" @change="request()" :disabled="busy">
        <option v-for="(title,key) in scenes" :key="key" :value="key">{{title}}</option>
      </select></label>
      <div><small>当前单轮规划 · 发布版本 {{d.active.revision}}</small>
        <h2>{{d.routing?.simple ? '自动分流 · '+d.routing.simple+' / '+d.routing.complex_route : d.active.model||'未配置规划模型'}} · {{d.active.prompt}}</h2></div>
      <button class="link" :disabled="busy" @click="request()">刷新</button>
    </div>
    <Rollout :key="d.scene" :data="d" :request="request" :busy="busy" />
    <h3>待复核信号 {{d.signals.length}} · 已收录 {{d.cases.filter(c=>c.text).length}}</h3>
    <form v-if="rows.length" @submit.prevent="save()">
      <label>来源任务<select v-model="job" @change="choose" :disabled="active||busy">
        <option v-for="[id,tags] in rows" :key="id" :value="id">#{{id}} · {{tags}}</option>
      </select></label>
      <label>人工确认的预期动作<select required v-model="expected" :disabled="active||busy">
        <option value="" disabled>请选择预期动作</option>
        <option v-for="v in d.choices" :key="v">{{v}}</option>
      </select></label>
      <p v-if="guidance" class="wide" role="status">{{guidance}}</p>
      <label class="wide">脱敏后的复现问题
        <textarea required rows="2" maxlength="240" v-model="text" :disabled="active||busy" placeholder="自行改写，去除姓名、编号和内部资料"></textarea>
      </label>
      <div class="line wide">
        <small>仅将改写问题用于模型评测。标签来自规则，仍需人工判断。</small>
        <div class="actions">
          <button type="button" v-if="selected?.text" @click="save(true)" :disabled="active||busy">移出评测集</button>
          <button :disabled="active||busy||!text.trim()||!expected">保存案例</button>
        </div>
      </div>
    </form>
    <p v-else>暂无待复核任务，可以先用固定样例做对照。</p>
    <div class="line">
      <h3>同题对照 · {{d.size}} 题</h3>
      <div class="actions">
        <button :disabled="active||busy||!d.active.model||d.prompt_candidate===d.active.prompt" @click="request('/evaluate',{variant:'prompt'})">对比提示词 {{d.prompt_candidate}}</button>
        <button v-if="!d.routing?.simple" :disabled="active||busy||!d.active.model||!d.candidate||d.candidate===d.active.model" @click="request('/evaluate',{variant:'model'})">对比模型 {{d.candidate||'未配置'}}</button>
      </div>
    </div>
    <small v-if="d.routing?.simple">常规与复杂路由保持不变，按实际送审步骤评分。候选须全部答对并满足耗时要求。最多调用 {{2*d.size}} 次规划模型，计入额度，不执行工具。</small>
    <small v-else>一次对照最多调用 {{2*d.size}} 次，使用任务规划额度。只评测规划选择，不执行工具。</small>
    <p role="status" v-if="note||running">{{running?'正在逐题对照，请等待结果。':note}}</p>
    <div v-if="check">
      <div class="comparison">
        <div v-for="(result,i) in check.results" :key="i">
          <small>{{i?'候选':'基线'}} · {{check.routed?'按业务分流':result.model}} · {{result.prompt}}</small>
          <div class="line"><b>{{result.correct}} / {{check.size}} 正确</b><small>P95 {{result.p95_ms}} ms</small></div>
          <p v-if="result.routes">规划调用　<span v-for="(n,k) in result.routes" :key="k">{{k}} × {{n}}　</span></p>
          <progress :value="result.correct" :max="check.size"/>
          <p v-for="m in result.misses" :key="m.number">{{m.job?'任务 #'+m.job:'固定题 '+m.number}} · 预期{{m.expected}}，实际{{m.actual}}</p>
        </div>
      </div>
      <div class="line verdict">
        <strong :class="{gold:check.stale||check.reasons.length}">{{active?'对照中 · 请先停止再修改或发布':check.stale?'评测已过期，请重测':check.reasons.length?'禁止发布 · '+check.reasons.join('，'):'评测通过 · 等待管理员发布'}}</strong>
        <button class="primary" :disabled="active||busy||check.stale||!!check.reasons.length" @click="release('promote')">发布候选</button>
      </div>
    </div>
    <div v-if="d.history.length" class="line">
      <small>最近操作 · {{d.history[0].action==='promote'?'发布':'回滚'}}至 {{d.active.model}} / {{d.active.prompt}}</small>
      <button v-if="d.history[0].action==='promote'" :disabled="active||busy" @click="release('rollback')">回滚上一版本</button>
    </div>
  </div>
</details>
</template>
<style scoped>
.improve{background:#17343f;padding:20px 24px;border:0;border-radius:12px;margin:12px 0;overflow-wrap:anywhere}
.improve>summary{color:#9af0cc;font-size:19px;font-weight:650}
.improve>div>.line{margin:14px 0}
h2,h3{font-size:17px;margin:6px 0}
form,.comparison{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin:12px 0 22px}
form{border-bottom:1px solid #385965;padding-bottom:14px}
.wide{grid-column:1/-1}
.actions{display:flex;gap:10px;flex-wrap:wrap}
.comparison>div{padding:14px;background:#102b34;border-radius:10px}
.comparison b{font-size:20px}
.comparison>div:first-child progress{accent-color:#95c5ff}
.verdict{border-top:1px solid #385965;padding-top:14px}
@media(max-width:720px){.improve{padding:15px}form,.comparison{grid-template-columns:1fr}.actions button{max-width:100%}}
</style>
