"""D01 · V1.4 角色快照的**共享支撑**（A01 / D02 的夹具输入来源）。

## 本模块提供什么

1. **两组织 × 三角色**的隔离副本世界（真实 PostgreSQL 行）：
   - 两个 Oracle 口径数据源（``THBI`` / ``THBI2``）⇒ **同名对象**分属两个组织；
   - 两个组织（``ORG_A`` / ``ORG_B``）；
   - 三个权限档位（profile）：
     - ``full``    —— 管理员（``admin`` 角色 ⇒ 全表 + 维护）；
     - ``partial`` —— 有限授权（PO + PO_LINE）；
     - ``none``    —— 无授权；
   - 三类授权主体（``USER`` / ``ROLE`` / ``ORGANIZATION``）各至少出现一次 ⇒
     **解析来源**（哪条授权行兑现了哪个对象）可被逐条观测。
2. **解析来源**的取证口径：每个资产键 → 兑现它的主体类型集合。
3. 证据落盘（仅当环境变量 ``V14_D01_EVIDENCE_DIR`` 指定时才写盘）。

## 为什么角色码按组织分叉

角色码在本仓是**全局唯一**（``roles.code`` UNIQUE），而角色授权
（``subject_type=ROLE``）按 ``role_id`` 生效 ⇒ **同一个角色码被两个组织共用时，
一个组织的授权会落到另一个组织的成员身上**。

本包要证明的是「组织 A 的主体看不到组织 B 的对象」，所以角色码必须
**按组织分叉**（``v14_buyer_a`` / ``v14_buyer_b``）。档位（profile）是
「权限语义」上的三档，与具体角色码解耦 —— 下游（D02）按 **profile** 消费。

⚠️ ``admin`` 是**例外且刻意如此**：``admin`` 角色码触发全局旁路
（``data_permission_asset_service.resolveEffectiveAssets``），本就与组织无关
⇒ 两个组织的 ``full`` 档都看到全量。这是**既有设计**，不是本包的缺陷。

## 隔离纪律

- 只在 ``qa_metadata_test*`` 库上建行（夹具会 TRUNCATE 全库）；
- 业务源**只读**：本模块只建元数据库行，不连任何业务库；
- 证据目录里的业务正文**脱敏**（见 ``redactOwnerCode``）。

复用（不重建）：``app.tests._p001_v13_support`` 的
``mkDatasource`` / ``seedCatalog`` / ``mkObject`` / ``mkOntologyClass`` /
``grantAsset`` / ``buildObjectAssetRows`` / ``objectAssetKeyMap`` /
``resetBusinessObjects``；以及生产口径的
``resolveEffectiveAssets`` / ``deriveObjectScope``。
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import DataSourceType, GrantSubjectType
from app.domain.models import (
    DataSource,
    Organization,
    Role,
    User,
    UserOrganization,
    UserRole,
)
from app.services.data_permission_asset_service import resolveEffectiveAssets
from app.services.data_permission_object_scope import (
    DirectoryObject,
    ObjectScopeResult,
    deriveObjectScope,
)
from app.tests._p001_v13_support import (
    buildObjectAssetRows,
    grantAsset,
    mkDatasource,
    mkObject,
    mkOntologyClass,
    objectAssetKeyMap,
    resetBusinessObjects,
    seedCatalog,
)

#: 证据落盘目录（未设置 ⇒ 不落盘，测试只做断言）。
EVIDENCE_DIR_ENV = "V14_D01_EVIDENCE_DIR"

#: 两个数据源别名（同名对象分属两个组织 ⇒ 跨源同名不扩权的反证基础）。
DATASOURCE_A = "v14-d01-thbi-a"
DATASOURCE_B = "v14-d01-thbi-b"

#: 两个组织的 code。
ORG_A = "V14_ORG_A"
ORG_B = "V14_ORG_B"

#: 三个权限档位（下游按 **profile** 消费，不按角色码）。
PROFILE_FULL = "full"
PROFILE_PARTIAL = "partial"
PROFILE_NONE = "none"
PROFILES = (PROFILE_FULL, PROFILE_PARTIAL, PROFILE_NONE)

#: 档位 → 各组织的角色码（``full`` 档用全局 ``admin`` ⇒ 天然全量）。
PROFILE_ROLE_CODES: dict[str, dict[str, tuple[str, ...]]] = {
    PROFILE_FULL: {ORG_A: ("admin",), ORG_B: ("admin",)},
    PROFILE_PARTIAL: {ORG_A: ("v14_buyer_a",), ORG_B: ("v14_buyer_b",)},
    PROFILE_NONE: {ORG_A: ("v14_viewer_a",), ORG_B: ("v14_viewer_b",)},
}

#: 六个业务对象（与冻结契约 ``p0-01-scope-v1`` 的六个 code 一致）。
#: ``sourceTable`` 为 Oracle 口径的 ``OWNER.TABLE``。
OBJECT_SPECS: tuple[tuple[str, str, str, str | None], ...] = (
    # (code, name, primaryDomainId, headerClass)
    ("PO", "采购订单", "PROCUREMENT", "PurchaseOrder"),
    ("PO_LINE", "采购订单明细", "PROCUREMENT", "PurchaseOrderLine"),
    ("MATERIAL", "物料", "PROCUREMENT", "ItemMaster"),
    ("GR", "到货", "PROCUREMENT", "Receipt"),
    ("SUPPLIER", "供应商", "PROCUREMENT", "Supplier"),
    ("NCR", "质量异常", "QUALITY", None),
)

#: 类 → 源表（Oracle 口径）。
CLASS_SOURCE_TABLES: dict[str, str] = {
    "PurchaseOrder": "PURCHASE.PURCHASE_ORDER",
    "PurchaseOrderLine": "PURCHASE.PURCHASE_ORDER_LINES",
    "ItemMaster": "PURCHASE.ITEM_MASTER",
    "Receipt": "PURCHASE.GOODS_RECEIPT",
    "Supplier": "PURCHASE.SUPPLIER",
}

#: ``partial`` 档兑现的两个对象（其余对象不授权 ⇒ 不可见）。
PARTIAL_CODES = ("PO", "PO_LINE")

#: 同名异 Owner 的负例：``FINANCE.PURCHASE_ORDER`` 与 ``PURCHASE.PURCHASE_ORDER``
#: **同名**但 owner 不同 ⇒ 授权前者**不得**兑现任何对象。
SAME_NAME_OTHER_OWNER = ("FINANCE", "PURCHASE_ORDER")


# ---------------------------------------------------------------------------
# 通用小工具
# ---------------------------------------------------------------------------


def evidenceDir() -> Path | None:
    """证据目录（未配置 ⇒ ``None`` ⇒ 不落盘）。"""
    raw = os.environ.get(EVIDENCE_DIR_ENV, "").strip()
    if not raw:
        return None
    path = Path(raw)
    path.mkdir(parents=True, exist_ok=True)
    return path


def writeEvidenceJson(name: str, payload: Any) -> Path | None:
    """把 JSON 证据写进证据目录（未配置目录 ⇒ 跳过）。"""
    directory = evidenceDir()
    if directory is None:
        return None
    target = directory / name
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    return target


def writeEvidenceCsv(
    name: str, header: Sequence[str], rows: Sequence[Sequence[Any]]
) -> Path | None:
    """把 CSV 证据写进证据目录（未配置目录 ⇒ 跳过）。"""
    directory = evidenceDir()
    if directory is None:
        return None
    target = directory / name
    with target.open("w", encoding="utf-8", newline="") as handle:
        # lineterminator="\n"：默认的 "\r\n" 会被 git diff --check 判成行尾空白。
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(list(header))
        for row in rows:
            writer.writerow(list(row))
    return target


def redactOwnerCode(raw: str) -> str:
    """owner code → 脱敏串（稳定、可对账、不暴露组织名）。

    同一输入恒得同一输出（SHA-256 前 8 位）⇒ 跨行可对账，但不可反推组织。
    """
    text = (raw or "").strip()
    if not text:
        return ""
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]
    return f"ORG#{digest}"


def pseudonym(prefix: str, raw: str) -> str:
    """任意标识 → 稳定假名（``<prefix>-<8 位哈希>``）。"""
    digest = hashlib.sha256((raw or "").encode("utf-8")).hexdigest()[:8]
    return f"{prefix}-{digest}"


# ---------------------------------------------------------------------------
# 组织 / 角色 / 用户（幂等：已存在则复用）
# ---------------------------------------------------------------------------


async def mkOrganization(session: AsyncSession, code: str) -> Organization:
    """建（或复用）一个组织。

    ⚠️ ``organizations`` 的主键是自增 ``id``，``code`` 只是 UNIQUE 列 ⇒
    按主键查（``session.get``）永远查不到 ⇒ 必须按 ``code`` 显式查。
    """
    existing = (
        await session.execute(select(Organization).where(Organization.code == code))
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    org = Organization(code=code, name=code)
    session.add(org)
    await session.commit()
    await session.refresh(org)
    return org


async def mkRole(session: AsyncSession, code: str) -> Role:
    """建（或复用）一个角色。"""
    existing = (
        await session.execute(select(Role).where(Role.code == code))
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    role = Role(code=code, name=code)
    session.add(role)
    await session.commit()
    await session.refresh(role)
    return role


async def mkUser(
    session: AsyncSession,
    *,
    username: str,
    roleCodes: Sequence[str] = (),
    orgCodes: Sequence[str] = (),
) -> User:
    """建（或复用）一个主体，并授予角色 / 组织归属。"""
    existing = (
        await session.execute(select(User).where(User.username == username))
    ).scalar_one_or_none()
    if existing is None:
        user = User(username=username, display_name=username, enabled=True)
        session.add(user)
        await session.commit()
        await session.refresh(user)
    else:
        user = existing

    for roleCode in roleCodes:
        role = await mkRole(session, roleCode)
        link = (
            await session.execute(
                select(UserRole).where(
                    UserRole.user_id == user.id, UserRole.role_id == role.id
                )
            )
        ).scalar_one_or_none()
        if link is None:
            session.add(UserRole(user_id=user.id, role_id=role.id))
    for orgCode in orgCodes:
        org = await mkOrganization(session, orgCode)
        link = (
            await session.execute(
                select(UserOrganization).where(
                    UserOrganization.user_id == user.id,
                    UserOrganization.organization_id == org.id,
                )
            )
        ).scalar_one_or_none()
        if link is None:
            session.add(UserOrganization(user_id=user.id, organization_id=org.id))
    await session.commit()
    await session.refresh(user)
    return user


# ---------------------------------------------------------------------------
# 世界（隔离副本）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GrantRecord:
    """一条**授权行**的台账记录（解析来源取证用）。"""

    label: str
    subjectType: str
    subjectId: int
    subjectLabel: str
    datasourceId: int
    datasourceName: str
    database: str
    owner: str
    table: str
    assetKey: str
    writtenAt: str


@dataclass(frozen=True)
class World:
    """角色快照世界（全部真实行）。"""

    datasourceA: DataSource
    datasourceB: DataSource
    orgA: Organization
    orgB: Organization
    users: dict[tuple[str, str], User] = field(default_factory=dict)
    grants: tuple[GrantRecord, ...] = ()


async def seedSnapshotWorld(session: AsyncSession) -> World:
    """建出「两组织 × 三角色 × 同名对象」的隔离副本。

    授权矩阵（每个组织的 ``partial`` 档三行 ⇒ 三类主体各出现一次）：

    ==============  ===============  ===================  ================
    主体           授权来源          兑现对象              解析来源
    ==============  ===============  ===================  ================
    A / partial    USER              PO                    USER
    A / partial    ROLE              PO_LINE               ROLE
    A / partial    ORGANIZATION      PO                    ORGANIZATION
    B / partial    USER              PO                    USER
    B / partial    ROLE              PO_LINE               ROLE
    B / partial    ORGANIZATION      PO                    ORGANIZATION
    ==============  ===============  ===================  ================

    ⇒ ``PO`` 由 **USER + ORGANIZATION 两个主体共同兑现**（解析来源是**并集**），
    ``PO_LINE`` 由 ROLE 兑现 ⇒ ``partial`` 档**可见 2 个**（PO / PO_LINE），
    与 V1.3 冻结契约的 ``two`` 组（2 个）**逐字对齐** ⇒ 下游 D02 的 6/2/0 期望
    可直接沿用。

    另外每个 partial 主体还持有一条 **同名异 Owner** 授权
    （``FINANCE.PURCHASE_ORDER``）⇒ 该键**不兑现任何对象**（负例）。

    ⚠️ ``none`` 档主体**刻意不入任何组织、也不持任何角色**：
    组织授权对该组织的**全体成员**生效（三主体并集）⇒ 若把 none 档主体放进
    有授权的组织，它会因组织授权而看到对象 ⇒ 「无权档可见 0」就不成立。
    它的语义是「**完全无授权**的主体」，这正是 fail-closed 的对照组。
    ⇒ 快照里的 ``organization`` 列是**隔离上下文**（哪个组织的授权集），
    不是主体归属；主体归属另见 ``subjectOrganizations``。
    """
    await resetBusinessObjects(session)

    classIds: dict[str, int] = {}
    for className, sourceTable in CLASS_SOURCE_TABLES.items():
        cls = await mkOntologyClass(
            session, className=className, sourceTable=sourceTable
        )
        classIds[className] = cls.id

    for code, name, domainId, className in OBJECT_SPECS:
        await mkObject(
            session,
            code=code,
            name=name,
            primaryDomainId=domainId,
            headerClassId=classIds.get(className) if className else None,
        )

    datasourceA = await mkDatasource(
        session,
        name=DATASOURCE_A,
        dsType=DataSourceType.ORACLE,
        database="THBI",
        username="APPUSER",
    )
    datasourceB = await mkDatasource(
        session,
        name=DATASOURCE_B,
        dsType=DataSourceType.ORACLE,
        database="THBI2",
        username="APPUSER",
    )

    catalogRows = (
        (
            "PURCHASE",
            "PURCHASE",
            [
                "PURCHASE_ORDER",
                "PURCHASE_ORDER_LINES",
                "ITEM_MASTER",
                "GOODS_RECEIPT",
                "SUPPLIER",
            ],
        ),
        (SAME_NAME_OTHER_OWNER[0], SAME_NAME_OTHER_OWNER[0], [SAME_NAME_OTHER_OWNER[1]]),
    )
    for datasource in (datasourceA, datasourceB):
        await seedCatalog(
            session, datasourceId=datasource.id, rows=list(catalogRows)
        )

    orgA = await mkOrganization(session, ORG_A)
    orgB = await mkOrganization(session, ORG_B)

    users: dict[tuple[str, str], User] = {}
    grants: list[GrantRecord] = []

    for profile in PROFILES:
        for orgCode in (ORG_A, ORG_B):
            roleCodes = PROFILE_ROLE_CODES[profile][orgCode]
            username = f"v14-{profile}-{orgCode.lower()}"
            # ⚠️ none 档主体**不入组织**（见 docstring 的三主体并集说明）。
            orgCodes = () if profile == PROFILE_NONE else (orgCode,)
            user = await mkUser(
                session,
                username=username,
                roleCodes=roleCodes,
                orgCodes=orgCodes,
            )
            users[(profile, orgCode)] = user

    # partial 档：三类主体各授权一次（同组织的同一数据源上下文）。
    for orgCode, datasource, org in (
        (ORG_A, datasourceA, orgA),
        (ORG_B, datasourceB, orgB),
    ):
        user = users[(PROFILE_PARTIAL, orgCode)]
        role = await mkRole(
            session, PROFILE_ROLE_CODES[PROFILE_PARTIAL][orgCode][0]
        )
        plan = (
            ("USER", user.id, usernameOf(user), "PO"),
            ("ROLE", role.id, role.code, "PO_LINE"),
            ("ORGANIZATION", org.id, org.code, "PO"),
        )
        for subjectType, subjectId, subjectLabel, code in plan:
            owner, table = _ownerTableOf(code)
            key = await grantAsset(
                session,
                datasourceId=datasource.id,
                subjectType=subjectType,
                subjectId=subjectId,
                owner=owner,
                name=table,
                database=datasource.database_name,
            )
            grants.append(
                GrantRecord(
                    label=f"{orgCode}:{subjectType}:{code}",
                    subjectType=subjectType,
                    subjectId=subjectId,
                    subjectLabel=subjectLabel,
                    datasourceId=datasource.id,
                    datasourceName=datasource.name,
                    database=datasource.database_name,
                    owner=owner,
                    table=table,
                    assetKey=key,
                    writtenAt="",
                )
            )
        # 负例：同名异 Owner ⇒ 不兑现任何对象。
        negativeKey = await grantAsset(
            session,
            datasourceId=datasource.id,
            subjectType=GrantSubjectType.USER.value,
            subjectId=user.id,
            owner=SAME_NAME_OTHER_OWNER[0],
            name=SAME_NAME_OTHER_OWNER[1],
            database=datasource.database_name,
        )
        grants.append(
            GrantRecord(
                label=f"{orgCode}:NEGATIVE:SAME_NAME_OTHER_OWNER",
                subjectType=GrantSubjectType.USER.value,
                subjectId=user.id,
                subjectLabel=usernameOf(user),
                datasourceId=datasource.id,
                datasourceName=datasource.name,
                database=datasource.database_name,
                owner=SAME_NAME_OTHER_OWNER[0],
                table=SAME_NAME_OTHER_OWNER[1],
                assetKey=negativeKey,
                writtenAt="",
            )
        )

    return World(
        datasourceA=datasourceA,
        datasourceB=datasourceB,
        orgA=orgA,
        orgB=orgB,
        users=users,
        grants=tuple(grants),
    )


def usernameOf(user: User) -> str:
    """主体用户名。"""
    return user.username


def _ownerTableOf(code: str) -> tuple[str, str]:
    """对象 code → ``(owner, table)``（Oracle 口径）。"""
    table = {
        "PO": "PURCHASE_ORDER",
        "PO_LINE": "PURCHASE_ORDER_LINES",
        "MATERIAL": "ITEM_MASTER",
        "GR": "GOODS_RECEIPT",
        "SUPPLIER": "SUPPLIER",
    }[code]
    return "PURCHASE", table


# ---------------------------------------------------------------------------
# 范围解析（复用生产口径）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ScopeSnapshot:
    """一个主体在一个数据源上下文里的目录范围快照。"""

    visibleCodes: tuple[str, ...]
    queryableCodes: tuple[str, ...]
    maintenanceCodes: tuple[str, ...]
    grantedAssetKeys: frozenset[str]
    grantSources: dict[str, frozenset[str]]
    fullAccess: bool
    policyVersion: int


async def resolveScope(
    session: AsyncSession,
    *,
    datasource: DataSource,
    user: User,
    canMaintain: bool,
) -> ScopeSnapshot:
    """按**生产口径**解析一个主体在一个数据源上下文里的目录范围。

    复用：``resolveEffectiveAssets``（有效授权集 + 解析来源）
    + ``deriveObjectScope``（可见 / 可查 / 可维护）+ ``readVersion``（策略版本）。
    """
    from app.services.policy_version_service import readVersion

    rows = await buildObjectAssetRows(session, datasource=datasource)
    access = await resolveEffectiveAssets(
        session,
        user_id=user.id,
        datasource_id=datasource.id,
        username=user.username,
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
    scope: ObjectScopeResult = deriveObjectScope(
        objects,
        objectAssetKeys=objectAssetKeyMap(rows),
        grantedAssetKeys=access.assets,
        fullAccess=access.fullAccess,
        canMaintain=canMaintain,
    )
    return ScopeSnapshot(
        visibleCodes=scope.visibleCodes,
        queryableCodes=scope.queryableCodes,
        maintenanceCodes=scope.maintenanceCodes,
        grantedAssetKeys=access.assets,
        grantSources=dict(access.grantSources),
        fullAccess=access.fullAccess,
        policyVersion=await readVersion(session, datasourceId=datasource.id),
    )
