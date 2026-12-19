# V1.4 D04 · 任务登记与证据分类（tasks）

- 日期：2026-12-19　｜　分支：`feat/v14-d04`　｜　基线：`5f6e6e99`
- 分类：**已有证据**（复用/引用）｜**仅补测**（实现已正确）｜**需修改**（已落地）｜**外部待验**（责任方/复跑）

## D04.01　按入口与能力建立实调清单，覆盖要求项；核查统一 SDK 是否已落账

- **结论：需修改（已落地）**
- 交付：`call-inventory.csv`（40 行，覆盖导入增强、质量和特征规则、研究 SQL、本体发现、向量化、Agent 直跑、文档、Wiki、研究、报表 + chat 全分支/OCR/rerank/vision 边界）、`route-policy.csv`、`dedup-gaps.md`。
- 「统一 SDK 是否已落账」结论见 `design.md §5`：统一客户端层已存在；V1.4 前落账不完整（4 类实证漏口）；V1.4 后清单内实际调用点均落三本账之一或明确不适用。
- 证据：`git grep` 调用点核对 + 新增测试节点（见 `verification.md`）。

## D04.02　对实证缺口补统一记录与许可校验；区分逻辑请求/尝试/供应商请求/计量单位；补超时、部分成功、降级及并发硬额度测试

- **结论：需修改（已落地） + 仅补测（超时/并发）**
- 需修改已落地：
  - 研究 SQL 计量（`MeteredClient` + `finally` 记账，purpose=`research_sql`）；
  - 特征规则 / DQ 规则 / 导入增强统一计量（`utility_usage.py`，purpose 三个 + 合成会话键）；
  - Embedding 门面统一计量（`generateEmbedding` / `storeQueryEmbedding` / `searchSimilarQueries` / 带 purpose 的 `embedWithUsage`；wiki 不带 purpose 不双计）；
  - Agent 直跑记账钩子（`usageSessionId`，purpose=`agent_runtime_direct`）+ 受控数据源+llm_config 许可校验；
  - 研究链路许可交集 + 研究执行上下文（executionId=runStateId）。
- 仅补测：超时属瞬态并重试 1 次（`test_v13_d04_retry_budget.py::...test_timeout_is_transient_and_retried_bounded`）；并发硬上限受限请求不调用外部模型（`test_v14_d04_gaps.py::TestConcurrencyHardLimit`）；部分成功（研究 SQL 第 2 次超时仍记 1 行、导入增强解析失败保留 usage）；降级不双计（V1.3 R23–R27 复用，本轮回归通过）。
- 外部待验（不虚报）：
  - 许可口径缺口：doc_qa、报表摘要、本体发现、合同条款、文档关系、DQ/特征解析、导入注入客户端（入口无 datasourceId 或非表级 ACL）→ 产品侧定义口径；
  - 编排 run 级硬配额并发 → A02/D05 域（沿用 V1.3 摘要 P2）；
  - 生产灰度真实 provider 计数 → 发布负责人 / D07。
- 旧七条与本次报告去重：`dedup-gaps.md`（发现候选实为已落运行账本；文档向量化/查询向量实际调用点更正为 `EmbeddingService` 门面；Wiki/编排/合同/文档关系为独立账本非漏计）。

## D04.03　新建页读取后端唯一默认值；UI 与 API 新建比对；保留历史配置及管理员显式值

- **结论：需修改（已落地）**
- 后端：`LlmConfigDefaults` + `llmConfigDefaults()` + `GET /api/v1/models/defaults`；
- 前端：`ModelConfigPage` 新建读取后端默认值（weight 10 / threshold 0.05 / maxInputTokens 8000），编辑不读取默认值；`ModelConfigCreate` 可缺省字段由后端默认；
- 证据：
  - 后端集成 `test_v14_d04_model_defaults.py`（6 passed）：默认值端点、空白新建落库 10/0.05、显式值不覆盖、历史配置部分更新保留 3/0.9/64000、显式更新生效；
  - 前端 `ModelConfigPage.test.tsx` 新增 2 条（后端默认填充并提交 10/0.05；编辑历史配置不读默认值且保留 2/1）→ 受影响的 3 个前端测试文件 43 passed；`npm run build` exit 0。

## D04.04　一轮多次模型调用对照亲和窗口，交 V38 决策；批准前不改路由；调用费用仍逐次记录

- **结论：已有证据（只补测取证，不改行为）**
- 交付：`round-vs-calls.csv`、`v38-affinity-decision.md`；
- 实测：一轮 = 1 个问答、4 次 provider 调用（plan/sql/chart_label/answer）、费用 4×0.00002=0.00008 USD、3 行计量、sessionTurnCount=3、affinityTurns=3 ⇒ 3<3 假，一轮即出窗；
- 测试：`TestAffinityWindowVsRoundCalls`（集成 + 路由器纯函数对照，2 passed）；
- 未改 `ModelRouterService` 亲和逻辑与 `SESSION_AFFINITY_TURNS` 默认值；建议 C（按完成问答计轮，费用逐次记录）待 V38 批准。
- 下游：V38 业务决策人 / 产品；A02 若改轮次口径需对齐执行上下文。

## D04.05　脱敏对账供应商汇总与平台账；无法获得实际用量记 unknown；不得主动产生未经付费调用

- **结论：需修改（已落地分类/对账函数） + 外部待验（真实供应商账单）**
- 代码：`classifyUsageGap`（UNMETERED / COST_UNKNOWN / NO_COST_ZERO_PRICE / TOKEN_MISMATCH / MATCH，含 reason/owner/recheck）、`reconcileProviderSummary`（缺汇总或字段 None ⇒ UNKNOWN，不写 0）；
- 交付：`provider-reconciliation.csv`、`unmetered-vs-no-cost.csv`；
- 实测单元：`test_v14_d04_usage_gap.py`（未知/缺字段不写 0、未计量 vs 无费用分开、token 差）；
- 真实供应商账单：**UNKNOWN**（未获得账单访问；本包 0 次真实付费调用）；责任方：发布负责人/采购管理员；复跑：导出脱敏汇总后调用 `reconcileProviderSummary`。

## 交付物 / 下游

| 交付物 | 位置 | 下游 |
|---|---|---|
| 调用清单/路由策略/用量差异/拒绝负例 | `call-inventory.csv` / `route-policy.csv` / `usage-diff.csv` / `reject-tests.md` | A02 / B01 / D07 |
| 去重缺口与未计量/无费用分类 | `dedup-gaps.md` / `unmetered-vs-no-cost.csv` | D07 / D10 |
| 供应商对账 | `provider-reconciliation.csv` | 发布负责人 / D07 |
| V38 对照与建议 | `round-vs-calls.csv` / `v38-affinity-decision.md` | V38 业务决策人 / A02 |
| V30 实际行为（D10） | `summary.md §6` | D10 |
