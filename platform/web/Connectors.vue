<script setup>
import {computed,ref,watch} from 'vue'
import config from '../../business/connectors.json'
const props=defineProps({samples:Object,registry:Object,transfers:Array})
const emit=defineEmits(['toggle','deliver','refresh'])
const selected=ref('calendar'), step=ref('failed')
const adapter=computed(()=>config.catalog[selected.value])
const enabled=computed(()=>!!props.registry?.[selected.value]?.enabled)
const records=computed(()=>props.samples
  ? [{job:props.samples[selected.value].job,...props.samples[selected.value][step.value]}]
  : (props.transfers||[]).filter(r=>r.name===selected.value))
const state={ready:'待投递',retry:'等待重试',blocked:'业务冲突',failed:'重试已停止',done:'已完成'}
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
  <div v-if="samples" class="switches">
    <button :aria-pressed="step==='failed'" @click="step='failed'">首次超时</button>
    <button :aria-pressed="step==='done'" @click="step='done'">重试成功</button>
    <button v-if="trace.conflict" :aria-pressed="step==='conflict'" @click="step='conflict'">另一单时段冲突</button>
  </div>
  <p v-if="!records.length">当前列表没有该连接器的记录。业务版本绑定后，审批通过且本地动作成功才会进入待投递列表。</p>
  <div class="transfer" v-for="r in records" :key="r.job">
    <div class="line"><b>申请 #{{r.job}} · {{adapter.title}}</b><strong :class="{gold:r.state!=='done'}">{{state[r.state]}}</strong></div>
    <p v-if="r.state==='ready'">本地动作已完成，等待管理员投递。</p>
    <div v-for="e in r.events" :key="e.attempt" class="line">
      <span>第 {{e.attempt}} 次 · {{e.detail}}</span><small>{{e.at}} UTC</small>
    </div>
    <div class="switches" v-if="!samples&&['ready','retry'].includes(r.state)">
      <button class="primary dispatch" :disabled="!enabled" @click="emit('deliver',r,false)">{{r.attempts?'重试投递':'投递一次'}}</button>
      <button :disabled="!enabled" @click="emit('deliver',r,true)">模拟超时（计一次）</button>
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
.transfer{background:#16353f;margin-top:16px;border-radius:8px;padding:16px}
.line+.line{margin-top:12px;border-top:1px solid #43606a;padding-top:10px}
pre{white-space:pre-wrap;font-size:14px}
.transfer details{margin-top:12px;padding:10px 0 0}
@media(max-width:560px){.connectors>summary small{display:block}.chooser>*{width:100%;max-width:none}.switches button{font-size:14px;padding:10px}.line{gap:4px}}
</style>
