---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/semantic_releases.py
  - backend/app/services/semantic_release_service.py
  - backend/app/services/semantic_release_support.py
  - backend/app/services/semantic_release_checks.py
  - backend/app/services/semantic_release_check_service.py
  - backend/app/services/semantic_release_check_types.py
  - backend/app/services/semantic_release_domain_checks.py
  - backend/app/services/semantic_release_design_checks.py
  - backend/app/services/semantic_release_context_facts.py
  - backend/app/services/semantic_registry_service.py
  - backend/app/services/semantic_manifest_common.py
  - backend/app/services/semantic_schema_adapter.py
  - backend/app/domain/semantic_manifest_schema.py
  - backend/app/domain/semantic_manifest_version.py
  - backend/app/domain/semantic_release_models.py
  - backend/alembic/versions/0142_semantic_release.py
  - backend/alembic/versions/0155_semantic_release_check.py
  - backend/app/config.py
  - backend/app/main.py
  - backend/app/tests/_testapp.py
  - backend/app/tests/integration/test_semantic_release_route_auth.py
  - backend/app/tests/integration/test_route_auth_guard.py
  - frontend/src/pages/SemanticReleasePage.tsx
tags: [业务域, 语义发布, 治理, 版本管理]
---

# 语义发布（Semantic Release）

> 把「本体治理表」编译成一份**可哈希、可回放、可激活**的语义快照并对外发布的链路；
> 边界是**本体/指标/绑定/域的治理内容**，不含文档、不含用户、不含运行时指标。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `/semantic-release`（`SemanticReleasePage`） | `GET /api/v1/semantic/releases` | `semantic_release` | 发布列表（新→旧），按 `status` / `domainCode` 过滤 |
| 同上 | `GET /api/v1/semantic/releases/active` | `semantic_release` | 当前激活快照；**未发布返回 200 + null**（不是 404） |
| 同上 | `GET /api/v1/semantic/releases/{releaseId}` | `semantic_release` | 快照详情（含完整 manifest 正文），**fail-closed**：哈希不符即拒 |
| 同上 | `GET /api/v1/semantic/releases/{releaseId}/checks` | `semantic_release_check` | 逐项校验结论（`PASS` / `FAIL` 都落表） |
| 同上（建草稿弹窗） | `POST /api/v1/semantic/releases` | `semantic_release` | 编译治理表 → DRAFT 快照（**允许带阻断项落库**） |
| 同上（行内按钮） | `POST .../{releaseId}/validate` | `semantic_release` + `_check` | DRAFT → VALIDATED |
| 同上（行内按钮） | `POST .../{releaseId}/activate` | `semantic_release` | VALIDATED → ACTIVE，同作用域旧 ACTIVE 同事务归档 |
| 同上（行内按钮） | `POST .../{releaseId}/archive` | `semantic_release` | ACTIVE → ARCHIVED（人工下线，终态） |
| 同上（回滚弹窗） | `POST .../{releaseId}/rollback` | `semantic_release` | **副本式**回滚：以历史版本为源新建 DRAFT→VALIDATED→ACTIVE |
| （无前端） | `POST /api/v1/ontology-discovery/proposals/{id}/publish` | `discovery_proposal` + `semantic_release` | 发现提案（G4）发布唯一写口 |

## 业务逻辑

### 状态机（唯一依据：`SemanticReleaseStatus` 文档串）

```
DRAFT → VALIDATED → ACTIVE → ARCHIVED
```

合法迁移矩阵硬编码在 `backend/app/services/semantic_release_service.py:104-109`
（`_ALLOWED_TRANSITIONS`）。**ARCHIVED 是终态**（`frozenset()`）；非法迁移抛
`ConflictError` ⇒ HTTP **409**（不是 500）。

实现≠直觉的点：

- **DRAFT 允许带阻断项落库**（`semantic_release_service.py:154-202`）。评审要看的
  是「编译出来的是什么」，被闸门拦下的内容也必须在预览里可见；阻断项在
  DRAFT 阶段是**预览**而非拒绝。
- **VALIDATED 阶段才硬拒绝**：`status=PUBLISHED` 的 RATIO/DIFFERENCE 指标缺分子/
  分母落点 ⇒ 阻断；`DRAFT` 指标同型问题仅告警（`semantic_release_service.py:121-135`）。
