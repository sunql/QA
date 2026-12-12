"""数据源资产目录（schema_cache → 结构化资产键索引）。

## 作用

``schema_cache`` 是仓内**唯一**的「某数据源有哪些物理对象」事实源（按
``(datasource_id, schema_name)`` 分行；Oracle 一个 owner 一行）。本模块把它
折成**结构化资产目录**，供三处使用：

1. **授权写入**（``data_permission_grant_service``）：把操作员输入的表名解析成
   唯一的结构化资产 ⇒ 消除「裸名歧义」（同名表跨 owner）。
2. **执行守卫**（``data_access_guard``）：把 SQL 引用解析成资产后逐个核对。
3. **存量迁移**（``scripts/p0_01_asset_key_backfill.py``）：把旧裸名授权行
   转换（唯一匹配）或标记为待认领（零匹配 / 多匹配）。

## 名字口径（关键）

目录里的名字是**数据库里的字面拼写**（PG 小写、Oracle 大写；PG 加引号建的
混合大小写原样保留）。SQL 引用则可能是：

- **未加引号** ⇒ 数据库按方言折叠（PG/MySQL→小写、Oracle→大写）后解析；
- **加引号** ⇒ 原样解析。

⇒ 因此**引用侧先折叠、目录侧不折叠**，两侧都是「数据库实际解析出的名字」，
比较就是字面相等。（折叠由 ``data_asset_key.foldIdentifier`` 完成。）

## owner 口径

- Oracle：``schema_cache.schema_name`` 即 owner 命名空间（``THBI``/``ZJTH``），
  行内 ``owner`` 字段同值；
- PG/MySQL：``schema_cache.schema_name`` 恒为 ``''``，真实 schema 落在行内
  ``owner`` 字段（PG=``table_schema``、MySQL=``DATABASE()``）。

⇒ 目录 owner = 行内 ``owner``（缺省回退到 ``schema_name``）。

## 对象类型

数据字典（``ALL_TAB_COLUMNS`` / ``information_schema.columns``）**不区分表与
视图** ⇒ 目录默认 ``UNKNOWN``。授权侧与引用侧同取 ``UNKNOWN`` ⇒ 口径一致
（不会出现「授权按 TABLE、引用按 VIEW」而误拒/误放）。行内若带
``object_type`` 字段（未来内省扩展）则按其取值。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import SchemaCache
from app.services.data_asset_key import AssetKey, OBJECT_TYPE_UNKNOWN
from app.services.schema_data_sanitize import sanitizeSchemaData

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CatalogEntry:
    """目录里的一个物理对象。

    Attributes:
        owner: Schema / Owner（字面拼写）。
        name: 对象名（字面拼写）。
        objectType: ``TABLE`` / ``VIEW`` / ``UNKNOWN``。
        columns: 列名集合（大写归一后比较 —— 列名在三种方言下都不敏感）。
    """

    owner: str
    name: str
    objectType: str = OBJECT_TYPE_UNKNOWN
    columns: frozenset[str] = frozenset()


@dataclass(frozen=True)
class AssetCatalog:
    """某数据源的结构化资产目录（不可变）。"""

    datasourceId: int
    #: 对象名（字面） → 目录条目（同名跨 owner 时有多个）
    byName: dict[str, tuple[CatalogEntry, ...]] = field(default_factory=dict)
    #: 目录里出现过的全部 owner（字面）
    owners: frozenset[str] = frozenset()
    #: 视图名 → 其依赖的基表（对象名）。视图本身也可被授权，但**读取视图会读到
    #: 其基表** ⇒ 授权视图时必须同时核对基表（否则视图成为越权通道）。
    viewDependencies: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def entriesForName(self, name: str) -> tuple[CatalogEntry, ...]:
        """按**字面**对象名取候选条目（同名跨 owner ⇒ 多个）。"""
        return self.byName.get(name, ())

    @property
    def isEmpty(self) -> bool:
        """目录是否为空（没有内省过任何对象）。

        空目录 ⇒ **无权威目录** ⇒ 无法判断 SQL 引用的是哪张表 ⇒ 受控失败
        （503），不是放行。
        """
        return not self.byName

    def baseTablesOfView(self, name: str) -> tuple[str, ...] | None:
        """视图依赖的基表名；不是视图 ⇒ ``None``。"""
        return self.viewDependencies.get(name)

    def entriesFor(self, name: str, owner: str | None) -> tuple[CatalogEntry, ...]:
        """按 (名字, owner) 取条目。``owner=None`` ⇒ 只按名字取全部候选。"""
        candidates = self.entriesForName(name)
        if owner is None:
            return candidates
        return tuple(entry for entry in candidates if entry.owner == owner)

    def resolve(
        self,
        name: str,
        *,
        owner: str | None = None,
        defaultOwners: tuple[str, ...] = (),
    ) -> CatalogEntry | None:
        """解析成**唯一**目录条目。

        解析顺序：

        1. 指定了 owner ⇒ 只在该 owner 下找；命中即返回；
        2. 未指定 owner ⇒ 先按 ``defaultOwners``（连接身份所在 owner）消歧；
        3. 仍不唯一 ⇒ ``None``（**歧义 ⇒ 待认领**，绝不"随便挑一个"）。
        """
        if owner is not None:
            matched = self.entriesFor(name, owner)
            return matched[0] if len(matched) == 1 else None
        candidates = self.entriesForName(name)
        if not candidates:
            return None
        if len(candidates) == 1:
            return candidates[0]
        for candidate in defaultOwners:
            for entry in candidates:
                if entry.owner == candidate:
                    return entry
        return None

    def distinctOwnersFor(self, name: str) -> frozenset[str]:
        """某名字在目录里出现过的 owner 集合（歧义判定用）。"""
        return frozenset(entry.owner for entry in self.entriesForName(name))


def buildAssetCatalog(
    schemaRows: list[SchemaCache], *, datasourceId: int
) -> AssetCatalog:
    """``schema_cache`` 行 → 资产目录。

    Args:
        schemaRows: 该数据源的**全部** ``schema_cache`` 行（多 owner 行都要传）。
        datasourceId: 数据源 id。
    """
    index: dict[str, list[CatalogEntry]] = {}
    owners: set[str] = set()

    for row in schemaRows:
        schemaName = row.schema_name or ""
        for table in sanitizeSchemaData(row.schema_data or []):
            name = table.get("table_name")
            if not isinstance(name, str) or not name:
                continue
            rawOwner = table.get("owner")
            owner = rawOwner if isinstance(rawOwner, str) and rawOwner else schemaName
            rawType = table.get("object_type")
            objectType = rawType if isinstance(rawType, str) and rawType else OBJECT_TYPE_UNKNOWN
            columns = frozenset(
                str(column.get("column_name")).upper()
                for column in table.get("columns", [])
                if isinstance(column, dict) and column.get("column_name")
            )
            entry = CatalogEntry(
                owner=owner,
                name=name,
                objectType=objectType,
                columns=columns,
            )
            owners.add(owner)
            index.setdefault(name, []).append(entry)

    return AssetCatalog(
        datasourceId=datasourceId,
        byName={key: tuple(values) for key, values in index.items()},
        owners=frozenset(owners),
    )


async def loadDatasourceAssetCatalog(
    session: AsyncSession, *, datasourceId: int
) -> AssetCatalog:
    """读该数据源的 ``schema_cache`` 全部行 → 资产目录。

    读失败 ⇒ 由调用方捕获并转成受控错误（**不**静默放行）。
    """
    rows = (
        await session.execute(
            select(SchemaCache).where(SchemaCache.datasource_id == datasourceId)
        )
    ).scalars().all()
    catalog = buildAssetCatalog(list(rows), datasourceId=datasourceId)
    logger.debug(
        "加载资产目录 ds=%s 行数=%d 对象数=%d",
        datasourceId,
        len(rows),
        len(catalog.byName),
    )
    return catalog


def defaultOwnerFor(
    *,
    dialect: str,
    username: str,
    database: str,
    catalog: AssetCatalog,
) -> tuple[str, ...]:
    """数据源连接身份所在 owner（未加引号引用的消歧候选，按优先级）。

    - Oracle：连接用户所在 schema（``UPPER(username)``）—— Oracle 未加引号的
      标识符解析到**当前用户**的 schema；
    - MySQL：``DATABASE()`` 即库名；
    - PG：``CURRENT_SCHEMA()`` 惯例为 ``public``；若目录里只有一个 owner，
      以它为准（内省缓存只覆盖当前 schema 时这是准确值）。
    """
    if dialect == "oracle":
        return (username.strip().upper(),) if username.strip() else ()
    if dialect == "mysql":
        return (database,) if database else ()
    if len(catalog.owners) == 1:
        return tuple(catalog.owners)
    return ("public",)


def catalogEntryToAssetKey(
    entry: CatalogEntry, *, datasourceId: int, database: str = ""
) -> AssetKey:
    """目录条目 → 资产键。"""
    return AssetKey(
        datasourceId=datasourceId,
        database=database,
        owner=entry.owner,
        objectType=entry.objectType,
        name=entry.name,
    )
