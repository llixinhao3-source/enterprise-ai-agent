# V10.2 · 何时需要二次核对？

员工说「电脑反复蓝屏请报修，另存一份笔记」。漏掉笔记会少办一件事。该申请包含多个步骤，按需模式会在规则审计通过后调用第二个模型。第 7 题核对超时，系统保留暂停单和原因，审批人可以追问，不能直接批准。常规单步申请仍走原有审批流程。

![第 7 题的两次回放](experiments/scheduling/desktop.png)

## 业务结果

按预期提交完整步骤或按预期暂停才算正确。使用同一组 12 条应送审、4 条应暂停的合成请求，按固定顺序串行调用真实本地服务，没有投票或执行工具。

| 策略 | 符合预期 | 请求失败 | 端到端中位数 |
| --- | ---: | ---: | ---: |
| V10.1 单模型 | 11/16 | 0 | 5.20 秒 |
| V10.1 全量核对 | 4/16 | 7 | 7.60 秒 |
| V10.2 按需核对 | 7/16 | 0 | 4.11 秒 |

- 第 2、5、6 题进入待审批。第 1、3、4、9、11 题在规划或审计环节暂停。
- 第 7 题总耗时 21.01 秒，包含前置处理和规划。核对调用超时，用量未知。第 8、10、12 题遇到冷却期，直接暂停。没有取得有效的第二模型判断。
- 第 13 至 16 题均正确暂停。12 条应送审请求仅 3 条送审，维持单模型默认策略。
- 历史组与本轮分时运行，超时和熔断参数也不同。样本量小，不能据此推算生产性能或单独归因于调度策略。

[题目与历史记录](experiments/collaboration/results.json) · [本轮逐题记录](experiments/scheduling/results.json) · [窄屏回放](experiments/scheduling/mobile.png)

## 配置与复测

依照[本地启动说明](COLLABORATION.md)安装依赖，准备 qwen2.5:3b 和 qwen2.5vl:3b，后者只处理文本。独立运行以下脚本会核对历史模型摘要前缀及题集，使用临时部门和测试服务。输出另存，便于保留历史记录。

```sh
python verify_scheduling.py > scheduling-local.json
```

在本地服务单独启用实验模式可使用以下配置。

```sh
export AGENT_PLANNERS='{"default":"qwen2.5:3b"}'
export AGENT_VERIFIER='qwen2.5vl:3b'
export AGENT_VERIFIER_MODE=selective
export VERIFIER_TIMEOUT_SECONDS=12
python collaboration_check.py && python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

- [调度逻辑](scheduling.py)复用[业务路由配置](business/model_routing.json)、场景审批票数与风险规则。模型选步通过审计后，多步骤、多人审批、补充对话、敏感请求、长文本或场景关注词任一命中即要求核对。未触发时保留原有授权与审批约束。
- 同部门同时最多一个核对请求。核对时限取配置值与全局上限的较小值。核对超时、繁忙或熔断时记录在 context.schedule，暂停后不自动重试。权限和预算限制仍生效。
- 复测脚本将 INFERENCE_FAILURE_THRESHOLD 设为 1、INFERENCE_COOLDOWN_SECONDS 设为 60，影响各阶段各自的路由。常规默认值分别为 3、30。冷却期结束只允许后续请求重新尝试。
- 取消 AGENT_VERIFIER_MODE 后，配置核对模型时恢复全量核对。再取消 AGENT_VERIFIER 可关闭第二模型。变更后重启服务。
