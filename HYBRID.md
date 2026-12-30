# V6.3 · 哪些申请值得调用模型？

员工提交“保存库存盘点纪要”。系统追问星期，员工补充“周三”。此前本地模型在这一步误停。开启混合决策后，规则识别到明确指令，独立进程核对计划，新单引用 OP-01 后进入人工审批。Chrome 实测原单保留，可以往返查看。

## 在工作台试用

1. 按[本地启动](PLANNING.md#试跑)配置模型。管理员展开「混合决策规则」，选择「运营复盘」，勾选启用并保存。默认关闭。现有手工流程、已保存版本不变。
2. 提交人在「运营复盘」的空白草稿中勾选「让模型建议附加步骤」，提交上面的例子。补充“周三”，检查新单的规则版本、依据和步骤。
3. 再提交“可能要保存周一复盘纪要”。复核人在「需要我处理」中打开任务并发起追问，提交人补充后重新规划。成员模式下不能自己复核自己的任务。共享演示模式可由一人体验两个角色。

## 判断依据

| 置信等级 | 系统怎么做 | 操作边界 |
|---|---|---|
| 高 | 明确办理词在句首或紧跟指定前缀，未命中保留条件，按规则拟单 | 仍需具备制度依据、通过前置及后置核对、完成审批 |
| 中 | 其余可办理请求交规划模型核对 | 模型可暂停。步骤冲突会转人工 |
| 低 | 咨询或撤回暂停，缺信息追问，意图不确定转人工 | 复核人可要求补充，不能直接批准暂停单 |

等级是业务规则分档，未经概率校准。高等级跳过规划模型，可选的语义检索和模型前置复核仍可能耗费资源。智能规划仍需配置 AGENT_PLANNERS。所有场景共用[通用词表](business/triage.json)，部门管理员可在工作台按场景修改办理词、附加暂停词和启用状态。暂停优先。规则按部门数据库保存，版本过期会拒绝覆盖。队列、批次和补充单使用实际开始规划时读取的规则。

[任务服务](service.py)负责计划与审计记录，[分流模块](triage.py)负责规则版本、分档、人工追问和待处理列表。每次补充建立关联新单，未完成的末端任务进入对应角色的列表。登录身份改变或成员模式不兼容时不能代答。系统不会主动发送通知，刷新任务列表可看到更新。

### 接口

| 请求 | 用途 |
|---|---|
| GET /routing/{scenario} | 管理员读取当前配置及 revision |
| PUT /routing/{scenario} | 管理员提交 expected、enabled、direct、pause |
| GET /inbox | 查看本人的待核实或待补充任务，下一页传 before |
| POST /jobs/{job}/refer | 复核人提交 question，每张人工核实单限一次 |
| POST /jobs/{job}/clarify | 原提交人提交 answer，沿用原会话 |
| GET /jobs/{job} | 查看 context.routing、parent 和混合模式下的 children |

## 实测与限制

[12 条最终题](business/final63.csv)来自体育、纺织与会计服务，含 6 条办理、3 条追问、3 条暂停。全部是自制短文本，预先指定业务场景。冻结分流逻辑后进行首轮评测。没有批准任务或调用写入工具。

| 方案与逐题结果 | 正确 | 误送审批 | 正确办理 | 规划调用 | 模拟费用（元） |
|---|---:|---:|---:|---:|---:|
| [纯规则对照](experiments/hybrid/final-rules.json) | 10/12 | 2 | 6/6 | 0 | 0 |
| [V6.2 分场景](experiments/hybrid/final-routed.json) | 11/12 | 0 | 5/6 | 8 | 0.001704 |
| [混合](experiments/hybrid/final-hybrid.json) | 12/12 | 0 | 6/6 | 2 | 0.000410 |

纯规则对照使用 V6.2 的离线规则草案。模型组在运输场景用 qwen2.5vl:3b，其余场景用 qwen2.5:3b。每组只跑一次。每百万输入和输出 Token 假设分别为 1 元和 2 元，未发生对应的真实账单。小样本结果无法推断生产准确率。人工核实单独计类，未直接满足办理、暂停或追问标准时计错。多轮和权限另用[自动化测试](test_triage.py)覆盖。

### 哪些题参与了调试

| 题组 | 观察与修改 |
|---|---|
| [24 条](business/transfer.csv) | [初版](experiments/hybrid/first.json) 20/24，误送 3 条。将期限查询和暂停表达加入[初始词表](experiments/hybrid/first-policy.json)后继续调整，[最终回归](experiments/hybrid/hybrid.json) 23/24 |
| [16 条](business/fresh.csv) | [首次](experiments/hybrid/before-gate.json) 14/16，误送了两条查询。将办理词限制在句首或指定前缀后，[回归](experiments/hybrid/fresh-hybrid.json) 16/16 |
| [旧百题](business/decisions.csv) | V6.2 为 80/100，调用 50 次。[混合](experiments/hybrid/full.json)为 91/100，调用 19 次。50 条办理中完成正确计划 41 条，仍有 9 条未按要求送审 |
| [原 20 条](business/decision_check.csv) | V6.2 为 16/20，[混合](experiments/hybrid/check.json)为 18/20 |

### 业务损失试算

运营看板按已完成任务数估算节省的人工成本，再扣除总投入和额外损失。额外损失等于误送数乘以每次误送损失，加上漏办数乘以每次漏办损失。次数和金额由抽检人员输入，浏览器本地计算，未做自动真值判定。已计入总投入的复核成本不要重复填写。

例如误送两次，每次损失 10 元，漏办一次损失 50 元，额外损失合计 70 元。工作台将净收益除以总投入计算 ROI。该示例用于演示计算，不代表项目已实现的收入或节省。

### 复跑

使用 Python 3.12 和[原评测环境](DECISIONS.md)。以下命令写入新的本地结果，保留仓库快照。

```sh
python -m unittest test_triage
for mode in rules routed hybrid
do
  python evaluate_decisions.py --mode "$mode" --final --output "final-$mode.json"
done
python evaluate_decisions.py --mode hybrid --transfer --output run-24.json
python evaluate_decisions.py --mode hybrid --fresh --output run-16.json
python evaluate_decisions.py --mode hybrid --check --output run-20.json
python evaluate_decisions.py --mode hybrid --output run-100.json
```
