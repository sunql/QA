"""召回候选集的数据源过滤（2026-11-19 跨源幽灵表根治）。

设计：Harness/changes/2026-11-19-recall-datasource-filter-anchor/design.md。
ontology_class 无「类→数据源」绑定列 ⇒ 召回链全局取类，SQL 却在会话选定
数据源执行 ⇒ 登记在 A 源的物理表会在 B 源会话被召回（生产事故
main_data_supplier → ORA-00942）。本模块用 schema_cache（每数据源物理表
清单，多 owner 行）做运行时校验。三态（用户裁决）：
- 有缓存 + 有 datasourceId：硬过滤；
- datasourceId=None：不过滤（披露 no_datasource）；
- 缓存缺失/空/读失败：不过滤 fail-open（披露 no_cache）——目录缺失不把
  真实表的查询打死。
自 2026-12-09（P4 数据表权限）起，本模块另承载**召回层按授权表过滤**（纵深
第二层，``applyTableAclRecallFilter``）：用 ``data_permission_service`` 解析的
用户有效授权表集（三主体并集）收敛本体类候选集，避免把无权访问的**表名**
（``source_table``）暴露给 LLM / 召回诊断。⚠️ **本层不是安全边界**：越权执行
仍由执行层 ``data_access_guard.assertTablesAllowed`` 兜底；本层 fail-open +
三态披露（``no_datasource`` / ``acl_disabled`` / ``acl_unavailable``）。

表名归一与 schema_introspection_service._validateOntologyAgainstSchema 同口径：
裸表名 + owner 限定名并集、.upper() 大小写不敏感、空 source_table 保留。
（口径实现已收敛到共享纯函数 ``schema_table_index.buildSchemaTableIndex``，
批 6 T3 C6；本模块不再自带一份重复实现。）

⚠️ **口径差异留痕**：共享实现对「非 str 的 owner」比旧实现**更严**（不登记限定名）
—— 见 ``_tableKeys`` 的 docstring。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import DataSource, SchemaCache
from app.infrastructure.request_scope import currentScope
from app.services.data_asset_key import parseCanonicalAssetKey
from app.services.data_permission_asset_service import resolveEffectiveAssets
from app.services.data_permission_service import getDataPermissionService
from app.services.data_table_keys import normalizeTableName
from app.services.datasource_service import ensureDatasourceActive
from app.services.schema_data_sanitize import sanitizeSchemaData
from app.services.schema_table_index import buildSchemaTableIndex
from app.services.sensitive_access_gate import assetModeOf

# NOTE: brief 原文写 `from loguru import logger`，但本仓依赖清单无 loguru，
# 全仓日志口径为标准库 logging（对齐 schema_introspection_service），故改用
# stdlib logger；调用点（warning/ exc_info / %s 惰性格式化）语义不变。
logger = logging.getLogger(__name__)

#: 表级权限召回过滤的跳过原因（wire 取值与 datasourceFilterSkipped 同风格）。
TABLE_ACL_SKIP_NO_DATASOURCE = "no_datasource"
TABLE_ACL_SKIP_ACL_DISABLED = "acl_disabled"
TABLE_ACL_SKIP_ACL_UNAVAILABLE = "acl_unavailable"


def _tableKeys(schemaData: Any) -> set[str]:
    """schema_data → 可匹配表名集合（裸名 + owner 限定名，全大写）。

    ⚠️ **收敛到共享实现**（2026-12-08 批 6 T3 C6）：此前这里是仓内**第四份**
    逐字重复的表名匹配实现（漂移检测 / 首页归属 / KPI 建议各一份）⇒ 匹配规则
    一旦分叉，召回过滤与首页归属就会各说各话。

    ⚠️ **与旧实现的两处行为差异（都是「更严」方向，不是「更松」）**：

    1. **脏值跳过**：非 dict 表条目 / 非 dict 列元素 / 非 str 表名先经
       ``sanitizeSchemaData`` **跳过** ⇒ 召回过滤不再因一条脏 JSONB 行抛
       ``AttributeError``（此前 ⇒ 整条召回链 500）。与全仓「脏值跳过」约定一致。
    2. **非 str 的 ``owner`` 不再生成限定名**：旧实现对任何 truthy 的 ``owner``
       都拼 ``f"{owner}.{name}"``（``owner`` 是数字也会拼出 ``"7.T1"`` 这种
       凭空造出来的限定名）⇒ 新实现只认 str 的 owner，其余视为「无 owner」。
       ⇒ 限定名集合只会**变小**（不会凭空多出可冒名命中的名字）。
    """
    index = buildSchemaTableIndex(sanitizeSchemaData(schemaData))
    return set(index.bareNames) | set(index.qualifiedNames)


async def loadDatasourceTableSet(
    session: AsyncSession, datasourceId: int
) -> set[str] | None:
    """当前数据源的物理表名集合（多 owner 行取并集）。

    无缓存行 / 清单为空 / 读异常 ⇒ None（调用方按 fail-open 处理）；
    读失败只 warning 不阻断主链路（对齐 _getClassFilterMaxClasses 口径）。
    """
    try:
        rows = (
            await session.execute(
                select(SchemaCache).where(SchemaCache.datasource_id == datasourceId)
            )
        ).scalars().all()
    except Exception:
        logger.warning(
            "schema_cache 读取失败，跨源过滤跳过 datasourceId=%s",
            datasourceId, exc_info=True,
        )
        return None
    keys: set[str] = set()
    for row in rows:
        keys |= _tableKeys(row.schema_data or [])
    if not keys:
        # 空/缺两条分支都 fail-open（不过滤），但**必须留服务端痕迹**：
        # 否则「数据源目录缺失」只体现在用户可见的 no_cache 披露里，服务端零日志
        # ⇒ 运维看不到 fail-open 正在生效（无声降级）。
        # ⚠️ 日志只带 datasourceId，**不得**带口令/DSN。
        logger.warning(
            "schema_cache 无可用表清单，跨源过滤 fail-open "
            "rows=%d datasourceId=%s",
            len(rows), datasourceId,
        )
        return None
    return keys


def filterClassesByAuthorizedTables(
    classes: list[Any],
    allowedTables: frozenset[str] | None,
    *,
    fullAccess: bool,
) -> tuple[list[Any], list[str]]:
    """按授权表集过滤本体类，返回 (保留类, 被滤 source_table 原文列表)。

    ⚠️ **本层是纵深第二层，不是安全边界**：越权执行由执行层守卫
    (``data_access_guard.assertTablesAllowed``，接在 ``execute_read_only``
    实现体首行)兜底。这里只是提前把用户无权访问的**表名**收敛掉，避免泄漏给
    LLM / 前端召回诊断 —— 「过滤后仍在候选集里」**不等于**「已授权」。

    规则：
    - ``fullAccess=True`` ⇒ 全部放行（三主体并集里的全表授权，服务层已判好）；
    - ``allowedTables is None`` 且 ``fullAccess=False`` ⇒ 授权集**取不到**、
      无法判定 ⇒ 本函数不误杀（保留全部类），但**调用方必须**走
      ``acl_unavailable`` 披露档，不得把这当成静默全放行（披露责任在调用方）；
    - 否则按 ``normalizeTableName``（裸名 .upper()、去 owner 前缀）判定：
      命中授权集 ⇒ 保留；未命中 ⇒ 滤掉并记原文；``source_table`` 为空/脏 ⇒
      无法判定，保留（不误杀）。

    返回新列表，不改动入参。
    """
    if fullAccess or allowedTables is None:
        return list(classes), []
    kept: list[Any] = []
    dropped: list[str] = []
    for cls in classes:
        sourceTable = cls.source_table
        normalized = normalizeTableName(sourceTable)
        if normalized is None:
            kept.append(cls)  # 空/脏 source_table：无法判定，不误杀
        elif normalized in allowedTables:
            kept.append(cls)
        else:
            dropped.append(sourceTable)
    return kept, dropped


async def _loadDatasourceForTableAcl(
    session: AsyncSession | None, datasourceId: int
) -> DataSource | None:
    """读数据源行（判定 ``table_acl_enabled``）；读不到一律返回 None。

    ``None`` 由调用方统一按 ``acl_unavailable`` 披露（fail-open + 留痕）：
    数据源行不存在 / 读库失败 / session 无 ``.get``（单测假会话）都属「无法判定」，
    不能静默当成全放行。存在的源其 ``table_acl_enabled`` 由调用方判定。
    """
    getSessionGet = getattr(session, "get", None) if session is not None else None
    if getSessionGet is None:
        logger.warning(
            "召回表 ACL 过滤：session 无 get，无法读取开关 ⇒ acl_unavailable "
            "datasourceId=%s",
            datasourceId,
        )
        return None
    try:
        ds = await getSessionGet(DataSource, datasourceId)
    except Exception:
        logger.warning(
            "召回表 ACL 过滤：读取数据源失败 ⇒ acl_unavailable datasourceId=%s",
            datasourceId, exc_info=True,
        )
        return None
    if ds is None:
        logger.warning(
            "召回表 ACL 过滤：数据源行不存在 ⇒ acl_unavailable datasourceId=%s",
            datasourceId,
        )
    return ds


async def applyTableAclRecallFilter(
    session: AsyncSession | None,
    classes: list[Any],
    *,
    datasourceId: int | None,
    userId: int | None,
    username: str = "",
) -> tuple[list[Any], dict[str, Any]]:
    """按用户有效授权表集过滤候选类（纵深第二层）+ 三态披露。

    返回 (过滤后的候选类, ClassRecallInfo 披露字段 dict)，dict 恒含
    ``tableAclFiltered`` / ``tableAclSkipped`` 两键，调用方用
    ``recallInfo.model_copy(update=...)`` 与 ``datasourceFilterSkipped`` 同法合并。

    三态（fail-open + 披露；fail-closed 只在执行层）：
    - ``datasourceId=None`` ⇒ ``no_datasource``（无 ACL 域，无业务执行可能）；
    - ``table_acl_enabled=false`` ⇒ ``acl_disabled``（与上线前一致，不过滤）；
    - 授权集取不到（数据源行不存在 / 读库失败 / 身份缺失且开关打开）⇒
      ``acl_unavailable``：**跳过过滤但必须披露**，不得静默全放行。

    ``userId`` 是元数据库 ``users.id``（不是字符串用户名）。身份在开关判定
    **之后**才被需要：开关关闭时身份缺失只是 ``acl_disabled``。
    """
    disclosure: dict[str, Any] = {"tableAclFiltered": 0, "tableAclSkipped": None}
    if datasourceId is None:
        disclosure["tableAclSkipped"] = TABLE_ACL_SKIP_NO_DATASOURCE
        return list(classes), disclosure

    ds = await _loadDatasourceForTableAcl(session, datasourceId)
    if ds is None:
        disclosure["tableAclSkipped"] = TABLE_ACL_SKIP_ACL_UNAVAILABLE
        return list(classes), disclosure
    if not ds.table_acl_enabled:
        disclosure["tableAclSkipped"] = TABLE_ACL_SKIP_ACL_DISABLED
        return list(classes), disclosure
    if userId is None:
        logger.warning(
            "召回表 ACL 过滤：数据源开了开关但身份缺失 ⇒ acl_unavailable "
            "datasourceId=%s",
            datasourceId,
        )
        disclosure["tableAclSkipped"] = TABLE_ACL_SKIP_ACL_UNAVAILABLE
        return list(classes), disclosure

    # asset 模式（P0-09 T02 发现）：授权集是完整资产键，legacy 读面恒为空
    # ⇒ 旧实现会把**所有**候选类滤掉（chat 在 asset 源上直接不可用）。
    if assetModeOf(ds) == "asset":
        scope = currentScope()
        resolvedUsername = username or (scope.username if scope is not None else "")
        try:
            assetAccess = await resolveEffectiveAssets(
                session,
                user_id=userId,
                datasource_id=datasourceId,
                username=resolvedUsername,
            )
        except Exception:
            logger.warning(
                "召回表 ACL 过滤（asset）：解析资产授权失败 ⇒ acl_unavailable "
                "userId=%s datasourceId=%s",
                userId,
                datasourceId,
                exc_info=True,
            )
            disclosure["tableAclSkipped"] = TABLE_ACL_SKIP_ACL_UNAVAILABLE
            return list(classes), disclosure
        if assetAccess.fullAccess:
            return list(classes), disclosure
        kept, dropped = filterClassesByAssetKeys(classes, assetAccess.assets)
        if dropped:
            logger.warning(
                "召回候选表 ACL 过滤（asset）dropped=%d total=%d droppedTables=%s "
                "userId=%s datasourceId=%s",
                len(dropped), len(classes), dropped[:10], userId, datasourceId,
            )
        disclosure["tableAclFiltered"] = len(dropped)
        return kept, disclosure

    try:
        access = await getDataPermissionService().resolveEffective(
            session, user_id=userId, datasource_id=datasourceId
        )
    except Exception:
        logger.warning(
            "召回表 ACL 过滤：解析授权集失败 ⇒ acl_unavailable "
            "userId=%s datasourceId=%s",
            userId, datasourceId, exc_info=True,
        )
        disclosure["tableAclSkipped"] = TABLE_ACL_SKIP_ACL_UNAVAILABLE
        return list(classes), disclosure

    kept, dropped = filterClassesByAuthorizedTables(
        classes, access.tables, fullAccess=access.fullAccess,
    )
    if dropped:
        logger.warning(
            "召回候选表 ACL 过滤 dropped=%d total=%d droppedTables=%s "
            "userId=%s datasourceId=%s",
            len(dropped), len(classes), dropped[:10], userId, datasourceId,
        )
    disclosure["tableAclFiltered"] = len(dropped)
    return kept, disclosure


def filterClassesByDatasource(
    classes: list[Any], tableSet: set[str]
) -> tuple[list[Any], list[str]]:
    """按表名集合过滤候选类，返回 (保留类, 被滤 source_table 原文列表)。

    匹配键 = source_table 全文 .upper()，对 tableSet（裸名 ∪ owner 限定名并集）
    直接比对 —— 与 schema_introspection_service._validateOntologyAgainstSchema
    同口径（裸表名与 owner 限定名写法都命中，大小写不敏感）；
    source_table 为空的类保留（无法判定，不误杀）。
    返回新列表，不改动入参。
    """
    kept: list[Any] = []
    dropped: list[str] = []
    for cls in classes:
        table = cls.source_table
        if not table:
            kept.append(cls)
            continue
        if table.upper() in tableSet:
            kept.append(cls)
        else:
            dropped.append(table)
    return kept, dropped


def filterClassesByAssetKeys(
    classes: list[Any], assetKeys: frozenset[str]
) -> tuple[list[Any], list[str]]:
    """按**完整资产键**集合收敛候选类（仅召回层收窄，**不是**安全边界）。

    匹配口径：类的 ``source_table``（``OWNER.TABLE`` / ``TABLE``）与授权键的
    ``(owner, name)`` 二元组比较；两侧都 ``.upper()`` —— 授权键是数据库字面
    拼写（Oracle 大写 / PG 小写），``source_table`` 是业务元数据写法，召回层
    统一大写比较即可（执行层仍按完整键逐字段判定，不会因此放行）。

    类的 ``source_table`` 没有 owner 段时，只要任一授权键同名即保留；为空 /
    解析不出段时保留（不能判定，不误杀）。返回新列表，不改动入参。
    """
    allowedPairs: set[tuple[str, str]] = set()
    allowedNames: set[str] = set()
    for raw in assetKeys:
        key = parseCanonicalAssetKey(raw)
        if key is None:
            continue
        allowedPairs.add((key.owner.upper(), key.name.upper()))
        allowedNames.add(key.name.upper())

    kept: list[Any] = []
    dropped: list[str] = []
    for cls in classes:
        table = getattr(cls, "source_table", None)
        if not table:
            kept.append(cls)
            continue
        segments = [
            segment.strip().strip('"`[]')
            for segment in str(table).split(".")
            if segment.strip()
        ]
        if not segments:
            kept.append(cls)
            continue
        name = segments[-1].upper()
        owner = segments[-2].upper() if len(segments) >= 2 else None
        if (owner is not None and (owner, name) in allowedPairs) or (
            owner is None and name in allowedNames
        ):
            kept.append(cls)
        else:
            dropped.append(str(table))
    return kept, dropped


async def applyDatasourceRecallFilter(
    session: AsyncSession, classes: list[Any], *, datasourceId: int | None
) -> tuple[list[Any], dict[str, Any]]:
    """三态入口：返回 (过滤后的候选类, ClassRecallInfo 披露字段 dict)。

    dict 恒含 datasourceFiltered / datasourceFilterSkipped 两键，调用方用
    recallInfo.model_copy(update=...) 合并进召回诊断。
    """
    disclosure: dict[str, Any] = {
        "datasourceFiltered": 0,
        "datasourceFilterSkipped": None,
    }
    if datasourceId is None:
        disclosure["datasourceFilterSkipped"] = "no_datasource"
        return list(classes), disclosure
    # L2 纵深（C 方案 2026-11-20）：停用源在过滤层**直接 fail-closed**，
    # 且判定先于 schema_cache 读取 —— 未来新消费入口漏接入口守卫时，
    # 停用源至多得显式异常（409）而不是静默的跨源幽灵表。
    # 行不存在（上游 get() 本应 404）不扩权，维持 no_cache 现状；
    # 活跃源空 cache 仍 fail-open（新源首次 introspect 前合法）。
    # ⚠️ 特性检测：生产 session 恒为 AsyncSession（必有 ``.get``）；单测的
    # 文本路由假会话（_RoutingSession 等）只实现 ``execute`` ⇒ 无 ``.get``
    # 的调用方跳过本层守卫（L1 入口守卫仍生效）——**不是**对生产的豁免。
    getSessionGet = getattr(session, "get", None)
    if getSessionGet is not None:
        ds = await getSessionGet(DataSource, datasourceId)
        if ds is not None:
            ensureDatasourceActive(ds)
    tableSet = await loadDatasourceTableSet(session, datasourceId)
    if tableSet is None:
        disclosure["datasourceFilterSkipped"] = "no_cache"
        return list(classes), disclosure
    kept, dropped = filterClassesByDatasource(classes, tableSet)
    if dropped:
        logger.warning(
            "召回候选跨源过滤 dropped=%d total=%d droppedTables=%s datasourceId=%s",
            len(dropped), len(classes), dropped[:10], datasourceId,
        )
    disclosure["datasourceFiltered"] = len(dropped)
    return kept, disclosure


def isRecallDatasourceScoped(disclosure: dict[str, Any]) -> bool:
    """披露里「跨源过滤已生效」⇒ 候选集已按当前数据源收窄。

    False = 未选数据源（no_datasource）或数据源目录缺失（no_cache）⇒ 候选集
    仍含别源类。**收窄窗口的路径（锚定救援）必须先过这一关**：候选集没按
    数据源收窄时，锚定命中可能全是别源的类，窄窗一旦只含别源表就是必然的
    ORA-00942（比宽窗更糟）。调用方直接传 ``applyDatasourceRecallFilter``
    返回的披露 dict，避免各调用点各写一遍判定。
    """
    return disclosure.get("datasourceFilterSkipped") is None
