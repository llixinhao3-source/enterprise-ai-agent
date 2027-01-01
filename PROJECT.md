# 从一条需求到可追溯的短片

**联调 V5** 是三个专项仓库接入本平台的版本。原 V12 双申请导览、单文件回放及既有审批逻辑保持独立。这里用一个已登记的咖啡新品项目演示员工确认后制作内部预览。项目采用模拟菜单和品牌资料，照片来自 [scikit-image](https://github.com/scikit-image/scikit-image/blob/v0.22.0/skimage/data/_fetchers.py) 的 Rachel Michetti，CC0。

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
- GET /projects/{id} 返回计划、事件和回执。POST /projects/{id}/confirm 将申请标记为已确认，POST /projects/{id}/execute 由请求进程同步执行。没有独立队列守护程序。
- 失败后用相同任务号重试 execute。执行超过 150 秒可再次领取，旧尝试不能覆盖新记录。成片、回执与交付事件通过同一 SQLite 事务保存。重复确认或执行只返回已交付记录。执行可能重跑，交付记录只提交一次。
- GET /projects/{id}/file/image 或 /file/video 重新核权。管理员 POST /projects/access/revoke/project 撤销当前项目，拒绝后续执行和读取。演示库中没有恢复授权入口。已下载的本地副本不受影响。

## 验证

在配置好 PREVIEW_LABS 和 PREVIEW_IMAGE 后运行 python -m unittest -v test_preview_project。十项测试包含跨部门与跨成员访问、请求号冲突、缺资料、项目版本变化、返工、排队撤权、渲染返回后撤权、模拟超时接管、故障重试与重复交付。返工通过注入异常报告验证，超时通过构造过期记录验证。常规路径调用真实三个适配器。未做多机并发或企业生产验收。
