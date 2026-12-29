# C03 · 验证（verification）

> 只登记**真实执行**的命令 / 退出码 / 结果。全部 pytest 经
> `python3 ~/.qa-tools/qa_pytest_lock.py` 串行；隔离库
> `localhost:5434/qa_metadata_test_c03`（新建、head `0234`），未触碰 `5433`/生产。
> 环境变量仅注入 `TEST_DATABASE_URL`/`DATABASE_URL`/`TEST_NEO4J_URI`/
> `MILVUS_TEST_DB_NAME`（**不**载入 D01 的 `AUTH_MODE=real` 等运行态变量 ——
> 首次误载入导致 X-User-Id 测试身份失效，见 §5 注记）。

## 1. 环境与基线

| 项 | 值 |
|---|---|
| HEAD / 分支 | `d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a` / `feat/c03-citation-anchors`（worktree `.worktrees/c03`） |
| 迁移头 | `0234 (head)`（本包零迁移） |
| 测试库 | `postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_c03`（`CREATE DATABASE` + `alembic upgrade head`） |
| Neo4j（测试） | `bolt://localhost:7688` |
| Milvus 逻辑库 | `MILVUS_TEST_DB_NAME=qa_c03_test`（未用共享/生产库） |
| 真实模型端点 | `http://127.0.0.1:8888/v1` → **401**（无凭据）；D01 隔离库 `llm_config` = 0 行 |
| 输入文件哈希（未改动） | `golden.json` `58ce7af5…`（= R17）；`cases.jsonl` `0e4dcf1c…`；`roster.jsonl` `287282b8…`；`plans.jsonl` `f49d308d…`；R17 `anchors.csv` `f82f8eb3…` |

## 2. 锚点映射 / R17 anchors 复核（只读工具，真实回读语料）

```bash
cd .worktrees/c03
PYTHONPATH=backend backend/.venv/bin/python \
  Harness/changes/2026-12-29-v10-c03-citation-anchors/tools/verify_anchors.py \
  --out-dir Harness/changes/2026-12-29-v10-c03-citation-anchors/deliverables
```

| 命令 | 退出码 | 结果 |
|---|---:|---|
| `verify_anchors.py` | 0 | `goldenCases=85`（81 正例全部 `verified=True`，4 负例 `negative_no_document_expected`）；`goldenDocuments=55`（29 L1 / 15 L2 / 11 L3；55 篇均有可定位锚点目标，`documentVersion=corpus-snapshot-v1` + 内容 SHA-256；`versionBasis` 注明无 DB 版本行、生产以 `document_version` 为准）；`r17: total=8, verified_anchor_truth_pending=2, blocked_anchor_unverifiable=6, status_matches_r17=true, goldenContainsClauseAnchor=false` |

锚点目标口径实测样例（`case-anchor-map.csv`）：

- 页级：`c-001 → DOC-EVAL-001#p1`（PDF 第 1 页，定位串 `0.3%` 命中）；
- 段落：`x-001 → DOC-EVAL-029#para4;DOC-EVAL-029#para5`（DOCX）；
- 单元格：`s-001 → DOC-EVAL-046#cell=报价明细!A3:E3;DOC-EVAL-046#para3`（XLSX 行块 + 适配器真实单元格坐标）；
- 负例：`n-001..004` 无期望文档（`negative_no_document_expected`）。

R17 `anchors.csv` 逐行复核（`r17-anchors-recheck.csv`）：

| 题 | 锚点 | 复核结果 |
|---|---|---|
| FUSION-013/014 | `DOC-EVAL-001#p1` | `verified_anchor_truth_pending`：金标 c-001/c-002 页 1 + 定位串命中；L1 ∈ 默认 `L0/L1`；`DOC-EVAL-001` 已播种（`contract_fixture`） |
| FUSION-015～020 | `DOC-EVAL-002#clause-3/5/7/9/11` | `blocked_anchor_unverifiable`：`#clause-N` 不在 golden；`contract_002.pdf` 仅 1 页七条；015/017/019/020 事实缺失、016/018 错条款；L2 ∉ 默认 `L0/L1`；`DOC-EVAL-002` 未播种目录；**不补造页码** |

## 3. 引用定位 / 版本 / 负例 专项（本包改动）

```bash
# 通用环境（不载入 D01 运行态 AUTH_MODE 等）：仅注入隔离测试库/Neo4j/Milvus
export TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_c03'
export DATABASE_URL="$TEST_DATABASE_URL"
export TEST_NEO4J_URI='bolt://localhost:7688'
export MILVUS_TEST_DB_NAME='qa_c03_test'
python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly <files...>
```

