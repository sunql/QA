---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/data_quality.py
  - backend/app/api/v1/data_quality_generate.py
  - backend/app/api/v1/data_quality_rule_params.py
  - backend/app/api/v1/evaluation_report.py
  - backend/app/api/v1/evaluation_report_share_resolve.py
  - backend/app/main.py
  - backend/app/services/data_quality_service.py
  - backend/app/services/data_quality_evaluator.py
  - backend/app/services/data_quality_score_service.py
  - backend/app/services/data_quality_rule_generate_service.py
  - backend/app/services/data_quality_rule_llm_service.py
  - backend/app/services/data_quality_rule_params_service.py
  - backend/app/services/data_quality_violation_sample_service.py
  - backend/app/services/evaluation_report_service.py
  - backend/app/services/evaluation_report_share_service.py
  - backend/app/services/evaluation_report_compare_service.py
  - backend/app/domain/models.py
  - backend/app/domain/schemas.py
  - backend/app/domain/enums.py
  - frontend/src/pages/DataQualityPage.tsx
  - frontend/src/pages/DataQualityReportPublicSharePage.tsx
  - frontend/src/pages/DataQualityReportDetailPage.tsx
  - frontend/src/pages/DataQualityReportComparePage.tsx
  - frontend/src/api/evaluationReport.ts
  - frontend/src/api/dataQualityGenerate.ts
  - frontend/src/api/dataQualityScore.ts
tags: [业务域, 数据治理]
---

# 数据质量：规则 → 评估 → 评分 → 报告 → 分享

> 把「业务表该有哪些质量规则」沉淀成可执行规则，跑批产出评分与评估报告，并允许把报告以**匿名只读链接**对外分享。
> **边界**：只管规则定义 / 评估执行 / 评分落库 / 报告快照 / 报告分享这五件事；
> 不管数据接入（见 [[datasource-local-import]]）、本体类建模（见 [[ontology-model]]）、
> 值域口径（见 [[value-domain-modeling]]）、权限执行层（见 [[data-permission]]）。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `DataQualityPage.tsx`（`/data-quality?tab=rules\|scores\|reports\|generate`）4 个 Tab 的宿主 | 见下方各行 | `data_quality_rule` / `data_quality_score` / `evaluation_report` | Tab 用 `?tab=` 同步 URL（`DataQualityPage.tsx:1593-1610`），默认 `rules` |
| ├ RulesTab（规则 CRUD + 筛选） | `GET/POST/PUT/DELETE /api/v1/data-quality/rules` | `data_quality_rule` | `data_quality.py:65/140/151/163`；`rule_code` 唯一约束 `uq_data_quality_rule_code`（`models.py:1889`） |
| ├ 规则筛选下拉 | `GET /api/v1/data-quality/rules/options` | 同上 | `data_quality.py:101`；下拉值全部来自**已写入的数据**（`data_quality_service.py:97-142`） |
| ├ 规则编码预览 | `GET /api/v1/data-quality/rules/next-code` | 同上 | `data_quality.py:111`；`MU-DQ-{CLASS}-{YYYYMMDD}-{5位}`，**只读预览不锁定** |
| ├ ScoresTab（评分列表） | `GET /api/v1/data-quality/scores`、`POST /api/v1/data-quality/scores/compute` | `data_quality_score` | `data_quality.py:201/226` |
| └ ReportsTab | 内嵌 `DataQualityReportListPage` | `evaluation_report` | — |
| `DataQualityRuleParamsPage.tsx`（结构化规则参数） | `GET/POST/PUT/DELETE /api/v1/dq-rule-params/rules` | `data_quality_rule`（**同一张表**） | `data_quality_rule_params.py:24/51/59/68`；见「两套 API 写同一张表」 |
| `DataQualityRuleBatchCreatePage.tsx`（批量新建向导） | `POST /api/v1/data-quality/rules`（逐条） | `data_quality_rule` | `feat-rule-batch-create`；纯前端复用既有端点，**无独立后端** |
| `DataQualityRuleGeneratePage.tsx`（自动生成向导） | `POST /api/v1/data-quality/rules/generate/preview` `/confirm` `/parse-descriptions` `/apply-suggestion` | `data_quality_rule` + `ontology_property` | `data_quality_generate.py:45/62/78/113` |
| `DataQualityReportListPage.tsx` | `GET/POST /api/v1/data-quality/reports` | `evaluation_report` | `evaluation_report.py:70/97` |
| `DataQualityReportCreatePage.tsx` | `POST /api/v1/data-quality/reports` | 同上 | `evaluation_report.py:97`；创建即异步跑评估 |
| `DataQualityReportDetailPage.tsx` | `GET /{id}`、`/progress`、`/samples`、`/regenerate`、`/export`、`/{id}/share`、`DELETE /shares/{sid}` | `evaluation_report` + `data_quality_violation_sample` | `evaluation_report.py:208/120/253/242/273/359/382/398` |
| `DataQualityReportComparePage.tsx` | `GET /{id}/compare?otherId=` | 同上 | `evaluation_report.py:336` |
| `DataQualityReportPublicSharePage.tsx`（`/data-quality/reports/share/:token`） | `GET /api/v1/data-quality/reports/share/{token}` | `evaluation_report_share` | `evaluation_report_share_resolve.py:38`；**后端无鉴权**，但**前端路由在 `RequireAuth` 里**（见下） |

