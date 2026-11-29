# 批 1：文档版本表 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `document_version` 表 + catalog 发布指针 + 换版 API（admin）+ Worker 成功后原子切换发布 + 存量回填。

**Architecture:** 版本行持有版本自己的 MinIO 原件键；catalog 的旧文件字段降级为兼容投影（Worker 成功时同事务刷新）。换版 = 独立端点登记 PENDING 版本 + 处理 job，job 完成 = 新版本向量生效 + 指针原子切换。检索/列表/权限零改动。

**Tech Stack:** FastAPI + SQLAlchemy 2 async + Alembic + PostgreSQL（真实库测试）+ React/TS + vitest。

**Spec:** `docs/superpowers/specs/2026-11-29-document-version-batch1-design.md`（含补遗：upload-async 新建目录登记初始版本行）

## Global Constraints

- **迁移 `0176`**：`down_revision = "0175"`；迁移号串行占号不留空号；部分唯一索引 ORM ⇄ 迁移**双向一致**并在 `backend/app/tests/unit/test_orm_schema_ssot.py` 的 `_PARTIAL_UNIQUE_PREDICATES` 注册（本仓 schema drift 已知坑）
- **版本状态机**：`PENDING`（已登记待索引）→ `PUBLISHED` → `SUPERSEDED`；CHECK 钉住枚举
- **每目录至多一个 PENDING/PUBLISHED**：部分唯一索引 `(catalog_id) WHERE status IN ('PENDING','PUBLISHED')`；插新 PENDING 前必须**同事务**把既有 PENDING 置 SUPERSEDED
- **发布切换 = Worker 成功后同一事务**：旧 PUBLISHED→SUPERSEDED + PENDING→PUBLISHED + `catalog.published_version_id` + 投影（version/storage_url/content_hash/effective_date/mime_type/file_size/vectorized_at）+ job 终态，全部带 CAS 谓词（`WHERE status='PENDING'` / lease_token），过期执行者产物不得发布
- **全局 content_hash 唯一索引保留**：同目录同字节换版 ⇒ 409；指针 NULL（存量缺原件）跳过同字节守卫；跨目录同字节仍 409
- **`source_key` 存 `s3://<bucket>/<object>` 完整 URL**（与 `catalog.storage_url` 同形状，`readSourceBytes` 直接消费）
- **upload-async 新建目录登记初始版本行**：INDEX ⇒ `PENDING`（Worker 发布）；ARCHIVE_ONLY ⇒ 直接 `PUBLISHED` + 指针立设
- **删版本不删源对象**（MinIO 内容寻址共享）；`deleteDocument` 连带删 version 行但不动对象
- **换版端点 admin-only + 密级 ACL**；仅 INDEX（无 processingMode）；`DOCUMENT_ASYNC_ENABLED=false` ⇒ **409**
- **新路由双注册**：`app/main.py` **和** `app/tests/_testapp.py`（prefix/tags/dependencies 与 documents 完全一致，漏 `_testapp.py` 集成测试 404）
- **真实 PostgreSQL 测试**（`TEST_DATABASE_URL` → `qa_metadata_test_sdd:5433`，integration fixtures），禁止 sqlite
- Python `camelCase` 函数、`UPPER_SNAKE_CASE` 常量；fail-fast（ORM 列名写错要炸，不用 getattr 掩盖）；`autoflush=False` ⇒ 写序注意显式 flush；单文件 ≤800 行；禁新增依赖
- 前端：TS 严格、无 `any`、不用 `.at()`、不可变更新、无 console.log；admin 判定用 `(user?.roles ?? []).includes("admin")`

## 文件结构图

```
backend/
  app/domain/document_pipeline_models.py     # + DocumentVersion（与 intent/job 同族）
  alembic/versions/0176_document_version_batch1.py  # 新表 + catalog 列 + 回填
  app/services/document_receive.py           # 新：接收管线（从 documents.py 抽取，两入口共用）
  app/api/v1/documents.py                    # upload-async 改用接收管线 + 登记初始版本行
  app/api/v1/document_versions.py            # 新：POST/GET versions 路由
  app/api/v1/document_jobs.py                # GET /processing + versionNo/versionLabel
  app/workers/document_worker.py             # 快照版本感知 + finishJob 原子发布
  app/services/document_service.py           # deleteDocument 连带删版本行
  app/main.py + app/tests/_testapp.py        # 路由双注册
frontend/
  src/api/document.ts                        # createDocumentVersion / listDocumentVersions
  src/components/documents/DocumentUploadModal.tsx   # 换版模式
  src/components/documents/DocumentVersionDrawer.tsx # 新：版本历史抽屉
  src/pages/DocumentsPage.tsx                # 换版按钮 + 版本显示
  src/tests/DocumentVersion.test.tsx         # 新测试
```

---

### Task 1: DocumentVersion 模型 + 迁移 0176（含存量回填）

**Files:**
- Modify: `backend/app/domain/document_pipeline_models.py`（追加模型）
- Create: `backend/alembic/versions/0176_document_version_batch1.py`
- Modify: `backend/app/tests/unit/test_orm_schema_ssot.py`（注册谓词）
- Test: `backend/app/tests/unit/test_document_pipeline_models.py`（追加）、`backend/app/tests/integration/test_document_version_migration.py`（新建）

