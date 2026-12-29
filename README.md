![Ticket Agent](cover.svg)

# 通用工具 Agent · Local Agent Runtime

[执行引擎](runtime.py) · [回归测试](test_runtime.py) · Python 3.9+ 标准库

规划员从注册表选择工具，复核员单独判断意图，人工确认后执行器调用真实 SQLite 工具。两个角色共用同一 Ollama 模型，支持跳过模型直接指定工具。

```sh
python3 runtime.py submit "整理采购清单" --tool note
python3 runtime.py list
python3 runtime.py approve 1
python3 runtime.py audit
python3 -m unittest
# 可选，先在本机准备模型
python3 runtime.py submit "保存会议纪要，周五评审" --model qwen2.5:3b
```

示例从空库开始，审批前核对 list 的编号与内容。用 reject 退回，held 状态需重新提交。--db 可切换数据库。任务、结果、事件跨进程保留。新增工具在 CLI 入口前用 `@tool("name", "用途")` 注册接收 db、text 的函数，返回 JSON 可序列化结果。

**边界** 同一任务用 BEGIN IMMEDIATE 防止重复执行。写入共享事务，工具异常整体回滚。外部服务需要自行实现幂等。单用户本地验证，不含身份系统。网页与 Python 引擎独立运行。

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
