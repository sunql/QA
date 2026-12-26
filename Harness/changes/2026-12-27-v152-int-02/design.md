# V1.5.2 INT-02 · 设计与交接字段

## 0. 一句话

**在 0226 草稿隔离/成组发布/投影记账基础上增量收口**：把「语义关系（类×类）」与
「文档知识关联（文档↔实体）」分清，给唯一草稿服务补 **`SEMANTIC_RELATION`**、
**批次撤销**、**统一预检**，并把 **GRAPH/VECTOR 投影接到既有同步执行器**并记录
对象键与源摘要（可重放、可对账、断开不报成功）。**不新增第二套草稿/审批/发布服务。**

## 1. 与主线的口径

| 项 | 值 |
|---|---|
| 草稿写入唯一入口 | `draftChangeService.openDraft` / `approveDraft` / `rejectDraft` / **`revokeDraft`** / `publishDraft`（`backend/app/services/knowledge/draft_change_service.py`） |
| 草稿状态 | `DRAFT → APPROVED → PUBLISHING → PUBLISHED`；驳回 `REJECTED`；**批次撤销 `REVOKED`**（新增，保留行/审计） |
| 审批绑定 | `candidate_digest`（审批后载荷改动 ⇒ 409 `DRAFT_APPROVAL_STALE`） |
| 并发/陈旧 | `base_digest`（打开后生效行被改 ⇒ 409 `DRAFT_BASE_STALE`）；`base_release_id` + `decideBaseline`（基线漂移 ⇒ 409 `DRAFT_BASELINE_DRIFTED`） |
| 发布切换 | 复用 ONT-03 `semanticReleaseService` DRAFT→VALIDATED→ACTIVE（原子；旧 ACTIVE 同事务归档） |
| 影响面 | 复用 `ontology_impact_service.assessReleaseImpact`（未知/不完整/截断 ⇒ 不激活） |
| 关系有效期 | 唯一口径 `relation_validity.py`：左闭右开 `[from,to)`、空结束长期有效、重叠拒绝；`RELATION_VALIDITY_TIMEZONE="Asia/Shanghai"` 仅口径说明，比较用绝对 UTC |

## 2. 两种「关联」的数据类型差异（本轮核心口径）

| 维度 | `DOCUMENT_RELATION`（知识关联） | `SEMANTIC_RELATION`（语义连线） |
|---|---|---|
| 表 | `document_entity_relation` | `ontology_relation` |
| 端点 | 文档 `document_id` × 实体 `(entityType, entityKey)` | 本体类 `source_class_id` × `target_class_id` |
| 类型字段 | `relation_type`（DocEntityRelationType） | `relation_type`（ClassRelationType 白名单） |
| 唯一性 | 0226 放宽：同键可多**不重叠**区间；无期限行部分唯一 | 三元组 `(source_class_id, target_class_id, relation_type)` 唯一 |
| 有效期 | `valid_from` / `valid_to`（左闭右开） | **无有效期列** |
| 是否在 manifest | 否 | 否（manifest 无 relations 分区） |
| 草稿载荷身份 | `documentId/entityType/entityKey/relationType` | `sourceClassName/targetClassName/relationType` |
| 落库时机 | 发布后投影 `DOCUMENT_RELATION` | 发布后投影 `SEMANTIC_RELATION` |
| 历史读写 | **保留**（文档服务既有增删改查不变；有未发布草稿时 409 拦直写） | 既有 `POST/DELETE /ontology/relations` 保留；有未发布草稿时 409 拦直写 |

## 3. 草稿类型与载荷（`draft_manifest.py`）

- 已有：`PROPERTY` / `CLASS` / `DOCUMENT_RELATION`（字段与 0226 相同，未改语义）。
- 新增：`SEMANTIC_RELATION`
  - **CREATE** 载荷：`sourceClassName`、`targetClassName`、`relationType`（必填身份三元组）、`description`（可选）；白名单外键拒 `INVALID_PAYLOAD`。
  - **UPDATE** 载荷：仅 `description`（改端点/类型 = DELETE+CREATE；带身份键 ⇒ `INVALID_PAYLOAD`）。
  - **DELETE** 载荷：`{}`；`targetId = ontology_relation.id`。
