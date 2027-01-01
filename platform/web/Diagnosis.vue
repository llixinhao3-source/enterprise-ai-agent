<script setup>
import {computed,ref,watch} from 'vue'
const props=defineProps(['report','scenes','api','run','busy','reload','offline'])
const emit=defineEmits(['evaluate'])
const info=computed(()=>props.report.diagnosis)
const items=computed(()=>info.value.items)
const pending=computed(()=>items.value.filter(x=>!x.cause).length)
const id=ref(null),cause=ref(''),text=ref(''),expected=ref(''),editing=ref(false),notice=ref('')
const row=computed(()=>items.value.find(x=>x.job===id.value)||items.value[0])
const scope=computed(()=>info.value.scopes[row.value.scene])
function reset(){
  cause.value=text.value=expected.value=notice.value=''
  editing.value=false
}
watch([id,()=>props.report],reset)
function save(){
  const r=row.value
  const planner=cause.value==='planner'
  const body={period:props.report.period,job:r.job,status:r.status,feedback:r.feedback,
    revision:r.revision,case_revision:r.case_revision,cause:cause.value,
    text:planner?text.value.trim():'',expected:planner?expected.value:''}
  props.run(async()=>{
    await props.api('/improvement/'+r.scene+'/diagnose',body,'PUT')
    id.value=r.job
    await props.reload(props.report.period)
    reset()
    notice.value=planner?'已加入回归评测，未改变线上版本。':'已记录处理方向，未修改评测集。'
  })
}
</script>
<template>
<section class="diagnosis" v-if="row">
  <div class="line">
    <h3>异常复核 · {{pending}} 单待核实</h3>
    <label v-if="items.length>1">切换任务
      <select :value="row.job" :disabled="busy" @change="id=Number($event.target.value)">
        <option v-for="x in items" :key="x.job" :value="x.job">#{{x.job}} {{scenes[x.scene]}} · {{x.cause?'已复核':'待核实'}}</option>
      </select>
    </label>
  </div>
  <div class="evidence">
    <b>#{{row.job}}　{{scenes[row.scene]}}</b>
    <span>{{row.tags.join(' · ')}}<template v-if="row.minutes<0"> &nbsp;{{-row.minutes}} 分钟</template></span>
  </div>
  <p v-if="scope.feedback<scope.minimum">本场景有 {{scope.feedback}} 单反馈，未满 {{scope.minimum}} 单。仅核实个案，暂不判断整体表现。</p>
  <p v-else :class="{gold:scope.alert}">本场景 {{scope.feedback}} 单反馈中有 {{scope.unresolved}} 单未解决。{{scope.alert?'达到 '+scope.threshold+'% 提醒线，建议排查同类任务。':'未达到场景提醒线。'}}</p>
  <p>建议先查 · {{row.hint}}</p>
  <template v-if="row.cause&&!editing">
    <strong>复核结论 · {{info.actions[row.cause][0]}}</strong>
    <p>{{info.actions[row.cause][1]}}</p>
    <div class="line">
      <button :disabled="busy" @click="reset();editing=true">修正结论</button>
      <button v-if="row.included&&!offline" :disabled="busy" class="primary" @click="emit('evaluate',row.scene,row.job)">打开规划评测</button>
    </div>
    <p v-if="row.included&&offline">模拟评测集已收录此题。在线版可继续对照模型和提示词，再决定是否灰度。</p>
  </template>
  <form v-else @submit.prevent="save">
    <label>核实后的原因
      <select required v-model="cause" :disabled="busy">
        <option disabled value="">请选择</option>
        <option v-for="([title],key) in info.actions" :key="key" :value="key" :disabled="key==='planner'&&!scope.enabled">{{title}}</option>
      </select>
    </label>
    <label v-if="cause==='planner'">预期动作
      <select required v-model="expected" :disabled="busy">
        <option disabled value="">请选择</option>
        <option v-for="choice in scope.choices" :key="choice">{{choice}}</option>
      </select>
    </label>
    <p v-if="cause" class="wide">{{info.actions[cause][1]}}</p>
    <label class="wide" v-if="cause==='planner'">脱敏复现问题
      <textarea rows="2" maxlength="240" required :disabled="busy" v-model="text" placeholder="改写原问题，去除姓名、编号和内部资料"></textarea>
    </label>
    <small v-if="row.included" class="wide">{{cause==='planner'?'确认后将覆盖已有评测题。':'已有评测题将保留，如需移除请前往规划评测。'}}</small>
    <small v-if="!scope.enabled" class="wide">本场景正在对照，停止对照后才能新增评测题。</small>
    <div class="wide line">
      <small>请按任务号核对原记录。{{offline?'离线操作仅在本页有效。':'确认后写入部门审计。'}}</small>
      <button v-if="editing" type="button" :disabled="busy" @click="reset">取消</button>
      <button :disabled="busy||!cause||(cause==='planner'&&(!scope.enabled||!expected||!text.trim()))" class="primary">{{cause==='planner'?'确认并加入评测':'确认结论'}}</button>
    </div>
  </form>
  <p role="status" v-if="notice">{{notice}}</p>
</section>
</template>
<style scoped>
.diagnosis{margin:16px 0;border-bottom:1px solid #42606a;padding-bottom:12px}
h3{margin:0 0 10px;font-size:17px}
.evidence{display:flex;flex-wrap:wrap;gap:10px 24px;color:#ffdb92}
.evidence b{color:#effffb}
form{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px 16px;margin:14px 0 0}
.wide{grid-column:1/-1}
p[role=status]{color:#9af0cc}
@media(max-width:720px){form{grid-template-columns:1fr}.line label{width:100%}}
</style>
