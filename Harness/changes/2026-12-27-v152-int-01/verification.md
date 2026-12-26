# B1 · INT-01 统一查询与关联有效时点 · Verification

## 1. 环境

| 项 | 值 |
|---|---|
| 代码 SHA | `31f910ee`（基线）→ `8fcb18b1`（分支 `feat/v152-b1`，worktree `.worktrees/v152-b1`） |
| 数据库 | 真实 PostgreSQL `localhost:5434/qa_metadata_test_v152_b1`（专用空库；未触碰 5433 `qa_metadata`） |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688` |
| 迁移头 | `0232 (head)`（`alembic heads` 实测；**无新增/修改迁移**） |
| Python | `backend/.venv/bin/python`（真实 asyncpg + 真实只读事务 + 完整 FastAPI API 链路） |
| 时钟 | 采购固定业务日 `2026-12-14`（`_today` monkeypatch）；关联有效期判定 `FIXED_NOW=2026-12-14T12:00:00Z`；业务时区 `Asia/Shanghai` |
| 开关 | `UNIFIED_SEMANTIC_QUERY_ENTRIES=workbench_drilldown,workbench_summary`（用例内）；`ENABLE_OBJECT_KNOWLEDGE=true`（用例内）；`KNOWLEDGE_RELATION_VALIDITY_ENTRIES` 默认空（显式 `validityAt` 用例不依赖该开关；开关用例逐用例设置） |
| 角色 | 夹具 `userA`（组织 A）、`userAB`（A+B）、`admin`、无授权身份 |

## 2. 执行命令与结果

### 2.1 最终定向回归（改动文件 + 受影响既有套件，`8fcb18b1`）

```bash
cd backend
TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v152_b1' \
.venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_ont04_relation_validity.py \
  app/tests/unit/test_v15_int_01_unified_semantic_query.py \
  app/tests/unit/test_v14_a02_retrieval_port_binding.py \
  app/tests/integration/test_v15_int_01_unified_semantic_query.py \
  app/tests/integration/test_v14_ont04_knowledge_evidence.py
