# R16 应用运行时规则实际执行核验 · 设计（design.md）

## 1. 一句话

在**既有编排点**（`AiApplicationRuntimeService.runQuery`）从**锁定清单**取规则版本
`(code, version)`，按**授权事实**调用 B2 **既有求值器一次**，让确定性结论参与
**行筛选与汇总**；结果与 `runContract` 可追到具体规则版本（`ruleCode/ruleVersion/
ruleDigest/factsDigest/命中分支/行键/结论`）。**无新 DSL / 并行引擎，模型不替代裁决**；
规则无法执行时 **409 fail closed**，不输出假正常数、不伪造命中。

## 2. 调用图（T02 · 沿运行号 / 会话编号逐段追踪）

```text
frontend /home → 应用卡片 → 应用模式（?appKey=…）            [真实浏览器待验；组件/API 回归]
        │
        ▼
GET  /api/v1/ai-applications/{appKey}/resolve          resolveApplication()
  └─ resolveIdentity (DB 权威角色/组织) → 授权行 ∩ rolePolicy ∩ 组织范围
  └─ _assertResourcesAvailable → validateManifest()
       └─ validateRuleReferences() → ruleReferenceProblem()
            （PUBLISHED + 有效期 UTC 当日、左闭右开；否则 409 VERSION_RESOURCES_UNAVAILABLE）
POST /api/v1/ai-applications/{appKey}/sessions         createSession()
  └─ 固定 version_id/version_no/manifest_digest/roles/org_scope（会话快照）
POST /api/v1/ai-applications/{appKey}/query            runQuery()
  ├─ 会话重验：authorizePinnedVersion()（当前权限 + 资源可用性；退役/过期 409）
  ├─ filters / parameters（follow-up 推断只在无显式 filters 时收窄，不扩权）
  ├─ 基础结果：
  │   ├─ 统一入口开启：_evaluateApplicationViaUnified() → runUnifiedQuery()
  │   │     → unified_adapter.runApplicationDatasetQuery() → _evaluateOverdue/_evaluateRatio
  │   │     （结果缓存键含 manifestDigest/versionNo/数据行摘要）
  │   └─ 旧直查：evaluateApplicationQuery() → _evaluateOverdue/_evaluateRatio
  │         （基础结果入 _RESULT_CACHE；键含组织/主体/角色/版本 id/号/摘要/过滤参数）
  ├─ applyApplicationRules()  ← R16 新增编排点（每次请求都执行，缓存命中也不跳过）
  │    ├─ ruleRefsOf(manifest) ：空/缺省 ⇒ 原样返回（无规则行为不变）
  │    ├─ _loadLockedTable() ：按 (code, version) 精确载入 business_rule_set
  │    │     → ruleReferenceProblem()（同一 UTC 左闭右开判定闸）
  │    │     → digestOf(definition) == row.digest（审批绑定摘要）
  │    │     → parseTable()（封闭字段目录 / 运算符白名单 / 无表达式）
  │    ├─ _ensureMappingApproved()：仅已批准事实映射（procurement + OVERDUE_OPEN_LINES）
  │    ├─ _buildOverdueFacts()：授权组织 ∩ 请求组织；供应商过滤；_loadDatasetRows
  │    │     → buildProcurementFacts(caliber=权威口径结果)（复用同一份行与口径）
  │    ├─ evaluateAll(table, facts)  ← B2 既有求值器，**每次查询一次调用**
  │    ├─ 确定性裁决：conclusion == OUTCOME_OVERDUE 的行进入 rows 并按单位重算汇总
  │    │     （overdueLines / overdueQty / overdueByUnit；不同单位不直接相加）
  │    └─ 写入结果追踪：ruleCode/ruleVersion/ruleEvaluation
  │          （ruleDigest/factsDigest/asOfDate/factCount/overdueRowKeys/conclusions）
  ├─ generateApplicationAnswer()（模型只叙述已定结果；LLM 不可用 ⇒ 结构化状态，结果仍给）
  ├─ buildRunContract()：增补 ruleCode/ruleVersion/ruleDigest/ruleFactsDigest
  └─ AiApplicationRun 落库（result 含 ruleEvaluation + runContract）+ evidenceLocator
GET  /{appKey}/runs/{runId}          → 重开/恢复：同一规则追踪（resume 重验）
GET  /{appKey}/runs/{runId}/evidence → 引用仅来自当前版本清单快照
开放面 REST / MCP（INT-05）           → 同一 OpenApiReadOnlyAdapter → 同一运行时 → 同一规则结论
```

