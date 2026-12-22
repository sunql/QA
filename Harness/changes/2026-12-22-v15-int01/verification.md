# INT-01 统一语义查询 C4 下游贯通 · Verification

## 1. 环境

| 项 | 值 |
|---|---|
| 基线 | `00fd8735`（分支 `feat/v15-int01`，worktree `.worktrees/v15-b`） |
| 数据库 | 真实 PostgreSQL `localhost:5434/qa_metadata_test_v15b`（专用空库，Alembic `upgrade head` → `0225`） |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688`（仅环境变量隔离，本包不写图） |
| Milvus | `MILVUS_TEST_DB_NAME=qa_v15b`、`MILVUS_URI=http://127.0.0.1:19531`（本包调用未触发真实向量检索） |
| 业务源 | 真实 PostgreSQL 同库内的 `thbi` 替身 schema（D1–D7 + PO06，真实 asyncpg + 真实只读事务 + 执行守卫） |
| 时钟 | 固定工厂当地日期 `2026-12-14`（`monkeypatch` 注入 `object_instance_service._today`） |
| Python | `backend/.venv/bin/python`；pytest 串行经 `/tmp/qa_pytest_lock.py` |
| 开关 | 用例内 `ENABLE_OBJECT_KNOWLEDGE=true`、`UNIFIED_SEMANTIC_QUERY_ENTRIES=workbench_drilldown,workbench_summary`；其余场景逐用例覆盖为单入口或空 |

## 2. 执行命令与结果

### 2.1 本包 + ONT-04 / C4 接线回归

```bash
cd backend
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v15b"
export TEST_NEO4J_URI="bolt://localhost:7688"
export MILVUS_TEST_DB_NAME="qa_v15b"
export MILVUS_URI="http://127.0.0.1:19531"
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v15_int_01_unified_semantic_query.py \
  app/tests/integration/test_v15_int_01_unified_semantic_query.py \
  app/tests/integration/test_v14_ont04_instances.py \
  app/tests/integration/test_v14_wiring_ont04_c4.py
```

- **退出码**：`0`
- **结果**：`26 passed, 1 warning in 32.16s`（warning = 第三方 `pymilvus` pkg_resources 弃用，与本包无关）
- **lint**：`ruff check` 上述改动文件 → `All checks passed!`
- **diff 检查**：`git diff --check` → 退出码 `0`

### 2.2 任务书列出的其余相邻回归

```bash
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v14_ont06_fixture_scope.py \
  app/tests/integration/test_v14_p104_contract_api.py
```

- **退出码**：`0`
- **结果**：`11 passed, 1 warning in 13.49s`

## 3. 验收矩阵回填（INT-01 C01–C09）

测试节点文件：`backend/app/tests/integration/test_v15_int_01_unified_semantic_query.py`（下称 `test_v15_int_01`）。

