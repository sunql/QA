#!/usr/bin/env python3
"""三轮 CI 复算的**报表写入**（V1.4 · B05）。

数据模型与指标计算在 ``scripts/ci/ci_perf_rounds.py``；CLI 在
``scripts/ci/analyze_three_rounds.py``。

口径要点（**别改**，改了就变了结论口径）：

* 偏斜 = 最慢分片作业墙钟 ÷ 四分片均值 − 1，三轮**分别**算；
* **作业墙钟与 pytest 时间分列**（任务书 B05-C02：不混用）；
* 三种「总量」分列：integration 四片合计 / 全部 job 合计 / makespan；
* 两个区间含义不同：bootstrap（轮次间差异）与测量噪声（同一次测量的抖动）。

隐私：只输出仓库相对路径、不含参数的测试名、操作名、耗时、计数、结论；
**不落** SQL / 原文 / 模型输入 / 连接信息 / 业务值。
"""

from __future__ import annotations

import csv
import json
import statistics
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from ci_perf_rounds import (
    EXPECTED_SHARD_COUNT,
    CallVolume,
    RoundJobs,
    SkewStats,
    bootstrapMeanCI,
    measurementNoiseInterval,
)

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



def _sectionInputAndSkew(
    stats: list[SkewStats], rounds: dict[int, RoundJobs]
) -> list[str]:
    """第 1~2 节：输入口径 + 逐轮偏斜复算。"""
    lines: list[str] = []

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
    return lines


def _sectionExecutorTime(
    stats: list[SkewStats], rounds: dict[int, RoundJobs]
) -> list[str]:
    """第 3 节：总执行器时间（三种口径分列）。"""
    lines: list[str] = []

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
    return lines


def _sectionCallVolume(volumes: list[CallVolume], rounds: dict[int, RoundJobs]) -> list[str]:
    """第 4 节：调用总量核对（B05-C01 的前置门禁）。"""
    lines: list[str] = []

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
    return lines


def _sectionSimulation(simulationRows: list[dict[str, Any]]) -> list[str]:
    """第 5 节：离线分片模拟对照。"""
    lines: list[str] = []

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
    return lines


def _sectionSkewSource(
    crossCheckRows: dict[int, tuple[float, ...]] | None,
    staticPredicted: tuple[float, ...] | None,
) -> list[str]:
    """第 6 节：偏斜来源判定（文件分布 vs 运行环境）。"""
    lines: list[str] = []

    if crossCheckRows and staticPredicted:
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

    return lines


def _sectionProblemsAndDecisions(problems: list[str]) -> list[str]:
    """第 7~8 节：问题清单 + 未测项与决定。"""
    lines: list[str] = []

    lines.append("## 7. 问题清单")
    lines.append("")
    if problems:
        lines.extend(f"- {problem}" for problem in problems)
    else:
        lines.append("- （无）")
    lines.append("")

    lines.append("## 8. 未测项与决定")
    lines.append("")
    lines.append("- 采集产物（`phases.jsonl` / `operations.jsonl`）**只有最后一个 attempt 留存**"
                 "（GitHub 重跑会删上一 attempt 的 artifact）⇒ 前两轮的**逐用例**归因不可得，"
                 "只能用 job 级墙钟做跨轮复算。")
    lines.append("- 模拟**不计实测**（B05-C03）：模拟里的「预测负载」是按采集产物重算的历史耗时，"
                 "不是新跑出来的墙钟。")
    lines.append("- 分片算法**未改动**：仍是「排序后下标 mod 4」；"
                 "「失效时全局统一回退原算法」的约束见归档 `rollback.md`。")
    lines.append("")
    return lines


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
    """结论报告（人读）。**只编排各节，不含口径逻辑**。"""
    lines: list[str] = ["# B05 · 三轮 CI 性能复算与归因", ""]
    lines += _sectionInputAndSkew(stats, rounds)
    lines += _sectionExecutorTime(stats, rounds)
    lines += _sectionCallVolume(volumes, rounds)
    lines += _sectionSimulation(simulationRows)
    lines += _sectionSkewSource(crossCheckRows, staticPredicted)
    lines += _sectionProblemsAndDecisions(problems)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


