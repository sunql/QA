"""D05 · P0-07 跨进程撤权与缓存恢复 —— V1.3 专项补齐。

任务书：``docs/1211/1214/QA_Harness_Special_Batch3_V1.3/D_本体与模型权限/
D05_P0-07_跨进程撤权与缓存恢复_Harness_V1.3.md``。

本文件只**扩展缓存与屏障测试**，不改生产判定逻辑（唯一例外：D05.03 要求
「检查后续交付及日志」，而 legacy 口径的敏感复核拒绝此前**没有留痕** ——
已按 TDD 补一条结构化拒绝日志，见 §D05.03b）。

覆盖：

- **D05.01**　同一测试库、不同 PID：B 预热 ⇒ A 撤权**提交** / **回滚**，
  动作绑定**请求编号**与**单调时钟**（可逐条对账）。
- **D05.02**　断开监听 + 注入乱序（旧序号）通知 + 旧值慢读回填；
  模拟无缓存恢复与权威源不可用 ⇒ 撤权后旧值**不得**重新成为有效决定。
- **D05.03**　用屏障把流程停在「查询 / 流式分段 / 证据下载 / 导出交付前」，
  窗口内提交撤权再恢复 ⇒ 后续交付必须被拒（且不留旧字节）。
- **D05.04**　提交到首次拒绝的时延、样本数、最大值与异常（阈值复用 ≤5000ms）。

复用：``test_p0_07_acceptance`` 的双进程 worker（``p007_worker.py``）、
权限版本机制、``p007_barrier_fixture.py``、缓存身份隔离。
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import GrantSubjectType
from app.domain.exceptions import TableAccessDenied, TableAclUnavailable
from app.infrastructure.llm.base_client import ToolCall
from app.services.agent_runtime_service import _dispatchSingleTool
from app.services.data_permission_service import getDataPermissionService
from app.services.permission_cache_monitor import (
    getPermissionCacheMonitor,
    resetPermissionCacheMonitor,
)
from app.services.policy_version_service import NOTIFY_CHANNEL, readVersion
from app.services.sensitive_access_gate import (
    assertSensitiveAccessCurrent,
    getSensitiveArtifactRegistry,
)
from app.tests.integration import test_p0_07_acceptance as acceptance
from app.tests.integration.p007_d05_support import (
    _MAX_LATENCY_MS,
    _TABLE,
    _awaitTableState,
    _Gate,
    _resetPermissionState,  # noqa: F401  (autouse 夹具)
    _revokeRole,
)
from app.tests.integration.test_p0_07_acceptance import (
    Worker,
    _grant,
    _mkDatasource,
    _mkUser,
    _unique,
)
from app.tests.integration.test_table_acl_end_to_end import (
    _businessTable,
    _mkSelfDatasource,
    _runNl2Sql,
    _userScope,
)

pytestmark = pytest.mark.asyncio


# ---------------------------------------------------------------------------
# D05.01　跨进程：撤权提交 / 回滚，绑定请求编号与单调时钟
# ---------------------------------------------------------------------------


async def test_d05_01_cross_process_revoke_commit_and_rollback_bound_by_request_id(
    dbSession: AsyncSession,
) -> None:
    """D05.01：不同 PID 共享同一测试库；A 的提交与回滚都带请求编号与单调时钟。"""
    ds = await _mkDatasource(dbSession)
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("d05-01-role"))
    assert role is not None
    await _grant(
        dbSession,
        ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        tables=[_TABLE],
    )
    versionBefore = await readVersion(dbSession)

    A = await Worker.start("write")
    B = await Worker.start("listen")
    try:
        # ① B 预热（进程内缓存允许值）
        warm = await B.send(
            {
                "cmd": "warm",
                "requestId": "d05-01-warm",
                "userId": user.id,
                "datasourceId": ds.id,
            }
        )
        assert warm["requestId"] == "d05-01-warm"
        assert warm["pid"] != A.pid, "A/B 必须是不同 PID（无共享内存）"
        assert _TABLE in warm["tables"], warm

        # ② A 撤权**提交** ⇒ 版本推进 + 事务性通知
        revoked = await A.send(
            {
                "cmd": "revoke",
                "requestId": "d05-01-revoke",
                "subjectType": GrantSubjectType.ROLE.value,
                "subjectId": role.id,
                "datasourceId": ds.id,
            }
        )
        assert revoked["requestId"] == "d05-01-revoke"
        assert revoked["version"] > versionBefore, revoked
        assert revoked["pid"] != warm["pid"]

        # ③ B 首次稳定拒绝（请求编号回显 + 单调时钟绑定）
        change = await B.send(
            {
                "cmd": "awaitChange",
                "requestId": "d05-01-await",
                "userId": user.id,
                "datasourceId": ds.id,
                "removedTable": _TABLE,
                "stable": 3,
                "timeoutSeconds": 8,
            }
        )
        assert change["requestId"] == "d05-01-await"
        assert change["ok"] is True, change
        latencyMs = (change["stableMono"] - revoked["mono"]) * 1000.0
        assert latencyMs >= 0, change
        assert latencyMs <= _MAX_LATENCY_MS, change

        # ④ A 恢复授权 ⇒ B 重新按新版本放行
        granted = await A.send(
            {
                "cmd": "grant",
                "requestId": "d05-01-grant",
                "subjectType": GrantSubjectType.ROLE.value,
                "subjectId": role.id,
                "datasourceId": ds.id,
                "tables": [_TABLE],
            }
        )
        assert granted["requestId"] == "d05-01-grant"
        allowed = await _awaitTableState(
            B, userId=user.id, datasourceId=ds.id, wantAllowed=True
        )
        assert _TABLE in allowed["tables"], allowed

        # ⑤ A **回滚**撤权 ⇒ 版本不变、B 仍按原有效权限服务
        rolled = await A.send(
            {
                "cmd": "rollback",
                "requestId": "d05-01-rollback",
                "subjectType": GrantSubjectType.ROLE.value,
                "subjectId": role.id,
                "datasourceId": ds.id,
            }
        )
        assert rolled["requestId"] == "d05-01-rollback"
        assert rolled["rolledBack"] is True, rolled
        assert rolled["version"] == granted["version"], "回滚不得推进版本"
        assert await readVersion(dbSession) == granted["version"]
        peek = await B.send(
            {
                "cmd": "peek",
                "requestId": "d05-01-peek",
                "userId": user.id,
                "datasourceId": ds.id,
            }
        )
        assert peek["requestId"] == "d05-01-peek"
        assert _TABLE in peek["tables"], "回滚后 B 仍按原有效权限服务"
    finally:
        await B.close()
        await A.close()


# ---------------------------------------------------------------------------
# D05.02　断开监听 + 乱序通知 + 旧值慢读回填 + 无缓存恢复 + 权威不可用
# ---------------------------------------------------------------------------


async def test_d05_02_disconnected_listener_stale_notify_and_slow_read_backfill(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D05.02：撤权后旧值不得重新成为有效决定（断监听 / 乱序通知 / 慢读回填）。"""
    ds = await _mkDatasource(dbSession)
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("d05-02-role"))
    assert role is not None
    await _grant(
        dbSession,
        ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        tables=[_TABLE],
    )

    monitor = getPermissionCacheMonitor()
    await monitor.start(listen=True)
    service = getDataPermissionService()
    service.clearCache()

    # ① 预热：拿到撤权前的允许值
    oldAccess = await service.resolveEffective(
        dbSession, user_id=user.id, datasource_id=ds.id
    )
    assert _TABLE in oldAccess.tables, oldAccess

    # ② **断开监听** ⇒ 立即不健康（缓存不可信）
    await monitor.dropListener()
    assert monitor.isHealthy() is False
    assert monitor.isListening() is False

    # ③ 启动「慢读」（版本此刻仍是撤权前的值）
    started = asyncio.Event()
    release = asyncio.Event()
    realLoad = service._loadEffective

    async def slowLoad(session, *, user_id, datasource_id):
        started.set()
        await release.wait()
        return oldAccess

    monkeypatch.setattr(service, "_loadEffective", slowLoad)
    slowTask = asyncio.create_task(
        service.resolveEffective(dbSession, user_id=user.id, datasource_id=ds.id)
    )
    await started.wait()

    # ④ 窗口内提交撤权（独立连接）
    await _revokeRole(subjectId=role.id, datasourceId=ds.id, actor="d05-02")
    revokedVersion = await readVersion(dbSession, datasourceId=ds.id)

    # ⑤ 旧值**晚到回填**
    release.set()
    staleResult = await slowTask
    assert _TABLE in staleResult.tables, "旧许可确实晚到了（模拟旧响应）"
    entry = service._cache.get((user.id, ds.id))
    assert entry is not None, "旧值确实写回了缓存"
    assert entry.policyVersion is not None and entry.policyVersion < revokedVersion, (
        "回填条目必须挂在**旧版本**下（版本先于数据读取 ⇒ 不会挂到新版本）"
    )

    # ⑥ 但它不得再成为有效决定
    monkeypatch.setattr(service, "_loadEffective", realLoad)
    denied = await service.resolveEffective(
        dbSession, user_id=user.id, datasource_id=ds.id
    )
    assert not denied.fullAccess and _TABLE not in denied.tables, denied

    # ⑦ 重连（先订阅、再同步权威）⇒ 版本推进到权威值
    await monitor.pollOnce()
    assert monitor.currentVersion() is not None
    assert monitor.currentVersion() >= revokedVersion, monitor.currentVersion()
    knownVersion = monitor.currentVersion()

    # ⑧ 注入**乱序（旧序号）通知** ⇒ 不得回退、不得覆盖新值
    await dbSession.execute(
        text(f"SELECT pg_notify('{NOTIFY_CHANNEL}', :payload)"),
        {
            "payload": json.dumps(
                {
                    "version": max(0, int(knownVersion) - 1),
                    "datasources": [ds.id],
                    "reason": "d05-02:stale_notify",
                }
            ),
        },
    )
    await dbSession.commit()
    await asyncio.sleep(0.5)
    assert monitor.currentVersion() == knownVersion, "旧序号不得让版本回退"

    # ⑨ 撤权后仍拒绝（监听恢复不复活旧权限）
    stillDenied = await service.resolveEffective(
        dbSession, user_id=user.id, datasource_id=ds.id
    )
    assert _TABLE not in stillDenied.tables, stillDenied

    # ⑩ **无缓存恢复**：监听器不存在 ⇒ 每次读权威版本，撤权立即生效
    resetPermissionCacheMonitor()
    service.clearCache()
    noCache = await service.resolveEffective(
        dbSession, user_id=user.id, datasource_id=ds.id
    )
    assert not noCache.fullAccess and _TABLE not in noCache.tables, noCache

    # ⑪ **权威源不可用** ⇒ 敏感复核受控拒绝（503），不使用过期允许值
    async def _boom(*_args, **_kwargs):
        raise RuntimeError("authority db down")

    monkeypatch.setattr("app.services.sensitive_access_gate.readVersion", _boom)
    with pytest.raises(TableAclUnavailable):
        await assertSensitiveAccessCurrent(
            datasourceId=ds.id, userId=user.id, requiredTables=frozenset({_TABLE})
        )


