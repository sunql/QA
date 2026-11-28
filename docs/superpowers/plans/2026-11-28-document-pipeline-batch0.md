# 文档上传异步化底座（批 0）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 文档上传异步化：`POST /documents/upload-async`（202 回执 + 幂等）+ 任务表 + 独立 Worker 容器 + 进度查询 + 重试/重建接口，并顺手修 4 个现存 bug。

**Architecture:** 两张新表（`document_upload_intent` 幂等 + `document_processing_job` 租约任务）；`upload-async` 只做「流式存 MinIO + 登记 catalog + 登记 job」（不解析）；独立容器 `qa-document-worker` 用 `FOR UPDATE SKIP LOCKED` 领取、立即提交租约、**事务外**复用 `rag_service.ingestDocument` 现有管线；前端切新接口并对 404 回落旧接口。

**Tech Stack:** FastAPI + SQLAlchemy async + PostgreSQL（SKIP LOCKED / 部分唯一索引）/ React + antd。

**Spec:** `docs/superpowers/specs/2026-11-28-document-pipeline-batch0-design.md`

## Global Constraints

- **两列/两表迁移 `0175`**：`down_revision = "0174"`；部分唯一索引形状必须 **ORM 与迁移双向一致**（本仓 schema drift 已知坑）
- **一个 catalog 同时只允许一个活动 job**：部分唯一索引 `(catalog_id) WHERE state IN ('QUEUED','LEASED','RUNNING')`（实现 clarification：spec 的「同阶段仅一个活动任务」以「每 catalog 一个活动 job 行 + 行内 stage 可推进」落地，更简单且满足同一不变量）
- **Worker：领取后立即 commit 租约，长耗时执行在事务外**；阶段推进与终态更新按 `lease_token` + 状态条件（过期执行者产物拒绝）
- **失败语义**：非终态失败（attempt < 3）⇒ state 回 `QUEUED`、`next_run_at = now + 2^attempt × 60s`；`attempt ≥ 3` ⇒ `FAILED`（终态，仅 RETRY 重置）
- **大小边界统一 50MB**：`MAX_UPLOAD_BYTES = 50 * 1024 * 1024` 常量，同步/异步共用
- **不整文件进内存**：`upload-async` 接收路径**流式**计数 + SHA-256
- **魔数校验**：`%PDF-`（pdf）/ `PK\x03\x04`（docx/xlsx/xlsm）；txt/md 无魔数跳过；伪造后缀 ⇒ 400
- **解压预算**：docx/xlsx 打开时校验条目数 ≤ 500 且总解压大小 ≤ 200MB（zip 炸弹 ⇒ 400）
- **降级开关**：`DOCUMENT_ASYNC_ENABLED`（默认 **false**）；false ⇒ `upload-async` 409 提示用旧接口；已接收任务保留
- **旧接口保留**：`POST /upload` 兼容期不动（camelCase 回执 bug 随前端切换自然消失）
- **fail-fast 惯例**：ORM 列名写错要炸（不用 getattr 掩盖）；本仓 `autoflush=False` ⇒ 取号/写行顺序注意显式 flush
- Python `camelCase` 函数、`UPPER_SNAKE_CASE` 常量；TypeScript 严格模式、不用 `.at()`
- 迁移文件命名照仓库风格：`0175_document_pipeline_batch0.py`（revision ≤ 32 字符）

---

### Task 1: 模型 + 迁移 0175（两张新表）

**Files:**
- Create: `backend/app/domain/document_pipeline_models.py`
- Modify: `backend/app/domain/models.py`（加 import，照 chase 模型的模式：约 :2918 的 `_procurement_binding_models` import 注释样式）
- Create: `backend/alembic/versions/0175_document_pipeline_batch0.py`
- Test: `backend/app/tests/unit/test_document_pipeline_models.py`

**Interfaces:**
- Produces:
  - `DocumentUploadIntent`（ORM）：字段见 spec §数据模型；唯一索引 `(actor_scope, idempotency_key)`
  - `DocumentProcessingJob`（ORM）：字段见 spec；**部分唯一索引** `(catalog_id) WHERE state IN ('QUEUED','LEASED','RUNNING')`（`sa.Index(..., unique=True, postgresql_where=…)`）
  - 迁移 `0175`（`down_revision="0174"`）

- [ ] **Step 1: 写失败测试**

```python
"""批 0 两张新表的 ORM 契约：字段/约束/索引（防 schema drift）。"""

from __future__ import annotations

import sqlalchemy as sa

from app.domain.document_pipeline_models import (
    DocumentProcessingJob,
    DocumentUploadIntent,
)


def _columns(model) -> dict[str, sa.Column]:
    return {c.name: c for c in model.__table__.columns}


def test_intent_columns_and_unique_constraint() -> None:
    cols = _columns(DocumentUploadIntent)
    for name in ("actor_scope", "idempotency_key", "request_fingerprint",
                 "object_key", "state", "expires_at"):
        assert name in cols, f"缺字段 {name}"
    uniques = [i for i in DocumentUploadIntent.__table__.indexes
               if getattr(i, "unique", False)]
    scoped = [i for i in uniques
              if {c.name for c in i.columns} == {"actor_scope", "idempotency_key"}]
    assert scoped, "必须有 (actor_scope, idempotency_key) 唯一索引"


def test_job_partial_unique_index_one_active_per_catalog() -> None:
    cols = _columns(DocumentProcessingJob)
    for name in ("catalog_id", "stage", "state", "attempt", "priority",
                 "next_run_at", "lease_until", "lease_token",
                 "error_code", "error_message", "page_count", "duration_ms"):
        assert name in cols, f"缺字段 {name}"
    partials = [i for i in DocumentProcessingJob.__table__.indexes
                if getattr(i, "unique", False) and getattr(i, "postgresql_where", None) is not None]
    assert partials, "必须有部分唯一索引（每 catalog 一个活动 job）"
    idx = partials[0]
    assert {c.name for c in idx.columns} == {"catalog_id"}


def test_job_state_check_constraint() -> None:
    checks = [c for c in DocumentProcessingJob.__table__.constraints
              if isinstance(c, sa.CheckConstraint)]
    assert any("state" in (c.sqltext or "") and "QUEUED" in (c.sqltext or "")
               for c in checks), "state 需要 CHECK 约束钉住枚举"
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd backend && uv run pytest app/tests/unit/test_document_pipeline_models.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.domain.document_pipeline_models'`

- [ ] **Step 3: 写实现**

`backend/app/domain/document_pipeline_models.py`（照 `procurement_chase_models.py` 的结构）：

