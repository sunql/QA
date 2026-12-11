"""基于 slowapi 的限流基础设施。

限制维度：客户端地址（get_remote_address）或当前用户（feat-chat-concurrency-params
后由 system_config 行 RATE_LIMIT_KEY_STRATEGY 决定）。限额与开关从 Settings 读取；
limit 值为 callable，slowapi 按请求实时求值（便于测试压低限额触发 429，
生产环境限额始终跟随最新配置）。开关 `enabled` 在启动时绑定一次（需重启生效）。

为什么 headers_enabled=False：
slowapi 0.1.10 装饰器路径（async_wrapper）在 headers_enabled=True 时会对每个响应
调用 _inject_headers(kwargs.get("response"), ...)；对返回 Pydantic 模型的 FastAPI
端点（不声明 `response: Response` 参数）该值为 None，直接抛异常，即使请求未超限。
因此关闭内置头注入，改在统一 429 处理器中手动注入 Retry-After。

feat-chat-concurrency-params: RATE_LIMIT_KEY_STRATEGY
- 缓存于 module-level dict ``_rate_limit_strategy_cache``，request 路径只读 dict
  （同步、无 IO）。
- 写入点：
  1. main.py lifespan init 一次性读 system_config 写入；
  2. admin PUT /admin/system-config/{key=RATE_LIMIT_KEY_STRATEGY} 主动调
     ``set_rate_limit_strategy`` 立即覆盖；
- TTL 是防御性（30s），主要防止 lifespan init 异常时留下脏 cache；正常路径下
  cache 永远有效。
"""

from __future__ import annotations

import logging
import time
from typing import Any

from fastapi import Depends, Request
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from slowapi.wrappers import LimitGroup

from app.config import getSettings
from app.dependencies import CurrentUser, getCurrentUser, getDb
from app.domain.error_messages import MSG_AUTH_REQUIRED, MSG_RATE_LIMITED
from app.domain.exceptions import PermissionDeniedError
from app.domain.schemas import ErrorResponse
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

_VALID_RATE_LIMIT_STRATEGIES = frozenset({"ip", "user_id", "ip_user"})
_RATE_LIMIT_CACHE_TTL = 30.0
_rate_limit_strategy_cache: dict[str, Any] = {
    "strategy": "ip",
    "fetched_at": 0.0,
}


def rateLimitValue() -> str:
    """返回当前配置的限额字符串，如 "30/minute"（按请求实时求值）。"""
    settings = getSettings()
    return f"{settings.rateLimitRequests}/{settings.rateLimitWindow}"


def set_rate_limit_strategy(strategy: str) -> None:
    """lifespan init 或 admin PUT 钩子调用：直接写入策略缓存并刷新 fetched_at。

    非法 strategy → fallback "ip" 并 logger.warning（不抛错，避免误传值导致启停）。
    """
    sanitized = strategy if strategy in _VALID_RATE_LIMIT_STRATEGIES else "ip"
    if sanitized != strategy:
        logger.warning(
            "RATE_LIMIT_KEY_STRATEGY=%r 非法,fallback 'ip' (合法值: %s)",
            strategy,
            sorted(_VALID_RATE_LIMIT_STRATEGIES),
        )
    _rate_limit_strategy_cache["strategy"] = sanitized
    _rate_limit_strategy_cache["fetched_at"] = time.monotonic()


def invalidate_rate_limit_key_cache() -> None:
    """标记缓存过期；当前实现下请求路径不再主动 reload（admin PUT 已直接覆写）。

    保留入口便于未来切换为「自动 reload」语义时复用。
    """
    _rate_limit_strategy_cache["fetched_at"] = 0.0


