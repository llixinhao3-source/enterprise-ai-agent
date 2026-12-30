# V8.0 · 异步月报复核台

月报生成时可以离开页面。重新打开复核台后，从最近 30 个任务中选择一份，展开异常编号查看各份资料中的数值和位置。确认只表示接受本次月报口径，原工作台里的异常仍需单独跟进。退回必须说明原因，修订资料后重新生成一份报告。

[桌面截图](experiments/platform/desk.png) · [窄屏截图](experiments/platform/mobile.png) · [部署定义](compose.v8.yaml) · [跨服务测试](platform/smoke.py) · [故障恢复测试](platform/verify_queue.py)

## 在本机启动

该部署使用独立的演示库，所有访问者共享同一空间。仅在本机使用模拟文件。请为这个演示单独设置数据库密码，重启时沿用同一密码。端口 8000 和 8080 需空闲。

```sh
export REPORT_PASSWORD="$(openssl rand -hex 24)"
docker compose -f compose.v8.yaml up -d --build
```

1. 打开[复核台](http://127.0.0.1:8080/)，选择运营复盘、任意支持的月份和模拟资料，点击生成月报。样例会根据所选月份生成 XLSX、DOCX 和 PDF，独立计算当月与三个对比期。
2. 展开 A02。台账和说明分别记载 20 元与 30 元。核实合计只计入 A01 的 100 元，另有三组待核对。退回时填写意见，再刷新页面检查结果。其他三个场景复用流程，指标分别是人数、件数和设备台数。
3. 若要使用已发布资料，在[原工作台](http://127.0.0.1:8000/#library)选择相同场景，点击「试用跨月样例」并确认发布。在复核台选择「已发布资料」和对应月份提交。空月份会明确提示缺少记录。截图中 2001 年 2 月的失败任务来自这个测试。

停止容器并保留数据卷可执行 `docker compose -f compose.v8.yaml down`。原有 [compose.yaml](compose.yaml) 仍可单独使用，两个部署默认都占用 8000 端口。

## 分工

```mermaid
flowchart LR
  V[Vue 3 复核台] -->|提交、查询、复核| J[Spring Boot]
  J -->|幂等建单和状态更新| P[(PostgreSQL)]
  P -->|扫描到期任务| W[Python Worker]
  W -->|投递编号| R[(Redis)]
  R -->|按创建时间领取| W
  W --> G[LangGraph]
  G -->|已发布资料| F[原 FastAPI 月报服务]
  G -->|模拟资料| S[自制文件与月报规则]
  G -->|校验汇总后保存快照| P
```

| 模块 | 职责 |
| --- | --- |
| [业务配置](business/scenarios.json) 与 [核对字段](business/documents.json) | 业务名称、指标、单位、精度和下限。新增场景还需配套文件规则及样例测试 |
| [Vue](platform/web/Console.vue) | 收集范围、月份和数据源，轮询状态，展示文件位置并提交人工意见 |
| [Java](platform/server/src/main/java/demo/Reports.java) | 校验输入、请求去重、查询任务、限制复核状态迁移。Spring Boot 同时托管构建后的 Vue 页面 |
| [Python](report_worker.py) | 读取样例或已发布月报，LangGraph 对四个期间和核实合计做二次校验，整理复核证据 |
| [PostgreSQL](platform/server/src/main/resources/schema.sql) | 保存任务状态、执行次数、报告快照及最终复核意见 |
| Redis | 有序集合仅保存可重新投递的任务编号和时间分值 |

## 一致性与验证

- POST /reports 接收 id、scene、period、source。相同 UUID 与参数重放返回原任务，更换参数返回 409。用户重新点击生成可创建另一份报告。
- GET /reports 返回最近任务，GET /reports/{id} 查看当前状态和报告。POST /reports/{id}/review 接受 approved 或 returned。只有 ready 状态能提交，重复复核返回 409。
- 任务经历 queued → running → ready → approved 或 returned。读取失败间隔 3 秒重试，最多执行 3 次。运行租约 90 秒，超时可重新领取。回写校验状态与执行次数，旧执行结果无法覆盖新结果。投递可能重复，节点只做读取和计算。
- Redis 消息消失后由 PostgreSQL 到期记录重建。恢复粒度是一整次月报计算。资料以执行时可见版本为准，重试可能读到新版本。已生成的报告不随后续文件更新而改变。
- 自动化验证使用独立演示环境。下列第一条命令会发布自制样例并创建复核记录，第二条使用临时表和独立队列测试消息丢失、租约到期、迟到回写与重试上限。

```sh
python3 platform/smoke.py http://127.0.0.1:8080 http://127.0.0.1:8000
docker compose -f compose.v8.yaml exec -T worker python - < platform/verify_queue.py
```

## 当前边界

V8.0 首先迁移月报复核流程。原工作台继续负责资料发布、异常跟进、模型评测和已有业务审批。新入口没有具名身份、部门隔离或复核人审计，不应接入生产数据。快照仍含文件名、编号、负责人和数值。独立演示库不自动导入其他部署的历史数据。该路径复用确定性月报统计，运行不需要大模型或外部密钥。
