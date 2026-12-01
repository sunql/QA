# 批 2b-iii-b：模板关联 + 图文关联 + 复核 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 声明式模板配置 + Worker 自动关联管线（parseProfile=WORK_INSTRUCTION）+ 问题代码 + 复核 API 与最小复核页，五真实样本金标准验收。

**Architecture:** `workbook_association.py` 纯函数层（模板识别打分 + 逐版式关联提取）；`workbook_template`/`workbook_issue` 两表；Worker PARSE 段 WORK_INSTRUCTION 时自动跑关联落 CANDIDATE；复核 API（CAS）+ 最小复核页左右对照。前置两项：worker BIFF8 转换接线（解除 .xls 阻塞门）+ offline-profile 收编。

**Tech Stack:** openpyxl/xlrd/python-docx（已有）；标准库 ElementTree（合并区）；真实 PG；React/TS + vitest。

**Spec:** `docs/superpowers/specs/2026-12-01-workinstruction-association-batch2biiib-design.md`

## Global Constraints

- **零迁移新列**（`workbook_template`/`workbook_issue` 两张新表 + graphic_evidence 等 0182/0183 已钉全量枚举；`workbook_template` 种子随迁移 INSERT insert-if-absent）
- **迁移 0185**（workbook_template + 三版式种子 + workbook_issue）`down_revision = "0184"`；CHECK 钉枚举；ORM⇄迁移逐字一致；round-trip
- **声明式模板规格**（JSONB）：`locate_phrases`（定位词组列表）、`column_map`（列名→契约字段映射，含容量/频次拆分）、`step_band_rule`（步骤编号列+合并范围→父工步行带）、`figure_pattern`（图号正则，默认 `图\d+`）——三版式种子：stamping/injection/assembly_packaging（V0.2 §4.1-4.3 定位词组）
- **Worker 自动关联**：parseProfile=WORK_INSTRUCTION 的 xlsx/xls ⇒ 网格/绘图落表后自动跑关联；关联失败/低置信 ⇒ 仍落 CANDIDATE + 问题代码（不阻塞管线）；AUTO/无 profile ⇒ 不跑
- **复核确认链**：relation CONFIRMED ⇒ 对应 evidence `confirmation_status=CONFIRMED`；REJECTED ⇒ evidence REJECTED；CANDIDATE 不参与 2b-iii-c Milvus 片段（边界注释）
- **问题代码五类**：`MISSING_FIELD`/`IMAGE_MISMATCH`/`PARAM_CONFLICT`/`POSSIBLE_MISSING_PAGE`/`DUPLICATE_PAGE`（CHECK 钉住）；逐条可 RESOLVED
- **复核 API ACL**：决策类（confirm/reject/resolve）= admin；查看 = 密级权限（service.getDocument）；CAS expectedRevision 不匹配 ⇒ 409
- **前置 F-p1（BIFF8）**：.xls ⇒ sidecar `/convert-xls` → 转换件走全部既有路径（`source_type=converted_xls`）→ 原件 .xls 另存 MinIO；补 `graphic_persistence.py:194` 误导注释
- **前置 F-p2（offline-profile）**：`build_offline_images.py` 按 profile 收编 `qa-parse-engine:latest` 或 compose 显式 image 名路径；修正 compose 误导注释
- **图片 OCR 文本接线**：媒体 → sidecar `/ocr-image` → 文本写入 `graphic_evidence.extracted_text`（OCR 前缀区分），管线内每媒体一次（预算内）
- **五样本金标准验收**：001 stamping / 002-004 injection / 005 assembly_packaging 识别正确；E245 重复图5 = 多行共存；OP30/OP35 重复页码 ⇒ DUPLICATE_PAGE；P145 称重频次 ⇒ PARAM_CONFLICT
- A5 回归不退步；无前端框架变化（复核页=独立路由页 `/documents/workbook-review/:catalogId`，Task 6 Files 钉死 `App.tsx` + route；面板视觉沿用批 1 抽屉的左右对照风格——2026-12-01 审查裁决：brief 的 Files 覆盖设计稿「抽屉」措辞）；TS strict 无 any 不用 `.at()`；backend 依赖冻结（模板配置是数据不是依赖）
- 真实 PG（`TEST_DATABASE_URL` → `qa_metadata_test_sdd:5433`，`TEST_NEO4J_URI=bolt://localhost:7688`）；`camelCase` 函数、`UPPER_SNAKE_CASE` 常量；fail-fast；单文件 ≤800 行；ruff 只查改动文件
- 基线红不算：catalog 2 匿名 403、ruff B008/document_parser 8、alembic check 3 红、`test_orm_check_constraints` 3 红、`documents.py` 1044 行/document_worker 893 行（既有轨迹，不恶化即可）

