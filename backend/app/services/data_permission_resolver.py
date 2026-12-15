"""统一数据权限的**判定核心**（P0-01 §T03/T05）。

一次判定的完整链路：

    SQL 引用（带 owner） → 结构化资产键 → 有效授权集 → PermissionDecision

## 判定顺序（与 spec §7.2 一致）

1. **scope 缺失 ⇒ fail-closed**（503）：没有身份就没有判定依据；
2. **计划源 ≠ 执行源 ⇒ 拒绝**（本包新增，见 ``AccessRequest``）；
3. **L0 数据源可见性**（``visible_roles``）⇒ 不可见拒绝（403）；
4. **资产级授权核对**：每个被引用的资产必须落在有效授权集内，否则拒绝（403）；
5. **视图展开**：视图 ⇒ 其基表也必须全部被授权（视图不能成为越权通道）；
6. **无法唯一解析的引用 ⇒ 拒绝**（同名跨 owner / 目录缺失）——「歧义不扩权、
   未映射受限对象拒绝」。

## 与旧口径的关系

``data_access_guard`` 按 ``data_source.table_acl_asset_mode`` 二选一：

- ``legacy``（默认）⇒ 旧裸名口径，**存量行为逐字不变**；
- ``asset`` ⇒ 本模块的结构化口径。

两者共用同一个守卫入口 ⇒ 灰度与回滚都只是切一个列值（无需发版）。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import TableAclUnavailable
from app.domain.models import DataSource
from app.services.data_asset_catalog import (
    AssetCatalog,
    CatalogEntry,
    defaultOwnerFor,
    loadDatasourceAssetCatalog,
)
from app.services.data_asset_key import (
    OBJECT_TYPE_VIEW,
    AssetKey,
    canonicalAssetKey,
)
from app.services.data_permission_asset_service import (
    EffectiveAssetAccess,
    resolveEffectiveAssets,
)
from app.services.data_permission_contract import (
    AccessRequest,
    PermissionDecision,
    SubjectRef,
    computePolicyVersion,
    deny,
    isAdminSubject,
)
from app.services.data_table_keys import TableRef, extractReferencedRefs
from app.services.datasource_service import assertDatasourceVisible
from app.services.messages_zh import MSG_TABLE_ACL_UNAVAILABLE

logger = logging.getLogger(__name__)

#: 资产键 → 有效授权集合的判定结果类型别名。
AssetKeySet = frozenset[str]


class AssetReferenceUnresolved(Exception):
    """SQL 引用无法唯一解析成**完整资产键**（P0-09 T01）。

    与 ``TableAclUnavailable``（受控 503）刻意区分：

    - **本异常** = 「这一条结果无法证明安全」：SQL 解析失败 / 引用的对象不在
      目录里 / 同名跨 owner 无法消歧 / 目录为空 ⇒ 调用方按「无法确定影响范围」
      **隔离该条结果**（``session_access_revalidation`` 的既有语义）。
    - ``TableAclUnavailable`` = 目录**读失败**（DB/权限故障）⇒ 整次交付受控拒绝
      （503），不得把系统故障伪装成「无权限」或「已隔离」。

    Attributes:
        refs: 无法解析的引用（原始拼写，诊断用；不含业务正文）。
    """

    def __init__(self, refs: tuple[str, ...] = ()) -> None:
        self.refs = refs
        super().__init__(", ".join(refs) if refs else "unresolved asset reference")


async def resolveReferencedAssets(
    session: AsyncSession,
    *,
    datasource: DataSource,
    sql: str,
    catalogCache: dict[int, AssetCatalog] | None = None,
) -> frozenset[str]:
    """SQL → 被引用资产键（规范串）。

    **复用判定核心的同一套解析**（``extractReferencedRefs`` + 目录 +
    ``_resolveRefs``）⇒ 历史路径与执行路径不可能出现「两边解析口径不同」的漂移。

    ⚠️ 视图基表展开分支与执行判定**同源且同为 no-op**：``AssetCatalog`` 的
    ``viewDependencies`` 目前没有写入方（内省只产出表/列），所以「授权视图 ⇒
    基表也要授权」这条性质**尚未生效**（执行路径同样如此，不构成本批新增差异；
    见 P0-09 T01 verification §残余）。

    Args:
        catalogCache: 可选的请求级目录缓存（``datasourceId → AssetCatalog``）。
            历史回放按消息逐条复核时传入同一个 dict，避免每条 SQL 都重新
            ``SELECT * FROM schema_cache`` 并重建目录。只缓存**成功读到**的目录
            （读失败直接 503，不需要缓存失败态）。

    Raises:
        AssetReferenceUnresolved: 目录为空 / SQL 解析失败 / 引用无法唯一解析。
        TableAclUnavailable: 目录读失败（受控 503）。
    """
    dialect = _dialectOf(datasource)
    database = datasource.database_name or ""
    catalog = None if catalogCache is None else catalogCache.get(datasource.id)
    if catalog is None:
        try:
            catalog = await loadDatasourceAssetCatalog(
                session, datasourceId=datasource.id
            )
        except Exception as exc:  # noqa: BLE001 - 目录读失败 ⇒ 受控 503
            logger.warning(
                "读取资产目录失败 ds=%s", datasource.id, exc_info=True
            )
            raise TableAclUnavailable(
                MSG_TABLE_ACL_UNAVAILABLE.format(reason="资产目录不可读")
            ) from exc
        if catalogCache is not None:
            catalogCache[datasource.id] = catalog
    if catalog.isEmpty:
        raise AssetReferenceUnresolved((f"目录为空(ds={datasource.id})",))

    try:
        refs = extractReferencedRefs(sql, dialect)
    except TableAclUnavailable as exc:
        # 解析失败在**执行**路径是 503（不知道要跑什么）；在**回放**路径是
        # 「这条旧结果无法归因」⇒ 隔离。这里转成可隔离信号，由调用方决定。
        # ⚠️ 异常文本只带长度标记，不带 SQL 原文（本模块约定不含业务正文）。
        raise AssetReferenceUnresolved(
            (f"sql_parse_failed(len={len(sql)})",)
        ) from exc

    context, _directRefs = _resolveRefs(
        refs,
        catalog=catalog,
        dialect=dialect,
        database=database,
        datasourceId=datasource.id,
        username=datasource.username or "",
    )
    if context.unresolved:
        raise AssetReferenceUnresolved(tuple(sorted(context.unresolved)))
    return frozenset(context.assets)


@dataclass(frozen=True)
class ResolutionOutcome:
    """判定中间产物（便于测试与审计）。

    Attributes:
        decision: 契约结果。
        referencedAssets: 被引用的资产键（规范串）。
        catalogMissing: 目录缺失（⇒ 无法解析引用 ⇒ 拒绝）。
        unresolved: 无法唯一解析的引用（原始表名）。
        directRefs: 顶层 SQL 引用 → 资产键的映射（``(owner, 名字)`` 已按方言
            折叠）。执行层据此把「资产键 → 行/列策略」回落到 SQL 里实际出现的
            引用上；视图展开的基表**不在**其中（不能对视图名注入基表谓词）。
    """

    decision: PermissionDecision
    referencedAssets: frozenset[str] = frozenset()
    catalogMissing: bool = False
    unresolved: tuple[str, ...] = ()
    directRefs: tuple[tuple[tuple[str | None, str], str], ...] = ()


@dataclass
class _ResolutionContext:
    """判定过程中的可变累加器（仅本模块内部使用，不外泄）。"""

    assets: set[str] = field(default_factory=set)
    unresolved: list[str] = field(default_factory=list)
    catalogMissing: bool = False


async def resolveAssetDecision(
    session: AsyncSession,
    *,
    request: AccessRequest,
    datasource: DataSource,
    sql: str,
    subject: SubjectRef,
    username: str = "",
) -> ResolutionOutcome:
    """结构化口径的一次完整判定。

    Args:
        session: 元数据库会话。
        request: 契约输入（服务端填充）。
        datasource: 执行数据源。
        sql: 待执行的只读 SQL。
        subject: 判定主体。
        username: 当前主体的用户名（行谓词 ``source=SELF`` 的绑定值）。

    Returns:
        ``ResolutionOutcome``。**任何不确定 ⇒ 拒绝**（不抛异常给上层，
        上层按 ``decision.reasonCode`` 映射 HTTP 状态）。
    """
    dialect = _dialectOf(datasource)
    database = datasource.database_name or ""

    # ① 计划源 / 执行源一致性（契约约束 3）
    planCheck = _checkPlanSource(request)
    if planCheck is not None:
        return ResolutionOutcome(decision=planCheck)

    # ② L0 数据源可见性
    try:
        assertDatasourceVisible(datasource, _scopeUserOf(request.subject))
    except Exception:
        return ResolutionOutcome(
            decision=deny(
                "DENIED_DATASOURCE",
                f"数据源 {datasource.id} 对当前主体不可见",
            )
        )

    # ③ 有效授权（admin 旁路 / 三主体并集）
    access = await resolveEffectiveAssets(
        session,
        user_id=request.subject.userId or 0,
        datasource_id=datasource.id,
        username=username,
    )
    if access.fullAccess:
        version = computePolicyVersion(
            datasourceId=datasource.id, assets=frozenset(), policies=frozenset()
        )
        return ResolutionOutcome(
            decision=PermissionDecision(
                allowed=True,
                reasonCode="ALLOWED",
                reasonDetail="全表授权",
                policyVersion=version,
                allowedAssets=frozenset(),
            )
        )

    # ④ 引用 → 资产键
    catalog = await _loadCatalog(session, datasourceId=datasource.id)
    if catalog is None or catalog.isEmpty:
        # 目录读失败**或目录为空** ⇒ 没有权威目录 ⇒ 无法判断 SQL 引用的是哪张表
        # ⇒ **受控失败**（503），不是放行，也不是「静默拒绝」（后者会被当成
        # 「用户没权限」而不是「系统故障」）。
        return ResolutionOutcome(
            decision=deny(
                "ERROR_METADATA_UNAVAILABLE",
                f"数据源 {datasource.id} 无权威目录，无法核对资产权限",
            ),
            catalogMissing=True,
        )

    refs = extractReferencedRefs(sql, dialect)
    context, directRefs = _resolveRefs(
        refs,
        catalog=catalog,
        dialect=dialect,
        database=database,
        datasourceId=datasource.id,
        username=datasource.username or "",
    )

    if context.unresolved:
        # 歧义 / 未映射 ⇒ 拒绝（不扩权）。
        return ResolutionOutcome(
            decision=deny(
                "DENIED_TABLE",
                "SQL 引用了无法唯一解析的表：" + ",".join(sorted(context.unresolved)),
            ),
            referencedAssets=frozenset(context.assets),
            unresolved=tuple(sorted(context.unresolved)),
        )

    # ⑤ 授权核对
    denied = sorted(asset for asset in context.assets if asset not in access.assets)
    if denied:
        return ResolutionOutcome(
            decision=deny(
                "DENIED_TABLE",
                "SQL 引用了未授权的表：" + ",".join(denied),
            ),
            referencedAssets=frozenset(context.assets),
        )

    # ⑥ 通过：带上行/列策略与版本
    policies = _policyFingerprints(context.assets, access)
    version = computePolicyVersion(
        datasourceId=datasource.id,
        assets=frozenset(context.assets),
        policies=policies,
    )
    return ResolutionOutcome(
        decision=PermissionDecision(
            allowed=True,
            reasonCode="ALLOWED",
            reasonDetail="",
            policyVersion=version,
            allowedAssets=frozenset(context.assets),
            allowedColumns={
                key: columns
                for key, columns in access.allowedColumns.items()
                if key in context.assets
            },
            # 契约字段是 ``frozenset[str]``（脱敏**列名**）；``ColumnMask`` 的
            # kind/keepTail 目前尚未被执行层消费 ⇒ 只下发列名，避免形状漂移。
            maskedColumns={
                key: frozenset(column.upper() for column in masks)
                for key, masks in access.maskedColumns.items()
                if key in context.assets
            },
            rowPredicates={
                key: predicates
                for key, predicates in access.rowPredicates.items()
                if key in context.assets
            },
        ),
        referencedAssets=frozenset(context.assets),
        directRefs=tuple(directRefs),
    )


def _resolveRefs(
    refs: list[TableRef],
    *,
    catalog: AssetCatalog,
    dialect: str,
    database: str,
    datasourceId: int,
    username: str,
) -> tuple[_ResolutionContext, list[tuple[tuple[str | None, str], str]]]:
    """一批引用 → ``(解析累加器, 顶层引用→资产键映射)``。

    **唯一的一份「怎么把引用解析成资产键」实现**：执行判定
    （``resolveAssetDecision``）与历史复核（``resolveReferencedAssets``）都调
    这里 —— 两边只允许在「目录缺失 / 解析失败怎么归类」上不同，不允许在
    解析口径上不同。
    """
    context = _ResolutionContext()
    defaultOwners = defaultOwnerFor(
        dialect=dialect,
        username=username,
        database=database,
        catalog=catalog,
    )
    directRefs: list[tuple[tuple[str | None, str], str]] = []
    for ref in refs:
        resolvedKey = _resolveRef(
            ref,
            catalog=catalog,
            dialect=dialect,
            database=database,
            datasourceId=datasourceId,
            defaultOwners=defaultOwners,
            context=context,
            depth=0,
        )
        if resolvedKey is not None:
            directRefs.append(((ref.owner, ref.name), resolvedKey))
    return context, directRefs


def _resolveRef(
    ref: TableRef,
    *,
    catalog: AssetCatalog,
    dialect: str,
    database: str,
    datasourceId: int,
    defaultOwners: tuple[str, ...],
    context: _ResolutionContext,
    depth: int,
) -> str | None:
    """一次引用 → 资产键（并递归展开视图基表）。

    Returns:
        该引用的规范资产键；无法唯一解析 ⇒ ``None``（并记入 ``unresolved``）。

    ⚠️ **递归深度上限**：视图依赖成环（视图 A 依赖 B，B 依赖 A）在真实库里
    不会出现，但探针数据可能构造出环 ⇒ 硬上限保护（超限 ⇒ 拒绝）。
    """
    if depth > _MAX_VIEW_DEPTH:
        context.unresolved.append(ref.rawName or ref.name)
        return None

    # 引用侧已在 ``extractReferencedRefs`` 里按方言折叠 ⇒ 与目录（字面拼写）
    # 逐字可比。owner 已同样折叠。
    name = ref.name
    owner = ref.owner

    entry = catalog.resolve(name, owner=owner, defaultOwners=defaultOwners)
    if entry is None:
        # 无法唯一解析 ⇒ 记为未解析（⇒ 拒绝）。**不**按裸名放行。
        context.unresolved.append(ref.rawName or ref.name)
        return None

    key = canonicalAssetKey(
        AssetKey(
            datasourceId=datasourceId,
            database=database,
            owner=entry.owner,
            objectType=entry.objectType,
            name=entry.name,
        )
    )
    context.assets.add(key)

    # 视图展开：读取视图会读到其基表 ⇒ 基表必须一并被授权。
    # 「未解析视图」= 目录标记为 VIEW 但拿不到基表依赖（当前内省无写入方）
    # ⇒ 无法证明基表已授权 ⇒ fail-closed（不把视图当普通表放行）。
    baseTables = catalog.baseTablesOfView(entry.name)
    if entry.objectType == OBJECT_TYPE_VIEW and not baseTables:
        context.assets.discard(key)
        context.unresolved.append(ref.rawName or ref.name)
        return None
    if baseTables:
        for baseName in baseTables:
            _resolveRef(
                TableRef(name=baseName, rawName=baseName),
                catalog=catalog,
                dialect=dialect,
                database=database,
                datasourceId=datasourceId,
                defaultOwners=defaultOwners,
                context=context,
                depth=depth + 1,
            )
    return key


#: 视图展开的最大深度（防环 + 防病态数据）。
_MAX_VIEW_DEPTH = 8


def _checkPlanSource(request: AccessRequest) -> PermissionDecision | None:
    """计划源 / 执行源一致性（不一致或缺失 ⇒ 拒绝）。

    - 计划源缺失 ⇒ 受控请求无法确定目标源 ⇒ 拒绝；
    - 计划源 ≠ 执行源 ⇒ 拒绝（跨源执行是最典型的越权形态）。

    ⚠️ 判定为**拒绝**而非 503：请求本身自相矛盾，是调用方的问题。
    """
    planned = request.plannedDatasourceId
    execution = request.executionDatasourceId
    if planned is None:
        return deny(
            "DENIED_PLAN_SOURCE_MISMATCH",
            "请求未声明计划数据源，拒绝执行",
        )
    if execution is not None and planned != execution:
        return deny(
            "DENIED_PLAN_SOURCE_MISMATCH",
            f"计划数据源 {planned} 与执行数据源 {execution} 不一致，拒绝执行",
        )
    return None


async def _loadCatalog(
    session: AsyncSession, *, datasourceId: int
) -> AssetCatalog | None:
    """读资产目录；读失败 ⇒ ``None``（调用方转受控错误）。"""
    try:
        return await loadDatasourceAssetCatalog(session, datasourceId=datasourceId)
    except Exception:
        logger.warning("读取资产目录失败 ds=%s", datasourceId, exc_info=True)
        return None


def _policyFingerprints(
    assets: frozenset[str], access: EffectiveAssetAccess
) -> frozenset[str]:
    """行/列策略的指纹（参与策略版本计算 ⇒ 策略变了版本就变）。"""
    fingerprints: set[str] = set()
    for asset in assets:
        for predicate in access.rowPredicates.get(asset, ()):
            fingerprints.add(
                f"{asset}|row|{predicate.column}|{predicate.operator}"
                f"|{','.join(predicate.values)}"
            )
        for column in access.allowedColumns.get(asset, frozenset()):
            fingerprints.add(f"{asset}|allowcol|{column}")
        for column, mask in access.maskedColumns.get(asset, {}).items():
            fingerprints.add(f"{asset}|maskcol|{column}|{mask.kind}|{mask.keepTail}")
    return frozenset(fingerprints)


async def computeCurrentFingerprint(
    session: AsyncSession,
    *,
    datasource: DataSource,
    sql: str,
    user_id: int,
    username: str = "",
    catalogCache: dict[int, AssetCatalog] | None = None,
    assetAccessCache: dict[int, EffectiveAssetAccess] | None = None,
) -> str | None:
    """**当前**授权下这条 SQL 的判定指纹（J03 消费半边的核心算子）。

    与执行守卫用的判定**同一套输入**（``resolveReferencedAssets`` 的资产集合 +
    ``resolveEffectiveAssets`` 的行/列/脱敏策略 ⇒ ``computePolicyVersion``）⇒
    策略未变时与消息上记录的 ``policy_fingerprint`` **逐字节相等**。

    Returns:
        指纹；SQL 引用无法唯一解析（``AssetReferenceUnresolved``）⇒ ``None``
        （调用方按「无法判定」处理，不影响既有的授权核对路径）。
    """
    try:
        assets = await resolveReferencedAssets(
            session,
            datasource=datasource,
            sql=sql,
            catalogCache=catalogCache,
        )
    except AssetReferenceUnresolved:
        return None
    if not assets:
        return None
    access = (
        None
        if assetAccessCache is None
        else assetAccessCache.get(datasource.id)
    )
    if access is None:
        access = await resolveEffectiveAssets(
            session,
            user_id=user_id,
            datasource_id=datasource.id,
            username=username,
        )
        if assetAccessCache is not None:
            assetAccessCache[datasource.id] = access
    if access.fullAccess:
        # 全表授权的判定与守卫侧 fullAccess 分支同形：空资产+空策略
        return computePolicyVersion(
            datasourceId=datasource.id, assets=frozenset(), policies=frozenset()
        )
    policies = _policyFingerprints(assets, access)
    return computePolicyVersion(
        datasourceId=datasource.id, assets=assets, policies=policies
    )


def _dialectOf(ds: DataSource) -> str:
    """``DataSource.type``（枚举或原始字符串）→ sqlglot 方言名。"""
    return str(getattr(ds.type, "value", ds.type))


def _scopeUserOf(subject: SubjectRef):
    """把契约主体适配成 ``datasource_service.assertDatasourceVisible`` 需要的形状。"""
    from app.dependencies import CurrentUser

    return CurrentUser(
        userId=str(subject.userId) if subject.userId is not None else "anonymous",
        roles=tuple(subject.roleCodes),
        dbUserId=subject.userId,
    )


def assetKeysOfEntries(
    entries: tuple[CatalogEntry, ...],
    *,
    datasourceId: int,
    database: str = "",
) -> tuple[AssetKey, ...]:
    """目录条目 → 资产键（供测试与审计使用）。"""
    return tuple(
        AssetKey(
            datasourceId=datasourceId,
            database=database,
            owner=entry.owner,
            objectType=entry.objectType,
            name=entry.name,
        )
        for entry in entries
    )


def subjectIsAdmin(subject: SubjectRef) -> bool:
    """admin 旁路判定（契约口径的对外别名）。"""
    return isAdminSubject(subject)
