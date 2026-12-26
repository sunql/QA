# INT-07 · V1.5.2 —— 验收证据（verification）

- **基线 / 分支**：`31f910ee31f3b4b8bee16a38ecb1cb3edaddb023` / `feat/v152-d1`（worktree `.worktrees/v152-d1`）
- **迁移 head**：`0232`（唯一；零迁移）
- **测试库**：`qa_metadata_test_v152_d1` @ `localhost:5434`（专用可销毁隔离库）
- **外部依赖**：Neo4j `bolt://localhost:7688`；Milvus 死端口 `http://127.0.0.1:19531` + `MILVUS_TEST_DB_NAME=qa_v152_d1`（不依赖真实 Milvus）
- **角色 / 认证**：真实 Bearer（验签 + `user_sessions` + DB 角色）；只读=role user、管理员=role admin、撤权=移除 DB 角色后的同一会话、A/A+B=真实授权行主体
- **开关**：生产开关默认值与基线一致；测试进程内既有开关 `WIKI_VECTOR_SYNC_ENABLED=false`、`DOCUMENT_GRAPH_CLEANUP_ENABLED=1`；未改公共配置
- **纪律**：真实 PostgreSQL + 完整 API 链路；pytest **串行**（`/tmp/qa_pytest_lock.py`）；不触碰生产；不代签

---

## 1. 环境准备（可复现）

```bash
docker exec qa-pg-a1 sh -c 'psql -U "$POSTGRES_USER" -d postgres \
  -c "DROP DATABASE IF EXISTS qa_metadata_test_v152_d1;" \
  -c "CREATE DATABASE qa_metadata_test_v152_d1 OWNER qa_user;"'
cd <worktree>/backend
export APP_ENV=test
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_d1' \
DATABASE_URL="$TEST_DATABASE_URL" .venv/bin/python -m alembic heads
# ⇒ 0232 (head)
TEST_DATABASE_URL=... DATABASE_URL="$TEST_DATABASE_URL" \
  .venv/bin/python -m alembic upgrade head   # exit 0
```

- `git rev-parse HEAD` ⇒ `31f910ee31f3b4b8bee16a38ecb1cb3edaddb023`
- `alembic heads` ⇒ **`0232 (head)`**（唯一；本包零迁移）
- 新增/修改测试 `ruff check` ⇒ `All checks passed!`
- `git diff --check` ⇒ 无空白错误（归档 CSV 均 LF）

---

## 2. 实测批次（命令 / 退出码 / 结果）

> 全部命令的共同环境变量（凭据由本地测试环境提供，不落归档）：
> `APP_ENV=test`
> `TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_d1`
> `TEST_NEO4J_URI=bolt://localhost:7688` `MILVUS_TEST_DB_NAME=qa_v152_d1`
> `MILVUS_URI=http://127.0.0.1:19531`
> 包装：`python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly ...`

### 2.1 新增 / 补测用例（本包改动面）

| 批次 | 文件 | 用例数 | 结果 | 退出码 |
|---|---|---:|---|---|
| A | `app/tests/integration/test_p0_09_v13_d07_doc.py`（既有 2 + **新增 3** + X02 = 6） | 6 | 首轮 6 passed；**加强重算断言后随批次 E 复跑 6 passed**（含新增 3 条 J04 V1.5.2） | 0 |
| B | `app/tests/integration/test_v15_int_07_permission_matrix.py`（**新增文件 4 条**） | 4 | 首轮 3 passed / 1 failed（**测试自身缺陷**：`dbSession.expire_all()` 后读取 ORM 属性 `adminUser.username` 触发 `MissingGreenlet`，非生产缺陷）；改为在 expire 前捕获 id/username 后，**批次 E 复跑 4 passed** | 0（最终） |

> **重试记录**：首轮（批次 A+B 合并跑）`9 passed, 1 failed`，失败项为上述测试代码自身的
> `MissingGreenlet`；两次修复均只改测试代码（先捕获 int id，再捕获 username），**未改生产代码**。
> 第二次修复后的最终运行 = 批次 E（总 `382 passed, 2 skipped`，exit 0）。

### 2.2 任务书 §5 指定既有套件

| 批次 | 套件 | 结果 | 退出码 |
|---|---|---|---|
| C（= 批次 E 子集） | `test_v15_int_07_int05_rejection.py`（2）+ `test_v15_int_07_run_visibility.py`（6）+ `test_v15_int_07_wiki_audit.py`（5）= 13 节点 | **13 节点全通过**（含于批次 E：`382 passed, 2 skipped`） | 0 |

