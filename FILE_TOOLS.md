# V6.8 · 文件检查与单次授权

提交一条培训归档记录并得到批准后，提交人想检查随附的文本或表格。原任务的审批只覆盖原计划。新文件需要另行申请，并由审批人授权一次。运营和培训可以复用相同的检查工具。

## 试用工作台

使用 Python 3.12，在仓库根目录运行以下命令。

```sh
python -m pip install -r requirements.txt
AGENT_RAG=tags LOCAL_MODEL="" python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

1. 管理员在 [插件管理](http://127.0.0.1:8000) 选择「发现 MCP 工具」，为文本统计勾选培训归档或运营复盘，保存授权范围。
2. 提交一条“周五完成培训记录”，批准原任务。原提交人在已完成任务的「文件检查」选择小于等于 64 KiB 的 UTF-8 文本，申请检查。浏览器只提交工具名称、字节数和 SHA-256 指纹。
3. 审批人按原任务号查询，对照工具、文件指纹和大小后选择「授权一次」。提交人重新查询并选择同一文件，点击「检查所选文件」，下载 JSON 报告。

默认共享演示允许一个人切换操作。验证独立复核时配置 README 中的 WORKFLOW_MEMBERS。具名成员不能审批自己的任务。授权针对文件指纹，审批人无法通过指纹判断内容是否合规。浏览器计算指纹需要本机地址或 HTTPS。

## 谁决定可以运行什么

| 责任 | 位置 |
|---|---|
| 可复用工具、标题和可选业务场景 | [业务配置](business/file_tools.json) |
| 启动受信 stdio 服务、发现工具、校验策略及结果 | [文件工具网关](file_tools.py) |
| 文本统计、固定的 Docker 调用 | [MCP 服务](file_provider.py) |
| 表格检查逻辑 | [CSV 检查](csv_check.py) |
| 原有面向外部 MCP 客户端的任务入口 | [bridge.py](bridge.py) |

管理员可在运行时发现并注册受信服务中已列入清单的工具，初始全部关闭。接口不接受用户指定的可执行文件、镜像、脚本或远程地址。新增工具实现仍须代码评审和结果字段校验。

- GET /file-tools?discover=true 发起 MCP 初始化与工具发现。PUT /file-tools/{name} 接收 expected 和 allowed。清空范围可停用，服务不可用时也能撤销。保存策略使旧授权失效。
- POST /jobs/{job}/files 接收 name、digest 和 size。申请有效期 10 分钟。POST /jobs/{job}/files/{id}/decision 接收 approved。审批要求原单已完成、身份模式一致且策略版本匹配。
- POST /jobs/{job}/files/{id}/run 接收 text。原提交人获批后发送 UTF-8 内容。校验通过后用 SQLite 写事务把授权标为执行中，再释放数据库锁并调用 MCP。重复调用被拒绝。工具源码、业务清单或输入模式变化后需要管理员重新登记。
- 返回时再查一次策略。执行中撤销权限会丢弃输出，已经送入工具的数据无法撤回。只保存文件指纹、大小、状态和数字结果，不向报告写入原文。失败需再次申请。进程突然退出时，执行中记录到期失效，不自动重放。任务详情最多展示最近 20 条检查。

## Docker 范围

文本统计在受信的本地 Python 进程处理。表格路径要求服务所在环境具有 Docker CLI、可用的本机引擎和预先准备的 python:3.12-slim 镜像。应用 Dockerfile 只包含应用依赖，不附带 Docker 引擎。默认容器部署不能直接运行嵌套容器。

固定检查器经标准输入接收 CSV，无宿主目录挂载。容器使用非 root 用户、只读根文件系统、无网络、丢弃所有能力、禁止提权、0.5 CPU、128 MiB 内存、16 个进程上限。执行超时 8 秒，超时尝试强制清理。缺少 Docker 或镜像时停止。CSV 需要唯一非空表头，最多 64 列和 2000 行数据，每行列数一致。输出仅有行数、列数和空单元格数。镜像目前按本机标签选择，未绑定不可变摘要。

## 复现与证据

```sh
python -m unittest test_file_tools
python verify_file_tools.py
# 有 Docker 时要求两个工具都实际成功
docker pull python:3.12-slim
python verify_file_tools.py --require-docker
```

[Linux 严格验证](https://github.com/llixinhao3-source/enterprise-ai-agent/actions/runs/52726410108)已通过。[日志提取结果](experiments/file_tools/linux.json)显示，培训和运营各完成一次文本统计与一次真实容器检查。两次 CSV 输出均为 2 行数据、2 列、1 个空单元格。工作流还运行了 10 项文件工具测试。该实验验证了调用链及预期结果，未单独压测资源上限。

[本机记录](experiments/file_tools/local.json) 使用合成资料。运营与培训分别通过真实 MCP 文本调用。未获批、替换文件和重复使用授权均返回 HTTP 409。本机缺少 Docker，两次 CSV 请求均停止且没有输出。普通验证允许 CSV 返回失败，严格验证要求两个场景都得到正确表格结果。

[测试](test_file_tools.py) 还覆盖并发抢占、具名角色、策略撤销、超时清理和结果字段限制。命令参数检查及模拟超时不能证明容器实际隔离效果。
