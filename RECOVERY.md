# V9.9 · 员工确认原因后，怎样恢复待审批任务？

订单 R-903 的申请是“穿着不舒服，请提交退货审核。另存售后笔记。”上版在“不”字处暂停。现在系统先询问“穿着不舒服”是否为退货原因，让原提交人决定是否继续。即使员工选择确认，仍需两位独立审批人同意。系统只在本地创建审核工单和笔记，不操作真实订单或资金。

[桌面回放](experiments/recovery/desktop.png) · [窄屏回放](experiments/recovery/mobile.png) · [六条实测记录](experiments/recovery/results.json)

## 两个入口

- **员工预览**。具名提交人调用 `POST /intake/preview`，遇到 `confirm_reason` 时逐项展示问题、步骤和审批人数。修改后重新预览，取消时不建单。确认时在原有 `/intake/confirm` 参数中增加 `confirm_reason: true`。服务端复查内容、身份和预览签名，多项业务一次确认后分单审批。
- **已保存的智能申请**。待确认的原单进入提交人待办。调用 `POST /jobs/{job}/resolve-reason`，请求体见下表。普通文本补充接口不能代为确认。

| 操作 | 请求体 | 结果 |
| --- | --- | --- |
| 确认 | `{"action":"confirm"}` | 原文、会话和附加动作保留，关联一张新审批单 |
| 修改 | `{"action":"edit","value":"尺码不合"}` | 只替换原因字段，重新检查步骤和审批人数 |
| 取消 | `{"action":"cancel"}` | 从待办移除，无审批单，无执行 |

原单在数据库中保留 held 状态，通过 context.resolution 记录处理方式和关联单号。查询处理结果时应同时读取该字段。事务内再次核对规则版本和步骤。相同操作重试返回同一结果，冲突操作拒绝。修改限于模板认可的原因表述，修改其他内容需重新预览。

## 业务边界

[业务模板](business/industries.json)维护原因描述、可追问的表达和问句。[意图判断](decisions.py)只在完整字段命中追问范围时询问。原因以外的否定、取消和直接退款不能通过确认绕过。未知的否定描述仍可能暂停。[恢复逻辑](employee.py)只在当前申请临时认可员工确认的字段值，不修改全局规则。新流程适用于更新后生成并带有追问标记的任务，旧版已暂停单需重新预览。

## 复验与结果

复用 [V9.8 的 12 题](experiments/intent/challenge.json)。首次判断仍为 10/12，4 张可办单直接送审，6 张应停单均暂停。第 3、5 题先追问，测试程序模拟原提交人明确确认后两张单均进入双人审批。[逐题结果](experiments/recovery/challenge.json)分别保留首次和最终计划。这批题已经用于开发，无法估算生产准确率或真人确认率。

另用两个订单各演练确认、修改、取消。四次送审均在第二位审批人同意后本地执行一次，两次取消均无执行。覆盖并发重复确认、跨提交人操作、规则变更和多业务提交。离线网页按选择回放六条记录，实际接口和员工工作台使用临时测试部门验收。

```sh
python build_industries.py --check
python -m unittest test_recovery_reason test_intent_scope test_triage test_employee
python demo_recovery.py
python verify_recovery.py
```
