# A03 · P1-03 逐结论证据与原文回查 —— 验证记录（verification）

> 环境别名：PG `localhost:5433/qa_metadata_test_v13a03`（alembic head `0218`）
> + Neo4j `bolt://localhost:7688` + Milvus 逻辑库 `qa_v13a03`（本包**未插向量**）
> 代码提交 `be61b3fa`（代码）+ `8391549c`（回退演练），分支 `feat/v13-a03-p1-03`，基点 `origin/main b44d1f59`
> pytest **串行**（`python3 /tmp/qa_pytest_lock.py …`）

---

## 1. 基线（任务书 §5）

| 阶段 | 命令 | 结果 | 退出码 |
|---|---|---|---|
| 依赖 | `cd backend && uv sync --frozen --extra dev` | 成功 | 0 |
| 收集 | `… pytest -q --collect-only test_p103_dependency_contract.py test_p0_09_t01_asset_key_gate.py` | 23 tests collected | 0 |
| 起始套件 | `… pytest -vv -p no:randomly`（同上两文件） | **23 passed in 28.36s** | 0 |
| 迁移 | `… alembic upgrade head`（0216 → 0217 → 0218） | 成功 | 0 |

> 任务书原文的「19 passed」是 V1.2 旧计数；本基点的同一套件已长到 23 例。
> **以本轮实跑为准。**

---

## 2. 实测命令与退出码（本轮）

### 2.1 A03 六个新套件（51 例）

```bash
cd backend
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_p103_v13_a03_locator.py \
  app/tests/integration/test_p103_v13_a03_claim_map.py \
  app/tests/integration/test_p103_v13_a03_evidence_envelope.py \
  app/tests/integration/test_p103_v13_a03_citation_target.py \
  app/tests/integration/test_p103_v13_a03_samples.py \
  app/tests/integration/test_p103_v13_a03_rollback.py
```

| 套件 | 例数 | 结果 |
|---|---|---|
| `test_p103_v13_a03_locator.py`（纯函数：定位符 + 信封） | 10 | PASS |
| `test_p103_v13_a03_claim_map.py`（A03.01） | 6 | PASS |
| `test_p103_v13_a03_evidence_envelope.py`（A03.02） | 8 | PASS |
| `test_p103_v13_a03_citation_target.py`（A03.03） | 13 | PASS |
| `test_p103_v13_a03_samples.py`（A03.04 七组 + 产物） | 10 | PASS |
| `test_p103_v13_a03_rollback.py`（回退演练） | 4 | PASS |

单跑合计：**47 passed in 34.59s，exit 0**（五套件，不含 rollback）
六个合跑：**51 passed**（并入 §2.2 的 123 例合跑中）。

### 2.2 A03 + P1-03 既有回归（123 例）

```bash
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_p103_v13_a03_locator.py \
  app/tests/integration/test_p103_v13_a03_claim_map.py \
  app/tests/integration/test_p103_v13_a03_evidence_envelope.py \
  app/tests/integration/test_p103_v13_a03_citation_target.py \
  app/tests/integration/test_p103_v13_a03_samples.py \
  app/tests/integration/test_p103_v13_a03_rollback.py \
  app/tests/integration/test_p103_dependency_contract.py \
  app/tests/integration/test_p0_09_t01_asset_key_gate.py \
  app/tests/integration/test_p103_t02_legacy_baseline.py \
  app/tests/integration/test_p103_t04_execution_link.py \
  app/tests/integration/test_p103_t04_claim_evidence_binding.py \
  app/tests/unit/test_policy_decision_recorder.py \
  app/tests/unit/test_chat_steps_snapshot.py
→ 123 passed in 86.82s（exit 0）
```

### 2.3 证据 / 引用 / 历史可见性回归（107 例）

```bash
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_evidence_acl.py \
  app/tests/integration/test_evidence_api.py \
  app/tests/integration/test_evidence_metric_result.py \
  app/tests/integration/test_evidence_sql_hook.py \
  app/tests/unit/test_evidence_record_service.py \
  app/tests/unit/test_evidence_schema.py \
  app/tests/unit/test_evidence_schema_conftest.py \
  app/tests/integration/test_citation_version_anchor.py \
  app/tests/integration/test_citation_version_anchor_source.py \
  app/tests/integration/test_doc_qa_api.py \
  app/tests/integration/test_p0_08_acceptance.py \
  app/tests/unit/test_history_visibility_state.py \
  app/tests/unit/test_p103_t03_migration_guard.py
→ 107 passed, 29 warnings in 103.96s（exit 0）
```