def get_rate_limit_strategy() -> str:
    """返回当前限流策略：优先返回缓存值，TTL 过期视为 stale 但仍用旧值。

    lifespan init 失败 / 未调用 ``set_rate_limit_strategy`` 时返回默认 "ip"，
    永不抛错。
    """
    cached_at = _rate_limit_strategy_cache["fetched_at"]
    # fetched_at == 0.0 表示从未初始化过 → 默认 "ip"
    if cached_at == 0.0:
        return "ip"
    if time.monotonic() - cached_at >= _RATE_LIMIT_CACHE_TTL:
        # TTL 过期：退化到 stale 值，不在 request 路径同步读 DB（event loop 在跑，
        # asyncio.run 不可用）。lifespan init 失败可人工检查启动日志。
        logger.debug("rate_limit strategy cache stale, using last value")
    return _rate_limit_strategy_cache["strategy"]


def _extract_user_key(request: Request) -> str:
    """从 request.state.user 提取 userId；缺失时返回 'anonymous'。

    匿名用户走 user_id strategy 时共享一个 bucket —— 设计上等同于按
    'anonymous' 分桶，与 admin 通过 ip_user 策略组合使用可获得更细粒度。
    """
    user = getattr(request.state, "user", None)
    if user is None:
        return "anonymous"
    user_id = getattr(user, "userId", None)
    if user_id is None:
        return "anonymous"
    return str(user_id)


def _dynamic_key(request: Request) -> str:
    """slowapi key_func：根据 RATE_LIMIT_KEY_STRATEGY 选 key。

    - "ip"      → 客户端 IP（与原行为一致）
    - "user_id" → 当前用户 id（未登录降级 "anonymous"）
    - "ip_user" → f"{ip}:{userId}"（按 IP 与用户组合分桶）

    返回纯字符串，slowapi 直接拿去计 bucket。同步、无 IO。
    """
    strategy = get_rate_limit_strategy()
    ip = get_remote_address(request)
    if strategy == "ip":
        return ip
    user_key = _extract_user_key(request)
    if strategy == "user_id":
        return user_key
    return f"{ip}:{user_key}"


limiter = Limiter(
    key_func=_dynamic_key,
    default_limits=[rateLimitValue],
    enabled=getSettings().rateLimitEnabled,
    storage_uri="memory://",
    headers_enabled=False,
)
# 关闭中间件自动检查（middleware 在 getCurrentUser 之前运行，无法拿到 request.state.user）。
# 路由级限流通过 rateLimitDep 在 getCurrentUser 之后显式检查。
limiter._auto_check = False


def _expandLimits(limits: list, request: Request) -> list:
    """将 LimitGroup（with_request）展开为 Limit 对象列表；保留普通 Limit。

    _default_limits 存 LimitGroup（非 Limit），必须用 with_request(request)
    展开为具体的 Limit 对象列表才能传给 __evaluate_limits。
    """
    result = []
    for lim in limits:
        if hasattr(lim, "with_request"):
            try:
                result.extend(list(lim.with_request(request)))
            except ValueError:
                logger.warning("动态限流构造失败 endpoint=%s", request.get("path"))
        else:
            result.append(lim)
    return result


async def _optionalCurrentUser(
    request: Request,
    session: "AsyncSession" = Depends(getDb),
) -> "CurrentUser | None":
    """rateLimitDep 专用：getCurrentUser 抛 MSG_AUTH_REQUIRED 时返回 None。

    修 fix/public-route-rate-limit-allow-anonymous：原 rateLimitDep 隐式
    ``Depends(getCurrentUser)`` 在 AUTH_MODE=real + 无 Bearer 时直接 raise
    ⇒ /api/v1/auth/login 等公开端点被误挡 403（与 docstring 承诺的
    「未携带身份（public 端点）的请求降级到 IP bucket」不一致）。

    本函数：直接调用 getCurrentUser 的解析逻辑（参数从 request.headers 拿），
    catch PermissionDeniedError(MSG_AUTH_REQUIRED) → 返回 None。
    其他错误（TOKEN_EXPIRED / TOKEN_INVALID / ACCOUNT_DISABLED 等带语义
    的 auth 失败）继续 raise —— 这些是「用户曾有 session 但失效了」，
    不是「首次访问 public 端点」，应让上层路由决定是 401 还是降级。

    匿名态（_user=None）落到 _extract_user_key → "anonymous"，与
    user_id strategy 共享 bucket，ip_user strategy 走 IP-only 分桶。
    """
    settings = getSettings()
    try:
        return await getCurrentUser(
            authorization=request.headers.get("authorization"),
            xUserId=request.headers.get("x-user-id"),
            xTenantId=request.headers.get("x-tenant-id"),
            xUserRoles=request.headers.get("x-user-roles"),
            xUserDepartments=request.headers.get("x-user-departments"),
            session=session,
        )
    except PermissionDeniedError as exc:
        if exc.message == MSG_AUTH_REQUIRED:
            logger.debug(
                "rateLimitDep 收到匿名请求：getCurrentUser 抛 MSG_AUTH_REQUIRED，"
                "降级到 IP bucket（settings.authMode=%s, allowStubWhenReal=%s）",
                settings.authMode,
                settings.allowStubWhenReal,
            )
            return None
        raise


