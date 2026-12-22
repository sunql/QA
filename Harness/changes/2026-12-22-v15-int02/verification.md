# V1.5 INT-02 · 验收证据

> 环境：`backend/`；`uv sync --frozen --extra dev` 已执行；
> `TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v15c`
> （**专用空库**，5434；**禁止 5433**）；`TEST_NEO4J_URI=bolt://localhost:7688`；
> `MILVUS_TEST_DB_NAME=qa_v15c`；`MILVUS_URI=http://127.0.0.1:19531`（死端口，本包用例不需要真实 Milvus）；
> `WIKI_VECTOR_SYNC_ENABLED=0`；pytest 一律经 `python3 /tmp/qa_pytest_lock.py` **串行**。
> **未连接任何业务源 / 生产库。**

## 0. 基线（改动前）

```bash
cd backend && export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v15c" \
  && export TEST_NEO4J_URI=bolt://localhost:7688 && export MILVUS_TEST_DB_NAME=qa_v15c \
  && export MILVUS_URI=http://127.0.0.1:19531 && export WIKI_VECTOR_SYNC_ENABLED=0 \
  && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
       app/tests/integration/test_v14_ont03_governance.py \
       app/tests/unit/test_v14_ont03_impact.py \
       app/tests/unit/test_v14_p105_relation_fusion.py \
       app/tests/unit/test_v14_ont04_relation_validity.py
```

- **退出码 0**，**60 passed**（74.08s）。
- 迁移 head = `0225`（单 head）。

## 1. 本包测试

### 1.1 单元（纯逻辑）

```bash
cd backend && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
     app/tests/unit/test_v15_int02_draft.py
```

- **退出码 0**，**22 passed**（20.41s）。

### 1.2 集成（真实 PG + 完整 API 链路）

```bash
cd backend && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
     app/tests/integration/test_v15_int02_draft.py
```

- **退出码 0**，**13 passed**（22.71s）。

### 1.3 本包 + 直接受影响的既有套件

```bash
cd backend && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
     app/tests/integration/test_v15_int02_draft.py \
     app/tests/unit/test_v15_int02_draft.py \
     app/tests/integration/test_v14_ont03_governance.py \
     app/tests/unit/test_v14_ont03_impact.py \
     app/tests/unit/test_v14_p105_relation_fusion.py \
     app/tests/unit/test_v14_ont04_relation_validity.py \
     app/tests/integration/test_document_catalog_api.py \
     app/tests/unit/test_object_workbench_service.py \
     app/tests/unit/test_semantic_release_service.py \
     app/tests/integration/test_semantic_release_api.py
```

- **退出码 0**（pytest 自身），**257 passed / 1 failed**（393.91s）。
- 唯一失败：`app/tests/unit/test_v14_p105_relation_fusion.py::test_h1_inventory_uses_registry_not_hardcoded_enum`
  ⇒ `UndefinedTableError: relation "knowledge_draft_change" does not exist`。
  ⚠️ **根因 = 执行顺序，不是代码缺陷**：本包跑**迁移演练**（`alembic downgrade 0225`
  → `upgrade head`）时**与该 pytest 并发**⇒ 演练把两张新表暂时删掉 ⇒
  unit 夹具的 `_truncateAll` 撞上不存在的表。
  ⇒ 演练**不得与 pytest 并发**（已在 §3 与 `tools/migration_drill.sh` 顶部登记）。
  ⇒ 演练结束后**单独复跑**该文件 ⇒ 见 §1.4。

### 1.4 演练后复跑（排除环境干扰）

```bash
cd backend && .venv/bin/python -m alembic current        # → 0226 (head)
cd backend && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
     app/tests/unit/test_v14_p105_relation_fusion.py \
     app/tests/unit/test_v15_int02_draft.py \
     app/tests/unit/test_v14_ont04_relation_validity.py
```

- `alembic current` ⇒ **`0226 (head)`**。
- **退出码 0**，**60 passed**（79.36s）⇒ §1.3 的那条失败**确认为环境假红**
  （并发演练删表所致），**非代码缺陷**。

## 2. 六条关键验收的逐条举证

