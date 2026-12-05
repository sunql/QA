"""发布链编排（批 3b Task 3）：对账验证 → VERIFIED → 指针 CAS 切换 → 保留 2 清理。

从 ``document_index_service`` 独立成模块：index_service 已在 800 行红线附近
（批 3b Task 1 裁决），发布链是自足的编排关注点（对账/状态晋升/指针/清理，
只依赖共享核 ``markIndexRunFailed`` 与哨兵常量），拆出后两文件各守 ≤800。
``document_index_service.verifyAndPublishIndexRun`` 为兼容 re-export（brief
口径的消费面不变）。

时序（设计 §发布/回退时序）：

```
Worker INDEX WRITTEN（3a 已有）
→ 对账验证（queryDocumentChunksV2 按 index_run_id 计数 == expected_count
   + 抽样关键片段可读；维度由集合 schema 保证）
→ VERIFIED → 同事务：catalog.published_index_run_id = index_run.id（CAS）
→ 清理：该 version VERIFIED 批次 > 保留窗口 ⇒ 最旧批次 RETIRED
   + deleteDocumentChunksV2ByRun
```

**失败面红线**：发布链绝不向调用方抛（Worker 在 v1 写成功后调用，发布链
异常不得回灌 v1 热路径——照 3a 影子红线同款守卫形态）；对账不齐保持
WRITTEN 可重入重发布；哨兵 run（parse_run_id 0/NULL）防御性拒绝。
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.document_index_models import (
    INDEX_RUN_STATE_FAILED,
    INDEX_RUN_STATE_PENDING,
    INDEX_RUN_STATE_RETIRED,
    INDEX_RUN_STATE_VERIFIED,
    INDEX_RUN_STATE_WRITING,
    INDEX_RUN_STATE_WRITTEN,
    DocumentIndexRun,
)
from app.domain.document_pipeline_models import (
    VERSION_STATUS_PENDING,
    DocumentVersion,
)
from app.domain.models import DocumentCatalog

logger = logging.getLogger(__name__)

#: 发布对账计数不齐（Milvus 可查但计数/抽样与 expected_count 不符）；
#: 批次**保持 WRITTEN** 可重入重发布（不阻塞 v1，v1 仍是现行检索担当）
ERROR_CODE_PUBLISH_RECONCILE_MISMATCH = "INDEX_V2_PUBLISH_RECONCILE_MISMATCH"
#: 发布对账查询异常（Milvus 不可达/抖动）——同上保持 WRITTEN
ERROR_CODE_PUBLISH_RECONCILE_ERROR = "INDEX_V2_PUBLISH_RECONCILE_ERROR"
#: 哨兵 run（parse_run_id 0/NULL，内联/同步路径）进发布链的防御拒绝
ERROR_CODE_PUBLISH_SENTINEL_REJECTED = "INDEX_V2_PUBLISH_SENTINEL_REJECTED"

#: 对账重试次数：flush 后立即 query 可能撞 Milvus Bounded 快照窗口（~5s）读旧值
#: （3a Task 4 实测）⇒ 计数不齐时退避重查，耗尽仍不齐才判失败。
RECONCILE_ATTEMPTS = 3
#: 对账重试间隔（秒）：覆盖 Bounded 快照窗口的量级。
RECONCILE_RETRY_INTERVAL_SECONDS = 2.5

#: 每个 catalog/version 保留的 VERIFIED 批次窗口（用户裁决：保留最近 2 批）
RETAINED_VERIFIED_RUNS = 2

#: 对账抽样输出字段（关键片段可读 = 来源文档 + 页码定位非缺失）
_RECONCILE_OUTPUT_FIELDS = ["document_id", "page_number"]

#: 指针切换 CAS（批 1 ``_SYNC_CATALOG_PROJECTION_SQL`` 同形态：谓词不满足
#: ⇒ 0 行空转）。双守卫：
#: **版本守卫**（修复轮 1）：``run.version_id == 该 catalog 的最新版本 id``
#:  （MAX(document_version.id)，PENDING/PUBLISHED 均算）——对齐「指针 = 当前
#:  生效批次」语义：首次发布放行（刚解析的版本即最新）、换版 B 的 run 放行
#:  （指针前进到 B 批次）、旧版本 run 晚到被拦、同版本 REINDEX 放行。
#:  ⚠️ 不用 ``published_version_id`` 等值：finishJob 才切版本指针 ⇒ INDEX 段
#:  发布时首次为 NULL（等值恒假 ⇒ 首发死锁）、换版时仍指旧版本（B 的 run 被
#:  拦 ⇒ 指针永久搁浅在 A 批次，切 v2 后换版检索返回旧内容）。
#: **前进守卫**：指针只随 run id 单调前进 ⇒ 旧任务晚到不回滚新批次；
#: ``<=`` 使指针已在本批次时为幂等空写（重发布恒成功）。
_PUBLISH_POINTER_SQL = text(
    """
