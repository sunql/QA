"""数据表权限授权写面（set-replace / 列出 / 删除）+ 表 ACL 开关写入。

与菜单权限管理面（``app/api/v1/rbac_grant.py`` → ``permission_service``）**同构**：
校验 → 整组替换 → 写审计 → 调用方 commit。

## 语义（与 ``data_permission_grant`` 表的约束对齐）

- **三主体并集**：同一 (数据源, 表) 上 USER / ROLE / ORGANIZATION 三类主体的授权取并集。
  ⇒ set-replace 的作用域是 **(subject_type, subject_id, datasource_id) 三元组**：
  改 USER 的授权**不会**动同一数据源上 ROLE 的授权（这是「用户授权不覆盖角色授权」的
  落地方式 —— 若按 (subject_id, datasource_id) 删就会误删同 id 的角色授权）。
- **全表授权 vs 清空**：
  ``fullAccess=True`` ⇒ 写一行 ``table_name IS NULL``（该主体对该数据源全表授权）；
  ``fullAccess=False`` + ``tables=[]`` ⇒ **清空**该作用域的表级授权（**不是**全表授权）。
- **表名归一**：落库的 ``table_name`` 一律是 ``normalizeTableName`` 的结果（大写裸名）。
  归一口径与 ``buildSchemaTableIndex`` 同一份实现（``app/services/data_table_keys.py``），
  **不得**自造第二份。

## 部分唯一索引（set-replace 必须先删后插）

表上有两个唯一约束：

1. ``uq_data_permission_scope``（subject_type, subject_id, datasource_id, table_name）
   —— PG 把 NULL 视为互不相等 ⇒ ``(主体, 数据源, NULL)`` 行**可以重复**；
2. ``uq_data_permission_scope_null``：**部分**唯一索引
   (subject_type, subject_id, datasource_id) ``WHERE table_name IS NULL``
   —— 它才是「同一主体同一数据源只能有一行全表授权」的真实护栏。

⇒ 普通 ``ON CONFLICT`` 兜不住全表授权（NULL 不参与普通唯一约束的冲突判定），
本模块一律**先 DELETE 作用域内旧行、再 INSERT 新行**（同一事务内）。

## 缓存与版本（P0-07）

写路径在**同一事务内**调用 ``bumpPolicyVersion``（原子 +1 + 事务性 pg_notify）：

- 事务回滚 ⇒ 版本不推进、通知不广播（C01）；
- 提交成功 ⇒ 跨进程监听器收到新版本并清缓存（普通失效 ≤ 5s）；
- ``commitGrantWrite`` 仍然提交后清**本进程**缓存 ⇒ 单进程立即失效。

缓存 key 绑定策略版本（``data_permission_service``），旧版本的缓存条目不可命中，
历史结果不会被复用。
"""

from __future__ import annotations

import logging

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import GrantSubjectType
from app.domain.exceptions import NotFoundError, ValidationError
from app.domain.models import (
    DataPermissionGrant,
    DataSource,
    Organization,
    Role,
    SchemaCache,
    User,
)
from app.services.audit_service import AuditService
from app.services.data_permission_service import getDataPermissionService
from app.services.data_table_keys import normalizeTableName
from app.services.policy_version_service import bumpPolicyVersion
from app.services.datasource_service import datasourceAuditSnapshot, ensureDatasourceActive
from app.services.messages_zh import (
    MSG_DATA_PERM_GRANT_NOT_FOUND,
    MSG_DATA_PERM_INVALID_TABLE,
    MSG_DATA_PERM_SCHEMA_CACHE_EMPTY,
    MSG_DATA_PERM_SUBJECT_NOT_FOUND,
    MSG_DATA_PERM_TABLE_NOT_FOUND,
)
from app.services.schema_data_sanitize import sanitizeSchemaData
from app.services.schema_table_index import buildSchemaTableIndex

logger = logging.getLogger(__name__)

_audit = AuditService()

#: 审计实体类型：表级授权集合（entity_id = 数据源 id；主体/表清单在 before/after JSON 内）。
AUDIT_ENTITY_TYPE = "data_permission_grant"

#: 授权主体类型 → 主体表 ORM 类（主体存在性校验用；``subject_id`` 是主体表 PK，不是 code）。
_SUBJECT_MODELS: dict[str, type] = {
    GrantSubjectType.USER.value: User,
    GrantSubjectType.ROLE.value: Role,
    GrantSubjectType.ORGANIZATION.value: Organization,
}


# ---------------------------------------------------------------------------
# 写面
# ---------------------------------------------------------------------------


