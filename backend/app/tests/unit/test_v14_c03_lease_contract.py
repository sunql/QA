"""V1.4 · C03：研究任务**租约契约**的单元守卫（形状 + 纯逻辑）。

**为什么是这个形状**：本仓反复被咬的形状是「能力在、接线零覆盖」。租约语义横跨
四个文件（台账 service / 守护 service / 研究 API / 启动装配），纯行为用例在
``integration/research/test_v14_c03_research_task_lease.py``（真实 PG）；本文件守
**接线与形状**：

- 纯逻辑（env 解析、周期推导、持有者标识形状）—— 直接断言，无 IO；
- 源码形状（**AST**，不是正则）—— 证明「租约 gate」「持有者守卫」「周期守护接线」
  真的在实现里；**反向守卫**：把任一处置空 ⇒ 本文件先红。

⚠️ 守卫用 **AST**（``app.utils`` 的既有纪律：``test_source_guard_ast_not_regex``）——
正则会被注释/docstring/同名字符串骗过。
"""

from __future__ import annotations

import ast
import io
import os
import socket
import tokenize
from pathlib import Path

from app import __file__ as appInitFile
from app.services.research_task_lease import (
    MIN_RENEW_INTERVAL_SECONDS,
    resolveRenewIntervalSeconds,
)
from app.services.research_task_service import (
    DEFAULT_LEASE_SECONDS,
    DEFAULT_PENDING_GRACE_SECONDS,
    DEFAULT_REAP_INTERVAL_SECONDS,
    MIN_LEASE_SECONDS,
    currentWorkerId,
    resolveLeaseSeconds,
    resolvePendingGraceSeconds,
    resolveReapIntervalSeconds,
)

_APP_DIR = Path(appInitFile).resolve().parent
_TASK_SERVICE_PY = _APP_DIR / "services" / "research_task_service.py"
_LEASE_SERVICE_PY = _APP_DIR / "services" / "research_task_lease.py"
_MAIN_PY = _APP_DIR / "main.py"
_RESEARCH_API_PY = _APP_DIR / "api" / "v1" / "research.py"


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------


def _functionSource(path: Path, functionName: str) -> str:
    """取某个函数的源码片段（AST 定位 ⇒ 不受注释/docstring/同名符号干扰）。"""
    tree = ast.parse(path.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.AsyncFunctionDef) and node.name == functionName:
            segment = ast.get_source_segment(path.read_text(), node)
            assert segment is not None, f"取不到 {functionName} 的源码"
            return segment
    raise AssertionError(f"{path.name} 里找不到函数 {functionName}")


def _codeOnly(path: Path) -> str:
    """拼接源码的 STRING / COMMENT 之外的 token（防注释误命中）。"""
    codeOnly = io.StringIO()
    with tokenize.open(str(path)) as fh:
        for tok in tokenize.generate_tokens(fh.readline):
            if tok.type in (tokenize.STRING, tokenize.COMMENT):
                continue
            codeOnly.write(tok.string)
    return codeOnly.getvalue()


# ---------------------------------------------------------------------------
# 纯逻辑：env 解析与周期推导
# ---------------------------------------------------------------------------


def test_lease_seconds_env_override(monkeypatch) -> None:
    """env ``RESEARCH_TASK_LEASE_SECONDS`` 覆盖默认值。"""
    monkeypatch.setenv("RESEARCH_TASK_LEASE_SECONDS", "42")
    assert resolveLeaseSeconds() == 42
    assert resolveLeaseSeconds(7) == 7, "显式传入优先于 env"


def test_lease_seconds_invalid_env_falls_back(monkeypatch) -> None:
    """非法 env ⇒ 回落默认（认领不应因此失败）。"""
    monkeypatch.setenv("RESEARCH_TASK_LEASE_SECONDS", "not-a-number")
    assert resolveLeaseSeconds() == DEFAULT_LEASE_SECONDS
    monkeypatch.setenv("RESEARCH_TASK_LEASE_SECONDS", "0")
    assert resolveLeaseSeconds() == DEFAULT_LEASE_SECONDS


def test_reap_interval_env_override(monkeypatch) -> None:
    monkeypatch.setenv("RESEARCH_TASK_REAP_INTERVAL_SECONDS", "15")
    assert resolveReapIntervalSeconds() == 15
    monkeypatch.setenv("RESEARCH_TASK_REAP_INTERVAL_SECONDS", "-3")
    assert resolveReapIntervalSeconds() == DEFAULT_REAP_INTERVAL_SECONDS


def test_pending_grace_env_override(monkeypatch) -> None:
    monkeypatch.setenv("RESEARCH_TASK_PENDING_GRACE_SECONDS", "60")
    assert resolvePendingGraceSeconds() == 60
    monkeypatch.setenv("RESEARCH_TASK_PENDING_GRACE_SECONDS", "abc")
    assert resolvePendingGraceSeconds() == DEFAULT_PENDING_GRACE_SECONDS


def test_renew_interval_is_one_third_of_lease() -> None:
    """续租周期 = 租约 / 3（容忍连续 2 次续租失败）。"""
    assert resolveRenewIntervalSeconds(300) == 100
    assert resolveRenewIntervalSeconds(30) == 10
    assert resolveRenewIntervalSeconds(1) == MIN_RENEW_INTERVAL_SECONDS
    assert resolveRenewIntervalSeconds(300, 5) == 5


