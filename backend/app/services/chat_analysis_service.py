"""CHAT-02 明细下钻 / 收藏 / 分析报告的**服务层**（V1.5.1 A 线）。

取数纪律
--------
**本模块不写任何 SQL、不复制任何统计口径**：下钻一律经 INT-01 的统一语义
查询服务落地（``object_instance_service.listInstances`` → ``workbench_drilldown``
入口已由 INT-01 接到 ``unified_semantic_query.runUnifiedQuery``）。需要新口径时
**写接口需求交主控**，不在本包另立口径。

三态分离（禁止把「查不到」与「查不动」混同）
------------------------------------------
- ``READY``：有行且口径可用；
- ``EMPTY``：口径可用但范围内无行（**不是**零值降级）；
- ``UNAVAILABLE``：口径不可用（缺绑定键 / 数据源不可用 / 钉住的发布不可用）
  ⇒ 带稳定原因码，``total`` 为 ``null``。

授权
----
每次下钻 / 收藏重开 / 导出下载 / 复制 / 分享解析都**重新判权**：统一语义查询
服务按 ``CurrentUser`` 做对象资产授权 + 数据行级授权；无权 ⇒ 403（**不**返回
零值、**不**返回旧汇总）。
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.dependencies import CurrentUser
from app.domain.exceptions import NotFoundError, ValidationError
from app.domain.models import BusinessObjectKpi, KpiCatalog
from app.schemas.chat_analysis import (
    ChatDrilldownRead,
    ChatExportSnapshot,
    ChatFilterDefinition,
)
from app.services.object_instance_service import (
    InstanceQueryParams,
    listInstances,
)

logger = logging.getLogger(__name__)

__all__ = [
    "CHAT_ANALYSIS_SWITCH",
    "chatAnalysisEnabled",
    "collectAuthorizedRows",
    "exportRequestSignature",
    "resolveMetricDefinition",
    "resolveObjectCode",
    "runChatDrilldown",
    "snapshotFrom",
]

#: 分析面开关（默认关 ⇒ 端点 404；回退 = 关开关，零数据副作用）。
CHAT_ANALYSIS_SWITCH = "ENABLE_CHAT_ANALYSIS"

#: 导出全量明细的行数上限（超过 ⇒ 显式截断并标注，不静默少导）。
MAX_EXPORT_ROWS = 20000

#: 导出分页步长（= 受控实例查询的单页上限）。
EXPORT_PAGE_SIZE = 200


def chatAnalysisEnabled() -> bool:
    """分析面开关（**每次读当前设置**，不在 import 期固化）。"""
    return bool(getSettings().enableChatAnalysis)


def _dumpRows(rows: list[Any]) -> list[dict[str, Any]]:
    """实例行 ⇒ 前端契约（camelCase JSON）。"""
    dumped: list[dict[str, Any]] = []
    for row in rows:
        if hasattr(row, "model_dump"):
            dumped.append(row.model_dump(by_alias=True))
        else:
            dumped.append(dict(row))
    return dumped


async def resolveObjectCode(
    session: AsyncSession, *, objectCode: str | None, metricCode: str | None
) -> str:
    """业务对象码 ⇒ 解析（给了就用；没给则**由指标键反查**挂载对象）。

    反查依据 = ``business_object_kpi``（对象 ↔ KPI 目录的显式挂载，ONT-02）。
    反查不到 ⇒ ``ValidationError``（**不猜**、不回落成全量查询）。
    """
    if objectCode:
        return objectCode
    if metricCode:
        kpiId = (
            await session.execute(
                select(KpiCatalog.id).where(KpiCatalog.kpi_code == metricCode)
            )
        ).scalar_one_or_none()
        if kpiId is not None:
            boCode = (
                await session.execute(
                    select(BusinessObjectKpi.bo_code).where(
                        BusinessObjectKpi.kpi_id == kpiId
                    )
                )
            ).scalars().first()
            if boCode:
                return str(boCode)
    raise ValidationError("缺少业务对象：objectCode 为空且无法由指标键反查")


async def resolveMetricDefinition(
    session: AsyncSession, *, objectCode: str, metricCode: str | None
) -> dict[str, Any] | None:
    """指标键 ⇒ 目录口径（业务定义 / 粒度 / 单位）。

    - 指标不存在 ⇒ ``NotFoundError``；
    - 指标未挂到该对象 ⇒ ``ValidationError``（**不**静默忽略指标键）。
    """
    if not metricCode:
        return None
    kpi = (
        await session.execute(
            select(KpiCatalog).where(KpiCatalog.kpi_code == metricCode)
        )
    ).scalar_one_or_none()
    if kpi is None:
        raise NotFoundError(f"指标 {metricCode} 不存在")
    attached = (
        await session.execute(
            select(BusinessObjectKpi.bo_code).where(
                BusinessObjectKpi.bo_code == objectCode,
                BusinessObjectKpi.kpi_id == kpi.id,
            )
        )
    ).scalar_one_or_none()
    if attached is None:
        raise ValidationError(f"指标 {metricCode} 未挂载到对象 {objectCode}")
    return {
        "kpi_code": kpi.kpi_code,
        "kpi_name": kpi.kpi_name,
        "business_definition": kpi.business_definition,
        "formula": kpi.formula,
        "grain": kpi.grain,
        "unit": kpi.unit,
        "data_source": kpi.data_source,
        "owner": kpi.owner,
    }


async def runChatDrilldown(
    session: AsyncSession,
    *,
    user: CurrentUser,
    objectCode: str,
    metricCode: str | None = None,
    filters: ChatFilterDefinition | None = None,
    offset: int = 0,
    limit: int = 20,
    semanticVersion: str | None = None,
    releaseId: int | None = None,
    executionId: str | None = None,
    today: date | None = None,
) -> ChatDrilldownRead:
    """指标 ⇒ 授权明细行（**保留原筛选**；无权 ⇒ 403）。

    取数经 INT-01 统一语义查询服务（``listInstances`` 的 ``workbench_drilldown``
    入口）；本函数只做**契约映射**与**筛选回显**。
    """
    effectiveFilters = filters or ChatFilterDefinition()
    params = InstanceQueryParams(
        orgCodes=tuple(effectiveFilters.org_codes),
        supplierKeys=tuple(effectiveFilters.supplier_keys),
        materialKeys=tuple(effectiveFilters.material_keys),
        dateFrom=effectiveFilters.date_from,
        dateTo=effectiveFilters.date_to,
        monthsBack=effectiveFilters.months_back,
        minOverdueDays=effectiveFilters.min_overdue_days,
        overdueOnly=effectiveFilters.overdue_only,
        offset=offset,
        limit=limit,
        semanticVersion=semanticVersion,
        releaseId=releaseId,
    )
    read = await listInstances(session, objectCode, user=user, params=params)
    summary = read.summary
    return ChatDrilldownRead(
        state=read.state,
        reason=read.reason,
        detail=read.detail,
        object_code=objectCode,
        metric_code=metricCode,
        execution_id=executionId,
        total=read.total,
        offset=read.offset,
        limit=read.limit,
        next_offset=(read.resume.next_offset if read.resume else None),
        rows=_dumpRows(list(read.rows)),
        summary=summary.model_dump(by_alias=True) if summary is not None else None,
        excluded_rows=_dumpRows(list(read.excluded_rows)),
        filters=effectiveFilters,
        unit=(summary.unit if summary is not None else None),
        mixed_units=(summary.mixed_units if summary is not None else False),
        semantic_version=read.semantic_version,
        semantic_release_id=read.semantic_release_id,
        query_hash=read.query_hash,
        warnings=list(read.warnings),
    )


async def collectAuthorizedRows(
    session: AsyncSession,
    *,
    user: CurrentUser,
    objectCode: str,
    metricCode: str | None = None,
    filters: ChatFilterDefinition | None = None,
    semanticVersion: str | None = None,
    releaseId: int | None = None,
    executionId: str | None = None,
    maxRows: int = MAX_EXPORT_ROWS,
) -> ChatDrilldownRead:
    """取**全量**授权行（导出用；分页合计与导出行数必须一致）。

    - 逐页取数（每页 200 行），直到取满 ``total``；
    - 超过 ``maxRows`` ⇒ ``truncated=True``（**显式标注**，不静默少导）；
    - 任一页不可用 ⇒ 直接返回该状态（**不**用半截数据出件）。
    """
    effectiveFilters = filters or ChatFilterDefinition()
    collected: list[dict[str, Any]] = []
    offset = 0
    last: ChatDrilldownRead | None = None
    while True:
        page = await runChatDrilldown(
            session,
            user=user,
            objectCode=objectCode,
            metricCode=metricCode,
            filters=effectiveFilters,
            offset=offset,
            limit=EXPORT_PAGE_SIZE,
            semanticVersion=semanticVersion,
            releaseId=releaseId,
            executionId=executionId,
        )
        last = page
        if page.state != "READY":
            return page
        collected.extend(page.rows)
        total = page.total or 0
        if len(collected) >= total or not page.rows:
            break
        if len(collected) >= maxRows:
            break
        offset = page.next_offset if page.next_offset is not None else offset + len(page.rows)
    assert last is not None
    truncated = bool(last.total is not None and len(collected) < last.total)
    return last.model_copy(update={"rows": collected, "next_offset": None})


def snapshotFrom(
    drilldown: ChatDrilldownRead,
    *,
    metric: dict[str, Any] | None,
    exportedRows: int,
    truncated: bool,
    source: str,
) -> ChatExportSnapshot:
    """下钻结果 ⇒ 生成时快照（口径 / 版本 / 来源 / 缺口）。

    **诚实优先**：语义版本取不到就是 ``None``（前端显示 unknown），缺口逐条
    列出，**不补造**未接入的条款或来源。
    """
    caliberParts: list[str] = []
    filters = drilldown.filters
    if filters is not None:
        if filters.org_codes:
            caliberParts.append("组织 " + ",".join(filters.org_codes))
        if filters.supplier_keys:
            caliberParts.append("供应商 " + ",".join(filters.supplier_keys))
        if filters.material_keys:
            caliberParts.append("物料 " + ",".join(filters.material_keys))
        if filters.overdue_only:
            caliberParts.append("仅逾期")
        if filters.min_overdue_days is not None:
            caliberParts.append(f"逾期天数 ≥ {filters.min_overdue_days}")
        caliberParts.append(f"月份窗口 {filters.months_back}")
    if metric is not None:
        caliberParts.append(
            "指标口径：" + str(metric.get("business_definition") or metric.get("kpi_name") or "")
        )
    gaps: list[str] = []
    if drilldown.semantic_version is None:
        gaps.append("无已激活语义发布（semanticVersion 未知，未编造版本号）")
    summary = drilldown.summary or {}
    missingDate = summary.get("missingDateLines")
    if missingDate:
        gaps.append(f"缺承诺日行 {missingDate} 条（单列，不并入合计）")
    if drilldown.excluded_rows:
        gaps.append(f"已排除行 {len(drilldown.excluded_rows)} 条（关闭 / 异常，单列）")
    if drilldown.mixed_units:
        gaps.append("多单位各有量：不给跨单位合计数量")
    if truncated:
        gaps.append(f"导出行数达到上限，**未**覆盖全部授权行（截断）")
    gaps.append("本报告不补造未接入的制度条款原文")
    return ChatExportSnapshot(
        generated_at=datetime.now().astimezone().isoformat(timespec="seconds"),
        object_code=drilldown.object_code,
        metric_code=drilldown.metric_code,
        caliber="；".join(part for part in caliberParts if part),
        source=source,
        semantic_version=drilldown.semantic_version,
        semantic_release_id=drilldown.semantic_release_id,
        query_hash=drilldown.query_hash,
        unit=drilldown.unit,
        mixed_units=drilldown.mixed_units,
        total_rows=drilldown.total,
        exported_rows=exportedRows,
        truncated=truncated,
        gaps=gaps,
    )


def exportRequestSignature(
    *,
    title: str | None,
    question: str,
    objectCode: str,
    metricCode: str | None,
    filters: ChatFilterDefinition,
) -> dict[str, Any]:
    """同一幂等键下的请求指纹（键复用但内容改变 ⇒ 409，不覆盖原操作）。

    ``filters`` 用模型字段名（snake_case）与 ``chat_analysis_store._filtersToJson``
    同键形，保证回放时能与 ``report_instance.params["filters"]`` 精确比对。
    """
    return {
        "title": title,
        "question": question,
        "object_code": objectCode,
        "metric_code": metricCode,
        "filters": filters.model_dump(),
    }
