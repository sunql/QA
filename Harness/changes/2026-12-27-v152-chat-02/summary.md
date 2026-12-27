# CHAT-02 V1.5.2 总结（summary）

- **任务包**：V1.5.2 · A 线 · A3 · CHAT-02 回答下钻、收藏和报告入口（P0 · 第 2 批）
- **分支**：`feat/v152-a3`（worktree `.worktrees/v152-a3`）—— **本地提交，未 push / 未开 PR / 未合并**
- **基线**：`origin/main` = `a625768c4a7218edf1218608d3e6e5e6c5c1f316`（已含第 1 批合并：A1/D1/C1/A2/B1/B5/D4 与 #308/#309）
- **迁移**：**零迁移**（head 保持 `0233 (head)` 单 head）
- **开关**：未新增；`ENABLE_CHAT_ANALYSIS` 默认 **关**（未改）
- **隔离环境**：PG `5434 / qa_metadata_test_v152_a3`、Neo4j `7688`、Milvus `qa_v152_a3`；未触碰生产
- **协议版本**：`chat02-target/v1`

## 1. 一句话结论

把 CHAT-02 从「面板/API 就绪但真实消息缺 `analysisTarget`」推进到**真实回答可下钻、缺目标可诊断、
报告中断可恢复、撤权后不复用失权快照**：

- **目标供给**：L1 KPI 回答在**同步响应 / SSE `done` / 历史恢复**三处由服务端给出同一 `chat02-target/v1`
  目标（对象由指标键反查 `business_object_kpi`，历史恢复用执行号 + `METRIC_RESULT` 证据重建）；
  前端 `analysisTargetFromChatMessage` 归一化（并消费 A1 `applicationRun` / A2 `answerCard` 的 `runContract`）；
- **运行号绑定**：`/chat-analysis/{drilldown,favorites,exports}` 带 `runId` 时服务端据 A1 运行快照重建对象 /
  指标 / 筛选 / 授权，客户端改写目标或筛选 ⇒ 409；他人运行 404；缺契约 / 未成功 409（不猜对象）；
- **重试绑定**：`POST /exports` `Idempotency-Key` 幂等（同键回放同一件、同键异内容 409、中断零半成品）；
- **回归**：既有 9 例下钻/收藏/报告/撤权/回退用例回归通过；前端新增目标归一化与下钻入口接线断言。

## 2. 复用 / 实际修改 / 剩余阻塞

### 2.1 复用（未重写）
- V1.5.1 下钻 / 收藏 / 报告 API 与 9 处逐点重验（`chat_analysis.py` / `chat_analysis_service.py` /
  `chat_analysis_store.py` / `chat_analysis_export.py`）；
- `AnswerDrilldownPanel` / `AnswerCard` 既有结构（无目标不渲染空壳面板）；
- 回答卡片归一化 `answerCardMessage.ts` / `answerRunCard.ts` 与 A2 降级/范围口径；
- 统一语义查询取数（`workbench_drilldown` 入口）、`report_instance` 存储隔离（`CHAT_` 前缀）；
- A1 `run-contract.json` / A2 `card-fixtures.json` / B1 `query-contract.json` / D1 `permission-matrix.csv`；
- 既有 9 例集成测试 + 3 例单测 + 前端 7 + 9 例（扩展而非新增后台测试文件）。

### 2.2 实际修改
- **后端（新增 2 + 修改 8）**：
  - 新增 `app/services/chat_analysis_target.py`（`chat02-target/v1` 构造 / 运行号解析 / 执行号+证据历史解析 /
    请求绑定与拒绝）；
  - 新增 `app/services/chat_analysis_audit.py`（从路由层抽出的审计小模块）；
  - `app/api/v1/chat_analysis.py`（`runId` 绑定 / 拒绝 / 幂等重试 / 目标回显）；
  - `app/schemas/chat_analysis.py`（请求 `runId`/`executionId`；下钻响应 `analysisTarget`；导出 `objectCode` 可省）；
  - `app/services/chat_analysis_store.py`（`run_id`/`execution_id`/`idempotency_key`/`operation_key`/`request_title`
    参数；`exportRowToRead`；按幂等键查件）；
  - `app/services/chat_analysis_service.py`（`exportRequestSignature`）；
  - `app/domain/schemas.py`（`ChatResponse.analysisTarget` 条件序列化、`ChatMessageRead.analysisTarget`）；
  - `app/services/chat_stream_output.py`（L1 `beginExecution` + 目标挂载）；
  - `app/services/chat_stream_entry.py`（流式 L1/L1C 落库 + `done` 帧 `analysisTarget`）；
  - `app/services/session_history_service.py`（历史批量解析目标）；
  - `app/services/history_visibility.py`（隔离消息清空 `analysis_target`）；
  - 扩展既有测试 `test_v15_chat_02_analysis.py`（+5）、`test_v15_chat_02_export.py`（+2）。
