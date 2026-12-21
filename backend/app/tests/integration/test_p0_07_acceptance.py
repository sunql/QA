"""P0-07 权限撤销与缓存 —— 验收用例（T01–T08 / C01–C06）。

真实 PostgreSQL + 两个**独立进程**（不同 PID、共享专用 PG、不共享内存）：
``p007_worker.py`` 的 ``listen`` 进程预热授权缓存并每 100ms 核验，``write``
进程在独立事务里授权/撤权/回滚。父进程按**单调时钟**记录 A 提交回执与 B
首次稳定拒绝，量化传播延迟（T06：每组 ≥30 样本，全部 ≤5000ms）。

覆盖：
- T01 跨进程复现旧值（禁同进程协程冒充）；
- T02 写入口全部推进统一版本；
- T03 事务回滚/并发/旧通知；T04 丢通知/重连/缓存竞争；
- T05 敏感交付前权威复核；T06 传播延迟；T07 长任务同步屏障；T08 无缓存回退；
- C01–C06 逐项留证。
"""

from __future__ import annotations

import asyncio
import csv
import os
import statistics
import sys
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import DataSourceType, GrantSubjectType
from app.domain.models import (
    DataPermissionGrant,
    DataSource,
    Organization,
    Role,
    SessionMessage,
    SessionQueryState,
    User,
    UserOrganization,
    UserRole,
)
from app.infrastructure.security.crypto import encryptApiKey
from app.services.data_permission_grant_service import (
    commitGrantWrite,
    replaceSubjectTableGrants,
)
from app.services.data_permission_service import (
    DEFAULT_CACHE_TTL_SECONDS,
    getDataPermissionService,
)
from app.services.permission_cache_monitor import (
    getPermissionCacheMonitor,
    resetPermissionCacheMonitor,
)
from app.services.policy_version_service import bumpPolicyVersion, readVersion
from app.services.sensitive_access_gate import (
    assertSensitiveAccessCurrent,
    getSensitiveArtifactRegistry,
    revalidateSessionDataAccess,
)
from app.domain.exceptions import TableAccessDenied, TableAclUnavailable
from app.infrastructure.request_scope import RequestScope, resetScope, setScope
from app.services.ontology_binding_resolver import ResolvedBinding
from app.tests._pg_support import resolveTestDatabaseUrl

pytestmark = pytest.mark.asyncio

_BACKEND_ROOT = Path(__file__).resolve().parents[3]
_ADMIN_HEADERS = {"X-User-Id": "p007-admin", "X-User-Roles": "admin"}
_MAX_LATENCY_MS = 5000.0
_TABLE = "BPSUPPLIER"


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


# ---------------------------------------------------------------------------
# 夹具
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
async def _resetPermissionState() -> AsyncIterator[None]:
    """每个用例清缓存、停监听、清交付台账（单例状态不串味）。"""
    resetPermissionCacheMonitor()
    getDataPermissionService().clearCache()
    getSensitiveArtifactRegistry().clear()
    yield
    monitor = getPermissionCacheMonitor()
    await monitor.stop()
    resetPermissionCacheMonitor()
    getDataPermissionService().clearCache()
    getSensitiveArtifactRegistry().clear()


async def _mkDatasource(
    session: AsyncSession, *, tableAclEnabled: bool = True
) -> DataSource:
    ds = DataSource(
        name=_unique("p007-ds"),
        type=DataSourceType.POSTGRESQL,
        host="localhost",
        port=5433,
        database_name="qa_metadata_test_p007",
        username="qa_user",
        password_encrypted=encryptApiKey("unused"),
        is_active=True,
        table_acl_enabled=tableAclEnabled,
    )
    session.add(ds)
    await session.commit()
    await session.refresh(ds)
    return ds


async def _mkUser(
    session: AsyncSession, *, roleCode: str | None = None, orgCode: str | None = None
) -> tuple[User, Role | None, Organization | None]:
    user = User(username=_unique("p007-user"), display_name="p007 user", enabled=True)
    session.add(user)
    await session.flush()
    role = None
    org = None
    if roleCode is not None:
        role = Role(code=roleCode, name=roleCode)
        session.add(role)
        await session.flush()
        session.add(UserRole(user_id=user.id, role_id=role.id))
    if orgCode is not None:
        org = Organization(code=_unique(orgCode), name=orgCode)
        session.add(org)
        await session.flush()
        session.add(UserOrganization(user_id=user.id, organization_id=org.id))
    await session.commit()
    await session.refresh(user)
    return user, role, org


async def _grant(
    session: AsyncSession,
    ds: DataSource,
    *,
    subjectType: str,
    subjectId: int,
    tables: list[str | None],
) -> None:
    for table in tables:
        session.add(
            DataPermissionGrant(
                subject_type=subjectType,
                subject_id=subjectId,
                datasource_id=ds.id,
                table_name=table,
            )
        )
    await session.commit()


