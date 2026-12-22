# V1.5 INT-02 · 设计与依赖

## 0. 一句话

**「编辑草稿期间生效数据一个字都不变；发布时成组原子切换；切换失败不留半生效状态；
投影可查可重放。」**

## 1. T01 · 差异表（写入口盘点）

> 取证方式：`grep` / 逐文件读，范围 = `backend/app/services/`、`backend/app/api/v1/`。
> **完整路径与行号见本表**；本包**只处理**「本体 / 属性 / 关联」三个面，
> 其余面**登记不改**（见 §5）。

### 1.1 写入口（服务方法）

| 面 | 服务方法（`backend/app/services/`） | 写入表 | 现状（有草稿？） | 本包处置 |
|---|---|---|---|---|
| 类 | `ontology_service.py:640` `updateClass` | `ontology_class` | ❌ 无 | **加直写守卫**（有草稿 ⇒ 409）；草稿层支持 `CLASS` |
| 属性 | `ontology_service.py:1087` `updateProperty` | `ontology_property` | ❌ 无 | **加直写守卫**；草稿层支持 `PROPERTY` |
| 属性 | `object_workbench_service.py:383` `updateField` | `ontology_property` | ❌ 无 | **加直写守卫**（任务书点名的入口） |
| 关联 | `document_service.py:856` `createRelation` | `document_entity_relation` | ❌ 无（只有「未决候选」守卫） | **加直写守卫 + 区间重叠拒绝** |
| 关联 | `document_service.py:969` `updateRelation` | 同上 | ❌ 无 | **加直写守卫 + 区间重叠拒绝** |
| 关联 | `document_service.py:1039` `deleteRelation` | 同上 | ❌ 无 | **加直写守卫** |
| 指标 | `ontology_service.py:1203/1322/1423`、`kpi_catalog_service.py` | `ontology_metric` / `kpi_catalog` | 名义 `DRAFT`（但 `listMetrics` 不过滤 ⇒ DRAFT 已生效） | **登记不改**（RULE-01 / B 线归属） |
| 语义关系 / JOIN | `ontology_service.py:1471/1541/1587/1637/1709`、`ontology_batch_service.py` | `ontology_join` / `ontology_relation` | ❌ 无（且路由只挂 `getCurrentUser`） | **登记不改**（ONT-07 建模面归属） |
| 业务对象 | `business_object_service.py:142/188/330`、`object_workbench_service.py:251/308` | `business_object*` | ❌ 无（有维护授权，非版本化） | **登记不改**（D 线维护权限归属） |
| 映射 | `entity_mapping_service.py:232/294/334/365` | `entity_mapping` | ❌ 无 | **登记不改**（B 线三库 / INT-06 归属） |
| 导入 | `local_import_service.py:366` `execute_import` | `ontology_class` + `ontology_property` + `ontology_join` | ❌ 无（逐行 commit ⇒ 非原子） | **登记不改**（ONT-09 模板归属） |
| AI 采纳（候选） | `discovery_candidate_review.py:52` `decideCandidate` | **只改候选行**，不写治理表 | — | 无需处置 |
| AI 采纳（提案） | `semantic_release_service.py:334` `publishProposal` | `semantic_release` | ✅ 已有审批绑定（四眼 + `base_release_id`） | **复用** |
| AI 自动关联 | `document_relation_extraction_service.py:515` `_writeAutoRelation` | `document_entity_relation`（**无期限**） | ❌ 无（高置信自动转正） | **登记**（见 §5） |

### 1.2 路由（写面）