## 业务逻辑

### 规则模型：四种「规则」其实是同一张表

系统里有四种叫「规则」的东西，落在**同一张 `data_quality_rule` 表**上：

1. **手工规则** —— `POST /rules` 直接建，`derivation_type='MANUAL'`（默认值，`models.py:1884`）。
2. **自动生成规则** —— 走 `/rules/generate/preview` + `/confirm`，写 `derivation_type='AUTO_GENERATED'`
   并回填 `source_class_id` / `source_property_id`（**故意不做 FK**，来源类被删后规则仍留历史，`models.py:1880-1882`）。
3. **结构化参数规则** —— 走 `/dq-rule-params/rules`，额外写 `rule_params` JSONB。
4. **LLM 建议** —— **不产生规则**，只写 `ontology_property` 的值域/约束（见下）。

「规则参数」不是独立表：`rule_params` 是 `data_quality_rule` 上的一个 JSONB 列
（`models.py:1863-1867`），`/dq-rule-params/*` 只是同一张表的另一套 DTO 视图。
**evaluator 不读 `rule_params`，只读 `rule_expression`**（`models.py:1862` 注释明说）——
写入时由 `compileRuleParams` 把 params 编译成 SQL 表达式存进 `rule_expression`
（`data_quality_rule_params_service.py:134-150`）。

> ⚠ **两套 API 写同一张表 ⇒ 四处语义不一致**（务必记住）：
>
> | 维度 | `/data-quality/rules` | `/dq-rule-params/rules` |
> |---|---|---|
> | 删除语义 | **软删**：`is_enabled=false`（`data_quality_service.py:271-289`） | **硬删**：`session.delete()`（`data_quality_rule_params_service.py:130-137`） |
> | ACL | `assertCanModify`（owner/admin） | **完全没有**（service 无 `actor` 参数，`data_quality_rule_params_service.py` 全文无 `AclService`） |
> | 编码格式 | `MU-DQ-{CLASS}-{YYYYMMDD}-{5位}` | `DQ-Rule-{YYYYMMDD}-{10位}` |
> | `owner` | 由 `actor.departments[0]` 派生 | **不写** ⇒ `owner=NULL` |
>
> ⇒ **任何登录用户都能通过 `/dq-rule-params/rules/{id}` 改/删别人 owner 的规则，绕过主 API 的 ACL**；
> ⇒ 经 params API 硬删的规则，其历史报告 snapshot 里的 `rule_id` 会变成悬空引用。

### 规则生成是**模板驱动**，不是 AI 驱动

这是最容易误解的一点：

- `data_quality_rule_generate_service` / `data_quality_rule_generator` 是**纯确定性推导引擎**，
  按本体类的列元数据（nullable / data_type / 主外键 / 值域 / join 边）推导
  COMPLETENESS / VALIDITY / UNIQUENESS / CONSISTENCY / DICT_REF 四类规则，**无 IO、无 LLM**。
- AI 只出现在 `data_quality_rule_llm_service.parsePropertyDescriptions`：
  输入本体类的**属性描述**，让 LLM 猜候选约束（`allowed_values` / `not_null` / `range` / `pattern`）。
  **advisory-only**：结果要人点「采纳」才由 `/apply-suggestion` 写进 `ontology_property`，
  **永远不会自动变成数据质量规则**（`data_quality_generate.py:113-126`）。
- LLM 不可用时 `/parse-descriptions` 返 **503 `LLMUnavailableError`**（`data_quality_generate.py:105-107`），
  **不是**降级到模板 —— 但由于规则生成本身不依赖 LLM，生成向导仍可用。

⇒ **「AI 自动生成质量规则」在当前实现里不成立**：AI 只能补值域，补不了规则。

> ⚠ **`derivation_type` 不能当「AI 生成」标记用**：推导引擎给纯模板产出的
> 类型正则规则打的也是 `DerivationType.LLM_DERIVED`（`data_quality_rule_generator.py:274`），
> 全程没有 LLM 参与 ⇒ 该字段只反映「谁写的这段推导」，不反映「有没有用模型」。

### 评估执行与错误语义

`DataQualityEvaluatorDispatcher` 按 `rule.rule_type` 路由到 5 个 evaluator
（`data_quality_evaluator.py:67-73`）。所有 SQL 走 `BusinessDbAdapter.execute_read_only`。

- `pass_rate = passed / total * 100`（0–100），`total == 0` 时 `rate = 0.0`（`data_quality_evaluator.py:170`）。
- `status = PASS if rate >= rule.threshold else FAIL`（阈值默认 `95.00`，`schemas.py:2813`）。
- 异常一律被 `except Exception` 兜住，产出 `status="ERROR"` 的结果，
  `message = str(exc)[:500]`（`data_quality_evaluator.py:198-214`）。

