"""执行层数据权限守卫 —— **唯一安全边界**（spec §7）。

接线位置：``business_db_pool`` 的**两个** ``execute_read_only`` 实现体首行
（``_SqlaAdapter`` / ``_OracleAdapter``）。69 个调用点因此零改动即被覆盖；
适配器自持 ``datasourceId``，守卫从它取源（不信任调用方再传一遍）。

判定顺序（spec §7.2 / §15）：

1. **scope 缺失 ⇒ fail-closed**（``TableAclUnavailable`` / 503）。
   绝不把「没有用户」推断成系统内部 SQL；
2. ``scope_kind == "system"`` ⇒ 直接返回（**仅内部代码显式设置**的豁免）；
3. ``scope_kind == "user"``：
   a. **L0** 数据源可见性（``visible_roles``）⇒ 不可见抛 ``PermissionDeniedError``
      （403 ``DATASOURCE_ACCESS_DENIED``）；
   b. 源 ``table_acl_enabled=false`` ⇒ 只做 L0，不校验表（与上线前一致）；
   c. true ⇒ 按 ``table_acl_asset_mode`` 选口径：
      - ``legacy``（默认）⇒ 裸名口径（``data_permission_service.resolveEffective``）；
      - ``asset`` ⇒ 结构化资产键口径（``data_permission_resolver``）；
   d. 引用了未授权表 ⇒ ``TableAccessDenied``（403，含表名）；
4. 元数据库读取失败 / SQL 方言解析失败 ⇒ ``TableAclUnavailable``（503），
   **绝不静默放行**。

## 两种口径的关系

``legacy`` 是**存量行为的逐字复制**（默认）⇒ 新增能力零回归风险；
``asset`` 是本包（§T04/T05）引入的结构化口径：区分同名的不同 owner 表、
支持行/列策略。灰度按源逐个切换（``data_source.table_acl_asset_mode``），
回滚切回 ``legacy`` 即恢复（授权数据不动，无需发版）。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.exceptions import (
    DomainError,
    TableAccessDenied,
    TableAclUnavailable,
)
from app.domain.models import DataSource
from app.infrastructure.database import getSessionFactory
from app.infrastructure.request_scope import RequestScope, currentScope
from app.services.data_permission_contract import (
    AccessRequest,
    PermissionDecision,
    RowPredicate,
    SubjectRef,
    isAdminSubject,
)
from app.services.data_permission_resolver import (
    ResolutionOutcome,
    resolveAssetDecision,
)
from app.services.data_permission_service import getDataPermissionService
from app.services.data_query_rewrite import (
    injectRowPredicates,
    restrictProjectedColumns,
)
from app.services.data_table_keys import extractReferencedTables
from app.services.datasource_service import assertDatasourceVisible
from app.services.messages_zh import (
    MSG_TABLE_ACCESS_DENIED,
    MSG_TABLE_ACL_SCOPE_MISSING,
    MSG_TABLE_ACL_UNAVAILABLE,
)

logger = logging.getLogger(__name__)

_SYSTEM_SCOPE = "system"
_USER_SCOPE = "user"

#: 资产口径模式取值。
ASSET_MODE_LEGACY = "legacy"
ASSET_MODE_ASSET = "asset"


@dataclass(frozen=True)
class AuthorizedQuery:
    """守卫放行的**最终** SQL 与其结果层脱敏列。

    Attributes:
        sql: 实际应执行的 SQL。``legacy`` 口径 / 开关关闭 / system 作用域下
            **与入参逐字节一致**（零回归）；``asset`` 口径才可能被改写。
        maskedColumns: 结果层要脱敏的列名（大写）；空集 ⇒ 不动结果。
    """

    sql: str
    maskedColumns: frozenset[str] = frozenset()


def _scopeUser(scope: RequestScope) -> CurrentUser:
    """把 ``RequestScope`` 适配成 ``CurrentUser``（L0 判定复用 Task 1 的单一来源）。

    只填 ``assertDatasourceVisible`` 需要的字段：``roles`` 与日志用 ``userId``。
    """
    return CurrentUser(
        userId=str(scope.user_id) if scope.user_id is not None else "anonymous",
        roles=scope.role_codes,
        dbUserId=scope.user_id,
    )


def _dialectOf(ds: DataSource) -> str:
    """``DataSource.type``（枚举或原始字符串）→ sqlglot 方言名。"""
    return str(getattr(ds.type, "value", ds.type))


def _subjectOf(scope: RequestScope) -> SubjectRef:
    """``RequestScope`` → 契约主体。

    ⚠️ **角色 id 缺失**：``RequestScope`` 只带角色 **code**（L0 判定与 admin
    旁路够用），而结构化授权的 ``subject_id`` 是角色**主键** ⇒ 资产口径下
    角色授权需要主键。取不到主键 ⇒ 该来源的资产授权**不生效**（保守：
    少授权 ⇒ 拒绝，不是越权）。角色主键由调用方（``dependencies``）填充。
    """
    roleIds = getattr(scope, "role_ids", ())
    organizationIds = getattr(scope, "organization_ids", ())
    return SubjectRef(
        userId=scope.user_id,
        roleCodes=frozenset(scope.role_codes),
        roleIds=frozenset(roleIds),
        organizationIds=frozenset(organizationIds),
        isAdmin="admin" in scope.role_codes,
    )


async def assertTablesAllowed(
    *,
    session: AsyncSession | None = None,
    datasourceId: int | None,
    sql: str,
) -> AuthorizedQuery:
    """执行前校验 SQL 并返回**最终执行 SQL**（T06 行/列/脱敏接线点）。

    返回值契约：

    - ``system`` 作用域 / ``table_acl_enabled=false`` / ``legacy`` 口径 ⇒
      ``AuthorizedQuery(sql=入参 sql)``，**逐字节不变**（零回归）；
    - ``asset`` 口径 ⇒ 可能注入行谓词、展开星号、限制投影列，并返回结果层
      要脱敏的列名。

    Args:
        session: 元数据库会话。``None`` ⇒ 守卫自行用 ``getSessionFactory()``
            开短会话（仅 user 作用域且需要读库时才开；system 直接返回不建连）。
            适配器实现体传 ``None``，集成测试可传既有会话。
        datasourceId: adapter 自持的数据源 id。
        sql: 即将执行的只读 SQL。

    Raises:
        TableAclUnavailable: scope 缺失 / 元数据库读失败 / 方言解析失败
            （503 fail-closed）。
        PermissionDeniedError: 数据源不可见（403 ``DATASOURCE_ACCESS_DENIED``）。
        TableAccessDenied: 引用了未授权表/列（403 ``TABLE_ACCESS_DENIED``）。
    """
    scope = currentScope()
    if scope is None:
        # ⚠️ 不得推断为 system：没有身份就是不可判定 ⇒ 503 fail-closed。
        raise TableAclUnavailable(MSG_TABLE_ACL_SCOPE_MISSING)
    if scope.scope_kind == _SYSTEM_SCOPE:
        return AuthorizedQuery(sql=sql)
    if scope.scope_kind != _USER_SCOPE:  # 防御性：dataclass 已校验，理论上不可达
        raise TableAclUnavailable(MSG_TABLE_ACL_SCOPE_MISSING)

    if datasourceId is None:
        raise TableAclUnavailable(
            MSG_TABLE_ACL_UNAVAILABLE.format(reason="未提供 datasourceId")
        )
    if scope.datasource_id is not None and scope.datasource_id != datasourceId:
        # get_adapter 传错 id 会让守卫查错源的授权集（越权）⇒ 显式拒绝。
        raise TableAclUnavailable(
            MSG_TABLE_ACL_UNAVAILABLE.format(
                reason=(
                    f"作用域数据源 {scope.datasource_id} 与执行数据源 "
                    f"{datasourceId} 不一致"
                )
            )
        )

    if session is None:
        return await _assertWithOwnSession(
            scope, datasourceId=datasourceId, sql=sql
        )
    return await _assertWithSession(
        session, scope, datasourceId=datasourceId, sql=sql
    )


async def _assertWithOwnSession(
    scope: RequestScope, *, datasourceId: int, sql: str
) -> AuthorizedQuery:
    """守卫自开元数据库短会话；任何建连/读库失败都 fail-closed 成 503。"""
    try:
        factory = getSessionFactory()
        async with factory() as ownSession:
            return await _assertWithSession(
                ownSession, scope, datasourceId=datasourceId, sql=sql
            )
    except DomainError:
        # PermissionDenied / TableAccessDenied / TableAclUnavailable 原样上抛
        raise
    except Exception as exc:  # noqa: BLE001 - fail-closed：读不到授权就拒绝
        raise TableAclUnavailable(
            MSG_TABLE_ACL_UNAVAILABLE.format(reason="元数据库读取失败")
        ) from exc


async def _assertWithSession(
    session: AsyncSession,
    scope: RequestScope,
    *,
    datasourceId: int,
    sql: str,
) -> AuthorizedQuery:
    try:
        ds = (
            await session.execute(
                select(DataSource).where(DataSource.id == datasourceId)
            )
        ).scalar_one_or_none()
    except DomainError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise TableAclUnavailable(
            MSG_TABLE_ACL_UNAVAILABLE.format(reason="读取数据源配置失败")
        ) from exc

    if ds is None:
        raise TableAclUnavailable(
            MSG_TABLE_ACL_UNAVAILABLE.format(
                reason=f"数据源 {datasourceId} 不存在"
            )
        )

    # ① L0：数据源可见性（开关关闭时也做，设计 §8.2 纵深第三层）
    assertDatasourceVisible(ds, _scopeUser(scope))

    # ② 开关关闭 ⇒ 完全现行行为（不校验表、不改写 SQL）
    if not ds.table_acl_enabled:
        return AuthorizedQuery(sql=sql)

    # ③ 资产口径 vs 裸名口径
    if _assetModeOf(ds) == ASSET_MODE_ASSET:
        return await _assertAssetMode(session, scope, ds=ds, sql=sql)

    await _assertLegacyMode(session, scope, ds=ds, sql=sql)
    return AuthorizedQuery(sql=sql)


def _assetModeOf(ds: DataSource) -> str:
    """数据源的判权口径（未知值 ⇒ ``legacy``，保守：存量行为不变）。"""
    mode = (ds.table_acl_asset_mode or ASSET_MODE_LEGACY).strip().lower()
    return mode if mode in (ASSET_MODE_LEGACY, ASSET_MODE_ASSET) else ASSET_MODE_LEGACY


async def _assertLegacyMode(
    session: AsyncSession,
    scope: RequestScope,
    *,
    ds: DataSource,
    sql: str,
) -> None:
    """裸名口径（存量行为逐字不变）。"""
    # ③ 开关开启 ⇒ fail-closed：无授权行 = 无表权限
    if scope.user_id is None:
        raise TableAclUnavailable(
            MSG_TABLE_ACL_UNAVAILABLE.format(
                reason="当前身份无 dbUserId，无法解析表授权"
            )
        )
    try:
        # P0-07 T05/T08：**执行边界不享有 5s 缓存宽限** —— 每次执行都从权威
        # 授权行读取（authoritative=True），撤权提交后下一次执行立即拒绝。
        # 版本绑定缓存仍服务非执行读面（召回过滤 / 功能预检 / 有效权限查询）。
        effective = await getDataPermissionService().resolveEffective(
            session,
            user_id=scope.user_id,
            datasource_id=ds.id,
            authoritative=True,
        )
    except DomainError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise TableAclUnavailable(
            MSG_TABLE_ACL_UNAVAILABLE.format(reason="读取表授权失败")
        ) from exc

    if effective.fullAccess:
        return

    # 方言解析失败 ⇒ extractReferencedTables 内部抛 TableAclUnavailable（503）
    referenced = extractReferencedTables(sql, _dialectOf(ds))
    denied = referenced - effective.tables
    if not denied:
        return

    deniedTables = sorted(denied)
    logger.warning(
        "event=TABLE_ACCESS_DENIED user=%s ds=%s tables=%s",
        scope.user_id,
        ds.id,
        ",".join(deniedTables),
    )
    raise TableAccessDenied(
        MSG_TABLE_ACCESS_DENIED.format(
            datasourceId=ds.id, tables=", ".join(deniedTables)
        ),
        datasourceId=ds.id,
        tables=deniedTables,
    )


async def _assertAssetMode(
    session: AsyncSession,
    scope: RequestScope,
    *,
    ds: DataSource,
    sql: str,
) -> AuthorizedQuery:
    """结构化资产键口径（P0-01 §T03/T05/T06）。

    判定失败 ⇒ 按原因码映射：
    - ``ERROR_METADATA_UNAVAILABLE`` ⇒ 503（受控错误，**不是** 403）——
      系统故障必须与「无权限」区分开，否则会被误当成用户问题；
    - 其余 ⇒ 403（``TableAccessDenied``）。

    判定通过 ⇒ 把资产键上的行谓词/允许列/脱敏规则回落到 SQL 里实际出现的
    引用（``outcome.directRefs``），改写后返回最终 SQL。
    """
    if scope.user_id is None:
        raise TableAclUnavailable(
            MSG_TABLE_ACL_UNAVAILABLE.format(
                reason="当前身份无 dbUserId，无法解析表授权"
            )
        )

    subject = _subjectOf(scope)
    request = AccessRequest(
        subject=subject,
        application=_applicationOf(scope),
        plannedDatasourceId=scope.datasource_id or ds.id,
        executionDatasourceId=ds.id,
        traceId=getattr(scope, "trace_id", "") or "",
    )
    try:
        outcome = await resolveAssetDecision(
            session,
            request=request,
            datasource=ds,
            sql=sql,
            subject=subject,
            username=getattr(scope, "username", "") or "",
        )
    except DomainError:
        raise
    except Exception as exc:  # noqa: BLE001 - fail-closed
        raise TableAclUnavailable(
            MSG_TABLE_ACL_UNAVAILABLE.format(reason="资产权限判定失败")
        ) from exc

    decision = outcome.decision
    if decision.allowed:
        # P1-03.T01：判定通过 ⇒ 把**执行时**权限指纹放进 ContextVar，由对话
        # 落库点随 assistant 行持久化（J03 的判据：历史回放时与当前指纹比对，
        # 指纹变了说明旧行/列/脱敏范围已收窄 ⇒ 旧聚合值不得继续展示）。
        # legacy 模式没有结构化判定 ⇒ 不记录（消息三列保持 NULL = 未知）。
        from app.services.policy_decision_recorder import (
            PolicyDecisionSnapshot,
            recordPolicyDecision,
        )

        recordPolicyDecision(
            PolicyDecisionSnapshot(
                datasourceId=ds.id,
                fingerprint=decision.policyVersion,
                assets=frozenset(outcome.referencedAssets)
                or frozenset(decision.allowedAssets),
                sql=sql,
            )
        )
        return _applyAssetPolicies(
            sql=sql,
            dialect=_dialectOf(ds),
            decision=decision,
            outcome=outcome,
        )

    if decision.reasonCode == "ERROR_METADATA_UNAVAILABLE":
        raise TableAclUnavailable(
            MSG_TABLE_ACL_UNAVAILABLE.format(reason=decision.reasonDetail)
        )

    logger.warning(
        "event=TABLE_ACCESS_DENIED mode=asset user=%s ds=%s reason=%s detail=%s",
        scope.user_id,
        ds.id,
        decision.reasonCode,
        decision.reasonDetail,
    )
    raise TableAccessDenied(
        MSG_TABLE_ACCESS_DENIED.format(
            datasourceId=ds.id,
            tables=decision.reasonDetail or "未授权资产",
        ),
        datasourceId=ds.id,
        tables=tuple(outcome.referencedAssets),
    )


def _applyAssetPolicies(
    *,
    sql: str,
    dialect: str,
    decision: PermissionDecision,
    outcome: ResolutionOutcome,
) -> AuthorizedQuery:
    """把资产级策略映射到 SQL 引用并改写（T06 执行层落地）。

    顺序不可颠倒：**先**校验/展开列（含 WHERE/ORDER/GROUP/HAVING），**再**
    注入行谓词。若反过来，注入的谓词列会被当成用户引用，在「允许列」未包含
    该谓词列时被自己误拒。

    无行/列/脱敏策略（含全表授权）⇒ 原 SQL 原样返回（不改写、不改语义）。
    """
    directAssetKeys = {assetKey for _refKey, assetKey in outcome.directRefs}
    for assetKey in decision.allowedAssets:
        if assetKey in directAssetKeys:
            continue
        # 允许集里但有策略的资产只能是**视图展开出来的基表**。基表的行/列/脱敏
        # 策略无法通过视图引用注入 SQL ⇒ 不能静默忽略（那等于放宽限制）⇒ 拒绝。
        if (
            decision.rowPredicates.get(assetKey)
            or decision.allowedColumns.get(assetKey) is not None
            or decision.maskedColumns.get(assetKey)
        ):
            raise TableAccessDenied(
                f"资产 {assetKey} 带行/列/脱敏策略但无法通过视图引用施加，拒绝执行",
                datasourceId=0,
                tables=[],
            )

    predicatesByRef: dict[
        tuple[str | None, str], tuple[RowPredicate, ...]
    ] = {}
    allowedColumnsByRef: dict[tuple[str | None, str], frozenset[str]] = {}
    maskedColumnsByRef: dict[tuple[str | None, str], frozenset[str]] = {}
    for refKey, assetKey in outcome.directRefs:
        predicates = decision.rowPredicates.get(assetKey)
        if predicates:
            predicatesByRef[refKey] = predicates
        allowed = decision.allowedColumns.get(assetKey)
        if allowed is not None:
            allowedColumnsByRef[refKey] = allowed
        masked = decision.maskedColumns.get(assetKey)
        if masked:
            maskedColumnsByRef[refKey] = masked

    maskedColumns: frozenset[str] = frozenset()
    rewritten = sql
    if allowedColumnsByRef or maskedColumnsByRef:
        result = restrictProjectedColumns(
            rewritten,
            dialect=dialect,
            allowedColumnsByRef=allowedColumnsByRef,
            maskedColumnsByRef=maskedColumnsByRef,
        )
        rewritten = result.sql
        maskedColumns = result.maskedColumns
    if predicatesByRef:
        rewritten = injectRowPredicates(
            rewritten,
            dialect=dialect,
            predicatesByRef=predicatesByRef,
        )
    return AuthorizedQuery(sql=rewritten, maskedColumns=maskedColumns)


def _applicationOf(scope: RequestScope) -> str:
    """入口面标识（契约必填项）。取不到 ⇒ ``unknown``（不阻断判定）。"""
    application = getattr(scope, "application", "") or ""
    return application.strip() or "unknown"


def adminBypassApplies(subject: SubjectRef) -> bool:
    """admin 旁路判定（契约口径对外别名，供守卫与测试复用）。"""
    return isAdminSubject(subject)
