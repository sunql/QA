# 批 2a：统一解析 JSON + parse_run 落盘 + 复核底座 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 解析结果落库（parse_run + document_block）+ blocks/runs/review API + 前端抽屉轻对照，建立复核/定位/重建底座。

**Architecture:** Worker PARSE 段把 `TextBlock[]` 映射为 `document_block` 行（分批插入）并登记 `document_parse_run`（run_no 递增 + supersedes 审计链）；切分/索引逻辑不动（批 3 才从块行切分）。复核 = 旁路修正（original_text 不可变 + revision CAS）。

**Tech Stack:** FastAPI + SQLAlchemy 2 async + Alembic + 真实 PostgreSQL + React/TS + vitest。

**Spec:** `docs/superpowers/specs/2026-11-29-document-parse-batch2a-design.md`

## Global Constraints

- **迁移 `0177`**：`down_revision = "0176"`；两新表零回填；CHECK 钉住枚举（`quality_status IN ('PENDING','READY','FAILED')`、`block_type IN ('text')`、`review_status IN ('AUTO','CONFIRMED','CORRECTED')`）；downgrade 对称
- **UNIQUE 约束 ORM⇄迁移一致**（本仓 drift 已知坑）：`(version_id, run_no)`、`(parse_run_id, block_no)`、`(parse_run_id, block_id)`
- **块 ID 确定性**：`b_{run_no}_{block_no:04d}`（run 内唯一）
- **落块分批**：每批 500，`autoflush=False` ⇒ add 后显式 flush
- **supersedes 审计链**：新 run 的 `supersedes_id` = 该版本当前最新 run（**任意状态**，含 FAILED）
- **旁路修正**：复核不门控索引主链；CORRECT ⇒ `text` 更新 + `original_text` 不动 + `revision+1` + `review_status=CORRECTED`；CONFIRM ⇒ 仅状态、revision 不变；CAS `expectedRevision` 不匹配 ⇒ 409
- **复核 admin-only**；blocks/runs 读取 = 任意有密级权限用户
- **解析空白 = 失败**：`not blocks` ⇒ run FAILED（沿用批 0「文档解析结果为空」语义）
- **删除语义**：`deleteDocument` 连带删 parse_run + document_block（批 1 指针清理/版本行删除**同事务内追加**，顺序在版本行删除之前或之后均可——两者只被 catalog RESTRICT 约束）；MinIO 对象仍不动
- **旧接口/切分逻辑零回归**：`split_by_paragraphs` 不动；upload-async 契约冻结
- 真实 PostgreSQL（`TEST_DATABASE_URL` → `qa_metadata_test_sdd:5433`，`TEST_NEO4J_URI=bolt://localhost:7688`）；Python `camelCase` 函数、`UPPER_SNAKE_CASE` 常量；fail-fast；单文件 ≤800 行；ruff 只查改动文件；禁新增依赖
- 前端：TS 严格、无 `any`、不用 `.at()`、不可变更新、无 console.log；admin 判定 `(user?.roles ?? []).includes("admin")`
- 基线红不算：`test_document_catalog_api.py` 2 个匿名 403；ruff B008 Depends；alembic check 3 红

## 文件结构图

```
backend/
  app/domain/document_pipeline_models.py   # + DocumentParseRun / DocumentBlock
  alembic/versions/0177_document_parse_batch2a.py
  app/workers/document_worker.py           # _executePipeline PARSE 段落盘
  app/api/v1/document_versions.py          # +GET blocks / +GET runs / +POST review
  app/services/document_service.py         # deleteDocument 级联追加
frontend/
  src/api/document.ts                      # listParseRuns/listParseBlocks/reviewParseBlock
  src/components/documents/DocumentParseDrawer.tsx   # 新：抽屉轻对照
  src/pages/DocumentsPage.tsx              # 「解析块」行入口
  src/tests/DocumentParse.test.tsx         # 新测试
```

---

### Task 1: DocumentParseRun / DocumentBlock 模型 + 迁移 0177

**Files:**
- Modify: `backend/app/domain/document_pipeline_models.py`（追加两模型）
- Create: `backend/alembic/versions/0177_document_parse_batch2a.py`
- Test: `backend/app/tests/unit/test_document_pipeline_models.py`（追加）、`backend/app/tests/integration/test_document_parse_migration.py`（新建）