async def replaceSubjectTableGrants(
    session: AsyncSession,
    *,
    subjectType: str,
    subjectId: int,
    datasourceId: int,
    fullAccess: bool,
    tables: list[str],
    actor: str,
) -> None:
    """set-replace：整体替换某主体在某数据源上的表级授权。

    ``fullAccess=True`` 写一行全表授权（``table_name IS NULL``）；
    ``fullAccess=False`` + ``tables`` 逐表授权；``tables=[]`` 清空该作用域。

    写审计在调用方事务内入队（调用方 commit）。**调用方必须随后调用
    ``commitGrantWrite``** 以提交并清空有效授权缓存。
    """
    subjectKind = _normalizeSubjectType(subjectType)
    await _assertSubjectExists(session, subjectKind=subjectKind, subjectId=subjectId)
    datasource = await _loadDatasource(session, datasourceId=datasourceId)
    ensureDatasourceActive(datasource)

    tableNames = await _resolveTableNames(
        session,
        datasourceId=datasourceId,
        fullAccess=fullAccess,
        tables=tables,
    )
    before = await _readScopeState(
        session,
        subjectKind=subjectKind,
        subjectId=subjectId,
        datasourceId=datasourceId,
    )

    # 先删后插：部分唯一索引 uq_data_permission_scope_null 兜不住普通 ON CONFLICT。
    await session.execute(
        delete(DataPermissionGrant).where(
            DataPermissionGrant.subject_type == subjectKind,
            DataPermissionGrant.subject_id == subjectId,
            DataPermissionGrant.datasource_id == datasourceId,
        )
    )
    for tableName in tableNames:
        session.add(
            DataPermissionGrant(
                subject_type=subjectKind,
                subject_id=subjectId,
                datasource_id=datasourceId,
                table_name=tableName,
            )
        )

    await _audit.record(
        session,
        entity_type=AUDIT_ENTITY_TYPE,
        entity_id=datasourceId,
        action="UPDATE",
        actor=actor,
        before=before,
        after={
            "subjectType": subjectKind,
            "subjectId": subjectId,
            "datasourceId": datasourceId,
            "fullAccess": fullAccess,
            "tables": sorted(name for name in tableNames if name is not None),
        },
    )
    # 同一事务内递增统一版本 + 事务性 NOTIFY（回滚 ⇒ 不推进、不广播）。
    await bumpPolicyVersion(
        session,
        datasourceIds=(datasourceId,),
        reason="data_permission_grant:set-replace",
    )
    logger.info(
        "表级授权 set-replace：subject=%s:%s ds=%s fullAccess=%s tables=%d by %s",
        subjectKind,
        subjectId,
        datasourceId,
        fullAccess,
        len(tableNames),
        actor,
    )


async def deleteGrant(
    session: AsyncSession,
    *,
    grantId: int,
    actor: str,
) -> None:
    """删除单条表级授权（按授权行 id）。

    写审计在调用方事务内入队（调用方 commit + ``commitGrantWrite``）。
    """
    row = await session.get(DataPermissionGrant, grantId)
    if row is None:
        raise NotFoundError(MSG_DATA_PERM_GRANT_NOT_FOUND.format(id=grantId))
    await session.delete(row)
    await _audit.record(
        session,
        entity_type=AUDIT_ENTITY_TYPE,
        entity_id=row.datasource_id,
        action="DELETE",
        actor=actor,
        before={
            "grantId": row.id,
            "subjectType": row.subject_type,
            "subjectId": row.subject_id,
            "datasourceId": row.datasource_id,
            "tableName": row.table_name,
        },
    )
    await bumpPolicyVersion(
        session,
        datasourceIds=(row.datasource_id,),
        reason="data_permission_grant:delete",
    )
    logger.info(
        "表级授权删除：grant=%s subject=%s:%s ds=%s by %s",
        row.id,
        row.subject_type,
        row.subject_id,
        row.datasource_id,
        actor,
    )


async def setTableAclEnabled(
    session: AsyncSession,
    *,
    datasourceId: int,
    enabled: bool,
    actor: str,
) -> None:
    """打开/关闭某数据源的表级权限开关（``data_source.table_acl_enabled``）。

    关闭 = 回到上线前行为（不限表）；打开 = fail-closed（无授权行的用户查不了表）。

    **停用数据源也允许改开关** —— 停用源必须仍可被治理（管理面不得调用
    ``ensureDatasourceActive``）。
    """
    datasource = await _loadDatasource(session, datasourceId=datasourceId)
    before = datasourceAuditSnapshot(datasource)
    datasource.table_acl_enabled = enabled
    await session.flush()
    await _audit.record(
        session,
        entity_type="data_source",
        entity_id=datasourceId,
        action="UPDATE",
        actor=actor,
        before=before,
        after=datasourceAuditSnapshot(datasource),
    )
    # 开关本身也是判定输入 ⇒ 必须推进版本，否则其它进程仍按旧开关服务。
    await bumpPolicyVersion(
        session,
        datasourceIds=(datasourceId,),
        reason="data_source:table_acl_enabled",
    )
    logger.info("表级权限开关变更：ds=%s enabled=%s by %s", datasourceId, enabled, actor)


async def commitGrantWrite(session: AsyncSession) -> None:
    """提交授权写事务并清空有效授权缓存（60s TTL 必须立即失效）。"""
    await session.commit()
    getDataPermissionService().clearCache()


# ---------------------------------------------------------------------------
# 读面
# ---------------------------------------------------------------------------


