# 本地运行与验证

先按照 [README](README.md#快速启动) 安装基础依赖。原有同步接口和工作台仍可独立运行。

## 组织与角色

可选环境变量 `WORKFLOW_SPACES` 接收 JSON 对象。键为 `租户.部门`，每段使用 1 到 40 位小写英文字母、数字、下划线或短横线。值包含 `submitter`、`reviewer`、`admin` 三个字段。每个角色使用独立密钥。配置优先于旧版单空间设置。请使用本地临时值，不要提交真实密钥。下面生成两个演示空间并将本次测试值打印到本地终端。

```sh
export WORKFLOW_SPACES="$(python -c 'import json,secrets;print(json.dumps({s:{r:secrets.token_hex(24) for r in ("submitter","reviewer","admin")} for s in ("demo.hr","demo.it")}))')"
printf '%s\n' "$WORKFLOW_SPACES"
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

输入有效角色密钥后，服务器决定部门。各部门的任务、记录、工具开关及流程版本保存在独立数据库文件，队列按空间字段过滤。同一部门角色共享读取权限，未实现个人账户或数据库层行级权限。场景定义和模拟制度由各空间共用。只适用于单机可信环境。MCP 与 CLI 仍使用默认本地数据库。

## 版本、上下文与异步提交

- `GET /versions/training` 返回历史。管理员向相同路径 POST `{"expected":0,"extra":["report"]}` 保存首版。再次保存时填写当前最新版本号，冲突返回 409。用 `{"expected":2,"restore":1}` 恢复为第三版。
- 向 `POST /jobs` 提交 `{"scenario":"training","revision":1,"thread":"class-a","text":"培训结束，请归档"}`。指定版本不能同时覆盖步骤。可选会话取同一部门、场景、会话最近三条已完成请求，每条最多 240 字，按任务号排序。工作台展示历史，可选 Ollama 复核也会收到这些记录。默认规则仍只依据本次请求判断。
- `POST /queue` 接收同样的请求并返回队列编号。用 `GET /queue/{id}` 查看状态。ready 表示生成了任务，用返回的 job 编号查询是否待审或暂停。消费进程不批准任务。工作台默认同步提交。
- 默认使用 SQLite 队列。另开终端在同一目录运行 `python jobqueue.py`。若要切换 PostgreSQL，在两个环境安装 `python -m pip install 'psycopg[binary]>=3.2,<4'`，设置相同的 `QUEUE_DSN` 与共享的 `TASK_DB` 绝对路径，并在首次使用时先启动一个消费进程。队列包含请求原文，仅使用模拟数据。
- PostgreSQL 通过 `FOR UPDATE SKIP LOCKED` 领取任务。租期 360 秒，最多尝试三次。工作进程异常退出后可重新领取。业务库内的唯一回执避免同一队列编号重复创建审批单。提交端可按下节复用编号。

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