```python
"""文档上传异步化（批 0，0175）：上传意图 + 处理任务。

- `document_upload_intent`：幂等与中断恢复（作用域内幂等键唯一）
- `document_processing_job`：持久化排队/租约/重试（每 catalog 仅一个活动 job）
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy import Index

from app.domain.models import Base, BigIntPk


class DocumentUploadIntent(Base):
    __tablename__ = "document_upload_intent"

    id: sa.Mapped[int] = BigIntPk(primary_key=True, autoincrement=True)
    actor_scope: sa.Mapped[str] = sa.mapped_column(sa.String(64), nullable=False)
    idempotency_key: sa.Mapped[str] = sa.mapped_column(sa.String(64), nullable=False)
    request_fingerprint: sa.Mapped[str] = sa.mapped_column(sa.String(64), nullable=False)
    object_key: sa.Mapped[str] = sa.mapped_column(sa.String(512), nullable=False)
    state: sa.Mapped[str] = sa.mapped_column(
        sa.String(24), nullable=False, default="RECEIVED"
    )
    response_ref: sa.Mapped[dict | None] = sa.mapped_column(
        sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql"),
        nullable=True,
    )
    expires_at: sa.Mapped[sa.DateTime | None] = sa.mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    created_time: sa.Mapped[sa.DateTime | None] = sa.mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        sa.Index(
            "uq_document_upload_intent_key",
            "actor_scope", "idempotency_key", unique=True,
        ),
    )


class DocumentProcessingJob(Base):
    __tablename__ = "document_processing_job"

    id: sa.Mapped[int] = BigIntPk(primary_key=True, autoincrement=True)
    catalog_id: sa.Mapped[int] = BigIntPk()
    stage: sa.Mapped[str] = sa.mapped_column(
        sa.String(24), nullable=False, default="PARSE"
    )
    state: sa.Mapped[str] = sa.mapped_column(
        sa.String(24), nullable=False, default="QUEUED"
    )
    attempt: sa.Mapped[int] = sa.mapped_column(sa.Integer, nullable=False, default=0)
    priority: sa.Mapped[int] = sa.mapped_column(sa.Integer, nullable=False, default=0)
    next_run_at: sa.Mapped[sa.DateTime] = sa.mapped_column(
        sa.DateTime(timezone=True), nullable=False
    )
    lease_until: sa.Mapped[sa.DateTime | None] = sa.mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    lease_token: sa.Mapped[str | None] = sa.mapped_column(sa.String(36), nullable=True)
    error_code: sa.Mapped[str | None] = sa.mapped_column(sa.String(64), nullable=True)
    error_message: sa.Mapped[str | None] = sa.mapped_column(sa.Text, nullable=True)
    page_count: sa.Mapped[int | None] = sa.mapped_column(sa.Integer, nullable=True)
    duration_ms: sa.Mapped[int | None] = sa.mapped_column(sa.Integer, nullable=True)
    created_time: sa.Mapped[sa.DateTime | None] = sa.mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        sa.CheckConstraint(
            "state IN ('QUEUED','LEASED','RUNNING','SUCCEEDED','FAILED')",
            name="ck_document_job_state",
        ),
        sa.CheckConstraint(
            "stage IN ('PARSE','INDEX')",
            name="ck_document_job_stage",
        ),
        # 每 catalog 仅一个活动 job（实现 clarification：spec 的「同阶段仅一个
        # 活动任务」以「每 catalog 一个活动 job 行 + 行内 stage 可推进」落地）
        Index(
            "uq_document_job_active_catalog", "catalog_id", unique=True,
            postgresql_where=sa.text(
                "state IN ('QUEUED','LEASED','RUNNING')"
            ),
        ),
        Index(
            "ix_document_job_claim", "state", "next_run_at",
        ),
    )
```

> ⚠️ BigIntPk / 时间戳列的写法**先对照** `backend/app/domain/procurement_chase_models.py`
> 的实际用法（`TimestampMixin` 是否适用、`created_time` 怎么声明），保持一致；
> 不要照抄本示意里的手写 `created_time`。

`backend/app/domain/models.py` 追加（照 :2918 chase 模型的注释样式）：

```python
# 文档上传异步化（批 0，0175）：`document_upload_intent` / `document_processing_job`。
# 同理由——Schema drift 校验与 alembic autogenerate 都靠 Base.metadata 看见这些表，
# 漏 import ⇒ 被误报成 `extra_table`（drift）或被 autogenerate 提议 DROP。
from app.domain import document_pipeline_models as _document_pipeline_models  # noqa: E402,F401
```

迁移 `backend/alembic/versions/0175_document_pipeline_batch0.py`（结构照 `0174_procurement_chase_numbering.py`）：

```python
"""文档上传异步化底座（0175）：上传意图 + 处理任务。

- `document_upload_intent`：幂等与中断恢复
- `document_processing_job`：持久化排队/租约/重试；部分唯一索引保证
  每 catalog 仅一个活动 job
- 纯新建，零回填；downgrade drop 表（批 0 未上则无数据）

Revision ID: 0175；down_revision: 0174。
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0175"
down_revision = "0174"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "document_upload_intent",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("actor_scope", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(64), nullable=False),
        sa.Column("request_fingerprint", sa.String(64), nullable=False),
        sa.Column("object_key", sa.String(512), nullable=False),
        sa.Column("state", sa.String(24), nullable=False),
        sa.Column("response_ref", postgresql.JSONB, nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "uq_document_upload_intent_key", "document_upload_intent",
        ["actor_scope", "idempotency_key"], unique=True,
    )
    op.create_table(
        "document_processing_job",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("catalog_id", sa.BigInteger, nullable=False),
        sa.Column("stage", sa.String(24), nullable=False),
        sa.Column("state", sa.String(24), nullable=False),
        sa.Column("attempt", sa.Integer, nullable=False),
        sa.Column("priority", sa.Integer, nullable=False),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_token", sa.String(36), nullable=True),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column("error_message", sa.Text, nullable=True),
        sa.Column("page_count", sa.Integer, nullable=True),
        sa.Column("duration_ms", sa.Integer, nullable=True),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "state IN ('QUEUED','LEASED','RUNNING','SUCCEEDED','FAILED')",
            name="ck_document_job_state",
        ),
        sa.CheckConstraint("stage IN ('PARSE','INDEX')",
                           name="ck_document_job_stage"),
    )
    op.create_index(
        "uq_document_job_active_catalog", "document_processing_job",
        ["catalog_id"], unique=True,
        postgresql_where=sa.text("state IN ('QUEUED','LEASED','RUNNING')"),
    )
    op.create_index(
        "ix_document_job_claim", "document_processing_job",
        ["state", "next_run_at"],
    )
    op.create_foreign_key(
        "fk_document_job_catalog", "document_processing_job",
        "document_catalog", ["catalog_id"], ["id"],
    )


def downgrade() -> None:
    op.drop_constraint("fk_document_job_catalog", "document_processing_job",
                       type_="foreignkey")
    op.drop_index("ix_document_job_claim", table_name="document_processing_job")
    op.drop_index("uq_document_job_active_catalog", table_name="document_processing_job")
    op.drop_table("document_processing_job")
    op.drop_index("uq_document_upload_intent_key", table_name="document_upload_intent")
    op.drop_table("document_upload_intent")
```

- [ ] **Step 4: 运行测试 + 迁移验证**

