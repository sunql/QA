# V1.5.2 R13 · 验收证据（verification）

- **包**：R13 · RULE 候选转业务规则草稿
- **日期**：2026-12-27
- **基线 / 分支 / worktree**：`origin/main = fe2fe77e0ed325085945ef8c921f41dd30149e36` / `feat/v152-r13` / `.worktrees/v152-r13`
- **迁移头**：`0233`（不新增 / 不修改迁移）
- **隔离环境**：
  - PostgreSQL：`qa-pg-a1` @ `localhost:5434`，专用空库 **`qa_metadata_test_v152_r13`**（**未触碰 5433 `qa_metadata` 生产库**）
  - Neo4j：`bolt://localhost:7688`（`qa-neo4j-test`）
  - Milvus：`http://localhost:19530`，`MILVUS_TEST_DB_NAME=qa_v152_r13`；`WIKI_VECTOR_SYNC_ENABLED=0`
  - 真实模型：本地 oMLX `http://127.0.0.1:8888/v1` 可达但无凭据（无 key 返回 **HTTP 401**）⇒ 未重跑真实模型
  - 角色：管理员 `X-User-Id: ont08-admin`（种子用户 ⇒ admin + dbUserId）；普通用户 `ont08-reader / X-User-Roles: user`
  - 开关：`ENABLE_ONTOLOGY_MODELING=true`、`ENABLE_KNOWLEDGE_DRAFT=true`（测试内 monkeypatch，默认关）；业务规则路由始终注册、写面 admin
  - ptest 串行：`python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest …`（同机多条线共享锁；等锁不跳过）
- **状态**：本地分支提交；**未 push / 未开 PR / 未合并 / 未部署 / 未动生产**；未代签 G1–G5 / 未代签正式审批。

## 1. 基线（改动前，HEAD fe2fe77e）

```bash
git rev-parse HEAD                       # fe2fe77e0ed325085945ef8c921f41dd30149e36
cd backend && .venv/bin/python -m alembic heads   # 0233 (head)
```

| 套件 | 命令 | 退出码 | 结果 |
|---|---|---|---|
| 后端既有集成（起始） | `TEST_DATABASE_URL=…/qa_metadata_test_v152_r13 pytest -q -p no:randomly app/tests/integration/test_v152_rule_01_ai_review.py app/tests/integration/test_v152_ont08_modeling.py` | **0** | **18 passed**（26.26s） |
| 前端既有建模 | `npx vitest run src/tests/ontologyModeling.test.tsx src/tests/ontologyModelingActions.test.tsx src/tests/ontologyModelingLabels.test.tsx` | **0** | **61 passed**（3 files，4.53s） |

**基线断点（复现）**：
- `modeling_review.py:449-459`：RULE ⇒ `409 ONT08_EDIT_NOT_DRAFTABLE` + 过期文案「B2 审阅契约尚未合入」+ `details.pendingPackage=RULE-01`；
- `frontend/src` 无 `business-rules/from-candidate` 调用；RULE 行内接受/修改置灰且提示过期；
- 真实模型 v3 基线（只读 `qa_metadata_test_v152_c4_baseline`，runId=1）：候选 id 22/23 的 `payload.definition` 是自然语言字符串 ⇒ 转草稿必然 422 `RULE_REVIEW_DEFINITION_INVALID`；`modeling-trace.json` 只留 5 字段需只读库补证（未改基线库）。

## 2. 后端测试（改动后）

> 命令统一使用隔离环境变量：
> `APP_ENV=test TEST_NEO4J_URI='bolt://localhost:7688' TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_r13' MILVUS_TEST_DB_NAME=qa_v152_r13 MILVUS_URI=http://localhost:19530 WIKI_VECTOR_SYNC_ENABLED=0 python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly <files>`

### 2.1 新增集成用例（真实 PG + 完整 API 链路）

文件：`backend/app/tests/integration/test_v152_r13_rule_candidate.py`（**6 例**）