| 路由 | 鉴权 | 目标 | 本包处置 |
|---|---|---|---|
| `PUT /api/v1/object-workbench/{code}/fields/{propertyId}` | `requireAdmin` | `ontology_property` | **加守卫** |
| `PUT /api/v1/ontology/properties/{id}` | `requireAdmin` | `ontology_property` | **加守卫**（服务层） |
| `PUT /api/v1/ontology/classes/{id}` | `requireAdmin` | `ontology_class` | **加守卫**（服务层） |
| `POST/PUT/DELETE /api/v1/documents/relations[/{id}]` | `getCurrentUser` + 文档可见性 | `document_entity_relation` | **加守卫 + 区间冲突拒绝** |
| `POST/PUT/DELETE /api/v1/ontology/joins/*`、`/relations/*`、`/relations/backfill`、`/batch` | **`getCurrentUser`** | `ontology_join` / `ontology_relation` | **登记**（权限缺口属 D 线） |
| `POST/PUT/DELETE /api/v1/entity-mappings/*` | `getCurrentUser` | `entity_mapping` | **登记** |
| `POST /api/v1/datasources/{id}/import` | `getCurrentUser` | `ontology_class/property/join` | **登记**（ONT-09 归属） |
| `POST /api/v1/data-quality/rules/generate/apply-suggestion` | `getCurrentUser` | `ontology_property` | **登记**（LLM 直写生效属性 ⇒ 真实缺口） |
| `POST /api/v1/chat`（指标意图） | `getCurrentUser` | `ontology_metric` + `kpi_catalog` | **登记**（B 线 / RULE-01 归属） |
| `POST /api/v1/semantic/releases/{id}/activate` | **`getCurrentUser`** | `semantic_release`（**生效快照**） | **登记**（D 线「发布权限」归属 ⇒ 见 §5 接口需求） |
| **新增** `POST/GET /api/v1/knowledge-drafts[...]` | 读 `getCurrentUser` / 写 `requireAdmin` | `knowledge_draft_change` | **本包新增**（开关 `ENABLE_KNOWLEDGE_DRAFT`，默认关） |

### 1.3 「直写污染生效数据」的取证结论

| 读侧 | 是否读**治理表** | 是否读 **ACTIVE 快照** | 是否受**未发布编辑**影响 |
|---|---|---|---|
| NL2SQL / 语义查询（`semantic_schema_adapter` / `semantic_version_ref`） | 否 | **是** | ❌ 不受影响（快照不可变） |
| 对象工作台读（`object_workbench_service._loadGraph`） | **是** | 否 | ⚠️ **受影响**（直写即刻改「当前版」） |
| 治理面板差异（`ontology_governance_service`） | 否 | 是（基线）+ 候选 | ❌ 不受影响 |
| 向量索引（本体类 / 属性） | **是**（写时 best-effort 重刷） | 否 | ⚠️ **受影响**（直写即改索引） |
| 图投影（Neo4j 主图） | **是**（写时 best-effort） | 否 | ⚠️ **受影响** |
| 文档关联检索（`document_search` → `resolveEffectiveRelations`） | **是** | 否 | ⚠️ **受影响**（且 `validityAt` 当前**无人传** ⇒ 过期关联仍进检索） |

⇒ **结论**：「治理表 = 工作副本 / `semantic_release` = 权威版本」这条分界线
**本来就存在**，但**工作副本没有草稿层** ⇒ 直写即刻改变「当前版」与检索面。
⇒ 本包的工作就是给工作副本加**草稿层**（草稿不写工作副本）。

## 2. 架构

```
                     ┌──────────────── 草稿层（新增）────────────────┐
 建模/AI/模板  ──►   │ knowledge_draft_change                         │
 （ONT-07/08/09）    │  · payload        = 候选内容                   │
                     │  · base_digest    = 生效行摘要（并发控制）      │
                     │  · base_release_id= 草稿指向的发布基线          │
                     │  · candidate_digest = 候选摘要（审批绑定）      │
                     └───────────────┬──────────────────────────────┘
                                     │ 审批（绑定 candidate_digest）
                                     ▼
        ┌─────────────────────── 成组发布（本包新增编排）────────────────────┐
        │ 候选快照 = 基线快照 + 草稿候选（纯变换）                             │
        │   → Schema 闸（既有）→ 影响面核验（既有，未知 ⇒ 不激活）            │
        │   → semantic_release DRAFT → VALIDATED → ACTIVE（既有状态机）      │
        │   → 投影记账：DOCUMENT_RELATION / GRAPH / VECTOR（新增）            │
        └────────────────────────────────────────────────────────────────────┘
                                     │
                     权威版本（ACTIVE 快照）│
              ┌──────────────────────────┼──────────────────────────┐
              ▼                          ▼                          ▼
      NL2SQL / 语义查询          图投影（Neo4j）            向量索引（Milvus）
        （已按版本读）            （可滞后 ⇒ 可查可重放）      （可滞后 ⇒ 同上）
```

