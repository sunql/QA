"""数据源 CRUD 服务。

负责 DataSource 的创建/查询/更新/删除与连接测试：
- 主机白名单校验（DATASOURCE_HOST_ALLOWLIST）
- 密码 Fernet 加密存储，读 DTO 永不返回
- 默认数据源排他性（同一时刻仅一个 is_default=True）
- 连接参数变更时释放缓存的业务库适配器
- **L0 可见性判定的单一来源**（``isDatasourceVisible`` / ``assertDatasourceVisible``）
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.dependencies import CurrentUser
from app.domain.exceptions import (
    ConflictError,
    DataSourceInactiveError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from app.domain.models import DataSource, KpiCatalog
from app.domain.role_codes import join_role_codes, parse_role_codes
from app.domain.schemas import (
    DataSourceCreate,
    DataSourceTestRequest,
    DataSourceTestResponse,
    DataSourceUpdate,
)
from app.infrastructure.business_db_pool import build_adapter, dispose_adapter
from app.infrastructure.security.crypto import decryptApiKey, encryptApiKey
from app.models.rbac import ADMIN_ROLE_CODE
from app.services.audit_service import AuditService
from app.services.messages_zh import (
    MSG_DATASOURCE_ACCESS_DENIED,
    MSG_DATASOURCE_CONNECT_FAILED,
    MSG_DATASOURCE_HAS_KPI_BINDINGS,
    MSG_DATASOURCE_HOST_ALLOWLIST_DETAIL,
    MSG_DATASOURCE_HOST_NOT_ALLOWED,
    MSG_DATASOURCE_INACTIVE,
    MSG_DATASOURCE_NAME_EXISTS,
    MSG_DATASOURCE_NOT_FOUND,
)

logger = logging.getLogger(__name__)

_audit = AuditService()


def ensureDatasourceActive(ds: DataSource) -> None:
    """停用源（is_active=false）禁止进入消费链路（C 方案 fail-closed）。

    消费入口（chat / research / L4 / 反射 / 召回过滤）在拿到数据源后调用本
    校验：停用 ⇒ ``DataSourceInactiveError``（``ConflictError`` 子类 ⇒ 409）。
    **管理面不得调用**（停用源必须仍可查看/启用，设计 §2.2）。
    """
    if ds.is_active is False:
        raise DataSourceInactiveError(MSG_DATASOURCE_INACTIVE.format(id=ds.id))
    # ⚠️ 只拦**显式 False**：DB 列 nullable=False default=True ⇒ 生产行不可能是
    # None；is_active=None 只出现在内存构造对象（测试桩/种子）⇒ 拦它会把
    # 「未落库」误判成「已停用」⇒ 整条 QUERY 管线测试假数据全炸。


def isDatasourceVisible(
    visibleRoles: str | None,
    roleCodes: Sequence[str],
    *,
    isAdmin: bool,
) -> bool:
    """数据源对该用户是否可见（**L0 可见性判定的单一来源**）。

    口径（与 ``app.domain.role_codes.parse_role_codes`` 严格同源）：
    - ``isAdmin`` ⇒ 恒可见（超管旁路，与菜单权限一致）；
    - ``visible_roles`` 为 NULL/空/仅空白 ⇒ **全员可见**（向后兼容存量行）；
    - 否则用户角色码与可见角色码**任一相交** ⇒ 可见。

    ⚠️ **角色码大小写敏感**（``"buyer"`` ≠ ``"Buyer"``）：``parse_role_codes``
    只去空白、不做大小写归一 ⇒ 判定口径与解析口径必须一致（仓内既有断言
    ``test_home_dashboard_service.py::test_role_match_is_case_sensitive`` 钉住）。

    ⚠️ 首页统计也调本函数 ⇒ 不会出现「首页说不可见、查询却能跑」的两套口径
    （设计 §8.2「判定规则单一来源」）。
    """
    if isAdmin:
        return True
    codes = parse_role_codes(visibleRoles)
    if not codes:
        return True
    return bool(set(codes) & set(roleCodes))


def assertDatasourceVisible(ds: DataSource, user: CurrentUser) -> None:
    """断言该用户可见该数据源；不可见 ⇒ ``PermissionDeniedError``（403）。

    与 ``ensureDatasourceActive`` **职责分离**：
    - 停用（``is_active=false``）⇒ 409 ``DataSourceInactiveError``（资源自身状态）；
    - 不可见（角色不命中 ``visible_roles``）⇒ 403 ``PermissionDeniedError``。

    两者互不替代：停用源**仍要可见**才谈得上「停用」，而不可见的源即使启用
    也不许访问。消费入口（chat 会话创建等）在拿到数据源后依次调用两个守卫。

    错误体带 ``details.code = "DATASOURCE_ACCESS_DENIED"``（设计 §15），
    便于前端按错误码分流；**不回显** ``visible_roles`` 等内部状态（防枚举侧信道）。
    """
    if isDatasourceVisible(
        ds.visible_roles,
        user.roles,
        isAdmin=ADMIN_ROLE_CODE in (user.roles or ()),
    ):
        return
    logger.info(
        "数据源可见性拒绝 ds=%s actor=%s", ds.id, user.userId,
    )
    raise PermissionDeniedError(
        MSG_DATASOURCE_ACCESS_DENIED,
        details={"code": "DATASOURCE_ACCESS_DENIED"},
    )


class DataSourceService:
    """数据源管理服务。"""

    async def create(
        self,
        session: AsyncSession,
        dto: DataSourceCreate,
        createdBy: str | None,
        actor: CurrentUser | None = None,
    ) -> DataSource:
        """创建数据源。name 唯一，主机须在白名单内。"""
        _validateHost(dto.host)
        await _assertNameUnique(session, dto.name)

        if dto.is_default:
            await _clearOtherDefaults(session, keepId=None)

        # 版本来源优先级：用户显式值 > best-effort 探测（方言分发的关键输入，
        # 尤其 Oracle 11g 与 12c+ 的分页语法分歧）。探测失败不阻断创建。
        oracleVersion = dto.oracle_version
        if oracleVersion is None:
            oracleVersion = await _probeServerVersion(
                dto.type, dto.host, dto.port,
                dto.database_name, dto.username, dto.password,
            )

        ds = DataSource(
            name=dto.name,
            type=dto.type,
            host=dto.host,
            port=dto.port,
            database_name=dto.database_name,
            username=dto.username,
            password_encrypted=encryptApiKey(dto.password),
            description=dto.description,
            is_active=dto.is_active,
            is_default=dto.is_default,
            created_by=createdBy,
            oracle_version=oracleVersion,
            # 可见角色：DTO 是 list[str]，列是逗号串 ⇒ 必须转（不转会被静默丢弃）
            visible_roles=join_role_codes(dto.visible_roles),
        )
        session.add(ds)
        await session.flush()
        await _audit.record(
            session,
            entity_type="data_source",
            entity_id=ds.id,
            action="CREATE",
            actor=actor.userId if actor else createdBy or "anonymous",
            actor_departments=actor.departments if actor else None,
            after=_datasourceToDict(ds),
        )
        await session.commit()
        await session.refresh(ds)
        logger.info("创建数据源 id=%s name=%s type=%s", ds.id, ds.name, ds.type)
        return ds

    async def list(
        self,
        session: AsyncSession,
        *,
        activeOnly: bool = False,
        roleCodes: Sequence[str] | None = None,
        isAdmin: bool = False,
    ) -> list[DataSource]:
        """列出数据源，默认源置顶。

        ⚠️ **可见性过滤只在 ``roleCodes`` 显式传入时生效**：
        - ``roleCodes=None`` ⇒ **不过滤**（系统/内部调用方：研究侧挑默认源等，
          那里没有用户身份上下文）；
        - ``roleCodes`` 传入 ⇒ 按 ``isDatasourceVisible`` 过滤（``admin`` 恒可见）。

        HTTP 列表端点**必须**显式传入当前用户的 ``roleCodes``（见
        ``app/api/v1/datasource.py::listDataSources``）⇒ L0 可见性在服务端生效
        （设计 §8.2「列表过滤」）。
        """
        stmt = select(DataSource).order_by(DataSource.is_default.desc(), DataSource.id)
        if activeOnly:
            stmt = stmt.where(DataSource.is_active.is_(True))
        result = await session.execute(stmt)
        rows = list(result.scalars().all())
        if roleCodes is None:
            return rows
        return [
            ds for ds in rows
            if isDatasourceVisible(ds.visible_roles, roleCodes, isAdmin=isAdmin)
        ]

    async def get(self, session: AsyncSession, datasourceId: int) -> DataSource:
        """按 id 获取，不存在抛 NotFoundError。"""
        ds = await session.get(DataSource, datasourceId)
        if ds is None:
            raise NotFoundError(MSG_DATASOURCE_NOT_FOUND.format(id=datasourceId))
        return ds

    async def update(
        self,
        session: AsyncSession,
        datasourceId: int,
        dto: DataSourceUpdate,
        actor: CurrentUser | None = None,
    ) -> DataSource:
        """部分更新。password 非空时重新加密；连接参数变更时释放缓存适配器。"""
        ds = await self.get(session, datasourceId)
        before_state = _datasourceToDict(ds)
        updates = dto.model_dump(exclude_unset=True)

        plainPassword = updates.pop("password", None)
        passwordChanged = bool(plainPassword)

        if "name" in updates and updates["name"] is not None and updates["name"] != ds.name:
            await _assertNameUnique(session, updates["name"], excludeId=datasourceId)

        if "host" in updates and updates["host"] is not None:
            _validateHost(updates["host"])

        if passwordChanged:
            ds.password_encrypted = encryptApiKey(plainPassword)

        # 检测连接参数是否变更，决定是否释放缓存适配器
        connChanged = any(
            field in updates and updates[field] is not None and updates[field] != getattr(ds, field)
            for field in ("type", "host", "port", "database_name", "username")
        )

        # 显式 null 语义（2026-12-08 终审 IMPORTANT-1）：
        # `exclude_unset=True` 已区分「未传字段」与「显式传 null」，未传的根本不进
        # `updates`；进了循环的 None 都是用户**主动清空**。`description` 清空即置 NULL；
        # `visible_roles` 清空必须写回 NULL（= 全员可见），否则前端「恢复全员可见」永远
        # 生效不了（`join_role_codes(None)` 也返回 None）。其余字段的 None 仍视为
        # 「不修改」（如 password 走独立分支、连接参数不允许清空）。
        NULLABLE_FIELDS = ("description", "visible_roles")
        for field, value in updates.items():
            if value is None and field not in NULLABLE_FIELDS:
                continue
            if field == "visible_roles":
                # DTO 是 list[str]，列是逗号串 ⇒ 必须转，否则把 list 塞进 VARCHAR
                # ⇒ flush 时 asyncpg DataError ⇒ 500。空数组 ⇒ None ⇒ 存 NULL
                # （= 全员可见）。
                value = join_role_codes(value)
            setattr(ds, field, value)

        if dto.is_default is True:
            await _clearOtherDefaults(session, keepId=datasourceId)

        # 版本补探测（best-effort，不覆盖任何已有值）：用户没显式给版本、且
        # （连接参数变了 或 版本仍为空）时，用**更新后**的最终参数重新探测。
        # 探测失败只记日志，保存照常。
        userSetVersion = updates.get("oracle_version") is not None
        if not userSetVersion and (connChanged or ds.oracle_version is None):
            probed = await _probeServerVersion(
                ds.type, ds.host, ds.port,
                ds.database_name, ds.username,
                plainPassword if passwordChanged else decryptApiKey(ds.password_encrypted),
            )
            if probed is not None and ds.oracle_version is None:
                ds.oracle_version = probed

        await session.flush()
        await _audit.record(
            session,
            entity_type="data_source",
            entity_id=ds.id,
            action="UPDATE",
            actor=actor.userId if actor else "anonymous",
            actor_departments=actor.departments if actor else None,
            before=before_state,
            after=_datasourceToDict(ds),
        )
        # 可见性 / 判权口径 / 启停都是判定输入 ⇒ 同一事务内推进统一版本（P0-07）。
        if {"visible_roles", "table_acl_asset_mode", "is_active"} & set(updates):
            from app.services.policy_version_service import bumpPolicyVersion

            await bumpPolicyVersion(
                session,
                datasourceIds=(ds.id,),
                reason="data_source:update_permission_inputs",
            )
        await session.commit()
        await session.refresh(ds)

        if connChanged or passwordChanged:
            await dispose_adapter(datasourceId)

        logger.info("更新数据源 id=%s fields=%s", datasourceId, list(updates.keys()))
        return ds

    async def delete(
        self,
        session: AsyncSession,
        datasourceId: int,
        actor: CurrentUser | None = None,
    ) -> None:
        """硬删除数据源并释放适配器；若删除的是默认源则提升首个启用源为默认。"""
        # F2 §4.3: 删前查 KPI 引用计数，>0 抛 409
        ref_count_result = await session.execute(
            select(func.count()).select_from(KpiCatalog).where(
                KpiCatalog.datasource_id == datasourceId
            )
        )
        ref_count = ref_count_result.scalar_one()
        if ref_count > 0:
            raise ConflictError(
                MSG_DATASOURCE_HAS_KPI_BINDINGS.format(id=datasourceId, count=ref_count)
            )

        ds = await self.get(session, datasourceId)
        wasDefault = ds.is_default
        before_state = _datasourceToDict(ds)
        await session.flush()
        await _audit.record(
            session,
            entity_type="data_source",
            entity_id=ds.id,
            action="DELETE",
            actor=actor.userId if actor else "anonymous",
            actor_departments=actor.departments if actor else None,
            before=before_state,
        )
        await session.delete(ds)
        try:
            await session.commit()
        except IntegrityError as exc:
            # 计数查询与删除之间的并发竞态：KPI 在窗口期内绑定了该源，
            # FK RESTRICT 在 commit 时兜底。映射为 409 而不是 500（计数可能过期，
            # 至少 1 个引用是确定的）。
            await session.rollback()
            raise ConflictError(
                MSG_DATASOURCE_HAS_KPI_BINDINGS.format(
                    id=datasourceId, count=max(ref_count, 1)
                )
            ) from exc
        await dispose_adapter(datasourceId)
        logger.info("删除数据源 id=%s", datasourceId)

        if wasDefault:
            await _promoteNextDefault(session)

    async def test_connection(self, dto: DataSourceTestRequest) -> DataSourceTestResponse:
        """测试连接（不持久化）。构建临时适配器并调用 test()，顺带探测服务端版本。"""
        _validateHost(dto.host)
        adapter = build_adapter(
            dto.type,
            dto.host,
            dto.port,
            dto.database_name,
            dto.username,
            dto.password,
        )
        try:
            success, message, rawVersion = await adapter.test()
        finally:
            await adapter.dispose()
        if not success:
            logger.warning("数据源连接测试失败 host=%s: %s", dto.host, message)
        return DataSourceTestResponse(
            success=success,
            message=message if success else MSG_DATASOURCE_CONNECT_FAILED.format(message=message),
            server_version=_normalizeServerVersion(rawVersion),
        )


# =============================================================================
# 辅助函数
# =============================================================================


def _normalizeServerVersion(raw: object | None) -> str | None:
    """把驱动的版本原文归一为短字符串（None 安全，超长截断防 banner 进字段）。

    SQLAlchemy 的 server_version_info 是 tuple（如 ("8","0","46")），oracledb 的
    conn.version 是 str（如 "19.0.0.0.0"）；两者都归一为点分/原文短串。
    """
    if raw is None:
        return None
    if isinstance(raw, (tuple, list)):
        normalized = ".".join(str(part) for part in raw if str(part))
    else:
        normalized = str(raw)
    normalized = normalized.strip()
    return normalized[:40] or None


async def _probeServerVersion(
    dsType: DataSourceType,
    host: str,
    port: int,
    databaseName: str,
    username: str,
    password: str,
) -> str | None:
    """best-effort 探测服务端版本：建临时适配器 → test() → 释放，失败只记日志。

    与 test_connection 的区别：这是 create/update 的内部探测，任何异常都不向上
    传播 —— 探测是增强，绝不能阻断数据源的创建/保存。
    """
    try:
        adapter = build_adapter(dsType, host, port, databaseName, username, password)
    except Exception:  # noqa: BLE001 - 探测失败不阻断
        logger.warning("版本探测构建适配器失败 host=%s", host, exc_info=True)
        return None
    try:
        success, _message, rawVersion = await adapter.test()
        if not success:
            return None
        return _normalizeServerVersion(rawVersion)
    except Exception:  # noqa: BLE001 - 探测失败不阻断
        logger.warning("版本探测失败 host=%s", host, exc_info=True)
        return None
    finally:
        await adapter.dispose()


def _validateHost(host: str) -> None:
    """主机白名单校验：配置了白名单且 host 不在其中则抛 ValidationError。"""
    allowlist = getSettings().datasourceHosts
    if allowlist and host not in allowlist:
        raise ValidationError(
            MSG_DATASOURCE_HOST_NOT_ALLOWED.format(host=host),
            detail=MSG_DATASOURCE_HOST_ALLOWLIST_DETAIL.format(hosts=", ".join(allowlist)),
        )


async def _assertNameUnique(
    session: AsyncSession, name: str, *, excludeId: int | None = None
) -> None:
    """校验名称唯一。"""
    stmt = select(DataSource.id).where(DataSource.name == name)
    if excludeId is not None:
        stmt = stmt.where(DataSource.id != excludeId)
    existing = await session.execute(stmt)
    if existing.scalar_one_or_none() is not None:
        raise ValidationError(MSG_DATASOURCE_NAME_EXISTS.format(name=name))


async def _clearOtherDefaults(session: AsyncSession, *, keepId: int | None) -> None:
    """取消其他数据源的默认标记。"""
    stmt = update(DataSource).where(DataSource.is_default.is_(True))
    if keepId is not None:
        stmt = stmt.where(DataSource.id != keepId)
    stmt = stmt.values(is_default=False)
    await session.execute(stmt)


async def _promoteNextDefault(session: AsyncSession) -> None:
    """删除默认源后，提升首个启用源为默认。"""
    stmt = (
        select(DataSource)
        .where(DataSource.is_active.is_(True))
        .order_by(DataSource.id)
        .limit(1)
    )
    result = await session.execute(stmt)
    nextDs = result.scalars().first()
    if nextDs is not None:
        nextDs.is_default = True
        await session.commit()
        logger.info("提升数据源 id=%s 为默认", nextDs.id)


def datasourceAuditSnapshot(ds: DataSource) -> dict:
    """数据源的审计快照（**公开**入口；跨模块引用私有名会漂移）。

    同一 ``entity_type="data_source"`` 的审计行必须同型（before/after 都是本快照）
    ⇒ 读审计的人看到的 diff 口径一致。
    """
    return _datasourceToDict(ds)


def _datasourceToDict(ds: DataSource) -> dict:
    """将 DataSource 模型实例转换为字典（审计用，不含密码）。"""
    # 可见角色与 API 契约**同型同义**：NULL ⇒ None（= 全员可见）；非 NULL ⇒
    # 逗号串解析出的数组（与 ``DataSourceRead`` 的 before-validator 逐字一致）。
    visibleRoles = (
        parse_role_codes(ds.visible_roles) if ds.visible_roles is not None else None
    )
    return {
        "id": ds.id,
        "name": ds.name,
        "type": ds.type.value if hasattr(ds.type, "value") else ds.type,
        "host": ds.host,
        "port": ds.port,
        "databaseName": ds.database_name,
        "username": ds.username,
        "description": ds.description,
        "isActive": ds.is_active,
        "isDefault": ds.is_default,
        "createdBy": ds.created_by,
        "oracleVersion": ds.oracle_version,
        # 表级权限开关（2026-12-09 批 P5）：进快照 ⇒ 审计里看得见
        # 「谁把哪个数据源的表级权限打开/关掉」。
        "tableAclEnabled": ds.table_acl_enabled,
        # 可见角色属访问控制字段 ⇒ 必须进审计快照，否则「谁把数据源改成只对
        # 某角色可见」在审计日志里不可见。
        # ⚠️ **存数组，不存逗号串**（2026-12-08 批 6 T3 收口）：API 契约里
        # ``visibleRoles`` 是 list[str] ⇒ 审计快照用**同名键 + 同型**，
        # 否则同名键跨契约异型（审计里是 str、API 里是 list），读审计的人
        # 得先猜这一层是不是逗号串。
        "visibleRoles": visibleRoles,
    }
