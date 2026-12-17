# D04 · P1-07 拒绝场景清单（reject-tests）

> 交付对象：A02 / B01 / D07　｜　包号：D04 · P1-07　｜　分支：`feat/v13-d04-p1-07`
> 基线：`993e7718`（origin/main）　｜　本包提交：`a61a599a` + `cc51945b`　｜　日期：2026-12-17

本清单登记**模型路由层「拒绝 / 降级 / 放行」的负例**及其**实测**结论。
每行给出：触发条件、期望的 HTTP 契约、自动化节点（可重跑）、实测结果。

⚠️ 口径：本清单只登记**已实测**的行。未实测的写「未执行 + 原因 + 复跑命令」。

---

## 1. 拒绝类（明确失败，绝不静默放行）

| # | 触发条件 | 期望 | 自动化节点 | 实测 |
|---|---|---|---|---|
| R01 | 受控数据（`table_acl_enabled=true`）+ **空授权名单** + 候选池只有外部模型 | 403 `CONTROLLED_DATA_MODEL_DENIED`；**provider 调用 0 次** | `app/tests/integration/test_v13_d04_route_policy.py::TestNoUnauthorizedExternalCall::test_empty_allowlist_makes_zero_provider_calls` | ✅ 通过（403；`llm.calls == 0`） |
| R02 | 候选池里**没有 chat 能力**模型（只有 embedding） | 503「没有可用于对话的模型」；provider 调用 0 次 | 同文件 `::test_no_candidate_makes_zero_provider_calls` | ✅ 通过 |
| R03 | 显式指定 **embedding** 能力模型来提问 | 422「不是对话模型」；provider 调用 0 次 | `app/tests/integration/test_p107_model_gateway.py::TestCapabilityContract::test_explicitly_selected_embedding_model_is_rejected` | ✅ 通过（沿用 P1-07 批 2） |
| R04 | 受控数据 + 显式指定**未授权**外部模型 | 403 `CONTROLLED_DATA_MODEL_DENIED` | `app/tests/integration/test_p107_model_gateway.py::TestControlledDataRouting::test_controlled_datasource_with_only_external_model_is_rejected`（覆盖「池内只有外部模型」形态） | ✅ 通过（沿用 P1-07 批 2） |
| R05 | 旧亲和模型被**撤授权**且**没有任何**合规模型 | 403；provider 调用 0 次 | `app/tests/integration/test_v13_d04_route_policy.py::TestAffinityRevocation::test_revoked_affinity_without_any_authorized_model_is_denied` | ✅ 通过 |
| R06 | 路由层（单元）直接对受控+空名单候选池选模型 | 抛 `ControlledDataModelDenied`（403 家族） | `app/tests/unit/test_v13_d04_route_authorization.py::TestAuthorizationIntersection::test_controlled_with_empty_allowlist_rejects_external_only_pool` | ✅ 通过 |
| R07 | 降级候选池里**只有**未授权模型 | 降级返回 `None`（⇒ 上层明确失败，不静默换模型） | `app/tests/unit/test_v13_d04_route_authorization.py::TestFallbackIsRejudged::test_fallback_returns_none_when_only_unauthorized_remain` | ✅ 通过 |
| R08 | 请求 **rerank** 能力但候选池只有 chat 模型 | 503「没有可用于重排的模型」；**不**落到 chat 顶替 | `app/tests/unit/test_v13_d04_route_authorization.py::TestCapabilityUnavailable::test_rerank_without_candidates_raises_capability_error` | ✅ 通过 |
| R09 | 请求 **vision** 能力但候选池只有 chat 模型 | 503「没有可用于视觉的模型」；**不**落到 chat 顶替 | 同文件 `::test_vision_without_candidates_raises_capability_error` | ✅ 通过 |
| R10 | 能力不可用 **优先于** 授权闸报错 | 报「无该能力模型」而不是「受控数据未授权」 | 同文件 `::test_capability_check_precedes_authorization_check` | ✅ 通过 |

## 2. 降级类（只在**合规集合**内降级）