> 🔴 **空表 = FAIL，不是 N/A**：`total == 0 ⇒ rate = 0.0 ⇒ FAIL`。
> 一张还没灌数的表，跑出来的质量分是 0 分 / FAIL，不是「无数据无法评估」。
> 报表上无法区分「数据缺失」和「数据不合格」。

> 🔴 **ERROR 结果的 message 会带出原始数据库报错**（如 `ORA-00942: table or view does not exist`），
> 且这条 message 会被写进 snapshot ⇒ **会通过公开分享链接泄露给匿名访客**（见下）。

### 评分：`data_quality_score` 与报告 snapshot 是**两套不同的 overall 口径**

同一个规则集，落库评分和报告页显示的分数**算法不同**：

| | `data_quality_score`（持久化评分表） | 报告 snapshot 的 `overall.score` |
|---|---|---|
| 分组 key | `rule.target_table` —— **真实表名**（`data_quality_score_service.py:453`） | `getattr(r, "target_table", None)` —— `EvaluationResult` **没有这个字段** ⇒ 退化成 `f"datasource_{r.datasource_id}"`（`evaluation_report_service.py:248-252`） |
| ERROR 处理 | **跳过**，不进分母（`data_quality_score_service.py:439`） | **进分母**（`_rule_count += 1` 对所有结果生效），但分子不加 ⇒ 记 0 分 |
| overall 算法 | 非 NULL **维度**的平均（维度 = 各 rule_type 下 pass_rate 的均值 ⇒ 维度等权，1 条规则的维度和 50 条规则的维度同权） | **表级分**的平均（表级分 = 该表规则 pass_rate 的均值） |
| 维度算法 | 每维 = 该 rule_type 下所有 pass_rate 的均值 | 维度 = 该维度所有 pass_rate 的均值（ERROR 被排除，`evaluation_report_service.py:303`） |

⇒ **同一批规则，评分页和报告页的 Overall 数字可以不同**；
⇒ **一条 ERROR 规则会把表级分拉低（记 0），却完全不进维度分** —— 表格与柱状图自相矛盾。

### 报告快照（snapshot）

`snapshot` 是 `evaluation_report` 上的 JSONB 列（`models.py:2924`），**配置与快照合一**：
`class_ids` / `rule_ids` / `time_window_*` 是配置，其余全是算出来的。

骨架（`evaluation_report_service.py:176-186`）：

```
schema_version / evaluated_at / evaluation_duration_ms
overall{score,status,passed_rule_count,failed_rule_count}
dimensions{completeness,validity,uniqueness,consistency,timeliness,referential}
tables[{target_table, overall_score, rules[...]}]
trend{available, window_days, series[]}
```

- **PASS 阈值硬编码 80.0**：`"PASS" if avg >= 80.0 else "FAIL"`（`evaluation_report_service.py:329`）。
- **`timeliness` 维度恒为 `None`**：`RuleType.TIMELINESS` 没有 evaluator
  （枚举注释写「留 Phase 2 血缘模块再实现」，`enums.py:112/120`），
  `_RULE_TYPE_TO_DIM` 里也没有它 ⇒ 维度图永远缺一根柱。
- **`tables[].rules[]` 里没有 `target_table` / `target_column`**：
  `_aggregateSnapshot` 写的 rule dict 不含这两项（`evaluation_report_service.py:267-292`），
  但前端 `DataQualityReportPublicSharePage.tsx:127-128` 与
  `DataQualityReportDetailPage.tsx:345-346` 都在读 `r.target_table` / `r.target_column`
  ⇒ **「Target」列恒为空**。
- **`evaluated_at` 取的是规则的 `updated_time`，不是本次评估时间**
  （`data_quality_evaluator.py:301-305`）⇒ 报告里每条规则的「评估时间」是规则最后一次被改的时间。
- **trend 数据源与注释相反**：`_fetchTrendSeries` 注释写「仅返回 GLOBAL（`target_table='*'`）那条」，
  实际 WHERE 是 `DataQualityScore.target_table.in_(target_tables)`
  （`evaluation_report_service.py:196-208`）⇒ 趋势线取的是**各真实表**的评分行，GLOBAL 行永远取不到；
  且 `computeScores` 没跑过时 trend 恒为 `available: false`。
- **违规样本只存主键值**：`sample_pk_values`（每规则最多 20 条，`DEFAULT_SAMPLE_LIMIT`），
  存全行值 ⇒ 不含业务数据（`data_quality_violation_sample_service.py:22-24`）。

### 报告的异步执行与进度

创建报告后是异步跑：`POST /reports` 返回 201 后由后台任务执行评估，
`GET /{report_id}/progress` 返回 `{stage, completed, total, current_rule_code, message, ...}`
（`evaluation_report.py:120-137`），前端 1s 轮询直到 `stage=COMPLETED|FAILED`。
**每次 DB 写入独立 commit，避免长事务**（`evaluation_report_service.py:601`）。

