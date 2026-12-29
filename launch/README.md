[返回通用框架](../README.md)

![Five synthetic SKUs, one simulated listing](scorecard.svg)

# 新品上架审核台 · Listing Lab

如果一份资料写“树脂”，另一份写“铜合金”，你会让 AI 按检索第一名写标题吗？这个项目把冲突留给运营核对，在调用图片模型前就暂停流程。

**[下载单文件交互演示](https://raw.githubusercontent.com/llixinhao3-source/enterprise-ai-agent/main/launch/demo.html)**　·　[五款商品回执](replay.json)　·　[业务配置](../business/listings.json)　·　[九项集成测试](checks.py)

将链接另存为 demo.html 后打开。切换审核员批准 OR-101，再切回运营提交 OR-102，检查两份矛盾的资料。离线页面回放预先生成的结果，刷新清空操作。下方服务版实时运行模型并保存记录。

### 可视化流程编辑 · 先检查标题，能少跑几次图像模型？

展开 **编辑工作流**。以运营身份添加额外限制词「镜面」，试跑五款商品。拖动标题校验节点或点箭头，把它移到图片处理之前，再试跑一次。

| 同一批样本、同一套规则 | 调用扩散模型 | 待人工审核 | 暂停 |
|---|---:|---:|---:|
| 先校正图片 | 2 次 | 1 款 | 4 款 |
| 先校验标题 | 1 次 | 1 款 | 4 款 |

OR-104 的两个标题都含「镜面」。先检查标题可跳过这款商品的图像生成。[逐款轨迹](comparison.json) 和 [复现实验](compare.py) 只说明本组样品少调用一次模型，无法推断生产成本降幅。

**业务配置**　可调整两个节点的顺序、选用原图、缩短标题上限或追加限制词。资料核验和人工审批固定，流程不能放宽渠道规则。[默认流程](../business/workflow.json) · [后端校验](workflow.py)

**上线与恢复**　试跑不会新增提案，但会执行所选模型。服务端核对试跑记录、业务配置与基础版本，审核员才能发布。历史版本可以载入，试跑后作为新版发布。旧版待审提案不能直接批准。网页草稿保留在当前页面，发布记录保存在 SQLite。离线回放使用预计算图片，刷新后重置。

### 原始默认配置下的五种结果

| 模拟货号 | 处理结果 | 为什么 |
|---|---|---|
| OR-101 | 模拟上架 | 材质一致，有图，批准 |
| OR-102 | 暂停 | 同货号两份记录材质冲突 |
| OR-103 | 暂停 | 缺同款依据，其他货号不能代替 |
| OR-104 | 退回 | 系统检查通过，审核员仍可否决 |
| OR-105 | 暂停 | 缺少同款图 |

[验收脚本](benchmark.py) 使用隔离数据库和脚本模拟审批。BGE 中文检索、微型条件扩散与 Qwen 2.5 3B 共用这组自制样本。5 款中 3 款提前停止，2 款进入生成，1 款写入本地货架。没有对外发布。耗时是单次本机记录，包含冷启动。成本只按假设的每小时 2.4 元乘处理时间折算，无法代表实际电商成本或节约金额。

### 业务规则和实现各自放在哪里？

| 决策 | 业务依据 | 工程实现 |
|---|---|---|
| 哪些资料可以用 | [主档、来源与渠道限制](../business/listings.json) | [检索与生成](pipeline.py) 对 SKU 精确过滤，另查全部同款资料防止 top-k 漏掉冲突 |
| 哪些标题可以提交 | [冲突与禁词规则](../business/listing_rules.py) | 程序构造允许的标题，本地模型只能从中选择 |
| 谁能执行上架 | 运营提交，审核员批准或退回 | [REST 接口](api.py) 分开写权限，[事务层](store.py) 在审批前重查配置版本，按渠道和 SKU 唯一写入 |

### 从源码启动 · Python 3.12

在空目录准备三个同级仓库。SQLite 需支持 FTS5 和扩展加载。推荐独立虚拟环境。

```sh
git clone https://github.com/llixinhao3-source/enterprise-ai-agent
git clone https://github.com/llixinhao3-source/enterprise-rag-eval
git clone https://github.com/llixinhao3-source/jewelry-ai-retouch
git -C enterprise-rag-eval checkout 5a834eee76689fd84a724d16ccb045a200d0bed9
git -C jewelry-ai-retouch checkout 2b9bf393a8e2181f2516192bd3d4a5d1475a102b
python -m pip install -r enterprise-ai-agent/launch/requirements.txt
(cd jewelry-ai-retouch && python diffusion.py)
cd enterprise-ai-agent
python -m unittest launch.checks
python -m launch.benchmark
python -m launch.compare
python -m uvicorn launch.api:app --host 127.0.0.1 --port 8000
```

打开 http://127.0.0.1:8000 。默认使用字词混合检索、扩散推理和模板标题。在启动服务或运行 benchmark 前可分别启用以下模型。

- **语义检索** 安装 ../enterprise-rag-eval/semantic-requirements.txt 中的依赖，按 [检索项目](https://github.com/llixinhao3-source/enterprise-rag-eval) 准备 BGE_DIR 绝对路径，设置 LAUNCH_EMBED=bge-zh。
- **标题选择** 本机 Ollama 已有模型时设置 LAUNCH_MODEL=qwen2.5:3b。模型不可用会中止生成。

### 运行边界

默认角色可切换，仅限本机演示。同时设置非空且不同的 LISTING_OPERATOR 与 LISTING_REVIEWER 密钥后，写操作按 Bearer 密钥区分角色。读接口仍公开，不接入真实客户资料。使用 LISTING_DB 指定单机 SQLite 文件。/jobs 返回状态、耗时和估算成本，/jobs/{id} 返回审核轨迹。相同请求键可重放结果，并发审批同一货号只能上架一次。图片为 96 × 96 合成圆环，未验证实物精修效果。
