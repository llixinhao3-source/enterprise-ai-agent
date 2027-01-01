<script setup>
import {ref,computed,watch} from 'vue'
const props=defineProps(['api','run','busy','offline'])
const pending=ref(false),templates=ref(null),scene=ref('support'),extra=ref([])
const approvals=ref(1),target=ref(90),samples=ref(10),result=ref(null)
const current=computed(()=>templates.value?.[scene.value])
const tools={note:'保存笔记',ticket:'建立工单',shipment:'登记运输异常',report:'统计数量'}
const names=keys=>keys.length?keys.map(k=>tools[k]||k).join(' → '):'暂停办理'
const status=computed(()=>current.value?.history.find(x=>x.revision===result.value?.revision))
const route='/solution-delivery'
function select(){
  const last=current.value.history[0]
  extra.value=last?[...last.extra]:Object.keys(current.value.extras)
  approvals.value=Math.max(last?.approvals||1,current.value.minimum)
  target.value=last?.target||90
  samples.value=last?.samples||10
  result.value=null
}
async function load(){
  templates.value=await props.api(route)
  select()
}
watch([pending,()=>props.busy],([open,busy])=>{
  if(open&&!busy){pending.value=false;props.run(load)}
})
watch([extra,approvals,target,samples],()=>{result.value=null})
function check(action){
  props.run(async()=>{
    const form={action,scene:scene.value,expected:current.value.expected,
      extra:extra.value,approvals:approvals.value,target:target.value,samples:samples.value}
    const report=await props.api(route,form,'PUT')
    if(report.revision)templates.value=await props.api(route)
    else {
      const latest=current.value.history[0]
      if(latest&&latest.revision===form.expected&&latest.approvals===form.approvals&&
         latest.samples===form.samples&&latest.target===form.target&&
         latest.extra.join()===report.extra.join())report.revision=latest.revision
    }
    result.value=report
  })
}
function exportReport(){
  const t=current.value,r=result.value
  const summary=['# '+t.industry+' · '+t.title,props.offline?'离线模拟 · 未写入服务器':'部门工作台 · 规则检查快照',
    '导出时间 '+new Date().toISOString(),'责任组 '+t.owner,
    r.revision?'对应已保存版本 '+r.revision:'配置预检 · 未保存',
    '主步骤 '+tools[t.main],'按需执行 '+(r.extra.map(k=>t.labels[k]).join('、')||'无'),
    '独立审批 '+r.approvals+' 人 · 符合条件的提交人 '+r.eligible+' 人',
    '验收要求 至少 '+r.samples+' 单，办结率达到 '+r.target+'%',
    '## 预检结果',...r.tests.map(x=>'- '+(x.ok?'通过':'异常')+' · '+x.text+' → '+names(x.actual)),
    ...(r.blockers.length?r.blockers:['预检通过，未执行工具或调用模型。']),
    '## 分版本运行记录',...t.history.map(x=>'版本 '+x.revision+' · '+x.done+'/'+x.total+' 办结 · '+x.failed+' 失败 · 至少 '+x.samples+' 单且达到 '+x.target+'% · '+x.state),
    '仅统计明确使用对应版本提交的任务。办结率不能替代问题解决率。']
  const url=URL.createObjectURL(new Blob([summary.join('\n\n')+'\n'],{type:'text/markdown;charset=utf-8'}))
  const link=document.createElement('a')
  link.download='delivery-'+scene.value+'-'+(r.revision||'preview')+'.md'
  link.href=url;link.click()
  setTimeout(()=>URL.revokeObjectURL(url),1000)
}
</script>
<template>
<details class="delivery" @toggle="e=>pending=e.target.open&&!templates">
  <summary>业务方案交付</summary>
  <div v-if="templates">
    <div class="line">
      <p>{{offline?'离线演练 · 预检使用模拟部门样本，刷新后重置。':'交付版本需由员工明确选择，保存后不替换现有流程。'}}</p>
      <button type="button" class="link" :disabled="busy" @click="run(load)">刷新</button>
    </div>
    <div class="industries" role="group" aria-label="行业模板">
      <button v-for="(t,key) in templates" :key="key" :aria-pressed="key===scene" :disabled="busy"
        @click="scene=key;select()"><small>{{t.industry}}</small>{{t.title}}</button>
    </div>
    <form @submit.prevent="check('check')">
      <fieldset :disabled="busy">
        <legend>{{current.owner}} · {{tools[current.main]}}</legend>
        <small>勾选后仅在员工明确要求时执行。请求包含未启用的附加步骤时，整单暂停。</small>
        <label v-for="(label,key) in current.labels" :key="key" class="option">
          <input type="checkbox" :value="key" v-model="extra">{{label}}
        </label>
      </fieldset>
      <div class="criteria">
        <label>独立审批人数<select :disabled="busy" v-model="approvals">
          <option v-for="n in (offline?3:10)" :key="n" :value="n" :disabled="n<current.minimum">{{n}} 人</option>
        </select></label>
        <label>最低样本量（单）<input type="number" min="1" max="10000" required v-model="samples" :disabled="busy"></label>
        <label>目标办结率（%）<input type="number" min="1" max="100" required v-model="target" :disabled="busy"></label>
      </div>
      <div class="line">
        <small>最低 {{current.minimum}} 人审批，提交人不参与本单表决。</small>
        <button :class="{primary:!result}" :disabled="busy">检查交付条件</button>
      </div>
    </form>
    <div v-if="result" class="proof" aria-live="polite">
      <div class="line">
        <strong :class="{gold:result.blockers.length}">{{result.blockers.length?'暂不能交付':result.revision?(offline?'已模拟保存':'已保存')+'版本 '+result.revision:'预检通过'}} · {{result.tests.filter(x=>x.ok).length}} / {{result.tests.length}} 条样例通过</strong>
        <small>符合条件的提交人 {{result.eligible}} 人</small>
      </div>
      <p class="gold" v-for="reason in result.blockers" :key="reason">{{reason}}</p>
      <div v-for="row in result.tests" :key="row.text" class="sample">
        <span>{{row.text}}</span><b :class="{gold:!row.ok}">{{names(row.actual)}}</b>
      </div>
      <p>预检只核对场景规则、工具授权、当日额度与审批人选，不执行工具或模型。</p>
      <div class="line">
        <button type="button" @click="exportReport">导出交付报告</button>
        <button v-if="!result.blockers.length&&!result.revision" class="primary" :disabled="busy" @click="check('save')">{{offline?'模拟保存版本':'保存交付版本'}}</button>
        <small v-if="status">验收 · {{status.state}}</small>
      </div>
    </div>
    <div v-if="current.history.length" class="history">
      <h3>版本运行情况</h3>
      <div v-for="row in current.history" :key="row.revision" class="line">
        <b>版本 {{row.revision}} · {{row.state}}</b>
        <span>办结 {{row.done}} / {{row.total}} · 失败 {{row.failed}}</span>
        <small>至少 {{row.samples}} 单 · 目标 {{row.target}}%</small>
      </div>
      <small>按提交版本统计，包含等待审批和暂停的任务。刷新可更新状态。</small>
    </div>
  </div>
