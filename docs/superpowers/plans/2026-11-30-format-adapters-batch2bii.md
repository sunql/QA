# 批 2b-ii：Word/Excel/PPT 适配器通用层 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** DOCX/XLSX(XLS)/PPTX 三适配器升级到批 2a/2b-i 统一 JSON 形状（表格双表征、单元格定位、真实页号），`parseProfile` 参数落库，A5 语料扩展守护新适配器。

**Architecture:** 三适配器在 `document_parser.py` 内重写（统一 JSON 块形状：TextBlock 的 `block_type/table_data/section_path` 扩展字段）；Worker 端 `expandTableRows`（批 2b-i）对所有来源的 table 块统一展开——零迁移、零新依赖。Excel 按 V0.2 §3「原生网格」地基对齐（合并区域保留、单元格范围 locator、`parseProfile` 参数），作业指导书专项归 2b-iii。

**Tech Stack:** python-docx / openpyxl / xlrd / python-pptx（全部已在依赖）；真实 PG；vitest 不涉及（无前端）。

**Spec:** `docs/superpowers/specs/2026-11-30-format-adapters-batch2bii-design.md`

## Global Constraints

- **零迁移**：locator 自由形态 JSONB；`block_type` CHECK 已含 `('text','table','table_row')`（0179）；无新列
- **零新增 backend 依赖**：python-docx / openpyxl / xlrd / python-pptx / reportlab 全部已在
- **TextBlock 形状**（2b-i 已扩展）：`text, page_number, section_name, paragraph_no, block_type, table_data, bbox, section_path?` —— 新适配器经这些字段表达（`section_path` 若 2a 已有 JSONB 列则直接用；实现前先读 `document_pipeline_models.py` 确认，缺则**不加列**，把层级路径折叠进 `section_name`（"1.1 设备要求"）并 report——批 2a 的 `section_path` JSONB 列在 `document_block` 表上已存在则可用）
- **行级化边界**：sidecar/适配器出 `table` 块（含 `table_data`），Worker `expandTableRows` 统一展开 `table_row`（一套机制贯穿——不要在适配器里自己展开行）
- **Excel 行级化 + 截断**：每 sheet = 1 个 `table` 块（tableData 全表含 mergedRegions/truncated）+ 每行 1 个 `table_row` 文本块（「Sheet名 | 列名: 值 | …」）；>2000 行（`_MAX_EXCEL_ROWS_PER_SHEET`）⇒ 行级化截断 + table 块 `tableData.truncated=true`（明确标记不冒充）
- **Excel locator**：`locator = {sheet, cellRange: "A3:E3", rowStart, rowEnd, visible, printArea?}`（`locator` JSONB 自由形态）
- **合并单元格**：`mergedRegions` 原样保留进 tableData（2b-iii 模板关联的语义载体）；**值展开到左上角**（其余格空）
- **BIFF8 XLS**：xlrd 2.x（已在依赖）读值/合并区间（`merged_cells`）/sheet 名/可见性 → 与 XLSX 同一输出形状；公式缓存概念 = 存储值直读；绘图提取不在本批
- **raw fallback**：openpyxl 失败降级 `_parseXlsxRawFallback` 现状保留
- **Word 文档流顺序**：`document.element.body` 迭代（`w:p` 与 `w:tbl` 交错不丢序）；标题 `Heading N` → `section_path` 多级栈；图注/图片跳过记 report
- **PPT**：每页拆 标题块+正文块+表格块；`page_number = 幻灯片序号`（修正现状 None）；备注不取
- **`parseProfile`**：`upload-async` 可选 Form 字段（`AUTO`|`WORK_INSTRUCTION`，默认 AUTO），落 `document_upload_intent`；**worker 忽略**（2b-iii 消费）；旧 `/upload` 不加
- **A5 扩展**：Word 表格合同/真 xlsx/PPT 各 4-6 篇；用例继承 `validateAttributeUniqueness`（问题无 DOC-EVAL-/唯一标题）；Excel 用例 `expectedParagraphs`、PPT 用例 `expectedPages`；确定性 = 提取文本 + golden 比对（不比字节）
- **B3 不扩展**：`markBoilerplate` 仅 PDF
- 真实 PG（`TEST_DATABASE_URL` → `qa_metadata_test_sdd:5433`，`TEST_NEO4J_URI=bolt://localhost:7688`）；`camelCase` 函数、`UPPER_SNAKE_CASE` 常量；fail-fast；单文件 ≤800 行（`document_parser.py` 现 ~756 行 +8 既有 ruff 基线——**超限风险高，拆分策略见 Task 1**）；ruff 只查改动文件
- 基线红不算：catalog 2 匿名 403、ruff B008/document_parser 8 错、alembic check 3 红、`test_orm_check_constraints` 3 红

