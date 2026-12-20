# V1.4 D04 · 模型默认值与用量核算 —— 交接摘要（summary）

> 包号：**D04 · V1.4**（FIX-04 · V7、V8、V10、V38）　｜　分支：`feat/v14-d04`　｜　基线：`origin/main 5f6e6e99`
> 日期：2026-12-19　｜　状态：代码已提交、档案已归档；**未 push / 未开 PR / 未部署生产**

## 1. 一句话

把**模型新建默认值收口到后端唯一来源**（前端 1/1 → 后端 10/0.05）；按入口补全**统一用量计量**（研究 SQL、特征规则、质量规则、导入增强、全部 Embedding、Agent 直跑钩子）与**许可交集**（研究、Agent 直跑）；交付**旧七条×报告去重台账 / 供应商 unknown 对账 / V38 亲和窗口对照**；**未擅自改路由**，未发起真实付费调用。

## 2. 复用 / 改动 / 仅补测

- **复用**：#233 模型许可交集、重试总预算（`TOTAL_ATTEMPT_BUDGET=2`）、三本账与 `usage_reconciliation_service`；A02 执行上下文（研究入口与 Agent 直跑接同一执行号）；D08 工具注册表（未改）。
- **改动**（详见 `design.md §2`）：
  - 默认值：`schemas.py` `LlmConfigDefaults` + `llmConfigDefaults()`；`api/v1/model_config.py` `GET /models/defaults`；前端 `getModelDefaults()` / `ModelConfigPage`（新建读后端默认，编辑保留历史值）；
  - 计量：新增 `utility_usage.py`；`feature_rule_llm_service.py` / `data_quality_rule_llm_service.py` / `import_llm_enhancer.py` / `local_import_service.py`；`research_agent_execution.py` / `research_agent_ports.py`；`embedding_service.py` + 10 个调用点 purpose；`agent_runtime_service.py` + `api/v1/agent_runtime.py`；
  - 许可：`research_agent_model_resolution.py`；`agent_runtime_service.py`；
  - 执行号：`research_agent_service.py`（runTurn/resumeTurn 执行上下文）；
  - 对账：`usage_reconciliation_service.py`（`classifyUsageGap` / `reconcileProviderSummary`）。
- **仅补测**：超时瞬态重试、并发硬上限受限请求不调用 provider、部分成功/降级保留计量、默认值 UI/API 比对、供应商 unknown 不写 0。
- **外部待验**：真实供应商账单（unknown）；受控口径缺口（doc_qa/报表/发现/合同/文档关系/DQ/特征/导入注入）；编排 run 级硬配额（A02/D05）；生产灰度真实计数。

## 3. 实测结果（命令与退出码见 `verification.md`）

- 最终 D04 套件：**152 passed**（exit 0，真实 PG / 隔离环境 / 串行锁）
- 前端受影响 3 文件：**43 passed**（exit 0）；`npm run build` exit 0；`git diff --check` exit 0
- 验收矩阵：**C01–C05 全部 PASS**（D04-C01 默认值 10/0.05 且显式不覆盖；C02 重试/降级不双计不扩许可；C03 轮数=1 与 4 次调用费用并列 0.00008 USD；C04 未计量与无费用分开且差异有原因/责任人/复验；C05 并发超额受限请求 0 次外部调用）
- 未执行：全量 unit（纪律禁止）、真实供应商账单（无凭据）、b03 Milvus 套件（端口守卫）、3 条既有 local_import_service 替身漂移失败（与 D04 无关）

## 4. 关键读数

- **默认值**：前端旧 `EMPTY_FORM` weight=1 / costThreshold=1 / maxInputTokens=4096（**实测读数**）；后端 `LlmConfigCreate` weight=10 / cost_threshold=0.05 / max_input_tokens=8000（**实测读数**）。改后唯一来源 `GET /api/v1/models/defaults`（由 Pydantic 字段默认派生）；UI 与 API 空白新建均为 **10 / 0.05 / 8000**，历史配置/管理员显式值不被覆盖（集成 6 条 + 前端 2 条自证）。
- **V38 亲和窗口**：同一轮 4 次 provider 调用（plan/sql/chart_label/answer，费用合计 **0.000080 USD**）落 **3 行**计量，`getSessionTurnCount=3`，默认 `SESSION_AFFINITY_TURNS=3` ⇒ `3<3` 假 ⇒ **一轮即失效**。建议按「完成的用户问答」计轮、调用费用仍逐次记录；**未批准未改路由**（见 `v38-affinity-decision.md` / `round-vs-calls.csv`）。
- **供应商对账**：平台账可读（本地样本 60 tokens / 0.000080 USD 为测试替身）；供应商汇总**无法获得 ⇒ UNKNOWN（不写 0）**；未发起任何真实付费调用（0 次）。见 `provider-reconciliation.csv`。
- **去重**：旧七条中「本体发现候选」实为已落 `discovery_run` 运行账本（旧 route-policy 行过时更正）；「文档向量化/查询向量」旧行号不准确，实际全部经 `EmbeddingService` 门面已统一计量；Wiki/编排/合同/文档关系为独立账本或已有计量，非漏计。见 `dedup-gaps.md`。

