# B05 · 专项一：最慢三个环节归因（V1.4）

包号 **B05**｜ 归档 `Harness/changes/2026-12-17-v14-b05/`｜ 全部数据来自
`Harness/changes/2026-12-17-v13-three-round-g1/`（job 级）与 Actions artifact
`qa-perf-integration-50034312600-3-{0,1,2,3}`（逐用例，仅 attempt 3 留存）

## 0. 读法与口径

- **环节**＝ CI 集成测试执行链路上的一类**可归因动作**（不是「单个最慢用例」）。
  任务书 B05.02 明写「追踪 Wiki 批量操作、PG 初始化、Neo4j、Milvus 真实等待与故障注入」；
  B05.03 明写「T04 仅优化**可复现的重复开销**」。
- **节约秒数**＝若该环节的开销被消除，**单轮 4 分片合计**可省下的墙钟秒数。
- **置信边界**＝该估计的**上下界**与成立前提（不给单点数字）。
- 数据基数：attempt 3 的 4 个分片，pytest 合计 **10557.9s**（≈2h56m）；
  作业墙钟合计 **11272s**。

## 1. 环节全景（attempt 3，四分片合计）

| 环节 | 动作 | 次数 | 合计耗时 | 占 pytest | 归属 |
|---|---|---:|---:|---:|---|
| **① PG 清库** | `pg.truncate`（151 张业务表 + `RESTART IDENTITY CASCADE`） | 5066 | **3289.0s** | **31.2%** | 测试夹具 `_pg_support.py` |
| **② Milvus flush** | `Collection.flush` | 835 | **781.4s** | **7.4%** | 被测服务 `milvus_client.py` |
| **③ PG 种子/预热** | `pg.registry_warmup` + 4 个 `pg.seed_*` | 4698×5 | **579.5s** | **5.5%** | 测试夹具 `integration/conftest.py` |
| ④ Milvus delete | `Collection.delete` | 764 | 208.5s | 2.0% | 被测服务 |
| ⑤ Milvus load | `Collection.load` | 1389 | 133.3s | 1.3% | 被测服务 |
| ⑥ Neo4j | `neo4j.run` | 1751 | 21.4s | 0.2% | 被测服务 |
| ⑦ 应用装配 | `pg.app_build` + `pg.dispose` | 4732×2 | 92.6s | 0.9% | 测试夹具 |

阶段分布（四分片合计）：**setup 4261.5s（40.6%）** / call 6080.8s（57.7%）/ teardown 153.2s（1.5%）。
⇒ **setup 占比超过四成**，与「setup-teardown 为主」的判断一致。

## 2. 最慢三个环节（逐个给证据 + 节约秒数 + 置信边界）

### ① `pg.truncate` —— **3289.0s / 5066 次 / 占 pytest 31.2%**

**证据**

| 证据 | 数值 | 出处 |
|---|---|---|
| 调用次数与总耗时 | 5066 次 / 3289.0s | `evidence/dependency-attribution.csv` |
| 分布（attempt 3） | shard0 1430 次均值 **324ms**；shard1 1469 次 **831ms**；shard2 1126 次 **809ms**；shard3 1041 次 **666ms** | `operations.jsonl` |
| 每次清空 **151 张**业务表 | `TRUNCATE ... RESTART IDENTITY CASCADE` | `backend/app/tests/_pg_support.py:134-150` |
| 成本随表数**近似线性** | 151 表 283ms / 76 表 158ms / 38 表 101ms / 10 表 18ms（≈1.8~2.7 ms/表） | `evidence/local-truncate-probe.log` 探针 1 |
| **测试实际只写 11~19 张表** | rbac 18/152、wiki_structure 19/152、dictionary_migration 11/152、ontology_api 13/152 | `evidence/local-written-tables-probe.log` 探针 3 |
| 锁竞争会**放大 45 倍** | 另一会话持 `AccessShareLock` 时 12625ms vs 无竞争 280ms | `evidence/local-truncate-probe.log` 探针 2 |
| 与 setup 占比一致 | setup 40.6%，其中 truncate 占 3289.0s | `evidence/shards.csv` |

**节约秒数（单轮四分片合计）**

- **上界**：若每次只清空「本测试写过的表」（实测 11~19 张），按线性关系
  ⇒ 可省 **2461s ~ 3071s**（占 pytest 合计的 **23.3% ~ 29.1%**）。
