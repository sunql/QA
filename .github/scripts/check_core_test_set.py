"""核心测试集合的强制检查（P0-06 T5）。

判据来源
--------
核心集合定义在 `.github/ci-core-test-set.json`（裁决：2026-12-11）：
backend unit 全部分片 + ACL/导出/守卫 integration 套件 + frontend 全量。

本脚本负责「定义被 CI 真正读到」的那一半：
1. 定义里列出的 **每一个 job**（核心与非核心都算）必须出现在被裁决的 CI run 里
   —— 少一个 = 覆盖被静默删掉；
2. 核心 job 必须跑完（conclusion ∈ {success, failure}）
   —— cancelled / skipped / 还在跑 ⇒ 判不出核心集合的红绿；
3. `coreIntegrationTests` 里列出的**每一个文件**必须存在
   —— 改名 / 删除 = 核心覆盖静默丢失。

**失败判定取决于 `policy.zeroRedMode`**：
- `no-net-new-red-against-baseline`（当前默认）：净新增失败 / 不可用 job / 覆盖等价
  由 `app.utils.ci_failure_set`（failure-set-diff）统一判；本脚本只补它看不到的
  那件事 —— **集合本身被缩小了**；
- `absolute`：本脚本另外拉日志，按核心范围挑失败并用
  `.github/ci-known-flaky-tests.json` 剔除环境红；核心集合内仍有失败 ⇒ 红。

退出码
------
0  核心集合定义完整、core job 跑完了（absolute 模式下且核心无失败）
1  定义里的 job 缺失 / core job 没跑完 / 核心套件文件缺失 /
   absolute 模式下核心集合内仍有失败
2  定义文件非法、参数非法、gh 调用失败（fail-closed）
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
# 复用工具侧的输入校验与 gh 适配（两者都只依赖标准库）。
sys.path.insert(0, str(_REPO_ROOT / "backend"))

from app.utils.ci_flakes import (
    FlakeEntry,
    applyFlakeExemptions,
    defaultWhitelistPath,
    loadFlakeWhitelist,
)
from app.utils.ci_gh import fetchJobPayloads, validateRepo, validateRunId
from app.utils.ci_judge import JobAssessment, collectRunFromGithub
from app.utils.ci_text import sanitizeForReport

# 闸门自身的 job 会被 GitHub 挂到被裁决的 run 的 job 列表里。
# 它不是 CI job，也不在定义里；报告时单独提示，不参与「缺失」判定。
GATE_JOB_NAME = "merge-gate / failure-set-diff"

_TRUSTED_CONCLUSIONS = frozenset({"success", "failure"})
_MODE_NET_NEW = "no-net-new-red-against-baseline"
_MODE_ABSOLUTE = "absolute"
_ALLOWED_MODES = frozenset({_MODE_NET_NEW, _MODE_ABSOLUTE})
_EXIT_OK = 0
_EXIT_FAIL = 1
_EXIT_ERROR = 2


class CoreSetError(RuntimeError):
    """核心集合定义非法 / 参数非法 / 拉取失败（fail-closed ⇒ 退出码 2）。"""


@dataclass(frozen=True)
class CoreJob:
    name: str
    core: bool
    scope: str


@dataclass(frozen=True)
class CoreSet:
    version: int
    zeroRedMode: str
    jobs: tuple[CoreJob, ...]
    coreIntegrationTests: tuple[str, ...]


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise CoreSetError(message)


def _parseJob(raw: object, index: int) -> CoreJob:
    _require(isinstance(raw, dict), f"jobs[{index}] 不是对象")
    name = raw.get("name")
    _require(isinstance(name, str) and bool(name.strip()), f"jobs[{index}] 缺少 name")
    core = raw.get("core")
    _require(isinstance(core, bool), f"jobs[{index}] 的 core 必须是布尔值")
    scope = raw.get("scope", "whole-job")
    _require(isinstance(scope, str) and bool(scope.strip()), f"jobs[{index}] 的 scope 非法")
    return CoreJob(name=name.strip(), core=core, scope=scope.strip())


def _parseTestPath(raw: object, index: int) -> str:
    _require(isinstance(raw, str) and bool(raw.strip()), f"coreIntegrationTests[{index}] 非法")
    path = raw.strip()
    _require(path.endswith(".py"), f"coreIntegrationTests[{index}] 必须以 .py 结尾：{path}")
    _require(not path.startswith("/") and ".." not in path.split("/"), f"coreIntegrationTests[{index}] 必须是仓库相对路径：{path}")
    _require(path.startswith("app/tests/integration/"), f"coreIntegrationTests[{index}] 必须位于 app/tests/integration/：{path}")
    return path


def loadCoreSet(path: Path) -> CoreSet:
    """读 + 校验核心集合定义；任何异常形态都抛 `CoreSetError`（fail-closed）。"""
    if not path.is_file():
        raise CoreSetError(f"核心集合定义不存在：{path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise CoreSetError(f"核心集合定义读不到或不是合法 JSON：{path}：{error}") from error
    _require(isinstance(payload, dict), "核心集合定义顶层必须是对象")

    version = payload.get("version")
    _require(isinstance(version, int) and version >= 1, "version 必须是正整数")

    policy = payload.get("policy")
    _require(isinstance(policy, dict), "policy 必须是对象")
    zeroRedMode = policy.get("zeroRedMode")
    _require(
        isinstance(zeroRedMode, str) and zeroRedMode in _ALLOWED_MODES,
        f"policy.zeroRedMode 必须是 {sorted(_ALLOWED_MODES)} 之一：{zeroRedMode!r}",
    )

    rawJobs = payload.get("jobs")
    _require(isinstance(rawJobs, list) and bool(rawJobs), "jobs 必须是非空数组")
    jobs = tuple(_parseJob(raw, index) for index, raw in enumerate(rawJobs))
    jobNames = [job.name for job in jobs]
    _require(len(jobNames) == len(set(jobNames)), f"jobs 里有重复的 name：{jobNames}")

    rawTests = payload.get("coreIntegrationTests")
    _require(isinstance(rawTests, list), "coreIntegrationTests 必须是数组")
    coreTests = tuple(_parseTestPath(raw, index) for index, raw in enumerate(rawTests))
    _require(len(coreTests) == len(set(coreTests)), "coreIntegrationTests 里有重复路径")

    _require(any(job.core for job in jobs), "核心集合为空（一个 core job 都没有）")
    return CoreSet(
        version=version,
        zeroRedMode=zeroRedMode,
        jobs=jobs,
        coreIntegrationTests=coreTests,
    )


def _jobConclusions(rawJobs: list[dict]) -> dict[str, str]:
    """把 gh 的 job payload 变成 `job 名 → conclusion`（同名 job 只可能来自重试）。"""
    conclusions: dict[str, str] = {}
    for item in rawJobs:
        name = str(item.get("name") or "")
        if not name:
            continue
        # 同一 run 里若出现同名 job（矩阵重试/重新运行），任一份跑完就算跑完。
        conclusion = str(item.get("conclusion") or "")
        if conclusions.get(name) in _TRUSTED_CONCLUSIONS:
            continue
        conclusions[name] = conclusion
    return conclusions


def checkCoreSet(coreSet: CoreSet, conclusions: dict[str, str]) -> list[str]:
    """返回失败原因列表（空 = 通过）。"""
    failures: list[str] = []

    for job in coreSet.jobs:
        conclusion = conclusions.get(job.name)
        if conclusion is None:
            failures.append(f"定义里的 job 缺失：{job.name}")
            continue
        if not job.core:
            continue
        if conclusion not in _TRUSTED_CONCLUSIONS:
            failures.append(
                f"核心 job 没跑完：{job.name}（conclusion={conclusion or 'null'}）"
                " ⇒ 核心集合的红绿不可判定"
            )

    for relativePath in coreSet.coreIntegrationTests:
        if not (_REPO_ROOT / "backend" / relativePath).is_file():
            failures.append(f"核心集成套件缺失：backend/{relativePath}")

    # 新出现的 CI job 必须先在定义里分类（核心 / 非核心）——否则它会静默逃出核心集合。
    extra = sorted(
        set(conclusions)
        - {job.name for job in coreSet.jobs}
        - {GATE_JOB_NAME}
    )
    if extra:
        failures.append(
            f"定义里没有分类的 CI job（请更新 .github/ci-core-test-set.json）：{extra}"
        )

    return failures


def _coreFailureIdsFromAssessments(
    coreSet: CoreSet,
    assessments: tuple[JobAssessment, ...],
    entries: tuple[FlakeEntry, ...],
) -> tuple[str, ...]:
    """从逐 job 判定里挑出「核心集合内」的失败（纯逻辑，可单测）。

    核心范围与定义一致：
    - `core: true` 的 job ⇒ 该 job 的全部失败都属核心；
    - `core: false` 的 integration 分片 ⇒ 只认 `coreIntegrationTests` 里的文件。
    最后按白名单剔除环境红（对称豁免接口：base 为空，只关心本次 run）。
    """
    coreJobNames = {job.name for job in coreSet.jobs if job.core}
    nonCoreJobNames = {job.name for job in coreSet.jobs if not job.core}
    coreTestPaths = frozenset(coreSet.coreIntegrationTests)

    rawCore: set[str] = set()
    for item in assessments:
        if not item.isUsable:
            continue  # 不可用 job 已由 checkCoreSet 判「没跑完」
        if item.job.name in coreJobNames:
            rawCore.update(item.failureIds)
        elif item.job.name in nonCoreJobNames:
            rawCore.update(
                failureId
                for failureId in item.failureIds
                if failureId.split("::", 1)[0] in coreTestPaths
            )

    outcome = applyFlakeExemptions(
        frozenset(),
        frozenset(rawCore),
        entries,
        changedFiles=None,
    )
    return tuple(sorted(outcome.prFailures))


def _absoluteCoreFailures(
    coreSet: CoreSet,
    repo: str,
    runId: str,
) -> tuple[str, ...]:
    """absolute 模式：核心集合内、剔除白名单环境红之后仍失败的用例。

    只在 `zeroRedMode == "absolute"` 时调用（当前默认模式不拉日志）。
    """
    try:
        entries = loadFlakeWhitelist(defaultWhitelistPath())
    except Exception as error:  # 判据读不出来 ⇒ 失败关闭
        raise CoreSetError(f"白名单读不到（失败关闭）：{error}") from error

    _, assessments = collectRunFromGithub(repo, runId)
    return _coreFailureIdsFromAssessments(coreSet, assessments, entries)


def _renderReport(
    coreSet: CoreSet,
    coreSetPath: str,
    runId: str,
    conclusions: dict[str, str],
    failures: list[str],
) -> str:
    lines = [
        f"核心测试集合检查（run {sanitizeForReport(runId)}）",
        f"- 定义：{sanitizeForReport(coreSetPath)} v{coreSet.version}",
        f"- 判定模式：{coreSet.zeroRedMode}",
    ]
    if coreSet.zeroRedMode == _MODE_NET_NEW:
        lines.extend(
            [
                "  （净新增失败由 failure-set-diff 拦截；本检查只保证核心 job /",
                "   核心套件没有缺失、核心 job 跑完了）",
            ]
        )
    else:
        lines.append("  （核心集合内任何失败 ⇒ 红；白名单环境红除外）")
    lines.extend(
        [
            "",
            "核心 job：",
        ]
    )
    for job in coreSet.jobs:
        if not job.core:
            continue
        conclusion = conclusions.get(job.name, "<缺失>")
        lines.append(f"  - {sanitizeForReport(job.name)}: {sanitizeForReport(conclusion)}")
    lines.append("非核心 job（仅下列集成套件属核心）：")
    for job in coreSet.jobs:
        if job.core:
            continue
        conclusion = conclusions.get(job.name, "<缺失>")
        lines.append(f"  - {sanitizeForReport(job.name)}: {sanitizeForReport(conclusion)}")

    lines.append("")
    lines.append(f"核心集成套件：声明 {len(coreSet.coreIntegrationTests)} 个文件")
    extra = sorted(set(conclusions) - {job.name for job in coreSet.jobs} - {GATE_JOB_NAME})
    if extra:
        sanitizedExtra = [sanitizeForReport(name) for name in extra]
        lines.append(f"额外 job（未在定义中分类，仅提示）：{sanitizedExtra}")
    lines.append("")
    lines.append("结果：" + ("OK" if not failures else "FAILED"))
    for failure in failures:
        # ⚠️ absolute 模式的 `failureId` 来自 pytest 日志（PR 作者可控）
        # ⇒ 与 `ci_report` 同一纪律：进报告前必须净化，否则可用 ANSI/OSC
        # 转义序列改写/擦除 check 摘要里的结论行。
        lines.append(f"  - {sanitizeForReport(failure)}")
    return "\n".join(lines)


def _parseArgs(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="check_core_test_set.py",
        description="校验核心测试集合定义在 CI run 里没有被静默缩小",
    )
    parser.add_argument("--repo", required=True, help="仓库 slug，例如 sunql/QA")
    parser.add_argument("--run", required=True, help="被裁决的 CI run id")
    parser.add_argument(
        "--core-set",
        default=str(_REPO_ROOT / ".github" / "ci-core-test-set.json"),
        help="核心集合定义文件",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parseArgs(argv)
    invalidReason = validateRepo(args.repo) or validateRunId(args.run)
    if invalidReason is not None:
        print(f"错误：{invalidReason}", file=sys.stderr)
        return _EXIT_ERROR

    try:
        coreSet = loadCoreSet(Path(args.core_set))
        rawJobs = fetchJobPayloads(args.repo, args.run)
        conclusions = _jobConclusions(rawJobs)
        failures = checkCoreSet(coreSet, conclusions)
        if coreSet.zeroRedMode == _MODE_ABSOLUTE and not failures:
            # 只有覆盖完整、核心 job 跑完了才判「核心失败」——
            # 否则失败集合本身不可信（不可用 job 的失败集合是空的）。
            coreFailureIds = _absoluteCoreFailures(coreSet, args.repo, args.run)
            failures.extend(f"核心集合失败：{failureId}" for failureId in coreFailureIds)
    except CoreSetError as error:
        print(f"错误：{sanitizeForReport(str(error))}", file=sys.stderr)
        return _EXIT_ERROR
    except Exception as error:  # noqa: BLE001 —— 拉取失败 = 判不出来 = fail-closed
        print(f"错误：拉取 CI 数据失败：{sanitizeForReport(str(error))}", file=sys.stderr)
        return _EXIT_ERROR

    print(_renderReport(coreSet, args.core_set, args.run, conclusions, failures))
    return _EXIT_OK if not failures else _EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main())