> 29 个 warning 全部是 PyMilvus 3.1 弃用告警（既有）。

### 2.4 前端（8 例）

```bash
cd frontend && node_modules/.bin/vitest run src/tests/DocumentQaCitation.test.tsx
→ 8 passed（exit 0）
node_modules/.bin/vitest run src/tests/menuI18n.test.ts src/tests/kpiCatalogI18n.test.ts \
                       src/tests/ontologyMetricI18n.test.ts
→ 93 passed（exit 0）    # 双语键集一致性
node_modules/.bin/tsc -b --pretty false
→ exit 0
```

⚠️ `frontend/node_modules` 是指向主检出的**符号链接**（未装本线依赖）⇒ 复跑前
需 `cd frontend && npm ci` 或保留该链接。

### 2.5 静态检查

| 检查 | 结果 | 退出码 |
|---|---|---|
| `ruff check`（本包改动文件） | 9 项 **B008**（FastAPI `Depends`）—— 与全仓既有形态一致（`documents.py` 同类 66 项）；**无新增其它类别** | 0（无阻断） |
| `alembic check` | 报**既有**漂移（`procurement_chase_*` / `entity_mapping` FK / `feature_definition` 等）；**本包两张表零漂移** | 见 §6 G6 |
| `git diff --check` | 无空白错误 | 0 |

---

## 3. A03.01 逐项实测

| 判据 | 用例 | 实测 |
|---|---|---|
| 按 executionId 关联结论与证据 | `test_claim_map_aligns_numeric_and_rule_conclusions_by_execution_and_step` | 数字（SQL_QUERY / QUANTIFIES）与规则（WIKI_PAGE / SUPPORTS）两条并列，`executionId` 与 `evidenceExecutionId` 一致 |
| 按 stepId 关联 | 同上 + `test_multi_step_bindings_do_not_overwrite_each_other` | `step-1` / `step-2` 各自一行；按 step 收窄后各剩一行 |
| 一条结论多来源 | `test_claim_map_keeps_one_claim_with_multiple_sources` | 2 行（同一 claimId、两个 evidenceId） |
| 同一来源多结论 | `test_claim_map_keeps_one_source_serving_multiple_conclusions` | 2 行（同一 evidenceId、两个 claimId） |
| 多步互不覆盖 | `test_multi_step_bindings_do_not_overwrite_each_other` | `claim_evidence` 两行、stepId 各一 ⇒ **追加不覆盖** |
| 幂等 | `test_rebinding_same_pair_is_idempotent` | 二次绑定 `created=False`、同一行 id |
| 执行号隔离 | `test_claim_map_excludes_other_executions` | 别的执行号的绑定不进本执行映射 |
| SQL 留执行记录 | `test_sql_evidence_keeps_execution_record_and_step` | `execution_id` + `step_id` + `result_hash` 齐备 |
| 指标留指标版本 | `test_metric_evidence_keeps_metric_version` | `metric_version=v1.0`、`metric_revision=3` |

**结论：A03.01 达成。**

---

## 4. A03.02 逐项实测

| 判据 | 用例 | 实测 |
|---|---|---|
| 绑定资产/版本/片段/原件指针 | `test_document_evidence_binds_asset_version_segment_and_pointer` | 4 列 + `payload.envelope`（契约 `evidence-envelope-v1`） |
| PDF 页号 + 页框 + 坐标系 | `test_pdf_evidence_keeps_page_bbox_and_coordinate_system` | `page=3`、`bbox=[0.1,0.2,0.5,0.4]`、`coordSystem=normalized-0-1-top-left` |
| Excel 页签 + 单元格范围 | `test_excel_evidence_keeps_sheet_and_cell_range` | `sheet=送货表`、`cellRange=A1:D3`、`rowStart/rowEnd/colStart/colEnd` |
| 图片哈希 + 引用锚点 | `test_excel_image_evidence_keeps_image_hash_and_reference_anchor` | `mediaSha256=cccc…`、`anchor={objectId:7, anchorType:one_cell, pageCoords}` |
| 缺失即 unknown | `test_pdf_block_locator_drops_malformed_bbox_without_fabricating` | 坏形状页框 ⇒ **不产出 bbox**、不填默认页码；纯形状图形 ⇒ 无哈希但**锚点仍在** |
| SQL 留执行记录与指标版本 | 见 §3 | PASS |

