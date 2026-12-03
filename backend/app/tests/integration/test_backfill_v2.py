"""v2 存量回填脚本（批 3a Task 7）集成测试。

链路：seed catalog/版本/parse_run/blocks（真实 PG）→ ``runBackfill`` 主函数 →
有 parse_run+blocks 的目录：读块 → 版本化切分 → 打桩 embedding → 落
``document_index_run``（WRITTEN）→ 写 v2（``insertDocumentChunksV2`` 打桩）；
无 parse_run（批 2a 前入库）⇒ 进「待补解析」清单跳过。

**不变量**：

1. 回填只写 v2（不碰 v1 Milvus 集合）；
2. 幂等：按 version 已有 WRITTEN index_run 跳过，重复跑不重复建 run；
3. ``--dry-run`` 只统计不写；
4. embedding 段失败 ⇒ index_run FAILED（``INDEX_V2_EMBED_FAILED``）+
   计入 failed，重跑可自愈（新 run_no）；
5. 退出码 0 全部处理 / 1 有失败 / 2 无候选。
"""

from __future__ import annotations

import hashlib
from typing import Any

import pytest
from sqlalchemy import select

from app.domain.document_pipeline_models import (
    PARSE_STATUS_READY,
    VERSION_STATUS_PUBLISHED,
    DocumentBlock,
    DocumentIndexRun,
    DocumentParseRun,
    DocumentVersion,
)
from app.domain.models import DocumentCatalog
from app.infrastructure import database as dbModule

# ---------------------------------------------------------------------------
# Seed helpers（直插 DB，不走 HTTP——回填脚本的输入就是存量行）
# ---------------------------------------------------------------------------

#: 三块两页（与 test_index_service_pipeline 同款形状）：切分产出 2 个 chunk。
_BLOCKS = (
    ("供应商A暂停采购通知", 1, 1),
    ("供应商B恢复供货计划", 1, 2),
    ("特此公告周知各部门", 2, 3),
)
_CHUNK0_TEXT = "供应商A暂停采购通知\n供应商B恢复供货计划"
_CHUNK1_TEXT = "特此公告周知各部门"


async def _seedCatalog(
    factory: Any,
    *,
    documentId: str,
    withVersion: bool = True,
    withParseRun: bool = True,
    withBlocks: bool = True,
    aiContextEnabled: bool = True,
) -> tuple[int, int | None, int | None]:
    """seed 一条 catalog（变体开关供待补原因码/谓词用例复用）。

    - ``withVersion=False`` ⇒ catalog 无版本行（``no_published_version``）；
    - ``withParseRun=False`` ⇒ 有版本无 parse_run（``no_parse_run``）；
    - ``withBlocks=False`` ⇒ 有 READY run 无落库块（``no_blocks``）；
    - ``aiContextEnabled=False`` ⇒ 关 AI 上下文（不在回填范围）。
    返回 ``(catalogId, versionId | None, parseRunId | None)``。
    """

    async with factory() as session:
        catalog = DocumentCatalog(
            document_id=documentId,
            document_name=f"{documentId}.txt",
            document_type="SOP",
            ai_context_enabled=aiContextEnabled,
        )
        session.add(catalog)
        await session.flush()
        versionId: int | None = None
        parseRunId: int | None = None
        if withVersion:
            version = DocumentVersion(
                catalog_id=catalog.id,
                version_no=1,
                version_label="v1.0",
                source_key=f"s3://qa-knowledge-sources/{documentId}.txt",
                status=VERSION_STATUS_PUBLISHED,
            )
            session.add(version)
            await session.flush()
            versionId = version.id
            catalog.published_version_id = version.id
        if withParseRun and versionId is not None:  # 无版本行 ⇒ run 无处可挂
            parseRun = DocumentParseRun(
                version_id=version.id,
                run_no=1,
                parser_name="backfill-stub",
                parser_config_hash="backfill-stub-hash",
                quality_status=PARSE_STATUS_READY,
                block_count=len(_BLOCKS) if withBlocks else 0,
            )
            session.add(parseRun)
            await session.flush()
            parseRunId = parseRun.id
            if withBlocks:
                for blockNo, (text, page, paragraph) in enumerate(_BLOCKS, start=1):
                    session.add(
                        DocumentBlock(
                            parse_run_id=parseRun.id,
                            block_no=blockNo,
                            block_id=f"b_1_{blockNo:04d}",
                            block_type="text",
                            text=text,
                            original_text=text,
                            locator={
                                "page": page,
                                "sectionName": "供应商公告",
                                "paragraphNo": paragraph,
                            },
                        )
                    )
        await session.commit()
        return catalog.id, versionId, parseRunId