# ---------------------------------------------------------------------------
# D05.03　交付屏障：窗口内撤权 ⇒ 后续交付必须被拒
# ---------------------------------------------------------------------------


async def test_d05_03a_query_barrier_revocation_blocks_execution(
    dbSession: AsyncSession, caplog: pytest.LogCaptureFixture
) -> None:
    """D05.03a：屏障停在「查询执行前的权威读」⇒ 窗口内撤权 ⇒ 执行被拒。"""
    async with _businessTable(dbSession):
        ds = await _mkSelfDatasource(dbSession, tableAclEnabled=True)
        user, role, _ = await _mkUser(dbSession, roleCode=_unique("d05-03a-role"))
        assert role is not None
        await _grant(
            dbSession,
            ds,
            subjectType=GrantSubjectType.ROLE.value,
            subjectId=role.id,
            tables=[_TABLE],
        )
        await dbSession.commit()

        # 阳性对照：撤权前同一查询**必须成功**（否则下面的拒绝可能是「本来就没授权」）
        with _userScope(user, (role.code,)):
            allowedRows = await _runNl2Sql(ds, f"SELECT * FROM {_TABLE}")
        assert allowedRows, "阳性对照：撤权前应能查到数据"

        service = getDataPermissionService()
        gate = _Gate()
        realLoad = service._loadEffective
        service._loadEffective = gate.wrap(realLoad)
        gate.arm()
        try:
            with (
                caplog.at_level(logging.WARNING, logger="app.services.data_access_guard"),
                _userScope(user, (role.code,)),
            ):
                task = asyncio.create_task(
                    _runNl2Sql(ds, f"SELECT * FROM {_TABLE}")
                )
                await gate.wait_reached()
                # 窗口内撤权（独立连接提交）
                await _revokeRole(subjectId=role.id, datasourceId=ds.id)
                gate.release()
                with pytest.raises(TableAccessDenied) as exc:
                    await task
            assert exc.value.details["tables"] == [_TABLE]
            assert "TABLE_ACCESS_DENIED" in caplog.text, caplog.text
        finally:
            service._loadEffective = realLoad
            from app.infrastructure import business_db_pool

            await business_db_pool.dispose_adapter(ds.id)