| 测试节点 | 断言（预期 vs 实际） |
|---|---|
| `test_rule_candidate_definition_roundtrips_and_converts_to_draft` | 假模型返回合法 RULE 候选 → `run.promptVersion == ont08-modeling-v4`；`GET /candidates[/{id}]` `payload.definition` 对象逐字段相等（保存/序列化无丢失）；`reader` 调专用动作 **403**；`admin` **201** `draftRef=rule:R13_DEMO_RULE@1`、`protocolVersion=v152-rule01/1.0`、`rule.status=DRAFT`、`version=1`；刷新候选 `ACCEPTED + draftRef`、事件 `PROPOSED→ACCEPTED`；`GET /business-rules/{code}` 有 DRAFT；`/review` `reviewLink.candidateId/sourceRefs/inputVersion.runId` 对应、`approvedBy/publishedBy=null`；`/approved == []`；`evaluate` **404**（未发布不可执行）；`OntologyClass/Relation/SemanticRelease/KnowledgeDraftChange` 计数不变、`BusinessRuleSet=1`。 |
| `test_rule_candidate_invalid_definitions_create_no_draft` | 同一次运行 4 条 RULE 候选：缺 `definition` ⇒ 422 `RULE_REVIEW_DEFINITION_MISSING`；非法运算符 `matches_regex` ⇒ 422 `RULE_REVIEW_DEFINITION_INVALID` + `issues` 含 `OPERATOR_NOT_ALLOWED`；`domain=generic` 用采购字段 `openQty` ⇒ 422 `RULE_REVIEW_DEFINITION_INVALID` + `FIELD_NOT_AUTHORIZED`；自然语言 definition（真实 v3 形态）⇒ 422 `RULE_REVIEW_DEFINITION_INVALID`；全部无内部信息泄漏；`BusinessRuleSet=0`、`KnowledgeDraftChange=0`；候选保持 `PROPOSED`、`draft_ref=null`。 |
| `test_rule_and_class_candidates_share_run_but_use_separate_paths` | 同一运行输出 OBJECT + RULE 候选：OBJECT 接受 ⇒ 200 `draftRef=ont08-{id}`，`GET /knowledge-drafts/{ref}` 回读 `CLASS/CREATE` `className=PurOrder`；RULE 走专用动作 ⇒ 201 `rule:R13_CONTRAST@1`、`GET /business-rules/R13_CONTRAST` 为 DRAFT；两路径各 1 份草稿、互不干扰；生效本体 / 发布计数不变。 |
| `test_ordinary_accept_rejects_rule_with_current_hint` | `POST /ontology-modeling/candidates/{id}/accept`（RULE）⇒ **409** `ONT08_EDIT_NOT_DRAFTABLE`、`details.candidateType=RULE`、`details.dedicatedAction=POST /api/v1/business-rules/from-candidate/{candidateId}`；响应不含「尚未合入」/`pendingPackage`，含「转业务规则草稿」；`modify` 同样 409；`KnowledgeDraftChange=0`、`BusinessRuleSet=0`、候选仍 PROPOSED；`reader` 调专用动作 403；随后 `admin` 专用动作 201 `rule:R13_ORDINARY_ACCEPT@1`。 |
| `test_rule_conversion_error_contract_for_expired_rejected_missing` | 不存在 ⇒ 404 `RULE_REVIEW_CANDIDATE_NOT_FOUND`；已驳回（HTTP reject）⇒ 409 `RULE_REVIEW_CANDIDATE_NOT_PENDING` + `details.status=REJECTED`、`draftRef=null`；已作废（HTTP void）⇒ 409 NOT_PENDING + `status=VOID`；来源文档过期（`DocumentCatalog.status=EXPIRED`）⇒ 建模列表不可见 + 专用动作 404 `RULE_REVIEW_CANDIDATE_NOT_FOUND` 且响应不含文档 id；全部无堆栈/SQL/路径；`BusinessRuleSet=0`。 |
| `test_rule_conversion_retry_and_concurrency_keep_single_mapping` | 首次 201；重复/超时重试同候选 ⇒ 409 `RULE_REVIEW_CANDIDATE_NOT_PENDING` + `details.draftRef=rule:R13_IDEMPOTENT@1`；同候选并发 2 请求（`asyncio.gather`）⇒ `[201, 409]`（409 NOT_PENDING）、唯一 DRAFT、`ACCEPTED` 事件=1；不同候选撞同 ruleCode 并发 ⇒ `[201, 409]`（409 `RULE_REVIEW_DRAFT_EXISTS`）、唯一 DRAFT、一 ACCEPTED 一 PROPOSED；非 RULE（OBJECT）转换 ⇒ 422 `RULE_REVIEW_CANDIDATE_NOT_RULE`、零写入、候选无 `draftRef`；`BusinessRuleSet=3`。 |

### 2.2 既有回归与静态检查