## 文件结构图

```
backend/
  app/services/document_parser.py        # 三适配器重写（或拆分，见 Task 1）
  app/services/office_adapters.py        # 新（若拆分）：docx/xlsx/pptx 适配器
  app/services/document_parser.py        # parse_document 分派保留（兼容 import 面）
  app/api/v1/documents.py                # upload-async + parseProfile Form 字段
  app/domain/document_pipeline_models.py # （若缺）TextBlock 无关——model 不动
  scripts/eval/build_corpus.py           # + 三格式生成器 + golden 用例
  scripts/eval/corpus_specs.py           # + 新语料规格
  scripts/eval/golden.json               # + 新用例（提交入仓）
  scripts/eval/corpus/                   # + 新语料文件（提交入仓）
  app/tests/unit/test_office_adapters.py # 新：三适配器单测
  app/tests/integration/test_office_pipeline.py  # 新：三格式全管线 DB 断言
  app/tests/unit/test_build_corpus.py    # 扩展
```

---

### Task 1: DOCX 适配器重写（文档流顺序 + 标题层级 + 表格）

**Files:**
- Modify: `backend/app/services/document_parser.py`（`_parseDocx` 重写；**若三适配器重写后超 800 行，拆 `office_adapters.py` 并在 `document_parser.py` 保留 `parse_document` 分派 + `__getattr__` 兼容——拆分决策在实现时做并 report**）
- Test: `backend/app/tests/unit/test_office_adapters.py`（新建）

**Interfaces:**
- Consumes: python-docx `Document`；批 2a `TextBlock`（含 `block_type/table_data` 扩展字段）
- Produces: `_parseDocx(content) -> list[TextBlock]`（签名不变；块携带 `block_type/table_data/section_path` 扩展）；`parse_document` 对 docx mime 分派到新实现（行为对纯段落文档向后兼容）

- [ ] **Step 1: 写失败测试**（fixture 用 python-docx 现场构造，不提交二进制）：

```python
def _makeDocx(paras: list[tuple[str | None, str]], tables: list[list[list[str]]]) -> bytes:
    """(style, text) 段落序列 + 表格 → docx bytes。None = 正文样式。"""
    import io
    from docx import Document
    doc = Document()
    # 按需交错：此处简化——先段后表；交错顺序测试用 body 迭代验证
    for style, text in paras:
        doc.add_paragraph(text, style=style)
    for rows in tables:
        t = doc.add_table(rows=len(rows), cols=len(rows[0]))
        for r, row in enumerate(rows):
            for c, cell in enumerate(row):
                t.rows[r].cells[c].text = cell
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_docx_table_blocks_emitted() -> None:
    content = _makeDocx(
        paras=[("Heading 1", "付款条款"), ("Normal", "按以下表格执行。")],
        tables=[[["批次", "金额"], ["1", "100万"], ["2", "200万"]]],
    )
    blocks = parse_document(content, DOCX_MIME, "t.docx")
    types = [b.block_type for b in blocks]
    assert "table" in types
    tableBlock = next(b for b in blocks if b.block_type == "table")
    assert tableBlock.table_data["header"] == ["批次", "金额"]
    assert len(tableBlock.table_data["rows"]) == 2


def test_docx_heading_stack_builds_section_path() -> None:
    content = _makeDocx(
        paras=[("Heading 1", "第一章"), ("Heading 2", "1.1 交付"), ("Normal", "正文A")],
        tables=[],
    )
    blocks = parse_document(content, DOCX_MIME, "t.docx")
    body = blocks[-1]
    assert body.section_path == ["第一章", "1.1 交付"]
    assert body.section_name == "1.1 交付"


def test_docx_body_order_interleaves_paragraphs_and_tables() -> None:
    # 文档流顺序：段落→表格→段落。python-docx 生成时用 body 追加保证交错。
    ...
```

