# ONT-02 对象工作台与建模交互 —— 回退（batch 2）

> 归档目录：`Harness/changes/2026-12-15-ont-02-batch2/`
> 交付 HEAD：`e21bb8c7`（分支 `feat/ont-02-object-workbench`，**未推送、未合并**）

## 1. 回退触发条件

| # | 触发条件 | 处置 |
|---|---|---|
| R-1 | 新写入口在工作台造成**生效版污染**（共享类被改写 / 版本混用） | 立即停用工作台**写**入口（见 §3.1），保留只读 |
| R-2 | 字段 revision 比对失效（并发覆盖未被发现） | 停用写入口 + 回退后端提交 |
| R-3 | 工作台读接口 5xx 拖垮目录页 | 回退**详情路由**（前端） |
| R-4 | 旧五页签 / 旧目录页回归 | 按 §3.2 顺序回退（前端优先，后端最后） |

## 2. 回退影响面（先看清再动）

| 面 | 回退后 | 数据影响 |
|---|---|---|
| `/business-objects`（目录页） | **完全不变**（本包未改列表/卡片/维护弹窗） | 无 |
| `/business-objects/:code`（详情） | 回到 ONT-01 的**占位详情页**（`git show 6bbbcb82:frontend/src/pages/BusinessObjectPage.tsx`） | 无 |
| `/ontology`（五个页签） | **完全不变**（`scopeClassIds` 可选 ⇒ 不传即全局模式） | 无 |
| `/api/v1/object-workbench/*` | 404（路由注销） | 无（只读为主） |
| `ontology_property` 表 | **不受回退影响** | ⚠️ 回退**不会**撤销已写入的字段元数据（见 §4） |
| 本体审计日志 | 保留（`audit_log` 的 `ONTOLOGY_PROPERTY` 记录） | 保留（合规要求，不删） |

## 3. 回退步骤

### 3.1 最小动作：只停写入口（保留只读工作台）

推荐首选——**不动数据、不动旧入口**：

1. 在 `backend/app/api/v1/object_workbench.py` 把 `updateObjectWorkbenchField` 的
   `user: CurrentUser = Depends(requireAdmin)` 改为 `Depends(getCurrentUser)`
   **并在服务层首行拒绝一切写入**（或临时把路由注释掉）。
2. 或：把前端 `ObjectWorkbenchPage` 的字段编辑按钮 `disabled` 化（`capabilities.canEditFields` 恒 false）。
3. 复测：`test_c04_shared_field_write_is_blocked`（应仍 409）+
   `test_c08_non_admin_keeps_legacy_property_write_permission`（旧入口仍可用）。

### 3.2 完整回退（回到冻结基点 `6bbbcb82`）

```bash
cd <worktree>
# ① 前端：详情路由回到占位页（后端可保留，只是不再挂载）
git revert --no-commit e21bb8c7
git revert --no-commit 6aba1723
# ② 重跑定向回归（见 verification.md §2.2 / §3.3）
cd backend && .venv/bin/python -m pytest \
  app/tests/integration/test_governance_write_route_auth.py \
  app/tests/integration/test_business_object_registry.py \
  app/tests/integration/test_ont_01_acceptance.py -q -p no:randomly
cd ../frontend && npx vitest run src/tests/BusinessObjectPage.test.tsx src/pages/__tests__/ont_01.test.tsx \
  src/tests/ClassTabAdminSync.test.tsx src/tests/JoinTab.test.tsx src/tests/MetricTab.test.tsx \
  src/tests/OntologyPage.test.tsx src/tests/PropertyTab.test.tsx
```

⚠️ `git revert` 会同时回退 `src/pages/__tests__/ont_01.test.tsx` 的断言更新
（该用例断言占位详情页文案）⇒ 回退后必须与代码同批回退，**不可只回退一半**。

### 3.3 迁移回退

**无需迁移回退**：本包未新增/修改任何表、列、索引 ⇒ alembic head 保持 `0213`，
不存在 `alembic downgrade` 步骤。

## 4. 遗留处理

| 遗留 | 处置 |
|---|---|
| 回退前已写入的 `ontology_property` 元数据（业务名/说明/单位/值域） | **保留**（这些是合法治理数据，回退不应删用户数据）；若确需还原，按 `audit_log`（`entity_type=ONTOLOGY_PROPERTY`）的 `before/after` 逐条还原，**逐条人工确认** |
| 已通过建模向导创建的本体类 / 业务对象 / 属性 | **保留**（经既有受控维护能力创建，与旧入口创建的记录无差别）；删除走旧入口（`DELETE /business-objects/{code}` 与本体删除接口），注意 `business_object` 删除有三表引用检查 |
| 审计与向量/图同步记录 | 保留（`audit_log` + Neo4j/Milvus 镜像），回退不清理 |
| 版本标识（revision） | 无状态（内容摘要）⇒ 回退后无需清理 |

## 5. 回退后复测清单

- [ ] `GET /business-objects` 列表与卡片视图正常（ONT-01 套件）
- [ ] `GET /business-objects/{code}` 详情回到占位页且无 500
- [ ] `/ontology` 五个页签：类/属性/指标/Join/语义关系的增删改与筛选、分页、墓碑恢复全部可用
- [ ] `PUT /ontology/properties/{id}` 权限不变（非 admin 403 / admin 200）
- [ ] `GET /api/v1/object-workbench/{code}` 返回 404（路由已注销）
- [ ] 治理写入口守卫恢复（`_WRITE_ROUTES` 中移除工作台条目）

## 6. 回退耗时估算

| 动作 | 预计耗时 |
|---|---|
| §3.1 只停写入口 | < 10 分钟（改 1 处依赖 + 定向复测） |
| §3.2 完整回退 + 回归 | < 30 分钟（2 次 revert + 2 套定向用例） |
| 数据还原（按审计逐条） | 视条数，**需人工确认**，不设自动脚本 |
