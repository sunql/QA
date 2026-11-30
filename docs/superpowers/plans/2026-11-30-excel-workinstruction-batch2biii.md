# 批 2b-iii-a：Excel 作业指导书基础设施 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 绘图/媒体提取（worker 内标准库 DrawingML 解析）+ 四契约表 + 图片 OCR 与 XLS 转换 sidecar 端点 + 五样本入仓与逐样本提取验收。

**Architecture:** worker 内标准库（zipfile+ElementTree）解析 xlsx 包内 DrawingML，媒体字节哈希命名存 MinIO；四张契约表（graphic_evidence/graphic_relation/process_step/inspection_item）迁移落地，本批只填 graphic_evidence；sidecar 加 `/ocr-image` 与 `/convert-xls`（LibreOffice 进引擎镜像）；五样本入仓后逐样本提取对照 V0.2 §1 适配结论。

**Tech Stack:** 标准库 zipfile/ElementTree（绘图解析）+ openpyxl/xlrd（网格，已有）+ FastAPI（sidecar 扩展）+ LibreOffice（sidecar 镜像内）+ 真实 PG。

**Spec:** `docs/superpowers/specs/2026-11-30-excel-workinstruction-batch2biii-design.md`

## Global Constraints

- **迁移 `0182`+`0183`**（或合并单迁移——实现时定，报告说明）：四张契约表全部 RESTRICT FK 挂 version/parse_run；删除序遵守批 2a 红线（新表先于 version 删除）；downgrade 对称；ORM⇄迁移逐字一致
- **graphic_evidence 字段**（V0.2 §5 逐字段）：version_id/parse_run_id/sheet_name/cell_range/object_id/anchor_type(one_cell|two_cell|absolute)/page_coords JSONB/object_role/media_key/preview_key/source_type(native_xlsx|converted_xls|ocr)/confirmation_status(默认 AUTO)/media_sha256/media_size
- **graphic_relation**：version_id/step_block_id(FK document_block)/figure_no/evidence_id(FK)/role/match_basis/review_status(CANDIDATE|CONFIRMED|REJECTED)——本批建表不填充
- **process_step / inspection_item**：V0.2 §5 逐字段（原始值与规范化值双列）；本批建表不填充
- **预算（config 键）**：`PARSE_MEDIA_MAX_OBJECTS=200`、`PARSE_MEDIA_TOTAL_MAX_BYTES=104857600`、`PARSE_MEDIA_SINGLE_MAX_BYTES=20971520`、`PARSE_CONVERT_TIMEOUT_S=300`
- **媒体存储**：MinIO `media/` 前缀、SHA-256 哈希命名；**同一媒体多处放置 = 多条 evidence 行指向同一 media_key**（FX11 结论）；媒体哈希重复不重复存字节
- **绘图提取**：worker 内标准库（zipfile+ElementTree）；`page` 语义 = **工作表序号**（V0.2 §7「不能把 PDF 页数当成业务文档页数」）；隐藏表默认不提取（warning）；`source_type ∈ {native_xlsx, converted_xls, ocr}`
- **XLS 双轨**：LibreOffice headless 转换在 **sidecar 内**（`/convert-xls`，禁用宏和外链）；转换件走原生提取路径（`source_type=converted_xls`）；原件 .xls 另存 MinIO + 预览另存
- **图片 OCR**：sidecar `/ocr-image`（复用已装 paddle/tesseract）；文本进证据（`source_type=ocr` 的文本补充）；视觉判断候选不在本批
- **sidecar 扩展约束**：LibreOffice 进 sidecar 镜像（镜像增大属预期）；新端点契约测试经 backend venv 运行；backend 依赖冻结
- **五样本**：用户脱敏后提供；入仓 `backend/scripts/eval/samples/`（金标准资产）；**样本未到手时机制验收用合成 fixture，样本验收标记待补**——不阻塞前四个任务
- `PARSE_ENGINE_URL` 空语义不变；A5 原 golden 回归不退步；无前端改动；QA-System 内部标识不动
- 真实 PG（`TEST_DATABASE_URL` → `qa_metadata_test_sdd:5433`，`TEST_NEO4J_URI=bolt://localhost:7688`）；`camelCase` 函数、`UPPER_SNAKE_CASE` 常量；fail-fast；单文件 ≤800 行；ruff 只查改动文件；禁新增 backend 依赖（sidecar requirements 可加）
- 基线红不算：catalog 2 匿名 403、ruff B008/document_parser 8 错、alembic check 3 红、`test_orm_check_constraints` 3 红

