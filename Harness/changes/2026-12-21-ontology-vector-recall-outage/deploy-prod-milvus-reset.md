# 生产 runbook：Milvus 实例复位 + 本体向量回填（本体召回永久降级止血）

> **适用**：生产前端持续显示「数据表智能召回暂不可用，本次已按数仓分层顺序选取数据表
> （张数受召回窗口上限约束），回答准确性可能受影响」。
> **根因与证据**见同目录 `summary.md`。
> **执行人**：生产宿主机（`ai-server`）上的**用户**；本文件所有命令均在生产宿主机执行。
> **影响面**：⚠️ **清 Milvus 三卷 ⇒ 生产全部向量丢失**（文档 chunk / few-shot 缓存 /
> 本体类属性指标向量）⇒ **必须先备份，且需停机窗口**。PG 业务数据不受影响。

---

## 0. 一句话结论

生产与本地**同构**：服务端 `milvusdb/milvus:v2.4.6` × 客户端 `pymilvus 3.0.1`
（2026-12-21 实测，生产镜像与本地一致）⇒ **同一条故障链**：

1. **本体向量集合在生产压根不存在**（`seed_ontology.py` 是纯 SQL 直插，零处 Milvus 调用
   ⇒ 集合从不被创建；2026-11-07 实测生产**曾经**有 50 类 / 3743 属性向量，之后被清空且无自愈）；
2. **Milvus 实例损坏** ⇒ 新集合拿不到 DML channel ⇒ `Collection.load()` 永久挂住
   ⇒ **即使跑回填也建不出可用集合**（本地实测：清卷前两个客户端版本都挂死）。

⇒ 处置 = **清三卷复位 + 重建全部向量**（本地已实证：复位后 `load()` 0.4s、
召回 `mode=expanded hitCount=16`）。

**⚠️ 客户端对齐（pymilvus 2.4.15）不必与本次止血绑定**：健康实例上 `3.0.1` 与 `2.4.15`
都能正常 load + search（本地实测 0.4s / 0.6s）⇒ **本次用生产现有的 3.0.1 即可完成复位与回填**，
镜像重建单独排期（§6）⇒ **两个变更解耦，降低单次变更风险**。

---

## 1. Phase 0 — 只读取证（先跑完再动手）

> 生产 compose 入口**以 `docker inspect` 的 label 为准**（不要凭目录名猜）：
> 生产是 **v1 `docker-compose 1.29.2`**（**没装 v2 插件** ⇒ 只能用 `docker-compose` 连字符命令），
> 单文件 `docker-compose.centos7.yml`；**不要加 `--remove-orphans`**。

```bash
# 1.1 权威确定 compose 文件与项目
docker inspect qa-milvus --format '{{index .Config.Labels "com.docker.compose.project.config_files"}}'
docker inspect qa-milvus --format '{{index .Config.Labels "com.docker.compose.project.working_dir"}}'

# 1.2 现有挂载（确认 user.yaml 挂载仍在——2026-11-17 抬过 flush 配额，清卷重建后必须还在）
docker inspect qa-milvus --format '{{json .Mounts}}'

# 1.3 版本对（已知：pymilvus 3.0.1 / milvus v2.4.6 —— 贴回来留档）
docker exec qa-backend python3 -c "import pymilvus; print(pymilvus.__version__)"
docker inspect qa-milvus --format '{{.Config.Image}}'

# 1.4 集合现状（本体三集合应为不存在 ⇒ 与本地同病）
docker exec qa-backend python3 -c "
from app.infrastructure import milvus_client as m
m._connect()
for n in ['ontology_class_embeddings','ontology_property_embeddings','ontology_metric_embeddings',
          'ontology_class_embeddings_v2','document_embeddings','document_embeddings_v2',
          'query_embeddings','kpi_catalog_embeddings']:
    print(n, 'exists=', m.hasEmbeddingCollection(n))
"

# 1.5 实例是否也损坏（关键判据）
docker logs qa-milvus --since 24h 2>&1 | grep -c "create channel task"
docker logs qa-milvus --since 24h 2>&1 | grep "process tasks related to node done" | tail -3
docker logs qa-milvus --since 24h 2>&1 | grep -iE "failed to subscribe channel|reduplicates" | tail -5

# 1.6 降级影响面（只读量化）
docker logs qa-backend --since 24h 2>&1 | grep "本体类回退降级" | tail -5
docker logs qa-backend --since 24h 2>&1 | grep -c "本体类回退降级"
docker logs qa-backend --since 24h 2>&1 | grep -o "reason=[a-z_]*" | sort | uniq -c
```