（第三个测试的构造：python-docx 的 `doc.add_table` 追加到 body 末尾，交错顺序需要在测试里用低层 API 或调整构造顺序——实现时用 `doc.add_paragraph` / `doc.add_table` 的调用顺序控制 body 顺序，断言产出块的顺序与之一致。）

- [ ] **Step 2: RED** → **Step 3: 实现**：

```python
def _parseDocx(content: bytes) -> list[TextBlock]:
    """解析 DOCX：文档流顺序遍历（段落+表格交错），标题层级进 section_path，
    表格走 B2 双表征（table 块 + tableData；行级化由 Worker expandTableRows 统一展开）。"""
    import io
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(io.BytesIO(content))
    blocks: list[TextBlock] = []
    sectionPath: list[str] = []
    paraNo = 0
    # document.element.body 按真实文档流迭代（段落与表格交错不丢序）
    for element in doc.element.body:
        if element.tag.endswith("}p"):
            para = Paragraph(element, doc)
            text = para.text.strip()
            if not text:
                continue
            paraNo += 1
            styleName = para.style.name if para.style else ""
            if styleName.startswith("Heading"):
                try:
                    level = int(styleName.split()[-1])
                except ValueError:
                    level = 1
                del sectionPath[level - 1:]          # 层级栈弹出
                sectionPath.append(text)
            blocks.append(TextBlock(
                text=text, page_number=None,
                section_name=sectionPath[-1] if sectionPath else None,
                paragraph_no=paraNo,
                section_path=list(sectionPath) or None,
            ))
        elif element.tag.endswith("}tbl"):
            table = Table(element, doc)
            rows = [[(c.text or "").strip() for c in row.cells] for row in table.rows]
            rows = [r for r in rows if any(r)]
            if not rows:
                continue
            blocks.append(TextBlock(
                text=_renderTableAsMarkdown(rows),   # 复用既有渲染（文件内已有）
                page_number=None,
                section_name=sectionPath[-1] if sectionPath else None,
                paragraph_no=paraNo,
                block_type="table",
                table_data={"rows": rows[1:], "header": rows[0]},
            ))
    return blocks
```

（`section_path` 列/字段的存在性**实现前先读** `document_pipeline_models.py`——批 2a 的 `document_block.section_path` JSONB 已存在；`TextBlock` dataclass 是否有该字段若无则加（纯 Python 侧扩展，无迁移）。`_renderTableAsMarkdown` 是文件内既有函数，复用。）

- [ ] **Step 4: GREEN + 回归**（现有 docx 相关测试——grep `test_document` 里 docx 用例——必须全绿；纯段落文档输出兼容）
- [ ] **Step 5: Commit**

```bash
git add backend/app/services/document_parser.py backend/app/tests/unit/test_office_adapters.py
git commit -m "feat(eval): DOCX 适配器重写 —— 文档流顺序 + 标题层级 + 表格双表征"
```

---

### Task 2: XLSX/XLS 适配器重写（行级化 + 单元格 locator + 截断标记）

**Files:**
- Modify: `backend/app/services/document_parser.py`（`_parseXlsx` 重写 + `_parseXlsBiff8` 新增；`parse_document` 对 `application/vnd.ms-excel` 分派）
- Test: `backend/app/tests/unit/test_office_adapters.py`（追加）

**Interfaces:**
- Consumes: openpyxl（data_only）、xlrd 2.x（BIFF8）、既有 `_parseXlsxRawFallback`、`_MAX_EXCEL_ROWS_PER_SHEET=2000`
- Produces: `_parseXlsx(content) -> list[TextBlock]`（每 sheet：1 table 块 + N table_row 块；locator 扩展）；`parse_document` 对 `.xls` mime 分派 `_parseXlsBiff8`

- [ ] **Step 1: 写失败测试**：