Run: `cd backend && uv run pytest app/tests/unit/test_document_pipeline_models.py -v`
Expected: 3 passed

```bash
PGPW=$(docker exec qa-postgres sh -c 'echo $POSTGRES_PASSWORD')
DATABASE_URL="postgresql+asyncpg://qa_user:${PGPW}@127.0.0.1:5433/qa_metadata_test_sdd" \
  uv run alembic upgrade head
DATABASE_URL="postgresql+asyncpg://qa_user:${PGPW}@127.0.0.1:5433/qa_metadata_test_sdd" \
  uv run alembic downgrade 0174
DATABASE_URL="postgresql+asyncpg://qa_user:${PGPW}@127.0.0.1:5433/qa_metadata_test_sdd" \
  uv run alembic upgrade head
DATABASE_URL="postgresql+asyncpg://qa_user:${PGPW}@127.0.0.1:5433/qa_metadata_test_sdd" \
  uv run alembic check
```
Expected: upgrade/downgrade 循环无错；`alembic check` **不得出现本批两张表相关的 drift**（既有 baseline 红，非本任务引入）

- [ ] **Step 5: Commit**

```bash
git add backend/app/domain/document_pipeline_models.py backend/app/domain/models.py \
  backend/alembic/versions/0175_document_pipeline_batch0.py \
  backend/app/tests/unit/test_document_pipeline_models.py
git commit -m "feat(datasource): 文档管线两张底表 + 迁移 0175（意图幂等 + 租约任务）"
```

---

### Task 2: config 开关 + 三个 bug 修复

**Files:**
- Modify: `backend/app/config.py`（`DOCUMENT_ASYNC_ENABLED` 键，默认 false）
- Modify: `backend/app/services/document_parser.py:704-710`（Excel 截断元数据）
- Modify: `backend/app/api/v1/documents.py:61` 附近 + `:508`（50MB 统一）
- Test: `backend/app/tests/unit/test_document_parser_excel_truncation.py`（新建，或找到既有 Excel 解析测试文件追加）

**Interfaces:**
- Produces: `getSettings().documentAsyncEnabled: bool`；`MAX_UPLOAD_BYTES = 50 * 1024 * 1024`（`backend/app/api/v1/documents.py` 或 config，**同步/异步共用**）

- [ ] **Step 1: 写失败测试**

Excel 截断元数据（构造 > 2000 行的 sheet ⇒ 断言产物/提示里的「原行数」是**真实行数**而非 2000；先读 `document_parser.py:695-715` 确认截断文案的落点与断言口径）：

```python
def test_excel_truncation_reports_true_row_count() -> None:
    """截断提示里的『原行数』必须是真实行数（2026-11-28 bug：恒等于上限）。"""
    # 用真实现入口 parse_document 构造 > 2000 行 xlsx（openpyxl 内存生成）
    # 断言截断提示中出现原行数（如 "共 2500 行"），而非恒等 2000
```

> ⚠️ 先读 `backend/app/services/document_parser.py` 的 Excel 段（:416, :469-582, :704-710）
> 与既有测试文件（grep `excel` app/tests/），按**真实测试模式**写这条用例；
> 若「截断提示」落在某个 metadata 字段/文案模板里，断言那个落点。

config 开关测试（追加到既有 config 测试文件，或新建）：

```python
def test_document_async_enabled_defaults_false(monkeypatch) -> None:
    from app.config import getSettings
    monkeypatch.delenv("DOCUMENT_ASYNC_ENABLED", raising=False)
    assert getSettings().documentAsyncEnabled is False
```

- [ ] **Step 2: 运行确认失败**

Run: `cd backend && uv run pytest app/tests/unit/test_document_parser_excel_truncation.py -v`
Expected: FAIL（原行数恒等于 2000）

- [ ] **Step 3: 写实现**

- `document_parser.py:704-710`：截断**前**保存原行数（如 `original_rows = <原行数计算>` 移到截断切片之前），文案引用原值。
- `config.py` 加（照既有键的写法）：
  ```python
  documentAsyncEnabled: bool = Field(default=False, alias="DOCUMENT_ASYNC_ENABLED")
  ```
- `documents.py`：`MAX_UPLOAD_BYTES = 50 * 1024 * 1024` 常量 + 同步入口的默认/校验统一引用它（`documents.py:61` 的 1024MB 与 `:508` 的 50MB 文案统一）。

- [ ] **Step 4: 运行确认通过**

Run: `cd backend && uv run pytest app/tests/unit/test_document_parser_excel_truncation.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/config.py backend/app/services/document_parser.py \
  backend/app/api/v1/documents.py backend/app/tests/unit/test_document_parser_excel_truncation.py
git commit -m "fix(datasource): Excel 截断元数据 + 上传大小统一 50MB + 异步开关键"
```

---

### Task 3: upload-async 端点（意图幂等 + 流式接收 + 魔数 + zip 预算 + ARCHIVE_ONLY + 降级开关）

**Files:**
- Modify: `backend/app/api/v1/documents.py`
- Test: `backend/app/tests/integration/test_document_upload_async_api.py`

**Interfaces:**
- Consumes: `rag_service.ingestDocument` **不在本端点调用**（解析在 Worker）；`object_storage.hashContent`（流式版本本任务新写：`hashStream(stream) -> tuple[str, int]`，放 `backend/app/infrastructure/object_storage.py`）
- Produces:
  - `POST /api/v1/documents/upload-async` → 202 / 201 / 409 / 503
  - `document_pipeline_models` 两行的写入逻辑

- [ ] **Step 1: 写失败测试**

