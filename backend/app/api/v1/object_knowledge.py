"""对象知识面板 REST 端点（ONT-04 · V1.4）。

路由只在 ``ENABLE_OBJECT_KNOWLEDGE=true`` 时注册（见 ``main.py`` / ``_testapp.py``）
⇒ **开关关闭时整组 404**，工作台回落到原页面（验收 C12）。

权限口径
--------
- **读**：登录即可（与工作台同级）；具体实例查询在服务层再做对象头表资产授权
  （无权 ⇒ 403，且不返回总数 / 金额）；证据回查逐次重验文档密级 + AI 上下文 +
  会话归属；知识面板按对象 ∩ 文档权限收窄。
- **不暴露** SQL、密钥、数据源连接串或直接存储地址；所有端点只读。
"""

from __future__ import annotations

# ruff: noqa: B008 -- 全仓 API 层统一使用 FastAPI 的 Depends 默认参数写法。
from datetime import datetime

from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb
from app.schemas.object_knowledge import (
    InstanceListRead,
    KnowledgePanelRead,
    MetricExplanationRead,
    WorkbenchEvidenceRead,
)
from app.services.object_evidence_service import buildWorkbenchEvidence
from app.services.object_instance_service import (
    InstanceQueryParams,
    listInstances,
)
from app.services.object_knowledge_service import buildKnowledgePanel
from app.services.object_metric_service import explainMetric

router = APIRouter(tags=["object-knowledge"])


def _noStore(response: Response) -> None:
    """实例 / 证据响应不进浏览器或代理缓存（撤权即时生效）。"""
    response.headers["Cache-Control"] = "no-store"


def _splitKeys(raw: str | None) -> tuple[str, ...]:
    if not raw:
        return ()
    return tuple(part.strip() for part in raw.split(",") if part.strip())


def _params(
    *,
    orgCodes: str | None,
    supplierKeys: str | None,
    materialKeys: str | None,
    dateFrom: str | None,
    dateTo: str | None,
    monthsBack: int,
    minOverdueDays: int | None,
    overdueOnly: bool,
    offset: int,
    limit: int,
    semanticVersion: str | None = None,
    releaseId: int | None = None,
    validityAt: datetime | None = None,
) -> InstanceQueryParams:
    return InstanceQueryParams(
        orgCodes=_splitKeys(orgCodes),
        supplierKeys=_splitKeys(supplierKeys),
        materialKeys=_splitKeys(materialKeys),
        dateFrom=dateFrom,
        dateTo=dateTo,
        monthsBack=monthsBack,
        minOverdueDays=minOverdueDays,
        overdueOnly=overdueOnly,
        offset=offset,
        limit=limit,
        semanticVersion=semanticVersion,
        releaseId=releaseId,
        validityAt=validityAt,
    )


_VALIDITY_AT_DESCRIPTION = (
    "业务时点（ISO8601 时刻或日期；未带时区按业务时区 Asia/Shanghai 解释）。"
    "给出 ⇒ 采购口径「今天」取该时点的业务日，且进入查询缓存隔离。"
)


@router.get(
    "/workbench/{code}/instances",
    response_model=InstanceListRead,
    summary="对象实例列表（按权限与对象能力加载；稳定分页）",
)
async def getObjectInstances(
    response: Response,
    code: str = Path(..., max_length=20),
    orgCodes: str | None = Query(default=None, description="逗号分隔的组织码"),
    supplierKeys: str | None = Query(default=None, description="逗号分隔"),
    materialKeys: str | None = Query(default=None, description="逗号分隔"),
    dateFrom: str | None = Query(default=None),
    dateTo: str | None = Query(default=None),
    monthsBack: int = Query(default=12, ge=1, le=36),
    minOverdueDays: int | None = Query(default=None, ge=0),
    overdueOnly: bool = Query(default=False),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=200),
    semanticVersion: str | None = Query(default=None),
    releaseId: int | None = Query(default=None, ge=1),
    validityAt: datetime | None = Query(default=None, description=_VALIDITY_AT_DESCRIPTION),
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> InstanceListRead:
    _noStore(response)
    params = _params(
        orgCodes=orgCodes,
        supplierKeys=supplierKeys,
        materialKeys=materialKeys,
        dateFrom=dateFrom,
        dateTo=dateTo,
        monthsBack=monthsBack,
        minOverdueDays=minOverdueDays,
        overdueOnly=overdueOnly,
        offset=offset,
        limit=limit,
        semanticVersion=semanticVersion,
        releaseId=releaseId,
        validityAt=validityAt,
    )
    return await listInstances(session, code, user=user, params=params)


@router.get(
    "/workbench/{code}/metrics/{metricCode}",
    response_model=MetricExplanationRead,
    summary="对象指标解释（消费 C4；C4 未交付时如实标注并用 legacy 只读口径）",
)
async def getObjectMetricExplanation(
    response: Response,
    code: str = Path(..., max_length=20),
    metricCode: str = Path(..., min_length=1, max_length=100),
    orgCodes: str | None = Query(default=None, description="逗号分隔的组织码"),
    supplierKeys: str | None = Query(default=None, description="逗号分隔"),
    materialKeys: str | None = Query(default=None, description="逗号分隔"),
    dateFrom: str | None = Query(default=None),
    dateTo: str | None = Query(default=None),
    monthsBack: int = Query(default=12, ge=1, le=36),
    minOverdueDays: int | None = Query(default=None, ge=0),
    semanticVersion: str | None = Query(default=None),
    releaseId: int | None = Query(default=None, ge=1),
    validityAt: datetime | None = Query(default=None, description=_VALIDITY_AT_DESCRIPTION),
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> MetricExplanationRead:
    _noStore(response)
    params = _params(
        orgCodes=orgCodes,
        supplierKeys=supplierKeys,
        materialKeys=materialKeys,
        dateFrom=dateFrom,
        dateTo=dateTo,
        monthsBack=monthsBack,
        minOverdueDays=minOverdueDays,
        overdueOnly=False,
        offset=0,
        limit=20,
        semanticVersion=semanticVersion,
        releaseId=releaseId,
        validityAt=validityAt,
    )
    return await explainMetric(
        session, code, metricCode, user=user, params=params
    )


@router.get(
    "/workbench/{code}/knowledge",
    response_model=KnowledgePanelRead,
    summary="对象关联知识（有效制度依据 / 候选 / 仍可核实事实）",
)
async def getObjectKnowledge(
    response: Response,
    code: str = Path(..., max_length=20),
    validityAt: datetime | None = Query(
        default=None,
        description=(
            "业务时点（ISO8601 时刻或日期；未带时区按业务时区 Asia/Shanghai 解释）。"
            "给出 ⇒ 按该时刻判定关联有效期（basisStatus）。"
        ),
    ),
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> KnowledgePanelRead:
    _noStore(response)
    return await buildKnowledgePanel(
        session, code, user=user, validityAt=validityAt
    )


@router.get(
    "/workbench/{code}/evidence/{evidenceId}",
    response_model=WorkbenchEvidenceRead,
    summary="工作台证据定位（按版本回查；每次重验权限与版本归属）",
)
async def getObjectEvidence(
    response: Response,
    code: str = Path(..., max_length=20),
    evidenceId: int = Path(..., ge=1),
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> WorkbenchEvidenceRead:
    _noStore(response)
    return await buildWorkbenchEvidence(
        session, code, evidenceId, user=user
    )
