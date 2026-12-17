---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/features.py
  - backend/app/api/v1/feature_rules.py
  - backend/app/services/feature_definition_service.py
  - backend/app/services/feature_compute_service.py
  - backend/app/services/feature_query_service.py
  - backend/app/services/feature_rule_service.py
  - backend/app/services/feature_rule_registry.py
  - backend/app/services/feature_rule_evaluator.py
  - backend/app/services/chat_service.py
  - backend/app/services/supplier_risk_service.py
  - backend/app/services/supplier_360_service.py
  - backend/app/services/nl2sql_plan.py
  - backend/app/domain/models.py
  - backend/app/domain/schemas.py
  - backend/app/main.py
  - backend/app/workers/agent_orchestration_worker.py
  - backend/scripts/seed_features.py
  - backend/scripts/seed_feature_rules.py
  - backend/scripts/seed_agent_tool_configs.py
  - frontend/src/pages/FeatureCatalogPage.tsx
  - frontend/src/pages/AdminFeatureRulesPage.tsx
  - frontend/src/types/feature.ts
  - frontend/src/api/featureRules.ts
  - frontend/src/App.tsx
  - Harness/changes/feat-feature-rule-config/summary.md
  - Harness/changes/feat-ai-feature-model/summary.md
tags: [业务域, AI 特征层]
---

# 特征目录与特征规则（Feature Catalog + Feature Rules）

> 「特征目录」= **预计算**的 AI 特征定义与特征值（对业务库跑只读 SELECT 的快照）；
> 「特征规则」= 落在这些特征值上的**阈值判定规则**（severity 分档）。
> 两者是**不同层的东西**：前者产数，后者判数；边界是**规则只引用特征名，不持有一份数**。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `/features`（特征目录） | `GET/POST /api/v1/features`、`GET/PUT/DELETE /api/v1/features/{featureId}` | `feature_definition` | 目录 CRUD；owner 由服务端从 `actor.departments[0]` 派生 |
| `/features` · 计算 | `POST /api/v1/features/{featureId}/compute`、`POST /api/v1/features/compute-batch` | `feature_value` | 手动触发；批量只跑 `is_enabled=true AND status=ACTIVE` |
| `/features` · 特征值 | `GET /api/v1/features/{featureId}/values` | `feature_value` | 分页查看（验证用） |
| 在线查询契约 | `GET /api/v1/features/by-name/{feature_name}/values` | `feature_value` | 外部消费契约；`entity_keys` 上限 100；`valid_at` 缺省取最新窗口 |
| 变更历史 | `GET /api/v1/features/{featureId}/history` | `feature_definition_history` | 快照回放（由 outbox worker 写） |
| `/admin/feature-rules`（特征规则） | `GET/POST /api/v1/feature-rules`、`GET/PUT/DELETE /api/v1/feature-rules/{code}`、`POST /api/v1/feature-rules/{code}/toggle` | `feature_rule`、`feature_rule_threshold` | 写面 admin only；更新带 `version` 乐观锁 |
| `/admin/feature-rules` · AI 辅助 | `POST /api/v1/feature-rules/parse-description` | — | LLM 解析自然语言策略 → 建议阈值，**advisory，不落库** |
| （运行时消费，无页面） | `feature_rule_registry` 内存索引 + `FeatureRuleEvaluator` | — | 被 `supplier_360` / `supplier_risk` 两个 Agent 工具调用 |

## 业务逻辑

### 1. 特征目录：一行定义 + 一行一个 (实体, 有效期) 的值

`feature_definition`（`models.py:765-833`）：

| 列 | 语义 |
|---|---|
| `feature_name` | 业务唯一（`uq_feature_definition_name`），全大写蛇形约定（`FEATURE_NAME_RE`，`feature_query_service.py:40`） |
| `feature_definition` | **散文口径**（进 prompt 的那段话） |
| `calculation_logic` | **可执行 SQL**（读业务库的单条只读 SELECT，返回 `entity_key` + `value`） |
| `entity_type` | 归属的业务对象 code（严格注册表校验，见下文第 2 条） |
| `window_size` / `refresh_frequency` | 声明性字段，**没有任何调度器消费**（见第 7 条） |
| `owner` | 服务端从 `actor.departments[0]` 派生，**不接受 client 声明**（`feature_definition_service.py:110`） |