**Interfaces:**
- Produces: ORM `DocumentVersion`（字段见下）、常量 `ACTIVE_VERSION_STATES: tuple[str, ...] = ("PENDING", "PUBLISHED")`、`VERSION_STATUS_*` 三个字符串常量。后续任务全部 `from app.domain.document_pipeline_models import DocumentVersion, ACTIVE_VERSION_STATES`。

- [ ] **Step 1: 写失败测试**（追加到 `test_document_pipeline_models.py`）

```python
def test_document_version_model_fields_exist() -> None:
    """fail-fast：列名拼写错误在 ORM 元数据阶段暴露。"""
    cols = {c.name for c in DocumentVersion.__table__.columns}
    assert cols == {
        "id", "catalog_id", "version_no", "version_label", "source_key",
        "sha256", "mime_type", "file_size", "effective_at", "created_by",
        "status", "created_time", "updated_time",
    }


def test_document_version_active_partial_index_predicate() -> None:
    """部分唯一索引谓词必须与迁移逐字一致（仓库 drift 已知坑）。"""
    idx = next(i for i in DocumentVersion.__table__.indexes
               if i.name == "uq_document_version_active_catalog")
    dio = idx.dialect_options["postgresql"]
    assert "PENDING" in str(dio["where"]) and "PUBLISHED" in str(dio["where"])
```

集成测试 `test_document_version_migration.py`（真实 PG，照 `conftest.py` fixtures 模式）：

```python
async def test_migration_backfill_seeds_initial_version(client, dbSession) -> None:
    # Arrange: 造一个有原件的 catalog（storage_url 非空）+ 一个缺原件的
    # （迁移已跑过 —— integration conftest 的测试库在 head）
    row = (await dbSession.execute(text(
        "SELECT v.version_no, v.status, c.published_version_id "
        "FROM document_version v JOIN document_catalog c ON c.id = v.catalog_id "
        "LIMIT 1"
    )))
    # 迁移回填只对 storage_url 非空行 —— 断言不变量：有原件 ⇒ 有版本行
    orphan = (await dbSession.execute(text(
        "SELECT count(*) FROM document_catalog c "
        "WHERE c.storage_url IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM document_version v WHERE v.catalog_id = c.id)"
    ))).scalar()
    assert orphan == 0
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && uv run pytest app/tests/unit/test_document_pipeline_models.py -q
# Expected: FAIL（DocumentVersion 不存在）
```

- [ ] **Step 3: 写模型**（`document_pipeline_models.py` 追加）

```python
#: 版本状态机常量（CHECK 与迁移逐字一致）。
VERSION_STATUS_PENDING = "PENDING"
VERSION_STATUS_PUBLISHED = "PUBLISHED"
VERSION_STATUS_SUPERSEDED = "SUPERSEDED"

#: 活动版本状态：受部分唯一索引约束，同 catalog 至多一行
#: （迁移 0176 的 ``uq_document_version_active_catalog``）。
ACTIVE_VERSION_STATES: tuple[str, ...] = ("PENDING", "PUBLISHED")


class DocumentVersion(Base, TimestampMixin):
    """文档业务版本（批 1）。

    一行 = 目录的一个业务版本原件。``source_key`` 存 ``s3://<bucket>/<object>``
    完整 URL（与 ``document_catalog.storage_url`` 同形状，``readSourceBytes``
    直接消费）。状态机 PENDING → PUBLISHED → SUPERSEDED：
    换版登记 PENDING，Worker 成功后同事务切换为 PUBLISHED 并把旧 PUBLISHED
    置 SUPERSEDED；catalog.published_version_id 是发布指针，
    catalog 旧文件字段全部为投影（发布时刷新）。
    """

    __tablename__ = "document_version"

    __table_args__ = (
        # 每目录至多一个活动版本（PENDING/PUBLISHED）——与批 0
        # uq_document_job_active_catalog 同构；ORM 与迁移双向一致。
        Index(
            "uq_document_version_active_catalog",
            "catalog_id",
            unique=True,
            postgresql_where=sa.text(
                "status IN ('PENDING','PUBLISHED')"
            ),
        ),
        Index("uq_document_version_no", "catalog_id", "version_no", unique=True),
        CheckConstraint(
            "status IN ('PENDING','PUBLISHED','SUPERSEDED')",
            name="ck_document_version_status",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    catalog_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    version_no: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    version_label: Mapped[str] = mapped_column(sa.String(20), nullable=False)
    source_key: Mapped[str] = mapped_column(sa.String(512), nullable=False)
    sha256: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    mime_type: Mapped[str | None] = mapped_column(sa.String(120), nullable=True)
    file_size: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    effective_at: Mapped[date | None] = mapped_column(sa.Date, nullable=True)
    created_by: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    status: Mapped[str] = mapped_column(
        sa.String(16), nullable=False, default=VERSION_STATUS_PENDING
    )
```

注意：`BigIntFk` 在批 0 模型里如何声明 FK 目标照抄 `DocumentProcessingJob.catalog_id` 的写法（同文件内有现成样例；**不要**改成别的形状）。

- [ ] **Step 4: 写迁移**（`0176_document_version_batch1.py`）

模块 docstring 照 0175 的格式（说明回填语义 + 双向一致要求），`Revision ID: 0176；down_revision: 0175`：

