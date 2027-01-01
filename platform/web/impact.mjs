export const pct=(n,d)=>d?(100*n/d).toFixed(1)+'%':'—'
export const money=n=>n==null?'—':'¥'+n.toFixed(2)
export const valid=n=>typeof n==='number'&&Number.isFinite(n)&&n>=0&&n<=1e9

export function calculate(m,rate,overhead,rework){
  const saved=m.pairs?m.before-m.after:null
  const value=saved!==null&&valid(rate)?saved*rate/60:null
  const model=m.unknown?null:Number(m.known)
  const spend=model!==null&&valid(overhead)&&valid(rework)?model+overhead+rework:null
  const net=spend!==null&&value!==null?value-spend:null
  return {saved,value,model,spend,net,roi:net!==null&&spend>0?100*net/spend:null,
    unit:m.total&&spend!==null?spend/m.total:null}
}
export function metrics(m,rate,overhead,rework){
  const r=calculate(m,rate,overhead,rework)
  return [
    ['提交人数 / 当前可提交人数',m.eligible?m.active+' / '+m.eligible+' · '+pct(m.active,m.eligible):'—'],
    ['办结 / 提交',m.done+' / '+m.total+' · '+pct(m.done,m.total)],
    ['转人工核实率',pct(m.manual,m.total)],
    ['追问率',pct(m.asked,m.total)],
    ['工时配对覆盖率',pct(m.pairs,m.done)+' · '+m.pairs+' 单'],
    ['人工 / AI 辅助（分钟）',m.pairs?m.before+' / '+m.after:'—'],
    ['自报净省（分钟）',r.saved??'—'],
    ['全部办结单中反馈未解决',m.unresolved+' 单'],
    ['模型费',m.unknown?money(Number(m.known))+' 已知，缺 '+m.unknown+' 次':money(r.model)],
    ['单笔投入',money(r.unit)],
    ['节省工时折价',money(r.value)],
    ['估算净收益',money(r.net)],
    ['估算 ROI',r.roi===null?'—':r.roi.toFixed(1)+'%']
  ]
}
export const note='按北京时间统计，任务按提交月、模型费按调用月。使用率以当前有提交权限的成员为分母。转人工仅统计进入人工核实路径的任务。全部配对使用办结单最新配对自报，确认已解决仅使用其中确认解决的样本。保留负节省，不外推。额外返工费须排除已计入辅助工时的部分。净收益为工时折价减模型费、其他投入和额外返工费，ROI 为净收益除以三项投入之和。缺少配对或计价时不估收益。跨月变化不能证明因果关系。'
export function report(d,rate,fees,offline){
  const lines=[(offline?'合成示例 · ':'')+d.department+' · AI 业务价值月报', '工时单价（元/小时） '+rate]
  for(const [i,m] of d.months.entries()){
    lines.push('',m.period,'其他投入（元） '+fees[i][0],'额外返工费（元） '+fees[i][1])
    for(const [label,value] of metrics(m,rate,...fees[i]))lines.push(label+'　'+value)
    lines.push(...breakdown(m,rate,fees[i]))
  }
  for(const confirmed of [false,true]){
    const [a,b]=d.months.map((m,i)=>calculate(basis(m,confirmed),rate,...fees[i]))
    lines.push((confirmed?'确认已解决':'全部配对')+'净收益环比变化　'+money(a.net===null||b.net===null?null:b.net-a.net))
  }
  lines.push(note)
  return lines.join('\n')
}

export const basis=(m,confirmed)=>confirmed?{...m,...m.confirmed}:m
export const ratio=(n,d)=>d?n+'/'+d+' · '+pct(n,d):'—'
export function decision(m,rate,fees){
  const result=calculate(m,rate,...fees)
  if(!m.pairs)return '缺少配对工时，暂不估算收益。'
  if(m.unknown)return '有 '+m.unknown+' 次调用缺少计价，请先补齐模型费用。'
  if(result.net===null)return '填写工时单价和本月投入后查看回本条件。'
  if(result.saved<=0)return '辅助处理未节省工时，请核查返工和人工复核步骤。'
  const threshold=result.spend*60/result.saved
  return (result.net<0?'尚未回本':'已覆盖投入')+' · 每小时工时价值达到 '+money(Math.ceil(threshold*100-1e-8)/100)+' 可覆盖本月投入。'
}
export function modelRows(m){
  return (m.models||[]).map(r=>[r.model,r.jobs+' 单',
    r.unknown?'缺 '+r.unknown+' 单计价':'¥'+(Number(r.cost)/r.jobs).toFixed(4),
    ratio(r.done,r.jobs),ratio(r.resolved,r.feedback)])
}
export const modelNote='按单一生成模型归组，单均费仅含该申请记录的生成费用。反馈解决率仅统计已有反馈的办结单。样本和业务难度不同，不能据此判断模型优劣。'
export const deliveryNote='以本月提交且已有投递记录的申请为分母。人工操作包括手动投递、管理员入队、加急或复核重入队，不含例行审批。自动成功要求工作进程完成且无上述人工操作。'
export function breakdown(m,rate,fees){
  const d=m.delivery
  const lines=['','两种工时口径 · 均扣除整月投入']
  for(const [label,x] of [['全部配对',m],['确认已解决',basis(m,true)]]){
    const r=calculate(x,rate,...fees)
    lines.push([label,x.pairs+' 单','人工 / 辅助 '+x.before+' / '+x.after+' 分钟','净收益 '+money(r.net),'ROI '+(r.roi===null?'—':r.roi.toFixed(1)+'%')].join('　'),decision(x,rate,fees))
  }
  lines.push('自动投递成功 '+ratio(d.automatic,d.total),'人工介入 '+ratio(d.human,d.total)+'，其中成功 '+d.human_done+' 单','其余 '+(d.total-d.automatic-d.human)+' 单',deliveryNote)
  if(m.models===null)lines.push('跨部门不展示模型明细。')
  else lines.push('模型　申请数　单均生成费　办结率　反馈解决率',...modelRows(m).map(row=>row.join('　')),
    '多模型或标识缺失，未归组 '+m.excluded+' 单',modelNote)
  return lines
}
