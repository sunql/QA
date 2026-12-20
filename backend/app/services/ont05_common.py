"""ONT-05 服务公共件：新鲜读、身份/组织解析、能力上下文、时间线与审计。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, TypeVar
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.exceptions import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from app.domain.models import Organization, User
from app.domain.ont05_models import (
    Ont05Capability,
    Ont05Intent,
    Ont05ObjectBinding,
    Ont05Run,
    Ont05RunEvent,
    Ont05SandboxAudit,
    Ont05SandboxObject,
)
from app.models.rbac import Role, UserOrganization, UserRole
from app.services import ont05_clock
from app.services.ont05_policy import (
    REASON_ACTION_DISABLED,
    REASON_ACTION_NOT_REGISTERED,
    REASON_AMBIGUOUS_TARGET,
    REASON_BINDING_DISABLED,
    REASON_CAPABILITY_DISABLED,
    REASON_ROLE_REVOKED,
    REASON_TARGET_NOT_FOUND,
    SEMANTIC_REASON_NO_RELEASE,
    SEMANTIC_SOURCE_PLACEHOLDER,
    SEMANTIC_VERSION,
    WHITELISTED_HANDLERS,
    assertNoForbiddenTokens,
    buildIntentSummary,
    buildVersions,
    canonicalParams,
    digestSummary,
    evaluateRule,
    readAvailableQty,
)
from app.services.ont05_semantic import (
    Ont05SemanticVersion,
    resolveOnt05SemanticVersion,
)

T = TypeVar("T")

#: 无任何已激活语义发布时的**显式占位**语义版本（不是发布版本号）。
PLACEHOLDER_SEMANTIC_VERSION = Ont05SemanticVersion(
    version=SEMANTIC_VERSION,
    source=SEMANTIC_SOURCE_PLACEHOLDER,
    reason=SEMANTIC_REASON_NO_RELEASE,
)


def newId() -> str:
    return str(uuid4())


@dataclass(frozen=True)
class ActorContext:
    username: str
    dbUserId: int
    organization: str
    roles: tuple[str, ...]


@dataclass(frozen=True)
class CapabilityContext:
    actionBinding: Ont05ObjectBinding
    actionCapability: Ont05Capability
    ruleBinding: Ont05ObjectBinding | None
    ruleCapability: Ont05Capability | None
    functionBinding: Ont05ObjectBinding | None
    functionCapability: Ont05Capability | None
    #: 语义版本（接线点 W2：复用 ONT-03 发布版本；沙箱内无发布时为显式占位）。
    semantic: Ont05SemanticVersion = PLACEHOLDER_SEMANTIC_VERSION

    def versions(self) -> dict[str, Any]:
        return buildVersions(
            ruleVersion=self.ruleCapability.version if self.ruleCapability else 0,
            ruleBindingVersion=self.ruleBinding.revision if self.ruleBinding else 0,
            functionVersion=(
                self.functionCapability.version if self.functionCapability else 0
            ),
            functionBindingVersion=(
                self.functionBinding.revision if self.functionBinding else 0
            ),
            actionVersion=self.actionCapability.version,
            actionBindingVersion=self.actionBinding.revision,
            semanticVersion=self.semantic.version,
            semanticReleaseId=self.semantic.releaseId,
            semanticManifestHash=self.semantic.manifestHash,
            semanticBaseReleaseId=self.semantic.baseReleaseId,
            semanticVersionSource=self.semantic.source,
            semanticVersionReason=self.semantic.reason,
        )

    def unavailableReason(self, actionOnly: bool = False) -> str | None:
        if not self.actionBinding.enabled:
            return REASON_BINDING_DISABLED
        if self.actionCapability.status != "ENABLED":
            return REASON_ACTION_DISABLED
        if actionOnly:
            return None
        for binding, capability in (
            (self.ruleBinding, self.ruleCapability),
            (self.functionBinding, self.functionCapability),
        ):
            if binding is None or capability is None:
                return REASON_CAPABILITY_DISABLED
            if not binding.enabled or capability.status != "ENABLED":
                return REASON_CAPABILITY_DISABLED
        return None


def freshSelect(session: AsyncSession, model: Any, *, forUpdate: bool = False):
    stmt = select(model).execution_options(populate_existing=True)
    if forUpdate:
        stmt = stmt.with_for_update()
    return stmt


async def loadFreshOne(
    session: AsyncSession,
    model: Any,
    *criteria: Any,
    forUpdate: bool = False,
) -> Any | None:
    stmt = freshSelect(session, model, forUpdate=forUpdate).where(*criteria)
    return (await session.execute(stmt)).scalar_one_or_none()


async def loadActorFresh(
    session: AsyncSession,
    currentUser: CurrentUser,
    *,
    forUpdate: bool = False,
) -> ActorContext:
    """服务端解析身份 / 角色 / 组织（拒绝 stub 伪造与非 DB 身份）。"""
    if currentUser.dbUserId is None:
        raise PermissionDeniedError(
            "缺少服务端可核验的用户身份",
            details={"code": "IDENTITY_UNVERIFIED"},
        )
    user = await loadFreshOne(
        session, User, User.id == currentUser.dbUserId, forUpdate=forUpdate
    )
    if user is None or not user.enabled:
        raise PermissionDeniedError(
            "用户不存在或已停用",
            details={"code": "USER_DISABLED"},
        )
    roles = tuple(
        (
            await session.execute(
                select(Role.code)
                .join(UserRole, UserRole.role_id == Role.id)
                .where(UserRole.user_id == user.id)
                .order_by(Role.id)
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .all()
    )
    orgs = tuple(
        (
            await session.execute(
                select(Organization.code)
                .join(
                    UserOrganization,
                    UserOrganization.organization_id == Organization.id,
                )
                .where(UserOrganization.user_id == user.id)
                .order_by(Organization.id)
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .all()
    )
    if len(orgs) != 1:
        raise ValidationError(
            "无法确定唯一组织归属（歧义拒绝，不返回其它组织数据）",
            details={"code": REASON_AMBIGUOUS_TARGET},
        )
    return ActorContext(
        username=user.username,
        dbUserId=int(user.id),
        organization=str(orgs[0]),
        roles=roles,
    )


def requireRole(actor: ActorContext, allowedRoles: list[str], *, reason: str) -> None:
    if "admin" in actor.roles:
        return
    if not set(actor.roles) & set(allowedRoles):
        raise PermissionDeniedError(
            "当前用户角色无权执行该动作",
            details={"code": reason},
        )


def requireApprover(actor: ActorContext) -> None:
    if "admin" in actor.roles or "ONT05_APPROVER" in actor.roles:
        return
    raise PermissionDeniedError(
        "只有独立授权员可以审批或撤销",
        details={"code": "APPROVER_ROLE_REQUIRED"},
    )


async def loadInstance(
    session: AsyncSession,
    *,
    organization: str,
    objectCode: str,
    itemCode: str,
    forUpdate: bool = False,
) -> Ont05SandboxObject:
    row = await loadFreshOne(
        session,
        Ont05SandboxObject,
        Ont05SandboxObject.organization_code == organization,
        Ont05SandboxObject.object_code == objectCode,
        Ont05SandboxObject.item_code == itemCode,
        forUpdate=forUpdate,
    )
    if row is None:
        raise NotFoundError(
            "目标对象实例不存在", details={"code": REASON_TARGET_NOT_FOUND}
        )
    return row


async def _loadBindingWithCapability(
    session: AsyncSession,
    binding: Ont05ObjectBinding,
) -> tuple[Ont05ObjectBinding, Ont05Capability | None]:
    capability = await loadFreshOne(
        session, Ont05Capability, Ont05Capability.id == binding.capability_id
    )
    return binding, capability


async def resolveCapabilityContext(
    session: AsyncSession,
    *,
    objectCode: str,
    actionId: str,
) -> CapabilityContext:
    """读取对象的动作 / 规则 / 函数绑定（每次直读 DB，含禁用状态）。"""
    bindings = list(
        (
            await session.execute(
                select(Ont05ObjectBinding)
                .where(
                    Ont05ObjectBinding.object_code == objectCode,
                    Ont05ObjectBinding.kind.in_(("RULE", "FUNCTION", "ACTION")),
                )
                .order_by(Ont05ObjectBinding.kind, Ont05ObjectBinding.capability_name)
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .all()
    )
    actionBinding = next(
        (
            b
            for b in bindings
            if b.kind == "ACTION"
            and b.capability_name.strip().upper() == actionId
        ),
        None,
    )
    if actionBinding is None:
        raise ValidationError(
            "动作未注册到该对象",
            details={"code": REASON_ACTION_NOT_REGISTERED},
        )
    actionBinding, actionCap = await _loadBindingWithCapability(
        session, actionBinding
    )
    if actionCap is None:
        raise ConflictError(
            "动作能力不存在", details={"code": REASON_ACTION_DISABLED}
        )
    ruleBinding, ruleCap = await _pickSingle(
        session, bindings, kind="RULE", objectCode=objectCode
    )
    functionBinding, functionCap = await _pickSingle(
        session, bindings, kind="FUNCTION", objectCode=objectCode
    )
    _assertHandlerRef("ACTION", actionCap)
    if ruleCap is not None:
        _assertHandlerRef("RULE", ruleCap)
    if functionCap is not None:
        _assertHandlerRef("FUNCTION", functionCap)
    semantic = await resolveOnt05SemanticVersion(
        session, objectCode=objectCode
    )
    return CapabilityContext(
        actionBinding=actionBinding,
        actionCapability=actionCap,
        ruleBinding=ruleBinding,
        ruleCapability=ruleCap,
        functionBinding=functionBinding,
        functionCapability=functionCap,
        semantic=semantic,
    )


async def _pickSingle(
    session: AsyncSession,
    bindings: list[Ont05ObjectBinding],
    *,
    kind: str,
    objectCode: str,
) -> tuple[Ont05ObjectBinding | None, Ont05Capability | None]:
    candidates = [b for b in bindings if b.kind == kind]
    if not candidates:
        return None, None
    binding = candidates[0]
    binding, capability = await _loadBindingWithCapability(session, binding)
    return binding, capability


def _assertHandlerRef(kind: str, capability: Ont05Capability) -> None:
    allowed = WHITELISTED_HANDLERS.get(kind, frozenset())
    if capability.handler_ref not in allowed:
        raise ConflictError(
            "能力 handler 不在白名单",
            details={"code": REASON_CAPABILITY_DISABLED},
        )


async def assertActorStillAllowed(
    session: AsyncSession,
    *,
    dbUserId: int,
    expectedUsername: str,
    expectedOrganization: str,
    allowedRoles: list[str],
) -> ActorContext:
    """最终执行点重查身份/角色/组织（撤权必须立刻生效）。"""
    user = await loadFreshOne(session, User, User.id == dbUserId, forUpdate=True)
    if user is None or not user.enabled:
        raise PermissionDeniedError(
            "用户不存在或已停用", details={"code": "USER_DISABLED"}
        )
    roles = tuple(
        (
            await session.execute(
                select(Role.code)
                .join(UserRole, UserRole.role_id == Role.id)
                .where(UserRole.user_id == user.id)
                .order_by(Role.id)
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .all()
    )
    orgs = tuple(
        (
            await session.execute(
                select(Organization.code)
                .join(
                    UserOrganization,
                    UserOrganization.organization_id == Organization.id,
                )
                .where(UserOrganization.user_id == user.id)
                .order_by(Organization.id)
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .all()
    )
    if len(orgs) != 1 or str(orgs[0]) != expectedOrganization:
        raise PermissionDeniedError(
            "组织归属已变化", details={"code": REASON_AMBIGUOUS_TARGET}
        )
    if user.username != expectedUsername:
        raise PermissionDeniedError(
            "身份不一致", details={"code": "IDENTITY_UNVERIFIED"}
        )
    if "admin" not in roles and not (set(roles) & set(allowedRoles)):
        raise PermissionDeniedError(
            "角色权限已撤销", details={"code": REASON_ROLE_REVOKED}
        )
    return ActorContext(
        username=user.username,
        dbUserId=int(user.id),
        organization=str(orgs[0]),
        roles=roles,
    )


async def appendRunEvent(
    session: AsyncSession,
    *,
    runId: str,
    stage: str,
    outcome: str,
    reasonCode: str | None,
    versions: dict[str, Any],
    redactedRefs: dict[str, Any],
    now: datetime | None = None,
) -> Ont05RunEvent:
    currentMax = (
        await session.execute(
            select(func.coalesce(func.max(Ont05RunEvent.seq), 0)).where(
                Ont05RunEvent.run_id == runId
            )
        )
    ).scalar_one()
    event = Ont05RunEvent(
        run_id=runId,
        seq=int(currentMax) + 1,
        stage=stage,
        outcome=outcome,
        reason_code=reasonCode,
        versions=versions or {},
        redacted_refs=redactedRefs or {},
        created_time=now or ont05_clock.now(),
    )
    session.add(event)
    return event


async def writeAudit(
    session: AsyncSession,
    *,
    organization: str,
    actor: str,
    action: str,
    resourceType: str,
    resourceId: str,
    decision: str,
    reasonCode: str | None = None,
    detail: dict[str, Any] | None = None,
) -> None:
    assertNoForbiddenTokens(actor)
    session.add(
        Ont05SandboxAudit(
            organization_code=organization,
            actor=actor,
            action=action,
            resource_type=resourceType,
            resource_id=resourceId,
            decision=decision,
            reason_code=reasonCode,
            detail=detail or {},
            created_time=ont05_clock.now(),
        )
    )


def normalizeQty(value: Any) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.0001"))


async def loadIntent(
    session: AsyncSession,
    intentId: str,
    *,
    forUpdate: bool = False,
) -> Ont05Intent:
    intent = await loadFreshOne(
        session, Ont05Intent, Ont05Intent.intent_id == intentId, forUpdate=forUpdate
    )
    if intent is None:
        raise NotFoundError(
            "意图不存在", details={"code": "INTENT_NOT_FOUND"}
        )
    return intent


async def loadRun(session: AsyncSession, runId: str) -> Ont05Run:
    run = await loadFreshOne(session, Ont05Run, Ont05Run.run_id == runId)
    if run is None:
        raise NotFoundError("运行不存在", details={"code": "RUN_NOT_FOUND"})
    return run


_NAME_RE = __import__("re").compile(r"^[A-Z][A-Z0-9_]{1,63}$")
_OBJ_RE = __import__("re").compile(r"^[A-Z][A-Z0-9_]{0,19}$")


def normalizeCodes(
    *, objectCode: str, itemCode: str, actionId: str
) -> tuple[str, str, str]:
    """规范化请求标识（服务端统一大写；拒绝脚本 / URL token）。"""
    obj = (objectCode or "").strip().upper()
    item = (itemCode or "").strip().upper()
    action = (actionId or "").strip().upper()
    assertNoForbiddenTokens(obj)
    assertNoForbiddenTokens(item)
    assertNoForbiddenTokens(action)
    if not _OBJ_RE.match(obj):
        raise ValidationError(
            "对象 code 不合法", details={"code": "INVALID_TARGET"}
        )
    if not item or len(item) > 64:
        raise ValidationError(
            "明细标识不合法", details={"code": "INVALID_TARGET"}
        )
    if not _NAME_RE.match(action):
        raise ValidationError(
            "动作标识不合法", details={"code": REASON_ACTION_NOT_REGISTERED}
        )
    return obj, item, action


@dataclass(frozen=True)
class CurrentState:
    instance: Ont05SandboxObject
    ctx: CapabilityContext
    params: dict[str, Any]
    authoritative: Decimal
    ruleConclusion: str
    ruleReason: str | None
    versions: dict[str, Any]
    summary: dict[str, Any]
    digest: str


async def computeCurrentState(
    session: AsyncSession,
    *,
    organization: str,
    operator: str,
    objectCode: str,
    itemCode: str,
    actionId: str,
    params: dict[str, Any],
    forUpdate: bool = False,
) -> CurrentState:
    """以当前 DB 权威状态重算摘要（试算 / 授权 / 执行共用同一规范化逻辑）。"""
    instance = await loadInstance(
        session,
        organization=organization,
        objectCode=objectCode,
        itemCode=itemCode,
        forUpdate=forUpdate,
    )
    ctx = await resolveCapabilityContext(
        session, objectCode=objectCode, actionId=actionId
    )
    canonical = canonicalParams(
        params, ctx.actionCapability.params_schema or {}
    )
    authoritative = readAvailableQty(instance.quantity)
    conclusion, reason = evaluateRule(instance.quantity, instance.status)
    versions = ctx.versions()
    summary = buildIntentSummary(
        organization=organization,
        operator=operator,
        objectCode=objectCode,
        itemCode=itemCode,
        objectRevision=int(instance.revision),
        targetQty=authoritative,
        params=canonical,
        versions=versions,
        ruleConclusion=conclusion,
    )
    return CurrentState(
        instance=instance,
        ctx=ctx,
        params=canonical,
        authoritative=authoritative,
        ruleConclusion=conclusion,
        ruleReason=reason,
        versions=versions,
        summary=summary,
        digest=digestSummary(summary),
    )
