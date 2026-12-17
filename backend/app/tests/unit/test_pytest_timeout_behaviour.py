"""pytest-timeout 行为守卫：**超时止于单用例，其余用例继续跑**（B03 · P0-06）。

为什么要有这个守卫
------------------
CI 的 integration 分片曾因 **Milvus flush 挂起**（2026-11-17 事故：flush 配额
0.1 qps + 写路径「删+插」两次 flush ⇒ 服务端**拒绝式**限流 ⇒ pymilvus 重试到
配额放行）而整体超时：job 撞上限被 cancel ⇒ **失败集合为空** ⇒ merge-gate 的
「失败集合对差」得出「净新增 0」的**假结论**。

两条防线（见 `backend/pyproject.toml` 的 `[tool.pytest.ini_options]`）：

1. ``timeout = 600`` + ``timeout_method = "signal"``
   ⇒ 挂死的用例在阈值处被**杀并记为失败**（带用例名）⇒ **分片继续跑完**、
   失败集合非空；
2. job 级 ``timeout-minutes``（unit 90 / integration 120）
   ⇒ 整片兜底（signal 打断不了 C 扩展阻塞，如 pymilvus grpc recv）。

⚠️ **必须断言 `timeout_method = "signal"` 而不是 `thread`**：thread 方法超时
时 pytest-timeout 会**杀掉整个 pytest 进程** ⇒ 剩余用例根本没跑 ⇒ 失败集合又
变成残缺的。

现状（本守卫落地前）：仓库里**没有任何**用例断言这条性质
（`grep -rn "timeout_method" backend/app/` 只命中 pyproject.toml 自身）⇒
「超时止于单用例」只有叙述性证据（pyproject.toml 注释），没有可复跑的断言。
本文件把这条性质变成**可执行证据**：真跑一个子进程 pytest，让一个用例挂死，
断言（a）挂死用例被判失败、（b）**后续用例照样执行**。
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

_BACKEND_ROOT = Path(__file__).resolve().parents[3]
_PYPROJECT = _BACKEND_ROOT / "pyproject.toml"

#: 子进程里挂死用例的睡眠时长（秒）——必须**远大于**超时阈值，否则不会触发超时。
_HANG_SECONDS = 30
#: 子进程里的超时阈值（秒）。比仓库正式的 600s 小得多 ⇒ 守卫跑得快。
#: 只影响这个子进程，**不改**仓库配置。
_TEST_TIMEOUT_SECONDS = 3

_HANGING_TEST = """
    import time

    def test_hangs_forever():
        time.sleep(30)
"""

_FOLLOWING_TEST = """
    def test_runs_after_the_hanging_one():
        print("FOLLOWING_TEST_RAN")
"""

_PYTEST_INI = """\
[pytest]
timeout = {timeout}
timeout_method = signal
"""


def _readPyprojectTimeoutSection() -> str:
    return _PYPROJECT.read_text(encoding="utf-8")


def testRepoPyprojectUsesSignalTimeoutMethod() -> None:
    """仓库配置必须是 ``timeout_method = "signal"``（thread 会杀掉整个 pytest 进程）。"""
    content = _readPyprojectTimeoutSection()
    assert 'timeout_method = "signal"' in content, (
        "backend/pyproject.toml 必须用 timeout_method = \"signal\"："
        "thread 方法超时时会杀掉整个 pytest 进程 ⇒ 剩余用例不跑 ⇒ 失败集合残缺"
    )
    assert "\ntimeout = 600" in content, (
        "backend/pyproject.toml 必须保留每用例 600s 硬超时（挂死用例被杀并记为失败）"
    )


@pytest.fixture(scope="module")
def timeoutSubprocessRun(tmp_path_factory: pytest.TempPathFactory) -> subprocess.CompletedProcess[str]:
    """在**独立临时目录**里跑一次 pytest：第一个用例挂死，第二个用例必须照样跑。"""
    workdir = tmp_path_factory.mktemp("pytest-timeout-guard")
    (workdir / "pytest.ini").write_text(
        _PYTEST_INI.format(timeout=_TEST_TIMEOUT_SECONDS), encoding="utf-8"
    )
    (workdir / "test_hang.py").write_text(
        textwrap.dedent(_HANGING_TEST), encoding="utf-8"
    )
    (workdir / "test_after.py").write_text(
        textwrap.dedent(_FOLLOWING_TEST), encoding="utf-8"
    )

    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": os.environ.get("HOME", "/tmp"),
        # 明确清掉可能从外层继承的 pytest 变量，避免污染子进程。
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            str(workdir / "test_hang.py"),
            str(workdir / "test_after.py"),
            "-p",
            "no:cacheprovider",
            "-v",
            "-s",
        ],
        cwd=str(workdir),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )


def testHangingCaseIsKilledAndReportedAsFailure(
    timeoutSubprocessRun: subprocess.CompletedProcess[str],
) -> None:
    """挂死的用例必须被判**失败**（不是静默跳过、也不是整片消失）。"""
    output = timeoutSubprocessRun.stdout + timeoutSubprocessRun.stderr
    assert timeoutSubprocessRun.returncode != 0, (
        "挂死用例必须让 pytest 以非零退出码结束；输出：\n" + output
    )
    assert "Timeout" in output, (
        "失败原因必须指明是超时（带用例名），否则闸门无法定位挂死点；输出：\n" + output
    )
    assert "test_hangs_forever" in output, "失败清单里必须带挂死用例名；输出：\n" + output


def testOtherCasesStillRunAfterTimeout(
    timeoutSubprocessRun: subprocess.CompletedProcess[str],
) -> None:
    """**超时止于单用例**：后面的用例必须继续执行（否则失败集合是残缺的）。"""
    output = timeoutSubprocessRun.stdout + timeoutSubprocessRun.stderr
    assert "FOLLOWING_TEST_RAN" in output, (
        "挂死用例被超时杀掉后，后续用例必须继续执行；"
        "否则整个分片的失败集合不可用（merge-gate 判 UNUSABLE_JOBS）。输出：\n" + output
    )
    assert "test_runs_after_the_hanging_one" in output, (
        "后续用例必须出现在结果里（不是被整片丢弃）；输出：\n" + output
    )