# ---------------------------------------------------------------------------
# 跨进程 worker
# ---------------------------------------------------------------------------


class Worker:
    """``p007_worker.py`` 的子进程句柄（JSON lines over stdin/stdout）。"""

    def __init__(self, proc: asyncio.subprocess.Process, role: str, pid: int) -> None:
        self._proc = proc
        self.role = role
        self.pid = pid
        self._stderrTask = asyncio.create_task(self._drainStderr())
        self._stderr: list[str] = []

    @classmethod
    async def start(cls, mode: str, *extra: str) -> "Worker":
        env = dict(os.environ)
        env["DATABASE_URL"] = resolveTestDatabaseUrl()
        env["TEST_DATABASE_URL"] = resolveTestDatabaseUrl()
        env.setdefault("APP_ENV", "test")
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "app.tests.integration.p007_worker",
            mode,
            *extra,
            cwd=str(_BACKEND_ROOT),
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        worker = cls(proc, mode, proc.pid)
        ready = await asyncio.wait_for(worker._read(), timeout=60)
        assert ready.get("event") == "ready", ready
        return worker

    async def _read(self) -> dict:
        import json

        assert self._proc.stdout is not None
        while True:
            line = await asyncio.wait_for(self._proc.stdout.readline(), timeout=60)
            if not line:
                raise RuntimeError(
                    f"worker {self.role} 提前退出；stderr=\n"
                    + "".join(self._stderr[-40:])
                )
            textLine = line.decode(errors="replace").strip()
            if not textLine.startswith("{"):
                # 防御：app 的普通日志若误入 stdout，不当作协议消息。
                continue
            try:
                return json.loads(textLine)
            except json.JSONDecodeError:
                continue

    async def send(self, command: dict) -> dict:
        assert self._proc.stdin is not None
        import json

        self._proc.stdin.write(
            (json.dumps(command, ensure_ascii=False) + "\n").encode()
        )
        await self._proc.stdin.drain()
        return await self._read()

    async def _drainStderr(self) -> None:
        assert self._proc.stderr is not None
        while True:
            line = await self._proc.stderr.readline()
            if not line:
                return
            self._stderr.append(line.decode(errors="replace"))
            if len(self._stderr) > 200:
                self._stderr.pop(0)

    async def close(self) -> None:
        try:
            await self.send({"cmd": "stop"})
        except Exception:  # noqa: BLE001
            pass
        try:
            await asyncio.wait_for(self._proc.wait(), timeout=15)
        except asyncio.TimeoutError:
            self._proc.kill()
            await self._proc.wait()
        self._stderrTask.cancel()


def _pct(values: list[float], pct: float) -> float:
    """简单 P95（最近秩法；样本少时取最大）。"""
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(pct / 100 * len(ordered))) - 1))
    return ordered[index]


#: D05.04 时间线交付物（``timeline.csv``）的列。
_TIMELINE_COLUMNS = (
    "scenario",
    "sample",
    "requestId",
    "aPid",
    "bPid",
    "grantVersion",
    "revokeVersion",
    "latencyMs",
    "bListening",
    "bHealthy",
    "anomaly",
)


def _appendTimelineRows(scenario: str, rows: list[dict]) -> None:
    """把本组样本追加到 ``P007_TIMELINE_OUT`` 指定的 CSV（D05.04 交付物）。

    未设置环境变量 ⇒ 不落盘（普通 CI 运行不产生副作用）。
    """
    outPath = os.environ.get("P007_TIMELINE_OUT")
    if not outPath or not rows:
        return
    exists = Path(outPath).exists()
    with open(outPath, "a", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=_TIMELINE_COLUMNS)
        if not exists:
            writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    "scenario": scenario,
                    "sample": row.get("index"),
                    "requestId": row.get("requestId"),
                    "aPid": row.get("aPid"),
                    "bPid": row.get("bPid"),
                    "grantVersion": row.get("grantVersion"),
                    "revokeVersion": row.get("revokeVersion"),
                    "latencyMs": row.get("latencyMs"),
                    "bListening": row.get("bListening"),
                    "bHealthy": row.get("bHealthy"),
                    "anomaly": row.get("anomaly"),
                }
            )