```python
def upgrade() -> None:
    op.create_table(
        "document_version",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("catalog_id", sa.BigInteger(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("version_label", sa.String(length=20), nullable=False),
        sa.Column("source_key", sa.String(length=512), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("mime_type", sa.String(length=120), nullable=True),
        sa.Column("file_size", sa.BigInteger(), nullable=True),
        sa.Column("effective_at", sa.Date(), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="PENDING"),
        sa.Column("created_time", ..., nullable=False),   # 照 0175 的时间列写法逐字复制
        sa.Column("updated_time", ..., nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["catalog_id"], ["document_catalog.id"]),
        sa.CheckConstraint(
            "status IN ('PENDING','PUBLISHED','SUPERSEDED')",
            name="ck_document_version_status",
        ),
    )
    op.create_index(
        "uq_document_version_no",
        "document_version",
        ["catalog_id", "version_no"],
        unique=True,
    )
    op.create_index(
        "uq_document_version_active_catalog",
        "document_version",
        ["catalog_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('PENDING','PUBLISHED')"),
    )
    op.add_column(
        "document_catalog",
        sa.Column("published_version_id", sa.BigInteger(), nullable=True),
    )
    op.create_foreign_key(
        "fk_document_catalog_published_version",
        "document_catalog",
        "document_version",
        ["published_version_id"],
        ["id"],
    )
    # 存量回填：有原件的目录回填初始发布版本（缺原件行不回填、指针保持 NULL）
    op.execute("""
        INSERT INTO document_version
            (catalog_id, version_no, version_label, source_key, sha256,
             mime_type, file_size, effective_at, status, created_by)
        SELECT id, 1, COALESCE(version, 'v1.0'), storage_url, content_hash,
               mime_type, file_size, effective_date, 'PUBLISHED', 'migration-backfill'
        FROM document_catalog WHERE storage_url IS NOT NULL
    """)
    op.execute("""
        UPDATE document_catalog c
        SET published_version_id = v.id
        FROM document_version v
        WHERE v.catalog_id = c.id AND v.version_no = 1
    """)
```

`downgrade()`：先 drop FK + drop `published_version_id` 列，再 drop 索引与表（对称；回填行随之删除，catalog 旧值本就未动）。

- [ ] **Step 5: 注册谓词守卫**（`test_orm_schema_ssot.py` 的 `_PARTIAL_UNIQUE_PREDICATES`）

```python
("document_version", "uq_document_version_active_catalog"):
    "status IN ('PENDING','PUBLISHED')",
```

（键值格式照既有 `("document_processing_job", "uq_document_job_active_catalog")` 条目逐字对齐。）

- [ ] **Step 6: 跑测试确认通过 + 迁移双向验证**

```bash
cd backend
PGPW=$(docker exec qa-postgres sh -c 'echo $POSTGRES_PASSWORD')
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:${PGPW}@127.0.0.1:5433/qa_metadata_test_sdd" \
  TEST_NEO4J_URI=bolt://localhost:7688 \
  uv run pytest app/tests/unit/test_document_pipeline_models.py \
    app/tests/unit/test_orm_schema_ssot.py \
    app/tests/integration/test_document_version_migration.py -q
# 迁移双向（本地 qa_metadata 已在 0175）：
docker compose -f ../docker/docker-compose.yml exec backend alembic downgrade 0175 2>/dev/null || \
  cd backend && TEST_DATABASE_URL="postgresql+asyncpg://qa_user:${PGPW}@127.0.0.1:5433/qa_metadata_test_sdd" \
  uv run alembic downgrade 0175 && uv run alembic upgrade head
uv run alembic check   # 期望：无 drift（既有 3 红除外，见仓库基线）
```

- [ ] **Step 7: Commit**

```bash
git add backend/app/domain/document_pipeline_models.py backend/alembic/versions/0176_document_version_batch1.py \
  backend/app/tests/unit/test_orm_schema_ssot.py backend/app/tests/unit/test_document_pipeline_models.py \
  backend/app/tests/integration/test_document_version_migration.py
git commit -m "feat(datasource): DocumentVersion 模型 + 迁移 0176（发布指针 + 存量回填）"
```

---

### Task 2: 抽取接收管线 → `document_receive.py`（两入口共用，零行为变化）

**Files:**
- Create: `backend/app/services/document_receive.py`
- Modify: `backend/app/api/v1/documents.py`（upload-async 改调用；魔数/zip/流式段删除）

**Interfaces:**
- Consumes: `app.infrastructure.object_storage` 的 `hashStream / buildSourceObjectName / putSourceObjectStream`（签名已存在，不改）
- Produces:
  - `MAX_UPLOAD_BYTES: int = 50 * 1024 * 1024`（从 documents.py 迁入，同步/异步共用常量的 SSOT 落这里）
  - `@dataclass(frozen=True) class ReceivedSource: object_url: str; content_hash: str; file_size: int; mime_type: str`
  - `def assertMagicBytes(head: bytes, mime: str) -> None`
  - `def assertZipBudget(stream: Any, mime: str) -> None`
  - `async def receiveUploadedSource(*, file: UploadFile, mime: str, filename: str) -> ReceivedSource`

- [ ] **Step 1: 写失败测试**（`backend/app/tests/unit/test_document_receive.py` 新建）

