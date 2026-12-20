# 变更：v14-p108（V1.4 第六批 · P1-08 AI 应用管理）

- **日期**：2026-12-20
- **作者**：Claude（V1.4 P1-08 执行）
- **Phase**：V1.4 第六批 · P1-08（AI 应用管理）
- **状态**：in-review（分支 `feat/v14-p1-08`，worktree `.worktrees/v14-p108`；**未 push / 未开 PR / 未合并 / 未部署**）
- **基线**：`58b3d15c`（任务书引用 `9b375b1f` 更早，按实际 HEAD）
- **关联变更**：P1-04（`2026-12-20-v14-p104` C4 契约）、P1-06（`2026-12-20-v14-p106` 工具/租约/执行上下文）、
  ONT-03（发布版本）、ONT-04（对象实例/指标/证据）、ONT-05（C6 沙箱）、ONT-06（采购真值 D1–D7）、
  P1-10（`2026-12-20-v14-p110` 开放 API/MCP）
- **迁移版本**：`0222`（`down_revision="0221"`，单 head；新增 9 张表，零数据写入，可逆）
- **任务书**：`docs/1211/1214/QA_Batch6_Harness_V1.4/P1-08_AI应用管理_Harness_V1.4.md`

## 1. 需求与结论

**交付目标**：用同一个执行核心管理「采购只读问答」与「生产计划达成率」两个应用；管理员能比较、灰度、
发布、停用和恢复单个应用，并可追溯每次回答使用的资源版本。

**三项结论**：
- **可交接 ✅**：六件套 + §6 专项交付齐备（两份脱敏可重放清单、差异、灰度命中、评测-版本关联、恢复命令与对账、
  P1-10/ONT-06 交接样例、签署状态、复跑清单）；T01–T08 可执行部分完成。
- **可验收 ⚠️ 部分**：C01–C12 **隔离验收全部通过**（真实 PG + 完整 API 链路 + 真实对象，每项绑定 test node）；
  **正式联验阻塞**（采购/生产负责人确认待签、G1/G2 未签、P1-09 正式批准题=0、真实双应用/生产环境缺失）。
  未用占位值放行、未代签 G1/G2/G3、模拟/隔离结果未计入 G3。
- **可启用 ❌ 否**：`ENABLE_AI_APPLICATIONS` 默认关；未部署、未放行流量；正式签署与真实环境联验未完成。

## 2. 已复用 / 仅补测 / 实际修改 / 真实阻塞

### 2.1 已复用（未改或最小复用）
- 既有入口与执行核心：`agent_catalog.buildProcurementCatalog`、`procurement_copilot` 入口/会话重开、
  `AgentOrchestrationRunService`（`createRun`/`resolveSemanticPin`/`resumeRun`/`_assertResumableConfig`）、
  `AgentRuntimeService`、`agent_orchestration_tool_executor`；**未改写** Agent/语义编译器/检索/评分器；
- 工具只读白名单（`READ_ONLY_HANDLER_REFS`）、`SemanticRelease`（ONT-03）、`kpi_catalog`/`business_object`/`ontology_class`/
  `llm_config`/`agent_tool_config`、`OutboxService`→`audit_outbox`、`requireAdmin` 模式与 `_testapp` 平行装配；
- 既有回归：`test_agent_runtime_service.py`、`test_agent_orchestration_runner.py`、`test_v13_a02_execution_context.py`、
  `test_semantic_release_service.py`、`test_kpi_sql_compiler.py`、路由/装配/ORM 守卫（全部通过）。

### 2.2 仅补测
- T01 盘点与旧入口保留（符号存在性 + 旧采购拒绝样例；`baseline.md` §1/§2）；
- 特征开关两态守卫登记 `ENABLE_AI_APPLICATIONS`（`test_feature_flags_two_state.py`）。

