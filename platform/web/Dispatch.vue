<script setup>
import {computed, ref} from 'vue'
const props=defineProps({rows:Array,offline:Boolean})
const index=ref(0)
const row=computed(()=>props.rows[index.value]||props.rows[0])
</script>
<template>
<section class="dispatch">
  <h2>模型调度试算</h2>
  <p>{{offline?'模拟价格与部门状态，各案例独立。':'当前部门快照，按已配置的规划路由试算。'}}仅模拟进入模型规划后的选择，不发起调用。</p>
  <p v-if="!row">请先为业务配置常规和复杂两条规划路由。</p>
  <template v-else>
    <nav aria-label="调度案例">
      <button v-for="(item,i) in rows" :key="i" :aria-pressed="row===item" @click="index=i">{{item.title||item.text}}</button>
    </nav>
    <h3>{{row.text}}</h3>
    <p v-if="row.error">{{row.error}}</p>
    <template v-else>
      <p>{{row.reasons.join('、')}} · {{row.reason}}</p>
      <div v-for="(r,i) in [row.regular,row.advanced]" :key="i" class="quote">
        <span>{{i?'复杂':'常规'}} · {{r.alias}} <small>{{r.model||'未登记'}}</small></span>
        <b>{{r.cny===null?'未计价':'¥'+r.cny}}</b>
      </div>
      <div class="result" aria-live="polite">{{row.status}} · {{row.target||'本次不调用'}}</div>
      <p>输入 {{row.workload.input}} / 输出 {{row.workload.output}} Token · {{row.balance==null?'未设月预算':'余额 ¥'+row.balance+'，每次预留 ¥'+row.reserve}}</p>
      <small>费用按首个模型和固定用量估算。实际调用还需核对个人权限、实时额度和路由状态。</small>
    </template>
  </template>
</section>
</template>
<style scoped>
.dispatch{margin:20px 0;padding:clamp(12px,3vw,26px);border:1px solid #385965;background:#142e38;border-radius:12px;overflow-wrap:anywhere;color:#edf7f8}
.dispatch h2,.dispatch h3{margin:0 0 10px}
.dispatch nav{max-height:none;overflow:visible;display:flex;flex-wrap:wrap;gap:6px;margin:16px 0 22px}
.dispatch button{width:auto;min-width:0;background:#254851;color:#e0f2f2;padding:9px 12px;border:1px solid transparent;margin:0;white-space:normal;text-align:left}
.dispatch button[aria-pressed=true]{background:#91eac9;color:#10232b}
.quote{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;padding:12px 0;border-top:1px solid #385965;font-variant-numeric:tabular-nums}
.result{padding:13px;background:#214650;color:#9af0cc;font-weight:700}
.dispatch small{color:#b9d2d7}
</style>
