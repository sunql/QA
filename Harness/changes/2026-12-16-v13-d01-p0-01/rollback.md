# D01 · 回退演练

## 1. 回退对象是什么

本包**没有改动任何生产代码**（见 `baseline.md` 的差异清单）。
「本次范围适配」= 本包新增的**取证资产**：

| 类别 | 文件 | 回退动作 |
|---|---|---|
| 新增测试 | `backend/app/tests/_p001_v13_support.py`、`backend/app/tests/integration/test_p0_01_v13_{scope_proof,dialect_execution,failure_isolation}.py` | 删除 |
| 新增 CLI | `backend/scripts/p0_01_schedule_identity_drill.py` | 删除 |
| 新增档案 | `Harness/changes/2026-12-16-v13-d01-p0-01/**` | 保留（历史档案，不影响运行时） |

**既有拒绝策略逐字未动**（回退不涉及、不需要、不允许触碰）：

- `backend/app/services/data_access_guard.py`（唯一安全边界）
- `backend/app/services/data_permission_resolver.py`、`data_permission_service.py`、
  `data_permission_asset_service.py`、`data_permission_object_scope.py`
- `backend/app/services/data_query_rewrite.py`（行/列/脱敏改写）
- `backend/app/services/sensitive_access_gate.py`、`export_delivery_recheck.py`
- `backend/app/services/recall_datasource_filter.py`
- `backend/app/infrastructure/business_db_pool.py`（三方言适配器）
- `backend/scripts/p0_01_asset_key_backfill.py`、`p0_01_schedule_identity_audit.py`

验证（`git diff 3271b723..HEAD --stat -- <上述路径>`）：

```
（空 ⇒ 拒绝策略逐字未动）
```

## 2. 冲突项只列单

| 冲突面 | 判定 | 说明 |
|---|---|---|
| 与其它线（D02/D05/D07）的**代码**冲突 | **无** | 本包只新增 `backend/app/tests/` 与 `backend/scripts/` 下的**新文件**，未改任何既有文件 ⇒ 合并不产生代码冲突 |
| 与 PR #221 的冲突 | **无** | #221 改动面（执行号 / Agent 编排 / 事件基线）与本包零交集；本包未移植其代码 |
| 与主干其它改动的冲突 | **无** | 同上：全部为新增文件 |
| 数据迁移冲突 | **无** | 本包**无迁移**（`alembic versions/` 未动） |
| 隔离库数据 | 本包在 `qa_metadata_test_v13d01` 内造数并**清场**；演练 CLI 幂等清理（已验证 0 残留） | 不影响其它线 |

## 3. 回退演练实测

演练方式：把本包新增的 4 个测试文件 + 1 个 CLI 临时移出工作区，
复跑「起始套件 + 契约夹具单测」，再原样恢复。

```bash
cd backend
export TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test_v13d01
export TEST_NEO4J_URI=bolt://localhost:7688 NEO4J_USER=neo4j NEO4J_PASSWORD=*** MILVUS_TEST_DB_NAME=qa_test

# 撤回本次范围适配
mkdir -p /tmp/v13d01_rollback
mv app/tests/integration/test_p0_01_v13_scope_proof.py \
   app/tests/integration/test_p0_01_v13_dialect_execution.py \
   app/tests/integration/test_p0_01_v13_failure_isolation.py \
   app/tests/_p001_v13_support.py \
   scripts/p0_01_schedule_identity_drill.py /tmp/v13d01_rollback/

uv run pytest -q -p no:randomly \
  app/tests/integration/test_table_acl_end_to_end.py \
  app/tests/integration/test_agent_scheduler_identity.py \
  app/tests/integration/test_p0_09_t01_asset_key_gate.py \
  app/tests/unit/test_p0_01_object_scope_fixtures.py
# → 30 passed（exit 0）；日志：evidence/rollback-drill.log

# 原样恢复
mv /tmp/v13d01_rollback/test_p0_01_v13_*.py app/tests/integration/
mv /tmp/v13d01_rollback/_p001_v13_support.py app/tests/
mv /tmp/v13d01_rollback/p0_01_schedule_identity_drill.py scripts/
```

| 阶段 | 结果 | 退出码 | 证据 |
|---|---|---|---|
| 撤回本次范围适配后复跑既有拒绝策略相关套件 | **30 passed** | 0 | `evidence/rollback-drill.log` |
| 恢复本包新增文件（`ls` 计数：3 个 v13 测试 + 1 个支持模块 + 1 个 CLI） | 全部归位 | — | 见下节「恢复校验」 |

**结论**：撤回本包 ⇒ 既有拒绝策略（表级 ACL、调度身份、敏感复核、导出复核）
**照常绿**；本包不引入任何对生产行为的依赖，回退**零风险、零残留**。

## 4. 生产侧回退（本包不涉及，但留给 D05/D07）

| 项 | 状态 |
|---|---|
| 生产灰度开关（`data_source.table_acl_asset_mode` / `table_acl_enabled`） | 本包**未触碰**任何生产数据源；回退路径 = 切回 `legacy` 口径（既有策略） |
| 生产补录写操作 | 本包**未执行**；`apply` 需单独审批 + 备份 |
| 生产流量切换 | 本包**未做**，也不建议在本包结论之前做 |

## 5. 恢复校验（演练后）

```
$ ls backend/app/tests/integration/ | grep -c v13
3
$ ls backend/app/tests/ | grep -c p001
1
$ ls backend/scripts/ | grep -c identity_drill
1
$ git status --short
（工作区干净，无遗留）
```
