"""FastAPI 共享依赖。"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, Request, status
from jwt import ExpiredSignatureError, InvalidTokenError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings, getSettings
from app.domain.exceptions import PermissionDeniedError
from app.domain.models import Organization, Role, User, UserOrganization, UserRole
from app.domain.error_messages import (
    MSG_ACCOUNT_DISABLED,
    MSG_AUTH_REQUIRED,
    MSG_TOKEN_INVALID,
    MSG_TOKEN_EXPIRED,
    MSG_TOKEN_REVOKED,
)
from app.infrastructure.database import getDb
from app.infrastructure.request_scope import RequestScope, resetScope, setScope
from app.services.jwt_codec import decode_jwt

logger = logging.getLogger(__name__)


# Auth error codes (used in structured detail dict)
_AUTH_CODE_EXPIRED = "AUTH_EXPIRED"
_AUTH_CODE_INVALID = "AUTH_INVALID"
_AUTH_CODE_DISABLED = "AUTH_DISABLED"
_PERMISSION_CODE_DENIED = "PERMISSION_DENIED"


class AuthenticationFailed(HTTPException):
    """401: token 过期 / 无效 / 缺失（audit-fx-2.1）。

    与 PermissionDenied(403) 的区别：
    - 401：身份无法确认（重新登录即可解决）
    - 403：身份确认但权限不足（需要申请更高权限）
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": code, "message": message},
        )


class PermissionDenied(HTTPException):
    """403: 身份有效但权限不足（audit-fx-2.1）。

    用于 role/capability 检查失败。
    与 mustChangePasswordGuard 区别：后者返回 MUST_CHANGE_PASSWORD code，
    业务逻辑可据此做 UI 分流（弹修改密码框而非通用权限提示）。
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": code, "message": message},
        )


DEFAULT_STUB_ROLES: tuple[str, ...] = ("user", "admin")
"""stub auth 默认角色（dev/test 兜底）。

