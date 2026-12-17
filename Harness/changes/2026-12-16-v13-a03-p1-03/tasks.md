# A03 · P1-03 逐结论证据与原文回查 —— 任务台账（tasks）

> 分支 `feat/v13-a03-p1-03`（基点 `origin/main` @ `b44d1f59`）· 代码提交 `be61b3fa`（代码）+ `8391549c`（回退演练）
> 专用测试库 `qa_metadata_test_v13a03`（alembic head `0218`）· Milvus 逻辑库 `qa_v13a03`

---

## 1. 逐项执行清单（任务书 §3）

| 编号 | 任务书要求 | 状态 | 改动文件 | 证据 |
|---|---|---|---|---|
| **A03.01** | T04 按 executionId、stepId 关联数字与规则结论，保留一条结论多来源及同一来源多结论。验证多步互不覆盖。 | **完成（需修改）** | `backend/alembic/versions/0218_evidence_envelope_binding.py`（新）、`backend/app/domain/wiki_models.py`（`claim_evidence.execution_id/step_id`）、`backend/app/services/claim_evidence_service.py`（`bindClaimEvidence` 增入参 + `buildClaimMap`）、`backend/app/services/evidence_record_service.py`（`peekStepId` + SQL/指标证据落 `step_id`） | `test_p103_v13_a03_claim_map.py` 6 例；`test_p103_v13_a03_evidence_envelope.py::test_sql_evidence_keeps_execution_record_and_step` / `test_metric_evidence_keeps_metric_version` |
| **A03.02** | T05 文档证据绑定资产、版本、片段、原件指针；PDF 保存页号、页框和坐标系，Excel 保存页签、单元格范围、图片哈希及引用锚点。SQL 留执行记录与指标版本。 | **完成（需修改）** | `backend/app/services/document_evidence_service.py`（新：信封 v1 + 定位符 + 回查目标）、`backend/app/domain/wiki_models.py`（`evidence` 6 列）、`backend/app/domain/wiki_schemas.py`（`EvidenceRead` 加字段） | `test_p103_v13_a03_locator.py` 10 例（纯函数）；`test_p103_v13_a03_evidence_envelope.py` 8 例（真 PG）；`locator-check.csv` |
| **A03.03** | T06 预览从证据绑定版本解析，拒绝无权、未知版本或已失效链接。验证导出、复制、续问、重试各路径，不能用最新版替换旧引用。 | **完成（需修改）**；**导出/复制/重试 = 仅补测 + 覆盖缺口** | `backend/app/services/citation_target_service.py`（新）、`backend/app/api/v1/evidences.py`（`GET /evidences/{id}/target`）、`backend/app/services/history_visibility.py`（版本维复核）、`frontend/src/components/documents/DocumentQaCitationList.tsx`（版本未知徽标）、`frontend/src/i18n/{zh-CN,en-US}.ts` | `test_p103_v13_a03_citation_target.py` 13 例；`frontend/src/tests/DocumentQaCitation.test.tsx` 8 例 |
| **A03.04** | T07–08 用纯数字、纯条款、图像、表格、多来源、版本冲突和撤权七组样例逐条回查。向 A05 提供覆盖率分母及无法定位原因。 | **完成（需修改）** | `backend/app/tests/integration/test_p103_v13_a03_samples.py`（新）、`backend/app/tests/_p103_v13_a03_support.py`（新：两版合同/送货表夹具） | `locator-check.csv`（7 行）、`claim-map.jsonl`、`coverage-denominator.json` |

### 1.1 四态登记（任务书 §1 要求）

| 编号 | 登记 |
|---|---|
| A03.01 | **需修改**（`claim_evidence` 缺执行号/步骤号；证据缺步骤列）。复用：0211 多对多表、0210 执行号、A02 统一执行上下文、`policy_decision_recorder` 逐步语义 |
| A03.02 | **需修改**（文档证据**根本不存在**落库形态；坐标系只存在于注释）。复用：`document_block.locator`、`graphic_evidence`、`document_version.source_key` |
| A03.03 | **需修改**（复核不看版本；无「按绑定版本回查」端点）。复用：`/documents/{key}/source?versionId=` 的 403/404/503 三档、`citation_anchor` 归一 |
| A03.04 | **需修改**（七组样例的取证脚手架不存在）。复用：`scripts/eval/fusion/procurement_fixture`（冻结采购真值） |

**外部待验**（本包无法自证，已登记）：
- **D06**：历史交付核对（本包只提供「按绑定版本回查」的口径，**历史交付记录**归 D06）；
- **B03**：备份恢复后的证据链一致性（恢复演练归 B03）；
- **生产**：真实业务文档上的定位符覆盖率（需授权脱敏语料，D01/A01 提供）。

---

## 2. 验收矩阵逐项（任务书 §4）

