# V1.5.2 B2 · RULE-01 决策表与应用、AI建议联调 —— 验收证据

> 环境：`backend/`（worktree `.worktrees/v152-b2`，分支 `feat/v152-b2`）；
> 基线 `origin/main` = **`a625768c4a7218edf1218608d3e6e5e6c5c1f316`**；迁移 head **`0233`**（本包不新增 / 不修改迁移）；
> `TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_b2`
> （**专用库**；**绝不碰 5433 `qa_metadata`**）；`TEST_NEO4J_URI=bolt://localhost:7688`；
> 同机 pytest 经 `/tmp/qa_pytest_lock.py` 串行；
> **未连接业务源 / 生产库**；**未部署**；**未 push / 未开 PR / 未合并**；**未代签 G1–G5**。
>
> 角色：管理员 `X-User-Id: rule01-author / rule01-approver / rule01-admin`（stub 默认含 admin）；
> 普通用户 `X-User-Id: rule01-reader / X-User-Roles: user`；
> 开关：业务规则路由无独立开关（始终注册，写面 admin）；C4 候选产生受 `ENABLE_ONTOLOGY_MODELING`（默认关）；
> 本包**不新增开关**。

## 1. 基线证据（改动前，HEAD a625768c）

| 套件 | 命令（隔离环境） | 角色 / 开关 | 输入摘要 | 预期 | 实际 | 退出码 |
|---|---|---|---|---|---|---|
| 既有单元 | `pytest -q -p no:randomly app/tests/unit/test_v15_rule_01_decision_table.py` | 纯函数（无 DB） | 采购 D1–D7 模板 + 决策表引擎 | 29 passed | **29 passed**（17.49s） | 0 |
| 既有集成 | `pytest -q -p no:randomly app/tests/integration/test_v15_rule_01_rule_lifecycle.py` | admin / reader；无新开关 | 真实 PG + 完整 API；C01–C08/C10 | 9 passed | **9 passed**（15.70s） | 0 |

⇒ V1.5.1 原九项（C01–C09）在当前主线证据**仍成立**，本包只做增量。

## 2. TDD RED（先保存实际请求与失败响应；T03 要求）

- **阶段**：实现前（`POST /api/v1/business-rules/from-candidate/{candidateId}` 尚未存在）。
- **输入摘要**：真实 PG 种子 `modeling_run` + `modeling_candidate(candidate_type=RULE, status=PROPOSED, source_refs=表/列坐标, payload.definition=合法决策表)`；
  以管理员 `X-User-Id: rule01-author` 发 `POST /api/v1/business-rules/from-candidate/{candidateId}`。
- **预期（未实现时）**：新端点 404；6 个新增用例失败。
- **实际**：**6 failed**；实际失败响应（摘录）：

```
POST /api/v1/business-rules/from-candidate/{id}
→ HTTP 404
{"detail":"Not Found"}

FAILED test_delta_candidate_review_creates_draft_with_trace
FAILED test_rejection_samples_for_candidate_intake
FAILED test_c04_unapproved_candidate_keeps_previous_behaviour
FAILED test_c05_candidate_approved_version_converges_across_instances
FAILED test_c06_candidate_version_rollback_restores_hit
FAILED test_c09_conflict_candidate_blocks_publish_and_retains_both_rows
6 failed, 1 warning in 12.80s
```

- **命令**：`TEST_NEO4J_URI=bolt://localhost:7688 TEST_DATABASE_URL=…/qa_metadata_test_v152_b2 pytest -q -p no:randomly app/tests/integration/test_v152_rule_01_ai_review.py`
- **退出码**：**1**（RED 符合预期）。
- **既有上游拒绝样例（C4，未改）**：`POST /api/v1/ontology-modeling/candidates/{id}/accept`（candidateType=RULE）
  → **409 `ONT08_EDIT_NOT_DRAFTABLE`**（既有 `test_rule_candidate_is_not_draftable`；C4 交 B2 审阅的拒绝样例，本包未修改 C4 文件）。
- **重试记录**：无重试（RED 一次即符合预期）。

## 3. GREEN（实现后）

### 3.1 新增集成用例（首轮定向跑）

