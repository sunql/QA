# CHAT-02 V1.5.2 基线（baseline）与 T01 差异表

- **任务包**：V1.5.2 · A 线 · A3 · CHAT-02 回答下钻、收藏和报告入口（P0 · 第 2 批）
- **任务书**：`docs/1220/QA_Harness_V1.5.2_18/A_AI与问答/A3_CHAT-02_回答下钻、收藏和报告入口.md`
- **总控**：`docs/1220/QA_Harness_V1.5.2_18/00_总控与派单顺序.md`
- **worktree**：`.worktrees/v152-a3`（分支 `feat/v152-a3`）
- **基线 HEAD**：`a625768c`（`origin/main`，已含第 1 批全部合并：A1/D1/C1/A2/B1/B5/D4 与 #308/#309；未 rebase / 未 merge）
- **迁移头**：`0233 (head)`（本包**零迁移**：不新增 / 不修改 alembic）
- **依赖 / 环境**：
  - Python 3.12.16（`backend/.venv` 符号链接）；Node v26.7.0 / npm 11.19.0；无新增依赖
  - PostgreSQL：`postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_a3`（`qa-pg-a1`；**非** 5433 生产库）
  - Neo4j：`bolt://localhost:7688`；Milvus：`http://127.0.0.1:19531`（`MILVUS_TEST_DB_NAME=qa_v152_a3`）
- **开关**：`ENABLE_CHAT_ANALYSIS` 默认 **false**（受闸门端点关 ⇒ 404；既有，未改）；`UNIFIED_SEMANTIC_QUERY_ENTRIES` 测试内开 `workbench_drilldown,workbench_summary`；未新增开关
- **测试身份（隔离库）**：`ont04-user-a`（组织 A，2 行 60 件）、`ont04-user-ab`（A+B，3 行 140 件）、`ont04-user-revoked`（无授权）
- **上游交接输入（第 1 批已合并）**：
  - A1：`Harness/changes/2026-12-27-v152-int-04/deliverables/run-contract.json`
  - A2：`Harness/changes/2026-12-27-v152-chat-01/deliverables/card-fixtures.json`、`scope-redaction.md`
  - B1：`Harness/changes/2026-12-27-v152-int-01/deliverables/query-contract.json`
  - D1：`Harness/changes/2026-12-27-v152-int-07/permission-matrix.csv`
- **旧同主题归档**：`Harness/changes/2026-12-24-v15-chat02/`（V1.5.1 已实现 9 处 / 收藏 / 报告 / 逐点重验，登记缺口「`analysisTarget` 恒缺省 ⇒ 面板不渲染」）

## 1. 已有基础（复用，不重写）

| 已有能力 | 位置 | 本包如何使用 |
|---|---|---|
| 下钻 / 收藏 / 报告 API（9 处逐点重验、`report_instance` 隔离、Excel 公式注入防护、报告四段缺口） | `backend/app/api/v1/chat_analysis.py`、`chat_analysis_service.py`、`chat_analysis_store.py`、`chat_analysis_export.py` | 原样保留；仅补「运行号绑定 / 重试幂等 / 目标回显」 |
| `AnswerDrilldownPanel` / `AnswerCard` 下钻入口（无目标不渲染面板） | `frontend/src/components/chat/answer/AnswerDrilldownPanel.tsx`、`AnswerCard.tsx` | 原样保留；补 `runId` 透传与缺目标诊断 |
| 回答卡片归一化（`answerCard` > `applicationRun` > 旧字段降级） | `utils/answerCardMessage.ts`、`utils/answerRunCard.ts`、`MessageItem.tsx` | 复用；新增 `utils/analysisTarget.ts` 与之并列 |
| `chat_analysis` 既有集成测试（C01–C09 9 passed）、导出单测（3 passed）、前端 7 passed + API 9 passed | `backend/app/tests/integration/test_v15_chat_02_analysis.py` 等 | 沿用既有文件扩展（**未新增后台测试文件**） |
| 执行号 / 权限指纹 / 语义发布号落库 | `session_message.execution_id` / `policy_*` / `semantic_release_id`、`evidence(execution_id, source_type=METRIC_RESULT)` | 作为历史恢复分析目标的零迁移连接键 |
| A1 运行契约（`result.runContract`：objectCode/metricKey/authorizationScope/datasetSnapshot/rowKeysDigest/degradation） | `ai_application_run.result`；`ai_application_result_adapter.py` | 服务端据 `runId` 重建目标与授权快照 |
| D1 编号矩阵（撤权后按新范围 / 拒绝，旧回答隔离） | `permission-matrix.csv` | 回归口径引用（C02/C05/C09） |
| B1 查询时点 / queryHash / validityAt 契约 | `query-contract.json` | 下钻仍走统一语义查询（`UNIFIED_SEMANTIC_QUERY_ENTRIES=workbench_drilldown`），快照口径沿用统一服务 |