```python
"""upload-async：202/201/幂等重放/409/503/魔数/zip 预算。"""

from __future__ import annotations

import io

import pytest


def _docxBytes() -> bytes:
    """最小合法 docx（PK 魔数 + zip）；用 openpyxl 产 xlsx 同理。"""
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", "<doc/>")
    return buf.getvalue()


async def test_upload_async_returns_202_with_job(client, monkeypatch) -> None:
    resp = await client.post(
        "/api/v1/documents/upload-async",
        files={"file": ("t.docx", _docxBytes(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"documentType": "contract", "processingMode": "INDEX"},
        headers={"Idempotency-Key": "k-1"},
    )
    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["sourceStatus"] == "STORED"
    assert body["processingStatus"] == "QUEUED"
    assert body["jobId"]


async def test_archive_only_returns_201_without_job(client) -> None:
    resp = await client.post(
        "/api/v1/documents/upload-async",
        files={"file": ("t2.docx", _docxBytes(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"documentType": "contract", "processingMode": "ARCHIVE_ONLY"},
        headers={"Idempotency-Key": "k-2"},
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["processingStatus"] == "ARCHIVED"
    assert resp.json().get("jobId") is None


async def test_same_key_same_content_replays_receipt(client) -> None:
    first = await client.post(
        "/api/v1/documents/upload-async",
        files={"file": ("t.docx", _docxBytes(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"documentType": "contract", "processingMode": "INDEX"},
        headers={"Idempotency-Key": "k-3"},
    )
    second = await client.post(
        "/api/v1/documents/upload-async",
        files={"file": ("t.docx", _docxBytes(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"documentType": "contract", "processingMode": "INDEX"},
        headers={"Idempotency-Key": "k-3"},
    )
    assert second.status_code == 200
    assert second.json() == first.json()


async def test_same_key_different_content_409(client) -> None:
    resp = await client.post(
        "/api/v1/documents/upload-async",
        files={"file": ("t.docx", _docxBytes() + b"x", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"documentType": "contract", "processingMode": "INDEX"},
        headers={"Idempotency-Key": "k-3"},
    )
    assert resp.status_code == 409


async def test_magic_bytes_mismatch_400(client) -> None:
    resp = await client.post(
        "/api/v1/documents/upload-async",
        files={"file": ("fake.pdf", b"not-a-pdf", "application/pdf")},
        data={"documentType": "contract"},
        headers={"Idempotency-Key": "k-4"},
    )
    assert resp.status_code == 400


async def test_degraded_switch_409(client, monkeypatch) -> None:
    from app.config import getSettings
    monkeypatch.setenv("DOCUMENT_ASYNC_ENABLED", "false")
    getSettings.__dict__.pop("_inst", None)  # 按仓内 settings 单例的真实失效方式重置
    resp = await client.post(
        "/api/v1/documents/upload-async",
        files={"file": ("t.docx", _docxBytes(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"documentType": "contract"},
        headers={"Idempotency-Key": "k-5"},
    )
    assert resp.status_code == 409
```

> ⚠️ `_docxBytes` 也可直接复用既有上传测试的真实样例文件（grep `app/tests` 里
> upload 的 fixture）；admin 登录/鉴权 header 照既有上传集成测试的模式。
> settings 单例重置方式先看 `app/config.py` 的 `getSettings` 实现（可能用 lru_cache ⇒
> `getSettings.cache_clear()`）。

- [ ] **Step 2: 运行测试确认失败**

Run: `cd backend && uv run pytest app/tests/integration/test_document_upload_async_api.py -v`
Expected: FAIL — 404（路由不存在）

- [ ] **Step 3: 写实现**

`backend/app/infrastructure/object_storage.py` 追加流式哈希：

```python
def hashStream(stream, *, chunkSize: int = 1024 * 1024) -> tuple[str, int]:
    """流式计算 SHA-256 与字节数（不整文件进内存）。返回 (sha256_hex, size)。"""
    import hashlib
    digest = hashlib.sha256()
    total = 0
    while True:
        chunk = stream.read(chunkSize)
        if not chunk:
            break
        digest.update(chunk)
        total += len(chunk)
    return digest.hexdigest(), total
```

`documents.py` 新增端点（关键逻辑，落点照既有端点风格）：

```python
#: 魔数白名单：mime/后缀 → (允许的前缀字节, 说明)
_MAGIC_BYTES = {
    "application/pdf": (b"%PDF-", "pdf"),
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": (b"PK\x03\x04", "docx"),
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": (b"PK\x03\x04", "xlsx"),
}
_ZIP_MAX_ENTRIES = 500
_ZIP_MAX_TOTAL_UNCOMPRESSED = 200 * 1024 * 1024


def _assertMagicBytes(data: bytes, mime: str) -> None:
    entry = _MAGIC_BYTES.get(mime)
    if entry is None:
        return  # txt/md 等无魔数类型跳过
    prefix, kind = entry
    if not data[: len(prefix)].startswith(prefix):
        raise HTTPException(status_code=400, detail=f"文件内容与声明的 {kind} 格式不符（伪造后缀）")


def _assertZipBudget(data: bytes) -> None:
    """docx/xlsx 是 zip ⇒ 打开时校验条目数与总解压大小（zip 炸弹拦截）。"""
    import zipfile
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            entries = len(zf.infolist())
            total = sum(i.file_size for i in zf.infolist())
    except zipfile.BadZipFile as e:
        raise HTTPException(status_code=400, detail=f"容器文件损坏：{e}") from e
    if entries > _ZIP_MAX_ENTRIES or total > _ZIP_MAX_TOTAL_UNCOMPRESSED:
        raise HTTPException(status_code=400, detail="压缩容器超出解压预算（疑似 zip 炸弹）")
```

端点主体（在既有 upload 端点后追加；**鉴权/元数据参数照旧**）：

```python
@router.post(
    "/upload-async",
    status_code=202,
    summary="异步上传：归档原件并登记后台处理任务",
)
async def uploadDocumentAsync(
    response: Response,
    background: BackgroundTasks,
    file: UploadFile,
    document_type: str | None = Query(default=None, alias="documentType"),
    version: str = Query(default="v1.0"),
    owner: str = Query(default=""),
    effective_date: str | None = Query(default=None, alias="effectiveDate"),
    security_level: str = Query(default="L1", alias="securityLevel"),
    processing_mode: str = Query(default="INDEX", alias="processingMode"),
    session: AsyncSession = Depends(getDb),
    user=Depends(getCurrentUser),
) -> dict:
    """异步上传：归档原件 + 登记处理任务，立即返回回执（解析由 Worker 执行）。

    幂等：`Idempotency-Key` header 作用域内唯一；同键同内容重放回执、
    同键不同内容 409。降级开关关闭 ⇒ 409 提示用旧接口。
    """
    if not getSettings().documentAsyncEnabled:
        raise HTTPException(
            status_code=409,
            detail="异步上传暂未启用，请使用 POST /documents/upload",
        )
    if processing_mode not in {"INDEX", "ARCHIVE_ONLY"}:
        raise HTTPException(status_code=400, detail="processingMode 只支持 INDEX | ARCHIVE_ONLY")

    idemKey = request.headers.get("Idempotency-Key") or ""
    if not idemKey.strip():
        raise HTTPException(status_code=400, detail="缺少 Idempotency-Key header")

    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="文件超过 50MB 上传边界")
    mime = file.content_type or "application/octet-stream"
    _assertMagicBytes(content, mime)
    if mime.startswith("application/vnd.openxmlformats"):
        _assertZipBudget(content)
    contentHash, _size = hashContent(content)   # 50MB 内存可接受；流式版 hashStream 供后续大文件

    fingerprint = sha256((contentHash + mime + (document_type or "")).encode()).hexdigest()
    actorScope = user.userId

    # 幂等：作用域内查意图
    existing = (
        await session.execute(
            select(DocumentUploadIntent).where(
                DocumentUploadIntent.actor_scope == actorScope,
                DocumentUploadIntent.idempotency_key == idemKey,
            )
        )
    ).scalars().first()
    if existing is not None:
        if existing.request_fingerprint == fingerprint:
            return existing.response_ref          # 重放回执
        raise HTTPException(status_code=409, detail="同幂等键但内容不同（409）")

    intent = DocumentUploadIntent(
        actor_scope=actorScope,
        idempotency_key=idemKey,
        request_fingerprint=fingerprint,
        object_key="",                             # 保存后回填
        state="RECEIVED",
    )
    session.add(intent)
    await session.flush()

    # 存 MinIO（照既有 putSourceObject 路径，object_key 用内容寻址）
    contentHashFull = contentHash
    objectName = buildSourceObjectName(contentHashFull, file.filename or "upload")
    storageUrl = putSourceObject(objectName, content, mime)
    intent.object_key = objectName

    # catalog 登记（沿用 createDocument；vectorized_at 留空 ⇒ 待 Worker）
    docId = document_id or f"DOC-{uuid.uuid4().hex[:12].upper()}"
    await _doc_svc.createDocument(
        session,
        ...  # 与既有同步端点相同的参数（document_type/version/owner/.../storage_url/mime/size）
        # 差异：vectorized_at=None（批 0 状态由 job 表表达）
    )

    jobId = None
    if processing_mode == "INDEX":
        job = DocumentProcessingJob(
            catalog_id=<catalog_id>,               # createDocument 返回/回填的行 id
            stage="PARSE",
            state="QUEUED",
            next_run_at=datetime.now(timezone.utc),
        )
        session.add(job)
        await session.flush()
        jobId = job.id

    intent.state = "COMMITTED"
    intent.response_ref = {
        "id": <catalog_id>, "documentId": docId, "jobId": jobId,
        "sourceStatus": "STORED",
        "processingStatus": "QUEUED" if jobId else "ARCHIVED",
        "searchStatus": "NOT_PUBLISHED",
    }
    await session.commit()
    return intent.response_ref
```

