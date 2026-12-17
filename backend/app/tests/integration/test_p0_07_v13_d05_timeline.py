"""D05 · P0-07 —— D05.04 传播时延时间线 与 D05.05 回退演练。

与 ``test_p0_07_v13_d05.py``（D05.01–D05.03 屏障与缓存恢复）分开成文件，
保持每个文件在仓库的文件规模上限内。共享支持见 ``p007_d05_support.py``。
"""

from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import GrantSubjectType
from app.domain.exceptions import TableAclUnavailable
from app.services.data_permission_service import getDataPermissionService
from app.services.permission_cache_monitor import (
    getPermissionCacheMonitor,
    resetPermissionCacheMonitor,
)
from app.services.sensitive_access_gate import assertSensitiveAccessCurrent
from app.tests.integration import test_p0_07_acceptance as acceptance
from app.tests.integration.p007_d05_support import (
    _MAX_LATENCY_MS,
    _TABLE,
    _resetPermissionState,  # noqa: F401  (autouse 夹具)
    _revokeRole,
)
from app.tests.integration.test_p0_07_acceptance import (
    _grant,
    _mkDatasource,
    _mkUser,
    _unique,
)

pytestmark = pytest.mark.asyncio


async def test_d05_05_rollback_drill_cache_disabled_authoritative_only(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """回退演练（任务书 §6）：停用决策缓存后仍能正确判定，且不确定即拒绝。

    演练顺序：
    1. 授权 ⇒ 放行；
    2. **停用决策缓存**（监听器停掉 + 单例丢弃）⇒ 只剩权威读路径；
    3. 撤权 ⇒ 立即拒绝（没有 5s/60s 宽限）；
    4. 权威源不可用 ⇒ 敏感交付 **拒绝**（503），不得回落到过期允许值。
    """
    ds = await _mkDatasource(dbSession)
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("d05-05-role"))
    assert role is not None
    await _grant(
        dbSession,
        ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        tables=[_TABLE],
    )

    service = getDataPermissionService()
    service.clearCache()
    allowed = await service.resolveEffective(
        dbSession, user_id=user.id, datasource_id=ds.id
    )
    assert _TABLE in allowed.tables, allowed

    # ② 停用决策缓存：监听器停掉 + 单例丢弃（进程内无「已知版本」可用）
    monitor = getPermissionCacheMonitor()
    await monitor.stop()
    resetPermissionCacheMonitor()
    service.clearCache()
    stillAllowed = await service.resolveEffective(
        dbSession, user_id=user.id, datasource_id=ds.id
    )
    assert _TABLE in stillAllowed.tables, "停用缓存后仍应按权威放行"

    # ③ 撤权 ⇒ 立即拒绝（无缓存宽限）
    await _revokeRole(subjectId=role.id, datasourceId=ds.id, actor="d05-05")
    denied = await service.resolveEffective(
        dbSession, user_id=user.id, datasource_id=ds.id
    )
    assert not denied.fullAccess and _TABLE not in denied.tables, denied

    # ④ 权威源不可用 ⇒ 敏感交付受控拒绝（fail-closed）
    async def _boom(*_args, **_kwargs):
        raise RuntimeError("authority db down")

    monkeypatch.setattr("app.services.sensitive_access_gate.readVersion", _boom)
    with pytest.raises(TableAclUnavailable):
        await assertSensitiveAccessCurrent(
            datasourceId=ds.id, userId=user.id, requiredTables=frozenset({_TABLE})
        )




async def test_d05_04_propagation_timeline_under_threshold(
    dbSession: AsyncSession,
) -> None:
    """D05.04：三场景各 30 样本，全部 ≤5000ms；样本行写入 ``timeline.csv``。"""
    acceptance._DB_SESSION = dbSession
    scenarios = (
        ("v13_normal", True, False),
        ("v13_lost_notification", False, False),
        ("v13_reconnect", True, True),
    )
    for scenario, listen, dropListener in scenarios:
        result = await acceptance._runLatencyGroup(
            samples=30,
            listen=listen,
            dropListener=dropListener,
            scenario=scenario,
            requestIdPrefix=f"d05-04-{scenario}",
        )
        print(f"\nD05-04 {scenario}", result)
        assert result["errors"] == [], result
        assert result["samplesMeasured"] == 30, result
        assert result["timeouts"] == 0, result
        assert result["maxMs"] is not None and result["maxMs"] <= _MAX_LATENCY_MS, result
        assert all(not row["anomaly"] for row in result["evidence"]), result
        # 请求编号逐样本唯一（可对账）
        requestIds = [row["requestId"] for row in result["evidence"]]
        assert len(set(requestIds)) == len(requestIds), requestIds
        # A/B 必须是不同 PID
        assert all(row["aPid"] != row["bPid"] for row in result["evidence"])
