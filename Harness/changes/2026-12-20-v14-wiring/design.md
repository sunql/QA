# 变更：v14-wiring 上游契约接线消费线 — Design（契约 / 配置 / 迁移决定）

> 一句话：**把已交付但尚未互相消费的上游契约接起来**，且**不放宽任何权限 / 边界**。

---

## 1. 总原则

| 原则 | 落地 |
|---|---|
| 单一权威 | 语义版本一律来自 ONT-03 `semantic_release`（经 P1-04 `resolveSemanticVersionRef` / `resolveSemanticRelease`）；**不新增权威表、不建第二套版本体系** |
| 契约不复制 | C4 的 DTO 直接复用 `app.domain.controlled_query_schemas`（`ControlledSourceRead` / `ControlledGrainRead` / `ControlledTimeWindowRead` / `ControlledFilterRead` / `ControlledMetricRead` / `ControlledInstanceKeyContract`） |
| 加性扩展 | 响应 DTO 只**加字段**，既有字段在「未消费」时逐字不变 |
| 诚实降级 | 不可用 ⇒ `available=false` + **稳定原因码**；语义版本恒 `null`；**不写 0、不编造版本号** |
| 边界不放宽 | 身份 / 组织 / 来源全部服务端推导；请求侧 `orgCodes` 只能**收窄**（与服务端可见组织取交集，越权 ⇒ 403） |

---

## 2. W1：ONT-04.T04 指标解释 ← C4（P1-04）

### 2.1 为什么单独一层

ONT-04 的指标解释同时承载两件**不同性质**的东西：

| 层 | 内容 | 权威 |
|---|---|---|
| **语义层** | 发布版本 / 粒度 / 单位 / 受控过滤 / 时间窗 / 生效组织 / 脱敏列 | C4（P1-04） |
| **legacy 汇总层** | 采购未交 / 逾期 / 异常行 / 缺日期 | ONT-04 受控 SQL 构形（采购域业务语义，C4 **不表达**） |

把二者揉在一起会让「C4 的过滤」与「legacy 的汇总」口径错位。因此新增
**接线适配层** `backend/app/services/object_metric_c4.py`：只做**投影**
（C4 计划 → ONT-04 可消费形状），不改 C4 契约、不改 legacy 汇总。

### 2.2 过滤怎么翻译（不猜）

ONT-04 的 legacy 过滤是采购域语义（供应商码 / 明细码 / 到期日），C4 只认
**语义属性名**。翻译规则：

1. 从发布快照的**头类 BASE 绑定**取「已绑定属性」索引（`propertyName` 与
   `sourceColumn` 两个入口，大小写不敏感）；
2. legacy 过滤 → 候选名列表（供应商 `supplier_code` / `SUPPLIER_CODE`；
   明细 `material_code` / `item_code` / `ITEM_CODE`；到期日 `expected_date` /
   `exp_rcv_date`）；
3. 命中 ⇒ 组成 C4 受控条件（`IN`）；**命中不了 ⇒ 登记进
   `c4.unmappedLegacyFilters`，不静默丢弃、也不猜属性名**；
4. 组织收窄走 C4 的 `orgCodes`（**请求侧收窄**，服务端与主体可见组织取交集）；
5. 逾期口径（`overdueOnly` / `minOverdueDays`）C4 不表达 ⇒ 一并登记为不可表达。

### 2.3 时间窗

显式 `[dateFrom, dateTo)` 优先，否则相对 `monthsBack`；时间属性必须
**已绑定且是时间类型**（`DATE*` / `TIMESTAMP*`），否则不构造时间窗（登记不可表达）。
C4 契约规定显式与相对**互斥**，故只发一种。

### 2.4 语义版本进入缓存键

ONT-04 指标解释有 60s 进程内缓存。接线前缓存键里语义版本是占位 `UNSET`；
接线后把**实际消费的语义版本**写进缓存键 ⇒ 发布版本一变，旧缓存不再复用
（否则会把旧版本的单位 / 粒度当成新的返回）。

### 2.5 开关关 = 旧行为（逐字一致）

