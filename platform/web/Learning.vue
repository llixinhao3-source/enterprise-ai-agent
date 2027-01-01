<script setup>
import {computed,ref} from 'vue'
import data from '../../experiments/learning/results.json'
import cases from '../../experiments/learning/cases.json'
const step=ref(0)
const index=ref(cases.findIndex(c=>c.status==='held'))
const sample=computed(()=>cases[index.value])
const labels=['员工反馈','回归验证','复核发布','版本回滚']
const result=computed(()=>[
  ['应办理却暂停','原提交人标记漏办。系统从业务词典中找到了可供复核的表达「'+data.phrase+'」。'],
  [data.checks+' 项规则检查通过','133 条历史输入的纠错建议保持不变。原单生成候选，另外 5 条撤回或越界变体均暂停。'],
  ['部门词典 v'+data.published.revision,'独立复核后，管理员发布。新申请先交给员工确认，另一部门的同一句话仍暂停。'],
  ['回滚至原有规则 · v'+data.rollback.revision,'新申请再次暂停。旧申请和原来的复核记录保留。']
][step.value])
</script>
<template>
<section class="learning">
  <h2>V10.6 · 一条漏办反馈怎样改变下一次申请？</h2>
  <p>员工原话</p>
  <h3>{{data.text}}</h3>
  <div class="steps" role="group" aria-label="词典变更回放">
    <button v-for="(label,i) in labels" :key="label" :aria-pressed="step===i" @click="step=i">{{i+1}}　{{label}}</button>
  </div>
  <div class="outcome" aria-live="polite">
    <strong>{{result[0]}}</strong>
    <p>{{result[1]}}</p>
    <p v-if="step===0">提示词建议 · {{data.prompt}}</p>
    <p v-if="step===2" class="accent">待员工确认 · {{data.candidate}}</p>
  </div>
  <details>
    <summary>哪些修改被拦截？</summary>
    <p>在原话后补上「作废」，新词典无法生成有效候选，复核被拦截。未复核发布、员工撤回反馈后沿用旧复核、重复发布旧版本也都被拒绝。</p>
  </details>
  <details class="cases">
    <summary>5 条历史错题 · 4 条经确认送审，1 条仍暂停</summary>
    <p>这组题用于调整词典，结果只反映已知问题的修复情况。</p>
    <select v-model="index" aria-label="查看历史口语错题">
      <option v-for="(entry,i) in cases" :key="entry.case" :value="i">口语第 {{entry.case}} 题 · {{entry.status==='pending'?'待审批':'仍暂停'}}</option>
    </select>
    <p class="source">{{sample.source}}</p>
    <p class="accent">{{sample.candidate?'确认后送审 · '+sample.candidate:'词典中没有适用的改写方式，保留暂停，等待员工重新说明。'}}</p>
  </details>
  <small>临时部门的接口实测回放 · 只改变后续申请的确认提示，不会自动批准工单。</small>
</section>
</template>
<style scoped>
.learning{background:#17343f;color:#ebf7f6;border-radius:12px;padding:22px 24px;margin:16px 0}
h2{margin:0;color:#9af0cc;font-size:21px;text-wrap:balance}h3{margin:0 0 20px;font-size:19px}
.steps{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}
button{padding:11px 5px;background:#244854;color:#ebf7f6;border:1px solid #507785;cursor:pointer}
button[aria-pressed=true]{color:#12313a;background:#9af0cc;border-color:#9af0cc;font-weight:700}
.outcome{margin:18px 0;border-bottom:1px solid #42606a;padding:4px 0}
strong{font-size:18px}.accent,summary{color:#9af0cc}summary{cursor:pointer}
.cases{margin-top:14px}.cases select{width:100%;min-width:0;font-size:16px}
small{display:block;margin-top:16px;color:#c3dbdf;line-height:1.65}
@media(max-width:700px){.learning{padding:14px}.steps{grid-template-columns:repeat(2,1fr)}button{font-size:14px}}
</style>