**判读**：
- 1.4 ⇒ 本体三集合 `exists=False` ⇒ 根因 1 成立（与本地同病）；
- 1.5 ⇒ `create channel task` 持续出现 + `channelTaskNum` 不归零 ⇒ 根因 2（实例损坏）成立；
  **若 1.5 干净（无 channel 重试）** ⇒ 实例没坏，**只跑 §4 的回填即可**，**不要清卷**
  （清卷会白白丢掉文档向量）；
- 1.6 ⇒ `reason=search_error` 占比 = 本体召回完全不可用的比例。

> ⚠️ **不要跳过 1.5 就清卷**：清卷会丢全部向量，若实例其实没坏就是白白制造事故。

---

## 2. Phase 1 — 备份（**必做，Milvus 无自动备份**）

```bash
# 2.1 PG 全量备份（生产走仓库既有脚本）
cd /opt/qa-system/docker      # 以 1.1 输出的目录为准
ls -l scripts/backup_pg.sh 2>/dev/null || ls -l /opt/qa-system/scripts/backup_pg.sh
# 按该脚本自身用法执行（先看头注释），产物落 backups/

# 2.2 Milvus 三卷热备（宿主机上跑仓库脚本；生产无 docker volume 命名差异时按实际卷名替换）
docker volume ls | grep milvus
# 用仓库脚本：bash <仓库>/scripts/backup_milvus.sh
# 产物：backups/milvus/milvus_{data,etcd,minio}_<时间戳>.tar.gz
```

**备份校验**：确认三个 tar.gz 都在、非 0 字节，再往下走。
**恢复命令**（回滚用）：
`docker run --rm -v qa-system_milvus_etcd:/data -v <备份目录>:/backup alpine tar xzf /backup/milvus_etcd_<时间戳>.tar.gz -C /data`

---

## 3. Phase 2 — 清三卷 + 重起（**停机窗口开始**）

> ⚠️ 本机有 volume 守卫 hook（`.claude/hooks/protect_volumes.sh`），**生产上没有**；
> 但**破坏性动作仍须人工确认后再执行**（§3.1 先贴输出）。

```bash
# 3.1 先确认要删的容器与卷（贴回来留档）
docker ps -a --filter name=qa-milvus --format '{{.Names}} {{.Status}}'
docker volume ls | grep milvus

# 3.2 删容器（用 1.1 确认过的 compose 文件与工作目录）
cd <1.1 的 working_dir>
docker-compose -f <1.1 的 config_files> rm -sf milvus-standalone milvus-etcd milvus-minio

# 3.3 清三卷（只删 Milvus 三个卷；PG/Neo4j/MySQL 卷绝不在此列）
docker volume rm qa-system_milvus_data qa-system_milvus_etcd qa-system_milvus_minio

# 3.4 重起（etcd → minio → standalone）
docker-compose -f <1.1 的 config_files> up -d milvus-etcd milvus-minio
docker-compose -f <1.1 的 config_files> up -d milvus-standalone
# 等健康
until [ "$(docker inspect -f '{{.State.Health.Status}}' qa-milvus)" = "healthy" ]; do sleep 5; done

# 3.5 确认 user.yaml 挂载仍在（2026-11-17 抬的 flush 配额）
docker exec qa-milvus sh -c 'ls -l /milvus/configs/user.yaml && grep -A6 flushRate /milvus/configs/user.yaml'
```

