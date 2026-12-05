# 生效时间闸门（交付 3 缺项）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `effective_at` 在未来的版本：解析与 v2 索引照常完成并 VERIFIED，但**不写 v1、不切 v2 指针、不切版本指针/投影**；到期后由 Worker 空闲轮登记 `INDEX_ONLY` 任务，由既有链路完成切换。`effective_at` 为空或 ≤ 今天的版本行为逐字不变。

**Architecture:** 新增 `document_version_publish_gate.py`（纯函数 `isVersionPublishDue` + 两个薄编排 `gatedVersionPublish` / `runGatedIndexAndPublish`），Worker 完整管线与 INDEX_ONLY 管线都经它调用既有 `runIndexForVersion` / `verifyAndPublishIndexRun`（新增 `writeV1` / `deferPointer` 关键字参数）；新增 `document_version_promotion_service.py`（`promoteDueVersions` 到期候选 → 登记 `INDEX_ONLY` job），`runOnce` 空闲时调用（60s 节流）。

**Tech Stack:** FastAPI + SQLAlchemy 2 async + Alembic（无新迁移）+ 真实 PG；既有 Worker/发布链。

**Spec:** `docs/superpowers/specs/2026-12-05-effective-time-publish-gate-design.md`

## Global Constraints

- **到期判定**：`effective_at is None or effective_at <= today`（`today = datetime.now(UTC).date()`）⇒ 可发布；否则延后。不引入本地时区。
- **未到期版本**：解析、v2 影子写、对账**照常**（run 落 VERIFIED）；**跳过 v1 删旧写新**；**不切 `published_index_run_id`**；**不切 `published_version_id`/不刷 catalog 投影**；版本保持 PENDING；job 仍 SUCCEEDED。
- **到期**：周期任务登记 `kind='INDEX_ONLY'`、`stage='INDEX'`、`state='QUEUED'` 的任务，由既有链路补写 v1 + 发布；**不新造第二条 v1/v2 写路径**。
- **同步上传路径不 gate**（`document_sync_index_service` 直接 PUBLISHED，A5/脚本依赖即时发布）。
- **无新迁移、无新表、无新 job 状态**；`job.kind` 沿用既有 `FULL`/`INDEX_ONLY`（`app/services/document_reindex_service.py:38-39`）。
- 真实 PG 测试：`TEST_DATABASE_URL=postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd`、`TEST_NEO4J_URI=bolt://localhost:7688`；**串行单进程**；跑任何 pytest 前先 `pgrep -fl pytest`（有别的 pytest 进程就停下报告，不要 kill 别人进程）。
- `app/workers/document_worker.py` 当前 **798 行**（≤800 硬上限）——本批改动必须**净减或持平**（用门模块的薄编排替换内联调用）。
- 不可变数据；显式错误处理；函数 < 50 行；文件 ≤ 800；`camelCase` 函数 / `UPPER_SNAKE_CASE` 常量 / ORM 字段 snake_case；ruff 只查改动文件（既有债不算）。
- 基线红不算：catalog 2（`test_create_get_roundtrip` / `test_list_filter_by_security_level`）、`test_orm_check_constraints` 2 红、菜单 2 红、chat 流式 1 红、alembic check 既有 diff、ruff 既有 import 债。

## 文件结构图

```
backend/
  app/services/document_version_publish_gate.py       # 新：到期判定 + gatedVersionPublish + runGatedIndexAndPublish
  app/services/document_version_promotion_service.py  # 新：promoteDueVersions + 节流包装
  app/services/document_index_service.py              # 改：runIndexForVersion(writeV1: bool = True)
  app/services/document_index_publish_service.py      # 改：verifyAndPublishIndexRun(deferPointer: bool = False) + deferred 返回
  app/workers/document_worker.py                      # 改：两处调用换薄编排 + runOnce 空闲促进
  app/services/document_reindex_service.py            # 改：INDEX_ONLY 管线调用换薄编排
  app/api/v1/document_jobs.py                         # 改：/processing 加 publishState/effectiveAt
  app/tests/unit/test_document_version_publish_gate.py            # 新
  app/tests/integration/test_document_worker.py                  # 追加：延后/正常两用例
  app/tests/integration/test_document_version_promotion.py        # 新
  app/tests/integration/test_document_processing_publish_state.py # 新
```

---

### Task 1: 闸门纯函数 + Worker/INDEX_ONLY 接入

**Files:**
- Create: `backend/app/services/document_version_publish_gate.py`
- Create: `backend/app/tests/unit/test_document_version_publish_gate.py`
- Modify: `backend/app/services/document_index_service.py`（`runIndexForVersion` 加 `writeV1`）
- Modify: `backend/app/services/document_index_publish_service.py`（`verifyAndPublishIndexRun` / `_verifyAndPublishInner` / `_promoteAndSwitchPointer` 加 `deferPointer`，返回加 `deferred`）
- Modify: `backend/app/workers/document_worker.py`（`_executePipeline` 换薄编排 + `_buildVersionPublish` 调用点换 `gatedVersionPublish`）
- Modify: `backend/app/services/document_reindex_service.py`（`_executeIndexOnlyPipeline` 同上）
- Test: `backend/app/tests/integration/test_document_worker.py`（追加 2 用例）

**Interfaces:**
- Produces:
  - `todayUtc() -> date`
  - `isVersionPublishDue(effectiveAt: date | None, *, today: date) -> bool`
  - `gatedVersionPublish(snapshot: dict) -> dict | None`（未到期 ⇒ `None`）
  - `async runGatedIndexAndPublish(session_factory, *, jobId, snapshot, chunks, embeddings, parseRunId, catalogId) -> dict`（返回 `runIndexForVersion` 原 dict + `published`/`deferred`/`publishDue`）
  - `runIndexForVersion(..., writeV1: bool = True)`；`verifyAndPublishIndexRun(..., deferPointer: bool = False) -> {"state","published","retired","deferred"}`
