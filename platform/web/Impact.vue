<script setup>
import {computed,ref} from 'vue'
import {metrics,calculate,money,note,report,valid,basis,ratio,decision,modelRows,modelNote,deliveryNote} from './impact.mjs'
const props=defineProps(['api','busy','run','sample'])
const data=ref(props.sample),period=ref(props.sample?.period||''),index=ref(0)
const rate=ref(''),fees=ref([]),confirmed=ref(false)
function reset(){
  rate.value=props.sample?60:''
  fees.value=props.sample?[[160,80],[160,40]]:[['',''],['','']]
}
reset()
const dept=computed(()=>data.value?.departments[index.value])
const current=computed(()=>dept.value.months[1])
const months=computed(()=>dept.value.months.map(m=>basis(m,confirmed.value)))
const mix=computed(()=>current.value.delivery)
const models=computed(()=>modelRows(current.value))
const columns=computed(()=>months.value.map((m,i)=>metrics(m,rate.value,...fees.value[i])))
const amounts=computed(()=>months.value.map((m,i)=>calculate(m,rate.value,...fees.value[i])))
const delta=computed(()=>amounts.value.some(x=>x.net===null)?null:amounts.value[1].net-amounts.value[0].net)
const ready=computed(()=>[rate.value,...fees.value.flat()].every(valid))
async function load(){
  const result=await props.api('/operations/impact'+(period.value?'?period='+period.value:''))
  data.value=result;period.value=result.period;index.value=0;reset()
}
function selectScope(i,scope){
  if(!data.value?.departments[i])return
  if(index.value!==i||props.sample){index.value=i;reset()}
  confirmed.value=scope
}
const root=ref(null)
function reveal(report,options){
  if(data.value?.period!==report.period)reset()
  data.value=report
  period.value=report.period
  selectScope(options.index,options.resolved)
  root.value.open=true
  root.value.querySelector('summary').focus()
  root.value.scrollIntoView()
}
defineExpose({selectScope,reveal})
function download(){
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([report(dept.value,rate.value,fees.value,!!props.sample)],{type:'text/plain;charset=utf-8'}))
  a.download='impact-'+data.value.period+'.txt';a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
</script>
<template>
<details ref="root" class="impact" :open="!!sample" @toggle="e=>{if(e.target.open&&!data&&!busy)run(load)}">
  <summary>V11.9 · 部门 AI 业务价值</summary>
  <form v-if="!sample" @submit.prevent="run(load)">
    <input type="month" v-model="period" aria-label="报告月份" min="2000-01" max="2099-12" required>
    <button :disabled="busy">加载月报</button>
  </form>
  <template v-if="data">
    <p>{{sample?'合成示例 · 金额均为可调整的假设':'按部门授权查看 · 参数只在本地使用'}}。切换部门会重置估算参数。</p>
    <div class="tabs">
      <button v-for="(d,i) in data.departments" :key="d.department" :aria-pressed="i===index" @click="()=>{if(i!==index){index=i;reset()}}">{{d.department}}</button>
    </div>
    <p v-if="dept.unavailable">该部门数据暂不可用。</p>
    <template v-else>
      <div class="scopeBar" aria-label="工时口径">
        <button :aria-pressed="!confirmed" @click="confirmed=false">全部配对 · {{current.pairs}} 单</button>
        <button :aria-pressed="confirmed" @click="confirmed=true">确认已解决 · {{current.confirmed.pairs}} 单</button>
      </div>
      <small>两个月使用相同工时口径，均扣除各月全部投入。下载月报包含两种口径。</small>
      <div class="headline">
        <div>{{data.period}} 估算净收益<strong>{{money(amounts[1].net)}}</strong></div>
        <div>较上月变化<strong>{{money(delta)}}</strong></div>
        <div>本月估算 ROI<strong>{{columns[1].at(-1)[1]}}</strong></div>
      </div>
      <p class="reason" v-if="!ready">请填写非负工时单价和两个月的费用。无费用时填 0。</p>
      <p v-else-if="delta===null" class="reason">缺少配对工时或模型计价，暂停对应月份的收益估算。</p>
      <p v-else-if="amounts[1].net<0" class="reason">当月估算净收益为负，请检查辅助工时和额外返工费。</p>
      <section class="valueEvidence">
        <b>{{amounts[1].saved===null?'暂无配对':amounts[1].saved<0?'本月多用 '+(-amounts[1].saved)+' 分钟':'本月净省 '+amounts[1].saved+' 分钟'}}</b>
        <div v-if="months[1].pairs" class="hours" v-for="(label,key) in {before:'人工',after:'AI 辅助'}" :key="key">
          <span>{{label}}</span><i><em :style="{width:100*months[1][key]/Math.max(1,months[1].before,months[1].after)+'%'}"></em></i>
          <span>{{months[1][key]}} 分钟</span>
        </div>
        <p class="verdict">{{decision(months[1],rate,fees[1])}}</p>
        <h3>审批后的投递</h3>
        <template v-if="mix.total">
          <div class="split" aria-hidden="true"><i :style="{width:100*mix.automatic/mix.total+'%'}"></i><i :style="{width:100*mix.human/mix.total+'%'}"></i></div>
          <div class="legend"><span>自动成功 {{ratio(mix.automatic,mix.total)}}</span><span>人工介入 {{ratio(mix.human,mix.total)}}，成功 {{mix.human_done}} 单</span><span>其余 {{mix.total-mix.human-mix.automatic}} 单</span></div>
          <small>{{deliveryNote}}其余含等待处理、失败或证据不足的记录。</small>
        </template>
        <p v-else>本月没有投递记录。</p>
        <h3>模型成本与反馈</h3>
        <p v-if="current.models===null">跨部门不展示模型明细。</p>
        <template v-else>
          <div v-if="models.length" class="modelGrid">
            <div v-for="r in models" :key="r[0]" class="modelItem">
              <b>{{r[0]}} · {{r[1]}}</b>
              <span>单均生成费 <b>{{r[2]}}</b></span>
              <span>办结率 <b>{{r[3]}}</b></span>
              <span>反馈解决率 <b>{{r[4]}}</b></span>
            </div>
          </div>
          <p v-else>本月没有可单独归因的模型记录。</p>
          <small v-if="current.excluded">多模型或标识缺失，未归组 {{current.excluded}} 单。</small>
          <small v-if="models.length">{{modelNote}}</small>
        </template>
      </section>
      <label>工时单价（元/小时）<input type="number" min="0" step="any" v-model.number="rate"></label>
      <div class="row"><span>成本假设（元）</span><b v-for="m in dept.months" :key="m.period">{{m.period}}</b></div>
      <div class="row" v-for="(title,k) in ['其他投入','额外返工费']" :key="title">
        <span>{{title}}</span><input v-for="(m,i) in dept.months" :key="m.period" :aria-label="m.period+title" type="number" step="any" min="0" v-model.number="fees[i][k]">
      </div>
      <div class="row" v-for="([title,value],j) in columns[0]" :key="title"><span>{{title}}</span><span>{{value}}</span><b>{{columns[1][j][1]}}</b></div>
      <small>{{note}}</small>
      <button class="primary" :disabled="!ready" @click="download">下载管理月报</button>
    </template>
  </template>