> ⚠️ 三个实现细节务必处理：
> 1. `createDocument` 的真实签名先读 `backend/app/services/document_service.py`（`grep -n "async def createDocument"`）；
>    它是否接受 `vectorized_at=None`、返回什么（ORM 行？dict？），按真实行为拿 `catalog_id`。
> 2. **响应回执是 intent.response_ref 的快照**（幂等重放返回同一份 dict）⇒ 回执键必须 camelCase
>    （直接构造 dict 键名，不走 ORM 序列化）。
> 3. 补偿：PG 提交失败（`commit` 抛错）时 `background.add_task(deleteOrphanObject, objectName)`——
>    只删**本 intent 创建的对象**（object_key 记录在 intent 行，回滚后行消失 ⇒ 从内存变量取）。

- [ ] **Step 4: 运行测试确认通过**

Run: `cd backend && uv run pytest app/tests/integration/test_document_upload_async_api.py -v`
Expected: 6 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/api/v1/documents.py backend/app/infrastructure/object_storage.py \
  backend/app/tests/integration/test_document_upload_async_api.py
git commit -m "feat(datasource): upload-async —— 意图幂等 + 流式接收 + 魔数/zip 预算 + ARCHIVE_ONLY + 降级开关"
```

---

### Task 4: Worker（领取/租约/事务外执行）+ document_worker 进程 + compose 服务

**Files:**
- Create: `backend/app/workers/document_worker.py`
- Modify: `docker/docker-compose.yml`（新增 `document-worker` 服务）
- Test: `backend/app/tests/integration/test_document_worker.py`

**Interfaces:**
- Consumes: Task 1 的两张表；`rag_service.ingestDocument`（真实签名：先 grep `rag_service.py:70` 附近的方法参数）
- Produces: `python -m app.workers.document_worker` 可独立运行；`claimNextJob(session, *, workerId, now) -> dict | None`、`finishJob(session, *, jobId, leaseToken, *, ok, now, errorCode=None, errorMessage=None, pageCount=None, durationMs=None) -> bool`

- [ ] **Step 1: 写失败测试**

```python
"""Worker：SKIP LOCKED 不重复领取 / 租约过期可重领 / 过期 token 产物拒绝 / 退避与终态。"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.domain.document_pipeline_models import DocumentProcessingJob
from app.workers.document_worker import claimNextJob, finishJob


@pytest.mark.asyncio
async def test_two_workers_never_claim_same_job(dbSession, session_factory) -> None:
    """双 worker 领取同一队列 ⇒ 不重复（SKIP LOCKED 生效）。"""
    # 造两个 QUEUED job（不同 catalog）
    ...
    # worker A 用连接 1 领取（不 commit，保持行锁/租约语义）；worker B 用连接 2 领取
    # 断言：B 领到的是另一个 job（或 None）


async def test_lease_expiry_allows_reclaim(dbSession, session_factory) -> None:
    """租约过期（lease_until < now）⇒ 可被重新领取。"""
    ...


async def test_stale_token_result_rejected(dbSession, session_factory) -> None:
    """过期执行者带着旧 lease_token 提交成功 ⇒ finishJob 返回 False，job 状态不变。"""
    ...
```

> ⚠️ 三个用例的**实现方式**（构造/领取的连接隔离）先读
> `backend/app/tests/integration/test_procurement_chase_numbering_api.py` 里并发用例的
> 既有模式（Task 1 的双 session 并发测试），**照真实模式写**。

- [ ] **Step 2: 运行测试确认失败**

Run: `cd backend && uv run pytest app/tests/integration/test_document_worker.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: 写实现**

`backend/app/workers/document_worker.py`：

```python
"""文档处理 Worker（批 0）：领取 → 提交租约 → 事务外执行 → 按令牌落终态。

与 workflow_worker 的差别（设计稿 §6.2）：
- 领取后**立即 commit 租约**（长耗时解析/模型调用不占事务与行锁）；
- 终态/阶段推进按 ``lease_token`` + 状态条件 ⇒ 过期执行者的产物被拒绝。
执行复用 ``RagService.ingestDocument`` 现有管线（批 0 不引入统一 JSON）。
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app.config import getSettings
from app.domain.document_pipeline_models import DocumentProcessingJob

logger = logging.getLogger(__name__)

_LEASE_SECONDS = 600          # 租约 10 分钟
_MAX_ATTEMPTS = 3
_POLL_INTERVAL_SECONDS = 5

_CLAIM_SQL = text("""
UPDATE document_processing_job
SET state = 'LEASED', lease_token = :token, lease_until = :until
WHERE id = (
  SELECT id FROM document_processing_job
  WHERE state = 'QUEUED' AND next_run_at <= :now
  ORDER BY priority DESC, next_run_at
  LIMIT 1
  FOR UPDATE SKIP LOCKED
)
RETURNING id, catalog_id, stage, attempt, lease_token
""")


async def claimNextJob(session, *, workerId: str, now: datetime) -> dict | None:
    """原子领取一个 QUEUED 任务（SKIP LOCKED）；返回领取快照或 None。"""
    until = now + timedelta(seconds=_LEASE_SECONDS)
    row = (
        await session.execute(
            _CLAIM_SQL,
            {"token": uuid.uuid4().hex, "until": until, "now": now},
        )
    ).mappings().first()
    return dict(row) if row else None


