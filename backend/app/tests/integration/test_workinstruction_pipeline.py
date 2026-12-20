"""Worker 自动模板关联接线（批 2b-iii-b Task 4）：真实 PG + 完整 API 链路。

链路：``upload-async``（``parseProfile=WORK_INSTRUCTION`` 的 XLSX）→ Worker
``runOnce`` → 真实适配器落 ``table``/``table_row`` 块 + 绘图证据
→ ``runWorkbookAssociation`` 读 ``intent.response_ref.parseProfile``
→ 模板识别 → ``associateLayout`` → ``process_step`` / ``inspection_item`` /
``graphic_relation(CANDIDATE)`` / ``workbook_issue`` 落行。

**不变量（本测试存在的理由）**：

1. WORK_INSTRUCTION ⇒ 关联结果落表；AUTO ⇒ 不跑关联（绘图证据照旧落）；
2. parseProfile 取值链：Worker 凭 jobId 找回 intent，读 ``response_ref``；
3. 两个 NOT NULL 交接：
   - 工序级（``step_index=None``）关系仍能解析出 ``graphic_relation.step_block_id``
     （表头 ``table`` 块 = 工序级载体）；
   - section 段检验项（``parent_step_index=None``）挂到 **工序级**
     ``process_step`` 行（``step_block_id`` 可为 NULL），不是硬塞给某个工步；
4. OCR 接线：媒体 → sidecar ``/ocr-image`` → ``[OCR]`` 前缀进
   ``graphic_evidence.extracted_text``；失败 ⇒ warning 非 fatal；
5. 幂等：同 parse_run 重跑清 CANDIDATE / OPEN，**CONFIRMED 关系与 RESOLVED
   问题原样保留**（人工判断优先于机器重跑）。

只打桩「外部世界」：读源字节 / embedding / Milvus；解析、绘图提取、落库全真。
"""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.document_pipeline_models import (
    GRAPHIC_RELATION_CANDIDATE,
    GRAPHIC_RELATION_CONFIRMED,
    WORKBOOK_REVIEW_OPEN,
    WORKBOOK_REVIEW_RESOLVED,
    DocumentParseRun,
    DocumentVersion,
    GraphicEvidence,
    GraphicRelation,
    InspectionItem,
    ProcessStep,
    WorkbookIssue,
    WorkbookTemplate,
)
from app.infrastructure import database as dbModule
from app.services.parse_engine_client import EngineUnavailableError
from app.services.workbook_persistence import runWorkbookAssociation
from app.tests.unit.test_drawing_extractor import (
    _PNG_BYTES,
    _drawing,
    _drawingRels,
    _injectDrawing,
    _picture,
    _twoCellAnchor,
)
from app.workers.document_worker import runOnce

_PATH = "/api/v1/documents/upload-async"
_BUCKET = "qa-knowledge-sources"
_XLSX_MIME = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)
_DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

#: 三版式种子与迁移 0185 逐字一致（TRUNCATE 清库后测试自行补种）。
_TEMPLATE_SEEDS = (
    ("stamping", "冲压", ["作业顺序", "图片说明", "控制重点"]),
    ("injection", "注塑", ["操作步骤", "制品常见缺陷"]),
    (
        "assembly_packaging",
        "装配包装",
        ["工步内容", "工序特性规范", "控制方法", "反应计划"],
    ),
)


class _FakeMinio:
    """最小 MinIO 替身：记录 put 调用（上传归档 + 媒体写）。"""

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

    def put_object(
        self, bucket, objectName, data, length=None, content_type=None
    ) -> None:
        content = data.read() if hasattr(data, "read") else bytes(data)
        self.objects[(bucket, objectName)] = content

    def remove_object(self, bucket: str, objectName: str) -> None:
        self.objects.pop((bucket, objectName), None)


@pytest.fixture(autouse=True)
def fakeMinio(monkeypatch: pytest.MonkeyPatch) -> Iterator[_FakeMinio]:
    fake = _FakeMinio()
    monkeypatch.setattr(
        "app.infrastructure.object_storage._getClient", lambda: fake
    )
    yield fake


