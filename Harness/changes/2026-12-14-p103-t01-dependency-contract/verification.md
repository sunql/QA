# P1-03.T01 验证记录

测试库：`postgresql+asyncpg://qa_user:<REDACTED>@localhost:5433/qa_metadata_test_p009`（专用 scratch 库），
`TEST_NEO4J_URI=bolt://localhost:7688`。每条命令独立进程、串行。

## 1. 契约与写入半边

| 套件 | 结果 |
|---|---|
| `app/tests/unit/test_policy_decision_recorder.py` | 6 passed（三原语 / 契约形状三样例 / 列默认 NULL / 列接受快照） |
| `app/tests/integration/test_p103_dependency_contract.py::TestGuardRecordsSnapshot` | 2 passed：判定通过 ⇒ ContextVar 留指纹+资产；**拒绝路径不留快照** |
| `app/tests/integration/test_p103_dependency_contract.py::TestWriterPersistsSnapshot` | 2 passed：落库三列（指纹/版本/资产）；无快照 ⇒ 三列 NULL |
| 迁移 0209 往返 | downgrade → upgrade exit 0；`alembic heads` = 0209 单头 |

## 2. J03 消费半边（TestJ03FingerprintNarrowing，2 条）

| 用例 | 结果 |
|---|---|
| 指纹与当前授权一致 | 历史可见（防过度隔离） |
| 指纹不一致（模拟策略收窄） | 旧聚合值隔离（`ISOLATED_HISTORY_CONTENT` 占位） |

**RED-before 已验**：临时禁用指纹比对 ⇒ 收窄用例转红（隔离不发生）⇒ 恢复后转绿。

链路：消息行手工种入指纹（对照用例的指纹来自**守卫对同一 SQL 的真实判定**）⇒
`isolateUnverifiableHistory`（`/messages` 同一装配）⇒ `isVisible` SQL 分支先过
资产级核对，再比对执行时指纹与 `computeCurrentFingerprint` 重算值。

## 3. 回归

| 套件 | 结果 |
|---|---|
| `test_p0_09_t02_visible_history.py` | 10 passed |
| `test_p0_08_c05.py` | 7 passed |
| `test_chat_api.py` / `test_chat_service_state.py` / `test_history_replay_api.py` / `test_doc_qa_api.py` | 14 / 37 / 5 / 6 passed |

## 4. 边界（本批明确不做）

- **unknown 行（三列 NULL）**：维持资产级核对语义，不隔离 —— 推开会隔离全部存量
  历史，需业务确认追溯强度（决策项，见 summary「未做」）。
- **多步消息**：行上只有一个指纹（最后一次执行）⇒ 指纹比对只对 `message.sql`
  非空的回答生效；多步快照仍走逐步资产级核对。
- **legacy 模式**：无结构化判定 ⇒ 不记录、不比对（逐字不变）。
- **narrowed 后的「经授权重算」**：本批隔离占位文案与 C05 同款；重算入口随
  P0-05/P1-03 后续批次。

## 5. 静态检查

```
ruff check（resolver / history_visibility / recorder / 测试） → All checks passed
```
