# V1.5.2 INT-02 · 验收证据

> 环境：worktree `.worktrees/v152-c1` / 分支 `feat/v152-c1` / 基线 `origin/main = 31f910ee`；
> 代码提交 `010944bd`（本归档提交随 docs commit）。
> `TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_c1`
> （**专用隔离库**；**绝不碰 5433 `qa_metadata`**）；`TEST_NEO4J_URI=bolt://localhost:7688`（测试实例）；
> `MILVUS_TEST_DB_NAME=qa_v152_c1`（隔离逻辑库）；`MILVUS_URI=http://localhost:19530`；
> `WIKI_VECTOR_SYNC_ENABLED=0`；所有 pytest 经 `python3 /tmp/qa_pytest_lock.py` 串行。
> 角色：管理员 `X-User-Id: v152c1-admin / X-User-Roles: admin`；普通用户 `v152c1-plain / user`。
> 开关：`ENABLE_KNOWLEDGE_DRAFT=true`、`ENABLE_SEMANTIC_RELEASE=true`（测试内 monkeypatch；默认关）。
> **未连接任何业务源 / 生产库；未 push / 未开 PR / 未合并 / 未部署。**

## 0. 基线（改动前，HEAD `31f910ee`）

```bash
cd backend && export APP_ENV=test \
  TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_c1" \
  TEST_NEO4J_URI=bolt://localhost:7688 MILVUS_TEST_DB_NAME=qa_v152_c1 \
  MILVUS_URI=http://localhost:19530 WIKI_VECTOR_SYNC_ENABLED=0 \
  && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
       app/tests/integration/test_v15_int02_draft.py app/tests/unit/test_v15_int02_draft.py
```

- **退出码 0**，**35 passed**（28.08s；13 integration + 22 unit）。

Milvus 负例套件（任务书 §5 指定；含 `version_id=0` 缺归属行）：

```bash
cd backend && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_p0_02_v13_real_milvus.py
```

- **退出码 0**，**13 passed**（143.65s）；含
  `test_b0102_legacy_row_without_version_is_not_published`（version_id=0 缺归属行 ⇒ 禁止发布且旧版仍有效；与 B5 共用该门槛）。

PR #308 只读核对：`gh pr view 308 --json number,state,headRefOid,mergeable,title` ⇒
`OPEN`、head `505e7d03183d762f4661e9b6ff17ff870eb3cc75`、`MERGEABLE`
（标题「feat(modeling): 补「发起建模」入口 + 非管理员显式提示」）；**本分支未重做**。

## 1. 迁移 0233 演练（`tools/migration_drill_0233.sh`）

专用演练库 `qa_metadata_test_v152_c1_drill`（与 pytest 库分开；**不共库并跑**）：

```bash
cd backend && DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_c1_drill" \
  bash ../Harness/changes/2026-12-27-v152-int-02/tools/migration_drill_0233.sh
```

- **退出码 0**，步骤实测：

| 步骤 | 实测 |
|---|---|
| 1 单 head | `0233 (head)` |
| 2 降回 0232 播旧形态行（草稿 CLASS/投影 GRAPH）→ 升级 0233 | 存量行 `1\|1` 保持不变；迁移后 `1\|1`；旧行 `release_id IS NULL`=1、`source_digest/object_keys IS NULL`=1（**存量行零改写**） |
| 3 新值可用 | `SEMANTIC_RELATION` 草稿（`REVOKED` + `release_id`）与 `SEMANTIC_RELATION` 投影行（`source_digest` + `object_keys`）均成功写入（`1\|1`） |
| 4 不静默删数据 | 新值行在场执行 `alembic downgrade 0232` ⇒ **退出码 1**，PG 报 `CheckViolationError: check constraint "ck_release_projection_state_target" ... is violated by some row` ⇒ **响亮失败** |
| 5 清理新值行后 | `downgrade 0232` 成功；`source_digest/object_keys` 列数=0、`release_id` 列数=0；再 `upgrade head` ⇒ `0233 (head)` |
| 6 清理演练数据 | `alembic current` ⇒ `0233 (head)` |

`alembic check`（演练库）：输出中 **`knowledge_draft_change` / `release_projection_state` 零漂移项**（其余为仓内既有漂移，不在本包范围）。

## 2. 改动后测试（代码提交 `010944bd`）

### 2.1 既有 INT-02 回归（改动后）

```bash
cd backend && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v15_int02_draft.py app/tests/unit/test_v15_int02_draft.py
```

- **退出码 0**，**39 passed**（13 integration + 26 unit；155.10s；unit 新增 4 条语义关系载荷/快照纯逻辑例）。

### 2.2 新增 V1.5.2 集成用例（12 例）

