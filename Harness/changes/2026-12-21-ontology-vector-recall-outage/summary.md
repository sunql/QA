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

### 根因 B：Milvus **实例损坏**（etcd/minio 持久状态）⇒ 新建集合拿不到 channel ⇒ load 永久挂住

> ⚠️ **2026-12-21 21:45 修正**：本节初版判为「客户端 3.0.1 × 服务端 2.4.6 版本错配」，
> **该判定被实测推翻**。真因是**实例损坏**。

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
  | `docker restart qa-milvus` 后重试 load | 仍 0% ⇒ **不是启动竞态**（restart 没用） |
  | 已存在的集合（`document_embeddings`）search | **正常**（100% loaded）⇒ 读路径没问题，只有「加载新集合」坏 |
  | 服务端日志 | `create channel task` 每 200ms 无限重试，`[from=-1] [to=4]`；`process tasks related to node done` 显示 `channelTaskNum=20` **卡在处理中永不完成**；`failed to subscribe channel ... rpc error: code = Canceled` + `target doesn't contain this channel: channel reduplicates` |
- ⇒ **QueryCoord 的 channel 任务队列被堵死**（etcd/minio 里的持久状态损坏）⇒
  新集合永远拿不到 DML channel ⇒ 无法 load ⇒ **新集合即使建出来也不可用**。
- ⇒ **解药（已实证）**：清三卷（`milvus_data` / `milvus_etcd` / `milvus_minio`）+ 重建
  ⇒ 健康实例上 `load()` **0.4s 返回**、search 命中。
- ⇒ 该故障签名与仓内既有记录一致（`qa-system-milvus-local-reset-procedure`）：
  「`Collection.load()` 永久挂住（连新建的空集合都 load 不上去）⇒ 不是集合数据坏了，
  是实例坏了（restart milvus / milvus-etcd / milvus-minio **都没用**）」。

**⇒ 版本错配的处置（预防性加固，非解药）**：
降级到 `pymilvus 2.4.15` 后，在**损坏实例**上 `load()` 同样挂死（exit 124）；
但在**健康实例**上 `pymilvus 3.0.1` 与 `2.4.15` **都正常**（load 0.4s / 0.6s，
search 均命中）⇒ 版本不是决定因素。
保留降级的理由只剩「客户端与服务端 minor 对齐 = 官方支持配对 + 仓库代码本就是 2.x API 风格」，
定位为**预防性加固**，不写成根因修复。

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
| 客户端对齐服务端 minor（预防性加固） | `backend/pyproject.toml` + `uv.lock` | ✅ 已做（pymilvus 2.4.15 + `setuptools<81`）——**非根因修复** |
| 本地实例复位（清三卷 + 重建向量） | 操作记录见 §六 | ✅ 已做（load 0.4s / search 命中） |

### 依赖变更的连带影响（S1 落地时必须一起交代）

| 项 | 影响 |
|---|---|
| `pymilvus 3.0.1 → 2.4.15` | 服务端 `milvus v2.4.6` 不动 ⇒ **客户端与服务端 minor 对齐**（官方支持配对）。健康实例上两者实测均可正常 load（0.4s / 0.6s）⇒ 本次变更**不是修 bug，是消除版本错配隐患** |
| `grpcio 1.83.0 → 1.67.1` | pymilvus 2.4.15 的传递依赖约束；无删除包 |
| 新增 `milvus-lite` / `ujson` / `setuptools` | pymilvus 2.4.15 的依赖 |
| **`setuptools<81` 额外约束** | pymilvus 2.4.x 在 import 期 `from pkg_resources import ...`，而 setuptools ≥84 已移除该模块 ⇒ 不封顶则 `import pymilvus` 直接 `ModuleNotFoundError` |
| **⚠️ CI 面守卫** | `backend/pyproject.toml`（任意深度）与 `backend/uv.lock` **都在 `ci_surface` 清单里** ⇒ 本 PR 会触发 `CI_SURFACE_CHANGED`（退出码 **6**，不是 5）⇒ 推 PR 时须显式 `--allow-ci-changes` 豁免（守卫的设计意图正是「改了依赖 ⇒ 失败集合不可比 ⇒ 须人工确认」）。**不可自行静默豁免** |

## 五、根因 B 的处置（已定案）

**实例损坏 ⇒ 清三卷复位**（本地已实证）。流程见
`qa-system-milvus-local-reset-procedure` 与 §六；**`docker restart` 没用**
（QueryCoord 的 channel 任务队列是 etcd 持久状态，重启不解）。

