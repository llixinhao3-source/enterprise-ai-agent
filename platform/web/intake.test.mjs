import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {route,extract,valid,monthDay} from './intake.mjs'
const spec=JSON.parse(readFileSync(new URL('../../business/studio_example.json',import.meta.url)))
const version={spec,revision:1}
const second={spec:{key:'books',title:'图书借阅申请',fields:[
  {name:'书名',kind:'text',example:'星图'},
  {name:'本数',kind:'integer',example:'2'}
]},revision:3}
test('只取原话中的设备，未指定年份时不补年份',()=>{
  const t='帮我申请10月12日使用光学望远镜两个小时'
  assert.deepEqual(route(t,[second,version]).matches,[version])
  assert.deepEqual(extract(t,spec),['光学望远镜','','2'])
})
test('完整日期、型号和中文整数',()=>{
  assert.deepEqual(extract('2030年1月2日使用光学望远镜 B十二小时',spec),['光学望远镜 B','2030-01-02','12'])
})
test('新行业只依赖传入的配置',()=>{
  const t='图书借阅，书名：时间简史，本数：三'
  assert.deepEqual(route(t,[second,version]).matches,[second])
  assert.deepEqual(extract(t,second.spec),['时间简史','3'])
})
test('取消、咨询和不相关内容不自动选中',()=>{
  for(const t of ['撤回天文台观测申请','不用光学望远镜','如何申请图书借阅？','不需要图书借阅'])assert.ok(route(t,[version,second]).blocked)
  assert.deepEqual(route('修水管',[version,second]).matches,[])
})
test('多个业务交给员工选择',()=>{
  assert.equal(route('图书借阅和天文台观测申请',[second,version]).matches.length,2)
})
test('不选择冲突值或无效值',()=>{
  for(const t of ['2小时或3小时','负2小时','1.5小时','两个半小时','0小时','小时数：0','2到4小时'])assert.equal(extract(t,spec)[2],'')
  for(const t of ['2030-02-29','2031-08-01或2031-08-02'])assert.equal(extract(t,spec)[1],'')
  assert.equal(extract('设备：A，设备：B',spec)[0],'')
  assert.ok(valid(spec.fields[1],'2032-02-29'))
})

test('追问保留有效月日且不推断年份',()=>{
  assert.equal(monthDay('10月12号',spec),'10-12')
  assert.equal(monthDay('2月29日',spec),'02-29')
  for(const t of ['2030-02-28','2月30日','1月1日或3月5日'])assert.equal(monthDay(t,spec),'')
  assert.ok(!valid(spec.fields[1],'2030-02-29'))
})

test('部门用语按版本匹配，排除词优先，别名冲突保留候选',()=>{
  const custom={spec:{...spec,aliases:['观星预约'],terms:['望远镜'],phrases:['想去看星星'],exclusions:['维修']}}
  for(const t of ['请安排观星预约','用望远镜','想去看星星'])assert.deepEqual(route(t,[custom]).matches,[custom])
  assert.deepEqual(route('维修光学望远镜',[custom]).eligible,[])
  assert.equal(route('观星预约',[custom,{spec:{...second.spec,aliases:['观星预约']}}]).matches.length,2)
})

import {dispatchIntent} from './intake.mjs'
const desk=JSON.parse(readFileSync(new URL('../../business/intent_desk.json',import.meta.url)))
test('同一会议室分发到六条不同路径',()=>{
  assert.deepEqual(desk.examples.map(t=>dispatchIntent(t,desk.signals)),['lookup','book','repair','usage','withdraw','bundle'])
})
test('旧错题优先检索，咨询不得撤回，模糊请求不默认办理',()=>{
  for(const [t,k] of [['麻烦查一下会议室钥匙放在哪','lookup'],['怎么取消预约','clarify'],['我不要预约会议室','clarify'],['本月会议室使用率','clarify'],['订会议室还是报修','clarify'],['取消后通知参会人员','clarify'],['帮我预约东厅','book'],['明天借书','form']])assert.equal(dispatchIntent(t,desk.signals),k)
})
