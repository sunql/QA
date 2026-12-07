# 批 5d：页内高亮 + REGRAPH（图谱证据重建）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让引用卡片点回原文时**定位到具体块**（OFFICE/TEXT/MD/HTML 服务端渲染 HTML ⇒ 块级锚点 + 滚动高亮；PDF/图片只打开原件 + 页号提示），并提供一条 admin 管理动作 `POST /api/v1/documents/{catalogId}/graph/rebuild`：从**当前发布版本**的 **ACCEPTED 条款候选**重放图谱证据（Contract 锚点 + Fact + EVIDENCED_BY 证据边），复用批 5a 入图函数，幂等、无迁移。

**Architecture:** 预览渲染器在服务端 HTML 内为每个解析块输出 `id="blk-{block_no:04d}"`；新增只读锚点端点把引用里的 `blockIds` 映射成 `{blockId, anchorId, page, sectionName, paragraphNo, textExcerpt}`。前端引用点击分流：可高亮格式先查锚点，再打开前端 `/preview?documentKey=…&versionId=…#blk-…`（同源页面用 Bearer 取预览 HTML 放进 `srcdoc` iframe，父页滚动 + 高亮）；PDF/图片维持 `/source` 直出。REGRAPH 只读候选表 + 复用 `buildFactGraphPayload` / `publishFactToGraph`，不新增队列、不新增迁移。

**Tech Stack:** FastAPI + SQLAlchemy 2 async + PostgreSQL（真实 PG 测试）+ Neo4j（bolt）+ React 18 + TypeScript strict + Vitest + Testing Library。

**Spec:** `docs/superpowers/specs/2026-12-06-batch5d-highlight-regraph-design.md`

## Global Constraints

- **无迁移**：本批不新建表 / 列 / CHECK；实施前后 `alembic heads` 不变，`alembic check` 零新增 diff。
- **ACL 同 `/source`**：预览锚点端点先过 `_resolveDocument`（密级不足 ⇒ 403；不存在 ⇒ 404），禁止自查库绕权限。
- **REGRAPH 守卫**：端点必须 `Depends(requireAdmin)`；非 admin ⇒ 403。ACL 仍先过 `_resolveDocument`。
- **前端分页**：任何新增表格分页必须复用 `frontend/src/utils/useTablePagination.ts` 的 `useTablePagination`。
- **i18n 双语**：所有新 UI 文案同时写 `frontend/src/i18n/zh-CN.ts` 与 `en-US.ts`。
- **TS strict**：禁止 `any`；禁止 `.at()`；外部数据一律 `unknown` 收窄。
- **真实 PG 串行**：后端 integration 用真实 PostgreSQL + 完整 API 链路，文件内 `pytestmark = pytest.mark.integration`，串行跑，跑前 `pgrep -fl pytest`。
- **函数 < 50 行；文件 ≤ 800 行**：拆小文件，超限先拆模块。
- **ruff 只查改动文件**：不修既有债。
- **PDF 不做服务端渲染**：不得引入 PDF.js / 页图生成 / bbox 区域高亮；PDF 只有「打开原件 + 页号提示」。
- **blob URL 不能带 hash**：Office/文本高亮必须走可带 hash 的同源 URL（前端 `/preview?...` + `#blk-…`）；`/preview` 对 PDF 是 302，且**不能丢 `versionId`**。
- **REGRAPH 范围**：只取 `catalog.published_version_id` 指向的**当前发布版本** + `status='ACCEPTED'` 候选；不动其它文档 / 本体图 / 业务实体图。
- **REGRAPH 幂等**：同事实同版本重复重建 MERGE 命中，图内计数不增；端点重复调用返回同样计数。
- **锚点 id 必须真的在渲染 HTML 内**：渲染器枚举顺序必须与 `_parseDocx` / `_parseXlsx` / `_parseXls` / `_parsePptx` 的块顺序一致；T1 用真实 Office 样本断言。
- **删死代码前先查 GRF-001**：`semantic_release_design_checks._graphCheck` 只依赖 `BUSINESS_ENTITY_LABELS`；`HAS_CLAUSE` 属关系白名单，删除不影响 GRF-001，但必须补断言锁住 `Clause` label 仍可过 GRF-001。

## 文件结构图

```
backend/
  app/services/document_preview_renderer.py   # 改：anchorIdForBlock + text/md/docx/xlsx/xls/pptx 块锚点
  app/domain/schemas.py                       # 改：DocumentPreviewAnchorRead + DocumentGraphRebuildRead
  app/api/v1/documents.py                     # 改：preview 支持 versionId/html=1；新增 anchor 端点；新增 REGRAPH 端点
  app/services/document_source_service.py     # 复用：loadVersionSourceFile / filenameFromSourceKey
  app/services/contract_regraph_service.py    # 新：REGRAPH 编排（复用 5a 入图）
  app/infrastructure/neo4j_client.py          # 改（T6）：删 listClauseNodes / deleteClauseNodesByDocumentId
  app/services/graph_relation_service.py      # 改（T6）：删 deleteClauseNodes
  app/domain/graph_allowlist.py               # 改（T6）：删 HAS_CLAUSE
  app/services/document_service.py            # 改（T6）：注释同步（不再引用已删函数）
  app/tests/unit/test_document_preview_renderer.py        # 改/补：锚点 id 与解析块顺序对齐
  app/tests/integration/test_document_source_api.py       # 改/补：preview 锚点 + versionId + 403/404
  app/tests/integration/test_document_graph_rebuild_api.py # 新：REGRAPH 端点（真实 PG + Neo4j）
  app/tests/unit/test_graph_fact_primitives.py            # 改/补：删除遗留 Clause 原语后的白名单断言
  app/tests/integration/test_batch5d_acceptance.py        # 新（T4）：端到端验收
  app/tests/unit/test_batch5d_doc_contract.py             # 新（T5）：文档收口契约

frontend/
  src/api/document.ts                         # 改：锚点查询 / 预览 HTML / 可高亮判定
  src/components/documents/DocumentQaCitationList.tsx  # 改：引用点击分流
  src/pages/DocumentPreviewPage.tsx           # 新：/preview 同源预览 + 锚点高亮
  src/App.tsx                                 # 改：注册 /preview 路由
  src/i18n/zh-CN.ts / en-US.ts                # 改：预览页文案（双语）
  src/tests/DocumentQaCitation.test.tsx       # 改：mock 增补新 API
  src/tests/DocumentQaCitationHighlight.test.tsx  # 新：Office/PDF 分流
  src/tests/DocumentPreviewPage.test.tsx      # 新：srcdoc + 高亮 helper
  src/tests/documentApi.test.ts               # 改：新 API 形状
```

---

### Task 1: 预览块锚点（渲染器 `blk-*` + 锚点端点 + 预览按版本）

**Files:**
- Modify: `backend/app/services/document_preview_renderer.py`（`renderText` / `renderMarkdown` / `_renderDocx` / `_Sheet` / `_sheetSection` / `_renderXlsx` / `_renderXls` / `_renderPptx`）
- Modify: `backend/app/domain/schemas.py:3228-3232`（在 `DocumentImageListRead` 后加 DTO）
- Modify: `backend/app/api/v1/documents.py:272-357`（`previewDocument` 加 `versionId` / `html=1`，PDF 302 带 `versionId`）
- Modify: `backend/app/api/v1/documents.py`（`previewDocument` 之后新增 `GET /{documentKey}/preview/anchor`）
- Test: `backend/app/tests/unit/test_document_preview_renderer.py`（改 `test_officeDocxKeepsHeadingsAndTables` 断言 + 新增块锚点对齐）
- Test: `backend/app/tests/integration/test_document_source_api.py`（新增锚点端点真实 PG 用例）

**Interfaces:**
- Produces: `document_preview_renderer.anchorIdForBlock(blockNo: int) -> str`（`blk-{blockNo:04d}`）
- Produces: `GET /api/v1/documents/{documentKey}/preview/anchor?versionId=&blockIds=` → `list[DocumentPreviewAnchorRead]`
- Produces: `DocumentPreviewAnchorRead(block_id, anchor_id, page, section_name, paragraph_no, text_excerpt)`（CamelModel ⇒ JSON camelCase）
- Modify: `GET /api/v1/documents/{documentKey}/preview?versionId=&html=1`：`versionId` 缺省=当前版；`html=1` 强制 OFFICE 走服务端 HTML（跳过 LibreOffice→PDF 分支）；PDF/图片 302 到 `/source` 且保留 `versionId`。
- 不变：PDF/图片仍不服务端渲染；`_resolveDocument` ACL 口径不变。

- [ ] **Step 1: 写失败测试**

```python
# backend/app/tests/unit/test_document_preview_renderer.py（在文件末尾追加）
import re

from app.services.document_preview_renderer import anchorIdForBlock


def _renderedAnchorIds(html: str) -> list[str]:
    return re.findall(r'id="(blk-\\d{4,})"', html)


def test_text_and_markdown_anchors_follow_parser_paragraph_order() -> None:
    """TEXT/MD 的段落块必须与 `_parsePlainText` 的 paragraph_no 对齐。"""
    from app.services.document_parser import _parsePlainText

    content = "第一段\n\n第二段"
    for render, filename in ((renderText, "a.txt"), (renderMarkdown, "a.md")):
        rendered = render(content.encode("utf-8"))
        expected = [anchorIdForBlock(block.paragraph_no) for block in _parsePlainText(content)]
        assert _renderedAnchorIds(rendered.html) == expected


# ⚠️ 既有 test_officeDocxKeepsHeadingsAndTables 的断言必须同步改：
# 旧 `assert "<h1>第一章</h1>" in result.html` 在有 id 后必红，改为：
#   assert re.search(r'<h1 id="blk-0001">第一章</h1>', result.html) is not None


def test_docx_block_anchors_follow_parser_block_order() -> None:
    """渲染块的 id 必须与 `_parseDocx` 的块顺序逐一对齐（否则引用定位会错）。"""
    from docx import Document
    from app.services.office_adapters import _parseDocx

    document = Document()
    document.add_heading("第一章", level=1)   # block 1
    document.add_paragraph("正文段落")        # block 2
    table = document.add_table(rows=2, cols=2)
    table.rows[0].cells[0].text = "表头"      # block 3（表格）
    table.rows[1].cells[0].text = "数据"
    buffer = io.BytesIO()
    document.save(buffer)
    content = buffer.getvalue()

    rendered = renderOffice(content, "a.docx")
    parsed = _parseDocx(content)
    expected = [anchorIdForBlock(block.paragraph_no) for block in parsed]
    assert _renderedAnchorIds(rendered.html) == expected


def test_xlsx_block_anchors_follow_parser_block_order() -> None:
    from openpyxl import Workbook
    from app.services.office_adapters import _parseXlsx

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "报价"
    sheet.append(["供应商", "价格"])
    sheet.append(["B024", 12.5])
    second = workbook.create_sheet("历史价")
    second.append(["2025", "10.5"])
    buffer = io.BytesIO()
    workbook.save(buffer)
    content = buffer.getvalue()

    rendered = renderOffice(content, "a.xlsx")
    parsed = _parseXlsx(content)
    expected = [anchorIdForBlock(block.paragraph_no) for block in parsed]
    assert _renderedAnchorIds(rendered.html) == expected


def test_pptx_block_anchors_follow_parser_block_order() -> None:
    from pptx import Presentation
    from pptx.util import Inches
    from app.services.pptx_adapter import _parsePptx

    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[1])
    slide.shapes.title.text = "封面标题"
    box = slide.shapes.add_textbox(Inches(1), Inches(2), Inches(4), Inches(1))
    box.text_frame.text = "要点一"
    buffer = io.BytesIO()
    presentation.save(buffer)
    content = buffer.getvalue()

    rendered = renderOffice(content, "a.pptx")
    parsed = _parsePptx(content)
    expected = [anchorIdForBlock(block.paragraph_no) for block in parsed]
    assert _renderedAnchorIds(rendered.html) == expected
```