def test_worker_id_carries_process_incarnation_nonce() -> None:
    """**持有者身份** = ``{host}:{pid}:{bootNonce}``：进程内恒定、带启动随机后缀。

    为什么要 boot 后缀：pid 会被复用 ⇒ 只用 ``host:pid`` 不能唯一标识「这一任进程」
    ⇒ 上一任进程的迟到写可能被当成本任进程自己的写（失主拒写失效）。
    """
    workerId = currentWorkerId()
    parts = workerId.split(":")
    assert len(parts) == 3, f"持有者标识形状应为 host:pid:nonce: {workerId}"
    assert parts[2], f"必须带启动随机后缀: {workerId}"
    assert len(parts[2]) >= 8, f"随机后缀至少 8 位: {workerId}"
    assert currentWorkerId() == workerId, "同一进程内持有者标识必须恒定"
    assert os.getpid() > 0


def test_worker_id_never_exceeds_column_width(monkeypatch) -> None:
    """**持有者标识不得超长**：``research_task.worker_id`` 是 ``String(64)``。

    主机名过长（k8s pod 名可达 63 字符）会撑爆列 ⇒ 认领直接抛 ``DataError``
    ⇒ 每一轮研究都 500（本条是 review MEDIUM-4 的回归钉子）。
    """
    longHost = "p" * 63
    monkeypatch.setattr(socket, "gethostname", lambda: longHost)
    workerId = currentWorkerId()
    assert len(workerId) <= 64, f"持有者标识必须 ≤ 64（列宽）: {len(workerId)}"


def test_lease_has_minimum_and_renew_interval_is_strictly_smaller() -> None:
    """**租约下限 + 续租周期严格小于租约**（review LOW-4）。

    续租判据是 ``lease_until > now`` ⇒ 若续租周期 == 租约，第一次续租恰好落在到期点
    ⇒ 续租被拒 ⇒ 任务被误判失主。
    """
    assert resolveLeaseSeconds(1) >= MIN_LEASE_SECONDS
    lease = resolveLeaseSeconds(1)
    assert resolveRenewIntervalSeconds(lease) < lease, "续租周期必须严格小于租约"
    for candidate in (3, 10, 300, 1800):
        lease = resolveLeaseSeconds(candidate)
        assert resolveRenewIntervalSeconds(lease) < lease, candidate


# ---------------------------------------------------------------------------
# 源码形状守卫（反向守卫：处置空 ⇒ 先红）
# ---------------------------------------------------------------------------


def test_reaper_is_lease_gated() -> None:
    """回收**必须**按租约过期 gate（``lease_until``）—— 删掉它 ⇒ 多副本误杀回归。"""
    source = _functionSource(_TASK_SERVICE_PY, "reapOrphanedTasks")
    assert "lease_until" in source, "回收必须按 lease_until gate（否则会误杀别的副本的活跃任务）"
    assert "TASK_STATUS_LEASED" in source


def test_finish_task_has_holder_guard() -> None:
    """``finishTask`` 必须带**持有者守卫**（失主拒写）。"""
    source = _functionSource(_TASK_SERVICE_PY, "finishTask")
    assert "worker_id" in source, "finishTask 必须按 worker_id 守卫（失主不得覆盖新结果）"


def test_renew_lease_is_holder_and_validity_gated() -> None:
    """续租必须同时校验「持有者」与「租约仍有效」。"""
    source = _functionSource(_TASK_SERVICE_PY, "renewTaskLease")
    assert "worker_id" in source
    assert "lease_until" in source


def test_pending_disposition_does_not_touch_session() -> None:
    """pending 中断处置**不得**动会话（awaiting_user + 持执行权是合法的暂停态）。"""
    source = _functionSource(_TASK_SERVICE_PY, "markInterruptedPendingTasks")
    assert "sessionService" not in source, "pending 处置不得改会话状态"
    assert "TASK_STATUS_INTERRUPTED" in source


def test_main_lifespan_wires_the_periodic_reaper() -> None:
    """启动装配必须**起**周期回收守护（多副本下崩溃回收不能只靠重启）。"""
    code = _codeOnly(_MAIN_PY)
    assert "researchTaskReaperLoop" in code, "main.py 未接线周期回收守护"
    assert "asyncio.create_task" in code, "周期回收守护必须作为后台任务启动"
    assert "awaitreapOrphanedTasks(" in code, "启动期回收必须仍被 await"


def test_research_api_passes_holder_guard_to_finish() -> None:
    """研究 API 的收尾写必须带持有者守卫。"""
    code = _codeOnly(_RESEARCH_API_PY)
    assert "workerId=_WORKER_ID" in code, "收尾写必须带持有者守卫（失主拒写）"
    assert "researchTaskLeaseHeartbeat" in code, "执行期必须有续租心跳"


def test_lease_module_heartbeat_uses_own_session() -> None:
    """心跳必须走**独立**会话（执行体持有的会话可能开着事务/行锁）。"""
    source = _functionSource(_LEASE_SERVICE_PY, "_renewLoop")
    assert "sessionFactory" in source
    assert "renewTaskLease" in source
