# ONT-04 关系有效期 · Verification（可复算的实测记录）

## 1. 环境（全部隔离）

| 项 | 值 |
|---|---|
| 真实 PG（专用库） | `postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v14relvalid`（**禁用 5433**） |
| Neo4j | `bolt://localhost:7688`（**禁用 7687**） |
| Milvus | 逻辑库 `qa_v14relvalid`；本包**不需要**真实 Milvus ⇒ 指向**死端口** `http://127.0.0.1:19531`（未连接、未 drop `default`） |
| 后端测试串行 | `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly …` |
| 生产 | **未部署、未放行流量、未 push / 未开 PR / 未合并**；生产 THBI 与真实语料未验 |

## 2. 迁移实测（最终迁移号 **`0225`** / `down_revision="0224"`）

### 2.1 ⚠️ 编排顺序（本分支基线**没有 0224** ⇒ 本地断链）

```
$ DATABASE_URL=…qa_metadata_test_v14relvalid .venv/bin/python -m alembic heads
KeyError: '0224'          # ← 0224 归缺口线 2 / PR #272，尚未合入 main

$ … .venv/bin/python -c "from app.infrastructure import schema_drift as d;
     revs, g = d._parseRevisionFiles(d._ALEMBIC_VERSIONS_DIR); d._findHead(g)"
RuntimeError: Alembic 迁移链存在多 head 或无 head（heads=['0223', '0225']）。
```

⇒ 这是**迁移号编排顺序**问题（**不是缺陷**）：`0225` 的父节点 `0224` 属于 **#272**。
⇒ **不要**为本地能跑而伪造 0224。
⇒ **复跑条件**：**#272 先合入 main** ⇒ 本分支 rebase ⇒ 再跑全套（届时
`alembic heads` = **`0225 (head)`** 单 head）。

⚠️ **对本地测试的连带影响（必须知道）**：`_pg_support._ensureSchema()` 在每个
pytest 进程首次用库时都会跑 `alembic upgrade head` ⇒ 在 #272 合入前，
**本分支上任何依赖真实 PG 的套件都会在 schema 准备阶段直接失败**
（不是用例红，是 fixture 报错）⇒ **本分支在 #272 合入前无法本地跑 DB 套件**。
⇒ 本包的 DB 套件结论因此取自**「#272 迁移 + #272 ORM 在场」的模拟合并态**
（§2.3 / §3）；纯逻辑单测（`test_v14_ont04_relation_validity.py`）不受影响。

### 2.2 静态校验（**不依赖 alembic 链完整性** ⇒ 本分支可自证）

| 检查项 | 结果 |
|---|---|
| 迁移 AST 字面量：`revision == "0225"` / `down_revision == "0224"` | ✅ |
| 迁移语法可编译（`py_compile`） | ✅ |
| ORM ↔ 迁移：表名 `document_entity_relation` 一致 | ✅ |
| ORM ↔ 迁移：`valid_from` / `valid_to` 存在、`nullable=True`、`DateTime(timezone=True)` | ✅ |
| ORM ↔ 迁移：CHECK `ck_doc_rel_valid_range` **名字与表达式逐字一致** | ✅ |
| 迁移 up/down 成对：`add_column` ↔ `drop_column`；`create_check_constraint` ↔ `drop_constraint` | ✅ |
| 迁移链静态形状（仓内权威 `_parseRevisionFiles` / `_findHead`）：**唯一 head == 0225**（需 #272 迁移在场） | ✅（#272 在场）/ ❌（不在场 ⇒ 断链，见 §2.1） |
| `revision` 无重号（223 个） | ✅ |
| ruff（本包 7 文件） | ✅ All checks passed |

### 2.3 **条件实测**：#272 的**真实**迁移文件在场时（未提交、事后删除）

> 取 `origin/fix/v14-gapfix2`（#272，SHA `3c3193da`）的
> `backend/alembic/versions/0224_term_dictionary_review.py`
> （`revision="0224"` / `down_revision="0223"`）**临时放入**本 worktree
> （**未 commit，测完已删除**；`git status` 已确认工作区干净）
> ⇒ 模拟「#272 先合入 main」的状态。