`feature_value`（`models.py:836-884`）：`unique(feature_id, entity_key, valid_at)` ⇒ 同窗口重算**覆盖**旧值（幂等）；
`value` 与 `value_text` 至少一者非空（DB CHECK `ck_feature_value_not_both_null`）。

⚠️ **两个「口径」列不是一回事**：`feature_definition`（散文）与 `calculation_logic`（SQL）。
KPI 侧的逃生舱路径 `kpi.formula → feature_definition.calculation_logic` 走的是**后者**；
而 L1 确定性直通旧实现做的是 `feature_definition == kpi.formula` 的**等值匹配**（散文 vs 技术公式）
⇒ dev 库 12×6 命中 **0**（见 [[kpi-metric-technical-form]] T2/T3）。

### 2. ⚠️ `entity_type` 的校验口径：模型注释与 DTO **互相矛盾**

- 模型注释（`models.py:785-787`）说：0164 去掉了外键，**关联目标不只有业务对象码**，
  还包括 `ONTOLOGY_CLASS` / `ONTOLOGY_METRIC` / `ONTOLOGY_PROPERTY`，
  「合法性由应用层校验（`schemas._validateRelationEntityType`）」。
- **但 Feature 的四个 DTO 全部用严格注册表类型 `BusinessObjectCodeType`**，不是 `RelationEntityType`：

| DTO | 字段类型 | 位置 |
|---|---|---|
| `FeatureDefinitionCreate` | `entity_type: BusinessObjectCodeType` | `schemas.py:1216` |
| `FeatureDefinitionUpdate` | `entity_type: BusinessObjectCodeType \| None` | `schemas.py:1237` |
| `FeatureDefinitionRead` | `entity_type: BusinessObjectCodeType` | `schemas.py:1253` |
| `FeatureQueryResponse` | `entity_type: BusinessObjectCodeType` | `schemas.py:1288` |

`BusinessObjectCodeType` 的 BeforeValidator 查 `businessObjectRegistry.isValid(code)`
（`schemas.py:79-86`），而注册表里**只有业务对象 code**（本体类/指标/属性不在其中）。

⇒ **实际后果**：

1. 特征**只能**挂在业务对象 code 上；想挂本体类 ⇒ 创建即 422。
2. 更危险的是**读侧**：`FeatureDefinitionRead.entity_type` 也带同一个 BeforeValidator ⇒
   只要库里存在**一行** `entity_type='ONTOLOGY_CLASS'`（0164 期间写入的历史行），
   `GET /api/v1/features` 就会在**响应装配阶段**整表失败：
   `listFeatures` 在 endpoint 体内逐行 `FeatureDefinitionRead.model_validate(f)`
   （`features.py:63`）⇒ 抛的是 **pydantic `ValidationError`**，不是 `DomainError`
   ⇒ `app/main.py:1049` 的领域异常处理器**接不住** ⇒ 对前端是 **500**，不是 422。
   同理 `GET /api/v1/features/by-name/{name}/values` 也是 500。
   ⇒ 一条坏行毒死整个列表，且错误码不像参数问题（排查容易走偏）。
   ⇒ **修数据只能改库，改不了代码。**
3. 模型注释说的「应用层校验 `_validateRelationEntityType`」**只用于文档关联**
   （`DocumentEntityRelation*.entity_type`，`schemas.py:89-103`），**不用于 Feature**。

### 3. 特征规则：作用域三元组 + 阈值档

`feature_rule`（`models.py:2734-2787`）唯一约束是 **`(data_object, data_layer, target_level, code)`**
（`uq_feature_rule_scope_code`），不是单列 `code`。
`feature_rule_threshold`（`models.py:2790-2826`）是 1:N，FK `ON DELETE CASCADE`，
唯一约束 `(rule_id, severity)`。

判定口径：

- **单条规则**：按 severity 由重到轻逐档检查，**第一个命中就 break**（`feature_rule_evaluator.py:83-102`）。
- **跨规则聚合**：MAX severity = `_SEVERITY_ORDER` 里序号最小者（HIGH=0 最严重）
  （`feature_rule_evaluator.py:23-29, 132-133`）。