## 文件结构图

```
backend/
  app/domain/document_pipeline_models.py   # + 四契约表模型
  alembic/versions/0182_.../0183_...       # 契约表迁移
  app/config.py                            # + 4 个媒体预算键
  app/services/drawing_extractor.py        # 新：DrawingML 解析（标准库）
  app/services/graphic_persistence.py      # 新：媒体→MinIO + evidence 落表
  app/workers/document_worker.py           # PARSE 段接线（xlsx/xls 时提取）
  docker/parse_engine/main.py              # + /ocr-image /convert-xls
  docker/parse_engine/requirements.txt     # + LibreOffice（或镜像层 apt）
  docker/Dockerfile.parse-engine           # + LibreOffice 安装
docker/
  Dockerfile.parse-engine                  # 更新
scripts/eval/samples/                      # 五样本入仓（用户提供后）
docs/UI/smoke-checklist-v1.md              # 不动
Harness/wiki/document-pipeline.md          # Task 5 后回填
```

---

### Task 1: 四契约表模型 + 迁移

**Files:**
- Modify: `backend/app/domain/document_pipeline_models.py`（+4 模型）
- Create: `backend/alembic/versions/0182_graphic_evidence.py`、`0183_workinstruction_tables.py`（或合并单迁移——实现时定并报告）
- Test: `backend/app/tests/unit/test_document_pipeline_models.py`（追加）、`backend/app/tests/integration/test_workinstruction_migration.py`（新建）

**Interfaces:**
- Produces: ORM `GraphicEvidence` / `GraphicRelation` / `ProcessStep` / `InspectionItem`（字段见 spec §数据模型）；Task 3 落表、Task 4 填 evidence

- [ ] **Step 1: 写失败测试**（字段集契约断言，照 `test_document_pipeline_models.py` 既有模式）
- [ ] **Step 2: RED** → **Step 3: 实现**（时间列/server_default 照 0181 惯例逐字复制；`confirmation_status`/`review_status` CHECK 钉枚举）→ **Step 4: round-trip + `alembic check` 无新 drift**
- [ ] **Step 5: Commit**

```bash
git add backend/app/domain/document_pipeline_models.py backend/alembic/versions/ \
  backend/app/tests/unit/test_document_pipeline_models.py backend/app/tests/integration/test_workinstruction_migration.py
git commit -m "feat(eval): 迁移 0182/0183 —— 作业指导书四契约表"
```

---

### Task 2: 绘图提取器 `drawing_extractor.py`

**Files:**
- Create: `backend/app/services/drawing_extractor.py`
- Test: `backend/app/tests/unit/test_drawing_extractor.py`（新建——合成 fixture 现场构造）

**Interfaces:**
- Consumes: 标准库 zipfile/ElementTree；openpyxl 写 fixture
- Produces:
  - `@dataclass(frozen=True) class ExtractedMedia: media_bytes: bytes; media_sha256: str; media_size: int; suggested_ext: str`
  - `@dataclass(frozen=True) class ExtractedGraphic: sheet_index: int; sheet_name: str; cell_range: str; anchor_type: str; object_id: str | None; page_coords: dict; object_role: str; text_fragments: list[str]; media_sha256: str | None`
  - `@dataclass(frozen=True) class DrawingExtraction: graphics: list[ExtractedGraphic]; media: list[ExtractedMedia]; warnings: list[str]`
  - `extractDrawings(xlsx_bytes: bytes, *, maxObjects: int, maxTotalBytes: int, maxSingleBytes: int) -> DrawingExtraction`

- [ ] **Step 1: 写失败测试**（合成 xlsx：openpyxl `ws.add_image` 放 2 张图（PIL/手工 PNG 字节），再用 zipfile 手工注入 DrawingML 变体——单锚点/双锚点 editAs/图形文字/组合/连线各一）：
  - 锚点解析：twoCellAnchor 的 from/to 单元格+偏移 → cell_range/coords
  - 图形文字：`xdr:sp` 内 `a:t` 收集为 text_fragments
  - 组合/连线：object_role 记录（`grpSp`/`cxnSp`）
  - 媒体提取：`a:blip r:embed` → 关系 → media 字节 + SHA-256
  - 预算：>maxObjects 截断 + warning；单媒体超限跳过；总超限停止
  - 隐藏表：不提取 + warning
