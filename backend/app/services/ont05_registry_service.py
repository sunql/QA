"""ONT-05 对象能力配置服务（注册能力 / 绑定 / 禁用 / 可用列表）。"""

from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import ConflictError, NotFoundError, ValidationError
from app.domain.models import BusinessObject
from app.domain.ont05_models import (
    Ont05Capability,
    Ont05ObjectBinding,
    Ont05SandboxObject,
)
from app.schemas.ontology_actions import (
    BindingRead,
    BindingUpsertRequest,
    CapabilitiesView,
    CapabilityCreateRequest,
    CapabilityDisableRequest,
    CapabilityRead,
)
from app.services import ont05_clock
from app.services.ont05_common import (
    CapabilityContext,
    freshSelect,
    loadFreshOne,
    resolveCapabilityContext,
    writeAudit,
)
from app.services.ont05_policy import (
    ALLOWED_KINDS,
    assertNoForbiddenTokens,
    assertSandboxEnabled,
    validateCapabilityName,
    validateDescription,
    validateHandlerRef,
    validateParamsSchema,
    validateRoles,
)

_OBJECT_CODE_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]{0,19}$")


def _capabilityRead(cap: Ont05Capability) -> CapabilityRead:
    return CapabilityRead(
        id=int(cap.id),
        kind=cap.kind,
        name=cap.name,
        version=int(cap.version),
        handlerRef=cap.handler_ref,
        description=cap.description,
        paramsSchema=cap.params_schema or {},
        status=cap.status,
        disabledReason=cap.disabled_reason,
        available=cap.status == "ENABLED",
        createdBy=cap.created_by,
        createdTime=cap.created_time,
        updatedTime=cap.updated_time,
    )


def _bindingRead(
    binding: Ont05ObjectBinding, capability: Ont05Capability
) -> BindingRead:
    available = (
        binding.enabled
        and capability.status == "ENABLED"
    )
    return BindingRead(
        id=int(binding.id),
        objectCode=binding.object_code,
        kind=binding.kind,
        capabilityName=binding.capability_name,
        capabilityId=int(binding.capability_id),
        capabilityVersion=int(capability.version),
        capabilityStatus=capability.status,
        disabledReason=capability.disabled_reason,
        allowedRoles=list(binding.allowed_roles or []),
        enabled=bool(binding.enabled),
        effectiveAvailable=available,
        revision=int(binding.revision),
        updatedBy=binding.updated_by,
        updatedTime=binding.updated_time,
    )


def _normalizeObjectCode(objectCode: str) -> str:
    code = (objectCode or "").strip().upper()
    assertNoForbiddenTokens(code)
    if not _OBJECT_CODE_PATTERN.match(code):
        raise ValidationError(
            "对象 code 不合法", details={"code": "INVALID_OBJECT_CODE"}
        )
    return code


async def _assertObjectKnown(session: AsyncSession, objectCode: str) -> None:
    sandboxRow = (
        await session.execute(
            select(Ont05SandboxObject.id)
            .where(Ont05SandboxObject.object_code == objectCode)
            .limit(1)
        )
    ).scalar_one_or_none()
    if sandboxRow is not None:
        return
    boRow = (
        await session.execute(
            select(BusinessObject.code).where(BusinessObject.code == objectCode)
        )
    ).scalar_one_or_none()
    if boRow is None:
        raise NotFoundError(
            "对象不存在", details={"code": "OBJECT_NOT_FOUND"}
        )


async def _loadBindingsWithCapabilities(
    session: AsyncSession,
    objectCode: str | None,
) -> list[tuple[Ont05ObjectBinding, Ont05Capability]]:
    stmt = (
        select(Ont05ObjectBinding, Ont05Capability)
        .join(
            Ont05Capability,
            Ont05Capability.id == Ont05ObjectBinding.capability_id,
        )
        .order_by(
            Ont05ObjectBinding.object_code,
            Ont05ObjectBinding.kind,
            Ont05ObjectBinding.capability_name,
        )
        .execution_options(populate_existing=True)
    )
    if objectCode:
        stmt = stmt.where(Ont05ObjectBinding.object_code == objectCode)
    rows = (await session.execute(stmt)).all()
    return [(binding, cap) for binding, cap in rows]