- **激活是「顶替」语义**而不是「并存第二条」：同作用域原有 ACTIVE 在**同一事务**
  里归档（`semantic_release_service.py:484-493`）。
- **回滚不是状态回退而是副本**（`semantic_release_service.py:538-636`）：以目标
  历史版本为源**新建**一行，`manifest_hash` 与源**逐字相同** ⇒ 回滚语义是
  「回到那个内容」而不是「重新编译一次」（重编译会带上治理表的最新变化）。
  若把 ARCHIVED 改回 ACTIVE，历史行会「复活」，审计里「曾经下线」的事实被抹掉。

### 三个阶段的校验口径必须一致

`_persistDraft`（草稿）、`markValidated`、`activate` 三个阶段都用
`_evaluateReleaseChecks` / `_draftChecks`（`semantic_release_support.py:341-410`），
且**候选统计按已存快照里的类收窄**（`_manifestClassNames(row.manifest_json)`）⇒
同一份快照在三个阶段算出的候选数一致（否则「报告可复算」破功：草稿说 0 个候选、
validate 说 3 个）。

⚠️ **闸门结论与落表行来自同一份校验项集合**（`semantic_release_service.py:263-270`）。
此前是「闸门算一遍、落表再算一遍」⇒ 两边可能静默错位。

### 失败路径「证据先行」——提交后再抛错

`markValidated` / `activate` / `rollback` 在校验失败时**先落 check 行 + 审计并
`session.commit()`，再把原异常抛回**（`semantic_release_service.py:424-435`、
`470-482`、`600-615`）。

⇒ **调用方不得把本方法包进更大的事务里**，否则「抛异常 ⇒ 外层回滚」会把刚落下的
证据一起回滚（M1-a DoD 第 3 条：「失败结论必须可查」）。

回滚失败时副本的版本号会被换成**合成版本号** `请求版本#b<副本id>`
（`semantic_release_support.py:252-267` `blockedVersion`）⇒ 用户请求的那个版本号
空出来可以重试，否则重试只会收到「版本已存在」的误导性 409。

### 域切片（D-10）

`domainCode` 非空 ⇒ 编译**全量**后按域切片，存进快照的是**切片**不是全量
（`semantic_release_service.py:182-183`、`semantic_release_support.py:150-167`）。
切片做**引用闭合补齐**（切片内指标引用到的类、JOIN 邻居取不动点、其父类闭包），
且**切片是幂等的**（对切片再切一次得到同一份 ⇒ 校验项可只依赖已存快照复算）。

### 发布前的校验与对账

校验项目录（`semantic_release_checks.py:36-64` 文档串 + 各模块常量）：

| code | severity | 判据 |
|---|---|---|
| `SNAPSHOT_INTEGRITY` | ERROR | 快照规范化 / 体量 / 哈希一致 |
| `MANIFEST_SCHEMA` | ERROR | Manifest 满足其 `schemaVersion` 对应契约 |
| `METRIC_SOURCE_PRESENT` | WARNING | 指标有源类引用 |
| `METRIC_NUMERATOR_LANDING` | WARNING/ERROR | 分子度量有落点类（PUBLISHED 的 RATIO/DIFFERENCE ⇒ ERROR） |
| `METRIC_DENOMINATOR_LANDING` | WARNING/ERROR | 同上（分母） |
| `CHECKS_TRUNCATED` | ERROR | 结论条数超上限（报告不完整 ⇒ 阻断） |
| `DOMAIN_SLICE_EMPTY` | ERROR | 域切片为空 |
| `DOMAIN_SLICE_CROSS_DOMAIN` | WARNING | 为满足引用契约补齐了跨域依赖类 |
| `SOURCE_BINDING_CANDIDATE` | WARNING | 仍有未确认（候选）绑定（D-3 治理债） |
| `SOURCE_BINDING_JOIN_MISSING` | **ERROR** | 绑定所属类在整个本体里零 JOIN 边（孤岛） |
| `SOURCE_BINDING_PROPERTY_UNBOUND` | WARNING | 类已绑源表，但有属性没绑 `sourceColumn` |
| `CLS-001` / `CLS-002` / `REL-001` / `AGT-001` / `GRF-001` / `MET-002` | 混合 | 设计稿 §5.5 的设计级校验码（实现见 `semantic_release_design_checks.py:64-69`） |