- [ ] **Step 2: RED** → **Step 3: 实现**（zipfile 读 `xl/drawings/drawing*.xml` + `xl/worksheets/_rels/*` + `xl/media/*`；ElementTree 遍历 twoCellAnchor/oneCellAnchor/absoluteAnchor）→ **Step 4: GREEN**
- [ ] **Step 5: Commit**

```bash
git add backend/app/services/drawing_extractor.py backend/app/tests/unit/test_drawing_extractor.py
git commit -m "feat(eval): DrawingML 绘图提取器 —— 标准库解析 + 预算"
```

---

### Task 3: 媒体持久化 + Worker 接线

**Files:**
- Create: `backend/app/services/graphic_persistence.py`
- Modify: `backend/app/workers/document_worker.py`（PARSE 段：xlsx/xls 时调提取+落表）
- Modify: `backend/app/services/office_adapters.py`（若网格字段需补：visible/printArea 进 locator）
- Test: `backend/app/tests/integration/test_graphic_persistence.py`（新建——真实 PG + MinIO fake）

**Interfaces:**
- Consumes: Task 1 四表 ORM；Task 2 `extractDrawings`；MinIO 基础设施（`putSourceObjectStream` 或专用 bucket 前缀）
- Produces: `persistGraphics(session, *, versionId, parseRunId, extraction: DrawingExtraction, sourceType: str) -> int`（evidence 行数）；worker PARSE 段对 xlsx/xls mime 调用

- [ ] **Step 1: 写失败测试**（真实 PG + MinIO fake：合成 xlsx → extractDrawings → persistGraphics ⇒ evidence 行数/media_key 落库/MinIO 对象存在/SHA-256 正确；预算超限路径）
- [ ] **Step 2: RED** → **Step 3: 实现**（媒体 MinIO 落盘 `media/{sha256}.{ext}` 哈希命名——重复哈希跳过存储但 evidence 照建；evidence 行 `source_type=native_xlsx`；`run.engine` 不动）→ **Step 4: GREEN + 回归**（worker/parse 套件）
- [ ] **Step 5: Commit**

```bash
git add backend/app/services/graphic_persistence.py backend/app/services/office_adapters.py \
  backend/app/workers/document_worker.py backend/app/tests/integration/test_graphic_persistence.py
git commit -m "feat(eval): 绘图/媒体提取落表 —— graphic_evidence + MinIO 哈希存储"
```

---

### Task 4: sidecar `/ocr-image` + `/convert-xls`

**Files:**
- Modify: `docker/parse_engine/main.py`、`docker/parse_engine/test_parse_engine.py`、`docker/parse_engine/requirements.txt`（如需）、`docker/Dockerfile.parse-engine`（+ LibreOffice apt 安装）
- Test: sidecar 契约测试（backend venv 运行）

**Interfaces:**
- Produces:
  - `POST /ocr-image {image_b64, lang?}` → `{"text": str, "engine": str, "ms": int}`（单图 20s 超时 ⇒ `{"text": "", "error": "timeout"}`）
  - `POST /convert-xls {xls_b64}` → `{"xlsx_b64": str, "warnings": [...]}`（300s 超时 ⇒ 500；宏禁用——LibreOffice 转换天然不执行宏）
- [ ] **Step 1: 契约测试先写**（mock 引擎/转换器：契约字段/超时/超限 413/非法输入 400）→ **Step 2: RED** → **Step 3: 实现**（OCR 复用已装 paddle/tesseract 图片路径；转换 = subprocess LibreOffice headless + 临时目录 + 结果读回）→ **Step 4: GREEN**
- [ ] **Step 5: 镜像重建 + 真实冒烟**（后台构建；两端点用真实文件各冒烟一次）
- [ ] **Step 6: Commit**

```bash
git add docker/parse_engine/ docker/Dockerfile.parse-engine
git commit -m "feat(parse-engine): /ocr-image + /convert-xls —— 图片 OCR 与 XLS 转换端点"
```

---

