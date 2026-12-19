"""D09 · V1.4 路由去重守卫（auth 重复注册 → 单一注册 + 防回退）。

**缺陷背景**：`app/main.py` 曾把**同一份** `app.api.v1.auth.router` 注册了两次：

    ① app.include_router(auth.router, prefix="/api/v1/auth", tags=["auth"],
                          dependencies=[Depends(rateLimitDep)])   # 带限流
    ② app.include_router(authRouter.router, prefix="/api/v1/auth", tags=["auth"])  # 不带任何依赖

后果（三层，逐层加深的隐患）：

1. **路由表污染**：同一 (method, path) 出现 2 次 ⇒ 路由清单失真（下游 D07/C03
   拿到的路由表不可信）。
2. **OpenAPI 重复 operation id**：`/api/v1/auth/login` 等 5 条路径在 schema 里
   出现两份。
3. **⚠️ 安全降级地雷（最重）**：Starlette 按**注册顺序**匹配 ⇒ 实际命中的是 ①
   （限流生效），② 是被遮蔽的「影子路由」。但影子路由**没有** `rateLimitDep`
   ⇒ 一旦 ① 被挪动/删除/被前面的路由遮蔽，② 就会**静默接管**，登录等公开端点
   的限流凭空消失。**当前不是活跃的限流绕过**（已实测 HTTP 仍 429），但它是
   一个随时可被引爆的静默降级。

**为什么用 AST 而不是正则/字符串**：注释里引用 `include_router(...)` 的示例会
让正则自命中（假红）；而字符串扫描无法区分「唯一注册」与「压根没注册」
（空集假绿）。AST 只看真实语法节点，且能同时断言「恰好一次」与「那一次带了
限流依赖」。

**为什么还要跑真实 app**：AST 只证明源码形状；真实路由表枚举才证明**运行时**
装配结果（FastAPI 0.141 的 `_IncludedRouter` 包装层会把 include 时声明的依赖
放进 `include_context.dependencies`，与 0.136 的行为不同 —— 两边都查）。

纯函数 + 纯内存枚举：**不连数据库**。
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio

from app import __file__ as appInitFile

_APP_DIR = Path(appInitFile).resolve().parent
_MAIN_PY = _APP_DIR / "main.py"
_TESTAPP_PY = _APP_DIR / "tests" / "_testapp.py"

# 展开失效守卫下限：枚举到的路由少于这个数说明枚举方式坏了（空集假绿）。
_MIN_ENUMERATED_ROUTES = 300

# 本包要钉死的 5 条认证端点（方法 + 规范路径）。
_AUTH_ROUTE_KEYS: frozenset[tuple[str, str]] = frozenset({
    ("POST", "/api/v1/auth/login"),
    ("GET", "/api/v1/auth/me"),
    ("POST", "/api/v1/auth/logout"),
    ("PUT", "/api/v1/auth/me/password"),
    ("GET", "/api/v1/auth/password-policy"),
})


# ---------------------------------------------------------------------------
# 覆写 unit/conftest.py 的 autouse DB 夹具：本文件不碰数据库。
# ---------------------------------------------------------------------------

@pytest.fixture()
def dbSession() -> Any:
    """覆写 conftest autouse dbSession —— 本文件不用 DB。"""
    return None


@pytest_asyncio.fixture()
async def seedEngine() -> Any:
    """覆写 conftest autouse seedEngine —— 本文件不用 DB。"""
    return None


@pytest_asyncio.fixture()
async def warmBusinessObjectRegistry() -> Any:
    """覆写 conftest autouse warmBusinessObjectRegistry —— 无需 DB 的 no-op。"""
    yield


# ---------------------------------------------------------------------------
# AST 工具
# ---------------------------------------------------------------------------

def _parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _authRouterAliases(tree: ast.Module) -> set[str]:
    """main.py 里 `from app.api.v1 import auth [as X]` 的别名集合。"""
    aliases: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "app.api.v1":
            for alias in node.names:
                if alias.name == "auth":
                    aliases.add(alias.asname or alias.name)
    return aliases


def _includeRouterCalls(tree: ast.Module) -> list[ast.Call]:
    """`*.include_router(...)` 调用（receiver 为任意名字的局部变量）。

    main.py 里是 `app.include_router`，_testapp.py 里是 `testApp.include_router`
    —— 两者都是「应用级装配」，语义相同，故不按名字区分。
    """
    calls: list[ast.Call] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not isinstance(func, ast.Attribute) or func.attr != "include_router":
            continue
        if not isinstance(func.value, ast.Name):
            continue
        calls.append(node)
    return calls


def _isAuthRouterArg(node: ast.expr, aliases: set[str]) -> bool:
    """参数是否形如 `<authAlias>.router`。"""
    if not isinstance(node, ast.Attribute) or node.attr != "router":
        return False
    return isinstance(node.value, ast.Name) and node.value.id in aliases


def _dependencyNames(call: ast.Call) -> set[str]:
    """取 `dependencies=[Depends(x), ...]` 里被依赖的**名字**。

    只认 `Depends(x)` 这种直接形态（仓库内全部如此）；`Annotated` 形态不在覆盖
    范围内 —— 仓内 `app/` 当前无此写法。
    """
    names: set[str] = set()
    for keyword in call.keywords:
        if keyword.arg != "dependencies":
            continue
        value = keyword.value
        if not isinstance(value, (ast.List, ast.Tuple)):
            continue
        for element in value.elts:
            if not isinstance(element, ast.Call):
                continue
            func = element.func
            if not isinstance(func, ast.Name) or func.id != "Depends":
                continue
            for arg in element.args:
                if isinstance(arg, ast.Name):
                    names.add(arg.id)
    return names


# ---------------------------------------------------------------------------
# 真实 app 的路由表枚举
# ---------------------------------------------------------------------------

def _routeContexts(app: Any) -> list[Any]:
    """展平出应用全部路由的**生效**上下文（FastAPI >= 0.141 需公开 API）。"""
    from fastapi.routing import iter_route_contexts

    return list(iter_route_contexts(app.routes))


def _effectiveDependencyNames(ctx: Any) -> set[str]:
    """生效路由的依赖名集合（含嵌套）。

    ⚠️ 必须读 `ctx.dependant`（**生效**依赖树）：FastAPI >= 0.141 把
    `include_router(dependencies=...)` 的声明放进 `include_context.dependencies`，
    **不并入**原始 `route.dependant` ⇒ 读原始 route 会把 `rateLimitDep` /
    `mustChangePasswordGuard` 全部判成「不存在」（假绿）。
    """
    names: set[str] = set()

    def _walk(dependant: Any) -> None:
        for sub in getattr(dependant, "dependencies", None) or []:
            call = getattr(sub, "call", None)
            name = getattr(call, "__name__", None) or getattr(call, "__qualname__", None)
            if name:
                names.add(str(name))
            _walk(sub)

    dependant = getattr(ctx, "dependant", None)
    if dependant is not None:
        _walk(dependant)
    return names


def _realApp() -> Any:
    from app.main import createApp

    return createApp()


# ---------------------------------------------------------------------------
# 1. 源码级守卫（AST）
# ---------------------------------------------------------------------------

class TestMainAuthRouterRegisteredExactlyOnce:
    """`app/main.py` 里 auth router 必须**恰好注册一次**，且那一次带限流。"""

    def test_认证路由只被注册一次(self) -> None:
        tree = _parse(_MAIN_PY)
        aliases = _authRouterAliases(tree)

        # 非空集自检：别名集合为空 ⇒ 说明 import 形状变了，本守卫会「因为找不到
        # 违规项」而空集通过（假绿）。必须先钉住正向锚点。
        assert aliases, (
            "main.py 里找不到 `from app.api.v1 import auth` —— "
            "认证 router 的导入形状已变，请同步更新本守卫"
        )

        authCalls = [
            call
            for call in _includeRouterCalls(tree)
            if call.args and _isAuthRouterArg(call.args[0], aliases)
        ]

        assert len(authCalls) == 1, (
            f"main.py 中认证 router 被注册了 {len(authCalls)} 次（期望 1 次）。"
            "重复注册 ⇒ 路由表出现重复条目，且被遮蔽的那一份可能丢失 rateLimitDep"
            "（限流静默失效）。请只保留带 rateLimitDep 的那一次注册。"
        )

    def test_唯一那次注册携带限流依赖(self) -> None:
        tree = _parse(_MAIN_PY)
        aliases = _authRouterAliases(tree)
        authCalls = [
            call
            for call in _includeRouterCalls(tree)
            if call.args and _isAuthRouterArg(call.args[0], aliases)
        ]
        assert len(authCalls) == 1, f"认证 router 注册次数异常：{len(authCalls)}"

        dependencies = _dependencyNames(authCalls[0])
        assert "rateLimitDep" in dependencies, (
            "认证路由的唯一注册没有挂 rateLimitDep —— "
            "登录/改密/登出等端点将不受限流约束"
        )

    def test_认证路由不挂强制改密守卫(self) -> None:
        """白名单路径（/auth/me、/auth/logout、/auth/me/password）必须无条件放行。

        挂了 `mustChangePasswordGuard` ⇒ 待改密的用户连登出/改密都做不了。
        """
        tree = _parse(_MAIN_PY)
        aliases = _authRouterAliases(tree)
        authCalls = [
            call
            for call in _includeRouterCalls(tree)
            if call.args and _isAuthRouterArg(call.args[0], aliases)
        ]
        assert len(authCalls) == 1, f"认证 router 注册次数异常：{len(authCalls)}"

        dependencies = _dependencyNames(authCalls[0])
        assert "mustChangePasswordGuard" not in dependencies, (
            "认证路由被挂了 mustChangePasswordGuard —— "
            "待改密用户将无法调用 /auth/logout 与 /auth/me/password"
        )


class TestTestAppAuthRouterRegisteredExactlyOnce:
    """`app/tests/_testapp.py` 是与 main.py 平行维护的第二套 wiring，必须同步。

    两套 wiring 手工平行 ⇒ 只改一处会让「测试 app 有 / 真实 app 没有」的漂移
    长期隐身（feat-in-app-message 教训）。此处钉住：认证 router 同样只注册一次，
    且同样带 rateLimitDep。
    """

    def test_测试app认证路由只注册一次且带限流(self) -> None:
        tree = _parse(_TESTAPP_PY)
        aliases = _authRouterAliases(tree)
        assert aliases, (
            "_testapp.py 里找不到 `from app.api.v1 import auth` —— "
            "导入形状已变，请同步更新本守卫"
        )

        authCalls = [
            call
            for call in _includeRouterCalls(tree)
            if call.args and _isAuthRouterArg(call.args[0], aliases)
        ]
        assert len(authCalls) == 1, (
            f"_testapp.py 中认证 router 被注册了 {len(authCalls)} 次（期望 1 次）"
        )
        assert "rateLimitDep" in _dependencyNames(authCalls[0]), (
            "_testapp.py 的认证路由没有挂 rateLimitDep（与 main.py 漂移）"
        )


# ---------------------------------------------------------------------------
# 2. 运行时守卫（真实 app 的路由表）
# ---------------------------------------------------------------------------

class TestRealAppHasNoDuplicateRouteRegistration:
    """真实 app 的路由表里，同一 (方法, 规范路径) 不得出现两次。

    ⚠️ 这条不能只看 OpenAPI：OpenAPI 会把重复路径合并成一条（operation id
    冲突只给 warning）⇒ 看不出「注册了两次」；也不能只看 HTTP 次数：那只反映
    **被匹配到的那一条**，看不出被遮蔽的那一份丢了哪些依赖。结论必须来自
    **路由表枚举**。
    """

    def test_路由表无重复注册(self) -> None:
        contexts = _routeContexts(_realApp())
        rows: list[tuple[str, str]] = []
        for ctx in contexts:
            path = ctx.path
            if not path:
                continue
            for method in sorted(ctx.methods or []):
                rows.append((method, path))

        assert len(rows) >= _MIN_ENUMERATED_ROUTES, (
            f"仅枚举到 {len(rows)} 条 API 路由（下限 {_MIN_ENUMERATED_ROUTES}）—— "
            "枚举方式可能已失效（FastAPI include_router 结构变化），本守卫会空集假绿"
        )

        seen: set[tuple[str, str]] = set()
        duplicates: list[tuple[str, str]] = []
        for key in rows:
            if key in seen and key not in duplicates:
                duplicates.append(key)
            seen.add(key)

        assert not duplicates, (
            "以下 (方法, 路径) 被注册了多次：\n  "
            + "\n  ".join(f"{method:7} {path}" for method, path in sorted(duplicates))
        )

    def test_认证路由唯一且携带限流(self) -> None:
        contexts = _routeContexts(_realApp())
        found: dict[tuple[str, str], list[set[str]]] = {}
        for ctx in contexts:
            path = ctx.path
            if not path or not path.startswith("/api/v1/auth"):
                continue
            deps = _effectiveDependencyNames(ctx)
            for method in sorted(ctx.methods or []):
                found.setdefault((method, path), []).append(deps)

        assert set(found) == _AUTH_ROUTE_KEYS, (
            f"认证路由集合与预期不符：{sorted(found)}"
        )
        for key, dependencySets in sorted(found.items()):
            assert len(dependencySets) == 1, (
                f"{key[0]} {key[1]} 被注册了 {len(dependencySets)} 次"
            )
            assert "rateLimitDep" in dependencySets[0], (
                f"{key[0]} {key[1]} 没有生效的 rateLimitDep —— 限流失效"
            )