## 3. 三种状态区分（C02）

| 状态 | 落点 | 证据 |
|---|---|---|
| **仅引用** | 清单 `rules.items=[{code, version}]`（设计器推导 / 选定版本） | `test_l1_rule_published_parsed_on_site_and_carried_through_designer`、`test_l1_rule_reference_is_stored_and_evaluated_by_execution_end`（清单侧断言） |
| **有效性校验** | `ai_application_rule_guard.ruleReferenceProblem`（UTC 当日、左闭右开；退役/过期/未生效/未发布） | 既有 `test_v15_app_01_designer_unit.py`；本包 `test_c03_rule_validity_uses_utc_today_leftClosedRightOpen`、`test_c06_ruleFailures_failClosed_noFakeNormalNumbers` |
| **执行参与答案** | `applyApplicationRules` → `evaluateAll` → 行筛选/汇总 → `ruleEvaluation`/`runContract` → 运行落库 | `test_l1_rule_reference_is_stored_and_evaluated_by_execution_end`、`test_c04_*`、`test_c05_*`、`test_c07_*` |

## 4. 规则语义（采购 · 已批准事实映射）

- **已批准映射（唯一一处常量）**：`domain = procurement` + `query.kind = OVERDUE_OPEN_LINES`。
  - 事实：`buildProcurementFacts`（复用 `procurement_caliber` 同一份净收货/未交/关闭判定）：
    `asOfDate, authoritativeOutcome, expectedDate, lineStatus, openQty, orderQty,
    orgCode, overdueDays, poNo, poLine, receivedQty, supplierCode, unit`；
  - 结论词汇：`OVERDUE / DUE_TODAY / SETTLED / MISSING_DATE / CLOSED_EXCLUDED / NORMAL_OPEN`
    （既有常量，不新造）；
  - 行筛选：`conclusion == OUTCOME_OVERDUE` 的行进入 `rows` 并重算 `overdueLines /
    overdueQty / overdueByUnit`；其余桶（`anomaliesNoDate`/`excludedClosed`/`settled`）保持
    权威口径输出，并在 `ruleEvaluation.conclusions` 中逐行留痕。
- **V1（正式模板）**：承诺日早于当日且未交 > 0 ⇒ `OVERDUE`；承诺日 = 当日 ⇒ `DUE_TODAY`（不逾期）。
  - 采购 A = D1(30) + D6(30) = **60 件 / 2 行**；供应商甲 = D1 = **30 件 / 1 行**。
- **V2（仅演练）**：修改 `due-today` 行（`rowId: overdue-including-today`，conclusion =
  `OVERDUE`），其余行逐字不变；`overdue` 行、`closed-excluded`/`missing-date`/`settled`/
  `normal-open` 不变。
  - D2（承诺日 = 当日，未交 40）由不逾期变逾期 ⇒ A = 30 + 40 + 30 = **100 件 / 3 行**；
  - D1、D6 结论仍 `OVERDUE`、命中分支仍 `overdue`、未交仍各 30。
- **无规则应用**：不消费规则、不注入 `ruleCode/ruleEvaluation/ruleConclusion`，
  `runContract.ruleCode/ruleVersion` 为 `null`，按原逻辑 A = 60。
