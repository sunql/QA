# R18 · 固定基线（T01 / C01）

- **单号**：R18 · V1.5.2 第三批增补 · D 线 · 三条业务路径联合验收与冻结建议
- **日期**：2026-12-27（UTC）
- **worktree**：`/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v152-r18`
- **分支**：`feat/v152-r18`（未 rebase / 未 merge / 未 checkout main）
- **实际 HEAD**：`fe2fe77e0ed325085945ef8c921f41dd30149e36`（`test(p0-06): 第十五次重算 CI 基线（V1.5.2 C5 ONT-10 合并后：0 变化）`）
- **origin/main**：`fe2fe77e0ed325085945ef8c921f41dd30149e36`（`git rev-parse origin/main` 实测；HEAD == origin/main）
- **起始工作区**：clean（本单只新增 `Harness/changes/2026-12-27-v152-r18/` 与 1 个单元守卫测试文件 + 1 个归档校验脚本）
- **与 origin/main 的代码差异**：无业务代码差异；无迁移（head 仍 `0233` 单头）；无 CI/权限/阈值改动
- **远端操作**：未 `git push`、未开 PR、未合并、未触发远端 CI 运行、未触碰生产

## 1. 输入与规则

| 类别 | 路径 |
|---|---|
| 任务书 | `docs/1220/QA_Harness_V1.5.2_R12-R18/D线/R18_三条业务路径联合验收与冻结建议.md` |
| 总控 | `docs/1220/QA_Harness_V1.5.2_R12-R18/00_总控与派单顺序.md` |
| 审计对照 | `docs/1220/QA_Harness_V1.5.2_R12-R18/00_补充_代码审计未闭环项.md` |
| 规则 | `CLAUDE.md`、`Harness/rules/测试规范.md`、`Harness/rules/变更记录强制规范.md` |
| 样本口径 | 任务书总控 §3.3（采购 D1–D7 固定日 2026-12-14；生产 110/150=73.33%） |
| 回执格式 | 任务书 §6 共用表头（本单扩展 `chainId` / `switches` / `stage`，见 `design.md`） |

## 2. 环境与身份快照（T02 前置）

| 项 | 实测 / 现状 | 结论 |
|---|---|---|
| 仓库候选 | HEAD `fe2fe77e`，`origin/main` 同 SHA | 可作本轮候选基线 |
| 隔离测试库 | PG `5434` / `qa_metadata_test_v152_r18` 存在（asyncpg 查询确认）；`alembic heads` = `0233 (head)` | 可用于预演/测试；未触碰 5433 `qa_metadata` |
| Neo4j 测试 | `bolt://localhost:7688`（容器 `qa-neo4j-test`） | 可用；仅测试隔离实例 |
| Milvus | `qa-milvus` v2.4.6（测试逻辑库按 conftest 隔离 `MILVUS_TEST_DB_NAME`） | 仅测试隔离；未用生产集合 |
| 工具链 | backend `.venv` Python 3.12.16 / pytest 9.1.1；frontend Node v26.7.0 / npm 11.19.0 | 可用 |
| 共享容器（**非 R18 授权环境**） | `qa-backend`（`qa-system-backend` digest `sha256:d1aedb38…`）、`qa-frontend`（`qa-system-frontend` digest `sha256:e8e0cc57…`）、`qa-document-worker` / `qa-agent-orchestration-worker`（`qa-backend:offline` 同 digest）；端口 5173 / 8000 在听 | **未用于 R18**；不是授权的隔离部署；禁止用共享栈或真实业务身份代签 |
| 独立隔离部署（R18 专用） | **无**（未授权部署/未提供镜像与部署 SHA/未提供独立环境变量） | 待验；责任人：发布负责人 / 环境方 |
| 真实身份（独立组织 A/B、管理员两名、普通/撤权用户、治理员、审计账号） | **未提供**（隔离测试仅用夹具别名 `p108-admin` 等） | 待验；责任人：D1 / 业务负责人 |
| 真实模型 | 本地 `127.0.0.1:8888` 监听中，但**无授权凭据**（R13 记录无 key 返回 HTTP 401）；正式模型端点未提供 | 待验；责任人：环境方 / A 线 |
| 真实 MCP 客户端/部署环境 | **无**（隔离 ASGI/JSON-RPC 测试不等于真实部署） | 待验；责任人：环境方 / A3 |
| 真实浏览器走查 | **无授权浏览器会话**（组件/mock 测试不等于真实登录走查） | 待验；责任人：发布负责人 / C5 / 前端 |
| 回滚权限 / 快照 / 恢复窗口 | **未授权、未提供**（`恢复对账.md` 为待验模板） | 待验；责任人：发布负责人 / 运维 |
| 开关默认值 | 代码默认均为 `False`：`ENABLE_AI_APPLICATIONS`、`ENABLE_AI_APP_DESIGNER`、`ENABLE_OPEN_API_DOMAIN_PORT`、`ENABLE_KNOWLEDGE_DRAFT`、`ENABLE_SEMANTIC_RELEASE`、`ENABLE_ONTOLOGY_MODELING`、`ENABLE_OPS_METRICS`、`ENABLE_GOV_QUALITY_SCAN`、`ENABLE_ANSWER_SAMPLES`、`ENABLE_CHAT_ANALYSIS`（`backend/app/config.py`） | 正式验收需明确逐项开关取值并记录 |

