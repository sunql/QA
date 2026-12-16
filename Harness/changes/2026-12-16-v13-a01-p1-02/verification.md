# A01 · P1-02 统一知识检索接入 —— 验证记录（verification）

> 分支 `feat/v13-a01-p1-02`（基点 `12699c55`，本次提交 `375798ee`）
> 专用库 `qa_metadata_test_v13a01`（5433，alembic 由测试夹具 `upgrade head` 产生）
> `TEST_NEO4J_URI=bolt://localhost:7688`（测试实例；**7687 = 生产端口，未触碰**）
> Milvus：本轮**未写**（向量召回为替身）
> 业务源（THBI Oracle）：**未连**

## 0. 环境准备（一次性）

```bash
cd .worktrees/v13-a01/backend
uv sync --frozen --extra dev        # exit 0
export TEST_DATABASE_URL=postgresql+asyncpg://qa_user:<密码>@localhost:5433/qa_metadata_test_v13a01
export DATABASE_URL="$TEST_DATABASE_URL"
export TEST_NEO4J_URI=bolt://localhost:7688
```

## 1. 实测命令与结果

| # | 命令 | 结果 | 退出码 |
|---|---|---|---|
| R0（**基线**，改造前） | `.venv/bin/python -m pytest -q -p no:randomly app/tests/unit/test_knowledge_document_search.py app/tests/unit/test_chat_document_context.py app/tests/unit/test_knowledge_unified_service.py` | **46 passed** in 51.49s | 0 |
| R1 | `… pytest -q -p no:randomly app/tests/unit/test_knowledge_budget.py test_knowledge_document_search.py test_knowledge_fusion.py test_knowledge_goldset.py test_knowledge_permission.py test_knowledge_permission_matrix.py test_knowledge_unified_service.py test_knowledge_facade_service.py test_knowledge_procurement_alias.py test_chat_document_context.py test_agent_tools_procurement.py test_agent_tools_procurement_policy.py test_v13_a01_entry_adapter.py test_v13_a01_entry_cases.py test_v13_a01_route_diff.py` | **223 passed** in 115.74s | 0 |
| R2 | `… pytest -q -p no:randomly app/tests/unit/test_chat_service.py test_chat_usage_chart_metering.py test_chat_service_stream.py` | **193 passed** in 104.72s | 0 |
| R3（本包新用例） | `… pytest -q -p no:randomly app/tests/unit/test_v13_a01_entry_adapter.py app/tests/unit/test_v13_a01_entry_cases.py app/tests/unit/test_v13_a01_route_diff.py` | **27 passed** | 0 |
| R4（回退演练） | `… pytest -q -p no:randomly app/tests/unit/test_v13_a01_entry_cases.py` | **9 passed**（含 `test_rollbackDrillKeepsSubjectAndPermissionOutcome`） | 0 |
| R5（三入口对照测量） | `.venv/bin/python -m scripts.v13_a01_route_diff --cases app/tests/fixtures/v13_a01_entry_cases.json --out-dir ../Harness/changes/2026-12-16-v13-a01-p1-02` | 5 用例 × 3 入口 × 2 路径 = **30 行**；产出 `route-diff.csv` / `recall.jsonl` | 0 |
| R6（ruff） | `.venv/bin/python -m ruff check <本包改动文件>` | 本包新增/改动文件 **0 error**；`unified_retrieval.py` 余 3 条**改造前既有**（I001 / F401×2）⇒ 未动（不碰无关行） | 0 |
| R7（知识域 + 本包全量定向回归） | `.venv/bin/python -m pytest -q -p no:randomly app/tests/unit/ -k "knowledge or goldset or fusion or budget or v13_a01"` | **421 passed**, 10200 deselected in 244.66s | 0 |
| R8（**rebase 后**复跑） | `.venv/bin/python -m pytest -q -p no:randomly app/tests/unit/test_v13_a01_entry_adapter.py test_v13_a01_entry_cases.py test_v13_a01_route_diff.py test_knowledge_unified_service.py test_knowledge_budget.py test_knowledge_fusion.py test_chat_document_context.py test_agent_tools_procurement.py test_agent_tools_procurement_policy.py test_chat_service.py` | **302 passed** in 184.79s | 0 |

