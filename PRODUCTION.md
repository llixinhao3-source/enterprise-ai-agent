# V7.2 · 从已完成的工单制作新素材

培训组织者要把通知做成一段无声竖屏短片，运营人员要复用同一项能力做展示视频。业务配置决定允许哪些目标、视频模板和估算单价。员工选择目标，后台选择具体执行方式。原工单的审批不包含新素材。

| 目标 | 路由 | 交付 |
|---|---|---|
| 拟定任务计划 | [按复杂度选择规划路线](MODEL_ROUTING.md) | 原有文本模型和规则拟单 |
| 校正色彩 | ComfyUI → PortfolioColorAdapter | RGB 低秩校正 PNG |
| 修复亮度 | ComfyUI → PortfolioResidualDiffusion | 微型条件扩散模型 PNG |
| 制作无声短片 | Chrome → 视频工作台 → MediaRecorder | 540 × 960 WebM，运营与培训选用不同模板 |

[业务目标和场景](business/production.json) · [授权与统计](production.py) · [后台执行](production_worker.py) · [视频适配器](studio_render.cjs)

## 员工与审批人如何配合

1. 在「任务处理」选择培训归档，提交“培训完成请归档”。完成原单后，展开「素材制作」，选择目标、PNG 和可选的短片文案，申请制作。浏览器发送文件 SHA-256、大小、目标和文案。
2. 审批人按工单号查看申请，批准或退回。提交人核对同一文件并点击「上传原图并制作」。更换原图、重复提交、已停用目标都会被拦截。
3. 点击「刷新制作进度」，完成后下载并标记「已采用」或「需返工」。员工也可从最近的已完成任务进入。原单和制作申请各自保留审批记录。

![窄屏下的两项制作结果和模拟采用反馈](experiments/production/panel.png)

默认仅限本机公开样本演示，演示角色可以走完所有步骤。使用 README 的 WORKFLOW_MEMBERS 启用具名成员，提交人与审批人须分离。共享角色密钥不能区分同一角色下的个人。

## 启动与验证

使用 Python 3.12，三个仓库置于同一父目录。仅开启具备依赖的目标。各仓库的 Node 或 Python 依赖分别安装。

- 图片依赖 [视觉校正项目](https://github.com/llixinhao3-source/jewelry-ai-retouch)。按其说明生成三份权重，将该项目作为自定义节点包安装到受信任的本地 ComfyUI，重启服务。本次用 ComfyUI 0.3.76 CPU。无需手动复制输入图片，Worker 调用上传、提交、历史、结果四个接口。
- 视频依赖相邻的 [ai-video-studio](https://github.com/llixinhao3-source/ai-video-studio)、本机 Chrome、Node.js 和 playwright-core。Worker 启动本地浏览器运行固定页面。无需开放外部视频接口。
- 在本仓库根目录执行以下命令。端口改为本机 ComfyUI 实际端口。默认不启用制作目标。

```sh
python -m pip install -r requirements.txt
npm install --no-save --package-lock=false playwright-core@1.66.1
export TASK_DB="$PWD/tasks.db" AGENT_RAG=tags LOCAL_MODEL=""
export COMFY_PORT=8188 PRODUCTION_GOALS=color,restore,clip
python production_worker.py &
worker=$!
trap 'kill "$worker"' EXIT
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

多部门部署时，替换后台命令，在相同数据库目录下为每个空间运行一个进程，如 `python production_worker.py --space org.ops`。空间名与 WORKFLOW_MEMBERS 一致。服务与 Worker 需使用相同配置。仓库 Dockerfile 包含 API 代码，不包含 ComfyUI、Chrome 或相邻仓库，以上完整联测在主机运行。

```sh
python -m unittest test_production
# 完整联测需要上述三个仓库、已启动的 ComfyUI 和 ffprobe
COMFY_PORT=8188 python verify_production.py
```

[联测脚本](verify_production.py) · [真实输出摘要](experiments/production/live.json) · [权限与异常测试](test_production.py)

脚本使用独立临时库和自制 96 × 96 PNG，经 API 审批后逐次调用 Worker，用 ffprobe 解码。两张 PNG 输出均为 96 × 96，单镜头“新人培训”短片实测为 89 帧 VP8。录制帧数和大小随机器负载变化。另在 Chrome 的 1200 与 390 像素宽窗口使用独立后台进程测试下载和采用反馈。截图中的采用数来自界面测试。自动化 CI 使用替身覆盖工作进程异常和重试，真实媒体联测需在本机运行。

## 接口和运行边界

- `/jobs/{job}/production` 支持 GET 查看可用目标与进度，POST 创建申请。申请包含 goal、digest、size 和 caption。一个原单最多 20 项申请。PNG 原图不超过 1 MiB，宽高各不超过 1024 像素。短片文案 1 至 3 行，每行最多 14 字。
- 以该路径下的 `/{id}` 为基准，POST 到 `/decision` 传 approved，POST 到 `/submit` 传 Base64 字段 text，GET `/output` 下载。POST 到 `/feedback` 传 adopted 更新最终反馈。DELETE 申请可取消排队或清除平台内成品，制作中的任务不支持撤销。
- SQLite 持久化队列、审批快照和成品。上传后的源图在排队或处理中暂存，终态清空源图字段。清除成品仍保留文案、摘要与审计记录。ComfyUI 独立保留输入输出，需另行清理。部署时应隔离部门的外部服务、文件目录、浏览器和数据库。此公开版只适合受信任的演示素材。
- Worker 领取时再次核对业务配置。临时连接或本地录制异常最多尝试 3 次。有 ComfyUI 任务号时只续查原任务。提交结果不明或运行状态超过 10 分钟未更新时标记 uncertain，由管理员核查。成品上限 8 MiB。制作进度按阶段显示。
- 管理员在「任务处理 → 插件管理」或 GET /production/summary 查看本部门用量。规划模型沿用最近 500 张任务单的统计。媒体按引擎累计申请、尝试、完成、采用、返工和可下载数量。采用和返工只计最后一次反馈，未反馈单独留空。estimate_fen 为每份成功交付的估算分值，默认 null 表示缺少单价。费用合计只覆盖已计价部分，未对接实际账单或预算扣款。

业务目标由员工明确选择，未实现自由文本自动推断制作意图。视频使用模板录制。两种图片模型仅在合成样本上验证链路，不能据此判断实际精修质量。
