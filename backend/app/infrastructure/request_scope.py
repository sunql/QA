"""数据访问请求作用域（``RequestScope``）身份载体。

## 为什么用 ContextVar

业务库统一漏斗 ``execute_read_only`` 有 **69 处** 调用点，逐个加身份参数既不
现实、也容易漏接（漏一个就是越权后门）。ContextVar 由 HTTP 依赖 / 作业入口在
调用前 ``set``、返回后 ``reset``，恰是「随执行单元生命周期存在」的语义 ——
调用点零改动即可让守卫拿到身份。范式与 ``api/mcp_auth.py`` 的
``mcpCurrentUser`` 完全同构。

## fail-closed 原则

**默认值是 ``None``（无作用域）**。守卫看到 ``None`` 必须抛
``TableAclUnavailable`` —— 绝不把「没有用户」推断成「系统内部 SQL」。
``scope_kind="system"`` 只能由内部代码**显式**设置（HTTP 请求一律 ``user``）。

## 字段口径

- ``user_id`` 是 **元数据库 users.id（dbUserId, int）**，不是字符串用户名 ——
  授权解析用主体表 PK，字符串可伪造且无法与 ``data_permission_grant`` 对齐。
- ``role_codes`` 是 **角色 code 字符串**（用于 L0 ``visible_roles`` 判定与
  admin 旁路；表级授权解析仍从 DB 重新 join 角色，不信任这里）。
- ``role_ids`` 是 **角色主键**（``roles.id``）—— 结构化资产授权的
  ``subject_id`` 是主体表 PK，用 code 会命中别人的授权（越权）。
- ``organization_ids`` 是 **组织主键**（``organizations.id``），同上。
- ``datasource_id`` 是本次执行**选定**的数据源；与 adapter 自持的 id 不一致时
  守卫 fail-closed（防 ``get_adapter`` 传错 id 查错源授权集）。
- ``application`` 是入口面标识（``chat`` / ``agent`` / ``export`` / …）——
  P0-01 统一权限契约的一部分（审计与「应用范围」交集判定）。
- ``username`` 是当前主体的用户名（员工号）—— 行级谓词 ``source=SELF`` 的
  绑定值（采购员只看自己的订单）。
"""

from __future__ import annotations

from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from typing import Literal

ScopeKind = Literal["user", "system"]

_VALID_SCOPE_KINDS: frozenset[str] = frozenset({"user", "system"})


@dataclass(frozen=True)
class RequestScope:
    """当前执行单元的数据访问身份。

    Args:
        scope_kind: ``"user"``（终端用户请求）/ ``"system"``（内部显式豁免）。
        user_id: 元数据库 users.id；stub/匿名身份可能为 None（表级 ACL 下
            fail-closed）。
        role_codes: 当前用户的角色 code（L0 判定与 admin 旁路用）。
        datasource_id: 本次执行选定的数据源 id（可选；用于与 adapter 交叉校验）。
        role_ids: 当前用户的角色**主键**（结构化授权解析用）。
        organization_ids: 当前用户的组织**主键**（结构化授权解析用）。
        application: 入口面标识。
        username: 当前主体的用户名（员工号；行级谓词 SELF 绑定值）。
        trace_id: 链路追踪 id（审计用）。
    """

    scope_kind: ScopeKind
    user_id: int | None = None
    role_codes: tuple[str, ...] = ()
    datasource_id: int | None = None
    role_ids: tuple[int, ...] = field(default=())
    organization_ids: tuple[int, ...] = field(default=())
    application: str = ""
    username: str = ""
    trace_id: str = ""

    def __post_init__(self) -> None:
        if self.scope_kind not in _VALID_SCOPE_KINDS:
            raise ValueError(
                f"非法 scope_kind={self.scope_kind!r}，只允许 user/system"
            )


_currentScope: ContextVar[RequestScope | None] = ContextVar(
    "requestScope", default=None
)
"""当前执行作用域；默认 None（守卫 fail-closed）。"""


def currentScope() -> RequestScope | None:
    """读当前作用域；未设置返回 ``None``（**不是** system）。"""
    return _currentScope.get()


def setScope(scope: RequestScope | None) -> Token[RequestScope | None]:
    """设置当前作用域并返回重置 token（与 ``mcp_auth`` 同款 set/reset 范式）。

    允许传 ``None``：作业/测试入口可显式清空，仍可用 token 还原。
    """
    return _currentScope.set(scope)


def resetScope(token: Token[RequestScope | None]) -> None:
    """还原 ``setScope`` 之前的作用域。"""
    _currentScope.reset(token)
