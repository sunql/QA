# 本体向量召回永久降级 —— 根因、证据与处置（2026-12-21）

- 现象：前端固定显示「数据表智能召回暂不可用，本次已按数仓分层顺序选取数据表（张数受召回窗口上限约束），回答准确性可能受影响。」
- 影响：本体类召回 100% 走降级路径（`_fallbackRecall`）⇒ 送进 LLM 的 schema 是「分层顺序截断」而非「语义相关子集」⇒ 答非所问风险高
- 严重度：P0（静默降级：不报错，但答案质量无保障）

## 一、故障链（实测栈逐层印证）

```
提问 → 意图=QUERY → 本体类召回 chat_recall._recallRelevantClasses
  → searchByKeyword（向量检索）
  → 开关 ENABLE_SEMANTIC_REGISTRY_RAG=on（生产与本地 compose 均开）
  → _searchV2 → v2 集合缺失 → degradedReason="v2_missing" → _fallbackToV1
  → v1 集合 ontology_class_embeddings 也不存在
  → pymilvus SchemaNotReadyException (code=1, "Collection 'ontology_class_embeddings' not exist")
  → v1 路径无 try/except ⇒ 异常冒泡
  → chat_recall except Exception → reason="search_error"
  → _fallbackRecall（mode="fallback"）⇒ 前端固定告警
```

日志（`docker logs qa-backend | grep "本体类回退降级"`）：

```
WARNING:app.services.chat_recall:本体类回退降级 reason=search_error total=46 kept=26 odsFiltered=20 truncated=False
```

## 二、根因（两层，缺一不可）

### 根因 A：seed 不触发向量同步 ⇒ 集合从不被创建

- `backend/seed_ontology.py` 全是 `session.add(obj)`，**零处** Milvus/向量调用；
- 启动期（`app/main.py`）**无** `ensureClassCollection` / `syncMissingClassEmbeddings`；
- 唯一能「建集合 + 回填」的生产入口是 admin API
  `POST /api/v1/ontology/embeddings/sync-missing`（**手工调**）；
- ⇒ **任何用 seed 建出来的环境，在跑过回填之前必然降级**（确定性复现，非偶发）。

旁证：`scripts/milvus_write_target_guard.py` 文件头记录 **2026-11-07 实测生产
`ontology_class_embeddings` 50 行 / `ontology_property_embeddings` 3743 行**
⇒ 生产**曾经**有向量；之后被清空（`reset_milvus_collections.py` /
`backfill --cleanup` 的 drop / 数据卷重建）且**没有任何自愈机制**。

### 根因 B：服务端 2.4.6 × 客户端 pymilvus 3.0.1 ⇒ 新建集合加载不起来

- 服务端：`docker/docker-compose.yml` → `image: milvusdb/milvus:v2.4.6`（2023）
- 客户端：`uv.lock` → `pymilvus 3.0.1`（由 `pyproject.toml` 的 `pymilvus>=2.4.0`
  **下限约束**解析到 3.x 大版本）
- 实测（本地真实栈，逐项排除）：
  | 实验 | 结果 |
  |---|---|
  | 空集合 `create_index` → `load()` | **挂死 180s**（exit 124） |
  | 插入 1 行 → `load()` | 仍挂死 |
  | 插入 1 行 → `flush()` → `load(_async=True)` | `loading_progress` 恒 **0%**（60s 不动），search 抛 `code=103` |
  | 索引状态 | **3s 内 Finished** ⇒ 索引不是阻塞点 |
  | 重启 Milvus 后重试 load | 仍 0% ⇒ 不是启动竞态 |
  | 已存在的集合（`document_embeddings`）search | **正常**（100% loaded）⇒ 读路径没问题，只有「加载新集合」坏 |
  | 服务端日志 | `create channel task` 每 200ms 无限重试，`[from=-1] [to=4]` ⇒ 副本被分配到**不存在的节点 4** ⇒ 任务永不完成 |
- ⇒ **客户端大版本与服务端大版本错配**：3.x 客户端的 `load()` 会轮询
  `GetLoadingProgress`，与 2.4.6 的返回语义不兼容（同步 load 挂死）；即便用
  `_async=True` 绕过客户端等待，**服务端侧的 channel 分配依然失败**。
- ⇒ 已存在的集合能 search，是因为它们的「已加载」状态在服务端持久化，
  **与当前客户端无关**；一旦需要 `release + load`（`refreshCollection`）同样会挂。

## 三、附带发现（独立缺陷，非本次故障原因，但放大症状）

