<script setup>
import {computed,ref} from 'vue'
import report from '../../experiments/strategy/report.json'
import policy from '../../business/strategy.json'
defineProps(['scenes'])
const chosen=ref('training')
const names={hybrid:'规则优先',model:'模型优先',complex:'多步骤交模型'}
const paths={rules:'规则拟单',model:'模型核对',review:'具名会签',stop:'暂停',ask:'补充资料',manual:'人工核实'}
const selected=computed(()=>report[chosen.value])
const preview=computed(()=>selected.value.preview)
function download(){
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}))
  a.download='strategy.json'
  a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
</script>
<template>
<details class="strategy">
  <summary>分流策略建议 · V9.6</summary>
  <h2>多步骤都交给模型，反而多漏了 4 单</h2>
  <p>同一组 54 道历史题，规则优先答对 50 道。多步骤改由模型复核后，调用从 10 次增至 22 次，答对 46 道。</p>
  <div class="scenes">
    <button v-for="(d,k) in report" :key="k" :aria-pressed="chosen===k" @click="chosen=k">
      {{scenes[k]}}<b :class="{warn:!d.pick}">{{d.pick?names[d.pick]:'暂不推荐'}}</b>
    </button>
  </div>
  <section aria-live="polite">
    <h3>{{scenes[chosen]}} · {{selected.pick?'建议'+names[selected.pick]:'均未达标，建议人工核实'}}</h3>
    <div class="grid header"><span>处理策略</span><span>正确数</span><span>调用次数</span><span>P95 耗时</span><span>示例规划费</span><span>检查结果</span></div>
    <div v-for="r in selected.options" :key="r.key" class="grid option">
      <b>{{names[r.key]}}</b><span><small>正确数</small>{{r.correct}} / {{r.total}}</span>
      <span><small>调用</small>{{r.calls}} 次</span><span><small>P95</small>{{(r.p95/1000).toFixed(2)}} 秒</span>
      <span><small>规划费</small>{{r.fee===null?'未知':'¥'+r.fee}}</span>
      <b :class="{warn:r.reasons.length}">{{r.reasons.join('、')||(r.key===selected.pick?'推荐':'达标')}}</b>
    </div>
    <p>正确率至少 {{selected.floor*100}}%，P95 不超过 {{selected.deadline/1000}} 秒。排除误送审、失败和缺价后，依次比较正确数、规划费和耗时。</p>
    <h3>如果把多步骤请求改交模型</h3>
    <p v-if="preview.losses.length" class="warn">回放 {{preview.total}} 道题，有 {{preview.losses.length}} 道从正确变为错误。保存检查将阻止这次变更。</p>
    <p v-else>回放 {{preview.total}} 道题，未发现新增错误。仍需核对策略是否达标。</p>
    <div class="miss" v-for="item in preview.losses" :key="item.case">第 {{item.case}} 题　{{item.text}}</div>
    <details class="checks">
      <summary>查看 {{preview.rows.length}} 条业务路径检查</summary>
      <p v-for="r in preview.rows" :key="r.text"><b>{{paths[r.path]}}</b>　{{r.text}}</p>
      <p>命中风险词的办理请求至少需要 {{policy.min_reviews}} 名不同的具名审批人同意，只执行已注册的业务动作。</p>
    </details>
  </section>
  <p>本页回放公开模拟题，未修改部门规则。各方案分轮测试，每个场景仅 12–16 题，P95 为当轮最慢一次。</p>
  <button class="link" @click="download">下载全部场景建议与回放记录 ↓</button>
</details>
</template>
<style scoped>
.strategy{background:#17343f;padding:20px 24px;border:0;border-radius:12px;margin:14px 0;font-variant-numeric:tabular-nums}
summary,.option b:last-child,.checks b{color:#9af0cc}
summary{font-size:19px;font-weight:650}
h2{font-size:23px;margin:18px 0 10px;text-wrap:balance}
h3{font-size:17px;margin:20px 0 10px}
p{color:#c2dce0;line-height:1.6;margin:10px 0}
.scenes{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:18px 0}
.scenes button{background:#102a35;border:1px solid #537580;text-align:left;padding:12px 15px;color:#c2dce0}
.scenes button[aria-pressed=true]{background:#204e4b;border-color:#9af0cc}
.scenes button:hover{border-color:white}
.scenes b{display:block;font-size:18px;margin-top:5px;color:white}
.grid{display:grid;grid-template-columns:1.15fr .8fr .8fr 1fr 1.25fr 2fr;gap:12px;align-items:center;border-bottom:1px solid #43616a;padding:12px 0;text-align:right}
.grid>:first-child{text-align:left}
.header{font-size:14px;color:#bed9df}
.option{font-size:15px}
small{display:none}
.warn,.scenes b.warn,.option b.warn:last-child{color:#ffcf90}
.miss{line-height:1.6;border-left:3px solid #ffcf90;padding:6px 12px;margin-bottom:6px}
.checks{padding:12px 0;border-bottom:1px solid #43616a}
.checks summary{font-size:15px}
@media(max-width:800px){
.strategy{padding:14px}h2{font-size:18px}.scenes{grid-template-columns:1fr 1fr}.scenes button{padding:10px}.scenes b{font-size:16px}
.header{display:none}.option{grid-template-columns:1fr 1fr;gap:7px;text-align:left;font-size:14px}
.option b:last-child{grid-area:1/2;text-align:right}small{display:block;font-size:13px;color:#b8d4d9}
}
</style>
