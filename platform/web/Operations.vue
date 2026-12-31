<script setup>
import {computed,ref,watch} from 'vue'
import {estimate} from './return.mjs'
const props=defineProps(['api','busy','run','scenes'])
const pending=ref(false), d=ref(null), month=ref('')
const hourly=ref(''), extra=ref(''), loss=ref('')
const f=computed(()=>d.value.feedback)
const m=computed(()=>d.value.models)
const done=computed(()=>d.value.tasks.done||0)
const peers=computed(()=>[{department:d.value.department,...m.value},...d.value.peers])
const top=computed(()=>Math.max(1,...peers.value.map(x=>x.calls||0)))
const simulation=computed(()=>estimate(f.value,m.value,hourly.value,extra.value,loss.value))
const pct=(n,total)=>total?(100*n/total).toFixed(1)+'%':'—'
const cash=n=>'¥'+n.toFixed(2)
const names={ticket:'报修工单',note:'保存笔记',report:'统计数量',shipment:'运输异常'}
async function load(){
  const result=await props.api('/operations'+(month.value?'?period='+month.value:''))
  if(d.value?.period!==result.period)hourly.value=extra.value=loss.value=''
  d.value=result
  month.value=result.period
}
watch([pending,()=>props.busy],([open,busy])=>{
  if(open&&!busy){pending.value=false;props.run(load)}
})
</script>
<template>
<details class="ops" @toggle="e=>pending=e.target.open&&!d">
  <summary>运营与成本分析</summary>
  <div v-if="d">
    <div class="line">
      <h2>{{d.period}} · 本部门任务</h2>
      <form @submit.prevent="run(load)">
        <input type="month" required min="2000-01" max="2099-12" v-model="month" :disabled="busy" aria-label="统计月份">
        <button :disabled="busy">{{month===d.period?'刷新':'查看'}}</button>
      </form>
    </div>
    <div class="metrics">
      <div>提交任务<b>{{d.total}} 单</b><small>待处理 {{d.total-done-(d.tasks.failed||0)-(d.tasks.rejected||0)}} 单</small></div>
      <div>办结率<b>{{pct(done,d.total)}}</b><small>办结 {{done}} · 失败 {{d.tasks.failed||0}} · 拒绝 {{d.tasks.rejected||0}}</small></div>
      <div>反馈解决率<b>{{pct(f.resolved,f.count)}}</b><small>确认解决 {{f.resolved}} / 反馈 {{f.count}}</small></div>
      <div>自报净省时间<b>{{f.timed?f.saved+' 分钟':'—'}}</b><small>{{f.timed}} 单填报 · 含负数</small></div>
    </div>
    <div class="split">
      <div>
        <h3>已办结业务</h3>
        <div v-for="(n,key) in d.scenes" :key="key" class="meter">
          <span>{{scenes[key]||key}}</span><progress :max="done" :value="n"/><span>{{n}} 单</span>
        </div>
        <p v-if="!done">当月提交的任务尚无办结记录。</p>
      </div>
      <div>
        <h3>同一批任务的用时 · {{f.pairs}} 单</h3>
        <template v-if="f.pairs">
          <div v-for="[label,n] in [['手工',f.manual],['AI 辅助',f.assisted]]" :key="label" class="meter">
            <span>{{label}}</span><progress :max="Math.max(1,f.manual,f.assisted)" :value="n"/><span>{{n}} 分钟</span>
          </div>
          <small>员工自报合计，AI 辅助含人工复核。仅统计成对填写的记录。</small>
        </template>
        <p v-else>暂无成对用时，不能从净省分钟推算两种用时。</p>
      </div>
    </div>
    <h3>部门模型用量 · 按调用月</h3>
    <div v-for="row in peers" :key="row.department" class="department">
      <b>{{row.department}}</b>
      <span v-if="row.unavailable" class="gold">数据暂不可用</span>
      <template v-else>
        <progress :value="row.calls" :max="top"/>
        <span>{{row.calls}} 次 · {{row.tokens}} Token</span>
        <span>已知估算 ¥{{row.known_cny}}</span>
        <small :class="{gold:row.unknown}">{{row.unknown}} 次计价不全</small>
      </template>
    </div>
    <small>本部门失败 {{m.failed}} 次，拦截 {{m.denied}} 次。拦截不计调用量。金额使用配置单价估算。</small>
    <details>
      <summary>执行效率与失败原因 · 重试成功 {{d.recovered}} 单</summary>
      <p>执行成功率 {{pct(d.successes,d.attempts)}} · 成功 {{d.successes}} / 尝试 {{d.attempts}} 次，包含重试。</p>
      <div class="split">
        <div>
          <h3>模型阶段 P95</h3>
          <p v-if="!m.latency.length">暂无成功调用耗时。</p>
          <div v-for="r in m.latency" :key="r.name" class="line"><span>{{r.name}} · {{r.samples}} 次</span><b>{{r.p95_ms}} ms</b></div>
        </div>
        <div>
          <h3>工具步骤 P95</h3>
          <p v-if="!d.tools.length">暂无步骤记录。</p>
          <div v-for="r in d.tools" :key="r.name" class="line"><span>{{names[r.name]||r.name}} · 成功 {{r.outcomes.done||0}} / {{r.samples}}</span><b>{{r.p95_ms}} ms</b></div>
        </div>
      </div>
      <p>模型仅含有计时的成功调用。工具含失败、回滚及重试，按任务提交月统计。</p>
      <div v-for="[reason,n] in d.failures" :key="reason" class="line"><span>{{reason}}</span><strong>{{n}} 次失败</strong></div>
      <small v-if="!d.failures.length">没有记录到失败的执行尝试。</small>
    </details>
    <details class="estimate">
      <summary>投入产出试算 · 仅本部门</summary>
      <p v-if="m.unknown" class="gold">部分调用费用未知，暂停试算。</p>
      <p v-else-if="!f.timed">暂无员工用时反馈，暂停试算。</p>
      <template v-else>
        <p>按 {{f.timed}} 单自报净省 {{f.saved}} 分钟和当月全部模型估算费用试算。请填写假设，无额外费用时填 0。</p>
        <div class="inputs">
          <label>每小时人工成本（元）<input type="number" min="0" max="1000000000" step="any" v-model="hourly"></label>
          <label>其他投入，不含模型（元）<input type="number" min="0" max="1000000000" step="any" v-model="extra"></label>
          <label>差错损失（元）<input type="number" min="0" max="1000000000" step="any" v-model="loss"></label>
        </div>
        <output v-if="simulation">时间折算 {{cash(simulation.value)}} · 投入 {{cash(simulation.spend)}} · 净收益 {{cash(simulation.net)}} · ROI {{simulation.roi===null?'投入为零，无法计算':simulation.roi.toFixed(1)+'%'}}</output>
        <small>试算不外推未填报任务，不代表实际财务收益。假设仅保留在本页。</small>
      </template>
    </details>
    <small>北京时间自然月 · 任务按提交月份查看当前状态和最新反馈，历史数据可能随复核更新。</small>
  </div>
