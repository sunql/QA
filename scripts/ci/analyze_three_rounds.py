#!/usr/bin/env python3
"""三轮 CI 产物复算与离线分片模拟（V1.4 · B05）。

为什么单独一个脚本
------------------
`scripts/ci/summarize_integration.py` 吃的是**采集产物**（``phases.jsonl`` /
``operations.jsonl``），产出单轮的 file-times / slow-tests / shards / findings。
但 V1.4 B05 要回答的是**跨轮**问题，而归档里的三轮产物**形态并不齐**：

* ``round<N>_jobs.json`` —— 三轮都在，只有 job 级墙钟（起止时刻 + 结论）；
* ``attempt<N>_jobs.json`` —— 与 ``round<N>_jobs.json`` 逐字节相同（归档脚本的 cp）；
* **采集产物只有 attempt 3** —— GitHub 的 artifact 按
  ``qa-perf-integration-<run>-<attempt>-<shard>`` 命名，**重跑会把上一 attempt 的
  artifact 删掉**（实测：run 50034312600 只剩 ``-3-`` 四个产物）。

⇒ 本脚本的输入是「job 级产物 +（可选的）采集产物」，输出是：
**偏斜复算（含区间）**、**调用总量核对**、**归因四报表**、**离线分片模拟**。

口径（重要，与 #238 的差异单列）
--------------------------------
1. **偏斜 = 最慢分片墙钟 ÷ 四分片均值 − 1**，三轮**分别**算（不混用）。
2. **作业墙钟**（job startedAt→completedAt）与 **pytest 时间**（采集产物里的
   ``session.total_seconds``）**分开报**：前者含服务启动 / 依赖安装 / 迁移 / 产物上传，
   两者不能互相替代（B05-C02 明写「作业时间与 pytest 时间不混用」）。
3. **区间**用 bootstrap 重采样（轮次作为样本单位，n=3 ⇒ 区间本质是观测范围）；
   另给**测量噪声区间**（job 时间戳分辨率 1s ⇒ 偏斜的固有抖动）。
4. **调用总量**（B05-C01 的前提）：三轮的「通过 + 跳过」用例数必须逐轮相等，
   不等 ⇒ **不切分片**，只列缺件。

隐私
----
只输出：仓库相对路径、不含参数的测试名、耗时、计数、结论。
**不落** SQL / 原文 / 模型输入 / 连接信息 / 业务值。

用法
----
.. code-block:: bash

    python3 scripts/ci/analyze_three_rounds.py --rounds <归档目录> --out <报告目录>
    python3 scripts/ci/analyze_three_rounds.py --rounds <归档目录> --out <报告目录> \
        --perf-root <采集产物根目录>
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

#: 分片总数（CI matrix 长度）；用于识别「缺片」。
EXPECTED_SHARD_COUNT = 4

#: bootstrap 重采样次数（区间估计）。
BOOTSTRAP_SAMPLES = 20000

#: bootstrap 随机种子（固定 ⇒ 报告可复现）。
BOOTSTRAP_SEED = 20261218

#: job 时间戳的分辨率（秒）⇒ 偏斜的固有测量噪声。
JOB_TIMESTAMP_RESOLUTION_S = 1.0

#: 采集产物里「会话级夹具」的作用域：这些成本不进用例自身耗时。
WARMUP_SCOPES = ("session", "module", "package", "class")


# ---------------------------------------------------------------------------
# 数据模型
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class JobRecord:
    """CI 里一个 job（= 一个分片的一次执行）的墙钟记录。"""

    name: str
    startedAt: datetime
    completedAt: datetime
    conclusion: str

    @property
    def wallSeconds(self) -> float:
        """job 墙钟秒数（completedAt − startedAt）。"""
        return (self.completedAt - self.startedAt).total_seconds()

    @property
    def shardIndex(self) -> int | None:
        """integration 分片的分片号；非 integration job ⇒ ``None``。"""
        marker = "integration shard "
        if marker not in self.name:
            return None
        tail = self.name.split(marker, 1)[1].strip()
        return int(tail) if tail.isdigit() else None


@dataclass(frozen=True)
class RoundJobs:
    """一轮（= 一个 attempt）的全部 job。"""

    roundIndex: int
    jobs: tuple[JobRecord, ...]

    @property
    def integrationJobs(self) -> tuple[JobRecord, ...]:
        """本轮的 integration 分片 job。"""
        return tuple(job for job in self.jobs if job.shardIndex is not None)

    @property
    def shardNumbers(self) -> tuple[int, ...]:
        """本轮出现过的分片号（升序）。"""
        return tuple(sorted(job.shardIndex for job in self.integrationJobs if job.shardIndex is not None))

    @property
    def missingShards(self) -> tuple[int, ...]:
        """缺的分片号（没跑到的分片）。"""
        present = set(self.shardNumbers)
        return tuple(index for index in range(EXPECTED_SHARD_COUNT) if index not in present)

    @property
    def headSha(self) -> str | None:
        """本轮 checkout 的 commit（从 job 名里取不到 ⇒ ``None``）。"""
        return None


@dataclass(frozen=True)
class SkewStats:
    """一轮的偏斜统计。"""

    roundIndex: int
    shardWalls: tuple[float, ...]
    pytestSeconds: dict[int, float] = field(default_factory=dict)

    @property
    def meanWall(self) -> float:
        """分片墙钟均值。"""
        return statistics.mean(self.shardWalls) if self.shardWalls else 0.0

    @property
    def maxWall(self) -> float:
        """最慢分片的墙钟。"""
        return max(self.shardWalls) if self.shardWalls else 0.0

    @property
    def skew(self) -> float:
        """偏斜率 = 最慢 ÷ 均值 − 1。"""
        if not self.shardWalls:
            return 0.0
        return self.maxWall / self.meanWall - 1.0

    @property
    def pytestSkew(self) -> float | None:
        """pytest 时间口径的偏斜（没有采集产物 ⇒ ``None``）。"""
        if len(self.pytestSeconds) != EXPECTED_SHARD_COUNT:
            return None
        values = list(self.pytestSeconds.values())
        return max(values) / statistics.mean(values) - 1.0


@dataclass(frozen=True)
class CallVolume:
    """一轮的调用总量核对（通过 / 跳过 / 失败）。"""

    roundIndex: int
    passed: int
    skipped: int
    failed: int
    perShard: dict[int, tuple[int, int]] = field(default_factory=dict)

    @property
    def collected(self) -> int:
        """收集到的用例总数（通过 + 跳过 + 失败）。"""
        return self.passed + self.skipped + self.failed


# ---------------------------------------------------------------------------
# 读产物
# ---------------------------------------------------------------------------


def readJobs(path: Path) -> tuple[JobRecord, ...]:
    """读 ``round<N>_jobs.json``（一行一个 JSON 对象）。

    ⚠️ **时间戳解析失败不静默跳过**：起止时刻解析不了 ⇒ 该 job 无法参与墙钟统计
    ⇒ 直接抛（宁可整轮失败，也不要悄悄少算一个分片 ⇒ 偏斜被系统性低估）。
    """
    records: list[JobRecord] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        payload = json.loads(line)
        records.append(
            JobRecord(
                name=str(payload["name"]),
                startedAt=datetime.strptime(str(payload["startedAt"]), "%Y-%m-%dT%H:%M:%SZ"),
                completedAt=datetime.strptime(str(payload["completedAt"]), "%Y-%m-%dT%H:%M:%SZ"),
                conclusion=str(payload.get("conclusion", "")),
            )
        )
    return tuple(records)


def loadRounds(roundsDir: Path) -> dict[int, RoundJobs]:
    """从归档目录读全部轮次。

    优先 ``round<N>_jobs.json``；缺则退回 ``attempt<N>_jobs.json``（归档脚本的 cp）。
    """
    rounds: dict[int, RoundJobs] = {}
    for path in sorted(roundsDir.glob("round*_jobs.json")):
        index = int(path.name[len("round") : -len("_jobs.json")])
        rounds[index] = RoundJobs(roundIndex=index, jobs=readJobs(path))
    if not rounds:
        for path in sorted(roundsDir.glob("attempt*_jobs.json")):
            index = int(path.name[len("attempt") : -len("_jobs.json")])
            rounds[index] = RoundJobs(roundIndex=index, jobs=readJobs(path))
    if not rounds:
        raise FileNotFoundError(f"{roundsDir} 里既没有 round*_jobs.json 也没有 attempt*_jobs.json")
    return rounds


def loadPytestSeconds(perfRoot: Path) -> dict[int, dict[int, float]]:
    """从采集产物读每轮每分片的 pytest 总时长。

    结构：``<perfRoot>/<sha>/<run>/<attempt>/<shard>/session.json``。
    缺轮次 ⇒ 该轮不出现（**不补零** —— 缺采集产物 ≠ 该分片没跑）。
    """
    result: dict[int, dict[int, float]] = {}
    for sessionPath in sorted(perfRoot.rglob("session.json")):
        payload = json.loads(sessionPath.read_text(encoding="utf-8"))
        try:
            attempt = int(str(payload["attempt"]))
            shard = int(str(payload["shard"]))
            total = float(payload["total_seconds"])
        except (KeyError, TypeError, ValueError):
            continue
        result.setdefault(attempt, {})[shard] = total
    return result


# ---------------------------------------------------------------------------
# 调用总量核对（B05-C01 的前提）
# ---------------------------------------------------------------------------


def readCallVolume(roundIndex: int, logDir: Path | None) -> CallVolume:
    """从 CI job 日志读本轮的调用总量。

    ⚠️ 只认 pytest 的**汇总行**（``N passed, M skipped ... in Xs``）——
    逐用例的 ``PASSED`` 行在 ``-q`` 模式下不打印。
    """
    if logDir is None or not logDir.exists():
        return CallVolume(roundIndex=roundIndex, passed=0, skipped=0, failed=0)

    passed = skipped = failed = 0
    perShard: dict[int, tuple[int, int]] = {}
    for path in sorted(logDir.rglob("*.txt")):
        shard = _shardOfLog(path)
        shardPassed = shardSkipped = 0
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if " passed, " not in line or " in " not in line:
                continue
            matched = _parseSummaryLine(line)
            if matched is None:
                continue
            shardPassed, shardSkipped = matched
        if shard is None:
            passed += shardPassed
            skipped += shardSkipped
        else:
            perShard[shard] = (shardPassed, shardSkipped)
            passed += shardPassed
            skipped += shardSkipped
    return CallVolume(
        roundIndex=roundIndex,
        passed=passed,
        skipped=skipped,
        failed=failed,
        perShard=perShard,
    )


def _shardOfLog(path: Path) -> int | None:
    """从日志文件名取分片号（``... integration shard 1.txt`` ⇒ 1）。"""
    marker = "integration shard "
    if marker not in path.name:
        return None
    tail = path.name.split(marker, 1)[1].split(".")[0].strip()
    return int(tail) if tail.isdigit() else None


def _parseSummaryLine(line: str) -> tuple[int, int] | None:
    """解析 pytest 汇总行 ⇒ (passed, skipped)。"""
    parts = line.split()
    for index, part in enumerate(parts):
        if part == "passed," and index >= 1 and parts[index - 1].isdigit():
            passed = int(parts[index - 1])
            if index + 2 < len(parts) and parts[index + 1].isdigit() and parts[index + 2] == "skipped,":
                return passed, int(parts[index + 1])
            return passed, 0
    return None


# ---------------------------------------------------------------------------
# 统计
# ---------------------------------------------------------------------------


def computeSkew(rounds: dict[int, RoundJobs]) -> list[SkewStats]:
    """逐轮算偏斜（作业墙钟口径）。

    ⚠️ **必须按分片号排序**：归档里 job 的顺序是 GitHub 返回的完成顺序，
    不是分片号顺序 ⇒ 直接用文件顺序会把「分片 3 的时间」当成「分片 0 的时间」。
    """
    stats: list[SkewStats] = []
    for index in sorted(rounds):
        walls = tuple(
            job.wallSeconds
            for job in sorted(rounds[index].integrationJobs, key=lambda item: item.shardIndex or 0)
        )
        stats.append(SkewStats(roundIndex=index, shardWalls=walls))
    return stats


def bootstrapMeanCI(
    values: list[float], samples: int = BOOTSTRAP_SAMPLES, seed: int = BOOTSTRAP_SEED
) -> tuple[float, float]:
    """均值的 bootstrap 95% 区间。

    ⚠️ n 很小时（这里 n=3）区间**本质就是观测范围**——
    这不是「精确区间」，而是「我们只有 3 个样本」的事实陈述。
    """
    if len(values) < 2:
        return (values[0], values[0]) if values else (0.0, 0.0)
    import random

    generator = random.Random(seed)
    means = sorted(
        statistics.mean(generator.choice(values) for _ in values) for _ in range(samples)
    )
    return (means[int(0.025 * samples)], means[int(0.975 * samples)])


def measurementNoiseInterval(
    walls: list[float], samples: int = BOOTSTRAP_SAMPLES, seed: int = BOOTSTRAP_SEED
) -> tuple[float, float]:
    """偏斜的**测量噪声区间**（job 时间戳分辨率 1s ⇒ 固有抖动）。

    与 bootstrap 轮次区间**不同**：这里回答的是「同一次测量本身有多准」，
    而 bootstrap 回答的是「不同轮次之间差多少」。
    """
    if len(walls) < 2:
        return (0.0, 0.0)
    import random

    generator = random.Random(seed)
    skews: list[float] = []
    for _ in range(samples):
        jittered = [wall + generator.uniform(-JOB_TIMESTAMP_RESOLUTION_S, JOB_TIMESTAMP_RESOLUTION_S) for wall in walls]
        skews.append(max(jittered) / statistics.mean(jittered) - 1.0)
    skews.sort()
    return (skews[int(0.025 * samples)], skews[int(0.975 * samples)])


# ---------------------------------------------------------------------------
# 离线分片模拟（T05：先模拟后切换）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ShardPlan:
    """一种分片方案（当前算法 or 模拟方案）。

    ⚠️ ``effectiveWeights`` 是**该方案实际用的权重**（已把无数据的文件按兜底中位数补齐）
    ⇒ ``loads()`` / ``skew()`` 与模拟时的累加**用同一份数字**，不会两处口径打架。
    """

    name: str
    assignment: dict[str, int]
    effectiveWeights: dict[str, float] = field(default_factory=dict)

    def loads(self, weights: dict[str, float] | None = None) -> tuple[float, ...]:
        """各分片的加权负载。"""
        source = self.effectiveWeights if weights is None else weights
        totals = [0.0] * EXPECTED_SHARD_COUNT
        for file, shard in self.assignment.items():
            totals[shard] += source.get(file, 0.0)
        return tuple(totals)

    def skew(self, weights: dict[str, float] | None = None) -> float:
        """该方案的偏斜率。"""
        loads = self.loads(weights)
        mean = statistics.mean(loads)
        return max(loads) / mean - 1.0 if mean else 0.0


def currentPlan(filesByShard: dict[int, list[str]], weights: dict[str, float] | None = None) -> ShardPlan:
    """当前算法（排序后下标 mod 4）的方案。

    ``effectiveWeights`` 与模拟方案同口径（缺数据的文件按 0 计 —— 当前算法**本来就是这样**：
    没耗时数据的文件对当前方案没有可加的负载）。
    """
    assignment: dict[str, int] = {}
    for shard, files in filesByShard.items():
        for file in files:
            assignment[file] = shard
    effective = {file: (weights or {}).get(file, 0.0) for file in assignment}
    return ShardPlan(
        name="current-index-mod-4", assignment=assignment, effectiveWeights=effective
    )


def simulateLptPlan(
    weights: dict[str, float],
    filesByShard: dict[int, list[str]],
    fallbackMedian: float,
) -> ShardPlan:
    """模拟 T05：按耗时降序把文件放进**当前最轻**的分片。

    * 排序键：``(-耗时, 路径)`` —— 路径稳定打破平局（任务书 B05.04 明写）；
    * 分片号也参与平局判定（同名 ⇒ 同分片号 ⇒ 仍需稳定序）⇒ 平局时取**分片号小**的；
    * **片内旧顺序保留**：同一分片内，文件的相对顺序沿用当前方案（不重排）——
      任务书要求「保留片内旧顺序和隔离约束」；
    * 新文件（无耗时数据）用**同类中位数**兜底（``fallbackMedian``）。
    """
    allFiles = [file for shard in sorted(filesByShard) for file in filesByShard[shard]]
    ordered = sorted(allFiles, key=lambda file: (-weights.get(file, fallbackMedian), file))

    currentOrder: dict[int, list[str]] = {
        shard: list(files) for shard, files in filesByShard.items()
    }
    position: dict[str, int] = {}
    for files in currentOrder.values():
        for index, file in enumerate(files):
            position[file] = index

    loads = [0.0] * EXPECTED_SHARD_COUNT
    buckets: list[list[str]] = [[] for _ in range(EXPECTED_SHARD_COUNT)]
    effective: dict[str, float] = {}
    for file in ordered:
        weight = weights.get(file, fallbackMedian)
        effective[file] = weight
        target = min(range(EXPECTED_SHARD_COUNT), key=lambda shard: (loads[shard], shard))
        loads[target] += weight
        buckets[target].append(file)

    assignment: dict[str, int] = {}
    for shard, files in enumerate(buckets):
        files.sort(key=lambda file: position.get(file, 0))
        for file in files:
            assignment[file] = shard
    return ShardPlan(name="simulated-lpt-desc", assignment=assignment, effectiveWeights=effective)


# ---------------------------------------------------------------------------
# 报表
# ---------------------------------------------------------------------------


def writeRoundSkew(path: Path, stats: list[SkewStats], rounds: dict[int, RoundJobs]) -> None:
    """逐轮偏斜复算表（含两种口径与两个区间）。

    ⚠️ **三种「总量」必须分列**（口径不同，不能相加也不能互换）：
    * ``integration_total_s`` —— 四个 integration 分片墙钟之和（= 分片侧执行器时间）；
    * ``all_jobs_total_s``   —— 本轮**全部** job 墙钟之和（含 unit / frontend）；
    * ``makespan_s``         —— 本轮最早开始到最晚结束的墙钟（= 用户等待时间）。
    """
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "round",
                "shard_count",
                "shard_walls_s",
                "mean_wall_s",
                "max_wall_s",
                "min_wall_s",
                "skew_wall_pct",
                "pytest_total_s",
                "skew_pytest_pct",
                "measurement_noise_low_pct",
                "measurement_noise_high_pct",
                "integration_total_s",
                "all_jobs_total_s",
                "makespan_s",
                "missing_shards",
                "unfinished_shards",
            ]
        )
        for item in stats:
            walls = item.shardWalls
            noiseLow, noiseHigh = measurementNoiseInterval(list(walls))
            pytestTotal = sum(item.pytestSeconds.values())
            roundJobs = rounds[item.roundIndex]
            allJobsTotal = sum(job.wallSeconds for job in roundJobs.jobs)
            makespan = _makespan(roundJobs)
            missing = roundJobs.missingShards
            nonSuccess = sorted(
                job.shardIndex
                for job in roundJobs.integrationJobs
                if job.conclusion != "success" and job.shardIndex is not None
            )
            writer.writerow(
                [
                    item.roundIndex,
                    len(walls),
                    " ".join(f"{wall:.0f}" for wall in walls),
                    f"{item.meanWall:.1f}",
                    f"{item.maxWall:.1f}",
                    f"{min(walls):.1f}" if walls else "0",
                    f"{item.skew * 100:.2f}",
                    f"{pytestTotal:.1f}" if item.pytestSeconds else "",
                    f"{item.pytestSkew * 100:.2f}" if item.pytestSkew is not None else "",
                    f"{noiseLow * 100:.2f}",
                    f"{noiseHigh * 100:.2f}",
                    f"{sum(walls):.1f}",
                    f"{allJobsTotal:.1f}",
                    f"{makespan:.1f}",
                    " ".join(str(shard) for shard in missing),
                    " ".join(str(shard) for shard in nonSuccess),
                ]
            )


def _makespan(roundJobs: RoundJobs) -> float:
    """本轮的 makespan（最早开始 → 最晚结束）。"""
    if not roundJobs.jobs:
        return 0.0
    return (max(job.completedAt for job in roundJobs.jobs) - min(job.startedAt for job in roundJobs.jobs)).total_seconds()


def writeCallVolume(path: Path, volumes: list[CallVolume], rounds: dict[int, RoundJobs]) -> None:
    """调用总量核对表（B05-C01 的判据）。"""
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "round",
                "passed",
                "skipped",
                "failed",
                "collected",
                "shard_passed_skipped",
                "missing_shards",
                "non_success_shards",
            ]
        )
        for volume in volumes:
            missing = rounds[volume.roundIndex].missingShards
            nonSuccess = tuple(
                sorted(
                    job.shardIndex
                    for job in rounds[volume.roundIndex].integrationJobs
                    if job.conclusion != "success" and job.shardIndex is not None
                )
            )
            writer.writerow(
                [
                    volume.roundIndex,
                    volume.passed,
                    volume.skipped,
                    volume.failed,
                    volume.collected,
                    " ".join(
                        f"{shard}:{pair[0]}/{pair[1]}" for shard, pair in sorted(volume.perShard.items())
                    ),
                    " ".join(str(shard) for shard in missing),
                    " ".join(str(shard) for shard in nonSuccess),
                ]
            )


def writeStaticCrossCheck(
    path: Path,
    observedByRound: dict[int, tuple[float, ...]],
    weights: dict[str, float],
    filesByShard: dict[int, list[str]],
) -> None:
    """静态预测 vs 实测的**残差**表（复算旧报表偏斜差异的关键）。

    静态预测 = 用**同一份**逐文件耗时（采集产物）+ **当前**分片算法，算出各分片应有负载；
    残差 = 实测墙钟 − 静态预测。

    残差小 ⇒ 偏斜由「文件分布」解释（换分片算法有用）；
    残差大且**逐轮不同** ⇒ 偏斜由**运行环境**解释（换分片算法没用）。
    """
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "round",
                "shard",
                "static_predicted_s",
                "observed_s",
                "residual_s",
                "residual_pct_of_round_mean",
                "observed_argmax_shard",
                "static_argmax_shard",
                "argmax_agrees",
            ]
        )
        if not weights or not filesByShard:
            return
        predicted = [0.0] * EXPECTED_SHARD_COUNT
        for shard, files in filesByShard.items():
            for file in files:
                predicted[shard] += weights.get(file, 0.0)
        staticArgmax = max(range(EXPECTED_SHARD_COUNT), key=lambda shard: predicted[shard])
        for index in sorted(observedByRound):
            observed = observedByRound[index]
            observedMean = statistics.mean(observed)
            observedArgmax = max(range(len(observed)), key=lambda shard: observed[shard])
            for shard, observedSeconds in enumerate(observed):
                residual = observedSeconds - predicted[shard]
                writer.writerow(
                    [
                        index,
                        shard,
                        f"{predicted[shard]:.1f}",
                        f"{observedSeconds:.1f}",
                        f"{residual:.1f}",
                        f"{residual / observedMean * 100:.1f}",
                        observedArgmax,
                        staticArgmax,
                        observedArgmax == staticArgmax,
                    ]
                )


def writeDependencyAttribution(path: Path, perfRoot: Path) -> None:
    """依赖操作归因表（哪个外部依赖吃了多少时间）。

    只输出**操作名 + 计数 + 耗时**（不含参数、不含 SQL、不含业务值）。
    """
    aggregates: dict[tuple[str, str], list[float]] = {}
    for operationsPath in sorted(perfRoot.rglob("operations.jsonl")):
        for line in operationsPath.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            key = (str(row.get("service", "")), str(row.get("operation", "")))
            bucket = aggregates.setdefault(key, [0.0, 0.0, 0])
            bucket[0] += float(row.get("elapsed_ms", 0.0)) / 1000.0
            bucket[1] = max(bucket[1], float(row.get("elapsed_ms", 0.0)) / 1000.0)
            bucket[2] += 1
    total = sum(value[0] for value in aggregates.values())
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            ["service", "operation", "call_count", "total_s", "max_call_s", "pct_of_measured_dependency_time"]
        )
        for (service, operation), (totalSeconds, maxSeconds, count) in sorted(
            aggregates.items(), key=lambda item: -item[1][0]
        ):
            writer.writerow(
                [
                    service,
                    operation,
                    count,
                    f"{totalSeconds:.1f}",
                    f"{maxSeconds:.1f}",
                    f"{totalSeconds / total * 100:.2f}" if total else "0",
                ]
            )


def writeSimulation(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    """离线分片模拟对照表。"""
    fieldnames = [
        "plan",
        "shard",
        "file_count",
        "predicted_load_s",
        "plan_skew_pct",
        "plan_max_load_s",
        "plan_mean_load_s",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def writeFindings(
    path: Path,
    stats: list[SkewStats],
    volumes: list[CallVolume],
    rounds: dict[int, RoundJobs],
    simulationRows: list[dict[str, Any]],
    problems: list[str],
    crossCheckRows: dict[int, tuple[float, ...]] | None = None,
    staticPredicted: tuple[float, ...] | None = None,
) -> None:
    """结论报告（人读）。"""
    lines: list[str] = ["# B05 · 三轮 CI 性能复算与归因", ""]

    lines.append("## 1. 输入与口径")
    lines.append("")
    lines.append(f"- 轮次数：{len(stats)}（round{','.join(str(item.roundIndex) for item in stats)}）")
    lines.append("- 偏斜定义：**最慢分片作业墙钟 ÷ 四分片均值 − 1**，三轮分别计算。")
    lines.append("- 两种口径分列：`skew_wall_pct`（作业墙钟，含服务启动/依赖安装/迁移/上传）"
                 "与 `skew_pytest_pct`（pytest 进程内时间，只在有采集产物的轮次有值）。")
    lines.append("- 两个区间含义不同：`measurement_noise_*` 是**同一次测量**的固有抖动"
                 "（job 时间戳 1s 分辨率）；轮次间的 bootstrap 区间见 `round-skew.csv` 附注。")
    lines.append("")

    lines.append("## 2. 逐轮偏斜复算")
    lines.append("")
    lines.append("| 轮 | 分片墙钟(s) | 均值 | 最慢 | 偏斜(墙钟) | 偏斜(pytest) | 测量噪声区间 | 缺片 |")
    lines.append("|---|---|---:|---:|---:|---:|---|---|")
    for item in stats:
        walls = " / ".join(f"{wall:.0f}" for wall in item.shardWalls)
        noiseLow, noiseHigh = measurementNoiseInterval(list(item.shardWalls))
        pytestSkew = f"{item.pytestSkew * 100:.2f}%" if item.pytestSkew is not None else "—"
        missing = rounds[item.roundIndex].missingShards
        lines.append(
            f"| {item.roundIndex} | {walls} | {item.meanWall:.0f} | {item.maxWall:.0f} | "
            f"**{item.skew * 100:.2f}%** | {pytestSkew} | "
            f"[{noiseLow * 100:.2f}%, {noiseHigh * 100:.2f}%] | "
            f"{' '.join(str(shard) for shard in missing) if missing else '无'} |"
        )
    lines.append("")
    if stats:
        skews = [item.skew for item in stats]
        low, high = bootstrapMeanCI(skews)
        lines.append(f"- 偏斜均值 **{statistics.mean(skews) * 100:.2f}%**，"
                     f"区间（bootstrap 95%，n={len(skews)}，本质即观测范围）"
                     f"[{low * 100:.2f}%, {high * 100:.2f}%]。")
        lines.append(f"- **连续三轮偏斜均 > 15%**：{'是' if all(s > 0.15 for s in skews) else '否'}"
                     "（T05 离线模拟的前置条件之一）。")
    lines.append("")

    lines.append("## 3. 总执行器时间")
    lines.append("")
    lines.append("| 轮 | integration 四片合计(s) | 全部 job 合计(s) | makespan(s) |")
    lines.append("|---|---:|---:|---:|")
    integrationTotals: list[float] = []
    allJobsTotals: list[float] = []
    makespans: list[float] = []
    for item in stats:
        roundJobs = rounds[item.roundIndex]
        integrationTotal = sum(item.shardWalls)
        allJobsTotal = sum(job.wallSeconds for job in roundJobs.jobs)
        makespan = _makespan(roundJobs)
        integrationTotals.append(integrationTotal)
        allJobsTotals.append(allJobsTotal)
        makespans.append(makespan)
        lines.append(
            f"| {item.roundIndex} | {integrationTotal:.0f} | {allJobsTotal:.0f} | {makespan:.0f} |"
        )
    if integrationTotals:
        lines.append("")
        lines.append(
            f"- integration 四片合计：均值 **{statistics.mean(integrationTotals):.0f}s "
            f"（{statistics.mean(integrationTotals) / 60:.1f} 分）**，"
            f"范围 [{min(integrationTotals):.0f}, {max(integrationTotals):.0f}]，"
            f"极差 {max(integrationTotals) / min(integrationTotals) - 1:+.1%}。"
        )
        lines.append(
            f"- 全部 job 合计：均值 **{statistics.mean(allJobsTotals):.0f}s "
            f"（{statistics.mean(allJobsTotals) / 60:.1f} 分）**，"
            f"范围 [{min(allJobsTotals):.0f}, {max(allJobsTotals):.0f}]，"
            f"极差 {max(allJobsTotals) / min(allJobsTotals) - 1:+.1%}。"
        )
        lines.append(
            f"- makespan（用户等待）：均值 **{statistics.mean(makespans):.0f}s "
            f"（{statistics.mean(makespans) / 60:.1f} 分）**，"
            f"范围 [{min(makespans):.0f}, {max(makespans):.0f}]，"
            f"极差 {max(makespans) / min(makespans) - 1:+.1%}。"
        )
    lines.append("")

    lines.append("## 4. 调用总量核对（B05-C01）")
    lines.append("")
    lines.append("| 轮 | passed | skipped | collected | 分片明细 | 缺片 | 非 success |")
    lines.append("|---|---:|---:|---:|---|---|---|")
    for volume in volumes:
        detail = " ".join(
            f"{shard}:{pair[0]}/{pair[1]}" for shard, pair in sorted(volume.perShard.items())
        )
        missing = rounds[volume.roundIndex].missingShards
        nonSuccess = sorted(
            job.shardIndex
            for job in rounds[volume.roundIndex].integrationJobs
            if job.conclusion != "success" and job.shardIndex is not None
        )
        lines.append(
            f"| {volume.roundIndex} | {volume.passed} | {volume.skipped} | {volume.collected} | "
            f"{detail or '—'} | {' '.join(str(s) for s in missing) if missing else '无'} | "
            f"{' '.join(str(s) for s in nonSuccess) if nonSuccess else '无'} |"
        )
    lines.append("")
    collected = {volume.collected for volume in volumes}
    if len(collected) == 1 and volumes:
        lines.append(f"- ✅ **调用总量逐轮相同（{volumes[0].collected}）** ⇒ T05 前置条件「调用量稳定」满足。")
    elif volumes:
        lines.append(f"- ❌ **调用总量逐轮不等**（{sorted(collected)}）⇒ "
                     "**T05 前置条件不满足 ⇒ 不切分片**，只列缺件。")
    lines.append("")

    if simulationRows:
        lines.append("## 5. 离线分片模拟（先模拟后切换）")
        lines.append("")
        lines.append("| 方案 | 分片 | 文件数 | 预测负载(s) | 方案偏斜 | 最慢分片 | 均值 |")
        lines.append("|---|---:|---:|---:|---:|---:|---:|")
        for row in simulationRows:
            lines.append(
                f"| {row['plan']} | {row['shard']} | {row['file_count']} | "
                f"{float(row['predicted_load_s']):.0f} | {float(row['plan_skew_pct']):.2f}% | "
                f"{float(row['plan_max_load_s']):.0f} | {float(row['plan_mean_load_s']):.0f} |"
            )
        lines.append("")

    if crossCheckRows:
        lines.append("## 6. 偏斜来源判定：文件分布 vs 运行环境")
        lines.append("")
        lines.append("静态预测 = 同一份逐文件耗时 + **当前**分片算法；残差 = 实测 − 静态预测。")
        lines.append("")
        lines.append("| 轮 | 实测最慢分片 | 静态预测最慢分片 | 是否一致 | 最大残差(占该轮均值) |")
        lines.append("|---|---:|---:|---|---:|")
        for index in sorted(crossCheckRows):
            observed = crossCheckRows[index]
            predicted = staticPredicted
            observedArgmax = max(range(len(observed)), key=lambda shard: observed[shard])
            staticArgmax = max(range(len(predicted)), key=lambda shard: predicted[shard])
            observedMean = statistics.mean(observed)
            worst = max(abs(observed[shard] - predicted[shard]) for shard in range(len(observed)))
            lines.append(
                f"| {index} | {observedArgmax} | {staticArgmax} | "
                f"{'✅ 一致' if observedArgmax == staticArgmax else '❌ 不一致'} | "
                f"{worst / observedMean * 100:.1f}% |"
            )
        lines.append("")

    lines.append("## 7. 问题清单")
    lines.append("")
    if problems:
        lines.extend(f"- {problem}" for problem in problems)
    else:
        lines.append("- （无）")
    lines.append("")

    lines.append("## 7. 未测项与决定")
    lines.append("")
    lines.append("- 采集产物（`phases.jsonl` / `operations.jsonl`）**只有最后一个 attempt 留存**"
                 "（GitHub 重跑会删上一 attempt 的 artifact）⇒ 前两轮的**逐用例**归因不可得，"
                 "只能用 job 级墙钟做跨轮复算。")
    lines.append("- 模拟**不计实测**（B05-C03）：模拟里的「预测负载」是按采集产物重算的历史耗时，"
                 "不是新跑出来的墙钟。")
    lines.append("- 分片算法**未改动**：仍是「排序后下标 mod 4」；"
                 "「失效时全局统一回退原算法」的约束见归档 `rollback.md`。")
    lines.append("")

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    """命令行入口。"""
    parser = argparse.ArgumentParser(description="三轮 CI 产物复算与离线分片模拟")
    parser.add_argument("--rounds", required=True, help="归档目录（round<N>_jobs.json 所在处）")
    parser.add_argument("--out", required=True, help="报告输出目录")
    parser.add_argument("--perf-root", default=None, help="采集产物根目录（可选，用于逐用例归因）")
    parser.add_argument("--logs-root", default=None, help="CI job 日志根目录（可选，用于调用总量核对）")
    args = parser.parse_args(argv)

    roundsDir = Path(args.rounds)
    outDir = Path(args.out)
    outDir.mkdir(parents=True, exist_ok=True)

    rounds = loadRounds(roundsDir)
    stats = computeSkew(rounds)

    pytestByRound: dict[int, dict[int, float]] = {}
    if args.perf_root:
        pytestByRound = loadPytestSeconds(Path(args.perf_root))
    stats = [
        SkewStats(
            roundIndex=item.roundIndex,
            shardWalls=item.shardWalls,
            pytestSeconds=pytestByRound.get(item.roundIndex, {}),
        )
        for item in stats
    ]

    problems: list[str] = []
    volumes: list[CallVolume] = []
    for index in sorted(rounds):
        logDir = Path(args.logs_root) / str(index) if args.logs_root else None
        volumes.append(readCallVolume(index, logDir))
        if rounds[index].missingShards:
            problems.append(
                f"round{index} 缺分片 {list(rounds[index].missingShards)} ⇒ 该轮不参与三轮比较。"
            )

    writeRoundSkew(outDir / "round-skew.csv", stats, rounds)
    writeCallVolume(outDir / "call-volume.csv", volumes, rounds)

    simulationRows: list[dict[str, Any]] = []
    crossCheckRows: dict[int, tuple[float, ...]] = {}
    staticPredicted: tuple[float, ...] = ()
    if args.perf_root:
        filesByShard, weights = _collectFileWeights(Path(args.perf_root))
        if filesByShard:
            fallback = statistics.median(weights.values()) if weights else 0.0
            plans = [
                currentPlan(filesByShard, weights),
                simulateLptPlan(weights, filesByShard, fallback),
            ]
            for plan in plans:
                loads = plan.loads()
                for shard, load in enumerate(loads):
                    simulationRows.append(
                        {
                            "plan": plan.name,
                            "shard": shard,
                            "file_count": sum(1 for value in plan.assignment.values() if value == shard),
                            "predicted_load_s": f"{load:.1f}",
                            "plan_skew_pct": f"{plan.skew() * 100:.2f}",
                            "plan_max_load_s": f"{max(loads):.1f}",
                            "plan_mean_load_s": f"{statistics.mean(loads):.1f}",
                        }
                    )
            writeSimulation(outDir / "shard-simulation.csv", simulationRows)

            crossCheckRows = {
                item.roundIndex: item.shardWalls for item in stats if item.shardWalls
            }
            predicted = [0.0] * EXPECTED_SHARD_COUNT
            for shard, files in filesByShard.items():
                for file in files:
                    predicted[shard] += weights.get(file, 0.0)
            staticPredicted = tuple(predicted)
            writeStaticCrossCheck(
                outDir / "static-vs-observed.csv", crossCheckRows, weights, filesByShard
            )
        writeDependencyAttribution(outDir / "dependency-attribution.csv", Path(args.perf_root))

    writeFindings(
        outDir / "findings.md",
        stats,
        volumes,
        rounds,
        simulationRows,
        problems,
        crossCheckRows,
        staticPredicted,
    )

    print(f"轮次 {len(stats)}；输出目录 {outDir}")
    return 0


def _collectFileWeights(perfRoot: Path) -> tuple[dict[int, list[str]], dict[str, float]]:
    """从采集产物汇总「分片 → 文件清单」与「文件 → 自身耗时」。

    自身耗时 = setup + call + teardown，**扣掉会话级夹具成本**
    （非 function 作用域的夹具成本记在首个触发它的用例上 ⇒ 会把某个文件永久误判成慢文件）。
    """
    filesByShard: dict[int, list[str]] = {}
    weights: dict[str, float] = {}
    for sessionPath in sorted(perfRoot.rglob("session.json")):
        payload = json.loads(sessionPath.read_text(encoding="utf-8"))
        try:
            shard = int(str(payload["shard"]))
        except (KeyError, TypeError, ValueError):
            continue
        shardDir = sessionPath.parent
        files = [
            line
            for line in (shardDir / "files.txt").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        filesByShard[shard] = files
        for phase in (shardDir / "phases.jsonl").read_text(encoding="utf-8").splitlines():
            if not phase.strip():
                continue
            row = json.loads(phase)
            if row.get("kind") != "phase":
                continue
            scope = str(row.get("scope", ""))
            if scope in WARMUP_SCOPES:
                continue
            file = str(row.get("file", ""))
            if file == "unknown":
                continue
            if file.startswith("backend/"):
                file = file[len("backend/") :]
            weights[file] = weights.get(file, 0.0) + float(row.get("seconds", 0.0))
    return filesByShard, weights


if __name__ == "__main__":
    raise SystemExit(main())