```python
def test_assert_magic_bytes_rejects_forged_docx() -> None:
    with pytest.raises(HTTPException) as ei:
        assertMagicBytes(b"not-a-zip", _DOCX_MIME)
    assert ei.value.status_code == 400


def test_receive_rejects_oversize(tmp_path) -> None:
    # 50MB+1 字节的 BytesIO（可 seek）⇒ 413
    big = io.BytesIO(b"\x00" * (MAX_UPLOAD_BYTES + 1))
    file = UploadFile(filename="big.bin", file=big)
    with pytest.raises(HTTPException) as ei:
        asyncio.run(receiveUploadedSource(
            file=file, mime="text/plain", filename="big.bin"))
    assert ei.value.status_code == 413
```

（zip 预算用例照 documents.py 现有测试 `test_document_upload_async_api.py` 里的坏 zip/超条目 zip 构造方式复制一份 —— 先读它再写。）

- [ ] **Step 2: 跑测试确认失败**（模块不存在）

- [ ] **Step 3: 写模块**——把 documents.py 的 `_MAGIC_BYTES`/`_DOCX_MIME` 等 5 个 MIME 常量、`_ZIP_MAX_ENTRIES`/`_ZIP_MAX_TOTAL_UNCOMPRESSED`/`_MAGIC_HEAD_BYTES`、`_assertMagicBytes`/`_assertZipBudget` **原样搬**（改名去下划线导出），`MAX_UPLOAD_BYTES` 一并迁入；新增：

```python
async def receiveUploadedSource(*, file: UploadFile, mime: str, filename: str) -> ReceivedSource:
    """流式接收：50MB 上限 + 魔数 + zip 预算 + SHA-256，写 MinIO。

    搬运自 upload-async 的接收段（批 1 起 POST /versions 共用）。
    失败一律 HTTPException（413/400）—— 与既有 upload-async 契约逐字一致。
    """
    stream = file.file  # SpooledTemporaryFile，可 seek
    stream.seek(0, io.SEEK_END)
    total = stream.tell()
    stream.seek(0)
    if total > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="文件超过 50 MB")
    head = stream.read(_MAGIC_HEAD_BYTES)
    stream.seek(0)
    assertMagicBytes(head, mime)
    stream.seek(0)
    assertZipBudget(stream, mime)
    stream.seek(0)
    contentHash, fileSize = hashStream(stream)
    stream.seek(0)
    objectName = buildSourceObjectName(contentHash, filename)
    objectUrl = putSourceObjectStream(objectName, stream, contentType=mime, length=fileSize)
    return ReceivedSource(object_url=objectUrl, content_hash=contentHash,
                          file_size=fileSize, mime_type=mime)
```

（`total` 判定以实现时读到的 upload-async 现行流式循环为准 —— 它按 64KB 块计数；若现行实现不是先 seek-end 计长而是边读边计数，则**照搬现行计数逻辑**进本函数，行为不变。这里给的是形状，实现以「搬现状」为准，不要发明新逻辑。）

- [ ] **Step 4: 改 upload-async 调用**——删除 documents.py 中的上述常量/函数/流式循环段，`uploadDocumentAsync` 内改为：

```python
from app.services.document_receive import MAX_UPLOAD_BYTES, receiveUploadedSource
...
received = await receiveUploadedSource(file=file, mime=mime, filename=fname)
# 后续 intent/catalog 登记改用 received.content_hash / received.file_size / received.object_url
```

旧 `/upload` 的内联 64KB 循环**不动**（兼容期）。`MAX_UPLOAD_BYTES` 若 documents.py 其它处引用，改为从 receive 模块 import。

- [ ] **Step 5: 全量回归**

```bash
cd backend && PGPW=$(docker exec qa-postgres sh -c 'echo $POSTGRES_PASSWORD')
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:${PGPW}@127.0.0.1:5433/qa_metadata_test_sdd" \
  TEST_NEO4J_URI=bolt://localhost:7688 \
  uv run pytest app/tests/integration/test_document_upload_async_api.py \
    app/tests/unit/test_document_receive.py app/tests/integration/test_document_worker.py -q
# Expected: 全绿（upload-async 行为零变化）
```

- [ ] **Step 6: Commit**

```bash
git add backend/app/services/document_receive.py backend/app/api/v1/documents.py \
  backend/app/tests/unit/test_document_receive.py
git commit -m "refactor(datasource): 抽取接收管线 document_receive（upload-async 与换版共用）"
```

---

### Task 3: upload-async 登记初始版本行（v1）

**Files:**
- Modify: `backend/app/api/v1/documents.py`（upload-async 的 catalog 登记段）
- Test: `backend/app/tests/integration/test_document_upload_async_api.py`（追加）

**Interfaces:**
- Consumes: Task 1 的 `DocumentVersion / VERSION_STATUS_PENDING / VERSION_STATUS_PUBLISHED`；Task 2 的 `ReceivedSource`
- Produces: 不变量「有原件的目录都有版本行」；`document_catalog.published_version_id`（INDEX 新目录在 Worker 发布前保持 NULL，ARCHIVE_ONLY 立即指向 v1）

- [ ] **Step 1: 写失败测试**（追加）

```python
async def test_upload_async_index_creates_pending_version(dbSession) -> None:
    # 上传（INDEX）后断言：version_no=1、status=PENDING、
    # source_key == s3:// 前缀、catalog.published_version_id IS NULL
    ...

async def test_upload_async_archive_only_publishes_version_immediately(dbSession) -> None:
    # ARCHIVE_ONLY ⇒ status=PUBLISHED 且 published_version_id 指向该行
    ...
```