- **命令**：同 §2 的 `app/tests/integration/test_v152_rule_01_ai_review.py`
- **角色 / 开关**：admin `rule01-*`、普通用户 `rule01-reader`（403）；无新开关。
- **输入摘要**：D1–D7 采购样本 + 2026-12-14；合法定义 / 阈值 35 变体 / 冲突变体 / 拒绝样例。
- **预期**：6 passed。
- **实际**：**6 passed, 1 warning in 10.31s**；**退出码 0**。
- 随后补强断言（C06 按 factId 校验命中行 + C09 审计实体类型断言 + 四眼 409 + `RULE_REVIEW_DRAFT_EXISTS`）后再随 §3.2 全量定向回归通过。

### 3.2 定向回归合计（最终代码态）

- **命令**（同机 pytest 串行锁）：

```bash
cd backend
TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_b2' \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v15_rule_01_decision_table.py \
  app/tests/unit/test_feature_flags_two_state.py \
  app/tests/integration/test_v15_rule_01_rule_lifecycle.py \
  app/tests/integration/test_v152_rule_01_ai_review.py \
  app/tests/integration/test_governance_write_route_auth.py \
  app/tests/integration/test_route_auth_guard.py \
  app/tests/integration/test_v15_ont08_modeling.py
```

- **角色 / 开关**：admin / reader；`ENABLE_ONTOLOGY_MODELING` 由建模夹具按用例开关（默认关）。
- **输入摘要**：规则引擎单测 + 既有 C01–C08/C10 + 新增 Δ 6 例 + 治理/路由鉴权守卫 + 开关两态 + ONT-08 既有 16 例回归。
- **预期**：全绿、无 skip / xfail。
- **实际**：**221 passed, 1 warning in 566.81s (0:09:26)**；**退出码 0**；无 skip / 无失败。
- **重试记录**：等待同机 pytest 串行锁后一次通过；无失败重试。

### 3.3 静态检查与迁移

| 检查 | 命令 | 预期 | 实际 | 退出码 |
|---|---|---|---|---|
| ruff（本包文件） | `.venv/bin/python -m ruff check --ignore B008 <本包文件>` | 0 错 | **All checks passed!** | 0 |
| 行尾 / 空白 | `git diff --check` | 0 错 | 通过 | 0 |
| 迁移单头 | `.venv/bin/python -m alembic heads` | `0233 (head)` | **`0233 (head)`**（唯一） | 0 |
| 新增迁移 | — | **无** | **无新增 / 无修改** | — |

> `B008`（`Depends()` 参数默认值）为仓内 FastAPI 既有惯例（同 V1.5.1 归档说明），CI 无 ruff 门禁；其余规则本包清零。

## 4. T04 · 执行前 / 拒绝时 / 恢复后可核查记录（新增集成用例）

| 阶段 | 场景 | 输入 / 操作 | 预期 | 实际（断言） |
|---|---|---|---|---|
| 执行前 | v1 已发布，阈值 = 0（原模板） | D1–D7；`evaluate` | A 逾期 2 行 60 件；D1/D6 `OVERDUE`；D2 `DUE_TODAY`；D3 `SETTLED`；D4 `MISSING_DATE`；D7 `CLOSED_EXCLUDED` | ✅ C05 热实例逐条命中；C04 发票先 `/approved` 仅 `@1` |
| 未获准 | v2 候选（阈值 35）转审阅 ⇒ DRAFT；审批后仍 APPROVED | `from-candidate` → `approve`；`evaluate` 默认 | 仍是 v1 结论；`/approved` 仅 `@1`；`evaluate` 不返回空命中当成功 | ✅ `test_c04_unapproved_candidate_keeps_previous_behaviour` |
| 拒绝时 | 同优先级相反结论（`overdue` vs `overdue-alt`） | 候选转审阅 → 审批 → 发布 | 发布 422 `PRIORITY_CONFLICT`，`rowIds={overdue,overdue-alt}`；状态停在 APPROVED；无 PUBLISHED；数据集行数不变；outbox entity_type ⊆ `{business_rule_set}` | ✅ `test_c09_conflict_candidate_blocks_publish_and_retains_both_rows` |
| 切换后 | 下线 v1 → 发布 v2（阈值 35） | 两实例热/冷；真实 `pg_notify` LISTEN；`reloadCode` | 通知 version=2；两实例同 `resolve` 版本 2；D1/D6 `NO_MATCH` 一致；旧版 `getVersion(1)` 为 `None`；API 默认求值 version=2 | ✅ `test_c05_candidate_approved_version_converges_across_instances`；`replica-check.csv` RC-01..RC-11 |
| 恢复后 | `rollback` 回 v1 | 两实例热/冷 `reloadCode`；API 求值 | 版本回到 1；D1 命中行 `overdue`（结论 `OVERDUE`）与回退前一致；v2 缓存查不到；审计含 `DRAFT/APPROVED/PUBLISHED/ARCHIVED/ROLLBACK`；数据集行数不变 | ✅ `test_c06_candidate_version_rollback_restores_hit`；`replica-check.csv` RC-12/RC-13 |
| 外部写 | 全链路 | 规则 / 候选 / 试算留痕 | 业务表（`ai_application_dataset_row` 行数）不变；无外部动作（规则只判定不执行）；outbox 仅 `business_rule_set` | ✅ C04/C06/C09 断言 + 既有 C08 |