```python
def _makeXlsx(sheets: dict[str, list[list]]) -> bytes:
    import io
    from openpyxl import Workbook
    wb = Workbook()
    for i, (name, rows) in enumerate(sheets.items()):
        ws = wb.active if i == 0 else wb.create_sheet()
        ws.title = name
        for row in rows:
            ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_xlsx_row_level_blocks_with_cell_range() -> None:
    content = _makeXlsx({"报价": [["品名", "单价"], ["螺栓", "0.5"], ["垫片", "0.2"]]})
    blocks = parse_document(content, XLSX_MIME, "t.xlsx")
    tableBlocks = [b for b in blocks if b.block_type == "table"]
    rowBlocks = [b for b in blocks if b.block_type == "table_row"]
    assert len(tableBlocks) == 1 and tableBlocks[0].table_data["header"] == ["品名", "单价"]
    assert len(rowBlocks) == 2
    first = rowBlocks[0]
    loc = first.locator or {}
    assert loc["sheet"] == "报价"
    assert loc["cellRange"] == "A2:B2"          # 数据从第 2 行起（表头占 1）
    assert "螺栓" in first.text and "单价" in first.text  # 表头上下文


def test_xlsx_large_sheet_truncation_marked_not_silent() -> None:
    rows = [["品名", "数量"]] + [[f"item{i}", i] for i in range(2100)]
    content = _makeXlsx({"大表": rows})
    blocks = parse_document(content, XLSX_MIME, "t.xlsx")
    tableBlock = next(b for b in blocks if b.block_type == "table")
    assert tableBlock.table_data.get("truncated") is True
    rowBlocks = [b for b in blocks if b.block_type == "table_row"]
    assert len(rowBlocks) <= 2000


def test_xls_biff8_minimal_reading() -> None:
    # xlrd 生成 .xls 最小 fixture（xlwt 不在依赖 ⇒ 用 openpyxl 不行，
    # 方案：提交一个极小 .xls 二进制 fixture 或用 LibreOffice 生成——实现时二选一并 report）
    ...
```

（`.xls` fixture 的生成：xlrd 只读。选项 a）提交一个手工构造的最小 BIFF8 fixture 文件入 `app/tests/fixtures/minimal.xls`（用 LibreOffice headless 一次生成并入库）；选项 b）跳过 BIFF8 的端到端单测，仅以类型分派 + 空 safe 实现覆盖，真实 .xls 验证推迟到 A5 语料扩展（Task 5 有真 xlsx；BIFF8 真实验证可在 report 中标注）。**实现时二选一并 report。**）

- [ ] **Step 2: RED** → **Step 3: 实现**：

```python
def _parseXlsx(content: bytes) -> list[TextBlock]:
    """XLSX 行级化：每 sheet = table 块（tableData 含 mergedRegions/truncated）
    + 每行 table_row 块（locator 带 sheet+cellRange）。合并单元格值展开到左上角。
    公式取缓存值（data_only=True 现状）。raw fallback 保留。"""
    # openpyxl load_workbook(data_only=True)（保留）；
    # ws.merged_cells.ranges → tableData["mergedRegions"]（原样保留，2b-iii 语义载体）
    # 值展开：merge 区域非左上角格填 ""（openpyxl 已如此——读值时确认）
    # 每 sheet：
    #   table 块：tableData={rows, header, mergedRegions, truncated}
    #   row 块：block_type="table_row"，text="Sheet名 | 列名: 值 | ..."，
    #           locator={"sheet": title, "cellRange": f"A{r}:{lastCol}{r}", "rowStart": r, "rowEnd": r}
    # 截断：行数 > _MAX_EXCEL_ROWS_PER_SHEET ⇒ 行级化只出前 N 行 + tableData["truncated"]=True


def _parseXlsBiff8(content: bytes) -> list[TextBlock]:
    """BIFF8 XLS（xlrd 2.x）：与 XLSX 同一输出形状（值/合并区间/sheet 名/可见性）。"""
    import xlrd
    book = xlrd.open_workbook(file_contents=content)
    for ws in book.sheets():
        merged = ws.merged_cells  # [(rlo, rhi, clo, chi), ...]
        # 值读法与 XLSX 对齐；合并区非左上角格填 ""
```

（locator 形状：`locator` 是 TextBlock 上的字段吗？——**实现前先读** `TextBlock` 与批 2b-i 的落块路径：批 2b-i 的 sidecar 块是 dict 且 `locator.pdfRegion` 走 `locator` JSONB。TextBlock dataclass 若无 `locator` 字段则加（纯 Python 扩展），`_persistParseRun` 写块行时把它并进 `locator` JSONB——读 `_persistParseRun` 现状确认接线点，保持 PDF 路径不变。）