- **前端（新增 1 + 修改 12）**：
  - 新增 `src/utils/analysisTarget.ts`（归一化 + A1/A2 消费端派生 + 筛选归一化）；
  - `types/chat.ts` / `types/chatHistory.ts` / `api/chat.ts`（`stream` done 透传）/ `api/chatAnalysis.ts`（`runId` 字段）；
  - `stores/chatStore.ts`（历史 / 首流 / 续跑 / 非流式回填）；
  - `components/chat/MessageItem.tsx`、`answer/AnswerCard.tsx`（缺目标诊断）、`answer/AnswerDrilldownPanel.tsx`（透传 `runId`）；
  - `i18n/zh-CN.ts` / `en-US.ts`（`chatAnalysis.targetUnavailable`）；
  - 扩展既有前端测试 `v15_chat_02.test.tsx`、`v15_chat_01.test.tsx`。
- **归档 / 交付**：`Harness/changes/2026-12-27-v152-chat-02/` 六件套 + `deliverables/drill-trace.json`
  + `deliverables/report-recovery.md`。

### 2.3 剩余阻塞（不清零、不代签）

| 阻塞项 | 责任方 | 复跑条件 |
|---|---|---|
| 真实浏览器走查（T05：/chat 60 件→两行→收藏→报告→撤权→历史→失效链接→中断重试；菜单/直链/刷新/窄屏/键盘） | 本包 / 发布验收 | 起隔离前后端栈（`ENABLE_CHAT_ANALYSIS=true`）后执行并留录屏/截图 |
| 进程级 kill -9 中断演练（C06） | 本包下一轮 | 补隔离进程中断脚本后复跑 |
| A1 运行契约键 × CHAT-02 指标目录键对应 | 主控 / A1 / 本体目录 | 联合环境核对（当前 A1 隔离夹具为 PO/PROCUREMENT_OVERDUE_LINES，CHAT-02 目录为 PUR_ORDER_DETAIL/OVERDUE_LINES；不猜映射）后以真实 `runId` 重跑 |
| D1 / D3 回执 | D1（INT-07）/ D3（OPS-01） | 接收 `drill-trace.json` / `report-recovery.md` 后回执成功与拒绝样例；当前待接收 |
| 生产计划行 110/150=73.33% 下钻 | B 线 + 生产负责人 | 生产计划行接入统一服务且口径签署后复跑（演练假设，当前 unknown） |

## 3. 下游交付与回执

| 接收方 | 交付物 | 状态 |
|---|---|---|
| D1 · INT-07 | `deliverables/drill-trace.json`（拒绝样例 / 运行号映射 / 授权隔离）、`deliverables/report-recovery.md` | 已生成，**待回执** |
| D3 · OPS-01 | 同上（`runId` / `executionId` 映射、`chat_analysis_access` 审计事件、重放关键点） | 已生成，**待回执** |

## 4. 测试与 CI 基线

- 后端定向：**42 passed，退出码 0**（5 unit + 15 chat_02 集成 + 13 int_04/R1 集成 + 9 p108 runtime；
  真实 PG + 完整 API 链路）；受影响回归批 **116 passed**（退出码 0；见 `verification.md` §1.2）。
- 前端：`tsc -b` 0；`npm run build` 0（32.98s）；定向 **50 + 61 + 73 passed**；全量 coverage
  **350 files / 3470 tests passed**，funcs **81.9%**（≥80%），摘要无 `Errors` 行；首跑 5 例在高负载下
  超时已单跑复跑 139 passed（与改动无关），最终全量绿；已知 flaky 本次通过。
- **后端新增测试文件 = 0**（扩展现有 `test_v15_chat_02_analysis.py` / `test_v15_chat_02_export.py`）⇒
  **CI 分片 / 基线无需重算**；未改 `baseline.csv` / 分片清单 / `.github`；未改迁移；未新增 `api/*.ts` 导出函数；
  未新增硬编码分页列表。
- 提醒：`test_v15_chat_02_analysis.py` 因并入 5 条新用例达 ~1317 行（既有 715 行）；
  为不改 CI 分片/基线按任务书优先并入既有文件；后续如需拆文件请交 B5 一并重算基线。

## 5. 分别判断（不代签）

| 维度 | 结论 | 依据 |
|---|---|---|
| **可合并** | 是（本地分支自测通过；待负责人 review / push） | 本包测试 + 构建 + lint + `git diff --check` 见 `verification.md`；未 push/合并 |
| **可联调** | 是（契约就绪，运行号绑定已按 A1 契约实现）；真实 A1 运行键对应待联合环境核对 | `drill-trace.json`、`report-recovery.md`、`run-contract.json` 消费 |
| **可验收** | 部分（仅隔离）：C01–C09 隔离通过；真实浏览器走查、进程中断、真实运行键对应待验 | `verification.md` §3–§4；未签 G1–G5 |
| **可启用** | 否：`ENABLE_CHAT_ANALYSIS` 默认关；未部署 / 未放行流量；待浏览器与真实环境证据 | 开关默认关；未触碰生产 |

