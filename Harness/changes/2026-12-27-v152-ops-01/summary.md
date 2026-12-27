# 变更：2026-12-27-v152-ops-01（V1.5.2 第 2 批 · D3 OPS-01 + R11 应用运营）

- **包号**：D3 · OPS-01 运营统计、反馈与重放（P0 · 第 2 批）
- **分支**：`feat/v152-d3`（worktree `.worktrees/v152-d3`）；**本地提交，未 push / 未开 PR / 未合并**
- **基线**：`a625768c`（`origin/main`，已含第 1 批 A1/A2/D1 合并）
- **迁移**：**零迁移**（head 仍 `0233` 单一 head）
- **开关**：未新增；沿用 `ENABLE_OPS_METRICS`（默认关）
- **隔离环境**：PG `5434/qa_metadata_test_v152_d3`、Neo4j `7688`；未触碰生产/共享库
- **协议版本**：反馈追踪 `ops01-feedback-trace/v1`；导出权限 `ops01-export-auth/v1`；应用事件字段 `ops01-app-event-fields/v1`（R11）；上游 `chat01-card/v2` + `int04-run-contract-v1`

## 1. 一句话结论

把 OPS-01 的**降级口径**从「缺语义发布号」代理改为**执行侧显式降级契约**（历史未知单列、不误报），
补齐**同权限导出**（复用 `OpsScope`、下载时重验、取件前撤权即失效）与**反馈 → 问题 → 原题**的
脱敏追踪标识（交 B4 按 `answer:<executionId>` 回链）；并用失败断言先暴露「重复提交反馈每轮重复扫描」
差异后做最小修复。交付 `metric-diff.csv`、`feedback-trace.json`、`export-auth.md`。
**R11 应用运营（APP-02 增补，P1 单列）**：先交事件字段规范 `app-event-fields.json`
（消费 `appKey/versionNo/sessionId/runId/executionId` + A3 显式降级），验证重复渲染 / 恢复不增计运行、
重放保留新旧关联（`replayOfCaseId` / `replayExecutionId` + trace 双向），未在首页重复采集用量、未建应用会话存储。

## 2. 复用 / 实际修改

### 2.1 复用（零改动）
- `ops_metrics` 聚合骨架、指标字典 SSOT、零分母无数据、问答量/Token 去重口径；
- 反馈闭环（导入 / 归因 / 裁定 / 审批 / 重放 / 关闭 / 对比 / 正式分母）；
- `ai_application_run.result`、`answer_feedback`、`session_message`、`session_token_usage`（只读事实源）；
- GOV-01 `object_key` 的 `answer:<id>` 格式（不修改 GOV-01 端点/表）；
- 前端三个页面与 `useTablePagination()`、`downloadBlob`；既有 22 条 ops 集成 + 19 条 ops 单测（扩展而非重写）。

### 2.2 实际修改
- **后端**：`services/ops_metrics/{facts,aggregate,vocabulary,service}.py`（显式降级、未知单列、
  导出 CSV、字典说明）、`api/v1/ops_metrics.py`（`GET /export`）、`domain/ops_metrics_schemas.py`、
  `services/ops_feedback/{service,trace}.py`（执行号级导入去重修复 + trace 服务）、
  `api/v1/ops_feedback.py`（`GET /cases/{caseId}/trace`）、`services/ops_feedback/comparison.py`；
- **前端**：`types/{opsMetrics,opsFeedback}.ts`、`api/{opsMetrics,opsFeedback}.ts`、
  `components/ops/{OpsMetricsPanel,OpsFeedbackPanel}.tsx`（导出按钮 / 降级未知指标 / 追溯弹窗）、
  `i18n/{zh-CN,en-US}.ts`；
- **测试**：`integration/test_v15_ops_01_ai_ops.py`（+5 用例，含 R11）、`unit/test_v15_ops_01_metrics.py`（+4 用例）、
  `integration/test_governance_write_route_auth.py`（路由登记）、
  `src/api/__tests__/opsMetrics.test.ts`、`src/pages/__tests__/v15_ops_01.test.tsx`、
  `frontend/e2e/v152-ops-01.spec.ts`（新增浏览器用例）；
- **归档**：本目录六件套 + `deliverables/{metric-diff.csv,feedback-trace.json,export-auth.md,export-auth-evidence.json,app-event-fields.json,v152-ops-01-e2e-evidence.json,v152-ops-01-trace.png}`。

## 3. 验证结论（详见 `verification.md`）

- 后端单元 + 开关两态：**55 passed**，exit 0；集成文件 27 例（含 R11）**27 passed**（全量组合 R2 里确认）；
- 全量组合（unit + integration + 相邻回归）：**232 passed**，exit 0（164.96s；详见 `verification.md` §2.3）；
- 前端：定向量 **24 passed** exit 0；`npm run build` exit 0；全量覆盖 **350 files / 3456 tests passed**，
  exit 0（Funcs 81.82% / Stmts 88.04% / Branch 82.64% / Lines 88.04%，摘要无 `Errors` 行；最终复跑 `/tmp/v152_d3_cov3.log`）；
