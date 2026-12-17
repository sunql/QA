"""P0-07 跨进程测试 worker（T01/T06 用；**不是** pytest 用例）。

两个独立进程、共享专用 PG、不共享内存：

- ``listen`` 进程（B）：启动权限版本监听器，预热进程内授权缓存，然后每 100ms
  调 ``resolveEffective`` 检查撤权是否已传播；
- ``write`` 进程（A）：在**自己的事务**里授权 / 撤权 / 回滚 / 发旧通知，并上报
  **提交成功的单调时钟时间**。

协议：stdin/stdout 各一行 JSON。stdout 只写响应（日志走 stderr）。
计时：``time.clock_gettime(time.CLOCK_MONOTONIC)``（macOS/Linux 同机同源）。

用法（父进程）::

    python -m app.tests.integration.p007_worker listen [--no-listener]
    python -m app.tests.integration.p007_worker write

⚠️ 必须由测试父进程注入 ``TEST_DATABASE_URL`` / ``DATABASE_URL``；本模块只读
环境变量，不自行改配置。测试库白名单由 ``_pg_support`` 在父进程校验。
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import time

# 仅在独立进程里保证 app 能 import（父进程已注入 DATABASE_URL）。
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("SECRET_KEY", "p007-worker-secret-key-not-for-production")
os.environ.setdefault("RATE_LIMIT_ENABLED", "false")

logging.basicConfig(
    level=logging.WARNING,
    stream=sys.stderr,
    format="%(levelname)s %(name)s %(message)s",
)
# ``getEngine`` 在非生产环境开 echo（SQLAlchemy 自带 stdout 处理器）⇒ 会污染
# 本模块的 JSON 协议流。协议必须干净：只压 SQLAlchemy 的 INFO。
for _noisy in ("sqlalchemy.engine", "sqlalchemy.engine.Engine", "sqlalchemy.pool"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)


def mono() -> float:
    """同机跨进程可比的单调时钟。"""
    return time.clock_gettime(time.CLOCK_MONOTONIC)


def _argValue(flag: str) -> str | None:
    if flag not in sys.argv:
        return None
    index = sys.argv.index(flag)
    if index + 1 >= len(sys.argv):
        return None
    return sys.argv[index + 1]


def _emit(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _rid(command: dict) -> str | None:
    """命令携带的**请求编号**（D05.01：把 A/B 的动作绑到同一个请求号上）。

    缺省 ``None`` ⇒ 响应里 ``requestId`` 为 ``null``（向后兼容旧父进程）。
    """
    value = command.get("requestId")
    return None if value is None else str(value)


async def _readCommand() -> dict | None:
    line = await asyncio.get_running_loop().run_in_executor(None, sys.stdin.readline)
    if not line:
        return None
    try:
        return json.loads(line)
    except json.JSONDecodeError:
        return None


async def _listenLoop(*, listen: bool) -> None:
    from app.infrastructure.database import getSessionFactory
    from app.services.data_permission_service import getDataPermissionService
    from app.services.permission_cache_monitor import (
        getPermissionCacheMonitor,
        resetPermissionCacheMonitor,
    )

    resetPermissionCacheMonitor()
    monitor = getPermissionCacheMonitor()
    pollInterval = _argValue("--poll-interval")
    if pollInterval is not None:
        monitor.setPollInterval(float(pollInterval))
    await monitor.start(listen=listen)
    service = getDataPermissionService()

    _emit(
        {
            "event": "ready",
            "role": "listen",
            "pid": os.getpid(),
            "listening": monitor.isListening(),
            "version": monitor.currentVersion(),
        }
    )

    while True:
        command = await _readCommand()
        if command is None:
            break
        cmd = command.get("cmd")
        rid = _rid(command)

        if cmd == "status":
            _emit(
                {
                    "ok": True,
                    "pid": os.getpid(),
                    "requestId": rid,
                    "version": monitor.currentVersion(),
                    "healthy": monitor.isHealthy(),
                    "listening": monitor.isListening(),
                }
            )
            continue

        if cmd in ("warm", "peek"):
            if cmd == "warm":
                service.clearCache()
            async with getSessionFactory()() as session:
                access = await service.resolveEffective(
                    session,
                    user_id=int(command["userId"]),
                    datasource_id=int(command["datasourceId"]),
                )
            _emit(
                {
                    "ok": True,
                    "pid": os.getpid(),
                    "requestId": rid,
                    "mono": mono(),
                    "version": monitor.currentVersion(),
                    "healthy": monitor.isHealthy(),
                    "listening": monitor.isListening(),
                    "fullAccess": access.fullAccess,
                    "tables": sorted(access.tables),
                }
            )
            continue

        if cmd == "awaitChange":
            # 每 100ms 核验；连续 stable 次一致（撤权表不在授权集）⇒ 稳定拒绝。
            userId = int(command["userId"])
            datasourceId = int(command["datasourceId"])
            removedTable = str(command.get("removedTable", "")).upper()
            stable = max(1, int(command.get("stable", 3)))
            timeout = float(command.get("timeoutSeconds", 8.0))
            deadline = mono() + timeout
            consecutive = 0
            firstSeen: float | None = None
            while mono() < deadline:
                await asyncio.sleep(0.1)
                async with getSessionFactory()() as session:
                    access = await service.resolveEffective(
                        session, user_id=userId, datasource_id=datasourceId
                    )
                isDenied = (not access.fullAccess) and (
                    removedTable not in access.tables
                )
                if isDenied:
                    consecutive += 1
                    if firstSeen is None:
                        firstSeen = mono()
                    if consecutive >= stable:
                        _emit(
                            {
                                "ok": True,
                                "pid": os.getpid(),
                                "requestId": rid,
                                "firstSeenMono": firstSeen,
                                "stableMono": mono(),
                                "samples": consecutive,
                                "version": monitor.currentVersion(),
                                "healthy": monitor.isHealthy(),
                                "listening": monitor.isListening(),
                            }
                        )
                        break
                else:
                    consecutive = 0
                    firstSeen = None
            else:
                _emit(
                    {
                        "ok": False,
                        "pid": os.getpid(),
                        "requestId": rid,
                        "error": "timeout",
                        "version": monitor.currentVersion(),
                        "healthy": monitor.isHealthy(),
                        "listening": monitor.isListening(),
                    }
                )
            continue

        if cmd == "dropListener":
            await monitor.dropListener()
            _emit({"ok": True, "pid": os.getpid(), "requestId": rid})
            continue

        if cmd == "pollOnce":
            version = await monitor.pollOnce()
            _emit(
                {"ok": True, "pid": os.getpid(), "requestId": rid, "version": version}
            )
            continue

        if cmd == "stop":
            break

    await monitor.stop()
    _emit({"event": "stopped", "pid": os.getpid()})


async def _writeLoop() -> None:
    from sqlalchemy import delete

    from app.domain.models import DataPermissionGrant
    from app.infrastructure.database import getSessionFactory
    from app.services.policy_version_service import bumpPolicyVersion, readVersion

    _emit({"event": "ready", "role": "write", "pid": os.getpid()})

    while True:
        command = await _readCommand()
        if command is None:
            break
        cmd = command.get("cmd")
        rid = _rid(command)
        factory = getSessionFactory()

        if cmd in ("revoke", "grant", "rollback"):
            subjectType = str(command["subjectType"]).upper()
            subjectId = int(command["subjectId"])
            datasourceId = int(command["datasourceId"])
            tables = command.get("tables") or []
            async with factory() as session:
                await session.execute(
                    delete(DataPermissionGrant).where(
                        DataPermissionGrant.subject_type == subjectType,
                        DataPermissionGrant.subject_id == subjectId,
                        DataPermissionGrant.datasource_id == datasourceId,
                    )
                )
                if cmd == "grant":
                    for tableName in tables:
                        session.add(
                            DataPermissionGrant(
                                subject_type=subjectType,
                                subject_id=subjectId,
                                datasource_id=datasourceId,
                                table_name=(None if tableName is None else str(tableName)),
                            )
                        )
                version = await bumpPolicyVersion(
                    session,
                    datasourceIds=(datasourceId,),
                    reason=f"p007_worker:{cmd}",
                )
                if cmd == "rollback":
                    await session.rollback()
                    async with factory() as check:
                        after = await readVersion(check, datasourceId=datasourceId)
                    _emit(
                        {
                            "ok": True,
                            "pid": os.getpid(),
                            "requestId": rid,
                            "rolledBack": True,
                            "bumpVersion": version,
                            "version": after,
                            "mono": mono(),
                        }
                    )
                    continue
                await session.commit()
                commitMono = mono()
                async with factory() as check:
                    after = await readVersion(check, datasourceId=datasourceId)
            _emit(
                {
                    "ok": True,
                    "pid": os.getpid(),
                    "requestId": rid,
                    "version": after,
                    "bumpVersion": version,
                    "mono": commitMono,
                }
            )
            continue

        if cmd == "oldNotify":
            from app.services.policy_version_service import notifyPolicyVersion

            async with factory() as session:
                await notifyPolicyVersion(
                    session,
                    version=int(command["version"]),
                    reason="p007_worker:old_notify",
                )
                await session.commit()
            _emit(
                {"ok": True, "pid": os.getpid(), "requestId": rid, "mono": mono()}
            )
            continue

        if cmd == "readVersion":
            async with factory() as session:
                version = await readVersion(session)
            _emit(
                {"ok": True, "pid": os.getpid(), "requestId": rid, "version": version}
            )
            continue

        if cmd == "stop":
            break

    _emit({"event": "stopped", "pid": os.getpid()})


async def _main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "listen"
    if mode == "write":
        await _writeLoop()
        return
    listen = "--no-listener" not in sys.argv
    await _listenLoop(listen=listen)


if __name__ == "__main__":
    asyncio.run(_main())