### 2.3 11 项矩阵与撤权/恢复/写面/工具停用既有证据（同版复跑）

| 批次 | 套件（共 28 个文件在同一 pytest 进程内串行） | 结果 | 退出码 |
|---|---|---|---|
| D / E | 见下方命令清单（含上述 A/B/C + 其余 23 个套件） | **382 passed, 2 skipped, 1 warning**（320.46s） | **0** |

**批次 E 复跑命令**（实际执行，输出 `EXIT=0`）：

```bash
cd <worktree>/backend
APP_ENV=test \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_d1' \
TEST_NEO4J_URI='bolt://localhost:7688' MILVUS_TEST_DB_NAME='qa_v152_d1' \
MILVUS_URI='http://127.0.0.1:19531' \
INT07_V152_EVIDENCE_DIR='<worktree>/Harness/changes/2026-12-27-v152-int-07/artifacts' \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_p0_09_v13_d07_doc.py \
  app/tests/integration/test_v15_int_07_permission_matrix.py \
  app/tests/integration/test_v15_int_07_int05_rejection.py \
  app/tests/integration/test_v15_int_07_run_visibility.py \
  app/tests/integration/test_v15_int_07_wiki_audit.py \
  app/tests/integration/test_p0_09_t01_asset_key_gate.py \
  app/tests/integration/test_p0_09_t02_visible_history.py \
  app/tests/integration/test_p0_09_t03_public_example.py \
  app/tests/integration/test_p0_09_v13_d07_scope.py \
  app/tests/integration/test_p0_09_batch1_recheck.py \
  app/tests/integration/test_p103_dependency_contract.py \
  app/tests/integration/test_p103_t02_legacy_baseline.py \
  app/tests/integration/test_v14_d07_layers.py \
  app/tests/integration/test_v14_ont06_cache_revocation.py \
  app/tests/integration/test_v14_a03_citation_export_and_revoke.py \
  app/tests/integration/test_v14_d06_history_ownership.py \
  app/tests/integration/test_p0_07_v13_d05.py \
  app/tests/integration/test_session_guard_api.py \
  app/tests/integration/test_document_delete_v2_shadow.py \
  app/tests/integration/test_governance_write_route_auth.py \
  app/tests/integration/test_ontology_join_api.py \
  app/tests/integration/test_semantic_release_route_auth.py \
  app/tests/integration/test_data_permission_api.py \
  app/tests/integration/test_route_auth_guard.py \
  app/tests/integration/test_v14_d08_tool_disable_matrix.py \
  app/tests/integration/test_agent_orchestration_worker_claim.py \
  app/tests/integration/research/test_v14_c03_research_task_lease.py \
  app/tests/integration/test_v15_int03_fusion.py
# ⇒ 382 passed, 2 skipped, 1 warning in 320.46s  (EXIT=0)
```

**批次 E 的 2 条 skipped（非失败，单列）**：
1. `test_v14_a03_citation_export_and_revoke.py:459` —— 未设 `P103_V14_A03_EVIDENCE_DIR`（不落交付物）；
2. `test_v15_int03_fusion.py:287` —— 未配置 `V15_INT03_MODEL_NAME / V15_INT03_MODEL_ENDPOINT`（真实模型档；凭据只走环境变量，不进仓库；本包只消费其已产出 J04 样本）。

> 说明：28 个文件中，本包改动面 5 个文件（A=6、B=4、C=13）共 23 节点；其余 23 个套件
> 合计 361 节点（359 passed + 2 skipped）用于 11 项矩阵 / 撤权缓存 / 恢复 / 写面 / 工具停用 / 租约 / 入口门禁复跑证据。

---

## 3. 新增节点 ↔ 断言（输入摘要 / 预期 / 实际）