- **运算符**：`lt / lte / gt / gte / lt_inverse`；`lt_inverse` 语义与 `lt` **完全相同**
  （0-1 区间的反向分数），只是保留独立枚举以便前端展示 / LLM 抽取
  （`feature_rule_evaluator.py:31-39`）。
- **阈值一律 Decimal**：`registry` 把 JSONB 反序列化出的 float 经 `Decimal(str(v))` 归一
  （`feature_rule_registry.py:46-53, 82-91`）—— 否则 `0.8` 的二进制近似值与 DB `NUMERIC` 比较会在边界翻转
  （`0.8000 < 0.8000000000000000444` ⇒ MEDIUM 误判）。**这条是真实回归留下的补丁，不是洁癖。**

### 4. ⚠️ 规则引用特征名是**弱引用**（无 FK）

`feature_rule.feature_name` 是 `String(64)`，**没有指向 `feature_definition` 的外键**
（`models.py:2759`；迁移 `0043_feature_rule_config.py` 只建了 `rule_id` 一个 FK）。

⇒ **删掉一个特征定义，引用它的规则不会报错、不会级联、不会失效告警**：
运行时 `evaluator` 取不到该特征的值 ⇒ `values.get(rule.feature_name) is None` ⇒ **跳过该规则**
（`feature_rule_evaluator.py:123-125`）⇒ 若所有规则都被跳过 ⇒
`RuleEvaluation(None, "no_match", ())` ⇒ 供应商风险落到 **LOW / "no_match"**。

**静默降级，不报错。** 这与 `feature_value` 的 `ON DELETE CASCADE`（删特征会删值）叠加后更隐蔽。

FIX-02（V17，业务待决）：删除/改名前的影响清单已可查 ——
`FeatureDefinitionService.listRuleReferences(session, id)`（只读，含禁用规则与版本）+
`backend/scripts/feature_rule_impact.py`（全量 → feature-impact.csv）。
**删除/改名行为保持现状**（不阻止、不级联）：是否阻止属业务确认事项，
未获批不实现（`Harness/changes/2026-12-17-v14-b04/verification.md` §5）。

### 5. registry 的失效语义：按 ID 精确移除 + 降级语义 + 跨进程 NOTIFY（FIX-02 修复后）

> ⚠️ 历史缺陷（v1，2026-12-17 前生效）：`invalidate(rule_id)` 与 `reloadOne` 的
> 禁用/查无分支都会 `self._rules.clear()` 清空**整个**索引，且 `getEnabledRules`
> 只读内存、没有 miss 重载 ⇒ 删除/禁用一条无关规则后，其余规则的判定一律
> HIGH→LOW / "no_match"（真实高风险供应商被判低风险）。复现与修复见
> `Harness/changes/2026-12-17-v14-b04/`（FIX-02 · V3）。

**修复后语义（commit bfaf5bf2，B04 · FIX-02）**：

- `invalidate(rule_id)`：按规则 ID **跨所有桶**精确移除（`rule_id=None` 才全清）。
- `reloadOne`：查无/禁用分支只移除目标规则；命中分支先按 id 从所有桶移除旧版本
  （覆盖改分组旧桶残影）再入新分组桶。
- 重载/warmUp 失败：旧快照保留（不清空、不半写）+ `_degraded` 标记 +
  `logger.exception` 告警；成功操作解除降级。
- `isReady()`（`_loaded and not _degraded`）：消费方 `supplier_risk_service._decideLevel_via_rules`
  在未就绪/降级时返回 **`(UNKNOWN, "registry_not_ready")` + `logger.error`** ——
  与全缺值（`"unknown"`）、真实无命中（`LOW, "no_match"`）三态可区分，
  不可评估**不得**自动计为低风险。
- 跨进程：写端点在**写事务内** `pg_notify('feature_rule_registry', {reason, rule_id})`
  （提交才广播，回滚不广播）；`feature_rule_cache_monitor`（独立 asyncpg LISTEN，
  lifespan 启停）收到通知后**整快照原子重载**（warmUp）；`start()` 先订阅再初始同步
  （订阅前变更由初始重载补齐 = 通知延迟恢复）。真实双进程复跑夹具：
  `backend/scripts/feature_rule_cross_process_replay.py --role scenario`。

