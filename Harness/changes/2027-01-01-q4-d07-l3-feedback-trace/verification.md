# Q4-D07 · verification ｜ L3 反馈、复测与问题双向追踪

**候选**：基点 `e3047a57`（main）+ 本分支改动（`backend/app/api/v1/business_rules.py`、`backend/app/tests/integration/test_v15_rule_01_rule_lifecycle.py`、本包 `Harness/changes/2027-01-01-q4-d07-l3-feedback-trace/`）
**环境**：隔离库 `localhost:5434/qa_metadata_test_q4d07`（alembic 0235，5433 只读克隆）+ 完整 ASGI API 链路 + 真实 DB 身份 Bearer + 真实前端契约测试（vitest jsdom）
**结果**：14 行 = **通过 11 / 失败 3（行 3、4、10）/ 待验 0 / BLOCKED 0**；外部/签认项单列待验（`deliverables/pending-items.md`）

## 1　逐行实测读数（证据：`evidence/row_*_*.json`）

| 行 | 结果 | 实际读数（关键） |
|---|---|---|
| 1 | 通过 | 真实应用查询：`executionId=134bab30-a3c1-41a0-a7c5-bded1b5cce69`、`runId=043fc826-6569-4704-b11e-b14d292cb043`、`sessionId=53e3f172-c450-43a5-b5f9-b570d8bfab12`、`versionNo=1`、`manifestDigest=0d9adca7…`、规则 `PROCUREMENT_LINE_JUDGEMENT@1`；错答 3 行 110 件（`A:PO01:10`、`A:PO02:10`、`A:PO04:10`）vs 真值 2 行 60；注入 `A:PO02:10.receipts` 60→10（隔离副本、已标注、不计正式评分） |
| 2 | 通过 | 2 次 `POST /answer-feedback` 均 201（id 1/2）；导入后 `ops_feedback_case` 1 行（caseId=1，feedbackId=1，executionId 一致）；二次导入 scanned=0；非 admin ingest/detail/attribution 403；自报 actor 422 |
| 3 | **失败** | trace 200：`caseId=1 → feedbackId=1 → executionId=134bab30… → runId=043fc826…`；`backLink.path=/data-quality?tab=governanceQuality&objectKey=answer%3A134bab30…&versionKey=exec%3A134bab30…&executionId=134bab30…&caseId=1`；但 `GET /issues?objectKey=answer:<exec>&versionKey=exec:<exec>` = `[]`（全量 443 条问题中仅 wiki 结论 `answer:D07-PAGE-A#60`）；`trace.linkedIssues=[]` ⇒ **D-Q4D07-01** |
| 4 | **失败** | `confirm-link` 负例：非 admin 403、缺 caseId 422、案件不存在 404、executionId 不一致 422、非 answer 对象/版本不一致 422 `LINK_OBJECT_MISMATCH`，证据/事件零写入；同对象异版本 POSSIBLE/versionMatch=false 与正向可核 CONFIRMED 无真实对象可测 ⇒ **D-Q4D07-01** |
| 5 | 通过 | 非 admin trace 403（无标识泄露）；不存在案件 404；org B 过滤 owner-A 问题 = `[]`、`summary.totalVisible=2 == 列表 2`（无 totalAll/hiddenCount）；跨部门详情 404 无标题/版本/对象键/回链；无部门用户 list `[]`、totalVisible 0、详情 404；org A 用户可见 14 条且详情/回链精确 |
| 6 | 通过 | 真实 `/status`：postgresql up / neo4j down / milvus down / embedding up；进程内超时注入：milvus/neo4j down + 超时文案；ops-health live `siteStatus=abnormal`、unknown 探针 `index_latency/backup/service_version`（snapshot：`backup/service_version`），unknown 永不 normal；扫描批次 A/B/C/D：B 批次 `ASSET_OWNER=ERROR`、batch `PARTIAL`、既有问题保持 OPEN 且 closeEvidence=None、summary `categoryStates.ASSET_OWNER=ERROR` 且 byCategory 仍非 0；A/C/D 全类 OK/FINDINGS；10 条正反对照全部符合；443 键唯一；D 批 `created=0`、`refreshed=443` |
| 7 | 通过 | 四类指派 id：数据 issue#1（`class:D07-Q-BAD` DQ_RULE_DUPLICATE → d07-maint-data）、规则 issue#3（`class:D07-Q-RECUR` DQ_SCORE_LOW → d07-maint-rule）、本体 issue#241（`class:D07-OWNER-BAD` OWNER_MISSING → d07-maint-ontology）、知识 issue#443（`answer:D07-PAGE-A#60` → d07-maint-knowledge）；状态 IN_PROGRESS、详情 responsibleUser 持久化；非 admin 403 且未改；案件默认 attribution=null；非法归因 422；显式 DATA_QUALITY 进入 ATTRIBUTED；同键唯一 |
| 8 | 通过（含修复） | 规则 `D07_FEEDBACK_FIX_RULE` v1/v2/v3：createdBy=d07-ops、approvedBy=d07-maint-rule、publishedBy=d07-ops（审批/发布时间已落库，见 evidence）；无权限 create/update/approve/publish 全 403 且版本数不变；`GET /{code}/diff` 修复前 500（`defect_d_q4d07_02_diff_500.json`）→ 修复后 200；v2→v3 `changedRows=['overdue']` |
| 9 | 通过 | 复检问题 #246（`class:D07-RETEST-CLASS` OWNER_MISSING v1）：RESOLVED → 复检 STILL_HIT → IN_PROGRESS（保持开放）→ 修复（类补 dept A/user d07-maint-ontology + 数据集行恢复）→ 真实新会话重放 `runId=511d7936…`、`executionId=ded2adcc…`、`sessionId=e1cfff5e…`、真值 2 行 60、versionNo=1、digest 不变、规则 v1 不变 → 原运行哈希不变（`resultHash ` before==after）→ 重放登记 case 2（同 sampleKey，replayOfCaseId=1，原案 APPROVED 不变）、重复重放 409、officialSampleCount 不变 → 复检 NOT_HIT → CLOSED + closeEvidence |
| 10 | **失败** | 反馈→质量页回链参数解析精确、真实扫描问题详情回链 `issueId` 正确、事件流水 `INGESTED/ATTRIBUTED/APPROVED/REPLAY_REGISTERED` 与 case 2 `INGESTED`、审计可复核；前端组件 57 passed（回链过滤/深链/去反馈带 caseId/切换不串单/撤回清理）；但问题页→原运行不可达：扫描问题 `sourceRun=None`、`linkedIssues=[]`、`/issues?objectKey=answer:<exec>` = `[]` ⇒ **D-Q4D07-01** |
| 11 | 通过 | 问题 #3（DQ_SCORE_LOW）关闭证据后再次引入（评分 100→40）→ 扫描 `reopened=1`，同一 issueId 状态 OPEN，`occurrenceCount=5`，事件 `DETECTED → ACKNOWLEDGED → RECHECK_CLOSED → REOPENED`（保留前次整改）；重复反馈 201 + 重复导入 scanned=0 + 读 trace/详情后 `ai_application_run` 5→5，案件仍 2；重放独立计量：原 `(134bab30…, 043fc826…)` vs 新 `(ded2adcc…, 511d7936…)` 均在运营执行事实中独立成行 |
| 12 | 通过 | org B：可见 2（仅 owner B）、summary totalVisible=2、跨部门详情 404、过滤 `[]`、trace 403、replay 403、export 200 且不含执行 `134bab30…`、ops-metrics executions total=0、ops-health 403；撤权（`user_sessions.revoked_at` 吊销）前 issues/summary/detail/export 均 200 → 后 issues/summary/detail/export/trace/replay/深链过滤 **全部 401** 且响应无标题/版本/对象键/回链；组件级撤权清理 57 passed |
| 13 | 通过 | ops-health live unknown 探针（`backup`、`service_version`，另有前期 `index_latency`）不误报 normal、`siteStatus=abnormal`；扫描 ERROR 不记零（引用行 6）；无主问题 #444（`class:D07-OWNERLESS-ADMINONLY` OWNER_MISSING，owner=NULL）仅 admin 可见（200），user-a/user-b/user-none 过滤 `[]`、user-a 详情 404、非 admin 认领 403；owner 仍 NULL、无自动认领/派单；J07/J08 无新签认/裁定 ⇒ 待验（不认定已解决） |
| 14 | 通过 | 已提交 `deliverables/l3-14-rows-actual-table.csv`、`feedback-trace-graph.md`、`security-regression.{md,json}`、`before-after-diff.md`、`rejection-samples.csv`、`pending-items.md`、`defects-d07.md`、`handoff-d08-14rows.md`；`evidence/row_14_L3_06.json` 记录未决项单列、不代签 G1–G5 |

