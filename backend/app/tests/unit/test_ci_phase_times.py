"""`ci_phase_times` 插件的**行为**守卫（T01 · B03 CI 性能专项）。

为什么要有这个文件
------------------
耗时采集是**旁路**：它一旦出错，不能把 CI 变红、不能改变失败集合、更不能
把参数/原文写进产物。所以这里钉死四条：

1. ``QA_PHASE_LOG`` 未设置 ⇒ **完全 no-op**（不写文件、不改行为）；
2. 采集开着 ⇒ 每个用例的 setup / call / teardown 都有行；
3. **参数被剥掉**（``test_x[a-b]`` ⇒ ``test_x``）⇒ 产物里没有业务参数；
4. 非 function 作用域夹具的成本**单独记**（``kind=fixture``）
   ⇒ 不会把「首个触发 session fixture 的用例」永久当成慢文件。

⚠️ 这些用例会**真的起一个 pytest 子进程**（插件是 pytest 插件 ⇒ 只能在
pytest 里观察它的行为）。子进程跑在 tmp 目录，与仓库测试完全隔离。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[4]
_BACKEND_ROOT = _REPO_ROOT / "backend"

#: 被测样例：一个 session 级夹具 + 一个普通用例 + 一个参数化用例。
_SAMPLE_TEST = '''\
import pytest


@pytest.fixture(scope="session")
def heavySessionFixture():
    return 42


def test_plain(heavySessionFixture):
    assert heavySessionFixture == 42


@pytest.mark.parametrize("value", ["alpha-secret", "beta-secret"])
def test_parametrized(value):
    assert value
'''

_TIMEOUT_SEC = 180


def _runPytest(tmp_path: Path, *, phaseLog: str | None, sessionLog: str | None) -> tuple[
    subprocess.CompletedProcess[str], list[dict]
]:
    """在子进程里跑一次 pytest（带插件），返回 (结果, 阶段行)。"""
    testFile = tmp_path / "test_sample_collect.py"
    testFile.write_text(_SAMPLE_TEST, encoding="utf-8")

    env = dict(os.environ)
    env["PYTHONPATH"] = str(_BACKEND_ROOT)
    env.pop("QA_PHASE_LOG", None)
    env.pop("QA_SESSION_LOG", None)
    env.pop("QA_OPS_LOG", None)
    if phaseLog:
        env["QA_PHASE_LOG"] = phaseLog
    if sessionLog:
        env["QA_SESSION_LOG"] = sessionLog

    completed = subprocess.run(
        [sys.executable, "-m", "pytest", str(testFile), "-q", "-p", "ci_phase_times"],
        cwd=str(_BACKEND_ROOT),
        capture_output=True,
        text=True,
        check=False,
        timeout=_TIMEOUT_SEC,
        env=env,
    )
    rows: list[dict] = []
    if phaseLog and Path(phaseLog).exists():
        for line in Path(phaseLog).read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
    return completed, rows


def test_plugin_is_noop_without_phase_log(tmp_path: Path) -> None:
    """没开采集 ⇒ 不产生任何文件，且 pytest 结论不变（绿）。"""
    phaseLog = tmp_path / "phases.jsonl"

    completed, rows = _runPytest(tmp_path, phaseLog=None, sessionLog=None)

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert rows == []
    assert not phaseLog.exists()


def test_plugin_records_three_phases_per_test(tmp_path: Path) -> None:
    """开着采集 ⇒ 每个用例的 setup / call / teardown 都有行。"""
    phaseLog = tmp_path / "phases.jsonl"

    completed, rows = _runPytest(tmp_path, phaseLog=str(phaseLog), sessionLog=None)

    assert completed.returncode == 0, completed.stdout + completed.stderr
    phases = [row for row in rows if row.get("kind") == "phase"]
    assert phases, "没有任何阶段行"
    names = {row["test"] for row in phases}
    assert "test_sample_collect.py::test_plain" in names
    assert {"setup", "call", "teardown"} <= {row["phase"] for row in phases}
    for row in phases:
        assert row["file"] == "test_sample_collect.py"
        assert row["case"] and isinstance(row["case"], str)
        assert row["seconds"] >= 0


def test_plugin_strips_parameters_from_test_names(tmp_path: Path) -> None:
    """参数化 id **必须**被剥掉 ⇒ 产物里没有业务参数。"""
    phaseLog = tmp_path / "phases.jsonl"

    _completed, rows = _runPytest(tmp_path, phaseLog=str(phaseLog), sessionLog=None)

    names = {row["test"] for row in rows}
    assert "test_sample_collect.py::test_parametrized" in names
    assert not any("alpha-secret" in name for name in names)
    assert not any("beta-secret" in name for name in rows)
    # 参数化用例仍可区分：case 指纹不同（不泄露参数，但能区分实例）。
    cases = {
        row["case"] for row in rows if row["test"].endswith("::test_parametrized")
    }
    assert len(cases) == 2


def test_plugin_records_session_fixture_separately(tmp_path: Path) -> None:
    """session 级夹具的成本**单独记**（``kind=fixture``）⇒ 不污染用例自身耗时。"""
    phaseLog = tmp_path / "phases.jsonl"

    _completed, rows = _runPytest(tmp_path, phaseLog=str(phaseLog), sessionLog=None)

    fixtures = [
        row
        for row in rows
        if row.get("kind") == "fixture" and row.get("fixture") == "heavySessionFixture"
    ]
    assert len(fixtures) == 1, f"session 夹具应只记一行（最外层）：{fixtures}"
    assert fixtures[0]["scope"] == "session"
    assert fixtures[0]["seconds"] >= 0


def test_plugin_writes_session_summary(tmp_path: Path) -> None:
    """会话汇总写出：总耗时 / 收集耗时 / 退出码 / 版本。"""
    phaseLog = tmp_path / "phases.jsonl"
    sessionLog = tmp_path / "session.json"

    completed, _rows = _runPytest(
        tmp_path, phaseLog=str(phaseLog), sessionLog=str(sessionLog)
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert sessionLog.exists()
    payload = json.loads(sessionLog.read_text(encoding="utf-8"))
    assert payload["exit_status"] == 0
    assert payload["total_seconds"] >= 0
    assert payload["collection_seconds"] is not None
    assert payload["versions"].get("pytest")


def test_plugin_records_non_zero_exit_status(tmp_path: Path) -> None:
    """pytest 真红 ⇒ 会话汇总里的退出码是 1（**不**改变 pytest 的结论）。"""
    testFile = tmp_path / "test_red.py"
    testFile.write_text("def test_red():\n    assert False\n", encoding="utf-8")
    sessionLog = tmp_path / "session.json"
    phaseLog = tmp_path / "phases.jsonl"

    env = dict(os.environ)
    env["PYTHONPATH"] = str(_BACKEND_ROOT)
    env["QA_PHASE_LOG"] = str(phaseLog)
    env["QA_SESSION_LOG"] = str(sessionLog)
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", str(testFile), "-q", "-p", "ci_phase_times"],
        cwd=str(_BACKEND_ROOT),
        capture_output=True,
        text=True,
        check=False,
        timeout=_TIMEOUT_SEC,
        env=env,
    )

    assert completed.returncode == 1
    payload = json.loads(sessionLog.read_text(encoding="utf-8"))
    assert payload["exit_status"] == 1
    rows = [
        json.loads(line)
        for line in Path(phaseLog).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    failed = [row for row in rows if row.get("outcome") == "failed"]
    assert failed, "失败用例必须有行（否则失败集合不可用）"


@pytest.mark.parametrize("scope", ["module", "class"])
def test_plugin_records_non_function_scopes(tmp_path: Path, scope: str) -> None:
    """module / class 级夹具同样单独记（它们也不是「用例自己的成本」）。"""
    testFile = tmp_path / "test_scope_sample.py"
    testFile.write_text(
        "import pytest\n"
        "\n"
        f"@pytest.fixture(scope='{scope}')\n"
        "def scopedFixture():\n"
        "    return 1\n"
        "\n"
        "def test_uses(scopedFixture):\n"
        "    assert scopedFixture == 1\n",
        encoding="utf-8",
    )
    phaseLog = tmp_path / "phases.jsonl"
    env = dict(os.environ)
    env["PYTHONPATH"] = str(_BACKEND_ROOT)
    env["QA_PHASE_LOG"] = str(phaseLog)
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", str(testFile), "-q", "-p", "ci_phase_times"],
        cwd=str(_BACKEND_ROOT),
        capture_output=True,
        text=True,
        check=False,
        timeout=_TIMEOUT_SEC,
        env=env,
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    rows = [
        json.loads(line)
        for line in Path(phaseLog).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    fixtures = [
        row
        for row in rows
        if row.get("kind") == "fixture" and row.get("fixture") == "scopedFixture"
    ]
    assert [row["scope"] for row in fixtures] == [scope]
