"""ONT-05 隔离探针：真实业务增量 / 外发尝试 / 模拟处理器调用计数。

- 保存执行前真实业务表计数（采购草稿 / RFQ / 工作流 / outbox / 审批 / 真实审计）；
- 拦截应用侧 HTTP 客户端与命令端口外发（**不**拦截测试自身 ASGITransport）；
- ``selfTest*`` 用本地替身证明探针能检测违规调用（不会真连网）。
"""

from __future__ import annotations

import contextlib
import urllib.request
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.ont05_simulation import simulationProcessor
from app.services.procurement_command_port import SimulatedErpSrmAdapter
from app.services.workflow_command_ports import SimulatedCommandHandler

REAL_BUSINESS_TABLES: tuple[str, ...] = (
    "procurement_chase_draft",
    "procurement_chase_line",
    "procurement_chase_decision",
    "procurement_rfq_draft",
    "procurement_rfq_decision",
    "workflow_definition",
    "workflow_instance",
    "workflow_step",
    "business_command",
    "approval_task",
    "workflow_outbox",
    "audit_outbox",
    "audit_log",
)


class Ont05Probe:
    """可安装到 pytest monkeypatch 的探针（本地替身可自检）。"""

    def __init__(self) -> None:
        self.networkAttempts: list[str] = []
        self.outboundAttempts: list[str] = []

    def install(self, monkeypatch: Any) -> None:
        probe = self

        async def blockedAsyncHttp(self: Any, request: Any) -> Any:
            probe.networkAttempts.append(f"httpx-async:{getattr(request, 'url', '?')}")
            raise RuntimeError("ONT05_PROBE_OUTBOUND_BLOCKED")

        def blockedSyncHttp(self: Any, request: Any) -> Any:
            probe.networkAttempts.append(f"httpx-sync:{getattr(request, 'url', '?')}")
            raise RuntimeError("ONT05_PROBE_OUTBOUND_BLOCKED")

        def blockedUrlopen(url: Any, *args: Any, **kwargs: Any) -> Any:
            probe.networkAttempts.append(f"urllib:{url}")
            raise RuntimeError("ONT05_PROBE_OUTBOUND_BLOCKED")

        async def blockedSendChase(self: Any, *args: Any, **kwargs: Any) -> Any:
            probe.outboundAttempts.append("ERP_SRM:sendChase")
            raise RuntimeError("ONT05_PROBE_OUTBOUND_BLOCKED")

        async def blockedSendRfq(self: Any, *args: Any, **kwargs: Any) -> Any:
            probe.outboundAttempts.append("ERP_SRM:sendRfq")
            raise RuntimeError("ONT05_PROBE_OUTBOUND_BLOCKED")

        async def blockedCommandExecute(self: Any, *args: Any, **kwargs: Any) -> Any:
            probe.outboundAttempts.append("WORKFLOW_COMMAND:execute")
            raise RuntimeError("ONT05_PROBE_OUTBOUND_BLOCKED")

        async def blockedCommandCompensate(
            self: Any, *args: Any, **kwargs: Any
        ) -> Any:
            probe.outboundAttempts.append("WORKFLOW_COMMAND:compensate")
            raise RuntimeError("ONT05_PROBE_OUTBOUND_BLOCKED")

        monkeypatch.setattr(
            httpx.AsyncHTTPTransport, "handle_async_request", blockedAsyncHttp
        )
        monkeypatch.setattr(
            httpx.HTTPTransport, "handle_request", blockedSyncHttp
        )
        monkeypatch.setattr(urllib.request, "urlopen", blockedUrlopen)
        monkeypatch.setattr(SimulatedErpSrmAdapter, "sendChase", blockedSendChase)
        monkeypatch.setattr(SimulatedErpSrmAdapter, "sendRfq", blockedSendRfq)
        monkeypatch.setattr(
            SimulatedCommandHandler, "execute", blockedCommandExecute
        )
        monkeypatch.setattr(
            SimulatedCommandHandler, "compensate", blockedCommandCompensate
        )

    async def snapshot(self, session: AsyncSession) -> dict[str, int]:
        await session.commit()
        counts: dict[str, int] = {}
        for table in REAL_BUSINESS_TABLES:
            value = (
                await session.execute(text(f"SELECT count(*) FROM {table}"))
            ).scalar_one()
            counts[table] = int(value)
        await session.commit()
        return counts

    @staticmethod
    def countDiff(
        before: dict[str, int], after: dict[str, int]
    ) -> dict[str, tuple[int, int]]:
        return {
            key: (before[key], after.get(key))
            for key in sorted(before)
            if before[key] != after.get(key)
        }

    def assertNoNetwork(self) -> None:
        if self.networkAttempts or self.outboundAttempts:
            raise AssertionError(
                "检测到禁止的外发尝试："
                f"network={self.networkAttempts} outbound={self.outboundAttempts}"
            )

    async def assertZeroRealDelta(
        self,
        session: AsyncSession,
        before: dict[str, int],
        *,
        expectedProcessorCalls: int = 0,
        expectedSandboxSimulations: int | None = None,
    ) -> dict[str, int]:
        after = await self.snapshot(session)
        diff = self.countDiff(before, after)
        if diff:
            raise AssertionError(f"真实业务表出现增量（禁止）：{diff}")
        self.assertNoNetwork()
        if simulationProcessor.calls != expectedProcessorCalls:
            raise AssertionError(
                "模拟处理器调用次数不符："
                f"expected={expectedProcessorCalls} actual={simulationProcessor.calls}"
            )
        if expectedSandboxSimulations is not None:
            sandboxCount = (
                await session.execute(
                    text("SELECT count(*) FROM ont05_simulation_result")
                )
            ).scalar_one()
            if int(sandboxCount) != expectedSandboxSimulations:
                raise AssertionError(
                    "隔离测试账本条数不符："
                    f"expected={expectedSandboxSimulations} actual={sandboxCount}"
                )
        return after

    # ---- 探针自检（本地替身；绝不真连网）----

    def selfTestNetworkDouble(self) -> bool:
        before = len(self.networkAttempts)
        with contextlib.suppress(Exception):
            urllib.request.urlopen("http://127.0.0.1:9/ont05-probe-selftest")
        return len(self.networkAttempts) > before

    def selfTestDeltaDouble(self) -> bool:
        """本地替身：构造一份有增量的前后计数，探针必须能检测出违规。"""
        before = {"procurement_chase_draft": 0}
        after = {"procurement_chase_draft": 1}
        try:
            if self.countDiff(before, after):
                raise AssertionError("detected")
        except AssertionError:
            return True
        return False
