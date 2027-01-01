<script setup>
import {computed,ref} from 'vue'
import data from '../../experiments/selection/raw.json'
import report from '../../experiments/selection/report.json'
import catalog from '../../business/scenarios.json'
const scope=ref('*'), picked=ref(null)
const group=computed(()=>report.groups[scope.value])
const names={ticket:'开工单',note:'存记录',shipment:'登记异常',report:'统计数量'}
const steps=value=>value?.map(k=>names[k]).join(' → ')||'暂缓'
const attempts=(model,i)=>data.runs.filter(run=>run.model===model).map(run=>run.rows[i])
const items=computed(()=>data.cases.map(([scene,text,expected],i)=>{
  const rows=data.runs.map(run=>run.rows[i])
  return {i,scene,text,expected,miss:rows.some(r=>!r.correct),different:rows.some(r=>steps(r.actual)!==steps(rows[0].actual))}
}).filter(c=>scope.value==='*'||c.scene===scope.value))
const current=computed(()=>items.value.find(c=>c.i===picked.value)??items.value.find(c=>c.different)??items.value.find(c=>c.miss)??items.value[0])
const percent=v=>(100*v).toFixed(2)+'%'
function download(){
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([JSON.stringify({report,data},null,2)],{type:'application/json'}))
  a.download='model-selection.json'
  a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
</script>
<template>
<section class="selection">
  <h2>哪款模型能进入业务试点？</h2>
  <p>本机实测 · {{items.length}} 道模拟题，每款跑两轮。统计从提交到生成审批草案或暂缓的完整流程。</p>
  <div class="scopes" role="group" aria-label="按业务查看">
    <button v-for="(_,key) in report.groups" :key="key" :aria-pressed="scope===key" @click="scope=key;picked=null">{{catalog[key]?.title||'全部业务'}}</button>
  </div>
  <p class="verdict" aria-live="polite">{{group.candidate?'建议人工复核候选模型 '+group.candidate:'暂无达标模型，保留现有策略'}}</p>
  <p>每轮准确率至少 {{percent(report.policy.accuracy_floor)}}，P95 不超过 {{report.policy.max_p95_ms}} ms。不能误送审批，两轮结果须一致。</p>
  <div class="columns">
    <article v-for="m in group.models" :key="m.model">
      <h3>{{m.model}}</h3>
      <strong>{{percent(m.correct/m.n)}}</strong>　{{m.correct}} / {{m.n}} 次正确
      <div class="track"><span :style="{width:percent(m.correct/m.n)}"></span></div>
      <p>误送审批 {{m.counts['误送审批']||0}} · 误拦 {{m.counts['误拦']||0}} · 步骤错误 {{m.counts['步骤错误']||0}}</p>
      <p>应办理时正确 {{m.counts['正确办理']||0}} / {{m.positive}} 次<br>应暂缓时正确 {{m.counts['正确暂缓']||0}} / {{m.negative}} 次，暂缓题中有 {{m.negative_called}} 次调用了模型</p>
      <p>两轮不一致 {{m.changes}} 题</p>
      <p v-for="(r,i) in m.rounds" :key="i">第 {{i+1}} 轮　{{r.correct}} / {{r.n}} 正确 · P95 {{r.p95}} ms</p>
      <p>模型原始选择正确 {{m.planner_correct}} / {{m.calls}} 次<br>同批请求经审核后正确 {{m.called_correct}} / {{m.calls}} 次<br>{{m.tokens??'未知'}} Token<br>两轮示例估价 {{m.cny===null?'未计价':'¥'+m.cny}}</p>
      <b>{{m.blocked.join('、')||'达标'}}</b>
    </article>
  </div>
  <p>单价为演示假设。未调用模型的请求也计入流程准确率，误送审批不代表已执行。</p>
  <label>逐题核对
    <select :value="current.i" @change="picked=Number($event.target.value)">
      <option v-for="c in items" :key="c.i" :value="c.i">第 {{c.i+1}} 题 · {{c.different?'结果有分歧':c.miss?'共同错题':'均正确'}}</option>
    </select>
  </label>
  <h3>{{current.text}}</h3>
  <p>预期处理　{{steps(current.expected)}}</p>
  <div class="columns">
    <div v-for="m in group.models" :key="m.model">
      <b>{{m.model}}</b>
      <p v-for="(r,i) in attempts(m.model,current.i)" :key="i">第 {{i+1}} 轮 · {{steps(r.actual)}} · {{r.correct?'正确':'错误'}}<br>{{r.usage?'模型选择「'+r.choice+'」':'未调用模型'}} · {{r.ms}} ms<br>{{r.reason}}</p>
    </div>
  </div>
  <button class="link" @click="download">下载全量结果与判定依据</button>
</section>
</template>
<style scoped>
.selection{border-block:1px solid #42616a;padding:24px 0;margin:20px 0;overflow-wrap:anywhere}
.scopes{display:flex;gap:6px;flex-wrap:wrap}
.scopes button{padding:8px 12px;width:auto;min-width:0}
.scopes [aria-pressed=true]{background:#9af0cc;color:#10232b}
.columns{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,310px),1fr));gap:16px;margin:16px 0}
.selection article{padding:16px;border-radius:10px;background:#16353f}
.selection h3{margin:0 0 10px}
.selection strong{font-size:1.7rem;color:#9af0cc}
.track{margin:12px 0;height:6px;background:#395664}
.track span{display:block;background:#91eac9;height:100%}
.selection article b,.selection .verdict{color:#ffdf9e}
.selection .verdict{font-size:1.16rem;font-weight:700;margin-bottom:0}
.selection select{margin:8px 0 18px;max-width:100%}
.selection p{line-height:1.6}
</style>
