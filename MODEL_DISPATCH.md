# V10.8 · 如何为一笔申请选择模型

打开[离线演示](public-demo/index.html)，走完两笔申请，进入「技术细节 → 工程验证 → 模型调度试算」。管理员也可以在在线控制台的「模型资源中心」查看本部门已配置场景，刷新后重新计算。试算不会生成工单、消耗额度或发送请求给模型。

![调度试算](experiments/dispatch/desktop.png)

## 六次独立试算

| 条件 | 预期行为 |
|---|---|
| 常规登记，复杂路由价格更低 | 开启择价后选择复杂路由 |
| 涉及索赔，复杂路由更贵 | 仍按复杂任务处理 |
| 常规路由暂停 | 开启升级且复杂路由可尝试时，改走复杂路由 |
| 余额 0.01 元，预留 0.05 元 | 暂停，单次估价再低也不能替代预留 |
| 缺少一个模型的价格 | 保留常规路由，缺失值显示未计价 |
| 两条路由都暂停 | 暂停调用 |

第一例的模拟单价按每百万 Token 计。输入 1200、输出 200 时，常规模型为 (1200 × 5 + 200 × 10) / 1000000 = 0.008 元，复杂模型为 (1200 × 2 + 200 × 6) / 1000000 = 0.0036 元。每次相差 0.0044 元。样例价格和用量只用于解释选择，无法证明线上节省或模型质量。

## 业务与实现

- [业务分级](business/model_routing.json)定义长请求、补充对话、多步骤和敏感词。[试算配置](business/dispatch.json)定义标准用量和七个场景的样例。
- 部门管理员通过 `PUT /gateways/planners/{scenario}` 指定两条已登记路由。部署端设置 `MODEL_ROUTES` 和 `MODEL_PRICES`，价格按实际模型名配置，输入、输出均使用十进制字符串。建议先用业务留出题核对两条路由质量。
- 默认沿用分级策略。仅在负责规划的服务进程设置 `PLANNER_COST_SCENES=logistics,support` 后，这两个场景的常规请求才会自动比价。清空并重启即可恢复。仅比较两条单模型路由，价格相等、缺价或含备用链时保留原选择。复杂任务不降级。评测指定提示词时跳过自动比价。
- [调度规则](dispatch_policy.py)供管理员 `GET /resources` 和[实际规划](service.py)共用。开启择价的任务可从 `context.model_route.comparison` 查到选择依据，以最终 alias 和实际 usage 核对执行结果。
- 原有 `INFERENCE_ESCALATE_SIMPLE=1` 单独控制常规请求在本地限流或熔断时向复杂路由升级。已选复杂路由时不会退回常规路由。预算或权限拒绝不会触发升级。
- 快照只预测已进入规划阶段的请求，按首个模型估价。实时并发、个人权限、探测结果、实际 Token 和备用调用仍影响最终结果。业务规则可能更早拦截请求。暂未按线上质量自动调整路由。

## 复现

在仓库根目录安装项目依赖后运行以下命令。接口测试使用临时数据库和模拟模型响应。

```sh
python -m unittest test_dispatch_policy test_dispatch test_model_policy test_route_guard test_resources test_budget
python demo_dispatch.py | diff - experiments/dispatch/results.json
```

[模拟结果](experiments/dispatch/results.json) · [窄屏截图](experiments/dispatch/mobile.png)
