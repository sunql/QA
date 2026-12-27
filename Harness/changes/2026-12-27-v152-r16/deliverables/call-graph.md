# R16 · 运行时调用图（T02）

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
  ├─ filters / parameters
  ├─ 基础结果：
  │   ├─ 统一入口开启：_evaluateApplicationViaUnified() → runUnifiedQuery()
  │   └─ 旧直查：evaluateApplicationQuery()（基础结果入 _RESULT_CACHE）
  ├─ applyApplicationRules()  ← R16 编排点（每次请求执行，缓存命中不跳过）
  │    ├─ ruleRefsOf(manifest) ：空/缺省 ⇒ 原样返回（无规则行为不变）
  │    ├─ _loadLockedTable() ：按 (code, version) 精确载入 business_rule_set
  │    │     → ruleReferenceProblem()（UTC 当日、左闭右开）
  │    │     → digestOf(definition) == row.digest
  │    │     → parseTable()（封闭字段目录 / 运算符白名单 / 无表达式）
  │    ├─ _ensureMappingApproved()：仅 procurement + OVERDUE_OPEN_LINES
  │    ├─ _buildOverdueFacts()：授权组织 ∩ 请求组织；供应商过滤；buildProcurementFacts()
  │    ├─ evaluateAll(table, facts) ← B2 既有求值器，每次查询一次
  │    ├─ conclusion == OUTCOME_OVERDUE ⇒ rows 筛选 + 按单位重算汇总
  │    └─ 写入 ruleCode/ruleVersion/ruleEvaluation（ruleDigest/factsDigest/conclusions/overdueRowKeys）
  ├─ generateApplicationAnswer()（模型只叙述已定结果；LLM 不可用不影响确定性结果）
  ├─ buildRunContract()：ruleCode/ruleVersion/ruleDigest/ruleFactsDigest
  └─ AiApplicationRun 落库（result 含 ruleEvaluation + runContract）+ evidenceLocator
GET  /{appKey}/runs/{runId}          → 重开/恢复：同一规则追踪（resume 重验）
GET  /{appKey}/runs/{runId}/evidence → 引用仅来自当前版本清单快照
开放面 REST / MCP（INT-05）           → 同一 OpenApiReadOnlyAdapter → 同一运行时 → 同一规则结论
```