- **正式业务口径仍为 V1**；隔离测试结束回退规则与应用的版本，恢复 V1。
- **模型不替代裁决**：答案在确定性筛选/汇总之后生成，仅叙述结果；LLM 不可用时
  （`answerStatus=LLM_UNAVAILABLE`）确定性数字与规则追踪照常给出。

## 5. 版本、追溯与缓存

- **锁定版本**：只按清单 `{code, version}` 查询 `business_rule_set`；**不**用
  `_currentPublished` / `resolve(code, today)` 的最新同名版本替换。
- **运行追溯字段**：
  - 结果顶层：`ruleCode`、`ruleVersion`、`ruleEvaluation`；
  - `ruleEvaluation`：`ruleCode`、`ruleVersion`、`ruleDigest`、`factsDigest`（输入事实
    规范摘要）、`asOfDate`、`factCount`、`overdueRowKeys`、`conclusions[]`
    （每行 `rowKey/conclusion/matchedRowId/severity/explanation`）；
  - 逾期行：`ruleConclusion`、`ruleHitRowId`、`ruleExplanation`；
  - `runContract`：`ruleCode`、`ruleVersion`、`ruleDigest`、`ruleFactsDigest`
    （`legacyRunContract` 同名字段为 `null`，`unknown=true` 不变）。
- **缓存隔离**：
  - 直查 `_RESULT_CACHE` 键含 `organizations/appKey/versionId/versionNo/manifestDigest/
    roles/principal/filters/parameters`（不同主体/组织/版本各成键）；应用发布/回滚调用
    `invalidateApplicationCache` 清理旧版本键；数据刷新调用 `invalidateDatasetCache`；
  - **规则不随基础结果缓存跳过**：基础结果可命中缓存，但 `applyApplicationRules` 每次
    请求都执行（重新复验规则状态/摘要并求值）⇒ 缓存命中也不绕过 fail closed；
  - 统一查询 `_UNIFIED_CACHE` 键含身份、版本、摘要、数据行摘要、基准日等；适配器
    缓存的也是规则前基础结果，规则同样每次执行。

## 6. 错误语义（fail closed · 复用既有契约）

| 场景 | HTTP / details.code | details 其他 | 说明 |
|---|---|---|---|
| 规则版本不存在 | 409 `VERSION_RESOURCES_UNAVAILABLE` | `errors[field=rules.items[i].code, reason=RULE_NOT_FOUND]` | 与发布校验同形 |
| 退役 / 未发布 / 过期 / 未生效 | 409 `VERSION_RESOURCES_UNAVAILABLE` | `errors[... reason=RULE_RETIRED / RULE_NOT_PUBLISHED / RULE_EXPIRED / RULE_NOT_EFFECTIVE]` | 复用 `ruleReferenceProblem`；解析阶段先拦，运行时复验同码 |
| 定义摘要与已发布版本不一致 | 409 `RULE_EVALUATION_FAILED` | `ruleCode/ruleVersion/reason=RULE_DIGEST_MISMATCH` | 防存储篡改/定义漂移 |
| 定义非法 / 解析阻断 | 409 `RULE_EVALUATION_FAILED` | `ruleCode/ruleVersion/issues=[issue.code]` | 不返回内部路径/堆栈 |
| 多规则组合引用（>1 条） | 409 `RULE_EVALUATION_FAILED` | `ruleRefs` | 组合裁决语义未批准（契约决策待办） |
| 事实映射未批准（其他 domain / 查询类型） | 409 `RULE_FACT_MAPPING_UNAVAILABLE` | `ruleCode/ruleVersion/domain 或 kind` | 契约决策待办 |
| 规则求值缺少筛选上下文 / 业务基准日 | 409 `RULE_EVALUATION_FAILED` | `ruleCode/ruleVersion` | 不降级为无规则 |
| 退役 / 过期 / 未生效（解析阶段） | 409 `VERSION_RESOURCES_UNAVAILABLE` | 同现有契约 | `test_delta_retired_rule...` 既有行为 |

