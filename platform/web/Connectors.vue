<script setup>
import {computed,ref,watch} from 'vue'
import config from '../../business/connectors.json'
const props=defineProps({recovery:Object,scheduler:Object,samples:Object,registry:Object,transfers:Array})
const emit=defineEmits(['schedule','toggle','deliver','refresh'])
const selected=ref('calendar'), step=ref('failed')
const adapter=computed(()=>config.catalog[selected.value])
const enabled=computed(()=>!!props.registry?.[selected.value]?.enabled)
const records=computed(()=>props.samples
  ? [{job:props.samples[selected.value].job,...props.samples[selected.value][step.value]}]
  : (props.transfers||[]).filter(r=>r.name===selected.value))
const state={ready:'待投递',retry:'等待重试',blocked:'业务冲突',failed:'重试已停止',done:'已完成'}
const policy=computed(()=>props.scheduler?.auto[selected.value]||{version:0,enabled:false})
const phases={waiting:'排队中',running:'投递中',dead:'已转死信',paused:'待复核',done:'已完成',blocked:'业务冲突'}
const replay=ref(0)
const titles=['加急优先','中断恢复','连续失败','人工恢复']
const observations=computed(()=>{
  const r=props.recovery
  return r?[
    '普通申请先到，加急申请先处理。完成顺序为 #'+r.priority.join(' → #')+'。',
    '清空测试队列并模拟领取超时。新进程接手 #'+r.recovered+'，成功投递 '+r.attempts+' 次。',
    '模拟超时后分别等待 '+r.delays.join(' 秒、')+' 秒。第 3 次失败后转入死信，停止自动重试。',
    '管理员修复后重新入队。第 '+r.events.length+' 次投递成功，前三次失败记录仍可查。'
  ]:[]
})
function schedule(action,r){
  emit('schedule',r?{action,job:r.job,version:r.schedule?.version||0}:{action,name:selected.value,version:policy.value.version})
}
const trace=computed(()=>props.samples?.[selected.value])
watch(selected,()=>{step.value='failed'})
</script>
<template>
<details class="connectors">
  <summary><b>外部系统连接器</b>　<small>{{samples?'九种适配 · 实测回放':'部门注册与投递'}}</small></summary>
  <div class="chooser">
    <label>选择连接器
      <select v-model="selected">
        <option v-for="(item,k) in config.catalog" :key="k" :value="k">{{item.title}} · {{item.mode}}</option>
      </select>
    </label>
    <button class="toggle" @click="emit('toggle',selected,!enabled)">{{enabled?'停用':registry?.[selected]?'重新启用':'注册并启用'}}</button>
    <button v-if="!samples" @click="emit('refresh')">刷新记录</button>
  </div>
  <p>{{adapter.description}} {{adapter.fields.length?'表单需包含'+adapter.fields.join('、')+'。':''}}</p>
  <small>{{enabled?'已启用，可在业务表单中绑定。':'未启用，不能新增绑定或投递。'}}{{samples?'设置只在本页生效。以下历史记录独立于本页配置。':'调用限本地环境，不向公司系统发送数据。'}}</small>
  <section class="dispatch-recovery">
    <div class="line"><b>异步投递与恢复</b><small>{{recovery?'模拟通知 · Redis 实验回放':scheduler?.online?'工作进程在线 · '+scheduler.transport:'未收到近期心跳'}}</small></div>
    <template v-if="recovery">
      <div class="switches">
        <button v-for="(title,i) in titles" :key="title" :aria-pressed="replay===i" @click="replay=i">{{title}}</button>
      </div>
      <p aria-live="polite">{{observations[replay]}}</p>
    </template>
    <template v-else-if="scheduler">
      <div class="counts"><span v-for="(title,k) in phases" :key="k">{{title}} <b>{{scheduler.counts[k]||0}}</b></span></div>
      <small>以上为部门合计。自动入队只影响此连接器后续通过审批并完成本地动作的申请，关闭后已排队的任务继续处理。</small>
      <div class="switches"><button :disabled="!enabled&&!policy.enabled" @click="schedule(policy.enabled?'disable':'enable')">{{policy.enabled?'关闭自动入队':'开启自动入队'}}</button></div>
    </template>
  </section>
  <div v-if="samples" class="switches">
    <button :aria-pressed="step==='failed'" @click="step='failed'">首次超时</button>
    <button :aria-pressed="step==='done'" @click="step='done'">重试成功</button>
    <button v-if="trace.conflict" :aria-pressed="step==='conflict'" @click="step='conflict'">另一单时段冲突</button>
  </div>
  <p v-if="!records.length">当前列表没有该连接器的记录。业务版本绑定后，审批通过且本地动作成功才会进入待投递列表。</p>
  <div class="transfer" v-for="r in records" :key="r.job">
    <div class="line"><b>申请 #{{r.job}} · {{adapter.title}}</b><strong :class="{gold:r.state!=='done'}">{{r.schedule?phases[r.schedule.phase]:state[r.state]}}</strong></div>
    <template v-if="r.schedule">
      <p v-if="r.schedule.phase==='waiting'">{{r.schedule.priority?'加急':'普通'}} · 最早投递时间 {{new Date(r.schedule.due*1000).toLocaleString()}}</p>
      <p v-if="r.schedule.phase==='paused'">请复核连接器、成员及审批权限。</p>
      <p v-if="r.schedule.losses">领取超时 {{r.schedule.losses}} 次</p>
      <button v-if="r.schedule.phase==='waiting'&&!r.schedule.priority" :disabled="!enabled" @click="schedule('urgent',r)">加急</button>
      <button v-if="['dead','paused'].includes(r.schedule.phase)" :disabled="!enabled" @click="schedule('requeue',r)">已复核，重新入队</button>
    </template>
    <p v-else-if="r.state==='ready'">本地动作已完成，等待管理员投递。</p>
    <div v-for="e in r.events" :key="e.attempt" class="line">
      <span>第 {{e.attempt}} 次 · {{e.detail}}</span><small>{{e.at}} UTC</small>
    </div>
    <div class="switches" v-if="!samples&&!r.schedule&&['ready','retry'].includes(r.state)">
      <button class="primary dispatch" :disabled="!enabled" @click="emit('deliver',r,false)">{{r.attempts?'重试投递':'投递一次'}}</button>
      <button :disabled="!enabled" @click="emit('deliver',r,true)">模拟超时（计一次）</button>
      <button :disabled="!enabled" @click="schedule('queue',r)">加入队列</button>
      <button :disabled="!enabled" @click="schedule('urgent',r)">加急入队</button>
      <small>最多尝试三次</small>
    </div>
    <p v-if="r.receipt?.day">{{r.receipt.room}} · {{r.receipt.day}} · {{r.receipt.start}}–{{r.receipt.end}}</p>
    <details v-if="r.receipt"><summary>查看完整回执</summary><pre>{{JSON.stringify(r.receipt,null,2)}}</pre></details>
  </div>
