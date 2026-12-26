# OPS-01 任务与验收矩阵（tasks）· V1.5.2 第 2 批

- **包号**：D3 · OPS-01 运营统计、反馈与重放（P0）
- **分支**：`feat/v152-d3`（worktree `.worktrees/v152-d3`，基线 `a625768c`，未 push / 未开 PR / 未合并）
- **协议版本**：反馈追踪 `ops01-feedback-trace/v1`；导出权限 `ops01-export-auth/v1`

## 1. 分步清单（T01 → Δ → T02～T08）

| 步骤 | 状态 | 结果 / 证据 |
|---|---|---|
| T01 建立差异表 | ✅ | `baseline.md` §3（C01–C09 起点状态 / 责任）；实际 HEAD `a625768c`、开关、隔离环境、迁移头 0233 |
| Δ 降级统计和同权导出 | ✅（浏览器项待验） | 显式降级口径（`facts.py::explicitDegradation` + `aggregate.py`）；`GET /ops-metrics/export`（`OpsScope` + 下载时重验）；trace 回链问题号；`metric-diff.csv`、`export-auth.md` |
| T02 定位断点并先交样例 | ✅ | `deliverables/feedback-trace.json`（协议 / 字段 / 成功样例 / 拒绝样例 / 当前可用范围）；显式降级与 A1 契约 `int04-run-contract-v1` 对齐 |
| T03 增量接入 | ✅ | 导出与页面共用 `OpsScope`；trace 导航；**先写暴露差异断言再最小修复**（重复反馈重复扫描 → `ingestFeedback` 加执行号排除）；`test_重复提交同一反馈不重复建案且用量不重复累计` 首轮 FAIL 后修复转绿 |
| T04 异常与恢复 | ✅ | 重复反馈 / 未批回放 409 / 修复重测 / 跨组织导出 / 取件前撤权（撤角色收窄、吊销会话 401）；空期间与取消；开关回退恢复 |
| T05 完整走查 | ⚠️ 部分（组件级 + 构建 + 浏览器 mock 用例；真实全栈走查待验） | 前端扩展 `OpsMetricsPanel` / `OpsFeedbackPanel`；`vitest` 组件测试 + `npm run build`；`e2e/v152-ops-01.spec.ts`（隔离 Vite 5174 + 浏览器层 mock，3 passed：管理员 / 受限跨组织视图与导出 / 追溯弹窗含刷新）；真实全栈从菜单走查单列待验 |
| T06 场景回归 | ✅ | 九行逐条见 §2；既有测试 + 新增断言，真实 PostgreSQL + 完整 API 链路 |
| T07 跨包联验 | ✅（B4 待回执） | `metric-diff.csv` 交 A5/D1/B4、`feedback-trace.json` 交 B4、`export-auth.md` 交 D1；A1/A2/D1 已合并自测，B4 第 3 批待联 |
| T08 回退与移交 | ✅ | `rollback.md`；开关关闭 404 + 数据/审批历史保留；不删数据、不改测试门槛 |

## 2. 验收矩阵（逐行回填）

> 判定口径：**通过** = 有真实测试节点且断言命中；**部分** = 可执行部分通过、剩余待验；
> **待验** = 依赖外部环境，已列复跑条件。所有后端用例均真实 PostgreSQL（`qa_metadata_test_v152_d3`）
> + 完整 API 链路；未使用 sqlite 内存库 / 直接调 service。