- Consumes: `_buildVersionPublish`（`app/workers/document_worker.py:451`，惰性导入避免环）。

- [ ] **Step 1: 写失败测试（纯函数）**

```python
# backend/app/tests/unit/test_document_version_publish_gate.py
"""生效时间闸门纯函数（交付 3 缺项）。"""
from __future__ import annotations

from datetime import date

from app.services.document_version_publish_gate import (
    gatedVersionPublish,
    isVersionPublishDue,
)

TODAY = date(2026, 12, 5)


def test_none_effective_is_due() -> None:
    assert isVersionPublishDue(None, today=TODAY) is True


def test_past_and_today_are_due() -> None:
    assert isVersionPublishDue(date(2026, 12, 1), today=TODAY) is True
    assert isVersionPublishDue(TODAY, today=TODAY) is True


def test_future_is_not_due() -> None:
    assert isVersionPublishDue(date(2026, 12, 20), today=TODAY) is False


def _pendingSnapshot(effectiveAt: date | None) -> dict:
    return {
        "version_id": 7,
        "version_status": "PENDING",
        "version_label": "v2.0",
        "source_url": "s3://b",
        "version_sha256": "b" * 64,
        "version_effective_at": effectiveAt,
        "version_mime_type": "text/plain",
        "version_file_size": 3,
    }


def test_gated_version_publish_returns_none_when_not_due() -> None:
    from datetime import timedelta

    future = date.today() + timedelta(days=10)
    assert gatedVersionPublish(_pendingSnapshot(future)) is None


def test_gated_version_publish_returns_publish_dict_when_due() -> None:
    from datetime import timedelta

    past = date.today() - timedelta(days=1)
    result = gatedVersionPublish(_pendingSnapshot(past))
    assert result is not None and result["version_id"] == 7
```

- [ ] **Step 2: RED**

Run: `.venv/bin/python -m pytest app/tests/unit/test_document_version_publish_gate.py -q -p no:randomly`
Expected: `ModuleNotFoundError: app.services.document_version_publish_gate`。

- [ ] **Step 3: 实现门模块**

```python
# backend/app/services/document_version_publish_gate.py
"""生效时间闸门（交付 3 缺项）：未到 ``effective_at`` 的版本不替换在服务版本。

- 判定是纯函数（``isVersionPublishDue``）；
- ``gatedVersionPublish``：Worker 完成时的版本切换参数（未到期 ⇒ ``None``，
  ``finishJob`` 既有语义即「不切换」）；
- ``runGatedIndexAndPublish``：索引 + 发布链的薄编排——未到期时**跳过 v1 删旧写新**
  且**只把 v2 run 置 VERIFIED、不切指针**（v1 集合无版本维度，提前写会立刻替换旧版）。

不 gate 同步上传路径（legacy 即时发布语义）。
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Any

logger = logging.getLogger(__name__)


def todayUtc() -> date:
    """当前 UTC 日期（唯一时钟口径）。"""
    return datetime.now(UTC).date()


def isVersionPublishDue(effectiveAt: date | None, *, today: date) -> bool:
    """``effective_at`` 为空或 ≤ today ⇒ 可发布。"""
    return effectiveAt is None or effectiveAt <= today


def gatedVersionPublish(snapshot: dict[str, Any]) -> dict[str, Any] | None:
    """快照 → 版本切换参数；未到期或非 PENDING ⇒ ``None``。"""
    from app.workers.document_worker import _buildVersionPublish

    if not isVersionPublishDue(snapshot.get("version_effective_at"), today=todayUtc()):
        return None
    return _buildVersionPublish(snapshot)


async def runGatedIndexAndPublish(
    session_factory: Any,
    *,
    jobId: int,
    snapshot: dict[str, Any],
    chunks: list[Any],
    embeddings: list[Any],
    parseRunId: int | None,
    catalogId: int,
) -> dict[str, Any]:
    """索引 + 发布链（完整管线与 INDEX_ONLY 管线共用）。

    未到期：``writeV1=False``（v1 集合保持旧版）+ ``deferPointer=True``（run 仍
    VERIFIED，指针不动）。绝不抛（与既有发布链同失败面）。
    """
    from app.services.document_index_publish_service import verifyAndPublishIndexRun
    from app.services.document_index_service import (
        V2_STATUS_WRITTEN,
        runIndexForVersion,
    )

    publishDue = isVersionPublishDue(
        snapshot.get("version_effective_at"), today=todayUtc()
    )
    indexResult = await runIndexForVersion(
        session_factory,
        jobId=jobId,
        snapshot=snapshot,
        chunks=chunks,
        embeddings=embeddings,
        parseRunId=parseRunId,
        writeV1=publishDue,
    )
    published = False
    deferred = False
    if indexResult["v2Status"] == V2_STATUS_WRITTEN:
        publishResult = await verifyAndPublishIndexRun(
            session_factory,
            indexRunId=indexResult["indexRunId"],
            catalogId=catalogId,
            deferPointer=not publishDue,
        )
        published = bool(publishResult.get("published"))
        deferred = bool(publishResult.get("deferred"))
    if not publishDue:
        logger.info(
            "版本未到生效时间，延后发布：catalog_id=%s version_id=%s effective_at=%s",
            catalogId,
            snapshot.get("version_id"),
            snapshot.get("version_effective_at"),
        )
    return {**indexResult, "published": published, "deferred": deferred, "publishDue": publishDue}
```

`document_index_service.runIndexForVersion` 签名加 `writeV1: bool = True`，v1 段改为：

```python
    try:
        if writeV1:
            _writeV1(snapshot=snapshot, chunks=chunks, embeddings=embeddings)
    except Exception:
        if indexRunId is not None:
            await markIndexRunFailed(
                session_factory, indexRunId=indexRunId, errorCode=ERROR_CODE_V1_WRITE
            )
        raise
```

`document_index_publish_service`：

