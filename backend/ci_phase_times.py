"""pytest 阶段计时插件（T01 · B03 CI 性能专项）。

用途
----
CI 集成测试分片的 40~60 分钟到底花在哪？本插件在**测试进程内**采集：

- 每个用例的 ``setup`` / ``call`` / ``teardown`` 三段耗时；
- **非 function 作用域**夹具（session / module / class）的初始化耗时
  ⇒ 用来把「首个触发 session fixture 的用例」从慢文件排行榜里摘出来
  （否则那个用例会被**永久**误判成慢文件）；
- 采集期（``pytest`` 收集）耗时；
- 会话总耗时、退出码与依赖版本。

加载方式
--------
只在**性能采集开启**时通过 ``-p`` 加载：

.. code-block:: bash

    export QA_PHASE_LOG="$perf_dir/phases.jsonl"
    uv run pytest ... -p ci_phase_times --durations=50 --durations-min=1

⚠️ ``QA_PHASE_LOG`` **未设置 ⇒ 本插件完全 no-op**（不写文件、不装包装、
不改任何测试行为）⇒ 生产与日常本地运行零影响。

隐私红线（不可放宽）
--------------------
- 只记录**仓库相对路径**与**不含参数的测试名**（``nodeid`` 的 ``[...]`` 被剥掉）。
- **不记录**测试参数、原文、SQL、模型输入、连接信息、向量与业务值。
- 用**单调时钟**计时（``time.monotonic``），墙钟只作时间戳。

产物
----
- ``$QA_PHASE_LOG``：JSONL，一行一条（``kind=phase`` 或 ``kind=fixture``）。
- ``$QA_SESSION_LOG``：JSON，会话级汇总（总耗时 / 收集耗时 / 退出码 / 版本）。
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any

import pytest

#: 阶段流水文件的环境变量（未设置 ⇒ 全模块 no-op）。
PHASE_LOG_ENV = "QA_PHASE_LOG"

#: 会话汇总文件的环境变量（未设置 ⇒ 不写）。
SESSION_LOG_ENV = "QA_SESSION_LOG"

#: 收集未开启 ⇒ 全部钩子立即返回。
_sessionStartedAt = 0.0
_collectionFinishedAt = 0.0
_warmupDepth = 0
_config: Any = None

#: 采集自身的写盘耗时累计（秒）——用于「采集开销 ≤3%」的**自证**。
_spentSeconds = 0.0


def _phaseLogPath() -> str | None:
    """阶段流水文件路径；未开启采集 ⇒ ``None``。"""
    target = os.environ.get(PHASE_LOG_ENV)
    if not target:
        return None
    return target


def _sessionLogPath() -> str | None:
    """会话汇总文件路径；未开启采集 ⇒ ``None``。"""
    target = os.environ.get(SESSION_LOG_ENV)
    if not target:
        return None
    return target


def _paramFreeNodeId(nodeId: str) -> str:
    """剥掉参数化 id（``test_x[a-b]`` ⇒ ``test_x``）。

    隐私：参数里可能带业务值 ⇒ 落盘前一律剥掉。
    """
    return nodeId.split("[", 1)[0]


def _caseHash(nodeId: str) -> str:
    """用例指纹（完整 nodeid 的 sha256 前 20 位）——不泄露参数，但能区分参数化用例。"""
    return hashlib.sha256(nodeId.encode("utf-8")).hexdigest()[:20]


def _repoRoot(config: Any) -> Path | None:
    """仓库根（向上找 ``.git``）；找不到 ⇒ ``None``。"""
    root = Path(str(config.rootpath)).resolve()
    for candidate in [root, *root.parents]:
        if (candidate / ".git").exists():
            return candidate
    return None


def _repoRelativeNodeId(nodeId: str) -> str:
    """nodeid ⇒ **仓库相对**的 nodeid（参数已剥掉）。

    例：``app/tests/unit/test_x.py::TestC::test_y`` ⇒
    ``backend/app/tests/unit/test_x.py::TestC::test_y``。
    """
    parts = nodeId.split("::")
    relative = _repoRelativePath(parts[0])
    return "::".join([relative, *parts[1:]])


def _repoRelativePath(nodeId: str) -> str:
    """把 nodeid 里的文件部分转成**仓库相对路径**。

    nodeid 形如 ``app/tests/unit/test_x.py::test_y``（相对 pytest rootdir=backend）。
    仓库相对 ⇒ ``backend/app/tests/unit/test_x.py``。转换失败 ⇒ 原样返回
    （**绝不**返回绝对路径 —— 绝对路径会泄露本机目录结构）。
    """
    filePart = nodeId.split("::", 1)[0]
    if _config is None:
        return filePart
    root = _repoRoot(_config)
    if root is None:
        return filePart
    absolute = (Path(str(_config.rootpath)) / filePart).resolve()
    try:
        relative = absolute.relative_to(root)
    except ValueError:
        return filePart
    return relative.as_posix()


def _appendRow(row: dict[str, Any]) -> None:
    """追加一行 JSONL；写盘失败不得影响测试。"""
    target = _phaseLogPath()
    if not target:
        return
    global _spentSeconds
    start = time.monotonic()
    try:
        with Path(target).open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        return
    finally:
        _spentSeconds += time.monotonic() - start


def _writeJson(path: str, payload: dict[str, Any]) -> None:
    """写 JSON 文件；失败不得影响测试。"""
    try:
        Path(path).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except OSError:
        return


def _packageVersions() -> dict[str, str]:
    """采集期依赖版本（只记版本号，不记路径 / 连接信息）。"""
    versions: dict[str, str] = {}
    try:
        from importlib.metadata import PackageNotFoundError, version

        for name in ("pytest", "pymilvus", "sqlalchemy", "neo4j", "httpx", "fastapi"):
            try:
                versions[name] = version(name)
            except PackageNotFoundError:
                versions[name] = "unknown"
    except Exception:  # noqa: BLE001 —— 版本采集失败不影响采集主流程
        return {}
    return versions


# ---------------------------------------------------------------------------
# 生命周期
# ---------------------------------------------------------------------------


def pytest_configure(config: pytest.Config) -> None:
    """记住 config（``TestReport`` 上没有 config 属性，路径换算要用）。"""
    global _config
    _config = config


def pytest_sessionstart(session: pytest.Session) -> None:
    """记录会话起点，并（若开启操作采集）安装 Milvus SDK 包装。"""
    global _sessionStartedAt, _collectionFinishedAt
    _sessionStartedAt = time.monotonic()
    _collectionFinishedAt = 0.0
    if not _phaseLogPath():
        return
    try:
        from app.utils import qa_perf_ops

        qa_perf_ops.installAllProbes()
    except Exception:  # noqa: BLE001 —— 采集失败不得影响测试结果
        return


def pytest_collection_finish(session: pytest.Session) -> None:
    """记录「pytest 收集」耗时（与服务启动 / 依赖安装分开统计）。"""
    global _collectionFinishedAt
    if not _phaseLogPath():
        return
    _collectionFinishedAt = time.monotonic()


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """收尾：解除包装 + 写会话汇总。"""
    if not _phaseLogPath():
        return
    try:
        from app.utils import qa_perf_ops

        qa_perf_ops.removeProbes()
    except Exception:  # noqa: BLE001
        pass
    sessionPath = _sessionLogPath()
    if not sessionPath:
        return
    endedAt = time.monotonic()
    totalSeconds = max(0.0, endedAt - _sessionStartedAt) if _sessionStartedAt else 0.0
    collectionSeconds = (
        max(0.0, _collectionFinishedAt - _sessionStartedAt)
        if _collectionFinishedAt and _sessionStartedAt
        else None
    )
    opsSpent = 0.0
    try:
        from app.utils import qa_perf_ops

        opsSpent = qa_perf_ops.spentSeconds()
    except Exception:  # noqa: BLE001
        pass
    overheadTotal = _spentSeconds + opsSpent
    _writeJson(
        sessionPath,
        {
            "run": os.environ.get("GITHUB_RUN_ID") or "local",
            "attempt": os.environ.get("GITHUB_RUN_ATTEMPT") or "1",
            "shard": os.environ.get("QA_SHARD_INDEX") or "unknown",
            "sha": os.environ.get("GITHUB_SHA") or "unknown",
            "exit_status": int(exitstatus),
            "started_at": time.time(),
            "total_seconds": round(totalSeconds, 6),
            "collection_seconds": round(collectionSeconds, 6) if collectionSeconds is not None else None,
            # 采集自身开销（自证口径：只算**写盘**耗时；pytest 钩子分发本身是微秒级）
            "collection_overhead_seconds": round(overheadTotal, 6),
            "collection_overhead_share": (
                round(overheadTotal / totalSeconds, 6) if totalSeconds > 0 else None
            ),
            "versions": _packageVersions(),
        },
    )


# ---------------------------------------------------------------------------
# 用例与夹具
# ---------------------------------------------------------------------------


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item: pytest.Item, nextitem: pytest.Item | None):
    """把「当前用例」写进 contextvar ⇒ 外部依赖操作可归因到用例。"""
    if not _phaseLogPath():
        yield
        return
    try:
        from app.utils import qa_perf_ops

        qa_perf_ops.setCurrentCase(_paramFreeNodeId(item.nodeid))
    except Exception:  # noqa: BLE001
        pass
    yield


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_setup(item: pytest.Item):
    """setup 阶段标记（供外部依赖计时归因）。"""
    if not _phaseLogPath():
        yield
        return
    try:
        from app.utils import qa_perf_ops

        qa_perf_ops.setCurrentPhase("setup")
    except Exception:  # noqa: BLE001
        pass
    yield


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item: pytest.Item):
    """call 阶段标记（用例体）。"""
    if not _phaseLogPath():
        yield
        return
    try:
        from app.utils import qa_perf_ops

        qa_perf_ops.setCurrentPhase("call")
    except Exception:  # noqa: BLE001
        pass
    yield


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_teardown(item: pytest.Item, nextitem: pytest.Item | None):
    """teardown 阶段标记。"""
    if not _phaseLogPath():
        yield
        return
    try:
        from app.utils import qa_perf_ops

        qa_perf_ops.setCurrentPhase("teardown")
    except Exception:  # noqa: BLE001
        pass
    yield


@pytest.hookimpl(hookwrapper=True)
def pytest_fixture_setup(fixturedef: pytest.FixtureDef, request: pytest.FixtureRequest):
    """记录**非 function 作用域**夹具的初始化耗时。

    为什么只记非 function 作用域：session / module / class 级夹具的成本会**全部**
    记在「第一个触发它的用例」的 setup 里 ⇒ 若直接用它排行，那个用例会被**永久**
    误判成慢文件。这里把这类成本单独摘出来，报表里单列（``kind=fixture``）。

    只记**最外层**的一个非 function 夹具（嵌套时外层已包含内层 ⇒ 记两次会翻倍）。
    """
    global _warmupDepth
    if not _phaseLogPath():
        yield
        return
    if fixturedef.scope == "function":
        yield
        return
    if _warmupDepth > 0:
        _warmupDepth += 1
        try:
            yield
        finally:
            _warmupDepth -= 1
        return

    _warmupDepth = 1
    start = time.monotonic()
    nodeId = getattr(request, "node", None)
    nodeId = getattr(nodeId, "nodeid", "") or ""
    try:
        yield
    finally:
        _warmupDepth = 0
        elapsed = time.monotonic() - start
        _appendRow(
            {
                "kind": "fixture",
                "scope": fixturedef.scope,
                "fixture": fixturedef.argname,
                "file": _repoRelativePath(nodeId) if nodeId else "unknown",
                "test": _repoRelativeNodeId(_paramFreeNodeId(nodeId)) if nodeId else "unknown",
                "case": _caseHash(nodeId) if nodeId else "unknown",
                "phase": "setup",
                "outcome": "ok",
                "seconds": round(elapsed, 6),
                "timestamp": time.time(),
            }
        )


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    """记录一条阶段耗时（setup / call / teardown）。"""
    if not _phaseLogPath():
        return
    nodeId = report.nodeid
    filePath = _repoRelativePath(nodeId)
    _appendRow(
        {
            "kind": "phase",
            "file": filePath,
            "test": _repoRelativeNodeId(_paramFreeNodeId(nodeId)),
            "case": _caseHash(nodeId),
            "phase": report.when,
            "outcome": report.outcome,
            "seconds": round(report.duration, 6),
            "timestamp": time.time(),
        }
    )