- **下界**：**0s** —— 若追求「一次清空全部表」的绝对隔离语义，则无可节约。
- **置信边界**：
  - 上界依赖「只清写过的表」能保持隔离语义 —— **未验证**（需覆盖 151 张表的写入追踪，
    且要处理「先写后删」「跨测试残留」等情形）；
  - 上界还假设 truncate 成本与表数线性 —— 本机实测支持（4 档），但 CI 的 PG 版本 /
    磁盘 / 共享 runner 负载不同，**线性系数可能偏移**；
  - 跨分片差异（324ms vs 831ms）说明**环境**对单次成本影响可达 2.5 倍 ⇒
    上界的不确定度至少 ±30%。

### ② `Collection.flush` —— **781.4s / 835 次 / 占 pytest 7.4%**

**证据**

| 证据 | 数值 | 出处 |
|---|---|---|
| 总量 | 835 次 / 781.4s | `evidence/dependency-attribution.csv` |
| 集合分布 | `wiki_page_embeddings` **649 次 / 335.2s**（占该环节 42.9%）；`document_embeddings_v2` 79 次 / 186.9s | 同上 |
| 单次分布 | p50 **505ms** / p95 3014ms / max 3518ms | `operations.jsonl` |
| **热点集中在一个用例** | `test_wiki_batch_delete_api.py::test_medium_batch_with_all_ids_hitting_deletes_and_audits_every_row` 触发 **200 次 flush / 101.0s** | `evidence/slow-tests.csv` rank 1（own_total_s 163.8s） |
| 根因在**被测服务** | `deleteWikiPageChunks()` 每次 `collection.delete()` 后**独立** `collection.flush()` | `backend/app/infrastructure/milvus_client.py:471-480` |
| CI 配额**已生效**（排除限流根因） | CI 探针「第二次 flush 耗时 0.50s」、`user.yaml` `flushRate.collection.max: 5` | CI 日志「Verify Milvus flush quota」步骤 |

**节约秒数（单轮四分片合计）**

- **上界**：若热点用例的 200 次 flush 合并为 1 次 ⇒ 该用例 **省 ≈ 99.5s**；
  全部 835 次若都能合并到「每用例 1 次」（4698 次用例中只 96 个用例触发过 flush ⇒
  理论最少 96 次）⇒ **省 ≈ 690s**（占 pytest 6.5%）。
- **下界**：**0s** —— flush 是**被测服务的写路径语义**（删完立刻 flush 才能被检索到），
  改它 = 改被测行为。
- **置信边界**：
  - 「合并 flush」会改变**可检索性语义**（删后未 flush ⇒ 检索仍可见旧向量）
    ⇒ **不是性能改动，是行为改动**，必须由业务/开发线判定，本包**不建议**；
  - 上界的 690s 假设 96 个用例各留 1 次 flush —— 实际按集合分组可能需要多次；
  - 651 次 wiki flush 的 p50 505ms 与 CI 探针的 0.50s 吻合 ⇒ 单次成本**已被配额固定**
    ⇒ 减少次数是唯一杠杆，调配额**无用**（配额已从 0.1 抬到 5）。

### ③ PG 种子/预热链 —— **579.5s / 4698×5 次 / 占 pytest 5.5%**

**证据**

| 动作 | 次数 | 合计 |
|---|---:|---:|
| `pg.registry_warmup` | 4698 | 240.8s |
| `pg.seed_tool_configs` | 4698 | 167.5s |
| `pg.seed_business_objects` | 4698 | 68.9s |
| `pg.seed_data_domain` | 4698 | 67.6s |
| `pg.seed_document_type_dictionary` | 4698 | 34.8s |

- **次数 = 用例数**（4698）⇒ 每次用例 setup 都重跑一遍种子 + 预热；
- 与 `pg.truncate` 的关系：**truncate 把种子全清空 ⇒ 种子必须每个用例重种**
  ⇒ ①②③ 是**同一条链**：清库 → 补种 → 预热；
- 位置：`backend/app/tests/integration/conftest.py` 的 `warmAgentCaches`（autouse、function 作用域）。

**节约秒数（单轮四分片合计）**

- **上界**：若种子改为「表被写过才重种」（与 ① 的方案配套）⇒ 可省 **≈ 579.5s**
  （占 pytest 5.5%）；
- **下界**：**0s** —— 每个用例重新种子是**隔离语义**的一部分
  （`seed_tool_configs` 是 `agent_tool_config` 表的 upsert，`warmUp` 依赖它）。
- **置信边界**：
  - 上界**完全依附于 ① 的方案**（不 truncate 全部表 ⇒ 种子也不必全量重种）
    ⇒ 单独做 ③ 的优化收益 ≈ 0；
  - `registry_warmup` 是否可跨用例复用取决于 registry 的失效机制
    （`agent_binding_cache.invalidate()` 等），**本包未验证**。

## 3. 偏离源判定：**偏斜主要是环境，不是文件分布**

