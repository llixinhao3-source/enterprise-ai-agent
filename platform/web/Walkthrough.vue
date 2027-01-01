<script setup>
import {computed,ref,nextTick} from 'vue'
import Overview from './Overview.vue'
import CaseDesk from './CaseDesk.vue'
import PathMap from './PathMap.vue'
import report from '../../experiments/impact/results.json'
import alerts from '../../experiments/diagnostics/results.json'
import trace from '../../experiments/platform/results.json'
const emit=defineEmits(['more'])
const phase=ref(-1),view=ref(0)
const rows=computed(()=>trace.stages[Math.max(phase.value,0)])
const submitted=computed(()=>phase.value>=0)
const finished=computed(()=>rows.value.filter(r=>r.status==='done').length)
const names=['员工申请','独立审批','管理概览','技术架构','行业案例']
const guide=ref(true),ended=ref(false),heading=ref(null),cycle=ref(0)
const times=['0:00–0:45','0:45–1:45','1:45–2:45','2:45–4:00','4:00–5:00']
const notes=['核对两项业务的执行范围，再一次确认。','观察运输单只有一票时，哪些工具还不能执行。','切换工时口径，核对收益是否仍能覆盖投入。','选择节点，追溯制度、审批和工具调用。','切换行业，比较缺少资料和越权时的处理。']
function go(i){
  view.value=i
  ended.value=false
  nextTick(()=>{heading.value?.focus({preventScroll:true});window.scrollTo(0,0)})
}
function resetAll(){cycle.value++;phase.value=-1;go(0)}
function open(target,options){emit('more',1,target,options)}

const events={submitted:'提交',approved:'同意',executed:'执行'}
const prompts=['两张单独立审批，报修单只需一人同意。','报修已完成。运输单还没有收到审批意见。','运输单还差一票。第一位审批人重复同意也不会生效。','两张单均已办结，共执行两次，每单一次。']
const next=['同意报修单','同意运输单 · 第一票','同意运输单 · 第二票','查看管理概览']
function advance(){
  if(view.value===0){
    if(!submitted.value)phase.value=0
    go(1)
  }else if(phase.value===3)go(2)
  else phase.value++
}

function download(){
  const url=URL.createObjectURL(new Blob([JSON.stringify(trace,null,2)],{type:'application/json'}))
  const link=document.createElement('a')
  link.href=url;link.download='platform-replay.json';link.click()
  setTimeout(()=>URL.revokeObjectURL(url),1000)
}
</script>
<template>
<div class="journey">
  <div class="brand"><h1 ref="heading" tabindex="-1">企业 AI 任务平台 <small>V12.0</small></h1>
    <button class="tour" :aria-pressed="guide" @click="guide=!guide">{{guide?'退出导览':'五分钟导览'}}</button>
  </div>
  <div class="steps" role="group" aria-label="演示视角">
    <button v-for="(name,i) in names" :key="i" :aria-pressed="view===i" :disabled="i===1&&!submitted" @click="go(i)"><span>0{{i+1}}　</span>{{name}}</button>
    <button class="reset" @click="resetAll" :disabled="!submitted&&view===0">重置</button>
  </div>
  <div v-if="guide" class="cue"><b>五分钟导览　{{times[view]}}</b><span>{{notes[view]}}</span></div>
  <div class="story" aria-live="polite" :key="cycle">
    <template v-if="view<2">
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
        <small>{{view===0?'离线回放 · 一次确认，分单审批。':'回放不同成员的操作，实际系统按账号分权。'}}</small>
      </div>
    </template>
    <div v-show="view===2">
      <h2>部门 AI 投入能否回本？</h2>
      <p class="guide">独立模拟月报，与首页两张申请分开统计。</p>
      <Overview :report="report" :alerts="alerts" sample @open="open"/>
      <div class="action"><button class="primary" @click="go(3)">查看技术架构 →</button></div>
    </div>
    <div v-show="view===3">
      <h2>{{submitted?'从申请追溯到工具调用':'两项申请如何分单'}}</h2>
      <p class="guide">员工入口按规则拆分，服务端重新校验后在同一事务建单。审批与执行分开记录。</p>
      <PathMap/>
      <div v-for="r in rows" :key="r.job" class="evidenceRow">
        <strong>{{r.title}} · {{r.citation}}</strong>
        <code>{{r.scene}} → {{r.steps.map(s=>s[0]).join(' → ')}}</code>
        <span>{{submitted?r.events.map(e=>events[e]||e).join(' → '):'预览，尚未提交'}}</span>
        <small>模型 {{r.usage}} 次　执行 {{r.attempts}} 次</small>
      </div>
      <p>完整实测共调用规划模型 0 次，执行 3 个工具步骤，消耗 7 个模拟点。模拟点不折算为真实费用。</p>
      <div class="action"><button class="primary" @click="go(4)">比较行业案例 →</button><button class="link traceDownload" @click="download">下载完整四阶段记录</button></div>
    </div>
    <div v-show="view===4">
      <h2>行业规则如何复用？</h2>
      <p class="guide">复用工单和留档工具，按行业配置字段、审批人数和操作边界。以下是独立测试回放。</p>
      <CaseDesk/>
      <div class="action">
        <button class="primary" v-if="!ended" @click="ended=true">查看演示小结</button>
        <button class="primary" v-else @click="resetAll">重新体验</button>
        <button class="link" @click="emit('more',3)">查看退货歧义处理 →</button>
      </div>
      <p v-if="ended" class="closing">首页申请已办结 {{submitted?finished:0}} / 2 项。{{finished===2?'审批已齐，两张申请分别执行一次。':'可回到员工申请继续办理。'}}月报和行业案例使用独立样本，未向外部系统写入数据。</p>
    </div>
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
.story{padding:clamp(20px,2.6vw,36px) 0}
.brand h1:focus{outline:0}.brand small{font-size:13px;font-weight:400;margin-left:5px}
.tour{color:#9af0cc;font-size:14px;min-height:44px}
.steps button span{font-size:12px}
.cue,.closing{display:flex;flex-wrap:wrap;gap:4px 20px;color:#c2dce0;font-size:14px;padding-top:16px}
.cue b{color:#9af0cc;font-weight:550}
.story button:focus-visible{outline:2px solid #9af0cc}
@media(max-width:960px){.steps button span{display:none}}
@media(max-width:620px){.steps{display:grid;grid-template-columns:repeat(3,1fr);gap:0!important}.steps button{min-height:44px;padding:6px 0}.tour{font-size:13px;padding:6px 8px}.brand h1{line-height:1.25}.brand small{display:block;margin:3px 0}.cue{display:grid}}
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