| 套件 | 结果 |
|---|---|
| `unit/test_v15_ont08_modeling.py`（19→**20 例**，含新增 `test_prompt_enumerates_rule_definition_contract_from_rule_model_ssot`、v4 版本断言） | 见 §2.3 定向回归（通过） |
| `unit/test_v15_rule_01_decision_table.py`（36 例） | 见 §2.3（通过） |
| `integration/test_v152_rule_01_ai_review.py`（6 例） | 见 §2.3（通过） |
| `integration/test_v152_ont08_modeling.py`（12 例；RULE 409 断言更新为「旧提示已替换」） | 见 §2.3（通过） |
| `integration/test_v15_ont08_modeling.py`（既有 17 例） | 见 §2.3（通过） |
| `integration/test_governance_write_route_auth.py`（路由门禁守卫；无新增路由） | 见 §2.3 |
| ruff（本包改动文件） | 0 错（`rule_review.py` / `test_v152_r13_rule_candidate.py` 均 All checks passed；其余提示为本包未改的既有项） |
| `git diff --check` | 0（退出码 0） |

### 2.3 定向回归最终结果

```
**首次定向回归（7 文件，修复前）**

```bash
# 命令（隔离环境变量略，见上方；pytest 经同机串行锁）
python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v15_ont08_modeling.py \
  app/tests/unit/test_v15_rule_01_decision_table.py \
  app/tests/integration/test_v152_r13_rule_candidate.py \
  app/tests/integration/test_v152_rule_01_ai_review.py \
  app/tests/integration/test_v152_ont08_modeling.py \
  app/tests/integration/test_v15_ont08_modeling.py \
  app/tests/integration/test_governance_write_route_auth.py
```

- 结果：**1 failed, 215 passed, 1 warning in 326.85s**；**退出码 1**
- 失败节点：`test_v152_r13_rule_candidate.py::test_rule_conversion_retry_and_concurrency_keep_single_mapping`
- 实际失败：不同候选同 `ruleCode` 并发 ⇒ `[201, 201]`（两请求都先 `openDraft` 未命中，一个提交 version=1 后另一个 `nextVersion` 见 1 ⇒ 算成 version=2 并插入成功）⇒ **同一 code 两个在途草稿**（暴露真实并发缺陷）
- 修复：`rule_catalog_service.BusinessRuleService.lockCode()`（`pg_advisory_xact_lock(hashtext('business_rule_set:{code}'))`）在 `stageDraft` 与 `submitCandidate` 的「检查在途草稿 + 算 nextVersion + 插入」前取同一把事务级锁（可重入、随事务结束释放）；保留唯一约束 + `IntegrityError` → 409 `RULE_REVIEW_DRAFT_EXISTS` 兜底

**修复后重跑（受影响文件）**

```bash
python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v152_r13_rule_candidate.py \
  app/tests/integration/test_v152_rule_01_ai_review.py \
  app/tests/integration/test_v15_rule_01_rule_lifecycle.py
```

- 结果：**21 passed, 1 warning in 34.03s**；**退出码 0**（6 新增 + 6 rule_01 + 9 rule lifecycle）
- 并发用例修复后稳定返回 `[201, 409 RULE_REVIEW_DRAFT_EXISTS]`；同一 code 仅 1 个在途 DRAFT、1 条 ACCEPTED 事件。
```

> 说明：`首次定向回归中其余 215 项全部通过（含 unit 55 / 新文件其余 5 / rule_01 6 / ONT-08 26 / 治理路由守卫 120+ 等）；修复只涉及 `rule_catalog_service.stageDraft` / `rule_review.submitCandidate` 的锁与 `rule_catalog_service` 导入，受影响的规则生命周期与 rule_01 套件在修复后重跑（见上）；其余文件不经过规则草稿创建。`test_v15_rule_01_rule_lifecycle.py` 在修复后同批重跑确认既有 createDraft 行为不变。`

## 3. 前端测试（改动后）

| 检查 | 命令 | 退出码 | 结果 |
|---|---|---|---|
| 类型检查 | `npx tsc -b` | **0** | 通过 |
| 建模相关 4 套件 | `npx vitest run src/tests/ontologyModelingRule.test.tsx src/tests/ontologyModeling.test.tsx src/tests/ontologyModelingActions.test.tsx src/tests/ontologyModelingLabels.test.tsx` | **0** | **74 passed**（4 files；其中新文件 13 例） |
| 全量覆盖率 | `npx vitest run --coverage` | `0` | `**369 passed（3705 tests）**；All files: Stmts 89.18% / Branch 82.66% / **Funcs 82.67%** / Lines 89.18%（functions ≥80%）；摘要无 Errors 行` |
| 生产构建 | `npm run build` | **0** | `tsc -b && vite build` 通过（11.23s；仅既有 chunk>500kB 提示） |

