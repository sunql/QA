# B6 文档删除授权缺口 · V1.5.1 INT-07.Δ —— 验证证据（verification）

- **分支 / 基线**：`fix/v15-b6-delete-auth` / `c3acbdc1`（worktree `.worktrees/v15-d`）
- **环境**：真实 PostgreSQL `qa_metadata_test_v151d`（`localhost:5434`）；Neo4j `bolt://localhost:7688`；
  Milvus `http://127.0.0.1:19531` + `MILVUS_TEST_DB_NAME=qa_v151d`；MinIO 本机测试容器
  `qa-objects`（`localhost:9000`，凭据运行时取自容器 env，不落归档）。
- **pytest 纪律**：串行锁 `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly …`；
  真实 PG + 完整 API 链路；`TEST_DATABASE_URL` / `TEST_NEO4J_URI` 已按派单导出。

## 1. TDD 过程（RED → GREEN）

| 阶段 | 命令（节选） | 结果 |
|---|---|---|
| **RED（修复前）** | `pytest -q -p no:randomly app/tests/integration/test_document_delete_v2_shadow.py` | **7 failed, 4 passed**（6 条命中生产缺口：非 admin 删除返回 204 / 密级闸 204 / 服务层 `actor=None` 抛 `AttributeError`；1 条为正例测试夹具未种 admin 角色——随后只修测试夹具） |
| **GREEN（修复后）** | 同文件 | **11 passed**（1 warning），exit 0 |
| **单测 actor 形状** | `pytest -q -p no:randomly app/tests/unit/test_document_service.py` | 修复服务层密级闸后，`MockCurrentUser` 补 `roles=("admin",)` / `dbUserId=1`（断言不变）；通过（见 §2 批次） |

## 2. 回归命令与结果

> 环境变量（所有命令一致）：`TEST_DATABASE_URL` / `TEST_NEO4J_URI` / `MILVUS_TEST_DB_NAME` /
> `MILVUS_URI` / `MINIO_ENDPOINT=localhost:9000` / `MINIO_ROOT_USER` / `MINIO_ROOT_PASSWORD`
> （后两者由 `docker inspect qa-objects` 注入当前 shell，不写入归档）。

| # | 套件（文件） | 结果 | 退出码 |
|---|---|---|---|
| 1 | **核心文档回归**（13 文件）：`unit/test_document_service.py`、`integration/test_document_catalog_api.py`、`test_document_audit.py`、`test_document_delete_v2_shadow.py`、`test_document_artifact_lifecycle.py`、`test_delete_document_relations.py`、`test_document_image_migration.py`、`test_publish_pointer_migration.py`、`test_contract_clause_migration.py`、`test_document_index_run.py`、`test_document_processing_api.py`、`test_documents_clearance.py`、`test_v14_c02_artifact_reconciliation.py` | **154 passed**（172.74s，2 warnings） | 0 |
| 2 | **删除 + 图侧回归**（4 文件）：`test_document_delete_v2_shadow.py`、`test_graphic_persistence.py`、`test_graph_evidence_bridge.py`、`test_highlight_regraph_end_to_end.py` | **44 passed**（33.57s） | **0**（显式捕获 `PYTEST_EXIT=0`） |
| 3 | **路由鉴权守卫**：`integration/test_route_auth_guard.py`、`unit/test_production_auth_guard.py` | **11 passed**（4.80s） | **0**（显式捕获 `PYTEST_EXIT=0`） |
| 4 | **产物套件（正确 MinIO 环境复跑）**：`test_document_artifact_lifecycle.py`、`test_v14_c02_artifact_reconciliation.py` | **10 passed**（15.66s） | 0 |

**过程中单列的依赖/夹具问题（非生产缺陷）**：

- 首次跑产物套件时未导出 `MINIO_ENDPOINT` ⇒ 10 条失败于 `MINIO_ENDPOINT 未配置`
  （`artifact write failed ... MINIO_ENDPOINT 未配置`）；按本机 `qa-objects` 容器注入
  `MINIO_ENDPOINT/MINIO_ROOT_*` 后 10 passed（已纳入批次 #1）。
