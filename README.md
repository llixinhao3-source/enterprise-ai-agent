![Ticket Agent](cover.svg)

# 工单审核台 · Ticket Agent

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
