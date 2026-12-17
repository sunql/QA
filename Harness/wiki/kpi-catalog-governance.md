---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/kpi_catalog.py
  - backend/app/api/v1/kpi_diagnose.py
  - backend/app/services/kpi_catalog_service.py
  - backend/app/services/kpi_metric_reconcile.py
  - backend/app/services/kpi_metric_spec.py
  - backend/app/services/kpi_metric_publish_gate.py
  - backend/app/services/kpi_metric_audit.py
  - backend/app/services/kpi_runtime_audit.py
  - backend/app/services/kpi_status_machine.py
  - backend/app/services/kpi_metric_switches.py
  - backend/app/services/kpi_contract_builder.py
  - backend/app/services/kpi_match_cache.py
  - backend/app/services/kpi_vector_graph_sync.py
  - backend/app/services/kpi_governance_normalizer.py
  - backend/app/domain/models.py
  - backend/app/domain/enums.py
  - backend/app/domain/schemas.py
  - backend/app/main.py
  - frontend/src/pages/KpiCatalogPage.tsx
  - frontend/src/pages/KpiGovernancePage.tsx
  - frontend/src/api/kpiGovernance.ts
tags: [业务域, KPI, 治理, 指标]
---

# KPI 目录与治理面（KPI Catalog + Governance + Diagnose）

> KPI 业务目录的 CRUD 与治理观测面：谁可以写、什么状态下能发布、口径与
> 技术形态对不对账、运行时实际走了哪一层。边界是**KPI 治理元数据与观测**，
> 口径权威链本身在 [[kpi-metric-technical-form]]。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `/kpi-catalog`（`KpiCatalogPage`） | `GET /api/v1/kpi-catalog` | `kpi_catalog` | 列表（按 `kpi_code` 升序）；`unbound=true` 只返未绑数据源的行 |
| 同上 | `GET /api/v1/kpi-catalog/search?q=&threshold=&limit=` | `kpi_catalog` | L1 语义匹配搜索（`confidence ≥ threshold`，降序） |
| 同上（新建/编辑弹窗） | `POST` / `PUT /api/v1/kpi-catalog[/{id}]` | `kpi_catalog` + `kpi_catalog_history` + `audit_log` | **写入口 admin-only**；`revision_count` 每次 PUT +1 |
| 同上（行内删除） | `DELETE /api/v1/kpi-catalog/{id}` | `kpi_catalog` + Milvus + Neo4j | admin-only；审计 before 快照 |
| 同上（行内按钮） | `POST /api/v1/kpi-catalog/{id}/embedding` | `kpi_catalog` + Milvus + Neo4j | 单条向量重建；**非 PUBLISHED ⇒ 409** |
| 同上（顶部按钮） | `POST /api/v1/kpi-catalog/embeddings/sync-missing` | `kpi_catalog` + Milvus + Neo4j | 全量对账（补缺失 + 删孤儿），幂等 |
| 同上 | `POST /api/v1/kpi-catalog/bulk-bind-datasource` | `kpi_catalog` + `kpi_datasource_binding` | 批量绑数据源，上限 1000 行，逐行 commit 部分成功 |
| 同上 | `GET /api/v1/kpi-catalog/{id}/datasource-suggestions` | `kpi_catalog` + `schema_cache` | 绑定建议（**只读提示，不写库**） |
| 同上 | `GET /api/v1/kpi-catalog/{id}/history[/{revision}]` | `kpi_catalog_history` | 历史快照回放（按 revision 倒序） |
| `/kpi-governance`（`KpiGovernancePage`） | `GET /api/v1/admin/kpi/governance-summary` | `kpi_catalog` + `ontology_metric` + `audit_log` | 治理看板聚合（admin-only） |
| （**无前端消费者**） | `GET /api/v1/admin/kpi/diagnose?question=` | 同上 | 问句 ⇄ KPI ⇄ 技术形态 ⇄ 注入门禁全链路诊断（admin-only） |

## 业务逻辑

### 口径权威链（引用，不复制）

`kpi_catalog`（治理签字）→ `ontology_metric`（技术形态）→ `ontology_metric_source`
（多源类）。权威关系、双轨制、Tier A/B/C 与三层对账见 [[kpi-metric-technical-form]]。
本条目只讲**治理面与诊断面**：谁能改、什么状态能发布、对账结论怎么读。

