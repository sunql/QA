"""AI 运营指标只读端点（OPS-01 · V1.5.1 D 线）。

端点：

- ``GET /api/v1/ops-metrics/summary``    按维度分组的运营指标汇总；
- ``GET /api/v1/ops-metrics/executions``  执行明细（脱敏；可复算汇总）；
- ``GET /api/v1/ops-metrics/dictionary``  指标字典（口径 SSOT 下发）。

⚠️ **默认脱敏**：本组端点**不下发任何正文 / 原文** —— 只有计数、耗时、模型、
Token / 成本与执行号。脱敏在服务端完成，不是「前端不显示」。

⚠️ **开关**：``ENABLE_OPS_METRICS`` 默认**关** ⇒ 关闭时整组端点 404（回退 =
关开关；数据与审批历史保留在库里）。

⚠️ **权限**：读端点对所有登录用户开放，但**非 admin 只能看到自己名下的执行**
（受限运营账号看不到跨组织聚合）⇒ 不扩权。
"""

# ruff: noqa: B008 -- 全仓 API 层统一使用 FastAPI 的 Depends 默认参数写法。

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb
from app.domain.ops_metrics_schemas import (
    OpsExecutionListRead,
    OpsMetricsSummaryRead,
)
from app.services.ops_metrics.service import (
    DETAIL_PAGE_MAX,
    OpsScope,
    buildExecutionList,
    buildSummary,
    loadFacts,
    normalizeDimension,
)
from app.services.ops_metrics.vocabulary import metricDictionary

router = APIRouter(prefix="/ops-metrics", tags=["ops-metrics"])

#: 运营端点的开关名（默认关 ⇒ 404）。
OPS_METRICS_SWITCH = "ENABLE_OPS_METRICS"


def opsMetricsEnabled() -> bool:
    """开关读取（**每次都读**，不在 import 期固化）。"""
    from app.config import getSettings

    return bool(getSettings().enableOpsMetrics)


def _requireEnabled() -> None:
    if not opsMetricsEnabled():
        # 404 而不是 403：未开启时这个面**不存在**（与「没开 = 没有这个面」一致）。
        raise HTTPException(status_code=404, detail="AI 运营指标未启用")


def _parseIntList(raw: str | None) -> tuple[int, ...] | None:
    if not raw:
        return None
    values: list[int] = []
    for part in raw.split(","):
        text = part.strip()
        if not text:
            continue
        if not text.lstrip("-").isdigit():
            raise HTTPException(status_code=422, detail="非法 id 列表")
        values.append(int(text))
    return tuple(values) or None


async def _loadFactsSafe(
    session: AsyncSession,
    scope: OpsScope,
    *,
    period_from: datetime | None,
    period_to: datetime | None,
    models: tuple[str, ...] | None,
):
    """读取事实并把**非法期间**转成 422（而不是 500）。

    期间起止颠倒是**调用方错误**（边界输入）⇒ 必须 fail fast 且给可读提示。
    """
    try:
        return await loadFacts(
            session,
            scope,
            period_from=period_from,
            period_to=period_to,
            models=models,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


def _parseStrList(raw: str | None) -> tuple[str, ...] | None:
    if not raw:
        return None
    values = tuple(part.strip() for part in raw.split(",") if part.strip())
    return values or None


@router.get("/summary", response_model=OpsMetricsSummaryRead)
async def readOpsMetricsSummary(
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    dimension: Annotated[str | None, Query()] = None,
    periodFrom: Annotated[datetime | None, Query()] = None,
    periodTo: Annotated[datetime | None, Query()] = None,
    applicationIds: Annotated[str | None, Query()] = None,
    versionNos: Annotated[str | None, Query()] = None,
    models: Annotated[str | None, Query()] = None,
) -> OpsMetricsSummaryRead:
    """运营指标汇总（按应用 / 版本 / 模型 / 期间分组）。"""
    _requireEnabled()
    scope = OpsScope.forUser(
        user,
        application_ids=_parseIntList(applicationIds),
        version_nos=_parseIntList(versionNos),
    )
    facts = await _loadFactsSafe(
        session,
        scope,
        period_from=periodFrom,
        period_to=periodTo,
        models=_parseStrList(models),
    )
    payload = buildSummary(facts, dimension=normalizeDimension(dimension))
    return OpsMetricsSummaryRead.model_validate(payload)


@router.get("/executions", response_model=OpsExecutionListRead)
async def readOpsMetricExecutions(
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    periodFrom: Annotated[datetime | None, Query()] = None,
    periodTo: Annotated[datetime | None, Query()] = None,
    applicationIds: Annotated[str | None, Query()] = None,
    versionNos: Annotated[str | None, Query()] = None,
    models: Annotated[str | None, Query()] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=DETAIL_PAGE_MAX)] = 50,
) -> OpsExecutionListRead:
    """执行明细（脱敏；与汇总同源 ⇒ 可复算）。"""
    _requireEnabled()
    scope = OpsScope.forUser(
        user,
        application_ids=_parseIntList(applicationIds),
        version_nos=_parseIntList(versionNos),
    )
    facts = await _loadFactsSafe(
        session,
        scope,
        period_from=periodFrom,
        period_to=periodTo,
        models=_parseStrList(models),
    )
    payload = buildExecutionList(facts, offset=offset, limit=limit)
    return OpsExecutionListRead.model_validate(payload)


@router.get("/dictionary")
async def readOpsMetricDictionary(
    _user: CurrentUser = Depends(getCurrentUser),
) -> dict[str, Any]:
    """指标字典（口径 SSOT：粒度 / 分母 / 去重键 / 失败分类）。"""
    _requireEnabled()
    return {
        "metrics": metricDictionary(),
        "granularities": ["request", "execution", "attempt", "step"],
        "dimensions": ["application", "version", "model", "period"],
        "classes": [
            "ANSWERED",
            "CANCELLED",
            "NO_ANSWER",
            "REJECTED",
            "DEGRADED",
            "UNKNOWN",
        ],
        "notes": [
            "问答量按执行号去重；Token / 成本按每次真实调用逐次计量。",
            "比率型指标零分母时 value 为 null（无数据），不返回 0。",
            "降级为代理口径（未绑定语义发布），会高估，详见归档指标字典。",
        ],
    }
