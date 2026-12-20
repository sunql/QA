"""三格式（DOCX / XLSX / PPTX）全管线 DB 断言（批 2b-ii Task 4）。

链路：``upload-async``（真实 PG + 进程内假 MinIO）→ Worker ``runOnce``
（真实适配器解析 → ``expandTableRows`` → ``_persistParseRun``）→ 真实 PG 断言块行。

只打桩「外部世界」：读源字节、embedding、Milvus。解析/路由/落库全真——本用例
要守的正是「适配器块形状经 Worker 统一展开后能完整落进批 2a 的列」：

- DOCX/PPTX 的 table 块由 Worker **展开**成 table_row（``section_path``/页号继承）；
- XLSX 适配器已带 ``cellRange`` 自行行级化（``rowsExpanded=True``）⇒ Worker **不得**
  二次展开（同一行落两份向量）；
- 三种非 PDF 格式的 locator **不含** ``pdfRegion``，run.engine 恒 NULL。
"""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.infrastructure import database as dbModule
from app.tests.unit.test_office_adapters import (  # 复用适配器单测的同一套内存夹具
    DOCX_MIME,
    PPTX_MIME,
    XLSX_MIME,
    _makeDocx,
    _makePptx,
    _makeXlsx,
)
from app.workers.document_worker import runOnce

_PATH = "/api/v1/documents/upload-async"
_BUCKET = "qa-knowledge-sources"


class _FakeMinio:
    """最小 MinIO 替身：只实现 upload-async 归档所需的桶/对象操作。"""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}

    def bucket_exists(self, bucket: str) -> bool:
        return True

    def make_bucket(self, bucket: str) -> None:
        return None

    def stat_object(self, bucket: str, objectName: str) -> Any:
        if (bucket, objectName) not in self.objects:
            raise RuntimeError("NoSuchKey: not found")
        return SimpleNamespace(size=len(self.objects[(bucket, objectName)]))

    def put_object(self, bucket, objectName, data, length=None, content_type=None) -> None:
        content = data.read() if hasattr(data, "read") else bytes(data)
        self.objects[(bucket, objectName)] = content

    def remove_object(self, bucket: str, objectName: str) -> None:
        self.objects.pop((bucket, objectName), None)


@pytest.fixture(autouse=True)
def fakeMinio(monkeypatch: pytest.MonkeyPatch) -> Iterator[_FakeMinio]:
    fake = _FakeMinio()
    monkeypatch.setattr("app.infrastructure.object_storage._getClient", lambda: fake)
    yield fake