各写端点的后果（修复后）：

| 操作 | 代码路径 | 后果 |
|---|---|---|
| `POST /feature-rules` | notify + commit → `reloadOne` | 只加这一条，其他保留 ✅ |
| `PUT /feature-rules/{code}` | notify + commit → `reloadOne` | 只替换这一条（分组键不可变，target_level 被忽略）✅ |
| `POST /feature-rules/{code}/toggle` | notify + commit → `reloadOne` | 只移除/恢复目标规则 ✅ |
| `DELETE /feature-rules/{code}` | notify + commit → `invalidate(rule_id)` | 只移除目标规则 ✅ |
| 第二副本 | monitor LISTEN → warmUp 整快照重载 | 通知延迟 ≤1 次重载窗口；失败保留旧快照并降级 ⚠️ |

> 观察项：`feature_rule_evaluator.py` / `supplier_360_service.py` 也消费
> `getEnabledRules`，registry 降级时同样把空命中当正常（`no_rules`/`no_match`）；
> 风险判定路径已加守卫，这两处是否需要同语义待另开任务。

### 6. 规则与 Agent 工具的关联：**三处弱耦合，没有一处是外键**

| 关联点 | 载体 | 强度 |
|---|---|---|
| 删除保护 | `FeatureRuleService.deleteRule` 查 `AgentDefinition.tool_name == code` ⇒ 命中则 `FeatureRuleReferencingError`（409） | **字符串相等**；`tool_name` 上无 FK、无索引（`feature_rule_service.py:215-229`） |
| 数据层声明 | `agent_tool_config.data_object='SUPPLIER'`、`data_layers=['DIM','FEATURE']`（`scripts/seed_agent_tool_configs.py:30-66`） | 与规则作用域三元组的**前两段**同名对应；**第三段 `target_level` 由 handler 硬编码**为 `"RISK"`（`supplier_risk_service.py:187-192`、`supplier_360_service.py:66-69` 遍历 `("RISK","QUALITY_SCORE","CUSTOM")`） |
| 规则引用特征 | `feature_rule.feature_name` → `feature_definition.feature_name` | **无 FK**（见第 4 条） |

⇒ 规则作用域三元组的语义是「**对象 × 数据层 × 判定维度**」，不是「对象 × 特征」。
`target_level` 不是数据分层，而是「这套规则用来判什么」（RISK / QUALITY_SCORE / CUSTOM）。

### 7. 计算：手动触发为主，`refresh_frequency` 是死字段

- `POST /api/v1/features/compute-batch` ⇒ `computeAllEnabled`：只跑 `is_enabled=true AND status=ACTIVE`
  （`features.py:111-122`、`feature_compute_service.py:125-150`）。
- `calculation_logic` **双重只读校验**：创建/更新时 `_assert_read_only`（→ 400 `SqlSafetyError`），
  执行时再验一次，`adapter.execute_read_only` 内部第三次（`feature_compute_service.py:85-87`）。
- 落库护栏：单特征单次最多 **10000 行**（`_MAX_FEATURE_VALUE_ROWS`，`feature_compute_service.py:45, 100-105`）；
  `entity_key` ≤ 100 字符、`value_text` ≤ 500 字符；`entity_key` 缺失 ⇒ 422；
  `value`/`value_text` 双空 ⇒ 422（`feature_compute_service.py:185-208`）。
- 幂等：`INSERT ... ON CONFLICT (feature_id, entity_key, valid_at) DO UPDATE`（`:152-183`）。
- ⚠️ **`refresh_frequency` 全仓库只被 CRUD 读写，没有任何调度器消费**
  （`grep refresh_frequency` 只命中模型 / DTO / service 的赋值处）⇒
  **特征值的新鲜度完全取决于有没有人点「计算」**。要刷新只能调 API 或点页面按钮。
- ⚠️ `feature_value.entity_key` 存的是 **VARCHAR 业务码**（如 `'10105'`），不是 `entity_key` BIGINT 代理键
  ⇒ 与 `entity_mapping` 的双路解析是刻意设计（见 [[business-domain]]）。