| # | 缺陷 | 位置 | 后果 |
|---|---|---|---|
| F1 | `searchRegistryEmbeddings` 承诺「**永不抛异常**」，但**只有 v2 路径**兑现；`_searchV1`（:201）与 `_fallbackToV1`（:309）裸调 `_routedSearch` | `app/services/semantic_registry_rag_gate.py` | 任何 Milvus 异常被放大成「**每次**提问都降级」，而不是「一次降级 + `degradedReason=v1_error`」 |
| F2 | 启动期无「本体向量集合缺失」硬闸；`registryRagReadiness()` 已存在且注释自陈「排查成本极高」，但没接到启动期 | `app/main.py` / `semantic_registry_rag_gate.py:99` | 集合全缺时系统照常启动、照常服务，只有用户提问才暴露 |
| F3 | 前端「补同步缺失向量」漏传长超时（吃默认 30s），而同类长操作 `syncMissingGraph` / `backfillRelations` 都传了 280s | `frontend/src/api/ontology.ts` | 按钮必报超时，**但后端 handler 不随客户端断开被取消** ⇒ 「看起来失败其实已写入」，误导排查 |
| F4 | `_ensureEmbeddingIndex` 发起 `create_index` 后不等待索引 Finished；`_ensureCollection` 随即 `load()` | `app/infrastructure/milvus_client.py:211,248` | 即使版本对齐，「建集合→立即 load」仍是竞态 |

## 四、本次交付

| 交付 | 位置 | 状态 |
|---|---|---|
| F3 前端超时修复 + 守卫测试 | `frontend/src/api/ontology.ts` + `frontend/src/tests/ontologyBatchApiTimeout.test.ts` | ✅ 已修（RED→GREEN，7/7） |
| seed 后建集合+回填脚本 | `backend/scripts/sync_ontology_vectors.py` | ✅ 已写（12 条单测通过） |
| 脚本单测 | `backend/app/tests/unit/test_sync_ontology_vectors_script.py` | ✅ 12/12 |
| 部署流程纳入 seed 清单 | `Harness/rules/部署与访问规范.md` §5.1.1 | ✅ 已写 |
| 根因 B 的根治（版本对齐） | — | ❌ **待决策**（见下） |

## 五、待决策：根因 B 怎么修（**必须先决策再动手**）

三条路，影响面依次增大：

| 方案 | 动作 | 影响面 | 风险 |
|---|---|---|---|
| **S1 降客户端** | `pymilvus>=2.4.0,<3` + 重新 `uv lock` | uv.lock / 镜像 / CI 基线；**服务端不动** ⇒ 生产无需改 | 3.x 才有的 API 要回退（如 `index_building_progress` 返回形态、ORM 弃用告警）；需回归 Milvus 相关用例 |
| **S2 升服务端** | Milvus 镜像 → 2.5.x 或 3.x | 生产 compose + 数据卷迁移 + **所有既有集合的兼容性**（`document_embeddings` 等已 loaded 的集合在升级后能否继续用） | **高**：Milvus 无自动备份（见 `scripts/milvus_write_target_guard.py` 文件头）；生产升级需停机窗口 + 备份方案 |
| **S3 服务端不动 + 客户端补丁** | 保留 3.x 客户端，改 `_ensureCollection` / `_searchCollection`：**不调 `collection.load()`**（依赖服务端自动加载）+ load 加超时与重试 | 改核心基础设施，影响**所有**集合与在线检索路径 | 中：需要确认「服务端自动加载」在 2.4.6 上对新建集合成立（当前证据是**不成立** ⇒ S3 可能直接无效） |

**倾向 S1**：根因是版本错配，客户端降级是最小爆炸半径的修法；服务端 2.4.6 不动 ⇒
生产无需停机、无需动数据卷。

**前置**：无论哪条路，都要先确认生产镜像里的 pymilvus 版本（生产镜像早于本地
`uv.lock` 更新，实际版本可能不同）——这决定根因 B 在生产是否同样成立。

## 六、复现与自检命令

```bash
# 1. 看降级原因（一行定性）
docker logs qa-backend 2>&1 | grep "本体类回退降级" | tail -3

# 2. 看集合是否存在
docker exec qa-backend python3 -c "
from app.infrastructure import milvus_client as m
m._connect()
for n in ['ontology_class_embeddings','ontology_property_embeddings','ontology_metric_embeddings',
          'ontology_class_embeddings_v2']:
    print(n, m.hasEmbeddingCollection(n))
"

# 3. 看服务端/客户端版本是否错配
docker exec qa-milvus sh -c 'grep -i version /milvus/configs/milvus.yaml | head -2'
docker exec qa-backend python3 -c "import pymilvus; print(pymilvus.__version__)"

# 4. 回填（受阻塞前，先跑 dry-run 看缺口）
docker exec qa-backend python scripts/sync_ontology_vectors.py --dry-run --allow-prod
```

## 相关条目

- [[platform-storage-layers]] — PG / Neo4j / Milvus 三存储职责与运维面
- [[ontology-model]] — 本体模型与向量双写
- [[model-embedding-governance]] — 嵌入供应商与维度守卫
- [[document-pipeline]] — 文档向量链路（已 loaded 的集合为何仍可用）
- [[operations-runbook]] — 部署/回滚/备份