## 2. T01 差异表（对照 §4 C01–C09）

| 编号 | 处置 | 基线现状（来源） | 缺口分类 | 本包动作 | 结论（详见 verification.md） |
|---|---|---|---|---|---|
| CHAT-02.C01 | 改 | 下钻真值（A=2 行 60 / 追问甲 30 / A+B 140 / 分页保留）已由既有集成测试覆盖；**但真实消息无 `analysisTarget`** ⇒ `/chat` 面板不渲染（旧归档 summary §6-1） | **缺能力**（目标供给 + 运行号绑定） | 新增 `chat02-target/v1`：同步响应 / SSE done / 历史恢复三处供给；`/drilldown` 带 `runId` 服务端重建对象 / 筛选 / 快照，拒绝改写（409） | 通过（隔离；真实浏览器走查待验） |
| CHAT-02.C02 | 联 | 收藏只存定义、撤 B 重开按当前权限重查（既有 `test_c02_...`）；A2 范围派生 / 拒绝样例 R1/R4 已交付 | 缺「收藏带 `runId` 建定义 + 服务端快照重建」证据 | `POST /favorites` 支持 `runId` 重建对象 / 指标 / 筛选；既有撤权重开回归 | 通过（隔离） |
| CHAT-02.C03 | 复 | 跨页导出 252 行 == 授权集合 / 公式样式不被解释 / 长文本截断（既有 `test_c03_...` + 单测） | 证据有效，复用 | 回归引用（未改导出渲染） | 通过（引用既有 + 回归） |
| CHAT-02.C04 | 联 | 报告列出证据缺口且不补造（既有 `test_c04_...`）；A2 降级字段已交付 | 缺「报告经 `runId` 生成仍显式缺口」证据 | 新增用例以 `runId` 生成报告并断言 `## 证据缺口` / 不补造 | 通过（隔离） |
| CHAT-02.C05 | 联 | 生成后撤权 ⇒ 旧链接按新范围重建 / 审计含原因（既有 `test_c05_c09_...`）；D1 撤权矩阵 | 缺「带运行号生成的分析件撤权后行为」证据 | 新增用例：runId 导出 → 撤 B → 旧链接只给 A 的 2 行；审计决策非空 | 通过（隔离） |
| CHAT-02.C06 | 改 | 生成失败不留半成品（既有 `test_c06_...`）；**缺**：生成中断后的重试未绑定原操作、重复请求可能重复发链接 | **缺能力**（幂等 / 重试绑定） | `POST /exports` 支持 `Idempotency-Key`：同键回放同一件（200 同 id）、同键异内容 409、库内只 1 件；中断 → 恢复重试 201 | 通过（隔离；进程级 kill -9 演练待验/见 T04） |
| CHAT-02.C07 | 复 | 无权 403 不返零值 / 口径不可用 `UNAVAILABLE total=null`（既有 `test_c07_...`）；A2 样本越界 403 | 缺「运行号绑定失败」拒绝样例 | 新增 404（他人运行）/ 409（缺契约 / 未成功 / 改写目标）/ 422（无对象可解析）拒绝路径 | 通过（隔离） |
| CHAT-02.C08 | 联 | 关开关新增下载/分享 404、历史列表仍按权读、链接可作废（既有 `test_c08_...`）；关闭入口仍能阅读原回答 | 缺「历史恢复带分析目标 + 缺目标诊断」证据 | 历史 `analysisTarget`（有证据重建 / 缺证据给 `NO_METRIC_EVIDENCE` / 存量 L1 `LEGACY_MESSAGE_NO_EXECUTION` / 普通 NL2SQL 行 null） | 通过（隔离） |
| CHAT-02.C09 | 联 | 生成后收窄组织权限再取历史下载件 ⇒ 按新范围重建（既有 `test_c05_c09_...`） | 缺跨用户分享拒绝证据 | 新增：分享链接被无权接收人解析 ⇒ 403/409 且无明细分行；撤销后 410 | 通过（隔离） |