```
$ … alembic heads
0225 (head)                       # 单 head ✔（链：0225 → 0224 → 0223 → 0222 → 0221）

$ … alembic upgrade head          # 空库全量
INFO  Running upgrade 0223 -> 0224, 0224：术语字典候选 / 待审状态机…（#272）
INFO  Running upgrade 0224 -> 0225, 0225：V1.4 ONT-04 · 关联有效期窗口…

$ … alembic downgrade 0224       # 可逆 ✔
INFO  Running downgrade 0225 -> 0224, 0225：…
$ … alembic upgrade head          # 再升级 ✔
INFO  Running upgrade 0224 -> 0225, 0225：…
$ … alembic current
0225 (head)
```

库上形状（`\d document_entity_relation`）：

```
 valid_from    | timestamp with time zone |  | 可空
 valid_to      | timestamp with time zone |  | 可空
Check constraints:
    "ck_doc_rel_entity_key_nonempty" CHECK (length(entity_key::text) > 0)
    "ck_doc_rel_valid_range" CHECK (valid_to IS NULL OR valid_from IS NULL OR valid_to > valid_from)
```

⇒ **两列可空**（存量行零改写）· **CHECK 就位** · **downgrade 可逆**。

### 2.4 ⚠️ 与「改号前的等价迁移」的证据对应关系（如实标注）

| 证据 | 采集时的迁移身份 | 与最终身份的关系 |
|---|---|---|
| 首轮 `upgrade → downgrade → upgrade` 实跑（150 例 / 190 例全绿的那两轮） | `0224_relation_validity_window.py`（`revision="0224"` / `down_revision="0223"`） | **DDL 体逐字节相同**（只改了两个字面量 + docstring）⇒ 结论等价 |
| 本轮 `upgrade → downgrade 0224 → upgrade` 实跑 | **`0225_relation_validity_window.py`**（`revision="0225"` / `down_revision="0224"`） | **最终身份**，在 #272 迁移在场的条件下实测 |

⇒ 改号**只改编号**，不改任何 DDL / 读侧逻辑 / 测试断言。

### 2.5 与 #272 的合并面（已实测）

| 文件 | 我改的区块 | #272 改的区块 | 实测 |
|---|---|---|---|
| `backend/app/domain/models.py` | `DocumentEntityRelation`（两列 + CHECK） | `TermDictionary`（状态 / 版本 / 生效窗口） | ✅ `git apply --3way` **干净合并**（无冲突标记） |
| `backend/app/tests/integration/_v14_ont04_support.py` | `seedRelation(validFrom/validTo)` + `FIXED_NOW` | `ORDER_COLUMNS` 加 `UNIT` 列 | ⚠️ **同文件不同区块** ⇒ rebase 时大概率自动合并，仍需人工确认 |

## 3. 测试摘要（受影响既有套件回归 + 本包新增用例）

**总命令**（一条，见下）：

```
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_ont04_relation_validity.py \        # ← 本包新增（13 例）
  app/tests/unit/test_v14_ont04_query_contract.py \
  app/tests/unit/test_v14_p105_relation_fusion.py \
  app/tests/unit/test_v14_p105_relation_impact.py \
  app/tests/unit/test_v14_p105_relation_keys.py \
  app/tests/unit/test_v14_p105_security.py \
  app/tests/unit/test_orm_check_constraints.py \
  app/tests/unit/test_orm_schema_ssot.py \
  app/tests/integration/test_v14_ont04_knowledge_evidence.py \ # ← 本包加 1 例（10 例）
  app/tests/integration/test_v14_ont04_instances.py \
  app/tests/integration/test_check_schema_drift.py \
  app/tests/integration/test_delete_document_relations.py \
  app/tests/integration/test_doc_relation_candidate_table.py \
  app/tests/integration/test_document_relation_extraction.py \
  app/tests/integration/test_ontology_relation_api.py \
  app/tests/integration/test_v14_p105_graph_reconcile.py
```