```python
# backend/app/tests/integration/test_document_source_api.py（文件顶部加 `import io` 与标记）
import io

pytestmark = pytest.mark.integration

# 在 `_createDocument` 之后追加：造版本 + READY run + 解析块
async def _seedVersionRunBlocks(
    dbSession: Any, catalog: Any, content: bytes, *, filename: str, mime: str,
    versionNo: int = 1,
) -> Any:
    from app.domain.document_pipeline_models import (
        DocumentBlock,
        DocumentParseRun,
        DocumentVersion,
    )
    from app.services.document_parse_persistence import _buildBlockRows
    from app.services.document_preview_kinds import kindFor
    from app.services.office_adapters import _parseDocx

    version = DocumentVersion(
        catalog_id=catalog.id,
        version_no=versionNo,
        version_label=f"v{versionNo}.0",
        source_key=catalog.storage_url,
        sha256=hashlib.sha256(content).hexdigest(),
        mime_type=mime,
        file_size=len(content),
        created_by="seed",
        status="PUBLISHED",
    )
    dbSession.add(version)
    await dbSession.flush()
    run = DocumentParseRun(
        version_id=version.id,
        run_no=versionNo,
        parser_name="docx",
        parser_config_hash="seed-hash",
        schema_version=1,
        quality_status="READY",
    )
    dbSession.add(run)
    await dbSession.flush()
    for row in _buildBlockRows(_parseDocx(content), runNo=versionNo):
        dbSession.add(DocumentBlock(parse_run_id=run.id, **row))
    catalog.published_version_id = version.id
    catalog.preview_kind = kindFor(mime, filename)
    await dbSession.commit()
    await dbSession.refresh(catalog)
    return version


async def test_preview_html_contains_block_anchors(
    client: AsyncClient, dbSession: Any, fakeMinio: _FakeMinio
) -> None:
    from docx import Document

    document = Document()
    document.add_heading("第一章", level=1)
    document.add_paragraph("正文段落")
    buffer = io.BytesIO()
    document.save(buffer)
    content = buffer.getvalue()
    created = await _createDocument(
        client, dbSession, fakeMinio, content=content,
        filename="合同.docx",
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    from app.domain.models import DocumentCatalog
    catalog = await dbSession.get(DocumentCatalog, created["id"])
    await _seedVersionRunBlocks(dbSession, catalog, content, filename="合同.docx", mime=catalog.mime_type)

    resp = await client.get(
        f"/api/v1/documents/{created['id']}/preview",
        params={"html": "1", "versionId": catalog.published_version_id},
    )
    assert resp.status_code == 200
    assert 'id="blk-0001"' in resp.text
    assert 'id="blk-0002"' in resp.text


async def test_preview_anchor_maps_block_id_to_html_anchor(
    client: AsyncClient, dbSession: Any, fakeMinio: _FakeMinio
) -> None:
    from docx import Document
    from app.domain.models import DocumentCatalog

    document = Document()
    document.add_heading("第一章", level=1)
    document.add_paragraph("正文段落")
    buffer = io.BytesIO()
    document.save(buffer)
    content = buffer.getvalue()
    created = await _createDocument(
        client, dbSession, fakeMinio, content=content,
        filename="合同.docx",
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    catalog = await dbSession.get(DocumentCatalog, created["id"])
    version = await _seedVersionRunBlocks(
        dbSession, catalog, content, filename="合同.docx", mime=catalog.mime_type
    )

    resp = await client.get(
        f"/api/v1/documents/{created['id']}/preview/anchor",
        params={"versionId": version.id, "blockIds": "b_1_0001,b_1_0002"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert [item["anchorId"] for item in body] == ["blk-0001", "blk-0002"]
    assert body[1]["sectionName"] == "第一章"
    assert body[1]["paragraphNo"] == 2


async def test_preview_anchor_ignores_unknown_block_ids(
    client: AsyncClient, dbSession: Any, fakeMinio: _FakeMinio
) -> None:
    from docx import Document
    from app.domain.models import DocumentCatalog

    document = Document()
    document.add_paragraph("正文")
    buffer = io.BytesIO()
    document.save(buffer)
    content = buffer.getvalue()
    created = await _createDocument(
        client, dbSession, fakeMinio, content=content, filename="a.docx",
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    catalog = await dbSession.get(DocumentCatalog, created["id"])
    version = await _seedVersionRunBlocks(dbSession, catalog, content, filename="a.docx", mime=catalog.mime_type)

    resp = await client.get(
        f"/api/v1/documents/{created['id']}/preview/anchor",
        params={"versionId": version.id, "blockIds": "b_1_9999"},
    )
    assert resp.status_code == 200
    assert resp.json() == []


async def test_preview_anchor_is_403_for_l3_and_404_for_cross_document_version(
    client: AsyncClient, dbSession: Any, fakeMinio: _FakeMinio
) -> None:
    from docx import Document
    from app.domain.models import DocumentCatalog

    document = Document()
    document.add_paragraph("机密正文")
    buffer = io.BytesIO()
    document.save(buffer)
    content = buffer.getvalue()
    secret = await _createDocument(
        client, dbSession, fakeMinio, content=content, filename="secret.docx",
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        securityLevel="L3",
    )
    secretCatalog = await dbSession.get(DocumentCatalog, secret["id"])
    secretVersion = await _seedVersionRunBlocks(
        dbSession, secretCatalog, content, filename="secret.docx", mime=secretCatalog.mime_type
    )

    mined = await _createDocument(
        client, dbSession, fakeMinio, content=b"other docx placeholder", filename="other.docx",
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    denied = await client.get(
        f"/api/v1/documents/{mined['id']}/preview/anchor",
        params={"versionId": secretVersion.id, "blockIds": "b_1_0001"},
    )
    assert denied.status_code == 404, denied.text

    lowClearance = {"X-User-Id": "viewer", "X-User-Roles": "user"}
    forbidden = await client.get(
        f"/api/v1/documents/{secret['id']}/preview/anchor",
        params={"versionId": secretVersion.id, "blockIds": "b_1_0001"},
        headers=lowClearance,
    )
    assert forbidden.status_code == 403, forbidden.text
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend
pgrep -fl pytest
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd' \
.venv/bin/python -m pytest \
  app/tests/unit/test_document_preview_renderer.py \
  app/tests/integration/test_document_source_api.py -q -p no:randomly
```
Expected: 新增用例 **FAIL** —— `anchorIdForBlock` 不存在（ImportError）、渲染 HTML 无 `blk-*`、`preview/anchor` 404。既有 `test_officeDocxKeepsHeadingsAndTables` 也会因 `<h1 id=...>` 失败。

- [ ] **Step 3: 最小实现**

**3.1 渲染器锚点（`backend/app/services/document_preview_renderer.py`）。** 在 `_shell` 之前插入：

```python
_BLOCK_ANCHOR_PREFIX = "blk-"


def anchorIdForBlock(blockNo: int) -> str:
    """解析块号 → 渲染 HTML 的锚点 id（4 位零填充，如 ``blk-0007``）。

    与 ``document_parse_persistence._buildBlockRows`` 的 ``block_no`` 同源；
    渲染器必须按各适配器的块顺序枚举，否则「有 id 但指向错块」比无 id 更糟。
    """
    return f"{_BLOCK_ANCHOR_PREFIX}{blockNo:04d}"
```

**3.2 TEXT / Markdown 段落锚点。** 替换 `renderText`（`:123-130`）与 `renderMarkdown`（`:133-139`）为：

```python
def renderText(content: bytes) -> PreviewResult:
    """纯文本 → ``<pre>``；每个空行分段带 ``blk-*``（与 ``_parsePlainText`` 同源）。"""
    from app.services.document_parser import _splitParagraphs
    from app.services.text_encoding import decodeText

    text = decodeText(content)
    paragraphs = _splitParagraphs(text)
    if not paragraphs:
        body = "<pre></pre>"
    else:
        body = "<pre>" + "\n\n".join(
            f"<span id=\"{anchorIdForBlock(index)}\">{escapeHtml(paragraph)}</span>"
            for index, paragraph in enumerate(paragraphs, start=1)
        ) + "</pre>"
    return PreviewResult(html=_shell("文档预览", body))


def renderMarkdown(content: bytes) -> PreviewResult:
    """Markdown → 消毒后渲染；每个空行分段带 ``blk-*``。"""
    from app.services.document_parser import _splitParagraphs
    from app.services.text_encoding import decodeText

    text = decodeText(content)
    paragraphs = _splitParagraphs(text)
    parts = "".join(
        f"<div id=\"{anchorIdForBlock(index)}\">{sanitizeMarkdown(paragraph)}</div>"
        for index, paragraph in enumerate(paragraphs, start=1)
    )
    body = f"<div class=\"md\">{parts}</div>"
    return PreviewResult(html=_shell("文档预览", body))
```

**3.3 替换 `_renderDocx`（`:178-199`），按 `document.element.body` 文档流顺序枚举，与 `_parseDocx` 对齐：**

```python
def _renderDocx(content: bytes) -> PreviewResult:
    """docx → 标题 + 段落 + 表格；每块带 ``blk-*`` 锚点。"""
    import io

    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    from app.services.office_adapters import _headingLevel

    document = Document(io.BytesIO(content))
    parts: list[str] = []
    blockNo = 0
    for element in document.element.body:
        if element.tag.endswith("}p"):
            paragraph = Paragraph(element, document)
            text = paragraph.text.strip()
            if not text:
                continue
            blockNo += 1
            anchor = anchorIdForBlock(blockNo)
            level = _headingLevel(paragraph)
            if level is not None:
                parts.append(f"<h{level} id=\"{anchor}\">{escapeHtml(text)}</h{level}>")
            else:
                parts.append(f"<p id=\"{anchor}\">{escapeHtml(text)}</p>")
        elif element.tag.endswith("}tbl"):
            table = Table(element, document)
            rows = [
                [(cell.text or "").strip() for cell in row.cells]
                for row in table.rows
            ]
            if not any(any(cell for cell in row) for row in rows):
                continue
            blockNo += 1
            parts.append(
                f"<div class=\"blk-table\" id=\"{anchorIdForBlock(blockNo)}\">"
                f"{_renderTable(table)}</div>"
            )
    return PreviewResult(html=_shell("文档预览", "".join(parts)))
```

**3.4 XLSX/XLS 行级锚点。** 把 `_Sheet` 加两个字段：

```python
@dataclass(frozen=True)
class _Sheet:
    """一个待渲染的工作表。"""

    index: int
    name: str
    tableHtml: str
    rows: int
    cols: int
    truncated: bool
    anchorId: str = ""
```

在 `_truncatedNote` 之后加三个纯函数：

```python
def _rowIsEmpty(row: Any) -> bool:
    return not any(value is not None and str(value).strip() for value in row)


def _trimEmptyRows(rows: list[Any]) -> list[Any]:
    """去掉首尾全空行（与适配器 ``_trimmedGrid`` 的行裁剪同口径）。"""
    start = 0
    while start < len(rows) and _rowIsEmpty(rows[start]):
        start += 1
    end = len(rows)
    while end > start and _rowIsEmpty(rows[end - 1]):
        end -= 1
    return rows[start:end]


def _gridHtml(rows: list[Any], rowAnchors: list[str | None]) -> str:
    parts: list[str] = []
    for row, anchor in zip(rows, rowAnchors):
        anchorAttr = f" id=\"{anchor}\"" if anchor else ""
        cells = "".join(
            f"<td>{escapeHtml('' if value is None else str(value))}</td>"
            for value in row[:MAX_PREVIEW_COLS]
        )
        parts.append(f"<tr{anchorAttr}>{cells}</tr>")
    return "<table>" + "".join(parts) + "</table>" if parts else ""
```

把 `_sheetSection`（`:232-239`）改为：

```python
def _sheetSection(sheet: _Sheet) -> str:
    """单个 sheet → ``<section id="sheet-N">``，内部再给整表块一个 ``blk-*``。"""
    truncated = _truncatedNote() if sheet.truncated else ""
    blockOpen = (
        f"<div class=\"sheet-block\" id=\"{sheet.anchorId}\">"
        if sheet.anchorId
        else "<div class=\"sheet-block\">"
    )
    return (
        f"<section class=\"sheet\" id=\"sheet-{sheet.index}\">"
        f"<div class=\"sheet-name\">{escapeHtml(sheet.name)}</div>"
        f"{truncated}{blockOpen}{sheet.tableHtml}</div></section>"
    )
```

