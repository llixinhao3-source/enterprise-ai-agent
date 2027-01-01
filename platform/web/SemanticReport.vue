<script setup>
import {computed,ref,watch} from 'vue'
import report from '../../experiments/semantic114/results.json'
import before from '../../experiments/semantic114/before.json'
import data from '../../experiments/semantic114/cases.json'
const names={rules:'配置规则',vector:'BGE 向量',model:'Qwen 3B',hybrid:'组合方案'}
const title=k=>data.catalog.find(s=>s.key===k)?.title||'不推荐'
const groups=['追加验证','开发题','调优前']
const tab=ref(0), index=ref(0), rates=ref([0,0,0])
const rows=computed(()=>[report.rows.slice(data.cases.length),report.rows.slice(0,data.cases.length),before.rows][tab.value])
const row=computed(()=>rows.value[index.value])
const price=(k)=>rows.value.reduce((sum,r)=>sum+(r[k].embed*rates.value[0]+r[k].input*rates.value[1]+r[k].output*rates.value[2])/1e6,0)
const summary=computed(()=>Object.keys(names).map(k=>{
  const ms=rows.value.map(r=>r[k].ms).sort((a,b)=>a-b), n=ms.length
  const wrong=rows.value.filter(r=>r[k].key&&r[k].key!==r.expected).length
  const miss=rows.value.filter(r=>!r[k].key&&r.expected).length
  return {k,wrong,miss,correct:n-wrong-miss,calls:rows.value.reduce((a,r)=>a+r[k].calls,0),median:((ms[Math.floor((n-1)/2)]+ms[Math.floor(n/2)])/2).toFixed(2)}
}))
const valid=computed(()=>rates.value.every(x=>Number.isFinite(x)&&x>=0&&x<=1000000))
watch(rows,list=>{index.value=Math.max(0,list.findIndex(r=>r.hybrid.key!==r.expected))},{immediate:true})
</script>
<template>
<details class="semantic">
  <summary><b>业务识别评测</b>　<small>规则、向量和模型如何取舍</small></summary>
  <div class="tabs"><button v-for="(name,i) in groups" :key="i" :aria-pressed="tab===i" @click="tab=i">{{name}}</button></div>
  <h3>组合方案判断正确 {{summary[3].correct}} / {{rows.length}}，调用模型 {{summary[3].calls}} 次</h3>
  <p>该停下时没有推荐也计为正确。多项业务同时命中时，等待员工选择。耗时取本机预热后的中位数。</p>
  <div class="grid heading"><span>方案</span><span>正确</span><span>误推</span><span>漏识</span><span>模型调用</span><span>毫秒</span></div>
  <div class="grid" v-for="s in summary" :key="s.k" :class="{mint:s.k==='hybrid'}">
    <b>{{names[s.k]}}</b><span>{{s.correct}}</span><span>{{s.wrong}}</span><span>{{s.miss}}</span><span>{{s.calls}}</span><span>{{s.median}}</span>
  </div>
  <label>逐题核对
    <select v-model="index"><option v-for="(r,i) in rows" :value="i" :key="i">{{i+1}} · {{r.text}}</option></select>
  </label>
  <p>{{row.kind}} · 预期{{row.expected?'办理':''}}{{title(row.expected)}}。{{row.text}}</p>
  <div class="line" v-for="(name,k) in names" :key="k">
    <span>{{name}}</span>
    <span :class="row[k].key===row.expected?'mint':'gold'">{{row[k].key===row.expected?'正确':row[k].key?'误推':'漏识'}} · {{title(row[k].key)}}</span>
  </div>
  <details><summary>估算这组请求的费用</summary>
    <p>每百万 Token 单价（元）。默认零单价仅供试算，未计设备与电费。</p>
    <div class="rates"><label v-for="(name,i) in ['向量输入','模型输入','模型输出']" :key="i">{{name}}<input type="number" min="0" step="any" v-model.number="rates[i]"></label></div>
    <p v-if="!valid" role="alert">请填写 0 至 1000000 之间的单价。</p>
    <template v-else><p v-for="s in summary" :key="s.k">{{names[s.k]}}　¥{{price(s.k).toFixed(6)}}</p></template>
  </details>
</details>
</template>
<style scoped>
.semantic{margin:22px 0;border-block:1px solid #52707b;padding:18px 0}
.semantic>summary{font-size:20px}.tabs,.rates{display:flex;flex-wrap:wrap;gap:10px;margin:18px 0}
button[aria-pressed=true]{background:#9af0cc;color:#10232b;border-color:#9af0cc}
h3{font-size:21px;margin:12px 0}
.grid{display:grid;grid-template-columns:1.6fr repeat(3,1fr) 1.3fr 1.3fr;padding:12px 0;border-bottom:1px solid #385965;text-align:right;align-items:center}
.grid>:first-child{text-align:left}.heading{color:#bbd2d5}.line{margin:8px 0}
label{display:block;min-width:0;margin:18px 0 0}
.rates label{flex:1 1 140px;margin:0}
select{max-width:100%;text-overflow:ellipsis}
details details{margin-top:16px}
@media(max-width:550px){.grid{font-size:13px;grid-template-columns:1.7fr repeat(3,1fr) 1.2fr 1.6fr}.tabs{gap:6px}button{font-size:14px;padding:10px}.semantic small{display:block}h3{font-size:18px}}
</style>