### 2.3 实际修改
- **后端生产代码（新增 9 模块 + 迁移 + 开关/挂载）**：
  - `backend/alembic/versions/0222_ai_applications.py`（9 张表：`ai_application` / `ai_application_version` /
    `ai_application_grant` / `ai_knowledge_snapshot` / `ai_application_eval_report` / `ai_application_dataset_row` /
    `ai_application_session` / `ai_application_run` / `ai_application_gray_hit`）；
  - `backend/app/domain/ai_application_models.py`、`ai_application_schemas.py`；
  - `backend/app/services/ai_application_manifest.py`（规范化摘要/差异/引用校验）、`ai_application_resolution.py`
    （DB 身份/授权交集/灰度命中/资源重验）、`ai_application_query.py`（通用 `OVERDUE_OPEN_LINES` / `RATIO_AGGREGATE`）、
    `ai_application_service.py` + `ai_application_state.py` + `ai_application_transition_service.py`（管理/状态机/并发/审计）、
    `ai_application_runtime.py`（统一解析/会话/运行/证据/缓存/工具守卫）、`ai_application_procurement_migration.py`
    （旧配置导出/预览/幂等导入）；
  - `backend/app/api/v1/ai_applications.py`（管理面 DB-admin + 运行面）；
  - `backend/app/config.py`（`ENABLE_AI_APPLICATIONS` 默认 False）、`backend/app/main.py` 与 `backend/app/tests/_testapp.py` 平行挂载；
  - `backend/scripts/seed_ai_applications_menu.py`（显式菜单播种，不并入默认 seed）。
- **测试**：
  - `unit/test_v14_p108_manifest.py`（9 例：摘要/报告摘要/差异/通用引擎/无 appKey 分支/T01 盘点）；
  - `integration/test_v14_p108_management.py`（7 例：C01/C02/C03/C04/C12 + T03）；
  - `integration/test_v14_p108_runtime.py`（9 例：C05–C11 + T07 回退失效）；
  - `integration/test_v14_p108_procurement_migration.py`（3 例：T05 导出/预览/幂等导入/写工具拦截）；
  - `integration/_v14_p108_support.py`（真实 PG 夹具：身份/D1–D7/生产两行/知识快照/评测报告/旧采购配置）。
- **前端**：`pages/AiApplicationsPage.tsx`、`components/aiApplications/AiApplicationCard.tsx`、
  `AiApplicationDetailPanel.tsx`、`api/aiApplications.ts`、`types/aiApplications.ts`、`App.tsx` 路由、
  `i18n/{zh-CN,en-US}.ts`、`pages/__tests__/p1_08.test.tsx`（12 例）、`e2e/p1_08.spec.ts`（3 例）。

### 2.4 真实阻塞与后续负责包

| 阻塞项 | 上游/责任包 | 后续动作 |
|---|---|---|
| G3 正式批准题=0 / 正式评分 | P1-09 / A05 | 取得正式批准样本与阈值后重放；本包评测报告 `approvedCount=0` 不计 G3 |
| G1/G2 签署、真实双应用/生产环境、真实 LLM 问答链路 | 发布负责人 / D07 / A 线 | 正式联验 C05/C06/C07 真实数据与签署；不得以隔离结果替代 |
| 采购负责人确认 D1–D7 真值/条款定位/授权边界 | 采购负责人 | `signing-status.md` 标「待确认」；确认后更新签署状态 |
| 生产负责人确认 73.33%/零总计划口径 | 生产负责人 | 同上 |
| 真实外部委托客户端（`OpenApiDelegationResolver`） | P1-10 + P0-01 | 按 `deliverables/p1-10-handoff.*` 接入并复跑 T03/T07/C09 |
| 生产部署/流量放行 | 发布负责人 + G4 | 默认关；未执行 |

## 3. 测试摘要

- 起始回归 + P1-08：**186 passed in 111.72s**（10 文件，rc=0）。
- 服务拆分后本包复跑：**49 passed in 50.99s**（P1-08 4 文件 + 特征开关，rc=0）。
- 守卫/ORM/Schema：**30 passed in 18.09s**（rc=0）。
- 迁移：`alembic heads` → `0222 (head)`；`downgrade 0221` / `upgrade head` 成功；schema drift 默认 rc=0（既有告警 1 条，非本包）。
- 前端：Vitest **37 passed**（p1_08 12 + i18n 25）；`npm run build` rc=0；Playwright e2e **3 passed**（本机 5173 被占用，用 5174 临时配置；CI 默认端口即可）。
- 静态：`ruff check` 全通过；`git diff --check` 干净。
- 详见 `verification.md`（命令、退出码、替身/依赖版本、阻塞）。