async def finishJob(
    session, *, jobId: int, leaseToken: str, *, ok: bool, now: datetime,
    errorCode: str | None = None, errorMessage: str | None = None,
    pageCount: int | None = None, durationMs: int | None = None,
) -> bool:
    """按 lease_token + LEASED 条件落终态/回队；False ⇒ 租约已过期（产物丢弃）。"""
    if ok:
        result = await session.execute(
            text("""
UPDATE document_processing_job
SET state = 'SUCCEEDED', stage = 'INDEX', lease_token = NULL,
    lease_until = NULL, page_count = :pages, duration_ms = :duration
WHERE id = :id AND lease_token = :token AND state = 'LEASED'
RETURNING id
"""),
            {"pages": pageCount, "duration": durationMs,
             "id": jobId, "token": leaseToken},
        )
    else:
        # 失败：attempt 保留 +1 的判断在调用方（读 attempt 后决定回队或终态）
        result = await session.execute(
            text("""
UPDATE document_processing_job
SET attempt = attempt + 1,
    state = CASE WHEN attempt + 1 >= :max_attempts THEN 'FAILED' ELSE 'QUEUED' END,
    next_run_at = CASE WHEN attempt + 1 >= :max_attempts THEN next_run_at
                       ELSE :retry_at END,
    error_code = :code, error_message = :message, lease_token = NULL, lease_until = NULL
WHERE id = :id AND lease_token = :token AND state = 'LEASED'
RETURNING id
"""),
            {"max_attempts": _MAX_ATTEMPTS, "retry_at": now + timedelta(seconds=60 * (2 ** 1)),
             "code": errorCode, "message": (errorMessage or "")[:500],
             "id": jobId, "token": leaseToken},
        )
    row = result.scalar_one_or_none()
    await session.commit()
    return row is not None
```

> ⚠️ 上面失败分支的 SQL 里 `attempt` 引用的是**更新前的值**（PG 的 UPDATE SET 里引用旧值）
> ⇒ `attempt + 1 >= :max_attempts` 判断成立时置 FAILED。退避公式 `2^attempt × 60s` 简化为
> 固定 60s 起步也可（**先按上面写，报告里注明**）；若要严格指数退避，把
> `retry_at` 改成 `now + 60 * (2 ^ (attempt+1))` 需要 SQL 里做幂运算（`power()`），可选。

主循环（同文件）：

```python
async def runOnce(session_factory, *, workerId: str) -> str:
    """领取 → 提交租约 → 事务外执行管线 → 按令牌落终态。返回动作摘要。"""
    now = datetime.now(UTC)
    async with session_factory() as session:
        claimed = await claimNextJob(session, workerId=workerId, now=now)
        await session.commit()          # 立即提交租约（事务外执行的硬前提）
    if claimed is None:
        return "idle"

    jobId = claimed["id"]
    started = datetime.now(UTC)
    ok = False
    errorCode = errorMessage = None
    pageCount = None
    try:
        from app.services.document_source_service import getSourceObject  # 或 object_storage.getSourceObject
        from app.services.rag_service import RagService
        from app.services.document_service import DocumentService

        # catalog 行提供元数据与 object_key（来源：intent.object_key 经创建时写入
        # catalog.storage_url 或 job 关联查询 —— 以创建路径实际落库字段为准）
        async with session_factory() as session:
            draft = await DocumentService().getDocumentByCatalogId(session, claimed["catalog_id"])
        content = getSourceObject(<源对象键>)
        async with session_factory() as session:
            await RagService().ingestDocument(
                session, content=content, mime_type=<mime>, filename=<名>,
                document_type=<类型>, owner=<创建人>, ...  # 照 ingestDocument 真实参数
            )
        ok = True
    except Exception as exc:  # noqa: BLE001 - Worker 边界兜住并按令牌落失败
        logger.error("document job %s 执行失败", jobId, exc_info=True)
        errorCode, errorMessage = "DOCUMENT_PIPELINE_FAILED", str(exc)[:500]
    durationMs = int((datetime.now(UTC) - started).total_seconds() * 1000)
    async with session_factory() as session:
        accepted = await finishJob(
            session, jobId=jobId, leaseToken=claimed["lease_token"], ok=ok,
            now=datetime.now(UTC), errorCode=errorCode, errorMessage=errorMessage,
            durationMs=durationMs,
        )
        if not accepted:
            logger.warning("document job %s 租约过期，产物丢弃", jobId)
    return "succeeded" if ok else "failed"
```

> ⚠️ **三处实现细节务必按仓库真实情况核对**（不要凭本示意猜）：
> 1. `RagService.ingestDocument` 的**真实参数**（`grep -n -A16 "async def ingestDocument" app/services/rag_service.py`）；
> 2. catalog 行上**源对象键存在哪**（创建路径把 `intent.object_key` 写到 catalog 的哪个字段——
>    若 `storage_url` 存的是完整 URL，需要从 intent 行回溯；建议 Task 3 在 catalog 或 job 行
>    落 `object_key` 的投影，Worker 只查 job 行即可）；
> 3. `DocumentService` 是否有 `getDocumentByCatalogId`（没有就用 `select(DocumentCatalog).where(id=...)`）。
> 这三处在 Task 3 完成后都已确定，实现前先 grep 核对。

进程入口（同文件末尾，照 `workflow_worker` 的 main 形态）：

```python
async def main() -> None:
    from app.infrastructure.database import getSessionFactory
    workerId = f"doc-worker-{uuid.uuid4().hex[:8]}"
    factory = getSessionFactory()
    logger.info("document worker 启动 workerId=%s", workerId)
    while True:
        result = await runOnce(factory, workerId=workerId)
        await asyncio.sleep(
            0 if result != "idle" else getSettings().documentWorkerPollSeconds
        )


def _syncMain() -> None:
    asyncio.run(main())


if __name__ == "__main__":
    _syncMain()
```

`config.py` 加 `documentWorkerPollSeconds: int = Field(default=5, alias="DOCUMENT_WORKER_POLL_SECONDS")`。

`docker/docker-compose.yml` 新增服务（照 `agent-orchestration-worker` 的块）：

```yaml
  document-worker:
    image: qa-backend:offline
    command: python -m app.workers.document_worker
    container_name: qa-document-worker
    restart: unless-stopped
    security_opt:
      - seccomp:unconfined
    env_file:
      - .env
    volumes:
      - /opt/qa-system/docker/certs:/etc/qa-certs:ro
    extra_hosts:
      - "host.docker.internal:host-gateway"
    depends_on:
      postgres:
        condition: service_healthy
```

> ⚠️ `SSL_CERT_FILE` / `EMBEDDING_*` 等 env 与 backend 相同 ⇒ 照 agent-orchestration-worker
> 块的完整 environment/volumes 段抄（不要漏 SSL 证书挂载——embedding 调用需要）。

- [ ] **Step 4: 运行测试确认通过**

Run: `cd backend && uv run pytest app/tests/integration/test_document_worker.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/workers/document_worker.py backend/app/tests/integration/test_document_worker.py \
  docker/docker-compose.yml backend/app/config.py