## 2　命令与退出码（原始日志在 `logs/`）

| 命令 | 退出码 | 日志 |
|---|---|---|
| `d07_setup_world.py` | 0 | `logs/setup_world.log` |
| `d07_provision_apps.py` | 0 | `logs/provision_apps.log` |
| `run_rows_01_02.py` | 0 | `logs/run_rows_01_02.log` |
| `seed_categories.py` | 0 | `logs/seed_categories.log` |
| `run_row06.py` | 0 | `logs/run_row06.log` |
| `run_rows_03_05.py` | 0 | `logs/run_rows_03_05.log` |
| `run_rows_07_08.py` | 1（预期失败点：diff 端点 500） | `logs/run_rows_07_08.log` |
| `repro_d_q4d07_02.py` | 0 | `logs/repro_d_q4d07_02.log` |
| `run_row08_continuation.py` | 0 | `logs/run_row08_continuation.log` |
| `run_row08_diff_strengthen.py` | 0 | `logs/run_row08_strengthen.log` |
| `run_rows_09_11.py` | 0 | `logs/run_rows_09_11.log` |
| `run_rows_12_13.py` | 0 | `logs/run_rows_12_13.log` |
| `run_row10_and_observations.py` | 0 | `logs/run_row10.log` |
| `frontend: npx vitest run (3 files)` | 0 | `logs/vitest_feedback_quality.log`（57 passed） |
| `ruff check app/api/v1/business_rules.py app/tests/integration/test_v15_rule_01_rule_lifecycle.py` | 0 | All checks passed |
| `pytest -q app/tests/integration/test_v15_rule_01_rule_lifecycle.py`（验证库 `qa_metadata_test_q4d07_verify`） | 0 | `logs/pytest_rule_lifecycle.log`（10 passed） |
| `build_report.py` | 0 | `logs/build_report.log` |
| `git diff --check` | 0 | 无输出 |

