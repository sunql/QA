# CHAT-02 V1.5.2 任务清单（tasks · T01 → Δ → T02～T08）

> 执行顺序 = 任务书 §3。逐条证据见 `verification.md` / `deliverables/drill-trace.json` /
> `deliverables/report-recovery.md`。

## 1. 分步实施清单

### CHAT-02.T01 建立差异表

- [x] 记录实际 HEAD（`a625768c`）、开关（`ENABLE_CHAT_ANALYSIS` 默认 false；`UNIFIED_SEMANTIC_QUERY_ENTRIES` 测试内开）、
  隔离环境（PG 5434 `qa_metadata_test_v152_a3` / Neo4j 7688 / Milvus `qa_v152_a3`）、迁移头（`0233 (head)` 单 head）、
  依赖与角色 ⇒ `baseline.md` §1。
- [x] 对照 §4 逐行标记已满足 / 缺能力 / 缺证据 / 被阻塞并附来源与责任人 ⇒ `baseline.md` §2。

### CHAT-02.Δ 真实下钻入口

- [x] **先复现「分析目标（analysisTarget）缺失」**：基线代码 `analysisTarget` 仅存在于前端类型与
  `MessageItem`（`grep` 无后端供给），真实消息 ⇒ 面板不渲染（旧归档 summary §6-1 同结论）。
  `baseline.md` §1/§2 与 `drill-trace.json.tracePaths.oldSession` 记录。
- [x] **消息生成 / 流结束 / 历史恢复三处传递可解析目标**：
  - 同步：`ChatResponse.analysisTarget`（L1 KPI 路径由 `chatKpiTarget` 服务端构造；缺省不序列化，保持 P1-01 基线形状）；
  - 流结束：SSE `done.analysisTarget`（preamble 分支；无目标不新增键）；
  - 历史恢复：`ChatMessageRead.analysisTarget`（`loadFullMessages` 批量解析：执行号 + `METRIC_RESULT` 证据 → 对象/指标；
    权限快照来自 `session_message.policy_*`）。
- [x] **服务端据运行号恢复授权快照，拒绝客户端改写对象**：`bindAnalysisTarget` +
  `resolveApplicationRunTarget`（A1 `result.runContract`）；`objectCode`/`metricCode`/非默认 `filters` 冲突 ⇒ 409；
  他人运行号 404；缺契约 / 未成功 ⇒ 409（不猜对象）。
- [x] **补生成中断恢复和幂等重试**：`POST /exports` `Idempotency-Key`（同键回放同一件 200、同键异内容 409、
  中断零半成品、恢复后同键重试 201）；流式 L1/L1C 落库补齐（历史恢复前提）。
- [x] **先保存实际请求与失败响应 / 待验说明**：`drill-trace.json.rejectionSamples`、`report-recovery.md` §1–§3；
  真实浏览器 / 真实外部运行键对应保留**待验**，未用模拟成功替代外部证据。

### CHAT-02.T02 定位断点并先交样例

- [x] 从真实运行响应追到 `message.analysisTarget` 与 `AnswerDrilldownPanel`：实时（同步 + SSE done）、刷新（历史）、
  旧会话三路分别记录（`drill-trace.json.tracePaths`）；排除「仅开关关闭」（测试 fixture 开 `ENABLE_CHAT_ANALYSIS=true`）；
  禁止猜默认对象（缺目标给 `unavailableReason`，前端不渲染空壳面板）。
- [x] 交接协议版本（`chat02-target/v1`）与拒绝样例（`drill-trace.json.rejectionSamples` 12 条）、当前可用范围
  （`currentUsableRange` + `gaps`）。
- [x] **上游缺陷只交复现与消费端契约测试**：A1 夹具键（PO/PROCUREMENT_OVERDUE_LINES）与 CHAT-02 目录键
  （PUR_ORDER_DETAIL/OVERDUE_LINES）未对齐 → 登记 `gaps.A1-KEY-NAMING-ALIGNMENT`，不猜映射、不改 A1；
  前端 `analysisTargetFromChatMessage` 消费 A1 `runContract` / A2 卡片契约（消费端契约测试）。

### CHAT-02.T03 增量接入

- [x] 接通受权目标及历史恢复：`utils/analysisTarget.ts` + `MessageItem` + `AnswerCard` + `AnswerDrilldownPanel`
  （`runId` 透传）；历史 `toChatMessage` 透传 `analysisTarget`。
