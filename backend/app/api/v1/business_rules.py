"""V1.5 B 线 · RULE-01 · 业务规则与决策表的 REST 端点。

路由前缀 ``/api/v1/business-rules``（挂载见 ``main.py`` / ``_testapp.py``）。

权限口径
--------
- **读**（列 / 看 / 求值 / 试算 / 比版本）：登录即可；
- **写**（建草稿 / 编辑 / 审批 / 发布 / 下线 / 回退）+ **审阅追踪**
  （候选转审阅 / 审阅读面 / 获准规则清单）：**admin**
  ⇒ 与既有特征规则、本体治理写面同一档；审阅视图含候选溯源 ⇒ 与 ONT-08
  候选读面同档限 admin（未确认候选不得当结论）。

⚠️ **不代签**：审批与发布只提供机制与判据；「谁审批、谁发布」由角色与业务决定。

⚠️ **只判定不执行**：本组端点不发起任何外部动作（不催交、不发送、不写回业务系统）。
"""

# ruff: noqa: B008 -- 全仓 API 层统一使用 FastAPI 的 Depends 默认参数写法。

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb, requireAdmin
from app.schemas.business_rules import (
    EvaluateRead,
    EvaluateRequest,
    PublishRequest,
    RuleCandidateReviewRead,
    RuleReviewRead,
    RuleSetCreateRequest,
    RuleSetRead,
    RuleSetUpdateRequest,
    TrialRead,
    TrialRequest,
    VersionDiffRead,
)
from app.services.business_rule.rule_catalog_service import business_rule_service
from app.services.business_rule.rule_review import rule_candidate_review_service

router = APIRouter(prefix="/api/v1/business-rules", tags=["business-rules"])


def _noStore(response: Response) -> None:
    """规则内容与试算结果不进浏览器 / 代理缓存。"""
    response.headers["Cache-Control"] = "no-store"


def _toRead(row) -> RuleSetRead:
    return RuleSetRead(
        code=row.code,
        version=int(row.version),
        name=row.name,
        domain=row.domain,
        status=row.status,
        digest=row.digest,
        effective_from=row.effective_from,
        effective_to=row.effective_to,
        created_by=row.created_by,
        approved_by=row.approved_by,
        published_by=row.published_by,
        created_time=row.created_time,
        updated_time=row.updated_time,
        definition=dict(row.definition),
    )


@router.get("", response_model=list[RuleSetRead])
async def listBusinessRuleSets(
    response: Response,
    code: str | None = Query(default=None, description="按编码过滤"),
    session: AsyncSession = Depends(getDb),
    _user: CurrentUser = Depends(getCurrentUser),
) -> list[RuleSetRead]:
    """列规则集的全部版本。"""
    _noStore(response)
    rows = await business_rule_service.listRuleSets(session, code=code)
    return [_toRead(row) for row in rows]


@router.get("/approved", response_model=list[RuleReviewRead])
async def listApprovedBusinessRuleSets(
    response: Response,
    session: AsyncSession = Depends(getDb),
    _user: CurrentUser = Depends(requireAdmin),
) -> list[RuleReviewRead]:
    """获准规则清单：**只含已发布（PUBLISHED）版本** + 溯源 + 命中原因。"""
    _noStore(response)
    items = await rule_candidate_review_service.listApproved(session)
    return [RuleReviewRead.model_validate(item) for item in items]


@router.post(
    "/from-candidate/{candidateId}",
    response_model=RuleCandidateReviewRead,
    status_code=201,
)
async def createBusinessRuleFromCandidate(
    response: Response,
    candidateId: int,
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
) -> RuleCandidateReviewRead:
    """规则候选转人工审阅：**只生成 DRAFT 规则版本**（不审批 / 不发布）。"""
    _noStore(response)
    outcome = await rule_candidate_review_service.submitCandidate(
        session, candidateId=candidateId, actor=user.userId
    )
    return RuleCandidateReviewRead.model_validate(outcome)


@router.get("/{code}", response_model=list[RuleSetRead])
async def getBusinessRuleSet(
    response: Response,
    code: str,
    session: AsyncSession = Depends(getDb),
    _user: CurrentUser = Depends(getCurrentUser),
) -> list[RuleSetRead]:
    """看某个规则集的全部版本。"""
    _noStore(response)
    rows = await business_rule_service.listRuleSets(session, code=code)
    return [_toRead(row) for row in rows]


@router.post("", response_model=RuleSetRead, status_code=201)
async def createBusinessRuleSet(
    response: Response,
    payload: RuleSetCreateRequest,
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
) -> RuleSetRead:
    """建草稿（**不写生效版**）。"""
    _noStore(response)
    row = await business_rule_service.createDraft(
        session, definition=payload.definition, actor=user.userId
    )
    return _toRead(row)