</details>
</template>
<style scoped>
.delivery{background:#17343f;padding:20px 24px;border:0;border-radius:12px;margin:12px 0;overflow-wrap:anywhere}
summary{color:#9af0cc;font-size:19px;font-weight:650}
.industries,.criteria{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}
.industries button{text-align:left;padding:12px;line-height:1.6}
.industries small{display:block}
.industries [aria-pressed=true]{background:#1c4948;border-color:#91eac9;color:#afffdf}
form{display:block;margin:18px 0}
fieldset,.proof,.history{min-width:0;margin:12px 0 0;padding:14px 0;border:0;border-top:1px solid #42606a}
legend{font-weight:650;padding-right:14px}
.option{display:flex;gap:10px;align-items:center;padding-top:10px;color:#edf9f7;font-size:16px}
.option input{width:18px;height:18px;accent-color:#9af0cc;margin:0}
.criteria{grid-template-columns:repeat(3,minmax(0,1fr));margin:6px 0 16px}
.sample{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;padding:10px 0;border-bottom:1px solid #345763;font-size:14px}
.sample b{color:#b7e0ee}
.history .line{margin:10px 0}
.history h3{margin:0}
@media(max-width:740px){.delivery{padding:14px}.industries{grid-template-columns:repeat(2,minmax(0,1fr))}.criteria{grid-template-columns:1fr}.line{gap:10px}.industries button{font-size:15px;padding:9px}}
</style>
