# 批 4b：多模态（PPT 图片 / OCR 通用化 / 扫描页图片对象）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把「图片对象 → OCR → 文本块 → 切块 → 向量检索」做成一条通用管线，覆盖 PPTX 图片/备注、PDF 扫描页 image/chart 版面块、独立 png/jpeg 文档，并让 QA 引用可定位到页/幻灯片与具体图片。

**Architecture:** 三个提取器只产不可变 `ImageObject`；`image_evidence_service` 统一做去重/尺寸过滤/预算/OCR/对象存储/产块/落表；OCR 文本作为 `document_block(block_type='image')` 进入**既有**切块→v1/v2 向量→发布链。sidecar `/parse` 新增可选 `images` 字段（paddle 按 bbox 裁剪），旧后端忽略。

**Tech Stack:** FastAPI + SQLAlchemy 2 async + Alembic + 真实 PG；python-pptx；paddle sidecar（Pillow/pypdfium2 已在容器内）；React/TS + vitest。

**Spec:** `docs/superpowers/specs/2026-12-05-batch4b-multimodal-design.md`
**缺口分析:** `docs/superpowers/specs/2026-12-05-delivery4-graph-multimodal-gap-analysis.md`

## Global Constraints

- **OCR 文本进检索**：图片块必须带 `pageNumber` + `blockIds` 证据链（落 `document_block`，走既有切块/向量/发布链）。
- **仅 OCR，不调 LLM**：本批零 LLM 调用、零 Token 计量；视觉描述明确不做。
- **预算制**：同 `sha256` 只 OCR 一次；短边 < `MIN_IMAGE_EDGE_PX = 64` 跳过；每文档最多 `MAX_OCR_IMAGES_PER_DOC = 50` 张；sidecar 连接级不可达 ⇒ 熔断一次（剩余 `SKIPPED(engine_unavailable)`）。
- **图片链路失败不阻塞文档管线**（与批 0/3a 影子侧同款）：warning + `ocr_status` 落表，job 仍 SUCCEEDED。
- **MinIO 媒体对象不随文档删除**（内容寻址、可复用；与 `sources/`、`media/` 既有姿态一致）；DB 行随 `deleteDocument` 删除序清理。
- **同步路径与异步路径同一服务、逐字一致**（批 3b 真链化教训：不能只接 Worker）。
- 真实 PG 测试：`TEST_DATABASE_URL=postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd`、`TEST_NEO4J_URI=bolt://localhost:7688`；**串行单进程**；跑任何 pytest 前先 `pgrep -fl pytest`（有别的 pytest 进程就停下报告，不要 kill 别人进程——僵尸 pytest 会 TRUNCATE 同一测试库制造幻影失败）。
- 迁移 head 已核实 = **0192** ⇒ 本批 `0193`。
- 不可变数据；显式错误处理；函数 < 50 行；文件 ≤ 800；`camelCase` 函数 / `UPPER_SNAKE_CASE` 常量 / ORM 字段 snake_case；TS strict / 无 `any` / 不用 `.at()`；i18n 双语。
- ruff 只查改动文件；基线红不算：catalog 2（`test_create_get_roundtrip` / `test_list_filter_by_security_level`）、`test_orm_check_constraints` 2 红、菜单 2 红、chat 流式 1 红、alembic check 既有 diff、ruff 既有 import 债、reconcile 结构红。

## 文件结构图

```
backend/
  app/domain/document_image_models.py          # 新：ORM（document_image_object + 常量/CHECK 字符串）
  app/domain/document_pipeline_models.py       # 改：BLOCK_TYPE_IMAGE + BLOCK_TYPE_CHECK 扩值
  app/domain/models.py                         # 改：注册新模型模块
  alembic/versions/0193_document_image_objects.py  # 新
  app/services/image_evidence_service.py       # 新：提取编排（去重/预算/OCR/存储/产块/落表）
  app/services/pptx_adapter.py                 # 改：图片 shape → ImageObject；备注 → 文本块
  app/services/document_parser.py              # 改：图片文档分支（返回空文本块）
  app/services/document_receive.py             # 改：png/jpeg 魔数白名单
  app/services/document_parser_routing.py      # 改：RoutedParseResult.images（sidecar 透传）
  app/services/parse_engine_client.py          # 改：parsePages 解析 images 字段
  app/workers/document_worker.py               # 改：解析后接图片管线（落块前）+ 落表（落块后）
  app/services/rag_service.py                  # 改：同步 ingest 接图片管线
  app/services/document_sync_index_service.py  # 改：透传图片抽取结果 → 落表
  app/services/document_service.py             # 改：deleteDocument 清图片对象行
  app/api/v1/documents.py                      # 改：GET /{documentKey}/images 只读端点
  app/domain/schemas.py                        # 改：图片对象 DTO（CamelModel）
  app/tests/...                                # 各任务测试
docker/parse_engine/
  engines/common.py                            # 改：EngineResult.images + 页循环收集
  engines/paddle_engine.py                     # 改：image/chart 裁剪 → images
  engines/docling_engine.py                    # 改：返回空 images（契约一致）
  main.py                                      # 改：/parse 响应带 images
frontend/src/
  stores/chatStore.ts / types/document.ts      # 改/查：引用 blockIds 命中图片块
  components/documents/DocumentQaCitationList.tsx # 改：「含图」标记 + 打开原图
  api/document.ts                              # 改：fetchDocumentImages
  tests/DocumentQaCitationImage.test.tsx       # 新
```

---

### Task 1: 图片对象表（迁移 0193）+ block_type 扩值 + 删除级联

**Files:**
- Create: `backend/app/domain/document_image_models.py`
- Create: `backend/alembic/versions/0193_document_image_objects.py`
- Modify: `backend/app/domain/document_pipeline_models.py`（`BLOCK_TYPE_IMAGE` + `BLOCK_TYPE_CHECK`）
- Modify: `backend/app/domain/models.py`（末尾登记 import）
- Modify: `backend/app/services/document_service.py`（`deleteDocument` 删除序）
- Test: `backend/app/tests/integration/test_document_image_migration.py`（新建）

**Interfaces:**
- Produces: ORM `DocumentImageObject`；常量 `IMAGE_SOURCE_PPTX="pptx"` / `IMAGE_SOURCE_PDF_PAGE="pdf_page"` / `IMAGE_SOURCE_IMAGE_DOC="image_doc"`；`IMAGE_OCR_DONE="DONE"` / `IMAGE_OCR_SKIPPED="SKIPPED"` / `IMAGE_OCR_FAILED="FAILED"`；`IMAGE_SKIP_TOO_SMALL="too_small"` / `IMAGE_SKIP_BUDGET="budget"` / `IMAGE_SKIP_ENGINE_UNAVAILABLE="engine_unavailable"` / `IMAGE_SKIP_NO_ENGINE="no_engine"`；`BLOCK_TYPE_IMAGE="image"`。

- [ ] **Step 1: 写失败测试**

```python
# backend/app/tests/integration/test_document_image_migration.py
"""document_image_object（批 4b T1）：表结构 / CHECK / 唯一键 / 删除级联。"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, select

from app.domain.document_image_models import (
    IMAGE_OCR_DONE, IMAGE_SOURCE_PDF_PAGE, DocumentImageObject,
)
from app.domain.models import DocumentCatalog
from app.infrastructure import database as dbModule

pytestmark = pytest.mark.integration


async def _seedCatalogAndRun(factory):
    from app.domain.document_pipeline_models import DocumentParseRun, DocumentVersion
    async with factory() as s:
        catalog = DocumentCatalog(
            document_id=f"DOC-IMG-{uuid.uuid4().hex[:8]}",
            document_name="x.pdf", document_type="OTHER",
        )
        s.add(catalog); await s.flush()
        version = DocumentVersion(
            catalog_id=catalog.id, version_no=1, version_label="v1.0",
            source_key="s3://qa-knowledge-sources/x.pdf",
            sha256=uuid.uuid4().hex + uuid.uuid4().hex[:32],
            mime_type="application/pdf", file_size=1, created_by="seed",
            status="PUBLISHED",
        )
        s.add(version); await s.flush()
        run = DocumentParseRun(
            version_id=version.id, run_no=1, parser_name="text-blocks",
            parser_config_hash="h", schema_version=1, quality_status="READY",
        )
        s.add(run); await s.commit()
        return catalog.id, version.id, run.id


@pytest.fixture
def factory(client):
    return dbModule.getSessionFactory()


async def test_image_object_round_trip(factory):
    _, versionId, runId = await _seedCatalogAndRun(factory)
    async with factory() as s:
        s.add(DocumentImageObject(
            version_id=versionId, parse_run_id=runId, block_id=None,
            page_number=2, object_ordinal=1, source_kind=IMAGE_SOURCE_PDF_PAGE,
            bbox=[0.1, 0.2, 0.3, 0.4], media_key="media/abc.png",
            media_sha256="a" * 64, media_size=10, media_mime="image/png",
            ocr_text="图中文字", ocr_status=IMAGE_OCR_DONE,
        ))
        await s.commit()
        row = (await s.execute(select(DocumentImageObject))).scalars().one()
        assert row.page_number == 2 and row.ocr_text == "图中文字"


async def test_image_object_rejects_bad_source_kind_and_status(factory):
    from sqlalchemy.exc import IntegrityError
    from app.domain.document_image_models import IMAGE_OCR_DONE
    _, versionId, runId = await _seedCatalogAndRun(factory)
    async with factory() as s:
        s.add(DocumentImageObject(
            version_id=versionId, parse_run_id=runId, page_number=1,
            object_ordinal=1, source_kind="nope", media_sha256="b" * 64,
            ocr_status=IMAGE_OCR_DONE,
        ))
        with pytest.raises(IntegrityError):
            await s.commit()
        await s.rollback()
    async with factory() as s:
        s.add(DocumentImageObject(
            version_id=versionId, parse_run_id=runId, page_number=1,
            object_ordinal=1, source_kind=IMAGE_SOURCE_PDF_PAGE,
            media_sha256="c" * 64, ocr_status="PENDING",
        ))
        with pytest.raises(IntegrityError):
            await s.commit()


async def test_delete_document_clears_image_objects_keeps_objects(factory, client):
    catalogId, versionId, runId = await _seedCatalogAndRun(factory)
    async with factory() as s:
        s.add(DocumentImageObject(
            version_id=versionId, parse_run_id=runId, page_number=1,
            object_ordinal=1, source_kind=IMAGE_SOURCE_PDF_PAGE,
            media_key="media/abc.png", media_sha256="d" * 64,
            ocr_status=IMAGE_OCR_DONE,
        ))
        await s.commit()
    resp = await client.delete(f"/api/v1/documents/{catalogId}")
    assert resp.status_code == 204, resp.text
    async with factory() as s:
        assert (await s.execute(
            select(func.count()).select_from(DocumentImageObject)
        )).scalar_one() == 0
```