## 5. T05 · 完整走查（隔离环境，经 business_rules / 关联接口；无独立规则前端页）

> 本仓**无独立业务规则维护前端页**（`frontend/src` 仅设计器第 6 步选择已发布规则，无规则 CRUD 页）⇒
> 按任务书「无界面任务交命令、原始摘要和退出码」交接口走查；**业务自助审阅 UI 需求登记待业务确认**（未擅自新增前端）。

真实 HTTP 链路（ASGI 客户端 + 真实 PG；输入 D1–D7，固定日 2026-12-14；管理员 `rule01-author/approver/admin`）：

| 步 | 请求 | 实际（摘要） | 用例 |
|---|---|---|---|
| 1 | `POST /api/v1/business-rules/from-candidate/{candidateId}`（admin） | **201**；`draftRef=rule:PROCUREMENT_LINE_JUDGEMENT@1`；`rule.status=DRAFT`、`version=1` | Δ |
| 2 | 同请求（普通用户） | **403** | Δ |
| 3 | `GET /api/v1/business-rules/PROCUREMENT_LINE_JUDGEMENT/review` | 普通用户 **403**；admin **200**，`reviewLink.candidateId/sourceRefs/inputVersion` 可查，`hitReasons` 含 6 行原因 | Δ |
| 4 | `GET /api/v1/business-rules/approved` | 普通用户 **403**；发布前 admin **200 []**；发布后含 `@1` | Δ / C04 |
| 5 | `POST /{code}/approve`（创建人） | **409**（四眼拒绝） | Δ |
| 6 | `POST /{code}/approve`（另一 admin）→ `publish` | **200** → **200**；`status=PUBLISHED` | C04/C05 |
| 7 | `POST /{code}/evaluate`（默认，D1–D7） | **200**；A 2 行 60 件，命中原因与来源可查 | C04/C05 |
| 8 | 阈值 35 候选 → 审阅 → 审批 → **未下线前** `evaluate` | **200** 仍是 v1 结论（未获准不影响执行） | C04 |
| 9 | `POST /{code}/retire` → `publish` v2 | **200** → **200**；`version=2`；`evaluate` 逾期 0 行 | C05 |
| 10 | `POST /{code}/rollback` | **200**；`version=1`；`evaluate == 回退前` | C06 |
| 11 | 冲突候选 → 审阅 → 审批 → `publish` | 审批 **200**；发布 **422** `PRIORITY_CONFLICT`（`rowIds` 两侧） | C09 |
| 12 | 设计器选取已发布规则 | **未在本包代签**（属 A4 APP-01；本包交付 `a4-stable-version.json`，设计器目录/校验要求 PUBLISHED 已在前置归档证据） | 待 A4 联调 |

- **退出码**：合并在 §3.2 定向回归（0）。
- **原始摘要**：见 §3.2 输出与 `deliverables/replica-check.csv`。
- **待验**：浏览器走查（菜单 / 直接链接 / 刷新 / 窄屏 / 键盘）——本包无规则页面；若业务需要自助审阅 UI，需另立入口需求并在隔离部署环境补浏览器证据。