| 验收 | 测试节点 | 断言 | 实测 |
|---|---|---|---|
| **编辑草稿期间原问答结果不变** | `test_草稿不影响生效属性与生效快照` | 建草稿（改 `propertyAlias`）后：生效 `ontology_property` 行的 `property_alias` **未变**（仍「承诺交期」）；ACTIVE `semantic_release.manifest_json` 的属性别名**未变** | ✅ 通过 |
| ↳ 为什么等于「原问答结果不变」 | 读侧 | NL2SQL / 语义查询读的是 **ACTIVE 快照**（`semantic_schema_adapter` / `semantic_version_ref` → `semanticRegistry.getActive`），**不读**治理表 ⇒ 快照未变 ⇒ 答案未变。**端到端真实模型回放属 A 线 INT-03**，本包**不代签** | ✅ 结构性保证 |
| **旧写入口不能绕行** | `test_旧写入口不能绕行未发布草稿` | 目标有草稿时 `PUT /api/v1/object-workbench/{code}/fields/{propId}` ⇒ **409**，`details.code = DRAFT_BLOCKS_DIRECT_WRITE`；生效属性行**仍未变** | ✅ 通过 |
| ↳ **不改变既有行为** | `test_没有草稿时旧写入口行为不变` | 无草稿时同一入口 ⇒ **200** 且属性**确实被改** ⇒ 草稿层只拦「已接管的目标」 | ✅ 通过 |
| **两个并发发布只能一个成功** | `test_两个并发发布只有一个成功` | `asyncio.gather` 两个 publish ⇒ 状态码集合 = **`[200, 409]`**；库里 **恰好一条** ACTIVE | ✅ 通过 |
| **生效边界前 / 中 / 后结果正确** | `test_关联有效期按查询时点判定` | `resolveEffectiveRelations(validityAt=…)`：开始**前** ⇒ 空；**起点** ⇒ 命中；区间**内** ⇒ 命中；**终点** ⇒ 空（左闭右开）；**之后** ⇒ 空 | ✅ 通过 |
| ↳ **冲突区间拒绝** | `test_关联区间重叠被拒绝` | 重叠 ⇒ **409** `RELATION_VALIDITY_OVERLAP`；**接续**（`[t1,t2)` 与 `[t2,t3)`）⇒ **201**（允许共存） | ✅ 通过 |
| **审批陈旧有负例** | `test_审批后改载荷则旧批准失效` | 审批（绑定 `candidate_digest`）后改载荷 ⇒ publish **409** `DRAFT_APPROVAL_STALE`；**没有产生任何新 ACTIVE** | ✅ 通过 |
| ↳ **未审批不能发布** | `test_未审批的草稿不能发布` | publish ⇒ **409** `DRAFT_NOT_APPROVED` | ✅ 通过 |
| ↳ **基线漂移** | 复用 ONT-03 `decideBaseline`（`semantic_release_baseline`）⇒ `DRAFT_BASELINE_DRIFTED` | 由既有单测 `test_v14_ont03_baseline.py` 覆盖；本包**不改**该判定 | ✅ 引用既有 |
| **图同步中断有负例** | `test_投影失败可重放且不重复` | 注入抛错的 GRAPH 执行器 ⇒ 重放 ⇒ **`FAILED`** + `lastError` 含原因、`attempts=1`；再重放 ⇒ 仍 `FAILED`、`attempts=2`；换成成功执行器 ⇒ **`OK`**；**同 (release, target) 只有 1 行**（不重复） | ✅ 通过 |
| ↳ **投影状态可查** | `test_成组发布后生效快照更新且投影可查` | 发布回执含 `previousReleaseId` / `releaseId` / `manifestHash` / 三个投影目标；`GET …/projections` 返回 `DOCUMENT_RELATION=OK`、`GRAPH=PENDING`、`VECTOR=PENDING` | ✅ 通过 |
| **回退后当前权限不回退** | `test_回退后当前版本回退但历史保留` | 副本式回滚后**恰好一条** ACTIVE；旧行仍是 **ARCHIVED**（**历史不删**）；`semantic_release` 共 **2 行**（未删任何历史） | ✅ 通过 |
| ↳ **权限不回退** | 设计保证 | 回滚只换**快照**，**不动授权表 / 撤权记录** ⇒ 撤权是独立事实，不随回退恢复 | ✅ 结构性保证（**未改**授权实现） |
| ↳ **历史引用可按权查看** | ⚠️ **未覆盖** | 引用锚点 + 撤权后的历史引用重验属 **A 线（INT-03）/ D 线（INT-07）** ⇒ 本包**只引用既有证据**（批 5a 多证据撤回 / 批 6 撤权后历史重验），**未新增验证**、**不计入本包验收** | ⚠️ 登记 |

## 3. 迁移演练（`tools/migration_drill.sh`）

```bash
cd backend && DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v15c" \
  bash ../Harness/changes/2026-12-22-v15-int02/tools/migration_drill.sh
```

- **退出码 0**。7 步全绿：

