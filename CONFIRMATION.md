# V10.5 · 员工确认后再拟单

「打印机漏墨，不是不用报修，请报修」包含双重否定。系统保留原单并提出「打印机漏墨，请报修」，等待原提交人确认。确认后，系统用候选文本重新检查条件并生成关联单。选择取消会保留停止办理的关联记录。两种决定都不会直接执行工具。

![双重否定回放](experiments/confirmation/desktop.png)

## 三组证据分开看

| 题集 | 第一次提交 | 模拟员工回答后 |
| --- | --- | --- |
| [原 112 题](experiments/challenge/cases.json) | 原评分标准下 98 条符合，14 条等待纠错确认 | 14 条确认后均按预期送审 |
| [新增 21 题](experiments/confirmation/unseen.json) | 14 条等待确认，7 条因撤回直接暂停 | 11 条确认后送审，3 条取消后停止 |
| [口语补充 14 题](experiments/confirmation/paraphrases.json) | 初版 5 条进入确认流程，2 条直接送审，其余 7 条未送审 | 更新后 9 条确认并送审，5 条仍暂停，跳过确认送审为 0 条 |

V10.4 原题首轮符合 100/112。V10.5 让两条原先能直接送审的错字申请也先确认，首轮降至 98/112。是否值得增加确认步骤，需要真人使用数据。测试脚本按预先指定的答案模拟确认或取消，没有测量真实员工的接受率。

前两组的 14 条双重否定中，本机 Qwen2.5 3B 给出 12 次「语义不明」、2 次「希望办理」。记录仅用于分析。程序没有用模型结论代替员工决定。[逐题回执](experiments/confirmation/results.json)先列原题，再列新增题。新题在实现前固定，由同一开发方编写，和业务词典存在相似句式，没有经过第三方盲测。

额外口语题的验收要求是先确认再按指定步骤送审。直接进入待审批也算失败。根据[初次记录](experiments/confirmation/paraphrase-baseline.json)补充礼貌用语和否定拦截后，[复测记录](experiments/confirmation/paraphrase-results.json)仍有第 2、6、8、12、14 题未达标。例如「我没说不修，还是请报修」目前暂停，需要重新说明。补充题已用于改进，不再充当独立验收集。最后一轮只对这 14 条重跑了 HTTP 流程，另外检查了原 133 条的候选输出未变。

## 业务与代码边界

- [业务词典](business/confirmation.json)配置分场景错字、办理词、口语前缀及否定表达。[候选生成](confirmation.py)只做受限替换。未识别的表达可能继续沿用既有流程，不能保证覆盖全部口语。
- [任务服务](service.py)仅在启用实验开关且使用 auto_plan 时进入此流程。具名空间核查原提交身份。相同决定复用同一关联单，冲突决定被拒绝。候选由服务端保存，客户端只发「确认办理」或「取消办理」。重新规划保留原有审核要求。
- [模型进程](worker.py)对匹配的双重否定进行可选分类，沿用选步通道的权限、计费与限流。模型超时可保留人工确认。默认不开启分类。
- 离线 HTML 展示模拟回执。真实交互在本地工作台「任务处理」中勾选「让模型建议附加步骤」。普通员工批量预览入口未接入本次实验。

## 复测

按 [README](README.md#快速启动) 安装依赖。在线模型实验依赖本机 Ollama 和 qwen2.5:3b，使用临时部门，不进行审批或业务工具写入。

```sh
python -m unittest test_confirmation test_challenge
python verify_confirmation.py > confirmation-local.json
python verify_paraphrases.py > paraphrase-local.json
```

在已有具名成员配置的测试环境启动工作台，按需要开启模型分类。移除 AGENT_CONFIRM_INTENT 并重启可停止为新申请生成纠错建议。

```sh
export AGENT_PLANNERS='{"default":"qwen2.5:3b"}'
export AGENT_RULES_FIRST=1
export AGENT_CONFIRM_INTENT=1
export AGENT_SEMANTIC_HINT=1
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

[窄屏回放](experiments/confirmation/mobile.png) · [确认与权限测试](test_confirmation.py)
