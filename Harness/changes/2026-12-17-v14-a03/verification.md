# A03 · V1.4 —— 验证（verification）

> 全部命令在 **`.worktrees/v14-a03`** 执行；测试库 `qa_metadata_test_v14a03`
> （alembic head **0220**）· Neo4j `bolt://localhost:7688` · Milvus `qa_v14a03`
> **pytest 串行**（`/tmp/qa_pytest_lock.py`，同机 D03 在跑）

---

## 0. 环境与命令（可复制）

```bash
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v14-a03/backend
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14a03"
export DATABASE_URL="$TEST_DATABASE_URL"
export TEST_NEO4J_URI=bolt://localhost:7688
export MILVUS_TEST_DB_NAME=qa_v14a03
export P103_V14_A03_EVIDENCE_DIR=/tmp/a03_v14_artifacts

python -m alembic upgrade head          # ⇒ 0219 -> 0220（exit 0）
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly <套件>
```

⚠️ **端口 5434**（`qa-pg-a1`），**不得用 5433**（开发栈）；守卫 R4 禁「5433 +
qa_metadata_test」；守卫 R3：测试代码不得读 `settings.databaseUrl` ⇒ 本包
测试全部走 `app/tests/_pg_support.py` 现成的 `client` / `dbSession` 夹具。

---

## 1. 起始回归（改动前）

| 命令 | 退出码 | 结果 |
|---|---|---|
| `pytest --collect-only -q <任务书 §5 起始套件>` | **0** | **124 tests collected**（3.22s） |

## 2. 迁移 0220

| 命令 | 退出码 | 结果 |
|---|---|---|
| `python -m alembic upgrade head` | **0** | `Running upgrade 0219 -> 0220` |
| `python -m alembic current` | **0** | `0220 (head)` |

---

## 3. A03.01 —— 结论 ↔ 证据 ↔ 执行步骤 ↔ SQL 引用 ↔ 资产/版本

### 3.1 套件

```
app/tests/integration/test_v14_a03_binding_pipeline.py
```

| 用例 | 覆盖 | 结果 |
|---|---|---|
| `test_legacy_mode_is_the_default_and_writes_nothing` | 默认档不写绑定行 | PASS |
| `test_shadow_mode_records_intent_without_writing` | shadow 记意图不写库 | PASS |
| `test_scope_flag_overrides_global_mode` | 逐入口开关优先 | PASS |
| `test_unknown_mode_falls_back_to_legacy` | 未知取值 ⇒ legacy | PASS |
| `test_candidate_mode_binds_wiki_conclusion_with_execution_and_step` | wiki 结论绑定（角色+执行号+步骤号） | PASS |
| `test_candidate_mode_binds_answer_conclusion_without_wiki_claim` | 问答结论绑定（`claim_id` NULL） | PASS |
| `test_binding_picks_execution_context_when_ids_not_given` | 不在上下文 ⇒ NULL = 未知 | PASS |
| `test_binding_inherits_execution_context_ids` | 继承上下文执行号/步骤号 | PASS |
| `test_unknown_evidence_is_rejected` | 未知引用被拒（`EVIDENCE_NOT_FOUND`） | PASS |
| `test_incompatible_role_is_rejected` | 角色/来源不相容被拒 | PASS |
| `test_unknown_role_is_rejected` | 未定义角色被拒 | PASS |
| `test_same_pair_with_different_role_is_a_conflict` | 换角色 ⇒ 冲突 | PASS |
| `test_rebinding_same_pair_is_idempotent` | 重复绑定只一行 | PASS |
| `test_multi_step_bindings_do_not_overwrite_each_other` | 多步互不覆盖 | PASS |
| `test_claim_map_contains_both_conclusion_kinds` | 映射含两类结论 | PASS |
| `test_bind_claim_evidence_keeps_wiki_semantics` | wiki 语义不变 | PASS |

**结果：16 passed（exit 0）**

### 3.2 两条链的绑定证据（数值 / 合同解释）

| 链 | 结论 | 证据 | 角色 | 执行号 | 步骤号 | 资产/版本 |
|---|---|---|---|---|---|---|
| **数值** | 问答结论（`claim_id=NULL`） | `Evidence(SQL_QUERY)`（SQL 原文 + `result_hash` + `row_count`） | `QUANTIFIES` | 有 | `step-1` | — |
| **合同解释** | wiki 结论（`knowledge_claim`） | `Evidence(DOCUMENT)`（PDF 页框 / Excel 单元格） | `SUPPORTS` | 有 | `step-1` | `asset_id` + `version_id` + `segment_id` + `original_pointer` |
| **合同解释（页出处）** | wiki 结论 | `Evidence(WIKI_PAGE)`（同页 + 有 `content_hash`） | `DERIVED_FROM` | 有 | `step-1` | — |