- [ ] **Step 2: 跑测试确认失败**

Run: `.venv/bin/python -m pytest app/tests/integration/test_document_image_migration.py -q -p no:randomly`
Expected: collection error `ModuleNotFoundError: app.domain.document_image_models`。

- [ ] **Step 3: 实现 ORM + 迁移 + 删除级联**

`backend/app/domain/document_image_models.py`：

```python
"""图片对象（批 4b）：PPTX 图片 / PDF 扫描页 image/chart / 独立图片文档。

一行 = 一次「图片放置」（媒体字节内容寻址、同 sha256 可多行）；
OCR 文本以 `document_block(block_type='image')` 进检索，本表存字节指针与锚点。
"""
from __future__ import annotations

from typing import Any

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
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    version_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    parse_run_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    #: 产出的图片块（OCR 文本非空时非空；可空因为 SKIPPED 行不产块）
    block_id: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    page_number: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    object_ordinal: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    source_kind: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    bbox: Mapped[list | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    media_key: Mapped[str | None] = mapped_column(sa.String(512), nullable=True)
    media_sha256: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    media_size: Mapped[int] = mapped_column(sa.BigInteger, nullable=False, default=0)
    media_mime: Mapped[str] = mapped_column(sa.String(64), nullable=False, default="")
    ocr_text: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    ocr_status: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    ocr_skip_reason: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
```

迁移 `0193_document_image_objects.py`（ORM⇄迁移逐字对称；CHECK/索引/FK 名相同）：

```python
"""图片对象表 + document_block.block_type 扩 'image'（批 4b T1）。

Revision ID: 0193；down_revision: 0192（批 4a 候选表，经 `alembic heads` 核实）。
"""
from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from alembic import op

revision = "0193"
down_revision = "0192"
branch_labels = None
depends_on = None

_SOURCE_CHECK = "source_kind IN ('pptx','pdf_page','image_doc')"
_STATUS_CHECK = "ocr_status IN ('DONE','SKIPPED','FAILED')"
_BLOCK_CHECK = "block_type IN ('text','table','table_row','image')"


def upgrade() -> None:
    op.create_table(
        "document_image_object",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("version_id", sa.BigInteger(), nullable=False),
        sa.Column("parse_run_id", sa.BigInteger(), nullable=False),
        sa.Column("block_id", sa.String(32), nullable=True),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("object_ordinal", sa.Integer(), nullable=False),
        sa.Column("source_kind", sa.String(16), nullable=False),
        sa.Column("bbox", postgresql.JSONB(), nullable=True),
        sa.Column("media_key", sa.String(512), nullable=True),
        sa.Column("media_sha256", sa.String(64), nullable=False),
        sa.Column("media_size", sa.BigInteger(), nullable=False),
        sa.Column("media_mime", sa.String(64), nullable=False),
        sa.Column("ocr_text", sa.Text(), nullable=True),
        sa.Column("ocr_status", sa.String(16), nullable=False),
        sa.Column("ocr_skip_reason", sa.String(32), nullable=True),
        sa.Column("created_time", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_time", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(_SOURCE_CHECK, name="ck_document_image_source_kind"),
        sa.CheckConstraint(_STATUS_CHECK, name="ck_document_image_ocr_status"),
        sa.UniqueConstraint("parse_run_id", "page_number", "object_ordinal",
                            name="uq_document_image_placement"),
        sa.ForeignKeyConstraint(["version_id"], ["document_version.id"],
                                name="fk_document_image_version", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["parse_run_id"], ["document_parse_run.id"],
                                name="fk_document_image_parse_run", ondelete="RESTRICT"),
    )
    op.drop_constraint("ck_document_block_type", "document_block", type_="check")
    op.create_check_constraint("ck_document_block_type", "document_block", _BLOCK_CHECK)


def downgrade() -> None:
    op.drop_constraint("ck_document_block_type", "document_block", type_="check")
    op.create_check_constraint(
        "ck_document_block_type", "document_block",
        "block_type IN ('text','table','table_row')",
    )
    op.drop_table("document_image_object")
```

`document_pipeline_models.py`：

```python
BLOCK_TYPE_IMAGE = "image"
BLOCK_TYPE_CHECK = "block_type IN ('text','table','table_row','image')"
```

`models.py` 末尾登记（照 `document_pipeline_models` 形态）：

```python
from app.domain import document_image_models as _document_image_models  # noqa: E402,F401
```

`document_service.deleteDocument`：在删 `DocumentParseRun` **之前**加

```python
        await session.execute(
            delete(DocumentImageObject).where(
                DocumentImageObject.version_id.in_(versionIds)
            )
        )
```

（`versionIds` 是该 catalog 的版本 id 子查询；⚠️ 不是 `entity.id`。顶部 import 新模型。）

- [ ] **Step 4: GREEN + `alembic check`**

Run: `.venv/bin/python -m pytest app/tests/integration/test_document_image_migration.py -q -p no:randomly`
Expected: PASS（3 passed）。

Run（先记基线、改后比较；测试库需先 upgrade）：
```bash
DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd' .venv/bin/alembic upgrade head
DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd' .venv/bin/alembic check
```
Expected: 与改前基线逐字相同（零新增 diff）。

- [ ] **Step 5: Commit**

```bash
git add backend/app/domain/document_image_models.py backend/app/domain/document_pipeline_models.py \
  backend/app/domain/models.py backend/alembic/versions/0193_document_image_objects.py \
  backend/app/services/document_service.py backend/app/tests/integration/test_document_image_migration.py
git commit -m "feat(image): 图片对象表 + 迁移 0193 + block_type 扩 image（删除级联）"
```

---

### Task 2: sidecar `/parse` 新增 images（paddle 裁剪 image/chart）

**Files:**
- Modify: `docker/parse_engine/engines/common.py`（`EngineResult.images`；页循环收集）
- Modify: `docker/parse_engine/engines/paddle_engine.py`（image/chart 裁剪）
- Modify: `docker/parse_engine/engines/docling_engine.py`（返回 `(blocks, [])`，契约一致）
- Modify: `docker/parse_engine/main.py`（响应带 `images`）
- Test: `docker/parse_engine/test_parse_engine.py`（追加纯函数/契约用例，monkeypatch pipeline，不跑真模型）

**Interfaces:**
- Produces: `_parsePage(...) -> tuple[list[dict], list[dict]]`（blocks, images）；`images` 元素 `{"page": int, "bbox": [x0,y0,x1,y1], "label": str, "image_b64": str}`；`EngineResult.images: list[dict]`；`/parse` 响应新增 `"images": [...]`。
- 上限常量：`MAX_PAGE_IMAGES = 30`、`MAX_IMAGE_BYTES = 2 * 1024 * 1024`、`PNG` 编码。

- [ ] **Step 1: 写失败测试**

在 `docker/parse_engine/test_parse_engine.py` 追加：

```python
def test_crop_image_blocks_returns_png_for_each_image_bbox(monkeypatch):
    import numpy as np
    from PIL import Image
    from engines import paddle_engine

    page = np.full((200, 100, 3), 255, dtype=np.uint8)
    blocks = [
        {"label": "image", "bbox": [10, 20, 60, 80], "content": ""},
        {"label": "chart", "bbox": [50, 50, 90, 150], "content": ""},
        {"label": "text", "bbox": [0, 0, 10, 10], "content": "x"},
    ]
    images = paddle_engine._cropImageBlocks(page, blocks, width=100, height=200)
    assert len(images) == 2
    decoded = Image.open(io.BytesIO(base64.b64decode(images[0]["image_b64"])))
    assert decoded.size == (50, 60)
    assert images[0]["label"] == "image"


def test_parse_page_caps_images_per_page(monkeypatch):
    from engines import paddle_engine
    many = [{"label": "image", "bbox": [0, 0, 10, 10], "content": ""}] * 40
    images = paddle_engine._cropImageBlocks(
        __import__("numpy").full((100, 100, 3), 255, dtype="uint8"), many,
        width=100, height=100,
    )
    assert len(images) == paddle_engine.MAX_PAGE_IMAGES
```