| 编号 | 任务 | 测试节点 | 预期 | 实际 | 结果 |
|---|---|---|---|---|---|
| C01 | T02 | `test_v15_int_01::test_c01_missing_binding_keys_unavailable_never_zero`（参数化缺组织 / 缺状态） | 返回 `UNAVAILABLE` + 可诊断原因码，不为零值 | instances：`state=UNAVAILABLE`、`reason=BINDING_MISSING_ORG_KEY` / `BINDING_MISSING_STATUS`、`total=null`、`rows=[]`、`summary=null`；metric：同因不可用、`summary=null` | **通过**（隔离环境） |
| C02 | T03 | `test_v15_int_01::test_c02_truth_d1_d7_and_excluded_rows_both_entries` | A 逾期 2 行 60 件；D4 缺日期单列；关闭行排除；异常行单列 | `total=4`（D1/D2/D4/D6）；`overdueLines=2`、`overdueQty=60`；`missingDateLines=1`；`excludedRows=1`（PO06）；`openLines=4`、`openQty=120`；D6 `receivedQty=50`（冲销）；D7 不在行集；metric 汇总与 instances 一致 | **通过**（隔离环境） |
| C03 | T04 | `test_v15_int_01::test_c03_supplier_and_scope_expansion_same_rows_and_unit` | A甲 1 行 30 件；A+B 3 行 140 件；行键与单位一致 | A甲 `total=1`、`rowKeys=["A:PO01:10"]`、`unit=件`、`overdueQty=30`；A+B `total=3`、`overdueQty=140`、`overdueLines=3`、行键 `B:PO01:10` / `A:PO01:10` / `A:PO04:10`；metric 与 instances 同单位同值 | **通过**（隔离环境；chat / AI 应用入口尚未接线） |
| C04 | T05 | `test_v15_int_01::test_c04_c09_row_level_digest_survives_equal_total_adjustment` | D1 补收 30 后只剩 D6 30；跨行等量调整总量不变但行集改变不得返回旧缓存 | 补收 30 后 `total=1`、`A:PO04:10` 30；等量调整后（总量仍 30）`total=1`、行集切换为 `A:PO01:10` 30 | **通过**（统一路径；旧路径缓存无行级戳，见差异表） |
| C05 | T06 | `test_v15_int_01::test_c05_draft_never_participates_pinned_rejected_active_traceable` | 草稿不参与；钉住草稿拒绝；ACTIVE 版本可追溯；开关关闭回退 | 仅草稿存在时 `semanticVersion=null` + `warnings` 含 `c4_release_unavailable`；钉住草稿 `state=UNAVAILABLE`、`reason=c4_release_inactive`（instances/metric）；激活后 `semanticVersion=v-active`、`semanticReleaseId=ACTIVE id`；清空入口开关后旧路径 `semanticVersion=null`、`queryHash=null` | **通过**（隔离环境；未验证真实 INT-02 切版流程） |
| C06 | T07 | `test_v15_int_01::test_c06_mixed_units_not_summed_and_errors_not_swallowed` | 异常行按批准口径单列；异单位不合计；错误不吞没 | 插入 5 吨行后 `mixedUnits=true`、`openQty=null`、`overdueQty=null`、`byUnit` 分列 件 60 / 吨 5；PO06 仍在 `excludedRows`；不存在物料过滤返回 `422`；metric 同口径 | **通过**（隔离环境） |
| C07 | T08 | `test_v15_int_01::test_c07_permission_and_unavailable_dependency` | 拒绝不扩权；依赖不可用报不可用，不把未知当成功 | 无授权用户 instances/metric 均 `403`（`OBJECT_INSTANCE_FORBIDDEN`，响应无 total/rows）；数据源停用后 `state=UNAVAILABLE`、`reason ∈ {BINDING_UNAVAILABLE, DATASOURCE_UNAVAILABLE}`、`total=null`、`rows=[]` | **通过**（隔离环境） |
| C08 | T08 | `test_v15_int_01::test_c08_per_entry_rollback_restores_old_path` | 逐入口关闭恢复旧路径；关闭后重跑关键结果一致 | 空开关 → 旧路径；仅 `workbench_drilldown` → 下钻走统一（有 `queryHash`）、指标仍旧；仅 `workbench_summary` → 指标走统一、下钻仍旧；再清空 → 两入口恢复旧路径且 rows/summary 与初始一致 | **通过**（隔离环境） |
| C09 | Δ | `test_c04_c09_row_level_digest_survives_equal_total_adjustment` | 两行等量反向调整总量不变，重查下钻得到新行集 | 见 C04 第三段：返回 `A:PO01:10` 而非旧缓存 `A:PO04:10` | **通过**（统一路径） |

纯函数单测（`backend/app/tests/unit/test_v15_int_01_unified_semantic_query.py`，4 passed）：开关解析与逐入口判定、`_unitOf` 单一/混合/空、`queryHash`/缓存键确定性及 `withLines`/`dataStamp`/版本敏感、`contractVersion` 默认 `p1-04/c4/v1`。

## 4. 未覆盖 / 待验（不代签）

- **正式验收**：以上均为隔离环境测试，未在生产 / 联调环境执行，未签 G1–G5。
- **Oracle / MySQL 实跑**：未执行；SQL 结构复用 `SqlDialect`，PG 实测通过，另两库仅编译级（交 INT-06）。
- **真实外部 REST/MCP 调用**：未验证（交 D 线 INT-05；`external_rest` 入口仅占位）。
- **chat / AI 应用 / 采购工具入口接线**：本包未接（仅保留 `chat` / `ai_application` / `procurement_pending` 入口 id）。
- **生产映射 / 版本**：生产 THBI 组织键、状态键、当前 ACTIVE 发布号未知，明确登记为 `unknown`，不编造。
- **CI 基线**：新增 integration 文件 `test_v15_int_01_unified_semantic_query.py` ⇒ **需重算基线**，交 INT-08 统一核分片；新增 unit 文件按哈希分片无需重算（仍列出）。
