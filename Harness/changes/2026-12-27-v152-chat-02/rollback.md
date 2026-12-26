# CHAT-02 V1.5.2 回退与移交（rollback）

- **包号**：A3 · CHAT-02（V1.5.2 第 2 批）；**零迁移**（head `0233`，无表/列变更）
- **回退对象**：本包代码差异（`chat_analysis_target.py`、`chat_stream_output.py`、`chat_stream_entry.py`、
  `session_history_service.py`、`chat_analysis.py`、`chat_analysis_store.py`、`chat_analysis_service` 相关接线、
  `domain/schemas.py`、`schemas/chat_analysis.py`、前端 `analysisTarget.ts` 等）
- **不触碰**：生产环境 / 业务库 / 外部消息 / 上游代码 / 迁移 / 开关默认值

## 1. 业务回退（关入口仍能阅读原回答）

1. **关闭新增下载与分享**：`ENABLE_CHAT_ANALYSIS` 置 false（或删除，默认 false）。
   - 受闸门（关 ⇒ 404）：`/drilldown`、`POST /favorites`、`POST /favorites/{id}/open`、`POST /exports`、
     `GET /exports/{id}/download`、`POST /exports/{id}/share`、`GET /exports/share/{token}`、
     `POST /exports/{id}/copy`；
   - **不受闸门**（关时仍可用）：`GET /favorites`、`DELETE /favorites/{id}`、`GET /exports`、
     `POST /exports/{id}/revoke` ⇒ 历史仍按权读取，且仍能失效已发放链接；
   - 原回答正文、引用、图表、历史消息读取不受本包影响（`analysisTarget` 只是附加字段；前端在无目标 /
     关开关时不渲染空壳面板，既有回答仍可阅读）。
2. **失效本包生成件链接**：对已发放的分析件逐条 `POST /api/v1/chat-analysis/exports/{id}/revoke`
   （归属人执行，或运维按库内归属处理）⇒ 下载 / 分享 410；`share_token` 置空。
   审计落在 `audit_log`（`entity_type="chat_analysis_access"`，`event=REVOKE`，`decision=ALLOWED`）。
3. **可选清理（运维批准后）**：`report_instance` 中 `template_code IN
   ('CHAT_QUERY_FAVORITE','CHAT_ANALYSIS_EXPORT')` 的行（本包零迁移复用的存储；删前先备份）。
   不影响 M4 报告台账（`CHAT_` 前缀隔离）。

## 2. 代码回退

- 本包**无迁移**，回退 = 还原本包提交涉及的源文件（或 revert 本包 `feat(chat02)` / `docs(chat02)` 提交）。
- 新增文件：`backend/app/services/chat_analysis_target.py`、`frontend/src/utils/analysisTarget.ts`
  （随 revert 删除即可）。
- 配置回退：无新增开关 / 环境变量；`ENABLE_CHAT_ANALYSIS` 保持默认 false。
- 数据回退：无回填 / 无删除；`report_instance` 既有行保持原样；`evidence` 表本包只读（不写入新类型）。

## 3. 回退后复查清单（复跑关键正反例）

| 步骤 | 检查 | 期望 | 入口 / 证据 |
|---|---|---|---|
| R1 | 关 `ENABLE_CHAT_ANALYSIS` 后下载 / 分享 / 生成 / 下钻 | 404 | 既有 `test_c08_flag_off_closes_new_delivery_history_still_readable` |
| R2 | 关开关后 `GET /favorites` / `GET /exports` | 200，仅本人件；他人不可见 | 同上 |
| R3 | 关开关后撤销分析件链接 | 204；开回后下载 410 | 同上 |
| R4 | 原回答阅读（消息正文 / 引用 / 历史恢复） | 正常；无 `analysisTarget` 时面板不渲染 | 前端 `v15_chat_01.test.tsx` / `v15_chat_02.test.tsx` |
| R5 | 撤 B 后重开收藏 / 旧下载链接 | 按当前权限重建（2 行 60），无 140 / B 明细 | 既有 `test_c02_...`、`test_c05_c09_...` |
| R6 | 审计保留最新撤权 | `chat_analysis_access` 含 `REVOKE`/`DOWNLOAD` 决策与原因 | 既有 C05 审计断言 |
| R7 | 无新增业务副作用 | `report_instance` 之外无业务表写入；`evidence` 只读；`audit_log` 只增 | 本包 design §1/§6 |

## 4. 移交（下游）

| 接收方 | 交付物 | 状态 |
|---|---|---|
| D1 · INT-07（权限、证据与 G1 复验） | `deliverables/drill-trace.json`（拒绝样例 / 隔离口径 / 身份矩阵）、`deliverables/report-recovery.md` | 已生成，**待回执** |
| D3 · OPS-01（运营统计、反馈与重放） | 同上（运行号 / 执行号映射、`report-recovery.md` 审计事件摘要） | 已生成，**待回执** |

复跑条件：下游就绪后按 `drill-trace.json.rejectionSamples` 与 `report-recovery.md` §1–§3 以同一
`runId` / `executionId` 重放，并回执成功与拒绝样例；未就绪时保持独立验证结果，不代签。

## 5. R1 / R2 追加回退

| 项 | 操作 | 期望 |
|---|---|---|
| R1 关闭统一接入 | 从 `UNIFIED_SEMANTIC_QUERY_ENTRIES` 移除 `ai_application`（或置空）后重启/清配置缓存 | 应用查询恢复旧直查（`APP_DATASET_DIRECT_READ`），`runContract.degradation.reasons` 重新包含 `UNIFIED_QUERY_NOT_BOUND`；数值与行集不变（采购 60/30/140、生产 73.33%、零总计划无数据） |
| R1 代码回退 | revert `ai_application_unified_adapter.py` / `unified_semantic_query.py` 的 `application` 分支 / `ai_application_runtime.py` 接线 | 回到 #310 行为；无迁移、无数据变更 |
| R1 缓存 | 清进程内 `unified_semantic_query._UNIFIED_CACHE`（`clearUnifiedQueryCache`）与应用 `_RESULT_CACHE`（`clearApplicationResultCache`）；无数据库缓存 | 无残留旧行集/旧权限结果 |
| R2 纯映射回退 | revert `frontend/src/utils/runReadMessage.ts`、`utils/analysisTarget.ts` 的 RunRead 派生与 `MessageItem`/`AnswerCard` 接线 | 真实消息回退为无下钻入口（旧纯文本/卡片可读），`/chat-analysis/*` 仍按开关与权限工作 |
| R2 历史目标 | 后端 `ChatMessageRead.analysisTarget` 字段可随代码回退删除（前端 `toChatMessage` 缺省 null）；`history_visibility._isolateMessage` 清空逻辑随之回退 | 历史消息恢复旧形状；撤权仍按既有隔离生效 |
| 回退后复跑 | `test_r1_unified_switchOff_restoresLegacy_andCapabilityMissingFallsBack`、`test_c08_flag_off_closes_new_delivery_history_still_readable`、既有 `test_v14_p108_runtime.py` / `test_c02...` / `test_c05_c09...`、前端 `v15_chat_01` / `v15_chat_02` | 全绿；无新增业务写入；审计保留 |
