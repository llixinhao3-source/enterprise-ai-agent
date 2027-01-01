<script setup>
import {computed,ref} from 'vue'
import data from '../../experiments/confirmation/results.json'
import original from '../../experiments/challenge/cases.json'
import extra from '../../experiments/confirmation/unseen.json'
import variants from '../../experiments/confirmation/paraphrases.json'
import probe from '../../experiments/confirmation/paraphrase-results.json'
const fresh=data.rows.slice(original.length).map((r,i)=>({r,text:extra[i][1],label:'新题 '+(i+1)}))
const previous=data.rows.slice(0,original.length).map((r,i)=>({r,text:original[i][2],label:'原题 '+(i+1)})).filter(x=>x.r.candidate)
const examples=[...fresh,...previous]
const index=ref(1)
const current=computed(()=>examples[index.value])
const row=computed(()=>current.value.r)
const shown=ref(false)
const words={confirm:'确认办理',cancel:'取消办理',stop:'原话已撤回'}
const actions={ticket:'建立工单',note:'保存记录',shipment:'登记异常'}
</script>
<template>
<section class="confirmation">
  <h2>V10.5 · 这句话，还要办理吗？</h2>
  <p>14 条双重否定里，模型有 12 次判断为「语义不明」。系统保留原话，把修改后的申请交给员工确认。</p>
  <select aria-label="选择意图确认案例" v-model="index" @change="shown=false">
    <option v-for="(x,i) in examples" :key="i" :value="i">{{x.label}} · {{x.r.semantic?'双重否定':x.r.candidate?'错字':'撤回'}}</option>
  </select>
  <div class="line"><span>员工原话</span><strong>{{current.text}}</strong></div>
  <div v-if="row.candidate" class="line"><span>待确认</span><strong class="proposal">{{row.candidate}}</strong></div>
  <p v-if="row.semantic">模型判断 · {{row.semantic}}　原单已暂停</p>
  <p v-else>{{row.candidate?'原单已暂停，等待员工确认。':'员工已撤回，没有生成确认建议。'}}</p>
  <button type="button" class="primary" :aria-expanded="shown" @click="shown=!shown">{{shown?'收起回执':'查看模拟办理回执'}}</button>
  <div class="receipt" v-if="shown" role="status">
    <strong>{{words[row.action]}}</strong>
    <p v-if="row.child?.status==='pending'">{{row.child.actions.map(a=>actions[a]).join(' → ')}} · 关联单待审批，尚未执行。</p>
    <p v-else>已停止办理，没有送审。</p>
  </div>
  <small>本地接口回放 · 原题 112 条中 98 条首轮符合预期，14 条经模拟确认后送审。新增 21 条中 11 条确认、3 条取消、7 条直接暂停。</small>
  <details class="limits">
    <summary>更多口语表达 · 14 条中仍有 5 条暂停</summary>
    <p>补充题首次仅 5 条走完确认流程，调整后有 9 条。以下说法仍需员工重新说明意图。</p>
    <ul><li v-for="entry in variants.filter((_,i)=>!probe[i].correct)" :key="entry[1]">{{entry[1]}}</li></ul>
  </details>
</section>
</template>
<style scoped>
.confirmation{background:#17343f;color:#ebf7f6;border-radius:12px;padding:22px 24px;margin:16px 0}
h2{margin:0;color:#9af0cc;font-size:21px;text-wrap:balance}
select{width:100%;min-width:0;font-size:16px;margin:4px 0 18px}
.line{display:grid;grid-template-columns:6em 1fr;gap:8px;border-top:1px solid #42606a;padding:14px 0;line-height:1.6}
.line span,small{color:#c3dbdf}.proposal,.receipt strong{color:#9af0cc}
small{display:block;line-height:1.65;margin-top:20px;border-top:1px solid #42606a;padding-top:12px}
.limits{margin-top:16px;line-height:1.6}.limits summary{cursor:pointer;color:#9af0cc}.limits ul{padding-left:20px}.receipt{margin-top:16px}.receipt p{margin:4px 0 0}
@media(max-width:600px){.confirmation{padding:14px}.line{grid-template-columns:1fr;gap:3px}.line span{font-size:14px}}
</style>