- [x] 服务端凭运行号重建筛选与快照，拒绝替换目标；复用 `report_instance` 隔离策略（`CHAT_` 前缀 + `created_by` 归属，
  无迁移）；收藏仍只存定义。
- [x] 报告生成中断后的重试绑定原操作：`Idempotency-Key` → `params.idempotency_key` / `operation_key`。
- [x] 先写能暴露差异的断言再修复：新增集成/单元/前端用例先断言缺目标 / 改写拒绝 / 幂等回放 / 历史恢复；
  实现后全绿（见 `verification.md`）。

### CHAT-02.T04 异常与恢复

- [x] 隔离环境中断生成并重试取件：依赖不可用 ⇒ 409/503 零半成品；恢复后同键重试 201 只生成一次；
  同键重复 ⇒ 200 同 id；同键异内容 ⇒ 409；库内只 1 件（`report-recovery.md` §1）。
- [x] 只生成一次、无残件、无跨用户分享：库内 1 行；分享链接由无权接收人解析 ⇒ 拒绝且无明细分行；撤销 ⇒ 410。
- [x] 改权限后重开收藏和下载，旧链接不可取回失权内容：既有 C02/C05/C09 用例回归通过；
  新增分享拒绝断言。
- [x] 执行前 / 拒绝时 / 恢复后可核查记录：`report-recovery.md` §1–§3（表格式）。
- [ ] 进程级 kill -9 中途中断演练：**待验**（见 §2 未决项）。

### CHAT-02.T05 完整走查

- [ ] `/chat` 真实浏览器走查（60 件 → 两行 → 筛选甲 → 收藏 → 生成报告 → 撤 B → 历史重新打开 → 下载 →
  失效链接 → 中断重试；菜单进入 / 直接链接 / 刷新 / 窄屏 / 键盘）：**待验**（环境未起浏览器栈）。
- [x] 无界面部分：命令、原始摘要与退出码见 `verification.md`（pytest / vitest / build / 退出码）。

### CHAT-02.T06 执行场景回归

- [x] 按 §4 覆盖九行：C01–C09 见 `verification.md` §3；先核对已有测试与当前输入（复用既有 9 例），
  再补未覆盖的正反例（运行号绑定 / 改写拒绝 / 幂等重试 / 历史恢复 / 分享拒绝 / 缺目标诊断）。
- [x] 重点验证：真实答案可下钻（L1 KPI 同步/流式/历史）、缺目标可诊断（`unavailableReason`）、
  报告中断可恢复（幂等键）、撤权后不复用失权快照（既有 C05/C09 + 分享拒绝）。
- [x] 缺实例 / 身份 / 批准记录单列（§2 未决项），不降级验收标准。
- [ ] 真实浏览器场景（同 T05）保留待验。

### CHAT-02.T07 跨包联验

- [x] 交付 `deliverables/drill-trace.json`、`deliverables/report-recovery.md`（D1、D3）；
  关联同一业务样本与版本（采购 D1–D7 / 固定日 2026-12-14 / 单位件；A1 `int04-run-contract-v1`、
  A2 `chat01-card/v2`、B1 `v152-int01-query-time-v1`、D1 权限矩阵）。
- [ ] D1 / D3 回执：**待接收**（第 2 批并行；协作方未就绪时先完成独立验证）。
- [x] 跨系统记录各自运行号与映射：`tracePaths` 记录 `runId` / `executionId` / `message.executionId` 映射。

### CHAT-02.T08 回退与移交

- [x] 两行合计 60 / 甲 30 / A+B 140 的断言保留（既有 C01 + 新增 runId 下钻 2 行 60 / 历史恢复 2 行 60）；
  重开收藏不保留越权 140；旧件拒绝或重建；重复请求无半成品；无目标给出原因；
  关入口仍能阅读原回答（既有 C08 回归）。
- [x] 关闭新增下载与分享、失效本包生成件链接、历史仍按权读取：`rollback.md` + 既有 C08 回归。
- [x] 任何越权 / 泄露 / 业务写入立即停止受影响路径：目标重建 + 运行时判权仍由统一语义查询兜底；
  本包无业务写入（仅 `report_instance` 收藏 / 分析件元信息 + `audit_log`）。
- [x] 不可用依赖保留待验（浏览器 / 进程中断 / 真实运行键对应 / 生产口径），不修改测试门槛。

## 2. 未决项 / 阻塞（不降级、不代签）

