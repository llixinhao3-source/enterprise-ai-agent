# V12.0 · 企业 AI 任务平台五分钟导览

[项目首页](README.md) · [单文件演示](public-demo/index.html) · [手机宽度预览](experiments/platform/walkthrough-mobile.png)

## 面试演示脚本

打开下载好的 HTML，按主按钮依次体验。时间是建议讲解节奏，页面不会定时跳转或自动投票。退出导览会隐藏提示，保留进度。顶部「重置」恢复首页的五步演示，其他实验区的独立操作可通过重新打开文件清除。

| 时间 | 操作 | 可以讲清楚的业务判断 |
| --- | --- | --- |
| 0:00–0:45 | 看两条预览，点击「确认提交两项申请」 | 员工提出两个需求，预览分开显示执行范围与制度依据，确认一次后分别审批。 |
| 0:45–1:45 | 先同意报修，再投运输第一票，停一下 | 报修已执行一次，运输仍未执行。第二人同意后，运输登记和建单同批执行。 |
| 1:45–2:45 | 查看运营部，切换「全部配对」，打开月报再返回 | 两种口径使用相同整月投入。模拟净收益从 408 元变为 480 元。换到售后部看负收益，培训部看缺价。告警入口使用独立申请样本。 |
| 2:45–4:00 | 点击「检索制度」「独立会签」「工具网关」对应节点，下载记录 | 本例使用本地标签检索和确定性规则，未调用规划模型。模型网关、MCP 和异步投递可单独查看，未参与这两张单。 |
| 4:00–5:00 | 在三个行业间切换，依次试缺少资料和越权请求 | 缺少机台编号、订单号或金额时追问。远程停机、直接退款、立即付款均暂停。切到标准申请可核对审批人数及制度。 |

[首页接口回放](experiments/platform/results.json) · [部门模拟月报](experiments/impact/results.json) · [诊断样本](experiments/diagnostics/results.json) · [行业配置](business/industries.json) · [行业实测](experiments/industries/workflows.json)

![管理概览](experiments/platform/management.png)

![技术架构与审批记录](experiments/platform/trace.png)

## 具名部署与离线演示的区别

按[具名 Compose 部署](SCHEDULER.md)启动后，在 8080 端口使用不同账号登录。员工在「提交业务申请」中填写业务表单，在「我的申请」按等待审批或处理结果筛选，刷新进度保留未提交的表单。当前列表最多 100 笔，待审批优先。审批人查看票数和允许的表决动作。

管理员展开「部门管理概览」，按部门授权查看办结、投递、模型费用和配对工时。选择「核对投入与收益」进入相同月份、部门和口径的月报，自行输入费率和投入。另可查看本部门诊断快照，跨部门不显示其他部门的申请详情。线上概览不套用演示单价。用户切换角色需要对应岗位凭据。

## 复现接口结果

在仓库根目录安装基础依赖后执行。脚本创建临时部门、随机角色密钥和本地 SQLite 库，退出后清理。无需外部模型。

```sh
python demo_platform.py
python -m unittest test_platform_demo test_employee test_handover
```

[接口记录](experiments/platform/results.json)来自 FastAPI TestClient。演示采用规则入口，模型调用为零，2 次本地执行包含 3 个工具步骤。点数由[工具配置](business/routes.json)计算，报修 2 点，运输登记 3 点，另建工单 2 点。未测生产吞吐或实际节约金额。

## Python 工作台与接口

按[本地启动说明](README.md#快速启动)运行。注册和会签要求具名部门。以下示例仅用于本机，随机凭据只在当前终端显示，请勿公开。先启用虚拟环境。

```sh
export WORKFLOW_MEMBERS="$(python -c 'import json,secrets; print(json.dumps({"lab.ops":{u:{r:secrets.token_hex(16)} for u,r in [("lead","admin"),("sam","submitter"),("amy","reviewer"),("bob","reviewer")]}}))')"
printf '%s\n' "$WORKFLOW_MEMBERS"
export TASK_DB="$(mktemp -d)/demo.db"
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

打开工作台，在不同标签页分别连接每名成员。员工可从“试试一次办两件事”开始，或输入自己的申请。最近任务筛选范围是最近 12 张单。运营看板提供任务、质量、模型预算和投入产出试算。

管理员在“任务处理 → 部门助手”选择模板、附加工具和审批人数。预检核对工具状态、额度、成员资格、最低会签人数和样例。保存交付版本后将它注册到目录。员工刷新目录，打开助手，核对版本与文本后再提交。版本申请按明确请求选择可选步骤，不启用自动规划。模型路由单独通过“模型与工具”管理。

| 接口 | 作用 |
| --- | --- |
| `PUT /solution-delivery` | 预检或保存交付版本，使用工作流版本号防止覆盖 |
| `PUT /agents/{scene}` | 管理员绑定具名助手到交付版本，或从目录隐藏。expected 对应助手 generation |
| `GET /agents` | 管理员看绑定与阻塞原因，具名提交人只看具备资格的可用助手 |
| `POST /intake/preview`、`POST /intake/confirm` | 普通员工申请预览和分单，按场景默认规则审批 |
| `POST /jobs`、`POST /jobs/{job}/decision` | 按指定工作流版本提交，独立审批人表决 |

## 适用范围

- 助手是可信工作流的具名入口，一个部门每个场景一个绑定。目录隐藏不撤销历史版本，也不替代工具授权。普通申请和版本申请有各自的审批配置。若某项约束必须覆盖所有入口，应设置场景最低要求并检查各入口。
- 保存版本和注册是两次请求。并发修改可能保留已保存但未绑定的版本。刷新核对后可用注册接口重新绑定。目录不允许上传或运行任意代码。
- 单文件只包含合成数据和已保存的实验结果。员工自由输入、真实权限检查及写入需要本地服务。没有接入真实支付、退款、设备控制或企业账号系统。

## 重建静态演示

使用 Node.js 22 和项目锁文件。从仓库根目录执行以下命令。仅将生成的 public-demo 目录用于静态托管，服务数据库、角色密钥和真实业务数据不应打包。

```sh
cd platform/web
npm ci
node value-build.mjs ../../public-demo/index.html
```


## 自动验收导览

需要 Node.js 22 和本机 Chrome。从仓库根目录执行以下命令。测试关闭页面网络，逐一验证 1280、390、320 像素视口下的投票状态、管理口径、页面返回、八个架构节点、九种行业输入和重置行为。

```sh
TOUR_DIR="$(mktemp -d)"
npm install --prefix "$TOUR_DIR" --ignore-scripts --no-audit --no-fund playwright-core@1.56.1
NODE_PATH="$TOUR_DIR/node_modules" node platform/verify_tour.cjs
```
