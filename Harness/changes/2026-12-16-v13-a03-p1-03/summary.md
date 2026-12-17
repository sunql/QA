# A03 · P1-03 逐结论证据与原文回查 —— 总结（summary）

> 2026-12-17 · 分支 `feat/v13-a03-p1-03`（基点 `origin/main` @ `b44d1f59`）
> 代码提交：`be61b3fa`（代码）+ `8391549c`（回退演练）
> 专用测试库 `qa_metadata_test_v13a03`（5433，alembic head `0218`）· Milvus 逻辑库 `qa_v13a03`

---

## 1. 一句话

此前「一条结论引用了哪份原件的哪一段」**在库里记不下来**（文档证据根本没有
落库形态；坐标系只写在注释里；引用复核只看文档不看版本）⇒ 本包引入
**证据信封 v1**（资产 / 版本 / 片段 / 原件指针 / 定位符）、把**绑定**记上
执行号与步骤号、给**按绑定版本回查原件**一个可判定的端点，并用**七组样例**
逐条回查取证（含固定采购样例：A 组织逾期 **2 行 60 件**，D4 单列，D5 不入 A）。

---

## 2. 改了什么（文件 + 符号）

| 文件 | 改动 |
|---|---|
| `backend/alembic/versions/0218_evidence_envelope_binding.py`（新） | `evidence` 加 6 列（`asset_id` / `version_id` / `segment_id` / `original_pointer` / `step_id` / `locator`）+ 2 个部分索引；`claim_evidence` 加 `execution_id` / `step_id` + 1 个部分索引。**只加列、不回填** |
| `backend/app/services/document_evidence_service.py`（新） | 证据信封 v1（`buildDocumentEvidenceEnvelope`）、定位符构造（`buildBlockLocator` / `buildGraphicLocator`）、定位符解析（`resolveLocatorForBlocks`）、落库（`persistDocumentEvidence`）、回查目标（`resolveEvidenceTarget` / `evidenceTargetFromRow`） |
| `backend/app/services/citation_target_service.py`（新） | 引用回查判定：`resolved` / `no_version` / `unknown_version`；`citationVersionId` 归一（不猜） |
| `backend/app/services/claim_evidence_service.py` | `bindClaimEvidence` 增 `executionId` / `stepId`；新增 `buildClaimMap`（`claim-map-v1`）；`CLAIM_MAP_CONTRACT` |
| `backend/app/services/evidence_record_service.py` | 新增 `peekStepId`；SQL / 指标证据落 `step_id` |
| `backend/app/services/history_visibility.py` | `_citationsUnverifiable` 增版本维复核（`_citationVersionsUnverifiable`） |
| `backend/app/api/v1/evidences.py` | 新增 `GET /api/v1/evidences/{evidence_id}/target`（按证据绑定版本回查） |
| `backend/app/domain/wiki_models.py` | `Evidence` / `ClaimEvidence` 的 8 个新列 + 3 个索引（ORM↔迁移一致） |
| `backend/app/domain/wiki_schemas.py` | `EvidenceRead` 加 7 个字段；新增 `EvidenceTargetRead` |
| `backend/app/domain/models.py` | **逐字携带** D04 的 `SessionTokenUsage.execution_id`（迁移 0217 的 ORM 对应） |
| `backend/app/tests/_p103_v13_a03_support.py`（新） | 两版合同/送货表夹具（真值页码 3 / 页签 `送货表` / 单元格 `A1:D3`）、结论、用户、版本清理 |
| `backend/app/tests/unit/test_p103_v13_a03_locator.py`（新，10 例） | 定位符与信封（纯函数） |
| `backend/app/tests/integration/test_p103_v13_a03_claim_map.py`（新，6 例） | A03.01 |
| `backend/app/tests/integration/test_p103_v13_a03_evidence_envelope.py`（新，8 例） | A03.02 |
| `backend/app/tests/integration/test_p103_v13_a03_citation_target.py`（新，13 例） | A03.03 |
| `backend/app/tests/integration/test_p103_v13_a03_samples.py`（新，10 例） | A03.04 七组 + 产物落盘 |
| `backend/app/tests/integration/test_p103_v13_a03_rollback.py`（新，4 例） | 回退演练 |
| `frontend/src/components/documents/DocumentQaCitationList.tsx` | 无版本维度的引用显式打「版本未知」徽标；修正过时注释（302 保留 versionId） |
| `frontend/src/i18n/{zh-CN,en-US}.ts` | 两个新键（双语键集一致） |
| `frontend/src/tests/DocumentQaCitation.test.tsx` | +1 例（版本未知徽标） |

**未改**：`execution_context` / `execution_recorder`（A02）、`policy_decision_recorder`、
`citation_anchor`、`document_source_service`、`document_block` / `graphic_evidence` /
`document_version` 模型、Office 适配器（B02）、PDF 解析（C01）、权限判定（D 线）。

---

## 3. 复用了什么

`execution_context.ExecutionContext`（`executionId` / `stepId`）·
`execution_recorder` · `policy_decision_recorder.stepDependencyScope` ·
`claim_evidence`（0211 多对多 + 7 个原因码）· `evidence_record_service`
（SQL/指标落库与 best-effort 语义）· `citation_anchor`（引用侧归一）·
`document_source_service`（版本化取件 403/404/503）· `history_visibility`
（文档级复核 + 逐步依赖）· `document_block.locator`（页框/页签/单元格/图片哈希）·
`graphic_evidence`（图片哈希 + 引用锚点）· `document_version.source_key`（原件指针）·
`scripts/eval/fusion/procurement_fixture`（冻结采购真值 D1–D7）。