| 编号 | 输入与验收要求 | 状态 | 依据 |
|---|---|---|---|
| P1-03.C01 | 一条数字加两项规则 ⇒ 结论和来源逐一对应 | **复验通过** | `test_sample_multi_source_keeps_both_references_independent`（一条结论 × 数字证据 × 条款证据，claim-map 2 行，各自带信封） |
| P1-03.C02 | 同一证据跨结论复用 ⇒ 引用无重复写，删除关联不误删其他证据 | **复验通过** | `test_claim_map_keeps_one_source_serving_multiple_conclusions`（一条证据 × 两条结论 = 2 行）；「删除关联不误删」= 0211 的 FK `ON DELETE CASCADE` 既有语义（**未改**，本包只加列 ⇒ 行为不变） |
| P1-03.C03 | 文档换版或 Excel 插行 ⇒ 旧证据回原版或明确不可用 | **复验通过** | `test_old_evidence_still_points_to_old_version_after_republish`、`test_sample_version_conflict_keeps_old_reference_on_old_version`（发布指针在 v2，旧证据仍指 v1）；`test_version_purge_leaves_evidence_unresolvable`（版本被清理 ⇒ 回查目标不可解析，**明确不可用**） |
| P1-03.C04 | 流式取消再重试 ⇒ 不产生两份有效结论 | **仅补测（沿用既有）** | 执行号**重试复用同号**（`execution_recorder.beginExecution` 既有语义，未改）⇒ 同 (claim, evidence) 对只绑一行（`test_rebinding_same_pair_is_idempotent`）⇒ 不产生第二份有效结论。**流式取消的真链路未在本包重跑**（A02 域） |
| P1-03.C05 | 行权限变窄或字段转为脱敏 ⇒ 旧值隔离或经授权重新计算 | **仅补测（沿用既有）** | `policy_decision_recorder` 指纹比对 + `history_visibility` 隔离（本包**未改**该路径；回归 `test_p103_dependency_contract.py` 23 例全绿） |
| P1-03.C06 | 撤销文档权限 ⇒ 失权摘录、链接和缩略图均不可读 | **复验通过（本包新增版本维）** | `test_sample_revoked_document_is_not_readable`（撤权 ⇒ 引用被隔离 + 回查端点 403，不回显字节）；`test_evidence_target_endpoint_denies_unauthorized_document`（L3 ⇒ 403） |
| P1-03.C07 | 来源缺失或日志含敏感字段 ⇒ 不认定为可追溯，敏感信息不进入日志 | **复验通过（部分）** | `citation_target_service.citationVersionId` 非正整数 ⇒ `None`（**不猜**）⇒ `no_version` = **不可追溯**；`evidence_record_service` 的 SQL 原文只进 `payload`（受 ACL 保护），日志只记 `sqlLength/rowCount/resultHash`（**不含 SQL 原文**）——既有语义，本包未放宽 |
| P1-03.X01 | 两步查询只收窄第一步行权限 ⇒ 第一步不可继续展示旧值，第二步依赖仍可识别 | **仅补测（沿用既有）** | `test_p103_dependency_contract.py::test_x01_two_step_narrowed_first_step_isolated_whole_answer`（回归全绿，本包未改该路径） |
| P1-03.X02 | 取消后复用工作进程再发请求 ⇒ 不存在前一执行的快照 | **仅补测（沿用既有）** | `execution_recorder.recordExecution` 建新号时清旧快照（既有语义，未改）；回归 `test_x02_concurrent_tasks_and_new_execution_isolated` 全绿 |
| P1-03.X03 | 双步骤重试与旧记录混读 ⇒ 步骤不重复，旧依赖未知时可安全隔离 | **仅补测（沿用既有）** | `test_x03_mixed_old_and_new_dependency_status_unknown` 回归全绿；本包新增 `claim_evidence.step_id` 使**逐步绑定**也按步骤分列（`test_multi_step_bindings_do_not_overwrite_each_other`） |
| P1-03.V13-01 | 同一结论含数字和合同条款，两条引用独立可追溯 ⇒ 记录输入、期望及实测差异 | **本轮取证** | `test_sample_multi_source_keeps_both_references_independent`；`claim-map.jsonl` 中两行 role 分别为 QUANTIFIES / SUPPORTS，证据侧信封各自独立（数字侧 versionId=null；条款侧 versionId/segmentId/originalPointer 齐全）。**实测差异 = 0** |
| P1-03.V13-02 | 换版后回看原回答仍指旧版，撤权后原文及截图均不可读 | **本轮取证** | 换版：`test_sample_version_conflict_keeps_old_reference_on_old_version`（旧引用 versionId=v1、pointer=v1）；撤权：`test_sample_revoked_document_is_not_readable`（引用隔离 + 回查 403）。**「截图」**：本包未产出缩略图通道 ⇒ 「截图不可读」由**文档密级闸**统一保证（截图取自同一原件面），但**未单独取证**（登记为缺口 G2） |

