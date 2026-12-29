"""Build a standalone guided replay from public fixtures and the saved model run."""

import json
from pathlib import Path
from launch.pipeline import config, run
from launch.workflow import DEFAULT
from business.listing_rules import options

folder = Path(__file__).parent
cfg = config()
rows = json.loads((folder / "replay.json").read_text())["cases"]
for row in rows:
    if row.get("title"):
        rendered = run(cfg, row["sku"])
        item = next(i for i in cfg["catalog"] if i["sku"] == row["sku"])
        row["choices"] = options(cfg, item, row["sources"][0])
        for k in ("before", "after"):
            row[k] = rendered[k]
payload = json.dumps(
    dict(items=cfg["catalog"], rows=rows, plan=DEFAULT), ensure_ascii=False
).replace("<", r"\u003c")
service = """
const fixture=__DATA__, ledger=[];
const historyRows=[{revision:0,plan:fixture.plan}];
function simulate(src,plan){
 const row={...src,trace:['核对商品资料'],retouched:false};
 if(!src.reason)for(const step of plan.order){
  if(step==='image'){
    row.trace.push(plan.retouch?'扩散校正':'保留原图');
    row.retouched=plan.retouch;if(!plan.retouch)row.after=src.before;
  }else{
    row.trace.push('标题校验');
    const valid=src.choices.filter(t=>Array.from(t).length<=plan.title_limit&&!plan.extra_bans.some(w=>t.includes(w)));
    if(!valid.includes(row.title)){row.title=valid[0];row.copy_mode='模板'}
    if(!row.title){row.reason='标题不符合渠道规则';if(!row.retouched){delete row.after;delete row.before}break}
  }
 }
 row.trace.push(row.reason?'暂停':'等待人工审核');
 return row;
}
async function api(path,body){
 const active=historyRows.at(-1);
 if(path==='/workflow')return {versions:historyRows,limit:32};
 if(path==='/workflow/preview'){
 if(body.plan.extra_bans.length>20||body.plan.extra_bans.some(w=>Array.from(w).length>24))throw Error('限制词过多或过长');
 return fixture.rows.map(row=>simulate(row,body.plan))
 }
 if(path==='/workflow/publish'){
 historyRows.push({revision:active.revision+1,plan:body.plan});return historyRows
 }
 if(path==='/catalog')return {items:fixture.items,secure:false};
 if(path==='/jobs'&&!body)return ledger.slice().reverse();
 if(path==='/jobs'){
 const prior=ledger.find(r=>r.request===body.request_id);
 if(prior)return prior;
 const src=simulate(fixture.rows.find(r=>r.sku===body.sku),active.plan);src.revision=active.revision;
 const status=src.reason?'blocked':'pending';
 const record={...src,id:ledger.length+1,status,request:body.request_id,events:[{actor:'operator',decision:status,created:new Date().toISOString().slice(0,19)}]};
 ledger.push(record);return record;
 }
 const row=ledger.find(r=>r.id===Number(path.split('/')[2]));
 if(!body)return row;
 if(row.status!=='pending')throw Error('任务已处理或被拦截');
 if(body.approve&&row.revision!==active.revision)throw Error('请重新生成');
 if(body.approve&&ledger.some(r=>r.sku===row.sku&&r.status==='listed'))throw Error('同一渠道已存在该商品');
 row.status=body.approve?'listed':'rejected';
 row.events.push({actor:'reviewer',decision:row.status,created:new Date().toISOString().slice(0,19)});
 return row;
}
""".replace("__DATA__", payload)
html = (folder / "index.html").read_text()
html = (
    html[: html.index("async function api(")]
    + service
    + html[html.index("function paint(") :]
)
html = html.replace("本地演示 · 可切换角色", "离线回放 · 刷新重置").replace(
    "选择货号生成提案，检查图片和来源，再决定是否放入模拟货架。",
    "展开工作流，添加限制词「镜面」，把标题校验移到图片前并试跑。模型输出与耗时沿用原始回放。",
)
html = html.replace("start().catch", "start().then(()=> $('submit').click()).catch")
(folder / "demo.html").write_text(html)