（断言写法照该文件既有测试的 DB 复查模式 —— 用 `populate_existing=True` 防 identity map 陈旧。）

- [ ] **Step 2: 跑测试确认失败**

- [ ] **Step 3: 实现**——在 `uploadDocumentAsync` 的同事务登记段（catalog add 之后、`session.flush()` 之前）追加：

```python
from app.domain.document_pipeline_models import (
    VERSION_STATUS_PENDING, VERSION_STATUS_PUBLISHED, DocumentVersion,
)

versionRow = DocumentVersion(
    catalog_id=catalogId,
    version_no=1,
    version_label=version or "v1.0",      # upload-async 既有 Form 参数 version，默认 v1.0
    source_key=received.object_url,
    sha256=received.content_hash,
    mime_type=received.mime_type,
    file_size=received.file_size,
    effective_at=effDate,
    created_by=_user.userId,
    status=VERSION_STATUS_PUBLISHED if jobId is None else VERSION_STATUS_PENDING,
)
session.add(versionRow)
await session.flush()
if jobId is None:  # ARCHIVE_ONLY：业务版本即生效，指针立设
    catalog.published_version_id = versionRow.id
```

（`version` 变量是既有 Form 字段；`received` 是 Task 2 改造后的返回值；`jobId is None` 判 ARCHIVE_ONLY 与现回执逻辑同源。）

- [ ] **Step 4: 跑测试 + upload-async 全量回归**（命令同 Task 2 Step 5，另加本任务新测试）

- [ ] **Step 5: Commit**

```bash
git add backend/app/api/v1/documents.py backend/app/tests/integration/test_document_upload_async_api.py
git commit -m "feat(datasource): upload-async 登记初始版本行 v1（INDEX=PENDING / ARCHIVE_ONLY=PUBLISHED）"
```

---

### Task 4: 换版端点（新路由 document_versions.py + 双注册）

**Files:**
- Create: `backend/app/api/v1/document_versions.py`
- Modify: `backend/app/main.py`、`backend/app/tests/_testapp.py`（双注册）
- Test: `backend/app/tests/integration/test_document_versions_api.py`（新建）

**Interfaces:**
- Consumes: Task 1/2/3 全部产物；批 0 的 `document_upload_intent` 登记模式、`_findActiveJob`（从 `document_jobs.py` import，**不要复制**）
- Produces:
  - `POST /api/v1/documents/{catalogId:int}/versions` → 202 `{catalogId, versionId, versionNo, versionLabel, jobId, sourceStatus:"STORED", processingStatus:"QUEUED", publishedStatus:"PENDING"}`
  - `GET /api/v1/documents/{catalogId:int}/versions` → `[{id, versionNo, versionLabel, status, sha256, mimeType, fileSize, effectiveAt, createdBy, createdAt}]`（version_no 降序）
  - intent 的 `actor_scope` 用 `"version:{userId}"` 前缀（与 upload 流隔离，幂等键不跨流碰撞）

- [ ] **Step 1: 写失败测试**（真实 PG，integration fixtures；用例清单）

```python
# 1. admin 换版全链路：202 回执（versionNo=2）⇒ DB 有 PENDING 行 v2、
#    旧 PUBLISHED 行未动（仍 PUBLISHED —— 切换发生在 Worker 成功，本端点不切）
# 2. 同字节 ⇒ 409（detail 含当前 versionLabel）
# 3. 活动任务存在（FAILED 后残留 PENDING）⇒ 再上传：旧 PENDING 置 SUPERSEDED、
#    新行 version_no 递增、202（非 dedup —— job 已终态）
# 4. 活动 job 存在（QUEUED）⇒ 409 deduplicated
# 5. 非 admin ⇒ 403；无密级权限 ⇒ 403；目录不存在 ⇒ 404
# 6. 开关关闭 ⇒ 409（含「暂未启用」）
# 7. 超 50MB ⇒ 413；伪造后缀 ⇒ 400
# 8. GET versions：降序、字段齐全、含 PENDING/PUBLISHED/SUPERSEDED
# 9. 指针 NULL 的存量目录换版 ⇒ version_no=1、跳过同字节守卫、202
```

- [ ] **Step 2: 跑测试确认失败**（404 —— 路由不存在）

- [ ] **Step 3: 实现路由**（`document_versions.py`，照 `document_jobs.py` 的模块形状：局部 import、camelCase、依赖注入同款）

`POST` 处理序（每步对应 Global Constraints）：

