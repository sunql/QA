# 回退方案与恢复对账 —— P1-04 · V1.4（运行态语义编译）

> 任务书 §6：「停用新增运行态编译路径/开关，恢复旧路径；保留发布版本与审计；
> 不得删除已发布语义数据。旧路径须继续遵守当前授权。」

---

## 1. 回退手段

| 手段 | 操作 | 是否需要重启 | 是否改变数据 | 是否覆盖发布版本 / 审计 |
|---|---|---|---|---|
| **开关回退（推荐）** | `ENABLE_SEMANTIC_QUERY=false`（或删除该 env） | 需要（路由注册在 `createApp`） | **否**（只读编译端点无任何写） | **否** |
| **代码回退** | `git revert` 本包提交 | 需要发版 | 否（无迁移、无新表/列/索引） | 否（`semantic_release` / `audit_log` 原样） |
| **旧路径恢复** | 关开关后，下游继续用既有 ONT-04 legacy 只读口径（其响应已标 `c4.available=false`、`semanticVersion=null`）；发布管理 API `ENABLE_SEMANTIC_RELEASE` 独立开关不受影响 | — | 否 | 否 |

**为什么不删数据**：本包**零迁移**，不新增表/列/索引；运行态编译只读
（`semantic_version_ref` / `semantic_registry_service` / `object_workbench_access` /
`data_access_guard` 全部只读查询；不 `session.add` / `commit`）。已发布快照与审计是
历史事实，回退不触碰。

**旧路径授权**：关开关只移除 `/api/v1/semantic/query` 路由；既有
`data_access_guard.assertTablesAllowed` / `business_db_pool.execute_read_only` /
`resolveObjectTableAccess` 等授权执行层**未改动**，旧路径继续遵守当前授权
（与其余所有入口同源）。

---

## 2. 回退演练与恢复前后对账

隔离环境实测（真实 PG `qa_metadata_test_v14p104` + 完整 API 链路）：

```bash
cd .worktrees/v14-p104/backend
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14p104" \
TEST_NEO4J_URI="bolt://localhost:7688" MILVUS_TEST_DB_NAME="qa_v14p104" \
MILVUS_URI="http://127.0.0.1:19531" \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v14_p104_contract_api.py::test_rollback_switch_off_hides_c4_routes_and_keeps_release_api \
  app/tests/unit/test_feature_flags_two_state.py
```

| 核对面 | 回退前（开关开） | 回退后（开关关） | 判据 |
|---|---|---|---|
| C4 编译路由 | `POST /api/v1/semantic/query/plan` 可达（200/422/403/409 视输入） | **404**（整组不注册） | 集成 `test_rollback_switch_off_hides_c4_routes_and_keeps_release_api`；单测 `test_feature_flags_two_state.py::test_开关关闭时整组路由不注册` |
| 既有发布管理 API | `GET /api/v1/semantic/releases` 200 | **仍 200** | 同上集成用例（`ENABLE_SEMANTIC_RELEASE=true` 独立开关） |
| 语义发布数据 / 审计 | `semantic_release` / `semantic_release_check` / `audit_log` 行 | **零变化**（回退仅改路由注册；编译只读） | 代码路径审计：`compileRuntimeControlledQuery` 无写入调用；集成夹具经 `createDraftFromManifest → markValidated → activate` 生成的数据在开关关闭后仍在库 |
| 旧路径授权 | `assertTablesAllowed` / `resolveObjectTableAccess` 生效 | **完全一致**（未改代码） | 上述守卫模块零改动（`git diff` 仅 `exceptions.py` 增加 503 状态映射分支，不影响旧路径拒绝语义） |
| 本地进程缓存 | `semanticRegistry` 进程内缓存 | **不清理也安全**（缓存只读快照；回退不修改快照） | `semantic_registry_service.py` 未改 |
| 迁移状态 | `0220 (head)` | **`0220 (head)`**（零迁移） | `alembic current` |
| 下行消费者 | ONT-04 / ONT-05 等调用 C4 的服务入口 | 需回退到其 legacy 路径（或调用方不启用该开关） | C4 默认关，未开启前无影响 |

> 恢复耗时：未做独立计时（路由为启动期注册，开关变更需重启进程 ⇒ 不声称毫秒级）。
> 残余缓存：无新增缓存（`semanticRegistry` 为既有缓存，只读）。

---

## 3. 未覆盖的回退面（诚实登记）

| 面 | 状态 | 原因 |
|---|---|---|
| 生产切回演练 | **未执行** | 本包不部署生产；生产变更归发版窗口另行授权 |
| ONT-04 实际切换回退 | **未执行** | ONT-04 并行线尚未消费本契约（其当前仍走 legacy 口径） |
| 多副本同时切回 | **未演练** | 开关为进程环境变量 ⇒ 多副本需逐副本改 env + 重启（平台既有发版流程） |
| 迁移回滚 | **不适用** | 本包零迁移、无新增表/列/索引 |