async def _loadIndexRuns(
    factory: Any, *, versionId: int
) -> list[DocumentIndexRun]:
    async with factory() as session:
        runs = (
            (
                await session.execute(
                    select(DocumentIndexRun)
                    .where(DocumentIndexRun.version_id == versionId)
                    .order_by(DocumentIndexRun.run_no)
                )
            )
            .scalars()
            .all()
        )
    return list(runs)


def _vectorFor(text: str, dim: int = 2) -> list[float]:
    """按文本内容生成确定性区分向量（Task 7 修复轮 1）。

    全同向量桩证伪不了 text↔vector 错序——回填最核心语义是「向量与文本
    逐位配对」，桩必须**按文本区分**：错序时逐位断言必红。
    """

    digest = hashlib.sha256(text.encode("utf-8")).digest()
    base = (digest[0] % 97 + 1) / 10.0
    return [base] * dim


class _EmbedCapture:
    """embedding 打桩：记录每次调用的文本，按文本内容返回区分向量。"""

    def __init__(self, dim: int = 2) -> None:
        self.calls: list[list[str]] = []
        self._dim = dim
        self.error: Exception | None = None

    async def __call__(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        if self.error is not None:
            raise self.error
        return [_vectorFor(text, self._dim) for text in texts]


@pytest.fixture
def stubV2(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """打桩 v2 写（外部世界）；v1 集合函数在回填路径根本不应被调用。"""

    import app.infrastructure.milvus_client as milvusModule

    records: list[dict] = []

    def fakeInsertV2(batch: list[dict]) -> int:
        records.extend(batch)
        return len(batch)

    monkeypatch.setattr(milvusModule, "insertDocumentChunksV2", fakeInsertV2)
    return records


@pytest.fixture
def factory(client: Any) -> Any:
    """真实 PG（client 夹具负责 TRUNCATE + 引擎替换）；本组用例不走 HTTP。"""

    return dbModule.getSessionFactory()


# ---------------------------------------------------------------------------
# 主路径：有 blocks 回填 + 无 parse_run 待补
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_backfill_processes_block_doc_and_lists_pending(
    factory: Any, stubV2: list[dict]
) -> None:
    """有 parse_run+blocks ⇒ WRITTEN run + v2 溯源记录；无 parse_run ⇒ 待补清单。"""

    from scripts.backfill_document_embeddings_v2 import runBackfill

    _, versionA, parseRunA = await _seedCatalog(
        factory, documentId="DOC-BACKFILL-A"
    )
    _, versionB, _ = await _seedCatalog(
        factory, documentId="DOC-BACKFILL-B", withParseRun=False
    )
    # 关 AI 上下文的目录：即便有完整 parse_run+blocks 也不进回填范围（F3）
    disabledCatalogId, versionC, _ = await _seedCatalog(
        factory, documentId="DOC-BACKFILL-DISABLED", aiContextEnabled=False
    )

    embed = _EmbedCapture()
    outcome = await runBackfill(factory, embedTexts=embed)

    assert outcome.scanned == 2  # 关 AI 上下文的目录不在 scanned 口径内
    assert outcome.processed == 1
    assert outcome.writtenChunks == 2
    assert outcome.dryRun is False

    # 无 parse_run 的目录进「待补解析」清单（不建 index_run）
    assert [(p.documentId, p.reason) for p in outcome.pending] == [
        ("DOC-BACKFILL-B", "no_parse_run")
    ]
    assert await _loadIndexRuns(factory, versionId=versionB) == []
    assert await _loadIndexRuns(factory, versionId=versionC) == []
    # 关 AI 上下文目录即便指定 --catalog-id 也是无候选（scanned=0 ⇒ exit 2）
    filtered = await runBackfill(
        factory, embedTexts=embed, catalogId=disabledCatalogId
    )
    assert filtered.scanned == 0

    runs = await _loadIndexRuns(factory, versionId=versionA)
    assert len(runs) == 1
    run = runs[0]
    assert run.state == "WRITTEN"
    assert run.parse_run_id == parseRunA
    assert run.expected_count == run.written_count == 2

    # v2 记录溯源：真 version/parse_run/index_run + DB block_ids + 新口径 chunk_id
    assert len(stubV2) == 2
    first, second = stubV2
    assert first["vector_id"] == f"i{run.id}s0001"
    assert first["version_id"] == versionA
    assert first["parse_run_id"] == parseRunA
    assert first["index_run_id"] == run.id
    assert first["block_ids"] == "b_1_0001,b_1_0002"
    assert first["chunk_id"] == f"v{versionA}r1s0001"
    assert first["chunk_text"] == _CHUNK0_TEXT
    assert first["chunk_sequence"] == 1
    # text↔vector 逐位配对（F1：桩按文本区分，错序必红）
    assert first["embedding"] == _vectorFor(_CHUNK0_TEXT)
    assert second["vector_id"] == f"i{run.id}s0002"
    assert second["block_ids"] == "b_1_0003"
    assert second["chunk_id"] == f"v{versionA}r1s0002"
    assert second["chunk_sequence"] == 2
    assert second["embedding"] == _vectorFor(_CHUNK1_TEXT)
    # 前置健全性：两片文本的桩向量确实可区分（否则逐位断言形同虚设）
    assert _vectorFor(_CHUNK0_TEXT) != _vectorFor(_CHUNK1_TEXT)

    # embedding 按版本化分片文本生成（一次批量调用）
    assert embed.calls == [[_CHUNK0_TEXT, _CHUNK1_TEXT]]


@pytest.mark.integration
async def test_backfill_rerun_is_idempotent(
    factory: Any, stubV2: list[dict]
) -> None:
    """重复跑：已有 WRITTEN run ⇒ 跳过（不重复建 run、不重写 v2）。"""

    from scripts.backfill_document_embeddings_v2 import runBackfill

    _, versionA, _ = await _seedCatalog(factory, documentId="DOC-BACKFILL-IDEM")

    first = await runBackfill(factory, embedTexts=_EmbedCapture())
    assert first.processed == 1
    assert len(stubV2) == 2

    stubV2.clear()
    second = await runBackfill(factory, embedTexts=_EmbedCapture())

    assert second.processed == 0
    assert second.skippedWritten == 1
    assert stubV2 == []  # v2 未重写（upsert 幂等的另一层保险，但 skip 在先）
    runs = await _loadIndexRuns(factory, versionId=versionA)
    assert len(runs) == 1  # 不重复建 run


@pytest.mark.integration
async def test_backfill_sentinel_written_run_does_not_block_backfill(
    factory: Any, stubV2: list[dict]
) -> None:
    """哨兵 WRITTEN run（parse_run_id NULL，3a Task 6 内联批次）不承担幂等。

    内联路径（手动向量化）会给已发布版本落 parse_run_id=NULL 的 WRITTEN 行：
    旧谓词把行当成「已回填」⇒ 版本永远跳过。批 3b I3：幂等谓词加
    ``parse_run_id IS NOT NULL`` ⇒ 哨兵 run 存在的版本**不跳过**（走真链
    重嵌入），哨兵行被接替并给独立 reason 码 ``skipped_sentinel_run`` 记账；
    幂等本身不受影响（重跑按真链 WRITTEN 跳过）。
    """

    from scripts.backfill_document_embeddings_v2 import runBackfill

    _, versionA, parseRunA = await _seedCatalog(
        factory, documentId="DOC-BACKFILL-SENTINEL"
    )
    # 直插哨兵 WRITTEN run（内联批次形态：挂真版本、parse_run_id NULL）
    async with factory() as session:
        session.add(
            DocumentIndexRun(
                version_id=versionA,
                parse_run_id=None,
                run_no=1,
                model_id="sentinel-stub",
                chunk_profile="sentinel-stub",
                expected_count=2,
                written_count=2,
                state="WRITTEN",
            )
        )
        await session.commit()

    outcome = await runBackfill(factory, embedTexts=_EmbedCapture())

    # 哨兵 run 不算已回填 ⇒ 真链重嵌入（不跳过）
    assert outcome.processed == 1
    assert outcome.skippedWritten == 0
    # 哨兵被接替：独立 reason 码记账（「跳过」的是哨兵行作幂等凭据，非跳过回填）
    assert [(e.documentId, e.reason) for e in outcome.sentinelSuperseded] == [
        ("DOC-BACKFILL-SENTINEL", "skipped_sentinel_run")
    ]

    runs = await _loadIndexRuns(factory, versionId=versionA)
    assert [r.state for r in runs] == ["WRITTEN", "WRITTEN"]
    assert runs[0].parse_run_id is None  # 哨兵行原样保留（回填只写 v2 不碰历史）
    assert runs[1].parse_run_id == parseRunA  # 真链 run（溯源 READY parse_run）
    assert runs[1].run_no == 2
    assert len(stubV2) == 2
    assert {r["index_run_id"] for r in stubV2} == {runs[1].id}

    # 幂等不受影响：真链 WRITTEN 在场 ⇒ 重跑跳过、哨兵清单为空
    stubV2.clear()
    second = await runBackfill(factory, embedTexts=_EmbedCapture())
    assert second.processed == 0
    assert second.skippedWritten == 1
    assert second.sentinelSuperseded == ()
    assert stubV2 == []
    assert len(await _loadIndexRuns(factory, versionId=versionA)) == 2


@pytest.mark.integration
async def test_backfill_dry_run_writes_nothing(
    factory: Any, stubV2: list[dict]
) -> None:
    """``dryRun=True`` 只统计不写：无 index_run 行、无 v2 记录。"""

    from scripts.backfill_document_embeddings_v2 import runBackfill

    _, versionA, _ = await _seedCatalog(factory, documentId="DOC-BACKFILL-DRY")
    await _seedCatalog(factory, documentId="DOC-BACKFILL-DRY-B", withParseRun=False)

    outcome = await runBackfill(factory, embedTexts=_EmbedCapture(), dryRun=True)

    assert outcome.dryRun is True
    assert outcome.wouldBackfill == 1
    assert len(outcome.pending) == 1
    assert outcome.processed == 0
    assert await _loadIndexRuns(factory, versionId=versionA) == []
    assert stubV2 == []


@pytest.mark.integration
async def test_backfill_single_catalog_filter(
    factory: Any, stubV2: list[dict]
) -> None:
    """``catalogId`` 过滤：只处理指定目录（``--catalog-id N`` 语义）。"""

    from scripts.backfill_document_embeddings_v2 import runBackfill

    catalogA, _, _ = await _seedCatalog(factory, documentId="DOC-BACKFILL-ONE")
    await _seedCatalog(factory, documentId="DOC-BACKFILL-OTHER")

    outcome = await runBackfill(factory, embedTexts=_EmbedCapture(), catalogId=catalogA)

    assert outcome.scanned == 1
    assert outcome.processed == 1


# ---------------------------------------------------------------------------
# 失败路径与退出码
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_backfill_embedding_failure_marks_run_failed_and_counts(
    factory: Any, stubV2: list[dict]
) -> None:
    """embedding 抛错 ⇒ index_run FAILED（INDEX_V2_EMBED_FAILED）+ 计入 failed；
    重跑自愈（新 run_no=2 且 WRITTEN）。"""

    from scripts.backfill_document_embeddings_v2 import runBackfill

    catalogId, versionA, _ = await _seedCatalog(factory, documentId="DOC-BACKFILL-FAIL")

    embed = _EmbedCapture()
    embed.error = RuntimeError("embedding provider down")
    failedOutcome = await runBackfill(factory, embedTexts=embed)

    assert failedOutcome.processed == 0
    assert len(failedOutcome.failed) == 1
    entry = failedOutcome.failed[0]
    # 真断言：失败条目对应 seed 的 catalog 主键与业务 document_id（F4）
    assert (entry.catalogId, entry.documentId) == (catalogId, "DOC-BACKFILL-FAIL")
    assert "embedding provider down" in entry.error
    assert stubV2 == []  # 失败不写半截向量

    runs = await _loadIndexRuns(factory, versionId=versionA)
    assert len(runs) == 1
    assert runs[0].state == "FAILED"
    assert runs[0].error_code == "INDEX_V2_EMBED_FAILED"

    recovered = await runBackfill(factory, embedTexts=_EmbedCapture())
    assert recovered.processed == 1
    runs = await _loadIndexRuns(factory, versionId=versionA)
    assert [r.state for r in runs] == ["FAILED", "WRITTEN"]
    assert runs[1].run_no == 2


@pytest.mark.integration
async def test_backfill_pending_reason_codes(
    factory: Any, stubV2: list[dict]
) -> None:
    """待补原因码矩阵：no_published_version / no_parse_run / no_blocks 各就位。

    三种「无源可切」形态全部进待补清单（不建 run、不写 v2、不计失败）。
    """

    from scripts.backfill_document_embeddings_v2 import runBackfill

    await _seedCatalog(
        factory, documentId="DOC-BACKFILL-NOVER", withVersion=False
    )
    await _seedCatalog(
        factory, documentId="DOC-BACKFILL-NORUN", withParseRun=False
    )
    await _seedCatalog(
        factory, documentId="DOC-BACKFILL-NOBLOCK", withBlocks=False
    )

    outcome = await runBackfill(factory, embedTexts=_EmbedCapture())

    assert sorted((p.documentId, p.reason) for p in outcome.pending) == [
        ("DOC-BACKFILL-NOBLOCK", "no_blocks"),
        ("DOC-BACKFILL-NORUN", "no_parse_run"),
        ("DOC-BACKFILL-NOVER", "no_published_version"),
    ]
    assert outcome.scanned == 3
    assert outcome.processed == 0
    assert outcome.failed == ()
    assert stubV2 == []


@pytest.mark.integration
async def test_exit_code_resolution() -> None:
    """退出码：无候选 2 / 有失败 1 / 全部处理 0。"""

    from scripts.backfill_document_embeddings_v2 import (
        EXIT_FAILED,
        EXIT_NO_CANDIDATES,
        EXIT_OK,
        BackfillOutcome,
        resolveExitCode,
    )

    assert resolveExitCode(BackfillOutcome(scanned=0)) == EXIT_NO_CANDIDATES
    assert (
        resolveExitCode(
            BackfillOutcome(
                scanned=1,
                failed=({"documentId": "D", "catalogId": 1, "error": "x"},),
            )
        )
        == EXIT_FAILED
    )
    assert (
        resolveExitCode(BackfillOutcome(scanned=2, processed=1, skippedWritten=1))
        == EXIT_OK
    )
    assert (
        resolveExitCode(BackfillOutcome(scanned=1, pending=({"documentId": "D"},)))
        == EXIT_OK
    )