```bash
cd backend && export V152_C1_EVIDENCE_DIR="$PWD/../Harness/changes/2026-12-27-v152-int-02" \
  && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
       app/tests/integration/test_v152_int02_semantic_draft.py \
       app/tests/integration/test_v152_int02_projection.py
```

- **退出码 0**，**12 passed**（32.46s，最终代码提交 `010944bd` 复跑；语义 7 例 + 投影 5 例；含真实 Neo4j 7688 与真实 Milvus 19530 隔离实例，**未跳过**）。

首次运行（提交前）：11 例中 1 失败（测试用 `dbSession.get` 命中 identity map 旧对象；改为 SQL 查询后重跑 12 passed）；保留记录。

### 2.3 最终合并回归（指定套件 + 受影响消费者 + 守卫）

```bash
cd backend && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v15_int02_draft.py \
  app/tests/integration/test_v152_int02_semantic_draft.py \
  app/tests/integration/test_v152_int02_projection.py \
  app/tests/unit/test_v15_int02_draft.py \
  app/tests/integration/test_p0_02_v13_real_milvus.py \
  app/tests/integration/test_ontology_relation_api.py \
  app/tests/integration/test_v15_ont_07_canvas.py \
  app/tests/integration/test_v15_ont_09_template_preview.py \
  app/tests/integration/test_v15_ont08_modeling.py \
  app/tests/integration/test_governance_write_route_auth.py \
  app/tests/integration/test_semantic_release_api.py \
  app/tests/unit/test_orm_check_constraints.py \
  app/tests/unit/test_feature_flags_two_state.py \
  app/tests/unit/test_ci_conftest_chain.py \
  app/tests/unit/test_v14_ont04_relation_validity.py \
  app/tests/unit/test_v14_p105_relation_fusion.py \
  app/tests/unit/test_object_workbench_service.py \
  app/tests/unit/test_semantic_release_service.py
```

- **结果**：**714 passed**，**退出码 0**（631.89s；16 warnings 均为既有 pytest asyncio 标记/依赖告警；**无 skip / 无失败**）

### 2.4 投影对账证据（`projection.csv`，测试真实生成）

| release_id | target | source_digest（前 12） | object_keys | status | attempts | last_error |
|---|---|---|---|---|---|---|
| 2 | DOCUMENT_RELATION | `4f53cda18c2b` | （无变更） | OK | 0 | 空 |
| 2 | GRAPH | `1d8f032cf27a` | `class:V152PurchaseOrder\|class:V152Supplier` | OK | 5 | 空 |
| 2 | SEMANTIC_RELATION | `4f53cda18c2b` | （无变更） | OK | 0 | 空 |
| 2 | VECTOR | `1d8f032cf27a` | `class:V152PurchaseOrder\|class:V152Supplier` | OK | 2 | 空 |

（完整列见 `projection.csv`；语义关系对象键 `semantic_relation:V152PurchaseOrder->V152Supplier:SUPPLIES` 由 `test_语义关系创建草稿到发布全链路` 断言。）

### 2.5 执行前 / 拒绝时 / 恢复后可核查记录

| 阶段 | 场景 | 断言/实测 |
|---|---|---|
| 执行前 | 草稿打开 / 审批前 | 生效 `ontology_relation` 计数 0；ACTIVE 快照 `propertyAlias == 承诺交期`；三入口草稿不改变现状 |
| 拒绝时 | 语义关系无效/重复/自环/类型错/陈旧/无权 | 422 `UNKNOWN_CLASS` / `SELF_RELATION` / `INVALID_RELATION_TYPE` / `INVALID_PAYLOAD`；409 `DUPLICATE_CODE` / `DRAFT_BASE_STALE` / `DRAFT_REVOKED` / `DRAFT_ALREADY_PUBLISHED`；403 非管理员 |
| 拒绝时 | 投影断开 / 部分失败 | 断开 GRAPH ⇒ `PENDING` + lastError 含「不可用」（非 OK）；GRAPH 部分失败 ⇒ `FAILED` + `GRAPH 投影部分失败`；未知目标 422 |
| 恢复后 | 补偿重放 | GRAPH/VECTOR 重放 `OK`；同 `(release,target)` 仅 1 行；语义关系 / 文档关联删除重放幂等不重复 |
| 恢复后 | 回退上一版 | 历史 4 行保留、ACTIVE 唯一、撤权文档 `ai_context_enabled` 仍 false、投影重放 OK、关闭开关写面 404 |

## 3. 逐条验收（C01–C09）

