<script setup>
import {computed,ref,watch} from 'vue'
import config from '../../business/connectors.json'
import desk from '../../business/intent_desk.json'
import DeskAction from './DeskAction.vue'
import {dispatchIntent,route,extract,valid,monthDay} from './intake.mjs'
const props=defineProps({versions:Array,jobs:Array,api:Function,suggest:Boolean,example:String})
const emit=defineEmits(['submitted'])
const text=ref(props.example||''), picked=ref(null), values=ref([]), options=ref([])
const partial=ref(''),year=ref('')
function setYear(i,value){
  year.value=value
  values.value[i]=value+'-'+partial.value
}
const message=ref(''), busy=ref(false), canSuggest=ref(false), hint=ref('')
const missing=computed(()=>picked.value?.spec.fields.filter((f,i)=>!valid(f,values.value[i]))||[])
const kind=ref(''),demoJobs=ref([]),sample=ref('')
let serial=0
function tryExample(){
  text.value=sample.value
  sample.value=''
  start()
}
function finish({forms,ids,withdrawn}){
  busy.value=false
  text.value=''
  reset()
  if(withdrawn){
    if(!props.api)demoJobs.value=demoJobs.value.filter(j=>j.job!==withdrawn)
    message.value=(props.api?'已撤回':'模拟撤回')+'申请 #'+withdrawn
  }else{
    if(forms)ids=forms.map(({spec,revision,values})=>{
      const job=++serial
      demoJobs.value.push({job,status:'pending',approval:{self:true,approved:0},spec:{...spec,revision},text:[spec.title,...values].join(' · ')})
      return job
    })
    message.value=(props.api?'已提交':'模拟提交')+'申请 #'+ids.join('、#')+'，等待审批。'
  }
  if(props.api)emit('submitted',message.value)
}
function reset(){
  kind.value=''
  picked.value=null
  options.value=[]
  message.value=hint.value=''
  canSuggest.value=false
}
watch(text,reset,{flush:'sync'})
watch(()=>props.versions,reset)
function choose(v){
  reset()
  partial.value=monthDay(text.value,v.spec)
  year.value=""
  values.value=extract(text.value,v.spec)
  picked.value=v
}
function start(){
  reset()
  const intent=dispatchIntent(text.value,desk.signals)
  if(intent!=='form'){kind.value=intent;return}
  const result=route(text.value,props.versions)
  if(result.blocked){message.value='没有生成申请。请直接描述要办理的事项，取消或咨询请联系负责人。';return}
  if(result.matches.length===1)return choose(result.matches[0])
  if(!result.eligible.length){message.value='原话与当前业务的办理范围不符，请核实后手动填表。';return}
  options.value=result.matches.length?result.matches:result.eligible
  message.value=result.matches.length?'匹配到多项业务，请选择本次要办的一项。':'暂时没认出业务，请选择要办的事项。'
  canSuggest.value=!result.matches.length&&props.suggest
}
async function recommend(){
  busy.value=true
  try{
    const {candidate}=await props.api('/studio/suggest',{text:text.value},'PUT')
    const match=options.value.find(v=>v.spec.key===candidate?.key&&v.revision===candidate.revision)
    hint.value=match?.spec.key||''
    message.value=match?'模型给出了建议，请核对后选择。':'模型未找到合适的当前版本，请手动选择或刷新。'
    canSuggest.value=false
  }catch(e){message.value=e.message}finally{busy.value=false}
}
async function confirm(){
  if(busy.value||!picked.value||missing.value.length)return
  busy.value=true
  const {spec,revision}=picked.value
  try{
    const form={key:spec.key,revision,values:Object.fromEntries(spec.fields.map((f,i)=>[f.name,values.value[i].trim()]))}
    const res=props.api?await props.api('/studio/submit',form,'PUT'):null
    text.value=''
    reset()
    message.value=res?'已提交申请 #'+res.job+'，等待审批。':'模拟确认完成。没有创建工单。'
    if(res)emit('submitted',res.job)
  }catch(e){message.value=e.message}finally{busy.value=false}
}
</script>
<template>
<div class="intake">
  <fieldset :disabled="busy">
    <label v-if="!api" class="examples">试一条办公需求
      <select v-model="sample" @change="tryExample"><option value="" disabled>选择示例，查看如何处理</option>
        <option v-for="t in desk.examples" :key="t">{{t}}</option>
      </select>
    </label>
    <label>想办什么事？<textarea rows="2" maxlength="300" v-model="text" placeholder="说出业务、时间和数量，也可按字段名填写"></textarea></label>
    <div class="actions">
      <small>{{api?'先核对申请，确认后才会提交。':'离线试办 · 可使用下方模拟发布的业务'}}</small>
      <button v-if="!picked" type="button" class="primary parse" :disabled="!text.trim()" @click="start">识别需求</button>
      <button v-else type="button" @click="text=''">清空草稿</button>
    </div>
    <p role="status" v-if="message||busy">{{busy?'处理中…':message}}</p>
    <DeskAction v-if="kind" :key="kind+text" :kind="kind" :text="text" :versions="versions" :api="api" :jobs="api?jobs:demoJobs" @busy="v=>busy=v" @done="finish"/>
    <div class="choices" v-if="options.length">
      <button type="button" v-for="v in options" :key="v.spec.key" @click="choose(v)">{{v.spec.title}} · {{v.spec.key}} {{hint===v.spec.key?'（模型推荐）':''}}</button>
      <button v-if="canSuggest" type="button" @click="recommend">将原话交给模型推荐</button>
    </div>
    <div v-if="picked" class="preview">
      <strong>{{picked.spec.title}} · v{{picked.revision}}</strong>
      <p aria-live="polite" :class="{gold:missing.length}">{{partial&&missing.some(f=>f.kind==='date')?(year.length===4?'该日期无效，请检查年份或修改月日。':partial.replace('-','月')+'日是哪一年？'):missing.length?'请补全或修正'+missing.map(f=>f.name+(f.kind==='date'?'（含年份）':f.kind==='integer'?'（正整数）':'')).join('、'):'请核对以下内容和办理依据。'}}</p>
      <div class="inputs">
        <div v-for="(f,i) in picked.spec.fields" :key="i">
          <template v-if="partial&&f.kind==='date'">
            <label>{{f.name}} · {{partial.replace('-','月')}}日
              <input inputmode="numeric" placeholder="请输入四位年份" maxlength="4" :value="year" @input="setYear(i,$event.target.value)">
            </label>
            <button type="button" class="link" @click="partial='';values[i]=''">修改完整日期</button>
          </template>
          <label v-else>{{f.name}}
          <input :type="f.kind==='date'?'date':'text'" :inputmode="f.kind==='integer'?'numeric':undefined" maxlength="100" v-model="values[i]">
          </label>
        </div>
      </div>
      <p>{{picked.spec.policy}}</p>
      <small v-if="picked.spec.connector">后续投递 · {{config.catalog[picked.spec.connector].title}} · {{config.catalog[picked.spec.connector].mode}}</small>
      <div class="actions">
        <small>{{picked.spec.risk==='high'?'高风险':'常规'}} · 至少 {{picked.spec.approvals}} 人审批 · {{picked.spec.tool==='ticket'?'创建工单':'登记备注'}} · {{picked.spec.model||'仅校验字段'}}</small>
        <button type="button" class="primary confirm" :disabled="!!missing.length" @click="confirm">{{api?'确认提交':'模拟确认'}}</button>
      </div>
    </div>
  </fieldset>
</div>
</template>
<style scoped>
.examples{margin-bottom:14px}.examples select{max-width:100%;text-overflow:ellipsis}.intake{margin:16px 0 24px;padding:18px;background:#16353f;border-radius:10px;overflow-wrap:anywhere}
fieldset{padding:0;min-width:0;border:0;margin:0}
label{display:block;min-width:0}
textarea,input{background:#10232b;color:#eef9f5;border-color:#72949c;max-width:100%;padding:10px}
textarea{margin-bottom:10px}
.actions,.choices{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px}
.choices{justify-content:start}
.preview{border-top:1px solid #52707b;margin-top:18px;padding-top:18px}
.inputs{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,210px),1fr));gap:12px}
.link{padding-left:0;color:#9af0cc;text-align:left}.inputs>div{min-width:0}
button{min-height:44px;max-width:100%}
[role=status]{color:#ffd19b}
@media(max-width:560px){.intake{padding:14px}button{width:100%}}
</style>
