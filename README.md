# 企业 AI 任务平台 · Enterprise AI Agent

[English](README.en.md) · [跨行业工作台与接管实验](PROJECT.md)

> 打印机卡纸，请报修；运单延误，请登记并另建工单。

员工一次确认两项申请。设备报修只需一人同意，运输异常需要两人会签。第一张单已完成时，第二张单仍然等待另一位审批人，登记和建单都还没有执行。

**[下载单文件演示](https://raw.githubusercontent.com/llixinhao3-source/enterprise-ai-agent/main/public-demo/index.html)** · [五分钟导览与验收](WALKTHROUGH.md) · [快速启动](#快速启动) · [版本与实验记录](HISTORY.md)

下载 HTML 后用浏览器打开。演示按真实接口在临时部门的运行记录回放，使用模拟数据，不需要密钥。自由输入和多人操作请运行本地服务。

![两项申请分别审批，报修已办结，运输异常等待第二票](experiments/platform/review.png)

## V22 · 漏掉一个冲突，代价有多大？

[下载单文件成本对照页](https://raw.githubusercontent.com/llixinhao3-source/enterprise-ai-agent/main/public-demo/review-cost.html) · [查看截图](experiments/preview22/cost.png) · [实验与复现](PROJECT.md)

用 1,436 对自制与公开语句训练中文 BGE。60 条新题里，微调后两层比只训练分类头少 9 次误报，但仍高于基础模型。另做 40 条数量专项测试，基础模型加规则多发现 5 条冲突。打开离线页，修改复核时长和漏报损失，点选任一方案查看它错在哪里。候选尚未上线。

## V21 · 纠错训练后，为什么暂缓发布？

基础模型漏掉 4 个冲突。新分类器全部提醒，但把常温食品也纳入了冷藏食品的核对范围。24 条自制测试中误报从 1 增至 3，发布检查拦住了候选版本。加入一条模拟员工纠错没有进一步改善结果。

[查看管理员判断依据](experiments/preview21/monitor.png) · [训练、灰度和回滚](PROJECT.md) · [逐条对照](experiments/preview21/candidate.json)

## V20 · 模型把冲突判成证据不足，员工怎么办？

手册要求冲泡前清洗器具，模型却没看出「不洗器具就可以冲泡」与原文冲突。员工可以[提交纠错](experiments/preview20/employee.png)，管理员[核对后纳入评测或训练](experiments/preview20/monitor.png)。撤回依据会阻止后续导出。

四人同时复核，单、双进程各跑三轮，均完成 12/12 次。新行业样本上，反向核验仍只答对 10/18，保留人工把关。[实测、失败样本与 Docker 部署](PROJECT.md)

## V15 · 培训手册改了，哪些短片还能用？

员工确认培训用途后，系统按操作手册制作短片。管理员修改操作手册时，先查看受影响的用途、任务和进度，再确认发布。旧培训短片停止在线下载，使用菜单和品牌手册的新品介绍仍可继续。

[查看影响预览](experiments/preview15/knowledge.png) · [追问看板](experiments/preview15/followup.png) · [复测记录](experiments/preview15/followups.json) · [本机复现](PROJECT.md)

**什么时候值得多问一句？** 用同一批模型输出比较三种策略。180 条样本含 114 条明确需求和 66 条应澄清的需求，包含开发样本。表中每组依次列出首次正确数、分错用途数、明确需求仍需追问数。

| 本地模型 | 直接采纳 | 仅线索冲突时追加追问 | 当前策略 | 每种策略的模型调用与模拟点数 |
| --- | --- | --- | --- | --- |
| BGE | 164 / 14 / 2 | 163 / 0 / 17 | 152 / 0 / 28 | 65 次，65 点 |
| Qwen | 167 / 11 / 2 | 166 / 0 / 14 | 161 / 0 / 19 | 65 次，195 点 |

三种策略对 66 条应澄清的需求都没有直接放行。仅拦截冲突时，BGE 和 Qwen 分别少追问 11 次和 5 次。新增的 20 条里分别少问 3 次和 1 次。样本有限，继续保留当前策略。[逐条输出](experiments/preview15/matrix.tsv) · [分组统计](experiments/preview15/strategies.json)

## V19 · 员工想补一句话，原文支持吗？

培训短片交付后，员工选择「冲泡前先清洗器具」，输入「冲泡前不需要清洗器具」。工作台提示两句可能冲突。改成「冲泡前需要清洗器具」后，模型判断原文支持。员工可同时查看配图与三个镜头，再决定是否提交修改意见。

[员工复核](experiments/preview19/employee.png) · [管理员看板](experiments/preview19/monitor.png) · [服务实测](experiments/preview19/serving.json) · [本机复现](PROJECT.md)

![员工在成片旁核对补充说法](experiments/preview19/employee.png)

- 本机推理进程复用 mDeBERTa 和 CLIP，并调用图像配准检查。四个请求同时进入一个服务进程，1 次完整返回，3 次提示繁忙。主动结束空闲推理进程后，新请求重新加载并完成。容量不足时需重试，系统不会把未检查的内容标成通过。
- Chrome 自动化对同一条成片复核两次，再提交一次引用修改意见。看板记录 2 次完整复核、1 单要求修改。此处使用模拟员工，不能据此推断真实业务收益。
- [新增 36 对跨行业语句](experiments/preview19/nli.json)中，量化 mDeBERTa 答对 26 对，漏掉 12 对矛盾中的 3 对。复核只提供建议，原有审批继续生效。

## V18 · 视频能播放，文案就能交付吗？

这条模拟培训片通过了 360 帧画面信号检查，但第二镜把咖啡写成挂钟，第三镜声称「无糖」。前者与画面主体不符，后者需要配方依据。另有一条清洗要求与原文相反，产品图中也有一处人为加入的缺损。

[下载离线复核报告](https://raw.githubusercontent.com/llixinhao3-source/enterprise-ai-agent/main/experiments/preview18/report.html) · [结构化记录](experiments/preview18/report.json) · [本机复现](PROJECT.md)

![交付复核报告，含逐镜核对和原图局部对照](experiments/preview18/overview.png)

| 检查 | 观察结果 | 使用边界 |
| --- | --- | --- |
| [自然语言推理](https://github.com/llixinhao3-source/enterprise-rag-eval/tree/23378f8e69e49241ba758e65945c743514c7a796) | 在相同的 12 条手写留出题上，BGE 分类头答对 4 条，量化 mDeBERTa 答对 11 条 | 后者仍混淆了差旅和餐费凭证 |
| [商品图配准](https://github.com/llixinhao3-source/jewelry-ai-retouch/tree/83273d14d8866c27d1797bf09fa28a1c8a665250) | 平移和小角度旋转后均能定位 14 × 14 像素黑块 | 同一张公开照片构造的 6 个案例，25° 旋转转人工 |
| [画面与文案](https://github.com/llixinhao3-source/ai-video-studio/tree/2cc81e8b2887b118130221c5757c5f1653312fce) | 两条测试片共 6 镜，主体一致、主体错配和文案待核各 2 镜 | 每镜采样 3 帧，只比较配置内的主体 |

这是本机按需执行的复核工具。模型输出不会更改审批、发布或知识库。原工作台的逐句引用、结构和逐帧检查继续生效。

## V17 · 一条短片交付前，核对三件事

一个培训短片可能引用了错误的操作步骤，配图可能少了指针，视频中间还可能闪过黑帧。员工仍按「提交需求、核对方案、获取预览」办理。管理员在同一条任务记录里检查引用、图像和镜头。

![管理员交付核验](experiments/preview17/acceptance.png)

| 检查 | 本次复现结果 | 仍需人工判断 |
| --- | --- | --- |
| [逐句证据](https://github.com/llixinhao3-source/enterprise-rag-eval/tree/6270b07d27fa2166c17cc38cb7d3d238dad0129b) | 3 句均能定位到授权原文。12 组开发语句中，6 组冲突全部提示，6 组相容说法未触发 | 资料权威性、条件与复杂否定 |
| [局部结构](https://github.com/llixinhao3-source/jewelry-ai-retouch/tree/80bccc0db7283f1b4afefe2b666820cd78f7942c) | 擦除指针 3 × 4 像素后，边缘仍保留 99.76%，局部检查定位到缺口 | 非对齐图片、刻字、材质与颜色 |
| [镜头返工](https://github.com/llixinhao3-source/ai-video-studio/tree/10760862056bc6e52abdd060fce3d1a370f1436a) | 检出第 133–136 帧的黑画面。用核准母片替换第二段，其余 240 帧解码像素一致 | 内容是否符合需求、镜头顺序和素材授权 |

截图来自合成业务流程的正常交付。缺口和黑帧来自另外两次人为注入缺陷的实验。局部替换在视频仓库的命令行执行，结果保留为审片副本。[任务记录](experiments/preview17/trace.json) · [本机复现与边界](PROJECT.md)

## V16 · 少问一次，值不值得？

一次浏览器联调中，模型判断员工要做新品短片，但两个候选得分接近。原策略会追问，试验组根据唯一一致的用途线索直接给出方案。员工确认制作后提交文案问题，系统随即停止本轮试验。员工的操作由脚本模拟。

[查看自动停止记录](experiments/preview16/trial.png) · [核算单次交付成本](experiments/preview16/value.png) · [如何复现](PROJECT.md)

**先记失败，再看修复。** 我们在 V15 的 180 条样本之外，先冻结 24 条新需求，覆盖零售、教学和仓库交接。首次运行时，Qwen 把没有资料支持的「会员积分兑换比例」当成了新品介绍。新增业务规则后，两个模型都拦截了 8 条应澄清需求。下表按首次正确、分错用途、明确需求仍需追问列出结果。

| 本地模型 | 首测，原策略 | 修复后回归，原策略 | 修复后回放，候选策略 |
| --- | --- | --- | --- |
| BGE | 19 / 0 / 5 | 19 / 0 / 5 | 20 / 0 / 4 |
| Qwen | 20 / 1 / 3 | 21 / 0 / 3 | 23 / 0 / 1 |

样本由项目作者编写。修复后复用同一批题，只能反映回归效果。候选策略默认关闭，尚未验证真实员工的交付率或净收益。[首测明细](experiments/preview16/before.tsv) · [回归明细](experiments/preview16/after.tsv) · [策略对照](experiments/preview16/results.json)

## V14 · 模型认错了受众，系统该怎么做？

员工输入「咖啡短片讲给新来的吧台同事看」。本地 BGE 选择了新品介绍，但“同事”和“吧台”指向员工培训。系统暂停制作，员工选定用途后才检索资料。管理员可以从新任务回看这次追问。

![员工选择新品介绍或门店冲泡培训](experiments/preview14/clarify.png)

[追问原因](experiments/preview14/gate.png) · [一单任务的时间线](experiments/preview14/trace.png) · [下载记录样例](experiments/preview14/trace.json) · [模板试跑](experiments/preview14/template.png) · [本地复现](PROJECT.md)

| 160 条离线样例 | 首次正确 | 分到错误用途 | 正例仍需澄清 |
| --- | ---: | ---: | ---: |
| 规则 + Qwen | 150 → 146 | 8 → 0 | 2 → 14 |
| 规则 + BGE | 148 → 140 | 10 → 0 | 2 → 20 |

箭头表示同一批模型输出在启用追问策略前后的变化。两条路径都拦住了 62 条负例。追问避免了样本中的错误分流，也让一些原本判对的请求多了一步。数据包含历史开发样本，尚未测量追问后的用户完成率。

[逐题分差与判定](experiments/preview14/matrix.tsv) · [评测看板](experiments/preview14/comparison.png) · [业务策略](business/project_confidence.json)

## V13 · 发布新流程时，正在审批的任务怎么办？

管理员把教学助手改为必须审批，先试跑脚本和审批条件，再发布 V1。教师提交方案后，管理员恢复 V0 的配置，系统将这次恢复记为 V2。原申请依然需要审批。同意后，员工能取回 V1 的成片。

[三分钟复现](PROJECT.md) · [查看试跑界面](experiments/preview13/trial.png) · [版本逻辑](project_versions.py) · [跨进程验证](verify_project_worker.py)

助手发布只影响新任务和未确认的方案。历史任务能否继续执行，还取决于当前身份、资料、素材授权和项目基础配置。V14 将已确认任务的保留机制扩展到模板发布。

### 模型能多解决多少需求？

![管理员按项目查看公开样例的分类结果、模型调用次数和误放数](experiments/preview13/benchmark.png)

[140 条逐题记录](experiments/preview13/matrix.tsv)覆盖咖啡零售、挂钟上新、陈列培训、钟表教学和仓库交接。纯规则正确 104 条，加 Qwen 后正确 130 条，加 BGE 后正确 133 条。两套组合各调用模型 34 次，58 条应拦截请求均拦截。样本包含开发集，新增教学与仓库样例全部由规则处理。

值得追查的是「咖啡短片讲给新来的吧台同事看」。BGE 将员工培训判为上新介绍。按项目筛选可以发现，BGE 组合的 7 个错误都来自咖啡项目。

## V12 · 同一个助手，按用途决定交付范围

运营希望新品介绍只出方案，员工培训经主管确认后再出片。管理员可在同一助手中为两种用途设置不同分支，预览执行路径，保存后再加载编辑。项目要求的审批始终保留。

[本机体验与指标口径](PROJECT.md) · [管理员看板截图](experiments/preview12/operations.png) · [逐题对照](business/project_routes.tsv)

「做个咖啡视频邀请老客户周末到店试试新口味」被旧路由误分到培训。加入按用途设置的质量门槛后，这条需求匹配到上新介绍。

| 本地 Qwen 与 BGE 对照 | 用途正确 | 应澄清或停止 | 模拟点数 |
| --- | ---: | ---: | ---: |
| [按长度优先](experiments/preview12/baseline.json) | 7/8 | 4/4 | 14 |
| [按用途和质量筛选](experiments/preview12/evaluation.json) | 8/8 | 4/4 | 16 |

同一批 12 条自编样例中，纠正一次误分，多用 2 点。该结果仅覆盖咖啡项目的两类用途。实际费用取决于供应商计价，本地实验没有账单。

## V11 · 同一张图，谁能直接制作，谁必须送审？

同一张自制挂钟图，老师用它教学生认时间，仓库用它提醒交班。两条流程都只消耗 2 个模拟点数。普通教学可以直接确认，公开课和仓库交接必须复核。员工在一个页面核对分镜、配图、引用和质检结果。

[教育配置](business/projects/time-class.json) · [仓储配置](business/projects/shift-brief.json) · [本机体验](PROJECT.md#本机体验) · [故障实验数据](experiments/preview11/recovery.json)

![交接培训的三段脚本、配图、手册引用和主管复核提示](experiments/preview11/review.png)

```mermaid
flowchart TD
  A[员工需求] --> B[项目授权与输入检查]
  C[行业配置] --> B
  C --> E[引用核验与审批规则]
  B --> D[意图匹配与模型路由]
  D --> R[授权检索与图片质检]
  R --> E
  E --> F[员工核对方案]
  F -->|需复核| G[人工审批]
  F -->|可直接确认| H[(任务账本)]
  G -->|同意| H
  H --> I[独立 Worker]
  J[Redis 唤醒] -.-> I
  I --> K[渲染与交付记录]
  H --> L[管理员队列告警]
```

如果渲染刚完成，进程就退出呢？本机一次实验中，两个 Worker 在 Redis 唤醒列表为空时完成 12 个排队任务。另一个中断任务在进程退出后约 150 秒恢复。13 单各写入一次交付记录，中断单实际渲染了两次。详见[实验条件和局限](PROJECT.md#故障接管实验)。

## 跨项目联调 V10 · 制作候选稿、控制推理额度、复查交付

[在线体验短片工作台（HTMLPreview）](https://htmlpreview.github.io/?https://github.com/llixinhao3-source/enterprise-ai-agent/blob/main/public-demo/studio.html) · [下载单文件](https://raw.githubusercontent.com/llixinhao3-source/enterprise-ai-agent/main/public-demo/studio.html) · [本机复现](PROJECT.md)

试着把「制作挂钟上新短片」改成「先暂停」或要求标注保修年限。演示页用模拟账号切换审批视角，播放预先制作的样片。真实服务可用自训的小型模型生成动态背景，保留商品原图和审核后的文案。

[自动路由与并发实测](experiments/preview10/load.json) · [反馈复查记录](experiments/preview10/history.png) · [训练代码](train_background.py)

## 跨项目联调 V9 · 识别需求、核对候选稿、跟进反馈

员工一句「咖啡新员工培训视频先暂停」，原来会命中培训模板。现在先检查停止条件，再判断用途。交付后，员工可以指出文案、图片、引用或视频问题，管理员处理后，原提交人能看到结果。

[体验与复现](PROJECT.md) · [工作台截图](experiments/preview9/feedback.png) · [逐题结果](experiments/preview9/development.tsv) · [首次追加测试](experiments/preview9/first.tsv)

100 道模拟开发题上，规则、规则结合 Qwen、规则结合 BGE 分别答对 72、92、96 道。另加 20 道题首次测试分别答对 9、15、14 道。保留错误样本和回归记录。ComfyUI 已验证调色对照和视频重新封装，图生视频仅完成接口适配。

## 跨项目联调 V8 · 从原图质检到交付复盘

同一张模糊照片既当基准又当候选，图片比对会放行。管理员现在可以把清晰度检查拖到检索前，让低于项目阈值的素材先返工。遇到模型判断的用途，还能单独要求人工审批。

[三步体验与指标定义](PROJECT.md) · [工作台截图](experiments/preview8/manager.png) · [Qwen 与 BGE 联调记录](experiments/preview8/models.json) · [复现实验](verify_project_models.py)

两条开发样例使用本地模型、授权资料和测试审批账号生成了无声短片。首次测试曾将新品介绍误判成培训，调整项目主题后两题均符合预期。看板按交付记录统计，工时与人工成本由用户输入假设估算。

## 跨项目联调 V7 · 同一张图，两个部门各自审批

门店用挂钟示意图做上新短片，培训部用同一张图讲陈列要求。员工在一页核对脚本、图片、引用和质检。项目决定引用哪份手册、何时需要谁审批。门店撤回图片权限后，培训部仍可取回自己的成片。

[本机体验](PROJECT.md) · [项目配置](business/projects) · [跨部门测试](test_project_center.py) · [独立 Worker 恢复测试](verify_project_worker.py)

本机演示默认使用 SQLite。独立进程可用 PostgreSQL 保存任务，Redis 负责唤醒。顶部单文件回放仅覆盖双申请演示。

## 跨项目联调 V6 · 门店培训与新品介绍

同一张商品照片，员工输入「给新员工做咖啡培训视频」，引用操作手册和检查表。改成「咖啡新品短片」，则引用菜单和品牌手册。确认后可关闭页面，从「我的短片」取回成片。管理员可以发布模板，工具调用通过受限的本地 MCP 会话执行。

[本机体验与部署](PROJECT.md) · [配置与用途](business/preview_project.json) · [模型误判记录](experiments/preview6/conditional.json) · [自动化验证](test_preview_project.py)

## 跨项目联调 V5 · 从员工需求到短片预览

[启动与验收](PROJECT.md) · [项目业务配置](business/preview_project.json) · [接口与执行记录](preview_project.py)

员工提交「为午后咖啡制作15秒新品短片」。工作台同屏展示检索原文、配图、变化检查和分镜脚本。确认后生成可下载的无声 MP4。撤权会阻止执行、提交或再次下载。需要启动本地服务，顶部单文件演示仍用于双申请回放。

## V12.0 · 五分钟体验

打开演示，沿主按钮依次走完五个视角。也可以从顶部直接进入管理概览、技术架构或行业案例。查看详细记录后点击「返回演示」，继续刚才的步骤。

| 时间 | 视角 | 值得验证的问题 |
| --- | --- | --- |
| 0:00–0:45 | 员工申请 | 一句话能否拆成两张申请，只确认一次？ |
| 0:45–1:45 | 独立审批 | 运输单只有一票时，报修能否先完成？ |
| 1:45–2:45 | [管理概览](experiments/platform/management.png) | 只计算已解决的申请，估算净收益会变化多少？ |
| 2:45–4:00 | [技术架构](experiments/platform/trace.png) | 哪些节点参与这次执行，何时才需要模型和 MCP？ |
| 4:00–5:00 | [行业案例](experiments/platform/cases.png) | 制造、电商和行政可以共用哪些工具，哪些操作必须停下？ |

首页两张申请、模拟部门月报、独立告警样本和行业测试分别取自不同实验。技术页可下载四阶段记录。管理概览可进入月报和任务诊断。[查看演示脚本与数据来源](WALKTHROUGH.md) · [手机宽度预览](experiments/platform/walkthrough-mobile.png)

## 三个视角看同一笔业务

| 使用者 | 可以做什么 | 代码与证据 |
| --- | --- | --- |
| 员工 | 用一句话发起多项申请，补充原因，跟踪最近任务 | [员工入口](employee.py) · [追问恢复](RECOVERY.md) |
| 部门负责人 | 设置审批人数，核对工具权限、预算和节省工时 | [交付检查](handover.py) · [成本与效果](platform/web/Operations.vue) |
| 开发者 | 将已验证的工作流注册为部门助手，接入模型与工具，回放执行过程 | [助手目录](agent_catalog.py) · [逐步记录](experiments/platform/results.json) |

## 系统架构

```mermaid
flowchart TD
  A[员工工作台] --> B[多项预览与一次确认]
  B --> C[按业务分单]
  D[部门助手目录] --> E[已发布工作流版本]
  E --> F[规则与权限复核]
  C --> F
  G[REST / MCP 任务入口] --> H[检索与规划]
  H --> F
  F -->|资料不全| I[暂停或向提交人追问]
  I -->|补充后重检| F
  F -->|条件满足| J[独立审批与会签]
  J -->|通过| K[工具网关与事务执行]
  K --> L[执行记录与运营分析]
  M[场景制度与工具配置] -.-> F
  M -.-> H
```

七个场景覆盖报修、复盘、培训、运输、巡检、售后和采购。业务人员定义规则与验收样例，开发者维护工具实现、授权边界和执行机制。[跨行业接入](INDUSTRIES.md) · [业务模板](business/industries.json) · [技术边界](WALKTHROUGH.md#适用范围)

## V11.9 · 只看员工确认解决的申请，AI 还能回本吗？

打开「审批与成本 → 部门 AI 业务价值」，选择运营部。模拟数据中，按全部 60 笔配对工时估算，净收益为 480 元。切到「确认已解决」后，只计 54 笔，仍扣除整月 240 元投入，估算净收益降到 **408 元**。这是工时折价，未验证真实现金节省。

继续查看 45 笔投递中有多少需要人工介入，对照模型费用与反馈样本数，或切到售后部和培训部，检查负收益与缺失定价。[计算与验证](IMPACT.md) · [示例月报](experiments/impact/report.txt) · [桌面预览](experiments/impact/desktop.png) · [手机预览](experiments/impact/mobile.png)

## V11.8 · 为什么工单完成了，会议室还没订上？

在「审批与成本 → 一句话办事 · 业务配置中心 → 任务诊断」打开 **#2**，查看日历冲突。再回放 **#1**，看超时如何通过重试恢复。**#3** 展示模型预审费用和仍待完成的会签。

管理员可以通过单号或 Trace ID 查找申请，核对审批等待、工具耗时、投递结果和处理建议。[诊断与计量说明](DIAGNOSTICS.md) · [桌面预览](experiments/diagnostics/desktop.png) · [窄屏预览](experiments/diagnostics/mobile.png)

## V11.7 · 工单已完成，日历超时怎么办？

员工无需再次申请。管理员可按连接器开启自动入队，临时故障退避重试，时段冲突直接停止，权限变化暂停复核。独立 Worker 按优先级投递，Redis 队列丢失后可从部门数据库恢复。

打开「审批与成本 → 一句话办事 · 业务配置中心 → 外部系统连接器」，查看加急、中断、连续失败和人工恢复四段实测回放。[部署与恢复边界](SCHEDULER.md) · [桌面预览](experiments/scheduler/desktop.png) · [手机预览](experiments/scheduler/mobile.png) · [实验结果](experiments/scheduler/results.json)

## V11.6 · 审批通过，会议室就一定订到了吗？

工单已完成，日历仍可能超时或遇到冲突。管理员可以只重试投递，员工能核对处理状态。打开单文件演示的「审批与成本 → 一句话办事 · 业务配置中心 → 外部系统连接器」，查看同一张单从首次超时到重试成功的记录。

九种适配中，SQLite 与本地 MCP 实际调用，日历、消息平台、ERP、CRM 和 ComfyUI 使用本地模拟或合成数据。[验证范围](CONNECTORS.md) · [界面](experiments/connectors/desktop.png) · [逐次回执](experiments/connectors/receipts.json)

## V11.5 · 查钥匙不再开预约单

“会议室钥匙在哪里？”先查部门手册并显示出处。“会议室投影仪坏了”打开报修草稿。“帮我预约会议室并通知参会人员”分别预览预约和通知，一次确认，分单审批。通知只保存草稿，不会外发。

打开单文件演示的「审批与成本 → 一句话办事」，试六条办公需求。上月使用率可核对分子和分母，撤回需要本人选定待审批单。[体验与部署](INTENT_DESK.md) · [查询预览](experiments/desk115/mobile.png) · [两份草稿](experiments/desk115/desktop.png) · [业务配置](business/intent_desk.json)

## V11.4 · 提到望远镜，是要观测还是报修？

管理员可配置业务别名、术语、典型问法和排除词。员工遇到规则未识别的请求，可以选择让本地向量模型筛选，再由大模型核对。确认前不建单。

在 12 道追加题中，组合方案判断正确 11 道，调用生成模型 2 次。查询会议室钥匙被误推为预约。打开单文件演示的「工程验证 → 业务识别评测」可逐题对照四种方法。[评测方法和边界](SEMANTIC.md) · [界面](experiments/semantic114/desktop.png) · [实测数据](experiments/semantic114/results.json)

## V11.3 · 员工已经说了月日，还要重填整张表吗？

输入“帮我申请10月12日使用光学望远镜两个小时”，草稿保留月日、设备和时长，只追问年份。员工可以修改字段、核对当前制度，再确认提交。管理员发布的新表单直接进入可办业务列表。

在「审批与成本」展开「一句话办事」。默认在浏览器按配置提取，语义推荐需单独启用。[桌面预览](experiments/intake113/desktop.png) · [窄屏预览](experiments/intake113/mobile.png) · [配置与实测](STUDIO.md#一句话办事) · [模型漏识别样例](experiments/intake113/qwen.json)

## V11.2 · 换个行业，谁来改申请流程？

以天文台观测申请为例，部门管理员配置设备、日期和时长，指定提交人、双人会签与工单工具。高风险申请若只配一位审批人，发布前就会被拦住。旧申请保留提交时的制度和工具。

在单文件演示的「审批与成本」中展开「业务配置中心」，可试配、模拟发布和回滚。多人审批与持久化需启动具名服务。[操作及验证边界](STUDIO.md) · [界面预览](experiments/studio/desktop.png) · [业务样例](business/studio_example.json) · [接口测试](test_studio.py)

## V11.1 · 规则、模型和审批人各自决定什么？

前台说“电脑蓝屏请报修并清空数据”。系统只拟报修单，第一票后仍等待另一位审批人。复杂请求由本地模型核对动作，模型有疑问时转人工复核。

在「工程验证」切换开发题、追加验证和模型单测。28 道开发题中，动作正确数从 24 提升到 25。追加验证为 10/14，仍有 4 道复杂请求被误拦，协同路径默认关闭。[实测与启用方式](COORDINATION.md) · [业务配置](business/coordination.json)

## V11.0 · 申请里说“不用开工单”，登记还要不要办？

保留登记，只排除工单。遇到错字或双重否定，先请员工确认。试用开关默认关闭，业务用语与附加动作依据由[独立配置](business/intent_evidence.json)维护。

32 道新模拟题中，原流程在 20 道应办题里生成 9 份正确草案，规则路径生成 20 份。两者均未误送其余 12 题。另测 64 道已有挑战题，首次符合 56 道，其余 8 道在模拟员工确认后通过。新路径没有调用规划模型，结果仅适用于本次题集。

[查看逐题对照、压力测试和启用方式](INTENT_EVIDENCE.md) · [新题原始记录](experiments/intent11/before.json) · [手机视图](experiments/intent11/mobile.png)

## V10.9 · 没有误送审批，就能上线吗？

两款本地模型跑同一套 32 道业务题，各测两轮。两款都正确暂缓了全部 12 道负例，但每轮 20 道应办理题中，Qwen2.5 3B 只生成了 7 份正确草案，Qwen2.5-VL 3B 只生成了 6 份。两者都未通过试点门槛，保留原有路由。

打开离线演示的「工程验证」，按场景查看误拦、误送、响应时间和示例费用。第 2 题展示了一个多余动作如何让整张单被拦下。[选型报告与复现步骤](MODEL_SELECTION.md) · [逐题记录](experiments/selection/raw.json)

## V10.8 · 同一笔申请，为什么选这个模型？

常规登记可以比较价格，涉及索赔时仍使用指定的复杂路由。即便估价只有 0.0036 元，部门余额不足以预留 0.05 元时，系统也会暂停调用。

在离线演示的「工程验证」中切换六个模拟案例，或在管理员的「模型资源中心」试算本部门策略。自动择价默认关闭。[查看配置、测试与适用边界](MODEL_DISPATCH.md)

## V10.7 · 这笔 AI 投入值得继续吗？

在「审批与成本」切换三个模拟部门，调整工时单价和返工投入，比较两个月的使用率、办结率、转人工核实率和净收益。可下载管理月报。计价不完整时保留已知费用，暂停收益估算。

[计算口径与权限](IMPACT.md) · [示例月报](experiments/impact/report.txt) · [界面预览](experiments/impact/desktop.png)

## V10.6 · 一条漏办反馈如何改变部门词典？

打开「工程验证」，从员工标记漏办开始，查看回归检查、独立复核、发布和回滚。V10.5 暂停的 5 条口语题中，4 条经模拟确认后进入待审批，运输异常仍暂停。已知错题用于回归，不作为新样本准确率。

[业务操作与验证边界](LEARNING.md) · [五条实测回执](experiments/learning/cases.json) · [界面预览](experiments/learning/desktop.png)

## V10.5 · 这句话，还要办理吗？

在「工程验证」看员工如何确认双重否定或取消错字申请。原 112 题有 14 条需额外确认。另测 14 条口语表达，调整后 9 条走完确认流程，5 条仍需重新说明。

[业务流程与验收边界](CONFIRMATION.md) · [逐题回执](experiments/confirmation/results.json) · [口语补充题](experiments/confirmation/paraphrases.json)

## V10.4 · 员工改口了，申请还会送审吗？

在「工程验证」打开第 16 题，查看「请报修，等等，作废」如何从待审批变为暂停。112 条合成申请中，误送审从 7 条降到 0 条，仍有 12 条错字或双重否定请求漏送审。选择「仍未达标」可逐题查看。

[指标与验证边界](CHALLENGE.md) · [冻结题集](experiments/challenge/cases.json) · [逐题结果](experiments/challenge/results.json)

## V10.3 · 采购申请只写了用途，系统该问什么？

在「工程验证」选择第 26 题，查看系统如何只追问金额。规则优先实验中，原题 16/16、新增题 12/12 符合预期，仅 1 题调用模型选步。结果限于这两组合成样本，未启用独立核对模型。

[决策过程与复测](CONFIRMATION-BASELINE.md) · [逐题记录](experiments/hybrid/results.json) · [回放预览](experiments/hybrid/desktop.png)

## V10.2 · 何时需要二次核对？

常规单步申请可直接进入人工审批，多步骤等申请需要额外核对。核对超时后保留暂停单。16 题实测全部返回回执，7 题符合预期，低于单模型的 11 题。按需核对仅供实验。在「工程验证」中选择第 7 题可查看报修和笔记为何一起暂停。

[调度规则与复测](SCHEDULING.md) · [逐题记录](experiments/scheduling/results.json) · [界面预览](experiments/scheduling/desktop.png)

## V10.1 · 第二个模型值得上线吗？

规划模型提出候选步骤，规则审计通过后，可选的独立核对模型只能暂停或放行到人工审批。本地 16 题中单模型答对 11 题，双模型组有 7 次请求失败，未取得有效的第二模型结论。保留单模型默认路径，双模型仅供实验。打开演示的「工程验证」可逐题查看结果。

[协作机制与部署预检](COLLABORATION.md) · [逐题结果](experiments/collaboration/results.json) · [失败复测](experiments/collaboration/smoke.json)

## 如何验证

- **分单与会签**。两单在一个事务内创建，之后独立审批。重复提交返回原编号，第一位审批人无法重复投票。[验收脚本](demo_platform.py)
- **语义分流**。固定题从 33/41 提升到 41/41。另写的 12 题中有两张正常单被误停，后续引入追问，保留首次结果。[对照实验](INTENT_SCOPE.md) · [追问后结果](experiments/recovery/challenge.json)
- **故障恢复**。本地工具失败时回滚同一事务内的写入，保留尝试记录。[事务测试](test_workflows.py) · [进程退出与恢复](verify_reliability.py)

## 同一套审批流程能接入哪些业务？

打开服务首页，展开「插件管理」查看或切换工具状态。`GET /tools` 列出工具和主场景，`GET /scenarios` 提供可追加步骤。

- **复用工具** · 培训归档和运营复盘都写入笔记，各自的复核关键词由 [场景配置](business/scenarios.json) 定义。
- **增加工具** · 运输异常使用[独立插件](business/logistics.py)和单独的数据表。提交「快递到了」会被拦截，提交「外箱破损」需人工批准后才落表。
- **扩展边界** · 在 [actions.py](business/actions.py) 显式导入可信模块，再配置场景，重启服务。插件与服务共享进程及数据库权限。暂停词只能覆盖已配置的否定表达。

## 一次请求如何完成

```mermaid
flowchart LR
  A[REST 或 MCP] --> B[检索场景制度]
  B --> C[规划工具调用]
  C --> D{复核}
  D -->|不满足条件| E[暂停并记录]
  D -->|通过| F{人工决定}
  F -->|批准| G[执行工具]
  F -->|退回| H[记录结果]
  G -->|成功| H
  G -->|失败| I[回滚并记录失败步骤]
  I -->|审批人手动重试 最多两次| G
```

| 变化发生在哪里 | 修改位置 | 保持不变的部分 |
| --- | --- | --- |
| 新部门复用已有动作 | [场景定义](business/scenarios.json) | 接口、审批与事务处理 |
| 需要新的执行动作 | [工具注册与数据表](business/actions.py) | 规划与复核进程的通信方式 |
| 调整通用复核机制 | [工作进程](worker.py) | REST、MCP 与任务记录格式 |

[调度器](service.py) 通过 JSON 在三个独立子进程之间传递计划。默认按场景绑定工具，复核检查请求是否命中至少一个配置词。设置 `LOCAL_MODEL` 后，复核员还会调用本机 Ollama 判断意图。更复杂的字段校验或外部系统接入需要编写相应代码。

## 快速启动

使用 Python 3.12。通用服务可以独立运行，无需下载模型或其他仓库。

```sh
git clone https://github.com/llixinhao3-source/enterprise-ai-agent.git
cd enterprise-ai-agent
python -m pip install -r requirements.txt
python -m unittest
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

打开 [任务审批台](http://127.0.0.1:8000) 选择场景并提交请求。先试预置样例，再移除必要信息，观察任务如何从待审变为暂停。[接口文档](http://127.0.0.1:8000/docs) 可查看请求格式。

## 接口与运行边界

- **REST**　[api.py](api.py) 提供场景列表、任务提交、查询与审批。状态包括 `pending`、`held`、`done`、`failed`、`rejected`。
- **MCP**　使用项目环境的 Python 运行 [bridge.py](bridge.py)，通过 stdio 提供 scenarios、submit 和 status。审批留在 REST 或 CLI。两个进程设置相同的 `TASK_DB` 绝对路径即可共享记录。[跨入口测试](test_handoff.py)
- **持久化**　SQLite 保存计划、结果和事件。同一任务重复审批会被拒绝，工具写入失败会回滚同一事务中的变更。外部服务需要单独处理重试和对账。[事务测试](test_runtime.py)
- **部署**　这是单机参考实现，默认演示模式不要求密钥。仅在本地使用模拟数据。行业案例与通用服务分开启动，各有自己的依赖和数据表。

### 本地角色演示

默认不设置角色变量，单人可以完成所有操作。要分角色测试，在启动服务前分别设置三个不同的非空 ASCII 密钥。可以在工作台顶部输入对应密钥，也可发送 `Authorization: Bearer <key>`。配置不完整时业务接口返回 503。页面重新加载后需要再次输入密钥。

| 环境变量 | 允许的写操作 |
| --- | --- |
| `WORKFLOW_SUBMITTER` | `POST /jobs` 提交任务，可带 `extra` 有序工具名数组 |
| `WORKFLOW_REVIEWER` | `POST /jobs/{job}/decision` 审批或退回，`POST /jobs/{job}/retry` 重试 |
| `WORKFLOW_ADMIN` | `PUT /tools/{name}` 传入布尔字段 `enabled` 持久化启停状态 |

上述旧版角色模式共享读取权限。按部门和成员区分时使用 [WORKFLOW_MEMBERS](OPERATIONS.md#成员模式与审批追溯)。仍未接入企业单点登录。MCP、CLI 和数据库属于受信任的本地入口，不能作为对外授权接口。MCP 仍提交单个主动作。分支仅应用于工作台及 REST 追加动作。插件须使用传入连接且不得自行提交事务，外部邮件、支付等副作用不受 SQLite 回滚保护。

### Docker 配方

```sh
docker build -t local-workbench .
docker run --rm -p 127.0.0.1:8000:8000 -v workbench-data:/data local-workbench
```

镜像覆盖通用 REST 服务和审批台。开发机未安装 Docker，构建与卷重启尚未验证。

## 选择一个案例

[业务案例目录](business/README.md) 包含行政、运营和电商示例，分别展示配置复用、人工审批和跨系统编排。建议先运行跨场景测试，再看行业扩展。