**Interfaces:**
- Produces: ORM `DocumentParseRun` / `DocumentBlock`；常量 `PARSE_STATUS_PENDING/READY/FAILED`、`BLOCK_TYPE_TEXT`、`REVIEW_STATUS_AUTO/CONFIRMED/CORRECTED`。后续任务全部 `from app.domain.document_pipeline_models import ...`。

- [ ] **Step 1: 写失败测试**（追加到 `test_document_pipeline_models.py`）

```python
def test_document_parse_run_fields_exist() -> None:
    cols = {c.name for c in DocumentParseRun.__table__.columns}
    assert cols == {
        "id", "version_id", "run_no", "parser_name", "parser_config_hash",
        "schema_version", "block_count", "page_count", "quality_status",
        "supersedes_id", "error_code", "error_message",
        "created_time", "updated_time",
    }


def test_document_block_fields_exist() -> None:
    cols = {c.name for c in DocumentBlock.__table__.columns}
    assert cols == {
        "id", "parse_run_id", "block_no", "block_id", "block_type",
        "text", "original_text", "locator", "section_path",
        "revision", "review_status", "reviewed_by", "reviewed_at",
        "created_time", "updated_time",
    }


def test_document_block_unique_constraints() -> None:
    names = {i.name for i in DocumentBlock.__table__.indexes if i.unique}
    assert "uq_document_block_no" in names
    assert "uq_document_block_block_id" in names
```

集成测试 `test_document_parse_migration.py`：迁移 round-trip（downgrade 0176 → upgrade head，照 `test_document_version_migration.py` 的模式逐字复制结构，断言两表存在 + CHECK 生效 + 零回填）。

- [ ] **Step 2: 跑测试确认失败**

- [ ] **Step 3: 写模型**（`document_pipeline_models.py` 追加；imports 复用文件头既有 `Base, BigIntFk, BigIntPk, TimestampMixin` + 补 `Text`/`JSONB`——JSONB 文件内已 import）

```python
PARSE_STATUS_PENDING = "PENDING"
PARSE_STATUS_READY = "READY"
PARSE_STATUS_FAILED = "FAILED"
BLOCK_TYPE_TEXT = "text"
REVIEW_STATUS_AUTO = "AUTO"
REVIEW_STATUS_CONFIRMED = "CONFIRMED"
REVIEW_STATUS_CORRECTED = "CORRECTED"


class DocumentParseRun(Base, TimestampMixin):
    """解析运行清单（批 2a）：一次解析 = 一行，REINDEX 产生新 run。

    supersedes_id 指向该版本**当前最新 run（任意状态，含 FAILED）**——审计链不断。
    quality_status: PENDING（解析中）→ READY（落块完成）/ FAILED。
    """

    __tablename__ = "document_parse_run"

    __table_args__ = (
        Index("uq_document_parse_run_no", "version_id", "run_no", unique=True),
        CheckConstraint(
            "quality_status IN ('PENDING','READY','FAILED')",
            name="ck_document_parse_run_status",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    version_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    run_no: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    parser_name: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    parser_config_hash: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    schema_version: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1)
    block_count: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    page_count: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    quality_status: Mapped[str] = mapped_column(
        sa.String(16), nullable=False, default=PARSE_STATUS_PENDING
    )
    supersedes_id: Mapped[int | None] = mapped_column(BigIntFk, nullable=True)
    error_code: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(sa.Text, nullable=True)


class DocumentBlock(Base, TimestampMixin):
    """解析块行（批 2a）：统一 JSON 的 DB 形态，复核修订的本体。

    text = 当前文本（修正后为新文本）；original_text = 初始识别文本（不可变）。
    revision 为复核 CAS 版本号（CORRECT +1，CONFIRM 不变）。
    """

    __tablename__ = "document_block"

    __table_args__ = (
        Index("uq_document_block_no", "parse_run_id", "block_no", unique=True),
        Index("uq_document_block_block_id", "parse_run_id", "block_id", unique=True),
        Index("ix_document_block_review", "parse_run_id", "review_status"),
        CheckConstraint(
            "block_type IN ('text')", name="ck_document_block_type"
        ),
        CheckConstraint(
            "review_status IN ('AUTO','CONFIRMED','CORRECTED')",
            name="ck_document_block_review_status",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    parse_run_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    block_no: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    block_id: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    block_type: Mapped[str] = mapped_column(
        sa.String(16), nullable=False, default=BLOCK_TYPE_TEXT
    )
    text: Mapped[str] = mapped_column(sa.Text, nullable=False)
    original_text: Mapped[str] = mapped_column(sa.Text, nullable=False)
    locator: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    section_path: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    revision: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    review_status: Mapped[str] = mapped_column(
        sa.String(16), nullable=False, default=REVIEW_STATUS_AUTO
    )
    reviewed_by: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
```