UPDATE document_catalog
SET published_index_run_id = :run_id
WHERE id = :catalog_id
  AND (published_index_run_id IS NULL OR published_index_run_id <= :run_id)
  AND :version_id = (
      SELECT MAX(v.id)
      FROM document_version v
      WHERE v.catalog_id = :catalog_id
  )
RETURNING id
"""
)


async def verifyAndPublishIndexRun(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    indexRunId: int,
    catalogId: int,
    deferPointer: bool = False,
) -> dict[str, Any]:
    """发布编排（批 3b）：对账验证 → VERIFIED → 指针 CAS → 保留 2 清理。

    时序（设计 §发布/回退时序）：``queryDocumentChunksV2`` 按 index_run_id
    计数 == ``expected_count`` 且抽样片段可读 ⇒ VERIFIED，**同事务** CAS 切
    ``document_catalog.published_index_run_id``；随后该 version 的 VERIFIED
    批次超过 :data:`RETAINED_VERIFIED_RUNS` ⇒ 最旧批次 RETIRED +
    ``deleteDocumentChunksV2ByRun``（Milvus 侧按 run 幂等，失败只 warning——
    RETIRED 即清理标记，可按 run 补删）。

    **失败面**：对账不齐/异常 ⇒ 保持 WRITTEN + ``error_code``（可重入重发布）；
    哨兵 run（``parse_run_id`` 0/NULL）⇒ FAILED（防御，内联批次无 DB 块可对账）；
    CAS 落空（指针已被更新批次占用 / 目录已切其他版本）⇒ VERIFIED 但
    ``published=False``，指针不动。

    本函数**绝不向调用方抛**（Worker 在 v1 写成功后调用，发布链异常不得回灌
    v1 热路径）；返回 ``{"state", "published", "retired", "deferred"}``（意外
    异常时 ``state`` 为 ``None``）。

    ``deferPointer=True``（生效时间闸门，未到期版本）：对账通过后 run 仍晋升
    VERIFIED，但**不执行指针 CAS** ⇒ ``published=False``、``deferred=True``。
    """

    try:
        return await _verifyAndPublishInner(
            session_factory,
            indexRunId=indexRunId,
            catalogId=catalogId,
            deferPointer=deferPointer,
        )
    except Exception as exc:  # noqa: BLE001 —— 发布链绝不注入 v1 热路径
        logger.warning(
            "v2 发布链异常（保持现状不阻塞调用方）：indexRunId=%s"
            " catalogId=%s err=%r",
            indexRunId,
            catalogId,
            exc,
        )
        return {"state": None, "published": False, "retired": [], "deferred": False}


async def _verifyAndPublishInner(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    indexRunId: int,
    catalogId: int,
    deferPointer: bool = False,
) -> dict[str, Any]:
    """发布编排主体（守卫形态见 ``verifyAndPublishIndexRun`` docstring）。"""

    # 共享核经惰性导入取用（避免 index_service ⇄ 本模块顶层 import 环）
    from app.services.document_index_service import (
        SENTINEL_PARSE_RUN_ID,
        markIndexRunFailed,
    )

    async with session_factory() as session:
        run = await session.get(DocumentIndexRun, indexRunId)
    if run is None:
        raise ValueError(f"index_run 不存在，无法发布：id={indexRunId}")
    if run.parse_run_id is None or run.parse_run_id == SENTINEL_PARSE_RUN_ID:
        # 防御：哨兵 run 不进发布链（无 DB parse_run 可溯源，对账无意义）
        await markIndexRunFailed(
            session_factory,
            indexRunId=indexRunId,
            errorCode=ERROR_CODE_PUBLISH_SENTINEL_REJECTED,
        )
        return {
            "state": INDEX_RUN_STATE_FAILED,
            "published": False,
            "retired": [],
            "deferred": False,
        }
    if run.state not in (INDEX_RUN_STATE_WRITTEN, INDEX_RUN_STATE_VERIFIED):
        # PENDING/WRITING（记账未落定）/ RETIRED（已清）/ FAILED：不发布
        return {
            "state": run.state,
            "published": False,
            "retired": [],
            "deferred": False,
        }
    if run.state == INDEX_RUN_STATE_WRITTEN:
        isVerified = await _reconcileForPublish(
            session_factory,
            indexRunId=indexRunId,
            expectedCount=run.expected_count,
        )
        if not isVerified:
            return {
                "state": INDEX_RUN_STATE_WRITTEN,
                "published": False,
                "retired": [],
                "deferred": False,
            }
    published, state, deferred = await _promoteAndSwitchPointer(
        session_factory,
        indexRunId=indexRunId,
        catalogId=catalogId,
        deferPointer=deferPointer,
    )
    retired = await _retireExcessVerifiedRuns(
        session_factory, versionId=run.version_id, catalogId=catalogId
    )
    return {
        "state": state,
        "published": published,
        "retired": retired,
        "deferred": deferred,
    }


async def _reconcileForPublish(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    indexRunId: int,
    expectedCount: int,
) -> bool:
    """对账验证：计数 == expected_count 且抽样片段含来源/页码（可重试退避）。

    维度由集合 schema 保证（``ensureDocumentCollectionV2`` 建集合即钉 dim），
    对账只补「写进去了、条数齐、片段可读」三项。
    """

    from app.infrastructure.milvus_client import queryDocumentChunksV2

    for attempt in range(1, RECONCILE_ATTEMPTS + 1):
        try:
            rows = queryDocumentChunksV2(
                f"index_run_id == {int(indexRunId)}",
                outputFields=_RECONCILE_OUTPUT_FIELDS,
                limit=max(int(expectedCount), 1),
            )
        except Exception as exc:  # noqa: BLE001 —— 查询异常按对账失败处理
            await _markReconcileFailed(
                session_factory,
                indexRunId=indexRunId,
                errorCode=ERROR_CODE_PUBLISH_RECONCILE_ERROR,
                exc=exc,
            )
            return False
        if _reconcileCountMatches(rows, expectedCount):
            return True
        if attempt < RECONCILE_ATTEMPTS:
            # Bounded 快照窗口（~5s）内可能读到旧值 ⇒ 退避重查（3a 前车之鉴）
            await asyncio.sleep(RECONCILE_RETRY_INTERVAL_SECONDS)
    await _markReconcileFailed(
        session_factory,
        indexRunId=indexRunId,
        errorCode=ERROR_CODE_PUBLISH_RECONCILE_MISMATCH,
        exc=RuntimeError(f"count={len(rows)} expected={expectedCount}"),
    )
    return False


def _reconcileCountMatches(rows: list[dict[str, Any]], expectedCount: int) -> bool:
    """对账判据：计数非零且 == expected_count，抽样首条含 document_id/page_number。"""

    if not rows or len(rows) != expectedCount:
        return False
    first = rows[0]
    return bool(first.get("document_id")) and "page_number" in first


async def _markReconcileFailed(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    indexRunId: int,
    errorCode: str,
    exc: Exception | None,
) -> None:
    """对账失败记账：**保持 WRITTEN** 只落 error_code（批次可重试发布）。"""

    logger.warning(
        "v2 发布对账未通过（保持 WRITTEN 可重试）：indexRunId=%s code=%s err=%r",
        indexRunId,
        errorCode,
        exc,
    )
    try:
        async with session_factory() as session:
            run = await session.get(DocumentIndexRun, indexRunId)
            if run is not None:
                run.error_code = errorCode
                await session.commit()
    except Exception as exc2:  # noqa: BLE001 —— 记账抖动不改变对账结论
        logger.warning(
            "对账失败记账落库异常（best-effort）：indexRunId=%s err=%r",
            indexRunId,
            exc2,
        )


async def _promoteAndSwitchPointer(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    indexRunId: int,
    catalogId: int,
    deferPointer: bool = False,
) -> tuple[bool, str, bool]:
    """同事务：VERIFIED 落定 + 指针 CAS（``_PUBLISH_POINTER_SQL``）。

    CAS 0 行 = 指针已被更新批次占用或目录已切其他版本 ⇒ 本批次只 VERIFIED
    不发布（``published=False``），指针保持不动（旧任务晚到不回滚新批次）。

    ``deferPointer=True``（未到生效时间）⇒ 只晋升 VERIFIED，**不执行 CAS**，
    返回 ``(False, VERIFIED, True)``——版本指针由 ``finishJob`` 的
    ``versionPublish=None`` 一并跳过。
    """

    async with session_factory() as session:
        run = await session.get(DocumentIndexRun, indexRunId)
        if run is None:
            return False, INDEX_RUN_STATE_WRITTEN, False
        if run.state == INDEX_RUN_STATE_WRITTEN:
            # 修复轮 1（F4）：对账通过 ⇒ VERIFIED 晋升时清 error_code——
            # 此前对账失败留下的失败码在 VERIFIED 行上是矛盾账面。
            run.state = INDEX_RUN_STATE_VERIFIED
            run.error_code = None
        flipped = None
        if not deferPointer:
            flipped = (
                await session.execute(
                    _PUBLISH_POINTER_SQL,
                    {
                        "run_id": indexRunId,
                        "catalog_id": catalogId,
                        "version_id": run.version_id,
                    },
                )
            ).first()
        await session.commit()
    return flipped is not None, INDEX_RUN_STATE_VERIFIED, deferPointer


async def _retireExcessVerifiedRuns(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    versionId: int | None,
    catalogId: int,
) -> list[int]:
    """保留窗口清理：VERIFIED 批次 > :data:`RETAINED_VERIFIED_RUNS` ⇒ 最旧 RETIRED。

    指针所在批次永不入选（回退面）；RETIRED 落库后逐 run 调
    ``deleteDocumentChunksV2ByRun``（幂等；失败只 warning，可按 run 补删）。
    返回本次 retired 的 run id 列表。
    """

    if versionId is None:
        return []
    from app.infrastructure.milvus_client import deleteDocumentChunksV2ByRun

    async with session_factory() as session:
        pointerId = (
            await session.execute(
                select(DocumentCatalog.published_index_run_id).where(
                    DocumentCatalog.id == catalogId
                )
            )
        ).scalar_one_or_none()
        # 新→旧排序，窗口外（最旧）即候选；指针批次豁免（回退面）
        verifiedIds = (
            (
                await session.execute(
                    select(DocumentIndexRun.id)
                    .where(
                        DocumentIndexRun.version_id == versionId,
                        DocumentIndexRun.state == INDEX_RUN_STATE_VERIFIED,
                    )
                    .order_by(
                        DocumentIndexRun.run_no.desc(), DocumentIndexRun.id.desc()
                    )
                )
            )
            .scalars()
            .all()
        )
        retireIds = [
            runId
            for runId in verifiedIds[RETAINED_VERIFIED_RUNS:]
            if runId != pointerId
        ]
        if retireIds:
            await session.execute(
                update(DocumentIndexRun)
                .where(DocumentIndexRun.id.in_(retireIds))
                .values(state=INDEX_RUN_STATE_RETIRED)
            )
            await session.commit()
    for runId in retireIds:
        try:
            deleteDocumentChunksV2ByRun(runId)
        except Exception as exc:  # noqa: BLE001 —— 清理失败可按 run 补删
            logger.warning(
                "RETIRED 批次 v2 记录清理失败（可按 run 补删）：indexRunId=%s"
                " err=%r",
                runId,
                exc,
            )
    return list(retireIds)


# ---------------------------------------------------------------------------
# 回退（批 3b Task 5 / 设计 T6）：指针切回上一 VERIFIED 批次
# ---------------------------------------------------------------------------

#: 回退指针 CAS：只认**当前指针值**（与发布链的前进守卫方向相反——回退是
#: 把指针往回切，不能用 ``<=`` 单调谓词）。``IS NOT DISTINCT FROM`` 覆盖
#: 指针为 NULL 的起点（尚未发布过的目录也可直接指向其 VERIFIED 批次）。
#: 并发下指针被他人先动 ⇒ 0 行空转 ⇒ 明确 ConflictError（可重试）。
_ROLLBACK_POINTER_SQL = text(
    """
