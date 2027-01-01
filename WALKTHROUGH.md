# V10.0 · 从一句话到两张独立审批单

[项目首页](README.md) · [单文件演示](public-demo/index.html) · [手机宽度预览](experiments/platform/walkthrough-mobile.png)

## 三分钟演示

1. **员工申请**。打开 HTML。员工说“打印机卡纸，请报修；运单延误，请登记并另建工单”。核对制度依据与步骤，点击“确认提交两项申请”。
2. **审批进度**。先同意报修，再给运输单投第一票。此时只有报修完成。第一位审批人再次投票会被服务端拒绝。第二位同意后，运输异常登记和跟进工单同批执行。
3. **技术细节**。对照两单的制度编号、工具顺序、投票和执行次数。下载的是完整四阶段测试记录，包含后续阶段。切到“审批与成本”可模拟七个模板的交付预检和历史月报分析，这些数据与本次两单分开统计。

![完成后的工具与审批记录](experiments/platform/trace.png)

## 复现接口结果

在仓库根目录安装基础依赖后执行。脚本创建临时部门、随机角色密钥和本地 SQLite 库，退出后清理。无需外部模型。

```sh
python demo_platform.py
python -m unittest test_platform_demo test_employee test_handover
```

[接口记录](experiments/platform/results.json)来自 FastAPI TestClient。演示采用规则入口，模型调用为零，2 次本地执行包含 3 个工具步骤。点数由[工具配置](business/routes.json)计算，报修 2 点，运输登记 3 点，另建工单 2 点。未测生产吞吐或实际节约金额。

## 具名部门工作台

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
