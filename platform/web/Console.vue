<script setup>
import Overview from "./Overview.vue"
import Studio from "./Studio.vue"
import Delivery from "./Delivery.vue"
import Improvement from "./Improvement.vue"
import Impact from './Impact.vue'
import Operations from "./Operations.vue"
import Tools from "./Tools.vue"
import Resources from "./Resources.vue"
import {ref, computed, onMounted, onBeforeUnmount} from 'vue'
const improvementPanel=ref(null),summary=ref(null),monthlyPanel=ref(null),studioPanel=ref(null)
async function summarize(){
  const [report,studio]=await Promise.all([api('/operations/impact'),api('/studio')])
  if(me.value?.role==='admin')summary.value={report,alerts:studio.diagnostics}
}
function drill(target,options){
  if(target==='impact')monthlyPanel.value.reveal(summary.value.report,options)
  else studioPanel.value.reveal()
}
const monthlyScenes=ref({}), scenes=ref({}), jobs=ref([]), current=ref(null), error=ref(''), busy=ref(false)
const source=ref('sample'), scene=ref('operations'), note=ref('')
const period=ref(new Date(Date.now()+28800000).toISOString().slice(0,7))
const state={queued:'排队中',running:'核对中',ready:'待复核',approved:'已确认',returned:'已退回',failed:'生成失败'}
const sources={sample:'模拟资料',library:'已发布资料'}
const report=computed(()=>current.value?.result)
const limit=computed(()=>Math.max(1,...report.value.months.map(x=>Number(x.amount))))
const library=new URL('/#library',location.href)
library.port=import.meta.env.VITE_LIBRARY_PORT||'8000'
let timer, generation=0, pending=null, token=''
const me=ref(null), credential=ref(''), audit=ref([])
const roles={demo:'共享演示',admin:'管理员',submitter:'提交人',reviewer:'复核人'}
const canSubmit=computed(()=>['demo','submitter'].includes(me.value?.role))
const canReview=computed(()=>me.value?.role==='demo'||(me.value?.role==='reviewer'&&current.value?.creator!==me.value.member))
function logout(){
  clearTimeout(timer); generation++; pending=null; token=''
  summary.value=null;me.value=null; jobs.value=[]; current.value=null; audit.value=[]; scenes.value={}; monthlyScenes.value={}
  note.value=''; credential.value=''; error.value=''; source.value='sample';scene.value='operations'
}
function login(){
  run(async()=>{
    token=credential.value.trim()
    credential.value=''
    me.value=await api('/me')
    await load()
  })
}
async function load(){
  scenes.value=await api('/scenes')
  monthlyScenes.value=await api('/monthly-scenes')
  if(!monthlyScenes.value[scene.value])scene.value=Object.keys(monthlyScenes.value)[0]||''
  if(me.value.role==='admin')audit.value=await api('/audit')
  await show(current.value?.id)
}
async function api(path='',body,method=body?'POST':'GET'){
  const headers=token?{Authorization:'Bearer '+token}:{}
  const response=await fetch('/reports'+path,{headers:{...headers,'Content-Type':'application/json'},method,body:body?JSON.stringify(body):undefined,cache:'no-store'})
  if(response.status===401||response.status===403){
    const hadToken=!!token
    logout()
    throw new Error(hadToken?'凭据无效或岗位无权执行此操作，请重新登录。':'')
  }
  if(!response.ok && (path.startsWith('/improvement/')||path.startsWith('/studio')||path==='/solution-delivery')){
    const body=await response.json().catch(()=>({}))
    throw new Error(typeof body.detail==='string'?body.detail:'评测未完成，请刷新检查运行状态。')
  }
  if(!response.ok)throw new Error(response.status===409?'记录已变化，请刷新查看最新结果。':'请求失败，请检查所选月份或稍后重试。')
  return response.json()
}
async function run(fn){
  if(busy.value)return
  busy.value=true
  error.value=''
  try{await fn()}catch(e){error.value=e.message}finally{busy.value=false}
}
async function show(id){
  clearTimeout(timer)
  const serial=++generation
  const [list,detail]=await Promise.all([api(),id?api('/'+id):null])
  if(serial!==generation)return
  jobs.value=list
  if(!id&&list.length)return show(list[0].id)
  if(current.value?.id!==id)note.value=''
  current.value=detail
  if(detail&&['queued','running'].includes(detail.state))
    timer=setTimeout(()=>show(id).catch(()=>{error.value='连接已中断，请刷新任务。'}),900)
}
function generate(){
  run(async()=>{
    const fields={source:source.value,period:period.value,scene:scene.value}
    const key=JSON.stringify(fields)
    if(pending?.key!==key)pending={key,id:crypto.randomUUID()}
    const job=await api('',{...fields,id:pending.id})
    await show(job.id)
    pending=null
  })
}
function review(decision){
  run(async()=>{
    const job=await api('/'+current.value.id+'/review',{decision,note:note.value})
    await show(job.id)
  })
}
function refresh(){
  run(load)
}
onMounted(login)
onBeforeUnmount(()=>{clearTimeout(timer);generation++})
</script>
<template>
<header><div class="wrap"><h1>{{me?.role==='submitter'?'员工工作台':me?.role==='admin'?'部门管理工作台':me?.role==='reviewer'?'审批工作台':'企业 AI 任务平台'}}</h1><div v-if="me" class="line"><small>{{me.role==='demo'?'本地演示':me.department+' / '+me.member}} · {{roles[me.role]}}</small>
<button v-if="me.role!=='demo'" :disabled="busy" @click="logout">退出</button></div></div></header>
<main class="wrap">
  <p v-if="error" role="alert">{{error}}</p>
  <form v-if="!me" class="login" @submit.prevent="login">
    <h2>登录部门工作台</h2>
    <label>个人岗位密钥<input type="password" autocomplete="off" required v-model="credential"></label>
    <button class="primary" :disabled="busy">登录</button>
    <small>密钥只在当前页面使用。刷新后需重新登录。</small>
  </form>
  <template v-else>
  <details class="departmentOverview" v-if="me.role==='admin'" @toggle="e=>{if(e.target.open&&!summary)run(summarize)}">
    <summary>部门管理概览</summary>
    <button :disabled="busy" @click="run(summarize)">{{busy?'读取中…':'刷新概览'}}</button>
    <Overview v-if="summary" :report="summary.report" :alerts="summary.alerts" @open="drill"/>
  </details>
  <Studio ref="studioPanel" v-if="me.role!=='demo'" :role="me.role" :api="api"/>
  <Delivery v-if="me.role==='admin'||me.role==='demo'" :api="api" :busy="busy" :run="run"/>
  <Impact ref="monthlyPanel" v-if="me.role==='admin'||me.role==='demo'" :api="api" :busy="busy" :run="run"/>
  <Operations @evaluate="(s,j)=>improvementPanel.openCase(s,j)" v-if="me.role==='admin'||me.role==='demo'" :api="api" :busy="busy" :run="run" :scenes="scenes"/>
  <Improvement ref="improvementPanel" v-if="me.role==='admin'||me.role==='demo'" :api="api" :busy="busy" :run="run" :scenes="scenes"/>
  <Resources v-if="me.role==='admin'||me.role==='demo'" :api="api" :busy="busy" :run="run"/>
  <Tools v-if="me.role==='admin'||me.role==='demo'" :api="api" :busy="busy" :run="run"/>
  <section v-if="me.role==='admin'">
    <h2>部门成员与岗位</h2>
    <div class="line" v-for="(positions,name) in me.roster" :key="name">
      <span>{{name}}</span><small>{{positions.map(x=>roles[x]).join(' · ')}}</small>
    </div>
    <details open>
      <summary>最近操作 · {{audit.length}} 条</summary>
      <div v-for="(entry,i) in audit" :key="i" class="line">
        <span>{{entry.actor}} · {{roles[entry.position_name]}} · {{entry.action==='submitted'?'已提交':state[entry.action]}}</span>
        <small>{{entry.job.slice(0,8)}} · {{new Date(entry.recorded).toLocaleString()}}</small>
      </div>
    </details>
  </section>
  <form v-if="canSubmit" @submit.prevent="generate">
    <label>业务范围<select v-model="scene"><option v-for="(name,key) in monthlyScenes" :key="key" :value="key">{{name}}</option></select></label>
    <label>报告月份<input v-model="period" type="month" min="2000-01" max="2099-12" required></label>
    <label>数据来源<select v-model="source"><option v-for="(name,key) in sources" :key="key" :value="key">{{name}}</option></select></label>
    <button class="primary" :disabled="busy||!monthlyScenes[scene]">生成月报</button>
  </form>
  <p v-if="source==='library'">仅使用当前空间的资料。请先在<a :href="library.href" target="_blank" rel="noopener">原工作台</a>发布相应月份的模拟文件。</p>
  <div class="layout">
    <aside>
      <div class="line"><h2>最近任务</h2><button class="link" @click="refresh" :disabled="busy">刷新</button></div>
      <p v-if="!jobs.length">生成月报后可在这里查看进度。</p>
      <nav>
        <button v-for="j in jobs" :key="j.id" :aria-pressed="j.id===current?.id" :disabled="busy" @click="run(()=>show(j.id))">
          <span class="line">{{scenes[j.scene]}} <small :class="{gold:j.state==='ready'}">{{state[j.state]}}</small></span>
          <small>{{j.period}} · {{sources[j.source]}} · {{j.id.slice(0,8)}}</small>
        </button>
      </nav>
    </aside>
    <article v-if="current" :key="current.id">
      <div class="line"><h2>{{current.period}}　{{scenes[current.scene]}}</h2><strong aria-live="polite">{{state[current.state]}}</strong></div>
      <small>{{sources[current.source]}} · 任务 {{current.id.slice(0,8)}}</small>
      <p v-if="me.role!=='demo'">提交人 {{current.creator}} <span v-if="current.reviewer"> · 复核人 {{current.reviewer}}</span></p>
      <p v-if="current.state==='failed'" role="alert">{{current.error}}</p>
      <p v-else-if="!report">正在提取资料并核对编号，离开页面后任务仍会继续。</p>
      <template v-else>
        <div class="headline"><div><small>核实合计</small><b>{{report.months[0].amount===null?'暂无数据':report.months[0].amount+' '+report.unit}}</b></div>
          <div><small>环比</small><strong>{{report.mom}}</strong></div><div><small>同比</small><strong>{{report.yoy}}</strong></div>
        </div>
        <div v-for="m in report.months" :key="m.month" class="bar">
          <span>{{m.month}}</span><progress :value="Number(m.amount)" :max="limit" :aria-label="m.month+' 核实合计'"></progress><span>{{m.amount??'暂无数据'}}</span>
        </div>
        <h3>当月依据 · {{report.months[0].verified}} 组一致，{{report.months[0].issues}} 组待核对</h3>
        <p v-if="report.excluded||report.unmatched">全部资料中有 {{report.excluded}} 条日期不明、{{report.unmatched}} 行未匹配，未计入月报。</p>
        <details v-for="(row,i) in report.entries" :key="i" :open="row.status==='conflict'&&i<4">
          <summary><b>{{row.key||'缺少编号'}}</b><span :class="row.status==='verified'?'mint':'gold'">{{row.label}}</span> · {{row.owner}} · {{row.values.join(' / ')||'无有效数值'}}</summary>
          <p>{{row.action}}</p>
          <div v-for="(r,k) in row.refs" :key="k" class="line"><small>{{r.name}} v{{r.rev}} · {{r.location}}</small><span>{{r.value??'无效'}}</span></div>
        </details>
        <footer v-if="current.state==='ready'&&canReview">
          <p>仅确认这份月报的统计口径。异常仍需在原工作台另行核实。</p>
          <textarea v-model="note" maxlength="300" rows="2" placeholder="复核意见，退回时必填" aria-label="复核意见"></textarea>
          <div class="line"><button :disabled="busy||!note.trim()" @click="review('returned')">退回月报</button><button class="primary" :disabled="busy" @click="review('approved')">确认月报</button></div>
        </footer>
        <p v-else-if="current.state==='ready'">等待其他成员以复核人岗位处理。</p>
        <p v-else>{{state[current.state]}} · {{current.note||'未填写意见'}}</p>
      </template>
    </article>
    <article v-else-if="canSubmit"><h2>先核对一份月报</h2><p>选择业务范围和月份，点击“生成月报”。模拟资料会生成三份文件，供你核对冲突并练习退回。</p></article>
    <article v-else>暂无可查看的任务。</article>
  </div>
  </template>