> 🔴 **DRAFT 报告永远不会拿到 snapshot**：`runSnapshotJob` 只在
> `status ∈ {PENDING, PUBLISHED}` 时继续（`evaluation_report_service.py:621-626`），
> 而 `createReport` 把 DRAFT/PUBLISHED 之外的都归一成 PENDING（`:539-541`）
> ⇒ DRAFT 报告永远停在空骨架上，前端轮询也永远看不到 COMPLETED/FAILED。

> ⚠ **`progress.completed` 是 `evaluated_count or total`**（`evaluation_report_service.py:676`）
> ⇒ 评估了 0 条规则的报告也会报 `completed == total`，**看起来是成功的**。

> 🔴 **定时报告的三个端点根本不落库**：`create_schedule` / `update_schedule` / `delete_schedule`
> 都只 `await session.flush()`，**没有 commit**（`evaluation_report_scheduler_service.py:137/176/195`），
> 而 `getDb` 只 yield session、请求结束即 close（`backend/app/infrastructure/database.py:77-85`）
> ⇒ **事务被回滚**。端点却返回 201/200/204。
> 集成测试只断言响应体、从不回读行 ⇒ 这个假绿没被测出来。

### 报告对比（compare）

纯函数，不读库、不落库（`evaluation_report_compare_service.py:109-176`）：

- **按 `rule_id` 匹配**，不是按 `rule_code`（`evaluation_report_compare_service.py:68-88`）
  ⇒ 规则被删了重建（换了 id）会显示成「一条 REMOVED + 一条 NEW」，而不是一次变更。
- 状态 5 态：`NEW` / `REMOVED` / `IMPROVED` / `REGRESSED` / `UNCHANGED`，
  改善阈值 **±1.0 个百分点**（`STATUS_IMPROVED_THRESHOLD`，`evaluation_report_compare_service.py:40`）。
  `delta` 恰为 ±1.0 判 UNCHANGED。
- 同一 `rule_id` 在多个 table 出现时**取首个命中**（`evaluation_report_compare_service.py:82-83`）。
- 维度 delta 按固定 6 键逐个算（`evaluation_report_compare_service.py:31-38`），任一侧为 `None` 则 delta 为 `None`。
- 对比读的是 **snapshot 里的 `pass_rate`**（后端值），而报告详情页表格里显示的是
  **前端按 `passed/total` 重算的值**（`DataQualityReportPublicSharePage.tsx:132-135`）⇒ 页面两处数字可能不一致。
- **详情页 → 对比页的深链是坏的**：详情页跳
  `/data-quality/reports/compare?leftId={id}`（`DataQualityReportDetailPage.tsx:313`），
  对比页只读 `?ids=1,2`（`DataQualityReportComparePage.tsx:72`）⇒ `leftId` 被静默忽略，页面空白打开。
- 状态词表实现与注释不一致：schema 注释写 `"ADDED"`（`schemas.py:4550`），
  **实现发的是 `"NEW"`**（`evaluation_report_compare_service.py:98`）——前端跟的是实现。
- 对比页的报告下拉写死 `limit: 200`（正好撞后端上限 `le=200`，`evaluation_report.py:79`）
  ⇒ 第 201 份报告在对比下拉里不可达。

### 报告公开分享（**重点核实项**）

机制全貌：

| 环节 | 实现 | 位置 |
|---|---|---|
| 建 token | `uuid.uuid4()`，**明文存** `share_token` 列（`postgresql.UUID(as_uuid=False)`, unique） | `evaluation_report_share_service.py:67-78`、`models.py:3092-3094` |
| 有效期 | `expires_at = now + expires_in_days`，`ge=1, le=30`，**默认 7 天** | `evaluation_report_share_service.py:68`、`schemas.py:4579` |
| 鉴权 | **无**。独立 router，**不挂** `mustChangePasswordGuard` / `rateLimitDep` / `getDataAccessScope` | `evaluation_report_share_resolve.py:38-49`、`main.py:701-707` |
| 解析条件 | 只有两条：`share_token` 命中 且 `expires_at > now` | `evaluation_report_share_service.py:168-181` |
| 越权面 | **无组织/租户/owner 校验** —— token 即钥匙 | 同上 |
| 撤销 | **物理删行**（表无 `deleted_at` 列，docstring 自认） | `evaluation_report_share_service.py:142-147` |
| 审计 | 只自增 `access_count`，**不写 `audit_log`**，也不记录访问者身份 | `evaluation_report_share_service.py:190-196` |
| 匿名页 | 展示报告名/描述/状态/`createdBy`、时间窗口、Overall、维度图、通过失败饼图、规则明细表 | `DataQualityReportPublicSharePage.tsx:206-306` |

**核实结论（逐条回答提问）**：

