# V1.4 缺口修复线 2 · 验证记录（verification）

- **日期**：2026-12-21
- **分支 / 基线**：`fix/v14-gapfix2` / `58b3d15c`（= 开工时的 main）
- **测试库（专用可销毁）**：`postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v14gap2`（**禁止 5433**）
- **Neo4j**：`bolt://localhost:7688`（**禁止 7687**）
- **Milvus**：`MILVUS_TEST_DB_NAME=qa_v14gap2`；`MILVUS_URI=http://127.0.0.1:19531`（**死端口**，本包不需要真实 Milvus）
- **串行执行**：所有 pytest 均经 `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly ...`
- **真实数据库**：真实 PostgreSQL + 完整 API 链路 + 真实数据库对象（无 sqlite 内存库；写路径一律走 HTTP）
- **生产**：未部署、未连生产、未写生产任何行；生产侧单位属性 / 绑定现状 = **unknown**

## 1. 复跑命令（完整环境变量）

```bash
cd backend
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v14gap2" \
TEST_NEO4J_URI="bolt://localhost:7688" \
MILVUS_TEST_DB_NAME="qa_v14gap2" \
MILVUS_URI="http://127.0.0.1:19531" \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly <套件...>
```

## 2. 定向验证结果（按缺口）

| 验证项 | 套件 / 用例 | 结果 |
|---|---|---|
| **单位能力判定**（缺单位 ⇒ fail-closed；两侧同名；候选名兼容） | `unit/test_v14_gapfix2_unit_capability.py` | ✅ 13 passed |
| **单位隔离（集成）** | `integration/test_v14_gapfix2_unit_isolation.py` | ✅ 6 passed（单位缺失 422 / 单位一致 / 单位不同不合并 / 供应商分组分单位 / 种子 fail-fast / 台账关闭留痕） |
| **术语候选 / 待审（集成）** | `integration/test_v14_gapfix2_term_dictionary_review.py` | ✅ 8 passed（候选不进 prompt / 待审队列限 admin / 提交限 admin / 确认默认关闭 / 确认须绑评测编号 / 拒绝不进 prompt / 版本顶替 + 回滚 / 既有直写语义不变） |
| **ONT-06 真值不回归** | `unit/test_v14_ont06_fixture_truth.py` + `integration/test_v14_ont06_{fixture_scope,readonly,cache_revocation}.py` | ✅ 通过（D1–D7 真值口径未变；A / A+甲 / A+B 聚合与闭合行处理按基线） |
| **ONT-04 兼容回归** | `unit/test_v14_ont04_query_contract.py` + `integration/test_v14_ont04_{instances,knowledge_evidence}.py` | ✅ 通过（新增 2 例单位判定；汇总按单位分组后单一单位口径逐值一致） |
| **待到货 / 催货既有面** | `unit/test_pending_delivery_contract.py`、`unit/test_agent_tools_procurement.py`、`unit/test_procurement_chase_service.py`、`integration/test_pending_delivery_summary_api.py`、`integration/test_procurement_chase_{api,numbering_api,supplier_name_api}.py` | ✅ 通过 |
| **种子 fail-fast** | `integration/test_seed_procurement_bindings_api.py` + 新增用例 | ✅ 通过（缺单位属性 ⇒ 种子当场失败） |
| **术语既有面不回归** | `unit/test_term_dictionary.py`、`integration/test_term_dictionary_{api,write_gate,inject,supply_qty}.py` | ✅ 通过（既有直写仍「建了就生效」；prompt 注入链不变） |
| **治理写入口鉴权守卫** | `integration/test_governance_write_route_auth.py` | ✅ 通过（新增 4 条写路由 + 1 条 admin-only 读路由已登记） |
| **schema 漂移 / 单 head** | `unit/test_schema_drift.py`、`integration/test_check_schema_drift.py` | ✅ 通过 |

## 3. 缺口逐项复验结论

### 3.1 `UNIT_GROUPING`（ONT-06 登记缺口）