> **隔离边界**：本单只使用 5434 的独立测试库 `qa_metadata_test_v152_r18` 跑预演测试；**未连接 5433 生产库、未写业务源、未改生产配置**。

## 3. 开放 PR / 同批在途（只读快照）

`gh pr list --state open`（2026-12-27 实测）：

| PR | 分支 | 内容 | 状态 |
|---|---|---|---|
| #336 | `feat/v152-r12` | R12 CI 独立门禁与基线核验 | OPEN（未合并） |
| #335 | `feat/v152-r13` | R13 RULE 候选转业务规则草稿 | OPEN（未合并） |
| #334 | `feat/v152-r15` | R15 本体草稿三入口与发布一致性复核 | OPEN（未合并） |
| #333 | `feat/v152-r19` | R19 语义识别率与两库实机腿 | OPEN（未合并） |

- **R14**（`../v152-r14`）与 **R16**（`../v152-r16`）工作树已有归档，但摘要仍含占位符（`@@COV@@` / `__TEST_SECTION__`），**在跑未收口**，其结论不作正式引用，仅在证据索引标 `in_progress`。
- **R17** 无归档/无交接件 ⇒ `missing`，正式题批准与真值未就绪。
- 同批其它工作树（`v152-r20` 等）不在本单读范围。

## 4. 可复用材料（20 包归档 + 既有手册）

> 全部为**合并前 SHA 的隔离证据**（除另有注明）；代码内容已随合并进入 `fe2fe77e`，但证据 SHA 不同，按「同 SHA 同输入可复用」纪律**只能作先验/对照，不能替代同 SHA 正式联验**。明细见 `evidence-index.csv`。

| 归档 | 关键交付物 |
|---|---|
| `Harness/changes/2026-12-27-v152-app-01/` | `deliverables/designer-resume.json`、`rule-publish.md` |
| `...-app-02/` | `deliverables/access-trace.csv`、`run-links.csv`、`run-samples.json`、`identity-samples.md` |
| `...-chat-01/` | `deliverables/card-fixtures.json`、`sample-auth-evidence.json`、`scope-redaction.md` |
| `...-chat-02/` | `deliverables/drill-trace.json`、`report-recovery.md`、`message-trace.json`、`query-trace.json` |
| `...-gov-01/` | `deliverables/quality-links.csv`、`L3-trace.csv`、`L3-exceptions.md`、`scan-replay.md` |
| `...-int-01/` | `deliverables/query-contract.json`、`boundary-diff.csv`、`consumer-inventory.md` |
| `...-int-02/` | `draft-contract.json`、`projection.csv`、`boundary-decision.md`（迁移 `0233`） |
| `...-int-03/` | `artifacts/approved-roster.csv`、`mode-results.csv`、`L2-trace.csv`、`L2-exceptions.md`、`issues.md` |
| `...-int-04/` | `deliverables/run-contract.json`、`source-map.csv`、`responses-contract.json`、`degradation-samples.json` |
| `...-int-05/` | `two-apps-three-ends.csv`、`revocation.md`、`permission-replay.csv`、`identity-samples.csv` |
| `...-int-06/` | `dialect-execution-record.csv`、`pg-reference-digests.json`、`handover-int06.md` |
| `...-int-07/` | `permission-matrix.csv`、`G1.md`、`J04-decision.md`、`prod-pending.md` |
| `...-int-08/` | `matrix.csv`、`rounds.json`、`restore.md`、`baseline-diff.csv` |
| `...-ont-07/` | `tools/capture_*.py`、画布/关系键/回读隔离证据 |
| `...-ont-08/` | `modeling-trace.json`、`candidate-score.csv`、`tools/` |
| `...-ont-09/` | `batch-recovery.json`、模板两类一边/JOIN 边界 |
| `...-ont-10/` | `draft-contract.md`、`draft-release.json`、`projection-check.csv`、`L2-handoff.csv` |
| `...-ops-01/` | `deliverables/metric-diff.csv`、`feedback-trace.json`、`export-auth-evidence.json`、`app-event-fields.json` |
| `...-ops-02/` | `deliverables/probe-state.csv`、`alert-receipts.md`、`thresholds.md`、`fault-drill-v152.json` |
| `...-rule-01/` | `deliverables/rule-review.json`、`replica-check.csv`、`c4-rule-review-sample.json`、`a4-stable-version.json` |
| `Harness/changes/2026-12-23-v15-batch-handover/` | `HANDOVER.md`、`MANUAL-VERIFY.md`、`LOCAL-VERIFY.md`、`AI-APPS-MANUAL.md`、`AI-MODELING-MANUAL.md` |