</details>
</template>
<style scoped>
.connectors{margin:18px 0;border-block:1px solid #52707b;padding:16px 0;overflow-wrap:anywhere}
.connectors>summary{font-size:18px}
.chooser,.switches{display:flex;flex-wrap:wrap;align-items:end;gap:10px;margin-top:16px}
.switches{align-items:center}
label{min-width:0;flex:1 1 250px;max-width:390px}
select{max-width:100%;text-overflow:ellipsis}
button{min-height:44px}
button[aria-pressed=true]{background:#9af0cc;color:#10232b;border-color:#9af0cc}
.dispatch-recovery{background:#10232b;border-left:3px solid #9af0cc;padding:16px;margin:20px 0}
.dispatch-recovery p{margin-bottom:0;line-height:1.7}
.dispatch-recovery .line,.counts{display:flex;flex-wrap:wrap;gap:10px 20px;justify-content:space-between}
.counts{margin:16px 0;justify-content:flex-start}
.counts b{color:#9af0cc}
@media(max-width:560px){.dispatch-recovery .switches{display:grid;grid-template-columns:1fr 1fr}.dispatch-recovery .switches button:only-child{grid-column:span 2}}
.transfer{background:#16353f;margin-top:16px;border-radius:8px;padding:16px}
.line+.line{margin-top:12px;border-top:1px solid #43606a;padding-top:10px}
pre{white-space:pre-wrap;font-size:14px}
.transfer details{margin-top:12px;padding:10px 0 0}
@media(max-width:560px){.connectors>summary small{display:block}.chooser>*{width:100%;max-width:none}.switches button{font-size:14px;padding:10px}.line{gap:4px}}
</style>
