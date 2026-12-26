# CHAT-02 V1.5.2 · 报告生成中断 / 重试与恢复记录（report-recovery）

- **包号**：A3 · CHAT-02（V1.5.2 第 2 批）
- **基线**：`a625768c`；分支 `feat/v152-a3`；**零迁移**（head `0233`）
- **隔离环境**：PG `5434 / qa_metadata_test_v152_a3`（真实 PostgreSQL + 完整 API 链路）
- **开关**：`ENABLE_CHAT_ANALYSIS=true`（测试 fixture）；默认 false
- **身份**：`ont04-user-a`（组织 A）、`ont04-user-ab`（A+B）、`ont04-user-revoked`（无授权）
- **协议**：`chat02-target/v1`；交接对象：D1（撤权矩阵）、D3（运营统计 / 反馈 / 重放）

## 1. 中断 → 重试绑定（`POST /exports` + `Idempotency-Key`）

| 阶段 | 操作 | 预期 | 实际（隔离库） | 证据节点 |
|---|---|---|---|---|
| 执行前（基线） | 无分析件行 | `report_instance(CHAT_ANALYSIS_EXPORT)` 0 行 | 0 行（用例隔离库清空后造数） | `test_c06_report_retry_bound_to_original_operation_and_no_duplicate_link` |
| 中断（拒绝时） | 数据源 `is_active=false`；`POST /exports`（`runId` + `Idempotency-Key: exp-v152-a3-key-1`） | 409/503；**不留半成品**；无链接发放 | 409/503；库内 CHAT_ 行 **0** 条；响应不含表格行 | 同上 |
| 恢复后重试 | 数据源恢复；同一 `Idempotency-Key` 再投递 | 201 生成**一次**；绑定原操作键 | 201；`snapshot.totalRows=2`、`exportedRows=2`；库内 **1** 行 | 同上 |
| 重复投递 | 同键同内容再次 `POST /exports` | 200 回放**同一件**（同 id / 同下载路径）；不重复发放链接 | 200；`id` 相同；`downloadPath` 相同；库内仍 **1** 行 | 同上 |
| 同键异内容 | 同键改 `question` | 409 `IDEMPOTENCY_KEY_REUSED`；不覆盖原操作 | 409；`detail.code=IDEMPOTENCY_KEY_REUSED`；库内仍 **1** 行 | 同上 |
| 取件 | `GET /exports/{id}/download` | 200；按当前权限重建字节；报告四段含证据缺口、不补造 | 200；`## 证据缺口`、`不补造` 均出现 | 同上 |
| 分享隔离 | `POST /share` → 无权接收人解析分享链接 | 拒绝（403/409）；无明细分行；不跨用户交付 | 403/409；响应无 `PO01`/`PO04` | 同上 |
| 回退（撤销） | `POST /exports/{id}/revoke` → 再下载 | 204；下载 410（旧链接失效） | 204；410 | 同上 |

> 语义：`Idempotency-Key` 归一（去空白、≤128 字符）；首次生成的
> `params.idempotency_key` 与 `params.operation_key = "<owner>:<key>"` 落 `report_instance.params`
> （JSONB，零迁移）；生成中断发生在写行之前 ⇒ 零半成品；恢复后同键重试仍绑定原操作。

## 2. 撤权 / 权限收窄后的历史取件

| 阶段 | 操作 | 预期 | 实际（隔离库） | 证据节点 |
|---|---|---|---|---|
| 生成前 | A+B 身份（`runId` 快照 A / 或既有 A+B 定义）生成分析件 | `snapshot.totalRows=3`（既有 A+B 用例） | 既有 `test_c05_c09_old_link_after_revoke_narrowed_scope` 3 行 | 既有用例（复用） |
| 撤权（拒绝时） | 收窄行级授权 A,B→A + `bumpPolicyVersion`；旧下载链接再取 | 按新范围重建（或拒绝）；拿不到 140 / B 明细；审计含 decision | 200 但明细只剩 A 的 2 行（组织集合 `{A}`）；审计 `chat_analysis_access` 有 `DOWNLOAD` 且 decision 非空 | 既有用例（复用） |
| 收藏重开 | 撤 B 后 `POST /favorites/{id}/open` / 列表 | 不含旧 140；他人 404 | 2 行 60；响应体无 `140`；他人 404 | 既有 `test_c02_favorite_definition_only_and_reopen_after_revoke` |
| 分享拒绝 | 无权接收人解析分享链接 | 403/409 且无明细 | 403/409 且无 `PO01`/`PO04` | 新增 `test_c06_report_retry_bound_to_original_operation_and_no_duplicate_link` |
| 恢复后 | 开关开回落 / 撤销链接 / 历史列表 | 历史列表仍按权读取（仅本人）；撤销 410 | 既有 `test_c08_flag_off_closes_new_delivery_history_still_readable` 通过 | 既有用例（回归） |

## 3. 历史恢复分析目标（刷新 / 旧会话）

| 场景 | 实际（隔离库） | 证据 |
|---|---|---|
| assistant 行带 `execution_id` + `METRIC_RESULT` 证据（`metric_code=OVERDUE_LINES`） | `analysisTarget` 重建：`objectCode=PUR_ORDER_DETAIL`、`metricCode=OVERDUE_LINES`、`executionId`、`filters.overdueOnly=true`、`authorizationScope.policyFingerprint/policyVersion`；可直接带 `executionId` 下钻 2 行 60 件 | `test_history_restores_analysis_target_and_diagnoses_missing_target` |
| 有 `execution_id` 无指标证据 | `unavailableReason=NO_METRIC_EVIDENCE`（不猜对象、不渲染面板） | 同上 |
| 存量 L1 行无 `execution_id` | `unavailableReason=LEGACY_MESSAGE_NO_EXECUTION` | 同上 |
| 普通 NL2SQL 行（非对象级） | `analysisTarget=null`（本就没有对象级目标） | 同上 |
| 实时 L1 流式回答（修复前不落库） | 流式 L1/L1C 已落库（执行号落库、与 METRIC_RESULT 证据同号）；刷新后历史恢复同目标 | `test_realtime_and_stream_kpi_answer_carry_analysis_target` |

## 4. 未完成 / 阻塞（不降级）

| 项 | 状态 | 复跑条件 |
|---|---|---|
| 进程级 kill -9 中途中断演练 | **待验**（本轮为依赖不可用中断 + 幂等重试；写入发生在取数成功之后 ⇒ 中断零残留） | 补隔离进程中断脚本后复跑 C06 |
| 真实浏览器走查（60 件 → 两行 → 收藏 → 报告 → 撤权 → 历史下载 → 失效链接 → 中断重试） | **待验**（未起浏览器环境） | 起隔离前后端栈后按任务书 T05 执行并留录屏/截图 |
| A1 运行契约键与 CHAT-02 指标目录键对应 | **待联调**（A1 隔离夹具为 PO/PROCUREMENT_OVERDUE_LINES，CHAT-02 夹具为 PUR_ORDER_DETAIL/OVERDUE_LINES；不猜映射） | 联合环境核对后以真实 `runId` 重跑 runIdBinding |
| D1 / D3 回执 | **待接收** | D1/D3 接收本报告与 `drill-trace.json` 后回执成功 / 拒绝样例 |
| 生产部署 / 灰度 / G1–G5 | 未触碰、未代签 | 发布负责人按关口条件另批 |
