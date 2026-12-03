"""解析产物落盘（parse_run + document_block）——Worker 与同步路径共用。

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
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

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
) -> Any:
    """同版本内追加一次解析运行：run 行 + 分批块行（supersedes 审计链）。

    ``run_no`` = 该版本最新 ``run_no`` + 1；``supersedes_id`` 指向最新 run
    （**任意状态，含 FAILED**）⇒ REINDEX / 重试都在链上追加，不覆盖历史。
    run 行先以 PENDING **提交**（拿到 id，并让异常路径有行可标 FAILED），
    块行分批写入后同事务置 READY。

    ``perPage``：逐页来源证据（``RoutedParseResult.perPage``）；空列表 / None
    ⇒ SQL NULL（现状路径没有逐页证据，不冒充）。

    失败契约：异常路径下先 rollback 半途块行 → 按 id 重查 run 的真实状态。
    **只有重查结果为 PENDING 才置 FAILED**（带 error 详情）→ commit → 重抛，
    让 Worker 的批 0 退避接手（job 仍停在 PARSE，可整体重跑）。

    **模糊提交守卫**：若 READY 事务已在服务端落地、仅客户端 commit 抛错，
    重查会看到 READY + 已提交块行 ⇒ 保留 READY（产物是好的），不得降级成
    FAILED —— 否则违反「FAILED run 无块行」的分支不变式。重查为空时记警告
    （无行可标，且不掩盖原始异常）。
    """

    from app.domain.document_pipeline_models import (
        BLOCK_TYPE_TEXT,
        PARSE_STATUS_FAILED,
        PARSE_STATUS_PENDING,
        PARSE_STATUS_READY,
        DocumentBlock,
        DocumentParseRun,
    )

    async with session_factory() as session:
        latest = (
            await session.execute(
                select(DocumentParseRun)
                .where(DocumentParseRun.version_id == versionId)
                .order_by(DocumentParseRun.run_no.desc())
                .limit(1)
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
            # 批 2b-i：解析引擎维度（None = 现状路径未走 sidecar；
            # PARSE_ENGINE_NAME = 路由成功；tesseract_fallback = 降级）。
            engine=engine,
            # 批 2b-i Task 4：逐页 sourceMethod 证据（对决统计用；空 ⇒ NULL）。
            per_page_summary=perPage or None,
        )
        session.add(run)
        try:
            await session.flush()
            runId = run.id
            runNo = run.run_no
            # 先提交 PENDING run：异常路径才有「已插入的行」可置 FAILED。
            await session.commit()
        except Exception:
            await session.rollback()
            raise

        try:
            for start in range(0, len(blocks), _BLOCK_INSERT_BATCH):
                for offset, textBlock in enumerate(
                    blocks[start : start + _BLOCK_INSERT_BATCH], start=start
                ):
                    locator: dict[str, Any] = {
                        "page": textBlock.page_number,
                        "paragraphNo": textBlock.paragraph_no,
                        "sectionName": textBlock.section_name,
                    }
                    bbox = getattr(textBlock, "bbox", None)
                    if bbox is not None:
                        # 统一 JSON 扩展：引擎可提供时归一化区域即可见；
                        # 文字层块无 bbox ⇒ 保持批 2a 的 locator 形状（不加键）。
                        locator["pdfRegion"] = [float(value) for value in bbox]
                    # 批 2b-ii XLSX/XLS：适配器给出的单元格定位（sheet/
                    # cellRange/rowStart/rowEnd/visible/printArea）**并入**
                    # 同一 locator JSONB，与 page/paragraphNo/sectionName（批 2a）
                    # 及 pdfRegion（批 2b-i）共存，不自成一层。
                    blockLocator = getattr(textBlock, "locator", None)
                    if isinstance(blockLocator, dict):
                        locator.update(blockLocator)
                    session.add(
                        DocumentBlock(
                            parse_run_id=runId,
                            block_no=offset + 1,
                            block_id=f"b_{runNo}_{offset + 1:04d}",
                            block_type=getattr(
                                textBlock, "block_type", BLOCK_TYPE_TEXT
                            ),
                            text=textBlock.text,
                            original_text=textBlock.text,
                            locator=locator,
                            # 批 2b-ii：DOCX 适配器给出多级标题路径时原样落库；
                            # 其余格式无 section_path ⇒ 保持批 2a 的单级语义。
                            section_path=(
                                list(textBlock.section_path)
                                if getattr(textBlock, "section_path", None)
                                else ([textBlock.section_name]
                                      if textBlock.section_name
                                      else None)
                            ),
                            # B3：样板块不删除，标记后供切分排除 / UI 灰显。
                            is_boilerplate=bool(
                                getattr(textBlock, "is_boilerplate", False)
                            ),
                            # B2：表格结构（非表格块为 NULL，none_as_null 保证 SQL NULL）。
                            table_data=getattr(textBlock, "table_data", None),
                        )
                    )
                await session.flush()
            run.block_count = len(blocks)
            run.page_count = pageCount
            run.quality_status = PARSE_STATUS_READY
            await session.commit()
            return run
        except Exception as exc:
            await session.rollback()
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
            elif persisted.quality_status != PARSE_STATUS_PENDING:
                # 模糊提交：READY（含已提交块行）已在服务端落地，客户端才抛错。
                # 产物是好的 ⇒ 保留 READY，禁止降级成 FAILED（FAILED run 无块行）。
                logger.warning(
                    "解析 run 已是 %s，跳过降级 FAILED：runId=%s versionId=%s",
                    persisted.quality_status,
                    runId,
                    versionId,
                )
            else:
                persisted.quality_status = PARSE_STATUS_FAILED
                persisted.error_code = ERROR_CODE_PARSE_PERSIST
                persisted.error_message = str(exc)[:500]
                await session.commit()
            raise
