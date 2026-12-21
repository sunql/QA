---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/graph.py
  - backend/app/api/v1/vectors.py
  - backend/app/api/v1/system.py
  - backend/app/main.py
  - backend/app/config.py
  - backend/app/infrastructure/database.py
  - backend/app/infrastructure/schema_drift.py
  - backend/app/infrastructure/neo4j_client.py
  - backend/app/infrastructure/neo4j_mirror_client.py
  - backend/app/infrastructure/neo4j_write_target_guard.py
  - backend/app/infrastructure/milvus_client.py
  - backend/app/infrastructure/milvus_collections.py
  - backend/app/infrastructure/milvus_dual_write.py
  - backend/app/infrastructure/milvus_registry_v2.py
  - backend/app/infrastructure/milvus_write_lock.py
  - backend/app/infrastructure/milvus_timeouts.py
  - backend/app/infrastructure/milvus_query_helpers.py
  - backend/app/domain/graph_allowlist.py
  - backend/app/domain/id_mapping.py
  - backend/app/services/document_service.py
  - backend/app/services/ontology_service.py
  - backend/scripts/check_schema_drift.py
  - backend/scripts/backfill_milvus_embeddings.py
  - backend/scripts/reset_milvus_collections.py
  - docker/docker-compose.yml
  - docker/milvus-user.yaml
  - frontend/src/pages/Neo4jGraphPage.tsx
  - frontend/src/pages/MilvusVectorsPage.tsx
  - frontend/src/App.tsx
  - Harness/wiki/data-model.md
  - Harness/wiki/architecture.md
  - Harness/wiki/operations-runbook.md
tags: [业务域, 存储层]
---

# 存储层（PostgreSQL / Neo4j / Milvus）

> 平台三类存储的**职责边界、运维面（浏览 / 清理 / 索引状态）与跨层一致性**。
> **边界**：本条目讲「数据住在哪、谁是真源、坏了怎么看、漂移了怎么补」。
> 表结构列级 SSOT 见 [[data-model]]；本体模型语义见 [[ontology-model]]；
> 业务数据源（第四类存储）见 [[datasource-local-import]]；发布维度见 [[semantic-release]]。

## 职责切分（一句话版）

> **PG 存元数据与本体、Neo4j 存关系图、Milvus 存向量。**
> **PG 是唯一 SSOT**；Neo4j 与 Milvus 都是**可重建的镜像**，写入 best-effort、
> 失败不回滚 PG ⇒ 跨层漂移是常态，靠巡检 + 对账补齐。

| 存储 | 容器 / 端口 | 存什么 | 身份主键 | 备份 |
|---|---|---|---|---|
| PostgreSQL 16 | `qa-postgres` / **宿主 5433**（容器 5432，避 OpenMetadata 占用） | 元数据 + 本体 + 会话 + 审计 + 授权 + 业务对象目录 | PG 自增 `BIGINT` | `scripts/backup_pg.sh`（custom format） |
| Neo4j 5.23-community | `qa-neo4j` / 7474（HTTP）、7687（bolt） | 本体关系图 + 业务实体图 + 发布镜像图 | **`unified_id`**（形如 `obj:CLASS:9`），不是 PG 整数 id | `scripts/backup_neo4j.sh`（**dump + 失败必重启**） |
| Milvus 2.4.6 | `qa-milvus` / 19530（gRPC）、9091（metrics）；旁挂 etcd + MinIO | 语义向量（本体 / KPI / 文档 / Wiki / 查询） | Milvus 自增 `id`（`auto_id=True`）+ `ontology_id` 业务键 | `scripts/backup_milvus.sh`（MinIO 卷） |

★ **PG 的 5433 vs 5434**：宿主映射端口是 **5433**（容器内仍是 5432）；
`5434` 只在测试 compose 里出现，别混。详见 [[operations-runbook]]。

★ **PG 连接池参数是运行时注入的**（`backend/app/infrastructure/database.py:27-45`）：
`pool_size` / `max_overflow` 由 `system_config` 表的 `DB_POOL_SIZE` /
`DB_MAX_OVERFLOW` 行决定，在 lifespan 启动期一次性读入
（`init_db_pool_config`）；未注入时用 env 默认值。
★ **改了 `system_config` 里的池参数必须重启后端才生效**——`init_db_pool_config`
只改 module-level dict，**不重建已存在的 engine**（`:36-46`）。

★ ★ **后台任务必须自开会话**（`ownSession()`，`database.py:97-121`）：
请求失败时 `getDb` 的 except 分支 `await session.rollback()` ⇒ SQLAlchemy 的
`_restore_snapshot` 把 identity map 里**所有** state 标记 expired ⇒ 后台任务再访问
请求实体属性就触发**同步懒加载** ⇒ async 上下文里没有 `greenlet_spawn`
⇒ **`MissingGreenlet`**；except 分支再访问一次同样的属性 ⇒ 二次 MissingGreenlet，
把原始异常盖成 "During handling of the above exception, another exception occurred"
（2026-11-16 生产事故）。这是「跨层写入（向量 / 图）必须走后台任务 + 自开会话」
的根本原因。

