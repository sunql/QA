# D04 · P1-07 回退演练（rollback）

> 包号：D04 · P1-07　｜　基线：`993e7718`　｜　本包提交：`a61a599a`　｜　日期：2026-12-17
> 任务书 §6：「回退演练　停用未验证入口或切回许可内模型，**不放宽名单**。」

---

## 1. 回退原则（不可协商）

1. **不放宽授权名单**：`LLM_CONTROLLED_DATA_ALLOWED_MODELS` 只能**收窄**，
   回退时**不得**为了让请求通过而把外部模型加进名单。
2. **不删数据**：本包的两处 schema 变更（迁移 0217 的 `execution_id` 列）
   是**只增的观测字段** ⇒ 回退 = 停用入口，**不需要**数据修复。
3. **回退目标 = 上一可用配置**：模型配置停用是**软删除**（`is_active=false`），
   数据行与计量行都不动 ⇒ 回退（重新启用）不需要数据修复。
4. **本包不部署生产**：下列演练全部在本地隔离环境完成；生产放行需发布负责人
   按 D07 清单执行。

## 2. 回退开关矩阵（按「可回退性」排序）

| # | 能力 | 回退方式 | 数据影响 | 生效范围 |
|---|---|---|---|---|
| B1 | **许可交集**（路由层强制） | ① 把 `data_source.table_acl_enabled` 置 false（数据源不再受控）⇒ 交集不生效；② 或把受影响模型换成**内部**模型（ollama / 回环 endpoint）⇒ 无需名单 | 无（不改任何数据行） | 立即（system_config / data_source 运行时生效） |
| B2 | **显式模型授权闸**（403） | 同 B1 | 无 | 立即 |
| B3 | **重试总预算**（SDK 内部层关闭 + 客户端层有界重试） | `LLM_SDK_MAX_RETRIES=1`（恢复 SDK 内部层）⇒ 变回「SDK 层兜底」；或 `LLM_REQUEST_TIMEOUT_SECONDS=600` 恢复旧超时 | 无 | 需重启（Settings 启动期读） |
| B4 | **客户端层重试** | 无需开关：它只在**上层未接管**时生效；上层接管时由 `suppressClientRetry()` 让位 ⇒ 关掉上层重试即等价于旧行为 | 无 | 立即 |
| B5 | **执行号入账**（`execution_id` 列） | 停用 = 不写该列（新行写 NULL）⇒ 与迁移前等价 | 无（NULL 即「未归属执行」） | 立即 |
| B6 | **迁移 0217** | `alembic downgrade 0216` ⇒ drop 列 + 索引 | **可逆**（只增字段，删列即丢弃观测值，不影响任何业务判定） | 需 DB 操作 |

⚠️ **B1 的适用边界**：把数据源改成「不受控」等于**放弃**该数据源的表级权限
灰度标记 ⇒ **不是**无成本动作。若只是为了「让 D04 的闸不生效」，优先用 B2
（换内部模型）或直接回退代码（revert 提交）⇒ **不**建议改 `table_acl_enabled`。

## 3. 已实测的回退演练

### 3.1 演练 1：停用主模型 ⇒ 路由回到「上一可用配置」且**计量不丢**

- 场景：两个 chat 模型（cheap / allowed），停用 cheap。
- 期望：路由切到 allowed；**三轮**（停用前 / 停用后 / 重新启用后）的计量行都在。
- 自动化节点：
  `app/tests/integration/test_p107_model_gateway.py::TestRollbackDrill::test_deactivate_and_reactivate_model_keeps_metering`
- 实测：✅ 通过（沿用 P1-07 批 2，本包复跑确认）。

### 3.2 演练 2：撤授权 ⇒ 立刻**明确拒绝**（不是静默换模型）

- 场景：受控数据源 + 名单 `model-a` ⇒ 第 1 轮正常；把名单改成空 ⇒ 第 2 轮。
- 期望：第 2 轮 403，**provider 调用 0 次**。
- 自动化节点：
  `app/tests/integration/test_v13_d04_route_policy.py::TestAffinityRevocation::test_revoked_affinity_without_any_authorized_model_is_denied`