`severity` 与 `result` **刻意正交**（`semantic_release_checks.py:22-32`）：
`severity` = 「若这条失败会有多严重」，`result` = 「本次结论」。
⇒ `PASS` 行仍带 severity ⇒ 「全 PASS 的报告」也能告诉读者每项的风险面。

**`PASS` 行也落表**——只落失败项会让评审看到空表，「通过」与「没跑」不可区分
（`semantic_release_checks.py:34-38`）。落表用**覆盖写**
（`DELETE` 旧行 + 写新行，同一事务，`semantic_release_check_service.py:64-110`）。

**上限从契约推导，不写死**（`semantic_release_checks.py:141-152`
`MAX_CHECKS_PER_RELEASE`）。写死一个「看起来更宽」的数会出事：契约允许的合法
manifest 也会被截断，而截断丢的是**尾部**校验项——尾部往往正是最后一条指标的
ERROR 结论行。截断**不静默**：保留前 N-1 条，最后一条换成 `CHECKS_TRUNCATED`
（ERROR/FAIL）合成行 ⇒ 报告不完整就不许放行（`semantic_release_checks.py:209-230`）。

### 确定性：Manifest 的字节可复算

- `canonicalManifestJson`（`backend/app/domain/semantic_manifest_schema.py:428-440`）：
  `json.dumps(sort_keys=True, ensure_ascii=False, separators=(",",":"), allow_nan=False)`
  → `.encode("utf-8")` → `manifestHash` = SHA-256 小写十六进制
  （`semantic_manifest_schema.py:442-444`）。
- `allow_nan=False` 很重要：NaN 不是合法 JSON，放过去会让哈希在其他语言里算不出来。
- **Manifest 里任何位置都不得出现自增 id**（`class_id` / `classId` /
  `datasourceId` / `targetClassId`）。同类缺陷已出现两次（`measure.class_id`、
  `kpis[].datasourceId`），都改成业务名（`className` / `datasourceName`）。
  反向守卫在 `backend/app/tests/unit/test_semantic_manifest_schema.py::test_manifest_carries_no_instance_ids`。
- 编译侧与渲染侧必须用**同一个排序键**（`semantic_manifest_common.py:19-41`
  `propertyNameSortKey` / `joinKeySortKey`）⇒ 两侧才能渲染出逐字节相同的 schema
  文本，否则开闸 = 静默换 prompt。
- 孤立 UTF-16 代理项（`"\ud800"`）能过 `json.loads` 与 Schema，只在 `.encode()`
  炸 ⇒ `_ensureCanonicalizable`（`semantic_manifest_schema.py:412-425`）必须走完整
  `manifestHash`（含 encode），把 `UnicodeEncodeError` 转成 `ManifestSchemaError`，
  否则会漏成 500。

### 版本分发（v1 / v2）

`MANIFEST_SCHEMAS = {v1, v2}` 注册表（`semantic_manifest_schema.py:346-351`），
`validateManifest` **按 `manifest.schemaVersion` 分发**（`semantic_manifest_schema.py:392-406`）：

- 命中哪版用哪版 Schema + 引用闸；
- **未知版本直接拒绝**（不放行、不猜）；
- **v1 快照继续按 v1 校验**（历史快照不许被新契约判死）。

⚠️ 升版是连锁面，不是改一行常量——五处必须一起处置：① ORM `server_default` +
DB 默认值；② `semantic_schema_adapter.schemaVersionMismatch` 只认当前版本 ⇒
库里 v1 ACTIVE 快照会**降级直读治理表**（功能正确、性能回退）；③ `PASS` detail
要写**实际版本**；④ diff 引擎的 `COVERED_SECTIONS` 要含新分区（少**数据源**维度 ⇒
同一类同表在两个数据源的绑定被挤成一条 ⇒ 变更被吞，静默不报错）；⑤ 夹具版本
必须与 DB 默认值一致。

版本字面量住在**零 import 的叶子模块** `app/domain/semantic_manifest_version.py`
（`SCHEMA_VERSION_V1` / `_V2` / `SCHEMA_VERSION = SCHEMA_VERSION_V2`）——
注册表的**键**与每版 Schema 的 `schemaVersion` const 都必须用字面量，不得用
「当前版本」，否则升 v3 时 v2 从注册表消失、已发布的 v2 快照当场变「未知版本」。

### 发布指针 CAS 与缓存失效