★ **Neo4j 与 Milvus 都跑在 `qa-system` 这一个 Docker network 上** ⇒
`docker compose stop` 别用 `down`（会连坐三库）。见 [[operations-runbook]]。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 / 集合 | 说明 |
|---|---|---|---|
| `/graph`（`frontend/src/pages/Neo4jGraphPage.tsx`，`frontend/src/App.tsx:152`） | `GET /api/v1/system/graph/nodes?label=&search=` | Neo4j `:Class` / `:Property` / `:Metric` | 只读浏览节点；`search` 按 name/alias 包含过滤（不区分大小写） |
| 同上 | `GET /api/v1/system/graph/nodes/{label}/{unifiedId}/relationships` | Neo4j 出边 | 返回 `relType` / `targetUid` / `targetName` / `targetLabel` |
| 同上 | `GET /api/v1/graph/traverse`（`backend/app/api/v1/graph_traversal.py:37`） | Neo4j 多跳 | 业务图 Tab；跳数上限 5，路径数上限 1000 |
| `/vectors`（`frontend/src/pages/MilvusVectorsPage.tsx`，`frontend/src/App.tsx:153`） | `GET /api/v1/system/vectors/embeddings?type=&search=` | Milvus 四个 type-routed 集合 | **只返回元数据 + dim，不返回 1024 维向量** |
| 同上 | `GET /api/v1/system/vectors/stats` | 同上 | 按 `class` / `property` / `metric` 分组计数（**不含 kpi**） |
| — | `GET /api/v1/system/status` | PG / Neo4j / Milvus / Embedding | **四路并发健康探测**，单项 5s 超时互不拖累（`backend/app/api/v1/system.py:17`） |
| `/ontology` | `POST /api/v1/ontology/graph/sync-missing` | PG × Neo4j | **图谱对账**（admin-only）：以 PG 为真源补缺失 |
| `/ontology` | `POST /api/v1/ontology/embeddings/sync-missing` | PG × Milvus | **向量对账**（admin-only）：补缺失向量 |
| — | `python scripts/check_schema_drift.py --database-url $DATABASE_URL` | PG | **PG 内部漂移**（表 / 列 / 索引）检测，退出码可作门禁 |

★ `graph.router` 与 `vectors.router` **都挂在 `/api/v1/system` 前缀下**
（`backend/app/main.py:990` / `:994`）⇒ 端点是
`/api/v1/system/graph/*` 与 `/api/v1/system/vectors/*`，
**不是** `/api/v1/graph/*`（那个前缀是 `graph_traversal`，另一个 router）。

## 业务逻辑

### 1. PG：唯一 SSOT，且启动期就 fail-fast

★ **PG 侧的漂移在应用启动时就被挡住**：`app/main.py` 的 lifespan 调
`_checkDriftAsync`（`backend/app/infrastructure/schema_drift.py`），
有 blocking 级漂移就 fail-fast。

漂移检测粒度（`schema_drift.py:1-13`）：

1. Alembic head vs DB `alembic_version`；
2. ORM 模型表集合 vs `pg_tables` 的差集；
3. **列级**：ORM 声明 vs `information_schema.columns`；
4. **索引级**：ORM 声明 vs `pg_indexes` / `pg_index`（含列序比对）。

返回码：`0` 无 blocking；`1` 发现漂移；`2` 环境错误。

★ **blocking / warning 的划分是单一事实源**（`schema_drift.py:14-23`）：

- blocking = ORM 有、DB 没有 ⇒ 运行期必炸；
- warning = DB 多出来 ⇒ **绝不能自动删**（多为手工 DDL 残留或旧迁移遗留），
  默认只告警，CI 用 `--strict` 升级为门禁。

★ 为什么粒度要扩到列 / 索引：两库那次漂移**全部落在列 / 索引级**（prod 缺一个索引、
多 4 列），当时只比表集合 ⇒ **全程零告警**（`schema_drift.py:25-28`）。

★ **归一化是核心难点**（`schema_drift.py:30-38`）：

- PG 给每个 PK / UniqueConstraint 都建支撑索引，而 ORM 侧 `UniqueConstraint`
  通常**无名** ⇒ 只按名字比会凭空造出上百条「DB 多出索引」
  ⇒ 对约束支撑的索引改用**列集合**认亲，名字只作补充；
- 表达式索引（`lower(x)`、`x DESC`）在 DB 侧只能读到 `<expr>` ⇒ **任一侧是表达式即跳过
  列比对，绝不猜**（`ix_agent_definition_suggested_at` 这类 `DESC` 索引是 autogenerate
  的知名噪音源）。

★ **模块位置有历史教训**（`schema_drift.py:47-61`）：它与 `main.py` 是
「一对必须同版本部署的两半」。放在 `scripts/` 时 `docker cp backend/app/.` 只会带上
main.py ⇒ 容器里留下旧实现 ⇒ **两个错配方向都会让容器起不来**
（新 main + 旧模块：`AttributeError`，且在 `main.py` 的 `try/except` **之外**；
旧 main + 新模块：warning 被顶成真 ⇒ 容器直接起不来）。
⇒ 搬进 `app/` 后一次 `docker cp` 同时带上两半，错配**结构性不可能**；
`backend/scripts/check_schema_drift.py` 保留为薄 shim。

★ ★ **`alembic check` 绿 ≠ `check_schema_drift.py` 绿**：前者比的是**迁移文件推导出的
schema**，后者比的是**ORM 声明**。两者不同的场景就是真漂移。

### 2. Neo4j：图是**镜像**，且**无自动备份**

★ **节点主键是 `unified_id`，不是 PG 整数 id**（`neo4j_client.py:231-245`）。
M0 之前按 `id` 属性 MERGE，M0 之后一律 `unified_id`（`neo4j_client.py:575` / `:691` 注释）。
`unified_id` 形如 `obj:CLASS:9`（含冒号 ⇒ 调用方需 encode）。

★ **CQL 的 label / 关系类型不可参数化** ⇒ 一律走固定映射表 + 白名单：

| 白名单 | 位置 | 内容 |
|---|---|---|
| `_ALLOWED_LABELS` | `neo4j_client.py:29` | `Class` / `Property` / `Metric` / `KpiCatalog` |
| `CLASS_RELATION_TYPES` | `neo4j_client.py:59` | 由 `ClassRelationType` 枚举派生 |
| `BUSINESS_ENTITY_LABELS` / `BUSINESS_RELATION_TYPES` | `backend/app/domain/graph_allowlist.py` | 业务实体图 |

★ **图谱镜像（发布维度）用的是独立 label**（`ReleaseClass` / `ReleaseProperty` /
`ReleaseMetric` / `ReleaseKpiCatalog`，见 `backend/app/infrastructure/neo4j_mirror_client.py`）
⇒ 主图消费方 `MATCH (c:Class)` **不命中镜像** ⇒ 主图零影响。
详见 [[semantic-release]] 与 [[architecture]]。

