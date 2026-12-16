"""D01（P0-01 · V1.3）复验与取证的**共享夹具**。

## 定位

本模块只提供**测试侧**的复用件，**不改生产代码**：

- 真实 PostgreSQL 元数据/业务表的建法（数据源、权威目录、主体、资产授权）；
- 冻结契约 ``scope-fixtures.json``（P0-01 T03）的读取；
- 证据落盘（仅当环境变量 ``P0_01_V13_EVIDENCE_DIR`` 指定时才写盘）。

## 为什么要「真实行」而不是替身

P0-01 的判定链有两层：**判定层**（``data_permission_resolver`` 出 allowed/denied）
与**执行层**（``business_db_pool.execute_read_only`` 真正连业务库）。V1.2 批次的
缺口正是「判定层已验、执行层只在 PG 验过」⇒ V13 要求把**方言编译成功**与
**真实执行**分开记账。因此本模块提供真实表的建法与真实适配器的构造入口。

## 隔离纪律

- 只在 ``qa_metadata_test*`` 库上建表（``app/tests/_pg_support.assertTestDatabase``）；
- 业务源**只读**：本模块不建业务表到任何共享业务源，只在测试库里建；
- MySQL 演示源（``qa-mysql-demo``）只跑 SELECT，不建表、不改数据。
"""

from __future__ import annotations

import csv
import json
import os
import uuid
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import DataSourceType
from app.domain.models import (
    BusinessObject,
    BusinessObjectDomain,
    DataDomain,
    DataPermissionAssetGrant,
    DataSource,
    OntologyClass,
    Organization,
    Role,
    SchemaCache,
    User,
    UserOrganization,
    UserRole,
)
from app.infrastructure.request_scope import RequestScope, resetScope, setScope
from app.services.data_asset_catalog import (
    defaultOwnerFor,
    loadDatasourceAssetCatalog,
)
from app.services.data_asset_key import (
    AssetKey,
    canonicalAssetKey,
    parseAssetKeyReference,
)

#: 冻结契约夹具（P0-01 T03 口径 ``p0-01-scope-v1``）。
SCOPE_FIXTURES_PATH = (
    Path(__file__).resolve().parents[3]
    / "Harness"
    / "changes"
    / "2026-12-15-p0-01-batch1"
    / "scope-fixtures.json"
)

#: 证据落盘目录（未设置 ⇒ 不落盘，测试只做断言）。
EVIDENCE_DIR_ENV = "P0_01_V13_EVIDENCE_DIR"


# ---------------------------------------------------------------------------
# 通用小工具
# ---------------------------------------------------------------------------


def uniqueName(prefix: str) -> str:
    """带随机后缀的短名（避免同库内多次建夹具撞名）。"""
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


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


def writeEvidenceCsv(name: str, header: Sequence[str], rows: Iterable[Sequence[Any]]) -> Path | None:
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