替换 `_renderXlsx`（`:271-305`）为下面的实现（`_renderXls` 同样替换，见后文）：

```python
def _renderXlsx(content: bytes) -> PreviewResult:
    """xlsx → 每个 sheet 一张表；整表块 + 每个非空数据行各一个 ``blk-*``。"""
    import io

    from openpyxl import load_workbook

    workbook = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
    sheets: list[_Sheet] = []
    blockNo = 0
    for index, sheet in enumerate(workbook.worksheets, start=1):
        rawRows: list[Any] = []
        truncated = False
        started = False
        for row in sheet.iter_rows(values_only=True):
            if not started:
                if _rowIsEmpty(row):
                    continue  # 先丢掉前导空行（与适配器 _trimmedGrid 同口径）
                started = True
            if len(rawRows) >= MAX_PREVIEW_ROWS:
                truncated = True
                break
            rawRows.append(row)
        rows = _trimEmptyRows(rawRows) if rawRows else []
        if not rows:
            sheets.append(_Sheet(index=index, name=sheet.title, tableHtml="", rows=0, cols=0, truncated=False))
            continue
        blockNo += 1
        sheetAnchor = anchorIdForBlock(blockNo)
        rowAnchors: list[str | None] = [None] * len(rows)
        if not truncated:
            for rowIndex, row in enumerate(rows[1:], start=1):
                if _rowIsEmpty(row):
                    continue
                blockNo += 1
                rowAnchors[rowIndex] = anchorIdForBlock(blockNo)
        width = max((len(row) for row in rows), default=1)
        sheets.append(
            _Sheet(
                index=index,
                name=sheet.title,
                tableHtml=_gridHtml(rows, rowAnchors),
                rows=len(rows),
                cols=width,
                truncated=truncated,
                anchorId=sheetAnchor,
            )
        )
    return PreviewResult(html=_shell("文档预览", _sheetsDocument(sheets)))
```

替换 `_renderXls`（`:308-338`）为同一口径：

```python
def _renderXls(content: bytes) -> PreviewResult:
    """老式 .xls → 与 xlsx 相同的整表块 + 非空数据行锚点。"""
    import xlrd

    workbook = xlrd.open_workbook(file_contents=content)
    sheets: list[_Sheet] = []
    blockNo = 0
    for index, sheet in enumerate(workbook.sheets(), start=1):
        allRows = [
            [
                _xlsCellText(sheet.cell_value(rowIndex, colIndex))
                for colIndex in range(min(sheet.ncols, MAX_PREVIEW_COLS))
            ]
            for rowIndex in range(sheet.nrows)
        ]
        allRows = _trimEmptyRows(allRows) if allRows else []
        truncated = len(allRows) > MAX_PREVIEW_ROWS
        rows = allRows[:MAX_PREVIEW_ROWS]
        if not rows:
            sheets.append(_Sheet(index=index, name=sheet.name, tableHtml="", rows=0, cols=0, truncated=False))
            continue
        blockNo += 1
        sheetAnchor = anchorIdForBlock(blockNo)
        rowAnchors: list[str | None] = [None] * len(rows)
        if not truncated:
            for rowIndex, row in enumerate(rows[1:], start=1):
                if _rowIsEmpty(row):
                    continue
                blockNo += 1
                rowAnchors[rowIndex] = anchorIdForBlock(blockNo)
        sheets.append(
            _Sheet(
                index=index,
                name=sheet.name,
                tableHtml=_gridHtml(rows, rowAnchors),
                rows=sheet.nrows,
                cols=sheet.ncols,
                truncated=truncated,
                anchorId=sheetAnchor,
            )
        )
    return PreviewResult(html=_shell("文档预览", _sheetsDocument(sheets)))
```

**3.5 替换 `_renderPptx`（`:350-374`），按 `_parsePptx` 的「标题 → 合并正文 → 表格 → 备注」顺序枚举：**

```python
def _renderPptx(content: bytes) -> PreviewResult:
    """pptx → 每页标题/正文/表格/备注，块顺序与 ``_parsePptx`` 一致。"""
    import io

    from pptx import Presentation

    presentation = Presentation(io.BytesIO(content))
    parts: list[str] = []
    blockNo = 0
    for index, slide in enumerate(presentation.slides, start=1):
        blocks: list[str] = [f"<div class=\"slide\">", f"<div class=\"slide-title\">第 {index} 页</div>"]
        titleShape = slide.shapes.title
        titleText = (titleShape.text_frame.text or "").strip() if titleShape is not None and getattr(titleShape, "has_text_frame", False) else ""
        bodyParts: list[str] = []
        tableShapes: list[Any] = []
        for shape in slide.shapes:
            if getattr(shape, "has_table", False):
                tableShapes.append(shape)
                continue
            if not getattr(shape, "has_text_frame", False):
                continue
            text = (shape.text_frame.text or "").strip()
            if not text:
                continue
            if titleShape is not None and getattr(shape, "shape_id", None) == getattr(titleShape, "shape_id", None):
                continue
            bodyParts.append(text)
        if not titleText and bodyParts:
            titleText = bodyParts.pop(0)
        if titleText:
            blockNo += 1
            blocks.append(f"<div class=\"slide-title\" id=\"{anchorIdForBlock(blockNo)}\">{escapeHtml(titleText)}</div>")
        if bodyParts:
            blockNo += 1
            blocks.append(
                f"<div class=\"slide-text\" id=\"{anchorIdForBlock(blockNo)}\">"
                f"{escapeHtml(chr(10).join(bodyParts))}</div>"
            )
        for shape in tableShapes:
            rows = [
                [(cell.text or "").strip() for cell in row.cells]
                for row in shape.table.rows
            ]
            rows = [row for row in rows if any(row)]
            if not rows:
                continue
            blockNo += 1
            blocks.append(
                f"<div class=\"blk-table\" id=\"{anchorIdForBlock(blockNo)}\">"
                f"{_gridHtml(rows, [None] * len(rows))}</div>"
            )
        if getattr(slide, "has_notes_slide", False):
            notesFrame = slide.notes_slide.notes_text_frame
            notesText = (notesFrame.text or "").strip() if notesFrame else ""
            if notesText:
                blockNo += 1
                blocks.append(
                    f"<div class=\"slide-text\" id=\"{anchorIdForBlock(blockNo)}\">"
                    f"{escapeHtml(f'[备注] {notesText}')}</div>"
                )
        blocks.append("</div>")
        parts.append("".join(blocks))
    return PreviewResult(html=_shell("文档预览", "".join(parts)))
```

**3.6 DTO（`backend/app/domain/schemas.py`，`DocumentImageListRead` 之后插入）：**

```python
class DocumentPreviewAnchorRead(CamelModel):
    """引用块 → 预览 HTML 锚点（PDF/图片永远返回空数组）。"""

    block_id: str
    anchor_id: str
    page: int | None = None
    section_name: str | None = None
    paragraph_no: int | None = None
    text_excerpt: str


class DocumentGraphRebuildRead(CamelModel):
    """REGRAPH 回执：处理到的事实数 / 证据边数 / 跳过数（幂等重复调用计数不变）。"""

    rebuilt_facts: int
    rebuilt_edges: int
    skipped: int
```

**3.7 预览端点加 `versionId` / `html=1`（`backend/app/api/v1/documents.py:272-357`）。** 把函数签名与源件读取替换为：

```python
async def previewDocument(
    documentKey: str,
    versionId: int | None = Query(default=None, alias="versionId"),
    htmlOnly: bool = Query(default=False, alias="html"),
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> Response:
```

```python
    catalog = await _resolveDocument(session, documentKey, service, _user)
    try:
        source = await _loadSourceByVersion(session, catalog, versionId)
    except ObjectStorageError as exc:
        logger.exception("文档预览读取失败: document_key=%s version_id=%s", documentKey, versionId)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=MSG_DOCUMENT_SOURCE_UNAVAILABLE) from exc
    if source is None:
        detail = (
            MSG_DOCUMENT_SOURCE_VERSION_NOT_FOUND.format(id=documentKey)
            if versionId is not None
            else MSG_DOCUMENT_SOURCE_NOT_FOUND.format(id=documentKey)
        )
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)

    if source.previewKind in (KIND_PDF, KIND_IMAGE):
        target = f"/api/v1/documents/{documentKey}/source"
        if versionId is not None:
            target += f"?versionId={versionId}"
        return RedirectResponse(url=target, status_code=status.HTTP_302_FOUND)

    if source.previewKind == KIND_OFFICE and not htmlOnly:
```

（`if source.previewKind == KIND_OFFICE and not htmlOnly:` 之后的 LibreOffice→PDF 分支保持原样；`renderPreview` 调用不变。）

**3.8 锚点端点（插在 `previewDocument` 之后、`listDocumentImages` 之前）：**

```python
_MAX_ANCHOR_TEXT_EXCERPT = 80
_MAX_ANCHOR_BLOCK_IDS = 50


def _anchorRead(block: Any) -> DocumentPreviewAnchorRead:
    locator = block.locator or {}
    text = block.text or ""
    excerpt = text[:_MAX_ANCHOR_TEXT_EXCERPT] + ("…" if len(text) > _MAX_ANCHOR_TEXT_EXCERPT else "")
    return DocumentPreviewAnchorRead(
        block_id=block.block_id,
        anchor_id=anchorIdForBlock(block.block_no),
        page=locator.get("page"),
        section_name=locator.get("sectionName"),
        paragraph_no=locator.get("paragraphNo") if locator.get("paragraphNo") is not None else block.block_no,
        text_excerpt=excerpt,
    )


@router.get(
    "/{documentKey}/preview/anchor",
    response_model=list[DocumentPreviewAnchorRead],
    summary="引用锚点：blockId → 渲染 HTML 的 blk-*（PDF/图片返回空数组）",
)
async def getPreviewAnchors(
    documentKey: str,
    versionId: int | None = Query(default=None, alias="versionId"),
    blockIds: str = Query(default="", alias="blockIds", max_length=2000),
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> list[DocumentPreviewAnchorRead]:
    """ACL 与 ``/source`` 同口径；未知 blockIds 直接忽略（不泄露他人块存在性）。

    只对服务端渲染 HTML 的类别返回锚点：PDF / IMAGE 无渲染器 ⇒ 空数组，
    前端据此维持「打开原件 + 页号提示」。
    """
    from sqlalchemy import select

    from app.domain.document_pipeline_models import (
        PARSE_STATUS_READY,
        DocumentBlock,
        DocumentParseRun,
    )
    from app.services.document_preview_kinds import KIND_IMAGE, KIND_PDF, kindFor
    from app.services.document_preview_renderer import anchorIdForBlock
    from app.services.document_source_service import filenameFromSourceKey

    catalog = await _resolveDocument(session, documentKey, service, _user)
    version = await _resolveImageVersion(session, catalog, versionId)
    filename = filenameFromSourceKey(version.source_key, catalog.document_name)
    kind = kindFor(version.mime_type or catalog.mime_type, filename)
    if kind in (KIND_PDF, KIND_IMAGE):
        return []

    wanted = [blockId for blockId in blockIds.split(",") if blockId]
    if not wanted:
        return []
    if len(wanted) > _MAX_ANCHOR_BLOCK_IDS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"blockIds 最多 {_MAX_ANCHOR_BLOCK_IDS} 个",
        )

    run = (
        await session.execute(
            select(DocumentParseRun)
            .where(
                DocumentParseRun.version_id == version.id,
                DocumentParseRun.quality_status == PARSE_STATUS_READY,
            )
            .order_by(DocumentParseRun.run_no.desc())
            .limit(1)
        )
    ).scalars().first()
    if run is None:
        return []

    rows = (
        await session.execute(
            select(DocumentBlock)
            .where(
                DocumentBlock.parse_run_id == run.id,
                DocumentBlock.block_id.in_(wanted),
            )
            .order_by(DocumentBlock.block_no.asc())
        )
    ).scalars().all()
    return [_anchorRead(block) for block in rows]
```

**3.9 导入。** `documents.py` 顶部 `from app.domain.schemas import (...)` 追加 `DocumentGraphRebuildRead, DocumentPreviewAnchorRead`。

- [ ] **Step 4: 跑测试确认通过**