0. 🔴 **「公开分享」在前端根本走不通 —— 路由挂在 `RequireAuth` 里**：
   `frontend/src/App.tsx:141` 的 `<Route path="data-quality/reports/share/:token" …>` 嵌在
   `<Route element={<RequireAuth />}>`（`App.tsx:122`）→ `<Route element={<AppLayout />}>`（`App.tsx:123`）之下，
   而 `RequireAuth` 在 `useAuthStore.token` 为空时 `Navigate to="/login"`
   （`frontend/src/components/common/RequireAuth.tsx:26-38`）。
   ⇒ **匿名收件人点开链接会被弹到登录页，永远看不到报告**。
   2026-10-16 的 `fix/data-quality-share-auth-policy` **只改了后端**（把 share 解析拆成独立 router），
   **SPA 路由没被挪出受保护子树**。
   佐证矛盾：页面自己的 Alert 写着「该链接是受控分享，**无需登录**即可查看」
   （`DataQualityReportPublicSharePage.tsx:211`）—— 与实际行为相反；
   `frontend/src/tests/paginationBaselineAllowlist.ts:65` 的注释说该页「不套后台模板」，
   但它确实在 `AppLayout` 之内（带侧栏/顶栏）。
1. **有鉴权吗？** 后端公开解析端点**完全无鉴权**（设计意图，非漏洞）：router 是裸 `APIRouter()`、
   handler 无 `CurrentUser`，挂载时**不带** `mustChangePasswordGuard` / `rateLimitDep` / `getDataAccessScope`
   （`evaluation_report_share_resolve.py:30/37-43`、`main.py:703-707`）。
   它是 DQ 域唯一在 `PUBLIC_ROUTES` 白名单里的路由（`backend/app/tests/integration/test_route_auth_guard.py:24`）。
   但**同一前缀下的 `GET /{report_id}/share`（列出分享）带 `getCurrentUser` 却无 owner ACL**
   ⇒ 任何登录用户都能列出**别人报告的 share 明文 token**。
   写侧 `POST /{report_id}/share` 和 `DELETE /shares/{id}` 有 `assertCanModify`（owner/admin）
   —— **读写 ACL 不对称**。
2. **有过期吗？** 有，`expires_at`，`expires_in_days ∈ [1,30]`、默认 7 天
   （`schemas.py:4579`、`evaluation_report_share_service.py:68`）。
   但**过期 share 行不会自动清理**：`list_shares` 用 `expires_at > now` 过滤
   （`evaluation_report_share_service.py:103`），过期行在列表里看不见、DB 里留着，只能靠 id 撤销。
3. **会泄露什么？** 匿名访客拿到**完整 `EvaluationReportRead`**（`schemas.py:4488-4511`）：
   `name` / `description` / `tags` / `class_ids` / `rule_ids` / 时间窗 / `status` /
   **`owner`（部门码）** / **`created_by`（用户 id）** / **`snapshot` 全文**。
   snapshot 内含：规则 code / name / severity / rule_type / 各表 pass_rate /
   **`total_count` / `passed_count` / `violation_count`（违规行数的精确值）** /
   `message` / `evaluated_at` / `duration_ms` / `sample_size` / 趋势序列。
   **不含**：违规样本主键值（在 `data_quality_violation_sample` 表，只走鉴权端点 `/samples`）、
   `rule_expression`、SQL 语句本身、数据源连接信息。
   ⇒ **泄露的是「业务元数据 + 生产数据的质量/行数画像」，不是原始业务数据。**
4. **能识别分享者吗？** 能 —— 匿名页直接显示 `report.createdBy`
   （`DataQualityReportPublicSharePage.tsx:229`），响应体里还有 `owner`。
5. **越权面**：
   - `GET /{report_id}`（详情）**无 owner ACL**（`evaluation_report.py:208-217`，注释写「任何人可读」）；
   - `GET /{report_id}/samples`（违规样本）**同样无 ACL**（`evaluation_report.py:253-271`）；
   - `GET /{report_id}/compare` **无 ACL**（`evaluation_report.py:336-354`，注释写「任意登录用户可用」）；
   - `GET /{report_id}/share` **无 ACL，且返回明文 token**；
   - 只有 `GET /{report_id}/export`（导出 PDF/Excel）走 `assertCanModify`（`evaluation_report.py:301-312`）
     ⇒ **能看不能导出** 的怪状态。
6. **token 怎么传？** **在 URL path 里** ⇒ 进浏览器历史、Referer、nginx/proxy 访问日志。
   前端**不写** localStorage（只写在分享弹窗表格与复制链接里，`DataQualityReportDetailPage.tsx:728/758`）。
7. **能不能撤销？** 能，但**是物理删行**（表无 `deleted_at` 列，docstring 自认，`evaluation_report_share_service.py:142-147`）
   ⇒ **没有「谁撤销了哪个分享」的审计痕迹**。
8. **错误码对不上**：模块 docstring 说「过期 / 不存在返 **410 Gone**」（`evaluation_report_share_service.py:155`）、
   模型注释说「404」（`models.py:3081`）、前端说「410 / 404」（`DataQualityReportPublicSharePage.tsx:8`），
   **实现一律抛 `NotFoundError` ⇒ 恒为 404**（`:165/184/188`）。