### 3.6 后端/worker 必须跟重启（连接会陈旧 ⇒ code=106）

⚠️ **生产后端镜像有 3 个消费者**：**backend** / **编排 worker** / **document-worker**
都跑后端代码 ⇒ 换镜像或换 Milvus 实例后，**三个都要 recreate**（不是只重启 backend）。

```bash
docker-compose -f <1.1 的 config_files> up -d --force-recreate backend agent-orchestration-worker document-worker
docker ps --filter name=qa-backend --filter name=qa-agent-orchestration-worker --filter name=qa-document-worker \
  --format '{{.Names}} {{.Status}}'
```

---

## 4. Phase 3 — 重建向量（**PG 是唯一真源**）

> ⚠️ **在生产宿主机上跑**；`scripts/` 随镜像发布 ⇒ 若镜像里没有 `sync_ontology_vectors.py`，
> 先按发版流程把新脚本同步进去（见 §6.1 的注意事项）。

```bash
# 4.0 先看缺多少（不调 embedding、不产生费用）
docker exec qa-backend python scripts/sync_ontology_vectors.py --dry-run --allow-prod

# 4.1 本体 class/property/metric 向量（建集合 + 回填）
docker exec qa-backend python scripts/sync_ontology_vectors.py --allow-prod
```

**验收判据（脚本摘要）**：`failedCount + failedPropertyCount + failedMetricCount == 0`，
且 `syncedCount` 与 `missingCount` 数量级吻合（本地实测：66 类 + 3793 属性 + 12 指标，失败 0）。

```bash
# 4.2 治理维度 v2 影子（不重算 embedding，直接搬 v1）
# ⚠️ 必须显式 --types：KPI 集合是**可选**的，读路径有存在性探针，
#    而该脚本无条件查询它 ⇒ 集合不存在时**硬失败**（code=100 collection not found）
docker exec qa-backend python scripts/backfill_registry_v2.py --allow-prod --types class,property,metric

# 4.3 文档 chunk 向量（**注意台账脱节**）
docker exec qa-backend python -m scripts.backfill_document_embeddings_v2
```

⚠️ **4.3 的坑**：PG 的 `document_index_run` 仍标 `WRITTEN`，而 Milvus 已被清空 ⇒
该脚本会判「已写」**全部跳过**（本地实测 `skippedWritten=66, writtenChunks=0`）
⇒ **台账与向量库脱节**，脚本自身**不会**修复。

处置二选一：
- **(a) 走管线重建（推荐，台账一致）**：对每个受影响版本登记 `REINDEX_INDEX` 作业
  （`POST /api/v1/documents/{catalogId}/jobs`，`kind=REINDEX_INDEX` ⇒ 只跑 INDEX 段，
  沿用既有 READY parse_run），由 document-worker 消费；
- **(b) 清台账后回填**：`DELETE FROM document_index_run WHERE state='WRITTEN'`（⚠️ **裸写台账**，
  绕过状态机 ⇒ 仅在 (a) 不可行时用，且需先 `pg_dump`）。

### 4.4 few-shot 缓存不需要重建
`query_embeddings` 空集合会被应用自动创建，新对话时逐条写入。

---

## 5. Phase 4 — 验收（三条全过）

```bash
# 5.1 集合有且有向量
docker exec qa-backend python3 -c "
from app.infrastructure import milvus_client as m
from app.infrastructure.milvus_query_helpers import listAllEmbeddings
" 2>/dev/null || docker exec qa-backend python3 -c "
from app.infrastructure import milvus_client as m
m._connect()
from collections import Counter
rows = m.listAllEmbeddings()
print('rows', len(rows), dict(Counter(r.get('type') for r in rows)))
"
# 期望：class 66 / property 3793 / metric 12（与生产实际实体数吻合）

# 5.2 真实提问后不再降级
docker logs qa-backend --since 10m 2>&1 | grep -c "本体类回退降级"   # 应为 0
docker logs qa-backend --since 10m 2>&1 | grep "本体类回退降级" | tail -3

# 5.3 端到端：chat 提问（走真实 Oracle SQL + 真结果）应在数秒内返回
```

