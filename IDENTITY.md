# V8.1 · 谁可以复核这份月报？

Alice 同时有提交和复核两个岗位。她提交的月报必须由另一位复核人决定。同一账号切换岗位仍受此限制。Bob 退回后，管理员可以按任务编号核对提交人、复核人、岗位与操作时间。

[界面截图](experiments/platform/identity.png) · [Java 授权与审计](platform/server/src/main/java/demo/Reports.java) · [具名模式验证](platform/verify_named.py) · [V8.0 部署](PLATFORM.md)

## 启动具名演示

在仓库根目录执行。以下示例用于全新的本机演示，使用独立 Compose 项目名。若已有 V8.0 服务占用 8000 和 8080，请先停止它。保存数据库密码和成员配置，后续重启使用原值。

```sh
umask 077
export REPORT_PASSWORD="$(openssl rand -hex 24)"
python3 platform/members.py example > .env.members
export WORKFLOW_MEMBERS="$(cat .env.members)"
docker compose -p reports81 -f compose.v8.yaml -f compose.named.yaml up -d --build
```

用文本编辑器在本机打开 .env.members，按部门、成员、岗位找到对应的演示密钥。仅向本人提供其岗位密钥。不要将配置、终端输出或密钥截图发布到仓库。只有基础 compose.v8.yaml 时仍为共享演示，须同时加载 compose.named.yaml 才启用具名模式。

1. 用 demo.ops 中 alice 的 submitter 密钥登录[复核台](http://127.0.0.1:8080/)，使用模拟资料生成月报。也可用 lead 的 admin 密钥在[原工作台](http://127.0.0.1:8000/#library)发布模拟文件，再选已发布资料。
2. 退出后用 alice 的 reviewer 密钥登录。本人月报没有复核操作。换用 bob 的 reviewer 密钥，可确认或填写理由退回。
3. 用 lead 的 admin 密钥检查部门名册与操作记录。切到 demo.hr 的 lead 后只能看到另一部门的数据。

| 月报岗位 | 可见范围 | 可执行操作 |
| --- | --- | --- |
| submitter | 本部门本人提交 | 生成月报 |
| reviewer | 本部门 | 确认或退回他人提交的待复核月报 |
| admin | 本部门 | 查看成员岗位与最近 100 条提交、确认和退回记录 |

上表仅描述新复核台。原工作台的资料发布、模型管理等权限保持不变。审计记录与对应业务变更在同一数据库事务提交。相同任务编号重放不会重复记录提交。拒绝的请求、登录及离线配置变更不在该操作列表内。

## 部门、成员与岗位管理

部署管理员通过 [members.py](platform/members.py) 离线管理。先从当前配置生成新文件，检查后替换并重新部署。下例给新部门 demo.sales 的 lin 增加提交岗位。将 grant 换成 revoke 可撤销指定岗位。第一位成员创建部门，最后一项岗位撤销后清理空成员和空部门，历史数据继续保留。不要将旧部门或旧成员标识重新分给无关人员。

```sh
umask 077
python3 platform/members.py grant demo.sales lin submitter > .env.next &&
mv .env.next .env.members &&
export WORKFLOW_MEMBERS="$(cat .env.members)" &&
docker compose -p reports81 -f compose.v8.yaml -f compose.named.yaml up -d
```

## 身份与数据边界

Vue 只在页面内存保留岗位密钥。Spring Boot 将请求凭据交给 FastAPI 的 /report-identity 校验，按返回的部门、成员和岗位过滤列表、详情与复核，不接受客户端指定任务归属。Redis 只投递编号。Worker 从 PostgreSQL 读取任务归属，使用本地配置中对应提交人的凭据请求资料，再核对响应中的部门与成员。旧共享记录留在 @demo，具名模式不可见。

该版本是单机演示，使用静态岗位密钥和内部 HTTP，配置由资料服务和 Worker 共享。尚无企业 SSO、在线人员管理、密钥自动轮换或数据库行级策略。仅使用自制样例。自动化脚本会写入样例资料与复核记录，只在隔离的演示库运行。