9. **公开端点无限流**：`main.py:703-707` 没挂 `rateLimitDep` ⇒ `access_count` 可被无限刷。
10. ⚠ **死代码**：`resolve_share` 里查询语句被构造了**两次**，第一次用校验过的 `parsed_uuid`、
    第二次用原始字符串 `token`，第一次的结果被直接覆盖（`evaluation_report_share_service.py:168-181`）
    ⇒ `parsed_uuid` 实际未被使用（行为等价，但属于维护陷阱）。

## 架构与数据流

```
规则定义
  ├─ 手工  POST /data-quality/rules ────────────┐
  ├─ 生成  /rules/generate/preview → /confirm ───┤
  └─ 参数  /dq-rule-params/rules (编译 rule_expression)
                                                ↓
                                     data_quality_rule
                                                ↓  (rule_id)
   DataQualityEvaluatorDispatcher ── 按 rule_type 路由 5 个 evaluator
     └─ BusinessDbAdapter.execute_read_only（只读护栏 + 行数 + 超时）
                     ↓ EvaluationResult(status=PASS/FAIL/ERROR, pass_rate 0-100)
        ┌────────────┴─────────────┐
        ↓                          ↓
  data_quality_score          evaluation_report.snapshot
  (每表 1 条 + GLOBAL 1 条)      (tables[]/dimensions/overall/trend)
   ScoreType.TABLE/GLOBAL          ↓
        ↓                          ↓
   趋势线 trend            违规样本 data_quality_violation_sample
   (只读各表评分行)          (report_id+rule_id → sample_pk_values)
                                   ↓
                        EvaluationReportRead ← 3 个读出口
                          ├─ GET /{id}         (登录，无 ACL)
                          ├─ GET /{id}/samples (登录，无 ACL)
                          └─ GET /share/{token}(匿名，无鉴权)  ← evaluation_report_share_resolve
```

前端调用链：`DataQualityPage`（Tab 宿主）→ `api/dataQuality.ts` / `api/dataQualityScore.ts` /
`api/evaluationReport.ts` → `httpClient`（antd message 拦截器）→ `/api/v1/**`。

## 接口契约

| 方法 + 路径 | 鉴权 | 关键行为 |
|---|---|---|
| `GET /api/v1/data-quality/rules` | `getCurrentUser` + router 级 `mustChangePasswordGuard`/`rateLimitDep`/`getDataAccessScope` | 8 个过滤字段；带 `datasourceId` 时先走 `guardDatasourceEntry`（不可见源 403，`data_quality.py:83-84`） |
| `GET /api/v1/data-quality/rules/options` | 同上 | 下拉值来自已写入数据；`severities` 是静态全集 `["HIGH","MEDIUM","LOW","INFO"]`（`data_quality_service.py:138`） |
| `GET /api/v1/data-quality/rules/next-code` | 同上 | 预览，不锁定；并发靠 `uq_data_quality_rule_code` 兜底 |
| `POST /api/v1/data-quality/rules` | 同上 | 201；`rule_code` 重复 → `ValidationError`（422）；`owner` 由 `actor.departments[0]` 派生，**不接受 body 传 owner** |
| `PUT /api/v1/data-quality/rules/{id}` | 同上 | **无乐观锁**：`version` 是字符串治理标签（默认 `"v1.0"`），不是计数器，也没有 409 versionConflict |
| `DELETE /api/v1/data-quality/rules/{id}` | 同上 | **204，但只置 `is_enabled=false`**（软删），行仍在、码仍占位 |
| `POST /api/v1/data-quality/rules/{id}/evaluate` | 同上 | 单条评估；规则不存在 → 404 |
| `POST /api/v1/data-quality/rules/evaluate-batch` | 同上 | 缺失的 rule_id 记为 ERROR，不影响其它规则（`data_quality_evaluator.py:126-132`） |
| `GET/POST /api/v1/data-quality/scores[/compute]` | 同上 | compute 为全量或 scope 组合（AND）；**scope 命中 0 条规则时不写库也不写 GLOBAL** |
| `POST /api/v1/data-quality/rules/generate/preview` | 同上 | 返回 NEW/EXISTS 建议 + 被阻断属性及原因；读 schema 前先 `guardDatasourceEntry` |
| `POST /api/v1/data-quality/rules/generate/confirm` | 同上 | 幂等写入：`rule_code` 已存在 → 进 `skippedCodes`；并写 `audit_outbox` |
| `POST /api/v1/data-quality/rules/generate/parse-descriptions` | 同上 | LLM；未配置 → **503** |
| `POST /api/v1/data-quality/rules/generate/apply-suggestion` | 同上 | 写 `ontology_property` 的值域/约束；**值不允许含单引号**（SQL 注入防护） |
| `GET/POST/PUT/DELETE /api/v1/dq-rule-params/rules[/{id}]` | **仅 `getCurrentUser`，无 owner ACL** | PUT：传 `rule_params` 会重编译 `rule_expression`；传 `rule_expression` 会把 `rule_params` 清空（切回自定义模式） |
| `GET /api/v1/data-quality/reports` | 登录 | `name`/`classId`/`ruleId`/`createdBy`/时间窗过滤 + 分页（`limit≤200`） |
| `POST /api/v1/data-quality/reports` | 登录 | 201；**异步**评估，创建后轮询 `/progress` |
| `GET /api/v1/data-quality/reports/{id}/progress` | 登录 | 轮询用 |
| `POST /api/v1/data-quality/reports/{id}/regenerate` | 登录 + `assertCanModify` | 重算 snapshot：清旧样本 → 重算 → 重采样本（同一事务） |
| `GET /api/v1/data-quality/reports/{id}/samples` | 登录，**无 owner ACL** | 违规样本（含 `samplingError`） |
| `GET /api/v1/data-quality/reports/{id}/export?format=pdf\|excel` | 登录 + `assertCanModify` | `include_samples` 默认 **true** ⇒ 导出件含主键值样本 |
| `GET /api/v1/data-quality/reports/{id}/compare?otherId=` | 登录，**无 owner ACL** | 纯函数 |
| `POST /api/v1/data-quality/reports/{id}/share` | 登录 + `assertCanModify` | 201；`expires_in_days` 1–30，默认 7 |
| `GET /api/v1/data-quality/reports/{id}/share` | 登录，**无 owner ACL** | 返回**明文 `share_token`** |
| `DELETE /api/v1/data-quality/reports/shares/{share_id}` | 登录 + `assertCanModify` | 物理删 |
| `GET /api/v1/data-quality/reports/share/{token}` | **无鉴权、无限流** | 匿名读；token 非法/过期 → 404（`NotFoundError`，非 410） |

