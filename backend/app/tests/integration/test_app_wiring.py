"""真实 app（`app.main.createApp()`）的装配守卫。

**为什么需要单独一个文件**：集成测试默认走 `app.tests._testapp.buildTestApp`
—— 那是与 `app/main.py` **平行手工维护**的另一套 wiring。它对 `main.py` 的
装配缺陷**结构性不可见**：`_testapp` **根本不挂 MCP**（无任何 `Mount`），
health 没有任何 catch-all 遮蔽，因此在它上面无论把 health 写在哪里都恒为可达；
而真实 app 里 MCP 的 `Mount("")` 就在 health 之前，health 一旦写在 mount 之后
就永久 404。两边跑出来的结论完全相反。本文件的作用就是补上这一处
「跑真实 app」的视角。

（同类教训见 feat-in-app-message：4 根线缺一，测试全绿而端点 404。）
"""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient
from starlette.routing import Mount

try:
    # FastAPI >= 0.141：include_router() 的结果被包成 `_IncludedRouter` 包装层，
    # app.routes 不再是 flat 的 APIRoute 列表 ⇒ 必须靠公开的 iter_route_contexts 展平。
    # 0.136.x 没有该符号 ⇒ 走下面的 flat 分支。
    from fastapi.routing import iter_route_contexts
except ImportError:  # pragma: no cover - FastAPI < 0.141
    iter_route_contexts = None

# 展开失效守卫的下限：展平不到路由时必须红，而不是「枚举到空集 ⇒ 断言通过」。
_MIN_ENUMERATED_PATHS = 300


def _realApp():
    """构建真实应用实例（`app.main` 的模块级 app 同源）。"""
    from app.main import createApp

    return createApp()


def _routePath(route: object) -> str | None:
    return getattr(route, "path", None)


def _enumeratePaths(app: object) -> list[str]:
    """展平出应用**全部**路由的最终路径。

    ⚠️ 不能直接读 `app.router.routes`：FastAPI 0.141 把 include_router 的结果包成
    `_IncludedRouter`（自身没有 path 属性）⇒ 直接枚举只能看到 app 上直接声明的
    少数路由，任何基于它的「路径存在性」断言都会**空集假绿**（开关打开也报
    「路由不齐备」）。公开 API `iter_route_contexts()` 给出展平后的最终路径。
    """
    if iter_route_contexts is not None:
        return [ctx.path for ctx in iter_route_contexts(app.routes)]
    return [r.path for r in app.routes if getattr(r, "path", None)]


def _enumerateRouteKeys(app: object) -> list[tuple[str, str]]:
    """展平出 (方法, 规范路径) 列表（含重复项）。

    与 `_enumeratePaths` 同一个展平机制，但保留**方法**与**重复次数** ——
    路由去重守卫必须按 (方法, 路径) 计数，只看路径会把「GET/POST 同一路径」
    误判成重复。
    """
    if iter_route_contexts is None:  # pragma: no cover - FastAPI < 0.141
        return [
            (method, r.path)
            for r in app.routes
            if getattr(r, "path", None)
            for method in sorted(getattr(r, "methods", None) or [])
        ]
    keys: list[tuple[str, str]] = []
    for ctx in iter_route_contexts(app.routes):
        if not ctx.path:
            continue
        for method in sorted(ctx.methods or []):
            keys.append((method, ctx.path))
    return keys


def _effectiveDependencyNames(ctx: object) -> set[str]:
    """生效路由的依赖名集合（含嵌套）。

    ⚠️ 必须读 `ctx.dependant`（**生效**依赖树），不能读 `ctx.route.dependant`：
    FastAPI >= 0.141 把 `include_router(dependencies=...)` 的声明放进
    `include_context.dependencies`，**不并入**原始 route 的 dependant ⇒
    读原始 route 会把 `rateLimitDep` / `mustChangePasswordGuard` 全判成不存在
    （假绿）。
    """
    names: set[str] = set()

    def _walk(dependant: object) -> None:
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


