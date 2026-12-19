#!/usr/bin/env python3
"""三轮 CI 产物复算与离线分片模拟 —— CLI（V1.4 · B05）。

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

模块划分
--------
* ``ci_perf_rounds.py`` —— 数据模型、装载、统计、分片方案（**不含写文件**）
* ``ci_perf_report.py`` —— 报表写入
* ``analyze_three_rounds.py``（本文件）—— CLI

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
        --perf-root <采集产物根目录> --logs-root <CI 日志根目录>
"""

from __future__ import annotations

import argparse
import statistics
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ci_perf_report import (  # noqa: E402
    writeCallVolume,
    writeDependencyAttribution,
    writeFindings,
    writeRoundSkew,
    writeSimulation,
    writeStaticCrossCheck,
)
from ci_perf_rounds import (  # noqa: E402
    EXPECTED_SHARD_COUNT,
    CallVolume,
    SkewStats,
    _collectFileWeights,  # noqa: E402
    computeSkew,
    currentPlan,
    loadPytestSeconds,
    loadRounds,
    readCallVolume,
    simulateLptPlan,
)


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


if __name__ == "__main__":
    raise SystemExit(main())