- [ ] **Step 4: GREEN + 回归**（xlsx 既有测试 + raw fallback 测试全绿；A5 excel 说明 docx 不受影响）
- [ ] **Step 5: Commit**

```bash
git add backend/app/services/document_parser.py backend/app/tests/unit/test_office_adapters.py
git commit -m "feat(eval): XLSX/XLS 行级化 —— 单元格范围 locator + 合并区保留 + 截断标记"
```

---

### Task 3: PPTX 适配器升级（页级拆块 + 真实页号 + 页内表格）

**Files:**
- Modify: `backend/app/services/document_parser.py`（`_parsePptx` 升级）
- Test: `backend/app/tests/unit/test_office_adapters.py`（追加）

**Interfaces:**
- Consumes: python-pptx `Presentation`；既有「每页文本框合并」语义
- Produces: `_parsePptx(content) -> list[TextBlock]`（每页：标题块 + 正文块 + table 块；`page_number=幻灯片序号`）

- [ ] **Step 1: 写失败测试**：

```python
def _makePptx(slides: list[dict]) -> bytes:
    """slides: [{title, texts[], table?: rows}] → pptx bytes（python-pptx）"""
    import io
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    for s in slides:
        slide = prs.slides.add_slide(prs.slide_layouts[5])  # 标题+内容版式
        slide.shapes.title.text = s["title"]
        body = slide.placeholders[1].text_frame
        for i, t in enumerate(s.get("texts", [])):
            (body.paragraphs[0] if i == 0 else body.add_paragraph()).text = t
        if s.get("table"):
            rows = s["table"]
            gfx = slide.shapes.add_table(len(rows), len(rows[0]), Inches(1), Inches(2), Inches(8), Inches(3))
            for r, row in enumerate(rows):
                for c, cell in enumerate(row):
                    gfx.table.rows[r].cells[c].text = cell
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def test_pptx_page_number_is_slide_number() -> None:
    content = _makePptx([
        {"title": "培训", "texts": ["第一页内容"]},
        {"title": "考核", "texts": ["第二页内容"]},
    ])
    blocks = parse_document(content, PPTX_MIME, "t.pptx")
    assert [b.page_number for b in blocks] == [1, 2]      # 修正现状 None


def test_pptx_table_block_emitted() -> None:
    content = _makePptx([
        {"title": "参数", "texts": [], "table": [["项目", "值"], ["压力", "0.6MPa"]]},
    ])
    blocks = parse_document(content, PPTX_MIME, "t.pptx")
    assert any(b.block_type == "table" and b.table_data["header"] == ["项目", "值"] for b in blocks)


def test_pptx_title_block_separate_from_body() -> None:
    ...
```

- [ ] **Step 2: RED** → **Step 3: 实现**（每页：标题块（`section_name=标题`）+ 正文块（其余文本框合并——现状语义保留）+ `shape.has_table` → table 块；`page_number=idx`）→ **Step 4: GREEN + 回归**（现有 pptx 测试——grep pptx——按新行为更新，意图保留：每页内容仍全量提取）
- [ ] **Step 5: Commit**

```bash
git add backend/app/services/document_parser.py backend/app/tests/unit/test_office_adapters.py
git commit -m "feat(eval): PPTX 页级拆块 —— 真实幻灯片页号 + 页内表格双表征"
```

---

### Task 4: `parseProfile` 上传参数 + Worker 侧 table 展开验证

**Files:**
- Modify: `backend/app/api/v1/documents.py`（upload-async + `parseProfile` Form 字段；落 intent）
- Test: `backend/app/tests/integration/test_document_upload_async_api.py`（追加）、`backend/app/tests/integration/test_office_pipeline.py`（新建——三格式全管线 DB 断言）

**Interfaces:**
- Consumes: Task 1-3 适配器；批 2a `_persistParseRun`；批 2b-i `expandTableRows`（Worker 端）
- Produces: `parseProfile` 落 `document_upload_intent`（JSONB 键或独立列——**零迁移约束** ⇒ 存进 `response_ref`/现有 JSONB 键，实现时读 intent 模型选最小方案并 report）；worker 忽略该值

