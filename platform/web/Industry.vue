<script setup>
import {computed,ref} from 'vue'
import profiles from '../../business/industries.json'
import records from '../../experiments/industries/workflows.json'
import first from '../../experiments/industries/first.json'
import repeat from '../../experiments/industries/repeat.json'
import before from '../../experiments/intent/before.json'
import after from '../../experiments/intent/after.json'
import additional from '../../experiments/intent/cases.json'
import challenge from '../../experiments/intent/challenge.json'
import recoveries from '../../experiments/recovery/results.json'
const example=ref(0), choice=ref('')
const source=computed(()=>recoveries[example.value])
const lookup=act=>recoveries.find(r=>r.text===source.value.text && r.resolution.action===act)
const selected=computed(()=>lookup(choice.value))
const groups={additional:'售后对照',challenge:'新表述',original:'三行业回归'}
const inputs={additional,challenge,original:repeat.cases}
const group=ref('additional'), row=ref(1)
const result=computed(()=>after[group.value].rows[row.value])
const previous=computed(()=>before[group.value]?.rows[row.value])
const plan=r=>r?.map(a=>actions[a]).join(' → ') || '暂停'
const paths={rules:'规则',model:'模型',ask:'补充资料',stop:'拦截'}
const scene=ref('returns'), index=ref(0)
const p=computed(()=>profiles[scene.value])
const log=computed(()=>records[scene.value])
const sample=computed(()=>log.value.tests[index.value])
const cases=computed(()=>repeat.runs.hybrid.rows.filter(r=>r.scene===scene.value))
const titles={request:'标准申请',second:'另一种表述',missing:'资料缺失',question:'咨询',stop:'撤销',blocked:'越权请求'}
const actions={ticket:'创建工单',note:'保存记录'}
const states={ready:'可提交',ask:'请补充',stop:'已暂停'}
const audit={submitted:'员工提交',approved:'审批通过',executed:'写入本地'}
const count=k=>repeat.runs.hybrid.rows.filter(r=>r.scene===k && r.correct).length
function save(){
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([JSON.stringify({profiles,records,first,repeat,inputs,before,after,recoveries},null,2)],{type:'application/json'}))
  a.download='industry-evaluation.json'
  a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