### 8. 特征目录进 NL2SQL prompt 与 chat 拦截路径

**注入**：`chat_service._loadFeatureCatalogText`（`chat_service.py:1397-1411`）→
`FeatureQueryService.buildFeatureCatalogText`（`feature_query_service.py:153-164`）：
只注入 `ACTIVE + is_enabled` 的定义，**上限 50 条**（`_CATALOG_MAX_ENTRIES`，超限打 warning 并截断），
包在 `<feature_catalog>` untrusted 标签里（`app/security/prompt_sanitizer.py:62, 84`）。
目录为空 / 加载异常 ⇒ 返回 `None` ⇒ **不注入，chat 流水线行为不变**（增强而非硬依赖）。

**拦截**：`chat_service._tryFeatureResponse`（`chat_service.py:2440-2527`）：
计划 `conditions`（LLM 按 prompt 指引写「使用特征 X」）或 `interpretation` 里命中特征名 ⇒
**跳过 SQL 生成与图表 LLM**，直接回流预计算值 + 一次 answer LLM。
⚠️ 但若该特征**没有值** ⇒ 返回 `None` ⇒ 回落正常 SQL 路径（`:2479-2482`）——
即「命中了特征但没数据」会走完全不同的下游，耗时与 token 都变。

### 9. ⚠️「Feature 进聚合被拒」的真实机制（没有专门的守卫）

prompt 里对 LLM 的原文（`feature_query_service.py:213-217`）：

> 注意：FEATURE_NAME 不是本体属性，只允许写在 conditions 中；
> **写进 aggregations/selectedProperties/groupBy 会被计划校验拒绝。**

**但代码里没有任何一条「针对 feature 名」的专门校验。** 实际拒绝来自**属性存在性校验的副作用**：

`nl2sql_plan.validatePlan`（`nl2sql_plan.py:438-507`）把计划里每个 prop token
（`selectedProperties` / `aggregations[].property` / `groupBy` / `partitionBy` / `sortBy` / `joins[].columns`）
与**本体类的合法引用名集合**（业务名 / 物理列 / 近义词别名，`_classRefNames`）做**严格字符串匹配**：

```python
for prop in plan.selectedProperties:
    if prop not in owned:
        issues.append(f"选中的属性 {prop} 不属于选定的任何类；…")   # :474-479
for agg in plan.aggregations:
    if agg.property not in owned:
        issues.append(f"聚合属性 {agg.property} 不属于选定的任何类；…")  # :481-496
```

`SUPPLIER_OTD_3M` 不是任何本体类的属性名 ⇒ 落入 `owned` 之外 ⇒ 产生 issue ⇒ 计划被拒 / 重试。
⇒ **「被拒」不是 feature 专属守卫，而是「特征名不是本体属性」的自然结果。**

⚠️ 由此产生一个**容易被误读的后果**：特征值是**预计算的标量快照**，
**在 SQL 层根本没有对应列**。所以「用特征做聚合（求平均 / 计数 / 占比）」在语义上也做不到——
`feature_value` 里根本没有按维度展开的行。prompt 那句提醒是**必要的**，但它的**执行者不是 feature 模块**。

### 10. `MEASURE 清空分母`：不属于本域，但与「指标 vs 特征」的边界强相关

这条坑在 **KPI / 指标（`ontology_metric`）** 侧，不在 Feature 侧，但两域共用「口径」心智，写在这里以免再次混淆。

- 后端 `OntologyService.updateMetric` 对 `numerator_measure` / `denominator_measure` 是
  **整块替换 JSONB**（`app/services/ontology_service.py:1288+`）。
- 指标类型 `MEASURE`（单一度量，**无分母**，见 `app/domain/enums.py:563-569`）的表单
  **从不渲染分母行** ⇒ antd `validateFields` 不返回该字段 ⇒ 值是 `undefined`。
  若把它当「用户清空」提交 `null`，后端整块替换 ⇒ **库里的历史分母连同 `class_id` / `class_alias` 一起被抹掉**——
  用户从没见过这个字段，却因为点了一次「保存」而丢数据。
