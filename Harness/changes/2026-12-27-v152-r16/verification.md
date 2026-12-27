# R16 应用运行时规则实际执行核验 · 验收证据（verification.md）

- **候选 SHA**：`fe2fe77e0ed325085945ef8c921f41dd30149e36`（基线）＋本分支提交（见 §1）
- **worktree / 分支**：`.worktrees/v152-r16` / `feat/v152-r16`
- **环境**：独立测试库 `postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_r16`（**非 5433 生产库**）；Neo4j `bolt://localhost:7688`；Python 3.12.16
- **开关**：测试内 `ENABLE_AI_APPLICATIONS=true` + `ENABLE_AI_APP_DESIGNER=true`；开放面 `ENABLE_OPEN_API_DOMAIN_PORT` 仅 T07 用例内临时开/关（默认关）
- **迁移 head**：`0233`（零迁移）
- **未部署 / 未 push / 未合并 / 未触碰生产 / 未代签 G1–G5**
- **测试锁**：所有 pytest 经 `python3 ~/.qa-tools/qa_pytest_lock.py` 串行

---

## 1. 提交与差异

| 项 | 值 |
|---|---|
| 基线 | `fe2fe77e` |
| 代码提交（`feat(r16)`） | `93210695`（生产 3 文件） |
| 测试提交（`test(r16)`） | `af9ff67d`（2 个既有测试文件；本归档证据的候选 SHA） |
| 生产新增 | `backend/app/services/ai_application_rule_execution.py`（464 行；函数均 <50 行） |
| 生产修改 | `backend/app/services/ai_application_runtime.py`（+调用 `applyApplicationRules`）、`backend/app/services/ai_application_result_adapter.py`（契约规则字段） |
| 测试修改（既有文件） | `backend/app/tests/integration/test_v152_app_01_l1_joint.py`、`backend/app/tests/unit/test_v15_int_04_contract.py` |
| 新增测试文件 | **0**（不改 CI 分片文件清单；节点变更交 B5，见 §6） |
| 前端 | **0 改动** |
| 迁移 / 路由 / 开关 | **0 新增** |

---

## 2. 命令与退出码

### 2.1 基线与改后定向

```bash
cd <worktree>/backend
APP_ENV=test TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_r16' \
python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest \
  app/tests/integration/test_v152_app_01_l1_joint.py \
  app/tests/integration/test_v15_app_01_designer_publish.py \
  app/tests/unit/test_v15_int_04_contract.py -q -p no:randomly
```

| 轮次 | 内容 | 退出码 | 结果 |
|---|---|---|---|
| 改前基线 | L1 joint + designer_publish + int04 contract | 0 | **26 passed / 0 failed** |
| 改后首轮（l1_joint 7 例） | 原特征测试「无规则痕迹」断言失败，其余 6 通过 | 1（预期） | 执行端已开始消费规则；特征测试改写为「已执行」 |
| 修复后定向（l1_joint 15 + unit 12，含 `R16_EVIDENCE_DIR`） | 2 个文件 | **0** | **27 passed / 0 failed**（33.11s）；补齐 C07 证据 |
| 全量回归（8 文件，含 `R16_EVIDENCE_DIR`） | 见 2.2 | **0** | **104 passed / 0 failed**（126.93s） |

### 2.2 最终回归命令（含证据写出）

```bash
cd <worktree>/backend
APP_ENV=test TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_r16' \
R16_EVIDENCE_DIR=/tmp/r16-evidence \
python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest \
  app/tests/integration/test_v152_app_01_l1_joint.py \
  app/tests/unit/test_v15_int_04_contract.py \
  app/tests/integration/test_v15_app_01_designer_publish.py \
  app/tests/integration/test_v152_app02_entry.py \
  app/tests/integration/test_v15_int_04_apps.py \
  app/tests/integration/test_v152_int_05_three_ends.py \
  app/tests/integration/test_v15_int_05_open_api_mcp.py \
  app/tests/unit/test_v15_app_01_designer_unit.py \
  -q -p no:randomly --tb=short
```