```python
@router.post("/{catalogId:int}/versions", status_code=202)
async def createDocumentVersion(
    catalogId: int,
    request: Request,
    file: UploadFile,
    version_label: str = Form(default="", alias="versionLabel"),
    effective_date: str | None = Form(default=None, alias="effectiveDate"),
    admin=Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> dict:
    # 1) ACL：admin + 密级（NotFoundError→404 / 无权限→403 都由 getDocument 抛）
    catalog = await service.getDocument(session, catalogId, user=admin)
    # 2) 开关（409，含「暂未启用」——与 upload-async 同文案口径）
    if not getSettings().documentAsyncEnabled: raise HTTPException(409, "异步上传暂未启用，...")
    # 3) 活动任务/活动版本去重：_findActiveJob(...) 非空 ⇒ 409 {deduplicated: True, ...}
    # 4) 接收：receiveUploadedSource(file=file, mime=..., filename=...)
    # 5) 同字节守卫：catalog.published_version_id 非空且其 sha256 == received.content_hash
    #    ⇒ 409（detail 含 versionLabel）；指针 NULL ⇒ 跳过
    # 6) 同事务（autoflush=False，insert 前显式 flush）：
    #    a. 既有 PENDING 行置 SUPERSEDED（部分唯一索引要求）
    #    b. version_no = COALESCE(MAX(version_no),0)+1（SELECT max）
    #    c. INSERT PENDING 行
    #    d. intent（actor_scope=f"version:{admin.userId}"，state=COMMITTED，response_ref=回执）
    #    e. INSERT processing_job（catalog_id、stage=PARSE、QUEUED）
    # 7) commit 失败：rollback → 保守补偿（intent FAILED；对象不删）→ 409/重查
```

GET versions：ACL 后 `SELECT ... WHERE catalog_id=? ORDER BY version_no DESC`，snake_case 列转 camelCase dict（照 document_jobs 的字段映射写法）。

- [ ] **Step 4: 双注册**

```python
# main.py 与 _testapp.py，紧挨 documents 的 include（同 prefix/tags/deps）：
document_versions.router,
prefix="/api/v1/documents",
tags=["documents"],
dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep)],
```

（注意 import 行也要加；`_testapp.py` 与 `main.py` **两处都加**。）

- [ ] **Step 5: 跑测试**（新文件 + 回归 `test_document_upload_async_api.py` + `test_document_jobs.py` 全绿）

- [ ] **Step 6: Commit**

```bash
git add backend/app/api/v1/document_versions.py backend/app/main.py backend/app/tests/_testapp.py \
  backend/app/tests/integration/test_document_versions_api.py
git commit -m "feat(datasource): 换版端点 POST/GET /documents/{id}/versions（admin + PENDING 登记去重）"
```

---

### Task 5: Worker 版本感知 + 原子发布 + processing 版本字段

**Files:**
- Modify: `backend/app/workers/document_worker.py`
- Modify: `backend/app/api/v1/document_jobs.py`（getDocumentProcessing 扩展）
- Test: `backend/app/tests/integration/test_document_worker.py`、`test_document_processing_api.py`、`test_document_versions_api.py`（追加全链路）

**Interfaces:**
- Consumes: Task 1-4 全部；批 0 的 `_SUCCEED_SQL` / `_MARK_VECTORIZED_SQL` / `_loadCatalogSnapshot` / `finishJob`
- Produces: 快照新增键 `source_url`（= 活动版本 source_key，NULL 回落 storage_url）、`version_id`（可 None）、`version_status`、`version_label`；发布 SQL `_PUBLISH_VERSION_SQL`

- [ ] **Step 1: 写失败测试**

```python
# 1. 换版全链路：POST versions 202 → worker 消费 → SUCCEEDED ⇒
#    旧行 PUBLISHED→SUPERSEDED、新行 PENDING→PUBLISHED、
#    catalog.published_version_id + 投影(version/storage_url/content_hash/effective_date
#    /mime_type/file_size/vectorized_at) 全部刷新（同一事务语义：无中间态可观测）
# 2. RETRY/REINDEX 读的是活动版本原件（source_key，非旧 storage_url）：
#    造 catalog（storage_url 指向文件 A）+ PENDING 版本行（source_key 指向文件 B）
#    ⇒ worker 解析内容 == B
# 3. 指针 NULL 存量目录（无版本行）⇒ worker 回落 storage_url 照常工作
# 4. REINDEX 已 PUBLISHED 版本 ⇒ 发布 SQL 空转（CAS 谓词 WHERE status='PENDING'
#    0 行），指针不动，vectorized_at 刷新
# 5. GET /processing 返回 versionNo/versionLabel（PENDING 行的）
```

- [ ] **Step 2: 跑测试确认失败**

- [ ] **Step 3: 改 `_loadCatalogSnapshot`**——在既有 catalog 字段外追加（同一个 session 内查活动版本行）：

```python
version = (
    await session.execute(
        select(DocumentVersion)
        .where(
            DocumentVersion.catalog_id == catalogId,
            DocumentVersion.status.in_(ACTIVE_VERSION_STATES),
        )
        .limit(1)
    )
).scalars().first()
snapshot["version_id"] = version.id if version else None
snapshot["version_status"] = version.status if version else None
snapshot["version_label"] = version.version_label if version else None
snapshot["source_url"] = (
    version.source_key if version and version.source_key else catalog.storage_url
)
```

- [ ] **Step 4: 改读源处**（现 `content = await readSourceBytes(snapshot["storage_url"])`）

```python
content = await readSourceBytes(snapshot["source_url"])
```

`_buildChunkRecords` / snapshot 里用 `storage_url` 做 storage 标记的地方同步审视：向量记录里落 `source_url`（新值）而非旧 storage_url —— 先读该函数现状再决定字段名，**保持 Milvus 记录形状不变**的前提下让"原件指针"指向新版本。

- [ ] **Step 5: 发布 SQL + finishJob 接线**（新增模块级 `_PUBLISH_VERSION_SQL`，并在 `finishJob` 成功分支、`_MARK_VECTORIZED_SQL` 之后同一事务执行——仅当 `snapshotVersionId` 非空且 `snapshotVersionStatus == 'PENDING'`）

