# V1.4 缺口修复线 2 · 基线（baseline）

- **日期**：2026-12-21
- **worktree**：`/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v14-gap2`
- **分支**：`fix/v14-gapfix2`
- **基线 commit**：`58b3d15c`（= 本包开工时的 main：`test(p0-06): 第五次重算 CI 基线`）
- **迁移基线**：本包开工时 `alembic head` = `0221`（ONT-05）。
  ⚠️ 开工后**编排变更**：0222 归 P1-08（PR #270）、0223 归接线消费线
  ⇒ 本包迁移号由 0222 改为 **0224**（`down_revision="0223"`）。
- **并行关系**：与 **缺口修复线 1**（`fix/v14-ont06-gaps`，worktree `v14-gapfix`）**同基线并行**。
  线 1 关闭 C03/C04/C07/C10；本线（线 2）只关 `UNIT_GROUPING` 与术语候选流程。
  ⇒ 两侧都改了 `pending_delivery_query.py` / `object_instance_query.py` /
  `_v14_ont06_fixture.py` / `test_v14_ont04_query_contract.py` 等**同名文件** ⇒
  合并时需人工解冲突（解法见 `tasks.md` §4 与 `rollback.md` §4）。

## 1. 缺口来源（只做**已登记**的缺口）

| 缺口 | 登记出处 | 登记时的状态 |
|---|---|---|
| `UNIT_GROUPING` | `Harness/changes/2026-12-20-v14-ont06/evidence/binding-gaps.json`（同名条目也在 `evidence/fixture-truth.json`） | **未关闭**；线 1 的 `tasks.md` `OUT-02` 明确「保留在 `BINDING_GAPS`（无单位属性；本夹具全「件」不触发）」 |
| C11 / T07 / E10 术语候选流程 | `Harness/changes/2026-12-20-v14-ont06/gap-ticket.md` §2（`POST /api/v1/term-dictionary` = 未经确认即发布；无状态机 / 无版本 / 无生效日 / 无回滚 / 无评测编号绑定） | **BLOCKED**（P1-09 `approvedCount=0`、G2 未签、P1-08 未开工） |

## 2. 基线代码事实（recon）

### 2.1 单位属性到底能不能承载（**能，且无须新表**）

| 事实 | 位置 |
|---|---|
| 本体属性 → 物理列的权威映射是 `procurement_property_binding`（类属性映射到列） | `backend/app/domain/procurement_binding_models.py` |
| 运行时解析器把**全部**已绑定属性收进 `ResolvedBinding.columns`（属性名 → 物理列） | `backend/app/services/ontology_binding_resolver.py::_compileBinding` |
| 种子脚本把**所有有 `source_column` 的属性**逐个建绑定 ⇒ 本体一旦有单位属性，绑定**自动**就有了 | `backend/scripts/seed_procurement_bindings.py::_ensurePropertyBindings` |
| 订单行物理表**本来就有**单位列（ONT-06 夹具 `thbi.dwd_purchase_order_dtl(..., unit text)`；D1–D7 逐行带 `unit`） | `backend/app/tests/integration/_v14_ont06_support.py::_createBusinessSchema` |
| 绑定表**没有**单位属性 ⇒ 查询层拿不到逐行单位 ⇒ `SUM(OPEN_QTY)` 跨单位直接加总 | `backend/app/services/pending_delivery_query.py`（基线） |

⇒ **结论：绑定可承载单位属性，复用既有绑定表，不新建第二份权威表。**

### 2.2 为什么**不用** `ontology_property.unit`（字段级静态单位）

`ontology_property.unit` 是「该属性恒为某单位」的**静态声明**（2026-11-01 的 chat 表头单位），
它**无法区分同一列在不同行上的单位差异**（同一列里可能既有「件」也有「吨」）⇒
用它做跨行加总判定仍会算错 ⇒ 本包**不**用它做判定（只在文档里说明）。

### 2.3 基线上的求和点（两处）

| 面 | 位置 | 口径 |
|---|---|---|
| 待到货（ONT-06 登记缺口所在面） | `pending_delivery_query.buildPendingDeliverySummarySql` / `buildPendingDeliveryBySupplierSql` | `SUM(OPEN_QTY)`，无单位维度 |
| ONT-04 受控实例 / 指标查询 | `object_instance_query.buildControlledSummarySql` | 同样 `SUM(OPEN_QTY)`，无单位维度 |

### 2.4 术语字典基线事实

| 事实 | 位置 |
|---|---|
| 只有 `POST`（admin）/ `DELETE`（admin）/ `GET`（登录即可）三条路由 | `backend/app/api/v1/term_dictionary.py` |
| 写入**即**进 prompt：`createTerm` → `buildDictionaryText` → `chat_service`（计划阶段 system prompt） | `backend/app/services/term_dictionary_service.py`、`backend/app/services/chat_service.py::_renderFewShotPart` 链路 |
| 表结构：只有 `term`（唯一）/ `definition` / 映射两列 / `formula_hint` / `created_by` | `backend/app/domain/models.py::TermDictionary` |
| 缺口原文与建议口径（`term=逾交未交齐` 等） | `Harness/changes/2026-12-20-v14-ont06/gap-ticket.md` §3 |

## 3. 基线环境（隔离）

- PostgreSQL：`postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v14gap2`（**专用空库**，禁止 5433）
- Neo4j：`bolt://localhost:7688`（禁止 7687）
- Milvus：`MILVUS_TEST_DB_NAME=qa_v14gap2`；`MILVUS_URI=http://127.0.0.1:19531`（**死端口**，本包不需要真实 Milvus）
- 测试串行：`python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly ...`
- 真实数据库 + 完整 API 链路（无 sqlite 内存库、无「直接调 service 代替 API」的写路径）
