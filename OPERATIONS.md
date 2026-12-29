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
- PostgreSQL 通过 `FOR UPDATE SKIP LOCKED` 领取任务。租期 360 秒，最多尝试三次。工作进程异常退出后可重新领取。业务库内的唯一回执避免同一队列编号重复创建审批单。重新 POST 会创建新编号，客户端重复提交不在此保护范围。规则校验失败与工作进程不可用会标记 failed，修复后需重新提交。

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
