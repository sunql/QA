# GOV-01 数据 / 本体 / 知识质量联查 · Baseline

- **包号**：GOV-01（V1.5.1 · **B 线 · 数据与语义** · 第 3 批 · P1）
- **任务书**：`docs/1220/QA_Harness_V1.5.1/B_数据与语义/GOV-01_数据、本体与知识质量联查.md`
- **基线**：`origin/main` = `05bd638d`（worktree `.worktrees/v153-c`，分支 `feat/v15-gov01`）
- **迁移**：`0231`（`down_revision = "0230"`）⇒ **依赖 ONT-08 的 0230**
- **新增开关**：`ENABLE_GOV_QUALITY_SCAN`（**默认关**；只闸「新增扫描」，读端点照常）
- **日期**：2026-12-24

## 1. 起点：仓库里**已有什么**（T01 差异表 · 取证结论）

| 面 | 既有能力 | 位置 | 本包处置 |
|---|---|---|---|
| 质量规则维护 | 规则 CRUD / 六字段级联筛选 / 批量评估 / 评分计算 / 评估报告 | `frontend/src/pages/DataQualityPage.tsx`、`backend/app/api/v1/data_quality.py` | **复用**（本包在其下新增第 5 个 tab） |
| 质量评分 | `DataQualityScore`（按表算分） | `backend/app/domain/models.py` | **只读**（`DQ_SCORE_LOW` 检查的输入） |
| 统一对象标识 | `class:` / `object:` / `property:` / `join:` / `relation:` / `inheritance:` / `binding:` | `backend/app/services/ontology_object_key.py`（ONT-07） | **直接复用**，**不另造键**；本包**同格式扩展**三个 kind：`document:` / `metric:` / `answer:` |
| 本体类责任字段 | `responsible_department` / `responsible_user`（**不是** `object_owner` —— 那是 ACL 归属） | `backend/app/domain/models.py` | **只读**（`OWNER_MISSING` 检查的输入） |
| 文档解析 / 向量批次 | `DocumentParseRun.quality_status` / `DocumentIndexRun.embedding_model` / `EmbeddingProvider.model_name` | `backend/app/domain/document_pipeline_models.py`、`document_index_models.py` | **只读** |
| 指标依赖 | `OntologyMetric` + `OntologyMetricSource`（含墓碑类判定） | `backend/app/domain/models.py` | **只读** |
| 回答结论 / 证据绑定 | `KnowledgeClaim` + `ClaimEvidence`（多对多） | `backend/app/domain/wiki_models.py` | **只读**（只取**绑定数量**，不取正文） |
| 可见性口径 | owner-based ACL（`owner ∈ user.departments`） | `backend/app/services/gov_quality/visibility.py`（本包新建） | **本包唯一口径**（明细与计数共用同一把尺子） |
| 关联有效期 | `backend/app/services/knowledge/relation_validity.py`（INT-02） | — | 本包**不涉及**关系有效期（不产出关系类问题）⇒ **未调用**（不另造口径） |

## 2. 既有能力的**缺口**（本包要补的）

| 缺口 | 现象 | 本包补法 |
|---|---|---|
| 跨域问题台账 | 质量只有**规则**与**评分**，没有「**问题**」这一层（谁负责、什么状态、复检没复检、复发没复发） | 新增 `gov_quality_issue` / `gov_quality_issue_event` / `gov_quality_scan_batch` 三表 |
| 统一对象标识串联 | 数据 / 本体 / 知识三域的问题**互不相认**（同一个类在三个地方是三个 key） | 全部走 ONT-07 的 `ontology_object_key` 口径 |
| 去重 | 无「同一对象同规则同版本」的去重键 ⇒ 重复扫描必然重复派发 | 唯一约束 `(object_key, rule_key, version_key)` |
| **未运行 vs 零问题** | 只看问题表**分不清**「该类跑了且零问题」与「该类根本没跑」 | `gov_quality_scan_batch.category_states` 逐类四态 |
| 复检与复发 | 无「关单有证明」「复发可追溯」 | 事件流水（追加写）+ 单条复检 + 批次复检 |
| 计数泄露 | 聚合数按全量算、明细按权限过滤 ⇒ **差分即可反推隐藏对象** | 明细与计数**共用** `visibleIssues()` 一把尺子 |
| 「暂停新增扫描」 | 无任何机制能停掉新增扫描 | `ENABLE_GOV_QUALITY_SCAN`（默认关）⇒ `POST /scan` 404，**读端点照常** |

## 3. 本包**不做**的事（越界即停）

- 不改 A 线（问答 / 证据）、C 线（本体 / 文档）、D 线（认证）的任何契约；
- 不**批量改业务数据**（扫描只写 `gov_quality_*` 三张自有表）；
- 不**复制受限原文**（文档正文 / 回答正文 / 指标公式 / 连接串一律不入库，只存标识级字段）；
- 不碰生产、不代签 G1–G5、不改 `baseline.csv`；
- 不做**真实催交 / 审批 / 任务创建 / ERP·SRM 写入**（采购只读）；
- 不另造对象键口径、不另造关联有效期口径。

## 4. ⚠️ **合并顺序硬约束**

`0231` 的 `down_revision = "0230"`，而 `0230` 来自 **ONT-08**（本分支已 merge
`feat/v15-ont08` 的第一轮提交 `6baff2ce`）。

⇒ **合并顺序必须是 ONT-08 → GOV-01**；若 GOV-01 先入 main，0231 会因
找不到 0230 而**悬空**（alembic 无法升级）。
