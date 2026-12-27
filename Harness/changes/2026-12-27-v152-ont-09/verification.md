# V1.5.2 C3 · ONT-09 导入确认到草稿发布 · 验证记录（verification）

- **日期**：2026-12-27
- **分支 / 基线**：`feat/v152-c3` / `a625768c`（基线 `origin/main`）
- **环境**：真实 PostgreSQL（独立库 `qa_metadata_test_v152_c3`，`localhost:5434`）+ 完整 API 链路
  （`_pg_support.pgApiClient` + `httpx.ASGITransport`）；Neo4j 测试实例 `bolt://localhost:7688`；
  `MILVUS_TEST_DB_NAME=qa_v152_c3`；`APP_ENV=test`；开关 `ENABLE_KNOWLEDGE_DRAFT=true` /
  `ENABLE_SEMANTIC_RELEASE=true`（在测试 fixture 中显式设置，默认仍为 false）
- **角色**：stub 头 `X-User-Roles: admin|user`、`X-User-Departments: dept-a|dept-b`
- **串行**：全部 pytest 经 `python3 /tmp/qa_pytest_lock.py ...`（同机同一时刻仅一个 pytest）
- **生产**：未部署、未连生产、未写生产任何行；生产现状 = `unknown`

## 1. 复跑命令

```bash
# 独立测试库（可销毁；绝不碰 5433 的 qa_metadata）
docker exec qa-pg-a1 sh -c 'psql -U "$POSTGRES_USER" -d postgres \
  -c "DROP DATABASE IF EXISTS qa_metadata_test_v152_c3;" \
  -c "CREATE DATABASE qa_metadata_test_v152_c3 OWNER qa_user;"'

cd backend
TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v152_c3' \
MILVUS_TEST_DB_NAME=qa_v152_c3 APP_ENV=test \
V152_C3_EVIDENCE_DIR="$PWD/../Harness/changes/2026-12-27-v152-ont-09" \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v15_ont_09_template_preview.py \
  app/tests/integration/test_v152_ont_09_import_apply.py \
  app/tests/integration/test_v152_r4_batch_recovery.py \
  app/tests/unit/test_v15_ont_09_templates.py

# 相邻回归（C1 草稿/投影/回滚 + 路由鉴权 / 去重 + 画布 + 工作台写入守卫）
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v15_int02_draft.py \
  app/tests/integration/test_v152_int02_semantic_draft.py \
  app/tests/integration/test_v152_int02_projection.py \
  app/tests/integration/test_semantic_release_service.py \
  app/tests/integration/test_v15_ont_07_canvas.py \
  app/tests/integration/test_route_auth_guard.py \
  app/tests/unit/test_v14_d09_route_dedup.py \
  app/tests/integration/test_v14_d03_inheritance.py \
  app/tests/integration/test_v14_ont03_governance.py \
  app/tests/integration/test_governance_write_route_auth.py

# 前端（定向 + 全量覆盖率）
cd ../frontend
./node_modules/.bin/tsc -b
./node_modules/.bin/vitest run src/tests/ontologyImportApi.test.ts \
  src/tests/OntologyImportModal.test.tsx src/tests/OntologyImportEntry.test.tsx
./node_modules/.bin/vitest run --coverage > /tmp/c3_fe_coverage2.log 2>&1; echo $?
git diff --check
```

## 2. 结果摘要（C3 + R4）

### 2.1 后端（真实 PostgreSQL + 完整 API 链路）

| 套件 | 结果 | 退出码 / 耗时 |
|---|---|---|
| 起始基线：`test_v15_ont_09_template_preview.py`（既有） | **12 passed** | 0（18.77s） |
| 最终定向合跑：`test_v15_ont_09_template_preview.py`（12）+ `test_v152_ont_09_import_apply.py`（10）+ `test_v152_r4_batch_recovery.py`（9）+ `unit/test_v15_ont_09_templates.py`（24） | ✅ **55 passed, 1 warning** | **0**（43.05s） |
| 相邻回归：C1 草稿/语义/投影/回滚 + 画布 + 路由守卫 + 继承/发布治理/工作台写守卫（见 §1 命令） | 见 §2.3 | 见 §2.3 |
| `alembic heads` | `0233 (head)` | 0（无迁移新增/修改） |
| `git diff --check` | 无输出 | 0 |

**R4 单独验证节点（均含在 55 passed 中）**：

- `test_v152_r4_batch_recovery.py::TestR4SameBatchPublish::test_同批两类一边成功发布与重开`（草稿 3 项 / manifest 无 relations 分区 / 单次发布 base+1 / 治理表 2 类 1 边 / 导出可见 / 重开）
- `::TestR4SameBatchPublish::test_导入模板同批两类一边可确认发布`（模板 preview→apply→publish 全程）
- `::TestR4SameBatchPublish::test_批内校验_重复缺失跨域歧义零写入`（DUPLICATE_CODE / UNKNOWN_CLASS / CROSS_DOMAIN_REFERENCE（另一草稿与属性域）/ AMBIGUOUS_KEY；预检重复；失败零行/零类/零关系）
- `::TestR4SameBatchPublish::test_发布失败整体回滚与投影失败重放补齐`（审批 stale 零写；投影失败事务回滚类+关系；重放两次 OK 且补回 2 类 1 边、投影 4 行唯一）
- `::TestR4RollbackRecovery::test_草稿撤销与发布后恢复分开留证`（revoke 零生效；publish→rollback：关系删除、类软删 2、有效期前后一致、缓存读到回滚副本、投影 4 行、SEMANTIC 重放两次 attempts=2 关系不重复）
- `::TestR4RollbackRecovery::test_回滚拒绝覆盖他批后续变更`（409 `ROLLBACK_BLOCKED_BY_NEWER_RELEASE`；关系保留 2；active 保持最新）
- `::TestR4RollbackRecovery::test_回滚拒绝外部直写冲突`（409 `RELATION_RECOVERY_CONFLICT`；外部描述保留；active 不变）
- `::TestR4Concurrency::test_同摘要并发确认幂等不重复`（同 preview 并发：一行草稿、一个 key、无重复）

