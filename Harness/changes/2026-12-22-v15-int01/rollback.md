# INT-01 统一语义查询 C4 下游贯通 · Rollback

## 1. 配置开关（推荐，逐入口，无需改代码/无迁移）

| 步骤 | 操作 | 效果 |
|---|---|---|
| 1 | `UNIFIED_SEMANTIC_QUERY_ENTRIES=""`（或删除该 env）并重启 backend | 所有入口回到旧路径（`ENABLE_OBJECT_KNOWLEDGE` 仍控制 ONT-04 路由本身） |
| 2 | 仅停某入口：从逗号列表移除对应 id（`workbench_drilldown` / `workbench_summary`） | 该入口回旧路径，其余入口不受影响 |
| 3 | 若在回退前刚发生过业务数据变更 | 旧路径缓存键**不含行级数据戳**（仅身份+参数+权限版本等，TTL 至当日午夜）⇒ 调 `clearObjectInstanceCache()` 或重启进程清缓存，否则旧路径 TTL 内可能返回旧行 |

- **无迁移**：本包不新增/修改任何数据库迁移，回退无 downgrade。
- **无状态清理**：统一服务缓存为进程内字典（`_UNIFIED_CACHE`），重启自然清空；`clearUnifiedQueryCache()` 可即时清空。
- **旧路径可用性**：旧路径即 `object_instance_service` / `object_metric_service` 既有实现（与本包接线前逐字段一致，仅加性字段默认 null）。隔离环境已验证回退后 rows/summary 与初始旧路径一致（`test_c08_per_entry_rollback_restores_old_path`）。
- **C09 注意**：旧路径缓存不能保证「跨行等量调整后总量不变仍不返回旧行」；如需 C09 保障，须保持 `workbench_drilldown` / `workbench_summary` 开启，或回退时强制清缓存 + 缩短 TTL（登记为已知差异）。

## 2. 代码回退（如需整包撤销）

- 恢复 `backend/app/config.py`、`backend/app/services/object_instance_service.py`、`backend/app/services/object_metric_service.py`、`backend/app/api/v1/object_knowledge.py`、`backend/app/schemas/object_knowledge.py`。
- 删除/保留 `backend/app/services/unified_semantic_query.py`（未被开关开启时不被调用）。
- 撤销新增测试文件 `test_v15_int_01_unified_semantic_query.py`（integration / unit）。
- 无数据库副作用：全链路只读（业务源只允许 SELECT；测试写入仅限授权隔离库）。

## 3. 回退后复验清单

1. `GET /api/v1/object-knowledge/workbench/PUR_ORDER_DETAIL/instances`（开关关闭）返回旧响应结构（`semanticVersion`/`queryHash` 为 null）。
2. `GET .../metrics/OVERDUE_LINES` 返回 `source="LEGACY_PENDING_DELIVERY_QUERY"`（当 `ENABLE_SEMANTIC_QUERY` 关闭时 `c4.available=false`）。
3. 权限拒绝（403 `OBJECT_INSTANCE_FORBIDDEN`）与缺绑定 `UNAVAILABLE` 语义保持不变。
4. 确认无新增迁移头、无后台写入、无业务副作用。
