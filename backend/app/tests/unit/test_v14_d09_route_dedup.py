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
⇒ **运行时**守卫放在
`app/tests/integration/test_app_wiring.py::TestRealAppNoDuplicateRouteRegistration`
（真实 app + 真实 PG 链路），**本文件只守源码形状**（不重复，也不建真实 app）。

纯函数 + 纯内存解析：**不连数据库**。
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
# ⚠️ 必须与 `backend/scripts/route_inventory.py` 的同源常量一致（有单测钉住）。
_MIN_ENUMERATED_ROUTES = 300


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


def _authRouterAliases(tree: ast.Module) -> tuple[set[str], set[str]]:
    """main.py 里**指向认证 router** 的别名集合。

    返回 `(moduleAliases, directAliases)`：

    - `moduleAliases` —— 指向**模块** `app.api.v1.auth` 的别名 ⇒ 用法是
      `alias.router`（例：`from app.api.v1 import auth` → `auth.router`）；
    - `directAliases` —— 指向**router 对象本身**的别名 ⇒ 用法是裸 `alias`
      （例：`from app.api.v1.auth import router as authRouter`）。

    ⚠️ **两种写法都必须认**（security-review MEDIUM-1）：只认
    `from app.api.v1 import auth` 时，若有人改写成
    `from app.api.v1.auth import router as authRouter2`，别名集合会为空 ⇒
    `len(authCalls) == 1` 断言变成**空集假绿**（守卫全绿而缺陷仍在）。
    """
    moduleAliases: set[str] = set()
    directAliases: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        for alias in node.names:
            boundName = alias.asname or alias.name
            if node.module == "app.api.v1" and alias.name == "auth":
                moduleAliases.add(boundName)
            elif node.module == "app.api.v1.auth" and alias.name == "router":
                directAliases.add(boundName)
    return moduleAliases, directAliases


def _isAuthRouterArg(
    node: ast.expr, moduleAliases: set[str], directAliases: set[str]
) -> bool:
    """参数是否指向认证 router 对象。

    两种形态：`alias.router`（模块别名）与裸 `alias`（router 直接别名）。
    """
    if isinstance(node, ast.Attribute) and node.attr == "router":
        return isinstance(node.value, ast.Name) and node.value.id in moduleAliases
    if isinstance(node, ast.Name):
        return node.id in directAliases
    return False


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
# 1. 源码级守卫（AST）
#
# ⚠️ **运行时**守卫（真实 app 的路由表枚举）在
# `app/tests/integration/test_app_wiring.py::TestRealAppNoDuplicateRouteRegistration`
# —— 两套 wiring 平行维护，运行时结论必须在**真实 app + 真实 PG** 链路上取，
# 本文件只守**源码形状**。两者不重复：AST 抓「有人又 include 了一次」，
# 运行时抓「框架行为变化导致 include_router 产生重复」。
# ---------------------------------------------------------------------------