async def test_d05_03b_stream_segment_barrier_revocation_blocks_next_segment(
    dbSession: AsyncSession,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D05.03b：屏障停在「流式分段前的权威复核」⇒ 窗口内撤权 ⇒ 后续分段被拒。

    流式入口（``chat_stream_query``）与 Agent/多步每一步的工具执行，用的都是
    ``assertSensitiveAccessCurrent`` ⇒ 这里直接打在该函数的权威版本读取上。
    """
    ds = await _mkDatasource(dbSession)
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("d05-03b-role"))
    assert role is not None
    await _grant(
        dbSession,
        ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        tables=[_TABLE],
    )

    import app.services.sensitive_access_gate as gateModule

    gate = _Gate()
    realRead = gateModule.readAuthoritativePolicyVersion
    monkeypatch.setattr(
        gateModule, "readAuthoritativePolicyVersion", gate.wrap(realRead)
    )
    try:
        # ① 第一段（撤权前）放行（此时屏障未布防 ⇒ 不拦）
        await assertSensitiveAccessCurrent(
            datasourceId=ds.id, userId=user.id, requiredTables=frozenset({_TABLE})
        )

        # ② 第二段：布防 ⇒ 屏障停住 ⇒ 窗口内撤权 ⇒ 放行后必须被拒
        gate.arm()
        with caplog.at_level(logging.WARNING, logger="app.services.sensitive_access_gate"):
            task = asyncio.create_task(
                assertSensitiveAccessCurrent(
                    datasourceId=ds.id,
                    userId=user.id,
                    requiredTables=frozenset({_TABLE}),
                )
            )
            await gate.wait_reached()
            await _revokeRole(subjectId=role.id, datasourceId=ds.id, actor="d05-03b")
            gate.release()
            with pytest.raises(TableAccessDenied):
                await task
        assert "SENSITIVE_ACCESS_DENIED" in caplog.text, caplog.text
    finally:
        gate.release()


async def test_d05_03c_evidence_download_barrier_revocation_blocks_claim(
    dbSession: AsyncSession,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D05.03c：屏障停在「证据下载前的权威复核」⇒ 窗口内撤权 ⇒ 领取失败。"""
    ds = await _mkDatasource(dbSession)
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("d05-03c-role"))
    assert role is not None
    await _grant(
        dbSession,
        ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        tables=[_TABLE],
    )

    registry = getSensitiveArtifactRegistry()
    registry.register(
        artifactKey="d05-03c-evidence",
        userId=user.id,
        datasourceId=ds.id,
        policyVersion=await readVersion(dbSession, datasourceId=ds.id),
        requiredTables=frozenset({_TABLE}),
    )

    import app.services.sensitive_access_gate as gateModule

    gate = _Gate()
    realRead = gateModule.readAuthoritativePolicyVersion
    monkeypatch.setattr(
        gateModule, "readAuthoritativePolicyVersion", gate.wrap(realRead)
    )
    gate.arm()
    try:
        with caplog.at_level(logging.WARNING, logger="app.services.sensitive_access_gate"):
            task = asyncio.create_task(registry.claim("d05-03c-evidence"))
            await gate.wait_reached()
            await _revokeRole(subjectId=role.id, datasourceId=ds.id, actor="d05-03c")
            gate.release()
            with pytest.raises(TableAccessDenied):
                await task
        # 领取失败 ⇒ 不得标记为已领取（不能被后续请求捡走）
        assert registry._artifacts["d05-03c-evidence"].consumed is False
        assert "SENSITIVE_ACCESS_DENIED" in caplog.text, caplog.text
    finally:
        gate.release()