★ ★ **Neo4j 侧没有自动备份**（`backend/app/infrastructure/neo4j_write_target_guard.py:3-8`
的原文：「Neo4j **也没有**自动备份 ⇒ 误写不可逆」）
⇒ 因此**写目标闸门**默认**只准写测试实例**：

- 测试端口白名单 = `{7688}`（`neo4j_write_target_guard.py:24`）；
- 缺省端口按 bolt 的 7687 判定（`:27`）；
- 端口按**驱动实际使用的端口**判定（`urlparse().port`），**不能用字符串切分**
  ——`rsplit(":", 1)` 会把 `bolt://localhost:7687/` 的端口读成 `7687/`
  ⇒ **闸门失效**（`:13-16`）。

★ 闸门放在**基础设施层**而不是脚本里（`:10-12`）：只写在 CLI 脚本里 ⇒ 库函数
（`neo4j_mirror_client` 的写函数）依然是「裸写」，将来物化 Job 直接调库就会继承这个洞。

★ **发布镜像台账落在 Neo4j**（`:MirrorJobState` / `:MirrorJobBatch` 两个独立 label）
⇒ **零 DDL、不部署**；但**台账不是备份**（图没了台账也没了）。

★ 备份靠 `scripts/backup_neo4j.sh`（dump，**失败必重启**：用 trap 兜底，
dump 失败 / 脚本异常退出都要重启 Neo4j）。

### 3. Milvus：向量是**镜像**，且有一堆硬不变量

#### 3.1 集合命名 **SSOT 分散在两处**（★ 易漏改）

| 文件 | 覆盖 | 内容 |
|---|---|---|
| `backend/app/infrastructure/milvus_collections.py` | **v1** | `ontology_class_embeddings` / `ontology_property_embeddings` / `ontology_metric_embeddings` / `kpi_catalog_embeddings` / `document_embeddings` / `document_embeddings_v2` |
| `backend/app/infrastructure/milvus_registry_v2.py:54-59` | **v2（治理维度）** | `ontology_class_embeddings_v2` / `ontology_property_embeddings_v2` / `ontology_metric_embeddings_v2` / `kpi_catalog_embeddings_v2` |

★ 为什么要有 SSOT 模块（`milvus_collections.py:1-13` 原文）：写入锁按**集合名**取键，
所以「type → 集合名」的映射必须**只有一处定义**。一旦这里和 `milvus_dual_write` /
`milvus_query_helpers` / `milvus_search` / `milvus_client` 各写一份字面量，
改名时就会漏改一处 ⇒ **锁会锁错集合**（写侧不再互斥 ⇒ 撞 flush 配额）
或**读侧查错集合**（向量「写成功但召回不到」）。这是 2026-11-17 生产事故的根因。

★ 该模块**不 import 任何 milvus 模块** ⇒ 无循环依赖
（`milvus_client` 与 `milvus_dual_write` 互相 import，只能有一个叶子承载映射）。

★ `embeddingCollectionForType` 对未知 type **直接抛 ValueError**（`:38-49`）——
「宁可失败，也不要把锁加到错误的集合上」。

★ **遗留字面量仍在**：`backend/app/infrastructure/milvus_client.py:53-57` 还留了
`_COLLECTION_NAME = "ontology_embeddings"` / `_QUERY_COLLECTION_NAME` /
`_WIKI_PAGE_COLLECTION_NAME`；其中 `ontology_embeddings` **已被 drop**
（Task 14 of M0-P0.4），`ensureCollection()` / `dropCollection()` 现在是
**no-op 的兼容壳**（`milvus_client.py:666-677`）。
★ `backend/app/config.py:76` 的 `milvusCollection` 默认值也还是
`"ontology_embeddings"` ⇒ **该配置项已失效**，别按它排查。
★ `backend/scripts/reset_milvus_collections.py` 仍以 `ontology_embeddings` 为
TARGETS 之一（2026-09-19 的口径）⇒ **该脚本对本体集合已失效**
（真正要清本体集合请用 `rebuildOntologyCollections`，
`backend/app/infrastructure/milvus_dual_write.py:100-110`）。

#### 3.2 ★★ `has_connection` **假活**：别名注册 ≠ 连接存活

`milvus_client._connect()`（`backend/app/infrastructure/milvus_client.py:177-202`）
的 docstring 直接写明：

> `has_connection` 只检查连接别名是否注册，**不保证连接存活**，
> 故额外用 `list_collections` 做轻量健康检查。

```python
if connections.has_connection(_connAlias()) and _connectedDbName == desiredDb:
    try:
        utility.list_collections(using=_connAlias())
        return
    except Exception:
        connections.disconnect(alias=_connAlias())
        logger.warning("Milvus 连接已失效，重新连接")
```

★ 陷阱：**光看 `has_connection()` 返回 True 就判定「Milvus 正常」是错的**。
健康判定必须落到 `list_collections`（`checkHealth()` 也是走这条路，
`milvus_client.py:150-157`）。

★ **连接按 database 维度校验**：配置的 `MILVUS_DB_NAME` 变了也要重连，否则「测试库」配置会被已缓存的默认库连接**静默吞掉**（drop 打回生产集合）（`milvus_client.py:182-183` / `:194-196`）。