- `applyDraftItemsToManifest` 跳过 `SEMANTIC_RELATION`（不进快照）。
- 语义关系校验（`draft_semantic_relation.py`，草稿/预检共用）：
  - 端点类必须**活类**（`ontology_class.valid_to IS NULL`）⇒ 否则 `UNKNOWN_CLASS`；
  - 非自环 ⇒ `SELF_RELATION`；
  - 类型白名单（`ClassRelationType`）⇒ `INVALID_RELATION_TYPE`；
  - 三元组唯一（既有或同批重复）⇒ `DUPLICATE_CODE`；
  - UPDATE/DELETE 目标不存在 ⇒ `TARGET_NOT_FOUND`；
  - 缺必填身份 ⇒ `MISSING_REFERENCE`。
- 语义关系**发布前复核**（切换前）与**幂等落库**（发布后/重放）：按三元组复用、删除不存在行 no-op。

## 4. 批次撤销（`POST /api/v1/knowledge-drafts/{draftKey}/revoke`，admin）

- 作用域 = **一个 `draftKey`（一次成组）**；其他草稿键/其他操作者修订不受影响。
- 未发布草稿整批置 `REVOKED`，`reviewed_by = actor`；**行保留、不删历史**。
- 已发布批次 ⇒ 409 `DRAFT_ALREADY_PUBLISHED`（禁止删除历史版本；回退走发布回滚）。
- 幂等：已全 `REVOKED` 再撤销 ⇒ 200 原样返回。
- 发布中 `PUBLISHING` ⇒ 409 `DRAFT_PUBLISH_BUSY`。
- `REVOKED` 不是「未发布占用」⇒ 旧写入口恢复可用；审批/发布/驳回被拒（`DRAFT_REVOKED`）。

## 5. 统一预检（`POST /api/v1/knowledge-drafts/preflight`，登录可读、零写入）

- 协议版本：`PREFLIGHT_PROTOCOL_VERSION = "v152-int02/1.0"`。
- 请求：`items[] = {kind, operation, targetId?, payload, baseDigest?}`。
- 响应：`{protocolVersion, ok, issues[]}`；issue 结构：`code / message / severity / field / fixHint / itemOrder / targetKind / details`（与 ONT-07 画布问题码、ONT-09 模板问题码同码族）。
- 检查：载荷白名单、类型/操作、端点引用、自环、关系类型、三元组重复（既有+同批）、文档存在性、有效期窗口自洽、区间重叠、类/属性存在与重复、父类/引用类存在、过期修订（`baseDigest` vs `effectiveDigest`）。
- 三个消费方（C2 画布 / C3 导入 / C4 建模）使用同一结果码；`openDraft` 对语义关系复用同一校验（细节码一致）。

## 6. 投影接线与对账（`release_projection_service.py`）

- `PROJECTION_TARGETS = (DOCUMENT_RELATION, SEMANTIC_RELATION, GRAPH, VECTOR)`。
- 发布后（`_recordProjections`）：
  - 四目标登记 `(release_id, target)` 唯一行（`manifest_hash`, `source_digest`, `object_keys`）；
  - `DOCUMENT_RELATION` / `SEMANTIC_RELATION` 立即落库（失败记 `FAILED` + `last_error`，**不回滚已生效版本**，可重放）；
  - `GRAPH` / `VECTOR` 记 `PENDING`（发布回执即提示）；重放调用既有执行器：
    - GRAPH → `OntologyService.syncMissingGraph(session)`；返回 `failedCount>0` 或异常 ⇒ `FAILED`；
    - VECTOR → `OntologyService.syncMissingClassEmbeddings(session)`；失败计数/异常 ⇒ `FAILED`。
- 重放（`POST /releases/{id}/projections/replay`）：
  - 逐目标（一个失败不阻断其他）；失败回滚半成品后记 `FAILED`；成功 `OK`；
  - **无执行器 / 断开**（`unregisterProjector`）⇒ `PENDING` + `last_error` ⇒ **不报成功**；
  - `attempts` 每次 +1；同 `(release,target)` 永远一行；
  - 重放关系投影按 `release_id` 回查已发布草稿项；`source_digest` = 草稿项规范化摘要（图/向量 = `manifest_hash`），`object_keys` 列对象键用于对账。