## 6. 验收矩阵逐条举证（任务书 §4 C01–C09）

| 编号 | 处置 | 结论 | 证据（快照 / 测试节点 / 断言） |
|---|---|---|---|
| **RULE-01.C01** | 复 | ✅ **通过**（复用 + Δ 回归） | 既有：`test_c01_unauthorized_field_and_script_rejected_on_create_and_edit`（集成）+ 5 条单测（建/编辑均拒、脚本特征、未知运算符、类型不符）。Δ：`test_rejection_samples_for_candidate_intake` 断言候选定义无权字段 ⇒ 422 `RULE_REVIEW_DEFINITION_INVALID` 且 `issues` 含 `FIELD_NOT_AUTHORIZED`；单测 `test_candidate_definition_with_script_is_rejected_by_parse_table` 断言脚本键 ⇒ `SCRIPT_EXPRESSION_REJECTED`。 |
| **RULE-01.C02** | 复 | ✅ **通过**（复用） | 既有：`test_c02_four_categories_and_hit_reconciliation`（集成）+ 单测 4 条；A/H甲/A+B = 60/30/140 逐档相等；`rule-review.json.samples.hitReasons` 列 D1–D7 结论/命中行/解释/来源（D2 `DUE_TODAY` 不逾期，D7 排除，D4 `MISSING_DATE` 单列）。 |
| **RULE-01.C03** | 复 | ✅ **通过**（复用 + Δ 回归） | 既有：`test_c03_same_priority_conflict_blocks_publish`（集成，422 + `rowIds`）+ 单测 4 条。Δ：`test_c09_conflict_candidate_blocks_publish_and_retains_both_rows` —— 冲突定义由 RULE 候选带入时仍 `PRIORITY_CONFLICT` 阻止发布。 |
| **RULE-01.C04** | 联 | ✅ **通过（独立链路）** / ⚠️ 跨包联合待回执 | Δ：`test_c04_unapproved_candidate_keeps_previous_behaviour` —— 未获准候选不改变执行（DRAFT/APPROVED 期间 `evaluate == before`）；获准后 `trial(compareVersion)` 展示 `changedCount≥1` 与 `traces.source` 以 `procurement.caliber` 开头；数据集行数不变、只多 1 版本 + 1 条试算留痕。交付：`rule-review.json`（协议 + 样例）、`replica-check.csv`、`c4-rule-review-sample.json`（C4）、`a4-stable-version.json`（A4）；接收回执待联（协作方暂未就绪，不伪造）。 |
| **RULE-01.C05** | 验 | ✅ **通过（隔离两实例）** / ⚠️ 多副本容器级待部署 | 既有：`test_c05_two_instances_converge_and_stale_version_not_reused`（真实 `LISTEN` + 两 registry）。Δ：`test_c05_candidate_approved_version_converges_across_instances` —— 候选审批发布 v2 后两实例 `resolve` 同版 2、D1/D6 `NO_MATCH` 一致、旧版缓存 `getVersion(1)=None`；`replica-check.csv` RC-01..RC-11。多副本端到端属部署批次。 |
| **RULE-01.C06** | 联 | ✅ **通过（独立链路）** / ⚠️ 跨包联合待回执 | 既有：`test_c06_rollback_restores_original_conclusions` / C08。Δ：`test_c06_candidate_version_rollback_restores_hit` —— 候选来源 v2 回退 v1 后，两实例表与 API 结果均恢复 D1 `OVERDUE` 命中 `overdue`；`after == before`；`getVersion(2)=None`；审计 transition 齐全；数据集行数不变；`replica-check.csv` RC-12/RC-13。 |
| **RULE-01.C07** | 复 | ✅ **通过**（复用 + Δ 回归） | 既有：`test_c07_permission_denied_does_not_expand_authority`（非 admin 写面 403、版本不存在 404 不返回空命中）。Δ：`test_delta_...`（普通用户转审阅 403、审阅读面 403、`/approved` 403）；`test_rejection_samples...`（未知候选 404、类型不符 422、INVALID/已处置 409、无来源 422、缺定义 422、非法定义 422、编码不一致 422、同 code 未发布草稿 409）；路由门禁守卫 `test_governance_write_route_auth.py` 登记新写/审阅读面 admin。 |
| **RULE-01.C08** | 复 | ✅ **通过**（复用 + Δ 回归） | 既有：`test_c08_retire_rollback_audit_and_cache_invalidation`（回退 + transition 序列 + 无业务副作用）。Δ：C06 用例断言两实例失效缓存 + 审计序列 + 零业务写入；C09 断言 outbox 实体类型仅 `business_rule_set`；`rollback.md` 给出停用 / 恢复 / 缓存失效 / 复验步骤。 |
| **RULE-01.C09** | 复 | ✅ **通过**（复用 + Δ 回归） | 既有：C03/C09（同级相反结论阻止发布、`rowIds` 双留、外部调用为零自查）。Δ：C09 用例断言候选带入冲突 ⇒ 发布 422、`rowIds={overdue,overdue-alt}` 两侧保留、状态停 APPROVED（无 PUBLISHED）、数据集行数不变、outbox 仅 `business_rule_set`、`/approved` 不含该 code；冲突样例见 `rule-review.json` / `c4-rule-review-sample.json`。 |

