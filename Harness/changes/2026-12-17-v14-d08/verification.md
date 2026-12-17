# D08 · 验证（verification）

- **commit**：`ff8ec459`（基线 `712dc73a`）
- **环境**：`v14-d08`（PG `qa_metadata_test_v14d08@5433`；Neo4j `bolt://localhost:7688`；Milvus `qa_v14d08`；样本只读；未连业务源）
- **pytest 纪律**：全部经 `python3 /tmp/qa_pytest_lock.py` 串行

## 1. 起始回归（任务书 §5 命令，套件数组含新增 `test_v14_d08*.py`）

```
uv run pytest -vv -p no:randomly $(git ls-files app/tests | grep -E "/test_.*(agent_tool_config|agent_runtime|agent_catalog).*\.py$" 排序 + test_v14_d08*.py)
```

- 基线（`712dc73a`，修复前）：**135 passed**（约 113s）
- 修复后（`ff8ec459`）：**147 passed**（约 121s；135 既有 + 12 新增；既有单测按 V9 新 spec 更新 4 条 + 旧形状守卫加 toolVersion）
- 相邻面回归：`test_agent_orchestration_tool_executor / test_agent_tool_config_registry / test_agent_tools_procurement / test_data_domain_registry / test_feature_rule_registry / test_agent_orchestration_worker_startup / test_agent_tool_runtime_db_driven` = **102 passed**；`test_agent_tool_acl / test_agent_tool_binding_runtime / test_agent_scheduler_api` = **46 passed**
- `git diff --check`：干净；ruff：改动文件相对基线 **零新增告警**（base vs current 同文件集逐码对比一致：B008×12/F821/F841/I001 均为存量）

## 2. 复现矩阵（RED → GREEN）

| 层 | 场景 | RED（基线 712dc73a） | GREEN（ff8ec459） |
|---|---|---|---|
| L1 直接路径 | 停用+显式 invalidate → run | **PASS（既有守卫）**：409 + 计数增量 0 | PASS（行为不变） |
| L2 缓存命中路径 | toggleEnabled 提交（无 invalidate）→ run | **FAIL**：`DID NOT RAISE ConflictError`（handler 仍执行，计数 +1） | PASS：409 + 计数增量 0 |
| L3 跨进程 | 子进程独立连接禁用 → 本副本 run | **FAIL**：仍执行（计数 +1） | PASS：409 + 计数增量 0 |
| 目录 | deprecated/draft Agent + enabled 工具 | **FAIL**：runnable=True（2 条） | PASS：runnable=False（4 条含回归守卫） |

- **停用有效性结论（三层）**：修复后 直接路径 ✅ 有效 / 缓存命中路径 ✅ 有效 / 跨进程 ✅ 有效（新请求口径；在途 handler 不中断 —— 在途处置边界见 execution-policy.md §3）。

## 3. 验收矩阵（任务书 §4，逐行）

| 用例 | 条件与动作 | 预期 | 实测 | 状态 | 证据（pytest 节点，rc=0） |
|---|---|---|---|---|---|
| D08-C01 | 热缓存后禁用（写路径 toggle，无手动 invalidate） | 新调用计数增量 0，目录不可运行 | 计数增量 0（L1/L2/API 三路）；目录 disabled-tool runnable=False（既有用例保持绿） | **PASS** | `test_v14_d08_tool_disable_matrix.py::test_layer1_disabled_with_invalidate_rejected`、`::test_layer2_disabled_via_write_path_cache_hit_rejected`、`::test_api_toggle_precisely_invalidates_registry`、`test_agent_catalog.py::test_catalog_disabled_tool_is_not_runnable` |
| D08-C02 | 已废弃 Agent 配启用工具 | 目录和运行均受限 | 目录 runnable=False（能力说明仍展示）；运行 409（既有 status 门禁） | **PASS** | `test_v14_d08_catalog_runnable.py::test_deprecated_agent_with_enabled_tool_is_not_runnable`（+draft 同型） |
| D08-C03 | 更新回滚 | 原配置仍有效，无多余广播 | version mismatch → 409；outbox 行数不变；原配置执行计数 +1 | **PASS** | `test_v14_d08_tool_disable_matrix.py::test_update_version_mismatch_no_broadcast` |
| D08-C04 | 重新启用及另一副本 | 只使用新有效版本，许可仍生效 | 重启用后执行恢复（toolVersion 快照带新版本）；另一副本（跨进程）停用后全拒 | **PASS** | `::test_reenable_executes_with_new_version`、`::test_layer3_cross_process_disable_cache_hit_rejected` |

每用例均已单独实跑并记录退出码（`rc=0`，见下表逐条命令）；无 N/A、无 BLOCKED。

## 4. 逐用例实测命令与退出码

```
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly <node> --no-header
```

| case | node | rc |
|---|---|---|
| D08-C01-L1 | app/tests/integration/test_v14_d08_tool_disable_matrix.py::test_layer1_disabled_with_invalidate_rejected | 0 |
| D08-C01-L2 | app/tests/integration/test_v14_d08_tool_disable_matrix.py::test_layer2_disabled_via_write_path_cache_hit_rejected | 0 |
| D08-C01-API | app/tests/integration/test_v14_d08_tool_disable_matrix.py::test_api_toggle_precisely_invalidates_registry | 0 |
| D08-C01-catalog | app/tests/unit/test_agent_catalog.py::test_catalog_disabled_tool_is_not_runnable | 0 |
| D08-C02 | app/tests/unit/test_v14_d08_catalog_runnable.py::test_deprecated_agent_with_enabled_tool_is_not_runnable | 0 |
| D08-C03 | app/tests/integration/test_v14_d08_tool_disable_matrix.py::test_update_version_mismatch_no_broadcast | 0 |
| D08-C04-reenable | app/tests/integration/test_v14_d08_tool_disable_matrix.py::test_reenable_executes_with_new_version | 0 |
| D08-C04-crossreplica | app/tests/integration/test_v14_d08_tool_disable_matrix.py::test_layer3_cross_process_disable_cache_hit_rejected | 0 |
| FIX04-evidence | app/tests/integration/test_v14_d08_tool_disable_matrix.py::test_tool_invocation_evidence_carries_execution_id | 0 |
| D08.04-concurrency | app/tests/integration/test_v14_d08_tool_disable_matrix.py::test_concurrent_resolves_under_lock_are_consistent | 0（套件内） |

## 5. 未执行项 / unknown

- 真实多副本部署（两个 backend 容器 + 共享 PG）下的停用传播：**未执行** —— 原因：本包纪律为样本只读、不部署；层3 已用「子进程独立连接 = 另一实例」等价覆盖执行面语义。复跑命令（需要部署环境时）：部署两副本后对副本 A 停用，从副本 B 发 run，断言 409（复用 `v14_d08_tool_state_support.disableViaSubprocess` 的独立连接写法改为走副本 A 的 API）。
- 生产数字（停用窗口内的历史执行量）：**unknown**（不读生产）。