**前端新增用例（`frontend/src/tests/ontologyModelingRule.test.tsx`，13 例）**：
- 直接 import 真实现 `frontend/src/api/businessRules.ts`（只 mock `api/client`）：`POST /business-rules/from-candidate/16`、body `{}`、`silentErrors:true`、201 契约映射 `draftRef/rule.status`；
- 纯判定：`inspectRuleDefinition`（对象/JSON 字符串/缺失/非法）、`ruleConvertBlock`（类型/状态/来源/定义缺失/定义非法）、`parseRuleDraftRef`、`ruleStatusLabel`（未知回退原值）、`errorHintFor` 覆盖全部 `RULE_REVIEW_*` 错误码；
- 详情「转业务规则草稿」：行内接受/修改仍禁用 + 提示更新；弹窗一句话说明「只生成规则草稿，生效版不变；不会自动审批或发布」；确认走专用端点；成功提示映射「规则 R13_DEMO 第 1 版（草稿）」+ `rule:R13_DEMO@1` + 候选 #16；无 publish / accept / modify 调用；
- 转换后刷新：候选显示「已接受」+ `rule:R13_DEMO@1` 引用旁注「规则 R13_DEMO 第 1 版（草稿）」，不出现本体草稿管理链接；
- 缺定义/非法定义：转草稿按钮禁用 + 原因 + 「重新发起建模」打开建模弹窗并预填范围（`T_PO` / `DOC-1`）；已驳回 / 无来源同样禁用并说明；
- 失败保留弹窗与备注输入（非 RULE 接受失败保留备注）；错误回显原码 + 中文「怎么办」；
- 忙态（确认按钮 loading）且可「取消」；切换候选后旧请求的迟到响应被丢弃（不关新弹窗、不显示旧成功回执）；
- `ontologyModeling` 双语键集对等且无空值（zh-CN / en-US）。

**覆盖率说明**：`首次全量覆盖跑（本机高负载时）出现 1 例既有 `OntologyPage.test.tsx > 指标标签页新增指标调用 createMetric` 15s 超时（exit 1）；单跑该文件 **40 passed / exit 0** 确认是负载抖动（与本次改动无关、未改该测试）；随后标准命令重跑 `npx vitest run --coverage` → **exit 0 / 369 passed (3705 tests) / Funcs 82.67% / 无 Errors 行**（`/tmp/v152_r13_frontend_coverage2.log`）。既有 flaky `ProcurementPendingDeliveryPage.test.tsx` 在本次覆盖跑中 **5 passed**（未改它）。`

## 4. T01–T08 预期 vs 实际

| 任务 | 预期 | 实际 / 证据 |
|---|---|---|
| T01 基线 | SHA/环境/输入/现状/前置/第一处不符 | `baseline.md`；HEAD `fe2fe77e`；18+61 基线通过；第一处不符 = 过期 409 + 无前端专用动作 + v3 提示缺定义契约 |
| T02 复现分流 | 真实 candidateId/来源/定义结构/旧请求；普通类原样 | 只读基线库候选 22/23（sourceRefs 表/列/文档；definition=自然语言）；旧请求 409 `pendingPackage=RULE-01`；对照用例 `test_rule_and_class_candidates_share_run_but_use_separate_paths`；真实模型 v4 重跑待凭据 |
| T03 校验定义 | 合法回读；缺定义/非法运算/跨域不生成草稿；修改或重生成入口 | 回读相等；4 类反例 422 + 0 草稿；`PROMPT_VERSION=v4` SSOT 契约；前端禁用 + 「重新发起建模」预填入口；✅ 隔离 |
| T04 专用动作 | 详情点「转业务规则草稿」→ 201 映射版本/状态/链接；刷新定位候选+DRAFT；零本体/自动审批/发布 | 前端 13 例 + 后端集成 201/ACCEPTED/DRAFT/review/approved=[]/evaluate 404/计数不变；✅ 隔离；浏览器待验 |
| T05 修正旧提示 | 普通接受仍拒 RULE；替换过期提示；双语/忙态/失败保留/迟到响应；403/过期/驳回/不存在无泄漏 | 409 新提示 + `dedicatedAction`、无 `pendingPackage`；双语文案 + 13 例前端；错误契约 404/409/422 无堆栈；✅ 隔离 |
| T06 幂等 | 至多一个有效映射；明确冲突/已有 draftRef；刷新无重复；非 RULE 零写入 | 并发同候选 `[201,409 NOT_PENDING]` + draftRef；同 code `[201,409 DRAFT_EXISTS]`（IntegrityError 不再 500）；1 DRAFT + 1 ACCEPTED 事件；OBJECT 422 零写入；✅ 隔离 |
| T07 移交版本 | 独立授权人审阅/批准/发布；交 A5 approved-rules.json；草稿不可执行 | 无业务授权/无独立审批人 ⇒ `approved-rules.json` `rules=[]` + `pending` 待办（不代签）；`rule-contract.json` 明确草稿不可执行、合法输入/预期差异口径与待办；⚠️ 待验（正式版） |
| T08 回退移交 | 关闭动作/回退前端；草稿原生命周期；保留映射审计 | `rollback.md`（前端回退清单、服务最小回退、B2 生命周期处置、候选/规则/事件/outbox 审计保留、无迁移）；✅ 文档+隔离可逆；未在生产执行 |