**本轮增量退出条件**：**通过（独立链路）** ——
「AI 候选可追到人工审阅」= `from-candidate` 同一事务写 `note` 溯源 JSON + 候选 `ACCEPTED/draft_ref` + 事件；
「未获准不影响执行」= C04 断言 DRAFT/APPROVED 期间求值仍旧版 / 无版 404；
「获准版本在两实例命中一致」= C05 两 registry 同版同结论 + `replica-check.csv`。
**⚠️「回收 C4 真实候选后再验双向链路」= 待联**：C4 归档 `modeling-trace.json` 显示真实运行 runId=1 有 2 条 RULE 候选（id 22 `rule:RULE-PO-HEADER-ITEM-001`、id 23 `rule:RULE-SUP-PO-002`），但尚未交付含 `payload.definition` 的可消费候选 payload；复跑条件见 §9。

## 7. 交接物（含主控 APP-02 增补版两件交付物）

| 接收方 | 路径 | 内容 / 口径 |
|---|---|---|
| **C4（ONT-08）** | `Harness/changes/2026-12-27-v152-rule-01/deliverables/c4-rule-review-sample.json` | **脱敏样例**：候选来源（sourceRefs 坐标 + 输入版本字段）、规则版本（code/version/status/digest/追踪字段）、条件（逐行 whenAll/whenAny/priority）、动作（只判定不执行 / 结论映射）、冲突（候选 conflicts + 同优先级冲突样例与预期 422）、拒绝原因（全部 HTTP/错误码/场景 + RED 404 样例）；真实候选消费状态 `pending` + 复跑条件 |
| **A4（APP-01）** | `Harness/changes/2026-12-27-v152-rule-01/deliverables/a4-stable-version.json` | **稳定版号**：`PROCUREMENT_LINE_JUDGEMENT@1`，定义 digest `d51192c962ff0bf04548f29f9983c2a2caf6fb35cdee786eb5d635261cedd2ef`，要求 `status=PUBLISHED`；选择来源 `GET /api/v1/business-rules/approved`；拒绝口径（未发布 / 退役 / 冲突未决） |
| A4 / A5 / C4 | `Harness/changes/2026-12-27-v152-rule-01/deliverables/rule-review.json` | 协议 `v152-rule01/1.0`：端点、角色、状态机、拒绝码、合法定义/冲突样例、D1–D7 命中原因、对账 60/30/140 |
| A4 / A5 / C4 | `Harness/changes/2026-12-27-v152-rule-01/deliverables/replica-check.csv` | 两实例（热/冷）一致性核对表 13 行（RC-01..RC-13）：同版/未就绪/切换/失效缓存/回退命中，含预期 vs 实际与用例节点 |

**接收回执**：协作方（A4/A5/C4）暂未就绪/未回复 ⇒ 实机联调与回执保留 **待联**；C4 真实候选回收后按 §9 复跑并回填。

## 8. 测试结果汇总

