"""回答卡片的**授权范围派生与筛选求交**（CHAT-01 · V1.5.2 A 线）。

为什么需要它
------------
V1.5.1 的样本端点 `GET /api/v1/answer-samples/procurement` 把 `orgs` / `suppliers`
**当作授权范围直接使用**：任何已登录用户传 `orgs=A,B` 就能看到 B 组织的行。
在真实运行接入前，这构成「范围误用」的缝；本模块把口径收口为：

1. **授权范围只从服务端 DB 身份派生**（`users` / `user_organizations`），
   不信任请求头（`X-User-Departments` 等可伪造）与客户端筛选参数；
2. **用户筛选与授权范围求交**：请求的组织必须**全部**落在授权组织内；
   任一越界 ⇒ 403 `ORGANIZATION_OUT_OF_SCOPE`（与真实查询引擎
   `ai_application_query._resolveOrganizations` 同一口径）；未请求 ⇒ 用全部授权组织；
3. **无授权组织** ⇒ 返回空元组（调用方展示「授权范围内无数据」），
   **不回落默认组织**（此前默认回落到 `A` 就是越权起点）；
4. 供应商筛选只是**用户筛选**（只能收窄，不能扩大组织范围），走同一份清洗/上限校验。

真实查询引擎与样本端点是两个面（样本不得替代真实应用），但共用这里的纯函数
`intersectRequestedOrganizations`，避免两处口径漂移。
"""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.exceptions import PermissionDeniedError, ValidationError
from app.services.ai_application_resolution import resolveIdentity

#: 与 `ai_application_schemas` 的筛选上限一致（边界校验，防超长/超量参数）。
MAX_FILTER_VALUES = 20
MAX_FILTER_VALUE_LENGTH = 64

#: 越权筛选的错误码（与真实查询引擎一致；前端按 code 识别 403 失权态）。
ORG_OUT_OF_SCOPE_CODE = "ORGANIZATION_OUT_OF_SCOPE"


def normalizeListFilter(values: Iterable[str] | None) -> tuple[str, ...]:
    """清洗筛选列表：去空白 / 跳空段 / 去重（保序）/ 边界长度与数量校验。"""
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in values or ():
        text = str(raw).strip()
        if not text:
            continue
        if len(text) > MAX_FILTER_VALUE_LENGTH:
            raise ValidationError(
                f"筛选值长度不得超过 {MAX_FILTER_VALUE_LENGTH}",
                details={"field": "filters", "code": "FILTER_VALUE_TOO_LONG"},
            )
        if text in seen:
            continue
        seen.add(text)
        cleaned.append(text)
    if len(cleaned) > MAX_FILTER_VALUES:
        raise ValidationError(
            f"筛选值最多 {MAX_FILTER_VALUES} 个",
            details={"field": "filters", "code": "TOO_MANY_FILTER_VALUES"},
        )
    return tuple(cleaned)


def intersectRequestedOrganizations(
    authorized: Iterable[str],
    requested: Iterable[str] | None = None,
) -> tuple[str, ...]:
    """服务端授权组织 ∩ 用户请求组织（纯函数；越界即拒绝，无交集返回空）。

    - 未请求 ⇒ 返回全部授权组织（排序后，稳定输出）；
    - 请求含授权外组织 ⇒ `PermissionDeniedError` 403 `ORGANIZATION_OUT_OF_SCOPE`；
    - 授权集合为空且无请求 ⇒ 空元组（代表「没有可展示的授权范围」）。
    """
    authorizedSet = {str(v).strip() for v in authorized if str(v).strip()}
    requestedList = normalizeListFilter(requested)
    if not requestedList:
        return tuple(sorted(authorizedSet))
    outOfScope = [org for org in requestedList if org not in authorizedSet]
    if outOfScope:
        raise PermissionDeniedError(
            "请求的组织超出授权范围",
            details={"code": ORG_OUT_OF_SCOPE_CODE},
        )
    return tuple(sorted(org for org in requestedList if org in authorizedSet))


async def resolveAuthorizedOrganizations(
    session: AsyncSession, user: CurrentUser
) -> tuple[str, ...]:
    """从真实 DB 身份派生当前用户的授权组织 code（不信任请求头）。"""
    identity = await resolveIdentity(session, user)
    return tuple(sorted(identity.organizations))


async def resolveScopedOrganizations(
    session: AsyncSession,
    user: CurrentUser,
    requested: Iterable[str] | None = None,
) -> tuple[str, ...]:
    """派生授权组织并与用户筛选求交（样本端点与真实查询的共同入口）。"""
    authorized = await resolveAuthorizedOrganizations(session, user)
    return intersectRequestedOrganizations(authorized, requested)