> ⚠️ 按 `Harness/rules/测试规范.md`：**未跑全量 unit 套件**（本地会挂死）⇒
> 全量裁决留给 CI 分片。

## 2. TDD 证据（RED → GREEN）

### 2.1 RED（新契约在改造前**不存在**）

```bash
git stash push -- <本包改动的 7 个源文件>      # 只回退实现，保留新用例
.venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v13_a01_entry_adapter.py app/tests/unit/test_v13_a01_entry_cases.py
```

```
ImportError: cannot import name 'UNIFIED_STATUS_TIMEOUT' from 'app.services.knowledge.unified_retrieval'
ImportError: cannot import name 'buildDocumentContextResult' from 'app.services.chat_document_context'
2 errors during collection
```

⇒ 改造前**没有**「超时状态」与「实际检索结果」这两个契约 ⇒ RED 成立。
（`git stash pop` 后同命令 ⇒ **27 passed** ⇒ GREEN。）

### 2.2 「第 4 条才相关」的缺陷复现（**真实 PG + 替身召回**）

`test_v13_a01_entry_cases.py::test_legacyEntryMissesFourthRelatedDocument`：

| 路径 | 取数窗口 | 命中 | 结论 |
|---|---|---|---|
| 旧路径（`CHAT_DOC_CONTEXT_UNIFIED` 关） | 3 | **无** | DOC-4 根本没进窗口 ⇒ **C01 的缺陷被复现** |
| 统一路径（开） | 15 | **DOC-4** | 扩召后正确入选 ⇒ **C01 修复** |

（数据准备：`document_catalog` 4 行 + `document_entity_relation` 1 行，落在**真实 PG**；
向量召回是 `RagService.searchDocuments` 的替身 ⇒ 验的是**入口接线与取数窗口**。）

### 2.3 状态四类可区分（A01.04）

| 场景 | 用例 | 结果 |
|---|---|---|
| 超时 | `test_timeoutIsDistinctFromEmpty` | `outcome=TIMEOUT`（≠ `EMPTY`） |
| 零命中 | `test_emptyAndDeniedAreDistinct` | `outcome=EMPTY` |
| 拒绝 | 同上 | `outcome=DENIED`，但**对外话术与零命中相同** |
| 预算耗尽 | `test_budgetExhaustedIsVisible` | `outcome=BUDGET_EXHAUSTED` + `incomplete=True` |
| 扩召无进展 | `test_expansionStopsWhenNoProgress` | `noProgress=True` + 显式不完整；**停止而非无限翻页** |

### 2.4 版本与来源（A01.04）

| 用例 | 结论 |
|---|---|
| `test_sameEvidenceFromTwoRoutesIsMergedKeepingVersionAndSource` | 同版本同片段跨路**合并成一条**（通道集合 `{document, ontology}`），版本与来源**保留** |
| `test_differentVersionsAreNotMerged` | **版本不同 ⇒ 各自保留**（文档片段 `source=LIVE` 与本体语义结果 `releaseVersion` 不互相覆盖） |

## 3. 三入口对照（A01.05，**替身召回**）

产出：`route-diff.csv`（30 行）+ `recall.jsonl`（30 行）。
同身份 `a01-evaluator`、同时点 `2026-12-14`、同语料。

关键行（完整表见两个专项文件）：

