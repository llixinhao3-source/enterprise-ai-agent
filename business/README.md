# 业务案例与接入方式

[返回通用框架](../README.md)

| 场景 | 业务条件 | 实现方式 |
| --- | --- | --- |
| 设备报修 | 说明故障设备 | [support 配置](scenarios.json) 绑定 ticket 工具 |
| 运营纪要 | 说明星期和复盘动作 | [operations 配置](scenarios.json) 绑定 note 工具 |
| 培训记录 | 说明课程或培训事项和归档意图 | [training 配置](scenarios.json) 复用 note |
| 运输异常 | 说明破损或延误 | [独立插件](logistics.py) 写入 shipments 表 |
| 设备巡检 | 机台编号与异常现象 | [巡检模板](industries.json) 建立工单 |
| 退货退款审核 | 订单号与原因 | [售后模板](industries.json) 建立审核工单 |
| 采购与费用审批 | 用途与金额 | [行政模板](industries.json) 保存记录 |
| [新品上架审核台](../launch/README.md) | 交叉核对来源，检查图片和标题，批准后模拟发布 | 独立扩展示例，使用专门的业务流程和存储 |

## 用已有工具接一个新部门

在 [scenarios.json](scenarios.json) 增加场景键，在 [knowledge.json](knowledge.json) 用同名键配置可引用的制度条目，每条依次为编号、触发词数组、正文。缺少依据会暂停。可在 [routes.json](routes.json) 配置允许追加的工具。修改后重启服务。下面的培训场景已内置，无需重复添加。可以用 `python -m unittest test_scenarios` 在临时数据库验证。

```json
{
  "training": {
    "title": "培训归档",
    "goal": "记录培训内容",
    "example": "入职培训已完成，资料已归档",
    "required": ["课程", "培训"],
    "intent_any": ["归档", "结束", "完成", "记录", "保存", "整理"],
    "tool": "note"
  }
}
```

required 中的词满足一个即可。批准后由 [note](actions.py) 写入笔记表。若部门需要独立数据表、权限或外部接口，需要另行实现工具和权限检查。

## 独立演示

[工单路由网页](../index.html) 可下载到本地体验，刷新清空数据。运行 `node --test test.cjs` 检查前端逻辑。

[商品上架交互回放](https://raw.githubusercontent.com/llixinhao3-source/enterprise-ai-agent/main/launch/demo.html) 可另存为 HTML。完整模型流程和试跑结果见[案例文档](../launch/README.md)。

## 配置审批人数

在[审批配置](approvals.json)的 scenarios 中填写场景键和人数，范围为 1 至 10。未列出的场景使用 default。运输异常、退货退款审核、采购与费用审批默认两人会签，其他场景默认一人复核。新三类模板请从[配置源](industries.json)修改并按[生成步骤](../INDUSTRIES.md)同步。业务方可按风险调整。启用成员模式并重启 API 和消费进程后生效。请预先安排足够的独立审批人，提交人不计在内。变更只影响后续生成的任务，尚未生成任务的排队项使用消费时的规则。