```python
async def verifyAndPublishIndexRun(
    session_factory, *, indexRunId: int, catalogId: int, deferPointer: bool = False
) -> dict[str, Any]:
    try:
        return await _verifyAndPublishInner(
            session_factory, indexRunId=indexRunId, catalogId=catalogId,
            deferPointer=deferPointer,
        )
    except Exception as exc:  # noqa: BLE001 —— 发布链绝不注入 v1 热路径
        logger.warning("v2 发布链异常（保持现状不阻塞调用方）：indexRunId=%s catalogId=%s err=%r",
                       indexRunId, catalogId, exc)
        return {"state": None, "published": False, "retired": [], "deferred": False}
```

`_verifyAndPublishInner(..., deferPointer: bool = False)`：三个早退分支的返回 dict 补 `"deferred": False`；尾部改为

```python
    published, state, deferred = await _promoteAndSwitchPointer(
        session_factory, indexRunId=indexRunId, catalogId=catalogId,
        deferPointer=deferPointer,
    )
    retired = await _retireExcessVerifiedRuns(
        session_factory, versionId=run.version_id, catalogId=catalogId
    )
    return {"state": state, "published": published, "retired": retired, "deferred": deferred}
```

`_promoteAndSwitchPointer(..., deferPointer: bool = False) -> tuple[bool, str, bool]`：

```python
    async with session_factory() as session:
        run = await session.get(DocumentIndexRun, indexRunId)
        if run is None:
            return False, INDEX_RUN_STATE_WRITTEN, False
        if run.state == INDEX_RUN_STATE_WRITTEN:
            run.state = INDEX_RUN_STATE_VERIFIED
            run.error_code = None
        flipped = None
        if not deferPointer:
            flipped = (
                await session.execute(
                    _PUBLISH_POINTER_SQL,
                    {"run_id": indexRunId, "catalog_id": catalogId, "version_id": run.version_id},
                )
            ).first()
        await session.commit()
    return flipped is not None, INDEX_RUN_STATE_VERIFIED, deferPointer
```

Worker `_executePipeline`：删除 `from app.services.document_index_publish_service import verifyAndPublishIndexRun` 与 `from app.services.document_index_service import V2_STATUS_WRITTEN, runIndexForVersion` 两行 import，加 `from app.services.document_version_publish_gate import gatedVersionPublish, runGatedIndexAndPublish`；把

```python
    indexResult = await runIndexForVersion(
        session_factory, jobId=jobId, snapshot=snapshot, chunks=chunks,
        embeddings=embeddings, parseRunId=parseRunId,
    )
    if indexResult["v2Status"] == V2_STATUS_WRITTEN:
        await verifyAndPublishIndexRun(
            session_factory, indexRunId=indexResult["indexRunId"], catalogId=catalogId,
        )
```

替换为

```python
    await runGatedIndexAndPublish(
        session_factory, jobId=jobId, snapshot=snapshot, chunks=chunks,
        embeddings=embeddings, parseRunId=parseRunId, catalogId=catalogId,
    )
```

返回行改为 `return PipelineResult(pageCount=pageCount, publish=gatedVersionPublish(snapshot))`。

`document_reindex_service._executeIndexOnlyPipeline`：同样删除两行 import、替换索引+发布块为 `runGatedIndexAndPublish(...)`，返回 `publish=gatedVersionPublish(snapshot)`（`V2_STATUS_WRITTEN` 若不再使用则一并从 import 移除）。

⚠️ 改完 `wc -l app/workers/document_worker.py` 必须 ≤ 800（预期净减约 5 行）。

- [ ] **Step 4: 写 Worker 集成测试（追加到 `test_document_worker.py` 末尾）**

```python
def _stubV2Reconciled(monkeypatch: pytest.MonkeyPatch) -> None:
    """让 v2 对账通过：按 limit 返回等量可读行（计数 == expected_count）。"""
    import app.infrastructure.milvus_client as milvusModule

    def _rows(expr, *, outputFields=None, limit=10, **kwargs):
        return [{"document_id": "DOC-X", "page_number": 1}] * int(limit)

    monkeypatch.setattr(milvusModule, "queryDocumentChunksV2", _rows)


async def _seedDeferredCatalog(
    sessionFactory: async_sessionmaker[AsyncSession], *, effectiveAt
) -> tuple[int, int, int]:
    """catalog + PUBLISHED v1（指针已设）+ PENDING v2（effectiveAt 指定）+ QUEUED job。"""
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PENDING,
        VERSION_STATUS_PUBLISHED,
    )

    catalogId = await _seedCatalog(
        sessionFactory, storageUrl="s3://qa-knowledge-sources/a.txt", contentHash="a" * 64
    )
    oldVersionId = await _seedVersion(
        sessionFactory, catalogId, versionNo=1, label="v1.0",
        sourceKey="s3://qa-knowledge-sources/a.txt",
        status=VERSION_STATUS_PUBLISHED, sha256="a" * 64,
    )
    await _setPublishedPointer(sessionFactory, catalogId, oldVersionId)
    newVersionId = await _seedVersion(
        sessionFactory, catalogId, versionNo=2, label="v2.0",
        sourceKey="s3://qa-knowledge-sources/b.txt",
        status=VERSION_STATUS_PENDING, sha256="b" * 64, effectiveAt=effectiveAt,
    )
    jobId = await _addJob(sessionFactory, catalogId)
    return catalogId, oldVersionId, newVersionId


async def test_future_effective_version_defers_publish(
    sessionFactory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    """未到期：job SUCCEEDED、v1 未写、run VERIFIED、两个指针都不动、版本仍 PENDING。"""
    from datetime import date, timedelta

    import app.infrastructure.milvus_client as milvusModule
    from app.domain.document_index_models import DocumentIndexRun
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PENDING,
        DocumentVersion,
    )

    catalogId, oldVersionId, newVersionId = await _seedDeferredCatalog(
        sessionFactory, effectiveAt=date.today() + timedelta(days=10)
    )
    v1Writes: list[int] = []
    _stubPipelineDeps(monkeypatch, [])
    monkeypatch.setattr(
        milvusModule, "insertDocumentChunks", lambda records: v1Writes.append(len(records))
    )
    _stubV2Reconciled(monkeypatch)

    assert await runOnce(sessionFactory, workerId="worker-defer") == "succeeded"

    assert v1Writes == [], "未到期版本不得写 v1（旧版必须继续服务）"
    catalog = await _loadCatalog(sessionFactory, catalogId)
    assert catalog.published_version_id == oldVersionId
    assert catalog.published_index_run_id is None, "v2 指针不得提前切换"
    async with sessionFactory() as session:
        newVersion = await session.get(DocumentVersion, newVersionId)
        assert newVersion is not None and newVersion.status == VERSION_STATUS_PENDING
        run = (
            await session.execute(
                select(DocumentIndexRun).where(DocumentIndexRun.version_id == newVersionId)
            )
        ).scalars().one()
        assert run.state == "VERIFIED", "索引仍应完成并验证"


async def test_past_effective_version_publishes_as_before(
    sessionFactory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    """到期/过去/空：与现状逐字一致（v1 写 + 版本切换 + 指针前进）。"""
    from datetime import date, timedelta

    import app.infrastructure.milvus_client as milvusModule
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PUBLISHED,
        DocumentVersion,
    )

    catalogId, _oldVersionId, newVersionId = await _seedDeferredCatalog(
        sessionFactory, effectiveAt=date.today() - timedelta(days=1)
    )
    v1Writes: list[int] = []
    _stubPipelineDeps(monkeypatch, [])
    monkeypatch.setattr(
        milvusModule, "insertDocumentChunks", lambda records: v1Writes.append(len(records))
    )
    _stubV2Reconciled(monkeypatch)

    assert await runOnce(sessionFactory, workerId="worker-due") == "succeeded"

    assert len(v1Writes) == 1
    catalog = await _loadCatalog(sessionFactory, catalogId)
    assert catalog.published_version_id == newVersionId
    assert catalog.published_index_run_id is not None
    async with sessionFactory() as session:
        newVersion = await session.get(DocumentVersion, newVersionId)
        assert newVersion is not None and newVersion.status == VERSION_STATUS_PUBLISHED
```

