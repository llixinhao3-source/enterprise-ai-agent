# V6.6 · 任务暂停后，谁能继续执行？

以运输异常为例。员工提交登记、开工单、留笔记三项操作，交给指定设备核对。设备离线时可以改派，旧设备迟到的结果不能覆盖新计划。审批人确认后，服务器按照当时的工具授权和额度执行。

## 直接复现

在仓库根目录使用 Python 3.12 和 Node.js 22。使用临时数据库、临时设备凭据和合成文本，无需模型。

```sh
python -m pip install -r requirements.txt
python -m unittest test_execution
python verify_execution.py
```

[独立进程实验](verify_execution.py) 在冻结后重启一次 API，启动独立 Node.js 进程领取任务并交回清单，审批前再次重启 API。两次启动都核对了保存的断点。审批后重复提交同一请求并直接查询业务表。

| 本机实测项目 | [结果记录](experiments/execution/restart.json) |
|---|---|
| 预检 | 3 个步骤，共 6 个模拟点 |
| 审批前 | 0 次执行 |
| 审批后 | 1 次执行，三张表各新增 1 条 |
| 重复审批 | HTTP 409 |

这是同一台机器上的正常重启实验。[故障测试](test_execution.py) 另行模拟工具写入后、事务提交前抛出异常，验证业务写入和审批一同回滚，再从原断点批准。未模拟物理断电。

## 在工作台体验

按 README 启动本地 API，提交一张“打印机故障”报修单。在「跨端预检」点击「服务器预检」，核对步骤和模拟点后批准。跳过可选预检时，原审批流程继续可用。

桌面路径可在同一个终端中使用以下本机演示配置。先确保 8000 端口空闲。

```sh
export DEVICE_KEY="$(python -c 'import secrets; print(secrets.token_hex(24))')"
export EXECUTION_DEVICES="$(python -c 'import os,json; print(json.dumps({"desk-a":os.environ["DEVICE_KEY"]}))')"
export TASK_DB="$(mktemp -d)/demo.db"
AGENT_RAG=tags LOCAL_MODEL="" python -m uvicorn api:app --host 127.0.0.1 --port 8000 &
api_pid=$!
```

打开 http://127.0.0.1:8000 ，新建首张报修单，在「跨端预检」填写 desk-a，选「交给桌面端」。回到原终端，依次传入任务号、执行版本、设备编号。

```sh
node desktop_worker.mjs 1 1 desk-a
```

点击「刷新预检」，核对后批准。演示结束运行 `kill "$api_pid"` 和 `unset DEVICE_KEY EXECUTION_DEVICES TASK_DB`。共享演示模式没有个人身份隔离，仅限本机测试。启用具名成员时，使用原提交人身份分配，桌面进程需提供其 SUBMITTER_KEY 和设备的 DEVICE_KEY。审批人按业务规则独立表决。设备登记表只应留在服务端，示例用同一终端便于复现。远程 WORKFLOW_URL 必须使用 HTTPS。

## 分层与协议

| 责任 | 实现 |
|---|---|
| 业务方确定场景、动作和会签要求 | [业务配置](business/README.md) 与 [审批规则](governance.py) |
| 工作台展示当前版本、预检清单和可操作项 | [工作台](desk.html) |
| API 核对身份、版本、租约和清单 | [接口](api.py) 与 [执行协议](handoff.py) |
| LangGraph 暂停、恢复与重试 | [状态图](execution_graph.py) |
| 设备核对步骤顺序和点数 | [Node.js 客户端](desktop_worker.mjs) |
| 服务器执行工具、计次和回滚 | [工具网关](tool_gateway.py) 与 [执行器](workflows.py) |

接口前缀为 `/jobs/{id}`。完整字段见运行服务的 `/docs`。

1. 原提交人在首次表决前 POST `/handoff`，传入 `{"protocol":"execution/1","expected":0,"target":"desktop","device":"desk-a"}`。服务器路径选择 server 并省略 device。冻结指纹覆盖原文、主动作、场景、步骤、提交人、会签人数及规划上下文。工具实现代码和实时权限不在冻结范围内。
2. 桌面端向 `/worker` POST 领取和回执，附 X-Device-Key。领取使用 `protocol`、`revision`、`device` 和 `action=claim`。响应带步骤和租约，不含原始业务文本。完成时使用 `action=complete`，附 `lease`、`fence` 和 `manifest`。服务器按冻结计划重新计算清单。相同回执重放返回当前状态，冲突回执被拒绝。
3. GET 原单，读取 execution。审批或退回 POST `/decision` 时传 approved、execution_revision 和 checkpoint，后两项分别取自 execution.revision 和 execution.checkpoint。未完成预检可退回。只有清单核对通过且票数满足要求才执行。
4. 设备领取后 60 秒内禁止改派。租约过期后可重新领取，领取序号递增。接收清单前也可使用当前版本作为 expected 改派到另一设备或服务器，版本递增。遇到 409 先刷新原单。
5. 工具执行失败可通过 `/retry` 提交最新 execution_revision 和 checkpoint，含首次共最多三次。授权被拒时本次表决回滚，恢复权限后重新审批。

## 适用范围

LangGraph 的 interrupt 和 SQLite 检查点负责暂停与恢复。同步检查点与业务写入共用一个请求事务，等待人工时没有长事务。升级检查点包后需要重新验证事务边界。SQLite 写操作串行，未测试多机高并发。外部支付、发信等不可回滚动作仍需下游幂等键与对账机制。

桌面客户端只计算清单，不能据此证明设备环境可用或文件处理成功。尚未验证原生桌面应用、异机联调或跨网络故障。设备凭据只用于预检接口，提交人令牌仍有其原有权限。当前架构复用现有网页和 Python API，未引入 Java 服务或独立消息队列。