## 文件结构图

```
backend/
  app/services/workbook_association.py    # 新：模板识别 + 逐版式关联提取（纯函数核心）
  app/services/workbook_persistence.py    # 新：关联结果落表（steps/inspections/relations/issues）
  app/services/workbook_review.py         # 新：复核服务层（CAS 状态机）
  app/api/v1/workbook_review.py           # 新：复核路由（双注册）
  alembic/versions/0185_workbook_templates.py
  app/services/parse_engine_client.py     # + convertXls() 客户端方法（已有端点，加 client 封装）
  backend/scripts/build_offline_images.py # + profile 收编
backend/scripts/eval/ ...                 # 验收对照
frontend/
  src/api/workbookReview.ts               # 新
  src/pages/WorkInstructionReviewPage.tsx # 新：复核页
  src/App.tsx                             # + route
  src/i18n/*                              # + 键
  src/tests/WorkInstructionReview.test.tsx
```

---

### Task 1: 前置两项（BIFF8 接线 + offline-profile）

**Files:**
- Modify: `backend/app/services/parse_engine_client.py`（+ `convertXls(xlsBytes, *, timeoutS) -> bytes`）
- Modify: `backend/app/services/graphic_persistence.py`（spreadsheet 管线：.xls 分支先转换；`:194` 注释修正）
- Modify: `backend/scripts/build_offline_images.py`（profile 收编）
- Test: `backend/app/tests/unit/test_parse_engine_client.py`（追加）、`backend/app/tests/integration/test_workinstruction_biff8.py`（新建）

**Interfaces:**
- Consumes: sidecar `POST /convert-xls {xls_b64}` → `{xlsx_b64, warnings}`（Task 2b-iii-a 已有端点）；`persistSpreadsheetGraphics`（graphic_persistence，现位置）
- Produces: `.xls` 上传 ⇒ 生产管线产出 converted_xls 绘图证据（`.xls 生产可用` 阻塞门解除）；offline 打包含 `qa-parse-engine:latest`

- [ ] **Step 1: 写失败测试**：
  - client 单测：`convertXls` mock HTTP 200 ⇒ 返回 xlsx 字节；500 ⇒ `EngineUnavailableError`
  - 集成：upload-async(.xls, WORK_INSTRUCTION) ⇒ worker 消费 ⇒ `graphic_evidence.source_type=converted_xls` 有行（不再 0）+ 原件 .xls 在 MinIO
- [ ] **Step 2: RED** → **Step 3: 实现**（管线 .xls 分支：`content` → sidecar `convertXls` → 转换件走 extractDrawings+persist；原始 .xls bytes 另存 MinIO `media/orig/`；`graphic_persistence.py:194` 注释改为「转换由 worker 管线 sidecar 完成」；build_offline_images 收编逻辑——读该文件现状后选择 compose `config --images --profile parse-engine` 或按 image 名直接加入清单）→ **Step 4: GREEN**（.xls 端到端断言 + offline 打包测试若存在）
- [ ] **Step 5: Commit**

```bash
git add backend/app/services/parse_engine_client.py backend/app/services/graphic_persistence.py \
  backend/scripts/build_offline_images.py backend/app/tests/
git commit -m "feat(eval): BIFF8 转换接线 + offline-profile 收编（.xls 生产可用）"
```

---

### Task 2: `workbook_template` + `workbook_issue` 模型 + 迁移 + 三版式种子

**Files:**
- Modify: `backend/app/domain/document_pipeline_models.py`（+2 模型）
- Create: `backend/alembic/versions/0185_workbook_templates.py`
- Test: `backend/app/tests/unit/test_document_pipeline_models.py`（追加）、`backend/app/tests/integration/test_workbook_migration.py`（新建）

**Interfaces:**
- Produces: ORM `WorkbookTemplate`（id/template_key UNIQUE/template_name/locate_phrases JSONB/column_map JSONB/step_band_rule JSONB/figure_pattern/enabled）+ `WorkbookIssue`（id/version_id/parse_run_id/block_id 可空/issue_code CHECK 五类/detail JSONB/review_status OPEN|RESOLVED）；Task 3 关联层消费模板规格、Task 4 落 issue

