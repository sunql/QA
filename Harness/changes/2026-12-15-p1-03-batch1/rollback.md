# P1-03 V1.2 回退方案

## 触发条件

1. 逐步依赖记录导致多步执行报错/性能异常；
2. 历史可见性逐步指纹校验误隔离合法回答（如新字段形态不符预期）。

## 回退步骤

本批无迁移、无数据回填（仅在 `steps_snapshot` JSON 中新增 `dependency` 字段）：

1. 停新写入：回退 `chat_multistep.py` / `chat_stream_multistep.py` / `chat_helpers.py`
   的改动（或还原到本批之前提交），不再写 `steps_snapshot[].dependency`；
2. 保留兼容读取：`history_visibility._stepsSnapshotNoLongerAllowed` 对缺少
   `dependency` 的旧记录按既有资产级核对处理（本批已保证）；若需一并回退，
   恢复为只做资产级 SQL 核对、`_dependencyStatus` 对多步返回 unknown；
3. 清理：`stepDependencyScope`/步骤快照为 ContextVar 进程内状态，重启进程自然清空；
4. 禁止：不得恢复「只取最后一步指纹后放行」旧行为；旧多步缺依赖按 unknown
   处理（不默认有权）。

## 回退后复验

```bash
uv run pytest -q -p no:randomly \
  app/tests/integration/test_p103_dependency_contract.py \
  app/tests/integration/test_p0_09_t01_asset_key_gate.py \
  app/tests/integration/test_p103_t02_legacy_baseline.py \
  app/tests/unit/test_policy_decision_recorder.py
```

回退后 X01（两步收窄隔离）与 X02（新执行清新步骤快照）预期失败，属已知风险；
应尽快修复而非长期保留。