| 套件 | 命令 | 退出码 | 结果 |
|---|---|---|---|
| 基线单元 | §1 | 0 | 29 passed（17.49s） |
| 基线集成 | §1 | 0 | 9 passed（15.70s） |
| TDD RED | §2 | **1** | 6 failed（预期） |
| 新增集成（首轮定向） | §3.1 | 0 | 6 passed（10.31s） |
| **定向回归合计（最终态）** | §3.2 | **0** | **221 passed（566.81s）**，无 skip / 无失败 |
| ruff（本包文件） | §3.3 | 0 | All checks passed! |
| `git diff --check` | §3.3 | 0 | 通过 |
| `alembic heads` | §3.3 | 0 | `0233 (head)` 单头 |

**未跑 / 跳过 / 依赖不齐（单列）**：

| 项 | 原因 | 复跑条件 |
|---|---|---|
| 全量 `unit` / `integration` 套件 | `Harness/rules/测试规范.md` 禁止本地全量当门禁 | CI 分片执行 |
| **C4 真实候选回收后的双向链路** | C4 真实运行候选 payload 未交付（仅 trace 中 id 22/23 目标键） | C4 交付含 `payload.definition` 的真实候选（或同库快照）后：`POST /from-candidate/{id}` → 201 → `GET /{code}/review` 核对 `reviewLink.sourceRefs/inputVersion` → C4 侧回执 `ACCEPTED + draft_ref`；若真实候选缺 `definition` 则记录 422 `RULE_REVIEW_DEFINITION_MISSING` 并交 C4 补契约 |
| **A4 设计器选取 / 带规则发布联调** | 属 A4 APP-01 第三批；环境无部署 | A4 接收 `a4-stable-version.json` 后按其 T03/T05 在隔离环境选择 `PROCUREMENT_LINE_JUDGEMENT@1`（PUBLISHED）并回执 |
| **A5 融合评测 01 模式** | 属 A5 第三批 | A5 消费 `rule-review.json` 的生效规则 + 命中原因，回执保留待联 |
| **多副本容器级一致性** | 需部署环境；本包以两 registry + 真实 `pg_notify` LISTEN 覆盖 | 部署批次 |
| **浏览器走查（规则维护页）** | 无独立前端规则页；业务自助 UI 需求未确认 | 若业务确认需要，另立最小审阅表单需求并在隔离部署环境补浏览器证据 |
| **生产迁移 / 生产数据 / 生产权限** | 本批不放行生产 | 发布负责人安排独立恢复库 |
| G1–G5 签署 | **本包不代签** | 主控 / 业务负责人 |

## 9. 真实阻塞与复跑条件

| # | 阻塞 / 待联 | 责任人 | 缺件 | 复跑条件 |
|---|---|---|---|---|
| 1 | **C4 真实候选双向链路** | C4（ONT-08） | 含 `payload.definition` 的真实 RULE 候选（runId=1 的 id 22/23 仅有目标键） | C4 交付（或同库快照）后按 §8 复跑：`POST /business-rules/from-candidate/{id}` → `GET /{code}/review` → 「`/approved`」→ C4 `GET /candidates/{id}` 回执 |
| 2 | **A4 稳定版号消费回执** | A4（APP-01） | A4 在设计器选取 `PROCUREMENT_LINE_JUDGEMENT@1` 的实机回执 | 隔离环境有 PUBLISHED 规则后按 `a4-stable-version.json` 复跑 |
| 3 | **A5 规则依据消费** | A5（INT-03） | 正式评分样本 / 批准名册 | A5 第三批 |
| 4 | **业务自助审阅 UI** | 产品 / 业务负责人 | 需求确认（当前入口=admin REST） | 确认需要后另立前端最小表单（不擅自新增） |
| 5 | **CI 基线重算** | B5（INT-08） | 新增 1 个 integration 文件 + 节点变化 | 本批合并后统一重算（见 `tasks.md §4`） |
| 6 | **生产 / 多副本** | 发布负责人 | 部署环境 | 发布批次；本包不代签 |

## 10. 测试跳过单列

- **无 skip / xfail 用例**（pytest 输出无 skip 计数）。
- 真实浏览器 / 真实模型（C4 侧） / 生产项不在本包定向套件内 ⇒ 已在上表单列「待验 / 待联」，不降低门槛。