### 写入口一律 admin —— 不是「权限洁癖」，是劫持面

KPI 的 `kpi_name` 与 `semantic_keywords` 决定 L1 语义匹配与 B3 契约注入的
**方向**（`kpi_catalog.py:6-9`）⇒ 任何登录用户可写就等于可劫持这两条决策
（feat-kpi-match-v2 评审 HIGH-1）。

实现≠直觉：**`KpiCatalogService` 里的 owner-based `AclService` 仍在，但不再做权限闸门**
（`kpi_catalog.py:11-12`：「Phase 4.5 的 owner-based AclService 仍在 service 层保留
（admin 恒通过），用于审计语义；不再依赖它做权限闸门」）。
`updateKpi` / `deleteKpi` 里仍调 `self._acl.assertCanModify(...)`
（`kpi_catalog_service.py:281-286`、`365-370`）⇒ **owner 语义现在是双闸而不是唯一闸**，
路由层 admin 才是硬边界。

前端同样按 `isAdmin` 隐藏写操作列（`KpiCatalogPage.tsx:49`、`215-216`、`277`、`314`）
—— 但**前端隐藏不是授权**，后端 403 才是。

### 状态机：KPI 与指标的流转矩阵不同

`backend/app/services/kpi_status_machine.py`（纯函数，不查库，写库/入队/审计**之前**调用）：

- KPI：`DRAFT → PUBLISHED → DEPRECATED → DRAFT`（`kpi_status_machine.py:29-35`）
- 指标：`DRAFT ↔ PUBLISHED`，但 **`PUBLISHED → DRAFT` 仅当没有已发布 KPI 挂靠**
  （`kpi_status_machine.py:37-42`、`97-116`）——否则已发布 KPI 会指向草稿口径。

非法流转 ⇒ `ConflictError`（HTTP 409，detail=`INVALID_STATUS_TRANSITION`）⇒ **零副作用**
（在写库/入队/审计之前拒绝）。**同态（src == dst）是 no-op**；未知状态即便同态也拒绝
（失败关闭：未知 ≠ 放行）。

⚠️ 判定必须用**归一前的目标状态**（`kpi_status_machine.py:47-58` 的 `_statusValue`
把枚举成员取 `.value`、str 原样、其它非 None 类型 `str(value)` ⇒ 矩阵查不到 ⇒ 失败关闭）。

### 发布闸门：开关关闭时只观察不阻断

`enforceKpiPublishGate`（`kpi_metric_publish_gate.py:446-473`）：

- 闸门**不通过**且开关 `KPI_METRIC_GATE_ENABLED` **关闭** ⇒ 只 `logger.warning` 放行
  （「数据没补齐前只观察不阻断」）；
- 开关**开启**且不通过 ⇒ 抛 `ConflictError`（409）。

闸门项（`buildKpiGateItems`，`kpi_metric_publish_gate.py:153-192`）覆盖：
`metric_linked` / `metric_status` / `execution_source` / `datasource` /
`metric_type` / `numerator` / `denominator` / `grain` / 比率聚合阶 / 对账 verdict。

**创建时即 PUBLISHED 也要过闸**（`kpi_catalog_service.py:234-236`）——不能先建
DRAFT 再改 PUBLISHED 绕过。

⚠️ **同一请求里既改挂靠又发布 ⇒ 按新值判定**（`kpi_metric_publish_gate.py:399-404`）：
`metricId`/`datasourceId`/`governance` 允许覆盖，未覆盖（默认 `UNSET`）沿用实体现值，
显式传 `None` 表示「本次要清空挂靠」⇒ 按「无挂靠」判定。
实现上由 `_publishGateOverrides(entity, updates)`（`kpi_catalog_service.py:140`）
把本次的 `updates` 折成覆盖值。

### 对账三层与三档

`kpi_metric_reconcile.py` 的三层：`technique_internal`（层 1，技术形态自洽）/
`governance`（层 2，治理 vs 技术）/ `executable`（层 3，可执行性）。

三档 verdict：`pass` / `mismatch` / `unknown`（`kpi_metric_reconcile.py:33-35`）。

⚠️ **层 2 是裁决层**：`reconcileMetric` 的 verdict **只取层 2**（`kpi_metric_reconcile.py:189-196`
的 `_result`）；层 1/3 的 mismatch 会并入 findings 并置 `degraded=True`
⇒ **degraded pass 会以 `verdict='pass', degraded=true` 落库**。这是治理看板
「passCount 不是通过率」的根源（见下）。