class TestRealAppNoDuplicateRouteRegistration:
    """真实 app 的路由表里同一 (方法, 规范路径) 不得注册多次（D09 · V1.4）。

    缺陷：`app/main.py` 曾把同一份 `app.api.v1.auth.router` 注册**两次** ——
    一次带 `rateLimitDep`、一次不带任何依赖。被遮蔽的那一份一旦接管，
    登录等公开端点的限流会**静默消失**。

    ⚠️ 这条不能只看 OpenAPI（重复路径会被合并成一条）也不能只看 HTTP 次数
    （那只反映被匹配到的那一条）⇒ 必须查**路由表**。
    源码级 AST 守卫见 `app/tests/unit/test_v14_d09_route_dedup.py`。
    """

    def test_路由表无重复注册(self) -> None:
        keys = _enumerateRouteKeys(_realApp())
        assert len(keys) >= _MIN_ENUMERATED_PATHS, (
            f"仅枚举到 {len(keys)} 条 API 路由（下限 {_MIN_ENUMERATED_PATHS}）—— "
            "枚举方式可能已失效（FastAPI include_router 结构变化），本守卫会空集假绿"
        )

        seen: set[tuple[str, str]] = set()
        duplicates: list[tuple[str, str]] = []
        for key in keys:
            if key in seen and key not in duplicates:
                duplicates.append(key)
            seen.add(key)

        assert not duplicates, (
            "以下 (方法, 路径) 被注册了多次：\n  "
            + "\n  ".join(f"{method:7} {path}" for method, path in sorted(duplicates))
        )

    def test_认证路由唯一且携带限流(self) -> None:
        if iter_route_contexts is None:  # pragma: no cover - FastAPI < 0.141
            pytest.skip("FastAPI < 0.141 无 iter_route_contexts")

        contexts = [
            ctx
            for ctx in iter_route_contexts(_realApp().routes)
            if (ctx.path or "").startswith("/api/v1/auth")
        ]
        byKey: dict[tuple[str, str], list[set[str]]] = {}
        for ctx in contexts:
            deps = _effectiveDependencyNames(ctx)
            for method in sorted(ctx.methods or []):
                byKey.setdefault((method, str(ctx.path)), []).append(deps)

        expected = {
            ("POST", "/api/v1/auth/login"),
            ("GET", "/api/v1/auth/me"),
            ("POST", "/api/v1/auth/logout"),
            ("PUT", "/api/v1/auth/me/password"),
            ("GET", "/api/v1/auth/password-policy"),
        }
        assert set(byKey) == expected, f"认证路由集合与预期不符：{sorted(byKey)}"

        for key, dependencySets in sorted(byKey.items()):
            assert len(dependencySets) == 1, f"{key[0]} {key[1]} 被注册了多次"
            assert "rateLimitDep" in dependencySets[0], (
                f"{key[0]} {key[1]} 没有生效的 rateLimitDep —— 限流失效"
            )
            # ⚠️ 必须**同时**断言「没有」强制改密守卫：待改密的用户必须仍能调
            # /auth/logout 与 /auth/me/password。AST 守卫只看 main.py 的
            # include_router(dependencies=...) ⇒ 若守卫被加在
            # app/api/v1/auth.py 的路由级依赖上，AST 看不见、只查 rateLimitDep
            # 的运行时守卫也看不见 ⇒ 必须在这里把这一半补上。
            assert "mustChangePasswordGuard" not in dependencySets[0], (
                f"{key[0]} {key[1]} 挂了 mustChangePasswordGuard —— "
                "待改密用户将无法登出/改密"
            )


