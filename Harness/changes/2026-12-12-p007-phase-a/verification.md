# P0-07 验证记录

执行环境（别名）：专用 PG `qa_metadata_test_p007` @ localhost:5433（迁移 0207），
测试 Neo4j `bolt://localhost:7688`。**同库串行、一次一个 pytest 文件。**

## 1. 验收命令与退出码

```bash
cd backend
TEST_DATABASE_URL=postgresql+asyncpg://…/qa_metadata_test_p007 \
DATABASE_URL=… TEST_NEO4J_URI=bolt://localhost:7688 \
uv run pytest -vv -s -p no:randomly app/tests/integration/test_p0_07_acceptance.py
```

| 项 | 结果 |
|---|---|
| 用例数 | **11 passed / 0 failed / 0 skipped** |
| 退出码 | **0** |
| 用时 | 68.61s |
| 证据 | `evidence/p007_acceptance_run.txt` |

任务书 §4 基线命令：

| 命令 | 结果 |
|---|---|
| `pytest --collect-only -q .../test_table_acl_end_to_end.py` | 9 tests collected，exit 0 |
| `pytest -q -p no:randomly .../test_table_acl_end_to_end.py` | 9 passed，exit 0 |
| `pytest .../test_table_acl_end_to_end.py -k revocation -vv` | 1 passed（8 deselected），exit 0 |
| `git diff --check` | exit 0 |
| 迁移 `alembic downgrade 0206` → `upgrade head` | 两次 exit 0（可逆） |

## 2. C01–C06 逐项

| 编号 | 用例节点 | 实际结果 | 退出码 |
|---|---|---|---|
| C01 | `test_c01_rollback_does_not_advance_version` | A 事务内 bump 后 rollback：`bumpVersion=61`，**库内仍为 60**；B 仍返回允许。PASS | 0（文件级） |
| C02 | `test_c02_t06_normal_propagation_under_5s` | LISTEN 在线，30/30 样本 ≤ 5000ms（max 405.39ms）。PASS | 0 |
| C03 | `test_c03_t06_lost_notification_under_5s` | 无 LISTEN，仅周期核对，30/30 ≤ 5000ms（max 1131.85ms）。PASS | 0 |
| C04 | `test_c04_stale_notification_never_regresses` | 内存 `applyVersion(100)` 后拒绝 99/100；跨进程 B 收到旧 NOTIFY 后版本不下降、授权不丢失。PASS | 0 |
| C05 | `test_c05_authority_unavailable_denies_sensitive` | 权威版本读取抛错 ⇒ `TableAclUnavailable`（503 映射），未使用过期允许值。PASS | 0 |
| C06 | `test_c06_export_download_fails_after_revocation` | 撤权前导出 200；撤权后再导出 **403 `TABLE_ACCESS_DENIED`**；两段式交付台账领取失败。PASS | 0 |

### C06 边界说明（诚实记录）

产品现有 PDF 导出是「生成即返回」单请求，没有独立的「已生成未领取」下载端点。
本包用两种方式覆盖 C06 语义：

1. **真实端点**：同一导出请求在撤权前成功、撤权后再请求被 403（导出前按会话
   绑定的数据源逐源权威复核）；
2. **两段式交付闸**：`SensitiveArtifactRegistry.register` → `claim`，撤权后
   `claim` 抛 `TableAccessDenied`。生产若新增异步导出/下载，直接复用该闸。

## 3. T06 量化数据（同机、单调时钟、每组 30 样本）

| 场景 | 样本 | 超时 | 错误 | 最大值 | P95 | 均值 | 判据 |
|---|---|---|---|---|---|---|---|
| 正常（LISTEN 在线） | 30 | 0 | 0 | **405.39 ms** | **322.63 ms** | 321.41 ms | ≤ 5000ms ✅ |
| 丢通知（无 LISTEN） | 30 | 0 | 0 | **1131.85 ms** | **1035.79 ms** | 977.66 ms | ≤ 5000ms ✅ |
| 重连（撤权前断 LISTEN） | 30 | 0 | 0 | **348.00 ms** | **337.44 ms** | 329.80 ms | ≤ 5000ms ✅ |

测量口径：

- 起点 = A 进程撤权事务**提交成功回执**的 `CLOCK_MONOTONIC`；
- B 每 100ms 调 `resolveEffective`，连续 **3 次**观察到撤权表不在授权集才记
  「首次稳定拒绝」⇒ 稳定判定本身带来约 200–300ms；
- 同机 `CLOCK_MONOTONIC` 跨进程同源（已单独验证：父子进程差 ~10ms）；
- 超时（8s 内未稳定拒绝）计失败；本次 0。
- 丢通知组约 1s 是 1s 周期权威核对 + 稳定判定；重连组断线后立即降级为
  权威读，故接近正常组。

## 4. 回归（每文件独立运行，均 exit 0）

| 文件 | 结果 |
|---|---|
| `test_data_access_guard.py` | 13 passed |
| `test_data_permission_api.py` | 26 passed |
| `test_agent_tool_acl.py` | 30 passed |
| `test_agent_scheduler_identity.py` | 4 passed |
| `test_session_guard_api.py` | 25 passed |
| `test_history_replay_api.py` | 5 passed |
| `test_p0_01_cross_entry_matrix.py` | 9 passed |
| `test_p0_01_execution_wiring.py` | 12 passed |
| `test_data_permission_feature_access.py` | 9 passed |
| `test_p0_01_acceptance.py` | 15 passed |
| `test_p0_08_acceptance.py` | 17 passed |
| `test_chat_stream_api.py` | 5 passed |
| `test_export_pdf_api.py` | 7 passed |
| `test_rbac_api.py` | 42 passed |
| `test_datasource_api.py` | 16 passed |
| `test_identity_create_user_password.py` | 3 passed |
| `test_user_create_password.py` | 3 passed |
| `test_admin_user_password.py` | 4 passed |
| `test_datasource_visible_roles.py` | 9 passed |
| `test_user_orm_matches_schema.py` | 4 passed |
| `unit/test_data_permission_service.py` | 9 passed |
| `unit/test_orm_schema_ssot.py` | 7 passed |

## 5. 迁移与 Schema

| 检查 | 结果 |
|---|---|
| `alembic upgrade head`（0206→0207） | exit 0 |
| `alembic downgrade 0206` | exit 0 |
| 再 `upgrade head` | exit 0 |
| `unit/test_orm_schema_ssot.py` | 7 passed（新增表未引入 drift） |
| `alembic check` | **仍有既有噪声**（procurement_chase / entity_mapping FK 等，非本包引入）；本包新表未出现在差异中。与 memory `alembic: drift 绿 ≠ alembic check 绿` 一致 |

## 6. 未执行 / 跳过

- 生产环境监听器启停与真实多副本延迟：未执行（本包不含发版）。
- Oracle 业务库：未连真库；执行层判定在真实 PostgreSQL 上验证。
- 已发送流式内容的撤回：不可实现，边界为「发送前复核」，已记录。