async def rateLimitDep(
    request: Request,
    _user: "CurrentUser | None" = Depends(_optionalCurrentUser),
) -> None:
    """路由级限流依赖：基于可选身份（公开端点降级 IP bucket）。

    改 fix/public-route-rate-limit-allow-anonymous：原签名用
    ``Depends(getCurrentUser)`` 隐式触发 auth 检查 ⇒ AUTH_MODE=real
    下所有挂 rateLimitDep 的公开端点（典型 /api/v1/auth/login、
    /api/v1/auth/password-policy）被 403 挡掉。本函数改用
    ``_optionalCurrentUser``：拿不到身份时 _user=None，下游
    _extract_user_key 自然返回 "anonymous"（与 docstring 承诺一致）。

    保留行为：
    - getCurrentUser 抛 TOKEN_EXPIRED / TOKEN_INVALID 等带语义的错误
      时继续向上 raise（_optionalCurrentUser 不 catch 这些）
    - 限流触发 raise RateLimitExceeded → 429 JSON
    - limiter.enabled=False 时直接 return（不查 IP）

    按 RATE_LIMIT_KEY_STRATEGY（ip / user_id / ip_user）分桶计数。
    """
    # 写入 request.state，供 _dynamic_key 的 _extract_user_key 使用
    # None 时 _extract_user_key 返回 "anonymous"
    request.state.user = _user

    # ⚠️ **必须兜底设置 view_rate_limit**（2026-12-11，P0-06 17 红普查发现）：
    # slowapi 0.1.10 的 ``@limiter.limit`` 装饰器 wrapper 在 endpoint 返回后
    # **无条件**求值 ``request.state.view_rate_limit`` 作为 ``_inject_headers``
    # 的实参（即使 ``headers_enabled=False``，参数求值发生在短路判断之前）
    # ⇒ KeyError ⇒ 500。本仓 ``_auto_check=False``（见下方）⇒ slowapi 内部
    # 从不设置该属性 ⇒ 凡挂了 ``@limiter.limit`` 的路由在**未超限**时全部 500。
    # 这里在显式检查路径上兜底（None 对 ``_inject_headers`` 是安全的短路值）。
    if not hasattr(request.state, "view_rate_limit"):
        request.state.view_rate_limit = None

    if not limiter.enabled:
        return
    try:
        endpoint_url = request.get("path") or ""
        endpoint_key = endpoint_url

        # 路由级限流（装饰器 @limiter.limit 注册）
        route_limits: list = list(limiter._route_limits.get(endpoint_key, []))
        for lg in limiter._dynamic_route_limits.get(endpoint_key, []):
            try:
                route_limits.extend(list(lg.with_request(request)))
            except ValueError:
                logger.warning("动态限流构造失败 endpoint=%s", endpoint_key)

        # 全局默认限流
        default_limits = _expandLimits(limiter._default_limits, request)
        all_limits = route_limits + default_limits

        if not all_limits:
            return

        limiter._Limiter__evaluate_limits(request, endpoint_key, all_limits)
    except RateLimitExceeded:
        raise
    except Exception as exc:
        logger.warning("限流检查异常: %s", exc)
        raise


