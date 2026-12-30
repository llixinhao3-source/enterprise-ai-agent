# 本地运行与验证

先按照 [README](README.md#快速启动) 安装基础依赖。原有同步接口和工作台仍可独立运行。

## 运营看板

正常启动时，看板从当前工作台的数据库读取数据。演示时在未配置角色变量的独立终端运行 `python demo_dashboard.py`，打开 [模拟数据看板](http://127.0.0.1:18160/#dashboard)。演示仅绑定本机，用临时目录模拟任务状态、失败重试、Token 和账本，不连接真实业务系统。不要在演示中录入真实数据。

**统计范围**

| 指标 | 计算口径 |
| --- | --- |
| 新建与完成 | 以北京时间创建日筛选，含今天。完成数为这批任务中当前已完成的数量，不能用来反推每日实际执行量 |
| 待处理 | 所有日期的待审批、复核暂停和执行失败任务。按创建时间从早到晚排列。年龄从任务创建时算起，未扣除前序处理时间。尚未生成任务的队列项不计入 |
| 执行成功率 | 成功的工具执行尝试数除以全部尝试数。一次失败后重试成功计两次尝试、一次恢复。没有执行时显示空值 |
| 失败原因 | 最多列出五种失败记录，包含后来已成功的历史尝试。平均耗时只含工具执行 |
| 模型用量 | 所选任务记录中已保存的输入、输出和调用次数，缺失计数标注为不全。没有建单的推理可能不在该统计中 |
| 模型预算 | 当前自然月部门账本，含已估算和预留。独立于 7 天或 30 天筛选，可能包含任务创建前的调用 |
| 投入产出 | 节省工时 = 已完成任务数 × 每单净省分钟 ÷ 60。净收益 = 工时 × 小时成本 − 同期总投入。ROI = 净收益 ÷ 总投入。参数由使用者填写，浏览器本地计算，切换时段或身份会清空。仅供情景试算 |

**权限和刷新**

`GET /dashboard?days=7&status=pending&offset=0` 沿用 REST 角色认证。days 支持 1 至 90，status 选择 pending、held 或 failed，只影响待处理明细。每页最多 8 项。成员提交人按本人过滤，隐藏本看板的部门账本与试算区。审批人、管理员及共享角色按当前部门读取。旧版工作台原有部门汇总与预算读取权限不变。

打开看板、切换条件或点击刷新时重新读取。统计使用 SQLite 读事务，按任务汇总已存用量。尚未做大规模历史数据压测。运行 `python -m unittest -v test_dashboard` 验证北京时间跨日、旧单积压、空数据、分页、角色范围及重试口径。

## 成员模式与审批追溯

用临时目录运行本地演示。下面只在本机生成并显示临时角色密钥，不要分享或提交这些值。每个部门的每位成员使用一个稳定编号，同一人的多个角色必须挂在同一编号下。密钥用于选择当前角色，成员编号用于判断是否同一人。

```sh
export TASK_DB="$(mktemp -d)/tasks.db"
export WORKFLOW_MEMBERS="$(python -c 'import json,secrets; users={"alice":["submitter","reviewer"],"bob":["reviewer"],"cai":["reviewer"],"dana":["admin"]}; print(json.dumps({"demo.ops":{u:{r:secrets.token_hex(24) for r in roles} for u,roles in users.items()}}))')"
printf '%s\n' "$WORKFLOW_MEMBERS"
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

1. 在工作台输入 alice 的 submitter 密钥。提交「运输异常」示例。切换到 alice 的 reviewer 密钥，查看该单，确认没有表决按钮。
2. 使用 bob 的 reviewer 密钥同意，观察 1 / 2。此时工具尚未写入。同一个成员不能再次表决。换 cai 同意后只执行一次。若另一人退回，任务终止。
3. 使用 dana 的 admin 密钥打开「部门操作审计」，输入任务号查看处理过程。调整预算后清空任务号重新查询，可看到修改前后金额。

### 读取与写入范围

| 身份 | 数据范围 | 写入权限 |
| --- | --- | --- |
| 提交人 | 本人任务、批次、队列状态与会话记忆 | 发起请求，控制本人批次 |
| 审批人 | 本部门任务和批次 | 表决和重试他人任务 |
| 管理员 | 本部门任务、批次和审计 | 调整预算、工具与流程版本 |

部门汇总指标、预算和业务配置在部门内共享。批次和普通队列的提交编号按部门与成员区分，后台进程按队列保存的成员编号恢复归属。未启用成员模式时沿用旧的部门范围。成员编号为 1–48 个小写字母、数字、短横线或下划线。所有角色密钥全局唯一。WORKFLOW_MEMBERS 的优先级高于 WORKFLOW_SPACES 和旧角色配置。不同身份模式之间不直接审批存量单，切换前应先处理存量任务与队列。勿复用离职人员编号。

[业务规则](business/approvals.json)控制所需人数。每张任务保存独立快照。表决、执行及任务审计共享部门 SQLite 事务。最后一票触发执行，工具失败时业务写入按原规则回滚，已完成的表决和失败记录保留。审批人可重试原计划，自批限制继续生效。管理员不自动获得审批权限。

### 追溯接口与边界

- 管理员使用 `GET /audit` 按记录号倒序读取最近 100 条，`?job=1` 筛选任务，`?before=101` 读取更早记录。时间为 UTC。异步任务提交事件记录队列编号，批次任务记录批次编号和序号。批次的创建、暂停、恢复及取消单独保存在队列库，`GET /batches/{id}` 的 controls 返回最近 100 条操作。
- 审计记录不复制任务正文和身份密钥。这里只保存已提交的业务状态变更，不记录全部访问或被拒绝的请求。数据库管理员可以修改本地记录。没有接入企业身份服务、外部审计存储或防篡改机制。共享角色和演示模式无法识别个人。仅用于可信本机演示。
- `python -m unittest -v test_governance` 复现自批限制、双人并发表决、退回、审批规则快照、预算变更、会话与队列归属、重试和配置错误。安装临时 PostgreSQL 依赖后可用 `TEST_TEMP_POSTGRES=1 python -m unittest -v test_governance` 验证队列接入。业务与审批事务仍在 SQLite 中。

## 组织与角色

可选环境变量 `WORKFLOW_SPACES` 接收 JSON 对象。键为 `租户.部门`，每段使用 1 到 40 位小写英文字母、数字、下划线或短横线。值包含 `submitter`、`reviewer`、`admin` 三个字段。每个角色使用独立密钥。配置优先于旧版单空间设置。请使用本地临时值，不要提交真实密钥。下面生成两个演示空间并将本次测试值打印到本地终端。

```sh
export WORKFLOW_SPACES="$(python -c 'import json,secrets;print(json.dumps({s:{r:secrets.token_hex(24) for r in ("submitter","reviewer","admin")} for s in ("demo.hr","demo.it")}))')"
printf '%s\n' "$WORKFLOW_SPACES"
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

输入有效角色密钥后，服务器决定部门。各部门的任务、记录、工具开关及流程版本保存在独立数据库文件，队列按空间字段过滤。此共享角色模式下同一部门角色共享读取权限，未实现数据库层行级权限。场景定义和模拟制度由各空间共用。只适用于单机可信环境。MCP 与 CLI 仍使用默认本地数据库。

## 版本、上下文与异步提交

- `GET /versions/training` 返回历史。管理员向相同路径 POST `{"expected":0,"extra":["report"]}` 保存首版。再次保存时填写当前最新版本号，冲突返回 409。用 `{"expected":2,"restore":1}` 恢复为第三版。
- 向 `POST /jobs` 提交 `{"scenario":"training","revision":1,"thread":"class-a","text":"培训结束，请归档"}`。指定版本不能同时覆盖步骤。可选会话取同一部门、场景、会话最近三条已完成请求，每条最多 240 字，按任务号排序。工作台展示历史，可选 Ollama 复核也会收到这些记录。默认规则仍只依据本次请求判断。
- `POST /queue` 接收同样的请求并返回队列编号。用 `GET /queue/{id}` 查看状态。ready 表示生成了任务，用返回的 job 编号查询是否待审或暂停。消费进程不批准任务。工作台默认同步提交。
- 默认使用 SQLite 队列。另开终端在同一目录运行 `python jobqueue.py`。若要切换 PostgreSQL，在两个环境安装 `python -m pip install 'psycopg[binary]>=3.2,<4'`，设置相同的 `QUEUE_DSN` 与共享的 `TASK_DB` 绝对路径，并在首次使用时先启动一个消费进程。队列包含请求原文，仅使用模拟数据。
- PostgreSQL 通过 `FOR UPDATE SKIP LOCKED` 领取任务。租期 360 秒，最多尝试三次。工作进程异常退出后可重新领取。业务库内的唯一回执避免同一队列编号重复创建审批单。提交端可按[重复提交与故障恢复](#重复提交与故障恢复)复用编号。

## 批量任务

1. 按 README 启动 API。另开终端，在相同工作目录和环境运行 `python jobqueue.py`。两者需共享队列和部门数据库。未启动消费进程时，批次会等待。
2. 选择场景、流程版本或草稿，展开「批量处理」，每行输入一份纯文本并提交。工作台忽略空行，所有行沿用所选场景、流程和会话。支持 1–100 条，每条最多 4000 字。关闭页面不会停止处理。
3. 在最近 20 个批次中选择目标。展开时自动刷新进度。已生成数量包括待审批和复核暂停两种任务。点击任务编号查看原文和依据。批次完成不代表已批准或已执行业务操作。

### 接口示例

以下使用本地演示模式。独立客户端应在首次提交前保存业务请求编号，超时后重用。编号与普通队列接口分别管理。同一部门内内容不同却复用编号会返回 409。网页仅在当前页面内为未获确认的同一份输入复用编号，刷新后请先查看最近批次。

```sh
base=http://127.0.0.1:8000
curl -sS "$base/batches" -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: onboarding-001' \
  -d '{"items":[{"scenario":"training","text":"第一期培训完成，请归档"},{"scenario":"training","text":"第二期培训完成，请归档"}]}'
```

| 路径 | 权限及含义 |
| --- | --- |
| POST /batches | 提交人。items 中每项沿用 /jobs 请求格式，允许不同场景。返回 202 与批次编号 |
| GET /batches 或 GET /batches/{id} | 同部门读取。详情含状态、进度、顺序任务编号及可用操作 |
| POST /batches/{id}/pause | 提交人。等待中的批次立即暂停，处理中先进入 pausing |
| POST /batches/{id}/resume | 提交人。从 paused、failed 或 budget_blocked 恢复，重置当前项的重试次数 |
| POST /batches/{id}/cancel | 提交人。永久取消剩余项。处理中先进入 cancelling，最后一项成功时批次仍算完成 |

### 中断与恢复边界

- 每轮最多消费一条普通请求和一份批次资料。批次内按顺序执行，启用成员模式后提交人仅管理本人批次。批次内容和任务编号存入队列，业务任务与唯一回执仍在部门 SQLite。队列保存原文，请用模拟数据。
- 当前项使用批次编号和序号组成稳定回执键。进程在业务库写入后、队列进度更新前退出，下次领取先查回执。租约 360 秒，超期重领后旧进程不能覆盖新进度。已请求暂停或取消时，超期接管只检查回执。当前推理无法强制中止，冻结超过租期的旧进程仍可能迟到写入，异常时请核对部门记录。
- 单项复用队列的预算检查与失败退避。预算不足时停止该批次，调额后手动恢复。已提交的审批单、既有费用和预留不会因取消而撤回。中断点是每份资料的持久化回执，尚未覆盖单份资料内部的各个模型步骤。
- `python benchmark_batch.py` 使用临时 SQLite 和两个独立消费进程，首个进程保存第 63 份后退出。另运行 `python -m unittest -v test_batches` 检查暂停、取消、权限、重复提交、超期回执和恢复。按下文安装 PostgreSQL 测试依赖后可用 `TEST_TEMP_POSTGRES=1 python -m unittest -v test_batches` 复测。

## 部门模型预算

在工作台展开「部门模型预算」即可配置。默认关闭，首次保存开始记账。启用角色认证后只有管理员可改，部门内其他角色可查看。未配置角色的本地演示允许操作全部功能。设置沿用至下月，按北京时间自然月分别累计，旧任务不补记。月额度设为 0 可暂停新模型阶段，保留历史。

在独立演示目录按 README 配好 BGE 权重与依赖后，启动一个使用临时账本的本地服务。下例用模拟单价，每百万输入 Token 1 元。不要指向已有业务数据。

```sh
export TASK_DB="$(mktemp -d)/demo.db"
export AGENT_RAG=bge-zh EMBED_INPUT_CNY_PER_M=1 LOCAL_MODEL=''
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

另开终端，在本地演示模式运行以下请求。已启用认证时，设置预算用管理员凭据，发起任务用提交人凭据。

```sh
base=http://127.0.0.1:8000
curl -sS -X PUT "$base/budget" -H 'Content-Type: application/json' \
  -d '{"expected":0,"limit_cny":"0.001","reserve_cny":"0.001"}'
for n in 1 2; do
  curl -i "$base/jobs" -H 'Content-Type: application/json' \
    -d '{"scenario":"support","text":"电脑故障"}'
done
curl -sS "$base/budget"
```

首单进入待审。成功计费后余额低于单阶段预留，第二次请求返回 429。无需模型的验证可运行 `python -m unittest -v test_budget`，覆盖并发、部门隔离、重复提交、复核受阻、缺价、超额、跨月结算及规则跳过。

### 计量和处理规则

- `GET /budget` 或 `GET /overview` 的 budget 字段返回当前部门本月数据。修改时将当前 revision 作为 expected 写回，过期返回 409。金额使用人民币字符串，最多六位小数。月额度非负，预留必须为正。已结算金额按阶段向上取整至百万分之一元。
- 预留单位为一个检索或复核阶段。BGE 检索可能包含多次模型计算。启用 LOCAL_MODEL 时，在复核进程启动前检查余额，规则跳过模型并返回空用量时释放预留。纯规则模式无需预留。stages 中的 attempts 统计拿到预留的阶段次数。
- 部门 SQLite 账本在短事务中检查额度并预留，事务外运行模型。即使队列使用 PostgreSQL，API 和消费进程也必须共享同一 TASK_DB 路径、模型和单价配置。MCP 通过默认空间的提案服务使用对应预算。独立 runtime.py CLI 与外部推理调用不受此限制。
- `spent_cny` 为已计价估算，`held_cny` 包含运行中和无法结算的预留。失败、缺价或缺少 Token 数时保留该笔额度至当月结束，当前没有手工销账接口。重试再次启动模型阶段会重新预留。结算归属预留月份。估算超过额度时通过 over_cny 显示差额，并拦截新的模型阶段。没有接入供应商账单。
- 已发生的检索费用在后续复核被拒时仍保留。普通单条队列返回终态 `budget_blocked`，不会自动反复尝试。调额后核对原请求，使用新提交编号发起。审批重试沿用已保存计划，不重新调用模型。工作台的业务点数单独累计。

## 重复提交与故障恢复

按快速启动运行 API 和消费进程。以下命令适用于本地演示模式。启用部门认证时请另附提交角色的 Authorization 请求头。

```sh
for attempt in 1 2; do
  curl -sS -X POST http://127.0.0.1:8000/queue \
    -H 'Content-Type: application/json' \
    -H 'Idempotency-Key: demo-request-001' \
    -d '{"scenario":"support","text":"电脑故障"}'
  echo
done
```

两次响应均为 202，id 相同，state 可能随处理进度变化。用 `GET /queue/{id}` 查询。使用原编号改动正文会返回 409。每次新业务请求请使用新编号，例如随机 UUID。不要把客户信息放进编号。

- 编号限 1 到 128 位 ASCII 字母、数字、点、下划线、冒号或短横线。同部门共享编号空间。先检查提交角色，再以部门和编号为唯一键，在同一事务内登记编号与创建队列项。比较经 API 校验并补齐默认值的请求。对象属性顺序不影响结果，步骤顺序和文本空格会影响结果。
- 同编号重发返回原队列项，包括 failed 状态。省略请求头时每次都新建。映射保存在新增的 proposal_keys 表，启动时自动建表，不自动过期。清理队列或恢复备份时需同步维护编号映射与业务回执。升级时请一并重启 API 和消费进程。
- 工作进程不可用、超时或返回无法解析的 JSON 时，前两次失败分别等待至少 2 秒和 8 秒再领取。等待中状态为 queued，retry_at 是 Unix 秒。三次尝试用尽后标记 failed。业务校验失败直接结束。修复后如需重新发起，先检查任务和回执，再用新编号。审批后的工具重试沿用原有审批人权限。
- 该机制限制重复建单。进程在持久化回执前退出可能重复进行检索和模型推理。外部工具的写入、计费及对账仍需接入方处理。同步 /jobs、MCP 和浏览器工作台未接入该请求头。

### 验证

```sh
python -m unittest -v test_delivery
python -m pip install 'psycopg[binary]>=3.2,<4' pgserver==0.1.4
TEST_TEMP_POSTGRES=1 python -m unittest -v test_delivery
```

测试使用独立临时目录。第二条测试命令启动临时 PostgreSQL 队列，业务数据仍使用 SQLite。通过模拟时钟和进程错误检查退避，通过已落库的回执与过期租约模拟中断。未做真实主机断电测试。

## 单机 Compose

[Compose 配置](compose.yaml) 启动本地演示 API、消费进程和 PostgreSQL。API 与消费进程共用同一个本地卷。使用同一终端执行以下命令，已初始化的数据库卷需要沿用原密码。默认演示模式不启用分部门认证，端口只绑定回环地址。

```sh
export QUEUE_PASSWORD="$(python -c 'import secrets;print(secrets.token_hex(24))')"
docker compose up -d --build
docker compose ps
docker compose logs worker
docker compose down
```

当前环境只核对了 YAML 结构，尚未在 Docker 中运行。镜像仅含默认标签检索依赖。

## 复现队列压测

```sh
python -m unittest -v test_workspace
python benchmark_queue.py
python -m pip install 'psycopg[binary]>=3.2,<4' pgserver==0.1.4
python benchmark_queue.py --postgres
```

压测使用临时目录和独立数据库，计时不含数据库启动。最后一条命令需要平台支持 pgserver。功能测试默认使用临时 SQLite。可将 TEST_QUEUE_DSN 指向专用空白 PostgreSQL 测试库复测，切勿使用已有业务队列。