原因码是有闭集的一级目录（`kpi_metric_reconcile.py:37-55`），例如
`structured_column_missing_in_formula` / `governance_columns_absent` /
`grain_mismatch` / `ratio_aggregation_order_missing` /
`technical_measure_unjudgeable` / `governance_token_unresolvable` 等。

### ⚠️ 治理看板：`passCount` 不是通过率，且会**严重低估**真实 pass

`kpi_diagnose.py:_governanceReconcile`（`kpi_diagnose.py:502-560`）的 docstring
写得很直白：

- P1 起 `recordReconcileResult` **只在 findings 非空时写审计**（避免噪声）
  ⇒ **干净 pass 从不落库**；
- 但 degraded pass（层 1/3 mismatch）会以 `verdict='pass'` 落库。

⇒ `passCount` = 「窗口内**实际落库的** pass 行数」，其中**只有 degraded pass 会落库**。
把它当「通过率」读会得到一个既不是比率、又系统性偏小的数字。

### ⚠️ 看板口径刻意比运行时**窄**（数据面异常要暴露，不悄悄合并）

`metrics.byExecutionSource`：看板只把 `NULL` / 空串归入 `NONE`
（`kpi_diagnose.py:481-490`）；运行时用 `(execution_source or "").strip().upper()`
归一后判缺失（`kpi_execution_service`）。
⇒ 非 API 写入的变体（如 `" none "`、`"None"`）**各落各桶** ⇒ 让数据面异常暴露，
而不是在看板上悄悄合并。**两处口径不同是刻意的**，不是漂移。

### ⚠️ 命中率是**近似**口径，且分母 0 ⇒ null 不是 0

`runtime.hitRate = 事件数 / 窗口内 chat 回答数`（`kpi_diagnose.py:646-651`）：

- 澄清问句与「KPI 命中但旧路径构答失败」的问句**没有事件** ⇒ 分子系统性偏小；
- 精确匹配命中率以 50 题语料评测为准，不在此处推断；
- **分母为 0 时 `hit_rate = None`**（不是 0.0）⇒ 前端显式显示「—」而不是 0
  （`KpiGovernancePage.tsx:67-70` `formatHitRate`）。

同理 `syncHealth` 的三个外部计数（PG / Milvus / Neo4j）：外部不可用时
**对应计数置 None + 错误串进 `errors`**，整段失败 ⇒ 三计数 None + `syncHealthError`
⇒ **绝不让看板整体 500**。

### 诊断接口的设计纪律

`GET /api/v1/admin/kpi/diagnose?question=`（`kpi_diagnose.py:404-419`）：

- **匹配/契约块构建故障直接 500**（`strict=True`）——诊断接口把错误伪装成空结果
  等于让它骗人。唯一例外是注入总闸读取（fail-closed 记为关闭，是既有设计）。
- **`syncHealth` 是第二个有意例外**（`kpi_diagnose.py:144-160`）：它是**巡检信息**
  不是判定信息 ⇒ Milvus/Neo4j 不可用时应仍能返回 PG 口径。
- **不另写判定**：开关读 `isKpiContractInjectionEnabled`、块读
  `buildKpiContractBlock`、对账读 `reconcileMetric` ⇒ 与 chat 注入路径同源，
  诊断结果与真实注入行为不会漂移。
- **只读 GET 里不写审计**（`recordAudit=False`）——`getDb` 不提交 ⇒ 审计只会被回滚
  并留下误导性 INFO 日志。
- **匹配前必须 `ensureFresh(db)`**（缓存新鲜），且**不做 savepoint 兜底**——
  诊断接口要让缓存/DB 故障暴露（500），不能像 chat 主流程那样降级成「无命中」。
- **歧义处理**：v2 等长跨 KPI 并列 ⇒ `ambiguous=true`，`matches` 仍**全量返回**
  （管理员要看候选），但**不据此注入** ⇒ 注入块必为空。

### ⚠️ 口径是数据（不是代码）

`kpi_sql_compiler.py` grep `KPI_` / `SUPPLIER_OTD` / `PAYMENT_ON_TIME` = **0 命中**
（编译器只认 dialect / metric_type / agg / joinType / aggregation_order /
grain_keys 六个配置维度）。口径每个要素 = `ontology_metric` 的一个字段。