**同批交接件（只读）**：
- R12（PR #336）：`gate-runs.csv` / `baseline-diff.md` / `summary.md` —— 当前候选 `fe2fe77e` 必需检查 failure：`test_v152_r4_batch_recovery.py::TestR4Concurrency::test_同摘要并发确认幂等不重复`（201/409）；R12.C07 待验阻断签收。
- R13（PR #335）：`approved-rules.json`（`rules: []`，无业务授权）、`L2.02-browser-receipt.md`（待验）、`candidate-map.csv`。
- R15（PR #334）：`L2-handoff.csv`、`draft-audit.csv`、`projection-replay.csv`；真实浏览器与 L2.03–05 联合签认待验。
- R19（PR #333）：`dialect-execution-record.csv`（PG 15 PASS 复用 / Oracle 15 待验 / MySQL 15 待验）、`semantic-accuracy.csv`（确认语义集空 ⇒ unknown）、`handover-r19.md`。

## 5. 差异清单（与基准 `origin/main`）

| 类别 | 是否变化 | 说明 |
|---|---:|---|
| 业务代码（`backend/app` 非测试、`frontend/src` 非测试） | 否 | R18 不直接修业务代码 |
| 迁移（`backend/alembic/versions/`） | 否 | head 仍 `0233` 单头 |
| CI 工作流 / `baseline.csv` / 保护规则 / 阈值 | 否 | 未动 |
| 现有测试断言 | 否 | 未改既有断言 |
| 新增测试文件 | **是（1 个 unit 文件）** | `backend/app/tests/unit/test_v152_r18_ledger_guard.py`（+7 节点，交 B5 判定基线重算） |
| 新增归档工具 | **是（仅归档内）** | `Harness/changes/2026-12-27-v152-r18/tools/validate_ledger.py` |
| 归档文档 / 台账 / 证据 | **是（仅新增）** | `Harness/changes/2026-12-27-v152-r18/` |

## 6. 第一处与预期不符的位置

1. **无授权隔离环境**：R18 首波预期可准备独立部署、真实身份与浏览器走查，但实际仅有共享容器（5173/8000）与隔离测试库（5434），无 R18 专用部署 SHA/镜像/账号 ⇒ 正式 L1/L2/L3 走查只能记**待验**，本轮仅交可执行台账与预演证据。
2. **业务批准为 0**：R17 未交（无归档）；R13 `approved-rules.json` `rules=[]`；A5 `approved-roster.csv` 40 题批准 0/40、12 项争议未裁 ⇒ L1.01 的「已发布规则」、L2.04 的正式规则绑定与 L2.06/G2 均不能签通过。
3. **当前候选必需检查 failure**：R12 `gate-runs.csv` 记录 `fe2fe77e` 的必需 check `161141328639` exit 1 `NEW_FAILURES`（`test_同摘要并发确认幂等不重复` 201/409）⇒ G1/C07 冻结建议必须为**不建议冻结**。
4. **同批交接件未收口**：R14/R16 摘要仍有占位符（在跑）；R17 缺失；R12/R13/R15/R19 均为 OPEN PR 未合并 ⇒ 只读参考，不复制结论。
5. **R19 三库缺口**：Oracle/MySQL 获准隔离实例缺失（各 15 条待验），确认语义集为空（识别率 `unknown`）⇒ G3 不能通过。
6. **R20 四组性能/12 份记录未交**：INT-08 已有阻塞登记（四组隔离服务不足、无冻结三轮 CI 权限）⇒ G1 不能通过。
7. **任务书 §5 命令与本地约定差异**：任务书示例 `uv run pytest`；本地按工作树/仓库纪律改为 `.venv/bin/python -m pytest` + `python3 ~/.qa-tools/qa_pytest_lock.py` 互斥锁 + 显式导出 `TEST_DATABASE_URL`/`TEST_NEO4J_URI`（见 `verification.md`）。
8. **R18 归档目录起始不存在**：无现成 R18 交接件，按任务书 §6 从零建立六件套 + 台账 + 证据索引。

## 7. 依赖不足与解锁人

| 缺口 | 解锁人 | 说明 |
|---|---|---|
| 隔离部署/镜像/回滚窗口/快照 | 发布负责人 / 环境方 | 解锁 T02 真实登录、T03–T05 正式走查、T08 演练 |
| 真实身份账号（组织 A/B、管理员两名、普通/撤权、治理、审计） | D1 / 业务负责人 | 解锁 T02/T04/T05 |
| 真实模型凭据 | 环境方 / A 线 | 解锁 L2.01 真实建模、L1.05 真实回答 |
| 真实 MCP 客户端/部署环境 | 环境方 / A3 | 解锁 L1.05 MCP 回执 |
| 业务批准 40 题 / 12 项争议裁定 / 正式规则发布 | 业务负责人 / 法务合同 / 采购 / 安全 / 独立授权人 | 解锁 L1.01/L2.04/L2.06/G2 |
| Oracle/MySQL 隔离实例 + 确认语义集 | DBA / A5 / 业务负责人 | 解锁 G3 三库与语义识别率（R19） |
| 四组性能隔离实例 / 冻结三轮 CI 权限 | 环境方 / B5 / 发布负责人 | 解锁 G1/R20/R12.C07 |
| 修复 `test_同摘要并发确认幂等不重复` 或书面裁决 | C3/ONT-09 / B5 | 解锁当前候选必需检查转绿与新 SHA 冻结 |