- [ ] **Step 1: 写失败测试**：

```python
async def test_upload_async_parses_profile_recorded(client) -> None:
    # upload-async 带 parseProfile=WORK_INSTRUCTION ⇒ intent 里能读到该值
    ...  # DB 级断言（照该文件既有 intent 断言模式）


async def test_upload_async_parses_profile_defaults_auto(client) -> None:
    ...  # 不带 ⇒ AUTO


async def test_office_docx_full_pipeline_persists_table_rows(dbSession) -> None:
    # upload-async(docx 含表格, INDEX) ⇒ worker 消费 ⇒ DB 断言：
    # document_block 含 block_type='table' 行 + table_row 行（expandTableRows 展开）
    # + table_data 落库 + locator 无 pdfRegion（非 PDF）
```

（`test_office_pipeline.py` 需要 worker 消费：照 `test_document_worker.py` 的驱动模式。）

- [ ] **Step 2: RED** → **Step 3: 实现**（upload-async 的 Form 参数 + intent 持久化；**worker 端 `expandTableRows` 对非 PDF 块的适用性验证**——批 2b-i 的展开器处理 `block_type=table + table_data` 的块，docx/xlsx 适配器产出的就是此形状 ⇒ 应直接适用；若有 PDF-only 假设（如 bbox 必需）则修掉并 report）→ **Step 4: GREEN + 全管线回归**
- [ ] **Step 5: Commit**

```bash
git add backend/app/api/v1/documents.py backend/app/tests/integration/test_document_upload_async_api.py \
  backend/app/tests/integration/test_office_pipeline.py
git commit -m "feat(eval): parseProfile 上传参数落库 + 三格式全管线集成断言"
```

---

### Task 5: A5 语料扩展 + 验收跑

**Files:**
- Modify: `backend/scripts/eval/build_corpus.py`、`backend/scripts/eval/corpus_specs.py`、`backend/scripts/eval/corpus_types.py`
- Modify（生成产物，提交入仓）: `backend/scripts/eval/corpus/`（+Word/xlsx/pptx 文件）、`backend/scripts/eval/golden.json`
- Modify: `backend/scripts/eval/validateAttributeUniqueness` 所在文件（若需扩展类型覆盖）
- Test: `backend/app/tests/unit/test_build_corpus.py`（扩展）

**Interfaces:**
- Consumes: Task 1-3 适配器（生成器产出的文件必须能被自家解析器读回——自洽闭环）；`validateAttributeUniqueness`
- Produces: golden.json +~25 用例（Word 表格/真 xlsx/PPT）、语料 +~15 篇；`--print-summary` 更新

- [ ] **Step 1: 写失败测试**（扩展 `test_build_corpus.py`）：

```python
def test_build_corpus_office_formats(tmp_path: Path) -> None:
    corpus = buildCorpus(tmp_path, seed=42)
    # 新格式计数（与既有 40 篇并存，总数 ≈ 55）
    docxFiles = [f for f in corpus.files if f.suffix == ".docx" and "说明" not in f.name]
    xlsxFiles = [f for f in corpus.files if f.suffix == ".xlsx"]
    pptxFiles = [f for f in corpus.files if f.suffix == ".pptx"]
    assert 4 <= len(docxFiles) <= 6 and 4 <= len(xlsxFiles) <= 6 and 4 <= len(pptxFiles) <= 6


def test_new_format_cases_uniqueness_and_deidentification(tmp_path: Path) -> None:
    corpus = buildCorpus(tmp_path, seed=42)
    newCases = [c for c in corpus.golden["cases"] if c["type"] in {"word_table", "xlsx", "ppt"}]
    assert len(newCases) >= 20
    for c in newCases:
        assert "DOC-EVAL-" not in c["question"]          # 去识别化继承
    # 属性唯一性：validateAttributeUniqueness 不抛
```

