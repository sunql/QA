# V1.5.1 C 线 ONT-09（模板预检部分）· 验证记录（verification）

- **日期**：2026-12-22
- **分支 / 基线**：`feat/v15-ont09` / `c3acbdc1`
- **测试库（独立可销毁真实 PostgreSQL）**：`postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v151c`
  （Alembic 由夹具 `upgrade head` 至 **0225** 单 head；**禁止 5433**）
- **Neo4j**：`bolt://localhost:7688`（**禁止 7687**）
- **Milvus**：`MILVUS_TEST_DB_NAME=qa_v151c`；`MILVUS_URI=http://127.0.0.1:19531`（本机该端口**未监听** ⇒ 后台向量同步日志告警，非用例失败；本包不依赖 Milvus）
- **串行执行**：所有 pytest 经 `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly ...`
- **真实数据库**：真实 PostgreSQL + 完整 API 链路（`_pg_support.pgApiClient` + `httpx.ASGITransport`）；无 sqlite；
  数据准备/断言均落真实 PG 行（ORM/SQL 计数与 HTTP 响应）
- **生产**：未部署、未连生产、未写生产任何行；生产侧模板/导入现状 = **unknown**
- **角色 / 数据版本**：stub 身份头 `X-User-Roles: admin|user`、`X-User-Departments: dept-a|dept-b`；
  模板 `ont-template/v1` / 内置 `1.0.0`；模型调用 = 无（本包不调 LLM）

## 1. 复跑命令（完整环境变量）

```bash
cd backend
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v151c"
export TEST_NEO4J_URI="bolt://localhost:7688"
export MILVUS_TEST_DB_NAME="qa_v151c"
export MILVUS_URI="http://127.0.0.1:19531"
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v15_ont_09_templates.py \
  app/tests/integration/test_v15_ont_09_template_preview.py \
  app/tests/integration/test_v14_d03_inheritance.py \
  app/tests/integration/test_v14_ont03_governance.py \
  app/tests/unit/test_v14_p105_relation_keys.py \
  app/tests/integration/test_route_auth_guard.py \
  app/tests/unit/test_v14_d09_route_dedup.py
```

## 2. 最终执行结果

| 套件 / 命令 | 用例数 | 结果 | 退出码 |
|---|---|---|---|
| `unit/test_v15_ont_09_templates.py`（纯逻辑：模板/校验/Excel 读写） | 21 | ✅ 21 passed | 0（并入下方总跑） |
| `integration/test_v15_ont_09_template_preview.py`（真实 PG + 完整 API 链路） | 12 | ✅ 12 passed | 0（并入下方总跑） |
| 相邻回归：`integration/test_v14_d03_inheritance.py`、`integration/test_v14_ont03_governance.py`、`unit/test_v14_p105_relation_keys.py` | — | ✅ 全通过 | 0 |
| 守卫回归：`integration/test_route_auth_guard.py`、`unit/test_v14_d09_route_dedup.py` | — | ✅ 全通过（新路由均带鉴权依赖、无重复挂载） | 0 |
| **最终合并串行总跑**（上述 7 个文件） | **73** | ✅ **73 passed, 1 warning**（39.80s） | **0** |
| `git diff --check` | — | ✅ 无输出 | 0 |
| 前端 `npx tsc -b` / `npm run build` | — | **不适用**（本包未改前端文件） | N/A |

> 全量覆盖率（`--cov=app`）**未本地运行**（`Harness/rules/测试规范.md`：禁止 AI 执行体本地跑全量覆盖率）；
> 新增模块由 21 条单测 + 12 条集成用例定向覆盖，覆盖率门禁交 CI 分片。

### 2.1 失败与修复原件（如实记录）

