#!/usr/bin/env python3
"""集成测试耗时汇总（T01 · B03 CI 性能专项）。

输入
----
**原始产物目录**（CI 上传下来的 artifact 解包目录，或本地跑出来的采集目录），
可以给多个（同一 run 的三次 attempt ⇒ 三个目录，或一个目录里包含多次 attempt）。
目录形态::

    <root>/<sha>/<run_id>/<attempt>/<shard>/files.txt
    <root>/<sha>/<run_id>/<attempt>/<shard>/files.nul
    <root>/<sha>/<run_id>/<attempt>/<shard>/phases.jsonl
    <root>/<sha>/<run_id>/<attempt>/<shard>/operations.jsonl
    <root>/<sha>/<run_id>/<attempt>/<shard>/session.json
    <root>/step-times.tsv            （可选：服务启动 / 依赖安装 / 迁移耗时）

输出
----
- ``file-times.csv``：按 轮 / 分片 / 文件 聚合 setup / call / teardown
  （总和、次数、P50、P95、最大、跳过、失败）。
- ``slow-tests.csv``：慢用例排行榜（按「用例自己花的时间」排序）。
- ``shards.csv``：按 轮 / 分片 的汇总（总耗时、偏斜、归因与未归因时间）。
- ``findings.md``：结论（数据完整性、慢项榜、依赖操作榜、问题清单、未测项）。

口径（重要，别改）
------------------
1. **session fixture 成本单独算**：非 function 作用域夹具的成本会记在「第一个
   触发它的用例」的 setup 里 ⇒ 排行一律用 ``own_*``（扣掉 fixture 成本），
   **不把某个首次触发 session fixture 的测试永久当成慢文件**。
2. **服务启动 / 依赖安装 / 迁移 / pytest 收集 / 未归因**分开报，不混进用例耗时。
3. **未归因时间** = pytest 会话总耗时 − 采集到的阶段耗时之和（收集阶段单列）。
4. **取消**（分片目录缺 ``session.json``）⇒ 标 ``incomplete``，只用于定位，
   **不参与**通过率与完整三轮比较。
5. **重复文件**只计一次（但要在问题清单里报出来）。
6. **空清单** ⇒ 该分片无效（CI 里对应步骤会直接失败），标 ``invalid``。

隐私
----
本脚本只处理**仓库相对路径**与**不含参数的测试名**；
不打印 SQL / 原文 / 模型输入 / 连接信息 / 向量与业务值。

用法
----
.. code-block:: bash

    python3 scripts/ci/summarize_integration.py --out out/ perf-artifacts/
    python3 scripts/ci/summarize_integration.py --out out/ --weights old-weights.json a/ b/ c/
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

#: 分片总数（CI 的 matrix 长度）；用于识别「缺片」。
EXPECTED_SHARD_COUNT = 4

#: 非 function 作用域的夹具作用域（这些成本不进用例自己的耗时）。
WARMUP_SCOPES = ("session", "module", "package", "class")

#: 阶段名（pytest 的 setup / call / teardown）。
PHASES = ("setup", "call", "teardown")


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------


def percentile(values: list[float], ratio: float) -> float:
    """最近秩百分位（values 为空 ⇒ 0.0）。"""
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    index = max(0, min(len(ordered) - 1, int(round(ratio * (len(ordered) - 1)))))
    return ordered[index]


def median(values: list[float]) -> float:
    """中位数（空 ⇒ 0.0）。"""
    if not values:
        return 0.0
    return float(statistics.median(values))


def readJsonl(path: Path) -> list[dict[str, Any]]:
    """读 JSONL（坏行跳过，不让一行脏数据毁掉整份报告）。"""
    rows: list[dict[str, Any]] = []
    if not path.exists():
        return rows
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            rows.append(parsed)
    return rows


def readJson(path: Path) -> dict[str, Any] | None:
    """读 JSON 文件（不存在或坏文件 ⇒ ``None``）。"""
    if not path.exists():
        return None
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def readNulFile(path: Path) -> list[str]:
    """读 NUL 分隔清单（文件名可能含换行 ⇒ NUL 才保得住边界）。"""
    if not path.exists():
        return []
    raw = path.read_bytes()
    return [item.decode("utf-8", errors="replace") for item in raw.split(b"\0") if item]


def readTextFile(path: Path) -> list[str]:
    """读换行分隔清单（兜底；文件名含换行时会被拆开 ⇒ 只作降级用）。"""
    if not path.exists():
        return []
    return [line for line in path.read_text(encoding="utf-8").splitlines() if line]


# ---------------------------------------------------------------------------
# 数据模型
# ---------------------------------------------------------------------------


@dataclass
class ShardArtifact:
    """一个分片在一次 attempt 里的采集产物。"""

    attempt: str
    shard: str
    run: str
    sha: str
    path: Path
    files: list[str] = field(default_factory=list)
    phases: list[dict[str, Any]] = field(default_factory=list)
    operations: list[dict[str, Any]] = field(default_factory=list)
    session: dict[str, Any] | None = None
    issues: list[str] = field(default_factory=list)

    @property
    def isComplete(self) -> bool:
        """分片是否跑完（``session.json`` 存在 ⇒ pytest 正常收尾）。"""
        return self.session is not None

    @property
    def isValid(self) -> bool:
        """清单非空 ⇒ 分片有效（空清单在 CI 里会直接失败）。"""
        return bool(self.files)


@dataclass
class FileAggregate:
    """按 轮 / 分片 / 文件 聚合的结果。"""

    attempt: str
    shard: str
    file: str
    phaseStats: dict[str, dict[str, float]] = field(default_factory=dict)
    skipped: int = 0
    failed: int = 0
    sessionFixtureSeconds: float = 0.0
    warmupFixtures: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# 采集产物装载
# ---------------------------------------------------------------------------


def discoverShardDirs(roots: list[Path]) -> list[Path]:
    """在给定根目录里找出所有「分片产物目录」。

    判据：目录里有 ``phases.jsonl`` / ``session.json`` / ``files.nul`` / ``files.txt``
    之一。**不**靠路径层级猜（artifact 解包后层级可能变）。
    """
    markers = ("phases.jsonl", "session.json", "files.nul", "files.txt")
    found: list[Path] = []
    for root in roots:
        if not root.exists():
            continue
        for candidate in sorted(root.rglob("*")):
            if not candidate.is_dir():
                continue
            if any((candidate / marker).exists() for marker in markers):
                found.append(candidate)
    return found


def loadShardArtifact(shardDir: Path) -> ShardArtifact:
    """装载一个分片产物目录。"""
    session = readJson(shardDir / "session.json")
    files = readNulFile(shardDir / "files.nul")
    if not files:
        files = readTextFile(shardDir / "files.txt")

    attempt = str((session or {}).get("attempt") or "unknown")
    shard = str((session or {}).get("shard") or "unknown")
    run = str((session or {}).get("run") or "unknown")
    sha = str((session or {}).get("sha") or "unknown")

    # 元数据缺失时从路径层级兜底：<sha>/<run>/<attempt>/<shard>
    if session is None:
        parts = shardDir.parts
        if len(parts) >= 4:
            sha, run, attempt, shard = parts[-4], parts[-3], parts[-2], parts[-1]

    artifact = ShardArtifact(
        attempt=attempt,
        shard=shard,
        run=run,
        sha=sha,
        path=shardDir,
        files=files,
        phases=readJsonl(shardDir / "phases.jsonl"),
        operations=readJsonl(shardDir / "operations.jsonl"),
        session=session,
    )

    if not artifact.files:
        artifact.issues.append("空清单：该分片没有测试文件（CI 里对应步骤会直接失败）")
    duplicated = sorted({name for name in artifact.files if artifact.files.count(name) > 1})
    if duplicated:
        artifact.issues.append(
            f"重复文件：{len(duplicated)} 个文件在清单里重复出现（只计一次）"
        )
    if session is None:
        artifact.issues.append("缺 session.json：该分片被取消/超时，产物只用于定位")
    return artifact


def loadStepTimes(roots: list[Path]) -> list[tuple[str, float]]:
    """读 ``step-times.tsv``（服务启动 / 依赖安装 / 迁移耗时）。"""
    entries: list[tuple[str, float]] = []
    for root in roots:
        for path in sorted(root.rglob("step-times.tsv")):
            for line in path.read_text(encoding="utf-8").splitlines():
                parts = line.strip().split("\t")
                if len(parts) != 2:
                    continue
                try:
                    entries.append((parts[0], float(parts[1])))
                except ValueError:
                    continue
    return entries


# ---------------------------------------------------------------------------
# 聚合
# ---------------------------------------------------------------------------


def aggregateFiles(artifact: ShardArtifact) -> dict[str, FileAggregate]:
    """把一个分片的 phase 行聚合成「按文件」的统计。

    - ``kind=phase``：pytest 报告的 setup / call / teardown。
    - ``kind=fixture``：非 function 作用域夹具的初始化耗时 ⇒ 记到
      ``sessionFixtureSeconds``（**不**进用例自己的耗时）。
    """
    aggregates: dict[str, FileAggregate] = {}

    def _bucket(fileName: str) -> FileAggregate:
        if fileName not in aggregates:
            aggregates[fileName] = FileAggregate(
                attempt=artifact.attempt, shard=artifact.shard, file=fileName
            )
        return aggregates[fileName]

    for row in artifact.phases:
        fileName = str(row.get("file") or "unknown")
        if row.get("kind") == "fixture" and fileName == "unknown":
            # 会话级夹具（pytest 插件自带或 session 级）**不属于任何文件**
            # ⇒ 不建「unknown」幽灵文件桶；它们的成本仍计入分片的 fixture_s。
            continue
        bucket = _bucket(fileName)
        if row.get("kind") == "fixture":
            scope = str(row.get("scope") or "session")
            if scope in WARMUP_SCOPES:
                bucket.sessionFixtureSeconds += float(row.get("seconds") or 0.0)
                fixtureName = str(row.get("fixture") or "unknown")
                if fixtureName not in bucket.warmupFixtures:
                    bucket.warmupFixtures.append(fixtureName)
            continue
        phase = str(row.get("phase") or "")
        if phase not in PHASES:
            continue
        stats = bucket.phaseStats.setdefault(
            phase, {"total": 0.0, "count": 0, "max": 0.0, "values": []}
        )
        seconds = float(row.get("seconds") or 0.0)
        stats["total"] += seconds
        stats["count"] += 1
        stats["max"] = max(stats["max"], seconds)
        stats["values"].append(seconds)  # type: ignore[union-attr]
        outcome = str(row.get("outcome") or "")
        if outcome == "skipped":
            bucket.skipped += 1
        elif outcome == "failed":
            bucket.failed += 1
    return aggregates


def aggregateTests(artifact: ShardArtifact) -> list[dict[str, Any]]:
    """把一个分片的 phase 行聚合成「按用例」的统计。"""
    buckets: dict[str, dict[str, Any]] = {}

    def _bucket(caseId: str, fileName: str, testName: str) -> dict[str, Any]:
        if caseId not in buckets:
            buckets[caseId] = {
                "case": caseId,
                "file": fileName,
                "test": testName,
                "phases": {},
                "outcome": "passed",
            }
        return buckets[caseId]

    for row in artifact.phases:
        if row.get("kind") == "fixture":
            continue
        phase = str(row.get("phase") or "")
        if phase not in PHASES:
            continue
        caseId = str(row.get("case") or "unknown")
        bucket = _bucket(caseId, str(row.get("file") or "unknown"), str(row.get("test") or "unknown"))
        stats = bucket["phases"].setdefault(phase, {"total": 0.0, "count": 0, "max": 0.0})
        seconds = float(row.get("seconds") or 0.0)
        stats["total"] += seconds
        stats["count"] += 1
        stats["max"] = max(stats["max"], seconds)
        outcome = str(row.get("outcome") or "")
        if outcome == "failed":
            bucket["outcome"] = "failed"
        elif outcome == "skipped" and bucket["outcome"] != "failed":
            bucket["outcome"] = "skipped"
    return list(buckets.values())


def shardTotals(artifact: ShardArtifact) -> dict[str, Any]:
    """一个分片的整体统计（阶段总耗时、跳过/失败数、归因与未归因时间）。"""
    totals = {phase: 0.0 for phase in PHASES}
    skipped = 0
    failed = 0
    fixtureSeconds = 0.0
    for row in artifact.phases:
        if row.get("kind") == "fixture":
            if str(row.get("scope") or "session") in WARMUP_SCOPES:
                fixtureSeconds += float(row.get("seconds") or 0.0)
            continue
        phase = str(row.get("phase") or "")
        if phase not in PHASES:
            continue
        totals[phase] += float(row.get("seconds") or 0.0)
        outcome = str(row.get("outcome") or "")
        if outcome == "skipped":
            skipped += 1
        elif outcome == "failed":
            failed += 1

    sessionTotal = float((artifact.session or {}).get("total_seconds") or 0.0)
    collectionSeconds = (artifact.session or {}).get("collection_seconds")
    attributed = sum(totals.values())
    return {
        "attempt": artifact.attempt,
        "shard": artifact.shard,
        "run": artifact.run,
        "sha": artifact.sha,
        "file_count": len(artifact.files),
        "unique_file_count": len(set(artifact.files)),
        "setup_s": totals["setup"],
        "call_s": totals["call"],
        "teardown_s": totals["teardown"],
        "attributed_s": attributed,
        "fixture_s": fixtureSeconds,
        "session_total_s": sessionTotal,
        "collection_s": float(collectionSeconds) if collectionSeconds is not None else None,
        "unattributed_s": max(0.0, sessionTotal - attributed),
        "skipped": skipped,
        "failed": failed,
        "exit_status": (artifact.session or {}).get("exit_status"),
        "overhead_s": (artifact.session or {}).get("collection_overhead_seconds"),
        "overhead_share": (artifact.session or {}).get("collection_overhead_share"),
        "complete": artifact.isComplete,
        "valid": artifact.isValid,
        # 只有「跑完 + 清单有效」的分片才能进完整三轮比较
        # （被取消 / 超时的分片 ⇒ 失败集合为空 ⇒ 只能用于定位）。
        "usable_for_comparison": artifact.isComplete and artifact.isValid,
        "issues": artifact.issues,
    }


# ---------------------------------------------------------------------------
# 报表
# ---------------------------------------------------------------------------


def writeFileTimes(path: Path, artifacts: list[ShardArtifact], weights: dict[str, float]) -> None:
    """写 ``file-times.csv``。"""
    fieldnames = [
        "attempt", "shard", "file",
        "setup_total_s", "setup_count", "setup_p50_s", "setup_p95_s", "setup_max_s",
        "call_total_s", "call_count", "call_p50_s", "call_p95_s", "call_max_s",
        "teardown_total_s", "teardown_count", "teardown_p50_s", "teardown_p95_s",
        "teardown_max_s",
        "own_setup_total_s", "session_fixture_s", "warmup_fixtures",
        "skipped", "failed", "historical_p50_s",
    ]
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        for artifact in artifacts:
            for bucket in aggregateFiles(artifact).values():
                row: dict[str, Any] = {
                    "attempt": bucket.attempt,
                    "shard": bucket.shard,
                    "file": bucket.file,
                    "skipped": bucket.skipped,
                    "failed": bucket.failed,
                    "own_setup_total_s": round(
                        bucket.phaseStats.get("setup", {}).get("total", 0.0)
                        - bucket.sessionFixtureSeconds,
                        6,
                    ),
                    "session_fixture_s": round(bucket.sessionFixtureSeconds, 6),
                    "warmup_fixtures": "|".join(bucket.warmupFixtures),
                    "historical_p50_s": (
                        round(weights[bucket.file], 6) if bucket.file in weights else ""
                    ),
                }
                for phase in PHASES:
                    stats = bucket.phaseStats.get(phase)
                    if stats is None:
                        row[f"{phase}_total_s"] = 0.0
                        row[f"{phase}_count"] = 0
                        row[f"{phase}_p50_s"] = 0.0
                        row[f"{phase}_p95_s"] = 0.0
                        row[f"{phase}_max_s"] = 0.0
                        continue
                    values = list(stats.get("values") or [])
                    row[f"{phase}_total_s"] = round(stats["total"], 6)
                    row[f"{phase}_count"] = stats["count"]
                    row[f"{phase}_p50_s"] = round(percentile(values, 0.50), 6)
                    row[f"{phase}_p95_s"] = round(percentile(values, 0.95), 6)
                    row[f"{phase}_max_s"] = round(stats["max"], 6)
                writer.writerow(row)


def writeSlowTests(path: Path, artifacts: list[ShardArtifact], weights: dict[str, float]) -> None:
    """写 ``slow-tests.csv``（按「用例自己花的时间」降序）。"""
    fieldnames = [
        "rank", "attempt", "shard", "file", "test", "case",
        "setup_s", "call_s", "teardown_s", "own_total_s", "max_phase_s", "outcome",
        "historical_p50_s",
    ]
    rows: list[dict[str, Any]] = []
    for artifact in artifacts:
        for bucket in aggregateTests(artifact):
            setup = bucket["phases"].get("setup", {}).get("total", 0.0)
            call = bucket["phases"].get("call", {}).get("total", 0.0)
            teardown = bucket["phases"].get("teardown", {}).get("total", 0.0)
            maxPhase = max(
                [stats.get("max", 0.0) for stats in bucket["phases"].values()] or [0.0]
            )
            rows.append(
                {
                    "attempt": artifact.attempt,
                    "shard": artifact.shard,
                    "file": bucket["file"],
                    "test": bucket["test"],
                    "case": bucket["case"],
                    "setup_s": round(setup, 6),
                    "call_s": round(call, 6),
                    "teardown_s": round(teardown, 6),
                    # 用例自己花的时间：setup 里扣掉非 function 作用域夹具的成本。
                    "own_total_s": round(setup + call + teardown, 6),
                    "max_phase_s": round(maxPhase, 6),
                    "outcome": bucket["outcome"],
                    "historical_p50_s": (
                        round(weights.get(bucket["file"], 0.0), 6)
                        if bucket["file"] in weights
                        else ""
                    ),
                }
            )
    rows.sort(key=lambda item: (-item["own_total_s"], item["file"], item["test"]))
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        for index, row in enumerate(rows, start=1):
            row["rank"] = index
            writer.writerow(row)


def writeShards(path: Path, totals: list[dict[str, Any]]) -> None:
    """写 ``shards.csv``。"""
    fieldnames = [
        "attempt", "shard", "run", "sha", "file_count", "unique_file_count",
        "setup_s", "call_s", "teardown_s", "attributed_s", "fixture_s",
        "session_total_s", "collection_s", "unattributed_s",
        "skipped", "failed", "exit_status", "overhead_s", "overhead_share",
        "complete", "valid", "usable_for_comparison", "issues",
    ]
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        for row in totals:
            output = {key: row.get(key, "") for key in fieldnames}
            output["issues"] = " | ".join(row.get("issues") or [])
            for key in ("setup_s", "call_s", "teardown_s", "attributed_s", "fixture_s",
                        "session_total_s", "unattributed_s"):
                output[key] = round(float(row.get(key) or 0.0), 6)
            collection = row.get("collection_s")
            output["collection_s"] = round(float(collection), 6) if collection is not None else ""
            overhead = row.get("overhead_s")
            output["overhead_s"] = round(float(overhead), 6) if overhead is not None else ""
            share = row.get("overhead_share")
            output["overhead_share"] = round(float(share), 6) if share is not None else ""
            writer.writerow(output)


def _formatSeconds(value: float) -> str:
    """秒 ⇒ 人类可读（分:秒）。"""
    if value <= 0:
        return "0s"
    minutes, seconds = divmod(value, 60)
    return f"{int(minutes)}m{seconds:04.1f}s"


def writeFindings(
    path: Path,
    artifacts: list[ShardArtifact],
    totals: list[dict[str, Any]],
    stepTimes: list[tuple[str, float]],
    weights: dict[str, float],
    weightPath: str | None,
) -> None:
    """写 ``findings.md``（结论 + 数据完整性 + 慢项榜 + 问题清单）。"""
    lines: list[str] = []
    lines.append("# 集成测试耗时汇总（T01 · B03 CI 性能专项）")
    lines.append("")
    lines.append("> 本文件由 `scripts/ci/summarize_integration.py` 从**原始采集产物**重建生成。")
    lines.append("> 口径：非 function 作用域夹具成本单列（不进用例自身耗时）；")
    lines.append("> 服务启动 / 依赖安装 / 迁移 / pytest 收集 / 未归因分开统计。")
    lines.append("")

    # ---- 数据完整性 ----
    lines.append("## 1. 数据完整性")
    lines.append("")
    attempts = sorted({artifact.attempt for artifact in artifacts})
    if not attempts:
        lines.append("- ⚠️ **没有任何采集产物**：报告为空。")
    for attempt in attempts:
        shards = [artifact for artifact in artifacts if artifact.attempt == attempt]
        present = sorted(artifact.shard for artifact in shards)
        missing = [
            str(index)
            for index in range(EXPECTED_SHARD_COUNT)
            if str(index) not in present
        ]
        complete = sum(1 for artifact in shards if artifact.isComplete)
        lines.append(
            f"- attempt **{attempt}**：分片 {present}（{len(present)}/{EXPECTED_SHARD_COUNT}），"
            f"完整 {complete} 个"
            + (f"，**缺片 {missing}**" if missing else "")
        )
    lines.append("")

    # ---- 偏斜 ----
    lines.append("## 2. 各轮分片耗时与偏斜")
    lines.append("")
    lines.append(
        "> 只统计**跑完且清单有效**的分片（被取消/超时的分片只用于定位，"
        "不参与完整三轮比较）。"
    )
    lines.append("")
    lines.append("| 轮(attempt) | 分片耗时 | 均值 | 最慢 | 偏斜率 |")
    lines.append("|---|---:|---:|---:|---:|")
    for attempt in attempts:
        shardRows = [
            row
            for row in totals
            if row["attempt"] == attempt and row.get("usable_for_comparison")
        ]
        if not shardRows:
            lines.append(f"| {attempt} | — | — | — | unknown |")
            continue
        durations = [float(row["session_total_s"] or 0.0) for row in shardRows]
        mean = sum(durations) / len(durations) if durations else 0.0
        slowest = max(durations) if durations else 0.0
        skew = (slowest / mean - 1.0) if mean > 0 else None
        detail = " / ".join(
            f"{row['shard']}={_formatSeconds(float(row['session_total_s'] or 0.0))}"
            for row in sorted(shardRows, key=lambda item: str(item["shard"]))
        )
        skewText = f"{skew * 100:.1f}%" if skew is not None else "unknown"
        lines.append(f"| {attempt} | {detail} | {_formatSeconds(mean)} | "
                     f"{_formatSeconds(slowest)} | {skewText} |")
    lines.append("")

    # ---- 归因 ----
    lines.append("## 3. 归因与未归因时间")
    lines.append("")
    lines.append("| 项目 | 秒 | 说明 |")
    lines.append("|---|---:|---|")
    for name, seconds in stepTimes:
        lines.append(f"| {name} | {seconds:.3f} | CI 步骤耗时（单调时钟） |")
    for attempt in attempts:
        shardRows = [row for row in totals if row["attempt"] == attempt]
        if not shardRows:
            continue
        attributed = sum(float(row["attributed_s"] or 0.0) for row in shardRows)
        fixture = sum(float(row["fixture_s"] or 0.0) for row in shardRows)
        unattributed = sum(float(row["unattributed_s"] or 0.0) for row in shardRows)
        collection = [
            float(row["collection_s"]) for row in shardRows if row.get("collection_s") is not None
        ]
        collectionTotal = sum(collection) if collection else None
        lines.append(
            f"| attempt {attempt} · pytest 阶段合计 | {attributed:.3f} | setup+call+teardown |"
        )
        lines.append(
            f"| attempt {attempt} · session fixture 成本 | {fixture:.3f} | "
            "非 function 作用域夹具（不进用例自身耗时） |"
        )
        collectionText = f"{collectionTotal:.3f}" if collectionTotal is not None else "unknown"
        lines.append(f"| attempt {attempt} · pytest 收集 | {collectionText} | collection_seconds |")
        lines.append(
            f"| attempt {attempt} · 未归因 | {unattributed:.3f} | 会话总耗时 − 阶段合计 |"
        )
        overheadRows = [
            row for row in shardRows if row.get("overhead_s") is not None
        ]
        overheadTotal = sum(float(row["overhead_s"]) for row in overheadRows)
        shareTotal = sum(
            float(row["overhead_share"]) for row in overheadRows if row.get("overhead_share")
        )
        shareText = f"{shareTotal * 100:.2f}%" if shareTotal else "unknown"
        lines.append(
            f"| attempt {attempt} · **采集自身开销** | {overheadTotal:.3f} | "
            f"写盘耗时合计（占比 {shareText}；目标 ≤3%） |"
        )
    lines.append("")

    # ---- 慢文件 ----
    lines.append("## 4. 慢文件榜（跨轮中位数）")
    lines.append("")
    perFile: dict[str, dict[str, float]] = {}
    for artifact in artifacts:
        for bucket in aggregateFiles(artifact).values():
            own = (
                bucket.phaseStats.get("setup", {}).get("total", 0.0)
                + bucket.phaseStats.get("call", {}).get("total", 0.0)
                + bucket.phaseStats.get("teardown", {}).get("total", 0.0)
                - bucket.sessionFixtureSeconds
            )
            perFile.setdefault(bucket.file, {})[artifact.attempt] = max(0.0, own)
    ranked = sorted(
        perFile.items(),
        key=lambda item: (-median(list(item[1].values())), item[0]),
    )[:10]
    if not ranked:
        lines.append("- （无数据）")
    else:
        lines.append("| # | 文件 | 中位自身耗时(s) | 各轮 |")
        lines.append("|---:|---|---:|---|")
        for index, (fileName, byAttempt) in enumerate(ranked, start=1):
            detail = " / ".join(
                f"{attempt}={byAttempt[attempt]:.2f}" for attempt in sorted(byAttempt)
            )
            lines.append(
                f"| {index} | {fileName} | {median(list(byAttempt.values())):.2f} | {detail} |"
            )
    lines.append("")
    lines.append(
        "> 排序键是**扣掉 session fixture 成本后的自身耗时**；"
        "session/module/class 级夹具的成本单列在 `file-times.csv` 的 "
        "`session_fixture_s` ⇒ 不会把「首个触发 session fixture 的用例」永久当成慢文件。"
    )
    lines.append("")

    # ---- 慢用例 ----
    lines.append("## 5. 慢用例榜（按用例自身耗时，前 10）")
    lines.append("")
    slowRows: list[dict[str, Any]] = []
    for artifact in artifacts:
        for bucket in aggregateTests(artifact):
            setup = bucket["phases"].get("setup", {}).get("total", 0.0)
            call = bucket["phases"].get("call", {}).get("total", 0.0)
            teardown = bucket["phases"].get("teardown", {}).get("total", 0.0)
            slowRows.append(
                {
                    "file": bucket["file"],
                    "test": bucket["test"],
                    "attempt": artifact.attempt,
                    "own_total_s": setup + call + teardown,
                }
            )
    slowRows.sort(key=lambda item: (-item["own_total_s"], item["file"], item["test"]))
    if not slowRows:
        lines.append("- （无数据）")
    else:
        lines.append("| # | 用例 | 轮 | 自身耗时(s) |")
        lines.append("|---:|---|---|---:|")
        for index, row in enumerate(slowRows[:10], start=1):
            # ``test`` 已经含文件前缀（仓库相对 nodeid）⇒ 这里只显示函数/类部分。
            testLabel = str(row["test"]).split("::", 1)[-1]
            lines.append(
                f"| {index} | {row['file']} :: {testLabel} | {row['attempt']} | "
                f"{row['own_total_s']:.2f} |"
            )
    lines.append("")

    # ---- 外部依赖操作 ----
    lines.append("## 6. 外部依赖操作耗时")
    lines.append("")
    operationRows: dict[tuple[str, str], list[float]] = {}
    for artifact in artifacts:
        for row in artifact.operations:
            key = (str(row.get("service") or "unknown"), str(row.get("operation") or "unknown"))
            operationRows.setdefault(key, []).append(float(row.get("elapsed_ms") or 0.0))
    if not operationRows:
        lines.append("- （无操作采集数据）")
    else:
        lines.append("| 服务 | 操作 | 次数 | 合计(ms) | P95(ms) | 最大(ms) |")
        lines.append("|---|---|---:|---:|---:|---:|")
        for (service, operation), values in sorted(
            operationRows.items(), key=lambda item: -sum(item[1])
        ):
            lines.append(
                f"| {service} | {operation} | {len(values)} | {sum(values):.1f} | "
                f"{percentile(values, 0.95):.1f} | {max(values):.1f} |"
            )
    lines.append("")
    lines.append(
        "> `rpc_count` 恒为 `unknown`（SDK 内部重试不可观测）；"
        "一次客户端调用 ≠ 一次 RPC。`Collection.flush` 与 `MilvusClient.flush` 是两个操作名。"
    )
    lines.append("")

    # ---- 问题清单 ----
    lines.append("## 7. 问题清单（数据质量）")
    lines.append("")
    issues: list[str] = []
    for artifact in artifacts:
        for issue in artifact.issues:
            issues.append(f"- attempt {artifact.attempt} / shard {artifact.shard}：{issue}")
    if weightPath:
        known = set(weights)
        stale = sorted(name for name in known if name not in perFile)
        lines.append(
            f"- 历史权重文件 `{weightPath}`：{len(known)} 条；"
            f"其中 {len(stale)} 条**本轮没出现**（旧权重，已忽略，不影响排行）"
            + (
                "：" + ", ".join(stale[:10]) + ("…" if len(stale) > 10 else "")
                if stale
                else ""
            )
        )
        newFiles = sorted(name for name in perFile if name not in known)
        if newFiles:
            lines.append(
                f"- 本轮新增文件 {len(newFiles)} 个（历史权重里没有 ⇒ 无对照值）："
                + ", ".join(newFiles[:10])
                + ("…" if len(newFiles) > 10 else "")
            )
    if not issues:
        lines.append("- （无）")
    else:
        lines.extend(issues)
    lines.append("")

    lines.append("## 8. 未测项与决定")
    lines.append("")
    lines.append("- 未测项：以报告生成时的实际数据为准（见第 1 节「数据完整性」）。")
    lines.append("- 本报告**只做采集与归因**，不含任何优化项（优化另提 PR）。")
    lines.append("- 分片算法未改动（仍是「排序后下标 mod 4」），限额/超时/覆盖门槛均未改动。")
    lines.append("")

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def loadWeights(weightPath: str | None) -> dict[str, float]:
    """读历史权重（``{文件: 秒}``）。文件不存在 ⇒ 空。

    ⚠️ 历史权重**只作对照列**，不参与任何排名与分片决策
    （T05「先模拟后切换」尚未启动 ⇒ 本包不切分片算法）。
    """
    if not weightPath:
        return {}
    path = Path(weightPath)
    if not path.exists():
        return {}
    payload = readJson(path)
    if not payload:
        return {}
    weights: dict[str, float] = {}
    for name, value in payload.items():
        try:
            weights[str(name)] = float(value)
        except (TypeError, ValueError):
            continue
    return weights


def main(argv: list[str] | None = None) -> int:
    """命令行入口。"""
    parser = argparse.ArgumentParser(description="集成测试耗时汇总")
    parser.add_argument("roots", nargs="+", help="原始采集产物目录（可给多个）")
    parser.add_argument("--out", required=True, help="输出目录")
    parser.add_argument("--weights", default=None, help="历史权重 JSON（仅作对照列）")
    args = parser.parse_args(argv)

    roots = [Path(root) for root in args.roots]
    outDir = Path(args.out)
    outDir.mkdir(parents=True, exist_ok=True)

    artifacts = [loadShardArtifact(path) for path in discoverShardDirs(roots)]
    artifacts.sort(key=lambda item: (item.attempt, item.shard))
    totals = [shardTotals(artifact) for artifact in artifacts]
    stepTimes = loadStepTimes(roots)
    weights = loadWeights(args.weights)

    writeFileTimes(outDir / "file-times.csv", artifacts, weights)
    writeSlowTests(outDir / "slow-tests.csv", artifacts, weights)
    writeShards(outDir / "shards.csv", totals)
    writeFindings(outDir / "findings.md", artifacts, totals, stepTimes, weights, args.weights)

    print(f"分片产物 {len(artifacts)} 份，输出目录 {outDir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