（`DateTime`/`datetime` 的 import 照文件内既有写法；批 0 模型无 DateTime 列则补 import。）

- [ ] **Step 4: 写迁移**（`0177_document_parse_batch2a.py`；docstring 照 0176 格式说明决策；时间列**逐字复制 0176 的写法**；Revision ID: `0177`，`down_revision: "0176"`）

upgrade：`create_table document_parse_run`（含 FK version_id、FK supersedes_id→同表、CHECK）→ `create_table document_block`（含 FK parse_run_id、两 UNIQUE 索引、review 索引、两 CHECK）→ 零回填。downgrade：先 drop document_block 再 drop document_parse_run（对称）。

- [ ] **Step 5: 跑测试 + 迁移双向验证**

```bash
cd backend && PGPW=$(docker exec qa-postgres sh -c 'echo $POSTGRES_PASSWORD')
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:${PGPW}@127.0.0.1:5433/qa_metadata_test_sdd" \
  TEST_NEO4J_URI=bolt://localhost:7688 \
  uv run pytest app/tests/unit/test_document_pipeline_models.py \
    app/tests/integration/test_document_parse_migration.py -q
# round-trip: downgrade 0176 → upgrade head（照批 1 测试文件内嵌的 subprocess 模式）
```

- [ ] **Step 6: Commit**

```bash
git add backend/app/domain/document_pipeline_models.py \
  backend/alembic/versions/0177_document_parse_batch2a.py \
  backend/app/tests/unit/test_document_pipeline_models.py \
  backend/app/tests/integration/test_document_parse_migration.py
git commit -m "feat(datasource): DocumentParseRun/DocumentBlock 模型 + 迁移 0177"
```

---

### Task 2: Worker PARSE 段落盘（run 行 + 分批块行 + supersedes 链）

**Files:**
- Modify: `backend/app/workers/document_worker.py`
- Test: `backend/app/tests/integration/test_document_worker.py`（追加）、`backend/app/tests/integration/test_document_versions_api.py`（REINDEX 链断言追加）

**Interfaces:**
- Consumes: Task 1 模型/常量；`parse_document(content, mime, filename) -> list[TextBlock]`；`_loadCatalogSnapshot`（含 `version_id`）
- Produces: 函数 `persistParseRun(session, *, versionId, blocks, pageCount) -> DocumentParseRun`（同事务写 run+块行，返回 run 行；供 worker 调用；签名以实现为准写进 report）——批 3 的"从块行切分"将复用它

- [ ] **Step 1: 写失败测试**（追加到 `test_document_worker.py`；照该文件既有"驱动 worker 执行 + 真实 DB 断言"模式）

```python
# 1. 上传 INDEX ⇒ worker 消费成功 ⇒ parse_run 1 行 READY、
#    block_count == document_block 行数、locator JSONB 含 page/paragraphNo/sectionName、
#    block_id 形如 b_1_0001、original_text == text、revision==0、review_status==AUTO
# 2. REINDEX（POST /jobs kind=REINDEX）⇒ 新 run run_no=2、supersedes_id == run1.id、
#    旧 run 块行保留（行数不变）
# 3. 落块失败路径（monkeypatch persistParseRun 抛异常）⇒ run FAILED（若已插入）
#    或 job 走批 0 退避、error_message 落库；RETRY ⇒ 新 run run_no 递增（FAILED run 保留）
# 4. 空解析（parse_document 返回 []）⇒ 现状 ValueError 语义不变（不产 run 行）
```

- [ ] **Step 2: 跑测试确认失败**

- [ ] **Step 3: 实现**——`_executePipeline` 在 `parse_document` 成功且非空后、`advanceJobStage` 之前插入落盘段：

```python
    # 1.5) 解析产物落盘（批 2a）：run 行 + 分批块行（独立短事务，失败⇒job 退避重试）
    from app.domain.document_pipeline_models import (
        PARSE_STATUS_READY, DocumentBlock, DocumentParseRun,
    )
    run = await _persistParseRun(
        session_factory,
        versionId=snapshot["version_id"],
        blocks=blocks,
        pageCount=pageCount,
        parserConfigHash=_parseConfigHash(),
    )
```