class TestMainAuthRouterRegisteredExactlyOnce:
    """`app/main.py` 里 auth router 必须**恰好注册一次**，且那一次带限流。"""

    def test_认证路由只被注册一次(self) -> None:
        tree = _parse(_MAIN_PY)
        moduleAliases, directAliases = _authRouterAliases(tree)

        # 非空集自检：别名集合为空 ⇒ 说明 import 形状变了，本守卫会「因为找不到
        # 违规项」而空集通过（假绿）。必须先钉住正向锚点。
        assert moduleAliases or directAliases, (
            "main.py 里找不到指向认证 router 的导入"
            "（`from app.api.v1 import auth` 或 `from app.api.v1.auth import router`）"
            "—— 认证 router 的导入形状已变，请同步更新本守卫"
        )

        authCalls = [
            call
            for call in _includeRouterCalls(tree)
            if call.args
            and _isAuthRouterArg(call.args[0], moduleAliases, directAliases)
        ]

        assert len(authCalls) == 1, (
            f"main.py 中认证 router 被注册了 {len(authCalls)} 次（期望 1 次）。"
            "重复注册 ⇒ 路由表出现重复条目，且被遮蔽的那一份可能丢失 rateLimitDep"
            "（限流静默失效）。请只保留带 rateLimitDep 的那一次注册。"
        )

    def test_唯一那次注册携带限流依赖(self) -> None:
        tree = _parse(_MAIN_PY)
        moduleAliases, directAliases = _authRouterAliases(tree)
        authCalls = [
            call
            for call in _includeRouterCalls(tree)
            if call.args
            and _isAuthRouterArg(call.args[0], moduleAliases, directAliases)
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
        moduleAliases, directAliases = _authRouterAliases(tree)
        authCalls = [
            call
            for call in _includeRouterCalls(tree)
            if call.args
            and _isAuthRouterArg(call.args[0], moduleAliases, directAliases)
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
        moduleAliases, directAliases = _authRouterAliases(tree)
        assert moduleAliases or directAliases, (
            "_testapp.py 里找不到指向认证 router 的导入 —— "
            "导入形状已变，请同步更新本守卫"
        )

        authCalls = [
            call
            for call in _includeRouterCalls(tree)
            if call.args
            and _isAuthRouterArg(call.args[0], moduleAliases, directAliases)
        ]
        assert len(authCalls) == 1, (
            f"_testapp.py 中认证 router 被注册了 {len(authCalls)} 次（期望 1 次）"
        )
        assert "rateLimitDep" in _dependencyNames(authCalls[0]), (
            "_testapp.py 的认证路由没有挂 rateLimitDep（与 main.py 漂移）"
        )


# ---------------------------------------------------------------------------
# 2. 路由清单工具自身的纯函数（交付物生成器）
# ---------------------------------------------------------------------------

class TestRouteInventoryTool:
    """`backend/scripts/route_inventory.py` 是**交付物生成器** ⇒ 自身要有测试。

    它同时是本包的「可复跑工具」：D07 / C03 直接用它出路由清单。生成器的
    合并/计数逻辑一旦漂移，交付给下游的清单就是错的 ⇒ 纯函数部分单测钉住。
    """

    def test_枚举下限与守卫同源(self) -> None:
        """工具的展开失效下限必须与守卫一致（300）。

        工具比守卫宽松 ⇒ 「同一套枚举在工具里有效、在守卫里失效」⇒ 两边
        下限一旦漂移，工具就可能在守卫报红时还输出「正常」清单。
        """
        from scripts import route_inventory

        assert route_inventory._MIN_ENUMERATED_ROUTES == _MIN_ENUMERATED_ROUTES

    def test_重复项的依赖集合被合并(self) -> None:
        """同一个 (method, path) 出现两次时，差异表应**合并**依赖集合。

        否则「重复注册」会被误报成「新增路由」⇒ 交付给 D07 的差异表失真。
        """
        from scripts.route_inventory import diffRoutes

        baseline = [
            {"method": "POST", "path": "/x", "dependency_names": "rateLimitDep"},
            {"method": "POST", "path": "/x", "dependency_names": "getDb"},
        ]
        current = [
            {
                "method": "POST",
                "path": "/x",
                "dependency_names": "rateLimitDep|getDb",
                "_count": 1,
            }
        ]
        diffs = diffRoutes(baseline, current)
        assert len(diffs) == 1, diffs
        assert diffs[0]["change"] == "changed"
        assert diffs[0]["baseline_count"] == 2
        assert diffs[0]["current_count"] == 1
        assert "rateLimitDep" in diffs[0]["current_dependencies"]

    def test_完全一致时无差异(self) -> None:
        from scripts.route_inventory import diffRoutes

        rows = [
            {
                "method": "POST",
                "path": "/x",
                "dependency_names": "rateLimitDep|getDb",
                "_count": 1,
            }
        ]
        assert diffRoutes(rows, rows) == []

    def test_新增与移除被分别标记(self) -> None:
        from scripts.route_inventory import diffRoutes

        baseline = [{"method": "GET", "path": "/gone", "dependency_names": "d"}]
        current = [
            {
                "method": "POST",
                "path": "/new",
                "dependency_names": "d",
                "_count": 1,
            }
        ]
        diffs = {diff["path"]: diff["change"] for diff in diffRoutes(baseline, current)}
        assert diffs == {"/gone": "removed", "/new": "added"}