| 编号 | 结论 | 证据（测试节点 / 文件） |
|---|---|---|
| INT-02.C01 | ✅ 通过 | `test_v15_int02_draft.py::test_草稿不影响生效属性与生效快照` / `test_旧写入口不能绕行未发布草稿` / `test_没有草稿时旧写入口行为不变`；`test_v152_int02_semantic_draft.py::test_语义关系旧写入口不能绕行草稿`（create/delete 均 409） |
| INT-02.C02 | ⚠️ **待签认**（不改数据、不记通过） | `boundary-decision.md`（边界样本/历史影响/建议）；`test_v15_int02_draft.py::test_关联有效期按查询时点判定` / `test_关联区间重叠被拒绝`；单测边界/重叠 8 条；文档侧 `test_knowledge_document_search.py::test_filterByEffectiveDateKeepsUnknown` |
| INT-02.C03 | ✅ 通过 | `test_v15_int02_draft.py::test_审批后改载荷则旧批准失效` / `test_未审批的草稿不能发布`；影响面未知不激活复用 ONT-03 既有证据 |
| INT-02.C04 | ✅ 通过 | `test_v15_int02_draft.py::test_两个并发发布只有一个成功`；`test_v152_int02_projection.py::test_投影执行器接线断开恢复与对账` / `test_真实图投影执行器可重放幂等`（真实 Neo4j） / `test_真实向量投影执行器可重放幂等`（真实 Milvus）；`projection.csv` |
| INT-02.C05 | ⚠️ **待联** | 属既有批次（批 4a/5d/2b-iii）+ A 线：`test_document_relation_extraction.py::test_reject_marks_terminal_and_blocks_rereview`；`test_delete_document_relations.py::test_delete_document_clears_entity_relation_rows`；本包未重复建设 PDF 页区/Excel 单元格，保留待联 |
| INT-02.C06 | ⚠️ **部分** | 0233 迁移演练通过（§1，存量零改写/升级/downgrade 响亮失败）；J04 样本引用 A 线 `Harness/changes/2026-12-22-v15-int03/artifacts/j04-sample.json`（**不代签**）；B5 `version_id=0` 缺归属行负例（`test_p0_02_v13_real_milvus.py::test_b0102_legacy_row_without_version_is_not_published`）实跑通过 |
| INT-02.C07 | ✅ 通过 | `test_v152_int02_semantic_draft.py::test_语义关系端点与权限拒绝样例`（403/422/409）；`test_v15_int02_draft.py::test_非管理员不能建草稿` / `test_未知投影目标被拒绝`；断开执行器 `PENDING` 不报成功 |
| INT-02.C08 | ✅ 通过 | `test_v152_int02_projection.py::test_回退保留历史与撤权事实并重放投影`（4 历史行/ACTIVE 唯一/撤权事实保留/开关关闭写面 404/重放 OK）；`test_v152_int02_semantic_draft.py::test_批次撤销保留其他草稿且不删历史`（REVOKED 幂等、已发布 409、其他草稿保留） |
| INT-02.C09 | ⚠️ **待签认**（不改数据、不记通过） | 同 C02；`boundary-decision.md`（文档只有 `effective_date` 起点左闭、无结束列）；草稿不改变生效摘要由 C01 结构保证 + `test_三入口同一草稿组经同一审批发布` 断言 |

## 4. 静态检查

- 代码提交：`010944bd`；`alembic heads` = `0233 (head)` 单 head。
- `ruff check --ignore B008`（本包新增/改动文件，不含 `ontology_service.py` 既有 5 条历史 lint）：**All checks passed!**
  - ⚠️ `ontology_service.py` 已有 5 条历史告警（UP035/SIM118/UP017/F841/SIM102，非本包引入、未越界修）。
  - `B008` 为 FastAPI `Depends()` 既有惯例（仓内 `api/` 同样触发）。
- `git diff --check`：通过。
- `alembic check`（演练库）：本包两表零漂移（其余为既有漂移）。
- 合同 JSON 与常量一致性自检：`CONTRACT_MATCH_OK`（draftTypes/targets/statuses 与代码一致）。

## 5. 未跑 / 跳过（单列）

| 项 | 原因 | 复跑条件 |
|---|---|---|
| 全量 `unit` / 全量 `integration` | `Harness/rules/测试规范.md` 禁止本地全量当门禁 | CI 分片执行 |
| 生产迁移 / 生产权限演练 | 本批不放行生产 | 发布负责人安排独立恢复库 |
| 真实模型召回质量 / J04 原件级撤权 | 属 A 线 + 既有批次 | 上游交付后引用同版证据 |
| 图 / 向量真实执行器 | 本环境隔离实例可用，**未跳过**；依赖不可达时按既有约定 `skip` 并登记待验 | 起隔离实例后复跑 `tools/run_v152_int02_checks.sh` |