`_persistParseRun`（同文件新函数，结构照 `_loadCatalogSnapshot` 的 session_factory 模式）：

```python
_BLOCK_INSERT_BATCH = 500

def _parseConfigHash() -> str:
    """解析/切分配置指纹：批 2a 恒 text-blocks+chunk(500,50) 形状，配置变化时此值变。"""
    import hashlib
    from app.services import chunk_splitter
    import inspect
    src = inspect.getsource(split_by_paragraphs) + "text-blocks-v1"
    return hashlib.sha256(src.encode()).hexdigest()[:64]
    # （split_by_paragraphs 从模块顶部 import 已可用；source 指纹保证配置改动 ⇒ hash 变）

async def _persistParseRun(
    session_factory, *, versionId, blocks, pageCount, parserConfigHash
):
    """run 行 + 分批块行；run_no 递增；supersedes = 该版本当前最新 run（任意状态）。"""
    async with session_factory() as session:
        latest = (
            await session.execute(
                select(DocumentParseRun)
                .where(DocumentParseRun.version_id == versionId)
                .order_by(DocumentParseRun.run_no.desc()).limit(1)
            )
        ).scalars().first()
        run = DocumentParseRun(
            version_id=versionId,
            run_no=(latest.run_no + 1) if latest else 1,
            parser_name="text-blocks",
            parser_config_hash=parserConfigHash,
            schema_version=1,
            quality_status=PARSE_STATUS_PENDING,
            supersedes_id=latest.id if latest else None,
        )
        session.add(run)
        await session.flush()
        for start in range(0, len(blocks), _BLOCK_INSERT_BATCH):
            for offset, tb in enumerate(
                blocks[start : start + _BLOCK_INSERT_BATCH], start=start
            ):
                session.add(DocumentBlock(
                    parse_run_id=run.id,
                    block_no=offset + 1,
                    block_id=f"b_{run.run_no}_{offset + 1:04d}",
                    block_type=BLOCK_TYPE_TEXT,
                    text=tb.text,
                    original_text=tb.text,
                    locator={"page": tb.page_number,
                             "paragraphNo": tb.paragraph_no,
                             "sectionName": tb.section_name},
                    section_path=[tb.section_name] if tb.section_name else None,
                ))
            await session.flush()
        run.block_count = len(blocks)
        run.page_count = pageCount
        run.quality_status = PARSE_STATUS_READY
        await session.commit()
        return run
```

失败语义：`_persistParseRun` 抛异常 ⇒ `_executePipeline` 不捕获（job 走批 0 退避）；已 commit 的 run 行保持 PENDING —— **不足**：PENDING run 残留。处理：函数内 try/except，异常时把该 run 置 FAILED + error 再抛：

```python
    except Exception:
        # 落块半途失败：run 标 FAILED（error 落库）后重抛 ⇒ job 批 0 退避；RETRY 产生新 run
        await session.rollback()
        run.quality_status = PARSE_STATUS_FAILED
        run.error_code = "PARSE_PERSIST_FAILED"
        run.error_message = str(exc)[:500]
        session.add(run)
        await session.commit()
        raise
```

（run 行已 flush 有 id；rollback 后按 id 重查置 FAILED —— 实现时读实际 session 状态决定，**契约 = 异常路径后 DB 里该 run 最终态是 FAILED**。）

- [ ] **Step 4: 跑测试**（worker 新用例 + worker 全量 + versions 回归全绿）

- [ ] **Step 5: Commit**

```bash
git add backend/app/workers/document_worker.py backend/app/tests/integration/test_document_worker.py \
  backend/app/tests/integration/test_document_versions_api.py
git commit -m "feat(datasource): Worker 解析产物落盘 —— parse_run + 分批块行 + supersedes 审计链"
```

---

### Task 3: blocks / runs / review API（挂 document_versions.py）

**Files:**
- Modify: `backend/app/api/v1/document_versions.py`
- Test: `backend/app/tests/integration/test_document_parse_api.py`（新建）