- [ ] **Step 2: RED**

Run: `cd docker/parse_engine && python -m pytest test_parse_engine.py -q -k "crop_image or caps_images"`
Expected: `AttributeError: module 'engines.paddle_engine' has no attribute '_cropImageBlocks'`。

- [ ] **Step 3: 实现**

`common.py`：

```python
@dataclass
class EngineResult:
    blocks: list[dict] = field(default_factory=list)
    images: list[dict] = field(default_factory=list)   # 批 4b：image/chart 裁剪
    perPage: list[dict] = field(default_factory=list)
    ms: int = 0
    warnings: list[str] = field(default_factory=list)
```

页循环改为兼容两种返回：

```python
            pageOutput = pool.submit(pageParseFn, pageBytes, pageNo, dpi).result(
                timeout=timeout
            )
            if isinstance(pageOutput, tuple):
                pageBlocks, pageImages = pageOutput
            else:
                pageBlocks, pageImages = pageOutput, []
```

在 `blocks.extend(pageBlocks)` 前 `images.extend(pageImages)`；`return EngineResult(blocks=blocks, images=images, ...)`。**注意**：空块页仍可能只有图片（扫描页纯图）——现有 `if not pageBlocks: failed` 分支要改为 `if not pageBlocks and not pageImages: failed`。

`paddle_engine.py`：

```python
MAX_PAGE_IMAGES = 30
MAX_IMAGE_BYTES = 2 * 1024 * 1024
_IMAGE_LABELS = {"image", "chart"}


def _cropImageBlocks(pageBgr, blocks: list[dict], *, width: float, height: float) -> list[dict]:
    """把 image/chart 版面块按 bbox 从页图裁剪为 PNG（批 4b）。"""
    import base64
    import io

    from PIL import Image

    crops: list[dict] = []
    if width <= 0 or height <= 0:
        return crops
    rgb = pageBgr[:, :, ::-1]
    for block in blocks:
        if len(crops) >= MAX_PAGE_IMAGES:
            break
        label = str(block.get("label") or "")
        if label not in _IMAGE_LABELS:
            continue
        bbox = block.get("bbox")
        if not bbox or len(bbox) != 4:
            continue
        x0, y0, x1, y1 = (float(v) for v in bbox)
        left, right = sorted((max(0, x0), min(width, x1)))
        top, bottom = sorted((max(0, y0), min(height, y1)))
        if right - left < 2 or bottom - top < 2:
            continue
        crop = Image.fromarray(rgb[int(top):int(bottom), int(left):int(right)])
        buffer = io.BytesIO()
        crop.save(buffer, format="PNG")
        data = buffer.getvalue()
        if len(data) > MAX_IMAGE_BYTES:
            continue
        crops.append({
            "page": None,  # 由调用方补页号
            "bbox": [left / width, top / height, right / width, bottom / height],
            "label": label,
            "image_b64": base64.b64encode(data).decode("ascii"),
        })
    return crops
```

`_parsePage` 改为：先收集 `rawBlocks`（含 image/chart，不再 skip），文本块照旧；返回 `(blocks, images)`：

```python
def _parsePage(pageBytes, page, dpi, lang, tables) -> tuple[list[dict], list[dict]]:
    image = _renderPage(pageBytes, dpi)
    ...
    rawBlocks = [b for b in parsing]
    images = _cropImageBlocks(image, rawBlocks, width=width, height=height)
    for item in images:
        item["page"] = page
    blocks = [...]  # 现有循环，跳过 image/chart 的文本处理
    return blocks, images
```

`docling_engine._parsePage` 末尾 `return blocks, []`（保持 tuple 契约）。

`main.py` 响应：

```python
    return {
        "blocks": result.blocks,
        "images": result.images,
        "perPage": result.perPage,
        "engine": request.engine,
        "ms": result.ms,
        "warnings": result.warnings,
    }
```

- [ ] **Step 4: GREEN**

Run: `cd docker/parse_engine && python -m pytest test_parse_engine.py -q`
Expected: 既有用例全绿 + 新增 2 个绿（若容器内才能跑旧用例，主机无依赖则只跑 `-k "crop_image or caps_images"` 并报告）。

- [ ] **Step 5: Commit**

```bash
git add docker/parse_engine/engines/common.py docker/parse_engine/engines/paddle_engine.py \
  docker/parse_engine/engines/docling_engine.py docker/parse_engine/main.py docker/parse_engine/test_parse_engine.py
git commit -m "feat(parse-engine): /parse 新增 images（paddle 裁剪 image/chart，上限 30/页/2MB）"
```

---

### Task 3: 提取器（pptx 图片/备注 + 独立图片分支 + 上传魔数）

**Files:**
- Modify: `backend/app/services/image_evidence_service.py`（先放 `ImageObject` 数据类 + 两个提取函数）
- Modify: `backend/app/services/pptx_adapter.py`
- Modify: `backend/app/services/document_parser.py`
- Modify: `backend/app/services/document_receive.py`
- Test: `backend/app/tests/integration/test_image_extractors.py`（新建）

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class ImageObject: pageNumber:int; objectOrdinal:int; bbox:list[float]|None; imageBytes:bytes; mime:str; sourceKind:str`
  - `extractPptxImages(content: bytes) -> list[ImageObject]`
  - `collectImages(*, content: bytes, mimeType: str, filename: str, sidecarImages: list[dict]) -> list[ImageObject]`
  - `_parsePptx` 备注：`slide.notes_slide.notes_text_frame.text` 非空 ⇒ 一个文本块（page=slideIndex）。
  - `parse_document` 图片分支返回 `[]`（文本层为空，OCR 由图片管线负责）。
  - `MAGIC_BYTES["image/png"]=b"\x89PNG\r\n\x1a\n"`、`MAGIC_BYTES["image/jpeg"]=b"\xff\xd8\xff"`。

- [ ] **Step 1: 写失败测试**

```python
# backend/app/tests/integration/test_image_extractors.py
"""批 4b T3：PPTX 图片/备注、独立图片文档、上传魔数。"""
from __future__ import annotations

import io

import pytest

from app.services.document_receive import assertMagicBytes
from app.services.image_evidence_service import (
    IMAGE_SOURCE_IMAGE_DOC, IMAGE_SOURCE_PPTX, collectImages, extractPptxImages,
)


def _pptxWithImage() -> bytes:
    from pptx import Presentation
    from pptx.util import Inches
    from PIL import Image

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    buffer = io.BytesIO()
    Image.new("RGB", (120, 80), (200, 30, 30)).save(buffer, format="PNG")
    buffer.seek(0)
    slide.shapes.add_picture(buffer, Inches(1), Inches(1), Inches(2), Inches(1))
    slide.notes_slide.notes_text_frame.text = "这是备注：检查扭矩"
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def test_pptx_images_and_notes_extracted():
    images = extractPptxImages(_pptxWithImage())
    assert len(images) == 1
    assert images[0].sourceKind == IMAGE_SOURCE_PPTX
    assert images[0].pageNumber == 1
    assert images[0].mime == "image/png"

    # 备注走文本块（由 _parsePptx 产出）
    from app.tests.docx_adapter_probe import parsePptxForTest
    blocks = parsePptxForTest(_pptxWithImage())
    assert any("这是备注" in b.text for b in blocks)


def test_standalone_image_document_collects_single_object():
    from PIL import Image
    buffer = io.BytesIO()
    Image.new("RGB", (100, 100), (0, 0, 0)).save(buffer, format="JPEG")
    images = collectImages(
        content=buffer.getvalue(), mimeType="image/jpeg",
        filename="scan.jpg", sidecarImages=[],
    )
    assert len(images) == 1
    assert images[0].sourceKind == IMAGE_SOURCE_IMAGE_DOC
    assert images[0].pageNumber == 1


def test_sidecar_images_are_decoded_and_marked_pdf():
    images = collectImages(
        content=b"%PDF-1.4", mimeType="application/pdf", filename="a.pdf",
        sidecarImages=[{"page": 3, "bbox": [0.1, 0.2, 0.3, 0.4], "label": "chart",
                        "image_b64": "aGVsbG8="}],
    )
    assert len(images) == 1
    assert (images[0].pageNumber, images[0].sourceKind) == (3, "pdf_page")
    assert images[0].imageBytes == b"hello"


def test_forged_image_suffix_rejected():
    with pytest.raises(Exception):
        assertMagicBytes(b"not-an-image", "image/png")
```

（`docx_adapter_probe` 是测试专用薄封装：见 Step 3，避免测试直接 import 私有函数与惰性再导出的复杂度。）

- [ ] **Step 2: RED**

Run: `.venv/bin/python -m pytest app/tests/integration/test_image_extractors.py -q -p no:randomly`
Expected: `ModuleNotFoundError: app.services.image_evidence_service`。

- [ ] **Step 3: 实现**

新增 `image_evidence_service.py` 顶部：

```python
"""图片对象通用管线（批 4b）：提取 → 去重/预算/OCR/存储 → 产块 → 落表。"""
from __future__ import annotations

import base64
import logging
from dataclasses import dataclass, field

from app.infrastructure.object_storage import putSourceObject
from app.services.document_parser import TextBlock
from app.services.parse_engine_client import (
    EngineUnavailableError,
    OcrImageError,
    ocrImage,
)

logger = logging.getLogger(__name__)

