"""D01.01 / D01.02 · 角色快照（V1.4 复验）—— **A01 / D02 的夹具输入**。

## 本轮要证明什么

V1.3（P0-01 T03/V13-01）把「目录可见范围」冻结成契约
``p0-01-scope-v1``（``Harness/changes/2026-12-15-p0-01-batch1/scope-fixtures.json``），
但那个夹具是**单数据源 + 单主体类型**的：

- 只有 ``THBI`` 一个数据源 ⇒ **跨源同名**（同名对象分属两个源）没有夹具；
- 授权全部挂在 ``USER`` 主体上 ⇒ **三主体并集**在目录范围这条链路上**零覆盖**；
- 没有「解析来源」（哪个主体类型兑现了哪个对象）的取证。

V1.4 的 D01.01 要求「**从已授权测试源建同名不同 Owner 的表**」，
D01.02 要求「**记录用户、调度主体、组织权限版本及解析来源**」。
本文件补的就是这两条：

1. **同名不同 Owner 的表**（``PURCHASE.PURCHASE_ORDER`` vs
   ``FINANCE.PURCHASE_ORDER``）与**同名跨源**（``THBI`` vs ``THBI2``）；
2. **解析来源**（``USER`` / ``ROLE`` / ``ORGANIZATION`` 三条路径各自兑现哪个对象）。

## 产物（→ A01 / D02）

``role-snapshot.json`` / ``role-snapshot.csv``：
两组织 × 三角色 × 两数据源上下文的**稳定契约**（对象 code → 资产键 → 可见集合），
外加每条授权的**解析来源**与**策略版本**。下游按**档位（profile）**消费。

## 口径复用（不重建权限服务）

- ``resolveEffectiveAssets``（有效授权集 + 解析来源）；
- ``deriveObjectScope``（可见 / 可查 / 可维护）；
- ``buildObjectAssetRows`` / ``objectAssetKeyMap``（对象 → 资产键）；
- ``readVersion``（策略版本）。
"""

from __future__ import annotations

from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.tests._v14_d01_support import (
    DATASOURCE_A,
    DATASOURCE_B,
    ORG_A,
    ORG_B,
    PARTIAL_CODES,
    PROFILE_FULL,
    PROFILE_NONE,
    PROFILE_PARTIAL,
    PROFILE_ROLE_CODES,
    PROFILES,
    SAME_NAME_OTHER_OWNER,
    World,
    redactOwnerCode,
    resolveScope,
    seedSnapshotWorld,
    writeEvidenceCsv,
    writeEvidenceJson,
)

pytestmark = pytest.mark.asyncio

#: 六个目录对象的 code（与冻结契约 ``p0-01-scope-v1`` 一致）。
ALL_CODES = ("GR", "MATERIAL", "NCR", "PO", "PO_LINE", "SUPPLIER")

#: ``full`` 档（admin）可见全部六个、**可查五个**（NCR 无头类 ⇒ 不可查）。
FULL_VISIBLE = ALL_CODES
FULL_QUERYABLE = ("GR", "MATERIAL", "PO", "PO_LINE", "SUPPLIER")


@pytest_asyncio.fixture
async def world(dbSession: AsyncSession) -> World:
    """两组织 × 三角色 × 两数据源的隔离副本（每用例独立建真实行）。"""
    return await seedSnapshotWorld(dbSession)


# ---------------------------------------------------------------------------
# D01.01 —— 同名不同 Owner / 同名跨源 的完整映射
# ---------------------------------------------------------------------------