dev/test 下默认给 admin 角色，让未登录/未配 header 的前端调用也能通过
Phase 4.5 的 owner-based ACL，便于本地体验。生产部署必须关闭 stub auth
（AUTH_STUB_ENABLED=0），否则任意客户端可直接伪造 admin。
"""

DEFAULT_STUB_USER_ID = "anonymous"


@dataclass(frozen=True)
class CurrentUser:
    """当前用户（feat-user-auth，2026-09-20）。

    **三种解析路径**（按优先级）：
    1) Bearer JWT（``Authorization: Bearer <token>``）：decode 后查
       ``user_sessions`` 表验证 jti 未吊销 → DB 加载用户 + roles + orgs。
       填 ``jti`` / ``tokenExp`` 字段供后续登出 / 改密吊销用。
    2) Stub header（``X-User-Id`` + ``X-User-Roles`` + ``X-User-Departments``）：
       X-User-Id 命中 DB enabled 用户 → DB roles/departments；查无此人 →
       DEFAULT_STUB_ROLES 默认（dev 兜底）。
    3) ``anonymous`` 兜底：仅 stub 模式生效。

    ``dbUserId`` 字段：Bearer 路径恒为 DB 主键；stub 路径命中时也是 DB 主键，
    查无此人时为 ``None``。ACL / 审计都用 ``dbUserId`` 而非 ``userId`` 字符串
    （防「X-User-Id 任意字符串」伪造）。

    AUTH_MODE 开关（``app.config.Settings.authMode``）：
    - ``stub``（默认）：三种路径都可走
    - ``real``：仅 Bearer 路径有效；stub 头默认拒绝
      （``ALLOW_STUB_WHEN_REAL=true`` 允许过渡期并存）
    """

    userId: str = DEFAULT_STUB_USER_ID
    tenantId: str = "default"
    roles: tuple[str, ...] = DEFAULT_STUB_ROLES
    departments: tuple[str, ...] = ()
    dbUserId: int | None = None
    jti: str | None = None
    tokenExp: int | None = None

    @property
    def isRealIdentity(self) -> bool:
        """身份是否**经服务端校验**（JWT / 可信会话）。

        为什么不能只看 ``dbUserId is not None``：stub 头路径下 ``dbUserId`` 只说明
        「请求头里的用户名命中了某个 DB 账号」⇒ **任意客户端**都能冒充那个账号
        （发 ``X-User-Id: lead`` 即可）⇒ 只看它等于没校验。

        ``jti`` **只在 Bearer/JWT 路径**填（``authenticateBearer``）⇒
        ``jti is not None`` ⟺ 服务端验过签、查过 ``user_sessions``。
        ⇒ 治理写面（审批决策 / 取消实例）必须用本口径，而不是 ``dbUserId``。
        """

        return self.dbUserId is not None and self.jti is not None


async def getCurrentUser(
    authorization: str | None = Header(default=None, alias="Authorization"),
    xUserId: str | None = Header(default=None, alias="X-User-Id"),
    xTenantId: str | None = Header(default=None, alias="X-Tenant-Id"),
    xUserRoles: str | None = Header(default=None, alias="X-User-Roles"),
    xUserDepartments: str | None = Header(default=None, alias="X-User-Departments"),
    session: AsyncSession = Depends(getDb),
) -> CurrentUser:
    """从请求头解析当前用户（feat-user-auth 改造后）。

    Headers:
        Authorization: ``Bearer <jwt>`` 优先解析（real 模式强制）
        X-User-Id / X-User-Roles / X-User-Departments：stub 模式兜底
        X-Tenant-Id：租户 ID（默认 'default'）

    解析顺序（feat-user-auth，2026-09-20）：

    1) ``Authorization: Bearer <jwt>`` 解析：
       - decode JWT（验签+exp+iss+aud）
       - 同步查 ``user_sessions`` 表：``jti`` 命中 + ``revoked_at IS NULL``
         + ``expires_at > now()`` → 命中才放行（fail-closed）
       - 查 DB users 表（``enabled=True`` 才放行）
       - 加载 roles / organizations 列表

    2) AUTH_MODE=real 时，无 Bearer → 403（拒绝 stub 头）
       AUTH_MODE=stub 时，回退 stub 头解析（保持原有 dev 体验）

    3) ``anonymous`` 兜底：仅 stub 模式且 AUTH_STUB_ENABLED=1 时。

    安全护栏：
        - 启动期 main.py 校验：APP_ENV=production 时 AUTH_MODE=real 且
          JWT_SECRET ≥ 32 字节，否则 ERROR 日志告警（fail-soft，不阻塞启动）
        - 反向代理（nginx）剥离客户端传来的 ``Authorization`` / ``X-User-*`` 头
    """
    settings = getSettings()

    # 优先级 1: Bearer JWT（两种模式都尝试解析）
    if authorization and authorization.lower().startswith("bearer "):
        return await authenticateBearer(authorization, xTenantId, session)

    # 优先级 2: stub 头解析
    if settings.authMode == "real" and not settings.allowStubWhenReal:
        # real 模式强制要求 Bearer
        raise PermissionDeniedError(MSG_AUTH_REQUIRED)

    if not settings.authStubEnabled:
        raise PermissionDeniedError(
            "Stub auth 未启用：生产环境必须由 JWT/IdP 解析用户身份，"
            "或设置 AUTH_STUB_ENABLED=1（仅 dev/test）"
        )

    base = _buildCurrentUser(
        userId=xUserId,
        tenantId=xTenantId,
        rolesHeader=xUserRoles,
        departmentsHeader=xUserDepartments,
    )
    dbUser = await _resolveDbUser(session, base.userId)
    if dbUser is None:
        return base
    roles, departments = await _loadDbRolesAndOrgs(session, dbUser.id)
    return CurrentUser(
        userId=base.userId,
        tenantId=base.tenantId,
        roles=roles,
        departments=departments,
        dbUserId=dbUser.id,
    )


async def authenticateBearer(
    authorization: str,
    tenantId: str | None,
    session: AsyncSession,
) -> CurrentUser:
    """校验 ``Authorization: Bearer <jwt>`` 并返回 CurrentUser。

    从 ``getCurrentUser`` 的 Bearer 分支**原样抽出**（2026-09-30 安全批次），
    让不经过 FastAPI 依赖注入的调用方（``/mcp`` 的 ASGI 中间件）复用同一条
    身份链路 —— 否则各写一份必然漂移（本仓已有 docs 漂移先例）。

    与 ``getCurrentUser`` 的差别只有「谁来剥前缀」：本函数接收**完整头值**
    （形如 ``"Bearer eyJ..."``），内部自己剥；调用方需先确认 ``bearer `` 前缀
    （前缀判定仍在 ``getCurrentUser`` 里，语义不变）。

    Args:
        authorization: 完整 Authorization 头值（含 ``Bearer `` 前缀）。
        tenantId: X-Tenant-Id 头值；None → ``"default"``。
        session: 已打开的 AsyncSession（本函数只读，不 commit）。

    Returns:
        校验通过的 CurrentUser（含 ``jti`` / ``tokenExp`` / ``dbUserId``）。

    Raises:
        PermissionDeniedError: 验签失败 / jti 或 sub 缺失 / session 已吊销或过期
            / 用户不存在或已禁用。消息常量与 ``getCurrentUser`` 逐字一致。
    """
    token = authorization[7:].strip()
    try:
        payload = decode_jwt(token)
    except ExpiredSignatureError as exc:
        logger.warning("JWT 已过期: %s", exc)
        raise AuthenticationFailed(_AUTH_CODE_EXPIRED, MSG_TOKEN_EXPIRED) from exc
    except InvalidTokenError as exc:
        logger.warning("JWT 解析失败: %s", exc)
        raise AuthenticationFailed(_AUTH_CODE_INVALID, MSG_TOKEN_INVALID) from exc

    jti = payload.get("jti", "")
    sub = payload.get("sub", "")
    if not jti or not sub:
        raise AuthenticationFailed(_AUTH_CODE_INVALID, MSG_TOKEN_INVALID)

    # 同步查 user_sessions 验证 session 未吊销（fail-closed）
    from app.models.rbac import UserSession  # 避免循环依赖

    session_row = (
        await session.execute(
            select(UserSession).where(
                UserSession.jti == jti,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > __import__("datetime").datetime.now(
                    __import__("datetime").timezone.utc
                ),
            )
        )
    ).scalar_one_or_none()
    if session_row is None:
        raise AuthenticationFailed(_AUTH_CODE_EXPIRED, MSG_TOKEN_REVOKED)

    # 查 DB user
    try:
        user_id = int(sub)
    except ValueError as exc:
        raise AuthenticationFailed(_AUTH_CODE_INVALID, MSG_TOKEN_INVALID) from exc
    user = await session.get(User, user_id)
    if user is None:
        raise PermissionDeniedError(MSG_AUTH_REQUIRED)
    if not user.enabled:
        raise AuthenticationFailed(_AUTH_CODE_DISABLED, MSG_ACCOUNT_DISABLED)

    roles, departments = await _loadDbRolesAndOrgs(session, user_id)
    return CurrentUser(
        userId=user.username,
        tenantId=tenantId or "default",
        roles=roles,
        departments=departments,
        dbUserId=user_id,
        jti=jti,
        tokenExp=payload.get("exp"),
    )


async def _resolveDbUser(session: AsyncSession, username: str) -> User | None:
    """按 users.username 精确匹配；查无此人 / 未启用 / anonymous → None（走桩回退）。"""
    if not username or username == DEFAULT_STUB_USER_ID:
        return None
    row = (
        await session.execute(select(User).where(User.username == username))
    ).scalar_one_or_none()
    if row is None or not row.enabled:
        return None
    return row


async def buildCurrentUserForUserId(
    session: AsyncSession, userId: str
) -> CurrentUser | None:
    """按 `userId`（= users.username）还原完整的 CurrentUser；查无此人 ⇒ None。

    用途：**编排运行里的工具上下文**。`agent_orchestration_runner` 只把
    `run.created_by`（用户名）作为 ``actor`` 传给工具，没有请求级
    ``getCurrentUser``；文档类工具需要用户身份做密级过滤，缺了就只能
    fail-closed（2026-11-21 实测：合同/制度检索全部「缺少用户身份」）。
    查不到（stub id / 已删用户）⇒ 返回 None，调用方继续 fail-closed。
    """
    dbUser = await _resolveDbUser(session, userId)
    if dbUser is None:
        return None
    roles, departments = await _loadDbRolesAndOrgs(session, dbUser.id)
    return CurrentUser(
        userId=userId,
        tenantId="default",
        roles=roles,
        departments=departments,
        dbUserId=dbUser.id,
    )


async def buildCurrentUserForDbUserId(
    session: AsyncSession, dbUserId: int | None
) -> CurrentUser | None:
    """按 **users.id**（int）还原完整的 CurrentUser；查无此人/未启用 ⇒ None。

    与 :func:`buildCurrentUserForUserId`（按 username）的区别：调度表
    ``agent_schedule.user_id`` 存的是**主键**（0202 迁移）⇒ 需要按 id 还原。

    用途：定时作业以「调度所属用户」的身份执行（数据表权限分支 0202）——
    身份不可还原时调用方必须 fail-closed（跳过该次执行），**不得**回落
    system 作用域（那会跳过 L0 + L1 全部守卫）。
    """
    if dbUserId is None:
        return None
    row = (
        await session.execute(select(User).where(User.id == dbUserId))
    ).scalar_one_or_none()
    if row is None or not row.enabled:
        return None
    roles, departments = await _loadDbRolesAndOrgs(session, row.id)
    return CurrentUser(
        userId=row.username,
        tenantId="default",
        roles=roles,
        departments=departments,
        dbUserId=row.id,
    )


async def _loadDbRolesAndOrgs(
    session: AsyncSession, user_id: int
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """加载 DB 用户的角色 code 与组织 code（owner-based ACL 的 departments 语义）。"""
    roles = tuple(
        (
            await session.execute(
                select(Role.code)
                .join(UserRole, UserRole.role_id == Role.id)
                .where(UserRole.user_id == user_id)
                .order_by(Role.id)
            )
        ).scalars().all()
    )
    orgs = tuple(
        (
            await session.execute(
                select(Organization.code)
                .join(
                    UserOrganization,
                    UserOrganization.organization_id == Organization.id,
                )
                .where(UserOrganization.user_id == user_id)
                .order_by(Organization.id)
            )
        ).scalars().all()
    )
    return roles, orgs


def _splitCsv(headerValue: str | None) -> tuple[str, ...]:
    """逗号分隔字符串 → 去空白 + 跳空段 → tuple。"""
    if not headerValue:
        return ()
    return tuple(p.strip() for p in headerValue.split(",") if p.strip())


def _buildCurrentUser(
    *,
    userId: str | None,
    tenantId: str | None,
    rolesHeader: str | None,
    departmentsHeader: str | None,
) -> CurrentUser:
    """从 header 原始值组装 CurrentUser。

    拆成纯函数：(1) 不依赖 FastAPI Header 对象，方便单测；
    (2) 解析逻辑可独立验证（不去重写 `getCurrentUser` 全文）。
    """
    roles = _splitCsv(rolesHeader) or DEFAULT_STUB_ROLES
    departments = _splitCsv(departmentsHeader)
    return CurrentUser(
        userId=userId or DEFAULT_STUB_USER_ID,
        tenantId=tenantId or "default",
        roles=roles,
        departments=departments,
    )


def getSettingsDep() -> Settings:
    """FastAPI 依赖：注入只读 Settings。"""
    return getSettings()


async def getSessionDep(session: AsyncSession = Depends(getDb)) -> AsyncIterator[AsyncSession]:
    """FastAPI 依赖：注入数据库会话。"""
    yield session


async def getDataAccessScope(
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    request: Request = None,  # type: ignore[assignment]
) -> AsyncIterator[None]:
    """FastAPI 依赖：把当前用户写成 ``RequestScope``（spec §7.1，执行层守卫的唯一身份源）。

    - ``scope_kind`` **恒为 ``user"``：HTTP 请求绝不自动豁免为 ``system``；
    - ``user_id = user.dbUserId``（int）——不是 ``userId`` 字符串：表授权以
      主体表 PK 对齐，字符串可伪造且无法与 ``data_permission_grant`` 比对；
    - ``datasource_id=None``：路由层拿不到「本次执行选定的源」的通用解析，
      适配器自持的 ``datasourceId`` 才是权威（守卫按它读授权、做 L0）；
    - ``role_ids`` / ``organization_ids``：**主体表主键**（P0-01 结构化授权
      需要 —— 授权行的 ``subject_id`` 是 PK，用 code 会命中别人的授权）；
    - ``application``：入口面标识（由请求路径推导，见 ``_applicationFromPath``）；
    - ``username``：当前主体的用户名（行级谓词 SELF 绑定值）；
    - 请求结束 ``reset`` 回上一个作用域（与 ``mcp_auth`` 的 Token 范式同构）。

    未认证 / stub 匿名用户的 ``dbUserId`` 可能为 None：作用域**不因此降级为
    system** —— 守卫会在 ``table_acl_enabled=true`` 时 fail-closed
    （503），这是设计接受的安全默认。

    ⚠️ 必须是 **async generator**：同步生成器依赖由 FastAPI 丢进线程池，
    ``setScope`` 在线程 A 建 Token，``resetScope`` 在事件循环 Context B 执行
    ⇒ ``Token was created in a different Context``（实测）。async 依赖与
    endpoint 同一 task ⇒ ContextVar 正确传播/还原。
    """
    roleIds, organizationIds = await _loadSubjectIds(
        session, user_id=user.dbUserId
    )
    token = setScope(
        RequestScope(
            scope_kind="user",
            user_id=user.dbUserId,
            role_codes=tuple(user.roles or ()),
            role_ids=roleIds,
            organization_ids=organizationIds,
            application=_applicationFromPath(request),
            username=user.userId,
            trace_id=_traceIdOf(request),
        )
    )
    try:
        yield
    finally:
        resetScope(token)


async def _loadSubjectIds(
    session: AsyncSession, *, user_id: int | None
) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """加载主体的**角色主键**与**组织主键**（P0-01 结构化授权用）。

    ⚠️ 授权行的 ``subject_id`` 是**主体表 PK**（不是 code）⇒ 用 code 去查会
    命中别人的授权（越权）。查不到（未认证 / DB 异常）⇒ 返回空元组 ⇒ 该来源的
    授权**不生效**（保守方向：少授权 ⇒ 拒绝，不是越权）。

    ⚠️ 读失败**不抛异常**：作用域填充失败不应让整个请求 500（身份本身已由
    ``getCurrentUser`` 解析过）；缺主体 ⇒ 资产口径下少授权 ⇒ 拒绝。
    """
    if user_id is None:
        return (), ()
    try:
        roleIds = tuple(
            (
                await session.execute(
                    select(UserRole.role_id).where(UserRole.user_id == user_id)
                )
            )
            .scalars()
            .all()
        )
        organizationIds = tuple(
            (
                await session.execute(
                    select(UserOrganization.organization_id).where(
                        UserOrganization.user_id == user_id
                    )
                )
            )
            .scalars()
            .all()
        )
    except Exception:  # noqa: BLE001 - 作用域补充信息缺失不应阻断请求
        return (), ()
    return roleIds, organizationIds


#: 入口面标识 → 路径前缀（``/api/v1/chat`` ⇒ ``chat``）。
_APPLICATION_PREFIXES: tuple[tuple[str, str], ...] = (
    ("/api/v1/chat", "chat"),
    ("/api/v1/agent", "agent"),
    ("/api/v1/research", "research"),
    ("/api/v1/procurement", "procurement"),
    ("/api/v1/data-quality", "data_quality"),
    ("/api/v1/datasources", "datasource"),
    ("/api/v1/evaluation", "evaluation"),
    ("/api/v1/sessions", "session"),
    ("/api/v1/kpi", "kpi"),
    ("/api/v1/features", "feature"),
    ("/api/v1/documents", "document"),
    ("/api/v1/ontology", "ontology"),
    ("/api/v1/local-import", "local_import"),
)


def _applicationFromPath(request: Request | None) -> str:
    """请求路径 → 入口面标识（契约必填项）。

    匹配不到 ⇒ ``"unknown"``（**不**阻断判定：入口面只用于审计与「应用范围」
    交集，不参与放行/拒绝的核心判定）。
    """
    if request is None:
        return "unknown"
    path = request.url.path
    for prefix, application in _APPLICATION_PREFIXES:
        if path.startswith(prefix):
            return application
    return "unknown"


def _traceIdOf(request: Request | None) -> str:
    """链路追踪 id（审计用；优先 ``X-Trace-Id`` 头，其次 FastAPI 的 request id）。"""
    if request is None:
        return ""
    traceId = request.headers.get("X-Trace-Id", "").strip()
    if traceId:
        return traceId
    return str(getattr(request.state, "request_id", "") or "")


async def getAdminOnlyActor(
    user: CurrentUser = Depends(getCurrentUser),
) -> CurrentUser:
    """admin-only 审计 API 的 actor 派生（feat-audit-history-api Task 1）。

    与 assertCanModify 模式平行：调用方只需 ``_admin: CurrentUser = Depends(getAdminOnlyActor)``，
    非 admin 直接 403，无需 service 层重复校验。

    设计要点：
    - 角色检查直接读 ``user.roles``（已由 getCurrentUser 解析 headers 完成），
      不要再调一次 _buildCurrentUser，避免解析逻辑漂移。
    - 缺省 stub auth 默认带 admin（DEFAULT_STUB_ROLES），所以 dev/test 默认放行；
      生产 stub 关闭后由反向代理剥离 X-User-* 头保证安全。
    - ``user.roles or []`` 兼容手工构造的 CurrentUser(roles=None) 场景。
    """
    if "admin" not in (user.roles or []):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="仅 admin 可访问审计 API",
        )
    return user


async def requireAdmin(
    user: CurrentUser = Depends(getCurrentUser),
) -> CurrentUser:
    """写模型配置 API 的 admin 守卫（audit-fx-1.1）。

    非 admin 直接 403（audit-fx-2.1 升级为 PermissionDenied 结构化 detail）。
    """
    if "admin" not in (user.roles or []):
        raise PermissionDenied(
            code=_PERMISSION_CODE_DENIED,
            message="需要 admin 角色",
        )
    return user


ALLOWED_PATHS_WHEN_MUST_CHANGE = frozenset({
    "/api/v1/auth/me",
    "/api/v1/auth/change-password",
    "/api/v1/auth/logout",
})

async def mustChangePasswordGuard(
    request: Request,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> None:
    """must_change_password 强制守卫（audit-fx-1.3）。

    用户 must_change_password=True 时只允许访问白名单路径（/auth/me、
    /auth/change-password、/auth/logout），其他业务端点一律 403。
    白名单路径不走本守卫（通过路由 ``dependencies=[]`` 覆盖）。
    """
    if not user.dbUserId:
        return
    from app.models.rbac import User
    from sqlalchemy import select

    result = await session.execute(
        select(User.must_change_password).where(User.id == user.dbUserId)
    )
    must_change = result.scalar_one_or_none()
    if not must_change:
        return
    path = request.url.path
    if path not in ALLOWED_PATHS_WHEN_MUST_CHANGE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "MUST_CHANGE_PASSWORD", "message": "必须先修改密码"},
        )


def getSessionFactoryDep() -> async_sessionmaker[AsyncSession]:
    """批处理型端点用的会话工厂（createRelation 自带 commit ⇒ 需独立 session）。"""
    from app.infrastructure.database import getSessionFactory

    return getSessionFactory()