IMAGE_SOURCE_PPTX = "pptx"
IMAGE_SOURCE_PDF_PAGE = "pdf_page"
IMAGE_SOURCE_IMAGE_DOC = "image_doc"
_PNG_MIME = "image/png"
_JPEG_MIME = "image/jpeg"


@dataclass(frozen=True)
class ImageObject:
    pageNumber: int
    objectOrdinal: int
    bbox: list[float] | None
    imageBytes: bytes
    mime: str
    sourceKind: str


def extractPptxImages(content: bytes) -> list[ImageObject]:
    """PPTX 图片 shape → ImageObject（按 shape 顺序；备注由 _parsePptx 产文本块）。"""
    import io

    from pptx import Presentation

    prs = Presentation(io.BytesIO(content))
    objects: list[ImageObject] = []
    for slideIndex, slide in enumerate(prs.slides, start=1):
        ordinal = 0
        for shape in slide.shapes:
            if getattr(shape, "shape_type", None) is None:
                continue
            if not hasattr(shape, "image"):
                continue
            ordinal += 1
            blob = shape.image.blob
            ext = (shape.image.ext or "png").lower()
            objects.append(ImageObject(
                pageNumber=slideIndex, objectOrdinal=ordinal, bbox=None,
                imageBytes=blob, mime=f"image/{'jpeg' if ext in ('jpg','jpeg') else ext}",
                sourceKind=IMAGE_SOURCE_PPTX,
            ))
    return objects


def collectImages(
    *, content: bytes, mimeType: str, filename: str,
    sidecarImages: list[dict],
) -> list[ImageObject]:
    """三来源汇总：PDF 用 sidecar images；PPTX 走 python-pptx；独立图片整图。"""
    if mimeType == "application/pdf" or filename.lower().endswith(".pdf"):
        objects: list[ImageObject] = []
        for ordinal, item in enumerate(sidecarImages or [], start=1):
            try:
                raw = base64.b64decode(item.get("image_b64") or "", validate=True)
            except Exception:  # noqa: BLE001 —— 坏条目跳过，不毁文档
                logger.warning("sidecar image b64 非法，跳过 page=%s", item.get("page"))
                continue
            if not raw:
                continue
            objects.append(ImageObject(
                pageNumber=int(item.get("page") or 1),
                objectOrdinal=ordinal, bbox=item.get("bbox"),
                imageBytes=raw, mime=_PNG_MIME,
                sourceKind=IMAGE_SOURCE_PDF_PAGE,
            ))
        return objects
    if mimeType == "application/vnd.openxmlformats-officedocument.presentationml.presentation" \
            or filename.lower().endswith(".pptx"):
        return extractPptxImages(content)
    if mimeType in (_PNG_MIME, _JPEG_MIME) or filename.lower().endswith((".png", ".jpg", ".jpeg")):
        return [ImageObject(
            pageNumber=1, objectOrdinal=1, bbox=None, imageBytes=content,
            mime=mimeType if mimeType in (_PNG_MIME, _JPEG_MIME) else _PNG_MIME,
            sourceKind=IMAGE_SOURCE_IMAGE_DOC,
        )]
    return []
```

`pptx_adapter`：正文循环里图片 shape 无 `has_text_frame` ⇒ 已被 `_shapeText` 跳过；新增备注块：

```python
        if getattr(slide, "has_notes_slide", False):
            notesFrame = slide.notes_slide.notes_text_frame
            notesText = (notesFrame.text or "").strip() if notesFrame else ""
            if notesText:
                blocks.append(
                    _pptxBlock(
                        f"[备注] {notesText}", pageNumber=slideIndex,
                        sectionName=sectionName, sectionPath=sectionPath,
                        paragraphNo=paragraphNo,
                    )
                )
                paragraphNo += 1
```

（放在该页标题/正文/表格之后；`sectionPath` 已定义。）

`document_parser.parse_document` 在 pptx 分支之后加：

```python
    if mime_type in ("image/png", "image/jpeg") or ext in ("png", "jpg", "jpeg"):
        # 图片文档没有文本层；OCR 文本由 image_evidence_service 产块。
        return []
```

注意 pptx 分支在此之前已 `return`，调整顺序确保 `ext` 变量在作用域内。

`document_receive.MAGIC_BYTES` 追加：

```python
    "image/png": b"\x89PNG\r\n\x1a\n",
    "image/jpeg": b"\xff\xd8\xff",
```

测试辅助模块 `backend/app/tests/docx_adapter_probe.py`（**测试专用**，避免直接碰惰性导出）：

```python
"""测试薄封装：拿到 document_parser 惰性再导出的 _parsePptx。"""
from __future__ import annotations


def parsePptxForTest(content: bytes):
    from app.services import document_parser

    return document_parser._parsePptx(content)
```

- [ ] **Step 4: GREEN**

Run: `.venv/bin/python -m pytest app/tests/integration/test_image_extractors.py -q -p no:randomly`
Expected: 4 passed。

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/image_evidence_service.py backend/app/services/pptx_adapter.py \
  backend/app/services/document_parser.py backend/app/services/document_receive.py \
  backend/app/tests/docx_adapter_probe.py backend/app/tests/integration/test_image_extractors.py
git commit -m "feat(image): PPTX 图片/备注、独立图片文档、png/jpeg 魔数校验"
```

---

### Task 4: 通用图片证据服务（去重/尺寸/预算/OCR/存储/产块/落表）

**Files:**
- Modify: `backend/app/services/image_evidence_service.py`
- Test: `backend/app/tests/integration/test_image_evidence_service.py`（新建）

**Interfaces:**
- Produces:
  - `MAX_OCR_IMAGES_PER_DOC = 50`、`MIN_IMAGE_EDGE_PX = 64`
  - `@dataclass(frozen=True) class ImagePlacement`（待落库行）与 `ImageProcessingResult(blocks: list[TextBlock], placements: list[ImagePlacement])`
  - `async def processImages(*, images: list[ImageObject], settings) -> ImageProcessingResult`（OCR/存储/产块；**不落表**）
  - `async def persistImageObjects(session_factory, *, parseRunId: int, placements: list[ImagePlacement]) -> int`（落表 + 按 locator 回填 block_id）
  - 块 locator 约定：`{"imageSourceKind":..., "imageOrdinal":..., "imageSha256":...}`；`block_type="image"`，`text="[OCR] " + ocrText`。
- Consumes: `ocrImage`/`OcrImageError`/`EngineUnavailableError`（`parse_engine_client`）、`putSourceObject`（`object_storage`）、`TextBlock`。

- [ ] **Step 1: 写失败测试**

```python
# backend/app/tests/integration/test_image_evidence_service.py
"""批 4b T4：预算/去重/失败语义 + 落表 block_id 回填（真实 PG，OCR 用 monkeypatch）。"""
from __future__ import annotations

import io
import uuid

import pytest
from PIL import Image
from sqlalchemy import select

from app.domain.document_pipeline_models import DocumentBlock
from app.services import image_evidence_service as svc


def _png(size=(120, 80), color=(10, 20, 30)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


class _Settings:
    parseEngineUrl = "http://sidecar"
    parsePageTimeoutS = 20.0


@pytest.fixture
def factory(client):
    from app.infrastructure import database as dbModule

    return dbModule.getSessionFactory()


@pytest.fixture()
def ocrStub(monkeypatch):
    calls: list[bytes] = []

    async def _fakeOcr(imageBytes, *, url, timeoutS, transport=None):
        calls.append(imageBytes)
        return "识别文字"

    monkeypatch.setattr(svc, "ocrImage", _fakeOcr)
    monkeypatch.setattr(svc, "putSourceObject", lambda key, data, mime: key)
    return calls


async def test_dedupe_ocr_once_and_one_block_per_placement(ocrStub):
    png = _png()
    objects = [
        svc.ImageObject(1, 1, None, png, "image/png", "pptx"),
        svc.ImageObject(2, 1, None, png, "image/png", "pptx"),
    ]
    result = await svc.processImages(images=objects, settings=_Settings())
    assert len(ocrStub) == 1
    assert len(result.blocks) == 2
    assert all("识别文字" in b.text for b in result.blocks)
    assert len(result.placements) == 2


async def test_small_image_is_skipped_without_ocr(ocrStub):
    tiny = _png(size=(32, 32))
    result = await svc.processImages(
        images=[svc.ImageObject(1, 1, None, tiny, "image/png", "pptx")],
        settings=_Settings(),
    )
    assert ocrStub == []
    assert result.blocks == []
    assert result.placements[0].ocrStatus == "SKIPPED"
    assert result.placements[0].ocrSkipReason == "too_small"


async def test_budget_caps_ocr_calls(ocrStub, monkeypatch):
    monkeypatch.setattr(svc, "MAX_OCR_IMAGES_PER_DOC", 2)
    objects = [
        svc.ImageObject(1, i, None, _png(color=(i, i, i)), "image/png", "pptx")
        for i in range(1, 5)
    ]
    result = await svc.processImages(images=objects, settings=_Settings())
    assert len(ocrStub) == 2
    skipped = [p for p in result.placements if p.ocrStatus == "SKIPPED"]
    assert {p.ocrSkipReason for p in skipped} == {"budget"}


async def test_engine_unavailable_circuit_breaks(monkeypatch):
    from app.services.parse_engine_client import EngineUnavailableError

    async def _down(*_a, **_k):
        raise EngineUnavailableError("down")

    monkeypatch.setattr(svc, "ocrImage", _down)
    monkeypatch.setattr(svc, "putSourceObject", lambda key, data, mime: key)
    objects = [svc.ImageObject(1, i, None, _png(color=(i, i, i)), "image/png", "pptx")
               for i in range(1, 4)]
    result = await svc.processImages(images=objects, settings=_Settings())
    assert len(result.blocks) == 0
    assert {p.ocrStatus for p in result.placements} == {"SKIPPED"}
    assert {p.ocrSkipReason for p in result.placements} == {"engine_unavailable"}


async def test_persist_links_block_id_by_locator(client, factory):
    # 造 version/run + 一个图片块（模拟 processImages 产物落盘后的 block 行）
    from app.domain.document_pipeline_models import DocumentParseRun, DocumentVersion
    from app.domain.models import DocumentCatalog

    async with factory() as s:
        catalog = DocumentCatalog(document_id=f"DOC-P-{uuid.uuid4().hex[:8]}",
                                  document_name="x", document_type="OTHER")
        s.add(catalog); await s.flush()
        version = DocumentVersion(catalog_id=catalog.id, version_no=1,
                                  version_label="v1.0", source_key="s3://x",
                                  sha256=uuid.uuid4().hex + uuid.uuid4().hex[:32],
                                  mime_type="application/pdf", file_size=1,
                                  created_by="seed", status="PUBLISHED")
        s.add(version); await s.flush()
        run = DocumentParseRun(version_id=version.id, run_no=1,
                               parser_name="text-blocks", parser_config_hash="h",
                               schema_version=1, quality_status="READY")
        s.add(run); await s.flush()
        s.add(DocumentBlock(
            parse_run_id=run.id, block_no=1, block_id="b_1_0001",
            block_type="image", text="[OCR] 识别文字", original_text="[OCR] 识别文字",
            locator={"page": 1, "imageOrdinal": 1, "imageSha256": "f" * 64},
        ))
        await s.commit()
        runId, versionId = run.id, version.id

    placement = svc.ImagePlacement(
        pageNumber=1, objectOrdinal=1, sourceKind="pptx", bbox=None,
        mediaKey="media/f.png", mediaSha256="f" * 64, mediaSize=10,
        mediaMime="image/png", ocrText="识别文字", ocrStatus="DONE",
        ocrSkipReason=None,
    )
    written = await svc.persistImageObjects(
        factory, parseRunId=runId, versionId=versionId, placements=[placement],
    )
    assert written == 1
    async with factory() as s:
        from app.domain.document_image_models import DocumentImageObject
        row = (await s.execute(select(DocumentImageObject))).scalars().one()
        assert row.block_id == "b_1_0001"
```

