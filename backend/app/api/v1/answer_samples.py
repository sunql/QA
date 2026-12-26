"""标准响应样本 API（CHAT-01 · V1.5.1 A 线）。

- ``GET /api/v1/answer-samples/capabilities``：样本能力探测（前端据此决定是否显示演示面板）
- ``GET /api/v1/answer-samples/procurement``：采购样本回答卡（D1–D7 真值锚点）
- ``GET /api/v1/answer-samples/production``：生产样本回答卡（110/150 = 73.33%）

⚠️ 样本是**演练数据**（见 ``services/answer_sample_service.py`` 的口径声明），
不得当作已确认的业务真值。开关 ``ENABLE_ANSWER_SAMPLES`` 默认**关** ⇒ 未开启时
样本端点 404，前端不显示演示面板（回退 = 关开关，零数据残留）。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.dependencies import CurrentUser, getCurrentUser, getDb
from app.services.answer_sample_service import (
    SAMPLE_PAGE_MAX,
    sampleProcurementCard,
    sampleProductionCard,
)
from app.services.answer_scope import (
    normalizeListFilter,
    resolveScopedOrganizations,
)

router = APIRouter(prefix="/answer-samples", tags=["answer-samples"])

#: 样本端点的开关名（默认关 ⇒ 404）。
SAMPLE_SWITCH = "ENABLE_ANSWER_SAMPLES"


def _samplesEnabled() -> bool:
    return bool(getSettings().enableAnswerSamples)


def _requireEnabled() -> None:
    if not _samplesEnabled():
        # 404 而不是 403：未开启时这个面**不存在**（与「没开 = 没有这个面」一致）。
        raise HTTPException(status_code=404, detail="标准响应样本未启用")


@router.get("/capabilities")
async def answerSampleCapabilities(
    _user: CurrentUser = Depends(getCurrentUser),
) -> dict[str, Any]:
    """样本能力探测（始终可用；``enabled`` 决定演示面板是否出现）。"""
    return {"enabled": _samplesEnabled(), "datasets": ["procurement", "production"]}


@router.get("/procurement")
async def getProcurementAnswerSample(
    orgs: str | None = Query(default=None, description="逗号分隔的组织键（与授权范围求交）"),
    suppliers: str | None = Query(default=None, description="逗号分隔的供应商键（仅收窄）"),
    groupBy: str = Query(default="none", description="none | supplier | promiseDate"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=SAMPLE_PAGE_MAX),
    sortBy: str = Query(default="promiseDate"),
    sortOrder: str = Query(default="asc", description="asc | desc"),
    scenario: str = Query(default="default", description="default | adjusted"),
    includeOtherUnits: bool = Query(default=False),
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> dict[str, Any]:
    """采购样本回答卡（服务端派生授权范围 + 求交；聚合/分页/排序均在服务端）。

    ⚠️ ``orgs`` 是**用户筛选**而不是授权来源：先由服务端从 DB 身份派生授权
    组织范围，再与 ``orgs`` 求交；请求授权外组织 ⇒ 403
    ``ORGANIZATION_OUT_OF_SCOPE``（越权筛选不得扩大范围）。
    """
    _requireEnabled()
    orgScope = await resolveScopedOrganizations(session, _user, _splitKeys(orgs))
    supplierScope = normalizeListFilter(_splitKeys(suppliers))
    return sampleProcurementCard(
        orgs=orgScope,
        suppliers=supplierScope,
        groupBy=groupBy,
        offset=offset,
        limit=limit,
        sortBy=sortBy,
        sortOrder=sortOrder,
        scenario=scenario,
        includeOtherUnits=includeOtherUnits,
    )


@router.get("/production")
async def getProductionAnswerSample(
    scenario: str = Query(default="default", description="default | zero"),
    groupBy: str = Query(default="line"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=SAMPLE_PAGE_MAX),
    _user: CurrentUser = Depends(getCurrentUser),
) -> dict[str, Any]:
    """生产样本回答卡（合计完成 / 合计计划，不是行比例的平均）。"""
    _requireEnabled()
    return sampleProductionCard(
        scenario=scenario,
        groupBy=groupBy,
        offset=offset,
        limit=limit,
    )


def _splitKeys(raw: str | None) -> tuple[str, ...]:
    if not raw:
        return ()
    return tuple(part.strip() for part in raw.split(",") if part.strip())