**生产同款处置**：需要先确认两件事，缺一不可：
1. 生产镜像里的 **pymilvus 版本**（生产镜像早于本地 `uv.lock` 更新，实际可能仍是 3.0.1）；
2. 生产 Milvus 的 **channel 任务队列**是否也堵死（查 `process tasks related to node done`
   的 `channelTaskNum` 是否持续增长、`create channel task` 是否无限重试）。

⚠️ 生产 Milvus **无自动备份**（见 `scripts/milvus_write_target_guard.py` 文件头）⇒
清卷前必须先做 PG 备份 + `scripts/backup_milvus.sh`（三卷热备），
且需要停机窗口（清卷 ⇒ 全部向量丢失 ⇒ 需重建）。

## 六、生产现状与处置（2026-12-21 实测记录）

### 6.1 生产版本对（实测，与本地**同构**）

```bash
# ai-server 上
docker exec qa-backend python3 -c "import pymilvus; print(pymilvus.__version__)"
# → 3.0.1
docker inspect qa-milvus --format '{{.Config.Image}}'
# → milvusdb/milvus:v2.4.6
```

⇒ **生产与本地原本完全同构**（客户端 3.0.1 × 服务端 2.4.6）⇒ 同一条故障链：
本体向量集合从不存在（seed 不触发同步）＋ 实例损坏（channel 队列堵死）。

### 6.2 生产必须做的三件事（顺序有讲究）

| # | 事项 | 说明 |
|---|---|---|
| 1 | **先只读取证**（判定实例到底坏没坏） | 若 `create channel task` 无持续重试、`channelTaskNum` 归零 ⇒ 实例没坏 ⇒ **只跑回填，不要清卷**（清卷会白丢文档向量） |
| 2 | **清三卷 + 重建全部向量**（仅当实例确认损坏） | Milvus **无自动备份** ⇒ 必先 PG 备份 + 三卷热备 + 停机窗口；回填用本次新增的 `scripts/sync_ontology_vectors.py`（v2 影子须 `--types class,property,metric` 跳过可选的 KPI 集合） |
| 3 | **客户端对齐镜像重建（独立排期）** | 健康实例上 3.0.1 也能正常 load+search ⇒ **本次复位不必等镜像重建** ⇒ 两个变更解耦，降低单次风险。⚠️ 换镜像时 **backend / agent-orchestration-worker / document-worker 三个消费者都要 recreate**；⚠️ `load` 后必须 tag 成引用名 |

### 6.3 生产专属坑（本地没踩到）

- **文档 chunk 台账脱节**：PG 的 `document_index_run` 仍标 `WRITTEN` 而 Milvus 已清空 ⇒
  `backfill_document_embeddings_v2` 判「已写」**全部跳过**（本地实测 `skippedWritten=66, writtenChunks=0`）
  ⇒ 须走 `REINDEX_INDEX` job（批 3b，走管线、台账一致）或清台账后回填（裸写 PG，风险更高）。
- **`SECRET_KEY` 禁轮换**：本次复位不得重新生成（会解不开已加密的 datasource）。
- **compose 入口以 label 为准**：生产是 v1 `docker-compose 1.29.2`（连字符命令）、单文件
  `docker-compose.centos7.yml`、**不要加 `--remove-orphans`**。

⇒ **完整产线步骤见同目录 [deploy-prod-milvus-reset.md](deploy-prod-milvus-reset.md)**。

## 七、处置记录（本地）

```bash
# 0) 先备份三卷（scripts/backup_milvus.sh ⇒ backups/milvus/*.tar.gz）
# 1) 删容器 + 清三卷（⚠️ 需 QA_SYSTEM_VOLUME_GUARD_BYPASS=1，由操作者确认后执行）
docker compose -f docker/docker-compose.yml rm -sf milvus-standalone milvus-etcd milvus-minio
docker volume rm qa-system_milvus_data qa-system_milvus_etcd qa-system_milvus_minio
# 2) 重新起（etcd → minio → standalone）
docker compose -f docker/docker-compose.yml up -d milvus-etcd milvus-minio
docker compose -f docker/docker-compose.yml up -d milvus-standalone
# 3) 后端/worker 必须跟重启（连接会陈旧 ⇒ code=106）
docker restart qa-backend qa-agent-orchestration-worker qa-document-worker
# 4) 重建向量（本体走本次新增脚本；文档/v2 影子见 reset 流程记录）
uv run python scripts/sync_ontology_vectors.py --allow-prod
```

**验收**：① 脚本摘要 `failed* == 0`；② `listAllEmbeddings()` 行数 > 0；
③ 提问后 `docker logs qa-backend | grep -c "本体类回退降级"` 不再增长。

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