- **ACTIVE 是「同域最多一条」**：部分唯一索引
  `uq_semantic_release_one_active`（`ON COALESCE(domain_code, '')` WHERE
  `status='ACTIVE'`）在库侧兜底并发激活（`0142_semantic_release.py:109-115`）。
  撞索引 ⇒ `IntegrityError` ⇒ 409（`semantic_release_service.py:496-503`）。
- **版本号唯一分作用域**：全局用 `uq_semantic_release_global_version`
  （WHERE `domain_code IS NULL`）；域用 `uq_semantic_release_domain_version`
  ⇒ **不同域可以用同一个版本号**，同一域内不行
  （`semantic_release_support.py:215-237`）。
- **状态字面量钉死在库侧**：`ck_semantic_release_status`
  （`status IN ('DRAFT','VALIDATED','ACTIVE','ARCHIVED')`）——因为
  `uq_semantic_release_one_active` 的谓词是字面量 `status = 'ACTIVE'`，
  大小写/空格变体会绕过它。
- **快照形状/哈希格式钉死**：`ck_semantic_release_manifest_is_object`
  （`jsonb_typeof(manifest_json)='object'`）、`ck_semantic_release_manifest_hash_sha256`
  （`~ '^[0-9a-f]{64}$'`）。
- **缓存失效必须在提交之后**（D8 约定，`semantic_release_service.py:505-506`）：
  `semanticRegistry.invalidate()` 在 `session.commit()` 之后调用。提交前失效会让
  并发读把旧行重新读回缓存。
- 缓存还有**代数守卫**：`getActive` 读库前记下 `self._generation`，读完若代数变了
  就不回填（`semantic_registry_service.py:140-166`），否则旧快照会被永久缓存。
- 读路径的 `getById` 与写路径的 `verifySnapshotIntegrity` **共用同一个 `_toSnapshot`**
  ⇒ 「读拒绝、写放行」不可能出现（`semantic_registry_service.py:291-333`）。

### ⚠️ 「发布对账漏核 document_id/version_id」——本域不适用，但同类缺陷真实存在

本域（语义发布）的对账维度是**manifest 内容**：分区齐全、引用闭合、指标落点、
绑定孤岛、域切片闭合。**语义 manifest 的 7 个分区
（`domains` / `classes` / `joins` / `metrics` / `kpis` / `businessObjects` /
`sourceBindings`，`semantic_manifest_schema.py:302-327`）里没有 `document_id` /
`version_id`** ⇒ 语义发布不存在「漏核文档维度」这一类污染。

**但同类缺陷在文档索引发布链真实存在且已修**：`document_index_publish_service.py`
的对账原先只核「条数 + chunk_id 集合」⇒ chunk_id 全对但 `document_id`/`version_id`
指向别处（**污染候选**）会被放行（指针切过去 ⇒ 检索可能返回他人文档内容）；
修法是对账输出加 `version_id` + `_ownershipMatches`（`document_index_publish_service.py:387-404`），
任一维不符 ⇒ `INDEX_V2_PUBLISH_CHUNK_MISMATCH`、保持 WRITTEN、指针不动。

⇒ 教训可迁移：**「数量对 + 标识集合对」不等于「归属对」**。任何对账都必须显式
核对归属维度（谁、哪个版本），否则污染候选会被指针切换放行。

## 架构与数据流

