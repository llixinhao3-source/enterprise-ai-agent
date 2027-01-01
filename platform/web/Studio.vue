<script setup>
import StudioTrace from './StudioTrace.vue'
import Connectors from './Connectors.vue'
import config from '../../business/connectors.json'
import desk from '../../business/intent_desk.json'
import Intake from './Intake.vue'
import {computed,ref,watch,nextTick} from 'vue'
const props=defineProps({role:String,api:Function,example:Object,phrase:String,diagnostics:Array,recovery:Object,samples:Object})
const offline=!!props.example, admin=props.role==='admin'
const copy=x=>JSON.parse(JSON.stringify(x))
const field=()=>({name:'',kind:'text',example:''})
const blank=()=>({connector:'',title:'',key:'',fields:[field()],policy:'',risk:'normal',approvals:1,submitter:'',model:'',tool:'ticket'})
const draft=ref(copy(props.example||blank())), data=ref({versions:[],jobs:[],members:offline?['sam','other']:[],models:[]})
draft.value.connector??=''
const enabled=computed(()=>Object.keys(config.catalog).filter(k=>data.value.registry?.[k]?.enabled))
function toggle(name,on){
  run(async()=>{
    const revision=data.value.registry?.[name]?.revision||0
    data.value.registry=offline?{...data.value.registry,[name]:{enabled:on,revision:revision+1}}:
      await props.api('/studio/register',{name,enabled:on,revision},'PUT')
    report.value=null
  })
}
function schedule(payload){
  run(async()=>{
    await props.api('/studio/schedule',payload,'PUT')
    await refresh()
  })
}
function deliver(r,outage){
  run(async()=>{
    await props.api('/studio/deliver',{job:r.job,expected:r.attempts,outage},'PUT')
    await refresh()
  })
}
const selected=ref(''), report=ref(null), error=ref(''), notice=ref(''), busy=ref(false), answers=ref([])
const vocab={aliases:'业务别名',terms:'专业术语',phrases:'典型问法',exclusions:'排除词'}
const words=ref({})
function loadWords(){
  words.value=Object.fromEntries(Object.keys(vocab).map(k=>[k,(draft.value[k]||[]).join('，')]))
}
loadWords()
const latest=computed(()=>data.value.versions.filter((v,i,a)=>a.findIndex(x=>x.spec.key===v.spec.key)===i))
const intakeVersions=computed(()=>offline&&!latest.value.length?[{spec:props.example,revision:1}]:latest.value)
const history=computed(()=>data.value.versions.filter(v=>v.spec.key===selected.value))
const revision=ref(0), loaded=ref(false)
const toolName=k=>k==='ticket'?'创建工单':'登记备注'
function useTemplate(template){
  if(latest.value.some(v=>v.spec.key===template.key)){choose(template.key);return}
  selected.value=''
  revision.value=0
  draft.value={connector:'',...copy(template)}
  loadWords()
}
const status={withdrawn:'已撤回',pending:'等待审批',done:'已执行',failed:'执行失败',rejected:'已退回'}
watch([draft,words],()=>{report.value=null;notice.value='';error.value=''},{deep:true,flush:'sync'})
function choose(key){
  selected.value=key
  revision.value=history.value[0]?.revision||0
  draft.value={connector:'',...copy(history.value[0]?.spec||blank())}
  loadWords()
  answers.value=[]
}
async function run(fn){
  if(busy.value)return
  error.value=notice.value=''
  busy.value=true
  try{await fn()}catch(e){error.value=e.message}finally{busy.value=false}
}
async function refresh(){
  if(!offline)data.value=await props.api('/studio')
  loaded.value=true
  if(!admin)choose(history.value.length?selected.value:latest.value[0]?.spec.key||'')
}
const root=ref(null),personal=ref('all')
const visibleJobs=computed(()=>roleFilter(data.value.jobs))
async function refreshProgress(){
  const updated=await props.api('/studio')
  data.value.jobs=updated.jobs
}
function roleFilter(jobs){
  if(props.role!=='submitter'||personal.value==='all')return jobs
  return jobs.filter(j=>personal.value==='pending'?j.status==='pending':j.status!=='pending')
}
function reveal(){
  run(async()=>{
    await refresh()
    root.value.open=true
    await nextTick()
    const panel=root.value.querySelector('.studioTrace')
    panel.open=true
    panel.querySelector('summary').focus()
    panel.scrollIntoView()
  })
}
defineExpose({reveal})
function simulate(s){
  const tests=[]
  const test=(name,ok)=>tests.push({name,ok})
  const names=s.fields.map(f=>f.name)
  const valid=(f,v)=>!!v.trim() && (f.kind==='text'||(f.kind==='integer'?/^[1-9]\d{0,8}$/.test(v):/^\d{4}-\d\d-\d\d$/.test(v)&&Number.isFinite(Date.parse(v))&&new Date(v).toISOString().slice(0,10)===v&&+v.slice(0,4)>0))
  test('示例申请通过，字段名唯一',new Set(names).size===names.length&&s.fields.every(f=>valid(f,f.example)))
  for(const f of s.fields){
    test('拒绝缺失的'+f.name,!valid(f,''))
    test('拒绝错误的'+f.name,!valid(f,f.kind==='text'?' ':'-1'))
  }
  test('高风险须双人审批',s.risk!=='high'||s.approvals===2)
  test('模拟成员可提交和审批',!s.submitter||data.value.members.includes(s.submitter))
  test('已选择模拟工具',['note','ticket'].includes(s.tool))
  test('离线规则模式',!s.model)
  if(s.connector)test('连接器已启用且字段匹配',enabled.value.includes(s.connector)&&config.catalog[s.connector].fields.every(k=>names.includes(k)))
  return {passed:tests.every(t=>t.ok),tests,preview:[s.title,...s.fields.map(f=>f.name+'：'+f.example)].join('\n')}
}
function save(action,source){
  run(async()=>{
    const rev=revision.value
    const s=copy(source?.spec||draft.value)
    if(!source)for(const key of Object.keys(vocab)){
      const list=words.value[key].split(/[,，、]/).map(x=>x.trim()).filter(Boolean)
      const [limit,len]=key==='phrases'?[3,60]:[5,24]
      if(list.length>limit||list.some(x=>[...x].length<2||[...x].length>len))throw Error(vocab[key]+'最多 '+limit+' 项，每项 2 至 '+len+' 字。')
      s[key]=[...new Set(list)]
    }
    if(!selected.value&&latest.value.some(v=>v.spec.key===s.key))throw Error('业务编码已使用，请选择已有业务或更换编码。')
    const body=source?{key:s.key,source:source.revision,revision:rev}:{spec:s,revision:rev}
    const result=offline?simulate(s):await props.api('/studio/'+action,body,'PUT')
    if(action==='preview'||!result.passed){report.value=result;return}
    if(offline)data.value.versions.unshift({spec:s,revision:rev+1,source:source?.revision})
    await refresh()
    choose(s.key)
    notice.value=(source?'已恢复 v'+source.revision+'，':'')+'当前生效 v'+revision.value
  })
}
function send(action,body){
  run(async()=>{
    const res=await props.api('/studio/'+action,body,'PUT')
    await refresh()
    if(action==='submit')personal.value='all'
    notice.value=action==='submit'?'已提交申请 #'+res.job:'已记录审批意见'
  })
}
async function submitted(job){
  personal.value='all'
  await run(refresh)
  notice.value=typeof job==='string'?job:'已提交申请 #'+job+'，等待审批。'
}
function submit(){
  send('submit',{key:selected.value,revision:revision.value,values:Object.fromEntries(draft.value.fields.map((f,i)=>[f.name,answers.value[i]]))})
}
</script>
<template>
<details ref="root" class="studio" @toggle="e=>e.target.open&&!loaded&&run(refresh)">
  <summary><b>{{offline?'一句话办事 · 业务配置中心':admin?'业务配置中心':role==='submitter'?'提交业务申请':'业务审批'}}</b> <small>{{offline?'离线试配 · 仅本页有效':'部门工作台'}}</small></summary>
  <fieldset :disabled="busy">
    <Intake v-if="offline||role==='submitter'"
      :versions="intakeVersions" :jobs="data.jobs"
      :example="phrase" :api="api" :suggest="data.suggest" @submitted="submitted"/>
    <StudioTrace v-if="admin" :offline="offline" :rows="diagnostics||data.diagnostics||[]" @refresh="run(refresh)"/>
    <Connectors v-if="admin" :samples="samples" :recovery="recovery" :scheduler="data.scheduler" @schedule="schedule" :registry="data.registry" :transfers="data.transfers"
      @toggle="toggle" @deliver="deliver" @refresh="run(refresh)"/>
    <h3 v-if="offline">管理模拟业务</h3>
    <h3 v-if="role==='submitter'&&latest.length">手动填表</h3>
    <div class="row">
      <label v-if="role!=='reviewer'">选择业务
        <select :value="selected" @change="choose($event.target.value)">
          <option value="" v-if="admin">新建业务</option>
          <option v-for="v in latest" :key="v.spec.key" :value="v.spec.key">{{v.spec.title}} · v{{v.revision}}</option>
        </select>
      </label>
      <button v-if="!offline" type="button" @click="run(async()=>{await refresh();if(admin&&selected)choose(selected)})">{{admin&&selected?'重载当前版本':'刷新列表'}}</button>
    </div>
    <div v-if="admin" class="templates">
      <small>从模板开始</small>
      <button type="button" v-for="t in desk.templates" :key="t.key" @click="useTemplate(t)">{{t.title}}</button>
    </div>
    <form v-if="admin" @submit.prevent="save('preview')">
      <div>
        <h3>申请表</h3>
        <div class="pair">
          <label>业务名称<input required maxlength="48" v-model.trim="draft.title"></label>
          <label>业务编码<input required :readonly="!!selected" pattern="[a-z][a-z0-9_]{1,31}" title="2 到 32 位小写字母、数字或下划线，以字母开头" v-model.trim="draft.key"></label>
        </div>
        <div v-for="(f,i) in draft.fields" :key="i" class="fields">
          <label>字段 {{i+1}}<input required maxlength="24" pattern="[^：:]+" v-model.trim="f.name"></label>
          <label>类型<select v-model="f.kind"><option value="text">文本</option><option value="integer">正整数</option><option value="date">日期</option></select></label>
          <label>示例值<input required maxlength="100" :placeholder="f.kind==='date'?'YYYY-MM-DD':''" v-model.trim="f.example"></label>
          <button type="button" :aria-label="'移除字段 '+(i+1)" :disabled="draft.fields.length===1" @click="draft.fields.splice(i,1)">移除</button>
        </div>
        <button class="link" type="button" :disabled="draft.fields.length>=6" @click="draft.fields.push(field())">＋ 添加必填字段</button>
      </div>
      <div>
        <h3>办理规则</h3>
        <div class="pair">
          <label>风险<select v-model="draft.risk"><option value="normal">常规</option><option value="high">高风险</option></select></label>
          <label>审批方式<select v-model="draft.approvals"><option :value="1">单人审批</option><option :value="2">双人会签</option></select></label>
          <label>允许提交<select v-model="draft.submitter"><option value="">所有获准提交人</option><option v-for="m in data.members" :key="m">{{m}}</option></select></label>
          <label>通过后执行<select v-model="draft.tool"><option value="ticket">创建工单</option><option value="note">登记备注</option></select></label>
        </div>
        <label>审批执行后接入
          <select v-model="draft.connector" class="binding">
            <option value="">仅执行本地动作</option>
            <option v-if="draft.connector&&!enabled.includes(draft.connector)" :value="draft.connector" disabled>当前绑定已停用</option>
            <option v-for="k in enabled" :value="k" :key="k">{{config.catalog[k].title}} · {{config.catalog[k].mode}}</option>
          </select>
        </label>
        <small v-if="draft.connector">{{config.catalog[draft.connector].description}} {{config.catalog[draft.connector].fields.join('、')}}</small>
        <label>预审模型<select v-model="draft.model"><option value="">仅校验字段</option><option v-for="m in data.models" :key="m">{{m}}</option></select></label>
        <label>办理依据<textarea required maxlength="800" rows="3" v-model.trim="draft.policy"></textarea></label>
      </div>
      <div class="wide">
        <h3>员工常用说法</h3>
        <p>选填，用逗号分隔。典型问法最多三条，其他各五项。原话含排除词时，跳过这项业务。</p>
        <div class="pair">
          <label v-for="(label,key) in vocab" :key="key">{{label}}
            <input v-model="words[key]" :placeholder="key==='exclusions'?'例如 维修，报修':'每项至少两个字'">
          </label>
        </div>
      </div>
      <div class="wide">
        <p>{{offline?'模拟发布不会写入部门工作台，刷新页面后清空。':'预检只检查配置和模型路由。提交时才会调用所选模型。'}}</p>
        <template v-if="report">
          <strong :class="{gold:!report.passed}">{{report.tests.filter(t=>t.ok).length}} / {{report.tests.length}} 项通过</strong>
          <p role="alert" v-for="t in report.tests.filter(t=>!t.ok)" :key="t.name">{{t.name}}</p>
          <pre>{{report.preview}}</pre>
          <details><summary>逐项查看</summary><div v-for="(t,i) in report.tests" :key="i">{{t.ok?'通过':'未通过'}} · {{t.name}}</div></details>
        </template>
        <button v-if="report?.passed" type="button" class="primary publish" @click="save('publish')">{{offline?'模拟发布':'发布'}} v{{revision+1}}</button>
        <button v-else class="primary" type="submit">生成测试并预检</button>
      </div>
    </form>
    <form v-if="role==='submitter'&&selected" @submit.prevent="submit">
      <label v-for="(f,i) in draft.fields" :key="i">{{f.name}}<input required maxlength="100" v-model="answers[i]" :type="f.kind==='date'?'date':'text'" :placeholder="'例如 '+f.example"></label>
      <div class="wide"><p>{{draft.policy}} · {{draft.approvals}} 人审批起 · {{toolName(draft.tool)}} {{draft.connector?'→ '+config.catalog[draft.connector].title+'（'+config.catalog[draft.connector].mode+'）':''}} · {{draft.model||'仅校验字段'}}</p><button class="primary">提交申请</button></div>
    </form>
    <p role="status">{{busy?'处理中…':notice}}</p><p v-if="error" role="alert">{{error}}</p>
    <template v-if="admin">
      <div v-for="v in history.slice(1)" :key="v.revision" class="row">
        <span>v{{v.revision}} · {{v.spec.title}} · {{v.spec.approvals}} 人审批 · {{toolName(v.spec.tool)}}</span>
        <button class="restore" @click="save('restore',v)">恢复为 v{{revision+1}}</button>
      </div>
    </template>
    <p v-if="!admin&&!data.jobs.length&&!selected">暂无可办理的申请</p>
    <div v-if="role==='submitter'" class="personal">
      <h3>我的申请 · 当前 {{data.jobs.length}} 笔</h3>
      <div class="templates">
        <button v-for="(name,k) in {all:'全部',pending:'等待审批',other:'处理结果'}" :key="k" :aria-pressed="personal===k" @click="personal=k">{{name}}</button>
        <button @click="run(refreshProgress)">刷新进度</button>
      </div>
      <p v-if="!visibleJobs.length">当前没有符合条件的申请。</p>
    </div>
    <details v-for="j in visibleJobs" class="jobRow" :key="j.job">
      <summary>#{{j.job}} {{j.spec.title}} · v{{j.spec.revision}} · {{j.transfer?'本地已完成 · '+({ready:'待投递',retry:'待重试',done:'投递完成',failed:'投递失败',blocked:'业务冲突'})[j.transfer.state]:status[j.status]||j.status}}</summary>
      <p v-if="role==='submitter'&&j.status==='pending'">还需 {{j.approval.required-j.approval.approved}} 票，审批通过后执行。</p>
      <pre>{{j.text}}</pre>
      <p>{{j.spec.policy}} · {{toolName(j.spec.tool)}} · {{j.spec.model||'仅校验字段'}}</p>
      <p v-if="j.spec.connector">{{config.catalog[j.spec.connector].title}} · {{config.catalog[j.spec.connector].mode}} · {{j.transfer?.detail|| (j.transfer?'待投递':'尚未投递')}}</p>
      <p>{{j.approval.owner}} 提交 · 已通过 {{j.approval.approved}} / {{j.approval.required}} 票</p>
      <div class="row" v-if="role==='reviewer'&&j.status==='pending'&&!j.approval.self&&!j.approval.voted">
        <button @click="send('vote',{job:j.job,approved:false})">退回</button>
        <button class="primary" @click="send('vote',{job:j.job,approved:true})">通过</button>
      </div>
    </details>
  </fieldset>