</details>
</template>
<style scoped>
.ops{background:#17343f;padding:20px 24px;border:0;border-radius:12px;margin:12px 0;overflow-wrap:anywhere}
.ops>summary{color:#9af0cc;font-size:19px;font-weight:650}
.ops .line form{display:flex;gap:8px;margin:10px 0}
.ops form input{width:auto;margin:0}
.metrics,.split,.inputs,.meter,.department{display:grid;align-items:center;gap:14px}
.metrics{grid-template-columns:repeat(4,1fr);margin:12px 0;padding:16px 0;border-block:1px solid #385965;color:#c2dce0;font-size:14px}
.metrics b{display:block;color:#effffb;font-size:25px}
.metrics div:nth-child(2) b,output{color:#9af0cc}
.split{grid-template-columns:repeat(2,minmax(0,1fr));align-items:start;gap:36px}
h3{margin:12px 0;font-size:16px}
.meter{grid-template-columns:6em 1fr 6em;margin:6px 0}
.meter span:last-child{text-align:right}
.meter:nth-of-type(1) progress{accent-color:#95c5ff}
.department{grid-template-columns:1fr 2fr 1.5fr 1.6fr 1fr;margin:6px 0}
.inputs{grid-template-columns:repeat(3,1fr)}
.ops details{margin-top:14px}
.ops progress{height:12px}
output{display:block;margin:12px 0;font-weight:650}
@media(max-width:790px){.metrics,.department{grid-template-columns:repeat(2,minmax(0,1fr))}.split,.inputs{grid-template-columns:1fr;gap:8px}.ops{padding:15px}.meter{grid-template-columns:auto minmax(30px,1fr) auto}.department{font-size:14px;margin:15px 0;gap:5px}.ops .line form{flex-wrap:wrap}.ops form input{max-width:100%}.metrics b{font-size:21px}}
</style>