## 6. 第二批增补版（APP-02 总控 §2.2）· R1 / R2 结论

### R1 · 统一查询实际执行（承接 A1 INT-04）

- **实际修改**：新增 `app/services/ai_application_unified_adapter.py`
  （`ApplicationDatasetQuery` + 数据集适配：授权求交 / 刷新校验 / 行级 dataStamp /
  复用 `_evaluateOverdue`/`_evaluateRatio` 口径 / 语义版本 / citations 同形）；
  `unified_semantic_query.runUnifiedQuery` 增 `application` 分支 + `applicationResult`；
  `ai_application_runtime.runQuery` 按 `UNIFIED_SEMANTIC_QUERY_ENTRIES=ai_application`
  切统一服务：真实成功才记 `UNIFIED_SEMANTIC_QUERY`（无 `UNIFIED_QUERY_NOT_BOUND`），
  能力缺失回落旧直查保留降级，权限/校验/冲突错误原样上抛（不换宽权限）。
- **结论**：隔离通过 —— 采购 A=60 / 甲=30 / A+B=140；生产 110/150=73.33%；
  零总计划 `NO_DATA/value=null/无数据`；等量换行后明细键、行键摘要、数据戳均变化；
  统一请求携带当前授权组织 / 业务时点 / 指标版本 / 语义发布号；关闭接入恢复旧路径并保留降级；
  无权 403（应用无权 / 组织越界）零泄漏。
- **证据**：`deliverables/query-trace.json`；
  `test_v15_int_04_apps.py::test_r1_unified_application_query_success_procurement_production_and_trace`、
  `::test_r1_unified_switchOff_restoresLegacy_andCapabilityMissingFallsBack`；`verification.md` §1.4。
- **交接**：`directDegraded` + `unifiedSuccess` 样本见 `query-trace.json`（交 D2/D3，待回执）；
  向 C2 索取边界样本留痕（待对方回执，不伪造）。

### R2 · 真实消息到下钻目标（承接 A2 CHAT-01）

- **实际修改**：`frontend/src/utils/runReadMessage.ts`（纯映射 `messagePatchFromRunRead`）+
  `utils/analysisTarget.ts` 增加运行失败 / 缺结果 / 缺契约 / 越界诊断；
  前端 MessageItem 已消费 `analysisTarget`/`applicationRun`（携带获准引用与证据）；
  后端 `chat02-target/v1` 三处供给 + `runId` 绑定（见 §1）；
  合成链：`RunRead → 消息 → 点击明细 → 收藏/报告 → 历史重开`。
- **首次丢失点定位**：① 修复前真实消息无 `analysisTarget`（面板不渲染）；
  ② 流式 L1/L1C 未落库（刷新后消息/目标全丢）；③ 无 `RunRead → 消息字段` 纯映射；
  修复后三处均补齐且同一 `runId` / `executionId` 贯穿。
- **结论**：隔离通过 —— 60 件 → D1/D6 两行；筛甲 1 行 30；重置 60；A+B 140 切回 A
  无 B 行/140 残留；旧流迟到与重试（既有 A2 组件回归）、撤权后收藏重开 / 报告取件
  （2 行 60、无 140 / B）通过；缺目标与失权样本保持可读 + 显式原因/拒绝。
- **证据**：`deliverables/message-trace.json`；
  `test_v15_chat_02_analysis.py::test_r2_run_read_drilldown_sequence_switch_back_and_revoke_delivery`；
  `frontend/src/pages/__tests__/v15_chat_02.test.tsx` / `v15_chat_01.test.tsx` 的 R2 用例。
- **待联调**：A6（APP-02）入口以 `messagePatchFromRunRead` 接入真实 RunRead；当前待 A6 合入后按同一 runId 回放。

### R1/R2 剩余阻塞

| 阻塞项 | 责任方 | 复跑条件 |
|---|---|---|
| A6 APP-02 普通用户入口联调（RunRead 真实链路） | A6 + A3 | A6 合入后以 `messagePatchFromRunRead` 接 RunRead，按 `message-trace.json` 三样本回放 |
| 真实 Oracle THBI / MES 源与生产时区 | 采购/生产负责人 + DBA | 真实只读源 / 时区配置到位后重跑 R1 样本与 C2 边界 |
| C2 有效期边界样本 | C2（R3） | 收到边界表后补充 query-trace 对照 |
| D2 / D3 样本回执 | D2 / D3 | 接收 `query-trace.json` + `message-trace.json` 后回执 |
| 真实浏览器走查 | A3 / 发布验收 | 起隔离前后端栈后按 T05 执行 |
