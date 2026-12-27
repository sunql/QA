# R16 应用运行时规则实际执行核验 · 基线（T01）

- **包号**：R16 · V1.5.2 第三批增补 · A 线 · P0
- **任务书**：`docs/1220/QA_Harness_V1.5.2_R12-R18/A线/R16_应用运行时规则实际执行核验.md`
- **总控**：`docs/1220/QA_Harness_V1.5.2_R12-R18/00_总控与派单顺序.md`
- **实际 HEAD**：`fe2fe77e0ed325085945ef8c921f41dd30149e36`（`origin/main`，2026-12-27 19:56:03 +0800）
- **分支 / worktree**：`feat/v152-r16` @ `.worktrees/v152-r16`（起始工作区干净）
- **迁移 head**：`0233`（最新迁移 `0233_v152_int02_semantic.py`）⇒ **本包零迁移**（未新增 / 修改任何迁移或 ORM 表列）
- **日期**：2026-12-27
- **环境**：
  - Python 3.12.16（`backend/.venv` 为共享 venv 符号链接；未改主仓依赖）
  - 独立测试库：`postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_r16`（库名带包标识；**未触碰 5433 的 `qa_metadata` 生产库**）
  - Neo4j 测试实例：`bolt://localhost:7688`
  - 开关：`ENABLE_AI_APPLICATIONS=true` + `ENABLE_AI_APP_DESIGNER=true`（仅测试内；两者**默认关**，本包不新增开关）；开放面 `ENABLE_OPEN_API_DOMAIN_PORT` 仅测试内临时打开（**默认关**）
  - 角色别名：`p108-admin`（admin）、`p108-proc`（采购 A）、`p108-proc-ab`（采购 A+B）、`p108-prod`（生产 PLANT）、`p108-none`（无权）
  - 相关开放 PR：`#333 feat/v152-r19`（R19 补单，与 R16 无文件重叠）；未连接生产、未部署、未外发
  - 测试串行：所有 pytest 经 `~/.qa-tools/qa_pytest_lock.py` 加锁（同机另有 r12/r13/r15 等线并行）

## 1. 起点：主线已有什么（复用，不重写）

| 面 | 既有能力 | 位置 | 本包处置 |
|---|---|---|---|
| 规则引用判定闸 | 退役 / 过期 / 尚未生效 / 未发布 ⇒ 字段级原因码；**UTC 当日、左闭右开** | `backend/app/services/ai_application_rule_guard.py` | **复用**（运行时复验同一 `ruleReferenceProblem`） |
| 清单规则分区 | `rules.items[{code, version}]`（可选分区）+ 发布校验 | `ai_application_manifest.py`、`ai_application_rule_guard.py::validateRuleReferences` | **复用**（形状不变） |
| 设计器 / 目录 / 发布 | 目录可选性标记、预检、草稿、版本校验与发布、乐观锁 | `ai_application_designer_build.py`、`ai_application_transition_service.py` | **复用**（回归） |
| B2 决策表求值 | `evaluateAll` / `evaluate`（封闭标量比较，无 IO/表达式）、`parseTable`、`digestOf`、`buildProcurementFacts` | `app/services/business_rule/rule_evaluator.py`、`rule_model.py`、`procurement_rules.py`、`rule_catalog_service.py` | **复用**（运行时调用既有求值器一次；不改规则语义） |
| 应用运行编排 | 解析授权/版本、会话固定、统一查询/直查、结果缓存、证据定位 | `ai_application_runtime.py`、`ai_application_query.py`、`ai_application_unified_adapter.py` | **复用编排点**（`runQuery` 增补规则执行调用） |
| 结果适配 / 运行契约 | `runContract`（对象/指标/业务时点/行键摘要/降级/unknown） | `ai_application_result_adapter.py` | 增补规则版本与输入摘要字段 |
| 会话 / 运行 / 证据 / 重开 | `sessions`、`runs`、`evidence`、`resume`、跨用户/跨应用隔离 | `ai_application_runtime.py`、`ai_application_schemas.py` | **复用**（回归） |
| 开放面 REST / MCP | `POST /api/v1/open/apps/{appId}/query`、MCP `app_query`/`app_evidence`（同一适配器、同一只读端口） | `api/v1/open_api.py`、`services/mcp_app_tools.py`、`open_api_adapter.py`、`open_api_domain_port.py` | **复用**（三端对照回归） |
| APP-02 前端 | `/home` → 应用卡片 → 应用模式问答、迟到回包作废、历史恢复 | `frontend/src/pages/AiApplicationsPage.tsx`、`aiAppChatStore.ts`、`v152_app02_entry.test.tsx` | **不动**（仅回归） |

