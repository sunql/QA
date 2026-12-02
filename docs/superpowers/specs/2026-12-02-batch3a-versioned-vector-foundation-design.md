# 批 3a：版本化向量数据底座 —— 设计

> 交付 3 第一批。决策已定（用户确认）：**两批切分**（3a 数据底座 / 3b 发布与检索切换）+
> **从 blocks 重嵌入**回填。批 3a 结束时**系统行为零变化**（检索仍走 v1），v2 为影子写。

依据：`docs/superpowers/specs/2026-12-02-delivery3-versioned-vector-gap-analysis.md`（G1/G2/G7 + 写入路径改造）；
设计稿 V0.1 §5/§6。

## 目标

1. **G7 先行**：document 集合测试隔离加固（drop 过闸门 + 集合名进 SSOT）
2. **G2**：`document_index_run` 表（迁移 0188）+ chunk→block_ids 链接 + chunk_id 稳定化 + 切分改为读 DB blocks
3. **G1**：`document_embeddings_v2` 集合（显式主键 + 版本/批次/溯源字段）+ 三条写入路径按批次影子写 v2
4. **回填脚本**：对有 parse_run+blocks 的存量文档从 blocks 重嵌入写 v2

## 非目标（3b 及后续）

批次状态机与候选可见性（检索过滤）、catalog 向量批次指针、发布/回退、双读、v1 下线、
REINDEX 语义修正（读 parse_run 只跑 INDEX）、document_type 下推、REGRAPH/Neo4j、孤立对象核对。

## 数据模型（迁移 0188：`document_index_run`）

| 字段 | 说明 |
|---|---|
| `id` / `version_id` / `parse_run_id` | BigIntPk / BigIntFk（RESTRICT）|
| `run_no` | 版本内序号（UNIQUE per version） |
| `model_id` / `chunk_profile` | 嵌入模型标识 / 切分配置标识（§5） |
| `expected_count` / `written_count` | 预期片段数 / 实际写入 v2 数（对账用） |
| `state` | `PENDING → WRITING → WRITTEN / FAILED`（CHECK；3b 扩 VERIFIED/RETIRED） |
| `error_code` | 失败码 |
| `created_time` / `updated_time` | TimestampMixin |

RESTRICT FK 挂 version/parse_run（批 2a 删除序红线：index_run 先于 version 删除——
`deleteDocument` 级联序补 index_run）。

## chunk_id 稳定化（G2 核心）

现 chunk_id = `chunk-{seq}`（纯位置序号，跨 run 漂移）。新口径：

```
chunk_id = f"v{version_id}r{run_no}s{seq:04d}"
```

- 由（文档版本，解析修订，切分序号）确定 ⇒ 满足 §5「片段标识由版本+解析修订+切分配置生成」；
- 同 run 重试幂等（同 id 重写，Milvus upsert 语义）；
- **v1 不动**（v1 继续用旧 chunk_id，v2 才用新口径）——检索行为零变化。

## v2 集合 schema（G1）

```
document_embeddings_v2
  vector_id    VARCHAR(64)  is_primary=True auto_id=False   # f"i{index_run_id}s{seq:04d}"
  document_id  VARCHAR(50)                                  # 业务编号（A5 对账键，平移）
  version_id   INT64                                        # 新：document_version.id
  index_run_id INT64                                        # 新：批次
  parse_run_id INT64                                        # 新：解析修订溯源
  block_ids    VARCHAR(1024)                                # 新：逗号分隔 block_id 列表（证据清单入口）
  chunk_id     VARCHAR(64)                                  # 新：稳定片段标识
  chunk_text   VARCHAR(4000)                                # 平移
  chunk_sequence INT64                                      # 平移
  effective_date/security_level/page_number/section_name/paragraph_no  # 平移（A5/密级依赖）
  embedding    FLOAT_VECTOR dim=1024                        # 平移
```

- HNSW 参数平移（M=16/efC=200/L2）；检索参数 `ef=max(64,limit)` 平移；
- `block_ids` 用定长 VARCHAR 而非 JSON（Milvus 2.4 标量无 NULL——空为 `""` 哨兵）；
  block_id 形如 `b_{runNo}_{offset:04d}`（≤14 字符），单 chunk 跨 block 数有限（切分上限内），
  1024 字符容量经真实样本核算（批 2a 最大 chunk 跨块数 × 15 字符 < 1024）。

## 写入路径改造（三条，影子写 v2）

| 路径 | 现状 | 3a 改造 |
|---|---|---|
| Worker INDEX 段 | 内存 blocks 重切 → v1 删旧写新 | **读 DB blocks（按 parse_run）** → 切分（chunk 带 block_ids/parse_run_id/version_id）→ 落 index_run（PENDING→WRITING→WRITTEN）→ v1 照旧（删旧写新，行为不变）→ **v2 影子写**（按 index_run 批次，确定性 vector_id 幂等重写） |
| 手动向量化 | v1 删旧写新 | 同 Worker 语义（复用同一编排函数，消除两处重复） |
| 同步上传 ingestDocument | v1 直写（无删除） | v1 照旧 + v2 影子写（新文档无旧批次） |

- **v1 全部行为保持**：删除键仍 document_id、写入字段不变 ⇒ 检索/A5/密级链零变化。
- v2 写失败**不阻塞** v1（影子写失败落 index_run FAILED + warning，批 0 语义）——3a 的 v2 是
  可重建的影子，不承担检索责任。
- 编排放 `document_index_service.py`（新，worker 只加调用点——893 行教训）。

## 测试隔离加固（G7 先行）

- `document_embeddings`/`document_embeddings_v2` 集合名进 `milvus_collections.py` SSOT；
- document 集合 drop 纳入 `milvus_isolation.guardIsolatedDatabase` 闸门（与本体集合同款）；
- `test_milvus_document_fields.py` 契约测试扩 v2 字段清单。

## 回填脚本

`backend/scripts/backfill_document_embeddings_v2.py`：
- 逐文档：有 parse_run + blocks ⇒ 读 blocks 重切重嵌入（embedding provider 走配置，本地 oMLX）⇒
  落 index_run + 写 v2；无 blocks（批 2a 前入库）⇒ 记「待补解析」清单跳过（检索仍走 v1，无影响）；
- 幂等（同 index_run 重跑 upsert）；`--dry-run` 统计；真实栈运行。

## 测试与验收

- 迁移 0188 round-trip + RESTRICT 级联序（deleteDocument 先删 index_run）
- 切分器单测：chunk_id 新口径 / block_ids 正确聚合 / 跨 block chunk
- Worker 集成（真实 PG + 打桩 Milvus）：INDEX 段落 index_run + v2 记录带版本/批次/溯源；
  v1 行为逐字段不变（契约测试）
- 影子写失败不阻塞 v1（index_run FAILED + v1 照常）
- 回填脚本幂等 + dry-run
- A5 回归零变化（检索未动，跑一次确认）
- 现有 monkeypatch 点（~15 处）适配面盘点入报告

## 影响面

- 迁移 0188 先于镜像；`deleteDocument` 级联序 +1
- 新文件：`document_index_service.py`、`backfill_document_embeddings_v2.py`、v2 schema 进 `milvus_client.py`
- 不动：检索链路、发布指针语义、catalog 表、前端