@pytest.fixture
def asyncEnabled(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    from app.config import getSettings

    monkeypatch.setenv("DOCUMENT_ASYNC_ENABLED", "true")
    # 默认关闭 sidecar（OCR 接线用例自行开）；解析/落库全真。
    monkeypatch.setenv("PARSE_ENGINE_URL", "")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


def _stubExternalWorld(monkeypatch: pytest.MonkeyPatch, content: bytes) -> None:
    """打桩读源 / embedding / Milvus；解析与绘图提取保持真实。"""

    import app.infrastructure.milvus_client as milvusModule
    import app.services.rag_service as ragModule

    async def fakeReadSource(storageUrl: str | None) -> bytes:
        return content

    class _FixedEmbedding:
        async def generateEmbedding(self, text: str, **_kw)-> list[float]:
            return [0.1, 0.2]

    monkeypatch.setattr(
        "app.services.document_source_service.readSourceBytes", fakeReadSource
    )
    monkeypatch.setattr(
        ragModule, "_getEmbeddingService", lambda: _FixedEmbedding()
    )
    monkeypatch.setattr(
        milvusModule, "queryDocumentChunks", lambda documentId: []
    )
    monkeypatch.setattr(
        milvusModule, "deleteDocumentChunks", lambda documentId: None
    )
    monkeypatch.setattr(
        milvusModule, "insertDocumentChunks", lambda records: None
    )
    # 批 3a：v2 影子写也是外部世界（打桩防真实 Milvus 连接；断言不在此改）
    monkeypatch.setattr(
        milvusModule, "insertDocumentChunksV2", lambda records: len(records)
    )


def _stampingWorkbook() -> bytes:
    """冲压版式合成工作簿：2 工步 + section 段 2 检验项 + 工序级图区 + 图号缺失。

    表头命中 ``作业顺序/图片说明/控制重点``；``实物对比照片``（D1:E1 合并）
    构成工序级图区；工步 1 文本带 ``图9`` 但无对应绘图 ⇒ IMAGE_MISMATCH。
    """

    from openpyxl import Workbook

    rows: list[list[object]] = [
        [
            "作业顺序", "图片说明", "控制重点", "实物对比照片", None,
            "检验项目", "评价/测量方法", "样本容量", "检验频率",
        ],
        ["1、取料见图9", "图1：取料", "确认无误", None, None, None, None, None, None],
        [None, None, None, None, None, None, None, None, None],
        ["2、冲压", "图2：冲压", "压力合格", None, None, None, None, None, None],
        [None, None, None, None, None, None, None, None, None],
        [None, None, None, None, None, "检验项目", "评价/测量方法", "样本容量", "检验频率"],
        [None, None, None, None, None, "外观无缺陷", "目测", "5件", "每批"],
        [None, None, None, None, None, "厚度", "卡尺", "3件", "首检"],
    ]
    wb = Workbook()
    ws = wb.active
    ws.title = "OP10"
    for row in rows:
        ws.append(row)
    ws.merge_cells("A2:A3")
    ws.merge_cells("D1:E1")
    buffer = _bufferFor(wb)
    return _injectDrawing(
        buffer,
        drawingXml=_drawing(
            # D2:E3（0-based row 1 / col 3）——落在实物对比照片合并列内。
            _twoCellAnchor(_picture(1), frm=(3, 0, 1, 0), to=(4, 0, 2, 0))
        ),
        relsXml=_drawingRels(("rId1", "image1.png")),
        media={"image1.png": _PNG_BYTES},
    )


def _bufferFor(wb: object) -> bytes:
    import io

    buffer = io.BytesIO()
    wb.save(buffer)  # type: ignore[attr-defined]
    return buffer.getvalue()


async def _seedTemplates(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    """补种三版式（TRUNCATE 清库会删掉迁移种子）。"""

    async with factory() as session:
        for key, name, phrases in _TEMPLATE_SEEDS:
            session.add(
                WorkbookTemplate(
                    template_key=key,
                    template_name=name,
                    locate_phrases=phrases,
                    column_map={"version": 1},
                    step_band_rule={"version": 1},
                    figure_pattern=None,
                    enabled=True,
                )
            )
        await session.commit()


async def _upload(
    client: AsyncClient,
    *,
    key: str,
    content: bytes,
    mime: str,
    filename: str,
    parseProfile: str | None = "WORK_INSTRUCTION",
) -> dict:
    data: dict[str, str] = {
        "documentType": "SOP",
        "processingMode": "INDEX",
    }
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


async def _latestRun(
    factory: async_sessionmaker[AsyncSession], catalogId: int
) -> tuple[DocumentVersion, DocumentParseRun]:
    async with factory() as session:
        version = (
            (
                await session.execute(
                    select(DocumentVersion).where(
                        DocumentVersion.catalog_id == catalogId
                    )
                )
            )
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
    return version, run


async def _rows(
    factory: async_sessionmaker[AsyncSession],
    model: type,
    runId: int,
) -> list[Any]:
    column = (
        model.parse_run_id  # type: ignore[attr-defined]
        if hasattr(model, "parse_run_id")
        else None
    )
    async with factory() as session:
        result = await session.execute(
            select(model)
            .where(column == runId)
            .order_by(model.id)  # type: ignore[attr-defined]
        )
        return list(result.scalars().all())


async def _driveWorker(
    factory: async_sessionmaker[AsyncSession], catalogId: int
) -> tuple[DocumentVersion, DocumentParseRun]:
    assert await runOnce(factory, workerId="worker-workinstruction") == "succeeded"
    return await _latestRun(factory, catalogId)


# ---------------------------------------------------------------------------
# 自动关联落表
# ---------------------------------------------------------------------------


async def test_work_instruction_xlsx_persists_association_rows(
    client: AsyncClient,
    asyncEnabled: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """WORK_INSTRUCTION XLSX ⇒ 四类关联行落库（DB 级断言）。

    覆盖 parseProfile 取值链：Worker 凭 jobId 找回 intent
    ``response_ref["parseProfile"]`` 并据此跑关联。
    """

    content = _stampingWorkbook()
    _stubExternalWorld(monkeypatch, content)
    factory = dbModule.getSessionFactory()
    await _seedTemplates(factory)

    receipt = await _upload(
        client,
        key="wi-assoc",
        content=content,
        mime=_XLSX_MIME,
        filename="冲压作业指导书.xlsx",
        parseProfile="WORK_INSTRUCTION",
    )
    version, run = await _driveWorker(factory, receipt["id"])

    steps = await _rows(factory, ProcessStep, run.id)
    inspections = await _rows(factory, InspectionItem, run.id)
    relations = await _rows(factory, GraphicRelation, run.id)
    issues = await _rows(factory, WorkbookIssue, run.id)

    # --- process_step：2 个工步 + 1 个工序级载体（section 检验项父行） ---
    stepRows = [row for row in steps if row.step_block_id is not None]
    carrierRows = [row for row in steps if row.step_block_id is None]
    assert len(stepRows) == 2, [row.step_text for row in stepRows]
    assert len(carrierRows) == 1, "section 段检验项必须有工序级 process_step 载体"
    assert "取料" in stepRows[0].step_text
    assert "冲压" in stepRows[1].step_text

    # --- inspection_item：section 段两条，父 = 工序级载体（不是工步） ---
    assert len(inspections) == 2
    assert {row.item_name for row in inspections} == {"外观无缺陷", "厚度"}
    carrierId = carrierRows[0].id
    stepIds = {row.id for row in stepRows}
    assert {row.process_step_id for row in inspections} == {carrierId}
    assert carrierId not in stepIds

    # --- graphic_relation：工序级（step_index=None）仍解析出 NOT NULL 块 id ---
    assert len(relations) == 1
    relation = relations[0]
    assert relation.review_status == GRAPHIC_RELATION_CANDIDATE
    assert relation.role == "process_photo"
    headerBlockId = await _headerBlockId(factory, run.id)
    assert relation.step_block_id == headerBlockId, (
        "工序级关系的 step_block_ref（表头行）必须解析到真实 document_block"
    )
    evidence = await _evidenceFor(factory, run.id)
    assert relation.evidence_id == evidence.id

    # --- workbook_issue：工步图号 图9 无证据 ⇒ IMAGE_MISMATCH ---
    assert [row.issue_code for row in issues] == ["IMAGE_MISMATCH"]
    assert issues[0].review_status == WORKBOOK_REVIEW_OPEN

    # --- parseProfile 链路的持久化锚点 ---
    async with factory() as session:
        from app.domain.document_pipeline_models import DocumentUploadIntent

        intent = (
            (
                await session.execute(
                    select(DocumentUploadIntent).where(
                        DocumentUploadIntent.idempotency_key == "wi-assoc"
                    )
                )
            )
            .scalars()
            .one()
        )
    assert intent.response_ref["jobId"] == receipt["jobId"]
    assert intent.response_ref["parseProfile"] == "WORK_INSTRUCTION"


async def _headerBlockId(
    factory: async_sessionmaker[AsyncSession], runId: int
) -> int:
    from app.domain.document_pipeline_models import DocumentBlock

    async with factory() as session:
        block = (
            (
                await session.execute(
                    select(DocumentBlock)
                    .where(
                        DocumentBlock.parse_run_id == runId,
                        DocumentBlock.block_type == "table",
                    )
                    .order_by(DocumentBlock.id)
                )
            )
            .scalars()
            .first()
        )
    assert block is not None
    return block.id


async def _evidenceFor(
    factory: async_sessionmaker[AsyncSession], runId: int
) -> GraphicEvidence:
    rows = await _rows(factory, GraphicEvidence, runId)
    assert len(rows) == 1
    return rows[0]


# ---------------------------------------------------------------------------
# 低置信 / 失败必须留可查询信号（UNKNOWN_TEMPLATE）
# ---------------------------------------------------------------------------


async def test_unknown_template_persists_unknown_template_issue(
    client: AsyncClient,
    asyncEnabled: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """版式 UNKNOWN ⇒ run 级 ``workbook_issue(UNKNOWN_TEMPLATE, block_id=NULL)``。

    Task 5 复核页据此区分「AUTO 从未跑」/「跑了但版式未知」并提示人工重选模板。
    """

    from app.tests.unit.test_office_adapters import _makeXlsx

    content = _makeXlsx({"报价": [["姓名", "部门"], ["张三", "质量部"]]})
    _stubExternalWorld(monkeypatch, content)
    factory = dbModule.getSessionFactory()
    await _seedTemplates(factory)

    receipt = await _upload(
        client,
        key="wi-unknown",
        content=content,
        mime=_XLSX_MIME,
        filename="未知版式.xlsx",
        parseProfile="WORK_INSTRUCTION",
    )
    _, run = await _driveWorker(factory, receipt["id"])

    issues = await _rows(factory, WorkbookIssue, run.id)
    assert len(issues) == 1
    assert issues[0].issue_code == "UNKNOWN_TEMPLATE"
    assert issues[0].block_id is None, "run 级问题不挂具体块"
    assert issues[0].detail["status"] == "UNKNOWN"
    assert issues[0].review_status == WORKBOOK_REVIEW_OPEN


async def test_association_exception_persists_unknown_template_issue(
    client: AsyncClient,
    asyncEnabled: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """关联抛异常 ⇒ 仍落 UNKNOWN_TEMPLATE（status=FAILED），Worker 不失败。"""

    from app.services import workbook_persistence

    def failingAssociate(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("association crashed")

    monkeypatch.setattr(
        workbook_persistence, "associateLayout", failingAssociate
    )
    content = _stampingWorkbook()
    _stubExternalWorld(monkeypatch, content)
    factory = dbModule.getSessionFactory()
    await _seedTemplates(factory)

    receipt = await _upload(
        client,
        key="wi-assoc-crash",
        content=content,
        mime=_XLSX_MIME,
        filename="冲压作业指导书.xlsx",
        parseProfile="WORK_INSTRUCTION",
    )
    _, run = await _driveWorker(factory, receipt["id"])

    issues = await _rows(factory, WorkbookIssue, run.id)
    assert len(issues) == 1
    assert issues[0].issue_code == "UNKNOWN_TEMPLATE"
    assert issues[0].block_id is None
    assert issues[0].detail["status"] == "FAILED"
    assert "RuntimeError" in issues[0].detail["error"]


# ---------------------------------------------------------------------------
# AUTO 不跑关联
# ---------------------------------------------------------------------------


async def test_auto_profile_skips_association_but_keeps_evidence(
    client: AsyncClient,
    asyncEnabled: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AUTO（默认档位）⇒ 绘图证据照旧落，关联四表零行。"""

    content = _stampingWorkbook()
    _stubExternalWorld(monkeypatch, content)
    factory = dbModule.getSessionFactory()
    await _seedTemplates(factory)

    receipt = await _upload(
        client,
        key="wi-auto",
        content=content,
        mime=_XLSX_MIME,
        filename="冲压作业指导书.xlsx",
        parseProfile=None,
    )
    _, run = await _driveWorker(factory, receipt["id"])

    assert len(await _rows(factory, GraphicEvidence, run.id)) == 1
    assert await _rows(factory, ProcessStep, run.id) == []
    assert await _rows(factory, InspectionItem, run.id) == []
    assert await _rows(factory, GraphicRelation, run.id) == []
    assert await _rows(factory, WorkbookIssue, run.id) == []


async def test_non_spreadsheet_work_instruction_skips_association(
    client: AsyncClient,
    asyncEnabled: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """WORK_INSTRUCTION 但非 xlsx/xls（DOCX）⇒ 关联不跑（档位不等于格式）。"""

    from app.tests.unit.test_office_adapters import _makeDocx

    content = _makeDocx(paras=[(None, "作业顺序")], tables=[])
    _stubExternalWorld(monkeypatch, content)
    factory = dbModule.getSessionFactory()
    await _seedTemplates(factory)

    receipt = await _upload(
        client,
        key="wi-docx",
        content=content,
        mime=_DOCX_MIME,
        filename="作业指导书.docx",
        parseProfile="WORK_INSTRUCTION",
    )
    _, run = await _driveWorker(factory, receipt["id"])

    assert await _rows(factory, ProcessStep, run.id) == []
    assert await _rows(factory, GraphicRelation, run.id) == []


# ---------------------------------------------------------------------------
# OCR 接线
# ---------------------------------------------------------------------------


async def test_ocr_text_is_written_to_evidence(
    client: AsyncClient,
    asyncEnabled: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """媒体 → sidecar ``/ocr-image`` → ``[OCR]`` 前缀写入 extracted_text。"""

    from app.config import getSettings

    monkeypatch.setenv("PARSE_ENGINE_URL", "http://parse-engine:8100")
    getSettings.cache_clear()
    calls: list[bytes] = []

    async def fakeOcr(imageBytes: bytes, *, url: str, timeoutS: float) -> str:
        calls.append(imageBytes)
        return "图1"

    monkeypatch.setattr(
        "app.services.graphic_persistence.ocrImage", fakeOcr
    )
    content = _stampingWorkbook()
    _stubExternalWorld(monkeypatch, content)
    factory = dbModule.getSessionFactory()
    await _seedTemplates(factory)

    receipt = await _upload(
        client,
        key="wi-ocr-ok",
        content=content,
        mime=_XLSX_MIME,
        filename="冲压作业指导书.xlsx",
    )
    _, run = await _driveWorker(factory, receipt["id"])

    assert calls == [_PNG_BYTES], "每个媒体恰好 OCR 一次"
    evidence = await _evidenceFor(factory, run.id)
    assert evidence.extracted_text == "[OCR] 图1"


async def test_ocr_failure_is_warning_not_fatal(
    client: AsyncClient,
    asyncEnabled: None,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """OCR 失败 ⇒ warning；证据照落、Worker 仍 SUCCEEDED（不阻塞管线）。"""

    from app.config import getSettings

    monkeypatch.setenv("PARSE_ENGINE_URL", "http://parse-engine:8100")
    getSettings.cache_clear()

    async def failingOcr(imageBytes: bytes, *, url: str, timeoutS: float) -> str:
        raise EngineUnavailableError("sidecar connection refused")

    monkeypatch.setattr(
        "app.services.graphic_persistence.ocrImage", failingOcr
    )
    content = _stampingWorkbook()
    _stubExternalWorld(monkeypatch, content)
    factory = dbModule.getSessionFactory()
    await _seedTemplates(factory)
    caplog.set_level("WARNING")

    receipt = await _upload(
        client,
        key="wi-ocr-fail",
        content=content,
        mime=_XLSX_MIME,
        filename="冲压作业指导书.xlsx",
    )
    _, run = await _driveWorker(factory, receipt["id"])

    evidence = await _evidenceFor(factory, run.id)
    assert evidence.extracted_text is None, "OCR 失败不得伪造文本"
    assert any(
        "OCR" in record.getMessage() and record.levelname == "WARNING"
        for record in caplog.records
    ), "OCR 失败必须留 warning，不得静默吞掉"


# ---------------------------------------------------------------------------
# 幂等：机器重跑不覆盖人工判断
# ---------------------------------------------------------------------------


async def test_rerun_clears_candidates_but_keeps_confirmed_and_resolved(
    client: AsyncClient,
    asyncEnabled: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """同 parse_run 重跑：旧 CANDIDATE/OPEN 清掉重生成；CONFIRMED/RESOLVED 不动。"""

    content = _stampingWorkbook()
    _stubExternalWorld(monkeypatch, content)
    factory = dbModule.getSessionFactory()
    await _seedTemplates(factory)

    receipt = await _upload(
        client,
        key="wi-idempotent",
        content=content,
        mime=_XLSX_MIME,
        filename="冲压作业指导书.xlsx",
    )
    version, run = await _driveWorker(factory, receipt["id"])

    relations = await _rows(factory, GraphicRelation, run.id)
    issues = await _rows(factory, WorkbookIssue, run.id)
    assert len(relations) == 1 and len(issues) == 1

    relation = relations[0]
    issue = issues[0]

    async with factory() as session:
        # 人工确认唯一关系 + 解决唯一问题；再插一条「旧机器候选」验证清理。
        relation.review_status = GRAPHIC_RELATION_CONFIRMED
        issue.review_status = WORKBOOK_REVIEW_RESOLVED
        session.add(
            GraphicRelation(
                version_id=version.id,
                parse_run_id=run.id,
                step_block_id=relation.step_block_id,
                figure_no="图9",
                evidence_id=relation.evidence_id,
                role="stale",
                match_basis="spatial",
                review_status=GRAPHIC_RELATION_CANDIDATE,
            )
        )
        session.add(relation)
        session.add(issue)
        await session.commit()

    result = await runWorkbookAssociation(
        factory,
        versionId=version.id,
        parseRunId=run.id,
        jobId=receipt["jobId"],
        mimeType=_XLSX_MIME,
        filename="冲压作业指导书.xlsx",
    )
    assert result is not None and result["status"] == "MATCHED"

    rerunRelations = await _rows(factory, GraphicRelation, run.id)
    rerunIssues = await _rows(factory, WorkbookIssue, run.id)

    # CONFIRMED 原行保留（同 id、状态不变）。
    confirmed = [row for row in rerunRelations if row.review_status == GRAPHIC_RELATION_CONFIRMED]
    assert [row.id for row in confirmed] == [relation.id]
    # 人工候选（stale）被清掉；机器只重生成去重后的候选（与 CONFIRMED 同键 ⇒ 跳过）。
    assert all(row.role != "stale" for row in rerunRelations)
    assert all(
        row.review_status != GRAPHIC_RELATION_CANDIDATE for row in rerunRelations
    ), "与 CONFIRMED 同键的候选不得重复生成"

    resolved = [row for row in rerunIssues if row.review_status == WORKBOOK_REVIEW_RESOLVED]
    assert [row.id for row in resolved] == [issue.id]
    assert all(row.review_status != WORKBOOK_REVIEW_OPEN for row in rerunIssues)