- 浏览器用例（Playwright，隔离 Vite 5174 + 浏览器层 mock）：**3 passed** exit 0；
- 迁移：`alembic heads` = `0233 (head)`（单一 head）；`git diff --check` 干净。

## 4. 真实阻塞 / 待验（如实登记，不代签）

| 阻塞 | 现状 | 责任人 | 复跑条件 |
|---|---|---|---|
| **B4 整改回链联调** | 已交 `feedback-trace.json`（协议 + `answerObjectKey` + 拒绝样例）；B4 属第 3 批未启动 | B4 · GOV-01 | B4 启动后消费同一对象键并回执 |
| **A5 正式评分消费 `degradation*`** | 口径与 `metric-diff.csv` 已交；A5 第 3 批未启动 | A5 · INT-03 | A5 接收并回执 |
| **真实全栈浏览器走查**（菜单进入 / 窄屏 / 键盘 / 真实身份） | 共享 5173 为既有容器；e2e 已用隔离 Vite + mock 跑通跨组织用例；真实栈走查未跑 | 本包 / 前端负责人 | 起隔离前后端栈 + 真实身份 |
| **生产环境验证 / 灰度** | 本包不触碰生产 | 发布负责人 | 灰度窗口 + 开关审批 |
| **CI 基线节点数重算** | 无新增后端 integration 文件；节点数增加（交 B5） | B5 · INT-08 | 合并后按 P0-06 流程重算；未改 `baseline.csv` |
| **R11 真值接 A3 R1/R2** | 事件字段规范已交；A3 未合并 | A3 · CHAT-02 | A3 交 `query-trace.json` / R1/R2 回执后按同运行号对账；P1 不阻塞 P0 |
| **R11 权限接 D2 R5** | 已用 D1 真实 Bearer 前置验证；D2 R5 未合入 | D2 · INT-05 | D2 交 `permission-replay.csv` 回执后复跑导出/重放权限 |
| **R11 质量状态等 B4** | `feedback-trace.json`（含重放样例）已交 | B4 · GOV-01 | B4 返回问题状态后回填；不等待 B4 整包 |

## 5. 分别判断（不代签）

| 维度 | 结论 | 依据 |
|---|---|---|
| **可合并** | 是（本地分支自测通过；待负责人 review / push） | `verification.md`；未 push/合并 |
| **可联调** | 是（A1/A2/D1 已接入校验；B4/A5 待其启动） | 显式降级字段、A2 反馈入口、D1 真实 Bearer 撤权 |
| **可验收** | **条件通过（隔离）**：C01–C09 逐条有真实断言；真实全栈浏览器与 B4/A5 回执待验 | `tasks.md` §2；未签 G3/G5 |
| **可启用** | **否**：`ENABLE_OPS_METRICS` 默认关；生产灰度未审批 | 开关默认关；未触碰生产 |

## 6. 交付物路径

| 交付物 | 路径 |
|---|---|
| 指标口径差异（旧代理 vs 显式） | `deliverables/metric-diff.csv` |
| 反馈追踪标识（交 B4 / A5） | `deliverables/feedback-trace.json` |
| 导出权限与撤权证据（交 D1） | `deliverables/export-auth.md` + `deliverables/export-auth-evidence.json` |
| R11 应用运营事件字段规范（交 B4/A3/A6/D2） | `deliverables/app-event-fields.json`（`ops01-app-event-fields/v1`） |
| 浏览器用例证据（mock） | `deliverables/v152-ops-01-e2e-evidence.json` + `v152-ops-01-trace.png` |
| 六件套 | `baseline.md` / `design.md` / `tasks.md` / `verification.md` / `rollback.md` / `summary.md` |

## 6.1 R11 应用运营结论（P1 单列）

| 判定 | 结论 | 依据 |
|---|---|---|
| 事件字段规范先交 | ✅ 已交 `app-event-fields.json`（字段、来源、去重、拒绝样例、成功/重放样例） | `design.md` §7；测试落盘 |
| 重复渲染 / 恢复不增计运行 | ✅ 通过：两次读 summary/executions/export 结果一致，运行行数 2→2 | `test_R11_应用事件字段与重复读取不增计_重放保留新旧关联` |
| 重放保留新旧关联 | ✅ 通过：同 `sampleKey` + `replayOfCaseId` / `replayExecutionId` + trace 双向 + 对比 delta；正式分母仍 1 | 同上 + `feedback-trace.json` `replaySample` |
| 边界（首页 / 会话存储） | ✅ 未改首页、未建应用会话存储、未重复采集用量 | `git diff --stat`（零首页/存储改动） |
| 真值接 A3 R1/R2、权限接 D2 R5、质量等 B4 | ⏳ 待联（不阻塞 P0） | §4 待验表 |

## 7. 提交列表

| 提交 | 内容 |
|---|---|
| 代码提交 `23a8562e` | `feat(ops01): V1.5.2 显式降级口径、同权限导出、反馈追踪与 R11 应用运营` |
| 归档提交 | `docs(ops01): V1.5.2 归档与交付（metric-diff / feedback-trace / export-auth / app-event-fields）` |

> ⚠️ **未 push、未开 PR、未合并** —— 由主控统一处理。