**结论：A03.02 达成。**

---

## 5. A03.03 逐项实测

### 5.1 预览（按证据绑定版本解析）

| 场景 | 期望 | 实测 |
|---|---|---|
| 版本存在且归属该文档 | 200 `resolved` | PASS（`test_evidence_target_endpoint_resolves_bound_version`） |
| **无权（L3）** | **403**，不回显原件信息 | PASS（`test_evidence_target_endpoint_denies_unauthorized_document`） |
| **未知版本（行已清理）** | **404** | PASS（`test_evidence_target_endpoint_rejects_deleted_version`） |
| 非文档型证据 | 404 | PASS（`test_evidence_target_endpoint_rejects_non_document_evidence`） |
| 跨文档版本号 | 与「不存在」同样处置 | PASS（`test_citation_target_cross_document_version_is_rejected`） |
| 无版本维度 | 200 `no_version`（**不返回当前版**） | PASS（`test_citation_target_without_version_is_not_traceable`） |

### 5.2 四条路径（导出 / 复制 / 续问 / 重试）

| 路径 | 现状（实测） | 判定 |
|---|---|---|
| **导出** | `ChatExportTurn` **无 citations 字段** ⇒ 引用在导出里被整体丢弃 ⇒ **不存在「用最新版顶替」** | **不顶替**（覆盖缺口 G1） |
| **复制** | 全仓**无引用复制入口**（只有 SQL 文本复制 `SqlPreview.tsx`）⇒ 无可顶替对象 | **N/A** |
| **续问** | `RagQaService.load_history` 只取 `role` + `content` ⇒ **不重解析旧引用** | **不顶替**（引用连续性丢失，见 G3） |
| **重试** | 仓内唯一的重试入口是多步 `resume`（`/chat/multi-step/{runId}/resume`），**与引用无关** | **N/A** |

对应判据用例：`test_export_path_does_not_replace_old_citation_with_latest`、
`test_follow_up_history_does_not_carry_citations`。

### 5.3 历史可见性

| 场景 | 期望 | 实测 |
|---|---|---|
| 引用带版本号、版本行已清理 | 不可追溯 ⇒ **该条回答隔离** | PASS（`test_history_isolates_citation_whose_version_was_deleted`：`citations is None`） |
| 引用**无**版本号（v1 检索态） | **不因此隔离**（避免整段历史被清空） | PASS（`test_history_keeps_citation_without_version_dimension`） |

### 5.4 前端

- 无版本维度的引用 ⇒ 卡片**显式标注「版本未知」**（新徽标
  `doc-qa-citation-version-unknown` + 双语 i18n 键），
  **不冒充**锁定版本；
- 修正了 `DocumentQaCitationList` 里**过时**的注释（原文称 302 会丢 query ⇒
  后端现已在 302 分支保留 `versionId`）。

**结论：A03.03 达成（导出内嵌引用 = 缺口 G1，不在本包范围）。**

---

## 6. A03.04 逐项实测（七组样例）

真值来源：`backend/scripts/eval/fusion/procurement_fixture.py`
（sha256 `e004c8193b4f1ce463b10450ba64225ebbbabbf2f667c20b7ced4d4e57dfa410`）。

### 6.1 固定采购样例（逐字采用，不造数）

| 判据 | 实测 |
|---|---|
| A 组织逾期 | **2 行 / 60 件**（`sampleIds = [D1, D6]`） |
| D4（缺交期） | **单列**（`anomalyRowCount = 1`），不计逾期、也不算「今日不逾期」 |
| D5（组织 B） | **不进 A 的答案 / 引用 / 统计**（`"D5" not in sampleIds`，`byOrg = {"A": 60}`） |
| D2（今日交期）/ D3（结清）/ D7（已关闭） | 均不计入 | 
| 基准日 | `2026-12-14` |

用例：`test_procurement_truth_matches_frozen_fixture`。