| # | 触发条件 | 期望 | 自动化节点 | 实测 |
|---|---|---|---|---|
| R11 | 会话成本超**软预算** + 最便宜的模型**被禁外发** | 降级只能落在合规集合内（挑合规里最便宜的），**不得**挑未授权的便宜模型 | `app/tests/unit/test_v13_d04_route_authorization.py::TestBudgetDegradationStaysAuthorized::test_over_budget_degrades_to_cheapest_authorized_model` | ✅ 通过 |
| R12 | 同上（API 链路） | 实际服务模型 = 合规的那个 | `app/tests/integration/test_v13_d04_route_policy.py::TestBudgetDegradationWithinAuthorizedSet::test_over_budget_degrades_to_authorized_even_if_cheaper_is_forbidden` | ✅ 通过 |
| R13 | 超软预算 + 合规集合为空 | 403（不放宽名单去降级） | `app/tests/unit/test_v13_d04_route_authorization.py::TestBudgetDegradationStaysAuthorized::test_over_budget_with_only_forbidden_cheapest_is_rejected` | ✅ 通过 |
| R14 | 主模型失败 + 有**同能力**备选 | 降级到同能力模型（200）；**不**跨能力 | `app/tests/integration/test_p107_model_gateway.py::TestFallbackBoundary::test_primary_failure_falls_back_to_same_capability_model` / `::test_fallback_never_drops_to_embedding_model` | ✅ 通过（沿用 P1-07 批 2） |
| R15 | 主模型失败 + **无**候选 | 明确失败（非 500 空体） | `app/tests/integration/test_p107_model_gateway.py::TestFallbackBoundary::test_no_candidate_gives_clear_error_not_500` | ✅ 通过（沿用 P1-07 批 2） |

## 3. 重试 / 配额类（有界，绝不叠乘）

| # | 触发条件 | 期望 | 自动化节点 | 实测 |
|---|---|---|---|---|
| R16 | 瞬态错误（503） | 客户端层重试**恰好 1 次**（总 2 次） | `app/tests/unit/test_v13_d04_retry_budget.py::TestClientLevelBoundedRetry::test_transient_error_is_retried_once` | ✅ 通过 |
| R17 | 限流（429） | 属瞬态 ⇒ 可重试 1 次 | 同文件 `::test_rate_limit_is_transient` | ✅ 通过 |
| R18 | 永久错误（401） | **一次都不重试**（不白等退避窗口） | 同文件 `::test_permanent_error_is_not_retried` | ✅ 通过 |
| R19 | 应用层重试 × 客户端层重试 | 合计 = 总预算（2 次），**不是 4 次** | 同文件 `::TestNoRetryMultiplication::test_app_and_client_layers_do_not_multiply` | ✅ 通过 |
| R20 | SDK 内部重试层 | **必须关闭**（`max_retries == 0`） | 同文件 `::TestSdkClientConstruction::test_openai_client_disables_sdk_retries_and_sets_timeout` / `::test_embedding_client_disables_sdk_retries_and_sets_timeout` | ✅ 通过 |
| R21 | 并发争用**最后一个**槽位后等待者被取消 | 槽位**归还**（不泄漏）；等待者**从未发起调用**（无计量行） | `app/tests/unit/test_v13_d04_concurrency_quota.py::TestReleaseOnCancel::test_cancelled_waiter_does_not_leak_the_slot` / `::test_cancelled_waiter_never_calls_the_provider` | ✅ 通过 |
| R22 | 并发峰值 | 不得超过 limit（**不超发**） | 同文件 `::TestNoOverIssuing::test_concurrency_never_exceeds_limit` | ✅ 通过 |

## 4. 计量类（失败也是计量路径；不漏记、不双计）

| # | 触发条件 | 期望 | 自动化节点 | 实测 |
|---|---|---|---|---|
| R23 | 失败且**无**降级候选 | 失败尝试也要有留痕行（`failed_*`） | `app/tests/integration/test_p107_model_gateway.py::TestMeteringCompleteness::test_failed_call_without_fallback_is_still_metered` | ✅ 通过（沿用 P1-07 批 2） |
| R24 | 失败后降级成功 | 失败尝试 1 行（`fallback_*`）+ 成功尝试 1 行（measured），**同一批 token 不记两次** | 同文件 `::test_failed_then_fallback_records_both_attempts` | ✅ 通过（沿用 P1-07 批 2） |
| R25 | 降级路径整体对账 | 账本 token 合计 == 响应报告的 `tokensUsed`（差 0） | `app/tests/integration/test_v13_d04_usage_reconcile.py::TestFailedAttemptIsAuditedNotDoubleCounted::test_failed_then_fallback_keeps_ledger_consistent` | ✅ 通过（`tokenDelta == 0`） |
| R26 | 正常路径整体对账 | 同上 | `app/tests/integration/test_v13_d04_usage_reconcile.py::TestLedgerMatchesReportedUsage::test_ledger_tokens_equal_reported_tokens` | ✅ 通过（`tokenDelta == 0`） |
| R27 | 跨账本冒领 | chat 的调用**不得**出现在 wiki 账本 | 同文件 `::test_ledger_does_not_leak_into_wiki_ledger` | ✅ 通过（wiki 账本 0 行） |
| R28 | 密钥卫生 | 响应体与日志都不得出现明文密钥 | `app/tests/integration/test_p107_model_gateway.py::TestSecretHygiene::test_plaintext_key_never_appears_in_error_payload` | ✅ 通过（沿用 P1-07 批 2） |