这一节回答 #238 未回答的问题：「shard 1 连续两轮垫底 ⇒ 结构性偏重」是否成立。

### 3.1 事实

| 轮 | 实测最慢分片 | 静态预测最慢分片（同一份逐文件耗时 + 现行算法） | 是否一致 | 最大残差（占该轮均值） |
|---:|---:|---:|---|---:|
| 1 | **0** | 1 | ❌ | **52.7%** |
| 2 | 1 | 1 | ✅ | 9.5% |
| 3 | 1 | 1 | ✅ | 7.1% |

（`evidence/static-vs-observed.csv`）

### 3.2 三条独立证据

1. **最慢分片会翻转**：第 1 轮最慢是 **shard 0**（3387s），第 2/3 轮最慢是 **shard 1**
   （4217s / 4184s）。文件分配三轮**完全相同**（同 SHA、同 `find|sort -z`、同 `index mod 4`，
   产物 `files.txt` 逐字节一致，见 `baseline.md` §2）⇒ **同一批文件，第 1 轮 shard 1 只用 2632s
   （该轮四个分片里**最快**），第 2/3 轮却要用 4217/4184s**。
2. **文件级耗时本身是稳的**：同口径对比（各轮各分片的 top-50 聚合，同一测量方式）
   跨轮 Spearman 秩相关 = **0.89 ~ 0.98**（每分片 14~17 个可比文件）
   ⇒ **不是**「哪些文件慢」在漂，而是**同样这批文件、同样这些相对排名，整体变慢了**。
   （这是关键：若文件级排名都在漂，才是文件分布问题。）
3. **进度剖面显示整体性变慢**：shard 1 的 pytest 进度百分比 → 已用时间，
   第 2/3 轮相对第 1 轮**全程**都在 1.62~1.92 倍（不是某一段突然变慢）
   ⇒ 是**运行环境**层面的整体降速，不是某几个慢用例拖累。

⇒ 三条证据一致指向：**同一批文件、同样相对排名，整体墙钟变了 ⇒ 环境成分，不是文件分布。**
这与 §1 的环节归因吻合：`pg.truncate` 每次清空 151 张表，
其**单次成本**在 CI 上随环境在 324ms（shard0）~831ms（shard1）之间浮动
⇒ 同样的 5066 次调用，环境一变总耗时就变。

### 3.3 与 #238 归因的差异

#238 归档写的是「shard 1 连续两轮垫底 70 分（轮 1 仅 44 分）⇒ 结构性偏重 + 随机波动并存」。

本包复算后：
- 「随机波动并存」**成立，且是主因**（§3.2 三条证据）；
- 「结构性偏重」**不成立** —— 第 1 轮 shard 1 用 2632s，是该轮**四个分片里最快的**
  （shard0 3387s 最慢）；而分片 1 的文件集合三轮**逐字节相同**。
  若真是文件分布导致，shard 1 应当**三轮都慢**。

⇒ **「换分片算法」不能解决观察到的主要偏斜**（详见 `shard-simulation.md` §3）。

## 4. 汇总表（交给开发线 / B03 的动作项）

| # | 环节 | 单轮可省（秒） | 落在哪 | 阻却（为什么本包不改） | 归属 |
|---|---|---:|---|---|---|
| 1 | `pg.truncate` 只清写过的表 | **2461 ~ 3071** | `_pg_support.py` | 隔离语义（跨测试残留 / 真实持久化）需重新证明 | 开发线 / B03 |
| 2 | flush 合并（热点用例 200 → 1 次） | **≈ 99.5**（单用例）<br>**≈ 690**（全部） | `milvus_client.py` | **改的是被测行为**（删后可检索性） | 开发线 / 业务 |
| 3 | 种子/预热按需执行 | **≈ 579.5** | `integration/conftest.py` | 完全依附于 #1；单独做收益 ≈ 0 | 开发线 |
| 4 | 分片算法切换 | 见 `shard-simulation.md` | `ci.yml` | 偏离源是环境（§3）⇒ 治标 | **B03 定版** |

**合计上界**：①+③ 同链 ⇒ 现实上界 ≈ **3040 ~ 3650s**（占单轮 pytest 合计 **28.8% ~ 34.6%**），
但**必须**由开发线证明隔离语义不受影响。

## 5. 本节未测项

- **未在 CI 上实测**上述任何优化（只做了**离线**测算与本机**单变量**探针）；
- 「只清写过的表」的**写入追踪方案**未设计（需覆盖 151 张表 + 并发写入 + 跨测试残留）；
- 前两轮的**逐用例**归因不可得（artifact 被删）⇒ §1 的环节占比只代表 attempt 3；
- Neo4j 环节占比 0.2% ⇒ 本轮**不是**瓶颈，未深入。