| 套件 | 文件 | 退出码 | 结果 |
|---|---|---:|---|
| 单测（新增 5 + 关联回归） | `test_knowledge_document_search.py`（15）`test_knowledge_facade_contract.py` `test_v15_ont08_modeling.py` `test_p103_v13_a03_locator.py` `test_chat_document_context.py` `test_v14_p105_relation_fusion.py` | 0 | **99 passed**, 2 warnings in 74.27s |
| 引用/版本集成（含新增契约用例 2 例） | `test_citation_version_anchor.py` `test_citation_version_anchor_source.py` `test_c03_citation_anchor_contract.py` `test_p103_v13_a03_citation_target.py` | 0 | **35 passed**, 1 warning in 29.15s |
| 融合/建模集成（含新增负例 3 例） | `test_v15_int03_fusion.py` `test_v152_ont08_modeling.py` `test_v152_ont08_recovery.py` | 0（修复后重跑） | **37 passed, 1 skipped**（skip=真实模型档未配 `V15_INT03_MODEL_*`，既有预期）, 1 warning in 32.30s |

新增/更新用例与实测点：

| 用例 | 实测点 | 结果 |
|---|---|---|
| `test_knowledge_document_search.py::test_buildDocumentEvidenceBackfillsPageAnchorAndVersion` | `ref=DOC-9#p3`；`sourceRef` page=3/chunkId/versionId=12/parseRunId=34/blockIds=(b-1,b-2) | PASS |
| `::test_buildDocumentEvidenceSentinelsStayUnknown` | 页 `-1`/版本 `0`/空 block_ids ⇒ `ref=DOC-2`、`versionId=None`/`blockIds=()`（不猜） | PASS |
| `::test_filterDropsEmptyTextHits` | 显式空/空白 `chunk_text` 剔除；缺键极简替身保留（不误杀） | PASS |
| `::test_buildDocumentEvidenceEmptyTextHasNoSnippet` | 空白正文 ⇒ `snippet=None`（不伪造） | PASS |
| `::test_evidenceSourceRefVersionFieldsSerializeCamelCase` | `versionId/parseRunId/blockIds` camelCase 序列化；缺省 `None` 兼容 | PASS |
| `test_c03_citation_anchor_contract.py::test_evidencePinsPageAndVersion_thenVersionChangeDoesNotDrift` | 真实 PG：v1 命中 ⇒ `ref=DOC#p3` + 版本/块；`resolveLocatorForBlocks` 返回 PDF page=3/locator；换版 v2 命中 ⇒ 文档级 ref（无页不猜）+ Excel 单元格 locator（`送货表!A1:D3`）；旧证据仍指 v1 第 3 页（换版不漂移） | PASS |
| `::test_expiredDocumentYieldsNoEvidence` | 目录 `EXPIRED` ⇒ 检索证据为空（零泄漏） | PASS |
| `test_v15_int03_fusion.py::test_productionCitationRefIsPageLevel` | 合同题生产证据引用 `DOC-EVAL-001#p1` + `sourceRef.page=1`（O-5 闭环） | PASS |
| `::test_productionCitationRefFallsBackToDocumentLevelWithoutPage` | 命中无页码 ⇒ 文档级 `DOC-EVAL-001`（不猜页） | PASS |
| `test_v152_ont08_modeling.py::test_scope_version_bump_uses_published_version_and_changes_scope_key` | 选 `published_version_id` 版本；换版 ⇒ `scope_key` 变化 | PASS |
| `::test_scope_excludes_parse_failed_and_empty_text_documents` | 最新解析 FAILED/PENDING、READY 但仅空白/无块、最新 FAILED 覆盖旧 READY ⇒ 排除；仅 READY+非空文本保留 | PASS |
| `::test_deleted_document_candidate_is_hidden_through_api` | 删除目录行 ⇒ 候选列表空 / 详情 404 / 不可处置 | PASS |

> 首轮融合/建模集成曾暴露**本包实现缺陷**：`_usableVersionIds` 在「全无解析记录」
> 时提前 `return set()` ⇒ 存量无解析记录文档被误排除（2 既有用例 + 1 新用例红；
> 首轮 `3 failed, 34 passed, 1 skipped`）。已修（无解析记录放行），重跑
> `37 passed, 1 skipped`（EXIT=0）；此为回归测试有效性的实证，非降断言/删测。

RED 证据（临时 `git stash` 4 个源码文件回基线，跑本包新增用例，跑完 `stash pop` 恢复）：

| 命令 | 退出码 | 结果 |
|---|---:|---|
| 基线源码 + `-k "Backfills or Sentinels or EmptyText or Serialize or filterDropsEmptyTextHits or test_evidencePinsPageAndVersion or test_scope_excludes_parse_failed"` | 1 | **7 failed, 25 deselected**（5 单测 + 契约集成 + 建模解析失败负例）in 5.33s；日志 `artifacts/pytest-red-baseline.log`。恢复后 `git diff --stat` 与本包改动一致 |

## 4. 回归范围（已有机制）