</main>
</template>
<style>
*{box-sizing:border-box}
.departmentOverview{margin-top:22px}.departmentOverview>summary{font-size:20px;color:#9af0cc}.departmentOverview>button{margin:12px 0}
form.login{grid-template-columns:1fr;width:min(430px,100%);margin:10vh auto}
section{margin:24px 0}
section .line{padding:6px 0}
section details{margin-top:16px;max-height:300px;overflow:auto}
html{color-scheme:dark;background:#10232b;color:#eef9f5;font:16px/1.6 system-ui;font-variant-numeric:tabular-nums}
.wrap{width:min(1140px,91%);margin:auto}
header{border-bottom:1px solid #385965}
header .wrap,.line,.headline{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}
h1{font-size:26px;margin:20px 0}
h2{font-size:20px;margin:0}
h3{font-size:17px;margin:28px 0 12px}
small,p,.bar{color:#bbd2d5;font-size:14px}
strong,.mint,a,.link{color:#9af0cc}
.gold,[role=alert]{color:#ffd19b}
form{display:grid;grid-template-columns:repeat(3,1fr) auto;gap:16px;align-items:end;margin:26px 0}
label{font-size:14px;color:#c2dce0}
button,select,input,textarea{display:block;color:inherit;font:inherit;font-size:16px;border:1px solid #577783;border-radius:7px;background:#142e38;padding:9px 14px}
select,input,textarea{width:100%;min-width:0;margin-top:6px;color:#fff}
button,summary,select{cursor:pointer}
button:hover,nav button[aria-pressed=true]{background:#214650;border-color:#91eac9}
button:disabled{opacity:.55;cursor:default}
.primary{background:#9af0cc;color:#10232b;font-weight:650;border-color:transparent;min-width:132px}
.primary:hover{background:#c5fbe1}
.link{border:none;background:none;font-size:14px}
.layout{display:grid;grid-template-columns:285px 1fr;gap:5%;padding:28px 0;border-top:1px solid #385965}
aside,article,label{min-width:0;overflow-wrap:anywhere}
nav{max-height:76vh;overflow:auto}
nav button{width:100%;background:none;text-align:left;border-color:transparent;margin:8px 0;padding:13px}
article{padding:24px 30px;background:#17333e;border-radius:14px}
.headline{justify-content:flex-start;gap:8%;margin:22px 0 16px}
.headline small,.headline b{display:block}
.headline b{font-size:28px}
.headline strong{font-size:19px}
.bar{display:grid;grid-template-columns:5em 1fr 6em;gap:12px;align-items:center;margin:9px 0}
.bar span:last-child{text-align:right}
progress{width:100%;min-width:0;height:14px;accent-color:#91eac9}
details{padding:13px 0;border-top:1px solid #385965}
summary b{display:inline-block;min-width:5em}
details p{margin:8px 0}
footer{border-top:1px solid #52707b;padding-top:8px}
textarea::placeholder{color:#b3cbcf}textarea{resize:vertical;margin-bottom:12px}
:focus-visible{outline:2px solid #9af0cc;outline-offset:3px}
@media(max-width:800px){.layout{grid-template-columns:1fr;gap:16px;padding-top:12px}nav{display:flex;gap:8px}nav button{min-width:232px}form{grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:16px 0}article{padding:18px}h1{font-size:21px}.headline{gap:12px;display:grid;grid-template-columns:1.25fr 1fr 1fr}.headline b{font-size:18px}.headline strong{font-size:15px}.bar{gap:5px;grid-template-columns:4.5em 1fr 5em}select,input{padding:9px 6px}header small{font-size:12px}}
</style>