---

## 4. 实测（详见 `verification.md`）

| 集合 | 结果 | 退出码 |
|---|---|---|
| 起始套件（任务书 §5） | **23 passed** | 0 |
| A03 六个新套件 | **51 例全绿**（单跑五套件 47 passed） | 0 |
| A03 + P1-03 既有回归 | **123 passed in 86.82s** | 0 |
| 证据 / 引用 / 历史可见性回归 | **107 passed in 103.96s** | 0 |
| 前端引用卡 | **8 passed** | 0 |
| 前端 i18n 双语键集 | **93 passed** | 0 |
| `tsc -b` | 通过 | 0 |
| `alembic upgrade head`（0216→0217→0218） | 通过 | 0 |
| 回退演练 | **4 passed** | 0 |

⚠️ `alembic check` 报的既有漂移（`procurement_chase_*` / `entity_mapping` FK 等）
**与本包无关**：本包两张表零漂移。

---

## 5. 交接物（→ A05 / D06）

| 文件 | 内容 | 消费方 |
|---|---|---|
| `evidence-schema.md` | **证据 schema**：列级契约、定位符口径、坐标系常量、信封形状、claim-map 契约、回查状态机、兼容性红线 | **A05**（口径）/ **D06**（历史交付） |
| `claim-map.jsonl` | 逐「结论 × 证据」映射（`claim-map-v1`）：角色 + 证据信封（资产/版本/片段/原件指针/定位符/执行号/步骤号） | **A05**（逐条引用核对） |
| `locator-check.csv` | 七组样例的逐条定位符台账（22 列：定位符类型/页码/坐标系/页框/页签/单元格/图片哈希/锚点/可定位与否/原因） | **A05**（覆盖率）/ **D06** |
| `coverage-denominator.json` | **覆盖率分母**（7 组 / 已定位 6 / 不可定位 1）+ **无法定位原因**（S7 撤权）+ 口径 caveats | **A05**（必读） |
| `baseline.md` / `design.md` / `tasks.md` / `verification.md` / `rollback.md` | 六件套 | 负责人 / D07 |

---

## 6. 未解除阻塞 / 待决

| 编号 | 问题 | 处置 |
|---|---|---|
| G1 | 导出 PDF 整体丢弃引用（无 citations 字段） | 已钉住现状；补齐需动 `pdf_export_service` 排版契约 ⇒ **另包** |
| G2 | 「撤权后截图不可读」未单独取证 | 需接文档缩略图/预览缓存通道 |
| G3 | 采购知识检索证据无文档版本（`sourceRef` 只有 `documentId`） | 属 P1-09/A04 ⇒ **不越界**；前端已标「版本未知」 |
| G4 | v1 检索态（默认配置）引用无版本维度 | 已显式标注；根治需切 v2 向量（B01/B03 域） |
| G5 | 迁移 0217 **跨线携带**（D04 的） | **D04 必须先合**；合并时必查 `git diff origin/main -- backend/alembic/versions/0217_session_usage_execution_id.py backend/app/domain/models.py` |
| G6 | `alembic check` 既有漂移 | 与本包无关，另包处理 |
| G7 | 未跑端到端 NL2SQL 真实链路 | 属 A05 域；本包覆盖率分母是**结构性**口径（已在 `caveats` 声明） |

---

## 7. 能否交接 / 能否验收 / 是否可启用

| 判定 | 结论 | 依据 |
|---|---|---|
| **能否交接** | **可以** | 六件套 + 三份专项文件齐备；口径、字段、契约、复跑命令自洽；接收方 A05 / D06 的消费点已写明 |
| **能否验收** | **可以（包内范围）** | A03.01–A03.04 全部达成并有可重放判据；验收矩阵 C01–C07 / X01–X03 / V13-01 / V13-02 逐项绑定到自动化节点（状态见 `tasks.md` §2）。**未包含**：端到端 NL2SQL 真实跑分（A05）、导出内嵌引用（G1）、截图不可读（G2）、真实业务语料覆盖率 |
| **是否可启用** | **不可启用（生产）** | ① 未部署生产、未放行；② 合并顺序有依赖（**D04 先合**，G5）；③ 依赖 D06 / B03 的交接物未回；④ 生产凭据与灰度信息**无核查结果** ⇒ 不做生产放行结论。**代码可在合并后于测试环境启用**（新面为加性、默认可停用、回退不删数据） |

---

## 8. 复跑命令

```bash
# 环境（隔离库 / 测试 Neo4j / 隔离 Milvus 逻辑库）
source /tmp/a03_env.sh

cd backend
uv sync --frozen --extra dev
.venv/bin/python -m alembic upgrade head          # 0216 → 0217 → 0218

python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_p103_v13_a03_locator.py \
  app/tests/integration/test_p103_v13_a03_claim_map.py \
  app/tests/integration/test_p103_v13_a03_evidence_envelope.py \
  app/tests/integration/test_p103_v13_a03_citation_target.py \
  app/tests/integration/test_p103_v13_a03_samples.py \
  app/tests/integration/test_p103_v13_a03_rollback.py

# 产物重生成
P103_V13_A03_EVIDENCE_DIR="$PWD/../Harness/changes/2026-12-16-v13-a03-p1-03" \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_p103_v13_a03_samples.py -k emit

cd ../frontend && node_modules/.bin/vitest run src/tests/DocumentQaCitation.test.tsx
```
