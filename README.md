![Ticket Agent](cover.svg)

# 从业务申请到人工审批 · Agent Workbench

一位运营同事要保存周会纪要，另一位同事要报修电脑。两种请求共用同一套审批与执行引擎。先查看 [业务规则](business/scenarios.json) 和 [落库动作](business/actions.py)，再读 [调度器](service.py)。

```mermaid
flowchart LR
    A[REST 或 MCP] --> B[规划进程]
    B --> C[复核进程]
    C -->|资料不足| D[暂停]
    C -->|通过| E[人工审批台]
    E -->|批准| F[事务执行]
    E -->|退回| G[记录退回状态]
```

### 本地启动 · Python 3.12

```sh
python -m pip install -r requirements.txt
python -m unittest
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

打开 http://127.0.0.1:8000 看流程节点和审批轨迹，/docs 查看 REST 接口。先提交“周五盘点”，再试“盘点”。第二条缺星期信息，进入 held。现阶段只做关键词校验，人工仍需核查意图。审批台用于查看和处理流程，流程定义保存在配置文件。

### 跨入口交接

MCP 客户端以项目环境的 Python 为命令，bridge.py 的绝对路径为参数。两个入口设置相同的 TASK_DB 绝对路径。MCP stdio 提供 scenarios、submit、status，审批只开放给本地 REST 端和 CLI。用 [集成测试](test_handoff.py) 复现实例：MCP 提交 → REST 查询并批准 → 重复批准返回 409 → MCP 回读 done。

规划和复核通过两个独立 Python 子进程交换 JSON，由 service.py 转发。默认规划根据已选场景绑定工具，复核检查字段。可设置 LOCAL_MODEL 让复核额外调用本机 Ollama。CLI 模型路由单独演示。单机原型，无用户认证，限本地模拟数据。MCP 工具清单限制不代替系统权限。

### Docker 部署配方

```sh
docker build -t local-workbench .
docker run --rm -p 127.0.0.1:8000:8000 -v workbench-data:/data local-workbench
```

容器运行 REST 和审批台，使用命名卷保留任务。开发机未安装 Docker，镜像构建及卷重启仍待验证。

## 通用工具 Agent · Local Agent Runtime

[执行引擎](runtime.py) · [回归测试](test_runtime.py) · Python 3.9+ 标准库

规划员从注册表选择工具，复核员单独判断意图，人工确认后执行器调用真实 SQLite 工具。两个角色共用同一 Ollama 模型，支持跳过模型直接指定工具。

```sh
python3 runtime.py submit "整理采购清单" --tool note
python3 runtime.py list
python3 runtime.py approve 1
python3 runtime.py audit
python3 -m unittest test_runtime
# 可选，先在本机准备模型
python3 runtime.py submit "保存会议纪要，周五评审" --model qwen2.5:3b
```

示例从空库开始，审批前核对 list 的编号与内容。用 reject 退回，held 状态需重新提交。--db 可切换数据库。任务、结果、事件跨进程保留。新增工具在 business/actions.py用 `@tool("name", "用途")` 注册接收 db、text 的函数，返回 JSON 可序列化结果。

**边界** 同一任务用 BEGIN IMMEDIATE 防止重复执行。写入共享事务，工具异常整体回滚。外部服务需要自行实现幂等。单用户本地验证，不含身份系统。旧版 index.html 与 Python 引擎独立运行。

---

## 原版网页演示

输入一条服务请求，检查路由依据，在写入模拟工单前复核操作。

**[下载演示包](https://github.com/llixinhao3-source/enterprise-ai-agent/archive/refs/heads/main.zip)**　·　[核心实现](core.js)　·　[测试用例](test.cjs)　·　[作品集](https://github.com/llixinhao3-source)

解压后用桌面 Chrome 打开 `index.html`。核心流程无需安装依赖或配置密钥。使用模拟或公开材料。

## 试一次重复提交

批准默认请求，重新生成相同计划再批准。工单库只保留一条记录。改成“空调和电脑故障”会进入人工分流。

规则路由 → 待审批快照 → 人工决定 → 按去除首尾空格的原文去重 → 内存台账。页面刷新清空状态。演示只有两个队列，审批按钮用于模拟流程，无真实身份认证或外部工单写入。

## 复现与测试

```sh
git clone https://github.com/llixinhao3-source/enterprise-ai-agent.git
cd enterprise-ai-agent
node --test test.cjs
```

Node.js 22+ · Tests exercise the domain logic. Open `index.html` locally for the interactive demo. Browser APIs require separate device checks.

`core.js` 实现业务规则，`app.js` 负责页面交互。公开原型由 AI 辅助开发，功能范围以本仓库为准。

## 可选本地模型 · Ollama

本机已有 Ollama 和相应模型时运行 `MODEL=qwen2.5:3b node model.mjs "电脑故障"`。输入仅发往本机默认端口。网页演示与命令行独立。模型输出需人工复核，自动测试不评估模型质量。

模型队列须与规则一致，否则转人工。命令行只输出计划。