async def _runLatencyGroup(
    *,
    samples: int,
    listen: bool,
    dropListener: bool,
    scenario: str = "",
    requestIdPrefix: str = "",
) -> dict:
    """跑一组延迟样本：A 撤权提交 → B 首次稳定拒绝。

    Args:
        scenario: 时间线 CSV 的场景名（默认按监听状态推导）。
        requestIdPrefix: 请求编号前缀（D05.01：把每个样本的 A/B 动作绑到
            同一个请求号上，便于逐条对账）。
    """
    ds = await _mkDatasource(_DB_SESSION)
    user, role, _ = await _mkUser(_DB_SESSION, roleCode=_unique("p007-role"))
    assert role is not None
    await _grant(
        _DB_SESSION,
        ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        tables=[_TABLE],
    )

    scenarioName = scenario or ("reconnect" if dropListener else (
        "normal" if listen else "lost_notification"
    ))
    A = await Worker.start("write")
    B = await Worker.start("listen", *([] if listen else ["--no-listener"]))
    latencies: list[float] = []
    timeouts = 0
    errors: list[str] = []
    evidence: list[dict] = []
    try:
        for index in range(samples):
            requestId = f"{requestIdPrefix or scenarioName}-{index:03d}"
            # A 恢复授权（新版本），B 预热允许结果。
            granted = await A.send(
                {
                    "cmd": "grant",
                    "requestId": f"{requestId}-grant",
                    "subjectType": GrantSubjectType.ROLE.value,
                    "subjectId": role.id,
                    "datasourceId": ds.id,
                    "tables": [_TABLE],
                }
            )
            # 预热是**前置条件**（不是被测量的量）⇒ 允许有限次重试：
            # B 进程刚启动 / 刚清缓存时可能读到上一轮的旧状态，重试即可稳定。
            warm: dict = {}
            for _attempt in range(3):
                warm = await B.send(
                    {
                        "cmd": "warm",
                        "requestId": f"{requestId}-warm",
                        "userId": user.id,
                        "datasourceId": ds.id,
                    }
                )
                if not warm.get("fullAccess") and _TABLE in warm.get("tables", []):
                    break
                await asyncio.sleep(0.2)
            if warm.get("fullAccess") or _TABLE not in warm.get("tables", []):
                errors.append(f"sample {index}: 预热未命中允许 {warm}")
                continue
            if dropListener:
                await B.send({"cmd": "dropListener", "requestId": f"{requestId}-drop"})
            # A 撤权提交；以提交回执的单调时钟为起点。
            revoked = await A.send(
                {
                    "cmd": "revoke",
                    "requestId": f"{requestId}-revoke",
                    "subjectType": GrantSubjectType.ROLE.value,
                    "subjectId": role.id,
                    "datasourceId": ds.id,
                }
            )
            change = await B.send(
                {
                    "cmd": "awaitChange",
                    "requestId": f"{requestId}-await",
                    "userId": user.id,
                    "datasourceId": ds.id,
                    "removedTable": _TABLE,
                    "stable": 3,
                    "timeoutSeconds": 8,
                }
            )
            if not change.get("ok"):
                timeouts += 1
                errors.append(f"sample {index}: timeout {change}")
                continue
            latencyMs = (change["stableMono"] - revoked["mono"]) * 1000.0
            latencies.append(latencyMs)
            evidence.append(
                {
                    "index": index,
                    "requestId": requestId,
                    "aPid": revoked["pid"],
                    "bPid": warm["pid"],
                    "grantVersion": granted.get("version"),
                    "revokeVersion": revoked.get("version"),
                    "warmTables": warm.get("tables"),
                    "latencyMs": round(latencyMs, 2),
                    "bListening": change.get("listening"),
                    "bHealthy": change.get("healthy"),
                    "anomaly": latencyMs > _MAX_LATENCY_MS,
                }
            )
    finally:
        await B.close()
        await A.close()

    _appendTimelineRows(scenarioName, evidence)

    return {
        "scenario": scenarioName,
        "datasourceId": ds.id,
        "samplesRequested": samples,
        "samplesMeasured": len(latencies),
        "timeouts": timeouts,
        "errors": errors,
        "maxMs": round(max(latencies), 2) if latencies else None,
        "p95Ms": round(_pct(latencies, 95), 2) if latencies else None,
        "meanMs": round(statistics.mean(latencies), 2) if latencies else None,
        "evidence": evidence,
    }


_DB_SESSION: AsyncSession | None = None
_CLIENT = None


# ---------------------------------------------------------------------------
# T01 / C01：跨进程旧值与回滚
# ---------------------------------------------------------------------------