| 次序 | 现象 | 根因 | 修复 | 复跑结果 |
|---|---|---|---|---|
| 1 | 单测 5 failed（`makeIssue() got an unexpected keyword argument 'sheet'`、JSON path 重复、缺 sheet 误报） | Excel 缺失 sheet 调用误传 `sheet=`；JSON 定位路径在 `base == field` 时拼成 `schemaVersion.schemaVersion`；空 Properties/Joins/Relations 表被当必缺失 | 改为 `loc=SourceLocation(sheet=...)`；路径去重；仅 `Meta`/`Classes` 为必需 sheet | 21 passed |
| 2 | 集成首跑 4 failed（预种 header 类使导出含 5 个 `PurchaseOrder` 等夹具类） | 集成 conftest 每用例预种 header 本体类；用例误设「仅本用例类」与 counts==0 | 断言改为「零写入 = 前后 DB 行数相等」；导出断言用子集/排序，不假设空库 | 10 passed / 2 failed |
| 3 | 集成复跑 2 failed（导出再预检报 1 个 class modified） | `_diffClasses` 用 `parentNamesById.get(existing.parent_class_id)` 取到了「父类自己的父」；应查 `classNamesById.get(parent_class_id)` | 改查 `classNamesById`；纯逻辑仿真确认 `untouched` | **12 passed** |
| 4 | 模块行数超 800 风格上限（validation 1125 / service 877） | 单文件堆积解析/规则/导出 | 拆分为 `common/rules/json/validation` 与 `export`（均 ≤684 行） | 合并总跑 73 passed |

## 3. 验收矩阵逐项证据

| 编号 | 结果 | 测试节点（`backend/` 下） | 关键断言 |
|---|---|---|---|
| **ONT-09.C01** | ✅ 通过 | `unit/test_v15_ont_09_templates.py::test_unknown_template_version_rejected_with_fix_hint`、`::test_missing_meta_required_fields`、`::test_duplicate_class_code_reports_row_and_first_occurrence`、`::test_duplicate_property_join_relation_codes`、`::test_excel_missing_required_column_reports_sheet_column_hint`、`::test_excel_missing_required_field_reports_row_column`、`::test_duplicate_code_in_excel_locates_second_row`；`integration/test_v15_ont_09_template_preview.py::TestPreviewValidationErrors::test_unknown_version_returns_located_issue`、`::test_duplicate_missing_ref_and_cycle_errors_located`、`::test_excel_missing_required_column_reports_sheet_row_column` | 每条 issue 带 file/sheet/row/column 或 path/field/value/fixHint；未知版本 `template=None`；缺列定位 sheet+row=1+column；DB 行数前后一致 |
| **ONT-09.C02** | ✅ 通过 | `unit/...::test_out_of_order_parent_child_resolves_parent_first`、`::test_out_of_order_parent_child_in_excel_resolves`、`::test_missing_references_report_field_and_dependency_reason`、`::test_cycle_inheritance_detected_and_located`、`::test_cycle_combining_existing_parent_edge_is_detected`；`integration/...::test_duplicate_missing_ref_and_cycle_errors_located` | 乱序父子 `resolvedOrder` 父先子后；缺引用含「依赖原因」；循环继承 `CYCLIC_INHERITANCE` 定位 `parentCode` 索引；`writesPerformed=0` 且 DB/审计计数不变 |
| **ONT-09.C03** | ⛔ 阻塞（INT-02） | `integration/...::TestExportSanitizationAndPermissions::test_apply_requires_admin_and_reports_int02_dependency` | 当前无草稿写入路径：非 admin `apply` 403；admin `apply` 409 + `details.code=ONT09_DRAFT_WRITE_PENDING_INT02` + `blocker=INT-02` + `writesPerformed=0`；DB 行数（含 audit）不变。撤权/修订冲突审计待 INT-02 |
| **ONT-09.C04** | ✅ 通过 | `integration/...::TestPreviewDiffAndRoundtrip::test_export_json_and_xlsx_roundtrip_and_idempotent_repreview`、`::test_tombstoned_class_is_conflict_and_missing_rows_never_deleted` | 重复预检 `added=0`、`unchanged=total`；`deletion.policy=none`、`wouldDelete=0`、`existingNotInTemplate` 仅统计；缺行后既有类仍在 |
| **ONT-09.C05** | ✅ 通过（重建为测试夹具） | `integration/...::test_export_json_and_xlsx_roundtrip_and_idempotent_repreview`、`::TestExportSanitizationAndPermissions::test_export_excludes_secrets_unauthorized_and_tombstones`；`unit/...::test_builtin_templates_excel_json_roundtrip_equivalent` | 导出 JSON/Excel 预检 summary 完全一致；再导出逐字节一致；类/属性/约束/责任/父子/连接/关系逐字段等价；URL userinfo 与 `sk-` 密钥脱敏为 `***`；墓碑与他部门对象不出现；`object_owner` 不进模板 |
| **ONT-09.C06** | ⛔ 阻塞（INT-02：无批次写入） | 只读侧：`integration/...::TestPreviewValidationErrors::test_interrupted_corrupt_excel_does_not_pollute` | 截断/损坏 xlsx → 200 + `EXCEL_INVALID` + `writesPerformed=0` + DB 不变；批次提交重试与幂等发布待 INT-02 |
| **ONT-09.C07** | ✅ 通过 | `integration/...::test_apply_requires_admin_and_reports_int02_dependency`、`::test_export_excludes_secrets_unauthorized_and_tombstones` | 非 admin `apply` 403 不扩权；依赖不可用 409 报告待验不误报成功；非 admin 导出仅本部门 owner 资源（dept-a 仅见 SECRET_OWNED、dept-b 仅见 OTHER_OWNED）；admin 导出可见活类且不含墓碑 |
| **ONT-09.C08** | ⛔ 阻塞（INT-02：无草稿可撤销） | 预案：`rollback.md` §2–§3；零副作用由 C07 用例覆盖 | 当前无任何写入/草稿/审计变更；停用入口/按批次撤销/保留他人修改待 INT-02 合入后联调复跑 |
| **ONT-09.C09** | ✅ 通过（只读幂等回读口径） | `integration/...::test_export_json_and_xlsx_roundtrip_and_idempotent_repreview` | 同一导出预览两次均 `unchanged=total`、`added=0`；再导出对象全等；join/relation 身份编码保持；`existingNotInTemplate` 全 0 |

