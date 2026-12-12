"""统一权限策略版本：原子递增 / 权威读取 / PG 通知（P0-07 T03/T04）。

## 为什么需要持久化版本

P0-01 的 ``PermissionDecision.policyVersion`` 是**判定输入的指纹**（纯函数
重算，见 ``data_permission_contract.computePolicyVersion``）——它回答「这批
输入算出来的值是什么」，**不回答**「缓存里的值是否已经过期」：

- 指纹不可比较大小 ⇒ 「旧序号不得覆盖新值」（C04）无从实现；
- 没有持久化计数器 ⇒ 授权写事务回滚后无法证明「版本没推进」（C01）；
- 没有广播 ⇒ 其它进程的 60s 进程内缓存无法及时失效（T01/T02）。

本模块提供**单调递增**的统一版本（``permission_policy_version``，0207）：

- ``bumpPolicyVersion``：在**调用方事务内**原子 +1（回滚不推进）；
- ``readVersion``：从权威库读当前版本（无行 ⇒ 0）；
- ``notifyPolicyVersion``：事务性 ``pg_notify``（提交才广播，回滚不广播）。

## 通知载荷（只发版本与必要范围）

```json
{"version": 42, "datasources": [7], "reason": "data_permission_grant"}
```

监听端只需要 ``version`` 做单调比较；``datasources`` 供后续分域失效使用。
载荷刻意**不含**主体名 / 表名 / SQL 等敏感内容。
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

#: 统一版本的作用域键。
GLOBAL_SCOPE_KEY = "global"

#: PG 通知频道名。
NOTIFY_CHANNEL = "permission_policy_version"


def datasourceScopeKey(datasourceId: int) -> str:
    """按源版本行的 ``scope_key``（分域优化预留）。"""
    return f"datasource:{int(datasourceId)}"


def _upsertVersionSql() -> str:
    """原子 +1 的单行 upsert（``RETURNING`` 返回新版本）。

    ``INSERT`` 分支用于「行不存在」（测试夹具 TRUNCATE 后种子丢失）⇒ 新行从 1
    开始，仍保持单调；``ON CONFLICT`` 分支才走 +1。
    """
    return (
        "INSERT INTO permission_policy_version (scope_key, version, updated_time) "
        "VALUES (:scope_key, 1, now()) "
        "ON CONFLICT (scope_key) DO UPDATE "
        "SET version = permission_policy_version.version + 1, "
        "    updated_time = now() "
        "RETURNING version"
    )


async def bumpPolicyVersion(
    session: AsyncSession,
    *,
    datasourceIds: Iterable[int] = (),
    reason: str = "",
) -> int:
    """在**当前事务内**原子递增统一版本（并递增相关源版本），返回新版本。

    ⚠️ 调用方负责 commit：事务回滚 ⇒ ``UPDATE`` 与 ``pg_notify`` 一起回滚，
    版本不推进、通知不广播（C01 的语义基础）。
    """
    newVersion = (
        await session.execute(text(_upsertVersionSql()), {"scope_key": GLOBAL_SCOPE_KEY})
    ).scalar_one()

    dsIds = sorted({int(dsId) for dsId in datasourceIds})
    for dsId in dsIds:
        await session.execute(
            text(_upsertVersionSql()),
            {"scope_key": datasourceScopeKey(dsId)},
        )

    await notifyPolicyVersion(
        session,
        version=int(newVersion),
        datasourceIds=dsIds,
        reason=reason,
    )
    logger.info(
        "event=PERMISSION_VERSION_BUMP version=%s datasources=%s reason=%s",
        newVersion,
        dsIds,
        reason,
    )
    return int(newVersion)


async def notifyPolicyVersion(
    session: AsyncSession,
    *,
    version: int,
    datasourceIds: Iterable[int] = (),
    reason: str = "",
) -> None:
    """事务性 ``pg_notify``：提交时投递，回滚时丢弃。"""
    payload = json.dumps(
        {
            "version": int(version),
            "datasources": sorted({int(dsId) for dsId in datasourceIds}),
            "reason": reason,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    await session.execute(
        text("SELECT pg_notify(:channel, :payload)"),
        {"channel": NOTIFY_CHANNEL, "payload": payload},
    )


async def readVersion(
    session: AsyncSession, *, datasourceId: int | None = None
) -> int:
    """读权威版本（统一版本与按源版本取 max；无行 ⇒ 0）。

    使用调用方会话。**敏感操作必须用新会话读**（避开长事务快照），见
    ``sensitive_access_gate.readAuthoritativePolicyVersion``。
    """
    scopeKeys = [GLOBAL_SCOPE_KEY]
    if datasourceId is not None:
        scopeKeys.append(datasourceScopeKey(datasourceId))
    versions: list[int] = []
    for scopeKey in scopeKeys:
        value = (
            await session.execute(
                text(
                    "SELECT version FROM permission_policy_version "
                    "WHERE scope_key = :scope_key"
                ),
                {"scope_key": scopeKey},
            )
        ).scalar_one_or_none()
        if value is not None:
            versions.append(int(value))
    return max(versions) if versions else 0
