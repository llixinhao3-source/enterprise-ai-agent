# 通用企业 AI 任务执行框架 · Enterprise AI Agent

把一项业务请求变成可复核的执行计划。系统先检查业务条件，资料不足时暂停，获得人工批准后才执行工具。每一步都能通过任务编号追溯。

**业务团队决定做什么、什么条件下能做。开发者提供工具和执行机制。** 复用已有工具时，可以通过配置接入新场景。

[业务配置](business/scenarios.json) · [执行引擎](runtime.py) · [跨场景验证](test_scenarios.py) · [业务案例目录](business/README.md)

## V5.5 · 流程改版后，原有审批单会跟着改变吗？

[启动工作台](#快速启动) · [版本与会话](workspace.py) · [异步队列](jobqueue.py) · [隔离及恢复测试](test_workspace.py) · [部署与压测](OPERATIONS.md)

1. 选择「培训归档」，追加统计，点击「存为新版」。填写会话编号 `class-a`，提交版本 1。
2. 移除统计，存为版本 2。打开第一张审批单，仍能看到归档、统计两步。选择版本 1 并恢复，系统创建版本 3，保留版本 2。
3. 批准第一张单，再以同一场景和会话提交新请求。审批人能看到之前完成的记录。更换会话编号后，历史不再带入。

管理者维护流程，提交人可以选择已有版本或提交自定义草稿。版本保存追加步骤和条件，任务保存实际执行计划。场景制度、工具实现和模型不在版本快照内。恢复旧版不会撤销已发生的业务写入。

| 本地模拟压测 | 提交 | 独立待审批单 | 审批前工单写入 | 耗时 |
| --- | ---: | ---: | ---: | ---: |
| [PostgreSQL 队列](queue-postgres.json) | 24 | 24 | 0 | 1.346 秒 |
| [SQLite 队列](queue-sqlite.json) | 24 | 24 | 0 | 1.123 秒 |

单机四个消费线程，包含入队、进程调度、标签检索和审批单持久化。未启用生成模型。单轮小样本只验证并发正确性，不代表生产吞吐量。PostgreSQL 用于任务队列，审批与模拟业务数据仍使用部门独立的 SQLite 文件。

## V5.4 · 先核对依据，再决定执行哪些动作

“想问一下培训的费用”和“请归档培训资料”都能搜到培训制度。第一句是咨询，第二句才应该进入归档审批。工作台将制度出处、复核原因、拟执行步骤与模型用量放在同一条任务记录中。

[启动工作台](#快速启动) · [业务规则](business/scenarios.json) · [模拟知识库](business/knowledge.json) · [分支与用量测试](test_pipeline.py)

### 动手试一次条件分支

1. 在 Python 服务首页选择「运输异常」，追加工单和笔记，在分支条件填入「破损」。
2. 将工单拖到「包含时」，将笔记拖到「不包含时」。上下拖动改变执行顺序，也可以用下拉框与上移按钮操作。
3. 提交「外箱破损」会引用 LG-01 并计划登记异常、创建工单。换成「运输延误」会引用 LG-02 并计划登记异常、保存笔记。提交「没有破损，不必登记」会暂停。对照右侧记录，确认内容后再批准。

主动作固定，可选动作支持一层文本包含条件，留空时全部执行。服务端校验步骤并保存分支判断及执行顺序，重试沿用原计划。当前不支持任意连线、嵌套条件或循环。

```json
{"scenario":"logistics","text":"运输延误","extra":["ticket","note"],"branch":{"contains":"破损","yes":["ticket"],"no":["note"]}}
```

### 检索、规划、复核如何协作

[调度器](service.py) 依次启动三个独立的[工作进程](worker.py)，用 JSON 传递证据和计划。检索进程只读取本场景资料，规划进程绑定主工具和出处，复核进程核对计划、主题词、执行意图和暂停词。可选本地生成模型参与最后复核。默认采用规则，三个进程不各自运行大模型。写入集中在人工审批后的事务内。

| 模拟任务评测 | 正例进入待审且出处正确 | 负例正确暂停 |
| --- | ---: | ---: |
| [16 题 · BGE 初测](eval-before.json) | 9/9 | 6/7 |
| [16 题 · BGE 回归](eval-bge.json) | 9/9 | 7/7 |
| [8 道新题 · BGE 首测](eval-unseen.json) | 4/4 | 1/4 |
| [同 8 题 · 加入意图规则后](eval-regression.json) | 4/4 | 4/4 |

新题首测误放行了取消报修、询问培训费用、查询天气三类请求。两组题均已参与调试，复测仅验证已知案例。规则可能漏掉同义表达或复合意图。[标签基线 16 题](eval-tags.json) 和 [8 题](eval-regression-tags.json) 复测结果相同。每个场景只有两条模拟制度，所有模式均需命中业务标签，无法据此证明 BGE 提高了准确率。评测不自动批准任务，不衡量生成式回答质量。

### 复现与计量

安装下方基础依赖后，运行 `python evaluate_agent.py` 和 `python evaluate_agent.py --unseen`。默认只按标签匹配。要复现语义检索，将 [enterprise-rag-eval](https://github.com/llixinhao3-source/enterprise-rag-eval) 放在本仓库旁，按该项目说明准备本地 BGE 权重。仅使用向量与 BM25 混合基线可设 `AGENT_RAG=hybrid`，不需要 BGE 权重。

```sh
python -m pip install -r ../enterprise-rag-eval/semantic-requirements.txt
export BGE_DIR=/path/to/bge-small-zh-v1.5
export AGENT_RAG=bge-zh
python evaluate_agent.py
python evaluate_agent.py --unseen
```

独立检索环境可用 `RAG_PYTHON` 指向其 Python。当前每个请求重建场景内存索引，BGE 计量包含两条制度和一次查询，按实际传入模型的 Token 数统计。16 题输入 1,056 Token，8 题输入 586 Token。耗时包含进程启动和模型加载，无缓存。

可选 Ollama 复核读取 `prompt_eval_count` 与 `eval_count`。本轮只以模拟响应测试生成用量解析，未实测生成模型。每百万 Token 的人民币单价分别用 `EMBED_INPUT_CNY_PER_M`、`GEN_INPUT_CNY_PER_M`、`GEN_OUTPUT_CNY_PER_M` 设置。任务详情仅对有计数和单价的调用显示估算费用，未设置时显示未计价。工作台顶部的模拟点数单独统计。

## V5.3 · 如果创建工单失败，运输异常会重复登记吗？

[启动工作台](#快速启动) → 选择「运输异常」→ 追加工单与笔记 → 调整顺序 → 提交审批。右侧显示提交时保存的计划，批准后可查看各步的记录编号。换到「培训归档」可以追加统计，核对新增笔记是否已计入。四个场景共用同一套引擎。

| 业务决定 | 实现与验证 |
| --- | --- |
| 哪些步骤可以组合 | [场景主动作](business/scenarios.json) 固定，[追加动作与模拟点数](business/routes.json) 可配置。页面支持添加、移除、上移，服务端拒绝重复或越界步骤。 |
| 哪些操作必须一起成功 | [执行器](workflows.py) 在同一个 SQLite 事务中运行整条线性流程。失败时回滚业务写入，保留失败步骤与尝试记录。 |
| 谁能恢复任务 | 审批人可对失败任务手动重试两次。重试使用已保存的步骤及点数，每次执行都重新检查插件是否可用。 |

**可复现实验**　运行 `python -m unittest -v test_workflows`。在 [回滚测试](test_workflows.py) 中，运输异常、工单和笔记依次执行。工单写入后人为抛错，三张表的记录数为 0、0、0。恢复插件并重试后变为 1、1、1。并发审批测试要求恰好一次成功，另一次返回 HTTP 409。

`GET /overview` 统计保存了计划的执行尝试。上述回滚实验共执行两次，成功率 50%，消耗 5 + 6 个模拟点。耗时仅覆盖工具执行及结果处理，不含模型规划、排队与等待审批。点数用于演示成本分摊，未接入供应商账单。

## 同一套审批流程能接入哪些业务？

打开服务首页，展开「插件管理」查看或切换工具状态。`GET /tools` 列出工具和主场景，`GET /scenarios` 提供可追加步骤。

- **复用工具** · 培训归档和运营复盘都写入笔记，各自的复核关键词由 [场景配置](business/scenarios.json) 定义。
- **增加工具** · 运输异常使用[独立插件](business/logistics.py)和单独的数据表。提交「快递到了」会被拦截，提交「外箱破损」需人工批准后才落表。
- **扩展边界** · 在 [actions.py](business/actions.py) 显式导入可信模块，再配置场景，重启服务。插件与服务共享进程及数据库权限。暂停词只能覆盖已配置的否定表达。

## 一次请求如何完成

```mermaid
flowchart LR
  A[REST 或 MCP] --> B[检索场景制度]
  B --> C[规划工具调用]
  C --> D{复核}
  D -->|不满足条件| E[暂停并记录]
  D -->|通过| F{人工决定}
  F -->|批准| G[执行工具]
  F -->|退回| H[记录结果]
  G -->|成功| H
  G -->|失败| I[回滚并记录失败步骤]
  I -->|审批人手动重试 最多两次| G
```

| 变化发生在哪里 | 修改位置 | 保持不变的部分 |
| --- | --- | --- |
| 新部门复用已有动作 | [场景定义](business/scenarios.json) | 接口、审批与事务处理 |
| 需要新的执行动作 | [工具注册与数据表](business/actions.py) | 规划与复核进程的通信方式 |
| 调整通用复核机制 | [工作进程](worker.py) | REST、MCP 与任务记录格式 |

[调度器](service.py) 通过 JSON 在三个独立子进程之间传递计划。默认按场景绑定工具，复核检查请求是否命中至少一个配置词。设置 `LOCAL_MODEL` 后，复核员还会调用本机 Ollama 判断意图。更复杂的字段校验或外部系统接入需要编写相应代码。

## 快速启动

使用 Python 3.12。通用服务可以独立运行，无需下载模型或其他仓库。

```sh
git clone https://github.com/llixinhao3-source/enterprise-ai-agent.git
cd enterprise-ai-agent
python -m pip install -r requirements.txt
python -m unittest
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

打开 [任务审批台](http://127.0.0.1:8000) 选择场景并提交请求。先试预置样例，再移除必要信息，观察任务如何从待审变为暂停。[接口文档](http://127.0.0.1:8000/docs) 可查看请求格式。

## 接口与运行边界

- **REST**　[api.py](api.py) 提供场景列表、任务提交、查询与审批。状态包括 `pending`、`held`、`done`、`failed`、`rejected`。
- **MCP**　使用项目环境的 Python 运行 [bridge.py](bridge.py)，通过 stdio 提供 scenarios、submit 和 status。审批留在 REST 或 CLI。两个进程设置相同的 `TASK_DB` 绝对路径即可共享记录。[跨入口测试](test_handoff.py)
- **持久化**　SQLite 保存计划、结果和事件。同一任务重复审批会被拒绝，工具写入失败会回滚同一事务中的变更。外部服务需要单独处理重试和对账。[事务测试](test_runtime.py)
- **部署**　这是单机参考实现，默认演示模式不要求密钥。仅在本地使用模拟数据。行业案例与通用服务分开启动，各有自己的依赖和数据表。

### 本地角色演示

默认不设置角色变量，单人可以完成所有操作。要分角色测试，在启动服务前分别设置三个不同的非空 ASCII 密钥。可以在工作台顶部输入对应密钥，也可发送 `Authorization: Bearer <key>`。配置不完整时业务接口返回 503。页面重新加载后需要再次输入密钥。

| 环境变量 | 允许的写操作 |
| --- | --- |
| `WORKFLOW_SUBMITTER` | `POST /jobs` 提交任务，可带 `extra` 有序工具名数组 |
| `WORKFLOW_REVIEWER` | `POST /jobs/{job}/decision` 审批或退回，`POST /jobs/{job}/retry` 重试 |
| `WORKFLOW_ADMIN` | `PUT /tools/{name}` 传入布尔字段 `enabled` 持久化启停状态 |

三个角色共享读取权限。这是 REST 层的角色演示，未实现个人账户、按部门隔离或企业单点登录。MCP、CLI 和数据库属于受信任的本地入口，不能作为对外授权接口。MCP 仍提交单个主动作。分支仅应用于工作台及 REST 追加动作。插件须使用传入连接且不得自行提交事务，外部邮件、支付等副作用不受 SQLite 回滚保护。

### Docker 配方

```sh
docker build -t local-workbench .
docker run --rm -p 127.0.0.1:8000:8000 -v workbench-data:/data local-workbench
```

镜像覆盖通用 REST 服务和审批台。开发机未安装 Docker，构建与卷重启尚未验证。

## 选择一个案例

[业务案例目录](business/README.md) 包含行政、运营和电商示例，分别展示配置复用、人工审批和跨系统编排。建议先运行跨场景测试，再看行业扩展。
