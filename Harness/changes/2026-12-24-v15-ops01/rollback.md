# OPS-01 回退（rollback）

> 回退 = **关一个开关**。不删数据、不回滚迁移、不改权限。

## 1. 一键回退

```bash
# 关闭 OPS-01 的运营聚合与反馈入口（默认即关 ⇒ 生产未开启时无需操作）
export ENABLE_OPS_METRICS=false
# 重启后端（路由始终注册，开关关闭 ⇒ 端点对外 404）
```

回退后：

| 面 | 行为 |
|---|---|
| `GET /api/v1/ops-metrics/summary` `/executions` `/dictionary` | **404**（未开启 ⇒ 这个面不存在） |
| `GET /api/v1/ops-feedback/**` | **404** |
| `POST /api/v1/ops-feedback/**` | **404** |
| 原调用明细（`session_message` / `session_token_usage`） | **不动** |
| 反馈闭环案件与事件（`ops_feedback_case` / `ops_feedback_event`） | **不动**（审批与重跑历史保留） |
| 既有页面（看板 / 用量 / 评测页） | 面板区域显示「加载失败」提示，**其余部分照常** |

## 2. 逐项核对（恢复前后各跑一遍）

| 核对项 | 恢复前 | 恢复后 |
|---|---|---|
| `ENABLE_OPS_METRICS` | `false` | `true` |
| `GET /ops-metrics/summary` | 404 | 200，`executionCount` 与恢复前一致 |
| `GET /ops-feedback/cases` | 404 | 200，`total` 与恢复前一致 |
| `GET /ops-feedback/official-samples` | 404 | 200，`officialSampleCount` 与恢复前一致 |
| `ops_feedback_case` 行数 | N | N（**不因回退而变**） |
| `ops_feedback_event` 行数 | M | M（**审批与重跑历史保留**） |
| `answer_feedback` 行数 | K | K（**未复制、未改写**） |
| `session_message` / `session_token_usage` 行数 | 不变 | 不变 |

## 3. 数据层回退（**通常不需要**）

只有在本包被**明确否决**（例如主控决定撤销 OPS-01 整包）时才需要：

```bash
# ⚠️ 删表会**一并删除审批与重跑历史** ⇒ 先导出
psql "$DATABASE_URL" -c "\copy (select * from ops_feedback_case) to 'ops_feedback_case.csv' csv header"
psql "$DATABASE_URL" -c "\copy (select * from ops_feedback_event) to 'ops_feedback_event.csv' csv header"
cd backend && DATABASE_URL=... alembic downgrade 0229
```

- `alembic downgrade 0229` 会 drop `ops_feedback_case` 与 `ops_feedback_event`；
- **不改写** `answer_feedback` / `session_message` / `session_token_usage`（本包只读）；
- ⚠️ 迁移链提醒：本分支 `0232` 的 `down_revision = "0229"`；主线合入 0230 / 0231
  后需先改接（见 `design.md` §9）。

## 4. 异常处置（越权 / 泄漏 / 业务写入）

按 §5.4「灰度与回退」的顺序：

1. **立即停止受影响入口**：`ENABLE_OPS_METRICS=false`（运营面全部 404）；
2. 记录执行号、版本与影响范围（案件 id / `ops_feedback_event` 行）；
3. 若发现**正文泄漏**：检查是否新增了带正文的字段 —— 本包设计上不下发正文，
   泄漏只可能来自「有人改了明细 DTO」⇒ 复核 `facts.py::_mergeFacts` 与
   `domain/ops_metrics_schemas.py`；
4. 若发现**业务写入**：本包只有写 `ops_feedback_case` / `ops_feedback_event`
   两张**新增**表 ⇒ 不可能写业务表；一旦出现即为回归缺陷，立即停入口并报主控；
5. 恢复后重跑：`test_v15_ops_01_ai_ops.py`（正反例）+ `test_feature_flags_two_state.py`
   + `test_governance_write_route_auth.py`。

## 5. 不得做的事

- ❌ 不得为了「让测试过」而删 `ops_feedback_case` / `ops_feedback_event` 的行
  （审批与重跑历史是交付证据）；
- ❌ 不得通过放宽 `requireAdmin` / 放开受限范围来「修 403」；
- ❌ 不得在回退时顺手改 `baseline.csv`（CI 基线由 INT-08 重算）。