def loadScopeFixtures() -> dict[str, Any]:
    """读冻结的目录可见范围夹具（``scope-fixtures.json``）。"""
    return json.loads(SCOPE_FIXTURES_PATH.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# 元数据夹具（真实 PG 行）
# ---------------------------------------------------------------------------


async def mkDatasource(
    session: AsyncSession,
    *,
    name: str,
    dsType: DataSourceType = DataSourceType.POSTGRESQL,
    database: str = "SALES",
    username: str = "APPUSER",
    host: str = "unused.invalid",
    port: int = 1521,
    tableAclEnabled: bool = True,
    assetMode: str = "asset",
    visibleRoles: str | None = None,
) -> DataSource:
    """建一个数据源行（**不建连接**）。"""
    ds = DataSource(
        name=name,
        type=dsType,
        host=host,
        port=port,
        database_name=database,
        username=username,
        password_encrypted="v13-placeholder-not-used",
        is_active=True,
        table_acl_enabled=tableAclEnabled,
        table_acl_asset_mode=assetMode,
        visible_roles=visibleRoles,
    )
    session.add(ds)
    await session.commit()
    await session.refresh(ds)
    return ds


async def seedCatalog(
    session: AsyncSession,
    *,
    datasourceId: int,
    rows: Sequence[tuple[Any, ...]],
) -> None:
    """写权威目录 ``schema_cache``。

    Args:
        rows: ``(schema_name, owner, [表, ...])``；每个 ``schema_name`` **一行**
            （``schema_cache`` 的唯一约束是 ``(datasource_id, schema_name)``）。
            表可以是裸名（``"ORDERS"``）或 ``(表名, object_type)``；
            ``object_type="VIEW"`` 的条目**没有基表依赖** ⇒ 守卫按
            「视图解析不出」fail-closed（见 ``data_permission_resolver._resolveRef``）。
    """
    grouped: dict[str, list[dict[str, Any]]] = {}
    owners: dict[str, str] = {}
    for row in rows:
        schemaName, owner, tables = row[0], row[1], row[2]
        owners.setdefault(schemaName, owner)
        bucket = grouped.setdefault(schemaName, [])
        for table in tables:
            tableName, objectType = (table, None) if isinstance(table, str) else table
            entry: dict[str, Any] = {
                "table_name": tableName,
                "owner": owner,
                "columns": [{"column_name": "ID"}],
            }
            if objectType is not None:
                entry["object_type"] = objectType
            bucket.append(entry)
    for schemaName, schemaData in grouped.items():
        session.add(
            SchemaCache(
                datasource_id=datasourceId,
                schema_name=schemaName,
                schema_data=schemaData,
                schema_version="v-v13",
            )
        )
    await session.commit()


async def mkDomain(session: AsyncSession, *, code: str, name: str | None = None) -> DataDomain:
    """建一个数据域（``business_object.primary_domain_id`` 的外键目标）。

    已存在 ⇒ 直接复用（仓内有 ``data_domain`` 种子，重复插入会撞主键）。
    """
    existing = await session.get(DataDomain, code)
    if existing is not None:
        return existing
    domain = DataDomain(code=code, name=name or code)
    session.add(domain)
    await session.commit()
    await session.refresh(domain)
    return domain


async def mkUser(
    session: AsyncSession,
    *,
    username: str | None = None,
    roleCodes: Sequence[str] = (),
    orgCodes: Sequence[str] = (),
) -> User:
    """建主体（用户 + 可选角色/组织）。"""
    user = User(username=username or uniqueName("v13-user"), display_name="v13 user")
    session.add(user)
    await session.flush()
    for roleCode in roleCodes:
        role = Role(code=roleCode, name=roleCode)
        session.add(role)
        await session.flush()
        session.add(UserRole(user_id=user.id, role_id=role.id))
    for orgCode in orgCodes:
        org = await session.get(Organization, orgCode)
        if org is None:
            org = Organization(code=orgCode, name=orgCode)
            session.add(org)
            await session.flush()
        session.add(UserOrganization(user_id=user.id, organization_id=org.id))
    await session.commit()
    await session.refresh(user)
    return user


async def mkObject(
    session: AsyncSession,
    *,
    code: str,
    name: str,
    primaryDomainId: str,
    headerClassId: int | None = None,
    attachedDomainIds: Sequence[str] = (),
) -> BusinessObject:
    """建业务对象（目录条目）。"""
    obj = BusinessObject(
        code=code,
        name=name,
        primary_domain_id=primaryDomainId,
        header_class_id=headerClassId,
    )
    session.add(obj)
    await session.flush()
    for domainId in attachedDomainIds:
        session.add(BusinessObjectDomain(bo_code=code, domain_id=domainId))
    await session.commit()
    await session.refresh(obj)
    return obj


async def mkOntologyClass(
    session: AsyncSession,
    *,
    className: str,
    sourceTable: str | None,
) -> OntologyClass:
    """建（或重定向）本体类（目录对象的头类，带源表引用）。

    仓内 ``seedHeaderOntologyClasses`` 每用例补种 ``Supplier`` / ``ItemMaster`` /
    ``PurchaseOrder`` / ``Receipt`` 等头类，其 ``source_table`` 是 PG 口径
    （``PORDER`` 等）。契约夹具用的是 Oracle 口径（``PURCHASE.PURCHASE_ORDER``）
    ⇒ 同名类**改写 source_table** 而不是另建同名类（唯一约束
    ``uq_ontology_class_name_version`` 不允许重名）。
    """
    existing = (
        await session.execute(
            select(OntologyClass).where(OntologyClass.class_name == className)
        )
    ).scalars().first()
    if existing is not None:
        existing.source_table = sourceTable
        await session.commit()
        await session.refresh(existing)
        return existing
    cls = OntologyClass(class_name=className, source_table=sourceTable, version=1)
    session.add(cls)
    await session.commit()
    await session.refresh(cls)
    return cls


async def resetBusinessObjects(session: AsyncSession) -> int:
    """清空业务对象目录（把目录重置为「本用例要验的那几个对象」）。

    仓内 ``seedBusinessObjects`` 每用例补种 SUPPLIER/MATERIAL/PO/GR/IQC
    ⇒ 目录里天然有多余对象，会污染「可见 6」这类计数断言。测试库每用例 TRUNCATE
    后重建 ⇒ 这里删掉是**用例内**行为，不影响其它用例。

    Returns:
        删除的行数。
    """
    result = await session.execute(text("DELETE FROM business_object"))
    await session.commit()
    # 目录注册表是进程级缓存 ⇒ 删完必须失效，否则读到旧快照。
    from app.services.business_object_registry import businessObjectRegistry

    businessObjectRegistry.invalidate()
    return int(result.rowcount or 0)


def assetKeyOf(
    *,
    datasourceId: int,
    database: str,
    owner: str,
    name: str,
    objectType: str = "UNKNOWN",
) -> str:
    """完整资产键规范串（与 ``canonicalAssetKey`` 同口径）。"""
    return canonicalAssetKey(
        AssetKey(
            datasourceId=datasourceId,
            database=database,
            owner=owner,
            objectType=objectType,
            name=name,
        )
    )


async def grantAsset(
    session: AsyncSession,
    *,
    datasourceId: int,
    subjectType: str,
    subjectId: int,
    owner: str,
    name: str,
    database: str = "SALES",
    objectType: str = "UNKNOWN",
    rowPredicate: dict[str, Any] | None = None,
    allowedColumns: list[str] | None = None,
    maskedColumns: list[dict[str, Any]] | None = None,
) -> str:
    """写一条结构化资产授权，返回其资产键。"""
    key = assetKeyOf(
        datasourceId=datasourceId,
        database=database,
        owner=owner,
        name=name,
        objectType=objectType,
    )
    session.add(
        DataPermissionAssetGrant(
            subject_type=subjectType,
            subject_id=subjectId,
            datasource_id=datasourceId,
            asset_key=key,
            object_type=objectType,
            owner_name=owner,
            object_name=name,
            row_predicate=rowPredicate,
            allowed_columns=allowedColumns,
            masked_columns=maskedColumns,
        )
    )
    await session.commit()
    return key


async def grantFullTable(
    session: AsyncSession,
    *,
    datasourceId: int,
    subjectType: str,
    subjectId: int,
) -> None:
    """写一条**全表**授权（``asset_key IS NULL`` ⇒ ``fullAccess=True``）。"""
    session.add(
        DataPermissionAssetGrant(
            subject_type=subjectType,
            subject_id=subjectId,
            datasource_id=datasourceId,
            asset_key=None,
            object_type="UNKNOWN",
            owner_name="",
            object_name="",
        )
    )
    await session.commit()


@contextmanager
def userScope(
    *,
    userId: int | None,
    username: str = "",
    datasourceId: int | None = None,
    roleCodes: Sequence[str] = (),
    roleIds: Sequence[int] = (),
    organizationIds: Sequence[int] = (),
    application: str = "chat",
) -> Iterator[None]:
    """模拟 HTTP 依赖写入的 user 作用域（守卫读它判定 L0/L1）。"""
    token = setScope(
        RequestScope(
            scope_kind="user",
            user_id=userId,
            role_codes=tuple(roleCodes),
            role_ids=tuple(roleIds),
            organization_ids=tuple(organizationIds),
            datasource_id=datasourceId,
            application=application,
            username=username,
        )
    )
    try:
        yield
    finally:
        resetScope(token)


# ---------------------------------------------------------------------------
# 对象 → 资产键映射（目录契约的「稳定键」推导）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ObjectScopeRow:
    """一个业务对象在**某个数据源上下文**里的授权映射。"""

    code: str
    name: str
    primaryDomainId: str
    attachedDomainIds: tuple[str, ...]
    headerClass: str | None
    sourceTable: str | None
    assetKeys: tuple[str, ...]


async def buildObjectAssetRows(
    session: AsyncSession,
    *,
    datasource: DataSource,
) -> tuple[ObjectScopeRow, ...]:
    """从**真实行**推导「业务对象 → 完整资产键」映射。

    映射链（与 ``data_permission_object_scope`` 的 docstring 同口径）：
    ``BusinessObject.header_class_id`` → ``OntologyClass.source_table``
    → 权威目录（``schema_cache``）里的物理对象 → 完整资产键。

    ⚠️ 映射是**按数据源上下文**的：``ontology_class`` 没有「类 → 数据源」绑定列，
    因此同一个 ``source_table`` 在不同数据源下解析出**不同的资产键**（database 段
    不同）。调用方（目录接口 D02）必须显式选定上下文数据源后再调用本函数 ——
    这正是「数据源交叉不扩权」得以成立的前提。
    """
    catalog = await loadDatasourceAssetCatalog(session, datasourceId=datasource.id)
    dialect = str(getattr(datasource.type, "value", datasource.type))
    defaultOwners = defaultOwnerFor(
        dialect=dialect,
        username=datasource.username,
        database=datasource.database_name,
        catalog=catalog,
    )
    classes = {
        cls.id: cls
        for cls in (await session.execute(select(OntologyClass))).scalars().all()
    }
    attachedRows = (
        await session.execute(select(BusinessObjectDomain))
    ).scalars().all()
    attachedByCode: dict[str, list[str]] = {}
    for row in attachedRows:
        attachedByCode.setdefault(row.bo_code, []).append(row.domain_id)

    rows: list[ObjectScopeRow] = []
    objects = (
        await session.execute(select(BusinessObject).order_by(BusinessObject.code))
    ).scalars().all()
    for obj in objects:
        headerClass = classes.get(obj.header_class_id) if obj.header_class_id else None
        sourceTable = headerClass.source_table if headerClass is not None else None
        keys: list[str] = []
        if sourceTable:
            ref = parseAssetKeyReference(sourceTable, dialect=dialect)
            if ref is not None:
                entry = catalog.resolve(
                    ref.name, owner=ref.owner or None, defaultOwners=defaultOwners
                )
                if entry is not None:
                    keys.append(
                        assetKeyOf(
                            datasourceId=datasource.id,
                            database=datasource.database_name,
                            owner=entry.owner,
                            name=entry.name,
                            objectType=entry.objectType,
                        )
                    )
        rows.append(
            ObjectScopeRow(
                code=obj.code,
                name=obj.name,
                primaryDomainId=obj.primary_domain_id,
                attachedDomainIds=tuple(sorted(attachedByCode.get(obj.code, ()))),
                headerClass=headerClass.class_name if headerClass is not None else None,
                sourceTable=sourceTable,
                assetKeys=tuple(keys),
            )
        )
    return tuple(rows)


def objectAssetKeyMap(rows: Sequence[ObjectScopeRow]) -> Mapping[str, frozenset[str]]:
    """``ObjectScopeRow`` 序列 → ``deriveObjectScope`` 需要的映射。"""
    return {row.code: frozenset(row.assetKeys) for row in rows}


# ---------------------------------------------------------------------------
# 真实业务表（PG）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BusinessTable:
    """真实业务表的位置与规模（PG）。"""

    schema: str
    table: str
    qualified: str
    columns: tuple[str, ...]
    rowCount: int


async def createBusinessTable(
    session: AsyncSession,
    *,
    columns: Sequence[tuple[str, str]],
    rows: Sequence[tuple[Any, ...]],
    columnNames: Sequence[str],
    schemaName: str | None = None,
    tableName: str | None = None,
) -> BusinessTable:
    """在**测试库**里建一张真实业务表并插入真实行。

    ⚠️ 只在测试库建（``dbSession`` 指向 ``qa_metadata_test*``）；测试结束由调用方
    ``DROP SCHEMA ... CASCADE``。

    Args:
        schemaName: 物理 schema 名（默认随机）。**必须与权威目录里的 owner 一致**
            —— 目录的 owner 段就是物理 schema（PG），不一致 ⇒ 引用解析不出。
        tableName: 物理表名（默认随机）。
    """
    schema = schemaName or f"v13_{uuid.uuid4().hex[:8]}"
    table = tableName or f"t_{uuid.uuid4().hex[:6]}"
    columnDefs = ", ".join(f"{name} {sqlType}" for name, sqlType in columns)
    await session.execute(text(f'CREATE SCHEMA "{schema}"'))
    await session.execute(text(f'CREATE TABLE "{schema}"."{table}" ({columnDefs})'))
    await session.commit()
    businessTable = BusinessTable(
        schema=schema,
        table=table,
        qualified=f"{schema}.{table}",
        columns=tuple(columnNames),
        rowCount=len(rows),
    )
    if rows:
        await insertBusinessRows(
            session, table=businessTable, columnNames=columnNames, rows=rows
        )
    return businessTable


async def dropBusinessTable(session: AsyncSession, table: BusinessTable) -> None:
    """删掉真实业务表（幂等；失败不掩盖用例结论）。"""
    try:
        await session.rollback()
        await session.execute(text(f'DROP SCHEMA IF EXISTS "{table.schema}" CASCADE'))
        await session.commit()
    except Exception:  # noqa: BLE001 - 清理失败只记录，不影响结论
        await session.rollback()


async def insertBusinessRows(
    session: AsyncSession,
    *,
    table: BusinessTable,
    columnNames: Sequence[str],
    rows: Sequence[tuple[Any, ...]],
) -> None:
    """往真实业务表补行（多行插入）。"""
    columnsSql = ", ".join(f'"{name}"' for name in columnNames)
    placeholders = ", ".join(f":c{index}" for index in range(len(columnNames)))
    statement = text(
        f'INSERT INTO "{table.schema}"."{table.table}" ({columnsSql}) VALUES ({placeholders})'
    )
    for row in rows:
        await session.execute(
            statement, {f"c{index}": value for index, value in enumerate(row)}
        )
    await session.commit()
