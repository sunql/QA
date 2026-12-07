"""解析产物落盘（parse_run + document_block + 产物清单/coverage）——Worker 与同步路径共用。

批 3b Task 8：同步路径（``POST /upload`` / 手动向量化）原先只写**哨兵** index_run
（无 DB 块、无 parse_run）⇒ 发布链防御拒绝 ⇒ catalog 发布指针永远 NULL ⇒
检索 v2 态按指针 fail-closed ⇒ 同步上传的文档在 v2 态永远检索不到（A5 语料正是
这条路径入库）。本模块把落盘口径从 Worker 抽出成**共享件**，让两条路径产出
**逐字一致**的真链产物（版本化切分的 ``block_ids`` 证据链依赖块行真身）。

落库口径与批 2a 的 Worker 实现**逐字一致**（同一份代码，非「照抄」）：
``run_no`` 追加语义、``block_id`` 形态 ``b_{runNo}_{blockNo:04d}``、locator JSON
（``page`` / ``paragraphNo`` / ``sectionName`` / ``pdfRegion`` / 适配器附加键）、
``section_path``、``is_boilerplate``、``table_data``、先提交 PENDING 再落块最后
置 READY 的两段式事务，以及失败契约（只把**重查仍为 PENDING** 的 run 降级
FAILED——模糊提交守卫）。

批 5b T3：同一次落盘顺带写**产物清单**（MinIO ``manifest.json`` +
``parse.json``）并把 ``artifact_key`` / ``artifact_hash`` / ``coverage`` 三列与
``quality_status=READY`` **在同一事务**内落库。产物写失败 ⇒ 三列留 NULL、
run 仍 READY（降级不阻断：检索与重建只依赖块行，产物缺失只是少了审计快照）。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.document_pipeline_models import BLOCK_TYPE_TEXT

logger = logging.getLogger(__name__)

#: 块行分批写入的批大小（与批 2a 一致）
_BLOCK_INSERT_BATCH = 500

#: 落盘失败码（parse_run.error_code）
ERROR_CODE_PARSE_PERSIST = "PARSE_PERSIST_FAILED"


async def persistParseRun(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    versionId: int,
    blocks: list[Any],
    pageCount: int | None,
    parserConfigHash: str,
    engine: str | None = None,
    perPage: list[dict] | None = None,
    catalogId: int | None = None,
    sourceKey: str | None = None,
    sourceSha256: str | None = None,
    totalPageCount: int | None = None,
    pageLimitTruncated: bool = False,
    sourceVerified: bool | None = None,
) -> Any:
    """同版本内追加一次解析运行：run 行 + 分批块行 + 产物三列。

    ``run_no`` = 该版本最新 ``run_no`` + 1；``supersedes_id`` 指向最新 run
    （**任意状态，含 FAILED**）⇒ REINDEX / 重试都在链上追加，不覆盖历史。

    ``perPage``：逐页来源证据。⚠️ **传 None 而不是 []**：空列表与 None 在 DB
    列上都落 NULL，但下游 coverage 要能区分「有逐页证据」与「无逐页证据」——
    空列表会让 coverage 落「blocks 口径」却带着逐页证据的空壳。统一归一为 None。

    **产物三列**（批 5b）：``catalogId`` 给了才写产物。写成功 ⇒ 三列与
    ``quality_status=READY`` **在同一事务**内落库；写失败 ⇒ 三列留 NULL、
    run 仍 READY（降级不阻断检索）。

    失败契约见模块 docstring（模糊提交守卫：只有重查仍为 PENDING 才降级 FAILED）。
    """
    # 归一：无逐页证据一律 None（空列表与 None 在 coverage 分支上等价，但
    # 语义上「无证据」与「空证据」必须区分——见函数 docstring 的 perPage 段）。
    perPageEvidence = perPage or None

    async with session_factory() as session:
        run, runId, runNo, createdAt = await _createPendingRun(
            session,
            versionId=versionId,
            parserConfigHash=parserConfigHash,
            engine=engine,
            perPageEvidence=perPageEvidence,
        )
        try:
            await _finalizeRun(
                session,
                run=run,
                runId=runId,
                runNo=runNo,
                blocks=blocks,
                pageCount=pageCount,
                artifactParams=_artifactParams(
                    catalogId=catalogId,
                    versionId=versionId,
                    rows=_buildBlockRows(blocks, runNo=runNo),
                    perPageEvidence=perPageEvidence,
                    totalPageCount=totalPageCount,
                    pageLimitTruncated=pageLimitTruncated,
                    parserConfigHash=parserConfigHash,
                    engine=engine,
                    sourceKey=sourceKey,
                    sourceSha256=sourceSha256,
                    sourceVerified=sourceVerified,
                    generatedAt=createdAt.isoformat(),
                ),
            )
            return run
        except Exception as exc:
            await session.rollback()
            await _markRunFailed(session, runId=runId, versionId=versionId, exc=exc)
            raise


def _artifactParams(
    *,
    catalogId: int | None,
    versionId: int,
    rows: list[dict[str, Any]],
    perPageEvidence: list[dict] | None,
    totalPageCount: int | None,
    pageLimitTruncated: bool,
    parserConfigHash: str,
    engine: str | None,
    sourceKey: str | None,
    sourceSha256: str | None,
    sourceVerified: bool | None,
    generatedAt: str,
) -> dict[str, Any]:
    """产物落盘参数包（catalogId 为 None ⇒ 不写产物 ⇒ 三列留 NULL）。"""
    return {
        "catalogId": catalogId,
        "versionId": versionId,
        "rows": rows,
        "perPage": perPageEvidence,
        "totalPageCount": totalPageCount,
        "pageLimitTruncated": pageLimitTruncated,
        "parserConfigHash": parserConfigHash,
        "engine": engine,
        "sourceKey": sourceKey,
        "sourceSha256": sourceSha256,
        "sourceVerified": sourceVerified,
        "generatedAt": generatedAt,
    }


async def _createPendingRun(
    session: AsyncSession,
    *,
    versionId: int,
    parserConfigHash: str,
    engine: str | None,
    perPageEvidence: list[dict] | None,
) -> tuple[Any, int, int, Any]:
    """插入并**提交** PENDING run 行；返回 (run, runId, runNo, createdAt)。

    先提交 PENDING 是刻意的：异常路径才有「已插入的行」可置 FAILED。

    ``createdAt`` 取 DB 时间（``run.created_time``）⇒ 同一 run 重建产物逐字节
    相同（设计 §D2）。⚠️ 必须在 commit **前**取：提交后属性可能过期。
    """
    from app.domain.document_pipeline_models import DocumentParseRun

    latest = (
        await session.execute(
            select(DocumentParseRun)
            .where(DocumentParseRun.version_id == versionId)
            .order_by(DocumentParseRun.run_no.desc())
            .limit(1)
        )
    ).scalars().first()
    run = _buildRunRow(
        versionId=versionId,
        runNo=(latest.run_no + 1) if latest else 1,
        supersedesId=latest.id if latest else None,
        parserConfigHash=parserConfigHash,
        engine=engine,
        perPageEvidence=perPageEvidence,
    )
    session.add(run)
    try:
        await session.flush()
        runId = run.id
        runNo = run.run_no
        createdAt = run.created_time
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    return run, runId, runNo, createdAt


def _buildRunRow(
    *,
    versionId: int,
    runNo: int,
    supersedesId: int | None,
    parserConfigHash: str,
    engine: str | None,
    perPageEvidence: list[dict] | None,
) -> Any:
    """PENDING run 行的字段构造（``run_no`` / ``supersedes_id`` 审计链）。"""

    from app.domain.document_pipeline_models import (
        PARSE_STATUS_PENDING,
        DocumentParseRun,
    )

    return DocumentParseRun(
        version_id=versionId,
        run_no=runNo,
        parser_name="text-blocks",
        parser_config_hash=parserConfigHash,
        schema_version=1,
        quality_status=PARSE_STATUS_PENDING,
        supersedes_id=supersedesId,
        # 批 2b-i：解析引擎维度（None = 现状路径未走 sidecar；
        # PARSE_ENGINE_NAME = 路由成功；tesseract_fallback = 降级）。
        engine=engine,
        # 批 2b-i Task 4：逐页 sourceMethod 证据（对决统计用；空 ⇒ NULL）。
        per_page_summary=perPageEvidence,
    )


async def _finalizeRun(
    session: AsyncSession,
    *,
    run: Any,
    runId: int,
    runNo: int,
    blocks: list[Any],
    pageCount: int | None,
    artifactParams: dict[str, Any],
) -> None:
    """写块行 → 写产物 → 置 READY → commit（**同一事务**）。

    产物三列与 ``quality_status=READY`` 在同一事务落库 ⇒ 不会出现
    「READY 但三列 NULL 且不是降级」的中间态。
    """
    from app.domain.document_pipeline_models import PARSE_STATUS_READY

    rows = artifactParams["rows"]
    await _insertBlockRows(session, runId=runId, rows=rows)
    run.block_count = len(blocks)
    run.page_count = pageCount
    if artifactParams["catalogId"] is not None:
        await _writeArtifactColumns(
            session,
            run=run,
            runId=runId,
            runNo=runNo,
            artifactParams=artifactParams,
        )
    run.quality_status = PARSE_STATUS_READY
    await session.commit()


async def _insertBlockRows(
    session: AsyncSession, *, runId: int, rows: list[dict[str, Any]]
) -> None:
    """分批插入块行（批大小 500，避免单条 SQL 参数过多）。"""
    from app.domain.document_pipeline_models import DocumentBlock

    for start in range(0, len(rows), _BLOCK_INSERT_BATCH):
        for row in rows[start : start + _BLOCK_INSERT_BATCH]:
            session.add(DocumentBlock(parse_run_id=runId, **row))
        await session.flush()


async def _markRunFailed(
    session: AsyncSession, *, runId: int, versionId: int, exc: Exception
) -> None:
    """失败契约：按 id 重查 run 的真实状态，**只有仍是 PENDING 才降级 FAILED**。

    模糊提交守卫：若 READY 事务已在服务端落地、仅客户端 commit 抛错，重查会看到
    READY + 已提交块行 ⇒ 保留 READY（产物是好的），不得降级成 FAILED —— 否则
    违反「FAILED run 无块行」的分支不变式。重查为空时记警告（无行可标，且不
    掩盖原始异常）。
    """
    from app.domain.document_pipeline_models import (
        PARSE_STATUS_FAILED,
        PARSE_STATUS_PENDING,
        DocumentParseRun,
    )

    persisted = (
        await session.execute(
            select(DocumentParseRun)
            .where(DocumentParseRun.id == runId)
            .execution_options(populate_existing=True)
        )
    ).scalars().first()
    if persisted is None:
        logger.warning(
            "解析 run 重查为空，无法标记失败：runId=%s versionId=%s err=%r",
            runId,
            versionId,
            exc,
        )
        return
    if persisted.quality_status != PARSE_STATUS_PENDING:
        logger.warning(
            "解析 run 已是 %s，跳过降级 FAILED：runId=%s versionId=%s",
            persisted.quality_status,
            runId,
            versionId,
        )
        return
    persisted.quality_status = PARSE_STATUS_FAILED
    persisted.error_code = ERROR_CODE_PARSE_PERSIST
    persisted.error_message = str(exc)[:500]
    await session.commit()


def _buildBlockRows(blocks: list[Any], *, runNo: int) -> list[dict[str, Any]]:
    """块 → 落库行字段（DB 行与产物 JSON **同源**：同一份字段构造两处）。

    同源是产物可信的前提：产物里的 ``block_type`` / ``originalText`` 必须与块行
    逐条相等，否则「产物是块行的快照」这句话就是假的（设计 §D2）。
    """
    rows: list[dict[str, Any]] = []
    for offset, textBlock in enumerate(blocks, start=1):
        locator: dict[str, Any] = {
            "page": textBlock.page_number,
            "paragraphNo": textBlock.paragraph_no,
            "sectionName": textBlock.section_name,
        }
        bbox = getattr(textBlock, "bbox", None)
        if bbox is not None:
            locator["pdfRegion"] = [float(value) for value in bbox]
        # 批 2b-ii XLSX/XLS：适配器给出的单元格定位（sheet/cellRange/
        # rowStart/rowEnd/visible/printArea）**并入**同一 locator JSONB，与
        # page/paragraphNo/sectionName（批 2a）及 pdfRegion（批 2b-i）共存，
        # 不自成一层。
        blockLocator = getattr(textBlock, "locator", None)
        if isinstance(blockLocator, dict):
            locator.update(blockLocator)
        rows.append(
            {
                "block_no": offset,
                "block_id": f"b_{runNo}_{offset:04d}",
                "block_type": getattr(textBlock, "block_type", BLOCK_TYPE_TEXT),
                "text": textBlock.text,
                "original_text": textBlock.text,
                "locator": locator,
                # 批 2b-ii DOCX 适配器给出多级标题路径时原样落库；其余格式无
                # section_path ⇒ 保持批 2a 的单级语义。
                "section_path": (
                    list(textBlock.section_path)
                    if getattr(textBlock, "section_path", None)
                    else ([textBlock.section_name] if textBlock.section_name else None)
                ),
                # B3：样板块不删除，标记后供切分排除 / UI 灰显。
                "is_boilerplate": bool(getattr(textBlock, "is_boilerplate", False)),
                # B2：表格结构（非表格块为 NULL，none_as_null 保证 SQL NULL）。
                "table_data": getattr(textBlock, "table_data", None),
            }
        )
    return rows


async def _writeArtifactColumns(
    session: AsyncSession,
    *,
    run: Any,
    runId: int,
    runNo: int,
    artifactParams: dict[str, Any],
) -> None:
    """写产物对象并把三列回填到 run 行（**与置 READY 同一事务**）。

    写失败 ⇒ 三列留 NULL、run 仍 READY（降级不阻断：检索只依赖块行）。
    """
    from app.services.document_artifact_service import (
        buildStandardizedBlocks,
        persistParseArtifacts,
    )

    blocks = buildStandardizedBlocks(
        rows=artifactParams["rows"], perPage=artifactParams["perPage"]
    )
    result = await persistParseArtifacts(
        catalogId=artifactParams["catalogId"],
        versionId=artifactParams["versionId"],
        parseRunId=runId,
        runNo=runNo,
        blocks=blocks,
        perPage=artifactParams["perPage"],
        totalPageCount=artifactParams["totalPageCount"],
        pageLimitTruncated=artifactParams["pageLimitTruncated"],
        parserConfigHash=artifactParams["parserConfigHash"],
        engine=artifactParams["engine"],
        sourceKey=artifactParams["sourceKey"],
        sourceSha256=artifactParams["sourceSha256"],
        sourceVerified=artifactParams["sourceVerified"],
        generatedAt=artifactParams["generatedAt"],
    )
    if result["skipped"]:
        logger.warning(
            "解析产物写入失败（降级：三列留 NULL，run 仍 READY）：runId=%s 原因=%s",
            runId,
            result["skipped"],
        )
        return
    _applyArtifactColumns(run=run, runId=runId, result=result)


def _applyArtifactColumns(*, run: Any, runId: int, result: dict[str, Any]) -> None:
    """把产物三列回填到 run 行。

    coverage 非 dict ⇒ 该列留 NULL + 记 warning（DB CHECK 要求 JSON 对象，
    否则 CHECK 拒绝会变成 500）；产物其它两列照落。
    """
    coverage = result["coverage"]
    if not isinstance(coverage, dict):
        logger.warning(
            "解析 coverage 非 dict（该列留 NULL）：runId=%s 类型=%s",
            runId,
            type(coverage).__name__,
        )
    else:
        run.coverage = coverage
    run.artifact_key = result["artifactKey"]
    run.artifact_hash = result["artifactHash"]