## 5. 验收矩阵 C01–C09（逐条）

| 编号 | 结论 | 证据 / 断言 |
|---|---|---|
| **R13.C01** 基线 | ✅ 通过（隔离） | `baseline.md`：实际 SHA `fe2fe77e`、环境、复用（B2 `v152-rule01/1.0` / ONT-08 / C1）、差异清单、第一处不符；基线测试 18+61 passed；开放 PR 仅 #333（不属本包） |
| **R13.C02** 复现分流 | ✅ 通过（隔离 API + 既有真跑只读取证；真实模型 v4 待凭据） | 真实 candidateId 22/23、来源坐标、definition 自然语言；旧请求 409 过期提示；CLASS 路径原样（`test_rule_and_class_candidates_share_run_but_use_separate_paths`、既有 `test_v15_ont08_modeling.py`）；`baseline.md` 表格 |
| **R13.C03** 校验定义 | ✅ 通过（隔离） | 合法定义回读（JSONB 逐字段相等）；缺定义 422 `RULE_REVIEW_DEFINITION_MISSING`；非法运算符 422 `...DEFINITION_INVALID`（`OPERATOR_NOT_ALLOWED`）；跨域字段 422（`FIELD_NOT_AUTHORIZED`）；自然语言伪定义 422；零草稿；候选 PROPOSED；提示 v4 与 `rule_model` 同源（unit 单测）；前端禁用 + 重新生成入口 |
| **R13.C04** 接入专用动作 | ✅ 通过（隔离；真实浏览器待验） | 前端详情专用按钮 → 弹窗 → `POST /business-rules/from-candidate/{id}`（201 `RuleCandidateReviewRead`）→ 版本/状态/draftRef/候选号映射 + 刷新；后端 201 → 候选 ACCEPTED + DRAFT + review 溯源；无本体写入（Class/Relation/SemanticRelease/KnowledgeDraftChange 计数不变）、无自动审批（`approvedBy=null`、`/approved=[]`）、无发布（`evaluate 404`） |
| **R13.C05** 修正旧提示 | ✅ 通过（隔离；真实浏览器待验） | 普通接受/修改仍 409 `ONT08_EDIT_NOT_DRAFTABLE` 零写入、无「尚未合入」/`pendingPackage`、引导专用动作；普通用户 403；不存在 404 `RULE_REVIEW_CANDIDATE_NOT_FOUND`；已驳回/已作废 409 `RULE_REVIEW_CANDIDATE_NOT_PENDING` + status/draftRef；来源文档过期 404 且不泄露来源坐标；全部无内部信息；前端双语/忙态/失败保留输入/迟到响应/错误提示（13 例） |
| **R13.C06** 验证幂等 | ✅ 通过（隔离） | 重试/双击/并发同候选：row lock ⇒ 至多一个 201 + 409 NOT_PENDING `details.draftRef`；同 code 不同候选并发：唯一约束 + `IntegrityError` ⇒ 至多一个 201 + 409 `RULE_REVIEW_DRAFT_EXISTS`（不 500、不按名称猜同一候选）；至多 1 DRAFT + 1 ACCEPTED 事件；非 RULE 422 零写入；刷新无重复 |
| **R13.C07** 移交版本 | ⚠️ 待验（正式版待独立授权人；清单/契约已交，不代签） | `approved-rules.json`：`rules=[]` + `pending` 待办（只列已批准已发布版本；当前无业务授权/无独立审批人）；`rule-contract.json`：规则号/正式版/生效起止 UTC/批准人/来源字段、草稿不可执行、R16 合法输入/预期差异口径与复跑条件；`L2.02-browser-receipt.md` 待验 |
| **R13.C08** 回退 | ✅ 通过（方案+隔离可逆；未在生产执行） | `rollback.md`：回退前端文件/关闭动作；规则草稿按 B2 生命周期处置（不自动发布；已发布走 retire/rollback）；候选 `draft_ref`/事件/规则 `note` 溯源/outbox 保留；无 DDL 迁移；不删除历史 |
| **R13.C09** 交接 | ✅ 通过（交付物齐全；未实测项单列） | 六件套 + `candidate-map.csv` + `rule-contract.json` + `approved-rules.json` + `L2.02-browser-receipt.md`；下游可定位原始记录（测试节点/基线库候选/命令退出码）；未实测：真实浏览器 L2.02、真实模型 v4（凭据）、独立审批发布、生产；均列责任人/复跑条件 |