class TestRealAppGuardCoverageFloor:
    """守卫**覆盖量**不得塌缩（security-review MEDIUM-2）。

    **为什么需要这条**：`app/api/v1/router.py` 是一个**未挂载**的聚合 router
    （内含 5 个子 router 的 `include_router`）。若有人**替换**掉 main.py 里
    逐条挂载的写法、改为挂这个聚合 router：

    - 路由总数 471 → **382**；
    - **92** 条业务路由丢失 `mustChangePasswordGuard`；
    - **89** 条丢失 `rateLimitDep`；
    - 而**既有 18 项守卫全绿** —— 因为 `router.py` 的子路由自带
      `APIRouter(dependencies=...)` 或端点级 `getCurrentUser` ⇒
      `test_route_auth_guard.py` 的「非白名单路由必须有 getCurrentUser」
      判定**不适用** ⇒ 「丢了改密守卫 + 丢了限流」这两件事**没有任何守卫覆盖**。

    ⇒ 本类用**数量下限**兜住这个盲区：任一守卫的覆盖量塌缩到下限以下即变红。
    下限取当前实测值的大幅折扣（455 / 461 ⇒ 下限 400 / 420），既能抓住
    「整体替换」这种量级坍塌，又不会因日常增删路由而误报。
    """

    _MIN_TOTAL_ROUTES = 450
    _MIN_MUST_CHANGE_PASSWORD_ROUTES = 400
    _MIN_RATE_LIMIT_ROUTES = 420

    def test_守卫覆盖量未塌缩(self) -> None:
        contexts = iter_route_contexts(_realApp().routes)
        total = 0
        withPasswordGuard = 0
        withRateLimit = 0
        for ctx in contexts:
            if not ctx.path:
                continue
            dependencies = _effectiveDependencyNames(ctx)
            for _method in ctx.methods or []:
                total += 1
                if "mustChangePasswordGuard" in dependencies:
                    withPasswordGuard += 1
                if "rateLimitDep" in dependencies:
                    withRateLimit += 1

        assert total >= self._MIN_TOTAL_ROUTES, (
            f"真实 app 的 API 路由数 {total} < 下限 {self._MIN_TOTAL_ROUTES} —— "
            "路由装配被整体替换（如改挂 app/api/v1/router.py 聚合 router）？"
        )
        assert withPasswordGuard >= self._MIN_MUST_CHANGE_PASSWORD_ROUTES, (
            f"携带 mustChangePasswordGuard 的路由只剩 {withPasswordGuard} 条"
            f"（下限 {self._MIN_MUST_CHANGE_PASSWORD_ROUTES}）—— "
            "大量业务路由丢了强制改密守卫"
        )
        assert withRateLimit >= self._MIN_RATE_LIMIT_ROUTES, (
            f"携带 rateLimitDep 的路由只剩 {withRateLimit} 条"
            f"（下限 {self._MIN_RATE_LIMIT_ROUTES}）—— 大量业务路由丢了限流"
        )


class TestRealAppRouteTable:
    """路由表结构不变量：MCP Mount 必须是最后一条路由。"""

    def test_no_route_registered_after_catch_all_mount(self) -> None:
        """MCP Mount 之后不得再有路由。

        Starlette 按**注册顺序**匹配：Mount 对其前缀命中，因此它之后注册的路由
        永远不会被匹配到（被静默吞掉，表现为 404）。`/api/v1/health` 就曾因为被
        写在 MCP mount 之后而整条不可达。

        本断言把「MCP mount 必须是路由表最后一条」钉成不变量：任何新路由若加在
        mount 之后，这里立刻变红，而不是等到线上探测 404 才发现。

        ⚠️ 挂载点路径演进：最早 MCP 挂在 ``path=""``（catch-all，任何前缀都命中），
        后来改成 ``path="/mcp"``（只吃 /mcp 前缀）。两种形态都接受 —— 否则本守卫
        会因「找不到 catch-all Mount」而恒红（既不报警也不护栏，属实为假失效）。
        """
        routes = _realApp().router.routes

        mountIdx = next(
            (
                i
                for i, r in enumerate(routes)
                if isinstance(r, Mount) and (r.path or "") in ("", "/mcp")
            ),
            None,
        )
        assert mountIdx is not None, (
            "未在真实 app 路由表中找到 MCP Mount（挂载点）—— "
            "装配方式已变，请同步更新本守卫"
        )

        shadowed = routes[mountIdx + 1 :]
        assert not shadowed, (
            f"MCP Mount（第 {mountIdx} 条）之后仍有 {len(shadowed)} 条路由，"
            f"它们会被永久遮蔽（请求一律落到 MCP 子 app）："
            f"{[_routePath(r) for r in shadowed]}"
        )