- [ ] **Step 2: RED** → **Step 3: 实现三格式生成器**（`corpus_specs.py` 加规格；Word 用 python-docx 生成含付款/交付表格的合同——**表格数值即区分属性**；xlsx 用 openpyxl 生成报价/对账表；PPT 用 python-pptx 生成培训册；golden 用例 Excel 走 `expectedParagraphs`、PPT 走 `expectedPages`；`validateAttributeUniqueness` 扩展接受新格式的属性定位——**实现前读它的现有实现**，扩展而非重写）→ **Step 4: 生成产物 + GREEN**
- [ ] **Step 5: 验收跑**（真实栈）：

```bash
# 1) 语料入库（幂等；新格式走 upload-async 或 ingestDocument——照 A5 既有方式）
cd backend && uv run python -m scripts.eval.run_eval --seed-corpus
# 2) 五指标跑
cd backend && uv run python -m scripts.eval.run_eval --run
# 3) 断言：passed=True 且老用例 hit@3 不退步（对比 results/ 基线 JSON）
```

（worker 消费新语料需要 `PARSE_ENGINE_URL` 空（现状路径即可——docx/xlsx/pptx 走 legacy parse_document 即新适配器）。若 seed-corpus 走 ingestDocument 同步路径则直接生效。）

- [ ] **Step 6: Commit**

```bash
git add backend/scripts/eval/ backend/app/tests/unit/test_build_corpus.py
git commit -m "feat(eval): A5 语料扩展 —— Word 表格合同/真 xlsx/PPT + 用例进 golden"
```

---

## 验证清单

- [ ] 三适配器单测全绿（文档流顺序/标题栈/单元格 locator/合并区/PPT 页号/截断标记）
- [ ] Worker 集成：docx/xlsx/pptx 全管线 DB 级断言（table_row 展开、locator 落库）
- [ ] A5：语料扩展确定性 → `--run` passed=True → 老用例不退步（对比 results/ 基线）
- [ ] 回归：parse/worker/versions/upload-async 全绿；前端不动
- [ ] `document_parser.py` 行数 ≤800（超限拆 `office_adapters.py` 并 report）
- [ ] ruff 只查改动文件；`document_parser.py` 8 个既有 ruff 基线不算

## 明确不做（后续批次）

作业指导书专项（2b-iii：模板关联/绘图提取/图文关联/复核问题代码/五样本金标准）、`WORK_INSTRUCTION` 模板管线消费、OFD/印章/邮件、Excel 公式重算、PPT 图片 OCR/备注提取、B3 扩展到非 PDF、Excel 大表行段切块、Milvus v2（批 3）、前端对照抽屉的 tableData 渲染（`_BLOCK_KEYS` 暴露待后续）。

## 关键陷阱（写给实现者）

1. **TextBlock 是 frozen dataclass**：新字段（`section_path`/`locator`）若不存在则加字段（纯 Python 扩展无迁移），但**先读现状**——批 2b-i 可能已加过 `block_type/table_data/bbox`，别重复加。
2. **Worker `expandTableRows` 是统一展开器**：适配器只出 `table` 块 + `tableData`，行级化在 Worker——不要在适配器里自己展开（双份行级化 = 块数翻倍）。验证它对非 PDF 块的适用性（批 2b-i 的实现可能有 PDF 假设）。
3. **python-docx 的 `doc.paragraphs` 不含表格**——必须走 `document.element.body` 迭代；`doc.add_table` 追加到 body 末尾，交错顺序测试要用调用顺序控制。
4. **Excel `data_only=True` 既有语义保留**（公式取缓存值）；合并区非左上角格确认 openpyxl 读值行为后决定是否需要显式填空。
5. **`.xls` fixture**：xlwt 不在依赖 ⇒ BIFF8 单测 fixture 用提交的最小 .xls 文件（LibreOffice headless 一次生成入库）或推迟真实验证并 report——二选一。
6. **A5 去识别化继承**：新用例问题不得含 `DOC-EVAL-`/唯一标题；`validateAttributeUniqueness` 扩展而非重写；属性定位用内容（供应商+物料+数值）。
7. **`document_parser.py` 756 行接近 800 上限**：三适配器重写大概率超限 ⇒ 拆 `office_adapters.py`（`parse_document` 分派 + `__getattr__` 兼容照批 2b-i 的 `document_parser_routing` 先例）。
8. **pptx 页号改 None→序号是行为变更**：现有 pptx 测试按新行为更新（意图保留——每页内容仍全量提取），A5 excel 说明 docx 用例不受影响。