</script>
<template>
<details class="industry" open>
  <summary>申请确认与恢复 · V9.9</summary>
  <h2>退货原因有歧义，先问提交人</h2>
  <p>选择一张申请，回放不同处理方式。下方记录来自本地测试，离线操作不会提交订单。</p>
  <div class="tabs samples" aria-label="申请示例">
    <button v-for="(r,i) in recoveries.slice(0,2)" :key="i" :aria-pressed="example===i" @click="example=i;choice=''">
      {{i?'仅审核工单':'审核工单与售后笔记'}}<b>{{r.question.split('”')[0].slice(1)}}</b>
    </button>
  </div>
  <section class="resolution" aria-live="polite">
    <blockquote>{{source.text}}</blockquote>
    <template v-if="!selected">
      <h3>{{source.question}}</h3>
      <p>需两位审批人分别同意。{{example?'':'附加的售后笔记会一并保留。'}}</p>
      <div class="choices">
        <button class="primary" @click="choice='confirm'">确认提交</button>
        <button @click="choice='edit'">改为“{{lookup('edit').resolution.value}}”并送审</button>
        <button @click="choice='cancel'">取消办理</button>
      </div>
    </template>
    <template v-else>
      <h3 v-if="choice==='cancel'">原单 #{{selected.source}} 已取消办理</h3>
      <h3 v-else>原单 #{{selected.source}} → 审批单 #{{selected.resolution.child}}</h3>
      <p v-if="choice==='cancel'">原始申请保留，未生成审批单，工具执行 0 次。</p>
      <template v-else>
        <p>{{choice==='edit'?'原因已改为“'+selected.resolution.value+'”':'原文已确认'}} · {{plan(selected.steps)}}</p>
        <div class="trail"><span>提交人确认</span><span>→　首人同意，继续等待</span><span>→　第二人同意，本地执行一次</span></div>
        <p>两次并发提交返回同一张审批单，未重复创建。</p>
      </template>
      <button class="link" @click="choice=''">换一种处理方式</button>
    </template>
  </section>
  <details class="previous"><summary>V9.8 · 查看原始误判与 53 道分流测试</summary>
  <h2>“尺码不合”是退货原因，“不要提交”才是撤销指令</h2>
  <p>只在完整的原因字段中识别已配置的描述。撤销、越权和部门暂停词仍检查全文。以下回放只验证送审计划，未执行退款。</p>
  <div class="tabs scope">
    <button v-for="(name,k) in groups" :key="k" :aria-pressed="group===k" @click="group=k;row=k==='challenge'?2:k==='original'?9:1">
      {{name}}<b><template v-if="before[k]">{{before[k].summary.correct}} → </template>{{after[k].summary.correct}} / {{after[k].summary.total}}</b>
    </button>
  </div>
  <section class="replay" aria-live="polite">
    <div class="line"><h3>逐题回放</h3>
      <select v-model="row" aria-label="选择测试题"><option v-for="(r,i) in after[group].rows" :key="i" :value="i">第 {{i+1}} 题 · {{r.correct?'通过':'误判'}}</option></select>
    </div>
    <blockquote>{{inputs[group][row][1]}}</blockquote>
    <p v-if="previous">修复前 · {{paths[previous.path]}}　{{plan(previous.actual)}}　{{previous.reason}}</p>
    <p>当前 · {{paths[result.path]}}　<b :class="{warn:!result.correct}">{{plan(result.actual)}}</b>　{{result.correct?'符合预期':'预期应'+plan(result.expected)}}</p>
    <p v-if="group==='challenge'">规则定稿后另写 12 题，6 道应暂停请求全部拦截。<span class="warn">第 3、5 题的退货原因未被识别，正常申请被暂停。</span></p>
    <p v-else>同题对照 · 模型调用 {{before[group].summary.calls}} → {{after[group].summary.calls}} 次。样例为模拟申请，未测生产流量。</p>
  </section>
  </details>
  <details class="history"><summary>V9.7 · 查看员工预览与跨行业历史记录</summary>
  <h2>三类申请，复用工单与留档两种工具</h2>
  <p>员工一次确认三项申请，系统拆成三张单，分别审批。以下是临时部门的实测回放，未操作设备、退款、下单或付款。</p>
  <div class="tabs">
    <button v-for="(v,k) in profiles" :key="k" :aria-pressed="scene===k" @click="scene=k;index=0">
      {{v.industry}} · {{v.approvals}} 人审批<b>{{v.title}}</b>
    </button>
  </div>
  <section aria-live="polite">
    <div class="line">
      <h3>员工申请预览</h3>
      <select v-model="index" aria-label="申请样例"><option v-for="(item,i) in log.tests" :value="i" :key="i">{{titles[item.field]}}</option></select>
    </div>
    <blockquote>{{p[sample.field]}}</blockquote>
    <p><b :class="{warn:sample.state!=='ready'}">{{states[sample.state]}}</b>　{{sample.message || p.goal}}</p>
    <template v-if="index===0">
      <div class="trail"><span v-for="(a,i) in log.audit" :key="i">{{i?'→　':''}}{{a==='approved'?('第 '+i+' 人同意'):audit[a]}}</span></div>
      <p>{{log.citation}} · {{p.owner}}　{{actions[p.tool]}} 1 次，重复确认未重复建单。</p>
    </template>
    <p v-else-if="index===1">本次否决演练中，审批人退回申请，工具执行 0 次。</p>
    <h3>自动规划复测 · {{p.title}}</h3>
    <p>规则优先答对 <b>{{count(scene)}} / {{cases.length}}</b> 道，含 4 道应暂停的请求。上方员工预览走独立的规则流程。</p>
    <div class="miss" v-for="m in cases.filter(r=>!r.correct)" :key="m.case">
      <span>{{repeat.cases[m.case-1][1]}}</span><b class="warn">{{m.reason}}</b>
    </div>
    <p v-if="count(scene)===cases.length">本组题全部通过。仅有 3 道正例，仍需更多未见样本。</p>
  </section>
  <details class="evidence">
    <summary>查看三类业务的两轮结果与费用</summary>
    <p v-for="(run,key) in repeat.runs" :key="key">
      <b>{{key==='model'?'模型优先':'规则优先'}}</b>　首轮 {{first.runs[key].summary.correct}} / 21，失败 {{first.runs[key].summary.errors}} 次。
      复测 {{run.summary.correct}} / 21，正例 {{run.summary.positive}} / 9，模型调用 {{run.summary.calls}} 次，示例规划费 ¥{{run.summary.known_cny}}。
    </p>
    <p>两轮使用同一批模拟题。首轮模型优先有两笔费用未知。12 个负例由前置条件拦截，未执行工具。</p>
  </details>
  </details>
  <button class="link" @click="save">下载业务配置、流程记录与逐题结果 ↓</button>
