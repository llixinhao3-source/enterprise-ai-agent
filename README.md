# 通用企业 AI 任务执行框架 · Enterprise AI Agent

把一项业务请求变成可复核的执行计划。系统先检查业务条件，资料不足时暂停，获得人工批准后才执行工具。每一步都能通过任务编号追溯。

**业务团队决定做什么、什么条件下能做。开发者提供工具和执行机制。** 复用已有工具时，可以通过配置接入新场景。

[业务配置](business/scenarios.json) · [执行引擎](runtime.py) · [跨场景验证](test_scenarios.py) · [业务案例目录](business/README.md)

## 同一套审批流程能接入哪些业务？

打开服务首页，展开「工具目录与适用流程」，或请求 `GET /tools` 查看绑定关系。目录只展示元数据，不能直接执行工具。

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
  G --> H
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

- **REST**　[api.py](api.py) 提供场景列表、任务提交、查询与审批。状态包括 `pending`、`held`、`done`、`rejected`。
- **MCP**　使用项目环境的 Python 运行 [bridge.py](bridge.py)，通过 stdio 提供 scenarios、submit 和 status。审批留在 REST 或 CLI。两个进程设置相同的 `TASK_DB` 绝对路径即可共享记录。[跨入口测试](test_handoff.py)
- **持久化**　SQLite 保存计划、结果和事件。同一任务重复审批会被拒绝，工具写入失败会回滚同一事务中的变更。外部服务需要单独处理重试和对账。[事务测试](test_runtime.py)
- **部署**　这是单机参考实现，通用审批接口没有用户认证。仅在本地使用模拟数据。行业案例与通用服务分开启动，各有自己的依赖和数据表。

### Docker 配方

```sh
docker build -t local-workbench .
docker run --rm -p 127.0.0.1:8000:8000 -v workbench-data:/data local-workbench
```

镜像覆盖通用 REST 服务和审批台。开发机未安装 Docker，构建与卷重启尚未验证。

## 选择一个案例

[业务案例目录](business/README.md) 包含行政、运营和电商示例，分别展示配置复用、人工审批和跨系统编排。建议先运行跨场景测试，再看行业扩展。