### Task 5: 五样本入仓 + 逐样本提取验收 + 收尾

**Files:**
- Create: `backend/scripts/eval/samples/`（用户提供，脱敏后入仓）、`backend/scripts/eval/sample_report.py`（逐样本提取对照脚本）或并入 run_eval
- Modify: `Harness/wiki/document-pipeline.md`（引擎节回填）
- Test: 五样本逐样本提取（真实栈）

**Interfaces:**
- Consumes: Task 2/3/4 全部
- Produces: 五样本逐样本提取对照表（对照 V0.2 §1 适配结论：冲压 740 合并区/33 图片；P145 64/19；FX11 8/17；E245 14/22；装配包装 BIFF8 9 表/转换件 72 图片对象）

- [ ] **Step 1: 样本入仓**——用户提供文件放入 `backend/scripts/eval/samples/`（含脱敏检查：确认无真实人名/供应商敏感信息——列出文件供用户确认）；**样本未到手 ⇒ 本步改为机制验收收尾并在 report 标注「样本验收待补」**，前四任务照常
- [ ] **Step 2: 逐样本提取**（真实栈：seed-corpus 扩展或独立脚本——`--seed-samples` 或直接 ingestDocument；对照表：合并区数/图片数/媒体数/锚点类型分布/OCR 文本抽样）
- [ ] **Step 3: 对照 V0.2 §1**（五样本适配结论逐项核对，偏差列清单——740 合并区等数字为 V0.2 作者实测，允许环境差异但需解释）
- [ ] **Step 4: A5 回归**（原 golden `--run` 不退步）+ **机制验收收尾**（合成 fixture 全链路一遍）
- [ ] **Step 5: wiki 回填** + Commit

```bash
git add backend/scripts/eval/samples/ backend/scripts/eval/ Harness/wiki/document-pipeline.md
git commit -m "feat(eval): 五样本入仓与逐样本提取验收 + wiki 回填"
```

---

## 验证清单

- [ ] 迁移 round-trip + `alembic check` 无新 drift
- [ ] 绘图提取单测全绿（锚点/文字/组合/连线/媒体/预算/隐藏表）
- [ ] graphic_persistence 真实 PG + MinIO fake 全链路
- [ ] sidecar 契约测试 + 镜像重建 + 两新端点真实冒烟
- [ ] 五样本逐样本提取对照表（或机制验收 + 样本待补标注）
- [ ] A5 原 golden `--run` 不退步
- [ ] ruff 只查改动文件；`document_worker.py` 行数注意（894 行基线——提取逻辑放独立模块不进 worker）

## 明确不做（2b-iii-b/c 及后续）

三版式模板关联与图文关联算法、复核问题代码与复核 UI、确认状态机（本批恒 AUTO）、
图片视觉判断候选、Milvus 工步/缺陷片段与问答闭环、OFD/印章、B4 去重、
BIFF8 原生绘图提取器（转换+预览双轨已覆盖，原生提取器是「必要时补用」的后续项）。

## 关键陷阱（写给实现者）

1. **媒体重复放置 = 多行 evidence 指向同一 media_key**（FX11 结论：媒体可复用，放置分别记录）——存储去重但证据不去重。
2. **`page` 语义 = 工作表序号**，不是打印页（V0.2 §7：PDF 页数 ≠ 业务文档页数）。
3. **DrawingML 命名空间**：`xdr:` 与 `a:` 前缀——ElementTree 需显式 namespace map；rel 文件指向 media 用 `r:embed` 关系 ID 解析。
4. **openpyxl 生成的 fixture 不含 DrawingML**——绘图 fixture 必须手工注入 XML（zipfile 级操作），或用 LibreOffice 给合成 xlsx 加图片后读回。
5. **LibreOffice 进 sidecar 镜像使镜像 +400MB+**——分层优化（apt 层在后、模型层在前）让代码改动不触发重装。
6. **预算四层（对象数/总大小/单媒体/时长）都在 extractor 侧实现**——sidecar 的 OCR/转换超时独立。
7. **样本脱敏**：入仓前列出文件供用户确认；样本含真实供应商/产品信息，脱敏责任在提供方，但入仓前要有一次性检查清单。
8. **`document_worker.py` 894 行**——提取接线放 `graphic_persistence.py`，worker 只加调用点（避免超限恶化）。