```
写路径（SemanticReleaseService，semantic_release_service.py）
  createDraft
    ├─ _validateActor / _validateNote / _normalizeVersion / validateDomainCode
    ├─ _requireDomainExists（域必须存在，否则 422）
    ├─ _requireVersionFree（同作用域版本号查重 → 409）
    ├─ _compileOrReject（compileManifest；源绑定不满足不变量 ⇒ 422 不是 500）
    ├─ _sliceIfDomain（域切片 + 引用闭合补齐）
    ├─ _validateManifestOrReject（ManifestSchemaError → ValidationError 422）
    ├─ canonicalManifestJson → 体量闸（MAX_MANIFEST_BYTES = 4 MiB）
    └─ _persistDraft
         ├─ _draftChecks（校验项集合：单一事实源）
         ├─ SemanticReleaseCheck 落表（覆盖写）
         ├─ _recordAudit
         └─ commit ──► semanticRegistry.invalidate()（提交后才失效）

  markValidated / activate
    ├─ _lockRelease（SELECT ... FOR UPDATE，串行化状态迁移）
    ├─ _requireTransition（非法迁移 ⇒ 409）
    ├─ _evaluateReleaseChecks（完整性 → Schema → 闸门）
    ├─ replaceChecks（落表）
    ├─ 失败：_recordBlockedAudit → commit → 抛原异常（证据先行）
    └─ 通过：_applyStatus → commit → invalidate()

  activate 额外
    ├─ _lockActivesInScope（同作用域 ACTIVE 行锁）
    ├─ 归档旧 ACTIVE → **先 flush 归档，再写目标 ACTIVE**
    │   （SQLAlchemy unit of work 按主键排序发 UPDATE；目标 id 更小时
    │    会「目标先 ACTIVE、旧版后 ARCHIVED」⇒ 瞬时两条 ACTIVE 撞唯一索引，
    │    让合法的回滚确定性失败并误报成并发冲突）
    └─ commit ⇒ IntegrityError ⇒ 409（并发激活）

读路径（SemanticRegistry，只读 + 缓存）
  getActive(domainCode) → TTL 缓存 → 读库（ACTIVE + domain 过滤，limit 1）
  getById(releaseId)    → _toSnapshot（规范化 + 体量 + 哈希 ⇒ fail-closed）
  listReleases/countReleases → 同一套筛选条件构造（避免 rows 2 条 / total 5）

消费路径（semantic_schema_adapter）
  loadClassesForSchema → 取 ACTIVE 快照
    ├─ 完整性校验不过 / 快照落后于召回子集 / 内容畸形 ⇒ **降级直读治理表**（不炸问答）
    └─ schemaVersionMismatch（库里 v1、代码 v2）⇒ 降级直读 + 记 error
```

## 接口契约

路由注册：`backend/app/main.py:841-855` 与 `backend/app/tests/_testapp.py:349-360`
**两处手工装配**（同一开关 `ENABLE_SEMANTIC_RELEASE`、同一 admin 门禁）。

| 端点 | 鉴权 | 幂等 / 错误码 |
|---|---|---|
| `GET /api/v1/semantic/releases` | `requireAdmin`（include 层） | `globalOnly` 与 `domainCode` 同时给 ⇒ 422（`MSG_SEMANTIC_RELEASE_SCOPE_CONFLICT`） |
| `GET /api/v1/semantic/releases/active` | `requireAdmin` | **未发布 = 200 + null**（不是 404） |
| `GET /api/v1/semantic/releases/{releaseId}` | `requireAdmin` | 404 不存在；**哈希不符 ⇒ 领域异常（fail-closed）** |
| `GET /api/v1/semantic/releases/{releaseId}/checks` | `requireAdmin` | 分页语义：`rows` 是**当前页**，`total`/`summary` 覆盖**全部行** ⇒ 翻页时 summary 不会变成「这一页没有 ERROR ⇒ 整体通过」 |
| `POST /api/v1/semantic/releases` | `requireAdmin` + 端点 `getCurrentUser` | 201；版本冲突 409；域不存在 422；manifest 不合契约 422；体量超限 422 |
| `POST .../{releaseId}/validate` | 同上 | 非法迁移 409；闸门阻断 409；Schema 不合 ⇒ `ManifestSchemaError`（ValueError 系，非 409/422——「快照坏了」不是资源冲突） |
| `POST .../{releaseId}/activate` | 同上 | 非法迁移 409；闸门阻断 409；并发激活撞唯一索引 ⇒ 409 |
| `POST .../{releaseId}/archive` | 同上 | 非法迁移 409 |
| `POST .../{releaseId}/rollback` | 同上 | 必须给**新版本号**（不复用旧号）；闸门阻断 409 |

所有响应带 `Cache-Control: no-store`（`semantic_releases.py:58-60`）——治理快照
（含 `created_by` / `note`）不进浏览器/代理缓存。

**`/{releaseId}/checks` 与 `/{releaseId}` 的 fail-closed 差异是刻意的**
（`semantic_releases.py:150-152`）：详情端点会拒掉被篡改的快照（完整性），
而 checks 端点**故意仍可读**历史校验证据——证据要能被取到才有意义。

## 规则与约束

1. **整组 admin-only**。只读的是业务数据，但草稿/归档版本与 `created_by`/`note`
   属于治理元数据，不对普通用户开放（`semantic_releases.py:3-6`）。