### 6.2 七组逐条回查

| 组 | 样例 | 回查结论 | 判据 |
|---|---|---|---|
| 纯数字 | S1 | **通过** | 执行号 + 步骤号 + 结果哈希可复算；数字 = 真值 2 行 60 件 |
| 纯条款 | S2 | **通过** | 页号 3 + 页框 + 坐标系 + 原件指针 |
| 图像 | S3 | **通过** | 图片哈希 `bbbb…` + 页号 4 |
| 表格 | S4 | **通过** | 页签 `送货表` + 单元格范围 `A1:D3`；同行带 Excel 绘图图片哈希 `cccc…` + 锚点 `7/one_cell/F13` |
| 多来源 | S5 | **通过** | 一条结论 × 两条引用，各自独立 |
| 版本冲突 | S6 | **通过** | 发布指针在 v2，旧引用仍指 v1（`versionId=1`、pointer = v1） |
| 撤权 | S7 | **通过（按设计不可定位）** | 撤权 ⇒ 引用隔离 + 回查 403 |

台账：`locator-check.csv`（7 行）；映射：`claim-map.jsonl`；分母：
`coverage-denominator.json`。

### 6.3 向 A05 提供的覆盖率分母

```
totalGroups = 7
locatedGroups = 6          # S1–S6
unlocatedGroups = 1        # S7 撤权（负例：按设计不可读）
unlocatedReasons = [{ sampleId: S7, group: 撤权,
                       reason: 文档撤权（AI 上下文关闭 / 密级升 L3）⇒ 引用不可读,
                       expected: 不可读（负例） }]
evidenceRows = 7 ; locatedEvidenceRows = 6
```

⚠️ **分母口径声明**（已写进 `coverage-denominator.json` 的 `caveats`）：
本分母 = **七组样例组数**，**不是**业务题量（业务题分母由 A04 批准题库给出）；
本轮是**结构性**回查取证（定位符 / 版本 / 原件指针齐全性），
**不是**端到端 NL2SQL 真实跑分。

**结论：A03.04 达成。**

---

## 7. 回退演练（任务书 §6）

> 停用新增预览和写适配，保留快照。旧数据缺证据明确标未知。

| 判据 | 用例 | 实测 |
|---|---|---|
| 停用新增预览：无信封的行 | 404（不是 500、不兜底到最新版） | PASS |
| 停用新增写适配：旧数据缺证据 | 6 个新列全 NULL = **明确标未知** | PASS |
| 保留快照：回退不删数据 | 版本 / 指针 / 定位符仍可读 | PASS |
| 旧路径不受影响 | `/documents/{id}/source` 仍是 200/404/503 三档，**非 500、非 403** | PASS |

用例：`test_p103_v13_a03_rollback.py`（4 例，exit 0）。

---

## 8. 未执行 / 待验（不填零）

| 项 | 原因 | 复跑命令 / 复跑条件 |
|---|---|---|
| 端到端 NL2SQL 真实链路（业务准确率） | 属 A05 域；本包只做结构性取证 | 见 A05 任务书 |
| 真实业务文档上的定位符覆盖率 | 无授权脱敏语料（D01/A01 提供） | 拿到语料后按 `locator-check.csv` 同口径跑 |
| 「撤权后截图不可读」单独取证 | 本仓无独立缩略图通道（G2） | 接文档预览缓存通道后补 |
| 导出 PDF 内嵌引用（G1） | 需动 `pdf_export_service` 排版契约 | 另包 |
| 生产部署 / 灰度 / 放行 | 本包**未部署生产** | 走 D07 / 发布负责人流程 |
| Oracle 业务源执行 | 本包**未连**（不依赖） | — |
| CI 全量门禁 | 本分支**未 push** | 合并后由 CI 运行 |

---

## 9. 产物哈希

| 文件 | sha256（本次落盘值） |
|---|---|
| `locator-check.csv` | `96974bb5094ee94bfd3e064a4026aaec6c1df1a9ce3c3cb0b3c8701d3f696666` |
| `claim-map.jsonl` | `571f8f28e1e5e62d600051e53d92dc71a70c7e570d7d264d5841dc0e149dab30` |
| `coverage-denominator.json` | `86ab7ca5a65d51a2df90e08df6fccbe54eb793cb96920bf52b884f617526c4ec` |
| `scripts/eval/fusion/procurement_fixture.py`（真值源） | `e004c8193b4f1ce463b10450ba64225ebbbabbf2f667c20b7ced4d4e57dfa410` |

