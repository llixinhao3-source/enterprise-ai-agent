# 从业务请求到待审批计划

运营人员收到“货物出现破损，记录异常，开一张工单，留一份沟通笔记”。只登记异常会漏掉跟进，给每笔异常都开工单又会增加无效工作。这里测试模型能否按原话补齐步骤，并在只咨询时暂停。

## 试跑

按 [README 快速启动](README.md#快速启动)安装 Python 3.12 依赖。确保同机 Ollama 在 `127.0.0.1:11434` 提供下列两个模型。模型服务需要与 Python 进程共享回环地址，普通 Docker 容器里的 localhost 无法直连宿主机模型。

```sh
export TASK_DB="$(mktemp -d)/demo.db"
export AGENT_PLANNERS='{"default":"qwen2.5:3b","logistics":"qwen2.5vl:3b"}'
export LOCAL_MODEL="" AGENT_RAG=tags
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

打开[工作台](http://127.0.0.1:8000)，选运输异常和空白草稿，勾选「让模型建议附加步骤」，粘贴上面的请求并提交。也可在另一个终端直接调用本地演示接口。

```sh
curl http://127.0.0.1:8000/jobs -H 'Content-Type: application/json' \
  -d '{"scenario":"logistics","text":"货物出现破损，记录异常，开一张工单，留一份沟通笔记。","auto_plan":true}'
```

Chrome 实测中，运输请求走 qwen2.5vl:3b，生成登记、工单和纪要。切到设备报修场景，输入“麻烦处理一下走廊打印机的漏墨故障。”，qwen2.5:3b 只建议报修。两单都停在待审批。这里只测了文本输入。

## 谁决定能做什么

- 业务负责人维护[主动作](business/scenarios.json)、[允许追加的步骤和顺序](business/routes.json)、[动作说明](business/planning.json)和[咨询、否定及附加动作依据](business/plan_limits.json)。每个场景最多配置四种附加动作。
- 服务端通过 AGENT_PLANNERS 按场景指定一个模型。同步服务和队列消费者需使用相同配置。LOCAL_MODEL 单独控制复核。默认关闭智能规划，启用时不能同时指定手工步骤、分支或保存版本。
- [规划器](planning.py)只允许选择暂停、仅主动作或白名单组合。[任务服务](service.py)先检查资料和咨询词，再核对返回值、附加动作依据与工具状态。模型调用失败不会自动批准。关键词可能误拦，也可能漏掉委婉表达。
- 复核人在任务详情检查原话、依据、模型选择和步骤，尤其注意漏项。需要修改时退回重提。模型调用纳入预算，与工具模拟点数分开。[边界测试](test_planning.py)覆盖队列重放、批量任务、预算和审批。

## 评测与取舍

[最终题集](business/plan_final.json)含 8 条办理请求和 6 条应暂停请求，均为自制样例。办理题要求进入待审批、制度编号正确、动作和顺序完全一致。暂停题必须为 held。每种策略各跑一遍，全程不批准，脚本检查工具执行记录为空。[逐题结果](experiments/planning/plan-guarded-final.json)按题号与输入对应。

| 策略 | 完整办理计划 | 正确暂停 | 误送审批 | 合计正确 | 规划调用 |
|---|---:|---:|---:|---:|---:|
| 原有规则，仅主动作 | 3/8 | 2/6 | 4 | 5/14 | 0 |
| 固定 Qwen2.5 3B | 4/8 | 4/6 | 2 | 8/14 | 10 |
| 固定 Qwen2.5 VL 3B | 3/8 | 6/6 | 0 | 9/14 | 10 |
| 运输走 VL，其余走文本模型 | 4/8 | 5/6 | 1 | 9/14 | 10 |

分场景方案第 1、3 题漏了笔记或统计，第 5、6 题误暂停，第 11 题把“我只想看看培训记录的样表”送进审批。固定 VL 拦住全部负例，同时误暂停 5 条办理请求。两者总分相同，业务代价不同。建议保留人工审批和默认关闭的开关。原有规则没有新增的咨询检查，也不能追加步骤，组间差异包含规则和能力范围的变化，不能单独归功于模型。小样本无法判定哪种方案普遍更优。

### 迭代记录

1. [18 条开发题](business/plan_cases.json)对比[初版](experiments/planning/plan-first.json)、[中文选项版](experiments/planning/plan-revised.json)及[加入检查后](experiments/planning/plan-guarded-cases.json)的表现。
2. [14 条调试题](business/plan_holdout.json)中，分场景方案[首次](experiments/planning/plan-holdout.json)误送 3 条咨询。加入检查后[重跑](experiments/planning/plan-guarded-holdout.json)为 0 条。这组题已参与调试。
3. 冻结配置后用上表的另一组 14 条题验证，仍有 1 条误送。后续若据此改规则，需要另留新题。

### 复跑当前版本

在已提供上述两个模型的本机运行。脚本使用临时数据库，固定标签检索，关闭额外模型复核。输出写入 plan-run-*.json，保留历史快照。早期快照仅用于比较。模型版本、量化和运行环境可能影响结果，本次两模型均为 Q4_K_M。

```sh
python evaluate_plans.py --suite final
python evaluate_plans.py --suite holdout
python evaluate_plans.py --suite cases
```