**Interfaces:**
- Consumes: Task 1/2 全部；`service.getDocument(session, catalogId, user=...)`（ACL）；批 1 的 `_loadPublishedVersion` 位置模式；审计 `from app.services.audit_service import AuditService`（照 `documents.py` 的 `_audit` 用法：`await _audit.record(session, entity_type="document_block", entity_id=..., action="UPDATE", actor=..., before=..., after=...)` —— 先读 `documents.py:801` 的实参形状照抄）
- Produces:
  - `GET /documents/{catalogId}/versions/{versionId}/blocks?runId&page&blockType&limit&cursor` → `{run:{...}, blocks:[...], nextCursor}`
  - `GET /documents/{catalogId}/versions/{versionId}/runs` → `[{id, runNo, parserName, schemaVersion, blockCount, pageCount, qualityStatus, supersedesId, createdAt}]`
  - `POST /documents/{catalogId}/versions/{versionId}/blocks/{blockId}/review` → 200/409/404

- [ ] **Step 1: 写失败测试**（`test_document_parse_api.py`；真实 PG；种数据用 ORM 直插 run+block 行，照 `test_document_versions_api.py` 的 `_seedCatalog/_seedVersion` helper 模式扩展 `_seedRun/_seedBlock`）

```python
# 1. GET blocks 缺省 = 最新 READY run、block_no 升序、字段集 camelCase
#    （blockId/blockNo/blockType/text/originalText/locator/sectionPath/revision/reviewStatus）
# 2. GET blocks 分页：limit=2 ⇒ nextCursor；cursor 续传无重叠；runId 指定非默认 run
# 3. GET blocks 过滤：page=6、blockType=text；run 不存在 ⇒ 404
# 4. GET runs：run_no 降序、supersedesId/createdAt 在
# 5. POST review CONFIRM：review_status=CONFIRMED、revision 不变、text 不变、reviewed_by/at 落
# 6. POST review CORRECT：text 更新、original_text 不变、revision+1、CORRECTED、审计行存在
# 7. POST review CAS：expectedRevision 过期 ⇒ 409
# 8. 非 admin review ⇒ 403；无密级权限 GET ⇒ 403；catalog/version 不存在 ⇒ 404
# 9. review 请求体校验：action 非法 ⇒ 422；CORRECT 无 correctedText ⇒ 422
```

- [ ] **Step 2: 跑测试确认失败**

- [ ] **Step 3: 实现三个端点**（`document_versions.py` 追加；路由 path 用 `{catalogId:int}/versions/{versionId:int}/...`；ACL 先行 `service.getDocument` + 校验 version 属于该 catalog —— `versionId` 查不到或 `version.catalog_id != catalogId` ⇒ 404）

GET blocks 关键查询：

```python
run = 指定 runId 或（quality_status=READY 按 run_no desc 第一行）；无 READY 且未指定 ⇒ 404
stmt = (select(DocumentBlock)
        .where(DocumentBlock.parse_run_id == run.id)
        .order_by(DocumentBlock.block_no.asc())
        .limit(limit + 1))
if cursor: stmt = stmt.where(DocumentBlock.block_no > cursor)
rows = ...; nextCursor = rows[-1].block_no if len(rows) > limit else None
# page/blockType 过滤：locator->>'page' 的 JSONB 过滤或 Python 侧过滤（实现时选 SQL 端，
# locator->>'page' = :page 文本比较即可——page 是整数但 JSONB 提取为文本，两边转 str 比较）
```

POST review 关键逻辑（单事务）：

```python
block = 按块查（JOIN run 校验 version_id）；无 ⇒ 404
if payload.expectedRevision != block.revision:
    raise HTTPException(409, "块已被他人修订，请刷新后重试")
if payload.action == "CORRECT":
    if not payload.correctedText or not payload.correctedText.strip():
        raise HTTPException(422, "correctedText 不能为空")
    block.text = payload.correctedText.strip()
    block.revision += 1
block.review_status = REVIEW_STATUS_CONFIRMED if payload.action == "CONFIRM" else REVIEW_STATUS_CORRECTED
block.reviewed_by = admin.userId; block.reviewed_at = now(UTC)
await _audit.record(...)  # 照 documents.py:801 形状；before/after 含 text/revision/reviewStatus
await session.commit()
```

（`expectedRevision` 必填：缺省 ⇒ 422——防止客户端不带 CAS 盲写。）

- [ ] **Step 4: 跑测试**（新文件 + versions/worker/upload-async 回归全绿）

- [ ] **Step 5: Commit**

```bash
git add backend/app/api/v1/document_versions.py backend/app/tests/integration/test_document_parse_api.py
git commit -m "feat(datasource): blocks/runs/review API —— 分页游标 + CAS 修订链 + 审计"
```

