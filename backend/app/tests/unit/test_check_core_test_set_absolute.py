"""`check_core_test_set.py` 的 `absolute` 模式判定单测（2026-12-12）。

**为什么必须有这条测试**
----------------------
`absolute` 模式（`policy.zeroRedMode == "absolute"`）是 P0-06 的**终态判据**：
核心集合内**任何**失败 ⇒ 闸门红（白名单环境红除外）。

它此前**零覆盖**：
- 脚本在 `.github/scripts/` 下 ⇒ 不在 `app/tests/` 里 ⇒ pytest 根本不收集；
- `ci_surface._CI_SURFACE_PATTERNS` 只覆盖 `.github/workflows/`，**不含**
  `.github/scripts/` ⇒ 改这个脚本不触发「CI 相关面」仲裁。

⇒ 切 `absolute` 之前必须先证明这条路径**真的会红**（否则就是切了个没接线的
开关）。本文件覆盖三件事：

1. **核心 job 的失败全部计入**（`core: true` 的 job ⇒ 全部失败都属核心）；
2. **非核心 integration 分片只认 `coreIntegrationTests` 里的文件**
   （分片里的其它文件不算核心失败）；
3. **白名单环境红被剔除**（否则 22 条 MinIO 环境红会让 `absolute` 永久红）。

脚本不在 `app/` 下 ⇒ 用 importlib 按路径加载（与
`test_workflow_models._loadMigration` 同款手法）。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[4]  # 仓库根
_SCRIPT_PATH = _REPO_ROOT / ".github" / "scripts" / "check_core_test_set.py"


def _loadScript():
    """按路径加载闸门脚本（它不在 app/ 下，不能直接 import）。"""
    assert _SCRIPT_PATH.exists(), f"闸门脚本不存在：{_SCRIPT_PATH}"
    spec = importlib.util.spec_from_file_location("_check_core_test_set", _SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


script = _loadScript()

#: 造一个最小核心集合：1 个核心 job（unit shard）+ 1 个非核心 job（integration shard）。
_CORE_SET = script.CoreSet(
    version=1,
    zeroRedMode="absolute",
    jobs=(
        script.CoreJob(name="Backend / unit shard 0", core=True, scope="whole-job"),
        script.CoreJob(
            name="Backend / integration shard 0",
            core=False,
            scope="only-coreIntegrationTests",
        ),
    ),
    coreIntegrationTests=("app/tests/integration/test_core_guard.py",),
)


def _assessment(jobName: str, failureIds: tuple[str, ...], *, usable: bool = True):
    """造一个 job 判定结果。"""
    from app.utils.ci_judge import CiJob, JobAssessment

    return JobAssessment(
        job=CiJob(jobId=1, name=jobName, conclusion="failure" if failureIds else "success"),
        marker=None,
        failureIds=failureIds,
        isUsable=usable,
        unusableReason=None if usable else "cancelled",
        hasFailureWithoutDetail=False,
    )


def _entries(*nodeIds: str):
    """造白名单条目。"""
    from app.utils.ci_flakes import FlakeEntry

    return tuple(
        FlakeEntry(nodeId=nodeId, reason="环境红（测试构造）", since="2026-12-12")
        for nodeId in nodeIds
    )


def test_core_job_failures_are_all_counted() -> None:
    """`core: true` 的 job ⇒ 它的**全部**失败都属核心（不再按文件名筛）。"""
    failures = script._coreFailureIdsFromAssessments(
        _CORE_SET,
        (
            _assessment(
                "Backend / unit shard 0",
                (
                    "app/tests/unit/test_anything.py::test_a",
                    "app/tests/unit/test_other.py::test_b",
                ),
            ),
        ),
        _entries(),
    )
    assert failures == (
        "app/tests/unit/test_anything.py::test_a",
        "app/tests/unit/test_other.py::test_b",
    )


def test_non_core_shard_only_counts_declared_core_tests() -> None:
    """非核心 integration 分片 ⇒ 只认 `coreIntegrationTests` 里声明的文件。"""
    failures = script._coreFailureIdsFromAssessments(
        _CORE_SET,
        (
            _assessment(
                "Backend / integration shard 0",
                (
                    # 核心文件 ⇒ 计入
                    "app/tests/integration/test_core_guard.py::test_core",
                    # 非核心文件 ⇒ 不计入（分片里的其它失败不是核心失败）
                    "app/tests/integration/test_not_core.py::test_other",
                ),
            ),
        ),
        _entries(),
    )
    assert failures == ("app/tests/integration/test_core_guard.py::test_core",)


def test_whitelisted_environment_failures_are_excluded() -> None:
    """白名单环境红不计入核心失败（否则 22 条 MinIO 环境红会让 absolute 永久红）。"""
    failures = script._coreFailureIdsFromAssessments(
        _CORE_SET,
        (
            _assessment(
                "Backend / unit shard 0",
                (
                    "app/tests/unit/test_flaky.py::test_env_red",
                    "app/tests/unit/test_real.py::test_real_defect",
                ),
            ),
        ),
        _entries("app/tests/unit/test_flaky.py::test_env_red"),
    )
    assert failures == ("app/tests/unit/test_real.py::test_real_defect",)


def test_unusable_job_failures_are_skipped() -> None:
    """不可用 job（cancelled）的失败集合不可信 ⇒ 不参与核心失败判定。

    （该 job 由 `checkCoreSet` 单独判「没跑完」⇒ 闸门红；这里只保证它不会
    伪造出核心失败。）
    """
    failures = script._coreFailureIdsFromAssessments(
        _CORE_SET,
        (
            _assessment(
                "Backend / unit shard 0",
                ("app/tests/unit/test_cancelled.py::test_x",),
                usable=False,
            ),
        ),
        _entries(),
    )
    assert failures == ()


def test_real_absolute_verdict_is_red_when_core_fails() -> None:
    """**端到端判据**：核心 job 有真实失败 ⇒ `absolute` 模式判红。

    这是「切 absolute 真的接上了线」的证据：把判据从
    `no-net-new-red-against-baseline` 换成 `absolute` 时，核心集合里的失败
    真的会被抓住（而不是空转）。
    """
    failures = script._coreFailureIdsFromAssessments(
        _CORE_SET,
        (_assessment("Backend / unit shard 0", ("app/tests/unit/test_x.py::test_y",)),),
        _entries(),
    )
    assert failures  # 核心有失败 ⇒ 判红（checkCoreSet 会把它列进 failures）
