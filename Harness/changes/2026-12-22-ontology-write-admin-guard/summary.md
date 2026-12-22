# 本体 joins / relations 写面收 admin-only

- **日期**：2026-12-22
- **基线**：main `c3acbdc1`（PR #283 合并后）
- **范围**：`backend/app/api/v1/ontology.py`（8 条写路由）+ 2 个既有 integration 文件追加守卫
- **零迁移、零配置、零前端改动**
- **背景**：V1.5 C 线（INT-02 · #285）归档登记「`ontology/joins`、`ontology/relations` 等写面只挂 `getCurrentUser`」；
  复核后发现 `datasources/import`、`semantic/releases/{id}/activate` 的登记**不成立**（后者 include 层已挂
  `requireAdmin`，见 `main.py:931`），但 ontology 本文件的 joins/relations 确为**遗漏**。

## 问题

`ontology.py` 中 classes / properties / metrics 的 CRUD 写路由都已 `Depends(requireAdmin)`，
而同一文件的 joins / relations / relations/backfill / classes/{id}/restore / batch 5 组共 8 条写路由
**只挂 `getCurrentUser`** ⇒ 任一登录用户可改共享本体结构（影响全系统 SQL JOIN 推断与语义关系）。
PR #124（`feat/ontology-sync-admin-only`）的归档已把它列为「未收口、需另立批次」。

## 修复

8 条写路由 `Depends(getCurrentUser)` → `Depends(requireAdmin)`：

| 方法 | 路径 |
|---|---|
| POST | `/api/v1/ontology/joins` |
| PUT | `/api/v1/ontology/joins/{id}` |
| DELETE | `/api/v1/ontology/joins/{id}` |
| POST | `/api/v1/ontology/relations` |
| DELETE | `/api/v1/ontology/relations/{id}` |
| POST | `/api/v1/ontology/relations/backfill` |
| POST | `/api/v1/ontology/classes/{id}/restore` |
| POST | `/api/v1/ontology/batch` |

**不改**（只读、不写库）：`POST /ontology/batch/preview`、`POST /ontology/batch/parse-csv`
—— 保持登录即可（已登记进守卫 _READ_ROUTES 钉住不得加 admin）。

## 守卫

- `backend/app/tests/integration/test_governance_write_route_auth.py`：
  8 条写路由加入 `_WRITE_ROUTES`（断言依赖链声明 `requireAdmin` + `getCurrentUser`）；
  2 条只读 POST 加入 `_READ_ROUTES`（断言不带 admin）；路由索引前缀加 `/api/v1/ontology`。
- `backend/app/tests/integration/test_ontology_join_api.py`：追加 `TestOntologyJoinAdminGuard`
  2 条行为用例（非 admin `X-User-Roles: user` ⇒ 403 且 `detail.code == PERMISSION_DENIED`；
  创建/删除均不生效）。
- 未新增 integration 文件（不改分片构成）；**新增节点 ⇒ 需在当批合并后统一重算基线**（本包未改 baseline.csv）。

## 验证

| 套件 | 退出码 | 结果 |
|---|---|---|
| `test_governance_write_route_auth.py` | 0 | **70 passed** |
| `test_ontology_join_api.py` | 0 | **8 passed**（含新增 2 条） |
| `test_class_restore.py` | 0 | **8 passed** |
| `test_ontology_relation_api.py` + `test_ontology_audit.py` + `test_ontology_batch_api.py` + `test_ontology_join_health_api.py` + `test_ont_02_acceptance.py` | 0 | 82 passed（改动后首轮） |

> 无新增文件；`git diff --check` 干净；ruff 的 B008 为既有约定（main 同样存在）。

## 未做 / 登记（不改）

- `datasource`（`POST/PUT/DELETE /api/v1/datasources`、`/import`、`/import-preview`）与
  `entity-mapping` 写路由仍为 `getCurrentUser` —— **属历史未收口**（PR #124 归档已列
  `datasources/{id}/import`；`entity-mapping` 同类），产品上可能允许普通用户维护数据源 ⇒
  **本次不改**，交产品确认后另批处理。
- 前端 `JoinTab` / `SemanticRelationTab` 尚未按 `isAdmin` 隐藏写按钮（`ClassTab` /
  `MetricTab` 已隐藏）；非 admin 点写会得到 403。**本次最小改动不动前端**，登记待补。
- 生产未部署：本批不放行生产；`AUTH_MODE=real` 下守卫才生效（stub 模式默认角色含 admin）。