---

### Task 4: deleteDocument 级联 parse_run/block 行

**Files:**
- Modify: `backend/app/services/document_service.py`（deleteDocument）
- Test: `backend/app/tests/integration/test_document_catalog_api.py`（追加）

**Interfaces:**
- Consumes: 批 1 的删除序（指针清理 → job 行 → 版本行 → catalog）；批 0 的 RESTRICT FK 链
- Produces: 删除序追加 run 行 + block 行（**在版本行删除之前** —— parse_run.version_id RESTRICT 指向 version，先删 run 再删 version；block 依赖 run 同理先 block）

- [ ] **Step 1: 写失败测试**（照批 1 的 `test_delete_document_cascades_version_rows_keeps_objects` 模式：种 catalog+版本+run+块+job，DELETE ⇒ 204 且 run/block/version/job 行全 0、对象仍在）

- [ ] **Step 2: RED（FK 违约实捕）→ Step 3: 实现**——deleteDocument 在批 1 的版本行 delete 之前追加：

```python
        # 批 2a：解析产物级联删。顺序：先 block（依赖 run）再 run（依赖 version）
        # —— parse_run.version_id / document_block.parse_run_id 均为 RESTRICT FK。
        await session.execute(
            delete(DocumentBlock).where(
                DocumentBlock.parse_run_id.in_(
                    select(DocumentParseRun.id).where(
                        DocumentParseRun.version_id == entity.id
                    )
                )
            )
        )
        await session.execute(
            delete(DocumentParseRun).where(
                DocumentParseRun.version_id == entity.id
            )
        )
```

（import `DocumentBlock, DocumentParseRun` 照 `DocumentVersion` 的 import 行追加。）

- [ ] **Step 4: 跑测试**（catalog 删除族 + versions/parse API 回归）

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/document_service.py backend/app/tests/integration/test_document_catalog_api.py
git commit -m "feat(datasource): deleteDocument 级联删解析产物（block→run→version 顺序）"
```

---

### Task 5: 前端抽屉轻对照（解析块 + admin 修正）

**Files:**
- Modify: `frontend/src/api/document.ts`
- Create: `frontend/src/components/documents/DocumentParseDrawer.tsx`
- Modify: `frontend/src/pages/DocumentsPage.tsx`
- Test: `frontend/src/tests/DocumentParse.test.tsx`（新建）

**Interfaces:**
- Consumes: Task 3 端点；批 1 抽屉模式（`DocumentVersionDrawer.tsx` 的结构：开抽屉拉取 + 手动刷新 + antd Table）；admin 判定 `(user?.roles ?? []).includes("admin")`；`pickErrorMessage`（409/422 提示）
- Produces:
  - `listParseRuns(catalogId, versionId): Promise<ParseRunRow[]>`
  - `listParseBlocks(catalogId, versionId, opts?: {runId?, page?, blockType?, limit?, cursor?}): Promise<{run: ParseRunRow; blocks: ParseBlockRow[]; nextCursor: number | null}>`
  - `reviewParseBlock(catalogId, versionId, blockId, body: {action: "CONFIRM"|"CORRECT"; correctedText?: string; expectedRevision: number}): Promise<void>`
  - `interface ParseBlockRow { blockId: string; blockNo: number; blockType: string; text: string; originalText: string; locator: {page?: number|null; paragraphNo?: number|null; sectionName?: string|null}; revision: number; reviewStatus: "AUTO"|"CONFIRMED"|"CORRECTED" }`

- [ ] **Step 1: 写失败测试**（照 `DocumentVersion.test.tsx` mock 模式）

```tsx
it("抽屉打开拉 runs+blocks（默认最新 READY run），渲染块列表与 run 元信息条");
it("分页游标：加载更多拼接下一页，无重叠");
it("admin 修正文本成功链：POST review CORRECT（expectedRevision 取当前值）后列表刷新");
it("409 冲突：显示后端 message 并提示刷新，不静默");
it("非 admin 无修正/确认按钮（列表只读）");
```

- [ ] **Step 2: RED → Step 3: 实现**

- API 层：httpClient GET（带 params）+ POST review；`ProcessingStatus` 不动。
- `DocumentParseDrawer.tsx`：props `{open, catalogId, versionId, documentName, onClose}`；内部状态 `runs/blocks/nextCursor/selectedRunId`；开抽屉 `Promise.all([listParseRuns, listParseBlocks])`；「加载更多」用 cursor 续传拼接（不可变 spread）；run 元信息条（解析器/schema 版本/块数/页数/状态标签 READY 绿 PENDING 蓝 FAILED 红）；块行显示 blockNo/locator.page/sectionName/text + review 标签（AUTO 灰 / CONFIRMED 绿 / CORRECTED 蓝）；admin 额外「修正」（Popover/Modal textarea 提交 CORRECT）与「确认」（CONFIRM）；409/422 走 `pickErrorMessage` + `message.error` + 自动刷新列表。
- `DocumentsPage.tsx`：行操作区加「解析块」（与「版本历史」并列，全部用户可见；需该行的 versionId —— DocumentRead 若无 publishedVersionId 字段则用列表行现有 version 投影 + GET /runs 兜底：**实现前先读 DocumentRead 形状**，若后端列表未透出 versionId，则在 drawer 打开时先调 `GET /versions` 取最新 PUBLISHED 的 id —— 把这个决定写进 report）。
- 约定：无 any/.at()/console.log；命名常量（LIMIT=50 等）；抽屉文件 ≤400 行。

- [ ] **Step 4: 全量验证**

```bash
cd frontend && npx vitest run src/tests/DocumentParse.test.tsx && npx vitest run && npx tsc --noEmit
```

- [ ] **Step 5: Commit**

```bash
git add frontend/src/api/document.ts frontend/src/components/documents/DocumentParseDrawer.tsx \
  frontend/src/pages/DocumentsPage.tsx frontend/src/tests/DocumentParse.test.tsx
