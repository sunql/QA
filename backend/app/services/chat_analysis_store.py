"""CHAT-02 收藏 / 分析件的**持久化**（V1.5.1 A 线）。

**为什么复用 ``report_instance``（零迁移）**
-------------------------------------
CHAT-02 需要两样持久化：① 收藏的**查询定义**；② 已生成分析件的定义 + 快照。
本包**不新增迁移**（迁移头 0230 / 0231 已被并行包占用），因此复用既有的
``report_instance``（模板化报告实例，M4/A8）作为**存储**：

- ``template_code`` 区分用途：``CHAT_QUERY_FAVORITE`` / ``CHAT_ANALYSIS_EXPORT``；
- ``params``（JSONB）存**查询定义**（问题 / 对象 / 指标 / 筛选）；
- ``sections``（JSONB）存生成时的**快照**（口径 / 版本 / 来源 / 缺口）；
- ``summary``（Text）存生成时的**报告正文样本**（下载时按当前权限重新生成）；
- ``created_by`` = 归属人（列表 / 读取一律**只查本人**）。

⚠️ 与 M4 报告台账**隔离**：``report_template_service`` 侧的读 / 审批入口
不认 ``CHAT_`` 前缀的模板码 ⇒ CHAT-02 的行不会混进 M4 报告列表，也不会被
M4 审批流改状态（避免「收藏被 admin 批成 APPROVED ⇒ 变成全员可见」）。

**不变量**
--------
1. 收藏行**不含任何结果值** ⇒ 旧汇总（140 件）无处可取（任务书 C02）。
2. 分析件只存**定义 + 快照**，字节在下载时按当前权限**重新生成**（C05 / C09）。
3. 归属判定一律 ``created_by == 当前用户``；他人一律 404（不泄露存在性）。
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import ReportInstance
from app.schemas.chat_analysis import (
    ChatExportRead,
    ChatExportSnapshot,
    ChatFavoriteRead,
    ChatFilterDefinition,
)

__all__ = [
    "EXPORT_TEMPLATE_CODE",
    "FAVORITE_TEMPLATE_CODE",
    "createExportRow",
    "createFavoriteRow",
    "deleteFavoriteRow",
    "exportRowToParams",
    "favoriteRowToRead",
    "exportRowToRead",
    "findExportRowByIdempotencyKey",
    "listExportRows",
    "listFavoriteRows",
    "loadExportRow",
    "loadFavoriteRow",
    "markExportRevoked",
    "readFilterDefinition",
]

#: 收藏行的模板码（与 M4 模板码空间隔离）。
FAVORITE_TEMPLATE_CODE = "CHAT_QUERY_FAVORITE"
#: 分析件行的模板码。
EXPORT_TEMPLATE_CODE = "CHAT_ANALYSIS_EXPORT"

#: CHAT-02 模板码前缀（M4 侧据此拒绝读 / 审批）。
CHAT_TEMPLATE_PREFIX = "CHAT_"


def _filtersToJson(filters: ChatFilterDefinition) -> dict[str, Any]:
    return {
        "org_codes": list(filters.org_codes),
        "supplier_keys": list(filters.supplier_keys),
        "material_keys": list(filters.material_keys),
        "date_from": filters.date_from,
        "date_to": filters.date_to,
        "months_back": filters.months_back,
        "min_overdue_days": filters.min_overdue_days,
        "overdue_only": filters.overdue_only,
    }


def readFilterDefinition(params: dict[str, Any] | None) -> ChatFilterDefinition:
    """从行载荷里读回筛选定义（**只读定义**，不含结果）。"""
    raw = (params or {}).get("filters") or {}
    return ChatFilterDefinition(
        org_codes=list(raw.get("org_codes") or []),
        supplier_keys=list(raw.get("supplier_keys") or []),
        material_keys=list(raw.get("material_keys") or []),
        date_from=raw.get("date_from"),
        date_to=raw.get("date_to"),
        months_back=int(raw.get("months_back") or 12),
        min_overdue_days=raw.get("min_overdue_days"),
        overdue_only=bool(raw.get("overdue_only") or False),
    )


async def createFavoriteRow(
    session: AsyncSession,
    *,
    owner: str,
    title: str,
    question: str,
    objectCode: str,
    metricCode: str | None,
    filters: ChatFilterDefinition,
    runId: str | None = None,
    executionId: str | None = None,
) -> ReportInstance:
    """写入一条收藏（**只存定义**）。"""
    row = ReportInstance(
        template_code=FAVORITE_TEMPLATE_CODE,
        title=title,
        params={
            "question": question,
            "object_code": objectCode,
            "metric_code": metricCode,
            "filters": _filtersToJson(filters),
            "run_id": runId,
            "execution_id": executionId,
        },
        sections=[],
        summary=None,
        created_by=owner,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def listFavoriteRows(
    session: AsyncSession, *, owner: str
) -> list[ReportInstance]:
    """本人收藏（按创建倒序）。"""
    stmt = (
        select(ReportInstance)
        .where(
            ReportInstance.template_code == FAVORITE_TEMPLATE_CODE,
            ReportInstance.created_by == owner,
        )
        .order_by(ReportInstance.id.desc())
    )
    return list((await session.execute(stmt)).scalars().all())


async def loadFavoriteRow(
    session: AsyncSession, *, favoriteId: int, owner: str
) -> ReportInstance | None:
    """按 id 取本人收藏（他人 / 不存在 ⇒ ``None`` ⇒ API 层 404）。"""
    stmt = select(ReportInstance).where(
        ReportInstance.id == favoriteId,
        ReportInstance.template_code == FAVORITE_TEMPLATE_CODE,
        ReportInstance.created_by == owner,
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def deleteFavoriteRow(
    session: AsyncSession, *, favoriteId: int, owner: str
) -> bool:
    """删除本人收藏（不存在 / 非本人 ⇒ ``False``）。"""
    row = await loadFavoriteRow(session, favoriteId=favoriteId, owner=owner)
    if row is None:
        return False
    await session.delete(row)
    await session.commit()
    return True


def favoriteRowToRead(row: ReportInstance) -> ChatFavoriteRead:
    """收藏行 ⇒ DTO（**只有定义**，没有结果字段）。"""
    params = row.params or {}
    return ChatFavoriteRead(
        id=int(row.id),
        title=row.title,
        question=str(params.get("question") or ""),
        object_code=str(params.get("object_code") or ""),
        metric_code=params.get("metric_code"),
        filters=readFilterDefinition(params),
        created_at=getattr(row, "created_time", None),
        updated_at=getattr(row, "updated_time", None),
    )


async def createExportRow(
    session: AsyncSession,
    *,
    owner: str,
    title: str,
    question: str,
    objectCode: str,
    metricCode: str | None,
    filters: ChatFilterDefinition,
    exportFormat: str,
    snapshot: ChatExportSnapshot,
    reportText: str | None,
    runId: str | None = None,
    executionId: str | None = None,
    idempotencyKey: str | None = None,
    requestTitle: str | None = None,
) -> ReportInstance:
    """写入一条分析件（定义 + 快照 + 生成时报告样本；**不含字节**）。"""
    row = ReportInstance(
        template_code=EXPORT_TEMPLATE_CODE,
        title=title,
        params={
            "question": question,
            "request_title": requestTitle if requestTitle is not None else title,
            "object_code": objectCode,
            "metric_code": metricCode,
            "filters": _filtersToJson(filters),
            "format": exportFormat,
            "token": uuid.uuid4().hex,
            "share_token": None,
            "revoked": False,
            "run_id": runId,
            "execution_id": executionId,
            "idempotency_key": idempotencyKey,
            # 操作键：归属人 + 幂等键（响应/审计可追溯同一次生成请求）
            "operation_key": (
                f"{owner}:{idempotencyKey}" if idempotencyKey else None
            ),
        },
        sections=[snapshot.model_dump(by_alias=True)],
        summary=reportText,
        created_by=owner,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def listExportRows(
    session: AsyncSession, *, owner: str
) -> list[ReportInstance]:
    """本人分析件（按创建倒序）。"""
    stmt = (
        select(ReportInstance)
        .where(
            ReportInstance.template_code == EXPORT_TEMPLATE_CODE,
            ReportInstance.created_by == owner,
        )
        .order_by(ReportInstance.id.desc())
    )
    return list((await session.execute(stmt)).scalars().all())


async def loadExportRow(
    session: AsyncSession, *, exportId: int, owner: str | None = None
) -> ReportInstance | None:
    """按 id 取分析件。

    ``owner is None`` ⇒ **分享解析**用（凭 token 定位，不做归属判定；
    归属判定由调用方按**接收人自己的权限**重查完成）。
    """
    stmt = select(ReportInstance).where(
        ReportInstance.id == exportId,
        ReportInstance.template_code == EXPORT_TEMPLATE_CODE,
    )
    if owner is not None:
        stmt = stmt.where(ReportInstance.created_by == owner)
    return (await session.execute(stmt)).scalar_one_or_none()


async def loadExportRowByToken(
    session: AsyncSession, *, token: str
) -> ReportInstance | None:
    """按下载令牌取分析件（令牌不可猜：uuid4 hex）。"""
    if not token:
        return None
    stmt = select(ReportInstance).where(
        ReportInstance.template_code == EXPORT_TEMPLATE_CODE,
        ReportInstance.params["token"].astext == token,
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def loadExportRowByShareToken(
    session: AsyncSession, *, shareToken: str
) -> ReportInstance | None:
    """按分享令牌取分析件。"""
    if not shareToken:
        return None
    stmt = select(ReportInstance).where(
        ReportInstance.template_code == EXPORT_TEMPLATE_CODE,
        ReportInstance.params["share_token"].astext == shareToken,
    )
    return (await session.execute(stmt)).scalar_one_or_none()


def exportRowToRead(row: ReportInstance) -> ChatExportRead:
    """分析件行 ⇒ DTO（**不含字节**）。"""
    params = exportRowToParams(row)
    snapshotRaw = (row.sections or [{}])[0]
    snapshot = ChatExportSnapshot.model_validate(snapshotRaw)
    exportId = int(row.id)
    return ChatExportRead(
        id=exportId,
        title=row.title,
        question=str(params.get("question") or ""),
        format=str(params.get("format") or "excel"),
        download_path=f"/api/v1/chat-analysis/exports/{exportId}/download",
        share_path=(
            f"/api/v1/chat-analysis/exports/share/{params['share_token']}"
            if params.get("share_token")
            else None
        ),
        revoked=bool(params.get("revoked") or False),
        snapshot=snapshot,
        created_at=getattr(row, "created_time", None),
    )


async def findExportRowByIdempotencyKey(
    session: AsyncSession, *, owner: str, idempotencyKey: str
) -> ReportInstance | None:
    """按归属人 + 幂等键取已生成的分析件（重复请求回放同一件，不重复发放链接）。"""
    if not idempotencyKey:
        return None
    stmt = (
        select(ReportInstance)
        .where(
            ReportInstance.template_code == EXPORT_TEMPLATE_CODE,
            ReportInstance.created_by == owner,
            ReportInstance.params["idempotency_key"].astext == idempotencyKey,
        )
        .order_by(ReportInstance.id.asc())
    )
    return (await session.execute(stmt)).scalars().first()


def exportRowToParams(row: ReportInstance) -> dict[str, Any]:
    """分析件行 ⇒ 载荷（防御性拷贝；调用方不得就地改）。"""
    return dict(row.params or {})


async def updateExportParams(
    session: AsyncSession, *, row: ReportInstance, params: dict[str, Any]
) -> ReportInstance:
    """整体替换分析件载荷（不可变风格：构造新 dict 再赋值）。

    ``updated_time`` 由 ``TimestampMixin`` 的 ``onupdate`` 自动刷新（不手改）。
    """
    row.params = dict(params)
    await session.commit()
    await session.refresh(row)
    return row


async def markExportRevoked(
    session: AsyncSession, *, exportId: int, owner: str
) -> bool:
    """失效本包生成件链接（T08 回退：下载 / 分享一律拒绝）。"""
    row = await loadExportRow(session, exportId=exportId, owner=owner)
    if row is None:
        return False
    params = exportRowToParams(row)
    params["revoked"] = True
    params["share_token"] = None
    await updateExportParams(session, row=row, params=params)
    return True