- 实测：✅ 通过。

### 3.3 演练 3：降级路径回退 ⇒ 账本与报告值仍然一致

- 场景：主模型恒失败 + 有同能力备选。
- 期望：失败尝试有 `fallback_*` 留痕行；账本 token 合计 == 响应报告值（差 0）。
- 自动化节点：
  `app/tests/integration/test_v13_d04_usage_reconcile.py::TestFailedAttemptIsAuditedNotDoubleCounted::test_failed_then_fallback_keeps_ledger_consistent`
- 实测：✅ 通过。

### 3.4 演练 4：受控数据 ⇒ 切回**许可内**模型（内部模型）

- 场景：受控数据 + 内部模型（ollama，回环 endpoint）。
- 期望：无需任何名单即可放行（内部模型恒授权）。
- 自动化节点：
  `app/tests/integration/test_p107_model_gateway.py::TestControlledDataRouting::test_internal_model_needs_no_allowlist`
- 实测：✅ 通过（沿用 P1-07 批 2，本包复跑确认）。

## 4. 回退剧本（生产放行后若出现异常）

> ⛔ **本包不代签生产放行**；下列剧本供发布负责人执行。

| 症状 | 立即动作 | 回退动作 | 验证 |
|---|---|---|---|
| 受控数据源的问答**大面积 403**（授权名单写错 / 漏写） | 停止该数据源的 chat 入口 | ① 核对 `system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS` 与实际在用模型名是否一致（**只允许改名单，不允许改代码放宽**）；② 或把该数据源切到内部模型 | 复跑 `reject-tests.md` §1 的 R01 / R31 |
| provider **超时激增**（显式 120s 超时比旧 600s 严） | 观察 `LLM 调用瞬态失败` 告警频次 | 把 `LLM_REQUEST_TIMEOUT_SECONDS` 调回 600 并重启 | 复跑 `test_v13_d04_retry_budget.py` |
| 重试导致**调用次数翻倍**（观察到 provider 侧账单异常） | 停用受影响入口 | 把 `LLM_SDK_MAX_RETRIES` 设为 0（已是默认）并确认应用层重试窗口生效；必要时临时改 `RETRY_MAX_ATTEMPTS=1` | 复跑 `test_app_and_client_layers_do_not_multiply` |
| 计量**对不上**（账本 != 报告值） | 停止该入口，保留账本快照 | 回退代码到 `993e7718`（本包的 `execution_id` 只是观测列，不影响既有口径）⇒ 对账回到「按 session_id + 时间窗」 | 复跑 `test_v13_d04_usage_reconcile.py` |
| 需要**彻底回退**本包 | — | `git revert <D04 提交>`；如已上线迁移：`alembic downgrade 0216`（drop `execution_id` 列 + 索引，**不丢任何业务数据**） | 复跑 `test_p107_model_gateway.py`（19 条基线用例） |

## 5. 回退的不可逆点（必须先确认）

| 操作 | 可逆？ | 说明 |
|---|---|---|
| `alembic downgrade 0216` | ✅ 可逆 | 只 drop 一列 + 一索引；已写入的 `execution_id` 值**丢失**（观测值，非业务数据） |
| 代码 revert | ✅ 可逆 | 纯代码回退，无数据迁移依赖（迁移 0217 可保留不碍事） |
| 改 `LLM_CONTROLLED_DATA_ALLOWED_MODELS` | ✅ 可逆 | 运行时 KV，改回即可；**收窄**永远是安全的 |
| 改 `data_source.table_acl_enabled` | ⚠️ 有语义影响 | 会**改变该数据源受控与否的判定** ⇒ 不建议作为回退手段（除非确认是灰度误开） |
| 删除计量行 | ❌ **不可逆** | 任何情况下都**不得**用删行来「对平」账本 |