⇒ **改口径 = 数据变更，不发版、不重启、不改代码**。
`execution_source` 三态决定「是否写死」：
`COMPILED`（编译器可编译）/ `ESCAPE_HATCH`（逃生舱，公式文本）/ `NONE`（不可执行）。

⚠️ **不要盲翻** `ESCAPE_HATCH → COMPILED`：翻后运行时立即走编译器，编译不出 =
线上降级。翻转前必须做层 3 对账（COMPILED 态该检查不再适用，这是最后一次
文本比对机会）。

### ⚠️ 实体漏写是真实发生过的缺陷（不是假想）

F2（PR #55，2026-10-18）Task 3 subagent 漏写 `KpiCatalog(...)` 实体构造的
`datasource_id=dto.datasource_id` ⇒ 校验通过后 KPI 仍以 NULL 落库，
持久化设计全废。

根因：spec 的「validate + persist」双步骤里，**persist（happy-path）是隐性的**，
subagent 倾向只关注 validate（异常路径易测）。

⇒ 纪律：任何「validate + persist」双步的改动，必须有 **happy-path lock-test**
——构造 DTO → `service.createX` → **二次 `session.get(Entity, id)` 验字段值 == DTO 输入值**。

当前 `createKpi` 的持久化字段清单（`kpi_catalog_service.py:200-233`）包含
`datasource_id` / `metric_id` / `semantic_keywords` / `match_threshold` /
`grain_keys` / `numerator_columns` / `denominator_columns`——**治理三列漏写 ⇒
对账恒 unknown / 闸门恒拦**。

### 指标形态设计的两条硬约束

1. **数值列归一为 Decimal**：asyncpg 不接受 float 直接绑 Numeric。
   `match_threshold` 是 NOT NULL 列（DB 默认 0.75）⇒ 创建路径把 `None` 归一为默认，
   update 路径必须**对称**（`kpi_catalog_service.py:325-334`），否则显式 null 会写穿
   NOT NULL 约束 ⇒ commit 抛 IntegrityError ⇒ 无全局处理器 ⇒ **500**。
   语义：「显式 null = 复位成默认阈值」；`status` 没有默认值，故不做同样处理
   （显式 null status 直接 422 `MSG_KPI_CATALOG_STATUS_NULL`）。
2. **粒度弱校验只告警不阻断**：`grain` 与挂靠 metric 的 `dimension_defaults` 粒度
   不匹配 ⇒ `_warnGrainMismatch`（`kpi_catalog_service.py:508-536`）告警，
   不拒绝写入。

## 架构与数据流

```
写路径（KpiCatalogService）
  createKpi
    ├─ 构造 KpiCatalog（★ 持久化字段清单必须与 DTO 逐项对齐 —— F2 漏写教训）
    ├─ 校验 datasource 存在 + is_active（否则 422）
    ├─ status=PUBLISHED ⇒ enforceKpiPublishGate（开关关 = 只告警；开 = 409）
    ├─ _warnGrainMismatch（粒度弱校验，只告警）
    ├─ session.add + flush（重复 kpi_code ⇒ IntegrityError ⇒ 409）
    ├─ OutboxService.enqueue（kpi_created）→ worker 写 audit_log + history
    ├─ commit → refresh
    ├─ get_kpi_match_cache().refreshOne（失效匹配缓存条目）
    └─ _syncKpiVectorAndGraph（向量 + 图同步）

  updateKpi
    ├─ 捕获 statusBefore（同步钩子需要「改动前」状态）
    ├─ _acl.assertCanModify（审计语义，非闸门）
    ├─ datasource 存在性校验（仅当 dto.datasource_id 非 None）
    ├─ updates = dto.model_dump(exclude_unset=True)（★ 未传 vs 显式 null 可区分）
    ├─ status 显式 null ⇒ 422
    ├─ assertKpiTransition（目标状态 vs 当前状态）
    ├─ match_threshold 归一 Decimal
    ├─ status=PUBLISHED ⇒ enforceKpiPublishGate（按**新值**判定）
    ├─ setattr 逐项 + revision_count += 1
    ├─ Outbox enqueue（kpi_updated，before/after 双快照）
    └─ commit → refreshOne → _syncKpiVectorAndGraph

  deleteKpi
    ├─ _acl.assertCanModify
    ├─ Outbox enqueue（kpi_deleted，before 快照）★ 先于 session.delete
    ├─ session.delete + commit
    ├─ get_kpi_match_cache().onKpiChanged
    └─ _deleteKpiVectorAndGraph

治理看板（只读，best-effort）
  governanceSummary
    ├─ kpis   = kpi_catalog GROUP BY status
    ├─ metrics= ontology_metric GROUP BY status / execution_source
    ├─ reconcile = audit_log(entity_type='kpi_metric_reconcile') 近 7 天按 verdict
    ├─ runtime = audit_log(entity_type='kpi_runtime_event') 近 7 天 Tier/降级原因
    ├─ syncHealth = PG + Milvus + Neo4j
    └─ gates  = 与运行时同源的三个开关

诊断（admin，只读）
  diagnoseKpi(question)
    ├─ isKpiContractInjectionEnabled（总闸）
    ├─ get_kpi_match_cache().ensureFresh（缓存新鲜；不做 savepoint 兜底）
    ├─ _resolveKpiMatches
    │   ├─ containment 开关开 ⇒ matcher.matchRoute（v2）
    │   │    └─ route.kind=='none' 且 vector 开关开 ⇒ matchRouteVector
    │   └─ 否则 matcher.matchAll（v1，limit=KPI_CONTRACT_MAX_KPIS=3）
    ├─ buildKpiContractBlockWithCodes(strict=True, recordAudit=False)  ★ 同一份匹配结果建块
    ├─ _buildDiagnosticMatches（逐条展开 + 对账 + Tier 判定）
    └─ _kpiSyncHealth（best-effort，失败进 errors 不 500）
```