```bash
cd backend
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd' \
.venv/bin/python -m pytest \
  app/tests/unit/test_document_preview_renderer.py \
  app/tests/integration/test_document_source_api.py -q -p no:randomly
```
Expected: 全绿。重点断言：单元测试三个格式 `_renderedAnchorIds == [anchorIdForBlock(paragraph_no)]`；集成测试 `blk-0001` 出现在 HTML、锚点端点返回 `blk-0001/blk-0002`、未知 id 空数组、跨文档 versionId 404、L3 403。

- [ ] **Step 5: 提交**

```bash
git add \
  backend/app/services/document_preview_renderer.py \
  backend/app/domain/schemas.py \
  backend/app/api/v1/documents.py \
  backend/app/tests/unit/test_document_preview_renderer.py \
  backend/app/tests/integration/test_document_source_api.py
git commit -m "feat(documents): 批 5d T1 — 预览块级 blk-* 锚点 + 锚点查询端点（预览支持 versionId/html=1）"
```

---

### Task 2: 前端引用点击分流与滚动高亮

**Files:**
- Modify: `frontend/src/api/document.ts`（`fetchDocumentSource` 之后加锚点 / 预览 HTML / 可高亮判定）
- Modify: `frontend/src/components/documents/DocumentQaCitationList.tsx:116-211`
- Create: `frontend/src/pages/DocumentPreviewPage.tsx`
- Modify: `frontend/src/App.tsx`（import + `<Route path="preview" ...>`，放在 `documents` 路由附近）
- Modify: `frontend/src/i18n/zh-CN.ts:3931` / `frontend/src/i18n/en-US.ts:3928`
- Test: `frontend/src/tests/DocumentQaCitation.test.tsx`（mock 增补）
- Test: `frontend/src/tests/DocumentQaCitationImage.test.tsx`（mock 增补）
- Test: `frontend/src/tests/DocumentQaCitationHighlight.test.tsx`（新建）
- Test: `frontend/src/tests/DocumentPreviewPage.test.tsx`（新建）
- Test: `frontend/src/tests/documentApi.test.ts`（改）

**Interfaces:**
- Produces: `fetchDocumentPreviewAnchors(key, versionId, blockIds): Promise<PreviewAnchor[]>`
- Produces: `fetchDocumentPreviewHtml(key, versionId?): Promise<string>`（`httpClient` 带 Bearer，`responseType: "text"`，请求 `?html=1`）
- Produces: `isHighlightableDocument(name: string): boolean`
- Produces: `applyAnchorHighlight(frameDoc: Document, anchorId: string): boolean`（导出便于单测）
- 行为：可高亮格式 + 有锚点 ⇒ `window.open("/preview?documentKey=…&versionId=…#blk-…")`；可高亮但无锚点 ⇒ 打开 `/preview?...`（无 hash）；PDF/图片 ⇒ 维持 `fetchDocumentSource` 打开原件。

- [ ] **Step 1: 写失败测试**

```tsx
// frontend/src/tests/DocumentQaCitationHighlight.test.tsx
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const docApi = vi.hoisted(() => ({
  fetchDocumentSource: vi.fn(),
  fetchDocumentPreviewAnchors: vi.fn(),
  fetchDocumentImages: vi.fn().mockResolvedValue([]),
  fetchImageBlob: vi.fn(),
  // 组件点引用时会先判格式；PDF ⇒ false，Office ⇒ true
  isHighlightableDocument: (name: string) => !name.toLowerCase().endsWith(".pdf"),
}));
vi.mock("../api/document", () => docApi);

vi.mock("../i18n", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

import { DocumentQaCitationList } from "../components/documents/DocumentQaCitationList";
import type { DocQaCitation } from "../types/document";

function citation(overrides: Partial<DocQaCitation> = {}): DocQaCitation {
  return {
    id: 1,
    document_id: "DOC-A",
    document_name: "合同.docx",
    chunk_text: "第五章 违约责任……",
    score: 0.9,
    versionId: 7,
    pageNumber: 3,
    sectionName: "违约责任",
    paragraphNo: 2,
    blockIds: ["b_1_0002"],
    ...overrides,
  };
}

describe("DocumentQaCitationList 引用点击分流", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    docApi.fetchDocumentSource.mockResolvedValue({
      url: "blob:mock-source",
      filename: "doc.pdf",
      revoke: vi.fn(),
    });
    vi.spyOn(window, "open").mockReturnValue({} as Window);
  });

  it("Office 引用有锚点 ⇒ 打开 /preview 并带 #blk-（不走 blob URL）", async () => {
    docApi.fetchDocumentPreviewAnchors.mockResolvedValue([
      {
        blockId: "b_1_0002",
        anchorId: "blk-0002",
        page: 3,
        sectionName: "违约责任",
        paragraphNo: 2,
        textExcerpt: "第五章 违约责任……",
      },
    ]);
    render(<DocumentQaCitationList citations={[citation()]} />);
    fireEvent.click(screen.getByRole("link", { name: "打开原文：合同.docx" }));
    await waitFor(() => expect(docApi.fetchDocumentPreviewAnchors).toHaveBeenCalledTimes(1));
    expect(docApi.fetchDocumentPreviewAnchors).toHaveBeenCalledWith("DOC-A", 7, ["b_1_0002"]);
    expect(window.open).toHaveBeenCalledWith(
      "/preview?documentKey=DOC-A&versionId=7#blk-0002",
      "_blank",
    );
    expect(docApi.fetchDocumentSource).not.toHaveBeenCalled();
  });

  it("Office 引用无锚点 ⇒ 打开整篇 preview（无 hash）", async () => {
    docApi.fetchDocumentPreviewAnchors.mockResolvedValue([]);
    render(<DocumentQaCitationList citations={[citation({ blockIds: [] })]} />);
    fireEvent.click(screen.getByRole("link", { name: "打开原文：合同.docx" }));
    await waitFor(() => expect(docApi.fetchDocumentPreviewAnchors).toHaveBeenCalledTimes(1));
    expect(window.open).toHaveBeenCalledWith(
      "/preview?documentKey=DOC-A&versionId=7",
      "_blank",
    );
    expect(docApi.fetchDocumentSource).not.toHaveBeenCalled();
  });

  it("PDF 引用维持 /source 直出（不查锚点）", async () => {
    render(<DocumentQaCitationList citations={[citation({ document_name: "合同.pdf" })]} />);
    fireEvent.click(screen.getByRole("link", { name: "打开原文：合同.pdf" }));
    await waitFor(() => expect(docApi.fetchDocumentSource).toHaveBeenCalledTimes(1));
    expect(docApi.fetchDocumentSource).toHaveBeenCalledWith("DOC-A", "inline", 7);
    expect(docApi.fetchDocumentPreviewAnchors).not.toHaveBeenCalled();
  });
});
```

```tsx
// frontend/src/tests/DocumentPreviewPage.test.tsx
import { describe, expect, it } from "vitest";
import { applyAnchorHighlight } from "../pages/DocumentPreviewPage";

function makeDoc(html: string): Document {
  return new DOMParser().parseFromString(html, "text/html");
}

describe("applyAnchorHighlight", () => {
  it("目标存在 ⇒ 加高亮 class 并注入样式", () => {
    const doc = makeDoc('<html><head></head><body><p id="blk-0002">命中</p></body></html>');
    const scrolled: string[] = [];
    const target = doc.getElementById("blk-0002");
    expect(target).not.toBeNull();
    if (target) {
      target.scrollIntoView = () => scrolled.push("blk-0002");
    }
    expect(applyAnchorHighlight(doc, "blk-0002")).toBe(true);
    expect(target?.classList.contains("doc-anchor-highlight")).toBe(true);
    expect(doc.head.textContent).toContain(".doc-anchor-highlight");
    expect(scrolled).toEqual(["blk-0002"]);
  });

  it("目标不存在 ⇒ 返回 false，不抛错", () => {
    const doc = makeDoc("<html><head></head><body></body></html>");
    expect(applyAnchorHighlight(doc, "blk-9999")).toBe(false);
  });

  it("空锚点 ⇒ 返回 false", () => {
    const doc = makeDoc("<html><head></head><body></body></html>");
    expect(applyAnchorHighlight(doc, "")).toBe(false);
  });
});
```

```ts
// frontend/src/tests/documentApi.test.ts（在 import 列表加两个新函数，并追加用例）
import {
  fetchDocumentPreviewAnchors,
  fetchDocumentPreviewHtml,
} from "../api/document";

it("fetchDocumentPreviewAnchors 带 versionId + blockIds", async () => {
  httpMock.get.mockResolvedValue({ data: [] });
  await fetchDocumentPreviewAnchors("DOC-A", 7, ["b_1_0002", "b_1_0003"]);
  expect(httpMock.get).toHaveBeenCalledWith("/documents/DOC-A/preview/anchor", {
    params: { versionId: 7, blockIds: "b_1_0002,b_1_0003" },
  });
});

it("fetchDocumentPreviewHtml 请求 html=1 并返回字符串", async () => {
  httpMock.get.mockResolvedValue({
    data: '<html><body><p id="blk-0001">x</p></body></html>',
    headers: { "content-type": "text/html; charset=utf-8" },
  });
  const html = await fetchDocumentPreviewHtml("DOC-A", 7);
  expect(httpMock.get).toHaveBeenCalledWith("/documents/DOC-A/preview", {
    params: { html: 1, versionId: 7 },
    responseType: "text",
    silentErrors: true,
  });
  expect(html).toContain('id="blk-0001"');
});
```

```tsx
// frontend/src/tests/DocumentQaCitation.test.tsx（只改 mock，避免既有用例因缺新导出而红）
const docApi = vi.hoisted(() => ({
  fetchDocumentSource: vi.fn(),
  fetchDocumentPreviewAnchors: vi.fn().mockResolvedValue([]),
  fetchDocumentImages: vi.fn().mockResolvedValue([]),
  fetchImageBlob: vi.fn(),
  searchDocumentsQa: vi.fn(),
  // 既有用例都断言 /source 路径 ⇒ 一律 false（不看扩展名）
  isHighlightableDocument: () => false,
}));
```

```tsx
// frontend/src/tests/DocumentQaCitationImage.test.tsx（docApi mock 同样补一行）
isHighlightableDocument: () => false,
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd frontend
npm test -- --run src/tests/DocumentQaCitationHighlight.test.tsx src/tests/DocumentPreviewPage.test.tsx src/tests/documentApi.test.ts src/tests/DocumentQaCitation.test.tsx
```
Expected: 新文件 **FAIL** —— 三个 API 未导出、`DocumentPreviewPage` 不存在、分流逻辑仍走 `fetchDocumentSource`。

- [ ] **Step 3: 最小实现**

**3.1 API（`frontend/src/api/document.ts`，`fetchDocumentSource` 之后插入）：**

```ts
export interface PreviewAnchor {
  blockId: string;
  anchorId: string;
  page: number | null;
  sectionName: string | null;
  paragraphNo: number | null;
  textExcerpt: string;
}

const HIGHLIGHTABLE_EXTENSIONS = new Set([
  "docx", "xlsx", "xls", "pptx",
  "txt", "text", "csv", "md", "markdown", "html", "htm", "svg",
]);

/** 服务端会渲染成 HTML 的格式 ⇒ 才值得查锚点；PDF/图片直接走原件。 */
export function isHighlightableDocument(name: string): boolean {
  const dot = name.lastIndexOf(".");
  if (dot < 0) return false;
  return HIGHLIGHTABLE_EXTENSIONS.has(name.slice(dot + 1).toLowerCase());
}

/** 引用块 id → 预览 HTML 的 `blk-*` 锚点；PDF/图片端点返回空数组。 */
export async function fetchDocumentPreviewAnchors(
  key: number | string,
  versionId: number | undefined,
  blockIds: string[],
): Promise<PreviewAnchor[]> {
  const res = await httpClient.get<PreviewAnchor[]>(`${BASE}/${key}/preview/anchor`, {
    params: {
      ...(versionId !== undefined ? { versionId } : {}),
      blockIds: blockIds.join(","),
    },
  });
  return res.data;
}

/**
 * 取回服务端渲染的预览 HTML（Bearer 走 httpClient）。
 *
 * `html=1` 强制 OFFICE 走服务端 HTML（跳过 LibreOffice→PDF 转换）；
 * 只对 `isHighlightableDocument` 为真的格式调用（PDF 会 302，不在此路径）。
 */
export async function fetchDocumentPreviewHtml(
  key: number | string,
  versionId?: number,
): Promise<string> {
  const res = await httpClient.get<string>(`${BASE}/${key}/preview`, {
    params: { html: 1, ...(versionId !== undefined ? { versionId } : {}) },
    responseType: "text",
    silentErrors: true,
  });
  const contentType = typeof res.headers["content-type"] === "string" ? res.headers["content-type"] : "";
  return contentType.includes("text/html") ? res.data : "";
}
```