（`factory` 用 `dbModule.getSessionFactory()`，与 `test_delete_document_relations.py` 同形。）

- [ ] **Step 2: RED**

Run: `.venv/bin/python -m pytest app/tests/integration/test_image_evidence_service.py -q -p no:randomly`
Expected: `AttributeError: module ... has no attribute 'processImages'`。

- [ ] **Step 3: 实现**

```python
MAX_OCR_IMAGES_PER_DOC = 50
MIN_IMAGE_EDGE_PX = 64
_OCR_PREFIX = "[OCR] "
_MEDIA_PREFIX = "media"
_MIME_EXT = {"image/png": "png", "image/jpeg": "jpg"}


@dataclass(frozen=True)
class ImagePlacement:
    pageNumber: int
    objectOrdinal: int
    sourceKind: str
    bbox: list[float] | None
    mediaKey: str | None
    mediaSha256: str
    mediaSize: int
    mediaMime: str
    ocrText: str | None
    ocrStatus: str
    ocrSkipReason: str | None


@dataclass(frozen=True)
class ImageProcessingResult:
    blocks: list = field(default_factory=list)       # TextBlock
    placements: list = field(default_factory=list)   # ImagePlacement


def _sha256(data: bytes) -> str:
    import hashlib

    return hashlib.sha256(data).hexdigest()


def _edgeSize(data: bytes) -> tuple[int, int] | None:
    import io

    from PIL import Image

    try:
        with Image.open(io.BytesIO(data)) as image:
            return image.size
    except Exception:  # noqa: BLE001 —— 坏图按跳过处理
        return None


def _storeMedia(data: bytes, mime: str, sha: str) -> str | None:
    ext = _MIME_EXT.get(mime, "bin")
    key = f"{_MEDIA_PREFIX}/{sha}.{ext}"
    try:
        putSourceObject(key, data, mime)
        return key
    except Exception as exc:  # noqa: BLE001 —— 存储失败不毁证据
        logger.warning("图片对象存储失败（sha=%s）：%r", sha, exc)
        return None


async def processImages(*, images: list[ImageObject], settings) -> ImageProcessingResult:
    """去重 OCR + 预算 + 存储 + 产块；不落表（落表在 persistImageObjects）。"""
    blocks: list = []
    placements: list[ImagePlacement] = []
    ocrBySha: dict[str, str | None] = {}
    ocrCalls = 0
    engineDown = False
    engineConfigured = bool(getattr(settings, "parseEngineUrl", ""))

    for obj in images:
        sha = _sha256(obj.imageBytes)
        dims = _edgeSize(obj.imageBytes)
        mediaKey = _storeMedia(obj.imageBytes, obj.mime, sha)
        status, reason, text = "DONE", None, None

        if not engineConfigured:
            status, reason = "SKIPPED", "no_engine"
        elif dims is not None and min(dims) < MIN_IMAGE_EDGE_PX:
            status, reason = "SKIPPED", "too_small"
        elif engineDown:
            status, reason = "SKIPPED", "engine_unavailable"
        elif sha in ocrBySha:
            text = ocrBySha[sha]
        elif ocrCalls >= MAX_OCR_IMAGES_PER_DOC:
            status, reason = "SKIPPED", "budget"
        else:
            ocrCalls += 1
            try:
                text = await ocrImage(
                    obj.imageBytes, url=settings.parseEngineUrl,
                    timeoutS=settings.parsePageTimeoutS,
                )
                ocrBySha[sha] = text
            except EngineUnavailableError as exc:
                engineDown = True
                status, reason = "SKIPPED", "engine_unavailable"
                logger.warning("图片 OCR 引擎不可达，熔断剩余图片：%r", exc)
            except OcrImageError as exc:
                status, reason = "FAILED", "ocr_failed"
                logger.warning("图片 OCR 失败（sha=%s）：%r", sha, exc)
            except Exception as exc:  # noqa: BLE001 —— OCR 失败不毁文档
                status, reason = "FAILED", "ocr_failed"
                logger.warning("图片 OCR 异常（sha=%s）：%r", sha, exc)

        if status == "DONE" and text:
            blocks.append(TextBlock(
                text=_OCR_PREFIX + text,
                page_number=obj.pageNumber,
                section_name=None,
                paragraph_no=None,
                block_type="image",
                bbox=tuple(obj.bbox) if obj.bbox else None,
                locator={
                    "imageSourceKind": obj.sourceKind,
                    "imageOrdinal": obj.objectOrdinal,
                    "imageSha256": sha,
                },
            ))
        placements.append(ImagePlacement(
            pageNumber=obj.pageNumber, objectOrdinal=obj.objectOrdinal,
            sourceKind=obj.sourceKind, bbox=obj.bbox, mediaKey=mediaKey,
            mediaSha256=sha, mediaSize=len(obj.imageBytes), mediaMime=obj.mime,
            ocrText=text if status == "DONE" else None,
            ocrStatus=status, ocrSkipReason=reason,
        ))
    return ImageProcessingResult(blocks=blocks, placements=placements)


async def persistImageObjects(session_factory, *, parseRunId: int,
                              versionId: int, placements: list[ImagePlacement]) -> int:
    """落表；按 (page, imageOrdinal) 从块 locator 回填 block_id。"""
    from sqlalchemy import select

    from app.domain.document_image_models import DocumentImageObject
    from app.domain.document_pipeline_models import DocumentBlock

    if not placements:
        return 0
    async with session_factory() as session:
        rows = (await session.execute(
            select(DocumentBlock.block_id, DocumentBlock.locator).where(
                DocumentBlock.parse_run_id == parseRunId,
                DocumentBlock.block_type == "image",
            )
        )).all()
        blockByPlacement = {}
        for blockId, locator in rows:
            if not isinstance(locator, dict):
                continue
            key = (locator.get("page"), locator.get("imageOrdinal"))
            blockByPlacement[key] = blockId
        for item in placements:
            session.add(DocumentImageObject(
                version_id=versionId, parse_run_id=parseRunId,
                block_id=blockByPlacement.get((item.pageNumber, item.objectOrdinal)),
                page_number=item.pageNumber, object_ordinal=item.objectOrdinal,
                source_kind=item.sourceKind, bbox=item.bbox,
                media_key=item.mediaKey, media_sha256=item.mediaSha256,
                media_size=item.mediaSize, media_mime=item.mediaMime,
                ocr_text=item.ocrText, ocr_status=item.ocrStatus,
                ocr_skip_reason=item.ocrSkipReason,
            ))
        await session.commit()
        return len(placements)
```

⚠️ import 修正：`TextBlock` 来自 `app.services.document_parser`（计划里写对了，代码块内注释是提醒，落地时删除注释行）。

- [ ] **Step 4: GREEN**

