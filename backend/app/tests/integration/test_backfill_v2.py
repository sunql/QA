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


async def _seedCatalog(
    factory: Any,
    *,
    documentId: str,
    withParseRun: bool = True,
) -> tuple[int, int, int | None]:
    """seed 一条 catalog（+版本；withParseRun ⇒ READY parse_run + 3 块）。

    返回 ``(catalogId, versionId, parseRunId | None)``。
    """

    async with factory() as session:
        catalog = DocumentCatalog(
            document_id=documentId,
            document_name=f"{documentId}.txt",
            document_type="SOP",
        )
        session.add(catalog)
        await session.flush()
        version = DocumentVersion(
            catalog_id=catalog.id,
            version_no=1,
            version_label="v1.0",
            source_key=f"s3://qa-knowledge-sources/{documentId}.txt",
            status=VERSION_STATUS_PUBLISHED,
        )
        session.add(version)
        await session.flush()
        catalog.published_version_id = version.id
        parseRunId: int | None = None
        if withParseRun:
            parseRun = DocumentParseRun(
                version_id=version.id,
                run_no=1,
                parser_name="backfill-stub",
                parser_config_hash="backfill-stub-hash",
                quality_status=PARSE_STATUS_READY,
                block_count=len(_BLOCKS),
            )
            session.add(parseRun)
            await session.flush()
            parseRunId = parseRun.id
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
        return catalog.id, version.id, parseRunId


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


class _EmbedCapture:
    """embedding 打桩：记录每次调用的文本，返回固定维度向量。"""

    def __init__(self, dim: int = 2) -> None:
        self.calls: list[list[str]] = []
        self._dim = dim
        self.error: Exception | None = None

    async def __call__(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        if self.error is not None:
            raise self.error
        return [[0.1] * self._dim for _ in texts]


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

    embed = _EmbedCapture()
    outcome = await runBackfill(factory, embedTexts=embed)

    assert outcome.scanned == 2
    assert outcome.processed == 1
    assert outcome.writtenChunks == 2
    assert outcome.dryRun is False

    # 无 parse_run 的目录进「待补解析」清单（不建 index_run）
    assert [(p.documentId, p.reason) for p in outcome.pending] == [
        ("DOC-BACKFILL-B", "no_parse_run")
    ]
    assert await _loadIndexRuns(factory, versionId=versionB) == []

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
    assert first["embedding"] == [0.1, 0.1]
    assert second["vector_id"] == f"i{run.id}s0002"
    assert second["block_ids"] == "b_1_0003"
    assert second["chunk_id"] == f"v{versionA}r1s0002"
    assert second["chunk_sequence"] == 2

    # embedding 按版本化分片文本生成（一次批量调用）
    assert embed.calls == [[_CHUNK0_TEXT, "特此公告周知各部门"]]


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

    _, versionA, _ = await _seedCatalog(factory, documentId="DOC-BACKFILL-FAIL")

    embed = _EmbedCapture()
    embed.error = RuntimeError("embedding provider down")
    failedOutcome = await runBackfill(factory, embedTexts=embed)

    assert failedOutcome.processed == 0
    assert [(f.documentId, f.catalogId) for f in failedOutcome.failed] == [
        ("DOC-BACKFILL-FAIL", failedOutcome.failed[0].catalogId)
    ]
    assert "embedding provider down" in failedOutcome.failed[0].error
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