**3.2 引用组件（`DocumentQaCitationList.tsx`）。** 替换 `openCitationSource`（`:128-149`）为：

```tsx
  const openCitationSource = async (citation: DocQaCitation): Promise<void> => {
    try {
      if (isHighlightableDocument(citation.document_name)) {
        const anchors = await fetchDocumentPreviewAnchors(
          citation.document_id,
          citation.versionId ?? undefined,
          citation.blockIds ?? [],
        );
        const query = new URLSearchParams({ documentKey: citation.document_id });
        if (citation.versionId != null) query.set("versionId", String(citation.versionId));
        const hash = anchors.length > 0 ? `#${anchors[0].anchorId}` : "";
        window.open(`/preview?${query.toString()}${hash}`, "_blank");
        return;
      }
      const { url, filename, revoke } = await fetchDocumentSource(
        citation.document_id,
        "inline",
        citation.versionId ?? undefined,
      );
      const opened = window.open(url, "_blank");
      if (!opened) {
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = filename;
        anchor.click();
      }
      window.setTimeout(() => revoke(), BLOB_REVOKE_DELAY_MS);
    } catch {
      // handled by interceptor
    }
  };
```

导入追加：`import { fetchDocumentPreviewAnchors, fetchDocumentSource, fetchDocumentImages, fetchImageBlob, isHighlightableDocument } from "../../api/document";`

**3.3 预览页（新建 `frontend/src/pages/DocumentPreviewPage.tsx`）：**

```tsx
import { useEffect, useRef, useState } from "react";
import { Spin, Typography } from "antd";
import { useLocation } from "react-router-dom";
import { fetchDocumentPreviewHtml } from "../api/document";
import { useTranslation } from "../i18n";

const { Text } = Typography;
const HIGHLIGHT_CLASS = "doc-anchor-highlight";
const HIGHLIGHT_STYLE = `.${HIGHLIGHT_CLASS}{background:#fff7b2;box-shadow:0 0 0 2px #faad14;border-radius:3px;scroll-margin-top:24px}`;

/** 在 iframe 文档内滚动到锚点并加高亮；找不到 ⇒ false（整篇预览照常可看）。 */
export function applyAnchorHighlight(frameDoc: Document, anchorId: string): boolean {
  if (!anchorId) return false;
  const target = frameDoc.getElementById(anchorId);
  if (!target) return false;
  const style = frameDoc.createElement("style");
  style.textContent = HIGHLIGHT_STYLE;
  frameDoc.head.appendChild(style);
  target.classList.add(HIGHLIGHT_CLASS);
  target.scrollIntoView({ block: "center" });
  return true;
}