---

## 3. 七组样例逐条回查（A03.04）

| 组 | 样例 | 回查结论 | 关键判据 |
|---|---|---|---|
| 纯数字 | S1 | **通过** | 执行号 + 步骤号 + 结果哈希可复算；数字与冻结真值一致（A 组织 **2 行 60 件**） |
| 纯条款 | S2 | **通过** | 页号 3 + 页框 `[0.1,0.2,0.5,0.4]` + 坐标系 `normalized-0-1-top-left` + 原件指针 |
| 图像 | S3 | **通过** | 图片哈希 `bbbb…`（PDF 内嵌图）+ 页号 4 |
| 表格 | S4 | **通过** | 页签 `送货表` + 单元格范围 `A1:D3` + 行/列起止；同行另带 Excel 绘图**图片哈希** `cccc…` 与**引用锚点** `objectId=7 / one_cell / F13` |
| 多来源 | S5 | **通过** | 一条结论 × 两条引用，**各自独立**（数字侧无版本维、条款侧有版本维） |
| 版本冲突 | S6 | **通过** | 发布指针在 v2，旧证据/旧引用**仍指 v1**（不被最新版顶替） |
| 撤权 | S7 | **通过（按设计判不可定位）** | 撤权后引用隔离 + 回查 403 ⇒ 计入 `unlocatedGroups`（负例，**不**计入 located） |

台账见 `locator-check.csv`；覆盖率分母见 `coverage-denominator.json`。

---

## 4. 复用 / 修改 / 未做（明确边界）

**复用（未改）**：`execution_context` / `execution_recorder`（A02）、
`policy_decision_recorder`、`claim_evidence_service` 的校验与 7 个原因码、
`evidence_record_service` 的 SQL/指标落库与 best-effort 语义、
`citation_anchor` 归一、`document_source_service` 的版本化取件、
`history_visibility` 的文档级复核、`document_block.locator`、
`graphic_evidence`、`document_version.source_key`、
`scripts/eval/fusion/procurement_fixture`（冻结采购真值）。

**修改**：`evidence` / `claim_evidence` 两表的列（迁移 0218）、
`bindClaimEvidence` 与 `buildClaimMap`、`evidence_record_service` 的 `stepId`、
`history_visibility` 的版本维、`evidences` 路由新增 target 端点、
前端引用卡的「版本未知」徽标 + 双语 i18n。

**明确未做（不越界）**：公共发布/版本指针（B01）、Office 适配器（B02）、
PDF 解析（C01）、权限判定与撤权屏障（D 线）、采购知识检索的证据版本
（P1-09/A04）、导出 PDF 内嵌引用（登记为缺口 G3）、生产部署与放行。

---

## 5. 遗留问题（登记，不掩盖）

| 编号 | 问题 | 影响 | 处置 / 复跑 |
|---|---|---|---|
| **G1** | **导出 PDF 整体丢弃引用**（`ChatExportTurn` 无 citations 字段） | 导出件里没有可点的原文引用 ⇒ 覆盖缺口（非「顶替」） | 已在 `test_export_path_does_not_replace_old_citation_with_latest` 钉住现状；补齐需动 `pdf_export_service` 排版契约 ⇒ **另包** |
| **G2** | **「撤权后截图不可读」未单独取证** | C06/V13-02 的「截图」半边靠文档密级闸间接保证 | 需接文档缩略图/预览缓存通道后单独取证 |
| **G3** | **采购知识检索证据无文档版本**（`sourceRef` 只有 `documentId`） | 采购知识页「回溯原件」打开的是当前版 | 属 P1-09/A04 题库链 ⇒ **不越界**；已在前端显式标「版本未知」 |
| **G4** | **v1 检索态（默认配置）引用无版本维度** | 点开只能给当前版 | 已显式标「版本未知」；根治需切 v2 向量（B01/B03 域） |
| **G5** | 迁移 0217 的**跨线携带** | A03 合并前 D04 必须先合；D04 若改动该文件需人工对账 | 合并时 `git diff origin/main -- backend/alembic/versions/0217_session_usage_execution_id.py backend/app/domain/models.py` 必查 |
| **G6** | `alembic check` 在本分支**报既有漂移**（`procurement_chase_*` / `entity_mapping` FK / `feature_definition` 等） | 与本包**无关**（本包两张表零漂移） | 既有漂移另包处理；本包已核 `evidence` / `claim_evidence` / `session_token_usage` **无漂移** |
| **G7** | 本轮**未跑**端到端 NL2SQL 真实链路（A05 域） | 覆盖率分母是**结构性**口径，非业务准确率 | `coverage-denominator.json` 的 `caveats` 已声明 |