`ENABLE_SEMANTIC_QUERY`（默认关）⇒ `explainMetric` **根本不进入** C4 适配层：

- `c4.available=false`、`c4.reason="C4_NOT_DELIVERED"`、`c4.contractVersion=null`、
  `c4.semanticReleaseId=null`；
- `semanticVersion=null`、`source="LEGACY_PENDING_DELIVERY_QUERY"`；
- `warnings` 文案与接线前**逐字相同**；
- legacy 汇总路径一字未改。

### 2.6 DTO 扩展

`C4Availability` 加性扩展（复用 C4 DTO 类型）：`contract_version` /
`semantic_release_id` / `semantic_manifest_hash` / `semantic_schema_version` /
`semantic_release_domain` / `semantic_release_status` / `semantic_base_release_id` /
`source` / `grain` / `unit` / `metrics` / `filters` / `time_window` /
`effective_org_codes` / `masked_properties` / `query_hash` /
`instance_key_contract` / `unmapped_legacy_filters`。
指标单位以 C4 为准（C4 无单位则**不编造**，保留 KPI 目录口径）。

---

## 3. W2：ONT-05 语义版本 ← 语义发布版本（P1-04 / ONT-03）

### 3.1 决定

ONT-05 此前把 `semanticVersion` 硬编码成 `ONT05-SANDBOX-V1`。而
`app/domain/semantic_version.py` 明文要求「任何消费方都应引用**同一个**发布
版本标识，**不得自造版本号代替发布版本**（例如自造 `ONT05-SANDBOX-V1`）」。

⇒ 新增 `backend/app/services/ont05_semantic.py`：经
`resolveSemanticVersionRef(session, objectCode=..., allowDomainFallback=True)`
解析当前可用发布，产出 `Ont05SemanticVersion`：

| 情形 | `version` | `source` | `reason` |
|---|---|---|---|
| 解析到 ACTIVE 发布 | 发布行 `version` | `SEMANTIC_RELEASE` | `null` |
| 沙箱内确无任何发布 | `ONT05-SANDBOX-V1`（**占位**） | `SANDBOX_PLACEHOLDER` | `c4_release_unavailable` 等 |

**不编造**：占位串**必须**带来源标注，绝不冒充发布版本；调用方一眼能看出
「这是占位，不是发布版本」。

### 3.2 版本快照与摘要

`buildVersions` 新增 6 个键（`semanticVersion` / `semanticReleaseId` /
`semanticManifestHash` / `semanticBaseReleaseId` / `semanticVersionSource` /
`semanticVersionReason`）；`buildIntentSummary` 的 `semanticVersion` 改为
**取版本快照**（原先写死常量 ⇒ 两处口径可能漂移，现已消除）。

⇒ 语义版本进入意图摘要 ⇒ 进入幂等摘要 ⇒ **发布版本变化 ⇒ 摘要变化 ⇒
旧授权失效、需重审**（与 P1-06 §4.2「版本变更 ⇒ 旧批准失效」一致；ONT-05
既有的 `VERSION_MISMATCH` 守卫生效，无需新增守卫）。

### 3.3 为什么沙箱内没有发布也要能跑

ONT-05 是**隔离沙箱**（`APP_ENV=test` + `qa_metadata_test*`），其测试库里
通常没有任何语义发布。若此时 fail-closed，整个沙箱不可用 ⇒ 改为
**显式占位 + 标注**，既不阻断沙箱验证，也不谎称版本。

---

## 4. W3：ONT-05 执行上下文 ← P1-06 / A02

### 4.1 字段来源

| 字段 | 来源 | 备注 |
|---|---|---|
| `execution_id` | A02 `ExecutionContext.executionId`（`currentExecutionIdString()`） | 无上下文时由服务端 `newId()` 新生成；**重试复用同号**（A02 口径） |
| `step_id` | A02 `ExecutionContext.stepId` | 可空（无执行上下文） |
| `attempt` | A02 `ExecutionContext.attempt` | 默认 0 |
| `organization` | 服务端身份解析（`loadActorFresh` ⇒ `ActorContext.organization`） | **不接受客户端入参**（C6 DTO `extra="forbid"` 已拒绝 `organizationCode` / `role`） |

