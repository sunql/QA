"""ONT-05 集成测试夹具（真实 PG 对象：组织 / 角色 / 用户 / 沙箱对象 / 能力 / 绑定）。"""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.ont05_models import (
    Ont05Capability,
    Ont05ObjectBinding,
    Ont05SandboxObject,
)
from app.models.rbac import Organization, Role, User, UserOrganization, UserRole

ORG_A = "ORG_A"
ORG_B = "ORG_B"
OBJECT_CODE = "SIM_ITEM"
ACTION_ID = "SIM_REGISTER"
RULE_NAME = "POSITIVE_OPEN"
FUNCTION_NAME = "AVAILABLE_QTY"

ROLE_OPERATOR = "ONT05_OPERATOR"
ROLE_APPROVER = "ONT05_APPROVER"
ROLE_VIEWER = "ONT05_VIEWER"

USER_A_OP = "ont05_a_op"
USER_A_APPROVER = "ont05_a_approver"
USER_A_READER = "ont05_a_reader"
USER_B_OP = "ont05_b_op"
USER_MULTI = "ont05_multi_org"
USER_ADMIN = "ont05_admin"

ACTION_PARAMS_SCHEMA: dict[str, Any] = {
    "allowedFields": ["quantity", "unit"],
    "required": ["quantity"],
    "types": {"quantity": "number", "unit": "string"},
    "maxLength": {"unit": 8},
    "defaults": {"unit": "EA"},
    "units": {"unit": ["EA", "PCS"]},
}


def headers(username: str) -> dict[str, str]:
    """真实 DB 用户走 stub 头：角色 / 组织由服务端从 DB 加载（不信头里的角色）。"""
    return {"X-User-Id": username}


async def _ensureOrg(session: AsyncSession, code: str) -> Organization:
    org = Organization(code=code, name=code)
    session.add(org)
    await session.flush()
    return org


async def _ensureRole(session: AsyncSession, code: str) -> Role:
    role = Role(code=code, name=code)
    session.add(role)
    await session.flush()
    return role


async def _ensureUser(
    session: AsyncSession,
    username: str,
    *,
    roles: list[Role],
    orgs: list[Organization],
) -> User:
    user = User(username=username, display_name=username)
    session.add(user)
    await session.flush()
    for role in roles:
        session.add(UserRole(user_id=user.id, role_id=role.id))
    for org in orgs:
        session.add(UserOrganization(user_id=user.id, organization_id=org.id))
    return user


async def _capability(
    session: AsyncSession,
    *,
    kind: str,
    name: str,
    version: int,
    handlerRef: str,
    paramsSchema: dict | None = None,
) -> Ont05Capability:
    row = Ont05Capability(
        kind=kind,
        name=name,
        version=version,
        handler_ref=handlerRef,
        description=f"sandbox {kind.lower()} {name}",
        params_schema=paramsSchema or {},
        status="ENABLED",
        created_by="ont05_seed",
    )
    session.add(row)
    await session.flush()
    return row


async def _binding(
    session: AsyncSession,
    *,
    objectCode: str,
    capability: Ont05Capability,
    roles: list[str],
) -> Ont05ObjectBinding:
    row = Ont05ObjectBinding(
        object_code=objectCode,
        kind=capability.kind,
        capability_name=capability.name,
        capability_id=int(capability.id),
        allowed_roles=roles,
        enabled=True,
        revision=1,
        updated_by="ont05_seed",
    )
    session.add(row)
    await session.flush()
    return row


