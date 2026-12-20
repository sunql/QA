# 变更：v14-wiring 上游契约接线消费线 — Rollback（回退方案）

> 原则：**优先关开关 / 回滚代码**；回退不产生数据损失（隔离沙箱账本可保留审计）。

---

## 1. 回退分级（从轻到重）

| 级别 | 手段 | 影响面 | 前置条件 |
|---|---|---|---|
| **L0** | 关 `ENABLE_SEMANTIC_QUERY` | ONT-04 指标解释回到 legacy 降级口径（**响应逐字段与接线前一致**） | 无（开关默认关） |
| **L0'** | 关 `ENABLE_OBJECT_KNOWLEDGE` | ONT-04 整组端点 404，工作台回落 | 无（开关默认关） |
| **L0''** | 关 `ENABLE_ONTOLOGY_ACTIONS` | ONT-05 整组 404（含配置面与执行面） | 无（开关默认关） |
| **L1** | 回滚本包代码提交（**不动数据**） | 全部接线消失 | 无 |
| **L2** | `alembic downgrade 0222`（回退本包 `0223`） | 删 `ont05_intent` / `ont05_run` 的 `step_id` / `attempt` 两列 | 需 #270 的 `0222` 已合入（见 §3 警告） |

> ⚠️ **L0 是首选**：三个开关全部**默认关**，接线只在显式打开时生效 ⇒
> 生产侧当前行为与接线前**完全一致**，无需任何回退动作。

## 2. 逐接线点回退

### 2.1 W1（ONT-04 ← C4）

- **首选**：置 `ENABLE_SEMANTIC_QUERY=false` ⇒ `explainMetric` 不进入 C4 适配层，
  响应与接线前**逐字段一致**（`c4.available=false` / `reason="C4_NOT_DELIVERED"` /
  `semanticVersion=null` / legacy 汇总不变）。
- **代码回退**：`git revert f7bd123e`（只回退代码，**无数据变更**）。

### 2.2 W2 / W3（ONT-05 ← 语义版本 / 执行上下文）

- **首选**：置 `ENABLE_ONTOLOGY_ACTIONS=false` ⇒ 整组 404。
- **代码回退**：`git revert 7795f400`。
  ⚠️ 回退后 `ont05_intent` / `ont05_run` 的 `step_id` / `attempt` 两列**留在库里**
  （无害：ORM 不再声明 ⇒ alembic `downgrade 0222` 或下一次迁移处理；
  若跑 drift 守卫出现 `extra_column` 提示，先 `alembic downgrade 0222`）。
- **数据回退**：`ont05_*` 是**隔离沙箱账本**；按 ONT-05 原包的回退建议
  （保留隔离审计，不建议直接删表）。

## 3. 迁移 `0223` 回退警告

- `0223` 只**加列**（`step_id` 可空、`attempt` 默认 0），**零数据写入**；
  `downgrade` 只删列 ⇒ 数据表其余内容不受影响。
- ⚠️ **不建议**为了回退接线而 `downgrade`：那会丢掉已落库的步骤号 / 尝试号
  （仅隔离沙箱账本，生产价值为零），却让 ORM 与迁移再次错位。
- ⚠️ **`down_revision = "0222"` ⇒ 本包的迁移只能回退到 `0222`**
  （`alembic downgrade 0222`），而 `0222` 是 **P1-08 PR #270** 的迁移 ⇒
  **回退本包前必须先有 #270 在 main 上**（否则迁移链本身不完整，
  `alembic` 直接报 `KeyError: '0222'`）。
- ⚠️ 若 #270 最终**未**按 `0222` 合入（改号 / 重排），本包只需改
  `down_revision` 字面量（迁移体不变）即可重新对齐。

## 4. 回退后必跑校验

```bash
cd backend
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/<专用库>"
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_ont04_query_contract.py \
  app/tests/unit/test_v14_ont05_policy.py \
  app/tests/unit/test_orm_schema_ssot.py \
  app/tests/unit/test_schema_drift.py \
  app/tests/integration/test_v14_ont04_instances.py \
  app/tests/integration/test_v14_ont05_sandbox.py
```

| 校验 | 期望 |
|---|---|
| `alembic heads` | 单 head |
| `alembic current` | 与期望版本一致 |
| ORM ↔ DB drift | 无 `extra_column` / `missing_column` |
| ONT-04 指标解释（开关关） | `c4.available=false` / `semanticVersion=null` / legacy 汇总不变 |

## 5. 生产影响评估

| 项 | 结论 |
|---|---|
| 生产部署 | **未部署**（本包只提交，未 push / 未开 PR / 未合并） |
| 生产数据变更 | **无**（新迁移只在新沙箱表上加列；`semantic_release` / 业务表零写入） |
| 生产外部副作用 | **无**（通用动作仍只在隔离沙箱；不催交 / 不发送 / 不写 ERP / 不推消息） |
| 生产开关状态 | 三个开关均**默认关** ⇒ 即使代码上线，行为与接线前一致 |
