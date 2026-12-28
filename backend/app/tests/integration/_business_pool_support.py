"""业务连接池（``business_db_pool``）适配器缓存在集成测试中的隔离处置。

为什么需要它
------------
``business_db_pool._adapters`` 是**进程级**注册表，键**只有** ``datasourceId``。
而集成夹具每个用例都 ``TRUNCATE ... RESTART IDENTITY CASCADE`` ⇒ ``data_source``
的自增序列**被复位** ⇒ **后一个用例新建的数据源会复用同一个 id**。

⇒ 前一个用例留在该 id 上的适配器（可能指向**别的主机**，例如占位域名
``db.example.com``）会被后一个用例的 ``get_adapter`` **直接取用** ⇒ 真实查询时
连到错误的主机。

NAV-R03 实证（CI run 52178389299 / ``integration shard 3``）：
``test_p0_07_v13_d05.py::test_d05_03a_query_barrier_revocation_blocks_execution``
报 ``socket.gaierror: [Errno -5] No address associated with hostname``，
且失败发生在**撤权前的阳性对照**（第一次真实查询），不是撤权窗口内。
同进程更早的 ``test_datasource_schema_api.py`` 留下了
``postgresql+asyncpg://pg:secret@db.example.com:5433/db`` 这条缓存条目。

处置
----
新建数据源行之后**释放该 id 上的缓存条目**：同一测试内 id 递增不复用，
此时该 id 上若已有适配器，只可能属于**已被 TRUNCATE 掉的旧行** ⇒ 必是陈旧条目。
本模块提供这一处置的唯一实现，供各 ``_mkSelfDatasource`` 夹具复用。
"""

from __future__ import annotations

from app.infrastructure import business_db_pool

__all__ = ["releaseAdapterForRecycledId"]


async def releaseAdapterForRecycledId(datasourceId: int) -> None:
    """释放 ``datasourceId`` 上可能残留的陈旧适配器（id 被 TRUNCATE 复位后复用）。

    必须在**新建数据源行之后**调用：只有那时才知道最终 id；且此时该 id 上若已
    有适配器，只可能属于**已被 TRUNCATE 掉的旧行**（同一测试内 id 递增不复用）。

    无对应缓存条目时是空操作；释放失败（引擎绑在已关闭的事件循环上等）只记
    warning，不让用例失败。
    """
    await business_db_pool.dispose_adapter(datasourceId)