class Ont05RegistryService:
    """能力注册与对象绑定写面（路由层 admin-only）。"""

    async def listView(
        self, session: AsyncSession, *, objectCode: str | None = None
    ) -> CapabilitiesView:
        assertSandboxEnabled()
        normalizedObject = (
            _normalizeObjectCode(objectCode) if objectCode else None
        )
        capabilities = list(
            (
                await session.execute(
                    freshSelect(session, Ont05Capability).order_by(
                        Ont05Capability.kind,
                        Ont05Capability.name,
                        Ont05Capability.version,
                    )
                )
            )
            .scalars()
            .all()
        )
        bindings = await _loadBindingsWithCapabilities(
            session, normalizedObject
        )
        return CapabilitiesView(
            capabilities=[_capabilityRead(row) for row in capabilities],
            bindings=[
                _bindingRead(binding, cap) for binding, cap in bindings
            ],
        )

    async def registerCapability(
        self,
        session: AsyncSession,
        payload: CapabilityCreateRequest,
        *,
        actor: str,
    ) -> CapabilityRead:
        assertSandboxEnabled()
        kind = (payload.kind or "").strip().upper()
        if kind not in ALLOWED_KINDS:
            raise ValidationError(
                "能力类别不受支持", details={"code": "INVALID_KIND"}
            )
        name = validateCapabilityName(payload.name, kind)
        handlerRef = validateHandlerRef(kind, payload.handler_ref)
        description = validateDescription(payload.description)
        paramsSchema = validateParamsSchema(kind, payload.params_schema)
        existing = (
            await session.execute(
                select(Ont05Capability.id).where(
                    Ont05Capability.kind == kind,
                    Ont05Capability.name == name,
                    Ont05Capability.version == payload.version,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise ConflictError(
                "能力版本已存在", details={"code": "CAPABILITY_EXISTS"}
            )
        now = ont05_clock.now()
        row = Ont05Capability(
            kind=kind,
            name=name,
            version=payload.version,
            handler_ref=handlerRef,
            description=description,
            params_schema=paramsSchema,
            status="ENABLED",
            created_by=actor,
            created_time=now,
        )
        session.add(row)
        await session.flush()
        await writeAudit(
            session,
            organization="-",
            actor=actor,
            action="CAPABILITY_REGISTERED",
            resourceType="CAPABILITY",
            resourceId=f"{kind}:{name}:v{payload.version}",
            decision="ALLOW",
            detail={"kind": kind, "name": name, "version": payload.version},
        )
        await session.commit()
        return _capabilityRead(row)

    async def upsertBinding(
        self,
        session: AsyncSession,
        payload: BindingUpsertRequest,
        *,
        actor: str,
    ) -> BindingRead:
        assertSandboxEnabled()
        objectCode = _normalizeObjectCode(payload.object_code)
        kind = (payload.kind or "").strip().upper()
        if kind not in ALLOWED_KINDS:
            raise ValidationError(
                "能力类别不受支持", details={"code": "INVALID_KIND"}
            )
        capabilityName = validateCapabilityName(payload.capability_name, kind)
        roles = validateRoles(payload.allowed_roles)
        await _assertObjectKnown(session, objectCode)
        capability = await self._resolveCapabilityForBinding(
            session, kind=kind, name=capabilityName, version=payload.capability_version
        )
        if capability.status != "ENABLED":
            raise ConflictError(
                "已失效能力不可绑定", details={"code": "CAPABILITY_DISABLED"}
            )
        binding = (
            await session.execute(
                freshSelect(session, Ont05ObjectBinding, forUpdate=True).where(
                    Ont05ObjectBinding.object_code == objectCode,
                    Ont05ObjectBinding.kind == kind,
                    Ont05ObjectBinding.capability_name == capabilityName,
                )
            )
        ).scalar_one_or_none()
        now = ont05_clock.now()
        if binding is None:
            if payload.expected_revision != 0:
                raise ConflictError(
                    "绑定版本冲突，请刷新后重试",
                    details={
                        "code": "REVISION_CONFLICT",
                        "currentRevision": 0,
                    },
                )
            binding = Ont05ObjectBinding(
                object_code=objectCode,
                kind=kind,
                capability_name=capabilityName,
                capability_id=int(capability.id),
                allowed_roles=roles,
                enabled=payload.enabled,
                revision=1,
                updated_by=actor,
                created_time=now,
                updated_time=now,
            )
            session.add(binding)
        else:
            if payload.expected_revision != binding.revision:
                raise ConflictError(
                    "绑定版本冲突，请刷新后重试",
                    details={
                        "code": "REVISION_CONFLICT",
                        "currentRevision": int(binding.revision),
                    },
                )
            binding.capability_id = int(capability.id)
            binding.allowed_roles = roles
            binding.enabled = payload.enabled
            binding.revision = int(binding.revision) + 1
            binding.updated_by = actor
            binding.updated_time = now
        await session.flush()
        await writeAudit(
            session,
            organization="-",
            actor=actor,
            action="BINDING_SAVED",
            resourceType="BINDING",
            resourceId=f"{objectCode}:{kind}:{capabilityName}",
            decision="ALLOW",
            detail={
                "revision": int(binding.revision),
                "capabilityId": int(capability.id),
                "enabled": payload.enabled,
            },
        )
        await session.commit()
        return _bindingRead(binding, capability)

    async def _resolveCapabilityForBinding(
        self,
        session: AsyncSession,
        *,
        kind: str,
        name: str,
        version: int | None,
    ) -> Ont05Capability:
        stmt = freshSelect(session, Ont05Capability).where(
            Ont05Capability.kind == kind,
            Ont05Capability.name == name,
        )
        if version is not None:
            stmt = stmt.where(Ont05Capability.version == version)
        else:
            stmt = stmt.where(Ont05Capability.status == "ENABLED").order_by(
                Ont05Capability.version.desc()
            )
        rows = list((await session.execute(stmt)).scalars().all())
        if version is None:
            rows = rows[:1]
        if not rows:
            raise ValidationError(
                "只能绑定已注册的能力",
                details={"code": "CAPABILITY_NOT_REGISTERED"},
            )
        return rows[0]

    async def disableCapability(
        self,
        session: AsyncSession,
        capabilityId: int,
        payload: CapabilityDisableRequest,
        *,
        actor: str,
    ) -> CapabilityRead:
        assertSandboxEnabled()
        row = await loadFreshOne(
            session, Ont05Capability, Ont05Capability.id == capabilityId,
            forUpdate=True,
        )
        if row is None:
            raise NotFoundError(
                "能力不存在", details={"code": "CAPABILITY_NOT_FOUND"}
            )
        reason = payload.reason.strip()
        assertNoForbiddenTokens(reason)
        row.status = "DISABLED"
        row.disabled_reason = reason
        row.updated_time = ont05_clock.now()
        await writeAudit(
            session,
            organization="-",
            actor=actor,
            action="CAPABILITY_DISABLED",
            resourceType="CAPABILITY",
            resourceId=f"{row.kind}:{row.name}:v{row.version}",
            decision="ALLOW",
            reasonCode="MANUAL_DISABLE",
            detail={"reason": reason},
        )
        await session.commit()
        return _capabilityRead(row)

    async def getActionContext(
        self,
        session: AsyncSession,
        *,
        objectCode: str,
        actionId: str,
    ) -> CapabilityContext:
        """内部复用：给 dry-run / execute 的桥接查询（不对外）。"""
        return await resolveCapabilityContext(
            session, objectCode=objectCode, actionId=actionId
        )
