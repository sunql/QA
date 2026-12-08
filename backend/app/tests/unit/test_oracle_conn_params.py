"""诊断脚本的 Oracle 连接参数：必须从 ``data_source`` 行取，不得硬编码。

背景（2026-12-08 撞库事故的同源风险）：
三个诊断脚本原本写死 ``USER = "ZJTH"`` + 从 ``ORACLE_PASSWORD`` 读口令，而
``backend/.env`` 里的变量名其实是 ``ORACLE_ZJTH_PASSWORD`` ⇒

1. 脚本因缺 env 直接退出（跑不起来）；或
2. 谁手工 ``export ORACLE_PASSWORD=<某个旧值>`` ⇒ **用错口令连生产库** ⇒
   连续失败登录把账号锁死。

⇒ 改成：从 ``data_source`` 行取连接参数（host/port/service/username）+ 用应用
``SECRET_KEY`` 解密 ``password_encrypted``。**单一事实源**，账号轮换后脚本自动
跟着变，不存在陈旧口令。

本测试用真实 PG（仓内 unit 一律真实 PG），插入一行假数据源行，断言取出来的
参数就是那一行的值。
"""

from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from scripts.oracle_conn import OracleConnParams, loadOracleConnParams

#: 保留测试网段（RFC 5737）——永不代表任何真实主机
_FAKE_HOST = "192.0.2.70"


async def _seedDataSource(dbSession: AsyncSession, datasourceId: int = 9101) -> None:
    from app.domain.models import DataSource
    from app.infrastructure.security.crypto import encryptApiKey

    dbSession.add(DataSource(
        id=datasourceId,
        name=f"oracle-conn-probe-{datasourceId}",
        type="oracle",
        host=_FAKE_HOST,
        port=1521,
        database_name="X3V71ORA",
        username="probe-user",
        password_encrypted=encryptApiKey("probe-pw"),
        is_active=True,
        is_default=False,
    ))
    await dbSession.flush()


async def test_load_params_reads_row_and_decrypts_password(dbSession: AsyncSession) -> None:
    """取到的 host/port/service/username 必须逐字来自该行；密码是解密后的明文。"""
    await _seedDataSource(dbSession)

    params = await loadOracleConnParams(dbSession, 9101)

    assert isinstance(params, OracleConnParams)
    assert params.host == _FAKE_HOST
    assert params.port == 1521
    assert params.serviceName == "X3V71ORA"
    assert params.username == "probe-user"
    assert params.password == "probe-pw"


async def test_load_params_raises_when_row_missing(dbSession: AsyncSession) -> None:
    """数据源不存在 ⇒ 明确报错（而不是连到某个默认主机）。"""
    with pytest.raises(LookupError):
        await loadOracleConnParams(dbSession, 999999)