| 范围 | 文件 | 结果 |
|---|---|---|
| 引用锚点 v2 / v1 零破坏 / 哨兵 | `test_citation_version_anchor.py` | 通过（含于 35 passed） |
| 按版本取原件 `/source?versionId=` / 跨文档 404 / L3 403 | `test_citation_version_anchor_source.py` | 通过（含于 35 passed） |
| 回查目标 / 换版不漂移 / 导出撤权 | `test_p103_v13_a03_citation_target.py` | 通过（含于 35 passed） |
| 知识证据 / Facade 契约 / 定位符 / Chat 文档上下文 / p105 关系融合 | 见 §3 单测行 | 99 passed |
| 融合 40 题样本与合同事实 / 撤权 / 建模撤权&恢复 | `test_v15_int03_fusion.py` `test_v152_ont08_modeling.py` `test_v152_ont08_recovery.py` | **37 passed, 1 skipped**（EXIT=0；skip=真实模型档未配，既有预期） |

## 5. 静态检查 / 其他

| 命令 | 退出码 | 结果 |
|---|---:|---|
| `git diff --check` | 0 | 无行尾空白/CRLF |
| `verify_anchors.py` 二次运行对比（`diff -rq`） | 0 | 两个输出目录字节一致（确定性复算） |
| `ruff check` 改动文件（不含既有 UP037 行） | 0 | 本包新增/修改行无 lint；`knowledge_schemas.py:294` 有 1 条**既有** UP037（`tuple["KnowledgeEntityHintRead", ...]`，非本包行，未改以免扩大 diff） |
| `ruff check Harness/.../tools/verify_anchors.py` | 0 | All checks passed |
| `py_compile` 改动文件 | 0 | OK |

注记（环境）：首次以 `source /tmp/qa_d01/d01.env` 运行 pytest 时带入
`AUTH_MODE=real`/`AUTH_STUB_ENABLED=0` ⇒ X-User-Id 测试身份失效（12 failed），
**非代码缺陷**；改为仅注入测试库/Neo4j/Milvus 变量后重跑（见 §3–§4）。

注记（代码评审）：`code-reviewer` 审查结果 0 CRITICAL / 1 HIGH / 1 MEDIUM / 1 LOW，
HIGH/MEDIUM 已修：
- HIGH：`filterDocumentHits` 空文本剔除会误杀缺 `chunk_text` 键的极简替身
  （`test_v14_p105_relation_fusion.py:463`）⇒ 改为仅对**显式空文本**判定；
- MEDIUM：PG `trim(text)` 只裁 ASCII 空格 ⇒ 改 `btrim(text, " \t\n\r　")`
  覆盖换行/制表/全角空格，并在负例夹具加入 `"\n\t　"` 块；
- LOW（CI 基线）：测试节点变化 = unit +5、integration +6（新文件 +2、ont08 +3、
  fusion 净 +1 且 1 个用例改名）；已注记交 B03/P0-06 重算基线，本包不改 CI 文件。

测试节点变化（交 B03/P0-06 重算 CI 基线）：

| 文件 | 基线节点 | 本包节点 | 变化 |
|---|---:|---:|---|
| `app/tests/unit/test_knowledge_document_search.py` | 10 | 15 | +5 |
| `app/tests/integration/test_v152_ont08_modeling.py` | 12 | 15 | +3 |
| `app/tests/integration/test_v15_int03_fusion.py` | 19 | 20 | +1（`test_productionCitationRefIsDocumentLevel` → `...IsPageLevel`，另加回落用例） |
| `app/tests/integration/test_c03_citation_anchor_contract.py` | 0 | 2 | +2（新文件） |

## 6. 阻塞 / 未跑项（如实登记）

| 项 | 状态 | 原因 / 责任人 / 复跑条件 |
|---|---|---|
| 真实模型 v4 来源发现（LLM 真调用） | **BLOCKED** | A-11：D01 隔离库 `llm_config=0`、8888 返回 401；环境方/A 线提供凭据后复跑 |
| 授权 PDF/Excel 原件锚点 | **BLOCKED** | A-04（2/8）/A-05（0 授权）：法务/业务/文档提供方提供授权原件与目录/版本/可见范围 |
| R17-N1 015～020 锚点复测 | **BLOCKED** | 同 A-04（授权原件 + ≥L2 身份）；不补造锚点 |
| 正式 40×4 复跑（O-5/O-10 端到端） | **BLOCKED** | A-01 业务批准 0/40、A-02 争议、A-11 模型凭据；A03/A04/D01 |
| 真实 Milvus 向量召回（O-13） | **NOT_RUN** | 联 B02（真实检索/身份接口未交付）；三库对账后复跑 |
| O-14 真值集扩容 / O-15 真实候选驳回 | **BLOCKED** | 业务建模人员 + 授权快照 + 真实模型 |
| 生产环境 | **不触碰** | 硬约束 |