async def test_v14_d01_same_name_other_owner_is_mapped_separately(
    dbSession: AsyncSession, world: World
) -> None:
    """同名不同 Owner 的两张表在目录里**是两个键**，授权其一不得兑现另一个。

    ``PURCHASE.PURCHASE_ORDER``（PO 兑现它）与 ``FINANCE.PURCHASE_ORDER``
    （**不**兑现任何对象）同名但 owner 不同 ⇒ 资产键的 owner 段必须把它们分开。
    """
    scope = await resolveScope(
        dbSession,
        datasource=world.datasourceA,
        user=world.users[(PROFILE_PARTIAL, ORG_A)],
        canMaintain=False,
    )

    # 同名异 Owner 的键**确实存在**（授权行在表里）。
    negativeKey = f"v1:UNKNOWN:THBI:{SAME_NAME_OTHER_OWNER[0]}:{SAME_NAME_OTHER_OWNER[1]}"
    assert negativeKey in scope.grantedAssetKeys, (
        "前置条件：同名异 Owner 的授权行必须真的写进表"
    )

    # 但它**不兑现任何对象** ⇒ 可见集合里不能出现它对应的表。
    assert "PO" in scope.visibleCodes, "PO 应当由 PURCHASE owner 的授权兑现"
    assert set(scope.visibleCodes) == set(PARTIAL_CODES), (
        f"同名异 Owner 的授权扩大了可见集合：{scope.visibleCodes}"
    )


async def test_v14_d01_same_name_across_datasources_is_not_expanded(
    dbSession: AsyncSession, world: World
) -> None:
    """同名跨源（``THBI`` vs ``THBI2``）：一个源的授权不得兑现另一个源的对象。

    两个数据源**同名同 owner 同表名**，只有 ``database`` 段不同
    （``THBI`` / ``THBI2``）⇒ 资产键的 database 段把它们分开。
    """
    userA = world.users[(PROFILE_PARTIAL, ORG_A)]
    scopeA = await resolveScope(
        dbSession, datasource=world.datasourceA, user=userA, canMaintain=False
    )
    scopeB = await resolveScope(
        dbSession, datasource=world.datasourceB, user=userA, canMaintain=False
    )

    assert set(scopeA.visibleCodes) == set(PARTIAL_CODES)
    assert scopeB.visibleCodes == (), (
        f"跨源扩权：THBI 的授权放行了 THBI2 的同名对象 {scopeB.visibleCodes}"
    )
    # 两上下文的键的 database 段必须不同（否则断言没有意义）。
    assert all(":THBI:" in key for key in scopeA.grantedAssetKeys)
    assert not any(":THBI2:" in key for key in scopeA.grantedAssetKeys)


async def test_v14_d01_two_organizations_do_not_share_scope(
    dbSession: AsyncSession, world: World
) -> None:
    """两个组织的主体**互不可见**对方的对象（角色码按组织分叉是前提）。

    ⚠️ 角色码在本仓**全局唯一** ⇒ 共用角色码会让一个组织的授权落到另一个组织
    成员身上（本文件用 ``v14_buyer_a`` / ``v14_buyer_b`` 分叉）。
    """
    userA = world.users[(PROFILE_PARTIAL, ORG_A)]
    userB = world.users[(PROFILE_PARTIAL, ORG_B)]

    scopeA = await resolveScope(
        dbSession, datasource=world.datasourceA, user=userA, canMaintain=False
    )
    scopeB = await resolveScope(
        dbSession, datasource=world.datasourceB, user=userB, canMaintain=False
    )

    assert set(scopeA.visibleCodes) == set(PARTIAL_CODES)
    assert set(scopeB.visibleCodes) == set(PARTIAL_CODES)

    # A 的主体在 B 的数据源上**什么都看不到**（B 的授权挂在 B 的数据源上）。
    scopeAonB = await resolveScope(
        dbSession, datasource=world.datasourceB, user=userA, canMaintain=False
    )
    assert scopeAonB.visibleCodes == ()


# ---------------------------------------------------------------------------
# D01.02 —— 解析来源（三主体并集）与策略版本
# ---------------------------------------------------------------------------