★ ★ **Milvus 重启后 backend 必须跟着 recreate**（stale connection 假活雷）——
`Harness/changes/2026-12-07-release-1207-docpipe01/runbook.md:390` 原文：
「Milvus 容器若在本窗口外意外重启 ⇒ **backend / document-worker 必须跟着 recreate**」。
★ **但仓库里存在口径冲突**：`Harness/changes/2026-11-17-fix-milvus-flush-quota/deploy-prod-milvus-config.md:159`
写的是「**后端不用重启**：pymilvus 会自动重连；Milvus 重建期间（10–30s）
后端会刷连接错误日志，恢复后自愈」。
⇒ **代码层 `_connect()` 确实有自愈逻辑，但运维口径要求 recreate**。
两者的差别很可能在于「自愈只覆盖 `_connect()` 走到的路径，已经持有 `Collection`
句柄 / 长生命周期连接的路径不一定自愈」。
⚠ 待核：这两份文档哪一份是当前生产口径（应查 `Harness/wiki/operations-runbook.md`
是否有更新条目，以及最近一次 Milvus 重启后的实际处置记录）。

#### 3.3 ★★ HNSW `ef >= limit` 不变量

Milvus 服务端硬校验 `ef >= k`（k = search 的 `limit`）。ef 写死而 limit 超过它时，
Milvus **直接拒搜**（`code=65535`，`"ef(64) should be larger than k(80)"`）。
2026-11-19 线上 wiki 注入 property 召回（`limit = topK × 8 = 80`）**每轮必现**
（`backend/app/infrastructure/milvus_client.py:73-77`）。

唯一实现（`milvus_client.py:80-82`）：

```python
_HNSW_EF_FLOOR = 64
def hnswSearchParams(limit: int) -> dict[str, Any]:
    return {"metric_type": "L2", "params": {"ef": max(_HNSW_EF_FLOOR, limit)}}
```

★ **所有调用点都必须走它**（现共 6 处：`milvus_search.py:160`、
`milvus_registry_v2.py:545`、`milvus_document_search.py:226` / `:508`、
`milvus_client.py:338` / `:441`）。
★ **任何新调用点重新写死 `{"ef": 64}` ⇒ 该路径必炸**。
守护单测在 `backend/app/tests/unit/test_milvus_search_dedup.py:158-186`
（断言 `ef >= limit` 且 `hnswSearchParams(5)["params"]["ef"] == 64`）。

★ 注意 `limit` 常被放大：本体检索 `topK × _DEDUP_OVERFETCH`（`_DEDUP_OVERFETCH = 8`）
——去重要**超取**，因为 Milvus 的 limit 按「实体」计数，集合里残留同一 `ontology_id`
的多份向量会吃光 topK 窗口（`milvus_registry_v2.py:71-73`）。

#### 3.4 ★★ flush 配额 0.1 qps 与集合级写锁

★ **出厂 `quotaAndLimits.flushRate.collection.max: 0.1`** ⇒ **每集合每 10 秒只放行
1 次 flush**。本系统的向量写路径是「删一次 + 插一次 = 同集合 2 次 flush」
⇒ 批量写必然被 grpc RateLimiter 拒绝（`rate limit exceeded[rate=0.1]`），
pymilvus 重试 75 次（约 210s）。

★ **生产与 CI 都已挂覆盖配置**：`docker/milvus-user.yaml`（值 `max: 5`）
通过 compose 的 `volumes:` 挂到 `/milvus/configs/user.yaml:ro`
（`docker/docker-compose.yml:92-99`）。

★ ★ **挂上文件 ≠ 配额生效**：Milvus 是否真的读取并叠加 `user.yaml` **必须靠行为验证**
（CI 里有「Verify Milvus flush quota」步骤做连续两次 flush 的耗时断言）。
生产验证步骤见 `Harness/changes/2026-11-17-fix-milvus-flush-quota/deploy-prod-milvus-config.md` §4。

★ **CI 侧的历史后果**（`docker/milvus-user.yaml` 注释原文）：integration shard 里
`deleteWikiPageChunks()` 的 flush 排队等配额 ⇒ pytest `faulthandler_timeout(300s)` 触发
⇒ 单分片耗时 70+ 分钟 ⇒ 撞 job 的 90 分钟上限被 cancel ⇒ **merge-gate 的基线失败集合
不完整** ⇒ 门禁判 `UNUSABLE_JOBS` ⇒ 每个 PR 都要人工复跑基线才能合并。

★ **客户端排队比靠服务端拒绝兜底更可靠**（`backend/app/infrastructure/milvus_write_lock.py:14-18`）：
服务端的限流是**拒绝**而不是排队，被拒绝的请求各自重试 ⇒ 反而**互相抢**下一个令牌
⇒ N 个并发写者里必然有人饿死。把同一集合的写入在客户端串起来 ⇒ 任一时刻只有一个
flush 在飞 ⇒ pymilvus 的重试预算足够等到下一个令牌窗口 ⇒ **最终必成功**。

★ **锁粒度 = 集合**，不是全局（Milvus 令牌桶也是每集合的）
⇒ 用全局锁会把无关集合拖慢一个数量级。

★ **等锁必须有上限**（`milvus_write_lock.py:36-42`）：`WRITE_LOCK_TIMEOUT_SECONDS = 30.0`。
服务端限流是「拒绝」不是「排队」⇒ 若配额仍是出厂 0.1 qps，单次写入自身就可能占锁
约 20s（2 次 flush × 10s 令牌间隔）；没有上限时到达率一旦高于排空率，等待队列
**单调发散** ⇒ 请求永不返回（每个等待者 = 一个 asyncio 任务 + 一条 HTTP 连接
⇒ worker 被挂死），**比改前的「重试 210s 后报硬错误」更糟**。
超时抛 `MilvusWriteLockTimeout` ⇒ 调用方转成业务错误 ⇒ **有界失败**
（向量少一条可由对账补齐，worker 挂死不能自愈）。

★ `milvusWriteLocks`（多集合）按集合名**排序后依次获取** ⇒ 固定顺序 ⇒ 两个请求以
相反顺序请求同样的集合时也不会互相死锁（`milvus_write_lock.py:101-118`）。

★ **flush 必须带超时**（`backend/app/infrastructure/milvus_timeouts.py`）：
`pymilvus` 的 `Collection.flush()` **默认不设超时**（`timeout=None`）⇒ 服务端迟迟不把
segment 落成 sealed 时，调用线程会**永久阻塞**（本地实测卡在 `grpc_handler._wait_for_flushed`
半小时无进展；CI 触发 pytest faulthandler 5 分钟超时）。默认 `120s`，
可用 `MILVUS_FLUSH_TIMEOUT_SECONDS` 覆盖。

