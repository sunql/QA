#!/usr/bin/env python3
"""三轮 CI 产物的数据模型、装载、统计与分片方案（V1.4 · B05）。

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

本模块只做「读产物 + 算指标」，**不写文件**；报表在 ``ci_perf_report.py``，
CLI 在 ``analyze_three_rounds.py``。
"""

from __future__ import annotations

import json
import statistics
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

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