- 首次 core 批次 unit 两条删除用例失败于旧 `MockCurrentUser` 缺 `dbUserId` 属性 /
  无法映射全密级；补测试 mock 字段后通过（断言未改）。

## 3. C09 验收矩阵（隔离可丢弃夹具）

夹具：`_seedB6Target` 真实 PG 直插 catalog + version + parse_run + block + index_run +
实体关联 + 处理任务；源对象写入 `_FakeSourceStorage`；Milvus v1/v2、Neo4j、解析产物清理
以记录替身计数（计数为空即证明未触达）；审计行直查 `audit_log`。

| 编号 / 场景 | 身份与入口 | 预期 | 实际 | 证据（测试节点） |
|---|---|---|---|---|
| C09-1 有权 | 真实 DB admin（全密级），删 L3 文档 | 204 + 级联清理 + 向量/图/产物清理 + DELETE 审计=admin；源对象保留 | ✅ 204；v1/v2/graph/artifacts 均被调用；DB 全清；audit actor=b6-real-admin；源对象仍在 | `test_admin_can_delete_document_with_metadata_index_and_audit` |
| C09-2 他人无权（本人） | 文档 `owner=采购部` 部门成员（role=user，非 admin） | 403；原件/索引/元数据/审计不变 | ✅ 403；状态不变 | `test_delete_document_denied_for_non_admin_identity_keeps_state[owner_member]` |
| C09-3 他人无权 | 其他部门普通用户（role=user） | 403；状态不变 | ✅ 403；状态不变 | 同文件 `[other_user]` |
| C09-4 跨组织 | ORG-B 普通用户（role=user，文档归其他组织/部门） | 403；状态不变 | ✅ 403；状态不变（注：当前模型无 document.organization_id，由 admin-only 统一拒绝；见 D-B6-03） | 同文件 `[cross_org]` |
| C09-5 撤权后 | admin 同一 Bearer 会话；先删对照文档 204，再撤 user_roles admin 后删目标 | 撤权后 403；状态不变；只读仍 200 | ✅ 对照 204；撤权后 403；状态不变；GET 目标 200 | `test_delete_document_denied_after_admin_role_revocation` |
| C09-6 无身份服务调用（后台入口） | `DocumentService.deleteDocument(actor=None)` / `actor=roles("user")` | `PermissionDeniedError`；状态不变 | ✅ 两例均抛 `PermissionDeniedError`；状态不变 | `test_delete_document_service_requires_admin_actor` |
| C09-7 密级闸生效 | 无 DB 身份 stub admin（L0/L1）删 L3 | 403；状态不变 | ✅ 403；状态不变（修复前 204） | `test_delete_document_fail_closed_when_admin_lacks_clearance` |

**状态不变对账（C09-2～7 共用 `_assertDeleteStateIntact`）**：目录行/`document_id`/`storage_url`/
`content_hash`/`security_level` 不变；version/parse_run/block/index_run/processing_job/relation
行数均保持 1；无 `audit_log` DELETE 行；源对象字节不变；Milvus v1/v2、Neo4j 图、产物清理
调用计数均为空。

## 4. 未跑 / 跳过 / 依赖不齐 / 未知（单列）

| 项 | 状态 | 说明 / 复跑条件 |
|---|---|---|
| 生产环境验证 | **UNKNOWN**（未触碰生产） | 禁止在生产试删。发布本分支后，由发布负责人按只读口径在预发/生产用非 admin 对低密级测试文档发 DELETE 验证 403（需受控窗口与可丢弃文档） |
| 真实 Milvus 向量写入/删除 | **未直接用真实 Milvus 校验** | 删除链外部副作用以替身计数验证「拒绝不触达 / 放行触达」；DB 级联为真实 PG。真实 Milvus 端到端删除由既有 Milvus 套件覆盖（非本包范围） |
| 全量后端套件 | **未跑**（按纪律只跑定向） | 纪律：执行体只跑定向、不跑全量 unit |
| G1～G5 签署 | **未代签** | D 线责任，本包含 G1 材料的 B6 处置证据位 |
| 跳过项 | 无 | 最终批次无 skipped |