async def test_t01_cross_process_stale_value_is_reproduced(
    dbSession: AsyncSession,
) -> None:
    """T01：B 进程缓存旧允许值；A 撤权提交后同一时刻仍返回旧值，同步后拒绝。"""
    global _DB_SESSION
    _DB_SESSION = dbSession
    ds = await _mkDatasource(dbSession)
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("p007-role"))
    assert role is not None
    await _grant(
        dbSession,
        ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        tables=[_TABLE],
    )

    A = await Worker.start("write")
    # 关键：监听关闭 + 超长轮询 ⇒ 版本不会在观察窗口内更新，可稳定复现旧值。
    B = await Worker.start("listen", "--no-listener", "--poll-interval", "60")
    try:
        warm = await B.send(
            {"cmd": "warm", "userId": user.id, "datasourceId": ds.id}
        )
        assert _TABLE in warm["tables"]
        revoked = await A.send(
            {
                "cmd": "revoke",
                "subjectType": GrantSubjectType.ROLE.value,
                "subjectId": role.id,
                "datasourceId": ds.id,
            }
        )
        stale = await B.send(
            {"cmd": "peek", "userId": user.id, "datasourceId": ds.id}
        )
        # 跨进程旧值：A 已提交撤权，B 仍返回允许（不同 PID，无共享内存）。
        assert revoked["pid"] != stale["pid"]
        assert _TABLE in stale["tables"], stale
        assert stale["mono"] >= revoked["mono"]

        # 权威核对一次（等价于周期核对/重连同步）⇒ 立即拒绝。
        await B.send({"cmd": "pollOnce"})
        denied = await B.send(
            {"cmd": "peek", "userId": user.id, "datasourceId": ds.id}
        )
        assert _TABLE not in denied["tables"], denied
        assert denied["version"] >= revoked["version"]
    finally:
        await B.close()
        await A.close()


async def test_c01_rollback_does_not_advance_version(
    dbSession: AsyncSession,
) -> None:
    """C01：A 事务回滚 ⇒ 版本不变，B 仍按原有效权限服务。"""
    ds = await _mkDatasource(dbSession)
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("p007-role"))
    assert role is not None
    await _grant(
        dbSession,
        ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        tables=[_TABLE],
    )
    before = await readVersion(dbSession)

    A = await Worker.start("write")
    B = await Worker.start("listen")
    try:
        await B.send({"cmd": "warm", "userId": user.id, "datasourceId": ds.id})
        rolled = await A.send(
            {
                "cmd": "rollback",
                "subjectType": GrantSubjectType.ROLE.value,
                "subjectId": role.id,
                "datasourceId": ds.id,
            }
        )
        assert rolled["rolledBack"] is True
        assert rolled["version"] == before, rolled
        after = await readVersion(dbSession)
        assert after == before
        # B 仍允许（撤权随回滚一起消失）。
        peek = await B.send(
            {"cmd": "peek", "userId": user.id, "datasourceId": ds.id}
        )
        assert _TABLE in peek["tables"], peek
    finally:
        await B.close()
        await A.close()


# ---------------------------------------------------------------------------
# T06 / C02 / C03：传播延迟（每组 30 样本）
# ---------------------------------------------------------------------------


async def test_c02_t06_normal_propagation_under_5s(
    dbSession: AsyncSession,
) -> None:
    """C02/T06 正常：LISTEN 在线，30 样本全部 ≤5000ms。"""
    global _DB_SESSION
    _DB_SESSION = dbSession
    result = await _runLatencyGroup(samples=30, listen=True, dropListener=False)
    print("\nT06-NORMAL", result)
    assert result["samplesMeasured"] == 30, result
    assert result["timeouts"] == 0, result
    assert result["maxMs"] is not None and result["maxMs"] <= _MAX_LATENCY_MS, result


async def test_c03_t06_lost_notification_under_5s(
    dbSession: AsyncSession,
) -> None:
    """C03/T06 丢通知：无 LISTEN，仅周期权威核对，30 样本全部 ≤5000ms。"""
    global _DB_SESSION
    _DB_SESSION = dbSession
    result = await _runLatencyGroup(samples=30, listen=False, dropListener=False)
    print("\nT06-LOST-NOTIFY", result)
    assert result["samplesMeasured"] == 30, result
    assert result["timeouts"] == 0, result
    assert result["maxMs"] is not None and result["maxMs"] <= _MAX_LATENCY_MS, result


async def test_t06_reconnect_under_5s(
    dbSession: AsyncSession,
) -> None:
    """T06 重连：撤权前断开 LISTEN，掉线即停用未验证缓存，30 样本 ≤5000ms。"""
    global _DB_SESSION
    _DB_SESSION = dbSession
    result = await _runLatencyGroup(samples=30, listen=True, dropListener=True)
    print("\nT06-RECONNECT", result)
    assert result["samplesMeasured"] == 30, result
    assert result["timeouts"] == 0, result
    assert result["maxMs"] is not None and result["maxMs"] <= _MAX_LATENCY_MS, result


# ---------------------------------------------------------------------------
# C04 / T03：旧序号不回退
# ---------------------------------------------------------------------------


