"""菜单可见性判定（批 6 T5 提取）。

**为什么提取**：``GET /api/v1/menu-config``（侧边栏）与首页收藏
（``/api/v1/home/favorites``）必须对「同一个用户看到哪些菜单」给出**同一份
答案**。两处各写一份 ⇒ 必然漂移（授权改了、收藏还按旧口径过滤）。
⇒ 本模块是**唯一判定落点**，两处都调它。

判定规则（与提取前 ``app/api/v1/menu_config.py::getMenuConfig`` 逐字等价）：

- **DB 身份命中且非 admin** ⇒ ``PermissionService.computeEffective`` 的有效
  菜单合集（direct ∪ role ∪ org）；
- **admin 角色** 或 **stub 回退**（``dbUserId is None``）⇒ 不过滤，返回全部
  可见叶码（与 Phase D 前行为一致，保持 dev/test 打开即用）。

⚠️ **返回的是「可见」叶码**（``path`` 非空 **且** ``visible=True``）：

- 收藏只能指向用户**看得见**的菜单（收藏不可见的菜单没有意义）；
- ``/menu-config`` 端点本身也只渲染 ``visible=True`` 的行 ⇒ 同一用户下
  ``/menu-config`` 渲染出的叶码集合 **恒等于** 本函数的返回值
  （集成测试 ``test_home_favorites_api.py`` 锁住这一点）。

⚠️ 与 ``menu_config.getMenuConfig`` 的**行为等价性**：
该端点此前对 admin 传 ``allowed_codes=None``（不过滤），对普通用户传
``frozenset(eff.menu_codes)``。本函数返回的是**可见**叶码 ⇒ 两者对
``list_sections`` 的过滤效果一致（``list_sections`` 自己再按
``visible=True`` 过滤一次，且一级类永远不受 ``allowed_codes`` 影响）。

依赖方向（单向，无环）::

    menu_visibility → menu_config_service / permission_service / models.rbac
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.rbac import ADMIN_ROLE_CODE
from app.services.menu_config_service import MenuConfigService
from app.services.permission_service import PermissionService

if TYPE_CHECKING:  # pragma: no cover —— 仅类型标注，避免运行期 import 环
    from app.dependencies import CurrentUser

__all__ = ["resolveVisibleMenuCodes"]


async def resolveVisibleMenuCodes(
    session: AsyncSession,
    *,
    user: CurrentUser,
) -> set[str]:
    """当前用户可见的菜单叶码集合。

    :param session: 复用请求级会话（只读 SELECT）。
    :param user: 当前身份（``dbUserId`` / ``roles`` 决定过滤口径）。
    :returns: 可见叶码集合（``path`` 非空 且 ``visible=True``）。
    """
    svc = MenuConfigService(session)
    visibleLeaf = await svc.leaf_codes(only_visible=True)
    if user.dbUserId is None or ADMIN_ROLE_CODE in (user.roles or ()):
        # admin / stub 回退：不过滤（此分支不需要 allLeaf，省一次查询）。
        return set(visibleLeaf)
    # 授权合集的「候选宇宙」= 全部叶码（含不可见项）—— 与提取前一致：
    # 不可见项的授权不参与展示，但也不该让 computeEffective 报「未知菜单码」。
    allLeaf = await svc.leaf_codes(only_visible=False)
    effective = await PermissionService().computeEffective(
        session, user.dbUserId, all_menu_codes=allLeaf
    )
    return {code for code in effective.menu_codes if code in visibleLeaf}