⚠️ **`locator-check.csv` / `claim-map.jsonl` 的 hash 是**运行域**的：两者都含
本次运行的 `execution_id`（每次生成新 UUID）⇒ **重跑后 hash 必然变化**，
**列与行的形状不变**。语义核对请按列名与判据行看，不要按 hash 比对。
`coverage-denominator.json` 不含运行域字段 ⇒ hash 稳定。

## CI 修复（PR #234 unit shard 3，4 条 A02 既有用例红）

闸门 `NEW_FAILURES`：基线 run（main `b44d1f59`）0 失败 / PR run 4 失败 ⇒ **真实净新增**，非 flake。

| 失败用例 | 根因 |
|---|---|
| `test_evidence_metric_result.py::test_persist_best_effort_routes_custom_persist` / `..._default_targets_sql_query` / `..._forwards_execution_id` | A03.01 给落库协议加了 `stepId` 实参（`_persistBestEffort` 现在无条件传 `stepId=`），而 A02 的**测试替身** `fakePersist` / `fakeSqlPersist` 只接受 `payload/sessionId/executionId` ⇒ `TypeError` ⇒ 被 best-effort 兜底吞成 warning ⇒ 采集器空 ⇒ 断言「没落库」 |
| `test_v13_a02_execution_context.py::TestEvidenceCollectorIntegration::test_evidence_carries_execution_id_and_attempt_context` | 同上（该文件里的 `fakePersist` 替身） |

**生产侧核查**：两个真实落库函数（`persistSqlQueryEvidence` / `persistMetricResultEvidence`）**都已接受 `stepId`** ⇒ 生产路径无证据丢失；问题只在替身。

修法：
1. 三个替身补 `stepId=None`；`..._forwards_execution_id` 改为断言 `(executionId, "step-7")` ⇒ **把新实参的转发钉成断言**（契约不再靠记忆）；
2. `_persistBestEffort` 的 except 分支**单独识别 TypeError** ⇒ 记 ERROR「落库 callable 签名不匹配（证据未落库）」，不再混进普通落库失败 warning。
   （动机：这类失败的真实原因只藏在 warning 里，断言却指向「没落库」，排查成本高 —— 已实际发生一次整轮 CI 红。）

本地复跑：`test_evidence_metric_result` + `test_v13_a02_execution_context` + `test_evidence_record_service` ⇒ **63 passed**。


## 基线对齐说明（PR #234）

本分支在 D04（PR #233）合并**之后** rebase 到 main `5d3df87b`：

- 冲突只有 `backend/app/domain/models.py` 一处 —— A03 曾**逐字携带** D04 的
  `SessionTokenUsage.execution_id` 列（含 2 行「A03 分支逐字携带」的说明）。
  D04 合并后该列已在 main ⇒ 冲突按 **main 版**解决（D04 自己的注释保留，
  A03 的「逐字携带」说明作废）。A03 自身的 ORM 改动在 `wiki_models.py`
  （Evidence 8 列 + 3 索引），与 D04 无交集。
- 迁移链核对：`0217`（D04，`revision="0217"` / `down_revision="0216"`）与
  `0218`（A03，`down_revision="0217"`）在分支与 main 均存在且**逐字一致**；
  `alembic upgrade head` 本地落在 **0218 (head)**。

### 闸门基线

本 PR 的 CI 派发时 main 已是 `5d3df87b`，而闸门能取到的基线是 `b44d1f59`
那条 main push run（B03 合并那条被 cancel ⇒ 被基线选取规则排除）。两者之间
main 只推进了 D04 一个提交，改动落在 `backend/app/config.py`（两个新 env 旋钮）
与新增迁移 `0217` ⇒ 闸门按「CI 相关面不同」处理。

⇒ 待 main 在 `5d3df87b` 的 push run 完成、且基线可取后，重新触发一次 CI 事件
（本次提交即该触发点），使闸门的基线与本 PR 的 main 侧底座**指向同一 commit**
⇒ 失败集合对差自然成立，无需人工豁免。