| # | 节点 | 角色 / 开关 / 输入摘要 | 预期 | 实际 |
|---|---|---|---|---|
| N-V152-01 | `test_p0_09_v13_d07_doc.py::test_j04_v152_only_revoke_original_whole_isolates_cited_history` | 普通用户（asset 授权）；文档 `POLICY-PROC-001` L1；`ai_context_enabled=False`（只撤原件）；含 SQL + 引用的存量回答 | 撤权前数字+条款可见；撤权后整条隔离（占位）；条款与「2 行，合计欠交 60 件」均不出现；导出同 | PASS：前置可见；撤权后 `ISOLATED_HISTORY_CONTENT`，条款/数字不出现 |
| N-V152-02 | `::test_j04_v152_only_revoke_original_keeps_data_only_and_continue_question` | 普通用户；同一世界；两条回答（引用回答 + 数据面回答）；续问 `/chat` | 数据面回答保留；续问 prompt 含数据面回答，不含失权引用回答/`POLICY-PROC-001`/条款 | PASS |
| N-V152-03 | `::test_j04_v152_data_narrowing_isolates_cited_history` | 普通用户；文档仍有权（`ai_context_enabled=True`）；`allowed_columns` 收窄为 `["ID"]` | 旧回答整条隔离；数字与条款不出现 | PASS |
| N-V152-04 | `test_v15_int_07_permission_matrix.py::test_permission_matrix_ontology_and_table_acl_real_bearer` | 真实 Bearer：只读(user) / admin / 撤权 admin / 无效 Bearer；`POST /ontology/classes`（admin 建类）+ `POST /ontology/joins` + `PATCH /datasources/{id}/table-acl` | 只读 403 `PERMISSION_DENIED`；撤权 403；无效 Bearer 401 `AUTH_INVALID`；admin 201；table-acl 只读/撤权 403、admin 204 | PASS（证据 `artifacts/matrix-ontology-acl.json`） |
| N-V152-05 | `::test_permission_matrix_document_delete_and_adjacent_write_real_bearer` | 真实 Bearer；L1/L3 文档；`GET` 密级边界；`DELETE` 文档；`PUT` 文档（sentinel） | 只读 L1 200 / L3 403；admin L3 200；DELETE 只读/撤权 403（行仍在）、admin 204（行删+审计 actor=admin）；PUT 现状 200 | PASS（证据 `artifacts/matrix-document.json`） |
| N-V152-06 | `::test_permission_matrix_datasource_maintenance_current_policy_real_bearer` | 真实 Bearer 只读 + admin；datasource CRUD（替换 `build_adapter` 防外连） | 现状 sentinel：只读 201/200/204（**不是批准**）；admin list 200 | PASS（证据 `artifacts/matrix-datasource.json`） |
| N-V152-07 | `::test_permission_matrix_data_scope_A_AB_revoked_admin_real_bearer` | 真实 Bearer；资产授权 TABLE/TABLE_B；移除 TABLE_B ⇒ A；追加 ⇒ A+B；全删 ⇒ 撤权；admin 对照 | A 200 仅 A 回答；A+B 200 两者可见；撤权 403 `TABLE_ACCESS_DENIED`；admin 200 两者可见 | PASS（证据 `artifacts/matrix-data-scope.json`） |

### 3.1 拒绝样例（实际响应摘要，来自 `artifacts/matrix-*.json`）

| 请求 | 身份 | 实际响应 |
|---|---|---|
| `POST /api/v1/ontology/joins` | 只读 Bearer | `403` `{"detail":{"code":"PERMISSION_DENIED","message":"需要 admin 角色"}}` |
| `POST /api/v1/ontology/joins` | 撤权 admin Bearer | `403` 同上 |
| `POST /api/v1/ontology/joins` | 无效 Bearer | `401` `{"detail":{"code":"AUTH_INVALID","message":"登录已失效，请重新登录"}}` |
| `GET /api/v1/sessions/{id}/messages` | 完全撤权 Bearer | `403` `details.code=TABLE_ACCESS_DENIED`（不交旧正文） |
| `PATCH /api/v1/datasources/{id}/table-acl` | 只读 / 撤权 | `403` |
| `DELETE /api/v1/documents/{id}` | 只读 / 撤权 | `403` `{"detail":{"code":"PERMISSION_DENIED","message":"需要 admin 角色"}}`（行仍在） |
| `GET /api/v1/documents/{id}`（L3） | 只读 | `403` |

---

## 4. 恢复对账（T08）

