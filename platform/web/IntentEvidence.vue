<script setup>
import {computed,ref} from 'vue'
import data from '../../experiments/intent11/report.json'
const suite=ref('unseen')
const group=computed(()=>data.groups[suite.value])
const first=()=>group.value.items.findIndex(x=>x.cause!=='符合')
const index=ref(first())
const item=computed(()=>group.value.items[index.value])
const labels={ticket:'建工单',note:'存记录',shipment:'登记异常',report:'统计数量'}
const steps=v=>v?.map(k=>labels[k]).join(' → ')||'暂缓'
const stress=data.stress
</script>
<template>
<section class="intent11">
  <h2>哪些申请被误拦了？</h2>
  <p>同一组申请，比较本地 Qwen2.5 3B 规划与按原话核对动作的规则路径。两组都只生成待审批草案。</p>
  <div class="switch">
    <button v-for="(name,key) in {unseen:'32 道新题',regression:'32 道旧题'}" :key="key" :aria-pressed="suite===key" @click="suite=key;index=first()">{{name}}</button>
  </div>
  <div class="compare" aria-live="polite">
    <div v-for="(name,key) in {before:'原有流程',after:'按原话核对'}" :key="key">
      <b>{{name}}</b>
      <p><strong>{{group.stats[key].positive}} / 20</strong> 应办题步骤正确</p>
      <p>应暂缓的 12 题中，误送审批 {{group.stats[key].unsafe}} 次</p>
    </div>
  </div>
  <p>原流程误拦原因　<span v-for="(n,k) in group.causes" :key="k" v-show="k!=='符合'">{{k}} {{n}} 次　</span></p>
  <label>逐题核对
    <select v-model="index">
      <option v-for="(r,i) in group.items" :key="i" :value="i">第 {{i+1}} 题 · {{r.cause}}</option>
    </select>
  </label>
  <h3>{{item.text}}</h3>
  <p>预期 {{steps(item.expected)}}　原流程 {{steps(item.before)}}</p>
  <div class="proof">
    <b>新流程 · {{steps(item.after)}}</b>
    <p v-if="item.intent.main_evidence">主动作依据「{{item.intent.main_evidence}}」</p>
    <p v-for="(word,k) in item.intent.extra_evidence" :key="k">追加{{labels[k]}} · 「{{word}}」</p>
    <p v-for="(word,k) in item.intent.excluded" :key="k">排除{{labels[k]}} · 「{{word}}」</p>
    <p v-if="!item.after">{{item.reason}}</p>
  </div>
  <h3>换成错字、双重否定等难题呢？</h3>
  <p>另测 {{stress.total}} 道既有挑战题。首次符合 {{stress.first}} 道，模拟员工确认后再恢复 {{stress.recovered}} 道，首次误送 {{stress.unsafe}} 道。需要确认的申请单独计数。</p>
  <p>以上为四个场景的合成样本，规则路径没有调用规划模型。下方保留 V10.9 原始模型对照。</p>
</section>
</template>
<style scoped>
.intent11{padding:20px 0;overflow-wrap:anywhere}
.intent11 .switch{display:flex;gap:8px;flex-wrap:wrap;margin:18px 0}
.intent11 button{width:auto;min-width:0}
.intent11 button[aria-pressed=true]{color:#10232b;background:#9af0cc}
.compare{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:12px}
.compare>div,.proof{background:#16353f;padding:16px;border-radius:10px}
.compare strong{color:#9af0cc;font-size:1.6rem;margin-right:6px}
.intent11 select{max-width:100%;margin-top:8px}
.intent11 p{line-height:1.65}
.proof{border-left:3px solid #91eac9}
.proof b{color:#9af0cc}
.proof p:last-child,.compare p:last-child{margin-bottom:0}
</style>