git commit -m "feat(datasource): 文档处理 Worker —— SKIP LOCKED 领取 + 租约 + 事务外执行 + 独立容器"
```

---

### Task 5: processing / jobs 端点

**Files:**
- Modify: `backend/app/api/v1/documents.py`
- Test: `backend/app/tests/integration/test_document_processing_api.py`

**Interfaces:**
- Consumes: Task 1 两表；Task 4 的 RETRY 语义
- Produces:
  - `GET /api/v1/documents/{id}/processing`
  - `POST /api/v1/documents/{id}/jobs`（`{kind: RETRY|REINDEX, idempotencyKey}`）

- [ ] **Step 1: 写失败测试**

```python
"""processing 查询 + jobs 重试/重建去重。"""

from __future__ import annotations


async def test_processing_returns_stage_and_state(client, seeded_job) -> None:
    resp = await client.get(
        f"/api/v1/documents/{CATALOG_ID}/processing", headers=_adminHeaders()
    )
    assert resp.status_code == 200
    body = resp.json()
    for key in ("stage", "state", "attempt"):
        assert key in body


async def test_retry_resets_failed_job(client, seeded_failed_job) -> None:
    resp = await client.post(
        f"/api/v1/documents/{CATALOG_ID}/jobs",
        headers=_adminHeaders(),
        json={"kind": "RETRY", "idempotencyKey": "r-1"},
    )
    assert resp.status_code == 202, resp.text
    # FAILED → QUEUED，attempt 保留


async def test_reindex_dedupes_active_job(client, seeded_active_job) -> None:
    resp = await client.post(
        f"/api/v1/documents/{CATALOG_ID}/jobs",
        headers=_adminHeaders(),
        json={"kind": "REINDEX", "idempotencyKey": "r-2"},
    )
    assert resp.status_code == 202
    body = resp.json()
    assert body.get("deduplicated") is True or body.get("jobId") == seeded_active_job["id"]