| 场景 | 执行前 / 撤权前 | 拒绝时 / 撤权后 | 恢复后重跑关键正反例 | 审计与撤权保留 |
|---|---|---|---|---|
| 导出生成后交付前撤权（J05/X02） | PDF 字节已生成 | 403 `TABLE_ACCESS_DENIED`、0 字节、无 `%PDF` | 恢复授权后导出 200（`test_d06_04` 五面一致） | 撤权行与 audit 未被本包改动 |
| 证据下载领取（C08） | 已登记 artifact 句柄 | `TableAccessDenied`；`consumed=False` | 重新满足授权可再领取（`test_p0_07_v13_d05` 语义） | 不写消费标记 |
| 缓存与策略版本（A/A+B/撤 B） | A / A+B 结果分别缓存 | 撤 B ⇒ `bumpPolicyVersion` 旧缓存不再命中；新查询按 A 重算 | 恢复夹具后重新查询回到 A 口径（ONT-06 同文件） | 策略版本行保留 |
| 历史回答（ONLY 撤原件 / 数据收窄） | 旧回答可见 | 整条隔离为中性占位 | 恢复 `ai_context_enabled=True` / 恢复授权 ⇒ 可见（D06.03/04 口径） | 历史指纹不伪造不回填 |
| B6 文档删除拒绝（C09） | 全量元数据+索引+关系+任务 | 只读/跨组织/撤权/无身份/密级不足 ⇒ 403 / `PermissionDeniedError`；DB/索引/图/向量计数不变 | admin 放行 204，级联清理 + `DELETE` 审计 actor=admin；源对象按内容寻址保留 | 被拒不写 DELETE 审计行 |

**未覆盖环境 / 角色（单列）**：
- 生产 / 预发（**未连**；B6 生产未复验，禁止试删）；真实多副本部署（本机副本数=1）；
  真实外部客户端委托（INT-04 未交付）；「经授权治理人员」角色（仓库不存在，D-02）；真实 Milvus 端到端（死端口，本包不需要）。

---

## 5. 未跑 / 跳过 / 依赖不齐（单列，**不降级验收标准**）

| 项 | 状态 | 原因 / 复跑条件 |
|---|---|---|
| B5 同版三轮（冻结候选 CI） | **未到位（阻塞）** | INT-08 无候选冻结/CI 触发权限；本包**不另跑三轮**；见 `Harness/changes/2026-12-22-v15-int08/summary.md` |
| 独立门禁 | **未运行** | 合并后按 B03-P0-06 口径执行（合并负责人） |
| 生产待查 15 项 | **UNKNOWN / 待裁定 / 待发布后复验** | `prod-pending.md`；不写 0、不代签 |
| 真实模型档（INT-03 `real_model`） | 未启用（按标记跳过） | 需 `V15_INT03_MODEL_NAME/ENDPOINT/API_KEY` 环境变量；本包只消费其已产出样本 |
| J04 策略裁决 | **待业务/安全** | `J04-decision.md` 签署区为空 |
| A5/C1 联调回执；下游接收回执 | **待收** | `G1.md` §5 |
| CI 基线重算 | **PENDING** | 本包新增 1 个 integration 文件 + 7 个新节点，交 B5 统一重算；未改 `baseline.csv` |

---

## 6. 纪律核对

| 项 | 状态 | 证据 |
|---|---|---|
| 零生产代码改动 | ✅ | `git diff --stat 31f910ee..HEAD -- backend/app` 仅 `tests/`；生产路径为空 |
| 零迁移 | ✅ | `alembic heads` ⇒ `0232 (head)` 唯一 |
| 未改公共配置 / 开关 | ✅ | 仅测试进程内既有开关；未改 `docker/` / `system_config` |
| 未触碰生产 / 未试删生产 / 未轮换密钥 | ✅ | 未连生产库；未部署；未改配置；**SECRET_KEY 绝不轮换** |
| 未代签 G1～G5 | ✅ | `G1.md` / `J04-decision.md` 明示未代签、签署区留空 |
| 生产未知项未写 0 | ✅ | `prod-pending.md` 全部 UNKNOWN / 待裁定 / 待发布后复验 |
| 未把未知/阻塞转通过 | ✅ | C02/C03/C04/C06 判待验并说明原因 |
| 未新增守卫到已 admin 保护的语义激活接口 | ✅ | 核实 `main.py:969-984` include 层 `requireAdmin` + `test_semantic_release_route_auth.py` |
| 未触碰 raw / 未改既有归档 | ✅ | 只新增本归档目录与测试改动；旧 V1.5/ B6 归档未改 |
| 未 push / 未开 PR / 未合并 | ✅ | 仅本地 commit |