async def test_v14_d01_resolution_sources_cover_three_subject_types(
    dbSession: AsyncSession, world: World
) -> None:
    """**解析来源**：每个对象都能说清「是哪个主体类型兑现的」。

    - ``PO``：USER 直授 **+** ORGANIZATION 组织授权 ⇒ 来源是**并集**
      （同一资产键被两个主体类型共同兑现 ⇒ 不能只报一个）；
    - ``PO_LINE``：ROLE 角色授权 ⇒ 来源是 ROLE。
    """
    scope = await resolveScope(
        dbSession,
        datasource=world.datasourceA,
        user=world.users[(PROFILE_PARTIAL, ORG_A)],
        canMaintain=False,
    )

    poKey = "v1:UNKNOWN:THBI:PURCHASE:PURCHASE_ORDER"
    poLineKey = "v1:UNKNOWN:THBI:PURCHASE:PURCHASE_ORDER_LINES"

    assert scope.grantSources.get(poKey) == frozenset({"USER", "ORGANIZATION"})
    assert scope.grantSources.get(poLineKey) == frozenset({"ROLE"})

    # 可见集合 = 并集兑现的两个对象。
    assert set(scope.visibleCodes) == {"PO", "PO_LINE"}


async def test_v14_d01_resolution_source_records_only_three_subject_types(
    dbSession: AsyncSession, world: World
) -> None:
    """解析来源**只**可能是三类主体（没有第四类来源、没有未知值）。"""
    scope = await resolveScope(
        dbSession,
        datasource=world.datasourceA,
        user=world.users[(PROFILE_PARTIAL, ORG_A)],
        canMaintain=False,
    )
    assert scope.grantSources, "解析来源不得为空"
    for key, sources in scope.grantSources.items():
        assert sources <= frozenset({"USER", "ROLE", "ORGANIZATION"}), (key, sources)


async def test_v14_d01_policy_version_is_recorded_per_datasource(
    dbSession: AsyncSession, world: World
) -> None:
    """**组织权限版本**：每个数据源上下文的策略版本被记录（可对账）。"""
    scope = await resolveScope(
        dbSession,
        datasource=world.datasourceA,
        user=world.users[(PROFILE_PARTIAL, ORG_A)],
        canMaintain=False,
    )
    assert isinstance(scope.policyVersion, int)
    assert scope.policyVersion >= 0


# ---------------------------------------------------------------------------
# 三档位的可见集合（→ D02 的 6 / 2 / 0 期望）
# ---------------------------------------------------------------------------


async def test_v14_d01_full_profile_sees_all_six(
    dbSession: AsyncSession, world: World
) -> None:
    """``full`` 档：admin 旁路 ⇒ 可见 6、可查 5（NCR 仅维护）。"""
    scope = await resolveScope(
        dbSession,
        datasource=world.datasourceA,
        user=world.users[(PROFILE_FULL, ORG_A)],
        canMaintain=True,
    )
    assert scope.fullAccess is True
    assert scope.visibleCodes == FULL_VISIBLE
    assert scope.queryableCodes == FULL_QUERYABLE


async def test_v14_d01_none_profile_sees_nothing(
    dbSession: AsyncSession, world: World
) -> None:
    """``none`` 档：无授权 ⇒ 可见 0、可查 0（fail-closed 的起点）。"""
    scope = await resolveScope(
        dbSession,
        datasource=world.datasourceA,
        user=world.users[(PROFILE_NONE, ORG_A)],
        canMaintain=False,
    )
    assert scope.fullAccess is False
    assert scope.visibleCodes == ()
    assert scope.queryableCodes == ()
    assert scope.grantedAssetKeys == frozenset()


# ---------------------------------------------------------------------------
# 产物落盘（→ A01 / D02）
# ---------------------------------------------------------------------------


