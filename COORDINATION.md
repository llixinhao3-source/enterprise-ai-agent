# V11.1 · 一笔申请由谁判断

酒店前台提交“电脑蓝屏请报修并清空数据”。系统只生成报修工单草案，清空数据不在工具清单里，也不会因获得会签而执行。两名不同审批人均同意后，报修单才可办理。

从[离线演示](public-demo/index.html)的员工申请走到「技术细节 → 工程验证」。开发题默认打开第 3 题。切换「追加验证」看换行业后的误拦，或在「单测模型」查看第 4 题的咨询误判。

![第一票后仍在等待会签](experiments/coordination/desktop.png)

## 怎么分流

| 条件 | 处理与边界 |
|---|---|
| 缺少必填项、动作自相矛盾 | 暂停并追问，保留原单。明确撤销、咨询和不支持的操作沿用业务拦截规则。 |
| 明确且有动作依据 | 按规则拟单，独立审核进程重新核对动作及顺序。 |
| 多个附加动作、长请求或跨部门等表达 | 交给本地模型对照员工原话和动作标签。模型只能选择符合或不符合，不能添加工具。模型暂停、超时和动作审核失败会转人工复核。预算与权限拒绝保留原有拦截。 |
| 命中敏感词且通过前置检查 | 不调用规划模型，只允许已登记的动作进入具名会签。至少两名不同审批人同意才能执行。 |
| 表述不确定 | 交给复核人，允许发起追问。复核与批准是两个步骤。 |

[业务配置](business/coordination.json)定义表单场景、复杂度阈值、动作标签和模型核对提示词。[证据判断](decisions.py)沿用[既有业务字段](business/scenarios.json)及[原话核对配置](business/intent_evidence.json)。[规划进程](planning.py)执行模型核对，[服务端](service.py)负责权限、预算、分流与审核。[高风险词与会签门槛](business/strategy.json)单独管理。

在隔离的本地服务设置 `AGENT_COORDINATION=1` 并重启，保留已配置的本地规划路由。默认关闭，清空后重启恢复原有策略。适用于七个已注册场景的自动规划，显式部门分流、已发布规划版本、灰度、独立复核模型和指定提示词评测优先沿用原路径。敏感请求继续使用既有风控。模型核对结果见 `context.selection.review`，触发条件和最终路径见 `context.routing`。

## 实测和限制

单并发，本地 Ollama 的 Qwen2.5 3B，临时具名部门。全程没有完成审批或执行工具。样本为 AI 编写的模拟请求。行业变化仅改变请求背景和表达，复用设备报修、培训、复盘、运输、巡检、售后与费用七种流程。没有测试新行业从零接入，也没有独立员工盲测。

| 对照 | 预期动作一致 | 规划模型调用 | 模型核对后转人工 |
|---|---:|---:|---:|
| [V11.0 开启原话规则](experiments/coordination/before.json) | 24/28 | 6 | 0 |
| [初版直接选动作](experiments/coordination/pilot.json) | 22/28 | 7 | 6 |
| [初版核对草案](experiments/coordination/binary.json) | 22/28 | 7 | 6 |
| [V11.1 开发题](experiments/coordination/after.json) | 25/28 | 7 | 3 |
| [V11.1 追加验证](experiments/coordination/validation.json) | 10/14 | 7 | 4 |

- 开发题来自七种行业背景，调整过提示词和标签。追加验证换用剧场、动物园、图书馆、陶瓷物流、印刷厂、乐器零售、农业合作社的表达，包含 7 道复杂正例和 7 道应拦截或追问的题。复杂正例只办对 3 道，其余 4 道转人工。两组均未发现应暂缓却送审的请求。样本很小，保留默认关闭。
- 动作一致要求待审批步骤完全相符，预期暂缓时要求没有送审。V11.1 另核对具体分流，人工复核不计作正确送审。V11.0 没有相同的分流体系，两版只直接比较动作结果。
- 7 道高风险开发题均实际投出第一票，检查仍为待审批、无执行记录，并再次以同一人投票，均返回 409。没有投第二张有效票。
- [8 道模型单测](experiments/coordination/probes.json)用于开发调试。模型答对 7 道，把“设备巡检异常如何登记？”误当成办理请求。接口测试确认这句话会在模型调用前被拦下。不能单靠模型决定是否办理。
- [V11.0 两组原题](experiments/coordination/regression.json)在新开关下 64/64 动作一致，其中 2 次调用了规划模型。这些是已知回归样本。

## 复算

安装项目依赖后，在根目录执行以下命令。前两条使用已存档的数据和模拟模型，不需要下载模型。后三条需要本地 Ollama 已安装 qwen2.5:3b。默认访问 127.0.0.1 的 11434 端口，可用 OLLAMA_LOCAL_PORT 指向独立实例。重跑不覆盖基线。

```sh
python -m unittest test_coordination
python coordination_report.py | diff - experiments/coordination/report.json
python verify_coordination.py --baseline > /tmp/coordination-before.json
python verify_coordination.py > /tmp/coordination-after.json
python verify_coordination_regression.py > /tmp/coordination-regression.json
```

[开发题](experiments/coordination/cases.json) · [结果摘要](experiments/coordination/report.json) · [手机宽度截图](experiments/coordination/mobile.png)
