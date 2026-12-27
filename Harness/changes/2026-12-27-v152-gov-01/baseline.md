# B4 · GOV-01（V1.5.2 第 3 批）· Baseline / T01 差异表

- **包**：B4 · GOV-01｜质量问题与反馈、运行状态联查（V1.5.2 第 3 批 · P1）
- **任务书**：`docs/1220/QA_Harness_V1.5.2_Batch3/B_数据与语义/B4_GOV-01_质量问题与反馈、运行状态联查.md`（增补版）
- **总控**：`docs/1220/QA_Harness_V1.5.2_Batch3/00_总控与派单顺序.md`（增补版）
- **分支 / worktree**：`feat/v152-b4` / `.worktrees/baseline-13/.worktrees/v152-b4`
- **基线 HEAD**：`e3729816`（`origin/main`，含第 1、2 批 16 包合并）
- **代码提交**：`7aaf5be5`（`feat(gov01): V1.5.2 B4 — 质量台账受权回链、问题详情与复检口径修正`）
- **迁移头**：`0233`（单头；本包**未新增 / 未修改**迁移）
- **日期**：2026-12-27

## 1. 环境与角色（隔离）

| 项 | 值 |
|---|---|
| PostgreSQL | 5434 / `qa_metadata_test_v152_b4`（独立库；**未触碰 5433 `qa_metadata`**） |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688` |
| 开关 | `ENABLE_GOV_QUALITY_SCAN`（默认关，测试夹具打开）· `ENABLE_OPS_METRICS`（默认关，联验夹具打开） |
| 角色（stub） | `admin`（`X-User-Roles: admin`）· `reader-a`（`user`, `dept-a`）· `reader-b`（`user`, `dept-b`） |
| 角色（真实 Bearer） | `seedUserWithSession(roleCode="user")` + `Organizations(code=dept-b4-*)` + `revokeAllSessions` |
| 前端 | `vitest run` / `vitest run --coverage` / `tsc --noEmit` / `npm run build` |

## 2. 依赖交接物核验（#327 实际合入状态等）

| 依赖 | 实际合入（`origin/main`） | 核验结论 |
|---|---|---|
| **#327 D3 · OPS-01** | `a5ec2506 feat(ops01): V1.5.2 D3 — 运营统计、反馈与重放 + R11 (#327)`（**已合入**） | 候选 `fb8d0723` 只是 PR 内归档提交；正式联验按 `a5ec2506`。`GET /api/v1/ops-feedback/cases/{caseId}/trace` 存在（`ops01-feedback-trace/v1`）。实读结论见 `design.md` §2 / `deliverables/quality-link-trace-sample.json` |
| **#316 D4 · OPS-02** | `ecfdb9a9`（已合入） | 五态 / 13 探针 / 快照过期 unknown；复用其测试与 `probe-state.csv`，未改其代码 |
| **#303 原 GOV-01** | `b2b5fa63`（已合入） | 七类规则、去重、复检、计数不泄露、扫描开关：**全部复用** |
| #320 A3 / #328 A6 | `d0145e1c` / `eb524474` | `runId` / 运行关联 / `analysisTarget` 字段口径已消费（`ai_application_run.run_id`） |
| #323 C2 / #324 C3 / #325 C4 | `22e4af2b` / `1e8be3a0` / `bc5c2284` | 仅作为对象键 / 版本键上游口径，本包未改其代码 |
| #326 D2 | `330253cb` | 权限矩阵；本包仅复用 owner-based ACL 口径 |

## 3. T01 差异表（§4 验收矩阵 + 增补版增量）

| 行 | 现状（来源） | 判定 | 本包处置 | 责任人 |
|---|---|---|---|---|
| 七类规则 + 去重键 `(object_key, rule_key, version_key)`（C01/C06/C09） | `services/gov_quality/checks.py` / `scanner.py`；`test_v15_gov_01_quality_linkage.py` 14 例（#303） | 已满足（复用） | 不重写；本包回归 19 passed | B4 |
| 未运行/出错 ≠ 零问题（C03） | `categoryStates` 四态；前端 `—` / 「未检查」/「检查出错」 | 已满足（复用） | 不重写；新增超时复检测试样例 | B4 |
| 计数与明细同尺 / 404 不泄露（C04/C07） | `visibility.py` owner-based ACL | 已满足（复用） | 回链过滤 `objectKey/versionKey` **先过同一可见性查询** | B4 |
| 复检关闭有证明 / 复发保留历史（C05） | `scanner.recheckIssue`（RECHECK_CLOSED / REOPENED 事件） | 已满足（复用） | 不重写；补 **RESOLVED 复检仍命中** 差异 | B4 |
| 暂停新增扫描保留历史（C08） | `ENABLE_GOV_QUALITY_SCAN`（默认关，`POST /scan` 404，读端点照常） | 已满足（复用） | 不重写；回退验证引用 `test_c08_*` | B4 |
| 反馈 → 问题追踪（#327 trace） | `services/ops_feedback/trace.py`：按 `object_key == answer:<executionId>` 查 `linkedIssues` | **缺能力**：同对象命中不证明因果；未区分经确认 / 可能相关；同对象异版本会一锅端 | 新增 `gov01-quality-link/v1` 共享关联（`linkage.py`），trace 每条 `linkedIssues` 补 `relation/versionMatch/matchedBy`，`navigation.backLink` 交回链参数 | B4（与 D3 共用契约） |
| 问题页显示获准原运行/版本/责任人/原因/复检结果 | `GovQualityIssueRead` 无运行/复检/回链上下文；前端只有列表 + 操作按钮 | **缺能力** | `context.py` + DTO 扩展（详情端点）+ `GovernanceQualityIssueDetail.tsx` 抽屉 | B4 |
| 反馈页 → 质量页回链参数 | trace `navigation.qualityPath` 只有 `?tab=governanceQuality`（无参数）；质量页不读 query | **缺能力** | 质量页支持 `objectKey/versionKey/issueId/caseId`；后端 `GET /issues?objectKey=&versionKey=`；trace 返回 `navigation.backLink` | B4（回链参数） / **D3 消费反馈页链接（待 D3）** |
| 「认领/派单」责任人 | 前端以查询参数 `responsibleUser` 发送；后端只收 `responsible_user`（**静默忽略**） | **缺能力（已复现）** | 后端同时接受 `responsibleUser`（camelCase）并兼容旧 `responsible_user`；详情显示责任人 | B4 |
| 「已整改待复检」复检仍命中 | `recheckIssue` stillHit 不改 `RESOLVED` ⇒ 停在待复检（与 L3.04「仍错保持开放」不符） | **缺能力（已复现）** | stillHit 且 `RESOLVED` ⇒ 退回 `IN_PROGRESS` + `IN_PROGRESS` 事件 | B4 |
| 监控快照过期 / 扫描超时（L3.03） | OPS-02 `isStale` + `unknown`；GOV-01 `ERROR`/`NOT_RUN` 不关单 | 已满足（复用证据） | 不重写；引用并复跑相关用例 | D4 / B4 |
| 同权导出 / 取件前撤权（D3/D4 协核） | #327 `GET /ops-metrics/export` + `test_导出同权限_…` | 已满足（复用证据） | 复跑引用，不重写 | D3 / B4 核 |
| 降级 / 正常 / 失败 / 旧未知分列（D3/D4 协核） | #327 `explicitDegradation` + `test_显式降级口径_历史未知单列…` | 已满足（复用证据） | 复跑引用，不重写 | D3 / D4 |
| A5 原题 / 回放结果、J07 无主内容、J08 依赖未知 | A5 / D1 / D2 未交付到本 worktree | **被阻塞（待验）** | 保守隔离、不自动认领 / 不扩权；登记 `L3-exceptions.md` | A5 / D1 / D2 |
| 真实部署 / 真实身份安全走查 / 外部告警凭据 / 独立恢复窗口 | 环境无真实部署、无浏览器、无外发凭据 | **被阻塞（待验）** | 不伪造外部证据、不签 G1–G5 | 发布负责人 / 运维 / 安全 |

## 4. 本包不做的事（边界）

- 不新增 / 不修改 alembic 迁移（head 仍 `0233`）；不新增持久化表 / 唯一约束（回链复用现有 `objectKey/versionKey/evidence`）；
- 不改 D3 反馈页 UI（`OpsFeedbackPanel.tsx` 未改）；仅交回链参数并共用 `linkage.py`；
- 不按标题 / 数字匹配（`issueId` 仅作展示定位，不作关联键）；
- 不触碰生产、不 push / 不开 PR / 不合并 / 不代签 G1–G5；不改 `baseline.csv`；
- 不新增测试文件（后端 / 前端均补在既有文件），不重写既有七类规则 / 扫描 / 复检 / 导出 / 监控功能。