## 接口契约

| 端点 | 鉴权 | 幂等 / 错误码 |
|---|---|---|
| `GET /api/v1/kpi-catalog` | `getCurrentUser`（登录即可） | `unbound=true` 只返 `datasource_id IS NULL` |
| `GET /api/v1/kpi-catalog/search` | `getCurrentUser` | `q` 1–200 字符；`threshold` 0.0–1.0（默认 0.75）；`limit` 1–50 |
| `POST /api/v1/kpi-catalog` | `getAdminOnlyActor` | 201；重复 `kpi_code` ⇒ 409；datasource 不存在/未激活 ⇒ 422；闸门开启且不通过 ⇒ 409 |
| `PUT /api/v1/kpi-catalog/{id}` | `getAdminOnlyActor` | 非法状态流转 ⇒ 409；显式 null status ⇒ 422；闸门开启且不通过 ⇒ 409 |
| `DELETE /api/v1/kpi-catalog/{id}` | `getAdminOnlyActor` | 204 |
| `POST /api/v1/kpi-catalog/{id}/embedding` | `getAdminOnlyActor` | 非 PUBLISHED ⇒ **409**（不是 400） |
| `POST /api/v1/kpi-catalog/embeddings/sync-missing` | `getAdminOnlyActor` | **幂等**（复跑全 0）；外部依赖故障**降级为失败明细**（`failedCount>0` + `failures` 列表），**不 500** |
| `POST /api/v1/kpi-catalog/bulk-bind-datasource` | `getAdminOnlyActor` | 上限 `BULK_BIND_MAX_ROWS = 1000`（请求体校验阶段就生效，service 层再防御一次）；**逐行 commit ⇒ 部分成功**；`force=false` 时已绑其他数据源会拒绝 |
| `GET /api/v1/kpi-catalog/{id}/history[/{revision}]` | `getCurrentUser` | `limit` 1–1000；指定 revision 不存在 ⇒ 404 |
| `GET /api/v1/admin/kpi/governance-summary` | `requireAdmin`（端点内） | **永不 500**：各段失败 ⇒ 该段全 0/None + 错误串 |
| `GET /api/v1/admin/kpi/diagnose` | `requireAdmin`（端点内） | `question` 1–500 字符；匹配/建块故障 ⇒ **500**（刻意不吞）；同步健康失败 ⇒ `sync_health=None` 不 500 |

**路由注册顺序陷阱**（`kpi_catalog.py:75`、`122`、`157`）：FastAPI 按注册顺序匹配，
静态路径必须在 `/{id}` 之前——`/embeddings/sync-missing` 若排在 `/{id}/embedding`
之后，"embeddings" 会被 `/{id}` 吃掉并因非整数 id 报 **422**。

