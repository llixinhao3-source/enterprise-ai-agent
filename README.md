# 通用企业 AI 任务执行框架 · Enterprise AI Agent

把一项业务请求变成可复核的执行计划。系统先检查业务条件，资料不足时暂停，获得人工批准后才执行工具。每一步都能通过任务编号追溯。

**业务团队决定做什么、什么条件下能做。开发者提供工具和执行机制。** 复用已有工具时，可以通过配置接入新场景。

[业务配置](business/scenarios.json) · [执行引擎](runtime.py) · [跨场景验证](test_scenarios.py) · [业务案例目录](business/README.md)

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
- **扩展边界** · 在 [actions.py](business/actions.py) 显式导入可信模块，再配置场景，重启服务。插件与服务共享进程及数据库权限。关键词检查无法判断否定语义。

## 一次请求如何完成

```mermaid
flowchart LR
  A[REST 或 MCP] --> B[读取场景配置]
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

[调度器](service.py) 通过 JSON 在两个独立子进程之间传递计划。默认按场景绑定工具，复核检查请求是否命中至少一个配置词。设置 `LOCAL_MODEL` 后，复核员还会调用本机 Ollama 判断意图。更复杂的字段校验或外部系统接入需要编写相应代码。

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

三个角色共享读取权限。这是 REST 层的角色演示，未实现个人账户、按部门隔离或企业单点登录。MCP、CLI 和数据库属于受信任的本地入口，不能作为对外授权接口。MCP 仍提交单个主动作。页面只编排线性步骤，未实现分支图。插件须使用传入连接且不得自行提交事务，外部邮件、支付等副作用不受 SQLite 回滚保护。

### Docker 配方

```sh
docker build -t local-workbench .
docker run --rm -p 127.0.0.1:8000:8000 -v workbench-data:/data local-workbench
```

镜像覆盖通用 REST 服务和审批台。开发机未安装 Docker，构建与卷重启尚未验证。

## 选择一个案例

[业务案例目录](business/README.md) 包含行政、运营和电商示例，分别展示配置复用、人工审批和跨系统编排。建议先运行跨场景测试，再看行业扩展。