最终轮结果：**104 passed / 0 failed**，退出码 **0**（126.93s；唯一 warning 为 pymilvus pkg_resources 既有提示）。
其中 `test_v152_app_01_l1_joint.py` 15 例 + `test_v15_int_04_contract.py` 12 例 = 27 例（定向复跑亦 27 passed / 退出码 0）。

> 中间一次同命令运行出现 1 failed（`test_c07_...`）：全部功能断言已通过，仅 `_captureEvidence` 在 `dbSession.expire_all()` 后读取 ORM `event_type` 触发 `MissingGreenlet`。已改为在审计查询后立即物化纯值列表，随后定向与全量重跑均 **104 passed / 退出码 0**。

逐文件用例（本轮）：`test_v152_app_01_l1_joint.py` 15、`test_v15_int_04_contract.py` 12；
其余 6 个回归文件合计 77 例，均在上述全量轮通过。

### 2.3 静态检查

```bash
cd <worktree>/backend
.venv/bin/ruff check app/services/ai_application_rule_execution.py \
  app/services/ai_application_runtime.py app/services/ai_application_result_adapter.py \
  app/tests/integration/test_v152_app_01_l1_joint.py app/tests/unit/test_v15_int_04_contract.py
```

结果：**All checks passed!**，退出码 **0**。

### 2.4 前端回归（未改前端）

```bash
cd <worktree>/frontend
npm run test -- src/components/aiApplications/__tests__/AiAppDesignerWizardSteps.test.tsx \
  src/pages/__tests__/v152_app02_entry.test.tsx src/tests/aiAppChatStore.test.tsx
npm run build
```

| 项 | 退出码 | 结果 |
|---|---|---|
| 目标 specs | **0** | 3 文件 / **44 passed**（含迟到回包作废、撤权清屏、规则不可选等） |
| `npm run build`（tsc -b && vite build） | **0** | 构建成功（仅既有 chunk 大小提示） |
| 前端改动 | — | **无** ⇒ 未跑全量覆盖率（不涉及覆盖率变化） |

> 说明：vitest stderr 有既有 jsdom `AggregateError` 噪声日志，但退出码 0、无 `Errors` 汇总行。

---

## 3. 验收矩阵 C01–C09（任务书 §4）

处置标签：**复** = 复用既有有效证据；**新** = 本包新增/改写用例；**联** = 真实 API 链路联调。