```sql
UPDATE document_version
SET status = 'SUPERSEDED'
WHERE catalog_id = :catalog_id AND status = 'PUBLISHED' AND id <> :version_id;

UPDATE document_version
SET status = 'PUBLISHED'
WHERE id = :version_id AND status = 'PENDING';   -- CAS：非 PENDING ⇒ 0 行空转

UPDATE document_catalog
SET published_version_id = :version_id,
    version = :version_label,
    storage_url = :source_url,
    content_hash = :sha256,
    effective_date = :effective_at,
    mime_type = :mime_type,
    file_size = :file_size,
    vectorized_at = :now
WHERE id = :catalog_id
  AND EXISTS (SELECT 1 FROM document_version v
              WHERE v.id = :version_id AND v.status = 'PUBLISHED');
```

（EXISTS 谓词保证只有发布成功的 catalog 才刷新投影；三语句与 `_SUCCEED_SQL`/`_MARK_VECTORIZED_SQL` 同一 commit —— 原子切换。参数从快照 + received 元数据取；sha256 可空，None 直接绑。）

- [ ] **Step 6: processing 扩展**（`document_jobs.py` getDocumentProcessing）：在活动版本查询（复用 Task 5 Step 3 同款查询）后追加响应字段 `"versionNo": version.version_no, "versionLabel": version.version_label if version else None`（null 安全：无版本行 ⇒ 两键 null，字段恒在）。

- [ ] **Step 7: 跑测试**（worker 全量 + versions 全链路 + processing 回归）

- [ ] **Step 8: Commit**

```bash
git add backend/app/workers/document_worker.py backend/app/api/v1/document_jobs.py \
  backend/app/tests/integration/test_document_worker.py \
  backend/app/tests/integration/test_document_processing_api.py \
  backend/app/tests/integration/test_document_versions_api.py
git commit -m "feat(datasource): Worker 版本感知读源 + 成功后原子发布切换；processing 透出版本号"
```

---

### Task 6: deleteDocument 连带删版本行（不动源对象）

**Files:**
- Modify: `backend/app/services/document_service.py`（deleteDocument）
- Test: `backend/app/tests/integration/test_document_catalog_api.py`（追加）

**Interfaces:**
- Consumes: Task 1 `DocumentVersion`；批 0 已有「先清 job 行再删 catalog」段
- Produces: 删除语义 —— version 行连带删（含历史），MinIO 对象一律不动

- [ ] **Step 1: 写失败测试**

```python
async def test_delete_document_cascades_version_rows_keeps_objects(dbSession) -> None:
    # Arrange: catalog + 2 版本行（PUBLISHED v1 + SUPERSEDED v2）
    # Act: DELETE /documents/{id} ⇒ 204
    # Assert: version 行 0、job 行 0、catalog 404；
    #         sourceObjectExists(source_key 解析出的 objectName) 仍为 True
```

- [ ] **Step 2: 跑测试确认失败**（FK RESTRICT ⇒ 500 或残留行）

- [ ] **Step 3: 实现**——在 deleteDocument 既有「先清 job 行」`session.execute(delete(...))` 旁追加：

```python
# 版本行连带删（含历史版本）。⚠️ MinIO 源对象**不动**：内容寻址全局共享，
# 可能被其他文档引用（差距分析 #2 红线）。
await session.execute(
    delete(DocumentVersion).where(DocumentVersion.catalog_id == entity.id)
)
```