- [ ] **Step 5: GREEN + 回归**

```bash
.venv/bin/python -m pytest app/tests/unit/test_document_version_publish_gate.py -q -p no:randomly
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd' \
TEST_NEO4J_URI='bolt://localhost:7688' \
.venv/bin/python -m pytest app/tests/integration/test_document_worker.py app/tests/integration/test_document_versions_api.py app/tests/integration/test_document_index_run.py -q -p no:randomly
wc -l app/workers/document_worker.py
```
Expected: 纯函数 6 passed；集成全绿（无新增红）；worker ≤ 800 行。

- [ ] **Step 6: Commit**

```bash
git add backend/app/services/document_version_publish_gate.py backend/app/services/document_index_service.py \
  backend/app/services/document_index_publish_service.py backend/app/workers/document_worker.py \
  backend/app/services/document_reindex_service.py backend/app/tests/unit/test_document_version_publish_gate.py \
  backend/app/tests/integration/test_document_worker.py
git commit -m "feat(doc-publish): 生效时间闸门——未到期版本不写 v1、不切指针（纯函数 + Worker/INDEX_ONLY 接入）"
```

---

### Task 2: 到期促进（promoteDueVersions）+ runOnce 接线

**Files:**
- Create: `backend/app/services/document_version_promotion_service.py`
- Create: `backend/app/tests/integration/test_document_version_promotion.py`
- Modify: `backend/app/workers/document_worker.py`（`runOnce` 空闲分支）
- Test: `backend/app/tests/integration/test_document_worker.py`（追加 1 个端到端用例）

**Interfaces:**
- Produces:
  - `async promoteDueVersions(session_factory, *, now: datetime) -> list[int]`（新登记的 job id；**绝不抛**）
  - `async promoteDueVersionsThrottled(session_factory, *, now: datetime) -> list[int]`（60s 节流包装）
  - `PROMOTE_INTERVAL_SECONDS = 60.0`、`resetPromotionThrottle() -> None`（测试用）
- Consumes: Task 1 的 `gatedVersionPublish` / `runGatedIndexAndPublish`（由 `INDEX_ONLY` 管线在到期后走正常发布）。

- [ ] **Step 1: 写失败测试**

