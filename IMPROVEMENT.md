# V8.6 · 用失败案例决定规划版本能否上线

一个员工反馈漏了沟通记录。管理员先看任务信号，再写一条去掉业务标识的模拟请求，确认预期步骤。系统把这条案例和固定题交给两个版本，逐题检查错误。评测只运行规划选择器，不创建工单，也不发送通知。

![模拟设备报修评测，因一条咨询被误判为办理而禁止发布](experiments/improvement/desk.png)

## 本机实测

保持 qwen2.5:3b 不变，按场景比较 v1 与 v3。使用 [18 条固定题](business/plan_cases.json) 和一条设备报修模拟反馈题。每个版本每题运行一次。

| 场景 | v1 正确数 | v3 正确数 | 结果 |
|---|---:|---:|---|
| 运营复盘 | 2/4 | 4/4 | 通过，演练发布与回滚 |
| 培训归档 | 4/4 | 4/4 | 通过，未观察到正确数提升 |
| 设备报修 | 3/5 | 4/5 | 拦截，咨询被判为办理 |
| 运输异常 | 6/6 | 5/6 | 拦截，正确数下降且误放行 |

[逐题错误、耗时和请求记录](experiments/improvement/results.json)还保留两次失败对照。设备报修 v2 与 v1 均为 3/5，v2 错放咨询，尝试发布返回 HTTP 409。固定 v1，将 qwen2.5:3b 换为 qwen2.5vl:3b，正确数从 3/5 升至 4/5，但有一道报修题误加笔记，候选 P95 为 88.8 秒，超过 15 秒上限。每组样本很少，P95 等于最慢一次，可能包含模型加载时间。

**实际请求验证**　在隔离的模拟部门连续三次提交「周五复盘，请保存会议纪要。」。发布前 v1 暂停，发布后 v3 只选主动作，进入待审批。回滚后 v1 再次暂停。三次均未批准执行工具。回滚恢复旧模型与提示词选择，不会撤销已经执行的业务操作。

## 从反馈到发布

1. 按[具名部署](IDENTITY.md)配置部门和成员。管理员在复核台展开「反馈与规划评测」，按场景查看最近 100 条待复核信号。取员工最新反馈、人工标记、失败、退回和暂停任务。标签按[规则](business/improvement.json)生成，页面不回传原始任务正文或反馈备注。
2. 手工改写一条不含敏感信息的复现问题，选择应暂停、仅主动作或允许的附加动作，保存案例。每个来源任务维护一条当前案例，每场景最多 12 条。仅保存的问题会进入模型对照。可修改或移出，旧评测随之失效。脱敏依赖人工，工具故障不能直接归因为模型错误。
3. 选择对比提示词或对比模型，一次只换一个因素。两组都消耗本部门任务规划次数、预算和并发额度。候选必须答对全部题、无误放行、正确数不下降且 P95 不超过门槛。通过后由管理员发布，必要时可一键回滚上一版。版本号递增，发布记录可追溯。

## 本机复现

使用 Python 3.12 和已准备好模型的本机 Ollama，先在仓库根目录运行以下命令。模型名须与本机清单完全一致。只比较提示词时可省略 PLANNER_CANDIDATE。

```sh
python -m pip install -r requirements.txt
export TASK_DB=review-demo.db AGENT_RAG=tags
export AGENT_PLANNERS='{"default":"qwen2.5:3b"}'
export PLANNER_CANDIDATE=qwen2.5vl:3b PLANNER_PROMPT_CANDIDATE=v3
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

以上为本机共享演示。具名服务要设置 WORKFLOW_MEMBERS，Java 复核台的 LIBRARY_URL 指向此 API。默认 Compose 容器内的回环地址不能直接访问宿主 Ollama。API 与任务进程需要相同的业务配置及模型环境。可直接使用 FastAPI，Java 代理在相同路径前加 `/reports`。

| 请求 | 用途 |
|---|---|
| GET /improvement/support | 读取场景、信号、案例版本、最近评测和发布记录 |
| PUT /improvement/support/case | 传入 job、revision、text、expected。新增时 revision 为 0，预期动作取自 choices |
| PUT /improvement/support/evaluate | variant 取 prompt 或 model |
| PUT /improvement/support/release | action 取 promote 或 rollback，revision 取 active.revision，发布时另传 run 为 check.id |

## 评测边界

- 仅针对默认直连模型、标签检索、单轮智能规划。评测直接测试选择器，刻意保留咨询与撤销题。完整流程还会先做意图检查、再审查动作，不应把选择器误判等同于实际执行。人工指定步骤、追问、规则直通、独立分级路由和月报分类不随此版本切换。
- [提示词版本](business/planner_prompts.json)由代码评审维护，修改应新增版本名。发布前复核模型内容标识、评测题、提示词与业务配置。中断、新对照和案例变化会使此前结果不能发布。回滚也需能确认旧模型。运行时没有持续监测模型文件替换，也没有无人值守自动回滚。
- 这些题用于开发期回归，不能代表未见业务的准确率。没有真实客户数据、线上流量和大规模并发验证。当前对照同步执行，Java 代理最多等待 600 秒。页面超时后先刷新检查结果。
- [单元与接口测试](test_improvement.py)用模拟模型检查过期发布、版本冲突、同模型误比较、跨部门隔离、评测中断及回滚。运行 `python -m unittest test_improvement test_planning` 即可复现这部分验证。