```

- **退出码**：`0`
- **结果**：`62 passed, 1 warning in 56.56s`（warning = 第三方 pymilvus pkg_resources 弃用，与本包无关）

### 2.2 相邻回归（首轮，逻辑相同；仅其后调整 import 顺序/删除未使用 import）

| 命令目标 | 结果 | 退出码 |
|---|---|---|
| `test_v15_int_01_unified_semantic_query.py` + `test_v14_ont04_knowledge_evidence.py` + `test_v14_ont04_instances.py` + `test_v14_wiring_ont04_c4.py`（integration） | `34 passed, 1 warning in 105.72s` | 0 |
| `test_entity_keys_from_recall.py` + `test_document_source_api.py`（`-k "entity or Entity or related or Related or documentEvidence or disabledDocument or documentContextRespects or ai_context"`） | `10 passed, 1 warning in 30.70s` | 0 |
| `test_agent_tools_procurement.py` + `test_agent_tools_procurement_policy.py`（unit） | `46 passed, 1 warning in 117.88s` | 0 |
| 首轮宽选单测（relation_validity / int01 unit / retrieval_port / document_search / unified_service / chat_document_context / v13_a01 entry / v14_p105 relation_fusion） | `137 passed`（修复 1 处新断言后重跑子集 `40 passed`） | 0 |

### 2.3 静态检查

- `ruff check <改动/新增 17 个文件>` → `All checks passed!`（`backend/pyproject.toml` 配置）
- `git diff --check` → 退出码 `0`
- `alembic heads` → `0232 (head)`

### 2.4 重试记录

1. 首轮新增单测 `test_validity_at_and_release_id_isolate_cache_and_hash` 失败：直接调 `_queryHash(request, ...)` 未传 `validityAt`，摘要未纳入 `request.validityAt`。修复：`_queryHash` 未显式给 `validityAt` 时回落到 `request.validityAt`。重跑 `40 passed`、最终 `62 passed`。
2. 首轮 ruff 报告 2 处本包新增 import 问题（未使用 `UTC` / import 排序）→ 已修，随后 ruff 全绿（本次为纯 import 调整，已重跑 2.1 全套）。

## 3. T02 同一关系四组边界证据（实际值）

测试节点：`app/tests/integration/test_v14_ont04_knowledge_evidence.py::test_relation_validity_four_boundary_knowledge_and_retrieval`（真实 PG + HTTP API + 真实 `searchProcurementDocuments`）。
关系窗口：`DOC-INT01-BOUNDARY` / `PUR_ORDER_DETAIL:INT01-BOUNDARY`，`[valid_from, valid_to) = [2026-12-14T11:00:00Z, 2026-12-14T13:00:00Z)`（业务时区 19:00→21:00）。

| 位点（UTC / Asia/Shanghai） | 对象知识 `basisStatus` | 检索 `entityKeys` 命中 | 检索 `related_entities` | 旧路径（`validityAt=None`） |
|---|---|---|---|---|
| 起点前 `10:59:59Z` / `18:59:59`（补充） | `NOT_YET_EFFECTIVE` | 剔除（空） | 不含 | 命中（旧行为） |
| **起点** `11:00:00Z` / `19:00:00` | `VERIFIED` | 命中 | 含 `PUR_ORDER_DETAIL:INT01-BOUNDARY` | 命中 |
| **终点前一刻** `12:59:59Z` / `20:59:59` | `VERIFIED` | 命中 | 含 | 命中 |
| **终点** `13:00:00Z` / `21:00:00` | `EXPIRED` | 剔除（空） | 不含 | 命中 |
| **终点后** `13:00:01Z` / `21:00:01` | `EXPIRED` | 剔除（空） | 不含 | 命中 |

- 面板响应回显 `validityAt` == 请求时刻（UTC 带时区）；非法 `validityAt=not-a-timestamp` ⇒ HTTP `422`。
- 协议版本：`v152-int01-query-time-v1`；机器可读见 `deliverables/boundary-diff.csv` 与 `deliverables/query-contract.json`。

## 4. 验收矩阵回填（C01–C09）

| 编号 | 结果 | 实际断言摘要 | 证据路径 |
|---|---|---|---|
| C01 | **通过（隔离）** | 缺组织/缺状态 → `state=UNAVAILABLE`、`reason=BINDING_MISSING_ORG_KEY|BINDING_MISSING_STATUS`、`total=null`、`rows=[]`；生产映射 `unknown`（待验） | `test_v15_int_01_unified_semantic_query.py::test_c01_missing_binding_keys_unavailable_never_zero`（2 参数） |
| C02 | **通过（引用复用，已重跑）** | A：`total=4`、逾期 2 行 60 件、缺日期 1、异常行 1（PO06）、关闭 D7 排除、D6 `receivedQty=50`；metric 与 instances 同值 | `test_v15_int_01_unified_semantic_query.py::test_c02_truth_d1_d7_and_excluded_rows_both_entries` |
| C03 | **部分通过** | A+甲 1 行 30 件（`A:PO01:10`）；A+B 3 行 140 件（`B:PO01:10`/`A:PO01:10`/`A:PO04:10`），单位「件」；metric 同值；chat/app/rest 真实跨入口联调待 A1/D2 | `test_v15_int_01_unified_semantic_query.py::test_c03_supplier_and_scope_expansion_same_rows_and_unit` |
| C04 | **通过（统一路径）** | D1 再收 30 后 A 只剩 D6 30 件；跨行等量调整总量仍 30 但行集切到 D1；新增 `validityAt`/`semanticReleaseId` 进缓存键与 `queryHash` | `test_c04_c09_row_level_digest_survives_equal_total_adjustment`；`unit::test_validity_at_and_release_id_isolate_cache_and_hash` |
| C05 | **通过（隔离）** | 仅草稿时 `semanticVersion=null` + `warnings`；钉住草稿 `state=UNAVAILABLE` `reason=c4_release_inactive`；激活后 `semanticVersion=v-active` / `semanticReleaseId=ACTIVE id`；真实 C1 切版待联调 | `test_v15_int_01_unified_semantic_query.py::test_c05_draft_never_participates_pinned_rejected_active_traceable` |
| C06 | **通过（隔离 PG）** | 混入 5 吨行 ⇒ `mixedUnits=true`、`openQty/overdueQty=null`、`byUnit` 分列；PO06 仍 `excludedRows`；物料名无命中 ⇒ 422；Oracle/MySQL 待 B3 | `test_v15_int_01_unified_semantic_query.py::test_c06_mixed_units_not_summed_and_errors_not_swallowed` |
| C07 | **通过（隔离）** | 无授权 instances/metric 均 403 `OBJECT_INSTANCE_FORBIDDEN` 且响应无 total/rows；数据源停用 ⇒ `UNAVAILABLE` + `total=null`/`rows=[]` | `test_v15_int_01_unified_semantic_query.py::test_c07_permission_and_unavailable_dependency` |
| C08 | **通过（隔离，范围限制）** | 空开关→旧路径；单入口开启只影响该入口；清空后 rows/summary 与初始一致；新增：`validityAt=None` 不改旧调用形态、逐入口 `KNOWLEDGE_RELATION_VALIDITY_ENTRIES` 未列入口不下传；六入口真实回退待联调 | `test_c08_per_entry_rollback_restores_old_path`；`unit::TestValidityTimeContract`；`unit::test_request_validity_at_switch_is_per_entry_and_fixed_once` |
| C09 | **通过（统一路径）** | 等量反向调整后返回新行集（`A:PO01:10` 而非旧缓存 `A:PO04:10`）；`validityAt` 变化使 `queryHash` 与缓存键变化；旧路径无行级戳为已登记差异 | `test_c04_c09_row_level_digest_survives_equal_total_adjustment`；`unit::test_validity_at_and_release_id_isolate_cache_and_hash` |

补充新用例（均通过）：
- `test_v15_int_01_unified_semantic_query.py::test_validity_at_query_param_derives_business_day_and_isolates_hash`：`/instances` 与 `/metrics` 接受 `validityAt`（业务日 2026-12-14 → 真值 4 行/60 件），`queryHash` 因时点变化；非法 `validityAt` ⇒ 422。
- `unit::test_workbench_entry_switch_fixes_validity_at_in_normalize_params`：workbench 入口开关默认关、开启后固定当前时刻、显式参数优先。
- `unit::test_parse_validity_at_*` / `test_resolve_query_time_request_vs_now` / `test_request_validity_at_*`：naive 按 Asia/Shanghai、非法输入 422 语义、一次请求固定一次、逐入口隔离。

## 5. T04 / T07 / 待验与跳过（单列，不代签）

| 项 | 状态 | 原因 / 复跑条件 |
|---|---|---|
| 完整 manifest 下解释计划四列对照（解释计划 / 实发 SQL 摘要 / 行键 / 合计） | **待验** | 隔离夹具仅最小 `semantic_release` 行，无完整 C4 manifest；交 C1/下游提供真实发布快照后生成解释计划并与实发 SQL/行键/合计对账 |
| Oracle / MySQL 实跑 | **待验** | 仅真实 PostgreSQL；SQL 结构复用 `SqlDialect`；获准三库只读实例后按同一 `validityAt` + 快照跑（B3） |
| chat 数字查询 / AI 应用 / 外部 REST·MCP 真实联调 | **待验** | 本包已通时点到检索层（chat/agent/api）；app/rest 待 A1 INT-04 / D2 INT-05；真实身份待 D1 |
| 真实 INT-02 切版流程（C05 联调） | **待验** | 需 C1 交付切版/旧会话恢复联调输入 |
| 生产 THBI 组织/状态键、ACTIVE 发布号、生产启用 | **unknown / 待验** | 未连生产；不得以模拟代签 G1–G5；边界切换待 C1 与业务签认 |
| 浏览器走查 | 不适用（本包无界面改动；仅有 API/服务契约变更） | 页面回归由相关 UI 包在真实浏览器完成 |
| 测试跳过 | 无 pytest skip（warning 1 条为第三方弃用提示） | — |

## 6. 新增测试节点汇总（交 B5）

见 `tasks.md` §3：**无新增测试文件**；修改 2 个既有 integration 文件（各 +1 节点）与 3 个既有 unit 文件（新增节点列表）。后端 job 汇总计数将随既有文件节点增加而变化，交 B5 统一重算；本包未改分片、未降覆盖率门槛。
