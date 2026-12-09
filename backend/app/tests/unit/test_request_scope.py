"""RequestScope 身份载体（ContextVar set/reset 范式，照 mcp_auth.py）。

不变量：
- 默认 **None**（无作用域）——守卫据此 **fail-closed**，绝不推断为 system；
- ``setScope`` / ``resetScope`` 是 Token 范式（set 返回 token，reset 还原前值），
  与 ``mcpCurrentUser`` 同款，保证请求/作业作用域不会泄漏到下一个执行单元。
"""

from __future__ import annotations

import pytest

from app.infrastructure.request_scope import (
    RequestScope,
    currentScope,
    resetScope,
    setScope,
)


@pytest.fixture(autouse=True)
def _defaultSystemRequestScope() -> None:
    """覆盖 conftest 的全局 system scope：本模块要测 ContextVar 的真实默认值。"""
    return None


def test_default_scope_is_none() -> None:
    """未显式 set ⇒ None（fail-closed 的输入前提；不能有「默认 system」）。"""
    assert currentScope() is None


def test_set_and_reset_scope_roundtrip() -> None:
    scope = RequestScope(
        scope_kind="user", user_id=7, role_codes=("analyst",), datasource_id=11
    )
    token = setScope(scope)
    try:
        assert currentScope() == scope
    finally:
        resetScope(token)
    assert currentScope() is None


def test_set_scope_twice_resets_in_lifo_order() -> None:
    outer = RequestScope(scope_kind="user", user_id=1)
    inner = RequestScope(scope_kind="system")
    outerToken = setScope(outer)
    innerToken = setScope(inner)
    try:
        assert currentScope() == inner
        resetScope(innerToken)
        assert currentScope() == outer
    finally:
        resetScope(outerToken)
    assert currentScope() is None


def test_set_scope_none_explicitly_clears() -> None:
    """允许 ``setScope(None)``：测试/作业入口可显式清空，且可 token 还原。"""
    original = RequestScope(scope_kind="system")
    token = setScope(original)
    try:
        clearedToken = setScope(None)
        try:
            assert currentScope() is None
        finally:
            resetScope(clearedToken)
        assert currentScope() == original
    finally:
        resetScope(token)


def test_frozen_scope_rejects_unknown_kind() -> None:
    with pytest.raises(ValueError):
        RequestScope(scope_kind="admin")  # type: ignore[arg-type]