**结果**：`190 passed, 9 warnings in 142.81s`，**退出码 0**
（**最终改号 `0225` 之后、在「#272 迁移 + #272 ORM 代码在场」的模拟合并态下重跑**；
改号前（`0224`/`0223` 编号）同集合亦为 `190 passed` / 退出码 0）。

⚠️ **一次「假红」的取证与结论**（重要，别误判为回归）：某次**只跑两个文件**的
定向复跑出现 `4 failed`（`test_v14_ont04_knowledge_evidence.py` 的 C11 / C12 等）
⇒ 排查发现**同机另一个包**（P1-10 delegation）的 pytest 进程**正在并发跑同一套
测试库**（`qa_pytest_lock.py` 只在本机同一条锁上生效，跨会话仍会撞库）⇒
两边的 `TRUNCATE` 互踩 ⇒ **并发假红**（仓内已登记的既有坑：
「本地测试库单库不可并发跑 pytest ⇒ 假红先查并发」）。
⇒ 确认无并发后重跑：`23 passed` / 退出码 0；整套重跑：`190 passed` / 退出码 0。
⇒ **本包代码与该假红无关**。

⚠️ **另一次「3 failed」的取证**（改号后、**只放 #272 的迁移文件、未放 #272 的
ORM 代码**时）：`test_orm_check_constraints`（2 例）与
`test_check_schema_drift::test_healthy_db_has_no_column_or_index_drift` 红
⇒ 原因是**库里有 #272 的 DDL（`term_dictionary` 新列 / 新唯一键），而本 worktree
还没有 #272 的 ORM 声明** ⇒ ORM↔DB 守卫必然红。
⇒ 把 **#272 的 `models.py` 改动临时 3-way 合并进来**（`git apply --3way`）后重跑
⇒ **190 passed / 退出码 0** ⇒ 证明这是**模拟态的产物**，与本包无关。

分批实跑（同一套件，逐批退出码均为 0）：

| 批次 | 套件 | 结果 |
|---|---|---|
| A | `test_v14_ont04_relation_validity.py`（本包新增） | **13 passed**，退出码 0 |
| B | `test_v14_p105_relation_{fusion,impact,keys,security}` + `test_v14_ont04_query_contract.py` + A | **78 passed**，退出码 0 |
| C | `test_v14_ont04_knowledge_evidence.py` | **10 passed**（既有 9 + 本包 1），退出码 0 |
| D | `test_v14_ont04_instances.py` + `test_orm_check_constraints.py` + `test_orm_schema_ssot.py` | **20 passed**，退出码 0 |
| E | `test_check_schema_drift.py` | **38 passed**，退出码 0 |
| F | `test_delete_document_relations.py` / `test_doc_relation_candidate_table.py` / `test_document_relation_extraction.py` / `test_ontology_relation_api.py` / `test_v14_p105_graph_reconcile.py` | **44 passed**，退出码 0 |

**ONT-04 既有验收不回归**：
- `test_v14_ont04_knowledge_evidence.py` 的既有 9 例（含
  `test_t05_knowledge_separates_formal_candidates_and_basis_states`
  —— 逐条断言 `VERIFIED` / `EXPIRED` / `NOT_YET_EFFECTIVE` / `MISSING_BASIS` /
  `CONFLICT` 与「候选不进正式列表」）**未改动一字**，仍全绿；
- `test_v14_ont04_instances.py`（9 例）全绿；
- `test_v14_ont04_query_contract.py`（16 例）全绿。

## 4. 本包新增用例的断言要点

`app/tests/unit/test_v14_ont04_relation_validity.py`（13 例，纯函数，无 IO）：

- 无期限（两列皆空）⇒ `EFFECTIVE` + `isBounded=False`；
- 已过期 ⇒ `EXPIRED` + 原因含「过期」；
- 尚未生效 ⇒ `NOT_YET_EFFECTIVE` + 原因含「尚未生效」；
- 有效期内 ⇒ `EFFECTIVE`；
- **右闭边界**：`valid_to == now` 仍有效（口径钉死点）；
- 左闭边界：`valid_from == now` 即生效；
- naive 时刻按 UTC 处理（不抛 `TypeError`）；
- 过期 / 尚未生效**不混同**（状态与原因均不同）。

