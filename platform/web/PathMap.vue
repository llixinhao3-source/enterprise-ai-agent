<script setup>
import {ref} from 'vue'
const selected=ref(0)
const nodes=[
 ['拆分申请','员工入口','一条请求拆成两项预览。员工确认一次，服务端再次校验并在同一事务写入两张申请。','employee.py · api.py'],
 ['检索制度','RAG','检索返回可核对的制度编号。当前回放使用本地资料，报修和运输分别引用 IT-02、LG-02。','evidence.py · service.py'],
 ['规划与复核','Agent','检索、规划与复核分工。规则能够确定本次动作，未调用生成模型。','service.py · worker.py'],
 ['独立会签','权限','报修只需一票，运输需要两个不同审批人。会签未齐时，运输工具不会执行。','governance.py · runtime.py'],
 ['执行与留痕','工具网关','工具网关核对权限。运输登记和建单同批执行，任一步出错就回滚本次写入。','tool_gateway.py · workflows.py'],
 ['模型网关','可选','其他请求可按配置选择模型，记录用量并核对预算。当前双任务回放的规划模型调用为零。','model_gateway.py · resource_center.py'],
 ['MCP 接入','可选','MCP 客户端可经桥接服务调用工具。首页使用 HTTP 接口样本，未经过 MCP。','bridge.py · connector_peer.py'],
 ['异步投递','可选','绑定连接器的业务可由独立 Worker 投递。Redis 维护优先级，部门数据库保留领取状态与回执。','connector_queue.py · connector_worker.py']
]
</script>
<template>
<div class="map">
  <div class="route">
    <button v-for="(node,i) in nodes.slice(0,5)" :key="node[0]" :aria-pressed="selected===i" @click="selected=i">
      <small>0{{i+1}}　{{node[1]}}</small><b>{{node[0]}}</b>
    </button>
  </div>
  <div class="options"><small>本例未使用</small>
    <button v-for="(node,i) in nodes.slice(5)" :key="node[0]" :aria-pressed="selected===i+5" @click="selected=i+5">{{node[0]}}</button>
  </div>
  <div class="explain" aria-live="polite"><b>{{nodes[selected][0]}}</b>　{{nodes[selected][2]}}<code>{{nodes[selected][3]}}</code></div>
</div>
</template>
<style scoped>
.route{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:20px}
.route button{text-align:left;position:relative}
.route button:not(:last-child)::after{content:'→';position:absolute;left:calc(100% + 3px);top:30%;color:#9af0cc}
.route small,code{display:block}
button[aria-pressed=true]{background:#21494b;border-color:#9af0cc;color:#9af0cc}
.options{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:14px 0}
.options button{font-size:14px;min-height:44px}
.explain{border-left:3px solid #9af0cc;background:#17343f;padding:14px 18px;margin-bottom:18px}
code{color:#b6dcff;margin-top:5px;overflow-wrap:anywhere}
@media(max-width:760px){.route{grid-template-columns:1fr;gap:5px}.route button{display:flex;justify-content:space-between;align-items:center}.route button::after{display:none}.options{gap:5px}.options small{width:100%}.options button{padding:6px;font-size:13px}}
</style>
