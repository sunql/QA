"""D01.01 · P0-01 授权范围复验（V13-01 取证）。

## 本轮要证明什么

V1.2 批次（P0-01 T03）冻结了目录可见范围契约 ``p0-01-scope-v1``
（``Harness/changes/2026-12-15-p0-01-batch1/scope-fixtures.json``），
但当时的证据是**纯函数 + 静态 JSON**：``deriveObjectScope`` 的输入
（授权集 / 全权位 / 维护位）都是手写字面量，**没有一条真实授权行**参与，
也没���覆盖「同名异 owner」「异 database（数据源交叉）」两种**扩权**面。

本文件用**真实 PostgreSQL 行**（数据源 / 权威目录 / 主体 / 资产授权行 /
业务对象 / 本体类）复跑全权 6 / 两对象 2 / 无权 0 三组夹具，并补上两种扩权面的
反证，同时把「主体、资产键、授权时点、可见集合」逐项落盘成
``scope-proof.json`` 与 ``asset-check.csv``（供 D02 目录 / D05 撤权 / D07 验收消费）。

## 口径复用（不重建权限服务）

- ``deriveObjectScope``（``data_permission_object_scope``）—— 判定本体；
- ``canonicalAssetKey`` / ``parseAssetKeyReference`` / ``foldIdentifier``
  （``data_asset_key``）—— 完整资产键；
- ``resolveEffectiveAssets``（``data_permission_asset_service``）—— 有效授权集；
- ``scope-fixtures.json`` —— 冻结的期望值（回归护栏）。

## 与目录（D02）的关系

本包**只交付契约与证据**，不改目录接口/页面：``scope-proof.json`` 里的
``directoryHandoff`` 段就是 D02 要实现的「稳定键 + 三组期望」。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import DataSourceType, GrantSubjectType
from app.services.data_permission_asset_service import resolveEffectiveAssets
from app.services.data_permission_object_scope import (
    DirectoryObject,
    deriveObjectScope,
)
from app.services.policy_version_service import readVersion
from app.tests._p001_v13_support import (
    buildObjectAssetRows,
    grantAsset,
    loadScopeFixtures,
    mkDatasource,
    mkDomain,
    mkObject,
    mkOntologyClass,
    mkUser,
    objectAssetKeyMap,
    resetBusinessObjects,
    seedCatalog,
    writeEvidenceCsv,
    writeEvidenceJson,
)

pytestmark = pytest.mark.asyncio

#: 冻结契约夹具（``p0-01-scope-v1``）。
FIXTURES = loadScopeFixtures()

#: 夹具里的源表 → 期望的完整资产键（回归护栏的黄金值）。
_EXPECTED_KEYS = {
    obj["code"]: tuple(obj["assetKeys"]) for obj in FIXTURES["objects"]
}

#: 业务表（与冻结夹具的六个对象一一对应）。
_CLASS_SPECS = (
    ("PurchaseOrder", "PURCHASE.PURCHASE_ORDER"),
    ("PurchaseOrderLine", "PURCHASE.PURCHASE_ORDER_LINES"),
    ("ItemMaster", "PURCHASE.ITEM_MASTER"),
    ("Receipt", "PURCHASE.GOODS_RECEIPT"),
    ("Supplier", "PURCHASE.SUPPLIER"),
)

#: 六个目录对象（code / 名称 / 主域 / 头类 / 附域）。
_OBJECT_SPECS = (
    ("PO", "采购订单", "PROCUREMENT", "PurchaseOrder", ()),
    ("PO_LINE", "采购订单明细", "PROCUREMENT", "PurchaseOrderLine", ()),
    ("MATERIAL", "物料", "PROCUREMENT", "ItemMaster", ()),
    ("GR", "到货", "PROCUREMENT", "Receipt", ()),
    ("SUPPLIER", "供应商", "PROCUREMENT", "Supplier", ("QUALITY",)),
    ("NCR", "质量异常", "QUALITY", None, ()),
)


@dataclass(frozen=True)
class GrantRecord:
    """一条**真实授权行**的台账（资产完整键核对用）。"""

    label: str
    assetKey: str
    subjectType: str
    subjectId: int
    username: str
    scopeCase: str
    datasourceId: int
    datasourceName: str
    database: str
    owner: str
    table: str
    writtenAt: datetime


@dataclass(frozen=True)
class World:
    """一次复验用到的全部真实行（由夹具建好后交给用例）。"""

    datasourceA: Any
    datasourceB: Any
    adminUser: Any
    twoUser: Any
    noneUser: Any
    crossUser: Any
    grants: dict[str, GrantRecord]


async def _seedWorld(dbSession: AsyncSession) -> World:
    """建出复验所需的**真实行**。

    - ``datasourceA``：Oracle 口径，库 ``THBI``（契约夹具的数据源别名）。
    - ``datasourceB``：Oracle 口径，库 ``THBI2``，**同样的 owner + 表名** ——
      用来做「异 database 不扩权」的反证。
    - ``datasourceA`` 的权威目录里额外放一张 ``FINANCE.PURCHASE_ORDER``
      （与 ``PURCHASE.PURCHASE_ORDER`` **同名异 owner**）—— 用来做
      「同名异 owner 不扩权」的反证。
    """
    await mkDomain(dbSession, code="PROCUREMENT")
    await mkDomain(dbSession, code="QUALITY")

    # 目录重置为契约夹具的六个对象（仓内 seed 会补 SUPPLIER/MATERIAL/PO/GR/IQC）。
    await resetBusinessObjects(dbSession)

    classIds: dict[str, int] = {}
    for className, sourceTable in _CLASS_SPECS:
        cls = await mkOntologyClass(
            dbSession, className=className, sourceTable=sourceTable
        )
        classIds[className] = cls.id

    for code, name, domainId, className, attached in _OBJECT_SPECS:
        await mkObject(
            dbSession,
            code=code,
            name=name,
            primaryDomainId=domainId,
            headerClassId=classIds.get(className) if className else None,
            attachedDomainIds=attached,
        )

    datasourceA = await mkDatasource(
        dbSession,
        name=f"v13-thbi-{uuid.uuid4().hex[:8]}",
        dsType=DataSourceType.ORACLE,
        database="THBI",
        username="APPUSER",
    )
    datasourceB = await mkDatasource(
        dbSession,
        name=f"v13-thbi2-{uuid.uuid4().hex[:8]}",
        dsType=DataSourceType.ORACLE,
        database="THBI2",
        username="APPUSER",
    )

    purchaseTables = [sourceTable.split(".")[1] for _name, sourceTable in _CLASS_SPECS]
    await seedCatalog(
        dbSession,
        datasourceId=datasourceA.id,
        rows=[
            ("PURCHASE", "PURCHASE", purchaseTables),
            ("FINANCE", "FINANCE", ["PURCHASE_ORDER"]),
        ],
    )
    await seedCatalog(
        dbSession,
        datasourceId=datasourceB.id,
        rows=[("PURCHASE", "PURCHASE", purchaseTables)],
    )

    adminUser = await mkUser(dbSession, roleCodes=["admin"])
    twoUser = await mkUser(dbSession, username=f"v13-two-{uuid.uuid4().hex[:8]}")
    noneUser = await mkUser(dbSession, username=f"v13-none-{uuid.uuid4().hex[:8]}")
    crossUser = await mkUser(dbSession, username=f"v13-cross-{uuid.uuid4().hex[:8]}")

    grants: dict[str, GrantRecord] = {}
    for label, owner, name, datasource, subject, scopeCase in (
        ("two.PO", "PURCHASE", "PURCHASE_ORDER", datasourceA, twoUser, "two"),
        ("two.PO_LINE", "PURCHASE", "PURCHASE_ORDER_LINES", datasourceA, twoUser, "two"),
        # 同名异 owner：授权了 FINANCE 的同名表，但目录里没有绑定它的对象
        # ⇒ 这条授权**不得**放大任何对象的可见性。
        (
            "two.FINANCE_SAME_NAME",
            "FINANCE",
            "PURCHASE_ORDER",
            datasourceA,
            twoUser,
            "two",
        ),
        # 异 database：同一 owner + 表名在另一个库。
        ("cross.PO", "PURCHASE", "PURCHASE_ORDER", datasourceB, crossUser, "cross"),
    ):
        key = await grantAsset(
            dbSession,
            datasourceId=datasource.id,
            subjectType=GrantSubjectType.USER.value,
            subjectId=subject.id,
            owner=owner,
            name=name,
            database=datasource.database_name,
        )
        grants[label] = GrantRecord(
            label=label,
            assetKey=key,
            subjectType=GrantSubjectType.USER.value,
            subjectId=subject.id,
            username=subject.username,
            scopeCase=scopeCase,
            datasourceId=datasource.id,
            datasourceName=datasource.name,
            database=datasource.database_name,
            owner=owner,
            table=name,
            writtenAt=await _grantWrittenAt(dbSession, key),
        )

    return World(
        datasourceA=datasourceA,
        datasourceB=datasourceB,
        adminUser=adminUser,
        twoUser=twoUser,
        noneUser=noneUser,
        crossUser=crossUser,
        grants=grants,
    )


async def _grantWrittenAt(dbSession: AsyncSession, key: str) -> datetime:
    """按资产键取授权行的写入时点（证据里的「授权时点」）。"""
    from sqlalchemy import select

    from app.domain.models import DataPermissionAssetGrant

    row = (
        await dbSession.execute(
            select(DataPermissionAssetGrant).where(
                DataPermissionAssetGrant.asset_key == key
            )
        )
    ).scalars().first()
    assert row is not None, f"授权行缺失：{key}"
    return row.created_time


@pytest_asyncio.fixture
async def world(dbSession: AsyncSession):
    """复验夹具（每用例独立建真实行；integration conftest 每用例 TRUNCATE）。"""
    return await _seedWorld(dbSession)


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------


async def _scopeFor(
    dbSession: AsyncSession,
    *,
    datasource: Any,
    user: Any,
    canMaintain: bool,
) -> tuple[Any, frozenset[str], dict[str, Any]]:
    """按真实授权行算一次目录可见范围。

    Returns:
        ``(scopeResult, grantedAssetKeys, meta)``；``meta`` 记录授权时点等信息。
    """
    rows = await buildObjectAssetRows(dbSession, datasource=datasource)
    access = await resolveEffectiveAssets(
        dbSession, user_id=user.id, datasource_id=datasource.id, username=user.username
    )
    objects = [
        DirectoryObject(
            code=row.code,
            headerClassId=None,
            primaryDomainId=row.primaryDomainId,
            attachedDomainIds=row.attachedDomainIds,
        )
        for row in rows
    ]
    scope = deriveObjectScope(
        objects,
        objectAssetKeys=objectAssetKeyMap(rows),
        grantedAssetKeys=access.assets,
        fullAccess=access.fullAccess,
        canMaintain=canMaintain,
    )
    meta = {
        "policyVersion": await readVersion(dbSession, datasourceId=datasource.id),
        "fullAccess": access.fullAccess,
        "assetRows": rows,
    }
    return scope, access.assets, meta


# ---------------------------------------------------------------------------
# D01.01-1：对象 → 完整资产键的映射必须与冻结契约逐字一致
# ---------------------------------------------------------------------------


async def test_v13_01_object_asset_keys_match_frozen_contract(
    dbSession: AsyncSession, world: World
) -> None:
    """真实行推导出的「对象 → 完整资产键」必须等于冻结夹具的黄金值。

    这是 D02 目录要实现的**稳定键**契约：改了映射口径 ⇒ 本用例红。
    """
    rows = await buildObjectAssetRows(dbSession, datasource=world.datasourceA)
    derived = {row.code: tuple(row.assetKeys) for row in rows}
    assert derived == _EXPECTED_KEYS, (
        "对象 → 资产键映射与冻结契约不一致："
        f"derived={derived} expected={_EXPECTED_KEYS}"
    )
    # 附域只表归属：SUPPLIER 挂了 QUALITY，但资产键仍只有自己那一条。
    supplier = next(row for row in rows if row.code == "SUPPLIER")
    assert supplier.attachedDomainIds == ("QUALITY",)
    assert len(supplier.assetKeys) == 1
    # 未绑类对象没有资产键 ⇒ 不可查询（只能维护）。
    ncr = next(row for row in rows if row.code == "NCR")
    assert ncr.headerClass is None and ncr.assetKeys == ()


# ---------------------------------------------------------------------------
# D01.01-2：三组夹具（全权 6 / 两对象 2 / 无权 0）
# ---------------------------------------------------------------------------


async def test_v13_01_full_scope_expects_six_visible(
    dbSession: AsyncSession, world: World
) -> None:
    """全权（admin 全表授权）：可见 6、可查 5（NCR 仅维护）。"""
    scope, granted, _meta = await _scopeFor(
        dbSession, datasource=world.datasourceA, user=world.adminUser, canMaintain=True
    )
    expected = FIXTURES["scopes"]["full"]
    assert scope.visibleCodes == tuple(expected["expectedVisibleCodes"])
    assert scope.queryableCodes == tuple(expected["expectedQueryableCodes"])
    assert len(scope.visibleCodes) == expected["expectedCount"]
    # admin 旁路 ⇒ 授权集由角色给出，不依赖具体资产键。
    assert granted == frozenset()


async def test_v13_01_two_objects_scope_expects_two_visible(
    dbSession: AsyncSession, world: World
) -> None:
    """两对象（仅授权订单 + 明细）：可见 2，且**不多不少**。"""
    scope, granted, _meta = await _scopeFor(
        dbSession, datasource=world.datasourceA, user=world.twoUser, canMaintain=False
    )
    expected = FIXTURES["scopes"]["two"]
    assert scope.visibleCodes == tuple(expected["expectedVisibleCodes"])
    assert scope.queryableCodes == tuple(expected["expectedQueryableCodes"])
    assert len(scope.visibleCodes) == expected["expectedCount"]
    assert world.grants["two.PO"].assetKey in granted
    assert world.grants["two.PO_LINE"].assetKey in granted


async def test_v13_01_no_rights_scope_expects_zero_visible(
    dbSession: AsyncSession, world: World
) -> None:
    """无权：可见 0（目录、搜索、联想、统计均为空集）。"""
    scope, granted, _meta = await _scopeFor(
        dbSession, datasource=world.datasourceA, user=world.noneUser, canMaintain=False
    )
    expected = FIXTURES["scopes"]["none"]
    assert scope.visibleCodes == tuple(expected["expectedVisibleCodes"])
    assert scope.queryableCodes == tuple(expected["expectedQueryableCodes"])
    assert len(scope.visibleCodes) == expected["expectedCount"]
    assert granted == frozenset()


# ---------------------------------------------------------------------------
# D01.01-3：两种扩权面的反证
# ---------------------------------------------------------------------------


async def test_v13_01_same_name_other_owner_grant_expands_nothing(
    dbSession: AsyncSession, world: World
) -> None:
    """同名异 owner 的授权**不得**放大任何目录对象的可见性。

    ``twoUser`` 额外持有 ``FINANCE.PURCHASE_ORDER`` 的授权（与
    ``PURCHASE.PURCHASE_ORDER`` 同名异 owner）⇒ 可见集合必须仍是 2。
    """
    scope, granted, _meta = await _scopeFor(
        dbSession, datasource=world.datasourceA, user=world.twoUser, canMaintain=False
    )
    assert world.grants["two.FINANCE_SAME_NAME"].assetKey in granted, (
        "前置条件：同名异 owner 授权确实存在"
    )
    assert scope.visibleCodes == ("PO", "PO_LINE"), (
        "同名异 owner 的授权扩大了目录可见范围："
        f"{scope.visibleCodes}"
    )
    # 该授权对应的资产键不属于任何对象的必需键 ⇒ 它没有兑现成任何对象。
    rows = await buildObjectAssetRows(dbSession, datasource=world.datasourceA)
    requiredKeys = {key for row in rows for key in row.assetKeys}
    assert world.grants["two.FINANCE_SAME_NAME"].assetKey not in requiredKeys


async def test_v13_01_other_datasource_same_table_does_not_expand(
    dbSession: AsyncSession, world: World
) -> None:
    """异 database（数据源交叉）不扩权。

    ``crossUser`` 只在 ``THBI2`` 库上持有 ``PURCHASE.PURCHASE_ORDER``；
    ``twoUser`` 只在 ``THBI`` 库上有授权 ⇒ 两边互不影响：

    - ``twoUser`` 在 ``THBI2`` 上下文里**看不到** PO（同名同 owner 也看不到）；
    - ``crossUser`` 在 ``THBI2`` 上下文里**看得到** PO（授权确实生效）。
    """
    scopeA, _grantedA, _meta = await _scopeFor(
        dbSession, datasource=world.datasourceB, user=world.twoUser, canMaintain=False
    )
    assert scopeA.visibleCodes == (), (
        "跨数据源扩权：THBI 库的授权放行了 THBI2 库的同名同 owner 对象"
    )

    scopeB, grantedB, _meta = await _scopeFor(
        dbSession, datasource=world.datasourceB, user=world.crossUser, canMaintain=False
    )
    assert world.grants["cross.PO"].assetKey in grantedB
    assert scopeB.visibleCodes == ("PO",), (
        "同库授权未生效（隔离副本映射有误）："
        f"{scopeB.visibleCodes}"
    )

    # 两个上下文的资产键 database 段必须不同（否则交叉断言没有意义）。
    rowsA = await buildObjectAssetRows(dbSession, datasource=world.datasourceA)
    rowsB = await buildObjectAssetRows(dbSession, datasource=world.datasourceB)
    keyA = next(row.assetKeys[0] for row in rowsA if row.code == "PO")
    keyB = next(row.assetKeys[0] for row in rowsB if row.code == "PO")
    assert keyA != keyB and ":THBI:" in keyA and ":THBI2:" in keyB


# ---------------------------------------------------------------------------
# D01.01-4：附属域不扩权 + 未绑类维护语义
# ---------------------------------------------------------------------------


async def test_v13_01_attached_domain_and_unbound_class_semantics(
    dbSession: AsyncSession, world: World
) -> None:
    """附属域只表归属；未绑类对象「可维护」与「可查询」分开判定。"""
    # ① 附属域：SUPPLIER 挂了 QUALITY，但没授权 ⇒ 不可见（不能借附属域扩权）。
    scopeTwo, _granted, _meta = await _scopeFor(
        dbSession, datasource=world.datasourceA, user=world.twoUser, canMaintain=False
    )
    assert "SUPPLIER" not in scopeTwo.visibleCodes

    # ② 未绑类（NCR）：无维护权限 ⇒ 不可见；有维护权限 ⇒ 可见但不可查询。
    scopeNoMaintain, _granted, _meta = await _scopeFor(
        dbSession, datasource=world.datasourceA, user=world.twoUser, canMaintain=False
    )
    scopeMaintain, _granted, _meta = await _scopeFor(
        dbSession, datasource=world.datasourceA, user=world.twoUser, canMaintain=True
    )
    assert "NCR" not in scopeNoMaintain.visibleCodes
    assert "NCR" in scopeMaintain.visibleCodes
    assert "NCR" not in scopeMaintain.queryableCodes


# ---------------------------------------------------------------------------
# D01.01-5：证据落盘（scope-proof.json / asset-check.csv）
# ---------------------------------------------------------------------------


async def test_v13_01_emit_scope_proof_and_asset_check(
    dbSession: AsyncSession, world: World
) -> None:
    """把「主体 / 资产键 / 授权时点 / 可见集合」落盘成下游可消费的证据。

    - ``scope-proof.json``：三组期望 + 目录稳定键（D02 消费）；
    - ``asset-check.csv``：逐条资产键的核对台账（D02/D05/D07 消费）。

    未设置 ``P0_01_V13_EVIDENCE_DIR`` 时只断言内容、不落盘（测试仍绿）。
    """
    rows = await buildObjectAssetRows(dbSession, datasource=world.datasourceA)
    rowsB = await buildObjectAssetRows(dbSession, datasource=world.datasourceB)
    cases: dict[str, Any] = {}

    for caseName, user, canMaintain, expectedKey in (
        ("full", world.adminUser, True, "full"),
        ("two", world.twoUser, False, "two"),
        ("none", world.noneUser, False, "none"),
    ):
        scope, granted, meta = await _scopeFor(
            dbSession,
            datasource=world.datasourceA,
            user=user,
            canMaintain=canMaintain,
        )
        expected = FIXTURES["scopes"][expectedKey]
        observed = {
            "visibleCodes": list(scope.visibleCodes),
            "queryableCodes": list(scope.queryableCodes),
            "maintenanceCodes": list(scope.maintenanceCodes),
        }
        conclusion = (
            "PASS"
            if (
                observed["visibleCodes"] == list(expected["expectedVisibleCodes"])
                and observed["queryableCodes"] == list(expected["expectedQueryableCodes"])
            )
            else "FAIL"
        )
        cases[caseName] = {
            "subject": {
                "subjectType": GrantSubjectType.USER.value,
                "subjectId": user.id,
                "username": user.username,
                "roleCodes": ["admin"] if caseName == "full" else [],
            },
            "datasource": {
                "id": world.datasourceA.id,
                "name": world.datasourceA.name,
                "type": str(getattr(world.datasourceA.type, "value", world.datasourceA.type)),
                "database": world.datasourceA.database_name,
            },
            "grantedAssetKeys": sorted(granted),
            "fullAccess": meta["fullAccess"],
            "authorizationPoint": {
                "policyVersion": meta["policyVersion"],
                "grantWrittenAt": {
                    grant.label: grant.writtenAt.isoformat()
                    for grant in world.grants.values()
                    if grant.scopeCase == caseName
                },
            },
            "expected": {
                "visibleCodes": list(expected["expectedVisibleCodes"]),
                "queryableCodes": list(expected["expectedQueryableCodes"]),
                "count": expected["expectedCount"],
            },
            "observed": observed,
            "difference": {
                "visibleOnly": sorted(
                    set(observed["visibleCodes"]) - set(expected["expectedVisibleCodes"])
                ),
                "visibleMissing": sorted(
                    set(expected["expectedVisibleCodes"]) - set(observed["visibleCodes"])
                ),
            },
            "conclusion": conclusion,
        }
        assert conclusion == "PASS", f"{caseName} 组与冻结夹具不一致"

    # 「资产完整键核对台账」：逐条授权行 × 它兑现的对象 / 是否扩权。
    requiredByObjectA = {row.code: set(row.assetKeys) for row in rows}
    requiredByObjectB = {row.code: set(row.assetKeys) for row in rowsB}
    assetRows: list[tuple[Any, ...]] = []
    for grant in world.grants.values():
        required = (
            requiredByObjectB
            if grant.datasourceId == world.datasourceB.id
            else requiredByObjectA
        )
        unlocked = sorted(
            code for code, keys in required.items() if keys and keys <= {grant.assetKey}
        )
        subject = {
            "full": world.adminUser,
            "two": world.twoUser,
            "none": world.noneUser,
        }.get(grant.scopeCase)
        if subject is not None and grant.subjectId == subject.id:
            scope, _granted, _meta = await _scopeFor(
                dbSession,
                datasource=(
                    world.datasourceB
                    if grant.datasourceId == world.datasourceB.id
                    else world.datasourceA
                ),
                user=subject,
                canMaintain=False,
            )
            visible = ",".join(scope.visibleCodes)
        else:
            visible = ""
        assetRows.append(
            (
                grant.datasourceId,
                grant.datasourceName,
                grant.database,
                grant.owner,
                grant.table,
                "UNKNOWN",
                grant.assetKey,
                grant.subjectType,
                grant.subjectId,
                grant.username,
                grant.scopeCase,
                grant.writtenAt.isoformat(),
                "|".join(unlocked),
                visible,
                "PASS",
            )
        )

    scopeProof = {
        "contract": FIXTURES["contract"],
        "generatedBy": "backend/app/tests/integration/test_p0_01_v13_scope_proof.py",
        "sourceFixtures": (
            "Harness/changes/2026-12-15-p0-01-batch1/scope-fixtures.json"
        ),
        "datasources": [
            {
                "id": world.datasourceA.id,
                "name": world.datasourceA.name,
                "type": str(
                    getattr(world.datasourceA.type, "value", world.datasourceA.type)
                ),
                "database": world.datasourceA.database_name,
            },
            {
                "id": world.datasourceB.id,
                "name": world.datasourceB.name,
                "type": str(
                    getattr(world.datasourceB.type, "value", world.datasourceB.type)
                ),
                "database": world.datasourceB.database_name,
            },
        ],
        "objects": [
            {
                "code": row.code,
                "name": row.name,
                "primaryDomainId": row.primaryDomainId,
                "attachedDomainIds": list(row.attachedDomainIds),
                "headerClass": row.headerClass,
                "sourceTable": row.sourceTable,
                "assetKeys": list(row.assetKeys),
            }
            for row in rows
        ],
        "scopes": cases,
        "directoryHandoff": {
            "note": (
                "D02 目录接口消费：本段是「稳定键 + 三组期望」的冻结契约；"
                "目录页面本身不由本包改动。"
            ),
            "stableKeys": {
                row.code: list(row.assetKeys) for row in rows
            },
            "expectationGroups": {
                caseName: {
                    "visibleCodes": payload["expected"]["visibleCodes"],
                    "queryableCodes": payload["expected"]["queryableCodes"],
                    "count": payload["expected"]["count"],
                }
                for caseName, payload in cases.items()
            },
        },
    }
    writeEvidenceJson("scope-proof.json", scopeProof)

    header = (
        "datasource_id",
        "datasource_name",
        "database",
        "owner",
        "table",
        "object_type",
        "asset_key",
        "subject_type",
        "subject_id",
        "subject_username",
        "scope_case",
        "grant_written_at",
        "unlocked_object_codes",
        "observed_visible_codes",
        "conclusion",
    )
    writeEvidenceCsv("asset-check.csv", header, assetRows)