| 编号 | 处置 | 输入与操作 | 必须断言 | 结论 | 证据 |
|---|---|---|---|---|---|
| OPS-01.C01 | 复 | 同一次回答 3 次实际调用 + 1 次取消 | 问答量去重（2），Token 逐次（400），取消独立（1） | ✅ 通过（回归引用） | `test_v15_ops_01_ai_ops.py::test_多次模型调用只计一次问答量且取消独立统计`；单测 `test_同一次回答多次模型调用只计一次问答量` / `test_取消独立统计且不计入已回答` |
| OPS-01.C02 | 改 | 空期间、拒绝、无答案、检索未命中；新增显式降级 / 历史未知样本 | 零分母无数据；分类与明细可复算；历史未知单列不误报降级 | ✅ 通过 | `test_空期间零分母显示无数据`；`test_拒绝与无答案分类并可复算`；**新增** `test_显式降级口径_历史未知单列_不误报降级`（degradedCount=1 / known=2 / unknown=2）；单测 `test_产出SQL但未绑定发布不再推断为降级而是历史未知` / `test_显式降级契约才记为降级` / `test_显式未降级不计入降级`；`deliverables/metric-diff.csv` |
| OPS-01.C03 | 验 | 既有管理员模型值及新建模型对照 | 既有值不被覆盖；新建遵循后端；实际成本一致 | ✅ 通过（复跑引用） | A 线模型默认值：`integration/test_v14_d04_model_defaults.py`（复跑 passed）；成本/用量一致性：`test_多次模型调用只计一次问答量且取消独立统计`（Token/Cost 逐次求和一致）、`unit/test_v14_d04_usage_gap.py`、`unit/test_v14_a04_recompute.py`；模型配置面本包未改 |
| OPS-01.C04 | 联 | 同一反馈重复提交（两条同执行反馈）；未审批时尝试正式回放 | 不重复入题（案件 1）；未批样本不计正式得分（409 / 分母 0） | ✅ 通过（A2 已合并） | **新增** `test_重复提交同一反馈不重复建案且用量不重复累计`（首轮暴露 scanned=1 差异 → 修复转绿）；`test_重复导入不重复建案且未批准不进正式分母`；`test_未审批时尝试正式回放被拒绝`（409 `CASE_NOT_APPROVED`）；A2 `c136c622` 反馈入口契约 |
| OPS-01.C05 | 改 | 注入错误口径并修复后重放 | 首个失败保留；可追溯题 / 责任包 / 复测（含问题号回链） | ✅ 通过 | `test_批准后进入正式分母且重放不重复入题`（`firstFailureNote` / `ownerPackage` / `replayExecutionId` / 事件流）；`test_版本对比给出重放前后逐字段差异`；**新增** `test_反馈追踪标识与问题号回链`（`answer:<executionId>` 对象键 ↔ `linkedIssues[].id`）；`deliverables/feedback-trace.json` |
| OPS-01.C06 | 改 | 受限运营账号打开跨组织明细并导出 | 无未授权正文或聚合；导出沿用同等权限 | ✅ 通过（浏览器项待验） | `test_受限运营账号看不到跨组织明细`；**新增** `test_导出同权限_受限仅本人_管理员全量_取件前撤权`（受限导出仅本人、无正文；admin 全量）；`test_执行明细不含正文`；`test_反馈案件不含用户备注原文`；`deliverables/export-auth.md` + `export-auth-evidence.json`。**跨组织真实浏览器用例**：待验（见 §3） |
| OPS-01.C07 | 复 | 权限不足 / 依赖不可用（含历史降级未知） | 拒绝或报告待验，不扩权，不把未知当成功 | ✅ 通过 | `test_反馈闭环写入口拒绝非管理员`（403）；`test_反馈闭环读入口拒绝非管理员`（403）；trace 非 admin 403 / 不存在 404（`test_反馈追踪标识与问题号回链`）；开关关闭 404（`test_ops_endpoints_404_when_disabled`）；历史未知 `degraded=None, degradationKnown=False` 不推断为降级 / 不冒充成功 |
| OPS-01.C08 | 联 | 关新聚合和反馈入口，保留原调用明细与审批历史；恢复后重跑 | 恢复后关键正反例通过；保留审计与最新撤权；无新增业务副作用 | ✅ 通过（隔离环境） | `test_关闭入口后数据与审批历史保留`（扩展断言 `/export` 关闭 404、恢复后 200）；`test_ops_endpoints_404_when_disabled`；`test_导出同权限_...`（撤角色/吊销会话立即生效）；`rollback.md` |
| OPS-01.C09 | 联 | 重复导入同一反馈，再用新模型复测 | 反馈与用量不重复累计；新旧结果可对比；未批准题不进正式分母 | ✅ 通过 | `test_重复提交同一反馈不重复建案且用量不重复累计`（反馈去重与用量去重分离：questionCount/totalTokens 不变）；`test_批准后进入正式分母且重放不重复入题`；`test_正式分母按唯一题数而非案件数`；`test_版本对比给出重放前后逐字段差异`（新模型 `m-2`）；`deliverables/metric-diff.csv` |

