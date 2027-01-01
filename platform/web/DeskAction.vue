<script setup>
import {computed,ref,onMounted} from 'vue'
import {extract,valid} from './intake.mjs'
import config from '../../business/connectors.json'
import desk from '../../business/intent_desk.json'
const props=defineProps({kind:String,text:String,versions:Array,api:Function,jobs:Array})
const emit=defineEmits(['done','busy'])
const error=ref(''), loading=ref(false),hits=ref([]),usage=ref(null),forms=ref([]),chosen=ref(null)
const offline=!props.api
const titles={lookup:'知识库查询',usage:'会议室使用率',withdraw:'撤回待审批申请',book:'预约申请',repair:'设备报修',bundle:'预约申请与通知草稿',clarify:'请再确认一下'}
const pending=computed(()=>props.jobs.filter(j=>j.status==='pending'&&j.approval.self&&
 (!desk.signals.room.some(w=>props.text.includes(w))||j.spec.key===desk.templates.book.key)))
const preview=computed(()=>forms.value.length===2?[desk.noticePrefix,...forms.value[0].values,forms.value[1].values[0]].map(x=>x.trim()).join(' · '):'')
const ready=computed(()=>preview.value.length<=100&&forms.value.length&&forms.value.every(v=>v.spec.fields.every((f,i)=>valid(f,v.values[i]))))
function draft(name){
  const template=desk.templates[name]
  const live=props.versions.find(v=>v.spec.key===template.key)
  if(!live&&!offline)throw Error('暂时不能办理「'+template.title+'」，请核对发布版本或提交权限。')
  const {spec,revision}=live||{spec:template,revision:1}
  if(spec.tool!==template.tool)throw Error('当前业务工具与模板不一致，请手动核对后办理。')
  const values=extract(props.text,spec)
  if(name==='repair'&&spec.fields[0].name===template.fields[0].name)values[0]=props.text
  if(name==='notify'&&spec.fields[0].name===template.fields[0].name)values[0]=desk.noticeBody
  return {spec,revision,values}
}
async function run(fn){
  if(loading.value)return
  loading.value=true
  emit('busy',true)
  error.value=''
  try{await fn()}catch(e){error.value=e.message}finally{loading.value=false;emit('busy',false)}
}
onMounted(()=>run(async()=>{
  if(props.kind==='lookup'){
    hits.value=offline?(props.text.includes(desk.sample.topic)?[{source:desk.sample.source,line:1,text:desk.sample.answer}]:[]):(await props.api('/studio/lookup',{text:props.text},'PUT')).hits
  }else if(props.kind==='usage'){
    if(offline){
      const {hours,month}=desk.sample
      const [used,total]=hours.reduce(([a,b],[x,y])=>[a+x,b+y],[0,0])
      usage.value={month,source:'模拟使用时段',rooms:hours.length,used,total,rate:100*used/total}
    }else usage.value=await props.api('/studio/usage')
  }else if(['book','repair','bundle'].includes(props.kind)){
    forms.value=(props.kind==='bundle'?['book','notify']:[props.kind]).map(draft)
  }
}))
function submit(){
  if(!ready.value)return
  run(async()=>{
    const items=forms.value.map(({spec,revision,values})=>({key:spec.key,revision,values:Object.fromEntries(spec.fields.map((f,i)=>[f.name,values[i].trim()]))}))
    if(offline){emit('done',{forms:forms.value});return}
    const ids=items.length===2?(await props.api('/studio/bundle',{items,preview:preview.value},'PUT')).jobs:[(await props.api('/studio/submit',items[0],'PUT')).job]
    emit('done',{ids})
  })
}
function withdraw(){
  if(!chosen.value)return
  run(async()=>{
    const {job,spec,approval}=chosen.value
    if(!offline)await props.api('/studio/withdraw',{job,revision:spec.revision,approved:approval.approved},'PUT')
    emit('done',{withdrawn:job})
  })
}
</script>
<template>
<div class="deskAction">
  <strong>{{titles[kind]}}</strong>
  <p v-if="loading" role="status">正在核对…</p>
  <p v-else-if="error&&!forms.length" role="alert">{{error}}</p>
  <template v-else-if="kind==='lookup'">
    <p v-if="!hits.length">没有找到可引用的资料，请核对关键词。未提交申请。</p>
    <div v-for="hit in hits" :key="hit.source+hit.line"><p class="answer">{{hit.text}}</p><small>{{hit.source}} · 第 {{hit.line}} 行</small></div>
    <p v-if="hits.length">仅查看资料，未提交申请。</p>
  </template>
  <template v-else-if="kind==='usage'&&usage">
    <p>{{usage.month}} · {{usage.source}}</p>
    <p class="answer">{{usage.rate===null?'暂无可核对的数据':usage.rate+'%'}}</p>
    <small v-if="usage.total">{{usage.rooms}} 间会议室 · 实际使用 {{usage.used}} 小时 ÷ 可用 {{usage.total}} 小时</small>
  </template>
  <template v-else-if="kind==='withdraw'">
    <p>请核对单号和日期。仅撤回选中的待审批申请，关联单保持原状。</p>
    <p v-if="!pending.length">当前列表没有可撤回的申请。已执行的工单需联系负责人处理。</p>
    <label v-for="j in pending" :key="j.job" class="option"><input type="radio" v-model="chosen" :value="j">#{{j.job}} · {{j.text}} · 已通过 {{j.approval.approved}} 票</label>
    <button v-if="pending.length" :disabled="!chosen" @click="withdraw">{{offline?'模拟撤回':'确认撤回'}}{{chosen?' #'+chosen.job:''}}</button>
  </template>
  <p v-else-if="kind==='clarify'">请分别说明要查资料、办理还是撤回。使用率目前支持查询上个月的整体数据。未提交申请。</p>
  <template v-else>
    <div v-for="(v,n) in forms" :key="v.spec.key" class="draft">
      <b>{{n+1}} · {{v.spec.title}} · v{{v.revision}}</b>
      <div class="fields">
        <label v-for="(f,i) in v.spec.fields" :key="i">{{f.name}}
          <input v-model="v.values[i]" maxlength="100" :type="f.kind==='date'?'date':'text'" :placeholder="'例如 '+f.example">
        </label>
      </div>
      <p v-if="n===1" class="mint">草稿全文 · {{preview}}</p>
      <p v-if="n===1&&preview.length>100" role="alert">草稿超过 100 字，请缩短内容。</p>
      <p>{{v.spec.policy}}</p>
      <small v-if="v.spec.connector">后续投递 · {{config.catalog[v.spec.connector].title}} · {{config.catalog[v.spec.connector].mode}}</small>
      <small>至少 {{v.spec.approvals}} 人审批 · {{v.spec.tool==='note'?'登记备注':'创建工单'}} · {{v.spec.model||'仅校验字段'}}</small>
    </div>
    <p v-if="error" role="alert">{{error}}</p>
    <button class="primary" :disabled="!ready" @click="submit">{{offline?'模拟确认':'确认提交'}}{{forms.length===2?'两项，分别审批':''}}</button>
  </template>
</div>
</template>
<style scoped>
.deskAction{border-top:1px solid #52707b;margin-top:16px;padding-top:16px}
.answer{font-size:20px;color:#eef9f5;margin:12px 0}
.draft{margin-top:14px;padding:14px 0;border-top:1px solid #385965}
.fields{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:12px;margin-top:10px}
label{min-width:0;display:block}.option{white-space:pre-line;cursor:pointer;padding:12px 0;border-top:1px solid #52707b}
.option input{display:inline;width:auto;margin:0 10px 0 0}
input{background:#10232b;color:#eef9f5;border-color:#72949c;padding:10px}
button{min-height:44px}
@media(max-width:550px){button{width:100%}}
</style>
