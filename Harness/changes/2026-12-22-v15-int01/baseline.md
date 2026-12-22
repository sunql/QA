# INT-01 统一语义查询 C4 下游贯通 · Baseline

- **日期**：2026-12-22
- **包名**：`2026-12-22-v15-int01`（任务书：`docs/1220/QA_Harness_V1.5.1/B_数据与语义/INT-01_统一语义查询C4下游贯通.md`）
- **分支 / worktree**：`feat/v15-int01` @ `.worktrees/v15-b`
- **基线 commit**：`00fd8735`（主线 #282）
- **工作区起始状态**：已有未跟踪 `backend/app/services/unified_semantic_query.py`（736 行，上一轮部分成果）；本包通读、修正并接线，未重写。
- **迁移**：**无新迁移**（当前 head `0225`；C 线 PR #285 占用 `0226`；若后续确需迁移，建议 `0227`，`down_revision="0226"`，待 #285 合并后由主控统一排号）。
- **前置核对**：#269（`7ef00c4c`）、#277（`6e559c5f`）、#270（`081c25c8`）、#274/#275 已在基线内。

## 1. 基线复用清单

| 复用项 | 路径 | 说明 |
|---|---|---|
| C4 契约 / 编译 | `backend/app/domain/controlled_query_schemas.py`、`controlled_query_compiler.py`、`runtime_semantic_compiler.py` | 契约版本 `p1-04/c4/v1`；本包**不**二次实现编译器 |
| ONT-04 受控 SQL | `backend/app/services/object_instance_query.py` | 组织键 / 关闭行 / 净收货冲销 / 单位分组 / 异常行；本包**不改**该文件 |
| 采购口径工具 | `procurement_query_utils.py`、`pending_delivery_query.py` | 复用 `resolveMaterialKeys`、`resolvePendingDeliveryBindings`、`SqlDialect`、`receiptAggregate`；**不改** `pending_delivery_query.py` / `pending_delivery_sql.py` |
| 数据授权 | `object_workbench_access.resolveObjectTableAccess`、`business_db_pool`、`data_access_guard` | 对象头表资产授权 + 表/行/列执行守卫 |
| 语义发布 | `services/semantic_version_ref.resolveSemanticRelease`、`semantic_release`（ONT-03） | 仅 ACTIVE 参与；草稿/未激活不参与 |
| 测试夹具 | `backend/app/tests/integration/_v14_ont04_support.py` | D1–D7 + PO06 异常行，固定工厂日期 `2026-12-14`，真实 PG 元数据 + 真实 PG THBI 替身 schema |

## 2. 起始环境与真值

- **隔离测试库**：`postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v15b`（专用空库，Alembic 自动 `upgrade head`）。
- **Neo4j / Milvus**：`TEST_NEO4J_URI=bolt://localhost:7688`；`MILVUS_TEST_DB_NAME=qa_v15b`；`MILVUS_URI=http://127.0.0.1:19531`（真实 Milvus 未参与本包断言）。
- **公共真值**（采购，固定日 `2026-12-14`，单位件）：D1 逾期 30、D2 今日到期不逾期、D3 结清、D4 缺日期单列、D5 B 组织同号逾期 80、D6 冲销后逾期 30、D7 已关闭排除；PO06 为 `OPEN_QTY ≥ 1e6` 异常行。
- **验收数字**：A 逾期合计 2 行 60 件；A+甲 1 行 30 件；授权 A+B 3 行 140 件；同日 D1 再收 30 后 A 只剩 D6 的 30 件。

## 3. 上一轮落盘模块的基线评估

`backend/app/services/unified_semantic_query.py` 已具备统一请求/结果 DTO、绑定能力判定、受控 SQL 执行、行级数据摘要缓存、语义版本解析与逐入口开关；本包发现并修正：

1. `_unitOf` 推导式变量引用顺序错误（`row` 在使用后才绑定 ⇒ 运行期 `NameError`）；
2. 缓存键未包含 `withLines` / `metricCode` / `releaseId`（指标汇总与明细互相污染、未钉版本可串缓存）；
3. 显式钉住草稿/未激活发布时原实现只告警并退回当前 ACTIVE 数据 ⇒ 改为 `UNAVAILABLE` 拒绝降级；
4. `queryHash` 原恒为 `None` ⇒ 补规范化摘要；`metricCode` 未进入结果契约 ⇒ 补齐。