- [ ] **Step 1: 写失败测试**（字段集契约 + 种子断言：迁移后 `WorkbookTemplate` 恰 3 行 stamping/injection/assembly_packaging + locate_phrases 非空 + round-trip 后种子仍在（insert-if-absent））
- [ ] **Step 2: RED** → **Step 3: 实现**（迁移 0185：两表 + CHECK（issue_code 五类、review_status OPEN|RESOLVED）+ 种子 INSERT（INSERT 后 SELECT 确认）→ downgrade drop 两表；种子数据按 V0.2 §4.1-4.3 定位词组逐字落：
  - stamping: `["作业顺序","图片说明","控制重点"]`
  - injection: `["操作步骤","制品常见缺陷"]`
  - assembly_packaging: `["工步内容","工序特性规范","控制方法","反应计划"]`）→ **Step 4: round-trip + 种子断言 + 无新 drift**
- [ ] **Step 5: Commit**

```bash
git add backend/app/domain/document_pipeline_models.py backend/alembic/versions/0185_workbook_templates.py \
  backend/app/tests/unit/test_document_pipeline_models.py backend/app/tests/integration/test_workbook_migration.py
git commit -m "feat(eval): workbook_template 声明式配置 + workbook_issue 问题代码 + 三版式种子"
```

---

### Task 3: `workbook_association.py` 模板识别 + 关联提取（纯函数核心）

**Files:**
- Create: `backend/app/services/workbook_association.py`
- Test: `backend/app/tests/unit/test_workbook_association.py`（新建）

**Interfaces:**
- Consumes: `WorkbookTemplate` 行（JSONB 规格）；网格块列表（批 2b-ii table_row/table 块形状：`locator.{sheet,cellRange}` + `text`）
- Produces:
  - `identifyTemplate(gridBlocks, templates: list[WorkbookTemplate]) -> AssociationResult`（frozen：`template: WorkbookTemplate | None, score: float, candidates: list[tuple[key, score]]`；最高分且 ≥ 阈值 0.6 且领先第二名 ⇒ 命中；多版式并列 ≥ 阈值 ⇒ 低置信；全低 ⇒ UNKNOWN）
  - `associateLayout(gridBlocks, template) -> AssociationExtract`（frozen：`steps: list[dict]`（process_step 字段 dict）、`inspections: list[dict]`、`relations: list[dict]`（step 块 id ↔ evidence id + figure_no + role + match_basis）、`issues: list[dict]`（五类问题代码））
  - 打分：表头/table_row 文本对 `locate_phrases` 命中率

- [ ] **Step 1: 写失败测试**（合成网格 fixture：按 V0.2 §4.1-4.3 结构构造三版式网格块 + 模板行）：
  - 三版式各自命中正确模板（打分 > 阈值）
  - 冲压行带：步骤编号 + 合并范围 → 父工步；前后对照图区 = 工序级证据
  - 注塑：步骤文字/绘图层「图N」→ relation 候选；E245 重复图5 = 多行共存不覆盖；一条 NG 多图
  - 装配包装：父工步 + 多条检验项；容量/频次拆字段；变更履历单独
  - 低置信/UNKNOWN/多版式并列边界
  - 问题代码：关键字段缺失 ⇒ MISSING_FIELD；图号无对应证据 ⇒ IMAGE_MISMATCH
- [ ] **Step 2: RED** → **Step 3: 实现**（纯函数，无 I/O；`identifyTemplate` 打分 = locate_phrases 命中率；`associateLayout` 按 `step_band_rule` 切行带 → steps/inspections，`figure_pattern` 扫描步骤文字与绘图块 → relations + issues）→ **Step 4: GREEN**
- [ ] **Step 5: Commit**

```bash
git add backend/app/services/workbook_association.py backend/app/tests/unit/test_workbook_association.py
git commit -m "feat(eval): 模板识别与关联提取纯函数层 —— 声明式规格驱动"
```

---

### Task 4: Worker 自动关联接线 + 关联结果落表

**Files:**
- Create: `backend/app/services/workbook_persistence.py`
- Modify: `backend/app/workers/document_worker.py`（PARSE 段：WORK_INSTRUCTION 分支接关联；worker 只加调用点，逻辑在 workbook_persistence/association）
- Modify: `backend/app/services/graphic_persistence.py`（如需 extracted_text 的 OCR 接线：媒体 → sidecar `/ocr-image` → extracted_text，管线内每媒体一次）
- Test: `backend/app/tests/integration/test_workinstruction_pipeline.py`（新建）