- **现修法**（前端 `frontend/src/utils/metricTechnique.ts` 的 `resolveDenominatorMeasure`）三条规则按序：
  1. 表单**暴露**了分母行（RATIO / DIFFERENCE）⇒ 表单值说了算（显式清空是合法意图）；
  2. 当前类型不需要分母、但**原类型**需要（本次改型）⇒ 改型本身就是「不要分母」的意图 ⇒ 显式清空；
  3. 原类型也不需要 ⇒ 这一行**从来没渲染过** ⇒ 原样回传（不破坏）。
- 配套的 `sanitizeMeasureSpec` 只保留后端 schema 允许的 5 个键
  （`MeasureSpecSchema` 是 `extra="forbid"` ⇒ 多带一个键整个请求 422，比静默清空更糟）。
- 口径见 [[kpi-metric-technical-form]] 与兄弟条目 [[kpi-catalog-governance]]。

## 架构与数据流

### 目录 CRUD + 计算

```
FeatureCatalogPage
  ├─ GET    /api/v1/features                 → FeatureDefinitionService.listFeatures
  ├─ POST   /api/v1/features                 → _assert_read_only(calculation_logic)
  │                                          → _assertDatasourceExists
  │                                          → 查重 feature_name
  │                                          → owner = actor.departments[0]
  │                                          → outbox.enqueue(feature_created)
  ├─ PUT    /api/v1/features/{id}            → AclService.assertCanModify(owner)
  ├─ DELETE /api/v1/features/{id}            → AclService.assertCanModify + 级联删 feature_value
  └─ POST   /api/v1/features/{id}/compute
             → FeatureComputeService
                → _assert_read_only（第二次）
                → adapter.execute_read_only（第三次，适配器内部）
                → 行数 ≤ 10000 → 解析 entity_key/value/value_text
                → ON CONFLICT (feature_id, entity_key, valid_at) DO UPDATE
```

### 规则管理 + 运行时评估

```
AdminFeatureRulesPage
  └─ /api/v1/feature-rules（写：admin only；GET：登录即可）
       └─ FeatureRuleService（乐观锁 version；删除查 AgentDefinition.tool_name）
            → outbox.enqueue(feature_rule_*)
            → feature_rule_registry.reloadOne / invalidate   ← 写时失效（见第 5 条的坑）

运行时（Agent 工具 supplier_360 / supplier_risk）
  └─ feature_rule_registry.getEnabledRules(data_object, data_layer, target_level)
       └─ FeatureRuleEvaluator.evaluate(data_object, data_layer, target_level, feature_values)
            └─ 逐规则逐档 → 首个命中 break → MAX severity
  └─ supplier_risk_service._decideLevel_via_rules → 4 步 RISK-priority bypass
```

### 特征 → chat / NL2SQL

```
chat_service._buildPipelineContext
  └─ _loadFeatureCatalogText → FeatureQueryService.buildFeatureCatalogText
       → 只取 ACTIVE + is_enabled，≤ 50 条
       → <feature_catalog> untrusted 标签注入 NL2SQL 计划 system prompt

chat_service._tryFeatureResponse（计划产出后）
  ├─ matchPlanFeature：conditions 优先、interpretation 兜底
  ├─ 命中且有值 → 直接回流特征值（跳过 SQL 生成与图表 LLM），仍调一次 answer LLM
  └─ 未命中 / 无值 / 目录为 None → 返回 None，走正常 SQL 路径
```

## 接口契约

### 特征目录 `/api/v1/features`