## 2. 起点缺什么（代码审计未闭环项 + 首轮复现）

| 缺口 | 现象 | 证据 | 本包补法 |
|---|---|---|---|
| **A4-L1 执行断点** | `ai_application_runtime.runQuery` **不消费** `manifest["rules"]`；仅 `manifest["query"]` 被读取 | `ai_application_runtime.py`（`runQuery` 约 505–596 行）；特征测试 `test_v152_app_01_l1_joint.py::test_l1_rule_reference_is_stored_but_not_evaluated_by_execution_end`（原断言：结果与契约里**没有** `ruleCode/ruleVersion`） | 新增 `ai_application_rule_execution.py`，在 `runQuery` 既有编排点消费锁定规则版本并调用 B2 求值器一次，结论参与行筛选与汇总 |
| **runContract 缺规则字段** | 契约无 `ruleCode` / `ruleVersion`（也无规则摘要/输入摘要） | `ai_application_result_adapter.py::buildRunContract`（约 171–210 行） | 增补 `ruleCode/ruleVersion/ruleDigest/ruleFactsDigest`；历史运行 `legacyRunContract` 显式 `None`（unknown=true 不变） |
| **无版本证据 / 异常回归** | 无「运行可追到具体规则版本」「V1/V2 对照」「退役/过期/求值失败/缺事实/撤权」运行时用例 | 本包新建 `baseline` 清单（新用例落既有测试文件） | 见 `verification.md` C03–C08 |
| **失败语义未定义** | 规则无法执行时可能输出旧结果/假正常数（尤其缓存命中） | 首轮评审发现：缓存命中分支曾跳过规则执行 | 基础结果缓存命中后**仍**复验并执行规则；规则定义摘要不一致 / 定义非法 / 事实映射未批准 / 多规则组合 ⇒ 409 fail closed |

## 3. 首处与预期不符的位置（已复现）

- 复现命令（改前）：`app/tests/integration/test_v152_app_01_l1_joint.py` 等 3 文件 ⇒ **26 passed，退出码 0**。
- 其中特征测试 `test_l1_rule_reference_is_stored_but_not_evaluated_by_execution_end`
  显式断言 `repr(result)` 与 `runContract` 中**不存在** `ruleCode/ruleVersion` ⇒
  「清单已把规则引用存下来，但执行端从不求值」被钉住为现状。
- 改后该特征测试因断言 `assert "ruleCode" not in serialized` 失败（实测观察到
  `ruleCode: PROCUREMENT_LINE_JUDGEMENT`、`ruleVersion: 1`、`ruleEvaluation` 已写入），
  与 R16 目标一致 ⇒ 改写为「已执行」断言（保留原 60 件真值与清单引用断言）。

## 4. 本包不做（越界即停）

- 不新增 / 修改 alembic 迁移（head 保持 `0233`）；
- 不新建并行的规则引擎 / 新 DSL；不改 B2 规则语义、状态机、审批或有效期口径；
- 不改变**无规则**应用的查询/答案/契约行为（`rules` 缺省或空数组 ⇒ 原样返回）；
- 不新增 API 路由、不新增前端 `api/*.ts` 导出函数、不做前端改动（仅回归）；
- 不触碰生产、不调用真实写工具、不外发、不代签 G1–G5、不 push/合并；
- 不新增 integration 测试文件（避免 CI 分片 / 基线轮转）⇒ 用例落既有测试文件（节点变更交 B5）。