> ⚠️ 5.1 的 `listAllEmbeddings` 在 **`app.infrastructure.milvus_client`**（不是
> `milvus_query_helpers`）—— 后者没有这个符号。

---

## 6. 附：客户端对齐（**独立排期，不与本次止血绑定**）

### 6.1 已改的依赖（本地已合入 main）

| 项 | 变更 | 理由 |
|---|---|---|
| `pymilvus` | `3.0.1 → 2.4.15` | 与服务端 `v2.4.6` **同 minor**（官方支持配对）。**预防性加固，非根因修复** |
| `setuptools` | 新增 `setuptools<81` 约束 | pymilvus 2.4.x 在 import 期 `from pkg_resources import ...`，setuptools ≥84 已移除该模块 ⇒ 不封顶则 `import pymilvus` 直接 `ModuleNotFoundError` |
| `grpcio` | `1.83.0 → 1.67.1` | pymilvus 2.4.15 的传递约束 |

⚠️ **`backend/pyproject.toml` 与 `backend/uv.lock` 都在 `ci_surface` 清单里**
⇒ 推 PR 会触发 `CI_SURFACE_CHANGED`（退出码 **6**，不是 5）⇒ 须显式 `--allow-ci-changes`
豁免（守卫的设计意图正是「改了依赖 ⇒ 失败集合不可比 ⇒ 须人工确认」）。

### 6.2 生产镜像重建的影响面（三处消费者）

生产后端镜像有 **3 个消费者**：**backend** / **agent-orchestration-worker** / **document-worker**
⇒ 换镜像后**三个都要 recreate**（只重建一个 ⇒ 编排与文档管线仍跑旧代码）。

```bash
# 镜像传输目录：/home/qa-system/docker-rpms/
# 生产 Image ID 与开发机不一致是正常的 ⇒ 判据 = sha256 + 内容自证
# ⚠️ load 之后必须 tag 成引用名（offline / qa-system_frontend），否则 compose 找不到镜像
```

### 6.3 回滚

| 环节 | 回滚方式 |
|---|---|
| Milvus 复位 | 从 §2.2 的三卷 tar.gz 恢复（`docker run --rm -v <vol>:/data -v <备份目录>:/backup alpine tar xzf ... -C /data`）+ 重起容器 |
| PG | 从 §2.1 的 PG 备份恢复 |
| 依赖变更 | `git revert` 对应提交 + 重新 `uv lock`（⚠️ revert `uv.lock` 会连带回退 grpcio 等 ⇒ 按 `git checkout <commit>^ -- backend/uv.lock backend/pyproject.toml` 精确回退） |

---

## 7. 风险提示

| 风险 | 缓解 |
|---|---|
| **清卷丢全部向量** | §2 必做备份；§1.5 确认实例真损坏再清（没坏就别清） |
| **停机窗口内 chat 检索全挂** | 选低峰；清卷窗口内只保留问答入口的降级文案（系统会自曝「召回暂不可用」而非报错） |
| **`document_index_run` 台账脱节** | §4.3 处置二选一；优先 (a) `REINDEX_INDEX` 走管线 |
| **裸写 PG 台账** | 仅在 (b) 路径使用，且需先 `pg_dump` |
| **KPI 集合不存在导致脚本硬失败** | §4.2 显式 `--types class,property,metric` |
| **镜像未 tag 成引用名** | §6.2 的提醒（compose 找不到镜像 ⇒ 容器起不来） |
| **`SECRET_KEY` 禁轮换** | 复用现值；**不要**为了这次复位重新生成（会解不开已加密的 datasource） |

---

## 相关

- [summary.md](summary.md) — 根因、证据、交付与依赖连带影响
- [运维手册](../../../wiki/operations-runbook.md) — 「Milvus 实例损坏复位」章
- [部署与访问规范](../../../rules/部署与访问规范.md) — §5.1.1 本体向量必跑项