| 判据 | 断言 | 结论 |
|---|---|---|
| **单位缺失 ⇒ fail-closed** | 删掉订单行类的单位属性绑定 ⇒ `GET /pending-delivery/summary` 返回 **422**，`details.reason = BINDING_MISSING_UNIT`，响应体**不含** `openQty` | ✅ PASS |
| **单位不一致 ⇒ 不跨单位加总** | 把 D6 的单位改成「吨」⇒ `summary.openQty = null`、`mixedUnits = true`、`byUnit` 两桶（件 / 吨）；分桶合计 == 明细逐行之和（**不丢数据、只是不合并**）；明细行各自带单位 | ✅ PASS |
| **单位一致 ⇒ 可汇总** | 全部「件」⇒ `summary.unit = "件"`、`mixedUnits = false`、单一桶；`openQty` 与明细逐行之和**一致**（与既有单行口径逐值相同） | ✅ PASS |
| **按供应商分组也按单位分开** | 混单位时 `bySupplier` 每项带 `unit`，不产生跨单位的供应商合计 | ✅ PASS |
| **种子 fail-fast** | 本体无单位属性 ⇒ `seed_procurement_bindings` 抛 `RuntimeError`（点名要补的单位属性 + `BINDING_MISSING_UNIT`） | ✅ PASS |
| **ONT-04 同口径** | 受控实例查询的汇总**按单位分组**；缺单位属性 ⇒ `BINDING_MISSING_UNIT`（503 面）；单位能力判定**与待到货同一份** | ✅ PASS |
| **台账留痕** | `BINDING_GAPS` 里 `UNIT_GROUPING` 标 `status=CLOSED` + `closedBy`（**原始登记原文保留**） | ✅ PASS |

### 3.2 术语候选 / 待审（ONT-06 缺口 C11）

| 判据 | 断言 | 结论 |
|---|---|---|
| **候选不进 prompt** | 提交候选 ⇒ `status=PENDING_REVIEW`；`GET /term-dictionary` **不含**该词条；`buildDictionaryText`（计划 prompt 的同一份渲染）**不含**该词条 | ✅ PASS |
| **待审可见但限 admin** | `GET /term-dictionary/candidates` 普通用户 **403**、admin 200 且含候选 | ✅ PASS |
| **确认入口默认不开放** | `POST /{id}/confirm` 在开关未开时 **422** + `ENABLE_TERM_DICTIONARY_REVIEW` 文案 | ✅ PASS |
| **确认须绑评测编号** | `evaluationRef` 空白 ⇒ 422；给出 ⇒ 200，词条 `status=APPROVED`、`reviewedBy` / `reviewedAt` / `effectiveFrom` 落库，随后**才**进 prompt | ✅ PASS |
| **拒绝不进 prompt** | `status=REJECTED` ⇒ prompt 不含该词条 | ✅ PASS |
| **版本 / 生效日 / 回滚** | 新版确认 ⇒ 旧版 `SUPERSEDED` + `effectiveTo` + `supersededById`；回滚 ⇒ 旧版恢复 `APPROVED`、新版 `SUPERSEDED`；已发布词条仍**只有一条**生效 | ✅ PASS |
| **既有 admin 直写语义不变** | `POST /term-dictionary` ⇒ 201 + `status=APPROVED` + `version=1` + 立即进 prompt | ✅ PASS |
| **未代签 / 未发布** | 本包**未**创建任何术语、**未**发布任何术语；ONT-06 建议的「逾交未交齐」只在归档的 `candidate-template.json` 里（**未入库、未进 prompt**） | ✅ PASS |

## 4. 汇总回归（最终一次串行）

```bash
cd backend
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v14gap2" \
TEST_NEO4J_URI="bolt://localhost:7688" \
MILVUS_TEST_DB_NAME="qa_v14gap2" \
MILVUS_URI="http://127.0.0.1:19531" \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_gapfix2_unit_capability.py \
  app/tests/integration/test_v14_gapfix2_unit_isolation.py \
  app/tests/integration/test_v14_gapfix2_term_dictionary_review.py \
  app/tests/unit/test_pending_delivery_contract.py \
  app/tests/unit/test_agent_tools_procurement.py \
  app/tests/unit/test_procurement_chase_service.py \
  app/tests/unit/test_v14_ont04_query_contract.py \
  app/tests/unit/test_v14_ont06_fixture_truth.py \
  app/tests/unit/test_term_dictionary.py \
  app/tests/integration/test_pending_delivery_summary_api.py \
  app/tests/integration/test_seed_procurement_bindings_api.py \
  app/tests/integration/test_v14_ont04_instances.py \
  app/tests/integration/test_v14_ont04_knowledge_evidence.py \
  app/tests/integration/test_v14_ont06_fixture_scope.py \
  app/tests/integration/test_v14_ont06_readonly.py \
  app/tests/integration/test_v14_ont06_cache_revocation.py \
  app/tests/integration/test_procurement_chase_api.py \
  app/tests/integration/test_procurement_chase_numbering_api.py \
  app/tests/integration/test_procurement_chase_supplier_name_api.py \
  app/tests/integration/test_term_dictionary_api.py \
  app/tests/integration/test_term_dictionary_write_gate.py \
  app/tests/integration/test_term_dictionary_inject.py \
  app/tests/integration/test_term_dictionary_supply_qty.py \
  app/tests/integration/test_governance_write_route_auth.py \
  app/tests/unit/test_schema_drift.py \
  app/tests/integration/test_check_schema_drift.py
```

