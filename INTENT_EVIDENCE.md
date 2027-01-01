# V11.0 · 原话中有依据的动作才进入审批

员工说“包裹破损，请登记，无需另外建工单”。系统需要保留登记，排除工单。如果用户同时说“另建工单”和“不用开工单”，系统应先追问。员工只要保存记录，模型就不应自行添加统计任务。

打开[离线演示](public-demo/index.html)，从员工一次提交两项申请开始，走到「技术细节 → 工程验证」。可逐题查看原有结果、动作依据、排除项与草案。下方仍可查看 V10.9 的两款模型原始对照。

![待审批草案与原话依据](experiments/intent11/desktop.png)

## 同题对照

| 题集 | 原流程应办题正确 | V11.0 应办题正确 | 原流程误送 | V11.0 误送 |
|---|---:|---:|---:|---:|
| [新增模拟题](experiments/intent11/unseen.json) | 9/20 | 20/20 | 0/12 | 0/12 |
| [V10.9 回归题](experiments/selection/cases.json) | 7/20 | 20/20 | 0/12 | 0/12 |

新增题先固定文本和期望动作，再实现规则。题库 SHA-256 为 `28794d436bbf40fb2e4fd4e8de78a46db03c2157332f1c960e7d93a8936627c5`。开发者能看到题目，题型与旧题相似，两组都是 AI 编写的合成题，缺少独立盲测和真实员工样本。每组的 20 道应办题要求动作及顺序一致，12 道暂缓题要求不进入审批。仅评测提交阶段，没有审批、执行或真实业务写入。

新增题的[原流程](experiments/intent11/before.json)在 V10.9 源码上使用本机 Qwen2.5 3B 单并发跑一轮。旧题取[已存档的第一轮](experiments/selection/raw.json)。新增题的 11 次误拦中，模型主动暂停 7 次，审核拦下附加动作 3 次，规划前暂缓 1 次。[新流程](experiments/intent11/results.json)使用规则和独立审核进程，两组都没有调用规划模型。这里比较整条工作流，不能据此推断基础模型准确率或生产节省金额。

## 压力测试

使用仓库已有挑战题，取四个适用场景全部 64 题。沿用原评分函数，区分追问、转人工、暂停和送审。开发中参考了这套题。

- [首版](experiments/intent11/stress_initial.json)有 50 道符合，10 道漏送，4 道分流不符。补充口语识别，恢复模糊请求的人工复核，接入原有纠错确认。
- [最终记录](experiments/intent11/stress.json)首次符合 56/64，误送 0 次。其余 8 道错字和双重否定题保留首次漏送评分。模拟原提交人明确确认后，8 道均生成预期草案。确认不会代替审批。
- 无法用这些数据判断真实用户是否愿意确认。首次符合率为 87.5%。错别字词典、否定范围和混合条件仍可能覆盖不足。进入实际试点前应补充不同人员独立编写的否定、转述及跨场景样本。

## 配置与回退

[业务配置](business/intent_evidence.json)管理主动作、补充词、否定范围和追问话术。[决策代码](decisions.py)保留匹配到的原话片段，审核进程根据原文重算动作列表。两者共用规则，仍可能一起漏掉同一种表达。[工单服务](service.py)保留原有身份、资料、审批与工具校验。

在已配置规划路由的本地服务设置 `AGENT_EVIDENCE_FIRST=1` 并重启即可试用。默认关闭，清空开关并重启即可回退。仅面向自动规划的设备报修、培训归档、运营复盘和运输异常。已配置部门分流策略、开启原有规则优先、发布版本或灰度、启用独立规划复核模型、敏感请求和指定提示词评测沿用原有路径。该开关按服务进程生效，请在隔离实例上评估。

命中规则后可查看 `context.intent.main_evidence`、`extra_evidence`、`excluded` 以及 `context.routing`。缺项时沿用原提交人的补充接口，创建关联草案并保留原单。遇到纠错确认只接受“确认办理”或“取消办理”。

## 复现

安装仓库依赖后在根目录执行。前四条命令无需本地模型，最后一条需安装已登记的两个 Ollama 模型用于版本核对，仅调用 A 路由做基线。

```sh
python -m unittest test_intent11
python verify_intent11.py | diff - experiments/intent11/results.json
python verify_intent11_stress.py | diff - experiments/intent11/stress.json
python intent11_report.py | diff - experiments/intent11/report.json
python verify_intent11.py --baseline > /tmp/intent11-baseline.json
```

[机器可读对照](experiments/intent11/report.json) · [手机宽度截图](experiments/intent11/mobile.png)
