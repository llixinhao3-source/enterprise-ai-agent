<script setup>
import {computed,ref} from 'vue'
import trace from '../../experiments/platform/results.json'
const emit=defineEmits(['more'])
const phase=ref(-1),view=ref(0)
const rows=computed(()=>trace.stages[Math.max(phase.value,0)])
const submitted=computed(()=>phase.value>=0)
const finished=computed(()=>rows.value.filter(r=>r.status==='done').length)
const names=['员工申请','审批进度','技术细节']
const events={submitted:'提交',approved:'同意',executed:'执行'}
const prompts=['两张单独立审批，报修单只需一人同意。','报修已完成。运输单还没有收到审批意见。','运输单还差一票。第一位审批人重复同意也不会生效。','两张单均已办结，共执行两次，每单一次。']
const next=['同意报修单','同意运输单 · 第一票','同意运输单 · 第二票','查看技术细节']
function advance(){
  if(view.value===0){
    if(!submitted.value)phase.value=0
    view.value=1
  }else if(phase.value===3)view.value=2
  else phase.value++
}
function restart(){phase.value=-1;view.value=0}
function download(){
  const url=URL.createObjectURL(new Blob([JSON.stringify(trace,null,2)],{type:'application/json'}))
  const link=document.createElement('a')
  link.href=url;link.download='platform-replay.json';link.click()
  setTimeout(()=>URL.revokeObjectURL(url),1000)
}
</script>
<template>
<div class="journey">
  <div class="brand"><h1>企业 AI 任务平台</h1><small>V11.1　/　离线实测回放</small></div>
  <div class="steps" role="group" aria-label="演示视角">
    <button v-for="(name,i) in names" :key="i" :aria-pressed="view===i" :disabled="i===1&&!submitted" @click="view=i">{{name}}</button>
    <button class="reset" @click="restart" :disabled="!submitted&&view===0">重来</button>
  </div>
  <div class="story" aria-live="polite">
    <template v-if="view!==2">
      <h2>{{view===0?(submitted?'我的两张申请':'一句话，办两件事'):'已完成 '+finished+' / 2 项'}}</h2>
      <blockquote v-if="view===0">{{trace.request}}</blockquote>
      <p v-else class="guide">{{prompts[phase]}}</p>
      <div class="lanes">
        <div v-for="r in rows" :key="r.job" class="lane">
          <div class="line"><h3>{{r.title}}</h3>
            <b :class="{gold:submitted&&r.status==='pending'}">{{submitted?(r.status==='done'?'已完成':'待审批'):r.required===1?'单人审批':'双人会签'}}</b>
          </div>
          <p>{{r.actions.join(' → ')}}</p>
          <div class="votes">
            <span v-for="i in r.required" :key="i" :class="{yes:i<=r.votes}">{{i<=r.votes?'✓ 已同意':'审批人 '+i}}</span>
            <span :class="{yes:r.attempts}">{{r.attempts?'已执行 '+r.attempts+' 次':'未执行'}}</span>
          </div>
          <small>{{submitted?'任务 #'+r.job+'　·　'+r.votes+'/'+r.required+' 票':'制度依据 '+r.citation}}</small>
        </div>
      </div>
      <div class="action"><button class="primary" @click="advance">{{view===0?(submitted?'继续查看审批':'确认提交两项申请'):next[phase]}} →</button>
        <small>{{view===0?'一次确认，分单审批。使用模拟数据。':'回放不同成员的操作，实际系统按账号分权。'}}</small>
      </div>
    </template>
    <template v-else>
      <h2>{{submitted?'从申请追溯到工具调用':'两项申请如何分单'}}</h2>
      <p class="guide">员工入口按规则拆分，服务端重新校验后在同一事务建单。审批与执行分开记录。</p>
      <div v-for="r in rows" :key="r.job" class="evidenceRow">
        <strong>{{r.title}} · {{r.citation}}</strong>
        <code>{{r.scene}} → {{r.steps.map(s=>s[0]).join(' → ')}}</code>
        <span>{{submitted?r.events.map(e=>events[e]||e).join(' → '):'预览，尚未提交'}}</span>
        <small>模型 {{r.usage}} 次　执行 {{r.attempts}} 次</small>
      </div>
      <p>这次未调用规划模型。两张单都完成后，工具共消耗 7 个模拟点，不能折算为真实费用。</p>
      <div class="action"><button class="primary" @click="download">下载完整实测记录</button><button class="link" @click="view=submitted?1:0">{{submitted?'返回审批':'返回申请'}}</button></div>
    </template>
  </div>
  <div class="more"><span>继续探索</span>
    <button @click="emit('more',1)">审批与成本</button>
    <button @click="emit('more',2)">工程验证</button>
    <button @click="emit('more',3)">更多业务案例</button>
  </div>
</div>
</template>
<style scoped>
.journey{padding:14px 0 30px;--line:#40606a}
.brand,.steps,.action,.more,.votes{display:flex;align-items:center;gap:20px}
.brand{justify-content:space-between}.brand h1{font-size:22px}
.steps,.more{border-bottom:1px solid var(--line)}
.steps button,.more button{padding:12px 0;background:none;border:0;border-radius:0;color:#c0d8da;border-bottom:3px solid transparent}
.steps [aria-pressed=true],.steps button:hover,.more button:hover{color:#9af0cc;border-color:currentColor}
.steps .reset{margin-left:auto;font-size:14px}
.story{padding:clamp(26px,4vw,54px) 0}
.story h2{font-size:clamp(26px,3vw,42px);letter-spacing:-.025em;line-height:1.25}
blockquote,.guide{margin:18px 0 28px;font-size:clamp(17px,1.75vw,21px);color:#e0f4f2}
blockquote{border-left:3px solid #91eac9;padding-left:16px}
.lanes{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));border-radius:12px;background:#17343f}
.lane{padding:24px 30px}.lane+.lane{border-left:1px solid var(--line)}
.lane h3{margin:0;font-size:21px}.lane b{font-size:15px;color:#9af0cc}.lane .gold{color:#ffd19b}
.lane p{font-size:16px;margin:6px 0 22px}
.votes{gap:6px;margin:0 0 12px}.votes span{flex:1;border-top:4px solid #61818c;padding:10px 0;font-size:14px;color:#cae0e3}
.votes .yes{color:#9af0cc;border-color:currentColor}
.action{margin-top:26px;flex-wrap:wrap}.primary{padding:12px 22px}
.more{border-top:1px solid var(--line);border-bottom:0;flex-wrap:wrap}
.more span{font-size:14px;color:#b5cdd2;margin-right:auto}
.evidenceRow{border-top:1px solid var(--line);padding:18px 0;display:grid;grid-template-columns:1fr 1.5fr 1.35fr 1fr;align-items:center;gap:12px}
code{color:#b6dcff;overflow-wrap:anywhere}
@media(max-width:850px){
.lanes,.evidenceRow{grid-template-columns:1fr}.lane+.lane{border-left:none;border-top:1px solid var(--line)}
.lane{padding:16px}.lane h3{font-size:18px}.lane p{font-size:15px;margin:4px 0 14px}
.votes{margin-bottom:0}.votes span{padding:6px 0}
.brand,.steps,.more,.action{gap:10px}.brand h1{font-size:18px}.brand small{font-size:12px}
.more span{display:none}.more,.steps{justify-content:space-between}.more button,.steps button{font-size:14px}
.steps .reset{margin:0}.action .primary{width:100%}.journey{padding-top:0}.story{padding:24px 0}
blockquote,.guide{margin:14px 0 20px}.action{margin-top:18px}
}
</style>