结果：**347 passed, 3 warnings in 225.59s (0:03:45)**，**退出码 0**
（26 个套件 = 3 个新增 + 23 个受影响既有）。
> 3 个 warning：1 个是本包新增用例的 `asyncio` 标记误用（**已修**：改为 async 后复跑
> 27 passed 无 warning）；另 2 个是 `test_check_schema_drift.py` 的既有
> `SyntaxWarning: invalid escape sequence '\d'`（**基线既有**，不在本包范围）。

新增三套件单独复跑（修 warning 后）：**27 passed in 18.70s，退出码 0**。

## 5. 静态检查

- `ruff check`（本包**全部**新增 / 修改的生产、测试与迁移文件）：
  - **本包新增的 5 个文件**（`procurement_unit_capability.py`、
    `0224_term_dictionary_review.py`、`test_v14_gapfix2_unit_capability.py`、
    `test_v14_gapfix2_unit_isolation.py`、`test_v14_gapfix2_term_dictionary_review.py`）
    ⇒ **All checks passed**；
  - **修改的文件**里只有 3 个文件带**存量** lint，且**逐条与基线一致**
    （已用 `git show HEAD:…` 的基线副本做逐条 diff，确认**本包未新增任何 lint 告警**）：
    `app/domain/schemas.py` 30 条、`app/domain/models.py` 11 条、
    `app/tests/integration/test_seed_procurement_bindings_api.py` 2 条
    （后者是基线就有的 `I001` + `F401`）；
  - 其余修改文件 ⇒ **All checks passed**。
- `git diff --check`：**无输出**。
- 迁移静态校验（AST 字面量 + 语法 + ORM 一致性）：
  - `revision = "0224"` / `down_revision = "0223"`（AST 解析取值，非正则）；
  - `python -m compileall` 语法通过；
  - `alembic check`：**term_dictionary 无任何漂移**（列 / 注释 / CHECK / 唯一键 / FK 与
    ORM 逐字一致）；库内**存量**漂移（`procurement_chase_*` / `entity_mapping` FK 等）
    为基线既有问题，**不在本包范围**。

## 6. ⚠️ 迁移号编排与本地验证处置（**如实记录**）

- **编排**：0222 归 **P1-08**（PR #270，`0222_ai_applications.py`）、0223 归 **接线消费线**
  （`fix/v14-batch47-wiring`，`0223_v14_wiring_execution_context.py`）⇒ 本包用 **0224**
  （`down_revision="0223"`）；合并后链 `0224 → 0223 → 0222 → 0221`（**单 head**，本地已核）。
- **前置条件**：**#270 与接线消费线先合入 main**，本分支 rebase 后才能
  `alembic upgrade head`（缺号 ⇒ alembic 找不到 0223 ⇒ 断链报错）。
- **本地验证处置（临时占位迁移）**：为让本地链能跑通，本 worktree 内**临时**放了两个
  **空占位迁移**（`0222_ai_applications.py` / `0223_v14_wiring_execution_context.py`，
  无任何 DDL），跑完全套后**已删除** ⇒ **占位迁移绝不在本包提交里**
  （`git status` 复核：提交中只有 `0224_term_dictionary_review.py`）。
- 本地库处置：先把测试库 `alembic downgrade 0221`（撤销早先以 0222 编号跑的 DDL），
  再经占位链 `0221 → 0222(占位) → 0223(占位) → 0224(本包)` 升到 head ⇒
  `alembic heads` = **0224 (head)**。

## 7. 未执行 / 跳过 / unknown / 边界

- **未执行**：生产部署 / 生产数据验证（禁止；生产数字 **unknown**）；真实 Oracle 连接
  （本机无实例且测试禁止）；前端测试 / 构建（本包**未改前端**）；P1-08 页面 / E2E（未交付）。