## 5. 放行类（默认行为零变化）

| # | 触发条件 | 期望 | 自动化节点 | 实测 |
|---|---|---|---|---|
| R29 | **未受控**数据源 + 外部模型 | 照常可用（授权闸不生效） | `app/tests/integration/test_p107_model_gateway.py::TestControlledDataRouting::test_uncontrolled_datasource_is_unaffected` + `app/tests/unit/test_v13_d04_route_authorization.py::TestAmbientAuthorizationContext::test_cleared_context_disables_enforcement` | ✅ 通过 |
| R30 | **内部**模型（ollama / 回环 endpoint） | 恒可处理受控数据，无需名单 | `app/tests/integration/test_p107_model_gateway.py::TestControlledDataRouting::test_internal_model_needs_no_allowlist` | ✅ 通过（沿用 P1-07 批 2） |
| R31 | 授权名单内的外部模型 | 正常放行 | `app/tests/integration/test_p107_model_gateway.py::TestControlledDataRouting::test_allowlisted_external_model_is_authorized` | ✅ 通过（沿用 P1-07 批 2） |
| R32 | **早退分支**（供应商风险 / Agent 直调 / L4）在解析 LLM 客户端前 | 许可交集**已登记** ⇒ 不得绕过授权闸 | `app/tests/unit/test_v13_d04_route_authorization.py::TestEarlyBranchesAreGated::test_l4_branch_registers_authorization_first` / `::test_domain_branches_register_authorization_first` | ✅ 通过（提交 `cc51945b`；顺序不变量由源码定位钉死） |
| R33 | 不调 LLM 的分支（360° 视图 / 图谱推理） | **不**引入多余的交集登记与 DB 往返 | 同文件 `::test_non_llm_branches_do_not_need_registration` | ✅ 通过 |
| R34 | 登记交集时数据源读不到（不存在 / 停用 / DB 异常） | **不抛**；按不受控处理（不改变这些分支「失败就降级」的契约） | 同文件 `::TestRegisterAuthorizationForDatasource::test_unreadable_datasource_does_not_raise` | ✅ 通过 |

---

## 6. 未执行项（原因 + 复跑命令）

| 项 | 原因 | 复跑命令 |
|---|---|---|
| **重排（rerank）入口级拒绝** | 仓内**无 rerank 调用入口**（只有能力词表与契约）⇒ 无 API 面可验；已用路由层单元用例（R08）覆盖契约 | `cd backend && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly app/tests/unit/test_v13_d04_route_authorization.py` |
| **视觉（vision）入口级拒绝** | 无**独立** vision 调用入口；vision 是 chat 池超集（多模态问答走 chat 协议）⇒ 入口级等价于 chat 链路，已由 R01/R02 覆盖 | 同上 |
| **早退分支的入口级拒绝（端到端）** | 已用**源码顺序不变量 + 登记口径**单测覆盖（R32–R34）；但「受控数据 + 空名单 ⇒ 供应商风险 / L4 分支返回 403 且 provider 调用 0 次」的**端到端**联测需要稳定命中 AGENT_RUN / SUPPLIER_RISK 意图（意图分类不确定 ⇒ 难以确定性构造）⇒ 登记为待验 | 复跑：`cd backend && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly app/tests/unit/test_v13_d04_route_authorization.py`；端到端用例待 D07 联验窗口补 |
| **doc_qa / wiki_qa / 研究 / 报表 的受控拒绝** | 这四个入口的请求体**没有 `datasourceId`** ⇒ 无法按「表级数据权限」判定受控（口径缺口，见 `route-policy.csv` 的「缺口」列）⇒ **不虚报**已接入 | 需要产品侧先补 `datasourceId` 或另立敏感口径；届时按 `app/tests/integration/test_v13_d04_route_policy.py` 同款模板补测 |
| **Oracle 业务源只读联测** | 本包不部署、不连生产业务库；受控数据判定只读 `data_source.table_acl_enabled` 一列 | 交接后由 B03 / D07 在同版本候选上联测 |
| **生产灰度下的实际 provider 调用计数** | 不代签、不发生产流量；本包只提供本地替身计数证据 | 生产放行需发布负责人按 D07 清单执行 |

---

## 7. 复跑总入口

```bash
cd backend
source /tmp/d04_env.sh   # TEST_DATABASE_URL=…/qa_metadata_test_v13d04
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v13_d04_route_authorization.py \
  app/tests/unit/test_v13_d04_retry_budget.py \
  app/tests/unit/test_v13_d04_usage_reconcile.py \
  app/tests/unit/test_v13_d04_concurrency_quota.py \
  app/tests/integration/test_v13_d04_route_policy.py \
  app/tests/integration/test_v13_d04_usage_reconcile.py \
  app/tests/integration/test_p107_model_gateway.py
```