- [ ] **Step 4: 跑测试 + delete 相关回归全绿**

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/document_service.py backend/app/tests/integration/test_document_catalog_api.py
git commit -m "feat(datasource): deleteDocument 连带删版本行（源对象保留）"
```

---

### Task 7: 前端（换版入口 + 版本抽屉 + 处理状态版本号）

**Files:**
- Modify: `frontend/src/api/document.ts`
- Modify: `frontend/src/components/documents/DocumentUploadModal.tsx`
- Create: `frontend/src/components/documents/DocumentVersionDrawer.tsx`
- Modify: `frontend/src/pages/DocumentsPage.tsx`
- Test: `frontend/src/tests/DocumentVersion.test.tsx`（新建）

**Interfaces:**
- Consumes: Task 4/5 端点；批 0 既有 `uploadDocumentAsync`（FormData 组装 + `Idempotency-Key` + 404/409回落模式）、`useAuthStore` 的 admin 判定、`pickErrorMessage`、`ProcessingStatus`（将 +`versionNo`/`versionLabel`）
- Produces:
  - `createDocumentVersion(catalogId, file, opts: {versionLabel?, effectiveDate?}): Promise<VersionCreateReceipt>`（multipart + Idempotency-Key；404/开关409 的回落**不需要** —— 端点与批 0 同批部署；409 同字节/进行中按既有错误约定提示）
  - `listDocumentVersions(catalogId): Promise<DocumentVersionRow[]>`
  - `interface DocumentVersionRow { id: number; versionNo: number; versionLabel: string; status: "PENDING"|"PUBLISHED"|"SUPERSEDED"; sha256: string|null; mimeType: string|null; fileSize: number|null; effectiveAt: string|null; createdBy: string|null; createdAt: string }`

- [ ] **Step 1: 写失败测试**（先读 `DocumentUploadAsync.test.tsx` 的 mock 模式照抄）

```tsx
it("admin 可见「换版」并提交到 POST /versions（multipart + Idempotency-Key）", ...);
it("非 admin 不渲染「换版」按钮", ...);
it("同字节 409 ⇒ 显示后端 message（含当前版本号文案），不静默", ...);
it("版本抽屉渲染状态标签：现行/处理中/已被替换", ...);
it("处理中行显示「vN 处理中」（processing.versionNo）", ...);
```

- [ ] **Step 2: 跑测试确认失败**

- [ ] **Step 3: 实现**

- `document.ts`：两个新函数（multipart 用裸 `axios.postForm` + `authHeaders(extra)`，与批 0 `uploadDocumentAsync` 同款理由 —— httpClient 的 JSON Content-Type 会毁 FormData）；`ProcessingStatus` 接口加 `versionNo?: number | null; versionLabel?: string | null`。
- `DocumentUploadModal.tsx`：加 `versionMode?: { catalogId: number; documentName: string; currentVersion: string | null }` prop——有值时标题「换版：{documentName}（当前 {currentVersion ?? "无版本"}）」，提交走 `createDocumentVersion`，成功文案「v{versionNo} 已登记，后台处理中」。
- `DocumentVersionDrawer.tsx`：antd Drawer + Table（versionNo/versionLabel/status 标签/fileSize 人读/effectiveAt/createdBy），status 映射：PUBLISHED→绿「现行」、PENDING→蓝「处理中」、SUPERSEDED→灰「已被替换」。挂 `listDocumentVersions`，打开时拉取。
- `DocumentsPage.tsx`：行操作区加「换版」（admin 可见，同重试按钮的 gating 写法）开弹窗；行操作区加「版本历史」开抽屉；处理状态组件消费 `versionNo`（「v2 处理中」）。

- [ ] **Step 4: 全量验证**

```bash
cd frontend && npx vitest run src/tests/DocumentVersion.test.tsx && npx vitest run && npx tsc --noEmit
# Expected: 全绿
```

- [ ] **Step 5: Commit**

```bash
git add frontend/src/api/document.ts frontend/src/components/documents/DocumentUploadModal.tsx \
  frontend/src/components/documents/DocumentVersionDrawer.tsx frontend/src/pages/DocumentsPage.tsx \
  frontend/src/tests/DocumentVersion.test.tsx
git commit -m "feat(datasource-ui): 换版入口 + 版本历史抽屉 + 处理状态版本号"
```

---

## 验证清单

- [ ] 后端全量相关（真实 PG）：
  ```bash
  cd backend
  PGPW=$(docker exec qa-postgres sh -c 'echo $POSTGRES_PASSWORD')
  TEST_DATABASE_URL="postgresql+asyncpg://qa_user:${PGPW}@127.0.0.1:5433/qa_metadata_test_sdd" \
    TEST_NEO4J_URI=bolt://localhost:7688 \
    uv run pytest app/tests/unit/test_document_pipeline_models.py \
      app/tests/unit/test_document_receive.py app/tests/unit/test_orm_schema_ssot.py \
      app/tests/integration/test_document_version_migration.py \
      app/tests/integration/test_document_upload_async_api.py \
      app/tests/integration/test_document_versions_api.py \
      app/tests/integration/test_document_worker.py \
      app/tests/integration/test_document_processing_api.py \
      app/tests/integration/test_document_catalog_api.py -q
  ```
- [ ] 迁移双向：`alembic downgrade 0175 && alembic upgrade head && alembic check`（既有 3 红除外）
- [ ] 前端：`npx vitest run && npx tsc --noEmit` 全绿
- [ ] 本地冒烟（栈已在跑）：上传新文件（v1 PENDING→worker 发布）→ 换版上传新字节（v2）→ SUCCEEDED 后列表版本号/投影已切 → 检索命新内容 → 同字节 409 → 版本抽屉三态 → 删文档 version 行清、对象留
- [ ] ruff check（只查改动文件）

## 明确不做（后续批次）

parse_run + 统一解析 JSON + 复核（批 2a）、格式引擎（批 2b）、Milvus v2 + index_run + 版本化集合 + 检索双读（批 3）、回退到旧版本（批 3）、图谱证据化（批 4）、删单个版本 API、同字节换版本号白名单、版本行保留期清理。

## 关键陷阱（写给实现者）

1. **部分唯一索引双向一致**：ORM `postgresql_where=sa.text("status IN ('PENDING','PUBLISHED')")` 与迁移 `postgresql_where=sa.text(...)` 逐字一致，并注册 `_PARTIAL_UNIQUE_PREDICATES` —— 漏一处 `test_orm_schema_ssot` 就红。
2. **插新 PENDING 前必须先 SUPERSEDED 旧 PENDING**（同事务），否则撞 `uq_document_version_active_catalog`。
3. **发布切换带 CAS**：`WHERE status='PENDING'` / EXISTS 谓词，过期执行者/竞态下 0 行空转，绝不覆盖赢家。
4. **删版本不删源对象** —— MinIO 内容寻址共享，删对象 = 可能毁掉别的文档的原件。
5. **双注册**：`main.py` + `_testapp.py` 漏一个，集成测试 404。
6. **receipt camelCase**（`versionNo`/`publishedStatus`）——前端契约以此为准。