async def test_c04_stale_notification_never_regresses(
    dbSession: AsyncSession,
) -> None:
    """C04：旧序号通知被忽略，缓存仍按新版本（不回退、不覆盖新值）。"""
    ds = await _mkDatasource(dbSession)
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("p007-role"))
    assert role is not None
    await _grant(
        dbSession,
        ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        tables=[_TABLE],
    )
    # 让权威版本至少推进一次 ⇒ 「旧序号」有真实可发的历史值。
    await bumpPolicyVersion(dbSession, datasourceIds=(ds.id,), reason="c04:seed")
    await dbSession.commit()

    monitor = getPermissionCacheMonitor()
    monitor.applyVersion(100)
    assert monitor.currentVersion() == 100
    assert monitor.applyVersion(99) is False
    assert monitor.applyVersion(100) is False
    assert monitor.currentVersion() == 100

    # 跨进程：B 已知新版本后，A 发一个旧版本 NOTIFY ⇒ B 版本不回退。
    A = await Worker.start("write")
    B = await Worker.start("listen")
    try:
        warm = await B.send(
            {"cmd": "warm", "userId": user.id, "datasourceId": ds.id}
        )
        current = int(warm["version"])
        await A.send({"cmd": "oldNotify", "version": max(0, current - 1)})
        await asyncio.sleep(0.3)
        status = await B.send({"cmd": "status"})
        assert int(status["version"]) >= current, status
        # 旧通知不得让 B 丢掉当前授权。
        peek = await B.send(
            {"cmd": "peek", "userId": user.id, "datasourceId": ds.id}
        )
        assert _TABLE in peek["tables"], peek
    finally:
        await B.close()
        await A.close()


# ---------------------------------------------------------------------------
# T02：写入口推进版本
# ---------------------------------------------------------------------------


async def test_t02_write_entry_points_advance_version(
    client, dbSession: AsyncSession
) -> None:
    """T02：直接授权 / 角色成员 / 组织调动 / 用户停用 / 数据源开关均推进版本。"""
    global _CLIENT
    _CLIENT = client
    ds = await _mkDatasource(dbSession)
    user, role, org = await _mkUser(
        dbSession, roleCode=_unique("p007-role"), orgCode="p007-org"
    )
    assert role is not None and org is not None

    async def _version() -> int:
        return await readVersion(dbSession)

    # ① 表级授权 set-replace（commitGrantWrite）。空表清单 = 清空作用域，
    #    不需要 schema 缓存（真实业务表名校验在 API 层另有覆盖）。
    before = await _version()
    await replaceSubjectTableGrants(
        dbSession,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        datasourceId=ds.id,
        fullAccess=False,
        tables=[],
        actor="p007-test",
    )
    await commitGrantWrite(dbSession)
    afterGrant = await _version()
    assert afterGrant > before

    # ② 表级 ACL 开关（API，admin）
    resp = await _CLIENT.patch(
        f"/api/v1/datasources/{ds.id}/table-acl",
        headers=_ADMIN_HEADERS,
        json={"enabled": True},
    )
    assert resp.status_code == 204, resp.text
    afterSwitch = await _version()
    assert afterSwitch > afterGrant

    # ③ 角色成员 set-replace（API）
    resp = await _CLIENT.put(
        f"/api/v1/users/{user.id}/roles",
        headers=_ADMIN_HEADERS,
        json={"roleIds": []},
    )
    assert resp.status_code == 204, resp.text
    afterRoles = await _version()
    assert afterRoles > afterSwitch

    # ④ 组织调动 set-replace（API）
    resp = await _CLIENT.put(
        f"/api/v1/users/{user.id}/organizations",
        headers=_ADMIN_HEADERS,
        json={"organizationIds": []},
    )
    assert resp.status_code == 204, resp.text
    afterOrgs = await _version()
    assert afterOrgs > afterRoles

    # ⑤ 用户停用（API）
    resp = await _CLIENT.put(
        f"/api/v1/users/{user.id}",
        headers=_ADMIN_HEADERS,
        json={"enabled": False},
    )
    assert resp.status_code == 200, resp.text
    afterDisable = await _version()
    assert afterDisable > afterOrgs

    # ⑥ 直接授权删除（API delete）：先补一条授权行，再按 id 删除。
    await _grant(
        dbSession,
        ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        tables=[_TABLE],
    )
    grantRow = (
        await dbSession.execute(
            select(DataPermissionGrant).where(
                DataPermissionGrant.subject_type == GrantSubjectType.ROLE.value,
                DataPermissionGrant.subject_id == role.id,
                DataPermissionGrant.datasource_id == ds.id,
            )
        )
    ).scalars().first()
    assert grantRow is not None
    resp = await _CLIENT.delete(
        f"/api/v1/data-permissions/{grantRow.id}",
        headers=_ADMIN_HEADERS,
    )
    assert resp.status_code == 204, resp.text
    afterDelete = await _version()
    assert afterDelete > afterDisable


# ---------------------------------------------------------------------------
# C05：权威库不可用 ⇒ 敏感请求拒绝
# ---------------------------------------------------------------------------