- **跳过**：本包测试**无** `pytest.skip` / `xfail`。
- **unknown（不写 0）**：生产本体是否已有单位属性、生产绑定现状、生产收货量是否真按
  标准单位、生产 Oracle 行为。
- **替身边界**：业务源用真实 PG 独立 schema `thbi` + `LocalThbiAdapter`，先过真实
  `assertTablesAllowed`；权限 / 查询引擎未替身。
- **真实阻塞**：P1-09 `approvedCount=0`、G2 未签、P1-08 未开工 ⇒ 术语**确认与发布**
  本包**未**做，也不允许做。

## 8. 与 #269 的合并解冲突复验（2026-12-21 rebase 到 `cde0237b`）

### 8.1 rebase 与冲突处置

- `git rebase --abort`（协调者的试跑停在第一个提交）→ 回到 3 个提交的干净态 → 重新
  `git rebase origin/main`（`cde0237b`，含 #269 `7ef00c4c` + #270 `081c25c8`）。
- 冲突 **8 个文件**，全部**按语义**解（清单与逐条解法见 `tasks.md` §6.1）：
  `object_instance_query.py` / `pending_delivery_query.py` / `_v14_ont06_fixture.py` /
  `test_pending_delivery_summary_api.py` / `test_seed_procurement_bindings_api.py` /
  `test_agent_tools_procurement.py` / `test_pending_delivery_contract.py` /
  `seed_procurement_bindings.py`。
- **能力判定最终形态 = 并列两套闸门**（不是文本取舍）：
  `_requireCapabilities`（#269：组织/状态/来源）**与** `_requireUnitCapability`
  （本包：单位）⇒ 缺单位与缺组织/状态**分别**可识别，原因码互不遮蔽；
  单位判定仍是**单份**（`procurement_unit_capability.resolveUnitCapability`），
  待到货面与 ONT-04 受控实例查询都调它。
- **#269 的语义未被覆盖**：来源→组织→订单行分组、关闭行排除、无日期单列
  （`missingDateLines/missingDateQty/missingDateRows`）、缓存新鲜度戳、撤权历史重验
  **原样保留**；本包只是在其上**叠加**单位维度（汇总按单位分组 ⇒ 计数与无日期两列
  也随之按单位 ⇒ 不跨单位加总）。
- **缺口台账合流**：#269 的 `BINDING_GAPS`（只剩 `UNIT_GROUPING`）+ `RESOLVED_GAPS`
  ⇒ 本包把 `UNIT_GROUPING` 移入 `RESOLVED_GAPS`（附 `closedBy`/`closedNote`，
  **原始登记原文保留**）⇒ 两条线合流后**五条缺口全部关闭**。

### 8.2 迁移号（rebase 后复核）

- `git fetch origin main` ⇒ main 仍是 `cde0237b`：已有 **0222**（#270 的
  `0222_ai_applications.py`），**0223**（接线消费线 #271）**未合入** ⇒ 本包**保持**
  `0224` / `down_revision="0223"`（等 #271 先合；**不改成别的号**）。
- 本地验证：测试库先 `DROP SCHEMA public CASCADE; CREATE SCHEMA public;` 重置，
  再用**临时占位迁移**（0223 空迁移，**未提交、已删**）跑通链
  `0221 → 0222(真) → 0223(占位) → 0224(本包)`；`alembic heads` = **0224 (head)**。

### 8.3 复测结果（与 #269 套件共跑）

同一命令（§1 环境变量 + §4 套件清单），**rebase 到 `cde0237b` 之后**重跑：