★ ★ **flush 超时 ≠ 写失败**：flush 只是「seal 段并等可见」，数据可能**已经落库**
⇒ 写路径把它当**状态未知**处理（复查后再决定补不补写），而不是直接判失败
（`milvus_timeouts.py` 的 `_FLUSH_TIMEOUT_MARKER` / `isFlushTimeoutError`）。

#### 3.5 ★★ flush 只持久化，**不保证可见**

Milvus delete buffer 走 `Proxy → DML channel → DataNode → QueryNode` 三段异步管道；
`flush()` 仅持久化（Growing → Sealed → 对象存储），**不保证 QueryNode 已加载并应用
delta binlog**。实测在 collection 默认 Bounded（5s 容忍窗口）下，
per-request `consistency_level="Strong"` **不能**立即看到 delete 后状态
（2026-09-27 实测，`milvus_client.py:524-534`）。

`refreshCollection`（release + load）能强制 QueryNode 重装 segment + delta binlog，
delete 立即可见（实测 < 3s）。**代价**：release 与 load 之间该集合处于**未加载**状态
（约 2-3s）⇒ 该窗口内针对该集合的检索拿不到正常结果 ⇒ **必须在维护窗口执行**
⇒ **仅用于一次性维护脚本与集成测试的 delete-then-query 验证场景，不用于在线业务路径**。
★ **批量 delete 在本部署下不可靠**（`milvus_dual_write.py:103-107`）：删除要
release+load 才可见 ⇒ 残留重复行就是这么攒出来的——2026-09-30 实测 32 个类被堆成
98 行 / 3642 个属性被堆成 10926 行，**检索 topK 窗口被重复项吃光**，
多步 NL2SQL 全线失败。这就是 `rebuildOntologyCollections` 存在的理由：
**drop + 重建**（而不是逐条删），且这是「以 PG 为真源收敛」的唯一路径
（仅 `scripts/backfill_milvus_embeddings.py --cleanup` 使用）。
★ **「取全量」必须走 query_iterator 分批**（`milvus_client.py:60-63`）：`_MILVUS_QUERY_PAGE = 16384` 是服务端 `query(limit=...)` 上限，**超过会被服务端静默截断（不报错）** ⇒ `query` 只用于 expr 已收敛到小结果集的读取。
★ **可选集合 vs 严格集合**（`milvus_client.py:251-269` `hasEmbeddingCollection`）：
`Collection(name)` 在集合不存在时抛 `SchemaNotReadyException` ⇒ 全局读路径
（`typeFilter=None` 的检索扇出、`listEmbeddingsAcross3Collections`）会扫所有集合
⇒ KPI 集合在第一次写入前根本不存在 ⇒ **必须先探存在性**。
既有三集合（class/property/metric）保持**严格语义**：缺失仍照旧抛。

#### 3.6 ★ v1 / v2 双写与「dual write」命名陷阱

`milvus_dual_write.insertEmbeddingsDual` 里的 "dual write" 是**早期「单集合 →
按类型拆三集合」的迁移遗留命名**，**不是** v1/v2 双写
（`backend/app/infrastructure/milvus_registry_v2.py:26-29` 原文）。

真正的 v2 是**带治理维度的新集合**（`milvus_registry_v2.py:1-15`）：

| 字段 | 类型 | 语义 |
|---|---|---|
| `domain_codes` | ARRAY\<VARCHAR\> | 主域 + 附域；`[]` = 未归域 |
| `entity_type` | VARCHAR | 业务对象码；`""` = 非 BO 头类 |
| `org_codes` | ARRAY\<VARCHAR\> | 组织码；`[]` = 无组织 |
| `valid_from` / `valid_to` | INT64 | epoch 毫秒；`0` = 自始 / 长期有效 |
| `release_id` | INT64 | 语义发布 id；`0` = 无激活发布 |

★ **为什么是新集合而不是改 v1**：Milvus 2.4.6 的 `add_collection_field` 不可靠 ⇒ 新建集合 + 全量回填最稳；v1 保持不动、与之并存 ⇒ **回退只需关开关，不需要回滚数据**。

★ **表达式约束（2026-11-15 本地 2.4.6 实测，不是推测）**（`milvus_registry_v2.py:17-23`）：

- ARRAY 字段上 `in [...]` / `like "X"` **直接 query plan 解析失败**
  ⇒ 多值维度只能用 `array_contains(f, "X") or ...`；
- **`not array_contains(f, "X")` 会命中空数组行** ⇒ 排除语义必须**显式枚举允许域**，
  否定式会让未归域的行漏进来；
- 空数组是**合法值**（`enable_dynamic_field=false` 下缺字段写不进去）。

★ **本体类 id 作用域的三态**（`milvus_client.py:121-147` `buildClassIdScopeExpr`）：
`None` = 不限；**空集 = deny-all**（逻辑恒假式 `ontology_id < 0 and ontology_id >= 0`）；
非空 = `ontology_id in [...]`。
★ **不能用空 IN 列表表达「空作用域」**——那不是合法表达式，会让整次检索报错。
★ **空集 ≠ 不限**：把「本数据源没有类」误读成「全局都能看」是真实事故形态。
★ 作用域**只适用于本体类集合**：Milvus 的 `ontology_id` 在类 / 属性之间**共用 id 序列**
⇒ 把 class 的 id 集套到 property 集合上会误伤。

### 4. 跨层一致性：漂移是**常态**，补偿手段有三类

#### 4.1 写路径的固有漂移

本体 / KPI / 文档写路径一律是「**PG 先，图/向量后**」，后两者 **best-effort**
（失败只记 warning，不回滚 PG）。详见 [[ontology-model]] 的「双写」节。

