# V1.4 D04 · 拒绝 / 降级 / 计量负例清单（reject-tests）

- 日期：2026-12-19　｜　分支：`feat/v14-d04`　｜　基线：`5f6e6e99`
- 口径：只登记**本轮已实测**的行；未执行写明原因与复跑命令。
- 沿用 V1.3 `Harness/changes/2026-12-16-v13-d04-p1-07/reject-tests.md` 的 R01–R34 负例（本轮回归通过，见 `verification.md`），本文件登记 V1.4 新增/修订行。

## 1. 拒绝类（许可校验）

| # | 触发条件 | 期望 | 自动化节点 | 实测 |
|---|---|---|---|---|
| V14-R01 | 研究链路：受控数据源 + 空授权名单 + 仅外部模型 | `ControlledDataModelDenied`；provider 调用 0 次；授权上下文复位 | `app/tests/integration/test_v14_d04_gaps.py::TestResearchAuthorizationGate::test_controlled_empty_allowlist_denies_external_model` | ✅ 通过 |
| V14-R02 | 研究链路：受控数据源 + 显式 `preferredModelId` 命中未授权外部模型 | 同样拒绝（显式模型不绕许可） | `...::test_explicit_preferred_model_is_also_gated` | ✅ 通过 |
| V14-R03 | 研究链路：受控数据源 + 授权名单含该外部模型 | 放行并返回该配置 | `...::test_allowlisted_external_model_is_allowed` | ✅ 通过 |
| V14-R04 | Agent 直跑：受控数据源 + 外部模型配置 + 空名单 | 工具执行前拒绝；工具 handler 调用 0 次；无计量行 | `...::TestAgentDirectRunGaps::test_direct_run_denies_unauthorized_external_model` | ✅ 通过 |
| V14-R05 | 并发硬上限 1：超额等待请求被取消 | 从未拿到槽位 ⇒ provider 调用 0 次 | `...::TestConcurrencyHardLimit::test_over_limit_waiter_cancelled_never_calls_provider` | ✅ 通过 |

## 2. 降级 / 失败计量类

| # | 触发条件 | 期望 | 自动化节点 | 实测 |
|---|---|---|---|---|
| V14-R06 | 特征规则解析：LLM 返回无法解析 JSON | 仍返回 503，但响应 token 已落账（钱先记账） | `...::TestFeatureRuleParseMetering::test_parse_failure_still_meters` | ✅ 通过 |
| V14-R07 | 特征规则解析：模型名查不到 `llm_config` | 落账但仍计费 0 且 `cost_source=unknown`（不是 free） | `...::TestFeatureRuleParseMetering::test_unpriced_model_is_unknown_not_free` | ✅ 通过 |
| V14-R08 | 导入增强：LLM 响应无法解析 | 降级为无增强，但 usage 保留（12/3 tokens） | `...::TestImportEnhanceMetering::test_enhancer_keeps_usage_when_response_unparseable` | ✅ 通过 |
| V14-R09 | 研究 SQL：一次逻辑调用内第 1 次成功、第 2 次超时 | 返回 None，但已测得 token 仍记 1 行（不双计） | `...::TestResearchSqlMetering::test_partial_success_timeout_still_recorded_once` | ✅ 通过 |
| V14-R10 | Embedding 门面 `embedWithUsage` 不带 purpose（wiki 自行记账） | 会话账本 0 行（防双计） | `...::TestEmbeddingMetering::test_embed_without_purpose_does_not_double_count` | ✅ 通过 |
| V14-R11 | 供应商汇总缺失 / 关键字段 None | 状态 UNKNOWN，不回填 0 | `app/tests/unit/test_v14_d04_usage_gap.py::TestProviderReconciliation::test_missing_provider_summary_is_unknown_not_zero` / `::test_missing_field_is_unknown_not_zero` | ✅ 通过 |
| V14-R12 | 失效/超时瞬态错误重试 | TimeoutError 可重试但总预算仍为 2 | `app/tests/unit/test_v13_d04_retry_budget.py::TestClientLevelBoundedRetry::test_timeout_is_transient_and_retried_bounded` | ✅ 通过 |

## 3. 放行 / 默认值类

| # | 触发条件 | 期望 | 自动化节点 | 实测 |
|---|---|---|---|---|
| V14-R13 | 历史配置部分更新（只改 temperature） | 保留管理员原 weight=3 / threshold=0.9 / maxInputTokens=64000 | `...::TestHistoricalAndAdminConfiguredValuesPreserved::test_partial_update_keeps_existing_weight_and_threshold` | ✅ 通过 |
| V14-R14 | 空白新建（仅身份字段） | 落库 weight=10 / cost_threshold=0.05（后端唯一默认） | `...::TestBlankCreateUsesBackendDefaults::test_blank_create_applies_weight_10_and_threshold_005` | ✅ 通过 |
| V14-R15 | 显式传入 weight=7 / costThreshold=0.25 | 不被默认值覆盖 | `...::TestBlankCreateUsesBackendDefaults::test_explicit_values_are_not_overridden` | ✅ 通过 |
| V14-R16 | 前端新建页 | 调用 `GET /models/defaults`，表单显示并提交 10 / 0.05；编辑历史配置不读取默认值 | `frontend/src/tests/ModelConfigPage.test.tsx::ModelConfigPage 新建默认值（V1.4 D04.03）` | ✅ 通过（17 tests 中新增 2） |

## 4. 未执行项（原因 + 复跑命令）

| 项 | 原因 | 复跑命令 |
|---|---|---|
| 生产灰度真实供应商调用计数 | 不部署生产、不外发；无供应商账单访问 | 按 D07 清单；导出脱敏账单后 `reconcileProviderSummary(rows, providerSummary=...)` |
| DQ/特征/导入注入/发现/合同/文档关系/doc_qa/报表的受控拒绝 | 请求体无 `datasourceId`（元数据或文档密级）或默认无客户端；需产品口径 | 口径确定后按 `test_v13_d04_route_policy.py` 模板补测 |
| 真实外部 provider 付费调用 | 按要求不得主动产生未经批准的付费调用 | 不执行；仅本地 fake provider 计数 |
| b03 wiki 向量删除 Milvus 套件 | 本地 Milvus 非独占端口（19530），其模块级守卫拒绝（既有环境约束） | 使用独占 Milvus 端口/实例后 `pytest app/tests/integration/test_b03_wiki_vector_delete.py` |
| 3 条既有 local_import_service 失败 | 既有测试替身 `PoisoningOntologyService.createProperty` 不接受 `sync_embedding` 参数，与本次改动路径无关（本包未改该替身/路径） | `pytest app/tests/services/test_local_import_service.py`（需既有维护方修替身） |