async def test_v14_d01_emit_role_snapshot(
    dbSession: AsyncSession, world: World
) -> None:
    """把角色快照落盘成 ``role-snapshot.json`` / ``role-snapshot.csv``。

    未设置 ``V14_D01_EVIDENCE_DIR`` 时只断言内容、不落盘（测试仍绿）。
    """
    contexts = (
        (world.datasourceA, ORG_A),
        (world.datasourceB, ORG_B),
    )
    rows: list[dict[str, Any]] = []
    for datasource, orgCode in contexts:
        for profile in PROFILES:
            user = world.users[(profile, orgCode)]
            scope = await resolveScope(
                dbSession,
                datasource=datasource,
                user=user,
                canMaintain=profile == PROFILE_FULL,
            )
            rows.append(
                {
                    "datasource": datasource.name,
                    "database": datasource.database_name,
                    "organization": orgCode,
                    "organizationRedacted": redactOwnerCode(orgCode),
                    "profile": profile,
                    "roleCodes": list(PROFILE_ROLE_CODES[profile][orgCode]),
                    "subjectUsername": user.username,
                    "subjectOrganizations": (
                        [] if profile == PROFILE_NONE else [orgCode]
                    ),
                    "fullAccess": scope.fullAccess,
                    "visibleCodes": list(scope.visibleCodes),
                    "queryableCodes": list(scope.queryableCodes),
                    "maintenanceCodes": list(scope.maintenanceCodes),
                    "visibleCount": len(scope.visibleCodes),
                    "queryableCount": len(scope.queryableCodes),
                    "grantedAssetKeys": sorted(scope.grantedAssetKeys),
                    "grantSources": {
                        key: sorted(sources)
                        for key, sources in sorted(scope.grantSources.items())
                    },
                    "policyVersion": scope.policyVersion,
                }
            )

    byKey = {
        (row["datasource"], row["organization"], row["profile"]): row for row in rows
    }
    assert byKey[(DATASOURCE_A, ORG_A, PROFILE_FULL)]["visibleCount"] == 6
    assert byKey[(DATASOURCE_A, ORG_A, PROFILE_NONE)]["visibleCount"] == 0
    assert byKey[(DATASOURCE_B, ORG_B, PROFILE_PARTIAL)]["visibleCount"] == 2

    # ``partial`` 档必须有解析来源记录（下游据此判定「谁授权的」）；
    # ``full``（admin 旁路）与 ``none``（无授权）本就**没有**授权来源。
    for row in rows:
        if row["profile"] == PROFILE_PARTIAL:
            assert row["grantSources"], row["profile"]
        else:
            assert not row["grantSources"], row["profile"]
        assert row["organizationRedacted"].startswith("ORG#")

    payload = {
        "contract": "v14-d01-role-snapshot-v1",
        "generatedBy": (
            "backend/app/tests/integration/test_v14_d01_role_snapshot.py"
        ),
        "note": (
            "两组织 × 三角色 × 两数据源上下文的目录可见范围快照。"
            "下游（D02 目录 / A01 检索）按 profile 消费："
            "full=可见6可查5 / partial=可见2 / none=可见0。"
            "organization 列是**隔离上下文**（哪个组织的授权集），"
            "主体归属见 subjectOrganizations。"
        ),
        "profiles": {
            PROFILE_FULL: "admin 旁路：可见 6、可查 5（NCR 仅维护）",
            PROFILE_PARTIAL: "三主体并集：可见 3（PO/PO_LINE/MATERIAL）",
            PROFILE_NONE: "无授权：可见 0",
        },
        "organizations": [ORG_A, ORG_B],
        "datasources": [DATASOURCE_A, DATASOURCE_B],
        "objects": list(ALL_CODES),
        "rows": rows,
    }
    writeEvidenceJson("role-snapshot.json", payload)

    header = [
        "datasource",
        "database",
        "organization_redacted",
        "profile",
        "role_codes",
        "subject_username",
        "full_access",
        "visible_codes",
        "queryable_codes",
        "maintenance_codes",
        "visible_count",
        "queryable_count",
        "granted_asset_keys",
        "grant_sources",
        "policy_version",
    ]
    csvRows = [
        [
            row["datasource"],
            row["database"],
            row["organizationRedacted"],
            row["profile"],
            "|".join(row["roleCodes"]),
            row["subjectUsername"],
            "yes" if row["fullAccess"] else "no",
            "|".join(row["visibleCodes"]),
            "|".join(row["queryableCodes"]),
            "|".join(row["maintenanceCodes"]),
            row["visibleCount"],
            row["queryableCount"],
            "|".join(row["grantedAssetKeys"]),
            "|".join(
                f"{key}={'/'.join(sources)}"
                for key, sources in row["grantSources"].items()
            ),
            row["policyVersion"],
        ]
        for row in rows
    ]
    writeEvidenceCsv("role-snapshot.csv", header, csvRows)