**错误码**：404（资源不存在 / token 非法 / 过期 —— 注意 docstring 写 410 但代码是 `NotFoundError`，
`evaluation_report_share_service.py:155` vs `184`）、422（DTO 校验）、
409（并发撞唯一约束）、503（LLM 未配置）、403（数据源不可见 / owner 不匹配）。

**参数名陷阱**：FastAPI 侧用 camelCase alias（`targetTable` / `datasourceId` / `otherId`），
写成 snake_case 会被**静默忽略**（`frontend/src/api/dataQualityGenerate.ts:56-60` 明确写了这条）。

## 规则与约束

**硬约束**

- `uq_data_quality_rule_code` 唯一；`datasource_id` FK `ON DELETE RESTRICT`（`models.py:1895-1900`）。
- `threshold` 是 `Numeric(5,2)`，0–100，默认 95；`severity` 默认 MEDIUM；`version` 是 `String(20)`。
- `rule_expression` 走 SQL Guard 白名单校验（评估器构造 SQL 时校验，非法表达式 → ERROR 结果）。
- 报告 `status` 有 6 值 CheckConstraint：DRAFT/PUBLISHED/PENDING/RUNNING/COMPLETED/FAILED（`models.py:2940-2943`）。
- 报告软删 `deleted_at`；违规样本 FK `ON DELETE CASCADE`（`models.py:2975`）。
- 分享 `expires_in_days` 上限 30 天。

**开关 / 灰度**

- 本域**没有独立开关**；数据源可见性由 `data_source.visible_roles` 与
  `data_permission_grant` 控制（见 [[data-permission]]），入口靠 `guardDatasourceEntry` 兜底。
- LLM 路径由「是否配置 ModelConfig / `OPENAI_API_KEY`」决定；未配置即 503，不静默降级。

**已知缺口（⚠ 待核 / 待办）**

1. ⚠ **待核**：`/dq-rule-params/rules` 的 ACL 缺失是**有意隔离的新特性**
   （`feat-dq-rule-params v1` 注释称「v1 隔离命名空间」）还是遗漏 —— 应查
   `Harness/changes/feat-dq-rule-params*/summary.md`；但「绕过主 API 的 owner ACL」这一后果成立。
2. ⚠ **待核**：snapshot 的 `tables[]` 分组退化为 `datasource_N` 是否已知 ——
   应查 `Harness/changes/feat-dq-evaluation-report*/`；修复需要给 `EvaluationResult` 补 `target_table`。
3. ⚠ **待核**：share `listShares` 无 ACL 是否为已知取舍 —— 应查 `Harness/changes/feat-dq-evaluation-report/summary.md`。
4. 过期 share 行无清理任务，DB 会缓慢堆积。
5. `updateRule` 未做乐观锁，并发编辑 last-write-wins（docstring 与变更 SSOT 描述的
   「version bump + 409 versionConflict」**在代码中不存在**）。