#### 4.2 ★ 对账端点（admin-only，只补不删）

| 端点 | 覆盖 | 语义 |
|---|---|---|
| `POST /api/v1/ontology/graph/sync-missing` | Neo4j 节点 + JOIN 边 + 语义关系边 | 以 PG 为真源**补缺失**；**不删陈旧**；单条失败聚合进 `failures` 不中断 |
| `POST /api/v1/ontology/embeddings/sync-missing` | Milvus class/property/metric 向量 | 补 PG 有而 Milvus 缺失的**未软删**实体 |

★ ★ **「只补不删」是硬限制**：孤儿向量 / 陈旧图节点**不会被自动回收**
⇒ 必须靠服务层的删除路径（带实体锁）清理。绕过服务直写 PG ⇒ 残留永久滞留。

#### 4.3 ★ 脚本层巡检 / 重建

| 脚本 | 用途 |
|---|---|
| `backend/scripts/check_schema_drift.py` | PG 内部漂移（表 / 列 / 索引），退出码可作 CI 门禁 |
| `backend/scripts/backfill_milvus_embeddings.py` | 以 PG 为真源回填 / 重建本体向量（含 `--cleanup` 的 drop+重建路径） |
| `backend/scripts/backfill_milvus_external_id.py` / `backfill_neo4j_external_id.py` | 回填两侧的 `external_id` / `unified_id` |
| `backend/scripts/reconcile_milvus_id_mapping.py` / `reconcile_neo4j_id_mapping.py` / `backfill_id_mapping.py` | 身份中枢 `id_mapping` 与两侧的对账 / 回填 |
| `backend/scripts/backfill_registry_v2.py` / `backfill_document_embeddings_v2.py` | v2 治理维度集合 / 文档 v2 影子集合回填 |
| `backend/scripts/diag_milvus_embedding_state.py` | 诊断集合状态（⚠️ 仍调 `ensureCollection()`，对已 drop 的 legacy 集合会返回 `None`） |
| `backend/scripts/reset_milvus_collections.py` | 业务向量 drop（⚠️ TARGETS 仍是 2026-09-19 口径，见 3.1） |
| `backend/scripts/verify_graph_mirror.py` / `semantic_graph_mirror_realdata.py` | 发布镜像一致性校验 / 真数据物化 |

#### 4.4 ★ 跨层删除的**顺序红线**（以删文档为例）

`deleteDocument` 的清理动作在 `backend/app/services/document_service.py`：

- **Milvus v1**：`deleteDocumentChunks`；
- **Milvus v2 影子**（`_deleteV2ShadowChunks`，`:86-123`）：v2 的删除契约只到 **run 级**
  ⇒ 以 `document_id` 直查 v2 反查全部 `index_run`（**含哨兵 run**）⇒ 逐 run 精确删除。
  ★ 批量导入路径实测每文档残留 42 条 v2 影子，且内联哨兵 run（`version_id` NULL）
  在 DB 侧无法追链；
- **Neo4j**（`_deleteGraphContracts`，`:125-181`）：★ **顺序是红线**——
  **先撤证据边、再删 Contract 锚点**。Contract 节点用 `DETACH DELETE` 删除，
  会连带清掉其上残余边；若先删锚点，证据边已随节点消失 ⇒ 事实计数永不回减、
  空事实无法回收（测试 `test_delete_document_withdraws_only_its_fact_evidence` 锁定）。

★ **图侧清理有开关** `DOCUMENT_GRAPH_CLEANUP_ENABLED`（默认开 = 生产行为）
⇒ 关闭则完全不碰 Neo4j（`document_service.py:74` / `:150-151`）。
★ ★ **该开关读 `os.environ` 而不是 `getSettings()`**：`getSettings` 是 `lru_cache`，
其 Settings 对象在 `app/tests/conftest.py` 写 env **之前**就固化了
⇒ 走 Settings 读不到 conftest 的覆盖值（实测 `KPI_SYNC_ENABLED=false` 在设了
`TEST_DATABASE_URL` 时永远读不到）。同理 Neo4j URI 隔离也靠 env +
`getSettings.cache_clear()` 才生效（`document_service.py:153-158`）。
★ **为什么要这个开关**：unit / services 作用域没有 Neo4j 隔离夹具 ⇒ 被测代码连的是
**app 侧配置**（默认 `bolt://localhost:7687` = 本机生产实例）⇒ 不关就有
「拿生产图谱当靶子删」的风险（2026-10-03 事故同款）。
★ **失败一律 warning 不阻塞 DB 删除**（`document_service.py:167`）⇒ 跨层清理失败
**不会**让删文档失败，但会留残留。

### 5. 健康探测：`GET /api/v1/system/status` 是三库的唯一统一探针

`backend/app/services/service_status_service.py` 对四个核心依赖做**真实连通性探测**
（不是读配置、不是 ping 端口）：

| 依赖 | 探测方式 | 位置 |
|---|---|---|
| PostgreSQL | `SELECT 1`（async 引擎连接） | `service_status_service.py:103-106` |
| Neo4j | `driver.verify_connectivity()` | `:142-143` |
| Milvus | `milvus_client.checkHealth()` → `list_collections` | `:150-157` / `milvus_client.py:150-157` |
| Embedding | `GET {base_url}/models` | `:176+` |

