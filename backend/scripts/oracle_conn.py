"""诊断脚本共用：Oracle 连接参数**从 data_source 行取**（单一事实源）。

为什么不用 env 里的口令：
- ``backend/.env`` 的变量名是 ``ORACLE_ZJTH_PASSWORD``，而三个诊断脚本历史上读的是
  ``ORACLE_PASSWORD`` ⇒ 名字对不上（脚本直接退出）；谁手工 export 一个**旧值**就会
  **用错口令连生产库** ⇒ 连续失败登录把账号锁死（2026-12-08 事故形态）。
- 口令在 ``data_source.password_encrypted`` 里，由应用 ``SECRET_KEY``（Fernet）加密；
  解密它得到的永远是**当前生效**的口令 ⇒ 账号轮换后脚本自动跟上，不存在陈旧口令。

用法（脚本内）::

    from scripts.oracle_conn import loadOracleConnParams
    params = await loadOracleConnParams(session, datasource_id)
    conn = oracledb.connect(
        user=params.username, password=params.password, dsn=params.dsn
    )
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True)
class OracleConnParams:
    """Oracle 连接参数（密码是解密后的明文）。"""

    host: str
    port: int
    serviceName: str
    username: str
    #: ⚠️ ``repr=False``：dataclass 默认 repr 会打印明文口令 ⇒ 一句
    #: ``logger.error("params=%s", params)`` 就把口令写进日志。
    password: str = field(repr=False)

    @property
    def dsn(self) -> str:
        """oracledb 的 DSN 串（thin 模式）。"""
        return f"{self.host}:{self.port}/{self.serviceName}"


async def loadOracleConnParams(
    session: AsyncSession,
    datasourceId: int,
) -> OracleConnParams:
    """按数据源 id 取 Oracle 连接参数（含解密后的口令）。

    Raises:
        LookupError: 该 id 的数据源不存在。
        ValueError: 类型不是 oracle / 数据源已停用 / 口令为空。

    ⚠️ **空口令必须在这里 fail-fast**：``oracledb.connect(password="")`` 会产生一次
    **真实的失败登录** —— 而失败登录次数正是 Oracle 锁号策略的计量单位
    （2026-12-08 事故：28 次失败 ⇒ 账号锁死）。
    """
    from app.domain.models import DataSource
    from app.infrastructure.security.crypto import decryptApiKey

    ds = (
        await session.execute(
            select(DataSource).where(DataSource.id == datasourceId)
        )
    ).scalars().first()
    if ds is None:
        raise LookupError(f"数据源 {datasourceId} 不存在")
    if ds.type != "oracle":
        raise ValueError(
            f"数据源 {datasourceId} 的类型是 {ds.type!r}，不是 oracle；"
            "拿它的参数去连 Oracle 会产生一次无意义的失败登录。"
        )
    if not ds.is_active:
        raise ValueError(
            f"数据源 {datasourceId} 已停用，拒绝连接（停用源不应被发起登录）。"
        )
    password = decryptApiKey(ds.password_encrypted)
    if not password:
        raise ValueError(
            f"数据源 {datasourceId} 的口令为空，拒绝连接"
            "（空口令 ⇒ 一次真实失败登录 ⇒ 计入 Oracle 锁号计数）。"
        )
    return OracleConnParams(
        host=ds.host,
        port=ds.port,
        serviceName=ds.database_name,
        username=ds.username,
        password=password,
    )


async def openOracleConn(datasourceId: int):
    """按数据源 id 建一条 Oracle 连接（连接参数来自 data_source 行）。

    诊断脚本的共用入口：把「取参数 + 建连接 + 释放 PG 引擎」三件事收在一处，
    避免三个脚本各抄一份（DRY），也避免 PG 引擎泄漏
    （``getSessionFactory`` 是进程级单例，``asyncio.run`` 结束后不 dispose 会
    留下 ``ResourceWarning: unclosed connection``）。
    """
    from app.infrastructure.database import disposeEngine, getSessionFactory

    factory = getSessionFactory()
    try:
        async with factory() as session:
            params = await loadOracleConnParams(session, datasourceId)
    finally:
        await disposeEngine()

    import oracledb

    return oracledb.connect(
        user=params.username, password=params.password, dsn=params.dsn
    )