- 幂等来源：既有同步执行器（MERGE / 只补缺失 / 锁内重判）+ 关系投影按三元组/行 id/删除 no-op。

## 7. 迁移 0233（`0233_v152_int02_semantic.py`，**占用 0233**）

| 变更 | 说明 |
|---|---|
| `knowledge_draft_change.target_kind` CHECK | 加 `SEMANTIC_RELATION` |
| `knowledge_draft_change.status` CHECK | 加 `REVOKED` |
| `knowledge_draft_change.release_id` | 新可空列 + FK `semantic_release.id` (RESTRICT) + 索引 `ix_knowledge_draft_change_release` |
| `release_projection_state.target` CHECK | 加 `SEMANTIC_RELATION` |
| `release_projection_state.source_digest` | `String(64)` 可空 + CHECK 十六进制 |
| `release_projection_state.object_keys` | `JSONB` 可空 + CHECK array |

- 存量行零改写（只改 CHECK / 加可空列）；down_revision=`0232`（单 head）。
- downgrade 不静默删数据：若存在 `SEMANTIC_RELATION` / `REVOKED` / 新 target 行 ⇒ 还原旧 CHECK **响亮失败**。

## 8. 交接字段（给下游）

| 接收方 | 交付物 | 关键字段/口径 |
|---|---|---|
| B1（INT-01） | `draft-contract.json`、`boundary-decision.md` | `validityAt` 需调用方显式传；`RELATION_VALIDITY_TIMEZONE="Asia/Shanghai"`（仅口径）；当前主线 `VALIDITY_END_IS_INCLUSIVE=False` 左闭右开；C02/C09 待签认 |
| A1（INT-04） | 上述 + `projection.csv` | 发布号 = `semantic_release.id` / `version`；投影状态按 `(release,target)`；`sourceDigest`/`objectKeys` 对账 |
| C2（ONT-07） | `draft-contract.json` §consumerMapping | `CREATE_RELATION → SEMANTIC_RELATION/CREATE`（`sourceClassName=sourceCode`, `targetClassName=targetCode`）；预检 `/preflight`；撤销 `/revoke` |
| C3（ONT-09） | 同上 | 模板 `relations` 映射 `SEMANTIC_RELATION/CREATE`；一次导入 = 一个 `draftKey`；确认前先预检；撤销按 `draftKey`；新类优先单独发布后再建关系草稿 |
| C4（ONT-08） | 同上 | `RELATION` 候选映射 `sourceClass→sourceClassName`、`targetClass→targetClassName`；对象/属性/指标关联映射见契约；`RULE` 仍交 B2 |
| D1（INT-07） | 同上 + `rollback.md` | 写面要求 admin；回退不恢复撤权事实；投影重放/回退审计可查；J04 引用 A 线 |

## 9. 依赖方向与边界（不越线）

```
api/v1/knowledge_drafts.py
   ├─ draft_change_service ── draft_manifest / draft_semantic_relation
   │                         ├─ ontology_impact_service (既有)
   │                         ├─ semantic_release_baseline / semantic_release_service (既有)
   │                         └─ release_projection_service（记账/重放/执行器）
   ├─ draft_preflight ── draft_semantic_relation / relation_validity (既有)
```
- 不反向依赖 `ontology_service` / `document_service`（仅在 `release_projection_service` 的默认执行器里**调用**既有 `OntologyService`）；`document_service` 维持局部 import。
- 不改 B 线查询口径 / A 线问答 / D 线授权；不改下游 C2/C3/C4 适配层（由各自批次接入）。
- **已知限制**：
  1. 语义关系端点类必须已经在 `ontology_class`（含 id）；同批新建类不可直接当语义关系端点（类草稿只进快照，不写治理表）。
  2. 语义关系 / 文档关联均不在 `semantic_release.manifest_json` 里 ⇒ 回滚 manifest 副本不会自动撤销关系表改动；`replay` 按目标 release 绑定的草稿项幂等重放。
  3. 真实语义向量召回质量不在本包（需真实模型/语料，属 A/B 线）。
```