**开关来源**（`kpi_metric_switches.py`）：六个 `system_config` 布尔键
（`KPI_CONTRACT_INJECTION_ENABLED` / `KPI_METRIC_GATE_ENABLED` /
`KPI_METRIC_TIER_A_ENABLED` / `KPI_MATCH_CONTAINMENT_ENABLED` /
`KPI_SYNC_ENABLED` / `KPI_MATCH_VECTOR_ENABLED`）。
读取一律**缺席 / 非法 / 异常 ⇒ 返 default**（fail-closed）。

⚠️ **env 与 system_config 同名但不同源**：`KPI_CONTRACT_INJECTION_ENABLED` 的
env 是**紧急杀闸**（默认 true = 不干预，置 false = 一律不注入，需重启生效），
system_config 才是**灰度旋钮**（行缺失/非法/读取异常 ⇒ 关）。
env 置 true **不会**打开灰度开关。**两条注入面共用这一个决策**。

## 规则与约束

1. **写入口 admin-only**（路由层），owner ACL 降级为审计语义。
2. **状态流转先于副作用**：非法流转在写库/入队/审计之前拒绝 ⇒ 零副作用。
3. **`revision_count` 每次 PUT +1**（PUT 即视为一次修订）。
4. **`kpi_catalog_history` 记录 revision=0（创建）+ 每次修订的快照**。
5. **历史与审计由 outbox worker 消费写入**（同事务 enqueue，worker 落 audit_log
   + history）⇒ 写路径不直接写审计行。
6. **匹配缓存失效在三处**：`createKpi` → `refreshOne`、`updateKpi` → `refreshOne`、
   `deleteKpi` → `onKpiChanged`。冷缓存下 `refreshOne` **不是 no-op**，改为全量重建
   （否则冷态缓存永远建不起来）。
7. **匹配缓存 TTL 兜底**：读路径 `ensureFresh` 按 TTL 重建，兜住绕过 ORM listener
   的写入。⚠️ 缓存是加速器不是真相：**宁可读略旧的值，绝不毁数据**。
8. **诊断接口无前端消费者**（`grep diagnose frontend/src/` = 0 命中）——
   当前只能直接调 API。⚠️ 待核：是否计划接 UI（应查 `frontend/src/api/` 下是否有
   `kpiDiagnose.ts`；当前不存在）。
9. ⚠️ **已知缺口**：`kpi_governance_normalizer.py`（治理列归一计划器，
   `deriveNormalization`）**当前只有单测调用，无生产调用方**——归一落库走
   `backend/scripts/kpi_normalize_governance.py` 离线脚本
   （应查 `backend/scripts/kpi_normalize_governance.py` 的目标库白名单与幂等语义）。
10. ⚠️ **待核**：治理看板的 `passCount` 与 `hitRate` 的**精确**口径需与 50 题语料
    评测（A5 答案一致性评估，见 [[wiki-chat-retrieval-eval]] 的评估条目）对齐；看板只给近似值。

## 相关条目

- [[kpi-metric-technical-form]] — **口径权威链 SSOT**（`kpi_catalog`→`ontology_metric`
  →`ontology_metric_source` + 双轨制 + 三层对账 + Tier A/B/C + 现状陷阱 T1–T7）
- [[metric-pipeline]] — `kpi_catalog` 字段级事实与冷指标自动晋升
- [[nl2sql-engine]] — 契约注入面 / Tier A 直通 / 快照降级直读
- [[data-permission]] — 数据源级与表级访问控制（治理写面之外的另一条边界）
- [[value-domain-modeling]] — 词条 / 别名 / 度量口径的取值域建模
- [[model-router]] — L1/L4 分层路由与模型成本口径
- [[home-dashboard]] — 首页指标卡与 KPI 目录的关系（首页只展示，不做口径判定）
- [[system-capability-map]] — 本域在能力地图中的位置
- [变更 SSOT：KPI 指标技术形态](../changes/2026-10-28-kpi-metric-technical-form/summary.md)
- [变更 SSOT：KPI 写 ACL](../changes/2026-11-11-kpi-write-acl/summary.md)
- [变更 SSOT：匹配器 v2](../changes/2026-11-11-kpi-match-v2/summary.md)
- [变更 SSOT：Tier A 执行器](../changes/2026-11-11-kpi-tier-a-executor/summary.md)