逐条读数见 `claim-map.jsonl`（4 行）与 `locator-check.csv`。

### 3.3 逐环「生产上不可达」⇒ 现在

见 `binding-reachability.csv`（13 行）。结论：**六个环全部接上**，唯一
「仍不可达」的是**主 chat 的引用渲染**，原因是**后端主 chat 不发
`citations` 事件**（只有 `rag_qa_service` / `wiki_qa_service` 发）⇒
`MessageItem` **无引用可渲染**（不是「收到了却丢掉」）。

---

## 4. A03.02 —— 版本化预览核验（PDF 页区域 / Excel 单元格 + 原图锚点）

### 4.1 套件

```
app/tests/integration/test_v14_a03_citation_export_and_revoke.py
```

| 用例 | 核验读数 | 结果 |
|---|---|---|
| `test_pdf_page_and_region_are_verifiable_via_evidence_target` | `status=resolved` / `reason=RESOLVED` / `versionId=v1` / `locator.kind=pdf` / **`page=3`** / **`bbox=[0.1,0.2,0.5,0.4]`** / **`coordSystem=normalized-0-1-top-left`** | PASS |
| `test_excel_sheet_cell_and_image_anchor_are_verifiable` | `locator.kind=excel` / **`sheet=送货表`** / **`cellRange=A1:D3`** / `rowStart=1` / `colStart=1` / `graphics[0].kind=excelImage` / **`mediaSha256` 非空** / **`anchor.objectId` + `anchor.anchorType`** | PASS |
| `test_old_answer_does_not_jump_to_latest_version` | 发布指针移到 v2 后：证据仍 `versionId=v1` / `originalPointer=v1` / `locator.page=3`（**页框不漂移**） | PASS |
| `test_evidence_without_version_dimension_is_honest` | 无版本维度 ⇒ `status=no_version` + `reason=NO_VERSION_DIMENSION`，**不回落当前版本** | PASS |

### 4.2 「换版后旧回答不可跳最新」的**边界**（诚实结论）

| 检索档 | 证据能否钉住版本 | 结论 |
|---|---|---|
| **v1**（**当前默认**，`DOCUMENT_VECTOR_COLLECTION` 默认 `v1`） | **不能**（chunk 无 `version_id` ⇒ `evidence.version_id` 恒 NULL） | 「不跳最新」**在证据层不成立**；诚实结论是「版本未知」——回查端点返回 `no_version`，前端显式标橙色「版本未知」徽标，**绝不回落当前版本** |
| **v2** | **能** | 「不跳最新」成立（原件指针快照 + 页框不漂移） |

⇒ **切 v2 属 B01 / B03 域，本包不越界**；本包把 v2 路径接好并测到。

---

## 5. A03.03 —— 导出模板

| 用例 | 判据 | 结果 |
|---|---|---|
| `test_citation_lines_carry_ordinal_version_and_recheck_entry` | 引用行含**序号 `[1]`** + **版本 `版本 7`** + **回查入口 `/api/v1/documents/DOC-A03-0001/source?versionId=7`** + `需授权`；无版本维度 ⇒ `版本未知 · 不得以当前版本顶替` | PASS |
| `test_citation_lines_skip_entries_without_asset_key` | 无 `document_id` 的引用**跳过**（不给打不开的回查入口） | PASS |
| `test_export_payload_carries_citations` | 导出 payload 的轮次**带引用**（V1.3 缺口 G1 的反面） | PASS |
| `test_export_pdf_contains_citation_block_only_when_enabled` | 默认档 `_citation_flowables` 为空（PDF 与 V1.3 逐字一致）；`candidate` 档渲染出「引用 / [1] / DOC-A03-0001 / 版本 7 / 需授权」，且**无 `http(s)://`** | PASS |

**交付前复核（已有，本包核验未改）**：`POST /sessions/{id}/export.pdf` 走
`assertSessionOwnership` → `revalidateSessionDataAccess` → `buildExportPayload`
（`_hiddenAssistantIds` 隔离失权轮次）→ `recheckExportDelivery`（交付前再复核）。

**禁止长期公开地址**：回查入口是**站内相对路径**（须回系统内带身份重新授权）；
全仓**无预签名机制**；唯一公开地址是数据质量报告分享（**1–30 天**过期、可吊销）。

---

## 6. A03.04 —— 撤权后四类面 + 明确原因

| 面 | 用例 | 判据 | 结果 |
|---|---|---|---|
| 历史 | `test_revoked_document_isolates_answer_and_drops_citations`（前半段） | 撤权前该轮 `hidden=False`、引用在 | PASS |
| **导出** | 同上（后半段） | 撤权后 `hidden=True`、**引用为 None**、SQL 为 None、正文被替换 | PASS |
| **预览 / 原件** | `test_revoked_document_preview_is_denied` | L3 文档 ⇒ **403**，**不回显原件指针** | PASS |
| **缩略图** | —— | **本仓无独立缩略图通道**（backend/frontend grep 零命中）⇒ **无法取证** | **缺口 G2（复认登记）** |

