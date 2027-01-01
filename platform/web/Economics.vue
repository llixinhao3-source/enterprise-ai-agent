<script setup>
import {computed,ref} from 'vue'
import evidence from '../../experiments/economics/results.json'
import defaults from '../../business/economics.json'
import {compareBatch} from './return.mjs'
defineProps(['scenes'])
const covered=[...new Set(evidence.cases.map(row=>row[0]))]
const scope=ref('')
const inputs=ref({...defaults})
const labels={manual:'全人工',rules:'规则 + 人工',model:'模型优先',hybrid:'规则优先 + 模型'}
const fields={hourly:'人工时薪（元）',manual:'手工每单（分）',check:'复核每单（分）',overhead:'本批 AI 额外投入（元）'}
const batch=computed(()=>compareBatch(evidence.runs,scope.value,inputs.value))
const rows=computed(()=>evidence.runs.hybrid.rows.filter(r=>!scope.value||r.scene===scope.value))
const misses=computed(()=>rows.value.filter(r=>!r.correct))
const baseline=computed(()=>evidence.runs.model.rows.filter(r=>!scope.value||r.scene===scope.value))
const peak=computed(()=>Math.max(1,...batch.value.plans.map(p=>p.total??0)))
const cash=n=>n===null?'缺少计价':'¥'+n.toFixed(2)
const diff=computed(()=>batch.value.limit===null?null:batch.value.limit-inputs.value.overhead)
function save(){
  const a=document.createElement('a')
  const payload={scene:scope.value||'all',assumptions:inputs.value,estimate:batch.value,
    evidence:{...evidence,cases:evidence.cases.map((c,i)=>[i+1,...c]).filter(c=>!scope.value||c[1]===scope.value),
      runs:{model:{rows:baseline.value},hybrid:{rows:rows.value}}}}
  a.href=URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)],{type:'application/json'}))
  a.download='economics.json'
  a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
</script>
<template>
<details class="economics">
  <summary>业务成本对照 · V9.5</summary>
  <div class="line">
    <h2>哪些请求值得调用模型？</h2>
    <select aria-label="成本对照场景" v-model="scope">
      <option value="">全部场景</option>
      <option v-for="key in covered" :key="key" :value="key">{{scenes[key]}}</option>
    </select>
  </div>
  <p>同一批 {{rows.length}} 道模拟题，先用规则处理明确请求，模型调用从 <b>{{baseline.filter(r=>r.usage).length}} 次降到 {{rows.filter(r=>r.usage).length}} 次</b>，规划正确数从 <b>{{baseline.filter(r=>r.correct).length}} 提高到 {{rows.length-misses.length}}</b>。</p>
  <div class="line"><h3>本批成本试算</h3><button class="link" @click="inputs={...defaults}">恢复示例</button></div>
  <div class="fields">
    <label v-for="(title,k) in fields" :key="k">{{title}}
      <input :name="k" type="number" min="0" max="1000000000" step="any" v-model="inputs[k]">
    </label>
  </div>
  <template v-if="batch">
    <div class="costs">
      <div class="row head"><span>处理方式</span><span>人工分钟</span><span>模型调用</span><span>成本对比</span><span>合计</span></div>
      <div v-for="p in batch.plans" class="row" :key="p.key">
        <b>{{labels[p.key]}}</b><span>{{+p.minutes.toFixed(2)}} 分</span><span>{{p.calls}} 次</span>
        <div class="track"><i :style="{width:(100*p.total/peak)+'%'}"></i></div><b>{{cash(p.total)}}</b>
      </div>
    </div>
    <p role="status" v-if="diff!==null" class="result">
      规则优先接入模型后，相比规则加人工，{{Math.abs(diff)<0.005?'两者成本相近':(diff>0?'预计节省 ':'预计多花 ')+cash(Math.abs(diff))}}。
      <template v-if="batch.limit>0">本批 AI 额外投入的收支平衡点约为 {{cash(batch.limit)}}。</template>
      <template v-else>即使没有额外投入，也没有成本优势。</template>
    </p>
    <p>两种模型策略使用本机实测结果。全人工与规则加人工为推算，后者将 {{batch.plans[1].delegated}} 道需调用模型的题交给人工。工时和投入均为假设。</p>
    <details class="method">
      <summary>核对算法和 {{misses.length}} 道规则优先策略错题</summary>
      <p>每单自动判断都需人工复核，包括暂缓。判断错误再加一次完整手工处理。假设人工能发现并修正所有错误。全人工和直接转人工的请求只计手工时间。</p>
      <p>模型优先的示例规划费为 ¥{{batch.plans[2].fee?.toFixed(6)??'未知'}}，规则优先为 ¥{{batch.plans[3].fee?.toFixed(6)??'未知'}}。两种模型方案分别加一次本批额外投入。切换场景后按新批次独立计算，不能把各场景总额相加。</p>
      <div class="miss" v-for="r in misses" :key="r.case"><b>{{evidence.cases[r.case-1][1]}}</b><br>{{r.reason}}</div>
    </details>
    <button class="link" @click="save">下载本批假设、试算与逐题记录 ↓</button>
  </template>
  <p v-else role="alert">请填完四项假设，输入 0 至 10 亿之间的数字。</p>
</details>
</template>
<style scoped>
.economics{background:#17343f;padding:20px 24px;border:0;border-radius:12px;margin:14px 0;font-variant-numeric:tabular-nums}
summary{color:#9af0cc;font-size:19px;font-weight:650}
.line{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin:16px 0 8px}
h2,h3{margin:0;font-size:23px}h3,.method summary{font-size:16px}
p,.miss{color:#c2dce0;line-height:1.65;margin:10px 0}
p b,.miss b{color:#fff}
.fields{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}
label,.head{color:#bfd7de;font-size:14px}
input{display:block;margin-top:6px;width:100%;min-width:0}
.costs{margin:18px 0 12px}
.row{display:grid;grid-template-columns:1.6fr 1fr 1fr 3fr 1fr;gap:14px;align-items:center;text-align:right;border-bottom:1px solid #43616a;padding:11px 0}
.row>:first-child,.head>:nth-child(4){text-align:left}
.track{height:10px;background:#284955}
i{display:block;background:#93bfe4;height:100%}
.row:last-child i{background:#9af0cc}
.result{color:#afffdf;font-weight:600}
.method{padding:10px 0}
.miss{border-top:1px solid #43616a;padding-top:8px}
@media(max-width:760px){
.economics{padding:14px}.fields{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}label{font-size:13px}
.row{grid-template-columns:1.8fr 1fr .9fr 1.1fr;gap:4px;font-size:13px;overflow-wrap:anywhere}
.head span:nth-child(4){display:none}.track{grid-column:1/-1;grid-row:2;height:5px;margin-top:5px}
h2{font-size:18px}select{max-width:100%}
}
</style>