</details>
</template>
<style scoped>
.personal{margin:24px 0 14px}.personal button[aria-pressed=true]{background:#9af0cc;color:#10232b}
.templates{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:14px}.templates button{font-size:14px}
.studio{margin:24px 0;border-block:1px solid #52707b;padding:18px 0;overflow-wrap:anywhere}
.studio>summary{font-size:20px}.studio small{margin-left:12px}
fieldset{border:0;min-width:0;margin:0;padding:0}
.row,.pair,.fields,form{display:grid;gap:12px;align-items:end}
.row{grid-template-columns:minmax(0,1fr) auto;margin-top:16px;align-items:center}
.row label{max-width:365px}.pair{grid-template-columns:repeat(2,minmax(0,1fr))}
form{grid-template-columns:minmax(0,1.25fr) minmax(0,1fr);gap:12px 36px;align-items:start;margin:12px 0}
.fields{grid-template-columns:1fr 112px 1.25fr auto;margin:14px 0}
label{display:block;min-width:0}form>div>label{margin-top:12px}
h3{color:#9af0cc;margin:12px 0}
.wide{grid-column:1/-1;border-top:1px solid #385965;padding-top:8px}
pre{white-space:pre-wrap;font:inherit;border-left:3px solid #9af0cc;padding-left:14px}
button{min-height:44px}.link{padding-left:0;color:#9af0cc}
input,select,textarea{padding:9px;color:#eef9f5}
@media(max-width:990px){form{grid-template-columns:1fr}.fields{grid-template-columns:1fr 1fr;border-top:1px solid #385965;padding-top:12px}}
@media(max-width:520px){.studio small{display:block;margin:5px 0}.pair,.row{grid-template-columns:1fr}.fields{grid-template-columns:1.25fr 1fr}}
</style>