def enforceRouteLimit(request: Request, limitValue: str, scope: str) -> None:
    """在**端点内**显式执行一次路由级限流（超限抛 ``RateLimitExceeded``）。

    ## 为什么不用 ``@limiter.limit`` 装饰器

    本仓的限流有一条**已知的键空间错配**（2026-11-16 定位，遗留项待专项修复）：

    1. slowapi 的装饰器自检与中间件自检都由 ``limiter._auto_check`` 开关控制，
       而本仓把它关掉了（见下方 ``limiter._auto_check = False``）；
    2. ``main.py`` **没有**挂 ``SlowAPIMiddleware`` ⇒ 中间件路径根本不存在；
    3. 唯一的执行路径是 ``rateLimitDep``，它按 **URL 路径** 查
       ``limiter._route_limits``；而 slowapi 的装饰器把限额登记在
       **``module.func``** 键上 ⇒ 装饰器登记的路由级限额**永远命不中**。

    ⇒ 结论：装饰器登记的路由级限额在本仓是**死代码**（存量端点同样如此，
    已登记为遗留项，不在单次变更范围内顺手改）。

    ## 本函数的语义

    用 slowapi **同一套** ``Limit`` 语义在端点内显式执行：

    - 桶键 = (key_func 结果, ``scope``) ⇒ 与全局默认限额的桶（scope = URL 路径）
      互相独立，两条限额**同时**生效（先到者触发 429）；
    - 超限抛 ``RateLimitExceeded`` ⇒ 由应用注册的 ``rateLimitExceededHandler``
      转成 429 + 标准包络 + ``Retry-After``；
    - ``limiter.enabled=False`` 时直接放行（与 ``rateLimitDep`` 一致）。

    ``scope`` 建议用「领域:动作」形式的**常量**（如 ``"ontology-discovery:capture"``），
    不要用 URL 路径 —— 挂载前缀会变，路径做键会静默失效。
    """

    if not limiter.enabled:
        return
    limits = list(
        LimitGroup(
            limitValue,
            limiter._key_func,
            scope,
            False,  # per_method
            None,  # methods
            None,  # error_message
            None,  # exempt_when
            1,  # cost
            True,  # override_defaults
        )
    )
    limiter._Limiter__evaluate_limits(request, scope, limits)


def _retryAfterSeconds(currentLimit: tuple[Any, list[str]]) -> int | None:
    """计算当前窗口重置剩余秒数，供 Retry-After 使用；失败时返回 None。

    依赖同步内存存储（storage_uri="memory://"）：get_window_stats 为纯内存查找，
    不阻塞事件循环。若未来改用 Redis 等网络存储，此函数须改为 async。
    """
    try:
        windowStats = limiter.limiter.get_window_stats(currentLimit[0], *currentLimit[1])
        resetIn = 1 + windowStats[0]
        return int(resetIn - time.time())
    except Exception:
        logger.warning("计算 Retry-After 失败", exc_info=True)
        return None


def rateLimitExceededHandler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """限流触发的统一响应：429 + 错误包络 + Retry-After。

    必须为同步函数：slowapi 中间件路径（非装饰路由）用 sync_check_limits，
    会丢弃 async handler 回退到 slowapi 默认响应（非标准包络）。
    """
    logger.warning("限流触发 path=%s detail=%s", request.url.path, exc)
    response = JSONResponse(
        status_code=429,
        content=ErrorResponse(error=MSG_RATE_LIMITED, detail=str(exc)).model_dump(by_alias=True),
    )
    # slowapi 在触发限流时（extension.py:530）先于异常设置 request.state.view_rate_limit
    currentLimit = getattr(request.state, "view_rate_limit", None)
    if currentLimit is not None:
        retryAfter = _retryAfterSeconds(currentLimit)
        if retryAfter is not None:
            response.headers["Retry-After"] = str(retryAfter)
    return response