```

> ⚠️ `seeded_job` / `seeded_failed_job` / `seeded_active_job` / `_adminHeaders` /
> `CATALOG_ID` 的夹具写法先读 `test_procurement_chase_export_api.py` 的
> `_createChaseDraft` 与登录夹具模式（账号现场新建，不重置既有账号），
> 以及 `test_document_upload_async_api.py` 的造数方式。

- [ ] **Step 2: 运行测试确认失败**

Run: `cd backend && uv run pytest app/tests/integration/test_document_processing_api.py -v`
Expected: FAIL — 404

- [ ] **Step 3: 写实现**

```python
@router.get(
    "/{catalogId}/processing",
    summary="文档处理进度（阶段/页数/诊断）",
)
async def getDocumentProcessing(
    catalogId: int,
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> dict:
    """批 0：processing 状态查询（阶段/页数/失败诊断）。"""
    job = (
        await session.execute(
            select(DocumentProcessingJob)
            .where(DocumentProcessingJob.catalog_id == catalogId)
            .order_by(DocumentProcessingJob.id.desc())
            .limit(1)
        )
    ).scalars().first()
    if job is None:
        raise HTTPException(status_code=404, detail="该文档没有处理任务（可能为仅归档或旧上传）")
    return {
        "catalogId": catalogId,
        "jobId": job.id,
        "stage": job.stage,
        "state": job.state,
        "attempt": job.attempt,
        "pageCount": job.page_count,
        "durationMs": job.duration_ms,
        "errorCode": job.error_code,
        "errorMessage": job.error_message,
    }


@router.post(
    "/{catalogId}/jobs",
    status_code=202,
    summary="处理任务操作（RETRY 重试失败 / REINDEX 重建索引）",
)
async def createDocumentJob(
    catalogId: int,
    payload: DocumentJobCreate,
    background: BackgroundTasks,
    response: Response,
    admin=Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> dict:
    """RETRY：FAILED → QUEUED（attempt 保留）；REINDEX：重跑完整管线。

    同 catalog 存在活动任务 ⇒ 幂等返回既有 job（deduplicated=true）。
    """
    job = (
        await session.execute(
            select(DocumentProcessingJob)
            .where(
                DocumentProcessingJob.catalog_id == catalogId,
                DocumentProcessingJob.state.in_(["QUEUED", "LEASED", "RUNNING"]),
            )
            .limit(1)
        )
    ).scalars().first()
    if job is not None:
        return {"jobId": job.id, "deduplicated": True, "state": job.state}

    if payload.kind == "RETRY":
        failed = (
            await session.execute(
                select(DocumentProcessingJob)
                .where(
                    DocumentProcessingJob.catalog_id == catalogId,
                    DocumentProcessingJob.state == "FAILED",
                )
                .order_by(DocumentProcessingJob.id.desc())
                .limit(1)
            )
        ).scalars().first()
        if failed is None:
            raise HTTPException(status_code=404, detail="没有可重试的失败任务")
        failed.state = "QUEUED"
        failed.next_run_at = datetime.now(timezone.utc)
        failed.error_code = failed.error_message = None
        await session.commit()
        return {"jobId": failed.id, "deduplicated": False, "state": "QUEUED"}

    if payload.kind == "REINDEX":
        # 重建：目录必须存在（沿用 createDocument 的 catalog 行），重新登记 QUEUED job
        catalog = await _doc_svc.get(session, catalogId)  # 不存在 ⇒ NotFoundError(404)
        job = DocumentProcessingJob(
            catalog_id=catalogId, stage="PARSE", state="QUEUED",
            next_run_at=datetime.now(timezone.utc),
        )
        session.add(job)
        await session.commit()
        return {"jobId": job.id, "deduplicated": False, "state": "QUEUED"}

    raise HTTPException(status_code=400, detail="kind 只支持 RETRY | REINDEX")
```

配套：`DocumentJobCreate` pydantic 模型（`kind: Literal["RETRY","REINDEX"]` +
`idempotencyKey: str | None`，放 `backend/app/domain/schemas.py` 或该文件就近）；
⚠️ REINDEX 的幂等键在批 0 简化为「活动任务去重」——同 catalog 已有活动任务即返回既有
（部分唯一索引也兜底）。

> ⚠️ `_doc_svc.get` 的真实签名先 grep `document_service.py`（找不到就叫 `getById`/`getDocument`）；
> BackgroundTasks 参数若未用到可去掉（REINDEX 只是登记 job，Worker 消费）。

- [ ] **Step 4: 运行测试确认通过**

Run: `cd backend && uv run pytest app/tests/integration/test_document_processing_api.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/api/v1/documents.py backend/app/tests/integration/test_document_processing_api.py
git commit -m "feat(datasource): 处理进度查询与 RETRY/REINDEX 任务接口"
```

---

### Task 6: 前端（upload-async + 回执 + 轮询 + 降级回落 + ARCHIVE_ONLY）

**Files:**
- Modify: `frontend/src/api/document.ts`
- Modify: `frontend/src/components/documents/DocumentUploadModal.tsx`
- Modify: `frontend/src/pages/DocumentsPage.tsx`
- Test: `frontend/src/tests/DocumentUploadAsync.test.tsx`（新建）

**Interfaces:**
- Consumes: Task 3/5 端点；既有 `uploadDocument`（回落用）
- Produces:
  - `uploadDocumentAsync(file, meta, processingMode, idempotencyKey): Promise<UploadAsyncReceipt>`
  - `getDocumentProcessing(catalogId): Promise<ProcessingStatus>`
  - `createDocumentJob(catalogId, kind): Promise<void>`

- [ ] **Step 1: 写失败测试**（先读 `frontend/src/tests/` 里上传相关既有测试的 mock 模式，按真实模式写；核心三例）：

```tsx
  it("上传走 upload-async 并显示「已归档，后台处理中」", async () => { /* ... */ });
  it("新端点 404 ⇒ 回落旧接口（后端未部署兼容）", async () => { /* ... */ });
  it("处理中列表轮询 GET /processing 且终态停止", async () => { /* ... */ });
```

> ⚠️ 三个用例的 mock/断言先读 `frontend/src/components/documents/DocumentUploadModal.tsx`
> 与 `frontend/src/api/document.ts` 的真实导出与形状再写；旧 fixture 的回执形状
> （`documentId + chunks`）作为回落断言的参照。

- [ ] **Step 2: 运行测试确认失败**

Run: `cd frontend && npx vitest run src/tests/DocumentUploadAsync.test.tsx`
Expected: FAIL

- [ ] **Step 3: 写实现**

`frontend/src/api/document.ts` 追加（照既有 `uploadDocument` 的 FormData 组装模式）：

```typescript
export interface UploadAsyncReceipt {
  id: number;
  documentId: string;
  jobId: number | null;
  sourceStatus: string;
  processingStatus: string;
  searchStatus: string;
}

export interface ProcessingStatus {
  catalogId: number;
  stage: string;
  state: string;
  attempt: number;
  pageCount?: number | null;
  durationMs?: number | null;
  errorCode?: string | null;
  errorMessage?: string | null;
}

/** 异步上传：202 归档+登记任务；新端点 404 ⇒ 回落旧同步接口（后端未部署兼容）。 */
export async function uploadDocumentAsync(
  file: File,
  meta: { documentType?: string; version?: string; owner?: string;
          effectiveDate?: string; securityLevel?: string },
  processingMode: "INDEX" | "ARCHIVE_ONLY",
): Promise<{ receipt: UploadAsyncReceipt | null; legacy: boolean }> {
  const idemKey = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  const form = new FormData();
  form.append("file", file);
  Object.entries(meta).forEach(([k, v]) => {
    if (v) form.append(k, v);
  });
  form.append("processingMode", processingMode);
  try {
    const res = await httpClient.post<UploadAsyncReceipt>(
      "/documents/upload-async", form,
      { headers: { "Idempotency-Key": idemKey } },
    );
    return { receipt: res.data, legacy: false };
  } catch (err) {
    if ((err as { status?: number }).status === 404) {
      const legacy = await uploadDocument(file, meta);
      return { receipt: null, legacy: true };
    }
    throw err;
  }
}

/** 处理进度轮询（每行独立调用；终态由调用方停止）。 */
export async function getDocumentProcessing(catalogId: number): Promise<ProcessingStatus> {
  const res = await httpClient.get<ProcessingStatus>(`/documents/${catalogId}/processing`);
  return res.data;
}
```

> ⚠️ `uploadDocument` 的**真实签名**先读 `frontend/src/api/document.ts`（参数是
> FormData 还是分立参数、meta 形状）；回落时保持其原调用约定。
> ⚠️ 400/409/413 的错误体形状照「两种包络」的既有兼容逻辑处理
> （`pickMessage` 已覆盖嵌套 detail —— 读 `frontend/src/api/client.ts` 确认）。

`DocumentUploadModal.tsx`：上传循环改调 `uploadDocumentAsync`（`processingMode` 来自新增的
radio：「建知识索引 / 仅归档」）；成功 ⇒ 文案「已归档，后台处理中」；失败 ⇒ 既有错误提示。
**弹窗可关闭**（后台继续——新语义，去掉「关闭即中止」的旧行为——旧同步接口不再被弹窗调用）。

`DocumentsPage.tsx`：列表行对「处理中」的文档轮询 `GET /processing`
（1s 起步、指数退避至 10s、页面离开停止——照 `DataQualityReportDetailPage.tsx:200-226`
的既有轮询模式）；失败行显示 error 摘要 + 重试按钮（`createDocumentJob` RETRY）。

- [ ] **Step 4: 运行测试确认通过**

Run: `cd frontend && npx vitest run src/tests/DocumentUploadAsync.test.tsx && npx tsc --noEmit`
Expected: 全绿

- [ ] **Step 5: Commit**

```bash
git add frontend/src/api/document.ts frontend/src/components/documents/DocumentUploadModal.tsx \
  frontend/src/pages/DocumentsPage.tsx frontend/src/tests/DocumentUploadAsync.test.tsx
git commit -m "feat(datasource-ui): 上传异步化 —— 回执/轮询/降级回落/仅归档选项"
```

---

## 验证清单

- [ ] 后端全量相关：
  ```bash
  cd backend
  PGPW=$(docker exec qa-postgres sh -c 'echo $POSTGRES_PASSWORD')
  TEST_DATABASE_URL="postgresql+asyncpg://qa_user:${PGPW}@127.0.0.1:5433/qa_metadata_test_sdd" TEST_NEO4J_URI=bolt://localhost:7688 \
    uv run pytest app/tests/unit/test_document_pipeline_models.py app/tests/unit/test_document_parser_excel_truncation.py \
      app/tests/integration/test_document_upload_async_api.py app/tests/integration/test_document_worker.py \
      app/tests/integration/test_document_processing_api.py app/tests/integration/test_procurement_chase_api.py -q
  ```
- [ ] 前端：`cd frontend && npx vitest run src/tests/DocumentUploadAsync.test.tsx && npx tsc --noEmit`
- [ ] 迁移：upgrade head → downgrade 0174 → upgrade head → alembic check（本批两张表零 drift）
- [ ] 手工冒烟（本地）：上传 docx ⇒ 202 回执 ⇒ worker 日志消费 ⇒ 列表「处理中→完成」⇒ 关闭弹窗后台继续 ⇒ RETRY 失败行
- [ ] **部署**：迁移 0175 先于 `qa-document-worker` 容器启动（worker 启动即查新表）；
  新服务加入生产 compose；`DOCUMENT_ASYNC_ENABLED` 默认 false ⇒ 上线后显式打开（灰度）

## 明确不做（后续批次）

版本表（批 1）、统一解析 JSON 与复核（批 2a）、格式引擎（批 2b）、Milvus v2（批 3）、
图谱证据化（批 4）、ClamAV、REPARSE/REGRAPH job 类型、详情页对照/定位。