6. 报告详情/样本/对比/列分享四个读接口无 owner 过滤，与导出接口的 ACL 不一致。
7. `data_quality_score` 与报告 snapshot 两套 overall 口径未对齐（见「评分」小节）。
8. `TIMELINESS` 维度与 `RuleType.TIMELINESS` 均为空实现，前置依赖的血缘模块未接。
9. **「公开分享」链路前后端不一致**：后端已公开、前端路由仍在 `RequireAuth` 里 ⇒ 匿名不可达（见「公开分享」第 0 条）。
10. **定时报告三个端点不落库**（只 flush 不 commit），测试只断言响应体 ⇒ 假绿。
11. **`/rules/generate/confirm` 的 savepoint 保护是假的**：代码在 `begin_nested()` 捕获 `IntegrityError` 后
    又调 `await session.rollback()`（`data_quality_rule_generate_service.py:402-415`），
    而 `Session.rollback()` 回滚的是**最外层事务** ⇒ **本批前面已 flush 的规则全部丢失，
    但响应里的 `created` 仍把它们算作已创建**（注释声称「不影响外层事务和其他已 flush 的规则」，与实现相反）。
12. **规则列表的可见性守卫只在传 `datasourceId` 时生效**
    （`data_quality.py:83-84`）⇒ 不带数据源过滤地拉列表，会拿到**所有数据源**的规则（含看不见的源）。
    `GET /data-quality/scores` **完全没有守卫**（`data_quality.py:226-244`）。
    `POST /rules/generate/confirm` 也没有守卫（`preview` 有，`data_quality_generate.py:56`）。
13. **报告名冲突是全局的**：`_check_name_conflict` 的 docstring 写「同一 created_by + name 唯一」，
    实际查询只按 `name + deleted_at IS NULL`（`evaluation_report_service.py:150-165`）
    ⇒ **两个不同用户不能创建同名报告**。
14. **三套 `rule_code` 编码规范并存**，且撞同一个唯一索引：
    `MU-DQ-{CLASS}-{YYYYMMDD}-{5位}`（手工/批量，`data_quality_service.py:175-198`）·
    `DQ-Rule-{YYYYMMDD}-{10位}`（参数页，`data_quality_rule_params_service.py:62-75`）·
    `DQ_{CLASS}_{PROP}_{TYPE}_{sha7}`（自动生成，`data_quality_rule_generator.py:86-114`）。
    前两套各有一个 `next-code` 预览端点，第三套**没有**。
15. **`derivation_type` 不可信**：纯模板推导出的类型正则规则被标成
    `DerivationType.LLM_DERIVED`（`data_quality_rule_generator.py:274`），但全程没有 LLM 参与
    ⇒ **`derivation_type='LLM_DERIVED'` 不等于「AI 生成」**。
16. **规则列表接口没有服务端分页**（`data_quality_service.py:71-95` 无 limit/offset），
    前端一次性拉全量再由 antd 客户端分页。
17. **批量生成的规则名去重只是前端提示**：DB 只对 `rule_code` 唯一，`rule_name` 无唯一约束。
18. **批量新建表单里的「责任方」被静默丢弃**：前端必填并发送 `owner`（`DataQualityRuleBatchCreatePage.tsx:344-363`），
    但 `DataQualityRuleCreate` 没有 `owner` 字段、`CamelModel` 也不禁止 extra
    ⇒ owner 永远取 `actor.departments[0]`（`data_quality_service.py:224`）。
19. **报告列表把完整 snapshot 随每行一起返回**：`EvaluationReportListRead.rows` 的类型是
    `list[EvaluationReportRead]`（`schemas.py:4517`），与它自己「不含 snapshot，省带宽」的注释相反。
20. **`evaluate-batch` 不按 `is_enabled` 过滤**（`data_quality_evaluator.py:123-124`），
    唯一的过滤在客户端（`DataQualityPage.tsx:365-378`）。

## 相关条目

- [[data-model]] — `data_quality_rule` / `evaluation_report` / `evaluation_report_share` 等表的列级 SSOT
- [[data-permission]] — 数据源可见性（`visible_roles`）与表级授权，规则列表/评估的入口守卫依赖它
- [[value-domain-modeling]] — `allowed_values` 值域口径；DQ 的 VALIDITY 规则与 LLM 采纳建议都消费它
- [[ontology-discovery]] — 自动生成规则的上游输入（本体类 / 属性 / join 边）
- [[audit-log-system]] — 规则批量创建与 confirm 写入的 `audit_outbox` 审计事件
- [[nl2sql-engine]] — SQL Guard 白名单与只读执行护栏，DQ evaluator 的 SQL 走同一条护栏
- [[data-lineage]] — 兄弟域；`TIMELINESS` 维度按设计要由血缘模块补齐，目前空实现
- [[data-domain-dictionary]] — 兄弟域；数据域 / 编码映射 / 字典与 DQ 规则共享「表-列-口径」语义
- [变更 SSOT：feat-dq-rule-auto-generation](../changes/feat-dq-rule-auto-generation/summary.md) — 自动生成规则的设计与 4 步推导流程
- [变更 SSOT：feat-rule-batch-create](../changes/feat-rule-batch-create/summary.md) — 批量新建向导（纯前端）
- [变更 SSOT：feat-dq-rule-list-filters](../changes/feat-dq-rule-list-filters/summary.md) — 规则列表 8 字段筛选
