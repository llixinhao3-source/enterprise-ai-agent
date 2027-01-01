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
    ['反馈未解决',m.unresolved+' 单'],
    ['模型费',m.unknown?money(Number(m.known))+' 已知，缺 '+m.unknown+' 次':money(r.model)],
    ['单笔投入',money(r.unit)],
    ['节省工时折价',money(r.value)],
    ['估算净收益',money(r.net)],
    ['估算 ROI',r.roi===null?'—':r.roi.toFixed(1)+'%']
  ]
}
export const note='按北京时间统计，任务按提交月、模型费按调用月。使用率以当前有提交权限的成员为分母。转人工仅统计进入人工核实路径的任务。时间只用办结单最新配对自报，含负值及未解决反馈，不外推。额外返工费须排除已计入辅助工时的部分。净收益为工时折价减模型费、其他投入和额外返工费，ROI 为净收益除以三项投入之和。缺少配对或计价时不估收益。跨月变化不能证明因果关系。'
export function report(d,rate,fees,offline){
  const lines=[(offline?'合成示例 · ':'')+d.department+' · AI 业务价值月报', '工时单价（元/小时） '+rate]
  for(const [i,m] of d.months.entries()){
    lines.push('',m.period,'其他投入（元） '+fees[i][0],'额外返工费（元） '+fees[i][1])
    for(const [label,value] of metrics(m,rate,...fees[i]))lines.push(label+'　'+value)
  }
  const [a,b]=d.months.map((m,i)=>calculate(m,rate,...fees[i]))
  lines.push('','净收益环比变化　'+money(a.net===null||b.net===null?null:b.net-a.net),note)
  return lines.join('\n')
}