**Interfaces:**
- Consumes: Task 1 转换件；Task 2 模板行；Task 3 纯函数；批 2b-iii-a `persistGraphics`/`persistSpreadsheetGraphics`
- Produces: WORK_INSTRUCTION 上传 ⇒ 自动落 process_step/inspection_item/graphic_relation(CANDIDATE)/workbook_issue；AUTO ⇒ 不跑关联

- [ ] **Step 1: 写失败测试**（真实 PG；上传 WORK_INSTRUCTION xlsx（用五样本之一或合成 fixture）⇒ worker 消费 ⇒ DB 断言：process_step/inspection_item/graphic_relation(CANDIDATE)/workbook_issue 落行；AUTO 上传 ⇒ 无关联行；关联失败 ⇒ CANDIDATE + 问题代码不阻塞管线（SUCCEEDED job））
- [ ] **Step 2: RED** → **Step 3: 实现**（`workbook_persistence.py`：`persistAssociation(session, *, versionId, parseRunId, extract: AssociationExtract)`——落 process_step/inspection_item/graphic_relation(REVIEW CANDIDATE)/workbook_issue，幂等（重跑清旧 CANDIDATE 重生成，CONFIRMED 保留）；worker PARSE 段：`settings.parseProfile == "WORK_INSTRUCTION"` 且 mime xlsx/xls ⇒ 网格/绘图落表后调 identifyTemplate+associateLayout+persistAssociation；OCR 接线：媒体 → sidecar `/ocr-image` → extracted_text（预算内，失败 warning））→ **Step 4: GREEN + 回归**（AUTO 行为不变、PDF 不受影响）
- [ ] **Step 5: Commit**

```bash
git add backend/app/services/workbook_persistence.py backend/app/workers/document_worker.py \
  backend/app/services/graphic_persistence.py backend/app/tests/integration/test_workinstruction_pipeline.py
git commit -m "feat(eval): Worker 自动模板关联管线 —— WORK_INSTRUCTION 落 CANDIDATE + 问题代码"
```

---

### Task 5: 复核 API（CAS 状态机 + 批量 + reassign）

**Files:**
- Create: `backend/app/api/v1/workbook_review.py`、`backend/app/services/workbook_review.py`
- Modify: `backend/app/main.py`、`backend/app/tests/_testapp.py`（双注册）
- Test: `backend/app/tests/integration/test_workbook_review_api.py`（新建）

**Interfaces:**
- Consumes: Task 4 落的 CANDIDATE 行；批 2a CAS 模式（`expectedRevision` 不匹配 ⇒ 409）
- Produces:
  - `GET /documents/{id}/workbook/review` → `{template, issues, relations, evidence}`（查看 = 密级权限）
  - `POST /documents/{id}/workbook/review/relations/{relationId}/decision {action, expectedRevision?}` → admin；确认链同步 evidence
  - `POST .../issues/{issueId}/resolve` → admin；RESOLVED
  - `POST .../reassign-template {templateKey}` → admin；清旧 CANDIDATE 重生成（CONFIRMED 保留）
- [ ] **Step 1: 写失败测试**（真实 PG：候选清单/决策 CAS 409/确认链 evidence 同步/reassign 清旧重生成保留 CONFIRMED/ACL 403/404/批量）
- [ ] **Step 2: RED** → **Step 3: 实现**（服务层 `workbook_review.py`：`listReviewBundle/getRelationDecision/resolveIssue/reassignTemplate`——业务逻辑可单测；路由薄壳双注册）→ **Step 4: GREEN + 回归**
- [ ] **Step 5: Commit**

```bash
git add backend/app/api/v1/workbook_review.py backend/app/services/workbook_review.py \
  backend/app/main.py backend/app/tests/_testapp.py backend/app/tests/integration/test_workbook_review_api.py
git commit -m "feat(eval): 复核 API —— 候选清单/决策 CAS/问题关闭/模板重选"
```

---

### Task 6: 前端最小复核页

**Files:**
- Create: `frontend/src/api/workbookReview.ts`、`frontend/src/pages/WorkInstructionReviewPage.tsx`
- Modify: `frontend/src/App.tsx`（+ route）、`frontend/src/i18n/*`、DocumentsPage 详情入口（有 WORK_INSTRUCTION run 的文档显示）
- Test: `frontend/src/tests/WorkInstructionReview.test.tsx`（新建）

**Interfaces:**
- Consumes: Task 5 API
- Produces: `listWorkbookReview(catalogId)`、`decideRelation(catalogId, relationId, {action, expectedRevision?})`、`resolveIssue(catalogId, issueId)`、`reassignTemplate(catalogId, templateKey)` + 类型

