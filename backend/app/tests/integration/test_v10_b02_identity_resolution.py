"""V1.0 B02 · 真实授权身份解析（R17-N2 / O-12）— 真实 PG。

覆盖：
- 映射 → 真实 DB 用户 / 角色 / 组织（不伪造、不提升：roles/departments 逐字来自 DB）；
- 8 道 ``role=legal`` 题以真实法务身份解析（不再固定 purchaser）；
- 撤权（摘除角色绑定）⇒ ``IDENTITY_ROLE_REVOKED``（fail-closed）；
- 停用用户 / 未映射 / 组织不匹配 ⇒ 明确错误码。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import (
    Organization,
    Role,
    User,
    UserOrganization,
    UserRole,
)
from scripts.eval.fusion.identity import (
    CODE_ORG_MISMATCH,
    CODE_ROLE_REVOKED,
    CODE_UNMAPPED,
    CODE_USER_DISABLED,
    CODE_USER_MISSING,
    EvalIdentityError,
    resolveEvalUser,
)
from scripts.eval.fusion.v15_runner_docs import _evalUser

_MAP = {
    "schemaVersion": "v10-b02/1.0",
    "environment": "b02-test",
    "entries": [
        {
            "role": "purchaser",
            "org": "A",
            "user": "",
            "username": "buyer_test",
            "roleCode": "role_buyer",
            "orgCode": "org_proc",
        },
        {
            "role": "legal",
            "org": "A",
            "user": "",
            "username": "legal_test",
            "roleCode": "role_legal",
            "orgCode": "org_legal",
        },
    ],
}


class _Sample:
    def __init__(self, identityRef: str) -> None:
        self.identityRef = identityRef


async def _seed(dbSession: AsyncSession) -> dict[str, int]:
    roleBuyer = Role(code="role_buyer", name="采购")
    roleLegal = Role(code="role_legal", name="法务")
    orgProc = Organization(code="org_proc", name="采购部")
    orgLegal = Organization(code="org_legal", name="法务部")
    userBuyer = User(username="buyer_test", display_name="采购用户", enabled=True)
    userLegal = User(username="legal_test", display_name="法务用户", enabled=True)
    dbSession.add_all(
        [roleBuyer, roleLegal, orgProc, orgLegal, userBuyer, userLegal]
    )
    await dbSession.flush()
    dbSession.add_all(
        [
            UserRole(user_id=userBuyer.id, role_id=roleBuyer.id),
            UserRole(user_id=userLegal.id, role_id=roleLegal.id),
            UserOrganization(user_id=userBuyer.id, organization_id=orgProc.id),
            UserOrganization(user_id=userLegal.id, organization_id=orgLegal.id),
        ]
    )
    await dbSession.commit()
    return {
        "buyer_id": userBuyer.id,
        "buyer_role_id": roleBuyer.id,
        "legal_id": userLegal.id,
        "legal_role_id": roleLegal.id,
    }


@pytest.mark.asyncio
async def test_real_identity_mapping_distinguishes_purchaser_and_legal(
    dbSession: AsyncSession,
) -> None:
    ids = await _seed(dbSession)
    buyer = await resolveEvalUser(dbSession, "role=purchaser;org=A", mapData=_MAP)
    legal = await resolveEvalUser(dbSession, "role=legal;org=A", mapData=_MAP)
    assert buyer.dbUserId == ids["buyer_id"]
    assert buyer.userId == "buyer_test"
    assert buyer.roles == ("role_buyer",)
    assert buyer.departments == ("org_proc",)
    # 8 道 role=legal 题必须解析到法务真实身份（旧实现固定 purchaser）
    assert legal.dbUserId == ids["legal_id"]
    assert legal.roles == ("role_legal",)
    assert legal.departments == ("org_legal",)
    assert "purchaser" not in legal.roles


@pytest.mark.asyncio
async def test_runner_evalUser_uses_real_identity(
    dbSession: AsyncSession, tmp_path: Path
) -> None:
    ids = await _seed(dbSession)
    mapPath = tmp_path / "identity-map.json"
    mapPath.write_text(json.dumps(_MAP), encoding="utf-8")
    # 直接经运行器入口（旧固定 purchaser/dbUserId=0 的实现会返回 int03-eval-*）
    user = await _evalUser(
        dbSession, _Sample("role=legal;org=A"), identityMapPath=str(mapPath)
    )
    assert user.dbUserId == ids["legal_id"]
    assert user.roles == ("role_legal",)


@pytest.mark.asyncio
async def test_revoked_role_fails_closed(dbSession: AsyncSession) -> None:
    ids = await _seed(dbSession)
    await dbSession.execute(
        delete(UserRole).where(UserRole.user_id == ids["buyer_id"])
    )
    await dbSession.commit()
    with pytest.raises(EvalIdentityError) as exc:
        await resolveEvalUser(dbSession, "role=purchaser;org=A", mapData=_MAP)
    assert exc.value.code == CODE_ROLE_REVOKED


@pytest.mark.asyncio
async def test_disabled_missing_unmapped_org_mismatch(dbSession: AsyncSession) -> None:
    await _seed(dbSession)
    with pytest.raises(EvalIdentityError) as unmapped:
        await resolveEvalUser(
            dbSession, "role=purchaser;org=A;user=甲", mapData=_MAP
        )
    assert unmapped.value.code == CODE_UNMAPPED

    # 组织不匹配（映射到不属于用户的组织）
    badOrgMap = {
        "schemaVersion": "v10-b02/1.0",
        "environment": "b02-test",
        "entries": [
            {
                "role": "purchaser",
                "org": "A",
                "user": "",
                "username": "buyer_test",
                "roleCode": "role_buyer",
                "orgCode": "org_legal",
            }
        ],
    }
    with pytest.raises(EvalIdentityError) as mismatch:
        await resolveEvalUser(dbSession, "role=purchaser;org=A", mapData=badOrgMap)
    assert mismatch.value.code == CODE_ORG_MISMATCH

    # 用户停用 / 用户不存在
    user = (await dbSession.execute(
        User.__table__.select().where(User.username == "legal_test")
    )).first()
    assert user is not None
    await dbSession.execute(
        User.__table__.update().where(User.username == "legal_test").values(enabled=False)
    )
    await dbSession.commit()
    with pytest.raises(EvalIdentityError) as disabled:
        await resolveEvalUser(dbSession, "role=legal;org=A", mapData=_MAP)
    assert disabled.value.code == CODE_USER_DISABLED

    missingMap = dict(
        _MAP,
        entries=_MAP["entries"]
        + [
            {
                "role": "user",
                "org": "A",
                "user": "",
                "username": "ghost_user",
                "roleCode": "role_plain",
                "orgCode": "org_plain",
            }
        ],
    )
    with pytest.raises(EvalIdentityError) as missing:
        await resolveEvalUser(dbSession, "role=user;org=A", mapData=missingMap)
    assert missing.value.code == CODE_USER_MISSING


@pytest.mark.asyncio
async def test_multi_role_user_is_projected_to_declared_role_and_org(
    dbSession: AsyncSession,
) -> None:
    """多角色/多组织用户不得把未声明角色（如 admin）带入评测身份（最小权限投影）。"""
    ids = await _seed(dbSession)
    extraRole = Role(code="admin", name="admin")
    extraOrg = Organization(code="org_extra", name="额外组织")
    dbSession.add_all([extraRole, extraOrg])
    await dbSession.flush()
    dbSession.add_all(
        [
            UserRole(user_id=ids["buyer_id"], role_id=extraRole.id),
            UserOrganization(user_id=ids["buyer_id"], organization_id=extraOrg.id),
        ]
    )
    await dbSession.commit()
    user = await resolveEvalUser(dbSession, "role=purchaser;org=A", mapData=_MAP)
    assert user.roles == ("role_buyer",)
    assert user.departments == ("org_proc",)
    assert "admin" not in user.roles
    assert "org_extra" not in user.departments