任何 409 **不包含 `result`**、不返回 traceback/内部路径；失败不创建 `AiApplicationRun`。

## 7. 与既有实现/契约的边界

- **不改 B2**：`rule_evaluator.py`、`rule_model.py`、`procurement_rules.py`、
  `rule_catalog_service.py` 未修改；运行时只调用 `parseTable` / `digestOf` /
  `evaluateAll` / `buildProcurementFacts`。
- **不改清单模型**：`rules` 分区仍是可选分区，形状不变。
- **不改无规则路径**：`ruleRefsOf` 空数组 / 缺省 ⇒ 直接返回基础结果；无规则应用
  结果与契约只多出 `rule* = null` 字段（兼容加性）。
- **不改前端**：`AiApplicationRunContract` 有索引签名，新增字段兼容；界面仍展示
  服务端 `rows`/`overdueQty`；真实浏览器 UI 走查待验（见 verification）。
- **不改全局开关**：无新增开关；`ENABLE_AI_APPLICATIONS` / `ENABLE_AI_APP_DESIGNER` /
  `ENABLE_OPEN_API_DOMAIN_PORT` 默认关行为不变。

## 8. 契约决策待办（交业务/契约负责人）

1. **事实映射批准范围**：当前仅 `procurement` + `OVERDUE_OPEN_LINES`。其他域（如
   `generic`）或其他查询类型（如 `RATIO_AGGREGATE`）若需执行规则，须先批准事实映射
   与结论→汇总规则；在此之前运行时返回 409 `RULE_FACT_MAPPING_UNAVAILABLE`。
2. **多规则组合语义**：清单 `rules.items` > 1 时如何合并结论（优先级/与或/冲突拒绝）
   尚未批准；此前 409 `RULE_EVALUATION_FAILED`。
3. **规则结论越权口径**：已批准规则可通过结论覆盖权威口径分类（如 V2 演练把
   `NORMAL_OPEN` 判为 `OVERDUE`）。当前依赖管理员四眼审批 + 发布闸门；如业务要求
   更严约束（例如 `OVERDUE` 必须满足 `authoritativeOutcome == OVERDUE`），需在规则
   契约侧评审（V2 演练口径会受影响，须另行批准）。
4. **事实装配字段语义**：`poNo/poLine` 已由清单/数据集行提升进事实；其他字段映射
   变更须经 B2 字段目录评审。

## 9. 风险与处置

| 风险 | 处置 |
|---|---|
| 缓存命中绕过规则（评审 HIGH/M1） | 已修：基础结果缓存只存规则前结果，规则每次请求执行 |
| 存储定义被篡改但摘要未变 | 已修：执行前校验 `digestOf(definition) == row.digest`，不一致 409 |
| 跨组织写入/返回事实 | 事实组织 = 结果组织 ∩ 授权组织（无回退）；请求越界 403 `ORGANIZATION_OUT_OF_SCOPE` |
| 供应商筛选放宽 | 运行时直接使用已验证请求 `filters`；缺失/非映射 ⇒ 409 fail closed |
| 多单位误加总 | 汇总按单位分组；多单位 `overdueQty=null`；真实数据用例覆盖 |
| 结果缓存无 TTL / 规则 trace 体积（安全 M2，既有机制） | 既有 `_RESULT_CACHE` 无 TTL 为本包之前行为，本包不扩大失效面；登记为后续包（加 TTL/上限 + 编译缓存） |
| 规则行数/条件数上限（安全 L8，B2 既有） | 仅 admin 可发布；登记后续 B2 治理项，本包不改规则语义 |
| 测试文件增长 | 为不改 CI 分片（不新增 integration 文件），用例落既有 `test_v152_app_01_l1_joint.py`；节点变更交 B5 |