★ **Milvus 的探针走的是 `list_collections`（即「连接真活」那一层）**，
不是 `has_connection` ⇒ 该端点的 `milvus: up` 是可信的。
★ **Neo4j 的探针是 `verify_connectivity()`** ⇒ 也是真连通。
★ **单项硬超时 5s**（`SERVICE_CHECK_TIMEOUT_SECONDS`，`:38`），**单项挂不拖垮整体**
（四路并发 + 各自捕获异常返回，不向上抛）。
★ ★ **阻塞式探测（Neo4j / Milvus SDK）走专用线程池**
（`_PROBE_EXECUTOR = ThreadPoolExecutor(max_workers=4)`，`:44`）：
`to_thread` 无法杀死线程 ⇒ 超时只中断 `await`，底层线程会继续跑完 SDK 自身超时；
独立小池把「挂死的探测线程」隔离在状态页内，不占满应用默认线程池
（`min(32, cpu+4)`）导致其他 `to_thread` 调用饿死。
★ **错误信息脱敏**：失败时响应只返回通用文案 + 端点，**完整异常只写服务端日志**
（`_checkFailedDetail`，`:76-83`）——原始异常消息可能含数据库用户名、内网主机、
完整 URL 等敏感信息，不宜直出。端点展示也剥掉 URL 内嵌凭据（`_sanitizeEndpoint`，`:56-73`）。

### 6. 浏览器页面的能力边界

- `/graph` 的 label 只有 `Class` / `Property` / `Metric` 三个（`backend/app/api/v1/graph.py:18`
  `_VALID_LABELS`），传别的 ⇒ **422**；页面上第四个 Tab「业务图」**不加载节点列表**
  （后端白名单不认），直接渲染多跳遍历面板（`frontend/src/pages/Neo4jGraphPage.tsx:60-61` / `:137-138`）。
- `/vectors` **只返回元数据 + `dim`**，不返回向量本体（`backend/app/api/v1/vectors.py:47-58`）。
  ★ `dim` 取自 `milvus_client._DIM`（1024，bge-m3）——因为读路径只取元数据
  （不取 1024 维向量，避免 N×1024 float 拉回内存）⇒ **不能用 `len(r["embedding"])`**
  （会 KeyError 500）。
- ★ **kpi 向量在 `/vectors` 里是「半可见」的**：底层读函数
  `listEmbeddingsAcross3Collections`（`backend/app/infrastructure/milvus_query_helpers.py:105-123`）
  **实际读 4 个集合**（class / property / metric / **kpi**），函数名保留
  「Across3Collections」只是因为诊断 API 与 backfill 脚本按此名导入
  （改名会打断它们）。
  ⇒ **不传 `type` 时列表里会出现 kpi 行**，但：
  - `type` 过滤器只允许 `class|property|metric`（`backend/app/api/v1/vectors.py:17`）
    ⇒ **kpi 无法被 `type=kpi` 单独筛出**；
  - `/vectors/stats` 的 `_stats` 也只统计这三种（`vectors.py:20-21`）
    ⇒ **kpi 向量数在 stats 里恒为 0**。

### `/vectors` 列表页的分页口径（2026-12-21 归一）

- **客户端分页**：后端 `GET /api/v1/system/vectors/embeddings` **返回全部匹配行**
  （无 limit / 无分页参数，`backend/app/api/v1/vectors.py:24-44`）
  ⇒ 前端一次拿全量再翻页，**不是服务端分页**。
- 分页控件走**仓库通用模板** `useTablePagination()`（`10/20/50/100` 档位、默认 20、
  带总条数与快速跳页）⇒ 口径与其它列表页一致；过滤条件（类型 / 搜索）变化时
  `setPage(1)` 回第 1 页并**保留**用户选的页大小。
- ⚠️ **别在该页注释里写 `pagination={{` 字面量**：分页守卫是纯源码正则扫描
  （`frontend/src/tests/listPaginationTemplate.test.ts`），注释里的字面量同样会被
  判成「残留硬编码分页」⇒ 详见
  [前端列表分页规范](../../rules/前端列表分页规范.md) 的「注释里写字面量同样会被判违规」。
- 同族的 `Neo4jGraphPage` **仍在白名单**（图数据量大、取数逻辑特殊）⇒ 未归一。

## 架构与数据流

```
┌─────────────────────────────────────────────────────────────────────┐
│ PostgreSQL（SSOT）                                                │
│   data_source / schema_cache / ontology_* / id_mapping /           │
│   session_* / audit / permission_grant / kpi_catalog / document_*  │
│   ← Alembic 迁移；启动期 check_schema_drift fail-fast              │
└───────────┬──────────────────────────────────────┬──────────────────┘
            │ best-effort 写入（失败不回滚 PG）      │ best-effort
            ▼                                      ▼
┌──────────────────────────┐        ┌──────────────────────────────────┐
│ Neo4j（关系图）           │        │ Milvus（向量）                    │
│  :Class/:Property/:Metric │        │  ontology_*_embeddings（v1）     │
│  :Release*（发布镜像）     │        │  *_v2（治理维度）                │
│  业务实体图（白名单 label）  │        │  document_embeddings{,_v2}      │
│  键 = unified_id          │        │  wiki_page_embeddings           │
│  ★ 无自动备份 ⇒ 写目标闸门  │        │  query_embeddings               │
└───────────┬──────────────┘        └────────────┬─────────────────────┘
            │  只读浏览页 /graph                  │  只读浏览页 /vectors
            │  GET /api/v1/system/graph/*        │  GET /api/v1/system/vectors/*
            │  GET /api/v1/graph/traverse        │
            └──────────────┬─────────────────────┘
                           ▼  补偿：sync-missing 端点（只补不删）
                              + scripts/（回填 / 对账 / 重建）
```

## 接口契约

### 鉴权

`graph.router` / `vectors.router` 都带 `dependencies=[Depends(getCurrentUser)]`
（`backend/app/api/v1/graph.py:16` / `backend/app/api/v1/vectors.py:15`），
挂载时再叠 `mustChangePasswordGuard` + `rateLimitDep` + `getDataAccessScope`
（`backend/app/main.py:990` / `:994`）。

★ **图与向量的浏览端点是「登录即可读」**，没有按对象 / 集合的细粒度 ACL
⇒ 任何登录用户都能列出全部本体类名与向量条目。

### 幂等 / 错误码