```python
# backend/app/tests/integration/test_document_version_promotion.py
"""到期促进：到期 PENDING 版本 → 登记 INDEX_ONLY 任务（真实 PG）。"""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.document_pipeline_models import (
    PARSE_STATUS_READY,
    VERSION_STATUS_PENDING,
    VERSION_STATUS_PUBLISHED,
    DocumentParseRun,
    DocumentProcessingJob,
    DocumentVersion,
)
from app.domain.models import DocumentCatalog
from app.services.document_version_promotion_service import promoteDueVersions

from app.tests import _pg_support

pytestmark = pytest.mark.integration


@pytest.fixture()
async def sessionFactory(pg_engine) -> async_sessionmaker[AsyncSession]:
    """真实 PG 会话工厂（与 test_document_worker.py 同款；进出 TRUNCATE 全库）。"""
    await _pg_support._truncateAll(pg_engine)
    factory = async_sessionmaker(
        pg_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    yield factory
    await _pg_support._truncateAll(pg_engine)


def _utcnow() -> datetime:
    return datetime.now(UTC)


async def _seed(
    factory: async_sessionmaker[AsyncSession],
    *,
    effectiveAt: date | None,
    status: str = VERSION_STATUS_PENDING,
    withReadyRun: bool = True,
    withActiveJob: bool = False,
) -> tuple[int, int]:
    async with factory() as session:
        catalog = DocumentCatalog(
            document_id=f"DOC-{uuid.uuid4().hex[:12].upper()}",
            document_name="x.txt", document_type="OTHER", status="ACTIVE",
            security_level="L1",
        )
        session.add(catalog)
        await session.flush()
        version = DocumentVersion(
            catalog_id=catalog.id, version_no=1, version_label="v1.0",
            source_key="s3://x", sha256="a" * 64, mime_type="text/plain",
            file_size=1, effective_at=effectiveAt, status=status,
        )
        session.add(version)
        await session.flush()
        if withReadyRun:
            session.add(DocumentParseRun(
                version_id=version.id, run_no=1, parser_name="text-blocks",
                parser_config_hash="h", schema_version=1,
                quality_status=PARSE_STATUS_READY,
            ))
        if withActiveJob:
            session.add(DocumentProcessingJob(
                catalog_id=catalog.id, kind="FULL", stage="PARSE",
                state="QUEUED", next_run_at=_utcnow(),
            ))
        await session.commit()
        return catalog.id, version.id


async def _loadJobs(factory, catalogId: int) -> list[DocumentProcessingJob]:
    async with factory() as session:
        return list(
            (await session.execute(
                select(DocumentProcessingJob).where(
                    DocumentProcessingJob.catalog_id == catalogId
                )
            )).scalars().all()
        )


async def test_due_pending_version_gets_index_only_job(sessionFactory):
    catalogId, _ = await _seed(sessionFactory, effectiveAt=date.today())
    jobIds = await promoteDueVersions(sessionFactory, now=_utcnow())
    assert len(jobIds) == 1
    jobs = await _loadJobs(sessionFactory, catalogId)
    assert len(jobs) == 1
    assert jobs[0].kind == "INDEX_ONLY"
    assert jobs[0].stage == "INDEX"
    assert jobs[0].state == "QUEUED"


async def test_promotion_is_idempotent_while_job_active(sessionFactory):
    await _seed(sessionFactory, effectiveAt=date.today())
    assert len(await promoteDueVersions(sessionFactory, now=_utcnow())) == 1
    assert await promoteDueVersions(sessionFactory, now=_utcnow()) == []


async def test_future_version_not_promoted(sessionFactory):
    await _seed(sessionFactory, effectiveAt=date.today() + timedelta(days=7))
    assert await promoteDueVersions(sessionFactory, now=_utcnow()) == []


async def test_null_effective_version_not_promoted(sessionFactory):
    await _seed(sessionFactory, effectiveAt=None)
    assert await promoteDueVersions(sessionFactory, now=_utcnow()) == []


async def test_published_version_not_promoted(sessionFactory):
    await _seed(sessionFactory, effectiveAt=date.today(), status=VERSION_STATUS_PUBLISHED)
    assert await promoteDueVersions(sessionFactory, now=_utcnow()) == []


async def test_no_ready_parse_run_not_promoted(sessionFactory):
    await _seed(sessionFactory, effectiveAt=date.today(), withReadyRun=False)
    assert await promoteDueVersions(sessionFactory, now=_utcnow()) == []


async def test_existing_active_job_blocks_promotion(sessionFactory):
    await _seed(sessionFactory, effectiveAt=date.today(), withActiveJob=True)
    assert await promoteDueVersions(sessionFactory, now=_utcnow()) == []


async def test_superseded_older_pending_version_not_promoted(sessionFactory):
    """同 catalog 存在更新的 PENDING 版本时，旧 PENDING 不促进。"""
    catalogId, oldVersionId = await _seed(sessionFactory, effectiveAt=date.today())
    async with sessionFactory() as session:
        session.add(DocumentVersion(
            catalog_id=catalogId, version_no=2, version_label="v2.0",
            source_key="s3://y", sha256="b" * 64, mime_type="text/plain",
            file_size=1, effective_at=date.today() + timedelta(days=30),
            status=VERSION_STATUS_PENDING,
        ))
        await session.commit()
    assert await promoteDueVersions(sessionFactory, now=_utcnow()) == []
```

（`sessionFactory` / `pg_engine` 夹具形态见 `test_document_worker.py:43` 与根 conftest；本文件内联同一实现。）

- [ ] **Step 2: RED**

Run: `.venv/bin/python -m pytest app/tests/integration/test_document_version_promotion.py -q -p no:randomly`
Expected: `ModuleNotFoundError: app.services.document_version_promotion_service`。

- [ ] **Step 3: 实现促进服务**