async def listGrants(
    session: AsyncSession,
    *,
    datasourceId: int,
) -> list[DataPermissionGrant]:
    """列出某数据源上的全部表级授权行（按主体 + 表名稳定排序）。"""
    rows = (
        await session.execute(
            select(DataPermissionGrant)
            .where(DataPermissionGrant.datasource_id == datasourceId)
            .order_by(
                DataPermissionGrant.subject_type,
                DataPermissionGrant.subject_id,
                DataPermissionGrant.table_name,
            )
        )
    ).scalars().all()
    return list(rows)


# ---------------------------------------------------------------------------
# 内部助手
# ---------------------------------------------------------------------------


def _normalizeSubjectType(subjectType: str) -> str:
    """主体类型归一（只接受 USER / ROLE / ORGANIZATION）。"""
    kind = str(subjectType or "").strip().upper()
    if kind not in _SUBJECT_MODELS:
        raise ValidationError(f"未知的授权主体类型：{subjectType!r}")
    return kind


async def _assertSubjectExists(
    session: AsyncSession,
    *,
    subjectKind: str,
    subjectId: int,
) -> None:
    """主体存在性校验（主体表 PK；查不到 ⇒ 404）。"""
    model = _SUBJECT_MODELS[subjectKind]
    row = await session.get(model, subjectId)
    if row is None:
        raise NotFoundError(
            MSG_DATA_PERM_SUBJECT_NOT_FOUND.format(
                subjectType=subjectKind, subjectId=subjectId
            )
        )


async def _loadDatasource(session: AsyncSession, *, datasourceId: int) -> DataSource:
    """数据源存在性校验（查不到 ⇒ 404）。"""
    datasource = await session.get(DataSource, datasourceId)
    if datasource is None:
        raise NotFoundError(f"数据源 {datasourceId} 不存在")
    return datasource


async def _resolveTableNames(
    session: AsyncSession,
    *,
    datasourceId: int,
    fullAccess: bool,
    tables: list[str],
) -> list[str | None]:
    """把请求的表名列表解析成落库值列表（``None`` = 全表授权行）。

    - ``fullAccess=True`` ⇒ ``[None]``（一行全表授权；``tables`` 被忽略 ——
      全表授权已覆盖任何表清单，叠加只会自相矛盾）。
    - ``fullAccess=False`` + 空表清单 ⇒ ``[]``（清空该作用域）。
    - 否则逐个归一 + 校验存在性（找不到 ⇒ 400，**fail-closed**）。
    """
    if fullAccess:
        return [None]
    if not tables:
        return []

    allowed = await loadSchemaTableNames(session, datasourceId=datasourceId)
    if not allowed:
        # 该数据源没有 schema 缓存 ⇒ 表名无法校验 ⇒ 拒绝授权（fail-closed）。
        raise ValidationError(
            MSG_DATA_PERM_SCHEMA_CACHE_EMPTY.format(datasourceId=datasourceId)
        )

    resolved: list[str] = []
    for raw in tables:
        normalized = normalizeTableName(raw)
        if normalized is None:
            raise ValidationError(MSG_DATA_PERM_INVALID_TABLE.format(table=raw))
        if normalized not in allowed and raw.strip().upper() not in allowed:
            raise ValidationError(
                MSG_DATA_PERM_TABLE_NOT_FOUND.format(
                    table=raw, datasourceId=datasourceId
                )
            )
        resolved.append(normalized)
    return sorted(set(resolved))


async def loadSchemaTableNames(
    session: AsyncSession,
    *,
    datasourceId: int,
) -> set[str]:
    """某数据源 schema 缓存里的全部表名（裸名 ∪ owner 限定名，大写）。

    与 ``recall_datasource_filter`` **同口径**（同一份 ``buildSchemaTableIndex``
    实现 + 同一份脏值过滤），避免授权表集合与召回过滤漂移。
    """
    rows = (
        await session.execute(
            select(SchemaCache).where(SchemaCache.datasource_id == datasourceId)
        )
    ).scalars().all()
    names: set[str] = set()
    for row in rows:
        index = buildSchemaTableIndex(sanitizeSchemaData(row.schema_data))
        names |= set(index.bareNames) | set(index.qualifiedNames)
    return names


async def _readScopeState(
    session: AsyncSession,
    *,
    subjectKind: str,
    subjectId: int,
    datasourceId: int,
) -> dict[str, object]:
    """读某主体在某数据源上的现有授权状态（审计 before 快照）。

    只 SELECT 列（不载入 ORM 实例）—— 否则被删的行仍留在会话 identity map 里，
    与随后的 set-replace 删除互相干扰。
    """
    rows = (
        await session.execute(
            select(DataPermissionGrant.table_name).where(
                DataPermissionGrant.subject_type == subjectKind,
                DataPermissionGrant.subject_id == subjectId,
                DataPermissionGrant.datasource_id == datasourceId,
            )
        )
    ).scalars().all()
    tableNames = [name for name in rows if name is not None]
    return {
        "subjectType": subjectKind,
        "subjectId": subjectId,
        "datasourceId": datasourceId,
        "fullAccess": any(name is None for name in rows),
        "tables": sorted(tableNames),
    }