Run: `.venv/bin/python -m pytest app/tests/integration/test_image_evidence_service.py -q -p no:randomly`
Expected: 5 passed。

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/image_evidence_service.py backend/app/tests/integration/test_image_evidence_service.py
git commit -m "feat(image): 通用图片证据服务（去重/预算/熔断/OCR/存储/产块/落表）"
```

---

### Task 5: Worker + 同步路径接入（两条路径同一服务）

**Files:**
- Modify: `backend/app/workers/document_worker.py`（`_executePipeline`）
- Modify: `backend/app/services/rag_service.py`（`ingestDocument`）
- Modify: `backend/app/services/document_sync_index_service.py`（透传 + 落表）
- Test: `backend/app/tests/integration/test_image_pipeline_wiring.py`（新建，同步路径）
- Test: `backend/app/tests/integration/test_document_worker.py`（追加 Worker 失败不阻塞用例）

**Interfaces:**
- Worker 顺序：`parsePdfRouted` → `markBoilerplate` → `expandTableRows` → **图片管线**（`collectImages` + `processImages`）→ 空块检查（`blocks` 或图片块至少一个非空）→ `_persistParseRun` → `persistImageObjects` → 既有索引链。
- 同步：`rag_service.ingestDocument` 在 parse 后、空块检查前跑同一管线；`runSyncChainForCatalog` 增加参数 `imagePlacements: list`，`persistSyncParseRun` 后调 `persistImageObjects`；失败只 warning。
- 边界：同步路径的 PDF **不走 sidecar**（既有架构，`parse_document` 只抽文字层）⇒ 扫描页图片对象仅 Worker 路径产生；PPTX/独立图片两条路径都覆盖。

- [ ] **Step 1: 写失败测试**

新建 `backend/app/tests/integration/test_image_pipeline_wiring.py`（同步路径）：

```python
"""批 4b T5：同步路径接图片管线（真实 PG；OCR/存储/embedding/Milvus 打桩）。"""
from __future__ import annotations

import io
import uuid

import pytest
from PIL import Image

pytestmark = pytest.mark.integration
ADMIN = {"X-User-Id": "img-sync-admin", "X-User-Roles": "admin"}


class _FakeEmbedding:
    async def generateEmbedding(self, text: str) -> list[float]:
        return [0.1, 0.2]


def _png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (120, 80), (1, 2, 3)).save(buffer, format="PNG")
    return buffer.getvalue()


async def test_sync_ingest_standalone_image_produces_image_block_and_row(
    client, monkeypatch
):
    from app.infrastructure import database as dbModule
    from app.services import image_evidence_service as svc
    import app.services.rag_service as ragModule
    import app.services.document_sync_index_service as syncModule

    async def _fakeOcr(imageBytes, *, url, timeoutS, transport=None):
        return "图里的字：安全帽"

    monkeypatch.setattr(svc, "ocrImage", _fakeOcr)
    monkeypatch.setattr(svc, "putSourceObject", lambda key, data, mime: key)
    monkeypatch.setattr(ragModule, "_getEmbeddingService", lambda: _FakeEmbedding())
    monkeypatch.setattr(ragModule, "insertDocumentChunks", lambda records: None)
    monkeypatch.setattr(ragModule, "putSourceObject",
                        lambda key, data, mime: f"s3://{key}")
    # v2 真链外部世界（发布链对账）打桩：本用例只断言图片块/行落库。
    import app.infrastructure.milvus_client as milvusModule
    import app.services.document_index_publish_service as publishModule
    monkeypatch.setattr(milvusModule, "insertDocumentChunksV2",
                        lambda records: len(records))
    monkeypatch.setattr(milvusModule, "queryDocumentChunksV2", lambda expr, **kw: [])
    monkeypatch.setattr(publishModule, "RECONCILE_ATTEMPTS", 1)

    documentId = f"DOC-IMG-E2E-{uuid.uuid4().hex[:8]}"
    resp = await client.post(
        "/api/v1/documents/upload",
        params={"documentType": "OTHER", "documentId": documentId},
        files={"file": ("scan.png", _png(), "image/png")},
        headers=ADMIN,
    )
    assert resp.status_code == 201, resp.text

    from sqlalchemy import select
    from app.domain.document_image_models import DocumentImageObject
    from app.domain.document_pipeline_models import DocumentBlock
    async with dbModule.getSessionFactory()() as s:
        images = (await s.execute(select(DocumentImageObject))).scalars().all()
        assert len(images) == 1 and images[0].ocr_text == "图里的字：安全帽"
        assert images[0].block_id is not None
        blocks = (await s.execute(
            select(DocumentBlock).where(DocumentBlock.block_type == "image")
        )).scalars().all()
        assert len(blocks) == 1 and "安全帽" in blocks[0].text