| 编号 | 检查项 | 通过条件 | 结论 | 证据（用例 / 文件） |
|---|---|---|---|---|
| **R16.C01** | 基线 | 实际 SHA 与环境、复用证据、差异清单可复核 | ✅ **通过** | `baseline.md` §1–§4；`git rev-parse HEAD` = `fe2fe77e…`；改前 26 passed；第 1 处不符：特征测试原断言「结果/契约无 ruleCode/ruleVersion」 |
| **R16.C02** | 沿运行号追踪 | 交调用图与一条运行样本；区分仅引用 / 有效性校验 / 执行参与答案三态；已有能力只补回归 | ✅ **通过（API 链路级；真实浏览器待验）** | `design.md` §2 调用图；`deliverables/call-graph.md`；`deliverables/runtime-trace.csv`；`deliverables/run-sample.json`；三态见 `design.md` §3；**新** `test_l1_rule_reference_is_stored_and_evaluated_by_execution_end`（清单引用→求值→答案状态→证据→重开/resume）；**复** `test_v15_app_01_designer_publish.py`、`test_v152_app02_entry.py` |
| **R16.C03** | 建立可辨识对照 | V1 A=60；V2 新增 D2（承诺日=当日）40 变 100；D1、D6 不变；无规则组遵循原逻辑、不虚构命中；正式口径仍 V1；基准日 UTC 当日、左闭右开 | ✅ **通过（隔离实验版；正式规则/业务签认待验）** | **新** `test_c03_rule_ab_v1_60_v2_100_d1d6_unchanged_and_noRuleOriginal`：V1 A=60（D1 30+D6 30，命中 `overdue`）；V2 A=100（D1 30+D2 40+D6 30，D2 命中 `overdue-including-today`；D1/D6 结论/命中分支不变）；无规则 A=60 且无 `ruleEvaluation/ruleCode`、契约规则字段 `null`；甲=30；V2 后老 V1 应用 409 `VERSION_RESOURCES_UNAVAILABLE`+`RULE_RETIRED`（不静默用同名最新版）；回退后恢复 60。**新** `test_c03_rule_validity_uses_utc_today_leftClosedRightOpen`：`ruleGuardToday()==UTC 当日`；`effective_from=今天` 左闭有效；`effective_to=今天` 右开过期 409 `RULE_EXPIRED`。证据 `deliverables/rule-ab.csv`、`evidence/c03_rule_ab.json` |
| **R16.C04** | 补最小执行缺口 | 无新 DSL / 并行引擎，模型不替代裁决；未批准映射交契约决策待办，禁止擅改全局行为 | ✅ **通过** | **新** `ai_application_rule_execution.py`：锁定 `(code,version)` + `ruleReferenceProblem` + `digestOf` 校验 + `parseTable` 封闭目录 + `buildProcurementFacts` + **`evaluateAll` 一次** + 确定性筛选/按单位汇总；**新** `test_c04_rule_usesExistingEvaluatorOnce_onDirectAndUnifiedPaths`（每次查询 evaluateAll 调用计数 1；直查与统一路径 `factsDigest`/行键/60 件一致；`answerStatus != OK` 时确定性结果仍正确）；**新** `test_c04_ruleSummaryMultiUnit_doesNotSumDifferentUnits`（件 60 + 箱 5 分组、`overdueQty=null`）；**新单测** `test_ruleExecutionModule_reusesExistingEvaluator_noNewDsl`；契约决策待办 `deliverables/contract-decision-todo.md` + `design.md` §8 |
| **R16.C05** | 版本与证据 | 同一结果可从运行追到具体规则；不使用最新同名版替换锁定版；失败不伪造命中；不同版本缓存隔离 | ✅ **通过** | **新** `test_c05_sameAppV2_versionTrace_oldSessionBlocked_cachesIsolated`：同应用 V1（60）→ 旧会话固定 v1；发布规则 v2 + 应用 V2 后旧会话 409 `VERSION_RESOURCES_UNAVAILABLE`+`RULE_RETIRED` 且运行数不增（不返回 100、不伪造命中）；新查询 v2=100 `ruleVersion=2`；DB 中旧 run 保留 `ruleVersion=1`/`factsDigest` 不变、新 run `ruleVersion=2`；规则行 v1/v2 摘要独立；缓存键 v1/v2 不相交、发布换版清旧键、回退恢复 v1 键且结果 60。**新** `test_l1_rule_reference_is_stored_and_evaluated_by_execution_end`：`ruleCode/ruleVersion/ruleDigest/factsDigest/overdueRowKeys/conclusions/命中分支/行键/结论` + `runContract` 同字段 + 重开/resume 保留。证据 `evidence/c05_version_evidence.json` |
| **R16.C06** | 异常与撤权 | 退役按现有 409；依赖规则无法执行不输出假正常数；无跨组织、历史导出和旧引用泄漏 | ✅ **通过（跨应用延迟响应=前端既有回归）** | **新** `test_c06_ruleFailures_failClosed_noFakeNormalNumbers`：generic 域规则 ⇒ 409 `RULE_FACT_MAPPING_UNAVAILABLE`；多规则 combo ⇒ 409 `RULE_EVALUATION_FAILED`；定义篡改（摘要不符）**缓存命中下仍** 409 `RULE_EVALUATION_FAILED`+`RULE_DIGEST_MISMATCH`；409 无 `result`/无 traceback/无内部路径；缺事实 D4 ⇒ `MISSING_DATE` 不并入逾期；退役 ⇒ 409 `VERSION_RESOURCES_UNAVAILABLE`+`RULE_RETIRED`；运行数均不增。**新** `test_c06_ruleScope_noCrossOrg_noCrossUserLeak_revokeImmediate`：A=60（无 B 行）vs A+B=140（含 B:PO01:10，`factsDigest` 不同）；请求 B ⇒ 403 `ORGANIZATION_OUT_OF_SCOPE`；跨用户 run/evidence ⇒ 404；撤权删除授权行 ⇒ 立即 403 `APPLICATION_NOT_AUTHORIZED` 且运行数不增；同参数不同主体缓存隔离。过期 409 见 C03 用例。**复** 跨应用延迟响应：`frontend/src/pages/__tests__/v152_app02_entry.test.tsx`「R9 切换应用/会话时作废迟到回包」+ `test_v152_int_05_three_ends.py` 跨应用 runId 不泄露；旧引用：evidence 只含当前版本快照 `ont06-policy-v1`。证据 `evidence/c06_*.json` |
| **R16.C07** | 回退联验 | A 恢复 60、甲 30；生产 73.33% 不受影响；采购零业务写入、零外发；无 MCP 环境时保留待验；MCP 与 REST 逐 reasonCode / 字段级一致 | ✅ **通过（隔离 API/三端字段级；真实浏览器/MCP 部署待验）** | **新** `test_c07_restoreV1_threeEnds_fieldLevel_zeroWrites_switches_and_rollback`：演练 V2(100) → 规则 rollback + 应用 rollback 到 v1 → A=60、甲=30；生产内部 110/150=`73.33%`；内部/REST/MCP 三端（真实 Bearer + DB + 真实 `/mcp/` JSON-RPC）去掉 run/exec/request 唯一标识后**整组字段深度相等**；三端 `ruleVersion=1`、`factsDigest` 相同、`rowKeysDigest` 相同；未授权拒绝：MCP 文案严格解析为 `{category, code, message}` 并与 REST `details.category/details.code/error` **逐字段相等**（`SCOPE_INSUFFICIENT` / `APPLICATION_NOT_AUTHORIZED`），审计 payload `reasonCode` 精确为 `DELEGATED` / `APPLICATION_NOT_AUTHORIZED`；开关关闭：内部 200、REST 503 `DOMAIN_PORT_UNBOUND`、MCP `MCP_TOOL_NOT_ALLOWED`（外部发现面默认拒绝）；零业务写入：探针表计数前后相等、`toolCalls=[]`、`writeToolCalls=0`、新增审计仅 `open_api_delegation_created`；旧 V1 运行可读（`ruleVersion=1`），演练 V2 运行行仍保留 DB。证据 `evidence/c07_three_ends.json`、`deliverables/receipts.csv` + 六份回执 |
| **R16.C08** | 回退 | 恢复原应用版本和原开关，清理隔离缓存，保留旧运行与对照证据；交 R18 | ✅ **通过（隔离环境）** | 用例内规则 `POST /business-rules/{code}/rollback`（v1 PUBLISHED）＋ `POST /ai-applications/{app}/rollback`（`activeVersionNo==1`）；原结果恢复 60；隔离缓存 fixture/回退清理 `_RESULT_CACHE`/`_UNIFIED_CACHE`/registry；旧运行与证据保留；`rollback.md`；默认开关未变 |
| **R16.C09** | 交接 | 交付物齐全，下游可定位原始记录，未实测项单列并指定复跑人 | ✅ **通过（待验项如实单列）** | 六件套 + `deliverables/`（runtime-trace.csv / rule-ab.csv / receipts.csv+六份回执 / run-sample.json / call-graph.md / contract-decision-todo.md / evidence/*.json）；待验清单见 §4 与 `summary.md` §8（责任人 + 复跑条件）；未实测不伪造、不代签 |

---

## 4. 待验清单（单列 · 不伪造、不代签）

| # | 待验项 | 当前已得证据 | 责任人 | 复跑条件（最小命令/动作） |
|---|---|---|---|---|
| 1 | 真实浏览器 UI 走查（/home 进入采购助手；采购/生产两应用同快照；不拦截 HTTP、真实登录） | 前端既有 specs 44 passed + build exit 0；后端同链路 API 通过；`runtime-trace.csv` 步骤清单 | 发布负责人 / A6 | 隔离部署环境 + 真实只读数据集 + 真实只读账号；按 CS⑦ 操作并留截图与网络请求 |
| 2 | 真实 MCP 部署环境（外部客户端连 `/mcp/`） | 隔离测试内真实 ASGI FastMCP `/mcp/` JSON-RPC + 真实 Bearer + 真实 DB 字段级对照通过 | 环境方 / A3 | 隔离部署 + 已批准 MCP 客户端 + 真实 Bearer；复跑 REST/MCP 字段级对照命令 |
| 3 | R13 最终业务批准规则版本、R15 有效语义发布版 | 本包仅用隔离测试库经 REST 四眼审批发布的生产模板（摘要 `d51192c9…d2ef`）与演练 V2 | C4（R13）/ C1（R15） | 交付后以同输入关键查询复跑 C03/C05/C07（替换规则版本/语义版，记录新 `ruleVersion` 与 `factsDigest`） |
| 4 | 真实模型答案叙述 | 隔离环境无 key ⇒ `LLM_UNAVAILABLE`；确定性数字与规则追踪仍正确 | 环境方 / A4 | 配置真实模型后复跑；差异只允许出现在答案文本，不得改变行/汇总/规则追踪 |
| 5 | 正式业务口径 V1 业务签认 / G1–G5 | — | 业务负责人 / D | 业务签认 V1 规则版本；G1–G5 另行签收；本包不代签 |
| 6 | 结果缓存 TTL/上限与规则编译缓存（安全 M2/L8 既有机制） | 本包已保证缓存命中仍复验规则 | A4 + 平台 | 后续包评审后实施；本包不改全局缓存策略 |

---

## 5. 关键证据摘录（脱敏）

- 运行样本（`deliverables/run-sample.json`）：`ruleCode=PROCUREMENT_LINE_JUDGEMENT`、
  `ruleVersion=1`、`ruleDigest=d51192c9…d2ef`、`factsDigest`（64 hex）、
  `overdueRowKeys=[A:PO01:10, A:PO04:10]`、`overdueQty=60`、`overdueLines=2`；
  `runContract.ruleCode/ruleVersion/ruleDigest/ruleFactsDigest` 同源；重开/resume 一致。
- V1/V2/无规则/甲/多单位/UTC 边界见 `deliverables/rule-ab.csv`。
- 两应用三端六份回执见 `deliverables/receipts.csv` 与 `deliverables/receipts/*.md`。
- 开关关闭 REST/MCP 差异见 `evidence/c07_three_ends.json`（`switchOff`）。

---

## 6. 交 B5（新测试文件与节点变更）

- **新增测试文件：0**
- **改名节点（1）**：`backend/app/tests/integration/test_v152_app_01_l1_joint.py::
  test_l1_rule_reference_is_stored_but_not_evaluated_by_execution_end`
  → `..._is_stored_and_evaluated_by_execution_end`（按 R16 目标改写断言；其余断言保留）
- **新增节点（integration 8）**：`test_c03_rule_ab_v1_60_v2_100_d1d6_unchanged_and_noRuleOriginal`、
  `test_c03_rule_validity_uses_utc_today_leftClosedRightOpen`、
  `test_c04_rule_usesExistingEvaluatorOnce_onDirectAndUnifiedPaths`、
  `test_c04_ruleSummaryMultiUnit_doesNotSumDifferentUnits`、
  `test_c05_sameAppV2_versionTrace_oldSessionBlocked_cachesIsolated`、
  `test_c06_ruleFailures_failClosed_noFakeNormalNumbers`、
  `test_c06_ruleScope_noCrossOrg_noCrossUserLeak_revokeImmediate`、
  `test_c07_restoreV1_threeEnds_fieldLevel_zeroWrites_switches_and_rollback`
- **新增节点（unit 3）**：`test_runContract_carriesRuleVersionTrace_andNullWhenNoRule`、
  `test_ruleExecutionModule_reusesExistingEvaluator_noNewDsl`、
  `test_ruleRefsOf_strictShape_andEmptySectionIsNoRule`
- **测试文件行数**：既有 `test_v152_app_01_l1_joint.py` 增至 >800 行（为不新增 integration
  文件、不改分片轮转，按任务硬约束 §4 优先复用既有文件）；如需拆分由 B5/D 统一排期。