async def test_d05_03d_export_in_window_revocation_blocks_byte_delivery(
    client, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D05.03d：屏障停在「PDF 已生成、交付前复核之前」⇒ 窗口内撤权 ⇒ 旧字节不得交付。"""
    ds = await _mkDatasource(dbSession)
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("d05-03d-role"))
    assert role is not None
    await _grant(
        dbSession,
        ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        tables=[_TABLE],
    )
    sessionId = await acceptance._seedOwnedSession(
        dbSession, owner=user.username, userId=user.id, datasourceId=ds.id
    )
    headers = {"X-User-Id": user.username}

    import app.api.v1.session as sessionApi
    import app.services.export_delivery_recheck as recheckModule

    gate = _Gate()
    built: list[bool] = []
    realBuild = sessionApi.ChatExportPdfBuilder.build

    def _trackedBuild(self, payload):
        # 记录「PDF 字节已生成」——证明屏障点在**生成之后**。
        result = realBuild(self, payload)
        built.append(True)
        return result

    realRecheck = recheckModule.recheckExportDelivery

    async def _gatedRecheck(*args, **kwargs):
        # 屏障：生成后、交付前复核前 ⇒ 窗口内撤权必须让交付失败。
        gate.reached.set()
        await gate.wait_released()
        return await realRecheck(*args, **kwargs)

    monkeypatch.setattr(sessionApi.ChatExportPdfBuilder, "build", _trackedBuild)
    monkeypatch.setattr(recheckModule, "recheckExportDelivery", _gatedRecheck)
    gate.arm()
    try:
        task = asyncio.create_task(
            client.post(
                f"/api/v1/sessions/{sessionId}/export.pdf", headers=headers, json={}
            )
        )
        await gate.wait_reached()
        assert built, "屏障必须落在 PDF 生成之后"
        # 窗口内撤权（独立连接提交）
        await _revokeRole(subjectId=role.id, datasourceId=ds.id, actor="d05-03d")
        gate.release()
        resp = await task
        assert resp.status_code == 403, resp.text
        assert resp.json()["details"]["code"] == "TABLE_ACCESS_DENIED", resp.text
        assert b"%PDF" not in resp.content, "旧 PDF 字节不得出现在响应体里"
        assert len(resp.content) < 4096, "响应体只应是错误 JSON"
    finally:
        gate.release()


async def test_d05_03e_agent_step_barrier_revocation_blocks_tool_call(
    dbSession: AsyncSession, caplog: pytest.LogCaptureFixture
) -> None:
    """D05.03e：屏障停在「Agent/多步每一步的工具执行」⇒ 窗口内撤权 ⇒ 步骤失败。"""
    async with _businessTable(dbSession):
        ds = await _mkSelfDatasource(dbSession, tableAclEnabled=True)
        user, role, _ = await _mkUser(dbSession, roleCode=_unique("d05-03e-role"))
        assert role is not None
        await _grant(
            dbSession,
            ds,
            subjectType=GrantSubjectType.ROLE.value,
            subjectId=role.id,
            tables=[_TABLE],
        )
        await dbSession.commit()

        from app.infrastructure import business_db_pool

        service = getDataPermissionService()
        gate = _Gate()
        realLoad = service._loadEffective
        service._loadEffective = gate.wrap(realLoad)
        traceSteps: list[dict[str, Any]] = []
        adapter = business_db_pool.get_adapter(ds.id, ds)
        # 阳性对照：撤权前同一步骤**必须成功**
        with _userScope(user, (role.code,)):
            okMessage = await _dispatchSingleTool(
                tc=ToolCall(
                    id="d05-03e-ok",
                    name="execute_sql",
                    args={"sql": f"SELECT * FROM {_TABLE}"},
                ),
                session=dbSession,
                executor=adapter,
                datasourceId=ds.id,
                userId=user.id,
                roles=(role.code,),
                trace_steps=[],
            )
        assert "TableAccessDenied" not in str(okMessage.content), okMessage.content
        gate.arm()
        try:
            with (
                caplog.at_level(logging.WARNING, logger="app.services.data_access_guard"),
                _userScope(user, (role.code,)),
            ):
                task = asyncio.create_task(
                    _dispatchSingleTool(
                        tc=ToolCall(
                            id="d05-03e",
                            name="execute_sql",
                            args={"sql": f"SELECT * FROM {_TABLE}"},
                        ),
                        session=dbSession,
                        executor=adapter,
                        datasourceId=ds.id,
                        userId=user.id,
                        roles=(role.code,),
                        trace_steps=traceSteps,
                    )
                )
                await gate.wait_reached()
                await _revokeRole(
                    subjectId=role.id, datasourceId=ds.id, actor="d05-03e"
                )
                gate.release()
                message = await task
            content = str(message.content)
            assert "TableAccessDenied" in content, content
            assert traceSteps and traceSteps[0]["status"] == "error", traceSteps
            assert "TABLE_ACCESS_DENIED" in caplog.text, caplog.text
        finally:
            service._loadEffective = realLoad
            await business_db_pool.dispose_adapter(ds.id)
