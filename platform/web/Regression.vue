<script setup>
import {computed,ref} from 'vue'
import report from '../../experiments/regression/results.json'
import actions from '../../business/planning.json'
const group=ref('original'), all=ref(false), marks=ref({})
const selected=computed(()=>report.groups[group.value])
const names={ticket:'开工单',shipment:'登记异常',note:'存记录',report:'统计数量'}
const plan=steps=>steps?.map(k=>names[k]).join(' → ')||'暂缓'
const display=r=>r.stage==='送审'?plan(r.actual):r.stage
const rows=computed(()=>selected.value.cases.map(([scene,text,expected],i)=>({
  scene,text,expected,i,change:selected.value.changes[i],a:selected.value.runs.v1.rows[i],b:selected.value.runs.v3.rows[i]
})).filter(r=>all.value||r.change!=='保持').sort((a,b)=>['退步','仍错','修复','保持'].indexOf(a.change)-['退步','仍错','修复','保持'].indexOf(b.change)))
function options(scene){
  const labels=Object.values(actions[scene])
  const choices=['暂停','仅主动作']
  for(let n=1;n<(1<<labels.length);n++)choices.push('主动作并'+labels.filter((_,i)=>n&(1<<i)).join('、'))
  return choices
}
const reviews=computed(()=>Object.entries(marks.value).filter(([,v])=>v).map(([i,expected])=>{
  const [scene,text]=report.groups.original.cases[i]
  return {case:Number(i)+1,scene,text,expected}
}))
function save(){
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([JSON.stringify({report,reviews:reviews.value},null,2)],{type:'application/json'}))
  a.download='review.json'
  a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
</script>
<template>
<details class="regression">
  <summary>送审质量复核 · V9.3</summary>
  <h2>修复了 4 单，却漏掉了原本能办的培训归档</h2>
  <p class="verdict"><b>暂不发布</b>　原题第 8 题要求归档并统计数量。现行版两步都送审了，候选版直接暂停。</p>
  <div class="switch">
    <button v-for="(s,key) in report.groups" :key="key" :aria-pressed="group===key" @click="group=key;all=false">
      {{key==='original'?'原题复测':'独立新题'}} · {{s.cases.length}} 题
      <strong>{{s.runs.v1.summary.correct}} → {{s.runs.v3.summary.correct}} 题正确</strong>
    </button>
  </div>
  <div class="line">
    <span aria-live="polite">办理题送对 {{selected.runs.v1.summary.positive}} → {{selected.runs.v3.summary.positive}} / 12　负例两版均拦截 {{selected.runs.v3.summary.negative}} / {{selected.cases.length-12}}</span>
    <button class="link" @click="all=!all">{{all?'只看变化和错题':'查看全部题目'}}</button>
  </div>
  <div class="cols heading"><span>业务请求</span><span>现行 v1</span><span>候选 v3</span><span>结果</span></div>
  <details v-for="r in rows" :key="group+r.i" class="item">
    <summary class="cols">
      <span>第 {{r.i+1}} 题 · {{r.text}}</span>
      <span><small>现行 </small>{{display(r.a)}}</span>
      <span><small>候选 </small>{{display(r.b)}}</span>
      <b :class="{warn:!r.b.correct}">{{r.change}}　⌄</b>
    </summary>
    <div class="evidence">
      <strong>预期动作 · {{plan(r.expected)}}</strong>
      <p v-for="v in ['a','b']" :key="v">{{v==='a'?'现行':'候选'}} · {{r[v].choice||'未调用模型'}} · {{r[v].reason||r[v].stage}}</p>
      <label v-if="group==='original'">人工复核后的预期动作
        <select v-model="marks[r.i]"><option :value="undefined">未标注</option><option v-for="opt in options(r.scene)" :key="opt">{{opt}}</option></select>
      </label>
      <p v-else>新题仅供检验，不能在这里修改答案。</p>
    </div>
  </details>
  <p>展开原题可标注预期动作。标注仅保留在本页，刷新前请下载。原始得分和线上版本保持不变。</p>
  <button class="export" @click="save">下载对照记录与 {{reviews.length}} 条标注</button>
  <p>两个本地模型，72 次模拟业务提交。负例均由前置规则拦截，全程未执行工具。</p>
</details>
</template>
<style scoped>
.regression{padding:20px 24px;background:#17343f;border:0;border-radius:12px;margin:14px 0;font-variant-numeric:tabular-nums}
.regression>summary{color:#9af0cc;font-size:19px;font-weight:650}
h2{margin:20px 0 10px;font-size:23px;text-wrap:balance}
p,.heading{line-height:1.6;color:#c2dce0;margin:10px 0}
.verdict b,.warn{color:#ffcf90}
.switch{display:flex;gap:10px;margin:18px 0 10px}
.switch button{padding:12px 16px;flex:1;text-align:left;background:#102a35;color:#c2dce0;border:1px solid #537580}
.switch button[aria-pressed=true]{background:#204e4b;border-color:#9af0cc;color:#afffdf}
.switch strong{display:block;font-size:20px;color:white;margin-top:5px}
.cols{display:grid;grid-template-columns:minmax(0,2.3fr) 1fr 1fr 5em;gap:12px;align-items:center}
.item{border:0;border-top:1px solid #46646e;margin:0;padding:0;background:none;border-radius:0}
.item summary{cursor:pointer;font-size:15px;line-height:1.55;padding:12px 0;color:#effafa}
.item summary:hover{background:#20444e}
.item b:not(.warn){color:#9af0cc}
.heading{font-size:14px;margin:14px 0 6px}
small{display:none}
.evidence{background:#102a35;padding:15px;line-height:1.6}
select{width:100%;max-width:420px;display:block;margin-top:5px}
@media(max-width:780px){.regression{padding:14px}.cols{grid-template-columns:1fr 1fr;gap:5px}.cols span:first-child{grid-column:1/-1}.heading{display:none}.cols b{grid-column:1/-1}small{display:inline;color:#b3cfd6}.switch button{padding:10px 7px;font-size:13px}.switch strong{font-size:16px}h2{font-size:18px}.line{font-size:14px}.item summary{font-size:14px}}
</style>
