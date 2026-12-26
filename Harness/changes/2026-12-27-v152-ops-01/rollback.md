# OPS-01 回退（rollback）· V1.5.2 第 2 批

> 回退 = **关一个开关**（`ENABLE_OPS_METRICS=false`）+ 可选回退本次代码提交。
> **不删数据、不回滚迁移、不改权限**；本包零迁移。

## 1. 运行态回退（一键）

```bash
export ENABLE_OPS_METRICS=false
# 重启后端（路由始终注册；开关关闭 ⇒ 端点对外 404）
```

回退后：

| 面 | 行为 |
|---|---|
| `GET /api/v1/ops-metrics/summary` `/executions` `/export` `/dictionary` | **404** |
| `GET/POST /api/v1/ops-feedback/**`（含 `/trace`） | **404** |
| 原调用明细（`session_message` / `session_token_usage` / `ai_application_run`） | **不动** |
| 反馈闭环案件与事件（`ops_feedback_case` / `ops_feedback_event`） | **不动**（审批与重跑历史保留） |
| 既有页面（看板 / 用量 / 评测页） | 面板显示「加载失败」提示，其余照常；导出 / 追溯按钮请求 404 |

## 2. 逐项核对（恢复前后各跑一遍）

| 核对项 | 恢复前 | 恢复后 |
|---|---|---|
| `ENABLE_OPS_METRICS` | `false` | `true` |
| `GET /ops-metrics/summary` | 404 | 200，`executionCount` 与恢复前一致；`degradedCount / degradationKnownCount / degradationUnknownCount` 与恢复前一致 |
| `GET /ops-metrics/export` | 404 | 200，`scope` 行与当前身份一致，执行号集合与 `/executions` 一致 |
| `GET /ops-feedback/cases` / `/trace` | 404 | 200，`total` 与恢复前一致 |
| `GET /ops-feedback/official-samples` | 404 | 200，`officialSampleCount` 一致 |
| `ops_feedback_case` / `ops_feedback_event` 行数 | N / M | N / M（**不因回退而变**） |
| `answer_feedback` 行数 | K | K（未复制、未改写） |
| `session_message` / `session_token_usage` / `ai_application_run` 行数 | 不变 | 不变 |

> 说明：本包把降级分类从代理口径改为显式口径 ⇒ **恢复后 `degradedCount` 与旧版本不同是预期**
> （旧值高估；差异见 `deliverables/metric-diff.csv`）。不把数值差当成回归，需比对口径。

## 3. 代码层回退（可选）

- 本包**无迁移**、无新表、无新开关；回退只需 revert 本包提交（`feat(ops01): …` + `docs(ops01): …`）。
- **不要** `alembic downgrade`（0232/0233 属其他包，本包未改迁移）。
- 回退代码后，`/ops-metrics/export`、`/ops-feedback/cases/{caseId}/trace` 随路由移除；
  前端旧版本不会调用它们（新前端若未回退会显示「导出失败」/「追踪信息加载失败」，不静默成功）。

## 4. 异常处置（越权 / 泄漏 / 业务写入）

1. **立即停受影响入口**：`ENABLE_OPS_METRICS=false`（运营面全部 404）；
2. 记录执行号、版本、影响范围（`ops_feedback_case` / `ops_feedback_event` 行）；
3. **越权 / 泄漏**：本包只读聚合与导出一律经 `OpsScope.forUser`；若怀疑范围失效，先关开关，
   检查导出响应是否带回跨用户执行号或正文标记（`verification.md` 的负例断言），再报主控；
4. **业务写入**：本包只写 `ops_feedback_case` / `ops_feedback_event` 两张自有表；业务表零写入。
   若出现业务表变更即为回归缺陷，立即停入口并报主控；
5. 恢复后重跑：
   - `app/tests/integration/test_v15_ops_01_ai_ops.py`
   - `app/tests/unit/test_v15_ops_01_metrics.py`
   - `app/tests/unit/test_feature_flags_two_state.py`
   - `app/tests/integration/test_governance_write_route_auth.py`
   - 前端 `src/pages/__tests__/v15_ops_01.test.tsx`、`src/api/__tests__/opsMetrics.test.ts`

## 5. 不得做的事

- ❌ 不得为「让数字对上旧版」而重新引入 `semantic_release_id IS NULL` 代理降级口径；
- ❌ 不得删除 `ops_feedback_case` / `ops_feedback_event`（审批与重跑历史是交付证据）；
- ❌ 不得放宽 `OpsScope` / `requireAdmin` 来「修 403」；
- ❌ 不得顺带改 `baseline.csv` 或调低覆盖率门槛；
- ❌ 不得在回退时动生产数据或写业务源；
- ❌ R11 回退时不得动 APP-02 的应用会话存储 / 首页用量采集（非本包范围）；P1 应用运营统计缺失不影响 P0 回退。
