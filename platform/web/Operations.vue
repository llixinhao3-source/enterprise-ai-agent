<script setup>
import {computed,ref,watch} from 'vue'
import Diagnosis from './Diagnosis.vue'
const emit=defineEmits(['evaluate'])
import {estimate,breakEven,pairedNet} from './return.mjs'
const props=defineProps(['api','busy','run','scenes','offline'])
const pending=ref(false), d=ref(null), month=ref('')
const pairRate=ref('')
const hourly=ref(''), extra=ref(''), loss=ref('')
const limit=ref(10)
const v=computed(()=>d.value.value)
const reviewCount=computed(()=>v.value.waiting.filter(x=>x.next_role==='reviewer').length)
const price=r=>r.per_job_cny===null?(r.total?'缺数':'—'):'¥'+r.per_job_cny
const f=computed(()=>d.value.feedback)
const m=computed(()=>d.value.models)
const done=computed(()=>d.value.tasks.done||0)
const peers=computed(()=>[{department:d.value.department,...m.value},...d.value.peers])
const top=computed(()=>Math.max(1,...peers.value.map(x=>x.calls||0)))
const simulation=computed(()=>estimate(f.value,m.value,hourly.value,extra.value,loss.value))
const threshold=computed(()=>breakEven(simulation.value,f.value.saved,loss.value))
const pct=(n,total)=>total?(100*n/total).toFixed(1)+'%':'—'
const cash=n=>'¥'+n.toFixed(2)
const names={ticket:'报修工单',note:'保存笔记',report:'统计数量',shipment:'运输异常'}
async function load(period=month.value){
  const result=await props.api('/operations'+(period?'?period='+period:''))
  if(d.value?.period!==result.period)pairRate.value=hourly.value=extra.value=loss.value=''
  limit.value=10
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
    <Diagnosis :report="d" :key="d.period" :scenes="scenes" :busy="busy" :reload="load"
      :api="api" :run="run" :offline="offline" @evaluate="(s,j)=>emit('evaluate',s,j)"/>
    <section class="value">
      <div class="line">
        <h3>业务成效</h3>
        <small>用时填报 {{v.department.timed}} / {{done}} 单办结 · 单均规划费 {{price(v.department)}}</small>
      </div>
      <div class="grid labels" aria-hidden="true">
        <span>业务场景</span><span>办结 / 提交</span><span>解决 / 反馈</span><span>净省分钟</span><span>已追问 / 转人工</span><span>单均规划费</span>
      </div>
      <div v-for="r in v.scenes" :key="r.scene" class="grid scene">
        <b>{{scenes[r.scene]||'其他'}}</b>
        <span><em>办结 / 提交</em>{{r.done}} / {{r.total}}</span>
        <span><em>解决 / 反馈</em>{{r.feedback?r.resolved+' / '+r.feedback:'—'}}</span>
        <span :class="{gold:r.saved<0}"><em>净省分钟</em>{{r.timed?r.saved:'—'}} <small v-if="r.timed">({{r.timed}} 单)</small></span>
        <span><em>已追问 / 转人工</em>{{r.contacted}} / {{r.manual}}</span>
        <span><em>单均规划费</em>{{price(r)}}</span>
      </div>
      <p v-if="!v.scenes.length">本月暂无提交记录。</p>
      <small>规划费按提交任务平均，包含影子对照。{{v.department.priced}} / {{d.total}} 单计价完整，缺数时不计算对应均值。净省时间只计已填报任务。</small>
      <details class="queue matched">
        <summary>按场景核对工时和规划费 · 纳入 {{v.department.matched.count}} / {{done}} 单办结任务</summary>
        <p>仅纳入最新反馈确认已解决、成对填报用时且规划费完整的办结任务。负数表示花费增加。</p>
        <label>假设时薪（元）<input type="number" min="0" max="1000000000" step="any" v-model="pairRate" placeholder="填写后折算差额"></label>
        <div v-for="r in v.scenes" :key="r.scene" class="follow">
          <b>{{scenes[r.scene]||'其他'}} · 纳入 {{r.matched.count}} / {{r.done}} 单</b>
          <p v-if="r.matched.count">手工 {{r.matched.manual}} 分钟 · 辅助 {{r.matched.assisted}} 分钟 · 规划费 ¥{{r.matched.planning_cny}}
            <strong v-if="pairedNet(r.matched,pairRate)!==null"> · 预计节省 {{cash(pairedNet(r.matched,pairRate))}}</strong>
          </p>
          <small>未确认解决 {{r.matched.unresolved}} · 缺成对用时 {{r.matched.missing_pair}} · 缺规划费 {{r.matched.missing_price}}</small>
        </div>
        <p>仅从工时差额中扣除同批规划费，含影子调用。未计其他投入及未解决任务，不外推至全部门。</p>
      </details>
      <details class="queue">
        <summary>人工跟进 · 待复核 {{reviewCount}} 单 · 待补充 {{v.waiting.length-reviewCount}} 单</summary>
        <p>转人工率 {{pct(v.department.manual,d.total)}} · 人工接管率 {{pct(v.department.contacted,d.total)}}。复核人已发起追问才算接管，常规审批不计。仅列本月提交、仍待跟进的人工核实任务。</p>
        <p v-if="!v.waiting.length">暂无待跟进任务。</p>
        <div v-for="item in v.waiting.slice(0,limit)" :key="item.job" class="line follow">
          <span>#{{item.job}}　{{scenes[item.scene]||'其他'}}</span>
          <b>{{item.next_role==='reviewer'?'复核人核实意图':'提交人补充说明'}}</b>
        </div>
        <button v-if="limit<v.waiting.length" @click="limit+=10">再看 10 单</button>
      </details>
    </section>
    <details class="estimate">
      <summary>部门投入产出试算 · {{simulation?'净收益 '+cash(simulation.net):'填写成本假设'}}</summary>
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
        <p v-if="threshold!==null">按已填报时间计算，每小时人工成本达到 {{cash(threshold)}} 时收支相抵。</p>
        <p v-else-if="simulation">净省时间未超过零，无法靠节省工时抵消新增投入。</p>
        <small>模型费用按调用月统计，含评测等部门用量，不能再加上单均规划费。试算不外推未填报任务，不代表实际财务收益。假设仅保留在本页。</small>
      </template>
    </details>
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
.grid{display:grid;grid-template-columns:1.15fr 1fr 1fr 1fr 1.25fr 1fr;gap:10px;padding:11px 0;border-bottom:1px solid #385965;font-variant-numeric:tabular-nums}
.grid span{text-align:right}
.labels,.scene em{color:#b8d4d9;font-size:13px;font-style:normal}
.labels span:first-child{text-align:left}
.scene em{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
.value>small{display:block;margin:10px 0}
.follow{padding:9px 0;border-bottom:1px solid #385965}
.ops .queue,.ops .estimate{border-block:1px solid #42606a;padding:12px 0}
.ops .estimate{margin:0 0 18px;border-top:0;color:#9af0cc}
.estimate p,.estimate label{color:#effffb}
.gold{color:#ffdb92}
@media(max-width:850px){
.labels{display:none}
.scene{grid-template-columns:repeat(2,minmax(0,1fr))}
.scene b{grid-column:1/-1;color:#9af0cc}
.scene span{text-align:left}
.scene em{position:static;clip-path:none;width:auto;height:auto;display:block}
}
</style>
