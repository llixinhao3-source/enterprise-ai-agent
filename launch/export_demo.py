"""Build a standalone guided replay from public fixtures and the saved model run."""

import json
from pathlib import Path
from launch.pipeline import config, run

folder = Path(__file__).parent
cfg = config()
rows = json.loads((folder / "replay.json").read_text())["cases"]
for row in rows:
    if row.get("title"):
        rendered = run(cfg, row["sku"])
        for k in ("before", "after"):
            row[k] = rendered[k]
payload = json.dumps(dict(items=cfg["catalog"], rows=rows), ensure_ascii=False).replace(
    "<", r"\u003c"
)
service = """
const fixture=__DATA__, ledger=[];
async function api(path,body){
 if(path==='/catalog')return {items:fixture.items,secure:false};
 if(path==='/jobs'&&!body)return ledger.slice().reverse();
 if(path==='/jobs'){
 const prior=ledger.find(r=>r.request===body.request_id);
 if(prior)return prior;
 const src=fixture.rows.find(r=>r.sku===body.sku);
 const status=src.reason?'blocked':'pending';
 const record={...src,id:ledger.length+1,status,request:body.request_id,events:[{actor:'operator',decision:status,created:new Date().toISOString().slice(0,19)}]};
 ledger.push(record);return record;
 }
 const row=ledger.find(r=>r.id===Number(path.split('/')[2]));
 if(!body)return row;
 if(row.status!=='pending')throw Error('任务已处理或被拦截');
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
    "先切换审核员批准 OR-101，再用运营身份提交 OR-102 查看冲突。模型输出与耗时来自实测回放。",
)
html = html.replace("start().catch", "start().then(()=> $('submit').click()).catch")
(folder / "demo.html").write_text(html)
