# OPS-01 基线（baseline）· V1.5.2 第 2 批

- **包号**：D3 · OPS-01 运营统计、反馈与重放（P0 · 第 2 批）
- **分支 / worktree**：`feat/v152-d3` / `.worktrees/v152-d3`
- **实际 HEAD（基线）**：`a625768c`（`origin/main` = V1.5.2 第 1 批已合并：A1 `7c16ff65`、A2 `c136c622`、D1 `f7ad5317`、B1 `2eeb3e91`、B5 `a625768c`）
- **迁移头**：`0233 (head)`（单一 head；本包**零迁移**，未新增/未修改 alembic 版本文件）
- **开关**：`ENABLE_OPS_METRICS`（默认关；路由始终注册，关闭时端点 404）
- **隔离环境**：
  - PostgreSQL `localhost:5434` / `qa_metadata_test_v152_d3`（`qa-pg-a1`，可销毁专用库；**未碰 5433 生产库**）
  - Neo4j `bolt://localhost:7688`（`qa-neo4j-test`）
  - 后端 `backend/.venv/bin/python`；测试串行经 `/tmp/qa_pytest_lock.py`
  - 前端 `frontend`（worktree 内构建/测试）
- **角色**：`admin`（全量运营读面 + 反馈闭环读/写）；受限运营账号（非 admin，仅本人执行）；真实 Bearer（DB `users` / `user_roles` / `user_sessions`，撤角色 / 吊销会话即时生效）

## 1. 依赖与在途状态（V1.5.2）

| 依赖 | 状态 | 本包消费的东西 |
|---|---|---|
| A1 · INT-04（`7c16ff65`，已合并） | 已就绪 | `ai_application_run.result.runContract.degradation.{degraded,reasons,known}`（显式降级）；`runId` / `executionId` 关联 |
| A2 · CHAT-01（`c136c622`，已合并） | 已就绪 | `answer_feedback`（迁移 0227）反馈入口按 `executionId` 落库；`chat01-card/v2` 协议字段 |
| D1 · INT-07（`f7ad5317`，已合并） | 已就绪 | 真实 Bearer 身份与撤权语义（权限矩阵 `permission-matrix.csv`）；受限 / 管理员 / 撤权样本 |
| B4 · GOV-01（V1.5.2，第 3 批） | **未启动** | 本包先发脱敏反馈标识（`feedback-trace.json`）与 `answer:<executionId>` 对象键；整改回链（问题号 → 反馈 / 原题）**登记待联** |
| A6 · APP-02（V1.5.2 第二批增补，`fac5c55f` 基线） | **并行接入**（未合并） | R11 应用运营：消费 `appKey / versionNo / sessionId / runId / executionId` 与 A1/A3 显式降级；先交事件字段规范 `app-event-fields.json` |
| A3 · CHAT-02 R1/R2（第二批，未合并） | **待联** | 真实真值（采购 60 / 甲 30 / 生产 73.33%）接 A3 R1/R2 回执；D3 只给统计口径与样本 |
| D2 · INT-05 R5（第二批，未合并） | **待联** | 导出与重放权限接 R5（权限回执）；本包已用 D1 真实 Bearer 撤角色 / 吊销会话做前置校验 |

## 2. 起点已满足项（复用，不重写）

| 能力 | 位置 | 本包处置 |
|---|---|---|
| 运营指标聚合（问答量去重 / Token 逐次 / 零分母 / 失败分类 / 明细可复算） | `services/ops_metrics/{vocabulary,facts,aggregate,service}.py` | **复用**；仅替换降级口径 + 新增导出/未知单列 |
| 反馈闭环（导入幂等 / 归因 / 裁定 / 审批 / 重放 / 关闭 / 版本对比 / 正式分母） | `services/ops_feedback/{service,comparison}.py` + `api/v1/ops_feedback.py` | **复用**；补导入去重差异（执行号级）+ 追踪标识 |
| 运营 / 反馈端点与开关两态 | `api/v1/{ops_metrics,ops_feedback}.py` | **复用**；新增 `/ops-metrics/export`、`/ops-feedback/cases/{caseId}/trace` |
| 前端运营与反馈面板 | `components/ops/{OpsMetricsPanel,OpsFeedbackPanel}.tsx` | **复用并扩展**（导出按钮、降级未知指标、追溯弹窗） |
| 质量台账对象键 `answer:<executionId>` | `services/gov_quality/object_key.py`（GOV-01 已合并） | **复用**（不修改 GOV-01 端点/表） |
| 既有测试 | `test_v15_ops_01_ai_ops.py`（22 例）、`unit/test_v15_ops_01_metrics.py` | **扩展**（优先放既有文件，未新增后端测试文件） |