```python
# backend/app/services/document_version_promotion_service.py
"""到期促进：已到 ``effective_at`` 仍 PENDING 的版本 → 登记 ``INDEX_ONLY`` 任务。

不新造发布事务：到期后的 v1 补写 + v2 发布 + 版本切换全部由既有 INDEX_ONLY
管线完成（唯一写路径）。本模块只负责「什么时候登记任务」，且**绝不抛**。
"""

from __future__ import annotations

import logging
import time
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.document_pipeline_models import (
    PARSE_STATUS_READY,
    VERSION_STATUS_PENDING,
    DocumentParseRun,
    DocumentProcessingJob,
    DocumentVersion,
)
from app.services.document_reindex_service import JOB_KIND_INDEX_ONLY

logger = logging.getLogger(__name__)

#: 活动任务状态（与 app/api/v1/document_jobs.py 的 ACTIVE_JOB_STATES 同值；
#: 此处不 import API 模块以免服务层依赖路由层）。
ACTIVE_JOB_STATES: tuple[str, ...] = ("QUEUED", "LEASED", "RUNNING")

#: 空闲轮促进的最小间隔（秒）。
PROMOTE_INTERVAL_SECONDS = 60.0

_lastPromoteAt: float = 0.0


def resetPromotionThrottle() -> None:
    """测试用：清节流状态。"""
    global _lastPromoteAt
    _lastPromoteAt = 0.0


def _dueCandidatesStmt(today):
    return (
        select(DocumentVersion.id, DocumentVersion.catalog_id)
        .where(
            DocumentVersion.status == VERSION_STATUS_PENDING,
            DocumentVersion.effective_at.is_not(None),
            DocumentVersion.effective_at <= today,
            DocumentVersion.id == (
                select(DocumentVersion.id)
                .where(DocumentVersion.catalog_id == DocumentVersion.catalog_id)
                .order_by(DocumentVersion.id.desc())
                .limit(1)
                .scalar_subquery()
            ),
        )
    )


async def promoteDueVersions(
    session_factory: async_sessionmaker[AsyncSession], *, now: datetime
) -> list[int]:
    """为到期候选登记 ``INDEX_ONLY`` 任务，返回新登记的 job id。绝不抛。"""
    created: list[int] = []
    try:
        async with session_factory() as session:
            candidates = (
                await session.execute(_dueCandidatesStmt(now.date()))
            ).all()
        for versionId, catalogId in candidates:
            jobId = await _enqueueIfEligible(session_factory, versionId, catalogId, now)
            if jobId is not None:
                created.append(jobId)
    except Exception as exc:  # noqa: BLE001 —— 促进失败不影响 Worker 主循环
        logger.warning("到期促进扫描失败（下一轮重试）：%r", exc)
    return created


async def _enqueueIfEligible(
    session_factory, versionId: int, catalogId: int, now: datetime
) -> int | None:
    """单候选复核 + 登记。条件不满足或并发冲突 ⇒ ``None``。"""
    try:
        async with session_factory() as session:
            hasReadyRun = (
                await session.execute(
                    select(DocumentParseRun.id)
                    .where(
                        DocumentParseRun.version_id == versionId,
                        DocumentParseRun.quality_status == PARSE_STATUS_READY,
                    )
                    .limit(1)
                )
            ).first()
            hasActiveJob = (
                await session.execute(
                    select(DocumentProcessingJob.id)
                    .where(
                        DocumentProcessingJob.catalog_id == catalogId,
                        DocumentProcessingJob.state.in_(ACTIVE_JOB_STATES),
                    )
                    .limit(1)
                )
            ).first()
            if hasReadyRun is None or hasActiveJob is not None:
                return None
            job = DocumentProcessingJob(
                catalog_id=catalogId,
                kind=JOB_KIND_INDEX_ONLY,
                stage="INDEX",
                state="QUEUED",
                next_run_at=now,
            )
            session.add(job)
            await session.flush()
            jobId = job.id
            await session.commit()
            logger.info(
                "到期促进：登记 INDEX_ONLY 任务 job=%s catalog=%s version=%s",
                jobId, catalogId, versionId,
            )
            return jobId
    except IntegrityError:
        # 并发：另一执行者已登记活动任务（uq_document_job_active_catalog）
        logger.info("到期促进：并发已有活动任务，跳过 catalog=%s", catalogId)
        return None
    except Exception as exc:  # noqa: BLE001 —— 单候选失败不影响其他
        logger.warning("到期促进登记失败：version=%s err=%r", versionId, exc)
        return None


async def promoteDueVersionsThrottled(
    session_factory: async_sessionmaker[AsyncSession], *, now: datetime
) -> list[int]:
    """Worker 空闲轮调用：``PROMOTE_INTERVAL_SECONDS`` 内只扫一次。绝不抛。"""
    global _lastPromoteAt
    current = time.monotonic()
    if current - _lastPromoteAt < PROMOTE_INTERVAL_SECONDS:
        return []
    _lastPromoteAt = current
    return await promoteDueVersions(session_factory, now=now)
```

⚠️ `_dueCandidatesStmt` 里的「最新版本」相关子查询必须写对（外层 `DocumentVersion` 与子查询同表 ⇒ 用 `DocumentVersion.catalog_id == DocumentVersion.catalog_id` 会恒真）。落地时用 `aliased`：

```python
from sqlalchemy.orm import aliased

def _dueCandidatesStmt(today):
    newest = aliased(DocumentVersion)
    return (
        select(DocumentVersion.id, DocumentVersion.catalog_id)
        .where(
            DocumentVersion.status == VERSION_STATUS_PENDING,
            DocumentVersion.effective_at.is_not(None),
            DocumentVersion.effective_at <= today,
            DocumentVersion.id == (
                select(newest.id)
                .where(newest.catalog_id == DocumentVersion.catalog_id)
                .order_by(newest.id.desc())
                .limit(1)
                .scalar_subquery()
            ),
        )
    )
```

Worker `runOnce` 空闲分支：

```python
    if claimed is None:
        from app.services.document_version_promotion_service import (
            promoteDueVersionsThrottled,
        )

        await promoteDueVersionsThrottled(session_factory, now=now)
        return "idle"
```

- [ ] **Step 4: 追加端到端用例（`test_document_worker.py` 末尾）**

```python
async def test_due_version_promoted_then_published_by_index_only_job(
    sessionFactory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    """延后 → 改期到今天 → 促进登记 INDEX_ONLY → runOnce 消费 → 版本/指针切换 + v1 补写。"""
    from datetime import date, timedelta

    import app.infrastructure.milvus_client as milvusModule
    from app.domain.document_index_models import DocumentIndexRun
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PUBLISHED,
        VERSION_STATUS_SUPERSEDED,
        DocumentVersion,
    )
    from app.services.document_version_promotion_service import promoteDueVersions

    catalogId, oldVersionId, newVersionId = await _seedDeferredCatalog(
        sessionFactory, effectiveAt=date.today() + timedelta(days=10)
    )
    v1Writes: list[int] = []
    _stubPipelineDeps(monkeypatch, [])
    monkeypatch.setattr(
        milvusModule, "insertDocumentChunks", lambda records: v1Writes.append(len(records))
    )
    _stubV2Reconciled(monkeypatch)

    assert await runOnce(sessionFactory, workerId="worker-e2e-1") == "succeeded"
    assert v1Writes == []

    # 到期：把 effective_at 改成今天（模拟时间流逝）
    async with sessionFactory() as session:
        version = await session.get(DocumentVersion, newVersionId)
        version.effective_at = date.today()
        await session.commit()

    jobIds = await promoteDueVersions(sessionFactory, now=_utcnow())
    assert len(jobIds) == 1

    assert await runOnce(sessionFactory, workerId="worker-e2e-2") == "succeeded"
    assert len(v1Writes) == 1, "到期后 INDEX_ONLY 补写 v1"

    catalog = await _loadCatalog(sessionFactory, catalogId)
    assert catalog.published_version_id == newVersionId
    assert catalog.published_index_run_id is not None
    async with sessionFactory() as session:
        newVersion = await session.get(DocumentVersion, newVersionId)
        oldVersion = await session.get(DocumentVersion, oldVersionId)
        assert newVersion.status == VERSION_STATUS_PUBLISHED
        assert oldVersion.status == VERSION_STATUS_SUPERSEDED
```