`app/tests/integration/test_v14_ont04_knowledge_evidence.py::test_t05_relation_validity_window_drives_basis_status`
（真实 PG + 完整 API 链路 + 真实时钟）：

- `DOC-VALID`（两列皆空）⇒ `VERIFIED`（**回落**路径 ⇒ 存量行行为不变）；
- `DOC-REL-EXPIRED`（**文档 ACTIVE + 有发布版本**，窗口已过）⇒ `EXPIRED`
  ⇒ **证明是关联窗口在裁决**，不是文档状态；
- `DOC-REL-FUTURE` ⇒ `NOT_YET_EFFECTIVE`；
- `DOC-REL-WINDOW`（窗口覆盖判定时刻）⇒ `VERIFIED`；
- `DOC-CANDIDATE`（PENDING 候选）⇒ 不在 `formal`，出现在 `candidates`；
- 关系级 `EXPIRED` 与文档级 `EXPIRED`（`DOC-DOC-EXPIRED`）**原因文案不同** ⇒ 不混同。

## 5. 静态检查

| 检查 | 结果 |
|---|---|
| `ruff check`（本包 5 个源文件 + 2 个测试文件） | **All checks passed!** |
| `ruff check app/domain/models.py` | 11 条**既有**告警（基线同数，未新增；未顺手改无关代码） |
| `git diff --check` | 无输出（无空白错误） |
| 迁移静态校验（§2.2） | 全部 ✅（链形状项需 #272 迁移在场） |

## 6. 未验 / 未知（如实写 unknown，不写 0）

| 项 | 状态 |
|---|---|
| 生产库迁移与回滚 | **未执行**（未部署生产） |
| 生产 THBI 绑定 / 真实业务语料下的依据状态 | **unknown**（不可得） |
| ⚠️ **#272 合入后的最终复跑** | **待办**：#272 合入 main → 本分支 rebase → 跑全套（`alembic heads` 应为 `0225 (head)` 单 head）。**本分支在 #272 合入前，本地 alembic 链是断的**（编排顺序，非缺陷） |
| `0225` 之后的迁移号 | **unknown** ⇒ 后续线须从 **0226** 起顺延，且需 rebase 到本包之后 |
| 写入口何时填有效期窗口 | **unknown**（待 D02/D03 定义） |
| G1 / G2 / G3 签署 | **未签署**（本包不代签） |

---

## 补记（2026-12-21 · #272 合入后复跑，链已完整）

- **前置解除**：#272（缺口线 2，迁移 **0224**）已合入 main ⇒ 本分支 rebase 后迁移链完整：
  **0225（本包）→ 0224（#272）→ 0223（#271 接线线）→ 0222（P1-08）→ 0221（ONT-05）**；
  `alembic heads` 实测 = **0225 (head)**（单 head），含 `test_shipped_chain_has_single_head` 守卫在内。
- **复跑**（`TEST_DATABASE_URL=…qa_metadata_test_v14relvalid` @5434 / Neo4j 7688 / Milvus 死端口，pytest 带锁串行）：
  本包新增 unit `test_v14_ont04_relation_validity.py` + ONT-04 三套件 + ORM/CHECK/schema 漂移三守卫 + 两态表守卫
  ⇒ **121 passed**（90.20s，exit 0）；两个 warning 为 `test_check_schema_drift.py` 的既有 SyntaxWarning。
- 此前列在 §2.1 的「#272 合入前本分支无法本地跑 DB 套件（`_ensureSchema()` 在 fixture 阶段即失败）」**已解除**；
  此前用「临时放入 #272 真实迁移 + `git apply --3way` 合并 #272 `models.py`」做的条件实测，现由**真实合入后的 rebase** 取代（证据更强、无需模拟）。
- **新增 integration 文件数：0**（集成用例加在既有 `test_v14_ont04_knowledge_evidence.py`）⇒ **无需重算 CI 基线**；新增 1 个 unit 文件按路径哈希分片，同样不触发重算。