### 2.1 三条不可让步的口径

1. **草稿不写生效表** ⇒ 编辑草稿期间，生效对象 / 生效快照 / 投影**全部不变**；
2. **草稿指向发布基线** ⇒ 发布时基线漂移 ⇒ 拒绝（旧批准不得覆盖新基线）；
3. **修订号只用于并发控制** ⇒ `base_digest` 是并发令牌（**不是**版本号）；
   **版本身份**由 `semantic_release.version` 承担。

### 2.2 表（迁移 0226）

| 表 | 作用 | 关键列 |
|---|---|---|
| `knowledge_draft_change` | **草稿项**（成组发布单元） | `draft_key` / `item_order` / `target_kind` / `target_id` / `operation` / `payload` / `base_digest` / `base_release_id` / `candidate_digest` / `status` |
| `release_projection_state` | **投影状态**（按版本核对 + 可重放） | `release_id` / `target` / `manifest_hash` / `status` / `attempts` / `last_error` |

### 2.3 迁移 0226 的三件事

1. **放宽** `document_entity_relation` 的唯一索引
   （`uq_doc_rel_document_entity` → 普通索引 `ix_doc_rel_document_entity`）
   ⇒ 同一 (文档, 实体, 关系类型) 可以并存**多个不重叠区间**；
   并补**部分唯一索引** `uq_doc_rel_unbounded`
   （`WHERE valid_from IS NULL AND valid_to IS NULL`）
   ⇒ **存量行的不变量保住**（「每键至多一条无期限关联」= 0225 之前的语义
   ⇒ 存量行**零改写**、既有重复创建仍然 409）；
2. 新建 `knowledge_draft_change`；
3. 新建 `release_projection_state`。

⚠️ **可逆且不静默删数据**：`downgrade` 还原全键唯一索引时，若库里已存在
「同一键多条关联」⇒ PG **建索引失败**（响亮失败）⇒ 需要业务先裁决保留哪一条
（与 0224 的做法一致）。

### 2.4 关系有效期口径（定稿）

| 项 | 值 | 依据 |
|---|---|---|
| 区间语义 | **左闭右开** `[from, to)` | V1.5 计划 §6、任务书 §2.2；**与文档级口径一致** |
| 空起点 | 立即生效 | 存量行语义（0225） |
| 空终点 | **长期有效** | 存量行语义（0225） |
| 两端皆空 | 恒有效 | 存量行语义 ⇒ **零改写** |
| 冲突 | 同一 (文档, 实体, 类型) 的区间**不得重叠** | 任务书 §2.2 |
| 接续 | `[t1,t2)` 与 `[t2,t3)` **不重叠**（允许共存） | 左闭右开的直接推论 |
| 比较基准 | **绝对时刻**（UTC 带时区；naive 视作 UTC） | 不因部署环境时区漂移 |
| 业务时区 | `RELATION_VALIDITY_TIMEZONE = "Asia/Shanghai"`（**签署**，仅用于口径说明与整点换算，**不参与比较**） | 任务书 §2.2「签署时区后再迁移，不臆造历史时间」 |

⚠️ **口径变更史**：V1.4 #274 取「右闭」并在模块文档串登记了与文档级口径的差异；
本包把差异**消除**（常量 `VALIDITY_END_IS_INCLUSIVE` 由 `True` 改为 `False`，
单测逐分支覆盖两个口径）。

### 2.5 关系有效期的**查询时点**（B 线消费）

