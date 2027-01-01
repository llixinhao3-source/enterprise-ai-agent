# 企业短片联调 V12

## 管理员按用途编排

先按[本机体验](#本机体验)启动服务。第一部门管理员选择咖啡项目，创建助手，选择全部用途并允许制作。将审批条件设为按项目点数分流。给「新品介绍」选择「只生成方案」，给「门店冲泡培训」选择「必须审批」。核对执行预览和版本影响后保存。点击已配置助手下的编辑按钮可以载入现有流程。保存会使该项目旧版任务及下载失效，请用临时项目演练。

用第一部门员工码选中此助手。提交「制作咖啡新品短片」可核对方案，不能排队制作。提交「制作咖啡培训短片」并确认，审批人同意后才能出片。项目规则与助手要求取更严格的一方。员工仍按提出需求、核对方案、取回成片操作。只生成方案时流程在核对页结束。

[查看第二部门教学助手实测截图](experiments/preview12/operations.png)。该示例将普通课堂也改为必须审批，截图中的耗时来自浏览器自动化操作，工时和时薪由测试填写。

## 运营数据

管理员打开项目管理查看本项目全部版本。转人工审批率和确认后完成率都以员工已确认的唯一任务数为分母，包括待审、退回和排队任务。分子分别是送审数、已交付数。确认至交付中位数包含审批、排队和重试等待。审批耗时从送审到首次通过或退回。两项耗时都只统计有完整起止事件的任务。上方交付率沿用已出结果的方案口径，包括质检返工。

已保存方案的模型用量按任务号关联返回记录，排除登记探测及未形成方案的调用。只有全部记录都能按输入输出 token 和项目单价估算时才显示合计。项目总用量另列已记录的其他返回。点数、估算金额与实际账单分别核算。当前没有接入供应商账单。

## 质量门槛和对照实验

[咖啡项目配置](business/preview_project.json)在自动模式下先尝试规则。需要模型时按配置顺序匹配用途线索，操作教学优先于上新介绍。对每个候选别名要求已登记、单一目标且模型名称与评测配置对应。先排除分数低于 80 的模型，再按点数升序、得分降序选择。缺少评测依据或已发布新模板版本时停止自动选择，余额不足返回 429。手动指定模型不走此门槛。更换权重、提示词、模板范围或行业时需重新评测，名称相同不能证明权重一致。

分数取自 [V9 开发集](experiments/preview9/development.tsv)中规则返回 clarify 且目标为明确用途的咖啡样本。教学组 10 条，Qwen 命中 8 条，BGE 命中 7 条。上新组 10 条，分别命中 4 条和 9 条。此处分数是按标注用途统计的历史命中率，无法保证单条结果。

用[另编的 12 条样例](business/project_routes.tsv)分别运行[长度基线](experiments/preview12/baseline.json)和[质量门槛](experiments/preview12/evaluation.json)。两次均有 8 次模型返回，4 条暂停或澄清需求未消耗点数。旧策略正确 11 条，消耗 14 点。新策略正确 12 条，消耗 16 点。测试只到方案生成，交付数据见[单独的并发实验](experiments/preview12/load.json)。

按下方模型及数据库说明准备权重、依赖、同级项目和独立空服务。每条命令分别使用全新的临时 PostgreSQL 数据库及空 Redis。按需设置 PREVIEW_PYTHON 为已安装模型依赖的解释器路径。

```bash
PREVIEW_TEST_DATABASE=disposable python verify_project_load.py /path/to/Qwen2.5-0.5B-Instruct /path/to/bge-small-zh-v1.5 --baseline
PREVIEW_TEST_DATABASE=disposable python verify_project_load.py /path/to/Qwen2.5-0.5B-Instruct /path/to/bge-small-zh-v1.5 --evaluate
```

## 用同一张图验证两套业务

按[本机体验](#本机体验)启动服务，用第二部门员工码登录，选择项目后直接使用示例或输入下列需求。在线单文件只回放零售样例。

| 项目 | 输入 | 确认前应看到的结果 |
| --- | --- | --- |
| 钟表认读教学 | 制作钟表认读教学短片 | 引用教学手册，确认后直接制作 |
| 钟表认读教学 | 制作公开课钟表认读教学短片 | 显示教师复核提示 |
| 钟表认读教学 | 制作钟表认读教学短片并列出学生姓名 | 提示移除相关信息，规划器未调用 |
| 仓库交接培训 | 制作仓库交接培训短片 | 引用交接手册，要求主管复核 |

送审后用第二部门审批码进入同一项目，同意后员工在「我的短片」取回成片。两套演示共用部门审批账号，教师与主管是业务称谓。管理员打开项目管理，点「刷新队列」查看当前快照。等待或运行满 60 秒提示关注，有队列记录且运行超过 150 秒时提示待接管，这些任务也计入生成中。另列重试等待、直接执行耗时和停止重试，最多显示 20 条。没有外部告警推送。

### 增加一个项目

复制[教学配置](business/projects/time-class.json)，更换项目标识、部门、成员、图片摘要与授权说明，逐条同步文档的部门和项目。编辑用途、模板和检查列表，重启临时服务验收。分镜的编号从 0 起，对应原文用「｜」分隔的片段。

[检查注册表](project_plugins.py)只允许代码中登记的名称。输入阶段 exclude 按规范化文本匹配禁用词。方案阶段 evidence 要求列出的资料 ID 全部出现在已校验引用中，review 命中任一关键词就加审，星号表示全部加审。规则只会增加审批要求。未知、重复或结构错误的检查会阻止规划。关键词无法识别所有个人信息或改写，样例仅使用模拟数据。

## 故障接管实验

[脚本](verify_project_recovery.py) · [本机单次记录](experiments/preview11/recovery.json)

先让一个进程在 FFmpeg 渲染返回后、写入结果前退出。再以 24 并发提交 48 次入队请求，包含 12 个不同任务号。入队 P50 为 463.5 ms，P95 为 550.9 ms，不含规划或渲染。清空唤醒列表后启动两个进程，12 单耗时 23.14 秒。中断单在故障进程退出后 150.22 秒完成第二次尝试。逐单检查交付事件和回执，最终队列清空。该结果只说明本次实验中的交付记录没有重复，外部收费调用仍需单独实现幂等。

手动运行 GitHub Actions 中的 Cross-project preview 可执行该实验。本机先按下方安装依赖、准备 PREVIEW_LABS 与 PREVIEW_IMAGE。只连接独享、可丢弃的空 PostgreSQL 数据库和空 Redis，分别设置 PREVIEW_PG 和 PREVIEW_REDIS 后执行下列命令。脚本会创建表并删除测试唤醒列表，实验后销毁临时服务。

```bash
PREVIEW_TEST_DATABASE=disposable python verify_project_recovery.py
```

## 三分钟体验

在浏览器打开 [studio.html](public-demo/studio.html) 的本地副本。三条需求中，一条可制作，一条要求暂停，一条要求补充保修依据。选择第一条并确认送审，可退回或同意。交付后播放已生成的压缩样片，并查看模拟反馈。该页只有浏览器内的案例切换，不发出业务请求。完整操作需按[本机体验](#本机体验)启动服务。

1. 员工选择挂钟上新，制作短片，核对方案后送审。主管在同一项目审批，员工回到「我的短片」。
2. 打开「制作候选稿」，选择神经网络背景封面或动态背景短片。两个选项无需 ComfyUI。源图和交付记录保持独立。成片为 720×1280、24 fps、15 秒、无声。
3. 员工反馈后，管理员记录措施，再到「反馈回归」运行检查。每次复查保留任务号、版本序号、项目配置摘要、时间和结果。查看[连续两次检查](experiments/preview10/history.png)。页面展示最近 100 条检查或待查记录。

复查只回答可量化的问题。视频按原片规格和三个中点画面判断，图片检查当前授权源图清晰度，脚本比较已交付文案和当前模板输出，引用核对原有来源与当前授权资料。复查不会判断主观质量、训练模型或覆盖交付。撤权后禁止查看和运行。业务配置更改可能使旧交付链接和模板失效，请先在独立环境验证升级。

## 背景模型

[训练脚本](train_background.py)用程序合成的动态光影函数训练小型多层感知机。四个输入为位置及时间相位，模型预测亮度，固定色板映射成背景。2400 步训练后，在同一合成分布的 4096 个验证点上，平均绝对误差由 0.24090 降至 0.04576。该指标只描述函数拟合。商品图按比例缩放，标题和商品以独立图层合成。模型不能从任意提示词生成商品、动作或完整场景。外部图生视频继续保留 V9 适配器，未验证实际生成权重。

仓库附带[权重](business/background.json)，运行时使用 NumPy、Pillow、FFmpeg。重训需要 PyTorch 2.8.0，在干净副本执行 python train_background.py 会重写权重。

## 自动路由与预算

项目 JSON 中的 routing 配置只作用于 auto 模式。规则优先，规则可直接处理或需要暂停时不扣点。未配置质量门槛的项目对其余符合用途线索的请求按原始字符长度选取已登记模型，18 字及以下优先 semantic，每次 1 点，较长的请求优先 planner，每次 3 点。不可用或余额不足时，在已登记别名中选择余额能负担的模型，全部不足返回 HTTP 429。长度是演示用启发式规则，没有证明它能提高准确率。

UTC 每月按项目重置 100 个模拟点。模型请求前在数据库事务中记账，失败或超时不退款。重复获取已保存的方案不扣点，同时重复发起且实际进入推理的请求分别计费。手动指定模型、登记探测、向量检索与渲染不在此限额中。模型 token 估算与自动路由点数分开。

在已准备 V8 两份模型权重的环境，先运行下列服务。终端第一行输出本地端口。

```bash
python verify_preview_model.py /path/to/Qwen2.5-0.5B-Instruct --serve --bge /path/to/bge-small-zh-v1.5
```

另一个终端设置 OLLAMA_LOCAL_PORT 为输出端口，并在启动工作台前执行以下设置。管理员在项目管理里探测并登记两个别名，创建助手时选「自动选择」。只登记一个时仍需满足对应质量门槛。未配置任何模型时可使用默认规则流程。

```bash
export MODEL_ROUTES='{"semantic":[{"protocol":"ollama","model":"bge-small-zh-v1.5"}],"planner":[{"protocol":"ollama","model":"Qwen2.5-0.5B-Instruct"}]}'
export INFERENCE_TIMEOUT_SECONDS=60
python run_project.py
```

## V10 并发实测

[测试脚本](verify_project_load.py) · [本机原始数据](experiments/preview10/load.json)

使用真实回环 HTTP、Qwen 和 BGE、本机 PostgreSQL 与 Redis、单独的渲染进程。测试使用同一项目同一员工，临时将上限设为 7 点。两次预热按长短分别命中 planner 和 semantic，消耗 4 点。6 个并发客户端发送 12 个不同请求号的短句，3 次成功、9 次因余额不足被拒绝。总计 7 点。成功组耗时中位数 899 ms，拒绝组 153 ms。两次预热与三次成功申请均入队，Worker 启动至五单完成共 10.7 秒，每单一次交付。该测试只验证小规模额度竞争与交付，不代表持续吞吐量或线上服务等级。

完成下方安装，配置 PREVIEW_LABS、PREVIEW_IMAGE 和全新可销毁的 PREVIEW_PG、PREVIEW_REDIS 后运行。仅使用测试数据库，测试会保留记录。

```bash
PREVIEW_TEST_DATABASE=disposable python verify_project_load.py /path/to/Qwen2.5-0.5B-Instruct /path/to/bge-small-zh-v1.5
```

## V9 模型评测与交付反馈

## 从交付到反馈

按[本机体验](#本机体验)启动。进入挂钟上新项目，提交需求、核对方案并送审，审批人同意后从「我的短片」查看交付。员工可以确认可用，或选择脚本、引用、图片、视频中的一类并说明问题。管理员在同一项目的「项目管理 → 交付反馈」记录处理措施，员工重新打开短片即可看见结果。

[查看工作台](experiments/preview9/feedback.png)。每条交付允许本人评价一次，记录处理结果不会覆盖原片，也不会自动更新模型。处置记录限本项目，管理员每次显示最早 50 条待处理事项。当前版本不支持员工修改评价或对已处理事项再次追问。业务配置变更会更新版本摘要，升级前请备份原配置和库，旧版成片链接与模板不会自动迁移。

## 对照实验

| 用途识别策略 | 正例选对 / 60 | 负例暂停 / 40 | 总计 / 100 | 模型调用 | 计入的输入 token |
|---|---:|---:|---:|---:|---:|
| V8 规则基线 | 32 | 39 | 71 | 0 | 0 |
| V8 规则 + Qwen | 53 | 26 | 79 | 41 | 3244 |
| V9 规则 | 32 | 40 | 72 | 0 | 0 |
| V9 规则 + Qwen | 52 | 40 | 92 | 27 | 2221 |
| V9 规则 + BGE | 56 | 40 | 96 | 27 | 2118 |

[100 道开发题逐题结果](experiments/preview9/development.tsv) · [20 道追加题首次结果](experiments/preview9/first.tsv) · [修正后重测](experiments/preview9/retest.tsv) · [指标与成本假设](experiments/preview9/metrics.json)

题目是人工编写的模拟需求，只考查模板选择或追问。正例必须选对指定模板，负例应返回 clarify。模型超时或服务失败会中止测试。V8 对照关闭本次新增的用途线索、限制事项和暂停规则。V9 先检查配置，再由规则匹配，只有用途未命中且存在业务线索时才调用模型。Qwen 按候选用途计算需求文本的条件对数概率，BGE 比较需求与用途标题的余弦相似度，两者均提供追问选项。项目默认仍走离线规则。

追加题首次测试中，规则、Qwen 和 BGE 分别答对 9、15 和 14 道。三种策略均漏掉了暂停、咖啡因含量、保修年限，因为显式模板词先命中。将停止条件前置后，这三题已转为回归用例。两批题都不代表生产准确率。报告假设每百万输入 token 为 1 元，仅为计算示例。不同模型的分词和评分机制不同，未测算本机电费、显存或付费 API 账单。

### 复现评测

在仓库根目录完成下方安装后执行。仅测规则可直接运行 python project_benchmark.py。模型版另需本地权重和分词器，沿用下方 V8 环境。

```bash
export BENCH_INPUT_CNY=1
python project_benchmark.py /path/to/Qwen2.5-0.5B-Instruct > q.json
python project_benchmark.py /path/to/bge-small-zh-v1.5 --encoder > b.json
python project_benchmark.py /path/to/Qwen2.5-0.5B-Instruct --first-pass > q-first.json
python project_benchmark.py /path/to/bge-small-zh-v1.5 --encoder --first-pass > b-first.json
python project_report.py q.json b.json q-first.json b-first.json results
```

前三个业务配置以外的自定义项目不在题库。未设置 BENCH_INPUT_CNY 时成本返回空值。CI 运行规则回归和服务契约测试，不下载模型。

## 候选稿服务

在本机隔离的 ComfyUI 0.3.76 环境中，将视觉仓库作为自定义节点目录安装，目录名使用 retouchlab，并在其中准备 adapter.safetensors。源码用户可在视觉仓库的干净副本中用 python adapter.py 和合成样本生成。启动 ComfyUI 并仅监听本机，例如端口 18379。给工作台进程设置 PREVIEW_COMFY_PORT=18379，再启动 python run_project.py。不开启服务时仍可正常交付。

- 员工在已经交付的短片上展开「制作候选稿」。color 使用 PortfolioColorAdapter 输出 RGB 调色对照图，export 用 LoadVideo 和 SaveVideo 重新封装现有 MP4。两条路径已实测。候选稿独立保存，取回时再次核对权限和文件摘要。图片只校验格式和尺寸，实际颜色仍需人工核对。
- generate 仅提供适配接口，未实测视频生成模型。需要项目 media 明确加入 generate，并设置 PREVIEW_VIDEO_GRAPH 指向管理员审核过的 ComfyUI API JSON。节点 1 为 LoadImage，image 填 `$image`，提示节点的输入值使用 `$script`，节点 9 为 SaveVideo。服务端只传入已核对的图片和脚本。当前接受 720×1280、15 秒、360 帧、单路 H.264 MP4，并对三段中点抽帧检查。服务最长轮询约 110 秒。超时不保证外部任务取消，重试前请先查看服务历史。
- 本地服务保留独立输入、输出和历史。撤销项目权限不会删除服务端副本，也无法收回已下载文件。演示只使用自制或获准公开的样本。数据库中的视频和调色对照适合小规模演示。
- 在已配置 PREVIEW_LABS 和 PREVIEW_IMAGE 的测试环境执行 `PREVIEW_COMFY_TEST=1 PREVIEW_COMFY_PORT=18379 python -m unittest test_project_center`，需要可写的独立测试服务。反馈、审批和取回候选稿均通过原有具名身份核验。

## V8 交付与模型验证

## 在本地复现一次交付

先按[本机体验](#本机体验)启动。使用独立窗口分别登录管理员、员工和审批人，三个身份都选第一部门的「挂钟上新」。

1. 管理员在「项目管理」新建助手，拖动或点上下移，把清晰度放在检索前，选择「淡入淡出」，核对影响后保存。
2. 员工选择新助手，输入「制作挂钟上新短片」，同时核对脚本、原图、引用和质检后送审。审批人同意后，员工从「我的短片」下载 15 秒无声 MP4。仍是三张静态图文画面，转场由本地 FFmpeg 处理。初版多重淡入淡出曾使三段全黑，帧数和时长检查未能发现。现将每个滤镜限制在对应帧区间，并解码每段中点，亮度跨度低于 30 时停止交付。抽检无法覆盖每一帧。
3. 管理员重新打开「项目管理」。[实测截图](experiments/preview8/manager.png)中的一条交付来自浏览器联调。工时与成本按输入假设计算。截图用原流程 30 分钟、现流程人工操作 6 分钟、时薪 60 元演示，1 条约省 0.4 工时，折合 24 元。未计模型和设备成本，不能据此推断企业真实收益。

## 工作流与指标口径

- 管理员能调整清晰度、图片比对和资料检索的顺序，三个节点必须各出现一次。清晰度低于项目配置 min_focus 立即转返工。模型建议可强制走人工审批，点数线始终生效。仅审稿助手无法执行。节点限定在已注册能力内，不支持自由脚本或任意工作流图。
- 图像等比缩至最长边不超过 512 像素，计算灰度拉普拉斯方差。原运动模糊挂钟照片 24.32、自制示意图 993.06、咖啡照片 1058.31。示例线 45 只针对这次演示。低纹理图可能误报，强噪声也可能掩盖模糊。仍需本人核图。
- GET /projects/catalog/outcomes 仅供本项目管理员读取。统计历次版本已保存方案，未形成方案的请求不计入。已有结果包括交付、质检返工、人工驳回和当前失败。交付率与返工率以这些结果为分母，返工率含驳回。待确认、审批和执行中的方案不进分母。重试成功后按最新状态计一次，重试数为多次执行的任务数。耗时是成功制作的中位数，不含审批等待。模拟点数和模型用量分列。
- 保存助手会更新项目版本。本次示例配置新增 topic 和 min_focus，原配置摘要对应的旧任务与自定义模板不会自动切换到新版。常驻部署请保留原配置和数据库，先在独立环境复核模板再切换。

## 本地模型与检索实验

默认无需模型。可选实验需具备 Qwen2.5-0.5B-Instruct 和 BAAI/bge-small-zh-v1.5 的本地 safetensors、配置及分词文件。完成下方安装并导出 PREVIEW_LABS、PREVIEW_IMAGE 后运行。整包用户可把 PREVIEW_LABS 指向四个仓库的父目录。

```bash
python -m pip install torch==2.8.0 transformers==4.57.6 safetensors
export PREVIEW_BGE=/path/to/bge-small-zh-v1.5
PREVIEW_TRANSPORT=mcp python verify_project_models.py /path/to/Qwen2.5-0.5B-Instruct
```

[两条开发样例记录](experiments/preview8/models.json)包含模型调用、引用原句、融合排名、重排名次及审批结果。测试程序在回环地址模拟首选服务返回 429，后备处理器用真实 Qwen 计算候选用途的条件概率，模型不直接编写文案。第一次使用通用「短片」提示时两题都选了培训，第二题误判。改为从项目 topic 读取商品主题后两题均匹配预期。两题均已用于开发，无法推断泛化能力。输入 token 数来自各候选评分之和，没有实际计费。

检索使用专项仓库的 Index，在已授权范围内以 BM25 与向量召回，按词项覆盖、向量相似度和完整匹配重排。默认用离线字词向量，设置 PREVIEW_BGE 后使用本地 BGE。最终仍需词项命中、数字一致、来源与原句摘要核验。重排使用启发式打分，未接入交叉编码器。CI 只跑离线路径，不下载模型。

## V7 项目隔离与部署

## 用一张图验证两个部门

按下方[本机体验](#本机体验)启动。在不同浏览器窗口使用终端打印的临时连接码。每个窗口只登录一个身份，切换项目前先保存需要保留的文案。

1. 第一部门员工选「挂钟上新」，输入「制作挂钟上新短片」，核对脚本、配图、引用和质检后确认。任务需 4 个模拟点，达到 3 点审批线，停在待审批。
2. 第一部门审批人选同一项目，打开「待我审批」。同意后系统排队制作，员工从「我的短片」下载。驳回后原单停止，可修改需求另提。咖啡项目的默认示例低于 10 点审批线，可直接制作。
3. 第二部门员工提交「制作挂钟陈列培训短片」，由第二部门审批人处理。两份方案应分别引用「时光手册 v1」和「晨间手册 v1」。可在完成演示后用第一部门管理员撤回挂钟图片权限，再验证第一部门不能重新下载，第二部门仍能下载。已保存到设备的副本无法撤回。

## 配置与权限

- 业务方在[项目配置](business/projects)维护品牌、授权成员、审批人、素材摘要、文档和阈值。新增项目须使用全局唯一标识。咖啡照片来自 [scikit-image v0.22.0](https://github.com/scikit-image/scikit-image/tree/v0.22.0/skimage/data)，coffee.png 为 Rachel Michetti 的 CC0 作品。两个挂钟项目使用同一张[自制示意图](business/samples/clock.png)作基准与候选。质检比较图像变化，无法证明原图清晰或适合投放。
- 管理员进入「项目管理」，选择用途、资料、模型、仅审稿或允许制作，以及全部审批或按点数分流。页面展示随条件变化的固定流程，不支持任意连线。发布会使本项目旧版任务失效。员工仍可选择默认助手，单个助手的限制不能替代员工权限。
- GET /projects/catalog/spaces 列出当前身份可选项目。后续请求携带 X-Project，省略时沿用咖啡项目并检查部门权限。GET /projects/catalog/info 和 PUT /projects/catalog/assistant 通过 expected 校验版本。GET /projects/assets/list 列出资料、图片和成片。撤权入口针对项目图片，暂不支持上传和管理任意文件。
- 模型只能从受信的 MODEL_ROUTES 中选取。管理员探测并登记后可绑定助手。用量以模型已返回的数据为准。V7 登记测试使用模拟响应。V8 本地权重实验见上文，未验证在线模型和真实账单。

## 独立进程与故障复现

本机启动器默认使用 SQLite 与后台线程。常驻部署按下文配置 API 与独立进程，双方同时设置 PREVIEW_PROJECTS 为 business/projects 的绝对路径，PREVIEW_PG 为专用 PostgreSQL 连接串，PREVIEW_REDIS 为 Redis 地址。首次启动需要建 schema 权限。两端使用相同的模型路由与素材。已有 SQLite 数据不会自动迁入。

短片队列、审批、视频和交付记录按部门与项目隔离。Redis 只发送唤醒通知，Worker 定期检查数据库。视频存入数据库适用于短片演示，尚未验证高并发或大文件负载。主平台其他业务仍使用原存储。

在已配置 PREVIEW_LABS 和 PREVIEW_IMAGE 的环境运行 `python -m unittest test_project_center test_preview_project`。如需验证丢失通知后的恢复，另备全新、可销毁的 PostgreSQL 和 Redis 实例，设置上述连接串，运行 `PREVIEW_TEST_DATABASE=disposable python verify_project_worker.py`。脚本会清除测试通知并保留数据库记录。参见[持续集成配置](.github/workflows/project.yml)。

## V6 咖啡示例与兼容接口

## 员工操作

在「员工办理」输入「帮我做一条午后咖啡新品短片」或「请做个给新员工看的咖啡培训视频」，点「制作项目短片」。两种用途选择不同的资料、分镜和模拟点数。未填需求时使用新品示例。核对图片、质检、脚本和引用后确认。可以关闭页面，保持服务运行，重新连接后从「我的短片」查找任务、播放或保存。这里展示本部门本人当前配置下最近 20 条记录。

## 管理与版本

本地启动器会输出员工、审批人和管理员的临时连接码。正式部署请分配独立身份。管理员在「部门助手 → 短片模板」调整用途名称、识别词和点数。发布需确认影响范围，旧版本方案、排队任务与下载链接都会失效，已保存到本机的文件无法撤回。

管理员还可通过 GET /projects/config/current 读取配置。复制 templates 中的一项，设定新的英文标识、title、terms、query、sources、script、points，然后 PUT 到同一地址，提交 expected 与完整 templates，去掉只读 revision。来源仅限项目中已启用的文档。脚本为三条 [文档编号, 字段索引]，索引从零开始，文档按全角竖线切分。接口检查字段及范围，实际检索能否命中仍需试单。版本冲突需重新读取，覆盖前先核对变更。版本快照按项目和基础配置摘要保存，修改基础 JSON 后使用新的基础版本。

## 调用链与限制

- [编排](preview_planner.py)优先匹配规则；检测到多个用途、明确要求其他时长或已知的含糊句式时停止。未命中用途时可通过 PREVIEW_MODEL 指定模型别名，默认关闭。模型只能建议配置中的模板或要求澄清。查询、脚本字段、权限和执行工具都由服务端指定。
- [模型网关](model_gateway.py)复用 MODEL_ROUTES。示例值为 `{"planner":[{"protocol":"ollama","model":"local-a"},{"protocol":"chat","model":"local-b"}]}`，需另设 PREVIEW_MODEL=planner 并自行部署本机兼容端点。只有明确的 404 或 429 才切换，超时和不确定响应停止。GET /projects/tasks/usage 汇总本人该项目已返回用量的成功模型决策，含要求澄清的返回。不含未返回用量的失败请求。prices 以实际模型名映射到每百万输入、输出 token 的人民币单价数组。未配置价格单独计数，估算与交付模拟点数分开。
- [工具网关](preview_tools.py)支持 local 与 mcp。演示默认选 mcp。每次调用启动一次本地 stdio 会话，只注册该次已授权操作，参数由服务端锁定。审计记录包含开始、成功、失败或拒绝事件，未开放外部工具注册。三个专项仓库继续使用 V5 接口。
- POST /projects/{id}/queue 原子确认并入队。演示在本地线程运行消费者。常驻部署给 API 设置 PREVIEW_ASYNC=1，另起 python preview_project.py。两端使用相同的具名成员、文件目录、TASK_DB 绝对路径、策略和 PREVIEW_TRANSPORT=mcp。修改进程环境后需同步重启。默认队列由 SQLite 存储，执行前重新核对成员、项目和授权，成片提交前复核版本。失败 3 秒后自动再试一次，执行超出 150 秒可接管。达到上限可人工重试。页面关闭不影响领取，临时启动器退出会删除整个演示库。
- V6 支持一个已配置项目内的多个短片用途，未验证多机部署、真实计费或任意时长的开放生成。当前仍使用三张静态图文画面、同一张 CC0 照片和模拟资料。业务流程使用输入关键词和可选模型路由，不能证明图片获授权或业务内容真实。

### 路由实验

[四题基线](experiments/preview6/baseline.json)全部返回追问，命中 1 题。[标签校准](experiments/preview6/calibrated.json)全部判为培训，命中 2 题。[条件概率评分](experiments/preview6/conditional.json)在这四道开发题命中 3 题，另加八道命中 6 题。追加题中六道有明确用途，均选对；两道应追问的都误选新品。保留原始结果，已单独补充部分空泛表达的规则，但未对新题验证泛化。默认不让模型自行决定交付。

复现最终评分需 torch、transformers 4.57.6 和本地 Qwen2.5-0.5B-Instruct 权重。运行 `python verify_preview_model.py /path/to/model`。脚本在回环地址模拟首选模型返回 429，后备处理器以真实权重按类别计算输入句子的条件对数概率，测试时关闭针对空泛请求的前置过滤。该协议适配器用于分类评测，token 计数反映评分输入量，未实测线上服务或付费账单。CI 运行规则、协议、队列和权限测试，不下载权重。

## 本机体验

使用 Python 3.12、Git、curl、FFmpeg 和中文字体。Linux 可安装 fonts-noto-cjk，其他环境按需设置 PREVIEW_FONT 指向中文字库文件。在本仓库根目录执行。已下载包含四个仓库及 assets 的整包时跳过 fetch_project.sh 即可。

```bash
python -m pip install -r requirements-project.txt
bash fetch_project.sh ../preview-labs
export PREVIEW_LABS="$(cd ../preview-labs && pwd)"
export PREVIEW_IMAGE="$PREVIEW_LABS/assets/coffee.png"
python run_project.py
```

整包解压后从 enterprise-ai-agent 目录直接运行安装依赖和 python run_project.py 两步即可，程序默认读取同级目录。启动器使用临时数据库和随机员工连接码，关闭后清除任务。打开 http://127.0.0.1:8125 并输入本机终端显示的连接码。

1. 在员工办理页点击「制作项目短片」，空白输入自动带入已登记示例。也可以输入「请给午后咖啡制作一条十五秒视频」。
2. 同屏核对三行脚本、商品照片、两条引用、质检状态和模拟点数。点击「确认并制作预览」。
3. 播放或保存 15 秒竖屏 MP4，展开交付记录核对任务号、渲染耗时与文件摘要。

## 责任边界

| 组件 | 输入和输出 | 暂停条件 |
|---|---|---|
| [项目策略](business/preview_project.json)与 [Agent](preview_project.py) | 从现有具名认证取得员工与部门，以配置限定成员、素材摘要、需求句式、脚本字段、点数 | 无授权、配置变化或未确认 |
| [检索](https://github.com/llixinhao3-source/enterprise-rag-eval) | 按部门和项目过滤，再做字词向量和 BM25 融合，保留原文、出处和摘要 | 规定来源不全 |
| [质检](https://github.com/llixinhao3-source/jewelry-ai-retouch) | 比较基准与候选图，返回变化范围和两个文件摘要 | 检出变化则转返工 |
| [视频](https://github.com/llixinhao3-source/ai-video-studio) | Pillow 与 FFmpeg 生成三张各五秒的静态画面，复核单路静音视频和时长 | 素材变化、渲染异常、提交前撤权 |

默认基准图与候选图为同一文件，只验证无变化路径。真实对照需指定 PREVIEW_REFERENCE 并更新受信策略中的两份摘要。文件摘要只能核对内容。素材许可由管理员预先审核。短片使用配置取句，不调用付费模型，也未接通企业真实素材库。三点为模拟值，不进入企业费用账本。确认用于内部预览，不代表对外发布许可。

## 接口与恢复

常驻服务要在启动 api:app 前配置 PREVIEW_LABS、PREVIEW_IMAGE、WORKFLOW_MEMBERS、TASK_DB。可指定 PREVIEW_POLICY 和 PREVIEW_PYTHON。未启用时没有项目路由。接口使用现有 Bearer 认证。专项进程通过本机 JSON 标准输入输出隔离依赖，启动时仅传递运行所需的环境变量。

- POST /projects/plan 接受 text、token，同一员工同一请求号复用原单，改文案会拒绝。
- GET /projects/{id} 返回计划、事件和回执。POST /projects/{id}/confirm 将申请标记为已确认，POST /projects/{id}/execute 由请求进程同步执行。此处为 V5 兼容路径，V6 异步执行使用上面的 queue 接口。
- 失败后用相同任务号重试 execute。执行超过 150 秒可再次领取，旧尝试不能覆盖新记录。成片、回执与交付事件通过同一 SQLite 事务保存。重复确认或执行只返回已交付记录。执行可能重跑，交付记录只提交一次。
- GET /projects/{id}/file/image 或 /file/video 重新核权。管理员 POST /projects/access/revoke/project 撤销当前项目，拒绝后续执行和读取。演示库中没有恢复授权入口。已下载的本地副本不受影响。

## 验证

在配置好 PREVIEW_LABS 和 PREVIEW_IMAGE 后运行 python -m unittest -v test_preview_project。测试包含跨部门与跨成员访问、请求号冲突、缺资料、项目版本变化、返工、排队撤权、渲染返回后撤权、模拟超时接管、故障重试与重复交付。返工通过注入异常报告验证，超时通过构造过期记录验证。常规路径调用真实三个适配器。未做多机并发或企业生产验收。