export default function DocumentPreviewPage() {
  const { t } = useTranslation();
  const location = useLocation();
  const frameRef = useRef<HTMLIFrameElement>(null);
  const [html, setHtml] = useState("");
  const [error, setError] = useState<string | null>(null);
  const params = new URLSearchParams(location.search);
  const documentKey = params.get("documentKey") ?? "";
  const versionIdText = params.get("versionId");
  const versionId = versionIdText !== null && versionIdText !== "" ? Number(versionIdText) : undefined;
  const anchorId = location.hash.replace(/^#/, "");

  useEffect(() => {
    if (!documentKey) {
      setError(t("documentPreviewPage.missingKey"));
      return;
    }
    let cancelled = false;
    fetchDocumentPreviewHtml(documentKey, versionId)
      .then((value) => {
        if (cancelled) return;
        if (!value) setError(t("documentPreviewPage.loadFailed"));
        else setHtml(value);
      })
      .catch(() => {
        if (!cancelled) setError(t("documentPreviewPage.loadFailed"));
      });
    return () => {
      cancelled = true;
    };
  }, [documentKey, versionId, t]);

  const onFrameLoad = (): void => {
    const frameDoc = frameRef.current?.contentDocument;
    if (frameDoc && anchorId) applyAnchorHighlight(frameDoc, anchorId);
  };

  return (
    <div>
      <Typography.Title level={5}>{t("documentPreviewPage.title")}</Typography.Title>
      {error !== null && <Text type="danger">{error}</Text>}
      {error === null && html === "" && <Spin />}
      {html !== "" && (
        <iframe
          ref={frameRef}
          title={t("documentPreviewPage.frameTitle")}
          sandbox="allow-same-origin"
          srcDoc={html}
          onLoad={onFrameLoad}
          style={{ width: "100%", height: "calc(100vh - 140px)", border: 0 }}
        />
      )}
    </div>
  );
}
```

**3.4 路由（`frontend/src/App.tsx`）。** 顶部 import 加 `import DocumentPreviewPage from "./pages/DocumentPreviewPage";`；在 `<Route path="documents" element={<DocumentsPage />} />` 下一行插入：

```tsx
        <Route path="preview" element={<DocumentPreviewPage />} />
```

**3.5 i18n（`zh-CN.ts` 的 `documents` 段后、`en-US.ts` 对应位置插入同名键）：**

```ts
  documentPreviewPage: {
    title: "文档预览",
    frameTitle: "文档预览内容",
    missingKey: "缺少文档标识，无法打开预览",
    loadFailed: "预览加载失败，请改用「原文」查看",
  },
```

```ts
  documentPreviewPage: {
    title: "Document preview",
    frameTitle: "Document preview content",
    missingKey: "Missing document identifier; preview cannot be opened",
    loadFailed: "Preview failed to load; use Source instead",
  },
```

- [ ] **Step 4: 跑测试确认通过**

```bash
cd frontend
npm test -- --run src/tests/DocumentQaCitationHighlight.test.tsx src/tests/DocumentPreviewPage.test.tsx src/tests/documentApi.test.ts src/tests/DocumentQaCitation.test.tsx src/tests/DocumentQaCitationImage.test.tsx
npx tsc --noEmit
```
Expected: 全绿；Office 用例 `window.open` 收到 `/preview?...&versionId=7#blk-0002`；PDF 用例只调 `fetchDocumentSource`；`applyAnchorHighlight` 三个用例绿；`tsc` 无任何 `any` / `.at()` 报错。

- [ ] **Step 5: 提交**

```bash
git add \
  frontend/src/api/document.ts \
  frontend/src/components/documents/DocumentQaCitationList.tsx \
  frontend/src/pages/DocumentPreviewPage.tsx \
  frontend/src/App.tsx \
  frontend/src/i18n/zh-CN.ts frontend/src/i18n/en-US.ts \
  frontend/src/tests/DocumentQaCitation.test.tsx \
  frontend/src/tests/DocumentQaCitationHighlight.test.tsx \
  frontend/src/tests/DocumentPreviewPage.test.tsx \
  frontend/src/tests/documentApi.test.ts
git commit -m "feat(documents): 批 5d T2 — 引用点击分流 /preview#blk-* + iframe 滚动高亮（PDF 维持原件）"
```

---

### Task 3: REGRAPH 重建编排 + 端点（复用批 5a 入图）

**Files:**
- Create: `backend/app/services/contract_regraph_service.py`
- Modify: `backend/app/api/v1/documents.py`（新增 `POST /{catalogId:int}/graph/rebuild`，放在 `getPreviewAnchors` 之后）
- Modify: `backend/app/domain/schemas.py`（T1 已加 `DocumentGraphRebuildRead`）
- Test: `backend/app/tests/integration/test_document_graph_rebuild_api.py`（新建）

**Interfaces:**
- Produces: `contract_regraph_service.RebuildResult(rebuilt_facts, rebuilt_edges, skipped)`
- Produces: `rebuildDocumentFacts(session: AsyncSession, catalog: DocumentCatalog) -> RebuildResult`
- Produces: `POST /api/v1/documents/{catalogId}/graph/rebuild` → `DocumentGraphRebuildRead`（JSON：`rebuiltFacts` / `rebuiltEdges` / `skipped`）
- Depends on（不新造）：`contract_graph_service.buildFactGraphPayload` / `publishFactToGraph`（`:75-106` / `:258-260`）
- 语义：只读 `catalog.published_version_id` 指向版本 + `status='ACCEPTED'`；Neo4j 不可达 ⇒ 503 且不写任何图；单条失败 ⇒ `skipped++` + warning；不 commit DB。

- [ ] **Step 1: 写失败测试**

```python
# backend/app/tests/integration/test_document_graph_rebuild_api.py
"""批 5d T3：REGRAPH 从当前发布版本 ACCEPTED 候选重放图谱证据（真实 PG + Neo4j）。"""
from __future__ import annotations

import os
import uuid

import pytest
from httpx import AsyncClient

from app.infrastructure import neo4j_client as neo4j

pytestmark = pytest.mark.integration

ADMIN = {"X-User-Id": "graph-admin", "X-User-Roles": "admin"}
NON_ADMIN = {"X-User-Id": "graph-viewer", "X-User-Roles": "user"}
_CLEAR_FACTS_CQL = "MATCH (f:Fact) DETACH DELETE f"


def _candidate(catalogId: int, versionId: int, *, clauseNo: str, status: str, h: str):
    from app.domain.contract_clause_models import ContractClauseCandidate

    return ContractClauseCandidate(
        catalog_id=catalogId,
        version_id=versionId,
        status=status,
        clause_no=clauseNo,
        clause_type="penalty",
        title=f"条款 {clauseNo}",
        content=f"条款正文 {clauseNo}",
        amount="1000",
        effective_date="2026-01-01",
        counterparty="苏州精密部件有限公司",
        contract_no="HT-2026-1206-001",
        page_number=1,
        block_ids=["b_1_0001"],
        confidence=0.9,
        llm_model="test-llm",
        evidence_refs=[{"versionId": versionId, "blockId": "b_1_0001"}],
        content_hash=h,
    )


async def _seed(dbSession, *, withPublishedVersion: bool = True):
    from app.domain.document_pipeline_models import DocumentVersion
    from app.domain.models import DocumentCatalog

    catalog = DocumentCatalog(
        document_id=f"DOC-REGRAPH-{uuid.uuid4().hex[:8]}",
        document_name="合同.docx",
        document_type="CONTRACT",
        security_level="L1",
        status="ACTIVE",
        version="v1.0",
    )
    dbSession.add(catalog)
    await dbSession.flush()
    version = DocumentVersion(
        catalog_id=catalog.id,
        version_no=1,
        version_label="v1.0",
        source_key=f"s3://qa-knowledge-sources/sources/{uuid.uuid4().hex}.docx",
        sha256="a" * 64,
        mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        file_size=10,
        created_by="seed",
        status="PUBLISHED",
    )
    dbSession.add(version)
    await dbSession.flush()
    if withPublishedVersion:
        catalog.published_version_id = version.id
    dbSession.add(_candidate(catalog.id, version.id, clauseNo="5.1", status="ACCEPTED", h="1" * 64))
    dbSession.add(_candidate(catalog.id, version.id, clauseNo="5.2", status="ACCEPTED", h="2" * 64))
    dbSession.add(_candidate(catalog.id, version.id, clauseNo="5.3", status="REJECTED", h="3" * 64))
    await dbSession.commit()
    await dbSession.refresh(catalog)
    return catalog, version


@pytest.fixture(autouse=True)
def requireNeo4jAndCleanGraph():
    if not os.environ.get("TEST_NEO4J_URI"):
        pytest.skip("TEST_NEO4J_URI 未配置，跳过 REGRAPH 集成测试")
    if not neo4j.isNeo4jAvailable():
        pytest.skip("Neo4j 不可达，跳过 REGRAPH 集成测试")
    neo4j.deleteBusinessGraph()
    with neo4j.getDriver().session() as session:
        session.run(_CLEAR_FACTS_CQL)
    yield
    neo4j.deleteBusinessGraph()
    with neo4j.getDriver().session() as session:
        session.run(_CLEAR_FACTS_CQL)


async def test_rebuild_writes_only_accepted_candidates(
    client: AsyncClient, dbSession
) -> None:
    catalog, _version = await _seed(dbSession)

    resp = await client.post(
        f"/api/v1/documents/{catalog.id}/graph/rebuild", headers=ADMIN
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"rebuiltFacts": 2, "rebuiltEdges": 2, "skipped": 0}

    facts = neo4j.listFacts()
    assert len(facts) == 2
    assert all(fact["evidenceCount"] == 1 for fact in facts)
    assert all(
        evidence["documentId"] == catalog.document_id
        for fact in facts
        for evidence in fact["evidences"]
    )


async def test_rebuild_is_idempotent(client: AsyncClient, dbSession) -> None:
    catalog, _version = await _seed(dbSession)
    url = f"/api/v1/documents/{catalog.id}/graph/rebuild"

    first = await client.post(url, headers=ADMIN)
    second = await client.post(url, headers=ADMIN)
    assert first.status_code == 200 and second.status_code == 200
    assert first.json() == second.json() == {"rebuiltFacts": 2, "rebuiltEdges": 2, "skipped": 0}

    facts = neo4j.listFacts()
    assert len(facts) == 2
    assert sum(fact["evidenceCount"] for fact in facts) == 2


async def test_rebuild_without_accepted_returns_zero(client: AsyncClient, dbSession) -> None:
    from sqlalchemy import select

    from app.domain.contract_clause_models import (
        CANDIDATE_STATUS_ACCEPTED,
        CANDIDATE_STATUS_CANDIDATE,
        ContractClauseCandidate,
    )

    catalog, _version = await _seed(dbSession)
    rows = (
        await dbSession.execute(
            select(ContractClauseCandidate).where(
                ContractClauseCandidate.catalog_id == catalog.id,
                ContractClauseCandidate.status == CANDIDATE_STATUS_ACCEPTED,
            )
        )
    ).scalars().all()
    for row in rows:
        row.status = CANDIDATE_STATUS_CANDIDATE
    await dbSession.commit()

    resp = await client.post(f"/api/v1/documents/{catalog.id}/graph/rebuild", headers=ADMIN)
    assert resp.status_code == 200
    assert resp.json() == {"rebuiltFacts": 0, "rebuiltEdges": 0, "skipped": 0}
    assert neo4j.listFacts() == []


async def test_rebuild_requires_admin(client: AsyncClient, dbSession) -> None:
    catalog, _version = await _seed(dbSession)
    resp = await client.post(
        f"/api/v1/documents/{catalog.id}/graph/rebuild", headers=NON_ADMIN
    )
    assert resp.status_code == 403, resp.text
    assert neo4j.listFacts() == []


async def test_rebuild_without_published_version_is_404(
    client: AsyncClient, dbSession
) -> None:
    catalog, _version = await _seed(dbSession, withPublishedVersion=False)
    resp = await client.post(
        f"/api/v1/documents/{catalog.id}/graph/rebuild", headers=ADMIN
    )
    assert resp.status_code == 404, resp.text
    assert neo4j.listFacts() == []
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend
pgrep -fl pytest
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd' \
TEST_NEO4J_URI='bolt://localhost:7688' \
.venv/bin/python -m pytest app/tests/integration/test_document_graph_rebuild_api.py -q -p no:randomly
```
Expected: 全部 **FAIL**（端点 404 / `contract_regraph_service` 不存在）；Neo4j 用例在未配置时按预期 skip，不冒充通过。

- [ ] **Step 3: 最小实现**

**3.1 新服务（`backend/app/services/contract_regraph_service.py`）：**

```python
"""REGRAPH：从当前发布版本的 ACCEPTED 条款候选重放图谱证据（批 5d T3）。

**为什么不做成 job**：`document_processing_job.kind` CHECK 只有
``('FULL','INDEX_ONLY')``，扩值要动迁移 + Worker 分派 + stage 语义；而本动作
幂等、秒级、无解析/无向量 ⇒ 同步管理端点更直接。

**唯一写路径**：复用批 5a 的 ``buildFactGraphPayload`` / ``publishFactToGraph``。
不得另写 Cypher 旁路 —— 否则事实键、证据边锚点、补偿语义都会与复核发布漂移。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.contract_clause_models import (
    CANDIDATE_STATUS_ACCEPTED,
    ContractClauseCandidate,
)
from app.domain.document_pipeline_models import DocumentVersion
from app.domain.exceptions import NotFoundError

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RebuildResult:
    """一次重建的回执（同一文档 + 同一版本重复调用计数不变）。"""

    rebuilt_facts: int
    rebuilt_edges: int
    skipped: int


async def rebuildDocumentFacts(
    session: AsyncSession, catalog: Any
) -> RebuildResult:
    """按当前发布版本 ACCEPTED 候选重建 Contract 锚点 + Fact + 证据边。

    - 只取 ``catalog.published_version_id``（换版中的 PENDING 不算当前发布版本）；
    - 只取 ``status='ACCEPTED'``（REJECTED / NEEDS_EVIDENCE 永不入图）；
    - ``rebuilt_facts`` = 成功写入的**不同 factKey** 数；
      ``rebuiltEdges`` = 同文档同版本每个事实一条证据边 ⇒ 同值；
    - 单条失败跳过并 warning（``skipped++``），继续其余；
    - **不 commit DB**（本服务只读候选表，没有任何 DB 写）。
    """
    from app.services.contract_graph_service import (
        buildFactGraphPayload,
        publishFactToGraph,
    )

    if catalog.published_version_id is None:
        raise NotFoundError(f"文档 {catalog.document_id} 没有发布版本，无可重建的事实来源")
    version = await session.get(DocumentVersion, catalog.published_version_id)
    if version is None or version.catalog_id != catalog.id:
        raise NotFoundError(f"文档 {catalog.document_id} 的发布版本指针无效")

    candidates = (
        (
            await session.execute(
                select(ContractClauseCandidate)
                .where(
                    ContractClauseCandidate.catalog_id == catalog.id,
                    ContractClauseCandidate.version_id == version.id,
                    ContractClauseCandidate.status == CANDIDATE_STATUS_ACCEPTED,
                )
                .order_by(ContractClauseCandidate.id.asc())
            )
        )
        .scalars()
        .all()
    )

    factKeys: set[str] = set()
    skipped = 0
    for candidate in candidates:
        try:
            payload = buildFactGraphPayload(
                candidate,
                documentId=catalog.document_id,
                documentName=catalog.document_name,
                documentType=catalog.document_type,
            )
            await publishFactToGraph(payload)
            factKeys.add(payload.factKey)
        except Exception as exc:  # noqa: BLE001 - 单条失败跳过，不拖垮整次重建
            skipped += 1
            logger.warning(
                "REGRAPH 单条失败已跳过：candidate_id=%s document=%s err=%s",
                candidate.id,
                catalog.document_id,
                exc,
                exc_info=True,
            )

    return RebuildResult(
        rebuilt_facts=len(factKeys),
        rebuilt_edges=len(factKeys),
        skipped=skipped,
    )
```

**3.2 端点（`backend/app/api/v1/documents.py`，`getPreviewAnchors` 之后插入）：**

```python
@router.post(
    "/{catalogId:int}/graph/rebuild",
    response_model=DocumentGraphRebuildRead,
    summary="REGRAPH：按当前发布版本 ACCEPTED 条款候选重建图谱证据（admin）",
)
async def rebuildDocumentGraph(
    catalogId: int,
    admin=Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> DocumentGraphRebuildRead:
    """幂等管理动作：Contract 锚点 + Fact + EVIDENCED_BY 证据边。

    - **admin-only**（``requireAdmin`` ⇒ 403）；
    - ACL 同 ``/source``（``service.getDocument`` 密级闸 ⇒ 403 / 404）；
    - 只重建该文档当前发布版本的 ACCEPTED 候选，不动其它文档/本体图/业务实体图；
    - Neo4j 不可达 ⇒ 503，且**不写任何图**（预检在任何写之前）；
    - 单条失败由服务层跳过并计入 ``skipped``，其余继续。
    """
    import asyncio

    from app.domain.exceptions import NotFoundError
    from app.infrastructure import neo4j_client as neo4j
    from app.services.contract_regraph_service import rebuildDocumentFacts

    catalog = await _resolveDocument(session, str(catalogId), service, admin)
    if not await asyncio.to_thread(neo4j.isNeo4jAvailable):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="图谱服务不可用，未执行重建",
        )
    result = await rebuildDocumentFacts(session, catalog)
    return DocumentGraphRebuildRead(
        rebuilt_facts=result.rebuilt_facts,
        rebuilt_edges=result.rebuilt_edges,
        skipped=result.skipped,
    )
```

**3.3 导入。** `documents.py` 顶部依赖加 `requireAdmin`：

```python
from app.dependencies import getCurrentUser, getDb, requireAdmin
```

- [ ] **Step 4: 跑测试确认通过**

```bash
cd backend
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd' \
TEST_NEO4J_URI='bolt://localhost:7688' \
.venv/bin/python -m pytest app/tests/integration/test_document_graph_rebuild_api.py -q -p no:randomly
```
Expected: 6 个用例全绿：2 条 ACCEPTED ⇒ `{rebuiltFacts:2, rebuiltEdges:2, skipped:0}`，图里 1 文档 2 事实 2 证据边；重复调用计数不变、图内不翻倍；无 ACCEPTED ⇒ 0；非 admin 403；无发布版本 404；REJECTED 候选不入图。

- [ ] **Step 5: 提交**

```bash
git add \
  backend/app/services/contract_regraph_service.py \
  backend/app/api/v1/documents.py \
  backend/app/domain/schemas.py \
  backend/app/tests/integration/test_document_graph_rebuild_api.py
git commit -m "feat(graph): 批 5d T3 — REGRAPH 端点复用批 5a 入图（当前发布版本 ACCEPTED 候选，幂等）"
```

---

### Task 4: 端到端验证（预览高亮 + REGRAPH 恢复）

**Files:**
- Create: `backend/app/tests/integration/test_batch5d_acceptance.py`
- 复用（不修改）：`backend/app/tests/integration/test_document_source_api.py` 的 `_FakeMinio` / `_createDocument` / `_seedVersionRunBlocks`

**Interfaces:**
- 验证链路 1：Office 源件 → `GET /preview?html=1` 含 `blk-*` → `GET /preview/anchor` 返回同一 `anchorId`。
- 验证链路 2：catalog + 当前发布版本 + 2 条 ACCEPTED 候选 → `POST /graph/rebuild` → 图里 2 Fact + 2 EVIDENCED_BY 边 → 重复调用计数不变。
- 无新增生产代码；本任务是**验收测试**，若红则回到 T1/T3 修实现，不放宽断言。

- [ ] **Step 1: 写验收测试（在 T1–T3 任一缺失时必红）**

```python
# backend/app/tests/integration/test_batch5d_acceptance.py
"""批 5d 端到端验收：页内高亮锚点 + REGRAPH 证据恢复（真实 PG + 真实 Neo4j）。"""
from __future__ import annotations

import io
import os
import uuid
from unittest.mock import patch

import pytest
from httpx import AsyncClient

from app.infrastructure import neo4j_client as neo4j
from app.tests.integration.test_document_source_api import (
    _FakeMinio,
    _createDocument,
    _seedVersionRunBlocks,
)

pytestmark = pytest.mark.integration
ADMIN = {"X-User-Id": "accept-admin", "X-User-Roles": "admin"}
_CLEAR_FACTS_CQL = "MATCH (f:Fact) DETACH DELETE f"


@pytest.fixture(autouse=True)
def fakeMinio():
    fake = _FakeMinio()
    with patch("app.infrastructure.object_storage._getClient", return_value=fake):
        yield fake


@pytest.fixture(autouse=True)
def requireNeo4jAndCleanGraph():
    if not os.environ.get("TEST_NEO4J_URI"):
        pytest.skip("TEST_NEO4J_URI 未配置，跳过批 5d 验收")
    if not neo4j.isNeo4jAvailable():
        pytest.skip("Neo4j 不可达，跳过批 5d 验收")
    neo4j.deleteBusinessGraph()
    with neo4j.getDriver().session() as session:
        session.run(_CLEAR_FACTS_CQL)
    yield
    neo4j.deleteBusinessGraph()
    with neo4j.getDriver().session() as session:
        session.run(_CLEAR_FACTS_CQL)


async def test_office_anchor_and_reebuild_together(client: AsyncClient, dbSession, fakeMinio) -> None:
    from docx import Document
    from app.domain.contract_clause_models import ContractClauseCandidate
    from app.domain.models import DocumentCatalog

    document = Document()
    document.add_heading("第一章 付款", level=1)
    document.add_paragraph("验收后 30 日内支付。")
    buffer = io.BytesIO()
    document.save(buffer)
    content = buffer.getvalue()
    created = await _createDocument(
        client, dbSession, fakeMinio, content=content, filename="验收合同.docx",
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    catalog = await dbSession.get(DocumentCatalog, created["id"])
    version = await _seedVersionRunBlocks(
        dbSession, catalog, content, filename="验收合同.docx", mime=catalog.mime_type
    )

    preview = await client.get(
        f"/api/v1/documents/{created['id']}/preview",
        params={"html": 1, "versionId": version.id},
    )
    assert preview.status_code == 200
    assert 'id="blk-0001"' in preview.text and 'id="blk-0002"' in preview.text
    anchors = await client.get(
        f"/api/v1/documents/{created['id']}/preview/anchor",
        params={"versionId": version.id, "blockIds": "b_1_0001"},
    )
    assert anchors.status_code == 200
    assert anchors.json()[0]["anchorId"] == "blk-0001"

    for index, clauseNo in enumerate(("5.1", "5.2"), start=1):
        dbSession.add(
            ContractClauseCandidate(
                catalog_id=catalog.id,
                version_id=version.id,
                status="ACCEPTED",
                clause_no=clauseNo,
                clause_type="payment",
                title=f"付款条款 {clauseNo}",
                content="验收后 30 日内支付。",
                counterparty="苏州精密部件有限公司",
                contract_no="HT-ACCEPT-001",
                page_number=1,
                block_ids=["b_1_0002"],
                llm_model="test-llm",
                evidence_refs=[{"versionId": version.id, "blockId": "b_1_0002"}],
                content_hash=str(index) * 64,
            )
        )
    await dbSession.commit()

    rebuild = await client.post(
        f"/api/v1/documents/{catalog.id}/graph/rebuild", headers=ADMIN
    )
    assert rebuild.status_code == 200, rebuild.text
    assert rebuild.json() == {"rebuiltFacts": 2, "rebuiltEdges": 2, "skipped": 0}
    facts = neo4j.listFacts()
    assert len(facts) == 2
    assert all(fact["evidenceCount"] == 1 for fact in facts)
    assert all(
        evidence["documentId"] == catalog.document_id
        for fact in facts for evidence in fact["evidences"]
    )

    again = await client.post(
        f"/api/v1/documents/{catalog.id}/graph/rebuild", headers=ADMIN
    )
    assert again.json() == rebuild.json()
    assert sum(fact["evidenceCount"] for fact in neo4j.listFacts()) == 2
```

- [ ] **Step 2: 确认验收测试的红/绿边界**

```bash
cd backend
pgrep -fl pytest
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd' \
TEST_NEO4J_URI='bolt://localhost:7688' \
.venv/bin/python -m pytest app/tests/integration/test_batch5d_acceptance.py -q -p no:randomly
```
Expected: 在 T1/T3 实现前本文件必红（`blk-*` 缺失 / `graph/rebuild` 404；T1 Step 2 / T3 Step 2 已各自记录 RED）。当前分支若仍红 ⇒ 说明 T1–T3 有缺口，按 Step 3 定位；若绿 ⇒ 直接进 Step 4。**禁止**用 skip、放宽断言或删测试换绿。

- [ ] **Step 3: 修缺口（按失败点定位，不新增旁路）**

- 若 `blk-` 缺失：回 T1 检查渲染器枚举顺序是否与 `_parseDocx` / `_parsePptx` 一致（`document.element.body` vs `paragraphs` 是常见错点）。
- 若锚点端点 404：回 T1 检查路由是否在 `documents.router`（不是 `document_jobs`），且 `_resolveImageVersion` 的 catalog 归属约束未被绕过。
- 若重建 200 但图空：回 T3 检查候选查询是否同时带 `catalog_id / version_id / status='ACCEPTED'`，以及是否误调 `seedGraphRelations`（本批不得调用）。
- 若重复调用计数翻倍：检查是否绕开 `publishFactToGraph` 直接写 Cypher（MERGE 语义丢失）。

- [ ] **Step 4: 跑测试确认通过**

```bash
cd backend
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd' \
TEST_NEO4J_URI='bolt://localhost:7688' \
.venv/bin/python -m pytest app/tests/integration/test_batch5d_acceptance.py -q -p no:randomly
```
Expected: 1 passed。若 Neo4j 未起，按测试规范跳过（不算通过）；本地验收必须两者都起。

- [ ] **Step 5: 提交**

```bash
git add backend/app/tests/integration/test_batch5d_acceptance.py
git commit -m "test(documents): 批 5d T4 — 端到端验收（Office 锚点 + REGRAPH 幂等恢复）"
```

---

### Task 5: 文档收口

**Files:**
- Modify: `Harness/wiki/document-pipeline.md`（新增「页内高亮 + REGRAPH」一节）
- Create: `Harness/changes/2026-12-06-batch5d-highlight-regraph/summary.md`
- Test: `backend/app/tests/unit/test_batch5d_doc_contract.py`（新建，作为文档契约门禁）

**Interfaces:**
- 文档必须写清：格式分档（OFFICE/TEXT/MD/HTML 高亮；PDF/图片只开原件）、锚点端点契约、`/preview?html=1&versionId=`、REGRAPH 端点与计数语义、**无迁移**、幂等边界。
- 变更 summary 必含章节：需求 / 任务台账 / 关键实现 / 数据模型（无迁移）/ 验证 / 风险与回滚 / 关联设计稿与计划。

- [ ] **Step 1: 写失败测试（文档契约门禁）**

```python
# backend/app/tests/unit/test_batch5d_doc_contract.py
"""批 5d 文档收口门禁：summary 必须存在且覆盖高亮 + REGRAPH + 无迁移。"""
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
SUMMARY = REPO / "Harness/changes/2026-12-06-batch5d-highlight-regraph/summary.md"
WIKI = REPO / "Harness/wiki/document-pipeline.md"


def test_batch5d_summary_covers_contract() -> None:
    assert SUMMARY.exists(), f"缺少变更 summary：{SUMMARY}"
    text = SUMMARY.read_text(encoding="utf-8")
    for marker in ("页内高亮", "REGRAPH", "无迁移", "blk-", "ACCEPTED", "幂等"):
        assert marker in text, f"summary 缺少关键事实：{marker}"


def test_document_pipeline_wiki_covers_highlights_and_regraph() -> None:
    text = WIKI.read_text(encoding="utf-8")
    for marker in ("blk-", "REGRAPH", "PDF", "幂等"):
        assert marker in text, f"document-pipeline.md 缺少关键事实：{marker}"
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend
.venv/bin/python -m pytest app/tests/unit/test_batch5d_doc_contract.py -q -p no:randomly
```
Expected: **FAIL** —— summary 不存在；wiki 尚无 `blk-` / `REGRAPH` 节。

- [ ] **Step 3: 写文档（最小实现）**

`Harness/changes/2026-12-06-batch5d-highlight-regraph/summary.md` 采用既有 7 段格式：

```markdown
# 变更：2026-12-06-batch5d-highlight-regraph

- **日期**：2026-12-06 ~ 2026-12-07
- **状态**：done（6 任务收口；真实 PG + Neo4j 验收）
- **迁移版本**：**无**（仅读既有候选表 / 块 locator / 图谱）
- **设计稿**：`docs/superpowers/specs/2026-12-06-batch5d-highlight-regraph-design.md`
- **计划**：`docs/superpowers/plans/2026-12-06-batch5d-highlight-regraph.md`
- **分支**：`feat/batch5d-highlight-regraph`

## 1. 需求

引用卡片点回原文要定位到命中位置（V0.1 §2/§7）；图谱证据缺重建入口（§5/§6.6）。

## 2. 任务台账

| Task | 内容 | 状态 |
|---|---|---|
| T1 | 预览块级 blk-* 锚点 + 锚点端点 + preview versionId/html=1 | done |
| T2 | 引用点击分流 + /preview iframe 滚动高亮 | done |
| T3 | REGRAPH 端点（当前发布版本 ACCEPTED 候选，复用 5a 入图） | done |
| T4 | 端到端验收（Office 锚点 + REGRAPH 幂等恢复） | done |
| T5 | 文档收口 | done |
| T6 | 清理 5a 遗留 Clause 死代码（保 GRF-001） | done |

## 3. 关键实现

- **格式分档**：OFFICE/TEXT/MD/HTML 服务端渲染 HTML ⇒ `blk-{block_no:04d}` + 滚动高亮；PDF/图片 302 原件，只给页号。
- **锚点端点**：`GET /documents/{key}/preview/anchor`，ACL 同 `/source`；未知 blockIds 忽略；PDF/图片返回空数组。
- **预览版本化**：`/preview?versionId=&html=1`；`html=1` 跳过 Office→PDF 转换，保证 HTML 内有锚点。
- **REGRAPH**：`POST /documents/{catalogId}/graph/rebuild`（admin），只取当前发布版本 ACCEPTED；复用 `buildFactGraphPayload` / `publishFactToGraph`。

## 4. 数据模型（无迁移）

不新增表/列/CHECK；`alembic heads` 不变；`alembic check` 零新增 diff。

## 5. 验证

真实 PG + 真实 Neo4j：2 条 ACCEPTED ⇒ 2 Fact + 2 证据边；重复调用计数不变；非 admin 403；无发布版本 404；Office HTML 含 `blk-*` 且锚点端点同 id。

## 6. 风险与回滚

- PDF 不提供区域高亮（设计明确不做）；Office 预览若被强制走 PDF 转换则无锚点 ⇒ 用 `html=1` 规避。
- 回滚：删除两个端点 / 前端分流即可，无迁移、无数据回滚。

## 7. 关联

- 批 5a `Harness/changes/2026-12-05-batch5a-multi-evidence-facts/summary.md`（入图函数）
- 批 3b 发布链（`published_version_id`）
```

`Harness/wiki/document-pipeline.md` 在「预览 / 原文」相关节后追加：

```markdown
### 页内高亮 + REGRAPH（批 5d）

- **可高亮**：OFFICE（docx/xlsx/xls/pptx）与 TEXT/MD/HTML 由服务端渲染 HTML；渲染器给每个解析块输出 `id="blk-{block_no:04d}"`。前端引用点击先查 `GET /documents/{key}/preview/anchor?versionId=&blockIds=`，再打开同源 `/preview?documentKey=…&versionId=…#blk-…` 并滚动高亮。
- **PDF / 图片**：服务端无 PDF 渲染器 ⇒ 只打开原件 + 页号提示；`/preview` 对这两种格式 302 到 `/source`，且保留 `versionId`。
- **REGRAPH**：`POST /documents/{catalogId}/graph/rebuild`（admin）从**当前发布版本**的 **ACCEPTED** 条款候选重放 Contract 锚点 + Fact + EVIDENCED_BY 证据边。复用批 5a `publishFactToGraph`，幂等（MERGE），无迁移。只重建该文档证据，不动本体图与业务实体图。
```

- [ ] **Step 4: 跑测试确认通过**

```bash
cd backend
.venv/bin/python -m pytest app/tests/unit/test_batch5d_doc_contract.py -q -p no:randomly
```
Expected: 2 passed（summary 与 wiki 均含 `blk-` / `REGRAPH` / `PDF` / `幂等` / `无迁移` / `ACCEPTED`）。

- [ ] **Step 5: 提交**

```bash
git add Harness/wiki/document-pipeline.md \
  Harness/changes/2026-12-06-batch5d-highlight-regraph/summary.md \
  backend/app/tests/unit/test_batch5d_doc_contract.py
git commit -m "docs(documents): 批 5d T5 — 页内高亮/REGRAPH 收口（wiki + 变更 summary + 文档门禁）"
```

---

### Task 6: 清理批 5a 遗留 Clause 死代码（保 GRF-001）

**Files:**
- Modify: `backend/app/infrastructure/neo4j_client.py:756-806`（删 `_CLAUSE_LABEL` / `_MAX_CLAUSE_LIST_LIMIT` / `listClauseNodes` / `deleteClauseNodesByDocumentId`）
- Modify: `backend/app/services/graph_relation_service.py:316-324`（删 `deleteClauseNodes`）
- Modify: `backend/app/domain/graph_allowlist.py:52-53`（删 `HAS_CLAUSE` 白名单项与注释；**保留 `Clause` label**）
- Modify: `backend/app/services/document_service.py:140-146`（注释同步：遗留原语已删）
- Test: `backend/app/tests/unit/test_graph_fact_primitives.py`（补断言，锁 GRF-001）

**Interfaces:**
- 删除：`neo4j_client.listClauseNodes(limit)` / `neo4j_client.deleteClauseNodesByDocumentId(documentId)` / `GraphRelationService.deleteClauseNodes(documentId)`
- 保留：`graph_allowlist.BUSINESS_ENTITY_LABELS` 中的 `Clause`（GRF-001 用它校验 `graphLabel`）；`Contract` / `Fact` / `EVIDENCED_BY` 全部不动。
- 不变：删文档走 `GraphRelationService.deleteEvidenceByDocument` → `deleteContractNodes` 的既有顺序（`document_service._deleteGraphContracts`）。

- [ ] **Step 1: 写失败测试**

```python
# backend/app/tests/unit/test_graph_fact_primitives.py（文件末尾追加）
def test_legacy_clause_relation_removed_but_clause_label_kept_for_grf001() -> None:
    """批 5d T6：HAS_CLAUSE 关系可删；Clause label 必须留（GRF-001 校验口径）。"""
    from app.domain import graph_allowlist
    from app.services.semantic_release_design_checks import (
        RESULT_PASS,
        _graphCheck,
    )

    assert "HAS_CLAUSE" not in graph_allowlist.BUSINESS_RELATION_TYPES
    assert "Clause" in graph_allowlist.BUSINESS_ENTITY_LABELS

    check = _graphCheck(
        {
            "classes": [],
            "businessObjects": [
                {"code": "ContractClause", "graphLabel": "Clause"},
            ],
        }
    )
    assert check.code == "GRF-001"
    assert check.result == RESULT_PASS, check.detail


def test_legacy_clause_primitives_are_gone() -> None:
    from app.infrastructure import neo4j_client as neo4j
    from app.services.graph_relation_service import GraphRelationService

    assert not hasattr(neo4j, "listClauseNodes")
    assert not hasattr(neo4j, "deleteClauseNodesByDocumentId")
    assert not hasattr(GraphRelationService, "deleteClauseNodes")
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend
grep -rn "HAS_CLAUSE\|listClauseNodes\|deleteClauseNodesByDocumentId\|deleteClauseNodes" app --include='*.py'
.venv/bin/python -m pytest app/tests/unit/test_graph_fact_primitives.py -q -p no:randomly
```
Expected: **FAIL** —— `HAS_CLAUSE` 仍在 `BUSINESS_RELATION_TYPES`；三个原语仍可 `hasattr` 命中。
（`grep` 输出同时作为删除前审计：除定义/注释外不得有生产调用方；若发现真实调用，停止删除并先迁移调用方。）

- [ ] **Step 3: 最小实现**

**3.1 `neo4j_client.py`：整段删除 `:756-806`（从 `#: 批 4a 合同条款证据节点 label...` 到 `deleteClauseNodesByDocumentId` 函数末尾），保留紧随其后的 `getBusinessEntityNode`。**

**3.2 `graph_relation_service.py`：删除 `deleteClauseNodes` 方法（`:316-324`），保留 `deleteContractNodes` / `deleteEvidenceByDocument`。**

**3.3 `graph_allowlist.py`：删除以下两行及注释（`:52-53`）：**

```python
        # 批 4a 合同条款试点：Contract—[HAS_CLAUSE]->Clause（证据锚点边）
        "HAS_CLAUSE",
```

**3.4 `document_service.py` 注释同步（`:143` 附近），把：**

```python
    Contract 节点的 key / 证据边的 documentId == 文档业务编号 ⇒ 精确删除，
    不误删他人文档。文档私有 Clause 节点批 5a 起不再产生（原
    ``deleteClauseNodes`` 调用已移除）。历史 Clause 节点**不会被自动重建
```

**改为：**

```python
    Contract 节点的 key / 证据边的 documentId == 文档业务编号 ⇒ 精确删除，
    不误删他人文档。文档私有 Clause 节点批 5a 起不再产生；批 5d 已删除遗留的
    ``deleteClauseNodes`` / ``listClauseNodes`` 原语。历史 Clause 节点**不会被自动重建
```

- [ ] **Step 4: 跑测试确认通过**

```bash
cd backend
grep -rn "HAS_CLAUSE\|listClauseNodes\|deleteClauseNodesByDocumentId\|deleteClauseNodes" app --include='*.py'
.venv/bin/python -m pytest \
  app/tests/unit/test_graph_fact_primitives.py \
  app/tests/unit/test_agent_tool_layer_contract.py \
  app/tests/unit/test_knowledge_graph_neighbors.py \
  app/tests/integration/test_graph_relations_integration.py -q -p no:randomly
```
Expected: `rg` 在 `app/` 下**零命中**（文档/计划里的历史说明不算）；测试全绿 —— `HAS_CLAUSE` 消失、`Clause` 仍在实体白名单、GRF-001 对 `graphLabel="Clause"` 仍 PASS、既有图邻居/关系白名单用例不回归。

- [ ] **Step 5: 提交**

```bash
git add \
  backend/app/infrastructure/neo4j_client.py \
  backend/app/services/graph_relation_service.py \
  backend/app/domain/graph_allowlist.py \
  backend/app/services/document_service.py \
  backend/app/tests/unit/test_graph_fact_primitives.py
git commit -m "refactor(graph): 批 5d T6 — 删除批 5a 遗留 Clause 原语与 HAS_CLAUSE 白名单（保留 Clause label 以不破 GRF-001）"
```

---

## 验证清单

- [ ] 渲染器：docx / xlsx / xls / pptx 的 HTML 含 `id="blk-*"`，且 id 顺序与 `_parseDocx` / `_parseXlsx` / `_parseXls` / `_parsePptx` 的块顺序**逐一对齐**（T1 单元测试）。
- [ ] 锚点端点：Office 返回 `{blockId, anchorId, page, sectionName, paragraphNo, textExcerpt}`；未知 `blockIds` 返回 `[]`；PDF/IMAGE 返回 `[]`；L3 无权限 403；跨文档 `versionId` 404；`blockIds` 超 50 个 400。
- [ ] 预览版本化：`/preview?versionId=` 返回**该版本** HTML；`/preview?html=1` 跳过 Office→PDF；PDF 302 目标保留 `versionId`。
- [ ] 前端分流：Office 有锚点 ⇒ `/preview?...&versionId=...#blk-…`；Office 无锚点 ⇒ `/preview?...`（无 hash）；PDF/图片 ⇒ 仍 `fetchDocumentSource` 原件；无 blob URL + hash 的写法。
- [ ] 前端预览页：`srcdoc` iframe（`sandbox="allow-same-origin"`，无 allow-scripts）只加载服务端 HTML；锚点存在 ⇒ 滚动 + `.doc-anchor-highlight`；锚点缺失 ⇒ 整篇可看、不抛错。
- [ ] REGRAPH：只取 `catalog.published_version_id` 当前发布版本 + `ACCEPTED`；REJECTED / NEEDS_EVIDENCE / 旧版本候选不入图；2 条 ACCEPTED ⇒ 2 Fact + 2 证据边。
- [ ] REGRAPH 幂等：重复调用返回同样 `rebuiltFacts/rebuiltEdges/skipped`，图内 `evidenceCount` 不增。
- [ ] REGRAPH 守卫：非 admin 403；无发布版本 404；无 ACCEPTED 返回 0；Neo4j 不可达 503 且图零写入。
- [ ] 无迁移：`alembic heads` 与实施前一致；`alembic check` 零新增 diff。
- [ ] 死代码清理：`HAS_CLAUSE` / `listClauseNodes` / `deleteClauseNodesByDocumentId` / `deleteClauseNodes` 在 `backend/app` 零命中；`Clause` label 仍在白名单；GRF-001 仍 PASS。
- [ ] 质量门：改动文件 `ruff check` 净新增 0；新增文件 ≤ 800 行、函数 < 50 行；前端 `tsc --noEmit` 与目标 vitest 全绿。
- [ ] 真实栈冒烟：上传 Office 合同 → 确认 2 条条款 → 打开引用见高亮 → 手工删该文档图证据 → REGRAPH → 事实/证据恢复、检索仍命中。

## 关键陷阱（写给实现者）

1. **PDF 302 丢 query**：`previewDocument` 对 PDF/IMAGE 的 302 必须把 `versionId` 拼到 `/source` 目标上；前端**不要**给 PDF 走 `/preview`，直接用 `fetchDocumentSource(..., versionId)`。历史版本 PDF 尤其容易静默回落当前版。
2. **blob URL 不能带 hash**：引用高亮不得用 `URL.createObjectURL` + `#blk-`；必须走同源前端 `/preview?documentKey=…&versionId=…#blk-…`。PDF/图片的 blob 只用于打开原件，不参与高亮。
3. **锚点 id 必须在渲染 HTML 内**：不能只在端点返回 `blk-*` 而渲染器没有对应 id。docx 必须按 `document.element.body` 遍历（`document.paragraphs` 不含表格且顺序不对）；xlsx/xls 必须按「整表块 → 非空数据行」；pptx 必须按「标题 → 合并正文 → 表格 → 备注」；TEXT/MD 必须复用 `document_parser._splitParagraphs`（与 `_parsePlainText` 同源）。HTML 文档不经过 `_parsePlainText`（`parse_document` 不支持 `text/html`）⇒ 无 `document_block`，锚点端点自然返回 `[]`，前端降级整篇预览。
4. **Office→PDF 转换会吞掉锚点**：`documents.py:321-338` 在装了 LibreOffice 时把 OFFICE 渲染成 PDF。高亮页必须带 `html=1` 强制服务端 HTML；否则 HTML 里永远没有 `blk-*`。
5. **REGRAPH 只取当前发布版本 + ACCEPTED**：`published_version_id` 指向的版本才是「当前」；换版中的 PENDING 不算。候选查询必须同时带 `catalog_id / version_id / status='ACCEPTED'`，不能只按 catalog 查（会把历史版本候选重放进图）。
6. **REGRAPH 必须复用批 5a 入图函数**：只能调 `buildFactGraphPayload` + `publishFactToGraph`；直接写 Cypher 会丢掉 `factKey` 规则、证据边 `(documentId, versionId)` 幂等语义与补偿逻辑。
7. **幂等计数口径**：`rebuiltFacts = rebuiltEdges = 成功写入的不同 factKey 数`；重复调用返回同样数字，不是「本次新增」也不是累加。`skipped` 只计单条失败，不把「已存在」算失败。
8. **admin 与 ACL 不是同一件事**：`requireAdmin` 只判角色；仍需 `_resolveDocument` 过密级闸。非 admin 403 必须在任何读库/写图之前返回。
9. **删死代码前查 GRF-001**：`semantic_release_design_checks._graphCheck` 只 import `BUSINESS_ENTITY_LABELS`，所以删 `HAS_CLAUSE`（关系类型）不影响它；但**不要**顺手删 `Clause` label —— 会让 `graphLabel="Clause"` 的发布直接报 GRF-001。删除前先 `grep` 生产调用方，删除后补 `Clause` 仍 PASS 的断言。
10. **测试隔离**：后端 integration 跑前 `pgrep -fl pytest`（僵尸 pytest 会 TRUNCATE 同一测试库制造幻影失败）；Neo4j 用例必须 `TEST_NEO4J_URI` 指向独立测试实例，未配置就 skip，绝不落到 `bolt://localhost:7687` 生产图。

