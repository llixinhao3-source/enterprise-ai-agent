# V7.1 · 用同一份通知回答两次提问

培训时间变了，员工想核对时间和地点。资料管理员维护通知，员工可以追问、查看原文和行号。查询、保存个人备忘、批准业务动作、授权读取附件分别处理。

## 本地试用

使用 Python 3.12，从仓库根目录启动。默认演示没有登录隔离，共用对话和备忘，仅用于本机模拟数据。

```sh
python -m pip install -r requirements.txt
AGENT_RAG=tags LOCAL_MODEL="" python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

1. 打开[知识库](http://127.0.0.1:8000/#library)，选「培训归档」。添加《新人培训通知》，按下方原文保存。管理员可勾选部门分享。
2. 问“岗前培训时间是哪天？”，核对第 1 行。再问“那地点呢？”，查看同一份资料的第 2 行。
3. 清空对话后，直接问“那地点呢？”应提示找不到依据。再问“培训地点”，已保存的资料仍可查到。

```text
岗前培训时间为周三上午九点。
培训地点为东楼三层会议室。
负责人为林老师。
```

## 资料由谁维护

| 范围 | 写入与可见性 | 保留方式 |
|---|---|---|
| 内置资料 | [业务知识](business/knowledge.json)与执行流程共用，所有工作区共享公开示例 | 随配置发布 |
| 部门资料 | 本部门管理员维护，本部门当前场景可查 | 手动移除 |
| 个人备忘 | 使用 WORKFLOW_MEMBERS 的具名成员本人维护和查询 | 手动保存，独立于对话 |
| 问答历史 | 同工作区、成员、场景 | 最近 10 轮，保存问题与引用标识，可清空 |

共享角色密钥只支持单轮查询，管理员仍可维护部门资料。具名成员的多种角色共享本人的备忘。数据库以明文保存导入内容和问题。移除资料后重新读取时，对应引文失效，原问题仍可能含有敏感文字。内置资料按编号和行号解析，更新时应更换编号以免混淆旧引用。

导入支持 UTF-8 TXT、Markdown 和手填文本，每份最多 16 KiB、128 行，每行 600 字。每个场景每人 20 份、部门另有 20 份。导入内容只供查询，不改变审批依据。文件检查则只保存指纹、大小、授权记录和统计结果。

## 检索与接口

[配置](business/library.json)维护追问前缀、忽略词和字段别名。[检索模块](library.py)先限定可见范围，再按字词重合度、数字和字段筛选，追问限于上一轮引用的资料。最多返回三行原文。没有候选就拒答。字段需出现在同一行，近义改写可能漏召回，多份通知冲突时需人工判断。

可将 [enterprise-rag-eval](https://github.com/llixinhao3-source/enterprise-rag-eval) 放在本仓库旁，安装其 requirements.txt，再设置 KNOWLEDGE_SEARCH=hybrid。此模式对词匹配最高分的前 20 个并列候选调用 RAG 内存索引重排，未使用语义大模型。下面两份记录验证接口与结果一致性，不能据此推断准确率提升。

- GET /library/{scene} 查看可见目录和历史。POST /library/{scene}/ask 传 question 与 expected，后者为上轮 id，首轮填 0。版本过期返回 409，重新读取再提问。
- POST /library/{scene}/sources 传 title、body、department。DELETE /library/{scene}/sources/{id} 移除个人备忘，删除部门资料加 ?department=true。
- DELETE /library/{scene}/history 清空当前场景的本人对话。

## 多媒体接入

按[单次授权流程](FILE_TOOLS.md)在任务处理的插件管理中开启图片或视频工具。升级后需重新发现并保存原文件工具策略，再申请授权。服务端 PATH 需有 FFmpeg。申请时仅发送指纹、大小和工具名，批准后再选择同一文件，浏览器以 Base64 发送，网关核对原始字节。

[媒体检查](media_probe.py)接受不超过 1 MiB 的 PNG、JPEG、适合管道解码的 MP4 和 WebM。图片取一帧，视频每秒两帧、最多 24 帧。以 64×64 灰度图计算平均亮度、亮度低于 30 的帧数和相邻帧最大平均绝对差。解码超时 8 秒，运行于本机子进程。生产部署需额外隔离解码环境。指标仅帮助筛查素材，不评价语义、音质或精修效果。

本机 Chrome 联测使用 [精修示例](https://github.com/llixinhao3-source/jewelry-ai-retouch)的合成 PNG 和[视频工作台](https://github.com/llixinhao3-source/ai-video-studio)导出的 343699 字节 WebM。分别通过授权并下载报告，图片亮度 205，视频取到 6 帧。两个项目通过导出文件衔接，尚未远程调度精修或生成视频。

## 重现验证

```sh
python -m unittest test_library test_file_tools
python verify_library.py
# 配置相邻 RAG 仓库和依赖后运行
KNOWLEDGE_SEARCH=hybrid python verify_library.py
```

[默认检索实测](experiments/library/local.json) · [混合检索实测](experiments/library/hybrid.json) · [验证脚本](verify_library.py)

脚本用临时数据库重启 API，核对跨轮引用及清空后的备忘，再生成黑色 PNG 和 3 秒 MP4，验证两项 MCP 工具。未审批、换文件、重复使用授权均应返回 409。