class TestRealAppWorkflowRouteGating:
    """P5 工作流路由的**开关门控**守卫（真实 app）。

    契约：``ENABLE_WORKFLOW`` 默认 **false** ⇒ 整组路由**不注册**（对外 404）
    ⇒ 「没开 = 没有这个面」。开关打开 ⇒ 整组工作流路由都在（含 admin 定义
    管理面：``/workflow/admin/definitions*``）。

    期望值是**逐条**列举的：``_workflowPaths`` 按 path 排序且**不去重**
    （同一 path 的多个方法各占一条）⇒ 新增/删除任何一条工作流路由都必须
    同步这里，否则本守卫立刻红。

    ⚠️ 本文件是**既有** integration 文件（D-12：不得新建 integration 文件，
    否则分片按「排序下标 mod 4」轮转 ⇒ 假 net-new）。
    """

    @staticmethod
    def _workflowPaths(app: object) -> list[str]:
        return sorted(path for path in _enumeratePaths(app) if path.startswith("/api/v1/workflow"))

    def test_开关关闭时路由不注册(self) -> None:
        import os

        from app.config import getSettings

        previous = os.environ.get("ENABLE_WORKFLOW")
        os.environ.pop("ENABLE_WORKFLOW", None)
        getSettings.cache_clear()
        try:
            realApp = _realApp()
            paths = self._workflowPaths(realApp)
            allPaths = _enumeratePaths(realApp)
        finally:
            if previous is None:
                os.environ.pop("ENABLE_WORKFLOW", None)
            else:
                os.environ["ENABLE_WORKFLOW"] = previous
            getSettings.cache_clear()

        # 展开失效守卫：枚举不到路由时本断言会「空集假绿」⇒ 先卡下限。
        assert len(allPaths) >= _MIN_ENUMERATED_PATHS, (
            f"仅枚举到 {len(allPaths)} 条路由（下限 {_MIN_ENUMERATED_PATHS}）—— "
            "app.routes 结构可能已变（FastAPI include_router 行为），本守卫会空集假绿"
        )

        assert paths == [], (
            f"ENABLE_WORKFLOW 关闭时真实 app 仍注册了工作流路由：{paths} —— "
            "默认关闭是 P5 的上线前提（回滚 = 关开关 + 停 Worker）"
        )

    def test_开关打开时路由齐备(self) -> None:
        import os

        from app.config import getSettings

        previous = os.environ.get("ENABLE_WORKFLOW")
        os.environ["ENABLE_WORKFLOW"] = "1"
        getSettings.cache_clear()
        try:
            paths = self._workflowPaths(_realApp())
        finally:
            if previous is None:
                os.environ.pop("ENABLE_WORKFLOW", None)
            else:
                os.environ["ENABLE_WORKFLOW"] = previous
            getSettings.cache_clear()

        assert paths == [
            "/api/v1/workflow/admin/definitions",
            "/api/v1/workflow/admin/definitions",
            "/api/v1/workflow/admin/definitions/{definitionId}",
            "/api/v1/workflow/admin/definitions/{definitionId}/disable",
            "/api/v1/workflow/admin/definitions/{definitionId}/publish",
            "/api/v1/workflow/approvals",
            "/api/v1/workflow/approvals/{taskId}/decision",
            "/api/v1/workflow/definitions",
            "/api/v1/workflow/instances",
            "/api/v1/workflow/instances",
            "/api/v1/workflow/instances/{instanceId}",
            "/api/v1/workflow/instances/{instanceId}/approval-request",
            "/api/v1/workflow/instances/{instanceId}/approvals",
            "/api/v1/workflow/instances/{instanceId}/cancel",
        ], f"工作流路由不齐备：{paths}"


class TestRealAppHealthEndpoint:
    """真实 app 的 HTTP 行为：health 必须可达。"""

    @pytest.mark.asyncio
    async def test_health_endpoint_reachable(self, client: AsyncClient) -> None:
        """GET /api/v1/health → 200 {"status": "ok"}。

        `client` fixture 仅用于让本测试跑在与其余集成测试相同的真实 PG 环境下
        （它同时替换全局会话工厂）；**请求本身发向真实 app**，验证 `main.py` 的
        装配结果而不是 `_testapp` 的。health 当前无 DB 依赖，故这条断言不经过
        `client` 的会话链路 —— 若日后 health 引入 DB 依赖，本测试需改为复用该 client。
        """
        transport = ASGITransport(app=_realApp())
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            resp = await ac.get("/api/v1/health")

        assert resp.status_code == 200, (
            f"/api/v1/health 在真实 app 上不可达（{resp.status_code}）—— "
            f"响应体：{resp.text[:200]}"
        )
        body = resp.json()
        assert body["status"] == "ok"
