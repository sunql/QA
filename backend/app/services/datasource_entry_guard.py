"""L0 数据源入口守卫共享助手（设计 §8.2 第 2 层）。

所有消费 ``datasourceId`` 的入口在拿到数据源后、执行业务逻辑之前调用本模块，
把「不可见」的拒绝时机前移到入口（403 ``DATASOURCE_ACCESS_DENIED``）。执行层
第 3 层兜底（``data_access_guard``）仍然存在，本模块是**报错时机前移**，不是
补安全洞。

口径与 ``app.services.datasource_service.assertDatasourceVisible`` 完全一致：
- ``user=None``（内部调用 / 系统域，无 HTTP 身份）⇒ 跳过判定；
- admin 恒可见；大小写敏感；``visible_roles`` NULL/空 ⇒ 全员可见。
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.models import DataSource
from app.services.datasource_service import DataSourceService, assertDatasourceVisible


def guardDatasourceVisible(ds: DataSource, user: CurrentUser | None) -> None:
    """对**已加载**的数据源做可见性断言（``user=None`` ⇒ 系统域跳过）。"""
    if user is None:
        return
    assertDatasourceVisible(ds, user)


async def guardDatasourceEntry(
    session: AsyncSession,
    datasourceId: int,
    user: CurrentUser | None,
) -> DataSource:
    """按 id 加载数据源并做可见性断言；返回已校验的 ``DataSource``。

    不存在 ⇒ ``NotFoundError``（404）；不可见 ⇒ ``PermissionDeniedError``（403）。
    需要数据源对象的调用方可直接复用返回值，避免二次查询。
    """
    ds = await DataSourceService().get(session, datasourceId)
    guardDatasourceVisible(ds, user)
    return ds