## 6. 未执行 / 待验（不伪造、不代签）

| # | 项 | 状态 | 原因 / 责任人 / 复跑条件 |
|---|---|---|---|
| 1 | 真实浏览器 L2.02 走查（真实登录、不拦截 HTTP） | **待验** | 无隔离部署与浏览器登录账号；本地 oMLX 无 key 401；见 `L2.02-browser-receipt.md`；责任人 C4/D1/R18；按回执步骤复跑 |
| 2 | 真实模型 v4 重跑 | **待验** | `http://127.0.0.1:8888/v1` 返回 401（缺凭据）；既有 v3 真跑仅作只读取证/反例；责任人 C4；补齐 `MODEL_API_KEY` 后按 `baseline_run.py` + `prompt_version=ont08-modeling-v4` 复跑并验 RULE 候选 definition 可转草稿 |
| 3 | 独立授权人审批 / 发布正式规则版 | **待验** | 无业务授权 / 无独立审批人（不代签）；`approved-rules.json` 保持空表；责任人 业务授权人 + D1 + B2；获批后回填 `rules[]` 并重跑 R16/R17 |
| 4 | R16 正式版运行核验（规则号/正式版/合法输入/预期差异） | **待验** | 依赖 #3 的正式已发布版本；当前 `rule-contract.json` 仅交口径/待办；草稿 `rule:R13_DEMO_RULE@1` 明确不可执行 |
| 5 | 生产启用 / 部署回滚演练 | **待验 / 不适用** | 本批不操作生产、不部署；由发布负责人按冻结版本/回退窗口安排 |
| 6 | 全量后端 `unit`/`integration` 套件 | 不本地跑（规范禁止） | 由 CI 分片执行；本地只跑定向回归（见 §2.3） |

## 7. 测试节点 / 文件变更（交 B5 统一重算 CI 基线）

- **新增 integration 测试文件（会影响 integration 分片「排序后下标 mod 4」⇒ 其后文件归属轮转）**：
  - `backend/app/tests/integration/test_v152_r13_rule_candidate.py`（6 例）
- 新增非测试 helper：无
- 既有文件节点变化：
  - `backend/app/tests/unit/test_v15_ont08_modeling.py`：+1 节点（`test_prompt_enumerates_rule_definition_contract_from_rule_model_ssot`）；unit 分片按路径哈希 ⇒ 不移动其它文件
  - `backend/app/tests/integration/test_v152_ont08_modeling.py`：仅断言更新，节点无增删/改名
  - 前端：新增 `frontend/src/tests/ontologyModelingRule.test.tsx`（13 例，不影响后端分片）
- 路由 / 迁移：无新增路由、无新增/修改迁移；`baseline.csv` 未改、未调分片。

## 8. 纪律与安全

- 未修改 `raw/` / 未改 `draft_change_service.py` / 应用向导 / 决策表求值 / 有效期规则 / 其它包文件；未改 `baseline.csv`。
- 未新增 `alembic` 迁移（head `0233`）；未新增写路由（复用既有 admin 路由）。
- 未 push / 未开 PR / 未合并 / 未 checkout main / 未动生产 / 未连业务源 / 未外发。
- 未伪造真实样本 / 未代签审批或 G1–G5 / 未把组件或接口测试当作真实浏览器通过。
- 测试：真实 PostgreSQL + 完整 API 链路 + 真实数据库对象；无 sqlite；无 skip / xfail。
