"""图片对象（批 4b）：PPTX 图片 / PDF 扫描页 image/chart / 独立图片文档。

一行 = 一次「图片放置」（媒体字节内容寻址、同 sha256 可多行）；
OCR 文本以 `document_block(block_type='image')` 进检索，本表存字节指针与锚点。
"""
from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.models import Base, BigIntFk, BigIntPk, TimestampMixin

IMAGE_SOURCE_PPTX = "pptx"
IMAGE_SOURCE_PDF_PAGE = "pdf_page"
IMAGE_SOURCE_IMAGE_DOC = "image_doc"
IMAGE_SOURCE_CHECK = "source_kind IN ('pptx','pdf_page','image_doc')"

IMAGE_OCR_DONE = "DONE"
IMAGE_OCR_SKIPPED = "SKIPPED"
IMAGE_OCR_FAILED = "FAILED"
IMAGE_OCR_STATUS_CHECK = "ocr_status IN ('DONE','SKIPPED','FAILED')"

IMAGE_SKIP_TOO_SMALL = "too_small"
IMAGE_SKIP_BUDGET = "budget"
IMAGE_SKIP_ENGINE_UNAVAILABLE = "engine_unavailable"
IMAGE_SKIP_NO_ENGINE = "no_engine"
IMAGE_SKIP_FAILED = "ocr_failed"


class DocumentImageObject(Base, TimestampMixin):
    """图片放置行（字节 key + 位置锚点 + OCR 结果）。"""

    __tablename__ = "document_image_object"

    __table_args__ = (
        sa.CheckConstraint(IMAGE_SOURCE_CHECK, name="ck_document_image_source_kind"),
        sa.CheckConstraint(IMAGE_OCR_STATUS_CHECK, name="ck_document_image_ocr_status"),
        sa.UniqueConstraint(
            "parse_run_id", "page_number", "object_ordinal",
            name="uq_document_image_placement",
        ),
        sa.ForeignKeyConstraint(
            ["version_id"], ["document_version.id"],
            name="fk_document_image_version", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["parse_run_id"], ["document_parse_run.id"],
            name="fk_document_image_parse_run", ondelete="RESTRICT",
        ),
        # 0194：块链查询 / 按 run 清理与最新 run 子查询。
        sa.Index("ix_document_image_version_block", "version_id", "block_id"),
        sa.Index("ix_document_image_parse_run", "parse_run_id"),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    version_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    parse_run_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    #: 产出的图片块（OCR 文本非空时非空；可空因为 SKIPPED 行不产块）
    block_id: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    page_number: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    #: 图片在页面内的序号：PDF 为文档级全局序号、PPTX 为页内序号；
    #: 位置键恒为 ``(page_number, object_ordinal)``（见 uq_document_image_placement）。
    object_ordinal: Mapped[int] = mapped_column(
        sa.Integer, nullable=False,
        comment="PDF 为文档级全局序号、PPTX 为页内序号；位置键 =(page, ordinal)",
    )
    source_kind: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    bbox: Mapped[list | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    media_key: Mapped[str | None] = mapped_column(sa.String(512), nullable=True)
    media_sha256: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    media_size: Mapped[int] = mapped_column(sa.BigInteger, nullable=False, default=0)
    media_mime: Mapped[str] = mapped_column(sa.String(64), nullable=False, default="")
    ocr_text: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    ocr_status: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    ocr_skip_reason: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