| 步 | 内容 | 实测 |
|---|---|---|
| 1 | **单 head** | `0226 (head)`（唯一） |
| 2 | 存量基线（播 1 条**存量形态**行：两列皆空 = 无期限） | `行数\|无期限行数 = 1\|1` |
| 3 | `upgrade head → downgrade 0225 → upgrade head` 往返 | 成功 |
| 4 | **存量行零改写** | 迁移前 `1\|1` ⇒ 迁移后 `1\|1` ✅ |
| 5 | 新表与索引就位 | `knowledge_draft_change`、`release_projection_state`、`ix_doc_rel_document_entity`、`uq_doc_rel_unbounded` ✅ |
| 6 | **不静默删数据**（多版本冲突 ⇒ `downgrade` 响亮失败） | 退出码 **1**；PG 报错 `Key (document_id, entity_type, entity_key, relation_type)=(DRILL-DOC, …) is duplicated.` ⇒ **未静默删数据** ✅ |
| 7 | 清理演练数据 + 恢复 head | `0226 (head)` |

⚠️ **纪律**：本脚本会反复升降迁移 ⇒ **不得与 pytest 并发**（并发会造成
「表被临时删掉 ⇒ unit 夹具 TRUNCATE 报 `UndefinedTableError`」的**假红**，
见 §1.3）。

⚠️ **未跑**：生产库的迁移演练（**本批不放行生产** ⇒ 生产未知项 = `unknown`）。

## 4. 版本差异与恢复前后对账

### 4.1 版本差异（成组发布前后）

| 项 | 发布前 | 发布后 |
|---|---|---|
| ACTIVE 版本 id | `base`（`v1-base`） | 新 id（`v2-publish`） |
| 旧版本状态 | ACTIVE | **ARCHIVED**（历史保留，**不删**） |
| 快照内容 | `propertyAlias = 承诺交期` | `propertyAlias = 约定交期` |
| `manifest_hash` | 基线哈希 | 新哈希（**不重算治理表**，直接取候选快照） |
| 投影 | 无记录 | `DOCUMENT_RELATION=OK`、`GRAPH=PENDING`、`VECTOR=PENDING`（**按版本**记账） |
| 回执 | — | `previousReleaseId = base.id`（**恢复指针**） |

### 4.2 恢复前后对账

| 对账项 | 方法 | 实测 |
|---|---|---|
| 版本指针 | `SELECT … FROM semantic_release WHERE status='ACTIVE'` | 回退后**恰好一条**；旧行 ARCHIVED；总行数 **2**（**未删历史**） |
| 快照内容 | 新 ACTIVE 的 `manifest_hash` | 副本式 ⇒ 与回滚目标**逐字相同** |
| 权限 | 授权表 / 撤权记录 | **未动**（回滚只换快照）⇒ 权限**不回退** |
| 业务结果 | 同一快照下查询 | 与回滚目标版本一致（快照逐字相同 ⇒ 结果同） |
| 审计 | `audit_log` 的 `semantic_release` 行 | CREATE / UPDATE / 阻断记录**保留**（**不删**） |
| 投影 | `release_projection_state` | 按 `(release_id, target)` 唯一 ⇒ 重放**不重复** |

## 5. 静态检查

| 检查 | 命令 | 退出码 |
|---|---|---|
| 行尾 / 空白 | `git diff --check` | **0** |
| lint（本包文件） | `cd backend && .venv/bin/python -m ruff check --ignore B008 <本包文件>` | **0**（`All checks passed!`） |

⚠️ **B008 说明**：`ruff` 的 `B008`（`Depends()` 写在参数默认值里）在
**FastAPI 路由里是既有惯例** —— 仓内既有 API 文件（`ontology_governance.py`、
`object_workbench.py` 等）同样触发该规则，且 CI **没有** ruff 门禁
⇒ 本包**不**为了消 B008 而偏离既有写法；其余规则（F401 / F811 / B905 等）
本包**全部清零**。

⚠️ `alembic check`：**本包的两张新表零漂移**（`knowledge_draft_change` /
`release_projection_state` 只剩「sequence 归属」的 INFO 行，不是漂移项）。
仓内**既有**漂移（`procurement_chase_*` 的注释与可空性、
`entity_mapping` / `feature_definition` 的外键、`procurement_object_reconciliation_journal`
缺 ORM 模型）**与本包无关** ⇒ 本包**不越界修**，登记在此。

## 6. 测试结果汇总

| 套件 | 命令 | 退出码 | 结果 |
|---|---|---|---|
| 基线（改动前） | §0 | 0 | **60 passed** |
| 本包单元 | §1.1 | 0 | **22 passed** |
| 本包集成 | §1.2 | 0 | **13 passed** |
| 本包 + 受影响既有 | §1.3 | 0（pytest） | **257 passed / 1 failed**（失败 = 并发演练造成的**环境假红**，见 §1.3） |
| 演练后复跑 | §1.4 | 0 | **60 passed**（假红已排除） |
| 迁移演练 | §3 | 0 | 7 步全绿 |
| `git diff --check` | §5 | 0 | 通过 |
| ruff（本包文件） | §5 | 0 | 通过 |

**未跑 / 跳过 / 依赖不齐（单列）**：