### R11 应用运营（APP-02 第二批增补 · P1 单列）

| 项 | 输入与操作 | 必须断言 | 结论 | 证据 |
|---|---|---|---|---|
| R11-事件字段 | APP-02 `appKey/versionNo/sessionId/runId/executionId` + A3 显式降级 | 先给字段规范、来源、拒绝样例、当前可用范围 | ✅ 已交规范（真值联调待 A3/A6/D2） | `deliverables/app-event-fields.json`（`ops01-app-event-fields/v1`）；`facts.py`/`aggregate.py` 新增 `runId` |
| R11-重复读取不增计 | 同一回答（2 次模型调用）经重复 GET summary/executions/export（模拟重复渲染 / 会话恢复） | 结果一致；`executionCount/questionCount/modelCallCount/totalTokens` 不变；`ai_application_run` 行数不增 | ✅ 通过 | `test_R11_应用事件字段与重复读取不增计_重放保留新旧关联` |
| R11-反馈重试 | 同一执行重复提交两条反馈（A2 真实入口）+ 缺 `executionId` | 缺 `executionId` ⇒ 422；反馈重试 ⇒ 1 案、`scanned=0` 二次；用量不重复累计 | ✅ 通过 | 同上 + `test_重复提交同一反馈不重复建案且用量不重复累计` |
| R11-重放新旧关联 | 批准后登记同一题目重放（新模型 `m-2`） | 原案件 `replayExecutionId`、重放案件 `replayOfCaseId` + 同 `sampleKey`；trace 双向；对比给出 before/after `runId` 与 delta；正式分母仍 1 | ✅ 通过 | 同上；`deliverables/feedback-trace.json` 含 `replaySample`；`deliverables/app-event-fields.json` 含 `replaySample` |
| R11-撤权后重放 / 导出 | 受限身份调用重放 / 对比；真实 Bearer 撤角色 / 吊销会话 | 403 / 401；不暴露旧行；导出与页面范围一致 | ✅ 通过 | `test_R11_...`（403）+ `test_导出同权限_受限仅本人_管理员全量_取件前撤权` |
| R11-边界 | 检查首页 / 会话存储 / 用量采集 | 未改首页、未建应用会话存储、未重复采集用量 | ✅ 遵守（零改动） | `git diff --stat`（无 HomeDashboard / 新建存储）；`design.md` §7 |
| R11-真值接 A3 R1/R2 | 采购 60 / 甲 30 / 生产 73.33% | 同一运行号对账 | ⏳ **待联**（A3 未合并） | 已交事件字段规范与统计口径；A3 回执后复跑 |
| R11-权限接 D2 R5 | 导出 / 重放权限矩阵 | 同权限 / 撤权 | ⏳ **待联**（D2 R5 未合入；已用 D1 真实 Bearer 前置验证） | `deliverables/export-auth.md`；D2 `permission-replay.csv` 回执后复跑 |
| R11-质量状态等 B4 | 反馈 → 问题状态 | 状态回填 | ⏳ **待联**（B4 第 3 批） | `deliverables/feedback-trace.json`（含重放样例）已交 |