> ⚠️ 隔离用例**必须用有 DB 身份的用户**：`user=None`（或 `dbUserId=None`）⇒
> 逐条可见性复核**不生效** ⇒ 断言会「假绿」。本包测试已按此修正
> （`seedUser` + `CurrentUser(dbUserId=...)`）。

### 6.1 正确定位 / 不可定位各一例

| 类别 | 用例 | 读数 |
|---|---|---|
| **可定位** | `test_pdf_page_and_region_are_verifiable_via_evidence_target` | `200` + `status=resolved` + `reason=RESOLVED` + `versionId` + `locator`（页 3 / 页框 / 坐标系） |
| **不可定位（缺依赖）** | `test_missing_version_row_returns_explicit_reason` | 版本行被清理 ⇒ `404` + `reason=VERSION_ROW_MISSING`，**不回显**原件指针、**不猜页码** |
| **不可定位（无版本维度）** | `test_evidence_without_version_dimension_is_honest` | `200` + `status=no_version` + `reason=NO_VERSION_DIMENSION`（**不回落当前版本**） |

⚠️ **「原件对象在对象存储里被删」不在回查端点判定**（存储故障与「对象不存在」
不可区分 ⇒ 会把基础设施故障误报成 404）⇒ 该情形在**取件**端点
（`GET /documents/{key}/source?versionId=`）如实返回 404
（`MSG_DOCUMENT_SOURCE_VERSION_NOT_FOUND`）。

---

## 7. 回归套件（改动后全量）

| 命令 | 退出码 | 结果 |
|---|---|---|
| `pytest -q -p no:randomly <任务书起始套件 + 本包 2 个新文件 + test_p103_t04_claim_evidence_binding.py + test_evidence_record_service.py + test_evidence_query_service.py>` | **0** | **177 passed / 1 skipped（92.16s）** |

⚠️ 唯一 skip 是**交付物落盘**用例（未设 `P103_V14_A03_EVIDENCE_DIR` ⇒ 不落盘），
**不是失败**；带该环境变量单独跑 ⇒ **12 passed** 且三份产物落盘（§9 命令 8）。

### 7.1 本轮发现并修复的问题（**回归失败 → 最小修改 → 复跑绿**）

| # | 现象 | 根因 | 处置 |
|---|---|---|---|
| 1 | `test_revoked_document_isolates_answer_and_drops_citations` 失败（`hidden` 恒 False） | 测试用 `user=None` ⇒ `_hiddenAssistantIds` **不做逐条复核**（⇒ **假绿陷阱**） | 测试改用 `seedUser` + `CurrentUser(dbUserId=…)`；**不改生产代码** |
| 2 | `test_export_pdf_contains_citation_block_only_when_enabled` 失败 | ① `generated_at=None` ⇒ 渲染器取时间戳炸；② 用 PDF 字节 / 中文文本断言不可靠（CJK 走 CID 编码） | 测试改用真实 `datetime`；改为断言**渲染层 flowable 文本** + PDF 体积增长 |
| 3 | `test_evidence_artifacts_are_exported` 失败（`角色 QUANTIFIES 不接受来源类型 DOCUMENT`） | 交付物用例把**文档证据**绑成了 `QUANTIFIES`（该角色只接受数值型来源） | 用例改为：SQL ⇒ `QUANTIFIES`、WIKI_PAGE ⇒ `DERIVED_FROM`、DOCUMENT ⇒ `SUPPORTS`（**角色契约逐字未改**） |
| 4 | V1.3 `test_export_path_does_not_replace_old_citation_with_latest` 失败 | 该用例钉的是 V1.3 的**缺口事实**（「导出 payload 没有 citations 字段」）⇒ V1.4 修掉 G1 后断言过时 | 断言改为「**带原引用且不顶替**」（`versionId` 仍 v1、回查入口钉 v1、不含 v2 痕迹） |

### 7.2 复跑（修复后）

| 命令 | 退出码 | 结果 |
|---|---|---|
| `pytest -q -p no:randomly app/tests/integration/test_v14_a03_citation_export_and_revoke.py app/tests/integration/test_v14_a03_binding_pipeline.py app/tests/integration/test_p103_v13_a03_citation_target.py` | **0** | **40 passed / 1 skipped** |
| `pytest -q -p no:randomly <全量回归套件>` | **0** | 见 §7.3 |

### 7.3 全量回归（最终）