@router.put("/{code}", response_model=RuleSetRead)
async def updateBusinessRuleSet(
    response: Response,
    code: str,
    payload: RuleSetUpdateRequest,
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
) -> RuleSetRead:
    """编辑草稿（仅未审批草稿可编辑）。"""
    _noStore(response)
    row = await business_rule_service.updateDraft(
        session, code=code, definition=payload.definition, actor=user.userId
    )
    return _toRead(row)


@router.post("/{code}/approve", response_model=RuleSetRead)
async def approveBusinessRuleSet(
    response: Response,
    code: str,
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
) -> RuleSetRead:
    """审批（四眼：审批人 ≠ 创建人）。"""
    _noStore(response)
    row = await business_rule_service.approve(session, code=code, actor=user.userId)
    return _toRead(row)


@router.post("/{code}/publish", response_model=RuleSetRead)
async def publishBusinessRuleSet(
    response: Response,
    code: str,
    payload: PublishRequest,
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
) -> RuleSetRead:
    """发布（冲突 / 区间重叠闸门通过后才生效）。"""
    _noStore(response)
    row = await business_rule_service.publish(
        session,
        code=code,
        actor=user.userId,
        effectiveFrom=payload.effective_from,
        effectiveTo=payload.effective_to,
    )
    return _toRead(row)


@router.post("/{code}/retire", response_model=RuleSetRead)
async def retireBusinessRuleSet(
    response: Response,
    code: str,
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
) -> RuleSetRead:
    """下线当前已发布版本（归档）。"""
    _noStore(response)
    row = await business_rule_service.retire(session, code=code, actor=user.userId)
    return _toRead(row)


@router.post("/{code}/rollback", response_model=RuleSetRead)
async def rollbackBusinessRuleSet(
    response: Response,
    code: str,
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
) -> RuleSetRead:
    """撤销新版本激活、恢复前版（原结论复原）。"""
    _noStore(response)
    row = await business_rule_service.rollback(session, code=code, actor=user.userId)
    return _toRead(row)


@router.post("/{code}/evaluate", response_model=list[EvaluateRead])
async def evaluateBusinessRuleSet(
    response: Response,
    code: str,
    payload: EvaluateRequest,
    session: AsyncSession = Depends(getDb),
    _user: CurrentUser = Depends(getCurrentUser),
) -> list[EvaluateRead]:
    """对一批事实求值（只判定，不执行）。"""
    _noStore(response)
    evaluations = await business_rule_service.evaluateFacts(
        session,
        code=code,
        version=payload.version,
        facts=[item.fields for item in payload.facts],
    )
    return [
        EvaluateRead(
            fact_id=item.fact_id,
            conclusion=evaluation.conclusion,
            rule_code=evaluation.ruleCode,
            rule_version=evaluation.ruleVersion,
            explanation=evaluation.explanation,
            hit=evaluation.hit.toDict() if evaluation.hit else None,
            matched_row_ids=list(evaluation.matchedRowIds),
        )
        for item, evaluation in zip(payload.facts, evaluations, strict=True)
    ]


@router.post("/{code}/trial", response_model=TrialRead)
async def trialBusinessRuleSet(
    response: Response,
    code: str,
    payload: TrialRequest,
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
) -> TrialRead:
    """试算 / 历史回放（**无业务副作用**：只读规则集 + 写试算留痕）。"""
    _noStore(response)
    result = await business_rule_service.trial(
        session,
        code=code,
        version=payload.version,
        snapshot=payload.snapshot,
        actor=user.userId,
        compareVersion=payload.compare_version,
    )
    return TrialRead.model_validate(result)


@router.get("/{code}/diff", response_model=VersionDiffRead)
async def diffBusinessRuleSet(
    response: Response,
    code: str,
    from_version: int = Query(..., description="基准版本"),
    to_version: int = Query(..., description="对比版本"),
    session: AsyncSession = Depends(getDb),
    _user: CurrentUser = Depends(getCurrentUser),
) -> VersionDiffRead:
    """两个版本的结构差异。"""
    _noStore(response)
    result = await business_rule_service.versionDiff(
        session, code=code, fromVersion=from_version, toVersion=to_version
    )
    return VersionDiffRead.model_validate(result)


@router.get("/{code}/review", response_model=RuleReviewRead)
async def reviewBusinessRuleSet(
    response: Response,
    code: str,
    version: int | None = Query(
        default=None, description="版本（省略 ⇒ 该规则集最新版本）"
    ),
    session: AsyncSession = Depends(getDb),
    _user: CurrentUser = Depends(requireAdmin),
) -> RuleReviewRead:
    """审阅追踪：规则版本 + 候选溯源 + 审批发布结果 + 行级命中原因。"""
    _noStore(response)
    item = await rule_candidate_review_service.getReview(
        session, code=code, version=version
    )
    return RuleReviewRead.model_validate(item)