async def test_c05_authority_unavailable_denies_sensitive(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C05：权威版本读取失败 ⇒ 敏感复核 503，绝不使用过期允许值。"""
    ds = await _mkDatasource(dbSession)
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("p007-role"))
    assert role is not None
    await _grant(
        dbSession,
        ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        tables=[_TABLE],
    )

    async def _boom(*_args, **_kwargs):
        raise RuntimeError("authority db down")

    monkeypatch.setattr(
        "app.services.sensitive_access_gate.readVersion", _boom
    )
    with pytest.raises(TableAclUnavailable):
        await assertSensitiveAccessCurrent(
            datasourceId=ds.id, userId=user.id, requiredTables=frozenset({_TABLE})
        )


# ---------------------------------------------------------------------------
# C06：已生成未领取的导出 / 撤销后下载失败
# ---------------------------------------------------------------------------


async def _seedOwnedSession(
    session: AsyncSession, *, owner: str, userId: int, datasourceId: int
) -> str:
    sessionId = _unique("p007-session")
    now = datetime.now(UTC)
    session.add(
        SessionMessage(
            session_id=sessionId,
            role="user",
            content="BPSUPPLIER 有多少行",
            user_id=owner,
            created_time=now,
            updated_time=now,
        )
    )
    session.add(
        SessionMessage(
            session_id=sessionId,
            role="assistant",
            content="共 1 行",
            sql_generated=f"SELECT COUNT(*) FROM {_TABLE}",
            user_id=owner,
            created_time=now,
            updated_time=now,
        )
    )
    session.add(
        SessionQueryState(
            session_id=sessionId,
            datasource_id=datasourceId,
            user_id=userId,
            turn_count=1,
        )
    )
    await session.commit()
    return sessionId


async def _seedSchemaCache(
    session: AsyncSession, *, datasourceId: int, tables: list[str]
) -> None:
    """最小 schema 缓存（API 授权时的表名存在性校验依赖它）。"""
    from app.domain.models import SchemaCache

    schemaData = [
        {"table_name": name, "owner": "", "columns": [],
         "primary_keys": [], "foreign_keys": []}
        for name in tables
    ]
    session.add(
        SchemaCache(
            datasource_id=datasourceId,
            schema_data=schemaData,
            schema_version="p007-v1",
        )
    )
    await session.commit()


async def test_c06_export_download_fails_after_revocation(
    client, dbSession: AsyncSession
) -> None:
    """C06：先成功导出；撤权后同一导出（已生成交付物）下载失败。"""
    ds = await _mkDatasource(dbSession)
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("p007-role"))
    assert role is not None
    await _grant(
        dbSession,
        ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        tables=[_TABLE],
    )
    sessionId = await _seedOwnedSession(
        dbSession, owner=user.username, userId=user.id, datasourceId=ds.id
    )
    headers = {"X-User-Id": user.username}

    first = await client.post(
        f"/api/v1/sessions/{sessionId}/export.pdf", headers=headers, json={}
    )
    assert first.status_code == 200, first.text

    resp = await client.put(
        f"/api/v1/data-permissions/roles/{role.id}",
        headers=_ADMIN_HEADERS,
        json={"datasourceId": ds.id, "tables": []},
    )
    assert resp.status_code == 204, resp.text

    second = await client.post(
        f"/api/v1/sessions/{sessionId}/export.pdf", headers=headers, json={}
    )
    assert second.status_code == 403, second.text
    assert second.json()["details"]["code"] == "TABLE_ACCESS_DENIED"

    # 两段式交付台账：撤权后领取失败。
    artifactVersion = await readVersion(dbSession)
    registry = getSensitiveArtifactRegistry()
    registry.register(
        artifactKey="export-1",
        userId=user.id,
        datasourceId=ds.id,
        policyVersion=artifactVersion,
        requiredTables=frozenset({_TABLE}),
    )
    with pytest.raises(TableAccessDenied):
        await registry.claim("export-1")


# ---------------------------------------------------------------------------
# T05 / T07：敏感交付与长任务同步屏障
# ---------------------------------------------------------------------------


async def test_t05_t07_long_task_barriers_stop_after_revocation(
    client, dbSession: AsyncSession
) -> None:
    """T05/T07：四个同步屏障在撤权后全部拒绝；第二工具调用数 0；重启不恢复。"""
    ds = await _mkDatasource(dbSession)
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("p007-role"))
    assert role is not None
    await _grant(
        dbSession,
        ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        tables=[_TABLE],
    )

    delivered = 0
    secondToolCalls = 0
    # 屏障 1：查询结束交付前（初次允许）
    await assertSensitiveAccessCurrent(
        datasourceId=ds.id, userId=user.id, requiredTables=frozenset({_TABLE})
    )
    delivered += 1

    # 撤权
    resp = await client.put(
        f"/api/v1/data-permissions/roles/{role.id}",
        headers=_ADMIN_HEADERS,
        json={"datasourceId": ds.id, "tables": []},
    )
    assert resp.status_code == 204, resp.text

    # 屏障 2：Agent 两步之间（第二步不得执行）
    try:
        await assertSensitiveAccessCurrent(
            datasourceId=ds.id, userId=user.id, requiredTables=frozenset({_TABLE})
        )
        secondToolCalls += 1
    except TableAccessDenied:
        pass

    # 屏障 3：导出生成后、领取前
    registry = getSensitiveArtifactRegistry()
    registry.register(
        artifactKey="long-task-export",
        userId=user.id,
        datasourceId=ds.id,
        policyVersion=await readVersion(dbSession),
        requiredTables=frozenset({_TABLE}),
    )
    with pytest.raises(TableAccessDenied):
        await registry.claim("long-task-export")

    # 屏障 4：历史引用打开前
    sessionId = await _seedOwnedSession(
        dbSession, owner=user.username, userId=user.id, datasourceId=ds.id
    )
    with pytest.raises(TableAccessDenied):
        await revalidateSessionDataAccess(
            dbSession, sessionId=sessionId, userId=user.id
        )

    # 工作进程重启：全新实例（空缓存）也不恢复旧授权。
    freshService = getDataPermissionService().__class__()
    access = await freshService.resolveEffective(
        dbSession,
        user_id=user.id,
        datasource_id=ds.id,
        authoritative=True,
    )
    assert not access.fullAccess and _TABLE not in access.tables

    assert delivered == 1  # 撤权前唯一已交付
    assert secondToolCalls == 0

    # 重新授权后，新请求按新版本正常工作（补最小 schema 缓存以便 API 校验表名）。
    await _seedSchemaCache(dbSession, datasourceId=ds.id, tables=[_TABLE])
    regrant = await client.put(
        f"/api/v1/data-permissions/roles/{role.id}",
        headers=_ADMIN_HEADERS,
        json={"datasourceId": ds.id, "tables": [_TABLE]},
    )
    assert regrant.status_code == 204, regrant.text
    await assertSensitiveAccessCurrent(
        datasourceId=ds.id, userId=user.id, requiredTables=frozenset({_TABLE})
    )


# ---------------------------------------------------------------------------
# T08：无缓存回退
# ---------------------------------------------------------------------------


async def test_t08_no_cache_fallback_reads_authoritative_each_time(
    dbSession: AsyncSession,
) -> None:
    """T08：监听关闭（不健康）⇒ 每次读权威版本，撤权立即生效；无 60s 窗口。"""
    assert DEFAULT_CACHE_TTL_SECONDS < 5.0
    ds = await _mkDatasource(dbSession)
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("p007-role"))
    assert role is not None
    await _grant(
        dbSession,
        ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        tables=[_TABLE],
    )

    # 不经监听器：resolveEffective 每次都读权威版本。
    resetPermissionCacheMonitor()
    service = getDataPermissionService()
    service.clearCache()
    allowed = await service.resolveEffective(
        dbSession, user_id=user.id, datasource_id=ds.id
    )
    assert _TABLE in allowed.tables

    await replaceSubjectTableGrants(
        dbSession,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        datasourceId=ds.id,
        fullAccess=False,
        tables=[],
        actor="p007-test",
    )
    await commitGrantWrite(dbSession)
    denied = await service.resolveEffective(
        dbSession, user_id=user.id, datasource_id=ds.id
    )
    assert _TABLE not in denied.tables


# ---------------------------------------------------------------------------
# X01：授权读取中途撤权后旧响应晚到 ⇒ 不能写回可用旧许可
# ---------------------------------------------------------------------------


async def test_x01_stale_read_result_never_becomes_usable_after_revocation(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """X01：读取进行中撤权，旧响应晚到；写入的旧许可不得再被命中。"""
    ds = await _mkDatasource(dbSession)
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("p007-x01-role"))
    assert role is not None
    await _grant(
        dbSession,
        ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        tables=[_TABLE],
    )

    resetPermissionCacheMonitor()
    service = getDataPermissionService()
    service.clearCache()
    realLoad = service._loadEffective
    staleAccess = await realLoad(
        dbSession, user_id=user.id, datasource_id=ds.id
    )
    assert _TABLE in staleAccess.tables

    started = asyncio.Event()
    release = asyncio.Event()

    async def slowLoad(session, *, user_id, datasource_id):
        started.set()
        await release.wait()
        return staleAccess

    monkeypatch.setattr(service, "_loadEffective", slowLoad)
    staleTask = asyncio.create_task(
        service.resolveEffective(dbSession, user_id=user.id, datasource_id=ds.id)
    )
    await started.wait()

    # 读取进行中：撤权提交（版本推进 + 清缓存）。
    await replaceSubjectTableGrants(
        dbSession,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        datasourceId=ds.id,
        fullAccess=False,
        tables=[],
        actor="p007-x01",
    )
    await commitGrantWrite(dbSession)
    release.set()
    staleResult = await staleTask
    assert _TABLE in staleResult.tables, "模拟旧响应携带撤权前许可"

    # 晚到的旧响应即使写入了缓存，也不能在版本变化后作为有效许可返回。
    monkeypatch.setattr(service, "_loadEffective", realLoad)
    fresh = await service.resolveEffective(
        dbSession, user_id=user.id, datasource_id=ds.id
    )
    assert not fresh.fullAccess and _TABLE not in fresh.tables


# ---------------------------------------------------------------------------
# X02：同日采购筛选不变但身份改变 ⇒ 无跨用户缓存复用
# ---------------------------------------------------------------------------


async def test_x02_same_filter_different_identity_never_reuses_cache(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """X02：同筛选同权限版本但身份不同 ⇒ 业务结果缓存必须 miss（不跨用户复用）。"""
    import app.services.pending_delivery_query as pending

    def _binding(className, sourceTable, columns):
        return ResolvedBinding(
            className=className,
            datasourceId=1,
            schemaName="THBI",
            sourceTable=sourceTable,
            columns=columns,
        )

    bindings = {
        pending.ORDER_CLASS_NAME: _binding(
            pending.ORDER_CLASS_NAME,
            "DWD_PURCHASE_ORDER_DTL",
            {
                "PO_NO": "PO_NO", "PO_LINE_NO": "PO_LINE_NO", "PO_QTY": "PO_QTY",
                "ORDER_DATE": "ORDER_DATE", "SUPPLIER_CODE": "SUPPLIER_CODE",
                "PUR_SITE_CODE": "PUR_SITE_CODE", "EXP_RCV_DATE": "EXP_RCV_DATE",
                "ITEM_CODE": "ITEM_CODE", "ORG_CODE": "ORG_CODE",
                "ORDER_STATUS": "ORDER_STATUS",
                # V1.4 缺口修复线 2（UNIT_GROUPING）：单位属性（缺则汇总口径
                # 不可判定 ⇒ fail-closed）。收货侧不绑单位是合法的（收货量按
                # 标准单位计，与订单行同单位）。
                "UNIT": "UNIT",
            },
        ),
        pending.RECEIPT_CLASS_NAME: _binding(
            pending.RECEIPT_CLASS_NAME,
            "DWD_GOODS_RECEIPT_DTL",
            {"PO_NO": "PO_NO", "PO_LINE_NO": "PO_LINE_NO", "RCV_QTY_STU": "RCV_QTY_STU",
             "ORG_CODE": "ORG_CODE"},
        ),
    }
    calls = {"count": 0}

    class _CountingAdapter:
        async def execute_read_only(self, sql: str):
            calls["count"] += 1
            if "EXCLUDED_ROWS" in sql:
                return [{"OPEN_LINES": 0, "OPEN_QTY": 0, "OVERDUE_LINES": 0, "EXCLUDED_ROWS": 0}]
            return []

    async def _fakeResolve(session, *, className, requiredProperties, datasourceId=1):
        return bindings[className]

    async def _fakeLoadDs(session, datasourceId):
        return SimpleNamespace(id=datasourceId, name="THBI", is_active=True)

    async def _fakeNames(session, *, entityType, codes):
        return {}

    monkeypatch.setattr(pending, "resolveBinding", _fakeResolve)
    monkeypatch.setattr(pending, "_loadActiveDatasource", _fakeLoadDs)
    monkeypatch.setattr(pending, "_adapterFor", lambda dsId, ds: _CountingAdapter())
    monkeypatch.setattr(pending, "loadMdmNames", _fakeNames)
    pending._PENDING_RESULT_CACHE.clear()

    userA, _, _ = await _mkUser(dbSession)
    userB, _, _ = await _mkUser(dbSession)
    scopeA = RequestScope(scope_kind="user", user_id=userA.id, username=userA.username, application="tool")
    scopeB = RequestScope(scope_kind="user", user_id=userB.id, username=userB.username, application="tool")

    token = setScope(scopeA)
    try:
        await pending.pendingDeliveryHandler(
            dbSession, {"monthsBack": 12}, SimpleNamespace(actor=userA.username)
        )
    finally:
        resetScope(token)
    afterA = calls["count"]

    token = setScope(scopeB)
    try:
        await pending.pendingDeliveryHandler(
            dbSession, {"monthsBack": 12}, SimpleNamespace(actor=userB.username)
        )
    finally:
        resetScope(token)
    assert calls["count"] > afterA, "身份变化后不得复用上一用户的结果缓存"

    # 同一身份同日同筛选再次调用 ⇒ 复用缓存（保留既有性能语义）
    afterB = calls["count"]
    token = setScope(scopeB)
    try:
        await pending.pendingDeliveryHandler(
            dbSession, {"monthsBack": 12}, SimpleNamespace(actor=userB.username)
        )
    finally:
        resetScope(token)
    assert calls["count"] == afterB + 1, (
        "同身份同日应命中主查询缓存（仅重跑一次数据新鲜度探针）"
    )
    pending._PENDING_RESULT_CACHE.clear()