```bash
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_gapfix2_unit_capability.py \
  app/tests/integration/test_v14_gapfix2_unit_isolation.py \
  app/tests/integration/test_v14_gapfix2_term_dictionary_review.py \
  app/tests/unit/test_v14_ont06_fixture_truth.py \
  app/tests/integration/test_v14_ont06_fixture_scope.py \
  app/tests/integration/test_v14_ont06_readonly.py \
  app/tests/integration/test_v14_ont06_cache_revocation.py \
  app/tests/unit/test_pending_delivery_contract.py \
  app/tests/unit/test_agent_tools_procurement.py \
  app/tests/unit/test_procurement_chase_service.py \
  app/tests/unit/test_v14_ont04_query_contract.py \
  app/tests/unit/test_term_dictionary.py \
  app/tests/integration/test_pending_delivery_summary_api.py \
  app/tests/integration/test_seed_procurement_bindings_api.py \
  app/tests/integration/test_v14_ont04_instances.py \
  app/tests/integration/test_v14_ont04_knowledge_evidence.py \
  app/tests/integration/test_procurement_chase_api.py \
  app/tests/integration/test_procurement_chase_numbering_api.py \
  app/tests/integration/test_procurement_chase_supplier_name_api.py \
  app/tests/integration/test_term_dictionary_api.py \
  app/tests/integration/test_term_dictionary_write_gate.py \
  app/tests/integration/test_term_dictionary_inject.py \
  app/tests/integration/test_term_dictionary_supply_qty.py \
  app/tests/integration/test_governance_write_route_auth.py \
  app/tests/unit/test_schema_drift.py \
  app/tests/integration/test_check_schema_drift.py \
  app/tests/unit/test_agent_run_visibility.py
```

结果：**356 passed, 2 warnings in 245.64s (0:04:05)**，**退出码 0**
（28 个套件 = 本包 3 个新增 + #269 的 ONT-06 四套件 + #269 的
`test_agent_run_visibility` + 20 个受影响既有套件）。
> 2 个 warning 均为 `test_check_schema_drift.py` 的**既有** `SyntaxWarning`
> （基线既有，不在本包范围）。

**#269 套件全绿**（合流后未被本包打破）：
- `test_v14_ont06_fixture_truth.py`（真值 + 缺口台账）
- `test_v14_ont06_fixture_scope.py` / `test_v14_ont06_readonly.py` /
  `test_v14_ont06_cache_revocation.py`
- `test_agent_run_visibility.py`（C07 撤权历史重验）
⇒ 本包对 #269 的改动**只叠加单位维度**，不改其口径 / 缓存 / 撤权语义。

### 8.4 静态检查

- `ruff check`（本包相对新 base `cde0237b` 的**全部**改动文件）：
  只有 3 个文件带**存量** lint，且**逐条与新 base 一致**
  （`app/domain/schemas.py` 30 条、`app/domain/models.py` 11 条、
  `app/tests/integration/test_seed_procurement_bindings_api.py` 2 条
  ⇒ 均与 `git show cde0237b:…` 的基线副本**逐条相同**，**本包未新增任何 lint 告警**）；
  其余文件（含全部新增文件与全部冲突解）**All checks passed**。
- `git diff --check`：**无输出**。

---

## CI 回归红修复（2026-12-21）

CI 的 `Backend / integration shard 0` 曾红 2 条（**真实回归，非抖动**）：

| 失败用例 | 原因 | 处置 |
|---|---|---|
| `test_l0_entry_guards.py::test_procurement_sites_and_lines_admin_pass` | 既有夹具的订单行绑定**缺单位属性** ⇒ 单位闸门 fail-closed ⇒ 422 `BINDING_MISSING_UNIT` | 夹具补 `"UNIT": "UNIT"`（**模拟生产本体补录单位属性**；产品逻辑未放宽） |
| `test_p0_07_acceptance.py::test_x02_same_filter_different_identity_never_reuses_cache` | 同上（替身绑定缺单位属性 ⇒ `UnitCapabilityUnavailable`） | 同上：替身订单绑定补 `"UNIT": "UNIT"`；**收货侧不绑单位是合法的**（收货量按标准单位计，与订单行同单位） |

**排查**：全仓 grep 出所有构造订单行绑定（`"PO_QTY"`）却缺单位的夹具（11 个文件）⇒ 批量复跑 **189 passed** ⇒ 只有真正走待到货汇总路径的 2 处受影响，其余（催货/交付跟踪/绑定解析/P1-04 等）不走该路径 ⇒ 未触发闸门、**无需改**（避免无谓地改动无关夹具）。

**复测**：`test_l0_entry_guards.py` + `test_p0_07_acceptance.py` ⇒ **37 passed**（85.95s，exit 0）；11 个疑似受影响文件批量 ⇒ **189 passed**；既有 132 例回归仍全绿。

⚠️ **生产影响登记**：本包使待到货 / ONT-04 汇总**要求订单行绑定带单位属性** ⇒ **生产本体须补录 `UNIT`（或候选名）属性**，否则相关只读接口 422（fail-closed，符合「不跨单位加总」口径）。该项已列入发版前事项。