- [ ] **Step 1: 写失败测试**（5 用例：候选清单渲染 + 问题代码高亮；确认 ⇒ evidence 同步刷新；拒绝 ⇒ REJECTED；UNKNOWN 模板提示 + 重选下拉；加载失败提示）→ **Step 2: RED** → **Step 3: 实现**（左右对照：左绘图对象（缩略图经授权预览或占位/单元格区间/匹配依据），右工步/检验项；逐条确认/拒绝 admin gating 照既有模式；问题代码红/黄高亮；≤400 行）→ **Step 4: GREEN + 全量**
- [ ] **Step 5: Commit**

```bash
git add frontend/src/api/workbookReview.ts frontend/src/pages/WorkInstructionReviewPage.tsx \
  frontend/src/App.tsx frontend/src/i18n/ frontend/src/tests/WorkInstructionReview.test.tsx
git commit -m "feat(eval-ui): 作业指导书最小复核页 —— 左右对照逐条确认"
```

---

### Task 6b: 五真实样本金标准验收（真实栈）

**Files:**
- Create: `backend/scripts/eval/sample_duel_report.py` 或扩展既有（五样本关联验收对照）
- Test: 逐样本 DB 断言（真实栈）

**Interfaces:**
- Consumes: 全管线（TASK 1-6）+ 五样本（`backend/scripts/eval/samples/`）

- [ ] **Step 1: 五样本经 upload-async（WORK_INSTRUCTION）⇒ worker 消费 ⇒ DB 断言逐样本**：
  - 001 stamping：识别正确；工步行带对照 V0.2 §4.1；前后对照图区工序级证据
  - 002-004 injection：图号↔步骤候选（E245 重复图5 = 两行共存）
  - 005 assembly_packaging（BIFF8 双轨）：父工步+多条检验项；OP30/OP35 ⇒ DUPLICATE_PAGE
  - 002 P145 称重频次 ⇒ PARAM_CONFLICT（V0.2 §1 点名）
- [ ] **Step 2: A5 回归 + 对照表入 report**
- [ ] **Step 3: Commit**（如有对照脚本）`feat(eval): 五样本金标准验收对照`

---

## 验证清单

- [ ] 迁移 0185 round-trip + 种子断言 + `alembic check` 无新 drift
- [ ] 关联纯函数单测全绿（三版式/边界/问题代码）
- [ ] BIFF8 端到端：.xls 上传 ⇒ converted_xls 证据有行（`.xls 生产可用` 解除）
- [ ] WORK_INSTRUCTION 全管线：自动关联落 CANDIDATE + 问题代码
- [ ] 复核 API：CAS/确认链/批量/reassign/ACL
- [ ] 前端：复核页 5 用例 + 全量 + tsc
- [ ] 五样本金标准验收对照表（识别/工步/检验项/图文/问题代码）
- [ ] A5 回归不退步；ruff 只查改动文件

## 明确不做（2b-iii-c 及后续）

Milvus 工步/缺陷/检验项片段与问答闭环、发布确认与业务生效日期校验、
LLM 辅助版式/字段识别、OFD/印章/邮件、完整复核工作台（批量队列/多文档/权限分级）、
BIFF8 原生绘图提取器、大表行段切块、CANDIDATE 自动过期。

## 关键陷阱（写给实现者）

1. **E245 重复图5 = 多行共存**：图号匹配不得覆盖/去重——多条 relation 各自 CANDIDATE。
2. **OP30/OP35 重复页码**：V0.2 §1 明确「不因重复页码合并」——按工序保留并提示核查（DUPLICATE_PAGE）。
3. **关系候选清旧留新**：reassign/重跑只清 CANDIDATE，CONFIRMED 永不动（复核人工判断优先于机器重跑）。
4. **document_worker.py 893 行**：WORK_INSTRUCTION 分支逻辑放 `workbook_persistence.py`，worker 只加调用点（Task 3 的 F1 教训——编排 helper 不进 worker）。
5. **`parseProfile` 取值链**：upload-async → intent.response_ref → worker 需从 intent 读 profile（2b-ii 实现里 worker 未读——Task 4 要接这条链，读 intent 的实现照批 2b-i 的 intent 查询模式）。
6. **五样本是真实业务文件**：验收断言对照 V0.2 §1 结构（表数/合并区量级），不做精确计数断言（工具差异）；问题代码断言对 V0.2 点名场景（P145 频次/E245 图5/OP30-35 页码）。
7. **复核确认链**：relation 状态翻转必须同步 evidence，同一事务。
8. **模板种子是数据不是代码**：定位词组调整 = UPDATE 行，不发版。