## 4. 专项交付（§6）

目录 `Harness/changes/2026-12-20-v14-p108/`：
- 六件套：`baseline.md` / `design.md` / `tasks.md` / `verification.md` / `rollback.md` / `summary.md`
- 专项：
  - `deliverables/procurement-readonly.manifest.json`、`production-plan-attainment.manifest.json`（两份脱敏可重放清单）
  - `deliverables/version-diff.procurement.v1-v2.json`、`manifest-digests.json`
  - `deliverables/evaluation-version-map.csv`、`gray-hit-records.csv`
  - `deliverables/recovery-commands.md`、`rollback-reconciliation.csv`、`tool-guard-matrix.csv`
  - `deliverables/p1-10-handoff.md` / `.json`（应用身份/只读授权/版本/错误映射样例）
  - `deliverables/ont06-handoff.md` / `.csv`（采购问题、数据、条款与证据对照）
  - `deliverables/signing-status.md`（两份配置 + 业务签署状态：**待确认**）
  - `deliverables/replay-commands.md`、`tools/build_manifests.py`
  - `deliverables/p1-08-ai-applications.png`、`p1-08-ai-applications-narrow.png`、`p1-08-e2e-evidence.json`（浏览器层 mock 截图/响应）

## 5. CI 基线（⚠️ 需重算）

本包新增 **3 个 integration 测试文件** ⇒ **需重算 CI 基线**（integration 分片按排序后下标 mod 4 轮转）：
1. `backend/app/tests/integration/test_v14_p108_management.py`
2. `backend/app/tests/integration/test_v14_p108_runtime.py`
3. `backend/app/tests/integration/test_v14_p108_procurement_migration.py`

`_v14_p108_support.py` 非 `test_*.py` 不参与分片；新增 `unit/test_v14_p108_manifest.py` 走路径 sha256 分片不需重算。
**触达 CI 相关面**（合并闸门预计 exit 6，需人工/门禁流程）：
`backend/app/config.py`、`backend/app/main.py`、`backend/app/tests/_testapp.py`、
`backend/alembic/versions/0222_ai_applications.py`。
未修改 `.github` 工作流/分片清单/基线文件；按测试规范由 B03 在当批全部合入后统一重算一次。

## 6. 提交与安全审查

- 提交（本分支，未 push）：
  - `bea59f16` feat(p1-08): AI 应用管理 — 清单冻结/状态流转/统一解析/采购迁移/第二应用（迁移 0222，开关默认关）
  - `75b31a86` feat(p1-08): AI 应用管理前端（卡片/详情/灰度/差异/历史/e2e）
  - 本归档文档提交（见 `git log -1`）
- 安全要点：
  - 管理面只认 **DB 级 admin**（请求头 `X-User-Roles` 无效，T03 测试覆盖）；运行面身份/角色/组织每次从 DB 读，
    不使用前端传入角色/组织作为授权依据；请求体 `extra="forbid"`；
  - 清单校验对工具只读性/写类别/评测摘要/知识引用/空集原因逐项 fail-closed；发布与恢复重验资源；
  - 写/催交/询价/审批/发送工具在执行前拒绝（403），探针断言业务表/队列零写入；
  - 跨应用/跨用户/旧会话统一 404 不泄露存在性；撤权后读取/恢复/证据/查询全部 403；
  - 缓存键含组织/应用/版本/摘要/有效角色/参数并按应用失效；日志/报告/交付物不含密钥、真实业务正文或完整连接串；
  - 未部署、未对外发送、未催交/审批/发送/ERP 写回、未代签 G1/G2/G3。
- 已知偏离：`frontend/src/components/aiApplications/AiApplicationDetailPanel.tsx` 749 行为单职责面板（<800 硬顶）；
  `ai_application_manifest.py` 722 行（校验规则集中，已登记）。