| 端点 | 鉴权 | 幂等 / 错误码 |
|---|---|---|
| `GET` | 登录 | 返回全量（按 `feature_name` 升序）；⚠️ 任一行 `entity_type` 非法 ⇒ **整表 500**（Pydantic `ValidationError` 未被领域异常处理器接住，见第 2 条） |
| `POST` | 登录 | `feature_name` 重复 ⇒ 409；`calculation_logic` 非只读 ⇒ 400；`datasource_id` 不存在 ⇒ 422 |
| `PUT /{id}` | 登录 + **owner ACL**（admin 旁路） | owner 不匹配 ⇒ 403；非空列传 `null` 视为「不动」（`_NON_NULL_UPDATE_FIELDS`，`feature_definition_service.py:42-53`） |
| `DELETE /{id}` | 登录 + owner ACL | 级联删 `feature_value`；不写 history |
| `POST /{id}/compute` | 登录 | 幂等 upsert；返回落库行数 |
| `POST /compute-batch` | 登录 | 只算 `is_enabled + ACTIVE`；**任一特征数据源缺失 ⇒ 整批抛 404**（`feature_compute_service.py:144-146`，非逐条隔离） |
| `GET /{id}/values` | 登录 | 分页（limit 1..1000） |
| `GET /by-name/{feature_name}/values` | 登录 | `feature_name` 白名单正则 `^[A-Z][A-Z0-9_]{0,99}$` ⇒ 否则 422；不存在 ⇒ 404；`entity_keys` > 100 ⇒ 422 |
| `GET /{id}/history` | 登录 | 快照回放；**由 outbox worker 异步写**（不是请求内同步写） |

### 特征规则 `/api/v1/feature-rules`

| 端点 | 鉴权 | 幂等 / 错误码 |
|---|---|---|
| `GET`、`GET /{code}` | 登录 | 404 `FeatureRuleNotFoundError` |
| `POST` | **admin** | 作用域内 code 重复 ⇒ 409 |
| `PUT /{code}` | **admin** | `version` 不匹配 ⇒ 409 `FeatureRuleVersionConflictError`（带 `current_version`）；`code`/作用域/特征名**不可变** |
| `DELETE /{code}` | **admin** | 被 `AgentDefinition.tool_name` 引用 ⇒ 409 `FeatureRuleReferencingError`（带 `referencing` 列表） |
| `POST /{code}/toggle` | **admin** | 幂等置位；⚠️ 关掉会连带清空整个 registry（见第 5 条） |
| `POST /parse-description` | **admin** | LLM advisory：返回建议阈值 + reasoning + confidence，**不落库**；解析失败 ⇒ 503 |

### 审计与历史

- Feature / FeatureRule 的写操作**只入队 outbox**（同事务），`audit_log` 与
  `feature_definition_history` 由**独立 worker 进程**消费写入 ⇒ **审计失败不回滚业务**
  （`feature_definition_service.py:12-16`；`feature_rule_service.py:149-157`）。
  ⇒ 写完立刻查历史**可能查不到**（异步延迟）。

## 规则与约束

### 硬约束

| 约束 | 位置 |
|---|---|
| `calculation_logic` 必须是只读 SELECT（三重校验） | `feature_definition_service.py:99, 172`；`feature_compute_service.py:85-87` |
| `feature_name` 唯一（命名索引 `uq_feature_definition_name`） | `models.py:816-819` |
| `feature_value`：`value` / `value_text` 至少一者非空 | `models.py:873-877` |
| `feature_value` 唯一 `(feature_id, entity_key, valid_at)` | `models.py:866-872` |
| `feature_rule` 唯一 `(data_object, data_layer, target_level, code)` | `models.py:2743-2747` |
| `feature_rule_threshold` 唯一 `(rule_id, severity)` | `models.py:2799-2803` |
| 一条规则内 severity 不得重复 | `schemas.py:4108-4114` |
| `feature_definition.status ∈ (DRAFT, ACTIVE, DEPRECATED)` | `models.py:823-826` |
| Feature **不进 Neo4j / Milvus**（预计算快照，不参与本体检索） | `features.py:5`；`models.py:775-777` |
| `owner` 不接受 client 声明（Create/Update DTO 无该字段） | `schemas.py:1208-1210`；`types/feature.ts:79-80, 95-96` |

### 种子与代码的不一致（**不要把变更 summary 当契约**）

`Harness/changes/feat-feature-rule-config/summary.md` 描述的表结构与现在的模型**完全不同**：

