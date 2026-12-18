"""AI Feature Layer REST API（Phase 4.3）。

挂在 /api/v1/features：定义 CRUD + 特征值查询 + 单/批量计算。
与 entity_mapping / kpi_catalog 同模式：扁平路径 + Depends(getCurrentUser) 鉴权。
Feature 不进 Neo4j / Milvus（预计算快照，不参与本体检索）。

ACL：PUT / DELETE 走 AclService（owner-based），PermissionDenied → 403（service 层抛）。
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb
from app.domain.models import FeatureDefinition
from app.domain.schemas import (
    FeatureComputeBatchResult,
    FeatureComputeResult,
    FeatureDefinitionCreate,
    FeatureDefinitionHistoryRead,
    FeatureDefinitionRead,
    FeatureDefinitionUpdate,
    FeatureQueryResponse,
    FeatureValueRead,
)
from app.services.feature_compute_service import FeatureComputeService
from app.services.feature_definition_service import FeatureDefinitionService
from app.services.feature_query_service import FeatureQueryService
from app.services.history_service import HistoryService

router = APIRouter(dependencies=[])

logger = logging.getLogger(__name__)


def _safeReadRow(row: FeatureDefinition) -> FeatureDefinitionRead | None:
    """单行安全反序列化：脏行（如 registry 滞后/历史异常 entity_type）不破坏整页。

    FIX-02 V16 / B04.04：保留写入校验（create/update 仍 422）；存量脏行只在
    服务端日志定位（id / feature_name / 原始 entity_type），不进入响应 ——
    不泄露、不静默（可 grep event=FEATURE_DEFINITION_ROW_UNREADABLE 对账）。
    """
    try:
        return FeatureDefinitionRead.model_validate(row)
    except ValidationError:
        logger.warning(
            "event=FEATURE_DEFINITION_ROW_UNREADABLE "
            "feature_definition 行反序列化失败（已跳过，不进入响应；"
            "写入校验保留）id=%s feature_name=%s entity_type=%r",
            row.id,
            row.feature_name,
            row.entity_type,
        )
        return None
_service = FeatureDefinitionService()
_computeService = FeatureComputeService()
_queryService = FeatureQueryService()
_history_service = HistoryService()


def getFeatureDefinitionService() -> FeatureDefinitionService:
    """service 无状态依赖，直接返回新实例；保留工厂风格便于后续注入。"""
    return _service


def getFeatureComputeService() -> FeatureComputeService:
    """compute service 依赖；测试可 monkeypatch 其 _adapterProvider。"""
    return _computeService


def getFeatureQueryService() -> FeatureQueryService:
    """query service 依赖（Phase 4.4）；测试可 monkeypatch。"""
    return _queryService


@router.get("", response_model=list[FeatureDefinitionRead], status_code=status.HTTP_200_OK)
async def listFeatures(
    _user: CurrentUser = Depends(getCurrentUser),
    db: AsyncSession = Depends(getDb),
    service: FeatureDefinitionService = Depends(getFeatureDefinitionService),
) -> list[FeatureDefinitionRead]:
    """列出所有特征定义（按 feature_name 升序；单条脏行跳过并记日志，不破坏整页）。"""
    rows = [
        view
        for view in (
            _safeReadRow(f) for f in await service.listFeatures(db)
        )
        if view is not None
    ]
    return rows


@router.post("", response_model=FeatureDefinitionRead, status_code=status.HTTP_201_CREATED)
async def createFeature(
    dto: FeatureDefinitionCreate,
    user: CurrentUser = Depends(getCurrentUser),
    db: AsyncSession = Depends(getDb),
    service: FeatureDefinitionService = Depends(getFeatureDefinitionService),
) -> FeatureDefinitionRead:
    """创建特征定义。重复 feature_name → 409；calculation_logic 非只读 → 400。"""
    return FeatureDefinitionRead.model_validate(await service.createFeature(db, dto, user))


@router.get("/{featureId}", response_model=FeatureDefinitionRead, status_code=status.HTTP_200_OK)
async def getFeature(
    featureId: int,
    _user: CurrentUser = Depends(getCurrentUser),
    db: AsyncSession = Depends(getDb),
    service: FeatureDefinitionService = Depends(getFeatureDefinitionService),
) -> FeatureDefinitionRead:
    """按 ID 查询特征定义。"""
    return FeatureDefinitionRead.model_validate(await service.getFeature(db, featureId))


@router.put("/{featureId}", response_model=FeatureDefinitionRead, status_code=status.HTTP_200_OK)
async def updateFeature(
    featureId: int,
    dto: FeatureDefinitionUpdate,
    user: CurrentUser = Depends(getCurrentUser),
    db: AsyncSession = Depends(getDb),
    service: FeatureDefinitionService = Depends(getFeatureDefinitionService),
) -> FeatureDefinitionRead:
    """更新特征定义。owner 不匹配 → 403。"""
    return FeatureDefinitionRead.model_validate(await service.updateFeature(db, featureId, dto, user))


@router.delete("/{featureId}", status_code=status.HTTP_204_NO_CONTENT)
async def deleteFeature(
    featureId: int,
    user: CurrentUser = Depends(getCurrentUser),
    db: AsyncSession = Depends(getDb),
    service: FeatureDefinitionService = Depends(getFeatureDefinitionService),
) -> None:
    """删除特征定义（级联删 feature_value）。owner 不匹配 → 403。"""
    await service.deleteFeature(db, featureId, user)


@router.post("/compute-batch", response_model=FeatureComputeBatchResult, status_code=status.HTTP_200_OK)
async def computeBatch(
    _user: CurrentUser = Depends(getCurrentUser),
    db: AsyncSession = Depends(getDb),
    service: FeatureComputeService = Depends(getFeatureComputeService),
) -> FeatureComputeBatchResult:
    """批量计算所有 is_enabled=true 且 status=ACTIVE 的特征。"""
    results = await service.computeAllEnabled(db)
    return FeatureComputeBatchResult(
        results=results,
        total_rows=sum(r.rows for r in results),
    )


@router.post("/{featureId}/compute", response_model=FeatureComputeResult, status_code=status.HTTP_200_OK)
async def computeFeature(
    featureId: int,
    _user: CurrentUser = Depends(getCurrentUser),
    db: AsyncSession = Depends(getDb),
    service: FeatureComputeService = Depends(getFeatureComputeService),
) -> FeatureComputeResult:
    """触发单个特征计算，幂等 upsert 结果。"""
    rows = await service.computeFeatureById(db, featureId)
    return FeatureComputeResult(feature_id=featureId, rows=rows)


@router.get("/{featureId}/values", response_model=list[FeatureValueRead], status_code=status.HTTP_200_OK)
async def listFeatureValues(
    featureId: int,
    _user: CurrentUser = Depends(getCurrentUser),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(getDb),
    service: FeatureDefinitionService = Depends(getFeatureDefinitionService),
) -> list[FeatureValueRead]:
    """列出某特征的特征值（分页，验证用）。"""
    values = await service.listValues(db, featureId, limit=limit, offset=offset)
    return [FeatureValueRead.model_validate(v) for v in values]


@router.get("/by-name/{feature_name}/values", response_model=FeatureQueryResponse, status_code=status.HTTP_200_OK)
async def queryFeatureValuesByName(
    feature_name: str,
    _user: CurrentUser = Depends(getCurrentUser),
    entity_keys: str | None = Query(default=None, description="逗号分隔实体键列表，上限 100"),
    valid_at: date | None = Query(default=None, description="特征有效期（缺省取最新窗口）"),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(getDb),
    service: FeatureQueryService = Depends(getFeatureQueryService),
) -> FeatureQueryResponse:
    """按 feature_name 在线查特征值（Phase 4.4，外部消费契约）。

    feature_name 须匹配 ^[A-Z][A-Z0-9_]{0,99}$（422）；不存在 -> 404。
    使用 /by-name/ 前缀段与 /{featureId}/values 路由显式区分（FastAPI
    路径参数不做类型互斥，前缀可避免歧义与误路由）。
    """
    keys = (
        [k.strip() for k in entity_keys.split(",") if k.strip()]
        if entity_keys
        else None
    )
    result = await service.queryValues(
        db, feature_name, entity_keys=keys, valid_at=valid_at,
        limit=limit, offset=offset,
    )
    feature = result["feature"]
    return FeatureQueryResponse(
        feature_name=feature.feature_name,
        entity_type=feature.entity_type,
        unit=feature.unit,
        valid_at=result["valid_at"],
        values=result["values"],
    )


# ---------------------------------------------------------------------------
# Phase 4.5: feature_definition_history 回放 API
# ---------------------------------------------------------------------------


@router.get(
    "/{featureId}/history",
    response_model=list[FeatureDefinitionHistoryRead],
    status_code=status.HTTP_200_OK,
    summary="FeatureDefinition 历史快照回放",
)
async def listFeatureHistory(
    featureId: int,
    _user: CurrentUser = Depends(getCurrentUser),
    db: AsyncSession = Depends(getDb),
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[FeatureDefinitionHistoryRead]:
    """按 Feature ID 查询其全部历史快照（按 changed_at 倒序）。"""
    await _service.getFeature(db, featureId)  # 校验特征存在
    rows = await _history_service.listFeatureHistory(db, feature_id=featureId, limit=limit, offset=offset)
    return [FeatureDefinitionHistoryRead.model_validate(r) for r in rows]