`relation_access.resolveEffectiveRelations(validityAt=...)` /
`listAuthorizedRelations(validityAt=...)` / `countAuthorizedRelations(validityAt=...)`
**已支持**有效期过滤（0225 随迁），但**生产里没有任何调用方传 `validityAt`**
⇒ SQL 口径的谓词当前是**死代码**，只有 `object_knowledge_service._relationBasisStatus`
的**行级**判定在用。

⇒ 本包**不擅自改默认**（改了会改回答结果，属 B 线的查询口径），
而是把「**调用方必须传 `validityAt`**」登记为**交 B 线的接口需求**
（见 `summary.md §接口需求`）。本包在**关联读端口**这一层给出边界正确性的
可验证证据（`verification.md` §C02）。

## 3. 依赖方向

```
api/v1/knowledge_drafts.py
        │  （HTTP 层：开关 + 权限 + 封套）
        ▼
services/knowledge/draft_change_service.py ──► draft_manifest.py（纯变换）
        │                                        relation_validity.py（唯一口径）
        ├──► ontology_impact_service.py   （既有：影响面）
        ├──► semantic_release_baseline.py  （既有：基线判定）
        ├──► semantic_release_service.py   （既有：状态机 + 切换）
        └──► release_projection_service.py ──► （投影记账 + 重放）
                    │
                    ▼
        domain/knowledge_draft_models.py（两张新表）
```

⚠️ **不反向依赖**：草稿层**不**依赖 `ontology_service` / `document_service`
（避免环）；它直接读 `app.domain.models` 的 ORM 行。

## 4. 并发与陈旧的判据

| 场景 | 判据 | 结果 |
|---|---|---|
| 草稿打开后**生效行被改** | 发布时复算 `base_digest` ≠ 存值 | 409 `DRAFT_BASE_STALE` |
| **审批后载荷被改** | 发布时复算 `candidate_digest` ≠ 存值 | 409 `DRAFT_APPROVAL_STALE` |
| **发布基线漂移** | 当前 ACTIVE ≠ `base_release_id` | 409 `DRAFT_BASELINE_DRIFTED` |
| **两个并发发布** | 先到者把草稿项 `APPROVED → PUBLISHING`（行锁 + 状态） | 后到者 409 `DRAFT_PUBLISH_BUSY` / `DRAFT_NOT_APPROVED` |
| **影响面未知 / 不完整 / 截断** | `assessReleaseImpact(...).blocksActivation` | 409（fail-closed，**不切**） |
| **关联区间冲突** | `intervalsOverlap` 与同键既有区间 | 409 `RELATION_VALIDITY_OVERLAP`（**切换前**判 ⇒ 不留半生效） |
| **投影失败** | 执行器抛异常 | 记 `FAILED` + `last_error`；**不阻塞**已生效的权威版本；可重放 |

## 5. 不在本包范围（**登记不改**）

| 项 | 归属 | 处置 |
|---|---|---|
| `POST /api/v1/semantic/releases/{id}/activate` 只挂 `getCurrentUser` ⇒ **任何登录用户可激活发布** | **D 线**（发布权限） | 登记为接口需求，交主控裁决 |
| `ontology/joins`、`ontology/relations`、`entity-mappings`、`datasources/import` 只挂 `getCurrentUser` | D 线（维护权限） | 登记 |
| `data_quality_generate.apply-suggestion` 把 LLM 建议直写 `ontology_property` | 本包的后续（草稿层接入 AI 采纳） | 登记为草稿层的接入点（ONT-08 消费） |
| `chat_domain` 指标意图直写 `ontology_metric` + `kpi_catalog` | B 线 / RULE-01 | 登记 |
| 文档关联的**自动转正**（高置信抽取直写生效表） | 本包的后续 | 登记（草稿层将来应接管） |
| `document_search` 等检索侧**不传 `validityAt`** ⇒ 过期关联仍进 `related_entities` 与 `entityKeys` 过滤 | **B 线**（查询时点） | 登记为接口需求 |
| PDF 页区 / Excel 单元格定位、撤权样本 | A 线 + 既有批次（批 4a / 5d / 批 6） | 引用既有证据，不重复建设 |
