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

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True)
class OracleConnParams:
    """Oracle 连接参数（密码是解密后的明文）。"""

    host: str
    port: int
    serviceName: str
    username: str
    password: str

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
    return OracleConnParams(
        host=ds.host,
        port=ds.port,
        serviceName=ds.database_name,
        username=ds.username,
        password=decryptApiKey(ds.password_encrypted),
    )