UPDATE document_catalog
SET published_index_run_id = :target_id
WHERE id = :catalog_id
  AND published_index_run_id IS NOT DISTINCT FROM :expected_id
RETURNING id
"""
)


async def rollbackToVerifiedRun(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    catalogId: int,
    targetIndexRunId: int | None = None,
) -> dict[str, Any]:
    """回退到 VERIFIED 批次（设计 T6）：指针 CAS 切到目标 run，目标保持 VERIFIED。

    - ``targetIndexRunId=None``（缺省）= **上一 VERIFIED 批次**：当前指针之外
      的最近一个 VERIFIED 批次（按 run id 倒序），**排除待生效（PENDING）版本
      的批次**；
    - 显式指定目标时须为该目录（经 version 归属）的 **VERIFIED** 批次；
      **RETIRED 批次不可复活**（保留窗口外的批次 v2 数据已按 run 删除，
      指过去只能得到空结果——明确 409，不做静默降级）；**PENDING 版本批次
      同样拒绝**（延后批次尚未生效，切过去会让未来内容提前可检索且版本/索引
      指针不一致）；其余非 VERIFIED 状态同样拒绝；
    - **不自动删新批次**：回退后原指针批次仍 VERIFIED 在保留窗口内，可再切回；
    - 指针 CAS 只认当前指针值：并发发布先动指针 ⇒ ConflictError（可重试）。

    返回 ``{"rolledBack", "fromIndexRunId", "toIndexRunId"}``（camelCase，与
    既有端点返回形状一致）。目录不存在 ⇒ NotFoundError。
    """

    from app.domain.exceptions import ConflictError, NotFoundError

    async with session_factory() as session:
        catalog = await session.get(DocumentCatalog, catalogId)
        if catalog is None:
            raise NotFoundError(f"文档目录不存在：id={catalogId}")
        expectedPointer = catalog.published_index_run_id
        targetId = await _resolveRollbackTarget(
            session,
            catalogId=catalogId,
            currentPointer=expectedPointer,
            targetIndexRunId=targetIndexRunId,
        )
        flipped = (
            await session.execute(
                _ROLLBACK_POINTER_SQL,
                {
                    "target_id": targetId,
                    "catalog_id": catalogId,
                    "expected_id": expectedPointer,
                },
            )
        ).first()
        if flipped is None:
            raise ConflictError(
                "发布指针已被并发更新，请重试回退"
            )
        await session.commit()
    logger.info(
        "v2 批次回退：catalogId=%s 指针 %s → %s",
        catalogId,
        expectedPointer,
        targetId,
    )
    return {
        "rolledBack": True,
        "fromIndexRunId": expectedPointer,
        "toIndexRunId": targetId,
    }


async def _resolveRollbackTarget(
    session: AsyncSession,
    *,
    catalogId: int,
    currentPointer: int | None,
    targetIndexRunId: int | None,
) -> int:
    """解析回退目标：缺省 = 指针外最近 VERIFIED；显式 = 校验归属与状态。

    **两条路径都排除 PENDING 版本的批次**：未来生效的版本其 run 已 VERIFIED
    但指针未切（延后发布）；把它当回退目标会让未来内容提前可检索，且
    ``published_version_id`` 仍指旧版本 ⇒ 闸门绕过 + 版本/索引指针不一致。
    """

    from app.domain.exceptions import ConflictError, NotFoundError

    if targetIndexRunId is None:
        targetId = (
            await session.execute(
                select(DocumentIndexRun.id)
                .join(
                    DocumentVersion,
                    DocumentIndexRun.version_id == DocumentVersion.id,
                )
                .where(
                    DocumentVersion.catalog_id == catalogId,
                    DocumentVersion.status != VERSION_STATUS_PENDING,
                    DocumentIndexRun.state == INDEX_RUN_STATE_VERIFIED,
                    DocumentIndexRun.id != currentPointer,
                )
                .order_by(DocumentIndexRun.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if targetId is None:
            raise ConflictError(
                "没有可回退的已验证批次（当前指针之外无 VERIFIED 批次）"
            )
        return targetId

    row = (
        await session.execute(
            select(
                DocumentIndexRun,
                DocumentVersion.catalog_id,
                DocumentVersion.status,
            )
            .join(
                DocumentVersion,
                DocumentIndexRun.version_id == DocumentVersion.id,
            )
            .where(DocumentIndexRun.id == targetIndexRunId)
        )
    ).first()
    if row is None or row[1] != catalogId:
        raise NotFoundError(
            f"回退目标批次不存在或不属于该文档：indexRunId={targetIndexRunId}"
        )
    targetRun = row[0]
    if row[2] == VERSION_STATUS_PENDING:
        raise ConflictError(
            f"回退目标批次属于待生效版本，不可回退：indexRunId={targetIndexRunId}"
        )
    if targetRun.state == INDEX_RUN_STATE_RETIRED:
        # 保留窗口外 ⇒ v2 数据已按 run 删除：复活只会得到空批次，明确拒绝
        raise ConflictError(
            f"回退目标批次已被清理（RETIRED，v2 数据已删除），不可复活："
            f"indexRunId={targetIndexRunId}"
        )
    if targetRun.state != INDEX_RUN_STATE_VERIFIED:
        raise ConflictError(
            f"回退目标批次状态为 {targetRun.state}，仅 VERIFIED 批次可回退："
            f"indexRunId={targetIndexRunId}"
        )
    return targetRun.id


# ---------------------------------------------------------------------------
# 悬挂清扫（批 3b Task 6 台账收尾）
# ---------------------------------------------------------------------------


#: 同版本遗留 PENDING/WRITING 行被新 run 接替（悬挂清扫终态码）。
#: ⚠️ 拼写按 brief/计划逐字（「stale, succeeded」——被后继批次接替；
#: 消费方对账按此串，勿"修正"拼法）。
ERROR_CODE_INDEX_RUN_STALE = "INDEX_RUN_STALE_SUCCEDDED"


async def sweepStaleIndexRuns(
    session_factory: async_sessionmaker[AsyncSession], *, versionId: int
) -> None:
    """新 run 开启前清扫同版本遗留 PENDING/WRITING 行（best-effort，不抛）。

    Worker 崩溃/重试会留悬挂非终态行：对账/发布/幂等判定只认终态 ⇒ 行永远
    卡死。新 run 开启（``document_index_service._openIndexRun``，Worker/内联/
    回填三路径共经）时把同版本旧行统一标 FAILED。**不扫全表**——重启场景的
    跨版本孤儿 sweep 归运维（批 3b 台账口径，不做）；哨兵 run 不清扫
    （调用点对 ``versionId=None`` 挡掉：NULL 版本是跨文档共享序列，无法按
    catalog 圈定）。清扫自身失败只 warning——新 run 照常开启，悬挂行留给
    下一次新 run 再扫。

    住发布模块的归宿：``_openIndexRun`` 调用点在 index_service，其 800 行
    红线已顶格（Task 1 裁决），brief 明示本模块可作替代宿主（同为 index_run
    状态机编排关注点）。
    """

    try:
        async with session_factory() as session:
            staleRunIds = (
                (
                    await session.execute(
                        select(DocumentIndexRun.id).where(
                            DocumentIndexRun.version_id == versionId,
                            DocumentIndexRun.state.in_(
                                [INDEX_RUN_STATE_PENDING, INDEX_RUN_STATE_WRITING]
                            ),
                        )
                    )
                )
                .scalars()
                .all()
            )
            if not staleRunIds:
                return
            await session.execute(
                update(DocumentIndexRun)
                .where(DocumentIndexRun.id.in_(staleRunIds))
                .values(
                    state=INDEX_RUN_STATE_FAILED,
                    error_code=ERROR_CODE_INDEX_RUN_STALE,
                )
            )
            await session.commit()
    except Exception as exc:  # noqa: BLE001 —— 清扫失败不阻断新 run 开启
        logger.warning(
            "悬挂 index_run 清扫失败（best-effort）：versionId=%s err=%r",
            versionId,
            exc,
        )