## 5. 剩余阻塞与复跑

| 阻塞 | 类型 | 责任方 |
|---|---|---|
| 真实供应商账单汇总 | 外部待验（unknown） | 发布负责人 / 采购管理员 |
| 受控许可口径缺口（无 datasourceId 的入口） | 外部待验 | 产品侧 + D04 |
| V38 计轮口径 | 业务待决（当前保持现状） | V38 业务决策人 |
| 编排 run 级硬配额并发 | 域外（A02/D05） | A02/D05 |
| CI 基线重算 | **本包新增 2 个 integration 文件 ⇒ 需重算 CI 基线**（累计待 +6） | 批次主控（合并后统一重算） |
| 3 条既有 local_import_service 错误 | 既有测试替身漂移（非 D04） | 既有维护方 |

复跑总入口：见 `verification.md §1`（backend 152 passed / frontend 43 passed / build / diff-check）。

## 6. 给 D10 的 V30 实际行为与源码定位

V30（model-router.md 两处过时描述）实际行为：

1. **失败/降级留痕并非零 token**：`chat_usage.py` `_recordFailedUsage`（约 :508–537）与 `chat_service.py` `_callWithFallback`（约 :2690–2766）从异常/`Nl2SqlError.tokens` 读取已消耗 token（`consumedTokens`），可非零；`cost_source=estimated`。
2. **计量覆盖面远不止 NL2SQL + 回答**：clarify `chat_domain.py:108/127`、多步汇总 `chat_multistep.py:770/796`、流式输出 `chat_stream_output.py:161/170/187`、流式查询 `chat_stream_query.py:490/505`、流式多步 `chat_stream_multistep.py:252/279`、主回答 `chat_service.py:1570/1581`、图表标签 `chart_service.py:200`（并入 chart 行）、supplier_risk/agent_run `chat_domain.py:278/531`、L4 `chat_l4.py:190/206`；此外 V1.4 新增研究 SQL `research_agent_execution.py:generateStepSql`、特征/DQ/导入 `utility_usage.py` 调用点、Embedding `embedding_service.py` 门面、Agent 直跑 `agent_runtime_service.py`。
3. 回归：`test_v13_d04_route_policy.py`、`test_v13_d04_usage_reconcile.py`、`test_v13_d04_route_authorization.py`、`test_v14_d04_*.py` 全绿（152 passed）。

## 7. 提交清单（`feat/v14-d04`，未 push）

`d8ed3a25` 默认值 → `e8619406` 研究 SQL/许可 → `2d317fdf` 导入/DQ/特征 → `fb37b4ef` Embedding → `c854506a` Agent 直跑 → `3816bd59` 亲和测试 → `35eb9d7d` 对账分类/unknown → `4f7aa45c` 超时/并发测试 → `bcfe876f` 研究执行上下文 → 归档提交（本条）。

## 8. 最终判定

| 判定项 | 结论 | 依据 |
|---|---|---|
| **能否交接** | ✅ **可以** | 六件套 + 专项齐备；未执行项已写原因与复跑命令；无明文凭据/个人信息/未脱敏业务正文 |
| **能否验收** | ✅ **可以（D04 包内范围）** | C01–C05 全部 PASS；152 backend + 43 frontend + build；外部待验项已列责任方与复跑方式，不虚报 |
| **是否可启用** | ⚠️ **不可单独启用 / 需发布负责人裁决** | ① 本包未部署生产、未发起付费调用；② 真实供应商账单与生产灰度计数 unknown；③ V38 待业务批准（当前保持现状）；④ 无 datasourceId 的受控许可缺口仍在（外部待验）；⑤ 合并后须重算 CI 基线（+2 integration 文件）。启用条件：批次合入 + 基线重算 + D07/发布负责人放行 |