> R11 为 P1 统计：以上待联项**不阻塞** OPS-01 P0 独立开发与验收（按总控 §2.1）。

### 对应发布关口（本包仅提供相关证据）

| 关口 | 本包交付 | 未覆盖 / 其他线 |
|---|---|---|
| G3 核心架构 | 模型计量与运营统计口径（问答量去重 / 真实 Token 逐次 / 显式降级 / 历史未知单列） | 三库对照属 B3；工具停用与恢复属 D1/INT-05 |
| G5 最终发布 | 正式分母（唯一题数 + 未批不进 + 重放不重复入题）；反馈 → 问题 → 原题回链标识；导出同权限/撤权 | 500 道题回放与四线签署不在本包（A5 持有） |

## 3. 剩余阻塞 / 待验（不清零、不代签）

| 项 | 状态 | 责任方 | 复跑条件 |
|---|---|---|---|
| **B4 整改回链（问题号自动回填 / 双向导航联调）** | **待联**（已交标识协议与 `answer:<executionId>` 对象键） | B4 · GOV-01（V1.5.2 第 3 批） | B4 启动后按其 `quality-links.csv` 回执；按 `feedback-trace.json` 协议消费 `linkedIssues` / `answerObjectKey` |
| **跨组织真实浏览器用例**（真实后端身份，非 mock） | **部分**：已补 `e2e/v152-ops-01.spec.ts` 并于隔离 Vite 5174 通过 3 例（浏览器层 mock）；真实全栈走查待验 | 本包 / 前端负责人 / 发布负责人 | 起隔离前后端栈（非 5173 共享容器）+ 真实身份；按 `verification.md` §未执行项复跑 |
| **A5 正式评分消费 `degradation*` 口径** | **待联**（口径与样本已交） | A5 · INT-03 | A5 启动后接收 `metric-diff.csv` 并回执 |
| **生产环境验证 / 灰度** | **未跑**（本包不触碰生产） | 发布负责人 | 灰度窗口 + 开关开启审批 |
| **前端 e2e 自动用例** | 已写并在隔离 Vite 5174 通过（浏览器层 mock；证据见 verification §4） | 前端负责人 | 真实全栈时同 spec 改接真实后端并复跑 |

## 4. 交接（复用 / 实际修改 / 仍阻塞）

**复用（零改动）**：`services/ops_metrics/*` 聚合骨架与 SSOT、`services/ops_feedback/{service,comparison}` 闭环、
`gov_quality/object_key.py` 的 `answer:<id>` 格式、`ai_application_run` / `answer_feedback` 只读事实源、
前端三个页面与 `useTablePagination()` 模板、`utils/download.ts::downloadBlob`。

**实际修改**：
- 后端：`services/ops_metrics/{facts,aggregate,vocabulary,service}.py`、`api/v1/ops_metrics.py`、
  `domain/ops_metrics_schemas.py`、`services/ops_feedback/{service,trace}.py`、`api/v1/ops_feedback.py`、
  `services/ops_feedback/comparison.py`；
- 前端：`types/{opsMetrics,opsFeedback}.ts`、`api/{opsMetrics,opsFeedback}.ts`、
  `components/ops/{OpsMetricsPanel,OpsFeedbackPanel}.tsx`、`i18n/{zh-CN,en-US}.ts`；
- 测试：`integration/test_v15_ops_01_ai_ops.py`、`unit/test_v15_ops_01_metrics.py`、
  `integration/test_governance_write_route_auth.py`（路由登记）、
  `src/api/__tests__/opsMetrics.test.ts`、`src/pages/__tests__/v15_ops_01.test.tsx`；
- 归档：本目录六件套 + `deliverables/{metric-diff.csv,feedback-trace.json,export-auth.md,export-auth-evidence.json}`。

**仍阻塞**：B4 回链联调、真实浏览器跨组织走查、生产灰度、A5 评测消费回执（见 §3）。