</details>
</template>
<style scoped>
.impact{background:#17343f;padding:22px 24px;border-radius:12px;color:#ebf7f6;margin:18px 0}
summary{color:#9af0cc;font-size:21px;cursor:pointer;font-weight:650}
.tabs,form,.headline,label{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:16px 0}
.tabs button{background:#244854;color:#ebf7f6;overflow-wrap:anywhere;max-width:100%}
.tabs button[aria-pressed=true]{background:#9af0cc;color:#12313a}
.headline{justify-content:space-between;padding-block:16px;border-block:1px solid #42606a}
strong{display:block;font-size:25px;color:#9af0cc}.reason{color:#ffcb88}
.row{display:grid;grid-template-columns:1.3fr 1fr 1fr;gap:8px;border-top:1px solid #42606a;padding:10px 0;align-items:center;overflow-wrap:anywhere}
.row>:not(:first-child){text-align:right}.row input{width:100%}
input{min-width:0;max-width:100%;width:145px}small{display:block;color:#c3dbdf;line-height:1.7;margin:14px 0}
.impact{font-variant-numeric:tabular-nums}
@media(max-width:650px){.impact{padding:14px}.row{font-size:13px;gap:4px}.row input{padding:6px 3px}.headline{font-size:14px}strong{font-size:19px}.tabs button{padding:9px}.tabs{gap:5px}}
.scopeBar,.legend{display:flex;flex-wrap:wrap;gap:10px 18px}
.scopeBar button{min-height:44px}
.scopeBar button[aria-pressed=true]{background:#9af0cc;color:#10232b}
.valueEvidence{padding-block:18px;border-bottom:1px solid #52707b;overflow-wrap:anywhere}
.valueEvidence h3{font-size:17px;margin:22px 0 12px}
.hours{display:grid;grid-template-columns:62px 1fr 7em;align-items:center;gap:10px;margin:12px 0}
.hours span:last-child{text-align:right}
.hours i,.split{display:flex;height:10px;background:#355661;border-radius:4px;overflow:hidden}
.hours em{background:#95b5c1}
.hours+.hours em,.split i:first-child{background:#9af0cc}
.split i+i{background:#ffcb88}
.legend{margin:12px 0}
.legend span:first-child,.verdict{color:#9af0cc}
.legend span:nth-child(2){color:#ffcb88}
.modelGrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(280px,100%),1fr));gap:16px}
.modelItem{border-left:3px solid #739da5;padding-left:12px;display:grid;gap:8px}
.modelItem span{display:flex;flex-wrap:wrap;gap:4px;justify-content:space-between}
.modelItem> b{color:#9af0cc}
@media(max-width:540px){.scopeBar button{flex:1 1 100%}.hours,.legend,.modelItem{font-size:14px}.hours{gap:5px}}
</style>