- [ ] **Step 5: GREEN + 回归**

```bash
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd' \
TEST_NEO4J_URI='bolt://localhost:7688' \
.venv/bin/python -m pytest app/tests/integration/test_document_version_promotion.py \
  app/tests/integration/test_document_worker.py -q -p no:randomly
wc -l app/workers/document_worker.py
```
Expected: 全绿（8 + 既有 + 3 新）；worker ≤ 800 行。

- [ ] **Step 6: Commit**

```bash
git add backend/app/services/document_version_promotion_service.py backend/app/workers/document_worker.py \
  backend/app/tests/integration/test_document_version_promotion.py backend/app/tests/integration/test_document_worker.py
git commit -m "feat(doc-publish): 到期促进——空闲轮登记 INDEX_ONLY 任务（节流/幂等/并发兜底）"
```

---

### Task 3: `/processing` 可观测（publishState / effectiveAt）

**Files:**
- Modify: `backend/app/api/v1/document_jobs.py`（`getDocumentProcessing` 返回体）
- Test: `backend/app/tests/integration/test_document_processing_publish_state.py`（新建）

**Interfaces:**
- Produces: `GET /api/v1/documents/{catalogId}/processing` 响应新增 `"publishState": "PUBLISHED" | "AWAITING_EFFECTIVE"` 与 `"effectiveAt": "YYYY-MM-DD" | null`（加性；旧前端忽略）。
- Consumes: Task 1 的 `isVersionPublishDue` / `todayUtc`。

- [ ] **Step 1: 写失败测试**

```python
# backend/app/tests/integration/test_document_processing_publish_state.py
"""GET /documents/{id}/processing 的 publishState / effectiveAt（加性字段）。"""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest

from app.domain.document_pipeline_models import (
    VERSION_STATUS_PENDING,
    VERSION_STATUS_PUBLISHED,
    DocumentProcessingJob,
    DocumentVersion,
)
from app.domain.models import DocumentCatalog
from app.infrastructure import database as dbModule

pytestmark = pytest.mark.integration
ADMIN = {"X-User-Id": "pubstate-admin", "X-User-Roles": "admin"}


async def _seed(factory, *, effectiveAt, status) -> int:
    async with factory() as session:
        catalog = DocumentCatalog(
            document_id=f"DOC-{uuid.uuid4().hex[:12].upper()}",
            document_name="x.txt", document_type="OTHER", status="ACTIVE",
            security_level="L1",
        )
        session.add(catalog)
        await session.flush()
        session.add(DocumentVersion(
            catalog_id=catalog.id, version_no=1, version_label="v1.0",
            source_key="s3://x", sha256="a" * 64, mime_type="text/plain",
            file_size=1, effective_at=effectiveAt, status=status,
        ))
        session.add(DocumentProcessingJob(
            catalog_id=catalog.id, kind="FULL", stage="PARSE", state="SUCCEEDED",
            next_run_at=datetime.now(UTC),
        ))
        await session.commit()
        return catalog.id


@pytest.fixture
def factory(client):
    return dbModule.getSessionFactory()


async def test_future_pending_version_reports_awaiting_effective(client, factory):
    catalogId = await _seed(
        factory, effectiveAt=date.today() + timedelta(days=5),
        status=VERSION_STATUS_PENDING,
    )
    resp = await client.get(f"/api/v1/documents/{catalogId}/processing", headers=ADMIN)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["publishState"] == "AWAITING_EFFECTIVE"
    assert body["effectiveAt"] == (date.today() + timedelta(days=5)).isoformat()


async def test_published_version_reports_published(client, factory):
    catalogId = await _seed(factory, effectiveAt=None, status=VERSION_STATUS_PUBLISHED)
    resp = await client.get(f"/api/v1/documents/{catalogId}/processing", headers=ADMIN)
    body = resp.json()
    assert body["publishState"] == "PUBLISHED"
    assert body["effectiveAt"] is None


async def test_past_pending_version_reports_published(client, factory):
    catalogId = await _seed(
        factory, effectiveAt=date.today() - timedelta(days=1),
        status=VERSION_STATUS_PENDING,
    )
    resp = await client.get(f"/api/v1/documents/{catalogId}/processing", headers=ADMIN)
    assert resp.json()["publishState"] == "PUBLISHED"
```

- [ ] **Step 2: RED**

Run: `.venv/bin/python -m pytest app/tests/integration/test_document_processing_publish_state.py -q -p no:randomly`
Expected: `KeyError: 'publishState'`。

- [ ] **Step 3: 实现**

`getDocumentProcessing` 返回体追加（`version` 为既有「PENDING 优先」的活动版本）：

```python
    from app.services.document_version_publish_gate import isVersionPublishDue, todayUtc

    effectiveAt = version.effective_at if version else None
    publishState = (
        "AWAITING_EFFECTIVE"
        if version is not None
        and version.status == VERSION_STATUS_PENDING
        and not isVersionPublishDue(effectiveAt, today=todayUtc())
        else "PUBLISHED"
    )
    return {
        ...既有字段...,
        "publishState": publishState,
        "effectiveAt": effectiveAt.isoformat() if effectiveAt else None,
    }
```

- [ ] **Step 4: GREEN**

Run: `.venv/bin/python -m pytest app/tests/integration/test_document_processing_publish_state.py -q -p no:randomly`
Expected: 3 passed。