2. **开关关闭 ⇒ 整组不注册**（404），import 也留在条件内。
3. **启动期告警（不阻塞）**：`semanticReleaseAuthMisconfiguration`
   （`backend/app/config.py:509-531`）——`ENABLE_SEMANTIC_RELEASE=true` 但鉴权仍为
   stub ⇒ 任意客户端可伪造 `X-User-Roles: admin` 读取完整语义快照。
   与 `productionAuthMisconfiguration` 同款处理：**只告警，不阻塞**（本地/测试依赖
   stub 鉴权）。同款告警还有 `semanticRegistryNl2sqlAuthMisconfiguration` /
   `semanticRegistryRagAuthMisconfiguration` / `knowledgeFacadeAuthMisconfiguration` /
   `workflowAuthMisconfiguration`（`backend/app/main.py:186-221`）。
4. **路由鉴权守卫是机器强制的**：`backend/app/tests/integration/test_route_auth_guard.py`
   要求「全应用未鉴权路由集合 ⊆ 白名单」，且带**展开失效守卫**
   （`MIN_ENUMERATED_ROUTES = 300`，枚举不到路由时必须红而不是空集通过）。
   本域另有专用守卫 `backend/app/tests/integration/test_semantic_release_route_auth.py`：
   开关开启时路由集合**恰好 9 条**（4 读 + 5 写，集合相等）；每条路由依赖链里
   同时声明 `requireAdmin` 与 `getCurrentUser`；开关关闭时一条都不注册。
5. **体量上限** `MAX_MANIFEST_BYTES = 4 * 1024 * 1024`（`semantic_registry_service.py:54`），
   超限 ⇒ 422（`MSG_SEMANTIC_RELEASE_MANIFEST_TOO_LARGE`）。
6. **分页上限**：`DEFAULT_LIST_LIMIT = 50`、`MAX_LIST_LIMIT = 200`、`MAX_RELEASE_ID = 2**63-1`。
7. **`domainCode` 长度上限 20**，与 `semantic_release.domain_code` 列宽一致
   （`semantic_releases.py:53`）。
8. **备注不截断**：`note` 是 `Text` 列，库里没有列宽兜底 ⇒ 超长直接 422，
   截断会静默改写审计里的人类可读说明（`semantic_release_support.py:239-249`）。
9. **发现提案发布的红线**：发现域不写 `semantic_release` 行（F1），
   `/proposals/{id}/publish` 只能调 `publishProposal`
   （`semantic_release_service.py:315-381`）；提案的 manifest 是「候选后的完整快照」，
   与当前治理表**未必一致** ⇒ 必须走 `createDraftFromManifest` 而不是 `createDraft`
   （否则发布出去的是「治理表现状」而不是「审核过的提案」）。
10. ⚠️ **已知缺口（需核）**：`semantic_release_check` 表的 `detail` 字段在响应里
    以 JSON 形式回吐；前端 `SemanticReleasePage.tsx:216-220` 做了
    `JSON.stringify(value).slice(0, 160)` 截断。**待核**：后端 `jsonschema` 的
    `err.message` 会把被拒的值原样嵌进去（可能几十 KB）⇒ 前端截断只是显示层保护，
    落库侧已在 `semantic_manifest_schema.py:_schemaErrors` 做消息截断
    （应查 `backend/app/domain/semantic_manifest_schema.py` 的 `_MAX_REPORTED_ERRORS`
    与错误消息截断实现，确认落库内容长度已被限制）。

## 相关条目

- [[kpi-metric-technical-form]] — 语义 manifest 的 `metrics` / `kpis` 分区来自
  KPI 治理链；口径权威链与双轨制在这里
- [[metric-pipeline]] — `kpi_catalog` 与 `ontology_metric` 的字段级事实
- [[nl2sql-engine]] — 发布快照被 NL2SQL 影子接入消费（降级直读口径）
- [[model-router]] — 语义发布开关的启动期告警与模型路由治理同源
- [[data-model]] — `semantic_release` / `semantic_release_check` 的表结构与约束
- [[operations-runbook]] — 快照完整性异常与降级直读的排障路径
- [[system-capability-map]] — 本域在能力地图中的位置
- [变更 SSOT：M1-1.2 发布校验落表](../changes/2026-11-18-m1-semantic-release-check/summary.md)
- [变更 SSOT：语义发布底座（P1b/D8–D11）](../changes/feat-semantic-release-a/summary.md)
- [变更 SSOT：采购域发布编排（M1-1.3）](../changes/2026-11-19-m1-procurement-domain-release/summary.md)