## 3　D-Q4D07-02 最小修复验证

- 复现（修复前）：`GET /api/v1/business-rules/D07_FEEDBACK_FIX_RULE/diff?from_version=1&to_version=2` → `TypeError: BusinessRuleService.versionDiff() got an unexpected keyword argument 'to_version'`（`evidence/defect_d_q4d07_02_diff_500.json`）。
- 修复：`backend/app/api/v1/business_rules.py` 第 277 行 `to_version=to_version` → `toVersion=to_version`；并补文件级 `# ruff: noqa: B008`（与 `gov_quality.py` 等 API 文件一致）。
- 回归：`backend/app/tests/integration/test_v15_rule_01_rule_lifecycle.py` 新增 `test_c11_version_diff_endpoint_returns_structure_diff`；整文件 10 passed；`ruff` 通过。

## 4　安全回归与自检

- 越权/撤权/无主/未知：见 §1 行 5/12/13 与 `deliverables/security-regression.md`、`rejection-samples.csv`（25 条拒绝样例，全部符合预期）。
- **共享 5433 零写入**：`evidence/shared_5433_readonly.json`：193 表逐表行数 before/after SHA-256 相同（`unchanged=true`）。
- **脱敏扫描**：`evidence/sanitization_scan.json`：全目录（含请求日志）无 JWT / API key / DB 口令命中（`clean=true`）；请求日志不记录 Authorization 头。
- **未改** i18n / 题签 / 争议 / 真值登记；未写业务源 Oracle/MySQL/Neo4j/Milvus；未 push/PR/合并。
- 失败现场保留：行 3/4/10 的失败与 D-Q4D07-01 复现证据完整保留，未改台账、未伪造通过。
