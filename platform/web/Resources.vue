<script setup>
import Dispatch from './Dispatch.vue'
import {ref,watch} from 'vue'
const props=defineProps(['api','busy','run'])
const data=ref(null),subject=ref('*'),draft=ref(null),notice=ref('')
const money=ref(''),reserve=ref('')
const statuses={skipped:'未调用',done:'完成',running:'处理中',failed:'调用失败',denied:'已拦截'}
const pending=ref(false)
watch([pending,()=>props.busy],([requested,busy])=>{
  if(requested&&!busy){
    pending.value=false
    props.run(load)
  }
})
function choose(){
  const p=data.value.policies[subject.value]
  draft.value={expected:p.revision,cap:p.cap??'',stages:[...p.stages],routes:{...p.routes}}
  notice.value=''
}
async function load(){
  const d=await props.api('/resources')
  data.value=d
  if(!d.policies[subject.value])subject.value='*'
  money.value=d.budget.limit_cny??''
  reserve.value=d.budget.reserve_cny??''
  choose()
}
function save(isBudget){
  props.run(async()=>{
    if(isBudget){
      await props.api('/budget',{expected:data.value.budget.revision,limit_cny:money.value.trim(),reserve_cny:reserve.value.trim()},'PUT')
    }else{
      const p=draft.value
      await props.api('/resources/'+subject.value,{...p,cap:p.cap===''?null:Number(p.cap),routes:Object.fromEntries(Object.entries(p.routes).filter(([,v])=>v))},'PUT')
    }
    await load()
    notice.value=isBudget?'部门预算已保存':'调用策略已保存'
  })
}
</script>
<template>
<details class="resources" @toggle="e=>{pending=e.target.open&&!data}">
  <summary>模型资源中心</summary>
  <div v-if="data">
    <div class="line"><h2>{{data.period}} · 本部门模型使用</h2><button class="link" :disabled="busy" @click="run(load)">刷新</button></div>
    <p>{{data.policies['*'].used}} 次调用　{{data.totals.tokens}} Token　已知估算 ¥{{data.totals.known_cny}}　{{data.totals.switched}} 次切换　{{data.totals.denied}} 次拦截</p>
    <small v-if="data.totals.unknown">{{data.totals.unknown}} 条记录未能完整计价。</small>
    <Dispatch v-if="data.dispatch" :rows="data.dispatch"/>
    <details v-if="data.inference">
      <summary>推理保护 · 本部门路由</summary>
      <p>每条路由每分钟最多 {{data.inference.policy.requests_per_minute}} 次，连续失败 {{data.inference.policy.failure_threshold}} 次暂停 {{data.inference.policy.cooldown_seconds}} 秒。使用上方刷新查看最新状态。</p>
      <p v-if="!data.inference.routes.length">暂无模型调用。</p>
      <p v-for="r in data.inference.routes" :key="r.stage+'/'+r.alias">
        <b>{{r.stage==='selector'?'规划':'复核'}} · {{r.alias}}</b>
        {{({closed:'正常',open:'暂停',ready:'等待探测',probe:'探测中'})[r.state]}}
        <span v-if="r.state==='open'"> · {{r.retry_after}} 秒后可探测</span>
        · 近一分钟放行 {{r.last_minute}} 次 · 连续失败 {{r.failures}} 次 · 累计拦截 {{r.blocked}} 次 · 熔断 {{r.trips}} 次
      </p>
    </details>
    <details>
      <summary>部门预算 · {{data.budget.enabled?'可用 ¥'+data.budget.remaining_cny+' / ¥'+data.budget.limit_cny:'未启用金额限制'}}</summary>
      <p>每次先预留，按实际 Token 估算结算。未结算占用 ¥{{data.budget.held_cny??0}}。启用后可调高或调低预算。</p>
      <form @submit.prevent="save(true)">
        <label>月预算（元）<input required pattern="[0-9]{1,9}([.][0-9]{1,6})?" v-model="money"></label>
        <label>单次预留（元）<input required pattern="[0-9]{1,9}([.][0-9]{1,6})?" v-model="reserve"></label>
        <button :disabled="busy||!(Number(reserve)>0)">保存预算</button>
      </form>
    </details>
    <form class="policy" @submit.prevent="save(false)">
      <div class="pair">
        <label>适用范围<select v-model="subject" @change="choose"><option v-for="(p,k) in data.policies" :value="k" :key="k">{{k==='*'?'整个部门':k}} · 已用 {{p.used}} 次</option></select></label>
        <label>每月调用次数上限<input v-model="draft.cap" type="number" min="0" max="1000000" placeholder="留空不限，0 表示暂停"></label>
      </div>
      <small>部门与成员均允许时才调用。切换岗位仍共用个人额度。</small>
      <div class="checks"><label v-for="(label,key) in data.stages" :key="key"><input type="checkbox" :value="key" v-model="draft.stages">{{label}}</label></div>
      <details v-if="subject==='*'">
        <summary>文件复核 · 按业务选模型</summary>
        <div class="pair"><label v-for="(name,key) in data.scenes" :key="key">{{name}}<select v-model="draft.routes[key]"><option :value="undefined">默认策略</option><option v-for="route in data.routes" :key="route">{{route}}</option></select></label></div>
      </details>
      <div class="line"><small role="status">{{notice}}</small><button class="primary" :disabled="busy">保存调用策略</button></div>
    </form>
    <h2>本月调用记录</h2>
    <p v-if="!data.audit.length">暂无模型调用。纯规则月报不消耗模型额度。</p>
    <div class="history"><details v-for="a in data.audit" :key="a.id">
      <summary>{{a.member}} · {{data.stages[a.stage]}} · {{statuses[a.status]}}　<small>{{a.reason||a.alias}} {{a.rows?.some(r=>r.refused?.length)?'已切换备用模型':''}}</small></summary>
      <small>{{a.at}} UTC · {{a.role}} · {{a.id}}</small>
      <p v-for="(row,i) in a.rows" :key="i">{{row.model}}　输入 {{row.input??'未知'}} / 输出 {{row.output??'未知'}}　{{row.estimated_cny===null?'未计价':'¥'+row.estimated_cny}}
        <span v-for="f in row.refused" :key="f.model"> · {{f.model}} 返回 {{f.status}}</span>
      </p>
    </details></div>
  </div>
</details>
</template>
<style scoped>
.resources{background:#17333e;border:0;border-radius:12px;margin:22px 0;padding:18px 24px;overflow-wrap:anywhere}
.resources>summary{color:#9af0cc;font-weight:650;font-size:19px}
.resources h2{font-size:17px;margin:15px 0 8px}
.resources form{grid-template-columns:1fr 1fr auto}
.resources .policy{grid-template-columns:1fr;margin:14px 0}
.pair,.checks{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(205px,100%),1fr));gap:14px}
.checks label{display:flex;align-items:center;gap:9px;font-size:16px}
.checks input{width:18px;height:18px;accent-color:#9af0cc;margin:0}
.pair{margin-top:10px}
.history{max-height:350px;overflow:auto}
input::placeholder{color:#b8cdcf}
@media(max-width:650px){.resources form{grid-template-columns:1fr}.checks{grid-template-columns:1fr 1fr}.checks label{font-size:14px}.resources{padding:16px}}
</style>