> 「隔离」= 真实 PostgreSQL（5434 专用库）+ 完整 API 链路（ASGI + 真实 DB 对象）+ 真实身份 seed。
> **待验**：真实浏览器走查（T05）、生产业务口径、A1 运行契约与 CHAT-02 指标目录在生产库的键对应核对、进程级中断演练。

## 3. R1 / R2 差异表（第二批 APP-02 增补版总控 §2.2）

| 编号 | 基线现状（`a625768c` 实测） | 差异分类 | 本包动作 | 责任人 |
|---|---|---|---|---|
| **R1 统一查询实际执行** | 主线（#310）`ai_application_runtime.runQuery` 始终 `evaluateApplicationQuery` 直读 `ai_application_dataset_row`；`buildRunContract` 固定 `querySource=APP_DATASET_DIRECT_READ` ⇒ 每次带 `UNIFIED_QUERY_NOT_BOUND`；`unified_semantic_query.UNIFIED_QUERY_ENTRIES` 含 `ai_application` 但零调用；`resolveSource` 只支持采购待到货本体绑定，无应用数据集适配 / 生产比率路径（A1 归档已登记） | **缺能力**（统一适配 + 生产比率数据集路径 + 开关接线） | 新增 `ai_application_unified_adapter.py`（数据集适配：授权求交 / 刷新校验 / 行级 dataStamp / 复用 `_evaluateOverdue/_evaluateRatio` 口径 / 语义版本解析 / citations 同形）；`unified_semantic_query.runUnifiedQuery` 增 `application` 分支；`ai_application_runtime` 按 `UNIFIED_SEMANTIC_QUERY_ENTRIES=…ai_application` 切换、成功才记统一来源、能力缺失回落旧路径保留降级、权限错误原样上抛 | A3（唯一提交方） |
| **R2 真实消息到下钻目标** | 历史消息 `analysisTarget` 只在 V1.5.1 前端类型中声明、后端无供给（真实消息面板不渲染）；流式 L1/L1C 不落库（刷新后无消息）；A2 仅有 `answerCard`/`applicationRun` 卡片映射，无 `RunRead → 消息字段（analysisTarget/executionId）` 纯映射；应用运行与通用问答 `/chat` 未贯通 | **缺能力**（目标供给 / 流式落库 / RunRead 映射）+ 缺联调证据 | `chat_analysis_target.py`（chat02-target/v1）；同步/SSE done/历史恢复三处供给；流式 L1/L1C 落库；`utils/analysisTarget.ts` + `utils/runReadMessage.ts` 纯映射（RunRead → applicationRun/executionId/analysisTarget，缺目标诊断）；`MessageItem`/`AnswerCard`/`AnswerDrilldownPanel` 接线与 `runId` 透传；`analysis_target` 隔离清空 | A3（唯一提交方） |