新增 `backend/app/services/ont05_execution_context.py`：
`currentOnt05ExecutionIdentity()` 只读 ContextVar，**不新建第二套执行号体系**。

### 4.2 落库：为什么需要迁移 `0223`

`step_id` / `attempt` 是**一等事实**（要与编排运行对齐、可查询、可回查），
塞进无关的 JSON 列会让「结构化事实」退化成「夹带字段」。因此在**既有**
隔离沙箱表上补两列（**不新建表、不改权威表**）：

- `ont05_intent.step_id` / `ont05_intent.attempt`
- `ont05_run.step_id` / `ont05_run.attempt`

`organization_code` 两表**已有** ⇒ 复用，不加列。
迁移 `0223`（`revision = "0223"`，`down_revision = "0222"`）。零数据写入，
downgrade 只删列。

**迁移号编排**：`0222` 归 **P1-08**（PR #270 的 `0222_ai_applications.py`，先合入
main）⇒ 本包**让号到 `0223`** ⇒ 合并后链为 `0223 → 0222 → 0221`（**单 head**）。
本基线上**没有 `0222`** ⇒ 此刻 `alembic upgrade head` 报 `KeyError: '0222'`
（**编排顺序**问题，非本包缺陷）；**未伪造 `0222`**，改号后以**静态校验**替代
（`verification.md` §2.6）。

### 4.3 执行标识**不进**幂等摘要（关键取舍）

摘要（`canonicalDigest`）覆盖的是**意图内容**（对象 / 明细 / 数量 / 参数 /
规则结论 / 版本快照）。若把 `attempt` 放进摘要：

- A02 语义下**重试只递增 attempt、执行号不变** ⇒ 重试会算出不同摘要 ⇒
  意图被重建、授权与执行失配 ⇒ **破坏 A02「重试复用同号」**。

⇒ 执行标识**只落账本与响应**，不进摘要。

### 4.4 沙箱硬门禁不变

`ont05_policy.assertSandboxEnabled()`（开关 + `APP_ENV=test` + 测试库名三条件）
与 `READ_ONLY_HANDLER_REFS` **一字未改**；探针断言「零真实业务写入 / 零外发」
保留。

---

## 5. W4：P1-10 委托授权 ← P1-08 —— **跳过（真实阻塞）**

前置条件「`Harness/changes/2026-12-20-v14-p108/` 已在 main 上」**不成立**
（核实过程见 `baseline.md` §4）：

- P1-08 只在分支 `feat/v14-p1-08`，**未合入 main**；
- 因此**没有权威的应用清单 / 应用版本表**可供 P1-10 的
  `UnconfiguredDelegationResolver` 绑定。

**处置**：保持 P1-10 的 **fail-closed 默认**（未配置 ⇒ 拒绝委托），**不凭空造
一份应用清单**（凭空造 = 新建第二份权威表，且会绕开 P1-08 的发布 / 灰度 /
禁用治理）。待 P1-08 合入 main 后，按 P1-10 `summary.md` §「后续负责包」
重跑 C02/C03/C04/C09 与 T07。

---

## 6. 配置 / 迁移 / CI 面

| 面 | 变更 |
|---|---|
| `app/config.py` | **未改**（复用既有 `ENABLE_SEMANTIC_QUERY` / `ENABLE_OBJECT_KNOWLEDGE` / `ENABLE_ONTOLOGY_ACTIONS`） |
| `app/main.py` | **未改**（路由挂载与开关无关） |
| `app/tests/_testapp.py` | **未改** |
| 迁移 | **新增 `0223_v14_wiring_execution_context.py`**（`revision="0223"`, `down_revision="0222"`；`0222` 归 P1-08 #270 ⇒ 合并后单 head） |
| seed 脚本 | **未改** |
| 新增 integration 文件 | **2 个**（+ 1 个共用夹具 `_v14_wiring_support.py`，非 `test_` 前缀 ⇒ 不进 CI 分片）⇒ **需重算 CI 基线** |
