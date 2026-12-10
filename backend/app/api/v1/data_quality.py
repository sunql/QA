"""数据质量规则 API 路由（Phase 1.1 + Phase 1.2 + Phase 1.3）。

Phase 1.1 基础 CRUD（router 挂在 /api/v1/data-quality/rules）：
  GET    /api/v1/data-quality/rules          列表（按 type/table/enabled 过滤）
  GET    /api/v1/data-quality/rules/{id}     详情
  POST   /api/v1/data-quality/rules          创建（201）
  PUT    /api/v1/data-quality/rules/{id}     更新
  DELETE /api/v1/data-quality/rules/{id}     软删除（204；is_enabled=false）

Phase 1.2 评估执行：
  POST   /api/v1/data-quality/rules/{id}/evaluate      单规则评估
  POST   /api/v1/data-quality/rules/evaluate-batch     批量评估（body: rule_ids）

Phase 1.3 评分（scores_router 挂在 /api/v1/data-quality/scores）：
  POST   /api/v1/data-quality/scores/compute           触发全量评估 + 聚合落库
  GET    /api/v1/data-quality/scores                   列表（含 latest / table / scoreType 过滤）
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Body, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb
from app.domain.enums import ScoreType
from app.domain.schemas import (
    ComputeScoresRequest,
    ComputeScoresResponse,
    DataQualityRuleCreate,
    DataQualityRuleRead,
    DataQualityRuleUpdate,
    DataQualityScoreRead,
    EvaluateBatchRequest,
    EvaluateBatchResponse,
    EvaluationResult,
    NextRuleCodeRead,
    RuleOptionsRead,
)
from app.services.data_quality_evaluator import DataQualityEvaluatorDispatcher
from app.services.data_quality_score_service import DataQualityScoreService
from app.services.data_quality_service import DataQualityRuleService, ruleToRead
from app.services.datasource_entry_guard import guardDatasourceEntry

router = APIRouter(dependencies=[Depends(getCurrentUser)])
scores_router = APIRouter(dependencies=[Depends(getCurrentUser)])


def getDataQualityRuleService() -> DataQualityRuleService:
    """service 无状态依赖，直接返回新实例；保留工厂风格便于后续注入。"""
    return DataQualityRuleService()


def getDataQualityEvaluatorDispatcher() -> DataQualityEvaluatorDispatcher:
    """dispatcher 无状态依赖。"""
    return DataQualityEvaluatorDispatcher()


def getDataQualityScoreService() -> DataQualityScoreService:
    """score service 无状态依赖。"""
    return DataQualityScoreService()


@router.get("", response_model=list[DataQualityRuleRead])
async def listDataQualityRules(
    ruleType: str | None = Query(default=None, alias="ruleType"),
    targetTable: str | None = Query(default=None, alias="targetTable"),
    targetTables: list[str] | None = Query(default=None, alias="targetTables"),
    enabledOnly: bool | None = Query(default=None, alias="enabledOnly"),
    ruleName: str | None = Query(default=None, alias="ruleName"),
    datasourceId: int | None = Query(default=None, alias="datasourceId"),
    severity: str | None = Query(default=None, alias="severity"),
    enabled: Literal["all", "enabled", "disabled"] | None = Query(
        default=None, alias="enabled"
    ),
    sourceClassId: int | None = Query(default=None, alias="sourceClassId"),
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DataQualityRuleService = Depends(getDataQualityRuleService),
) -> list[DataQualityRuleRead]:
    # L0 入口守卫：按数据源过滤规则列表 ⇒ 不可见源在此拒绝（403）。
    if datasourceId is not None:
        await guardDatasourceEntry(session, datasourceId, user)
    rules = await service.listRules(
        session,
        ruleType=ruleType,
        targetTable=targetTable,
        targetTables=targetTables,
        enabledOnly=enabledOnly,
        ruleName=ruleName,
        datasourceId=datasourceId,
        severity=severity,
        enabled=enabled,
        sourceClassId=sourceClassId,
    )
    return [ruleToRead(r) for r in rules]


# 注意：必须注册在 `/{ruleId}` 之前，否则会被路径参数吃掉返回 422。
@router.get("/options", response_model=RuleOptionsRead)
async def listRuleFilterOptions(
    session: AsyncSession = Depends(getDb),
    service: DataQualityRuleService = Depends(getDataQualityRuleService),
) -> RuleOptionsRead:
    """规则列表筛选下拉的可选值（feat-dq-rule-list-filters）。"""
    return await service.listOptions(session)


# 注意：必须注册在 `/{ruleId}` 之前。批量新建向导用：选类后异步拿建议编码（feat-rule-batch-create）。
@router.get("/next-code", response_model=NextRuleCodeRead)
async def nextRuleCode(
    className: str = Query(..., min_length=1, max_length=100, alias="className"),
    date: str | None = Query(default=None, max_length=8, alias="date"),
    session: AsyncSession = Depends(getDb),
    service: DataQualityRuleService = Depends(getDataQualityRuleService),
) -> NextRuleCodeRead:
    """返回规则编码建议：`MU-DQ-{CLASS}-{YYYYMMDD}-{5位流水}`。

    - 前端只用作预览（**不锁定**），createRule() 时按 UniqueConstraint 兜底并发冲突；
    - date 不传默认今天 UTC；
    - 类名清洗（保留 [A-Z0-9_]、截断 12）与前端 utils/ruleCodeGenerator 一致。
    """
    result = await service.nextRuleCode(
        session, class_name=className, date_yyyymmdd=date
    )
    return NextRuleCodeRead(code=result["code"], seq=result["seq"])


@router.get("/{ruleId}", response_model=DataQualityRuleRead)
async def getDataQualityRule(
    ruleId: int,
    session: AsyncSession = Depends(getDb),
    service: DataQualityRuleService = Depends(getDataQualityRuleService),
) -> DataQualityRuleRead:
    rule = await service.getRule(session, ruleId)
    return ruleToRead(rule)


@router.post("", response_model=DataQualityRuleRead, status_code=status.HTTP_201_CREATED)
async def createDataQualityRule(
    payload: DataQualityRuleCreate,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DataQualityRuleService = Depends(getDataQualityRuleService),
) -> DataQualityRuleRead:
    rule = await service.createRule(session, payload, user)
    return ruleToRead(rule)


@router.put("/{ruleId}", response_model=DataQualityRuleRead)
async def updateDataQualityRule(
    ruleId: int,
    payload: DataQualityRuleUpdate,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DataQualityRuleService = Depends(getDataQualityRuleService),
) -> DataQualityRuleRead:
    rule = await service.updateRule(session, ruleId, payload, user)
    return ruleToRead(rule)


@router.delete("/{ruleId}", status_code=status.HTTP_204_NO_CONTENT)
async def deleteDataQualityRule(
    ruleId: int,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DataQualityRuleService = Depends(getDataQualityRuleService),
) -> None:
    await service.disableRule(session, ruleId, user)


# ===== Phase 1.2 评估执行 =====


@router.post("/{ruleId}/evaluate", response_model=EvaluationResult)
async def evaluateDataQualityRule(
    ruleId: int,
    session: AsyncSession = Depends(getDb),
    dispatcher: DataQualityEvaluatorDispatcher = Depends(
        getDataQualityEvaluatorDispatcher
    ),
) -> EvaluationResult:
    return await dispatcher.evaluate(session, ruleId)


@router.post("/evaluate-batch", response_model=EvaluateBatchResponse)
async def evaluateBatchDataQualityRules(
    payload: EvaluateBatchRequest,
    session: AsyncSession = Depends(getDb),
    dispatcher: DataQualityEvaluatorDispatcher = Depends(
        getDataQualityEvaluatorDispatcher
    ),
) -> EvaluateBatchResponse:
    return await dispatcher.evaluateBatch(session, payload.rule_ids)


# ===== Phase 1.3 评分（独立 router 挂在 /api/v1/data-quality/scores）=====


@scores_router.post("/compute", response_model=ComputeScoresResponse)
async def computeDataQualityScores(
    payload: ComputeScoresRequest = Body(default=ComputeScoresRequest()),
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DataQualityScoreService = Depends(getDataQualityScoreService),
) -> ComputeScoresResponse:
    """触发评分计算。可选 scope 过滤（datasourceId / targetTable / ruleType）。

    Body 缺省 = 全量计算（旧行为，向向后兼容）。
    三条件 AND 组合；scope 命中 0 条规则时返回空响应、不写库、不写 GLOBAL。
    """
    # L0 入口守卫：按数据源评分 ⇒ 不可见源在此拒绝（403）。
    if payload.datasource_id is not None:
        await guardDatasourceEntry(session, payload.datasource_id, user)
    return await service.computeScores(
        session,
        actor=user.userId,
        actor_departments=user.departments,
        datasource_id=payload.datasource_id,
        target_tables=payload.target_tables,
        rule_types=payload.rule_types,
    )


@scores_router.get("", response_model=list[DataQualityScoreRead])
async def listDataQualityScores(
    table: str | None = Query(default=None, alias="table"),
    scoreType: ScoreType | None = Query(default=None, alias="scoreType"),
    latest: bool = Query(default=False, alias="latest"),
    limit: int = Query(default=100, ge=1, le=1000, alias="limit"),
    session: AsyncSession = Depends(getDb),
    service: DataQualityScoreService = Depends(getDataQualityScoreService),
) -> list[DataQualityScoreRead]:
    rows = await service.listScores(
        session,
        target_table=table,
        score_type=scoreType,
        latest=latest,
        limit=limit,
    )
    return [
        DataQualityScoreRead.model_validate(r, from_attributes=True) for r in rows
    ]