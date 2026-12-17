"""P1-03.V1.3 A03 共享夹具（文档资产 / 版本 / 解析批次 / 块 / 绘图 / 结论）。

本模块**只造数据**，不含断言 ⇒ 三个测试文件共用同一套「两版已授权合同与
送货表」形态，避免各文件各造一份形状不同的替身（⇒ 口径漂移）。

⚠️ 页码 / 单元格范围一律取自这里的**真值常量**（页码由真值提供，不虚构）。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import (
    BLOCK_TYPE_IMAGE,
    BLOCK_TYPE_TABLE,
    BLOCK_TYPE_TEXT,
    DocumentBlock,
    DocumentParseRun,
    DocumentVersion,
    GraphicEvidence,
)
from app.domain.models import DocumentCatalog
from app.domain.wiki_models import KnowledgeClaim, WikiPage
from app.models.rbac import User

__all__ = [
    "CONTRACT_PDF_PAGE",
    "purgeVersion",
    "seedUser",
    "DELIVERY_SHEET",
    "DELIVERY_SHEET_RANGE",
    "DOC_ID",
    "V1_BLOCK_ID",
    "V1_IMAGE_BLOCK_ID",
    "V2_BLOCK_ID",
    "SeededDocument",
    "seedDocumentWithVersions",
    "seedClaim",
]

#: 文档业务编号（两版：合同 v1 / 送货表 v2）。
DOC_ID = "DOC-A03-0001"

#: PDF 真值页码（**由真值提供，不虚构**）。
CONTRACT_PDF_PAGE = 3

#: Excel 真值页签与单元格范围。
DELIVERY_SHEET = "送货表"
DELIVERY_SHEET_RANGE = "A1:D3"

#: 两版各自的块 id（版本内唯一）。
V1_BLOCK_ID = "b_1_0001"
#: PDF 内的**图像块**（图像组样例的载体）。
V1_IMAGE_BLOCK_ID = "b_1_0002"
V2_BLOCK_ID = "b_2_0001"

#: 图片媒体哈希（真值常量；模拟「同一张图在两版都出现」）。
_MEDIA_SHA = "c" * 64
#: PDF 内嵌图像的哈希（图像组样例的真值）。
_PDF_IMAGE_SHA = "b" * 64
#: PDF 图像块所在页（真值）。
_PDF_IMAGE_PAGE = 4


@dataclass(frozen=True)
class SeededDocument:
    """一份「两版文档」的种子结果。"""

    catalogId: int
    documentId: str
    v1Id: int
    v2Id: int
    v1RunId: int
    v2RunId: int
    v1BlockId: str
    v1ImageBlockId: str
    v2BlockId: str
    v1Pointer: str
    v2Pointer: str


async def seedDocumentWithVersions(
    dbSession: AsyncSession,
    *,
    documentId: str = DOC_ID,
    securityLevel: str = "L1",
) -> SeededDocument:
    """造「一份文档 + 两个版本 + 各自的解析批次与块 + 一个绘图证据」。

    - **v1 = 合同（PDF）**：块带 ``pdfRegion``（页框）+ 页码；
    - **v2 = 送货表（Excel）**：块带 ``sheet`` / ``cellRange``；
    - 绘图证据（Excel 图片）带**图片哈希** + **引用锚点**。

    两版的 ``source_key`` 不同 ⇒ 换版后按版本回查能自证「当时那份」。
    """
    v1Bytes = f"A03 contract v1 body {documentId}".encode()
    v2Bytes = f"A03 delivery sheet v2 body {documentId}".encode()
    v1Pointer = f"s3://qa-knowledge-sources/sources/{hashlib.sha256(v1Bytes).hexdigest()}/contract-v1.pdf"
    v2Pointer = f"s3://qa-knowledge-sources/sources/{hashlib.sha256(v2Bytes).hexdigest()}/delivery-v2.xlsx"

    catalog = DocumentCatalog(
        document_id=documentId,
        document_name="合同与送货表",
        document_type="CONTRACT",
        version="v2.0",
        status="ACTIVE",
        security_level=securityLevel,
        storage_url=v2Pointer,
        content_hash=hashlib.sha256(v2Bytes).hexdigest(),
        mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        file_size=len(v2Bytes),
        preview_kind="OFFICE",
    )
    dbSession.add(catalog)
    await dbSession.commit()
    await dbSession.refresh(catalog)

    v1 = DocumentVersion(
        catalog_id=catalog.id,
        version_no=1,
        version_label="v1.0",
        source_key=v1Pointer,
        sha256=hashlib.sha256(v1Bytes).hexdigest(),
        mime_type="application/pdf",
        file_size=len(v1Bytes),
        status="SUPERSEDED",
    )
    v2 = DocumentVersion(
        catalog_id=catalog.id,
        version_no=2,
        version_label="v2.0",
        source_key=v2Pointer,
        sha256=hashlib.sha256(v2Bytes).hexdigest(),
        mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        file_size=len(v2Bytes),
        status="PUBLISHED",
    )
    dbSession.add(v1)
    dbSession.add(v2)
    await dbSession.commit()
    await dbSession.refresh(v1)
    await dbSession.refresh(v2)

    v1Run = DocumentParseRun(
        version_id=v1.id,
        run_no=1,
        parser_name="a03-fixture",
        parser_config_hash="0" * 64,
        schema_version=1,
        block_count=2,
        page_count=4,
        quality_status="READY",
    )
    v2Run = DocumentParseRun(
        version_id=v2.id,
        run_no=1,
        parser_name="a03-fixture",
        parser_config_hash="0" * 64,
        schema_version=1,
        block_count=1,
        page_count=1,
        quality_status="READY",
    )
    dbSession.add(v1Run)
    dbSession.add(v2Run)
    await dbSession.commit()
    await dbSession.refresh(v1Run)
    await dbSession.refresh(v2Run)

    v1Block = DocumentBlock(
        parse_run_id=v1Run.id,
        block_no=1,
        block_id=V1_BLOCK_ID,
        block_type=BLOCK_TYPE_TEXT,
        text="第三页：合同付款条件条款正文。",
        original_text="第三页：合同付款条件条款正文。",
        locator={
            "page": CONTRACT_PDF_PAGE,
            "paragraphNo": 2,
            "sectionName": "付款条件",
            "pdfRegion": [0.10, 0.20, 0.50, 0.40],
        },
    )
    v2Block = DocumentBlock(
        parse_run_id=v2Run.id,
        block_no=1,
        block_id=V2_BLOCK_ID,
        block_type=BLOCK_TYPE_TABLE,
        text="订单行 / 交期 / 订量 / 收货",
        original_text="订单行 / 交期 / 订量 / 收货",
        locator={
            "page": None,
            "paragraphNo": 1,
            "sectionName": DELIVERY_SHEET,
            "sheet": DELIVERY_SHEET,
            "cellRange": DELIVERY_SHEET_RANGE,
            "rowStart": 1,
            "rowEnd": 3,
            "colStart": 1,
            "colEnd": 4,
            "visible": True,
        },
    )
    v1ImageBlock = DocumentBlock(
        parse_run_id=v1Run.id,
        block_no=2,
        block_id=V1_IMAGE_BLOCK_ID,
        block_type=BLOCK_TYPE_IMAGE,
        text="[OCR] 交期示意图",
        original_text="[OCR] 交期示意图",
        locator={
            "page": _PDF_IMAGE_PAGE,
            "imageSourceKind": "embedded",
            "imageOrdinal": 1,
            "imageSha256": _PDF_IMAGE_SHA,
        },
    )
    dbSession.add(v1Block)
    dbSession.add(v1ImageBlock)
    dbSession.add(v2Block)
    await dbSession.commit()
    await dbSession.refresh(v1Block)
    await dbSession.refresh(v2Block)

    graphic = GraphicEvidence(
        version_id=v2.id,
        parse_run_id=v2Run.id,
        sheet_name=DELIVERY_SHEET,
        cell_range="F13",
        object_id="7",
        anchor_type="one_cell",
        page_coords={
            "anchorType": "one_cell",
            "cellRange": "F13",
            "page": 1,
            "from": {"col": 5, "colOff": 0, "row": 12, "rowOff": 0},
        },
        object_role="pic",
        extracted_text="[OCR] 交期示意图",
        media_sha256=_MEDIA_SHA,
        media_size=75,
        source_type="native_xlsx",
        confirmation_status="AUTO",
    )
    dbSession.add(graphic)
    await dbSession.commit()

    catalog.published_version_id = v2.id
    await dbSession.commit()
    await dbSession.refresh(catalog)

    return SeededDocument(
        catalogId=catalog.id,
        documentId=documentId,
        v1Id=v1.id,
        v2Id=v2.id,
        v1RunId=v1Run.id,
        v2RunId=v2Run.id,
        v1BlockId=V1_BLOCK_ID,
        v1ImageBlockId=V1_IMAGE_BLOCK_ID,
        v2BlockId=V2_BLOCK_ID,
        v1Pointer=v1Pointer,
        v2Pointer=v2Pointer,
    )


async def seedClaim(
    dbSession: AsyncSession,
    *,
    pageId: str = "page-a03-1",
    claimText: str = "组织 A 逾期 2 行 60 件",
) -> KnowledgeClaim:
    """造一个 wiki 页 + 一条结论（``knowledge_claim`` 有 FK 指向 wiki_page）。"""
    page = WikiPage(
        page_id=pageId,
        title="采购逾期口径",
        content=claimText,
        content_hash=f"hash-{pageId}",
    )
    dbSession.add(page)
    await dbSession.commit()

    claim = KnowledgeClaim(
        page_id=pageId,
        claim_text=claimText,
        claim_type="STATISTIC",
        subject_id="ORG-A",
        predicate="OVERDUE_UNITS",
        object_value="60",
        object_type="NUMBER",
        confidence=0.95,
    )
    dbSession.add(claim)
    await dbSession.commit()
    await dbSession.refresh(claim)
    return claim


async def seedUser(
    dbSession: AsyncSession, *, username: str = "a03-user"
) -> User:
    """造一个**有 DB 身份**的用户（``dbUserId`` 非空）。

    ⚠️ 历史可见性逐条复核**只在有 DB 身份时生效**（anonymous ⇒ 不过滤）
    ⇒ 隔离类用例必须用真用户行，不能用 ``dbUserId=None`` 的替身
    （否则会「假绿」：根本没复核 ⇒ 断言恒不成立）。
    """
    user = User(username=username, display_name="A03 测试用户")
    dbSession.add(user)
    await dbSession.commit()
    await dbSession.refresh(user)
    return user


async def purgeVersion(dbSession: AsyncSession, *, versionId: int) -> None:
    """把一个版本**连同其派生行**删掉（模拟「版本已被清理」）。

    删除序（FK 依赖）：``graphic_evidence`` → ``document_block`` →
    ``document_parse_run`` → ``document_version``。

    ⚠️ 证据行（``evidence``）**没有**指向 ``document_version`` 的外键（软引用）
    ⇒ 版本被清理后证据仍在 ⇒ 这正是「已失效链接」的真实形态。
    """
    await dbSession.execute(
        delete(GraphicEvidence).where(
            GraphicEvidence.version_id == versionId
        )
    )
    await dbSession.execute(
        delete(DocumentBlock).where(
            DocumentBlock.parse_run_id.in_(
                select(DocumentParseRun.id).where(
                    DocumentParseRun.version_id == versionId
                )
            )
        )
    )
    await dbSession.execute(
        delete(DocumentParseRun).where(
            DocumentParseRun.version_id == versionId
        )
    )
    await dbSession.execute(
        delete(DocumentVersion).where(DocumentVersion.id == versionId)
    )
    await dbSession.commit()