## 3. 起点差异表（对照任务书 §4 C01–C09）

| 编号 | 处置 | 起点状态 | 本包动作 / 责任 |
|---|---|---|---|
| OPS-01.C01 | 复 | 已有实现 + 有效证据（问答量去重 / Token 逐次 / 取消独立） | 回归引用（受影响：降级分类改动 → 重跑） |
| OPS-01.C02 | 改 | 降级按 `semantic_release_id IS NULL` 代理口径会高估；历史未知未单列 | **改**：读 A1 显式降级契约，历史未知单列 `degradationUnknownCount` |
| OPS-01.C03 | 验 | 成本一致性在运营侧已覆盖；模型默认值属 A 线（既有 `test_v14_d04_model_defaults.py`） | **验**：本批复跑引用；不改模型配置面 |
| OPS-01.C04 | 联 | 已有重复导入 / 未批回放 409；A2 已合并 | 补重复提交同一反馈的执行号级去重差异断言 + 修复；联调 A2 证据 |
| OPS-01.C05 | 改 | 已有首个失败保留 / 责任包 / 重放；缺反馈 → 问题 → 原题的可追溯标识 | 新增 trace 端点 + B4 回链对象键 |
| OPS-01.C06 | 改 | 受限账号明细已收窄；**导出端点缺失** | 新增同权限导出端点（复用 OpsScope、下载时重验）+ 跨组织 / 撤权用例 |
| OPS-01.C07 | 复 | 403 / 404 已覆盖；缺「未知降级不当成功」 | 显式口径下历史未知单列（不推断为降级、不冒充成功） |
| OPS-01.C08 | 联 | 关开关 404、数据/审批历史保留已覆盖 | 扩展导出端点 404 + 恢复后正例 / 无副作用 |
| OPS-01.C09 | 联 | 重复导入 / 新模型复测 / 新旧对比已覆盖 | 补「反馈与用量分开去重」断言；联调 A2 反馈表 |

### R11 应用运营（APP-02 增补，P1 单列）

| 项 | 起点状态 | 本包动作 / 责任 |
|---|---|---|
| 事件字段规范（`appKey/versionNo/sessionId/runId/executionId` + 显式降级） | 缺独立字段表（降级在 A1，运行键散落） | **补**：`deliverables/app-event-fields.json`（协议 `ops01-app-event-fields/v1`）+ `ExecutionFact`/明细/导出/对比新增 `runId` |
| 重复渲染 / 恢复不增计运行 | 读侧按 `execution_id` 去重，未专门验证 | **验**：重复 GET summary/executions/export 结果一致、运行行数不增（R11 用例） |
| 重放保留新旧关联 | 已有 `replayOfCaseId` / `replayExecutionId` / 对比 | **补**：trace 暴露双向关联 + `feedback-trace.json` 重放样例 |
| 真值接 A3 R1/R2 / 权限接 D2 R5 / 质量状态等 B4 | 上游未合并/未启动 | **待联**（P1，不阻塞 P0 独立开发）；事件字段与拒绝样例已交 |
| 首页重复采集用量 / 应用会话存储 | 越界项（禁止） | **未做**：未改首页、未建应用会话存储；OPS-01 只读既有 `ai_application_run` / `session_*` |

## 4. CI 基线影响
- **后端新增测试文件 = 0**（仅扩展 `test_v15_ops_01_ai_ops.py`、`unit/test_v15_ops_01_metrics.py`、
  `test_governance_write_route_auth.py` 的路由登记）⇒ 后端分片/节点数变化需由 B5 重算节点计数，**增量
  integration 文件数不变**；本包**未改** `baseline.csv` / 分片清单。
- **前端新增测试文件 = 1**：`frontend/e2e/v152-ops-01.spec.ts`（浏览器层 mock 的跨组织用例；
  已用隔离 Vite 5174 + Playwright 跑通 3 例，见 `verification.md`），另扩展
  `src/api/__tests__/opsMetrics.test.ts`、`src/pages/__tests__/v15_ops_01.test.tsx`；
  前端测试不在后端 CI 分片基线内。