```

在既有 `backend/app/tests/integration/test_document_worker.py` **追加**（复用该文件既有 helper，不复制造数逻辑）：

```python
async def test_worker_image_pipeline_failure_does_not_fail_document(
    sessionFactory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """图片管线炸了 ⇒ 文档仍 SUCCEEDED（不阻塞主流程）。"""
    from app.services import image_evidence_service as imageModule

    catalogId, _versionId = await _seedVersionedCatalog(sessionFactory)
    jobId = await _addJob(sessionFactory, catalogId)
    _stubPipelineDeps(monkeypatch, [])

    def _boom(**_kwargs):
        raise RuntimeError("image pipeline exploded")

    monkeypatch.setattr(imageModule, "collectImages", _boom)
    result = await runOnce(sessionFactory, workerId="worker-image-down")

    assert result == "succeeded"
    assert (await _loadJob(sessionFactory, jobId)).state == "SUCCEEDED"
```

- [ ] **Step 2: RED**

Run: `.venv/bin/python -m pytest app/tests/integration/test_image_pipeline_wiring.py app/tests/integration/test_document_worker.py::test_worker_image_pipeline_failure_does_not_fail_document -q -p no:randomly`
Expected: 同步用例 RED（png 上传 400/422 或图片对象 0）；Worker 用例以同步用例的 RED 为准（若 Worker 用例一开始就绿，说明它没驱动到图片代码——在实现后确认 `collectImages` 确实被调用一次）。

- [ ] **Step 3: 实现**

Worker（`_executePipeline`，`expandTableRows` 之后）：

```python
    # 批 4b：图片对象管线（PPTX 图片 / PDF 扫描页 / 独立图片）。
    from app.services.image_evidence_service import (
        collectImages, persistImageObjects, processImages,
    )

    imagePlacements: list = []
    try:
        imageObjects = collectImages(
            content=content, mimeType=snapshot["mime_type"], filename=filename,
            sidecarImages=list(getattr(routed, "images", []) or []),
        )
        imageResult = await processImages(images=imageObjects, settings=getSettings())
        blocks = [*blocks, *imageResult.blocks]
        imagePlacements = imageResult.placements
    except Exception:  # noqa: BLE001 —— 图片链路失败不阻塞管线
        logger.warning("图片对象管线失败（文档继续）：%s", filename, exc_info=True)
```

空块检查改为：

```python
    if not blocks:
        raise ValueError(f"文档解析结果为空：{filename}")
```

（图片块已并入 `blocks` ⇒ 纯图片文档非空。）

`_persistParseRun` 返回后：

```python
        try:
            if imagePlacements and snapshot["version_id"] is not None:
                await persistImageObjects(
                    session_factory, parseRunId=parseRun.id,
                    versionId=snapshot["version_id"], placements=imagePlacements,
                )
        except Exception:  # noqa: BLE001 —— 落表失败不阻塞索引
            logger.warning("图片对象落表失败（文档继续）", exc_info=True)
```

`parse_engine_client` / `document_parser_routing`：

```python
# EnginePageResult 增加 images 属性（__slots__ 同步）
# RoutedParseResult 增加 images: list[dict] = field(default_factory=list)
```

`parsePages` 从响应取 `data.get("images") or []`（**旧 sidecar 无字段 ⇒ 空列表**），逐项校验 `page` 为 int、`image_b64` 为 str，非法条目丢弃 + warning。

`rag_service.ingestDocument`（parse 后）：

```python
        from app.services.image_evidence_service import (
            collectImages, processImages,
        )
        imagePlacements: list = []
        try:
            imageObjects = collectImages(
                content=content, mimeType=mime_type, filename=filename,
                sidecarImages=[],
            )
            imageResult = await processImages(
                images=imageObjects, settings=getSettings(),
            )
            blocks = [*blocks, *imageResult.blocks]
            imagePlacements = imageResult.placements
        except Exception:  # noqa: BLE001
            logger.warning("同步路径图片管线失败（文档继续）", exc_info=True)
```

透传给 `runSyncChainForCatalog(..., imagePlacements=imagePlacements)`；其中 `persistSyncParseRun` 后：

```python
        if imagePlacements:
            from app.services.image_evidence_service import persistImageObjects
            try:
                await persistImageObjects(
                    sessionFactory, parseRunId=parseRunId,
                    versionId=versionId, placements=imagePlacements,
                )
            except Exception:  # noqa: BLE001
                logger.warning("同步路径图片对象落表失败（文档继续）", exc_info=True)
```

- [ ] **Step 4: GREEN + 回归**

```bash
.venv/bin/python -m pytest app/tests/integration/test_image_pipeline_wiring.py \
  app/tests/integration/test_document_worker.py \
  app/tests/integration/test_document_sync_index.py -q -p no:randomly
```
（`test_document_sync_index.py` 若文件名不同先 glob 定位；Expected: 全绿，既有上传/真链不回归。）

- [ ] **Step 5: Commit**

```bash
git add backend/app/workers/document_worker.py backend/app/services/rag_service.py \
  backend/app/services/document_sync_index_service.py backend/app/services/parse_engine_client.py \
  backend/app/services/document_parser_routing.py backend/app/tests/integration/test_image_pipeline_wiring.py
git commit -m "feat(image): Worker 与同步路径接入图片管线（失败不阻塞，逐字一致）"
```

---

### Task 6: 只读图片端点 + 前端「含图」

**Files:**
- Modify: `backend/app/api/v1/documents.py`（`GET /{documentKey}/images`）
- Modify: `backend/app/domain/schemas.py`（`DocumentImageObjectRead`）
- Test: `backend/app/tests/integration/test_document_images_api.py`（新建）
- Modify: `frontend/src/api/document.ts`、`frontend/src/types/document.ts`、
  `frontend/src/components/documents/DocumentQaCitationList.tsx`
- Test: `frontend/src/tests/DocumentQaCitationImage.test.tsx`（新建）

**Interfaces:**
- `GET /api/v1/documents/{documentKey}/images?versionId=&blockIds=a,b` ⇒ `{"images":[{id,pageNumber,bbox,mediaUrl,ocrText,sourceKind}]}`；ACL 同 `/source`（密级闸 → catalog 归属强校验）；`mediaUrl=/api/v1/documents/{documentKey}/images/{imageId}/file`（Bearer 保护，前端走 fetch→blob）。
- `fetchDocumentImages(documentKey, versionId?, blockIds?)`。
- 引用卡片：`citation.blockIds` 与图片对象 blockIds 交集非空 ⇒ 显示「含图」徽标，点击打开原图（blob）。

- [ ] **Step 1: 写失败测试**

```python
# backend/app/tests/integration/test_document_images_api.py
"""批 4b T6：图片只读端点（ACL / 跨文档 versionId / 非图片块空）。"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.domain.document_image_models import DocumentImageObject
from app.domain.document_pipeline_models import DocumentBlock, DocumentParseRun, DocumentVersion
from app.domain.models import DocumentCatalog

pytestmark = pytest.mark.integration
ADMIN = {"X-User-Id": "img-admin", "X-User-Roles": "admin"}


async def _seed(factory, *, blockId: str | None):
    async with factory() as s:
        catalog = DocumentCatalog(
            document_id=f"DOC-API-{uuid.uuid4().hex[:8]}", document_name="x.pdf",
            document_type="OTHER", security_level="L1",
        )
        s.add(catalog); await s.flush()
        version = DocumentVersion(
            catalog_id=catalog.id, version_no=1, version_label="v1.0",
            source_key="s3://x.pdf", sha256=uuid.uuid4().hex + uuid.uuid4().hex[:32],
            mime_type="application/pdf", file_size=1, created_by="seed",
            status="PUBLISHED",
        )
        s.add(version); await s.flush()
        run = DocumentParseRun(version_id=version.id, run_no=1,
                               parser_name="text-blocks", parser_config_hash="h",
                               schema_version=1, quality_status="READY")
        s.add(run); await s.flush()
        if blockId:
            s.add(DocumentBlock(parse_run_id=run.id, block_no=1, block_id=blockId,
                                block_type="image", text="[OCR] x", original_text="[OCR] x",
                                locator={"page": 1, "imageOrdinal": 1}))
        s.add(DocumentImageObject(
            version_id=version.id, parse_run_id=run.id, block_id=blockId,
            page_number=1, object_ordinal=1, source_kind="pdf_page",
            media_key="media/x.png", media_sha256="e" * 64, media_size=10,
            media_mime="image/png", ocr_text="图中文字", ocr_status="DONE",
        ))
        await s.commit()
        return catalog.document_id, version.id, blockId


@pytest.fixture
def factory(client):
    from app.infrastructure import database as dbModule
    return dbModule.getSessionFactory()


async def test_images_by_block_ids(factory, client):
    documentId, versionId, blockId = await _seed(factory, blockId="b_1_0001")
    resp = await client.get(
        f"/api/v1/documents/{documentId}/images?versionId={versionId}&blockIds={blockId}",
        headers=ADMIN,
    )
    assert resp.status_code == 200, resp.text
    rows = resp.json()["images"]
    assert len(rows) == 1 and rows[0]["ocrText"] == "图中文字"


async def test_non_image_block_returns_empty(factory, client):
    documentId, versionId, _ = await _seed(factory, blockId="b_1_0001")
    resp = await client.get(
        f"/api/v1/documents/{documentId}/images?versionId={versionId}&blockIds=b_9_9999",
        headers=ADMIN,
    )
    assert resp.status_code == 200 and resp.json()["images"] == []


async def test_cross_document_version_rejected(factory, client):
    documentId, _, blockId = await _seed(factory, blockId="b_1_0001")
    otherDocId, otherVersionId, _ = await _seed(factory, blockId=None)
    resp = await client.get(
        f"/api/v1/documents/{documentId}/images?versionId={otherVersionId}&blockIds={blockId}",
        headers=ADMIN,
    )
    assert resp.status_code == 404
```

- [ ] **Step 2: RED**

Run: `.venv/bin/python -m pytest app/tests/integration/test_document_images_api.py -q -p no:randomly`
Expected: 404（路由不存在）。

- [ ] **Step 3: 实现**

`schemas.py`：

```python
class DocumentImageObjectRead(CamelModel):
    id: int
    page_number: int
    source_kind: str
    bbox: list[float] | None = None
    ocr_text: str | None = None
    media_url: str | None = None


class DocumentImageListRead(CamelModel):
    images: list[DocumentImageObjectRead] = []
```

`documents.py`（紧邻 `/source` 路由；双注册已覆盖，因 documents.router 两处都挂）：

```python
@router.get("/{documentKey}/images", response_model=DocumentImageListRead)
async def listDocumentImages(
    documentKey: str,
    versionId: int | None = Query(default=None, alias="versionId"),
    blockIds: str | None = Query(default=None, alias="blockIds"),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
    _user=Depends(getCurrentUser),
) -> DocumentImageListRead:
    """按版本 + 块链取图片对象（引用卡片「含图」用）。ACL 与 /source 同口径。"""
    from app.domain.document_image_models import DocumentImageObject

    item = await _resolveDocument(session, documentKey, service, _user)
    version = await _resolveImageVersion(session, item, versionId)
    wanted = [b for b in (blockIds or "").split(",") if b]
    stmt = select(DocumentImageObject).where(
        DocumentImageObject.version_id == version.id
    )
    if wanted:
        stmt = stmt.where(DocumentImageObject.block_id.in_(wanted))
    rows = (await session.execute(stmt.order_by(DocumentImageObject.id))).scalars().all()
    return DocumentImageListRead(images=[
        DocumentImageObjectRead(
            id=row.id, page_number=row.page_number, source_kind=row.source_kind,
            bbox=row.bbox, ocr_text=row.ocr_text,
            media_url=(f"/api/v1/documents/{documentKey}/images/{row.id}/file"
                       if row.media_key else None),
        )
        for row in rows
    ])
```

实现细节（与 `/source` 同口径）：

```python
async def _resolveImageVersion(
    session: AsyncSession, catalog: Any, versionId: int | None
) -> Any:
    """图片对象所属版本：不传 ⇒ catalog 当前发布版本；传了 ⇒ 强制 catalog 归属。"""
    from app.domain.document_pipeline_models import DocumentVersion

    if versionId is None:
        if catalog.published_version_id is None:
            raise NotFoundError(f"文档 {catalog.document_id} 没有发布版本")
        version = await session.get(DocumentVersion, catalog.published_version_id)
    else:
        version = (await session.execute(
            select(DocumentVersion).where(
                DocumentVersion.id == versionId,
                DocumentVersion.catalog_id == catalog.id,
            )
        )).scalars().first()
    if version is None:
        raise NotFoundError(f"版本 {versionId} 不属于该文档或不存存在")
    return version


@router.get("/{documentKey}/images/{imageId}/file")
async def downloadDocumentImage(
    documentKey: str,
    imageId: int,
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
    _user=Depends(getCurrentUser),
) -> Response:
    """图片对象原图（Bearer 保护；前端 fetch→blob 打开）。"""
    from app.domain.document_image_models import DocumentImageObject
    from app.infrastructure.object_storage import ObjectStorageError, getSourceObject

    catalog = await _resolveDocument(session, documentKey, service, _user)
    row = await session.get(DocumentImageObject, imageId)
    if row is None:
        raise NotFoundError(f"图片对象 {imageId} 不存在")
    version = await _resolveImageVersion(session, catalog, row.version_id)
    if version.id != row.version_id or row.media_key is None:
        raise NotFoundError(f"图片对象 {imageId} 不存在")
    try:
        content = getSourceObject(row.media_key)
    except ObjectStorageError as exc:
        raise HTTPException(status_code=503, detail="图片存储不可用") from exc
    return Response(
        content=content,
        media_type=row.media_mime or "application/octet-stream",
        headers={"Cache-Control": "private, no-store",
                 "X-Content-Type-Options": "nosniff"},
    )
```

⚠️ 路由注册顺序：`/images/{imageId}/file` 与 `/images` 都必须放在 `/{documentKey}`（str 通配）**之前**，与 `/source`、`/preview` 同一段；否则会被 `/{documentKey}` 吞掉。`_resolveImageVersion(session, catalog, row.version_id)` 用「按 catalog 归属解析」双重校验（传 row.version_id 即校验归属）。

前端：

```ts
// api/document.ts
export interface DocumentImageObject {
  id: number; pageNumber: number; sourceKind: string;
  bbox: number[] | null; ocrText: string | null; mediaUrl: string | null;
}
export async function fetchDocumentImages(
  documentKey: string, versionId?: number, blockIds?: string[],
): Promise<DocumentImageObject[]> {
  const res = await httpClient.get(`/documents/${documentKey}/images`, {
    params: { ...(versionId !== undefined ? { versionId } : {}),
              ...(blockIds?.length ? { blockIds: blockIds.join(",") } : {}) },
  });
  return res.data.images;
}
export async function fetchImageBlob(url: string): Promise<string> {
  const res = await httpClient.get(url, { responseType: "blob" });
  return URL.createObjectURL(res.data as Blob);
}
```

`DocumentQaCitationList.tsx`（关键逻辑）：

```tsx
const [images, setImages] = useState<DocumentImageObject[]>([]);

useEffect(() => {
  let cancelled = false;
  const blockIds = citation.blockIds ?? [];
  if (!citation.documentId || blockIds.length === 0) return;
  void fetchDocumentImages(citation.documentId, citation.versionId ?? undefined, blockIds)
    .then((rows) => { if (!cancelled) setImages(rows); })
    .catch(() => { if (!cancelled) setImages([]); });
  return () => { cancelled = true; };
}, [citation.documentId, citation.versionId, citation.blockIds]);

const openImage = async (image: DocumentImageObject) => {
  if (!image.mediaUrl) return;
  const url = await fetchImageBlob(image.mediaUrl);
  window.open(url, "_blank", "noopener");
};

// 渲染：images.length > 0 时
// <Tag color="blue">{t("documents.citation.hasImage")} · {images[0].pageNumber}</Tag>
// <Button size="small" onClick={() => void openImage(images[0])}>{t("documents.citation.openImage")}</Button>
```

测试 `frontend/src/tests/DocumentQaCitationImage.test.tsx`（mock `fetchDocumentImages` + `fetchImageBlob`）：

```tsx
it("blockIds 命中图片块时显示含图并打开原图", async () => {
  fetchDocumentImagesMock.mockResolvedValue([
    { id: 1, pageNumber: 2, sourceKind: "pdf_page", bbox: null,
      ocrText: "图", mediaUrl: "/api/v1/documents/D1/images/1/file" },
  ]);
  render(<DocumentQaCitationList citations={[{ id: 1, documentId: "D1",
    versionId: 7, blockIds: ["b_1_0003"], chunkText: "t", score: 0.9 }]} />);
  expect(await screen.findByText(/含图/)).toBeInTheDocument();
  fireEvent.click(screen.getByText("打开原图"));
  await waitFor(() => expect(fetchImageBlobMock).toHaveBeenCalledWith(
    "/api/v1/documents/D1/images/1/file"));
});
```

i18n 双语键：`documents.citation.hasImage`（含图 / Contains image）、`documents.citation.openImage`（打开原图 / Open image）。

- [ ] **Step 4: GREEN**

```bash
.venv/bin/python -m pytest app/tests/integration/test_document_images_api.py -q -p no:randomly
cd ../frontend && npx vitest run src/tests/DocumentQaCitationImage.test.tsx && npx tsc --noEmit
```

- [ ] **Step 5: Commit**

```bash
git add backend/app/api/v1/documents.py backend/app/domain/schemas.py \
  backend/app/tests/integration/test_document_images_api.py \
  frontend/src/api/document.ts frontend/src/types/document.ts \
  frontend/src/components/documents/DocumentQaCitationList.tsx \
  frontend/src/tests/DocumentQaCitationImage.test.tsx frontend/src/i18n/zh-CN.ts frontend/src/i18n/en-US.ts
git commit -m "feat(image): 图片只读端点 + 引用卡片「含图」打开原图"
```

---

### Task 7: 端到端验证 + 收口

**Files:**
- 验证无代码；Modify: `Harness/wiki/document-pipeline.md`、
  `Harness/changes/2026-12-05-batch4b-multimodal/summary.md`、MEMORY

- [ ] **Step 1: 后端回归（串行单进程）**

```bash
pgrep -fl pytest
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd' \
TEST_NEO4J_URI='bolt://localhost:7688' \
.venv/bin/python -m pytest \
  app/tests/integration/test_document_image_migration.py \
  app/tests/integration/test_image_extractors.py \
  app/tests/integration/test_image_evidence_service.py \
  app/tests/integration/test_image_pipeline_wiring.py \
  app/tests/integration/test_document_images_api.py \
  app/tests/integration/test_document_catalog_api.py \
  app/tests/integration/test_document_worker.py \
  app/tests/integration/test_document_versions_api.py -q -p no:randomly
```
Expected: 全绿，除 catalog 2 基线红。

- [ ] **Step 2: 前端全量 + ruff**

```bash
cd frontend && npx vitest run && npx tsc --noEmit
cd ../backend && .venv/bin/ruff check $(git diff --name-only main...HEAD -- 'backend/**/*.py' | sed 's#^backend/##')
```
Expected: 前端全绿；ruff 改动文件零净新增（既有债除外）。

- [ ] **Step 3: 容器冒烟（真栈）**

按批 4a 手法：`docker compose -f docker/docker-compose.yml build backend frontend` +
重建 `qa-parse-engine`（**本批改了 sidecar**）+ `docker tag qa-system-backend:latest qa-backend:offline`
+ `--profile document up -d --no-deps --force-recreate backend document-worker frontend parse-engine`
+ `docker exec qa-backend alembic upgrade head`。

冒烟内容：上传 ① 含图 PPTX（图片 + 备注）② 扫描 PDF（无文字层，sidecar 产 image 块）③ 独立 png；
断言：三类 `document_image_object` 行与 MinIO 媒体齐备、OCR 文本入库 → QA 问到图里的字 → 引用带
页号且「含图」可打开原图 → 删文档后 DB 零残留、MinIO 媒体保留。

- [ ] **Step 4: A5 回归**

`cd backend && DOCUMENT_VECTOR_COLLECTION=v2 .venv/bin/python -m scripts.eval.run_eval --run --corpus-only`
Expected: 五项指标逐项等于基线（0.9877/1.0/0.9839/1.0/1.0）。

- [ ] **Step 5: 文档收口 + Commit**

`Harness/wiki/document-pipeline.md` 新增「交付 4 批 4b」节；`Harness/changes/2026-12-05-batch4b-multimodal/summary.md`
9 段；MEMORY 新增批 4b 条目。

```bash
git add Harness/wiki/document-pipeline.md Harness/changes/2026-12-05-batch4b-multimodal \
  backend/scripts/eval/results/<本次归档>.json
git commit -m "docs(image): 批 4b 收口——多模态验证回填"
```

---

## 验证清单

- [ ] 图片对象表：CHECK 负例（source_kind/ocr_status）、唯一键、ORM⇄迁移对称、`alembic check` 零新增 diff
- [ ] sidecar：image/chart 裁剪 PNG、每页 ≤30、单图 ≤2MB、旧后端忽略新字段
- [ ] 提取器：PPTX 图片/备注、独立 png/jpeg、伪后缀 400
- [ ] 预算：同图 OCR 1 次、短边 <64px 跳过、每文档 ≤50、引擎不可达熔断一次
- [ ] 失败不阻塞：OCR/存储/提取异常 ⇒ job 仍 SUCCEEDED
- [ ] 落块/检索：`block_type='image'` + locator page/ordinal；v2 检索命中 ⇒ 引用带 pageNumber/blockIds
- [ ] 同步路径与 Worker 产物逐字一致
- [ ] 删除：图片对象行 0；MinIO 媒体保留；他人文档不受影响
- [ ] 只读端点：ACL 三档 / 跨文档 versionId 404 / 非图片块空
- [ ] 前端：「含图」+ 打开原图
- [ ] A5 不退步；前端全量绿；ruff 净新增 0

## 关键陷阱（写给实现者）

1. **`block_type` CHECK 是 ORM⇄迁移双向对称**：`document_pipeline_models.BLOCK_TYPE_CHECK` 与迁移 0193 必须逐字一致，否则 `alembic check` 或 `test_orm_check_constraints` 红。
2. **块 id 由 `persistParseRun` 按列表序生成**（`b_{runNo}_{blockNo:04d}`）⇒ 图片落表**不要自己拼 id**，按块 locator `(page, imageOrdinal)` 回查 `block_id`。
3. **纯图片文档没有文本块**：Worker/同步路径的空块检查必须在图片块并入**之后**；否则 image_doc 恒 422/失败。
4. **同步路径必须接**：只接 Worker ⇒ 同步上传（A5 语料同路径）的图片文档在 v2 态不可见（批 3b 踩过）。
5. **sidecar 连接级失败熔断、单图失败继续**：两者语义不同，别写成同一条 except。
6. **媒体对象不删**：`deleteDocument` 只删 DB 行；MinIO `media/` 是内容寻址共享资产（与 sources/ 同姿态）。
7. **旧 sidecar 兼容**：`images` 缺失 ⇒ 空列表，不得 500。
8. **测试环境**：跑 pytest 前先 `pgrep -fl pytest`；同库并发 TRUNCATE 会制造幻影失败（僵尸 pytest 事故）。
9. **不要跑真 OCR 模型**：sidecar 单测 monkeypatch pipeline；后端测试 monkeypatch `ocrImage`/`putSourceObject`。
10. **A5 语料**：本批不改检索语义，A5 只回归不退步；不要 purge/seed（沿用批 3b 后的干净语料）。