async def seedOnt05(session: AsyncSession) -> dict[str, Any]:
    """准备任务书「可复现夹具」并提交到真实 PG。"""
    orgA = await _ensureOrg(session, ORG_A)
    orgB = await _ensureOrg(session, ORG_B)
    roleOperator = await _ensureRole(session, ROLE_OPERATOR)
    roleApprover = await _ensureRole(session, ROLE_APPROVER)
    roleViewer = await _ensureRole(session, ROLE_VIEWER)
    roleAdmin = await _ensureRole(session, "admin")

    await _ensureUser(
        session, USER_A_OP, roles=[roleOperator], orgs=[orgA]
    )
    await _ensureUser(
        session, USER_A_APPROVER, roles=[roleApprover], orgs=[orgA]
    )
    await _ensureUser(
        session, USER_A_READER, roles=[roleViewer], orgs=[orgA]
    )
    await _ensureUser(
        session, USER_B_OP, roles=[roleOperator], orgs=[orgB]
    )
    await _ensureUser(
        session, USER_MULTI, roles=[roleOperator], orgs=[orgA, orgB]
    )
    await _ensureUser(
        session, USER_ADMIN, roles=[roleAdmin], orgs=[orgA]
    )

    objects = {
        "a_x01": Ont05SandboxObject(
            organization_code=ORG_A,
            object_code=OBJECT_CODE,
            item_code="X-01",
            quantity=3,
            revision=7,
            status="OPEN",
        ),
        "b_x01": Ont05SandboxObject(
            organization_code=ORG_B,
            object_code=OBJECT_CODE,
            item_code="X-01",
            quantity=9,
            revision=7,
            status="OPEN",
        ),
        "a_x02": Ont05SandboxObject(
            organization_code=ORG_A,
            object_code=OBJECT_CODE,
            item_code="X-02",
            quantity=0,
            revision=1,
            status="CLOSED",
        ),
    }
    session.add_all(objects.values())
    await session.flush()

    rule = await _capability(
        session,
        kind="RULE",
        name=RULE_NAME,
        version=1,
        handlerRef="rule_positive_open",
    )
    function = await _capability(
        session,
        kind="FUNCTION",
        name=FUNCTION_NAME,
        version=1,
        handlerRef="fn_available_qty",
    )
    action = await _capability(
        session,
        kind="ACTION",
        name=ACTION_ID,
        version=1,
        handlerRef="action_sim_register",
        paramsSchema=ACTION_PARAMS_SCHEMA,
    )
    bindings = {
        "rule": await _binding(
            session,
            objectCode=OBJECT_CODE,
            capability=rule,
            roles=[ROLE_OPERATOR],
        ),
        "function": await _binding(
            session,
            objectCode=OBJECT_CODE,
            capability=function,
            roles=[ROLE_OPERATOR],
        ),
        "action": await _binding(
            session,
            objectCode=OBJECT_CODE,
            capability=action,
            roles=[ROLE_OPERATOR],
        ),
    }
    await session.commit()
    return {
        "orgs": {"A": orgA, "B": orgB},
        "objects": objects,
        "capabilities": {
            "rule": rule,
            "function": function,
            "action": action,
        },
        "bindings": bindings,
    }


def dryRunBody(
    *,
    itemCode: str = "X-01",
    quantity: Any = 3,
    actionId: str = ACTION_ID,
    requestId: str = "req-dry-1",
    entryPoint: str = "WEB",
    unit: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    params: dict[str, Any] = {"quantity": quantity}
    if unit is not None:
        params["unit"] = unit
    body: dict[str, Any] = {
        "objectCode": OBJECT_CODE,
        "itemCode": itemCode,
        "actionId": actionId,
        "params": params,
        "requestId": requestId,
        "entryPoint": entryPoint,
    }
    body.update(extra)
    return body


def executeBody(
    *,
    intentId: str,
    grantId: str,
    itemCode: str = "X-01",
    quantity: Any = 3,
    actionId: str = ACTION_ID,
    requestId: str = "req-exec-1",
    entryPoint: str = "WEB",
    **extra: Any,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "objectCode": OBJECT_CODE,
        "itemCode": itemCode,
        "actionId": actionId,
        "params": {"quantity": quantity},
        "requestId": requestId,
        "entryPoint": entryPoint,
        "intentId": intentId,
        "grantHandles": [grantId],
    }
    body.update(extra)
    return body