| 用例 | 入口 | 旧路径 | 统一路径 |
|---|---|---|---|
| C01-ONLY-4TH | chat | **无命中**（DOC-4 取不到） | **DOC-4**（recall 1.0） |
| C01-ONLY-4TH | api | **无命中** | **DOC-4**（recall 1.0） |
| C01-ONLY-4TH | agent | DOC-1/2/3（**工具无对象收窄** ⇒ 与统一路径一致，无口径漂移） | 同左 |
| C02-OLD-VERSION | 三入口 | DOC-2（**过期版本 DOC-1 两条路径都进不来**） | DOC-2 |
| C03-CROSS-ORG | chat / api | 空 | 空（**对象收窄生效**） |
| C03-CROSS-ORG | **agent** | **DOC-9（B 组织文档）** | **DOC-9** |
| X02-EMPTY-AUTH | chat / api | 空 | 空（**不回落成全给**） |

⚠️ **两条必须读的事实**：

1. **C03 的 agent 行是真实缺口，不是脚本 bug**：Agent 工具**没有对象收窄入参**
   （`policy_compliance_check` / `procurement_policy_search` / `contract_document_search`
   都不接 `entityKeys`）⇒ 文档层也**没有组织维度**（`document_catalog` 无 org 列，
   `KnowledgeScope` 只约束对象**类型**不约束**键**）⇒ **B 组织的供应商文档在
   「未点名对象」时不可分辨**。⇒ 登记为 **L-A01-3 / R2**，归属 **D01（资产授权）/
   D02（业务对象目录授权）**，**本包不改**（改判定属 D 线边界）。
2. **向量召回是替身**（`retrievalMode=stub`）⇒ 本表**只**证明
   「入口接线 + 取数窗口 + 既有过滤闸 + 排序口径」，**不**是真实向量召回质量
   （真实结论等 **B01 有效版本语料**）。

## 4. 覆盖

| 文件 | 覆盖 |
|---|---|
| `app/services/knowledge/entry_adapter.py` | 新增（旁路 / 白名单 / 上限 / 回落 / 四类状态） |
| `app/services/knowledge/unified_retrieval.py` | 改动（TIMEOUT / 扩召无进展 / 冲突 / forSql / 注入点） |
| `app/services/knowledge/budget.py` | 改动（预算 = 扩召窗口上限） |
| `app/services/knowledge/fusion.py` | 改动（稳定键纳入发布号/版本） |
| `app/services/chat_document_context.py` | 改动（适配层 + 实际检索结果） |
| `app/services/chat_usage.py` | 改动（复用实际检索结果） |
| `app/services/agent_tools_procurement.py` | 改动（三路接线） |
| `app/api/v1/procurement_knowledge_documents.py` | 改动（接线；门禁与约束未动） |
| 新增用例 | `test_v13_a01_entry_adapter.py`（13）+ `test_v13_a01_entry_cases.py`（9）+ `test_v13_a01_route_diff.py`（5）= **27 条** |

⚠️ **覆盖率未在本轮给出**：仓内规则要求**执行体不自己跑全量覆盖率**
（`pytest --cov=app` 会挂死）⇒ 覆盖率由 CI 分片给出（门槛 80% 不变）。
本包新增代码**全部**有对应用例（旁路开关/白名单/上限/回落/四类状态/无进展/
版本来源/三入口对照/回退演练）。

## 5. 未在本轮取得的证据（如实登记）

| 项 | 原因 | 复跑命令 / 条件 |
|---|---|---|
| **真实向量**三入口召回对照 | Milvus 为**共享**实例 + 本轮无 B01 的有效版本语料 | B01 发布后：`cd backend && .venv/bin/python -m scripts.v13_a01_route_diff --cases app/tests/fixtures/v13_a01_entry_cases.json --out-dir <dir>`（并把 `RETRIEVAL_MODE` 改成 `vector`） |
| 全量后端回归 / 前端回归 | 本地全量套件会挂死（仓内规则） | CI 分片 |
| 生产放行 | 未获 G1/G2 与发布授权 | 发布负责人 |
| 本体路参与统一编排的对照 | `UNIFIED_RETRIEVAL_ONTOLOGY` 默认关（语义级变更） | 打开该开关后重跑 R5 |
| 真实 Neo4j / 业务源 / 生产 Milvus 联测 | 本轮**不部署生产**、业务源只读、Milvus 共享 | 由 D07 统一联验 |