| 端点 | 行为 |
|---|---|
| `GET /system/graph/nodes` | 幂等只读；label 不在白名单 ⇒ **422** |
| `GET /system/graph/nodes/{label}/{unifiedId}/relationships` | Neo4j 异常 ⇒ **500**（`detail=str(exc)`） |
| `GET /system/vectors/embeddings` | type 不在 `class/property/metric` ⇒ **422** |
| `GET /system/vectors/stats` | Milvus 异常 ⇒ **500** |
| `POST /ontology/graph/sync-missing` | 幂等补缺；单条失败聚合进 `failures`，整体仍 200 |
| `POST /ontology/embeddings/sync-missing` | 同上 |

★ `unifiedId` 含冒号 ⇒ **调用方必须 URL encode**（`backend/app/api/v1/graph.py:65`）。
## 规则与约束

1. **PG 是唯一 SSOT**；Neo4j / Milvus 是**可重建镜像**，写入 best-effort。
2. **对账只补不删** ⇒ 孤儿向量 / 陈旧图节点必须靠服务层删除清理。
3. **Milvus 健康判定必须落到 `list_collections`**（`has_connection` 只查别名注册）。
4. **Milvus 集合命名 SSOT 分散在两处**（v1 在 `milvus_collections.py`，v2 在
   `milvus_registry_v2.py`）⇒ 改名必须同改两处 + `milvus_write_lock` 的键。
5. **HNSW `ef = max(64, limit)`** 是硬不变量；新调用点禁止写死 `{"ef": 64}`。
6. **flush 配额出厂 0.1 qps**，生产 / CI 靠 `docker/milvus-user.yaml` 覆盖为 5
   ⇒ **挂文件不等于生效，必须行为验证**。
7. **集合级写锁等锁上限 30s**，超时抛 `MilvusWriteLockTimeout` ⇒ 有界失败。
8. **flush 必须带超时**（默认 120s）；**flush 超时 = 状态未知**，不是写失败。
9. **flush 只持久化不保证可见** ⇒ delete 后立即查可能仍见旧行；
   `release + load` 只在维护窗口用。
10. **取全量必须走 query_iterator 分批**（`query(limit=)` 超 16384 被静默截断）。
11. **Neo4j 无自动备份** ⇒ 写目标闸门默认只准写测试端口 7688；
    端口按 `urlparse().port` 判定（不能用字符串切分）。
12. **发布镜像用独立 label** ⇒ 主图消费方不命中镜像。
13. **跨层删除顺序**：先撤证据边、再删锚点（删文档场景）。
14. **`DOCUMENT_GRAPH_CLEANUP_ENABLED` 默认开**；读 `os.environ` 而非 `getSettings()`。
15. **`alembic check` 绿 ≠ drift 检查绿**（前者比迁移推导，后者比 ORM 声明）。
16. **本体类 id 作用域空集 = deny-all**，不是「不限」。

### 已知缺口

- ⚠ **Milvus 重启后的 backend 处置口径在仓库内冲突**（见 3.2）——
  一份 runbook 要求 recreate，另一份说不用重启。
- ⚠ **集合命名 SSOT 未真正统一**：v1 与 v2 各有一处，加 `milvus_client` 里的遗留字面量
  与 `config.milvusCollection`（已失效）。
- ⚠ **`reset_milvus_collections.py` 与 `diag_milvus_embedding_state.py` 仍按 legacy
  单集合口径写**，对本体四集合已失效。
- ⚠ **`Harness/wiki/data-model.md` 的「本体图（Neo4j）」与「向量库（Milvus）」两节已过时**
  ——那里写的节点属性是 `id`（现为 `unified_id`）、向量集合写的是单集合
  `ontology_embeddings`（现已拆为四个 type-routed 集合 + v2 + document + wiki）。
  本条目以代码为准；⚠ 该过时段落**不在本次修改范围**（既有条目禁改）。
- ⚠ **图与向量浏览端点无细粒度 ACL**（登录即可全量列举）；**对账不删陈旧** ⇒ 脏数据只能人工介入。
- ⚠ **`check_schema_drift.py` 的 warning 默认不阻断** ⇒ DB 多余对象会长期积累。

## 相关条目

- [[data-model]] — 元数据库 / 本体表的列级 SSOT（★ 其 Neo4j / Milvus 两节已过时）。
- [[architecture]] — 分层、部署拓扑、发布维度（语义发布 / 图谱镜像）与写目标闸门。
- [[operations-runbook]] — 三库端口、备份脚本、Milvus 配额覆盖与验证、
  生产镜像传输目录、迁移与回滚。
- [[ontology-model]] — 本体模型本身；双写目标端（Neo4j 节点 / Milvus 向量）的语义。
- [[datasource-local-import]] — 第四类存储（业务库）；schema 缓存与本体漂移校验。
- [[semantic-release]] — 发布维度的图谱镜像（独立 label）与 Milvus `release_id` 过滤。
- [[data-permission]] — 库侧只读账号与表级权限（跨库读写的另一半）。
- [[audit-log-system]] — 跨层写操作的审计落点。
- [[api-reference]] — 全站 API 契约与统一信封。
- [[config-reference]] — `NEO4J_*` / `MILVUS_*` / `QUERY_*` 等环境变量。
- [[admin-console-observability]] — 管理面观测与看板（本条目的运维面邻居）。
- [[model-embedding-governance]] — 向量模型与嵌入治理（维度 / 集合 schema 的上游约束）。
- [[ontology-discovery]] — 发现域的元数据快照（PG 侧）与本体的关系。
- [变更 SSOT：Milvus flush 配额修复](../changes/2026-11-17-fix-milvus-flush-quota/summary.md)
- [变更 SSOT：Milvus 配额生产部署与验证](../changes/2026-11-17-fix-milvus-flush-quota/deploy-prod-milvus-config.md)
- [变更 SSOT：Milvus 删除可见性](../changes/2026-11-07-milvus-backfill-delete-visibility/summary.md)
- [变更 SSOT：文档管线发版 runbook（Milvus 重启 ⇒ backend recreate）](../changes/2026-12-07-release-1207-docpipe01/runbook.md)