| 项 | 原因 | 复跑条件 |
|---|---|---|
| 全量 `unit` / 全量 `integration` 套件 | `Harness/rules/测试规范.md` 禁止把全量套件当门禁（本地会挂死） | CI 分片执行 |
| **生产**环境迁移演练与权限核对 | 本批**不放行生产** | 生产放行批次由发布负责人安排 |
| **真实模型**端到端问答回放 | 属 A 线 INT-03（真实模型 + 40 题批准题库） | A 线交付后引用其同版证据 |
| **PDF/Excel 原件级**定位与撤权样本 | 属 A 线 + 既有批次（批 4a / 5d / 批 2b-iii） | 引用既有证据，本包不重复建设 |
| GRAPH / VECTOR 投影**真实执行**（Neo4j / Milvus 实际写入） | 本包只提供**记账 + 重放入口 + 可注入执行器**；真实刷新仍走既有同步服务 | 接线时由 ONT-07/08/09 或发布负责人指定执行器 |

## 7. 提交后的最终确认（committed state）

```bash
cd backend && .venv/bin/python -m alembic heads            # → 0226 (head)
cd backend && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
     app/tests/unit/test_v15_int02_draft.py \
     app/tests/integration/test_v15_int02_draft.py \
     app/tests/unit/test_v14_ont04_relation_validity.py \
     app/tests/unit/test_v14_p105_relation_fusion.py
```

- **退出码 0**，**73 passed**（98.35s）；`alembic heads` = **`0226 (head)`**（单 head）。
- 工作区 `git status` 干净；`baseline.csv` **未改**；**未 push / 未开 PR / 未合并**。
- 本包 commit：
  | commit | 内容 |
  |---|---|
  | `fdd51c64` | 迁移 0226 + 领域模型 + 关联唯一索引放宽 + 开关 |
  | `2cde39ae` | 草稿隔离 / 成组发布 / 投影重放 / 有效期区间口径 + 接线 |
  | `bf16fe1b` | 单元 22 条 + 集成 13 条 |
  | `4603ef0e` | 归档六件套 + 迁移演练脚本 |

## CI 修复（2026-12-22 · PR #285 unit shard 3 红）

- `draft_change_service.findOpenDraft` 由 `.scalars().all()` 改为 `.first()`（返回 Row，`row[0]` 为 ORM 实体）
  —— 既有单测 `test_governance_extension_acl.py::TestOntologyClassAcl` 的最小 fake session 只实现
  `first()` / `scalar_one_or_none()`，没有 `scalars()`（2 条 AttributeError 由此消除）。
- `knowledge_draft_models.ReleaseProjectionState` 的 `ck_release_projection_state_target` 去掉 `'WORKING_COPY'`
  （与迁移 0226 / DB 实际 CHECK 一致；该值从未被写入任何代码路径）。
- 复跑：`test_governance_extension_acl.py` + `test_orm_check_constraints.py` ⇒ **15 passed**；
  `test_v15_int02_draft.py`（unit + integration）⇒ **35 passed**。

## CI 修复 2（2026-12-22 · PR #285 unit shard 0/1 红）

- `test_feature_flags_two_state.py::test_开关清单与config一致`：新增开关 `ENABLE_KNOWLEDGE_DRAFT`
  未登记两态表 ⇒ 加入 `_ROUTE_GATES`：`("ENABLE_KNOWLEDGE_DRAFT", ("/api/v1/knowledge-drafts",))`。
- `test_ci_conftest_chain.py::test_transitive_closure_files_are_surface_or_hook_free`：
  `document_service.py`（在 conftest 收集前 import 闭包内）顶层 import `draft_change_service`
  把它依赖的 25 个 `semantic_*` 文件拖进闭包 ⇒ 触发 import 期钩子守卫。改为**函数内局部 import**
  （`assertNoOpenRelationDraft` / 两处写入口），闭包回到 168（仅多 `knowledge_draft_models.py`，定义性）。
- 复跑：`test_feature_flags_two_state.py` + `test_ci_conftest_chain.py` +
  `test_v15_int02_draft.py`（unit+integration）⇒ **352 passed**。

## CI 修复 3（2026-12-23 · PR #285 integration shard 3 红）

- `test_business_object_entity_type_fk.py::test_document_relation_dedupe_unique_index_exists` 断言 0164 的旧全键唯一索引
  `uq_doc_rel_document_entity`；0226 已将其**降级**为普通索引 `ix_doc_rel_document_entity`，改由**部分唯一索引**
  `uq_doc_rel_unbounded`（`WHERE valid_from IS NULL AND valid_to IS NULL`）保住存量不变量 ⇒ 更新测试断言为 0226 新不变量。
- 复跑：`test_business_object_entity_type_fk.py` ⇒ **5 passed**。