## 4. 未跑 / 跳过 / 依赖不齐（单列）

| 项 | 状态 | 原因 / 复跑条件 |
|---|---|---|
| C03 / C06 / C08 写入与恢复侧 | 未跑（阻塞） | PR #285（INT-02，迁移 0226）未合入 main；合入后本分支 rebase，接通 `apply` → 草稿单一写入口再补写路径用例 |
| 前端测试 / 构建 | 跳过（无前端改动） | 本包未触碰 `frontend/`；后续 UI 包接入时再跑 `npm run test` / `npx tsc -b` / `npm run build` |
| 全量覆盖率 | 未跑 | 测试规范禁止 AI 执行体本地 `--cov=app`；CI 分片执行 |
| 真实 Milvus 向量同步 | 不适用（端口未监听） | `MILVUS_URI` 指向死端口；仅出现后台 best-effort 告警，不影响 PG/API 断言 |
| 生产模板/导入核对 | 未连（unknown） | 本包不触碰生产；需运维按只读手册另行核对 |

## 5. 新增 / 修改文件

- 新增：`schemas/ontology_template.py`、`services/ontology_template_{common,rules,json,validation,catalog,excel,service,export}.py`、`api/v1/ontology_templates.py`、`tests/unit/test_v15_ont_09_templates.py`、`tests/integration/test_v15_ont_09_template_preview.py`
- 修改：`main.py`、`tests/_testapp.py`（注册 `ontology_templates.router`）
- ⚠️ **新增 1 个 integration 文件 ⇒ 需重算 CI 基线**（`Harness/rules/测试规范.md`）：
  `app/tests/integration/test_v15_ont_09_template_preview.py`（unit 文件走路径哈希分片，无需重算）
- 迁移：无（head 保持 0225）