</details>
</template>
<style scoped>
.samples{grid-template-columns:repeat(2,minmax(0,1fr))}
.resolution{padding:0 0 14px}.choices{display:flex;gap:10px;flex-wrap:wrap}
.resolution h3{line-height:1.6}.previous{padding-top:16px;border-top:1px solid #43616a}.previous>summary{font-size:16px}
@media(max-width:740px){.choices{display:grid;grid-template-columns:1fr}.choices button{min-height:44px}}
.history{margin:16px 0;padding:14px 0;border-block:1px solid #43616a}.history>summary{font-size:16px}.replay select{max-width:62%}.industry{background:#17343f;border:0;border-radius:12px;padding:20px 24px;margin:14px 0;font-variant-numeric:tabular-nums}
summary,b{color:#9af0cc}summary{font-size:19px;font-weight:650}
h2{margin:18px 0 8px;font-size:23px;text-wrap:balance}
h3{font-size:17px;margin:14px 0 8px}
p,.miss{line-height:1.6;color:#c2dce0;margin:10px 0}
.tabs{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:16px 0}
.tabs button{background:#102a35;border:1px solid #537580;text-align:left;padding:12px 15px;color:#c2dce0;font-size:14px}
.tabs button[aria-pressed=true]{background:#204e4b;border-color:#9af0cc}
.tabs button:hover{border-color:white}
.tabs b{display:block;font-size:18px;margin-top:4px;color:white}
.line{display:flex;align-items:center;justify-content:space-between;gap:8px}
.line h3{margin:0}
select{width:auto;max-width:52%}
blockquote{margin:12px 0;padding:10px 14px;border-left:3px solid #86d5bf;background:#102a35;line-height:1.6}
.trail{display:flex;gap:14px;flex-wrap:wrap;font-weight:600;color:#acf5da}
section h3:not(.line h3){padding-top:14px;border-top:1px solid #42606a}
.warn{color:#ffcf90}
.miss{display:flex;justify-content:space-between;gap:10px;border-top:1px solid #375561;padding-top:10px;font-size:15px}
.evidence{padding:12px 0;border-block:1px solid #43616a;margin:12px 0}
.evidence summary{font-size:16px}
@media(max-width:740px){
.industry{padding:14px}.tabs{grid-template-columns:1fr;gap:6px}.tabs button{display:flex;align-items:center;justify-content:space-between;padding:9px 10px;font-size:13px}.tabs b{font-size:15px;margin:0}
h2{font-size:18px}h3{font-size:16px}.miss{flex-direction:column;gap:2px}.trail{font-size:14px;gap:7px}}
</style>