| # | 项 | 责任人 | 复跑条件 |
|---|---|---|---|
| 1 | 真实浏览器走查（T05） | 本包 / 发布验收 | 起隔离前后端栈（`ENABLE_CHAT_ANALYSIS=true`）按任务书执行并留录屏/截图 |
| 2 | 进程级 kill -9 中断演练 | 本包下一轮 | 补隔离进程中断脚本后复跑 C06 |
| 3 | A1 运行契约键 × CHAT-02 指标目录键对应 | 主控 / A1 / 本体目录 | 联合环境核对后以真实 `runId` 重跑 runIdBinding |
| 4 | D1 / D3 回执 | D1 / D3 | 接收 `drill-trace.json` / `report-recovery.md` 后回执成功与拒绝样例 |
| 5 | 生产计划行 110/150=73.33% 下钻口径 | B 线 + 生产负责人 | 生产计划行接入统一服务且口径签署后复跑（演练假设，当前 unknown） |
| 6 | 新增测试文件 | 无（沿用既有文件） | integration / unit 均扩展既有文件 ⇒ CI 分片/基线无需重算；前端扩展既有测试文件 |

## 3. 第二批 APP-02 增补版 · R1 / R2（本包唯一提交方）

### R1 · 统一查询实际执行（承接 A1 INT-04）

- [x] 先复现并交样本：基线 `runQuery` 恒走旧直查且 `UNIFIED_QUERY_NOT_BOUND` 恒在；
  `UNIFIED_SEMANTIC_QUERY_ENTRIES` 含 `ai_application` 但零调用（A1 归档已登记）。
- [x] 调用追踪测试：`test_r1_unified_application_query_success_procurement_production_and_trace`
  捕获统一请求：`orgCodes/application.authorizedOrganizations=["A"]`（当前授权）、
  `validityAt=2026-12-14`（业务时点）、`metricVersion="v1.0"`（指标版本）、
  `semanticVersion="2026.12.1"`（语义发布号）。
- [x] 复用 B1 服务 + 补数据集适配 / 生产比率聚合：`ai_application_unified_adapter.py`；
  口径复用 `ai_application_query._evaluateOverdue/_evaluateRatio`（不另立口径）；
  `runUnifiedQuery` 增 `application` 分支（不要求本体绑定）。
- [x] 仅真实调用成功记录统一来源：统一成功 `querySource=UNIFIED_SEMANTIC_QUERY`，
  `degradation.reasons` 无 `UNIFIED_QUERY_NOT_BOUND`；能力缺失回落旧直查并保留降级；
  开关移除 `ai_application` 恢复旧路径（数值不变）。
- [x] 采购 A=60 / 甲=30 / A+B=140；生产 110/150=73.33%；零分母 NO_DATA/无数据；
  等量换行后明细键 / 行键摘要 / 数据戳变化；无权 403 立即拒绝（不换宽权限直查）。
- [x] 交 `deliverables/query-trace.json`（直查降级 + 统一成功一对样本交 D2/D3；
  向 C2 索取边界样本登记）。

### R2 · 真实消息到下钻目标（承接 A2 CHAT-01）

- [x] 从 R1 响应追踪：普通响应 / 流结束 / 会话持久化 / 历史重载 / MessageItem；
  记录首次丢失 `analysisTarget` 或证据的位置（修复前：真实消息无目标字段；
  流式 L1/L1C 不落库；无 RunRead→消息纯映射）⇒ `deliverables/message-trace.json`。
- [x] 沿既有消息结构映射运行号 / 目标 / 版本 / 获准引用：`utils/analysisTarget.ts`
  + `utils/runReadMessage.ts::messagePatchFromRunRead`（纯函数，不解析文本数字）；
  服务端 `drilldown` 带 `runId` 按当前主体重新鉴权并重建快照（拒绝改写）。
- [x] 60 件 → D1/D6 两行；筛甲 30；重置 60；A+B 140 切回 A 无 B/140 残留
  （集成 + 前端 rerender 用例）。
- [x] 旧流迟到 / 重试（既有 A2 组件测试回归 + 本包定向）；撤权后收藏重开与报告取件
  （`test_r2_run_read_drilldown_sequence_switch_back_and_revoke_delivery`）。
- [x] 提供纯映射函数与成功 / 缺目标 / 失权三份样本（`message-trace.json`）。
- [ ] 与 A6（APP-02）真实入口联调 / 浏览器走查：**待 A6 交接 RunRead 入口后联验**。