**C3 新增验证节点（含在 55 passed 中）**：C03 撤权/陈旧修订/基线漂移/输入篡改/非法模板；C04 幂等/缺行不删/JOIN 与责任字段显式拒绝/同批新类属性可建草稿；C05 CLASS 空库导出含；C06 中断重试与发布后重放 PUBLISHED；C07/C08 属性新增修复/撤权停用预览/上游异常显式 409；Excel 与 JSON 输入摘要一致。

### 2.2 前端

| 项 | 结果 | 退出码 |
|---|---|---|
| `tsc -b` | 无错误 | 0 |
| 定向：`ontologyImportApi.test.ts`（6）+ `OntologyImportModal.test.tsx`（9）+ `OntologyImportEntry.test.tsx`（3） | **18 passed** | 0 |
| 全量 `vitest run --coverage`（`> /tmp/c3_fe_coverage2.log 2>&1; echo $?`） | `Test Files 353 passed (353)` / `Tests 3471 passed (3471)`；`All files`：lines/statements 88.16%、branch 82.71%、**functions 81.97%**；摘要无 `Errors` 行 | **0** |

### 2.3 相邻回归（见 §1 命令）

| 套件组合 | 结果 | 退出码 / 耗时 |
|---|---|---|
| `test_v15_int02_draft` + `test_v152_int02_semantic_draft` + `test_v152_int02_projection` + `test_semantic_release_service` + `test_v15_ont_07_canvas` + `test_route_auth_guard` + `test_v14_d09_route_dedup` + `test_v14_d03_inheritance` + `test_v14_ont03_governance` + `test_governance_write_route_auth` | ✅ **217 passed, 1 warning** | **0**（149.42s） |

（真实 PostgreSQL 独立库 + 完整 API 链路；含真实 Neo4j 7688 / Milvus 隔离断言；同机经 pytest 锁串行。）

### 2.4 开发期失败与修复（如实记录）

| 次序 | 现象 | 根因 | 修复 | 复跑 |
|---|---|---|---|---|
| 1 | 新测试 collection `ImportError`（`draftClient` / `_liveClassNames` / `_createDraft`） | 测试 helper 抽到 support 后漏导入 fixture/别名 | 本地 fixture + support 别名补齐；直接 import 检查 `IMPORT_OK` | 55 passed |
| 2 | 55 跑中 5 failed：`KeyError: item_count` | C3 测试仍用 snake_case 响应键（后端为 camelCase） | 改 `itemCount` | 55 passed |
| 3 | `MissingGreenlet`（投影失败后发布返回） | `_recordProjections` 失败 `rollback()` 使 `activated.release` 过期，后续访问触发同步 IO | 激活后先取 `releaseId/version/manifestHash` 原始值再调用投影 | 55 passed |
| 4 | 回滚测试关系未恢复 / 守卫未 409（返回 200） | `recordGovernanceDiff` 调用 async `AuditService.record` 漏 `await` ⇒ 可逆差异未落库 | 补 `await`；审计行落库 | 55 passed |
| 5 | 全量前端覆盖率首跑 exit 1（5 例超时，unrelated） | 同机多条线并行全量 vitest + load avg > 90 ⇒ 15s 超时 | 待无并发 vitest 时重跑 | exit 0；353/3471；functions 81.97% |

### 2.5 交付物 / 证据文件（测试真实生成）

- `Harness/changes/2026-12-27-v152-ont-09/import-batch.json`（5 个批次样本 + 7 条拒绝样例，含真实 HTTP 状态/错误码/文案）
- `Harness/changes/2026-12-27-v152-ont-09/roundtrip.csv`（3 行：C04 类、C09 关系、C05 类往返）
- `Harness/changes/2026-12-27-v152-ont-09/batch-recovery.json`（R4：`sameBatchEndpointSample`/`importSameBatchSample` → C4；`draftRevoke`/`recovery.before/after/replay` → C2；`guardNewerRelease`/`guardExternalWrite`）

### 2.6 未跑 / 跳过（单列）

| 项 | 原因 | 复跑条件 |
|---|---|---|
| 真实浏览器走查（菜单/窄屏/键盘/保存后重进网络回执） | 无隔离登录部署与浏览器环境；组件测试覆盖入口/上传/预览/确认/错误/Esc/刷新 | 隔离部署后按 `tasks.md T05` 复跑 |
| 生产迁移/权限演练、跨 domain 恢复 | 本批不放行生产 | 发布负责人安排独立恢复库 |
| PROPERTY 落 `ontology_property` / JOIN 草稿 | 契约未覆盖（C1-3 单列） | 主控/C1 契约扩展后补 |
| 全量后端 unit/integration 本地门禁 | `Harness/rules/测试规范.md` 禁止本地全量当门禁 | CI 分片（交 B5） |
