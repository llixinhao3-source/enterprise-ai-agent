<script setup>
import {ref,watch,computed} from 'vue'
const props=defineProps(['api','busy','run'])
const pending=ref(false),data=ref(null),name=ref(''),draft=ref(null),saved=ref('')
const groups={submitters:'提交人',reviewers:'复核人'}
const titles={tool_denied:'已拦截',delivery_blocked:'调度受阻',tool_policy_changed:'策略已保存'}
watch([pending,()=>props.busy],([requested,busy])=>{
  if(requested&&!busy){
    pending.value=false
    props.run(load)
  }
})
function choose(){
  const t=data.value.tools[name.value]
  draft.value={expected:t.revision,allowed:t.allowed?.slice()??null,daily_limit:t.daily_limit??'',
    submitters:t.submitters?.slice()??null,reviewers:t.reviewers?.slice()??null,timeout_ms:t.timeout_ms}
  saved.value=''
}
async function load(){
  data.value=await props.api('/tool-center')
  if(!data.value.tools[name.value])name.value=Object.keys(data.value.tools)[0]
  choose()
}
const shortfalls=computed(()=>{
  const p=draft.value, roles=data.value.roles
  if(!roles.submitter.length)return []
  const owners=p.submitters??roles.submitter, voters=p.reviewers??roles.reviewer
  return Object.entries(data.value.tools[name.value].scenes)
    .filter(([k,scene])=>(p.allowed===null||p.allowed.includes(k))&&
      owners.some(owner=>voters.filter(v=>v!==owner).length<scene.required))
    .map(([,scene])=>scene.title)
})
function save(){
  props.run(async()=>{
    const p=draft.value
    await props.api('/tool-center/'+name.value,{...p,daily_limit:p.daily_limit===''?null:p.daily_limit},'PUT')
    await load()
    saved.value='策略已保存'
  })
}
const states={ok:'容器完成',failed:'容器运行失败',unavailable:'无法启动隔离环境',invalid:'返回结果不符',timeout:'执行超时'}
const cleanup={removed:'已强制移除',absent:'未发现残留',auto:'自动移除模式',unconfirmed:'未确认清理，请核查容器',none:'未启动'}
const stats=computed(()=>{
  const runs=data.value.recent.flatMap(r=>r.detail.sandbox||[])
  const measured=runs.filter(r=>r.cpu_us!=null)
  return {
    count:runs.length, timeout:runs.filter(r=>r.state==='timeout').length,
    uncertain:runs.filter(r=>r.cleanup==='unconfirmed').length,
    measured:measured.length,
    cpu:(measured.reduce((n,r)=>n+r.cpu_us,0)/1000).toFixed(1),
    peak:(Math.max(0,...measured.map(r=>r.rss_kib))/1024).toFixed(1)
  }
})
function outcome(row){
  if(row.action==='executed')return row.detail.status==='done'?'完成':'已回滚'
  return titles[row.action]
}
</script>
<template>
<details class="toolbox" @toggle="e=>{pending=e.target.open&&!data}">
  <summary>工具权限与执行记录</summary>
  <div v-if="draft">
    <div class="line"><h2>本部门工具</h2><button class="link" :disabled="busy" @click="run(load)">刷新</button></div>
    <p>当前服务 · {{data.executor==='docker'?'Docker 隔离执行，启动失败时停止':'本地进程执行，超时返回后回滚'}}</p>
    <small v-if="stats.count">最近 {{data.recent.length}} 条操作中，隔离执行 {{stats.count}} 次，超时 {{stats.timeout}} 次。
      <span v-if="stats.measured">{{stats.measured}} 次返回进程用量，累计 CPU {{stats.cpu}} 毫秒，最高常驻内存 {{stats.peak}} MiB。</span>
      <strong v-if="stats.uncertain">{{stats.uncertain}} 次清理未确认。</strong>
    </small>
    <form @submit.prevent="save">
      <div class="fields">
        <label>选择工具<select v-model="name" :disabled="busy" @change="choose">
          <option v-for="(t,k) in data.tools" :value="k" :key="k">{{t.description}} · {{t.enabled?'今日已用 '+t.used+' 次':'已停用'}}</option>
        </select></label>
        <label>每日上限<input v-model="draft.daily_limit" type="number" min="0" max="1000000" placeholder="留空不限，0 暂停"></label>
        <label>执行时限（毫秒）<input v-model="draft.timeout_ms" required type="number" min="1" max="60000"></label>
      </div>
      <div v-for="key in ['allowed','submitters','reviewers']" :key="key" class="scope">
        <label>{{groups[key]||'业务场景'}}
          <select :value="draft[key]===null?'all':'some'" @change="e=>draft[key]=e.target.value==='all'?null:[]">
            <option value="all">{{key==='allowed'?'全部已登记场景':'全部对应岗位成员'}}</option>
            <option value="some">仅限勾选项</option>
          </select>
        </label>
        <div v-if="key==='allowed'" class="options">
          <label v-for="(scene,k) in data.tools[name].scenes" :key="k">
            <input v-if="draft.allowed!==null" type="checkbox" v-model="draft.allowed" :value="k">
            {{scene.title}} · 具名审批 {{scene.required}} 人
          </label>
        </div>
        <div v-else class="options">
          <label v-for="m in data.roles[key.slice(0,-1)]" :key="m">
            <input v-if="draft[key]!==null" type="checkbox" v-model="draft[key]" :value="m">{{m}}
          </label>
          <small v-if="!data.roles[key.slice(0,-1)].length">当前没有具名成员</small>
        </div>
        <strong v-if="draft[key]?.length===0">未勾选，保存后将禁止调用</strong>
      </div>
      <strong v-if="shortfalls.length" role="alert">{{shortfalls.join('、')}} · 排除提交人后，部分申请没有足够的复核人。请检查授权范围。</strong>
      <div class="line"><small role="status">{{saved||'执行前重新检查权限。超时返回的本地写入会回滚。'}}</small>
        <button class="primary" :disabled="busy">保存工具策略</button></div>
    </form>
    <h2>最近操作</h2>
    <small v-if="!data.recent.length">尚无执行或策略变更记录</small>
    <div class="history">
      <details v-for="r in data.recent" :key="r.seq">
        <summary>{{r.job?'任务 '+r.job:r.detail.tool}} · {{outcome(r)}}　<small>{{r.detail.reason||r.detail.result||'版本 '+r.detail.revision}}</small></summary>
        <p>{{r.at}} UTC · 操作人 {{r.actor}} <span v-if="r.owner"> · 提交人 {{r.owner}}</span>
          <span v-if="r.detail.duration_ms!=null"> · {{r.detail.duration_ms}} 毫秒</span></p>
        <p v-for="run in r.detail.sandbox" :key="run.run" class="run">
          {{run.tool}} · {{states[run.state]}} · {{run.elapsed_ms}} / {{run.limit_ms}} 毫秒 · {{cleanup[run.cleanup]}}
          <small v-if="run.cpu_us!=null"> · CPU {{run.cpu_us/1000}} 毫秒 · 峰值 {{(run.rss_kib/1024).toFixed(1)}} MiB</small>
          <small v-if="run.cleanup==='unconfirmed'"> · agent-{{run.run}}</small>
        </p>
      </details>
    </div>
  </div>
</details>
</template>
<style scoped>
.toolbox{background:#17343f;padding:20px 24px;border:0;border-radius:12px;margin:12px 0}
.toolbox>summary{color:#9af0cc;font-size:19px;font-weight:650}
h2{font-size:17px;margin:16px 0 8px}
form{grid-template-columns:1fr;gap:12px;margin:12px 0}
.fields,.scope{display:grid;grid-template-columns:2fr 1fr 1fr;gap:16px;align-items:center}
.scope{grid-template-columns:minmax(220px,30%) 1fr;border-top:1px solid #385965;padding-top:10px}
.options,.options label{display:flex;align-items:center;gap:10px;flex-wrap:wrap;overflow-wrap:anywhere}
.options{gap:20px}
.options input{width:18px;height:18px;margin:0;accent-color:#9af0cc}
strong{color:#ffd89b;grid-column:1/-1}
.run{overflow-wrap:anywhere}
.history{max-height:285px;overflow:auto}
@media(max-width:720px){.fields,.scope{grid-template-columns:1fr;gap:10px}.toolbox{padding:15px}.line{flex-wrap:wrap}}
</style>