| 命令 | 退出码 | 结果 |
|---|---|---|
| `pytest -q -p no:randomly <15 个套件>`（见 §7 表头） | **0** | **177 passed / 1 skipped（92.16s）** |

### 7.4 `alembic check`（漂移核对）

| 命令 | 退出码 | 结果 |
|---|---|---|
| `python -m alembic check` | **1** | 报**既有漂移**（`procurement_object_reconciliation_journal` 缺表、`entity_mapping` / `feature_definition` 两个 FK、`procurement_chase_*` 的 nullable / comment / 唯一约束）⇒ **与本包无关**（V1.3 归档 G6 已登记同一批漂移）。⚠️ **报出的漂移里没有 `evidence` / `claim_evidence`** ⇒ 本包的迁移 0220 **零漂移**（`claim_id` 可空 + `session_id` 列 + 索引与模型逐字一致） |

---

## 8. 前端

| 命令 | 退出码 | 结果 |
|---|---|---|
| `cd frontend && npx vitest run src/tests/DocumentQaCitation.test.tsx` | **0** | **8 passed**（改的是注释，断言不变） |
| `cd frontend && npm run build` | 见 §9 命令 9 | 生产构建 |

**本包前端只改了一处注释**（D10 指出的「302 丢参」⇒ 实为「blob URL 的 query
被浏览器丢弃」；后端 302 **已保留** `versionId`）。

---

## 9. 命令与退出码汇总

| # | 命令 | 退出码 | 结果 |
|---|---|---|---|
| 1 | `python -m alembic upgrade head` | 0 | 0219 → 0220 |
| 2 | `python -m alembic current` | 0 | `0220 (head)` |
| 3 | `pytest --collect-only -q <起始套件>`（改动前） | 0 | 124 collected |
| 4 | `pytest -q -p no:randomly app/tests/integration/test_v14_a03_binding_pipeline.py` | 0 | **16 passed** |
| 5 | `pytest -q -p no:randomly app/tests/integration/test_v14_a03_citation_export_and_revoke.py app/tests/integration/test_v14_a03_binding_pipeline.py app/tests/integration/test_p103_v13_a03_citation_target.py` | 0 | **40 passed / 1 skipped** |
| 6 | `pytest -q -p no:randomly <15 个套件全量回归>` | 0 | **177 passed / 1 skipped（92.16s）** |
| 6b | `pytest -q -p no:randomly app/tests/integration/test_wiki_claims_force_extract.py app/tests/integration/test_p103_t04_execution_link.py app/tests/unit/test_ci_mutation_evidence.py` | 0 | **29 passed**（页学习链抽取 / 执行号写入链 / CI 变异证据守卫 —— 本包改了 `claim_extractor` 与 `execution_context`，故补跑） |
| 7 | `cd frontend && npx vitest run src/tests/DocumentQaCitation.test.tsx` | 0 | **8 passed** |
| 8 | `P103_V14_A03_EVIDENCE_DIR=… pytest -q -p no:randomly app/tests/integration/test_v14_a03_citation_export_and_revoke.py` | 0 | **12 passed**，三份产物落盘（`claim-map.jsonl` 4 行 / `locator-check.csv` 2 行 / `coverage-denominator.json`） |
| 9 | `cd frontend && npm run build` | 见下 | 生产构建 |
| 10 | `python -m alembic check` | 1 | **既有漂移**（非本包表）；`evidence` / `claim_evidence` **零漂移** |
| 11 | `git diff --check` | 0 | 无空白错误 |

---

## 10. 未执行 / 外部待验（**不填本轮通过**）

| 项 | 原因 | 复跑命令 / 条件 |
|---|---|---|
| **切 v2 检索**（版本维度真正进生产） | B01 / B03 域，不越界 | 切 `DOCUMENT_VECTOR_COLLECTION=v2` 后重跑 §4 |
| **G3 联调**（G1/G2 候选 + 第四批 P1-04） | 总控口径：**待签署后联调** | G1/G2 签署后按总控顺序重跑 |
| **真实语料上的定位符覆盖率** | 需授权脱敏语料（C01 / A01 提供 A05 原文真值 32 份） | 语料到位后跑 §4 同款断言 |
| **「撤权后截图不可读」取证** | 本仓**无缩略图通道**（缺口 G2） | 需先有缩略图/预览缓存通道（另包） |
| **采购只读演示** | 本包未做业务侧演示（只读、脱敏、无催交/无 ERP 写回） | 业务窗口内按只读口径执行 |
| **端到端 NL2SQL 真实链路** | A05 域；本包覆盖率分母是**结构性**口径 | A05 域执行 |
| **`evidence.payload` 补 `params` 与结果行** | 会改既有 payload 契约（`computeResultHash` 口径固定 ⇒ 改即作废历史 hash） | 登记为口径变更需求，另包 |