@pytest.fixture
def asyncEnabled(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    from app.config import getSettings

    monkeypatch.setenv("DOCUMENT_ASYNC_ENABLED", "true")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


def _stubExternalWorld(monkeypatch: pytest.MonkeyPatch, content: bytes) -> None:
    """打桩读源 / embedding / Milvus；解析链路保持真实。"""

    import app.infrastructure.milvus_client as milvusModule
    import app.services.rag_service as ragModule

    async def fakeReadSource(storageUrl: str | None) -> bytes:
        return content

    class _FixedEmbedding:
        async def generateEmbedding(self, text: str, **_kw)-> list[float]:
            return [0.1, 0.2]

    monkeypatch.setattr("app.services.document_source_service.readSourceBytes", fakeReadSource)
    monkeypatch.setattr(ragModule, "_getEmbeddingService", lambda: _FixedEmbedding())
    monkeypatch.setattr(milvusModule, "queryDocumentChunks", lambda documentId: [])
    monkeypatch.setattr(milvusModule, "deleteDocumentChunks", lambda documentId: None)
    monkeypatch.setattr(milvusModule, "insertDocumentChunks", lambda records: None)
    # 批 3a：v2 影子写也是外部世界（打桩防真实 Milvus 连接；断言不在此改）
    monkeypatch.setattr(
        milvusModule, "insertDocumentChunksV2", lambda records: len(records)
    )


async def _upload(
    client: AsyncClient,
    *,
    key: str,
    content: bytes,
    mime: str,
    filename: str,
    parseProfile: str | None = None,
) -> dict:
    data: dict[str, str] = {"documentType": "contract", "processingMode": "INDEX"}
    if parseProfile is not None:
        data["parseProfile"] = parseProfile
    resp = await client.post(
        _PATH,
        files={"file": (filename, content, mime)},
        data=data,
        headers={"Idempotency-Key": key},
    )
    assert resp.status_code == 202, resp.text
    return resp.json()


async def _runPipelineAndLoadBlocks(
    factory: async_sessionmaker[AsyncSession], catalogId: int
) -> tuple[Any, list[Any]]:
    """Worker 消费上传登记的任务，返回 ``(parse_run, blocks)``。"""

    from app.domain.document_pipeline_models import (
        DocumentBlock,
        DocumentParseRun,
        DocumentVersion,
    )

    assert await runOnce(factory, workerId="worker-office") == "succeeded"

    async with factory() as session:
        version = (
            (await session.execute(select(DocumentVersion).where(DocumentVersion.catalog_id == catalogId)))
            .scalars()
            .one()
        )
        run = (
            (
                await session.execute(
                    select(DocumentParseRun)
                    .where(DocumentParseRun.version_id == version.id)
                    .order_by(DocumentParseRun.run_no.desc())
                    .limit(1)
                )
            )
            .scalars()
            .one()
        )
        blocks = list(
            (
                await session.execute(
                    select(DocumentBlock)
                    .where(DocumentBlock.parse_run_id == run.id)
                    .order_by(DocumentBlock.block_no.asc())
                )
            )
            .scalars()
            .all()
        )
    return run, blocks


async def test_office_docx_full_pipeline_persists_table_rows(
    client: AsyncClient,
    asyncEnabled: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """DOCX 表格经 Worker ``expandTableRows`` 展开 ⇒ table + 2 个 table_row 落库。

    带 ``parseProfile=WORK_INSTRUCTION`` 上传：本批 Worker **忽略**该值，
    解析结果与 AUTO 完全一致（2b-iii 才消费）。
    """

    content = _makeDocx(
        paras=[("Heading 1", "付款条款"), (None, "按以下表格执行。")],
        tables=[[["批次", "金额"], ["1", "100万"], ["2", "200万"]]],
    )
    _stubExternalWorld(monkeypatch, content)
    factory = dbModule.getSessionFactory()
    receipt = await _upload(
        client,
        key="office-docx",
        content=content,
        mime=DOCX_MIME,
        filename="付款条款.docx",
        parseProfile="WORK_INSTRUCTION",
    )

    run, blocks = await _runPipelineAndLoadBlocks(factory, receipt["id"])

    assert [block.block_type for block in blocks] == [
        "text",
        "text",
        "table",
        "table_row",
        "table_row",
    ]
    assert run.block_count == 5
    assert run.page_count is None, "非 PDF ⇒ 无页号，page_count 保持 NULL"
    assert run.engine is None, "非 PDF ⇒ 无引擎路由，engine 恒 NULL"

    table = blocks[2]
    assert table.table_data["header"] == ["批次", "金额"]
    assert table.table_data["rows"] == [["1", "100万"], ["2", "200万"]]
    assert table.text.startswith("| 批次 | 金额 |")
    assert table.locator["page"] is None
    assert table.locator["sectionName"] == "付款条款"
    assert "pdfRegion" not in table.locator, "非 PDF 不得伪造版面区域"
    assert table.section_path == ["付款条款"]

    rowBlocks = blocks[3:]
    assert all(row.block_type == "table_row" for row in rowBlocks)
    assert all(row.table_data is None for row in rowBlocks), "行块不重复携带表结构"
    assert all(row.section_path == ["付款条款"] for row in rowBlocks), (
        "行块必须继承标题面包屑（批 2b-ii Task 3 修复点）"
    )
    assert rowBlocks[0].locator["page"] is None
    assert "批次: 1 | 金额: 100万" in rowBlocks[0].text
    assert "批次: 2 | 金额: 200万" in rowBlocks[1].text

    assert [block.block_no for block in blocks] == [1, 2, 3, 4, 5]
    assert blocks[0].block_id == "b_1_0001"


async def test_office_xlsx_full_pipeline_persists_cell_locators(
    client: AsyncClient,
    asyncEnabled: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """XLSX 行级块（适配器自带 ``cellRange``）⇒ locator 并入 JSONB、不二次展开。"""

    content = _makeXlsx({"报价": [["品名", "单价"], ["螺栓", "0.5"], ["垫片", "0.2"]]})
    _stubExternalWorld(monkeypatch, content)
    factory = dbModule.getSessionFactory()
    receipt = await _upload(
        client,
        key="office-xlsx",
        content=content,
        mime=XLSX_MIME,
        filename="报价.xlsx",
    )

    run, blocks = await _runPipelineAndLoadBlocks(factory, receipt["id"])

    assert [block.block_type for block in blocks] == [
        "table",
        "table_row",
        "table_row",
    ], "适配器已行级化 ⇒ Worker 不得按 table_data.rows 二次展开"
    assert run.block_count == 3
    assert run.page_count is None
    assert run.engine is None

    table = blocks[0]
    assert table.table_data["rowsExpanded"] is True
    assert table.locator["sheet"] == "报价"
    assert table.locator["cellRange"] == "A1:B3"
    assert table.locator["visible"] is True
    assert "pdfRegion" not in table.locator

    rowBlocks = blocks[1:]
    assert [row.locator["cellRange"] for row in rowBlocks] == [
        "A2:B2",
        "A3:B3",
    ]
    assert all(row.locator["sheet"] == "报价" for row in rowBlocks)


async def test_office_pptx_full_pipeline_persists_slide_pages_and_table_rows(
    client: AsyncClient,
    asyncEnabled: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PPTX 页级块 + 真实幻灯片页号 + 页内表格展开 ⇒ 全量落库。"""

    content = _makePptx(
        [
            {
                "title": "培训一",
                "texts": ["纪律"],
                "table": [["项目", "数值"], ["A", "1"]],
            },
            {"title": "培训二", "texts": ["结束"]},
        ]
    )
    _stubExternalWorld(monkeypatch, content)
    factory = dbModule.getSessionFactory()
    receipt = await _upload(
        client,
        key="office-pptx",
        content=content,
        mime=PPTX_MIME,
        filename="培训册.pptx",
    )

    run, blocks = await _runPipelineAndLoadBlocks(factory, receipt["id"])

    assert [block.block_type for block in blocks] == [
        "text",
        "text",
        "table",
        "table_row",
        "text",
        "text",
    ]
    assert [block.locator["page"] for block in blocks] == [1, 1, 1, 1, 2, 2], (
        "page 必须是真实幻灯片序号（非块序号）"
    )
    assert run.block_count == 6
    assert run.page_count == 2
    assert run.engine is None

    table = blocks[2]
    assert table.table_data["header"] == ["项目", "数值"]
    assert table.table_data["rows"] == [["A", "1"]]
    assert "pdfRegion" not in table.locator
    assert table.section_path == ["培训一"]

    rowBlock = blocks[3]
    assert rowBlock.block_type == "table_row"
    assert rowBlock.locator["page"] == 1, "行块继承表格所在幻灯片页号"
    assert rowBlock.section_path == ["培训一"], "行块继承页标题面包屑"
    assert "项目: A | 数值: 1" in rowBlock.text


async def test_office_xlsx_hidden_sheet_blocks_retained_but_not_indexed(
    client: AsyncClient,
    asyncEnabled: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """C02：隐藏页块落库保留（visible=false + 排除标记），但不进发布分片。"""
    import io

    from openpyxl import Workbook

    wb = Workbook()
    visible = wb.active
    visible.title = "公开"
    visible.append(["品名", "单价"])
    visible.append(["螺栓", "0.5"])
    hidden = wb.create_sheet("隐藏")
    hidden.append(["内部", "机密成本"])
    hidden.append(["only-hidden-token", "42"])
    hidden.sheet_state = "hidden"
    buf = io.BytesIO()
    wb.save(buf)
    content = buf.getvalue()

    inserted: list[dict] = []
    _stubExternalWorld(monkeypatch, content)
    import app.infrastructure.milvus_client as milvusModule

    monkeypatch.setattr(
        milvusModule,
        "insertDocumentChunks",
        lambda records: inserted.extend(records),
    )
    factory = dbModule.getSessionFactory()
    receipt = await _upload(
        client,
        key="office-xlsx-hidden",
        content=content,
        mime=XLSX_MIME,
        filename="hidden.xlsx",
    )
    run, blocks = await _runPipelineAndLoadBlocks(factory, receipt["id"])

    hiddenRows = [row for row in blocks if row.locator.get("sheet") == "隐藏"]
    assert hiddenRows, "隐藏页块保留供审计/复核"
    assert all(row.locator["visible"] is False for row in hiddenRows)
    assert all(row.is_boilerplate is True for row in hiddenRows)
    visibleRows = [row for row in blocks if row.locator.get("sheet") == "公开"]
    assert visibleRows and all(row.is_boilerplate is False for row in visibleRows)

    serialized = " ".join(str(record) for record in inserted)
    assert "螺栓" in serialized
    assert "only-hidden-token" not in serialized
    assert run.block_count == len(blocks)
