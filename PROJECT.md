# 企业短片联调 V6

## 员工操作

在「员工办理」输入「帮我做一条午后咖啡新品短片」或「请做个给新员工看的咖啡培训视频」，点「制作项目短片」。两种用途选择不同的资料、分镜和模拟点数。未填需求时使用新品示例。核对图片、质检、脚本和引用后确认。可以关闭页面，保持服务运行，重新连接后从「我的短片」查找任务、播放或保存。这里展示本部门本人当前配置下最近 20 条记录。

## 管理与版本

本地启动器会输出两种临时连接码，分别用于体验员工和管理员视角。正式部署请分配独立身份。管理员在「部门助手 → 短片模板」调整用途名称、识别词和点数。发布需确认影响范围，旧版本方案、排队任务与下载链接都会失效，已保存到本机的文件无法撤回。

管理员还可通过 GET /projects/config/current 读取配置。复制 templates 中的一项，设定新的英文标识、title、terms、query、sources、script、points，然后 PUT 到同一地址，提交 expected 与完整 templates，去掉只读 revision。来源仅限项目中已启用的文档。脚本为三条 [文档编号, 字段索引]，索引从零开始，文档按全角竖线切分。接口检查字段及范围，实际检索能否命中仍需试单。版本冲突需重新读取，覆盖前先核对变更。版本快照按项目和基础配置摘要保存，修改基础 JSON 后使用新的基础版本。

## 调用链与限制

- [编排](preview_planner.py)优先匹配规则；检测到多个用途、明确要求其他时长或已知的含糊句式时停止。未命中用途时可通过 PREVIEW_MODEL 指定模型别名，默认关闭。模型只能建议配置中的模板或要求澄清。查询、脚本字段、权限和执行工具都由服务端指定。
- [模型网关](model_gateway.py)复用 MODEL_ROUTES。示例值为 `{"planner":[{"protocol":"ollama","model":"local-a"},{"protocol":"chat","model":"local-b"}]}`，需另设 PREVIEW_MODEL=planner 并自行部署本机兼容端点。只有明确的 404 或 429 才切换，超时和不确定响应停止。GET /projects/tasks/usage 汇总本人该项目已返回用量的成功模型决策，含要求澄清的返回。不含未返回用量的失败请求。prices 以实际模型名映射到每百万输入、输出 token 的人民币单价数组。未配置价格单独计数，估算与交付模拟点数分开。
- [工具网关](preview_tools.py)支持 local 与 mcp。演示默认选 mcp。每次调用启动一次本地 stdio 会话，只注册该次已授权操作，参数由服务端锁定。审计记录包含开始、成功、失败或拒绝事件，未开放外部工具注册。三个专项仓库继续使用 V5 接口。
- POST /projects/{id}/queue 原子确认并入队。演示在本地线程运行消费者。常驻部署给 API 设置 PREVIEW_ASYNC=1，另起 python preview_project.py。两端使用相同的具名成员、文件目录、TASK_DB 绝对路径、策略和 PREVIEW_TRANSPORT=mcp。修改进程环境后需同步重启。队列由 SQLite 存储，执行前重新核对成员、项目和授权，成片提交前复核版本。失败 3 秒后自动再试一次，执行超出 150 秒可接管。达到上限可人工重试。页面关闭不影响领取，临时启动器退出会删除整个演示库。
- 支持一个已配置项目内的多个短片用途，未验证多机部署、真实计费或任意时长的开放生成。当前仍使用三张静态图文画面、同一张 CC0 照片和模拟资料。业务流程使用输入关键词和可选模型路由，不能证明图片获授权或业务内容真实。

### 路由实验

[四题基线](experiments/preview6/baseline.json)全部返回追问，命中 1 题。[标签校准](experiments/preview6/calibrated.json)全部判为培训，命中 2 题。[条件概率评分](experiments/preview6/conditional.json)在这四道开发题命中 3 题，另加八道命中 6 题。追加题中六道有明确用途，均选对；两道应追问的都误选新品。保留原始结果，已单独补充部分空泛表达的规则，但未对新题验证泛化。默认不让模型自行决定交付。

复现最终评分需 torch、transformers 4.57.6 和本地 Qwen2.5-0.5B-Instruct 权重。运行 `python verify_preview_model.py /path/to/model`。脚本在回环地址模拟首选模型返回 429，后备处理器以真实权重按类别计算输入句子的条件对数概率，测试时关闭针对空泛请求的前置过滤。该协议适配器用于分类评测，token 计数反映评分输入量，未实测线上服务或付费账单。CI 运行规则、协议、队列和权限测试，不下载权重。

## 本机体验

使用 Python 3.12、Git、curl、FFmpeg 和中文字体。Linux 可安装 fonts-noto-cjk，其他环境按需设置 PREVIEW_FONT 指向中文字库文件。在本仓库根目录执行。已下载包含四个仓库及 assets 的整包时跳过 fetch_project.sh 即可。

```bash
python -m pip install -r requirements.txt sqlite-vec==0.1.9 numpy Pillow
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
