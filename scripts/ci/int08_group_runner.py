#!/usr/bin/env python3
"""INT-08 四组分组编排器（V1.5.2 · R20.T03）。

INT-08.C04 需要 ABCD / DCBA / BADC × 4 组 = 12 份分组记录；仓库此前只有
四组环境守卫（``b03_experiment_guard.py``）、矩阵模板与 1 轮真实记录，
**没有产出 12 份记录的编排器**。本脚本只补最小实现：

1. 生成 3 顺序（ABCD、DCBA、BADC）× 4 组（A/B/C/D）= 12 个运行位；
2. 跑前复用 ``b03_experiment_guard`` 校验四组环境：缺组、共享实例、
   开关不符、依赖/镜像指纹不一致直接拒绝（不启动任何命令）；
3. 逐组逐片调用现有分片/CI 命令（默认按 ``ci.yml`` integration 分片算法：
   排序后下标 mod 4，pytest 参数与 CI 一致），记录计时、最慢片、环境指纹、
   退出码到 ``group-matrix.csv`` 行；不混历史数据（输出目录已存在记录则拒绝）；
4. 校验 12 份记录时复用 ``b03_experiment_guard`` 的矩阵与冻结三轮校验
   （缺组、缺轮、混 SHA、共享实例、未完成、缺片一律拒绝；缺轮拒绝直接走
   ``validateFrozenRounds``），并核对同一组三轮环境指纹一致。

数据模型与校验在 ``int08_group_matrix.py``；本文件负责环境装载、
子进程执行、``run``/``plan``/``validate`` CLI。不修改守卫口径、CI 配置、
分片算法或测试门槛；只用标准库。
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import json
import os
import shlex
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

#: 子进程环境会剥离这些目标变量，防止调度器父进程的残留值串入四组。
ISOLATION_ENV_VARS = frozenset(
    {
        "TEST_DATABASE_URL",
        "DATABASE_URL",
        "TEST_NEO4J_URI",
        "MILVUS_URI",
        "MILVUS_DB_NAME",
        "MILVUS_TEST_DB_NAME",
        "QA_TEST_PG_RESET",
        "WIKI_BATCH_VECTOR_DELETE_ENABLED",
        "WIKI_VECTOR_SYNC_ENABLED",
        "B03_IMAGE_DIGEST",
        "B03_ALLOWED_MILVUS_PORTS",
        "B03_ALLOW_REMOTE_SERVICES",
        "QA_TEST_DB_ALLOW_REMOTE",
    }
)

import b03_experiment_guard as guard  # noqa: E402
from int08_group_matrix import (  # noqa: E402
    BACKEND_DIR_NAME,
    DEFAULT_TIMEOUT_SECONDS,
    GROUP_MATRIX_COLUMNS,
    GROUP_ORDER,
    MATRIX_FILE_NAME,
    ORDERS,
    CommandRunner,
    GroupRunnerError,
    RunSpec,
    ShardRun,
    _appendRow,
    _buildRow,
    buildPlan,
    buildShardFiles,
    collectIntegrationTests,
    readGroupMatrix,
    shardManifestSha256,
    validateGroupRows,
)

__all__ = [
    "GroupRunnerError",
    "RunSpec",
    "ShardRun",
    "buildPlan",
    "buildShardFiles",
    "collectIntegrationTests",
    "loadGroupEnvs",
    "main",
    "readGroupMatrix",
    "resolveGroupMatrix",
    "runGroupMatrix",
    "shardManifestSha256",
    "validateGroupRows",
]

def loadGroupEnvs(path: Path | str) -> dict[str, dict[str, str]]:
    """读取四组环境配置（JSON：``{组: {变量: 值}}`` 或 ``{"groups": {...}}``）。"""
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GroupRunnerError(f"拒绝：无法读取环境配置（{type(exc).__name__}）") from exc
    entries = payload.get("groups") if isinstance(payload, dict) and "groups" in payload else payload
    if not isinstance(entries, dict):
        raise GroupRunnerError("拒绝：环境配置必须是 {组: {变量: 值}} 对象")
    result: dict[str, dict[str, str]] = {}
    for group, env in entries.items():
        if not isinstance(group, str) or not isinstance(env, dict):
            raise GroupRunnerError("拒绝：环境配置格式错误")
        cleaned: dict[str, str] = {}
        for key, value in env.items():
            if not isinstance(key, str) or not isinstance(value, (str, int, float, bool)):
                raise GroupRunnerError("拒绝：环境变量值必须是标量")
            cleaned[key] = str(value)
        result[group] = cleaned
    return result


def resolveGroupMatrix(
    envs: Mapping[str, Mapping[str, str]]
) -> dict[str, guard.ResolvedEnv]:
    """复用守卫校验四组环境：缺组 / 共享实例 / 开关或指纹不符直接拒绝。"""
    unknown = sorted(set(envs) - set(GROUP_ORDER))
    if unknown:
        raise GroupRunnerError(f"拒绝：未知实验组 {','.join(unknown)}（只支持 A/B/C/D）")
    missing = [group for group in GROUP_ORDER if group not in envs]
    if missing:
        raise GroupRunnerError(
            f"拒绝：四组矩阵必须恰好包含 A、B、C、D 各一组，缺组：{','.join(missing)}"
        )
    resolved: dict[str, guard.ResolvedEnv] = {}
    for group in GROUP_ORDER:
        try:
            resolved[group] = guard.resolveGroupEnv(group, envs[group])
        except guard.ExperimentGuardError as exc:
            raise GroupRunnerError(str(exc)) from exc
    try:
        guard.validateMatrix([resolved[group] for group in GROUP_ORDER])
    except guard.ExperimentGuardError as exc:
        raise GroupRunnerError(str(exc)) from exc
    return resolved


def _effectiveEnv(
    groupEnv: Mapping[str, str], resolved: guard.ResolvedEnv
) -> dict[str, str]:
    """以守卫校验后的有效开关覆盖环境，避免继承到相反的外部开关。"""
    effective = {str(key): str(value) for key, value in groupEnv.items()}
    effective["QA_TEST_PG_RESET"] = resolved.pgResetMode
    effective["WIKI_BATCH_VECTOR_DELETE_ENABLED"] = (
        "true" if resolved.wikiBatchEnabled else "false"
    )
    effective["WIKI_VECTOR_SYNC_ENABLED"] = "true"
    return effective


def _renderCommand(
    pythonExecutable: str,
    commandTemplate: str | None,
    spec: RunSpec,
    shard: int,
    files: tuple[str, ...],
) -> list[str]:
    if commandTemplate:
        filesArg = " ".join(shlex.quote(name) for name in files)
        try:
            rendered = commandTemplate.format(
                shard=shard,
                group=spec.group,
                round=spec.round,
                order=spec.order,
                position=spec.position,
                files=filesArg,
                python=pythonExecutable,
            )
            return shlex.split(rendered)
        except (KeyError, IndexError, ValueError) as exc:
            raise GroupRunnerError(
                f"拒绝：命令模板格式错误（{type(exc).__name__}）"
            ) from exc
    return [
        pythonExecutable,
        "-m",
        "pytest",
        *files,
        "-q",
        "-p",
        "no:randomly",
        "-p",
        "ci_phase_times",
        "--durations=50",
        "--durations-min=1",
    ]


def _prepareSubprocessEnv(
    env: Mapping[str, str], backendDir: Path, workDir: Path, shard: int
) -> dict[str, str]:
    mergedEnv = {
        key: value
        for key, value in os.environ.items()
        if key not in ISOLATION_ENV_VARS
    }
    mergedEnv.update({str(k): str(v) for k, v in env.items()})
    mergedEnv["QA_PHASE_LOG"] = str(workDir / "phases.jsonl")
    mergedEnv["QA_OPS_LOG"] = str(workDir / "operations.jsonl")
    mergedEnv["QA_SESSION_LOG"] = str(workDir / "session.json")
    mergedEnv["QA_SHARD_INDEX"] = str(shard)
    existingPath = mergedEnv.get("PYTHONPATH", "")
    mergedEnv["PYTHONPATH"] = str(backendDir) + (
        os.pathsep + existingPath if existingPath else ""
    )
    return mergedEnv


def _executeSubprocess(
    argv: Sequence[str],
    backendDir: Path,
    mergedEnv: Mapping[str, str],
    logPath: Path,
    shard: int,
    timeoutSeconds: float,
) -> ShardRun:
    timeout = timeoutSeconds if timeoutSeconds and timeoutSeconds > 0 else None
    started = time.monotonic()
    try:
        with logPath.open("w", encoding="utf-8") as logHandle:
            completed = subprocess.run(
                list(argv),
                cwd=backendDir,
                env=dict(mergedEnv),
                stdout=logHandle,
                stderr=subprocess.STDOUT,
                timeout=timeout,
                check=False,
            )
        return ShardRun(
            shard=shard,
            seconds=time.monotonic() - started,
            exitCode=completed.returncode,
            complete=True,
        )
    except subprocess.TimeoutExpired:
        return ShardRun(
            shard=shard, seconds=time.monotonic() - started, exitCode=124, complete=False
        )
    except OSError as exc:
        with contextlib.suppress(OSError):
            logPath.write_text(f"启动失败：{type(exc).__name__}\n", encoding="utf-8")
        return ShardRun(
            shard=shard, seconds=time.monotonic() - started, exitCode=127, complete=False
        )


def _buildDefaultRunner(
    repoRoot: Path,
    commandTemplate: str | None,
    pythonPath: str | None,
    timeoutSeconds: float,
) -> CommandRunner:
    """默认执行器：按 CI 同款 pytest 参数调用；也支持自定义命令模板。"""
    backendDir = (repoRoot / BACKEND_DIR_NAME).resolve()
    if pythonPath and ("/" in pythonPath or os.sep in pythonPath):
        pythonExecutable = str(Path(pythonPath).resolve())
    else:
        pythonExecutable = pythonPath or sys.executable

    def run(
        spec: RunSpec,
        shard: int,
        files: tuple[str, ...],
        env: Mapping[str, str],
        workDir: Path,
    ) -> ShardRun:
        workDir = workDir.resolve()
        workDir.mkdir(parents=True, exist_ok=True)
        argv = _renderCommand(pythonExecutable, commandTemplate, spec, shard, files)
        mergedEnv = _prepareSubprocessEnv(env, backendDir, workDir, shard)
        return _executeSubprocess(
            argv, backendDir, mergedEnv, workDir / f"shard-{shard}.log", shard, timeoutSeconds
        )

    return run


def _runOneSpec(
    spec: RunSpec,
    resolved: guard.ResolvedEnv,
    groupEnv: Mapping[str, str],
    shards: Mapping[int, tuple[str, ...]],
    effectiveRunner: CommandRunner,
    outputDir: Path,
    snapshotSet: str,
    sha: str,
    manifestSha256: str,
) -> dict[str, str]:
    execEnv = _effectiveEnv(groupEnv, resolved)
    shardDir = outputDir / f"round{spec.round}" / spec.group
    wallStart = time.monotonic()
    shardRuns: list[ShardRun] = []
    for shard in sorted(shards):
        result = effectiveRunner(spec, shard, shards[shard], dict(execEnv), shardDir)
        if not isinstance(result, ShardRun):
            raise GroupRunnerError("拒绝：执行器必须返回 ShardRun")
        shardRuns.append(result)
    wallSeconds = time.monotonic() - wallStart
    return _buildRow(
        snapshotSet,
        spec,
        resolved,
        sha,
        manifestSha256,
        len(shards),
        shardRuns,
        wallSeconds,
    )


def _rejectExistingMatrix(outputDir: Path) -> Path:
    matrixPath = outputDir / MATRIX_FILE_NAME
    if matrixPath.exists() and matrixPath.stat().st_size > 0:
        raise GroupRunnerError(
            f"拒绝：输出目录已存在分组记录 {matrixPath}（不混历史数据，拒绝覆盖）"
        )
    return matrixPath


def _writeMatrixHeader(outputDir: Path, matrixPath: Path) -> None:
    outputDir.mkdir(parents=True, exist_ok=True)
    with matrixPath.open("w", encoding="utf-8", newline="") as handle:
        csv.DictWriter(handle, fieldnames=list(GROUP_MATRIX_COLUMNS)).writeheader()


def _executePlan(
    plan: Sequence[RunSpec],
    envs: Mapping[str, Mapping[str, str]],
    resolved: Mapping[str, guard.ResolvedEnv],
    shards: Mapping[int, tuple[str, ...]],
    effectiveRunner: CommandRunner,
    outputDir: Path,
    matrixPath: Path,
    snapshotSet: str,
    sha: str,
    manifestSha256: str,
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for spec in plan:
        row = _runOneSpec(
            spec,
            resolved[spec.group],
            envs[spec.group],
            shards,
            effectiveRunner,
            outputDir,
            snapshotSet,
            sha,
            manifestSha256,
        )
        rows.append(row)
        _appendRow(matrixPath, row)
    return rows


def runGroupMatrix(
    *,
    repoRoot: Path | str,
    envs: Mapping[str, Mapping[str, str]],
    sha: str,
    outDir: Path | str,
    runner: CommandRunner | None = None,
    snapshotSet: str = "four-group-run",
    commandTemplate: str | None = None,
    pythonPath: str | None = None,
    shardCount: int | None = None,
    timeoutSeconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """按 3 顺序 × 4 组执行并逐行写 ``group-matrix.csv``。

    先校验四组环境（共享/缺组/开关不符直接拒，不启动任何命令），
    再拒绝覆盖已存在的分组记录（不混历史数据）。
    """
    cleanSha = sha.strip()
    if not cleanSha:
        raise GroupRunnerError("拒绝：缺少候选 SHA")
    root = Path(repoRoot).resolve()
    resolved = resolveGroupMatrix(envs)
    outputDir = Path(outDir).resolve()
    matrixPath = _rejectExistingMatrix(outputDir)
    files = collectIntegrationTests(root)
    shards = buildShardFiles(files, shardCount)
    manifestSha256 = shardManifestSha256(files)
    effectiveRunner = runner or _buildDefaultRunner(
        root, commandTemplate, pythonPath, timeoutSeconds
    )
    _writeMatrixHeader(outputDir, matrixPath)
    rows = _executePlan(
        buildPlan(),
        envs,
        resolved,
        shards,
        effectiveRunner,
        outputDir,
        matrixPath,
        snapshotSet,
        cleanSha,
        manifestSha256,
    )

    report = validateGroupRows(rows)
    report["matrixPath"] = str(matrixPath)
    report["rows"] = rows
    report["shardCount"] = len(shards)
    return report


def _emit(payload: Any, asJson: bool) -> None:
    if asJson:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(payload, ensure_ascii=False))


def _buildParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="INT-08 四组分组编排器（R20）")
    sub = parser.add_subparsers(dest="command", required=True)

    planCmd = sub.add_parser("plan", help="输出 3 顺序 × 4 组 = 12 个运行位")
    planCmd.add_argument("--json", action="store_true")

    runCmd = sub.add_parser("run", help="按 3 顺序 × 4 组执行并写分组记录")
    runCmd.add_argument("--env-file", required=True)
    runCmd.add_argument("--out", required=True)
    runCmd.add_argument("--sha", required=True)
    runCmd.add_argument(
        "--repo-root", default=str(Path(__file__).resolve().parents[2])
    )
    runCmd.add_argument("--python", default=None)
    # dest 不能叫 command：子命令解析器已经用 dest="command" 存 "run"。
    runCmd.add_argument("--command", dest="commandTemplate", default=None)
    runCmd.add_argument("--snapshot-set", default="four-group-run")
    runCmd.add_argument("--timeout-seconds", type=float, default=DEFAULT_TIMEOUT_SECONDS)
    runCmd.add_argument("--json", action="store_true")

    validateCmd = sub.add_parser("validate", help="校验 12 份分组记录")
    validateCmd.add_argument("--matrix", required=True)
    validateCmd.add_argument("--json", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _buildParser().parse_args(argv)
    try:
        if args.command == "plan":
            plan = [
                {
                    "round": spec.round,
                    "order": spec.order,
                    "group": spec.group,
                    "position": spec.position,
                }
                for spec in buildPlan()
            ]
            _emit({"orders": list(ORDERS), "count": len(plan), "runs": plan}, args.json)
            return 0
        if args.command == "run":
            envs = loadGroupEnvs(args.env_file)
            report = runGroupMatrix(
                repoRoot=Path(args.repo_root),
                envs=envs,
                sha=args.sha,
                outDir=Path(args.out),
                snapshotSet=args.snapshot_set,
                commandTemplate=args.commandTemplate,
                pythonPath=args.python,
                timeoutSeconds=args.timeout_seconds,
            )
            _emit(report, args.json)
            return 0 if not report.get("failedRuns") else 1
        if args.command == "validate":
            rows = readGroupMatrix(Path(args.matrix))
            _emit(validateGroupRows(rows), args.json)
            return 0
    except (GroupRunnerError, OSError, UnicodeDecodeError, csv.Error, json.JSONDecodeError) as exc:
        message = str(exc)
        print(message if message.startswith("拒绝") else f"拒绝：{message}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