| summary 写的 | 现在的代码 |
|---|---|
| `feature_rule(name, description, target_level, expression, severity_order, version)` | `feature_rule(code, data_object, data_layer, target_level, feature_name, enabled, priority, policy_description, version)`（`models.py:2754-2775`） |
| 阈值表 `level + upper_threshold` | `severity + operator + threshold_value + unit + threshold_order`（`models.py:2806-2818`） |
| 唯一索引在 `name` | 唯一约束在 `(data_object, data_layer, target_level, code)` |
| 种子 `RISK_SCORE_HIGH` / `RISK_SCORE_MEDIUM` / `RISK_SCORE_LOW` / `FINANCIAL_HEALTH_DEFAULT` | 种子 `supplier_risk_score_main` / `supplier_otd_high_risk` / `supplier_defect_high_risk` / `supplier_price_var_high_risk`（`scripts/seed_feature_rules.py:21-62`）——**`FINANCIAL_HEALTH_DEFAULT` 不存在** |
| `GET /?targetLevel=SUPPLIER` 过滤 | 实际只有 `?enabledOnly=`（`feature_rules.py:42-53`） |
| `FeatureRuleCreate.entity_type: BusinessObjectCodeType` | 实际是 `data_object: str` 等**自由字符串，无注册表校验**（`schemas.py:4097-4106`） |

⇒ **README/summary 落后于实现**；事实以 `backend/app/domain/models.py` + `backend/scripts/seed_*.py` 为准。

### 前端硬编码残留

`frontend/src/types/feature.ts:35-44` 的 `FEATURE_ENTITY_TYPES = ["SUPPLIER","MATERIAL","PO","GR","IQC","NCR"]`
仍带 `Deprecated` 注释但**仍在用**：`FeatureCatalogPage.tsx:425` 用它渲染「实体类型」下拉。
⚠️ 而后端 `GET /api/v1/business-objects` 已能动态列出全部 code（无需发版新增对象）
⇒ **新建一个业务对象后，特征目录的「实体类型」下拉里选不到它**（前端仍是旧硬编码清单，
`feat-business-object-dynamic/summary.md` §Out of Scope 登记为已知未做项）。

### 已知缺口

| 缺口 | 说明 |
|---|---|
| **registry 全量清空后无自动恢复** | 见第 5 条；无懒加载、无周期重载、无管理端「重载」按钮；只能重启进程 |
| **规则引用特征无 FK** | 删特征 ⇒ 规则静默失效 ⇒ 风险等级静默降为 LOW |
| **`data_object` 不校验注册表** | 拼错的对象码 ⇒ 一条永不生效的规则，无任何提示 |
| **`refresh_frequency` 无调度器** | 特征值新鲜度靠手动触发 |
| **`compute-batch` 无逐条隔离** | 任一特征数据源缺失 ⇒ 整批 404，已算好的也白算 |
| **审计/历史异步** | outbox worker 消费；写后立即查历史可能为空 |
| **前端实体类型硬编码** | 新建业务对象后在特征目录选不到 |

## 相关条目

- [[business-domain]] — `feature_value.entity_key` 存 VARCHAR 业务码（不是 BIGINT 代理键）的双路解析根因；Supplier 360° / Supplier Risk 的上游
- [[kpi-metric-technical-form]] — 「特征 ≠ 指标」的分家结论；口径六家与 `calculation_logic` 的逃生舱路径；L1 直通失效的定位
- [[chat-service-capabilities]] — Feature 目录进 NL2SQL prompt 的注入点与 chat 拦截路径
- [[nl2sql-engine]] — `validatePlan` 的属性存在性校验（Feature 进聚合被拒的真实机制）
- [[business-object-workbench]] — 兄弟新条目：`feature_definition.entity_type` 指向的正是业务对象 code（同一注册表）
- [[kpi-catalog-governance]] — 兄弟新条目：指标 / KPI 目录治理，含 MEASURE 分母口径
- [[data-permission]] — `Feature` 计算执行到业务库时的只读与表级授权边界
- [[audit-log-system]] — outbox 模式：审计与历史快照由独立 worker 写入
- [[agent-tool-maintenance]] — Agent 工具的注册表与 handler 绑定（`supplier_360` / `supplier_risk` 的调用方）
- [[data-model]] — 表结构 SSOT 与迁移编号
- [[api-reference]] — 端点全量清单
- [变更 SSOT · feat-feature-rule-config（⚠️ 内容已落后于实现）](../changes/feat-feature-rule-config/summary.md)
- [变更 SSOT · feat-ai-feature-model](../changes/feat-ai-feature-model/summary.md)