git commit -m "feat(datasource-ui): 解析块抽屉 —— 轻对照 + admin 行内复核修正"
```

---

## 验证清单

- [ ] 后端全量相关（真实 PG）：
  ```bash
  cd backend && PGPW=$(docker exec qa-postgres sh -c 'echo $POSTGRES_PASSWORD')
  TEST_DATABASE_URL="postgresql+asyncpg://qa_user:${PGPW}@127.0.0.1:5433/qa_metadata_test_sdd" \
    TEST_NEO4J_URI=bolt://localhost:7688 \
    uv run pytest app/tests/unit/test_document_pipeline_models.py \
      app/tests/integration/test_document_parse_migration.py \
      app/tests/integration/test_document_parse_api.py \
      app/tests/integration/test_document_worker.py \
      app/tests/integration/test_document_versions_api.py \
      app/tests/integration/test_document_upload_async_api.py \
      app/tests/integration/test_document_processing_api.py \
      app/tests/integration/test_document_catalog_api.py -q
  ```
- [ ] 迁移双向：downgrade 0176 → upgrade head → `alembic check`（既有 3 红除外）
- [ ] 前端全量 + tsc
- [ ] 本地冒烟：上传 docx ⇒ SUCCEEDED ⇒ 「解析块」抽屉见块列表/locator ⇒ admin 修正一块 ⇒ 409 并发场景 ⇒ REINDEX 后 run 链
- [ ] ruff 只查改动文件

## 明确不做（后续批次）

格式引擎与 bbox/table/clause 类型（批 2b）、复核门控主链与门槛配置、MinIO artifact 镜像 + index_run（批 3）、chunk 从块行切分（批 3）、跳转定位高亮（批 2b）、REPARSE/REGRAPH、复核工作台完整 UI、块行保留期清理。

## 关键陷阱（写给实现者）

1. **RESTRICT FK 删除顺序**：block→run→version→catalog；批 1 的指针清理仍在最前。
2. **落块失败 run 置 FAILED 的契约**：异常路径结束后 DB 里该 run 最终态必须是 FAILED（不是 PENDING 残留）—— 实现时注意 rollback 后按 id 重查。
3. **`_parseConfigHash` 必须真反映配置**：用 `inspect.getsource(split_by_paragraphs)` 指纹（配置/实现变化 ⇒ hash 变 ⇒ 重建可比对）；不要写死常量。
4. **分页游标是 block_no**（整数），不是 offset；`limit+1` 探测 nextCursor。
5. **locator JSONB 的 page 过滤**：`locator->>'page'` 是文本，比较两边转 str。
6. **review 的 expectedRevision 必填**（缺省 422 而非默认 0）—— 防 CAS 盲写。
7. **前端 versionId 来源**：DocumentRead 形状先读再定（透出则直用，未透出则 GET /versions 兜底），写进 report。