- [ ] **Step 5: Commit**

```bash
git add backend/app/api/v1/document_jobs.py backend/app/tests/integration/test_document_processing_publish_state.py
git commit -m "feat(doc-publish): /processing 增加 publishState/effectiveAt（待生效可观测）"
```

---

### Task 4: 端到端验证 + 文档收口

**Files:**
- 验证无代码；Modify: `Harness/wiki/document-pipeline.md`、
  `Harness/changes/2026-12-05-effective-time-publish-gate/summary.md`、MEMORY

- [ ] **Step 1: 后端回归（串行单进程）**

```bash
pgrep -fl pytest
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd' \
TEST_NEO4J_URI='bolt://localhost:7688' \
.venv/bin/python -m pytest \
  app/tests/unit/test_document_version_publish_gate.py \
  app/tests/integration/test_document_worker.py \
  app/tests/integration/test_document_version_promotion.py \
  app/tests/integration/test_document_processing_publish_state.py \
  app/tests/integration/test_document_catalog_api.py \
  app/tests/integration/test_document_versions_api.py \
  app/tests/integration/test_document_index_run.py \
  app/tests/integration/test_document_sync_index.py -q -p no:randomly
```
（`test_document_sync_index.py` 若文件名不同先 glob 定位。）Expected: 全绿，除 catalog 2 基线红。

- [ ] **Step 2: ruff + 行数**

```bash
.venv/bin/ruff check $(git diff --name-only main...HEAD -- 'backend/**/*.py' | sed 's#^backend/##') --output-format concise
wc -l app/workers/document_worker.py app/services/document_version_publish_gate.py app/services/document_version_promotion_service.py
```
Expected: 无净新增（既有债除外）；三个文件 ≤ 800。

- [ ] **Step 3: 容器冒烟（真栈）**

重建后端镜像 + `docker tag qa-system-backend:latest qa-backend:offline` + recreate `backend` / `document-worker`：
1. 上传 v1（`effectiveDate` 留空）→ 可检索；
2. 换版 v2（`effectiveDate` = 今天 +7 天）→ job SUCCEEDED；`GET /processing` 显示 `AWAITING_EFFECTIVE`；检索仍是 v1 内容；
3. `UPDATE document_version SET effective_at = CURRENT_DATE WHERE ...`（模拟到期）→ 等 Worker 空闲轮（≤60s）→ `INDEX_ONLY` job 出现并 SUCCEEDED → 版本 PUBLISHED；
4. 检索命中 v2 内容；v1 旧版本 SUPERSEDED。
记录每步证据（job state / processing 响应 / 检索 top1 文本）。

- [ ] **Step 4: A5 回归**

`cd backend && DOCUMENT_VECTOR_COLLECTION=v2 .venv/bin/python -m scripts.eval.run_eval --run --corpus-only`
Expected: 五项逐项等于基线（0.9877/1.0/0.9839/1.0/1.0）。归档 JSON 一并提交。

- [ ] **Step 5: 文档收口 + Commit**

`Harness/wiki/document-pipeline.md` 新增「生效时间闸门」小节（语义表 + 未到期三不切 + 到期 INDEX_ONLY 促进 + 同步路径不 gate）；`Harness/changes/2026-12-05-effective-time-publish-gate/summary.md` 按既有 9 段格式；MEMORY 新增条目。

```bash
git add Harness/wiki/document-pipeline.md Harness/changes/2026-12-05-effective-time-publish-gate \
  backend/scripts/eval/results/<本次归档>.json
git commit -m "docs(doc-publish): 生效时间闸门收口——冒烟回填 + A5 + wiki/记忆"
```

---

## 验证清单

- [ ] 纯函数：`None`/过去/今天 ⇒ 到期；未来 ⇒ 未到期
- [ ] 未到期：job SUCCEEDED、v1 未写、v2 run VERIFIED、`published_index_run_id` 不动、`published_version_id` 不动、版本 PENDING
- [ ] 到期/过去/空：与现状逐字一致（v1 写 + 版本切换 + 指针前进）
- [ ] INDEX_ONLY 管线同样受闸门约束
- [ ] 促进：到期 + PENDING + 最新版本 + 有 READY parse_run + 无活动任务 ⇒ 登记 `INDEX_ONLY/INDEX/QUEUED`；其余情形不登记；并发冲突跳过；重复调用幂等
- [ ] 端到端：延后 → 到期 → 促进 → INDEX_ONLY 发布（v1 补写 + 版本切换 + 旧版 SUPERSEDED）
- [ ] `/processing`：`publishState` 两态 + `effectiveAt`
- [ ] 同步路径不受影响；A5 不退步；worker ≤ 800 行；ruff 净新增 0

## 关键陷阱（写给实现者）

1. **v1 必须一起 gate**：v1 集合按 `document_id` 删旧写新、无版本维度；只 gate 指针 ⇒ 默认 `v1` 开关下旧版立刻被替换。
2. **不要新造发布事务**：到期后的切换全部交给既有 `INDEX_ONLY` 链路（唯一写路径）。
3. **`OcrImageError` 式的继承陷阱不适用本批**，但 `deferPointer`/`writeV1` 必须**默认 False/True**（既有调用方零改动）。
4. **相关子查询「最新版本」要用 `aliased`**（同表自引用写错会恒真）。
5. **不要 import `app/api/v1/document_jobs.py` 进服务层**（路由层依赖服务层，反向会成环）；活动状态常量本地定义并注明同值来源。
6. **促进绝不抛**；单候选失败只 warning。
7. **节流状态是模块级**；测试直接调 `promoteDueVersions`，需要时 `resetPromotionThrottle()`。
8. **`document_worker.py` 798 行**：用薄编排替换内联调用（净减行），改完 `wc -l` 复核。
9. **同步上传不 gate**：`document_sync_index_service` 仍即时发布。
10. **测试环境**：跑 pytest 前 `pgrep -fl pytest`；同库并发 TRUNCATE 会制造幻影失败。
