"""`scripts/ci/analyze_three_rounds.py` 的**行为**守卫（V1.4 · B05）。

B05 的核心交付是「**据原始产物复核**统计区间与调用总量」——
也就是说：脚本必须**自己从 job 级产物重算**，而不是引用任何历史报告里的数字。

本守卫覆盖：

- **偏斜复算口径**：最慢分片 ÷ 均值 − 1；三轮分别算；**作业墙钟与 pytest 时间不混用**；
- **分片顺序**：归档里 job 的顺序是 GitHub 的完成顺序 ⇒ 脚本必须**按分片号**归位
  （否则会把「分片 3 的时间」当成「分片 0 的时间」⇒ 偏斜算错且 argmax 判错）；
- **调用总量核对（B05-C01）**：逐轮相等才允许谈切分片；不等 ⇒ 列缺件、**不切**；
- **缺片识别**：某轮少一个分片 ⇒ 该轮不参与三轮比较；
- **区间**：bootstrap 区间落在观测范围内；测量噪声区间远窄于轮次间差异
  （⇒ 差异是**真实的**环境差异，不是时间戳抖动）；
- **离线模拟（T05）**：模拟**只产出对照**、不改动现行算法；模拟偏斜按定义 ≤ 现行偏斜；
  「失效时全局统一回退原算法」的约束存在。

⚠️ 全部用**合成产物**：不连网络、不连数据库、不依赖 GitHub。
"""

from __future__ import annotations

import csv
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[4]
_SCRIPT_PATH = _REPO_ROOT / "scripts" / "ci" / "analyze_three_rounds.py"


def _loadAnalyzer():
    """按文件路径加载被测脚本（它不在 backend 的 import 路径上）。

    ⚠️ 必须先塞进 ``sys.modules``：``@dataclass`` 会回头查
    ``sys.modules[cls.__module__].__dict__`` ⇒ 没登记 ⇒ AttributeError。
    """
    spec = importlib.util.spec_from_file_location("analyze_three_rounds_under_test", _SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


analyzer = _loadAnalyzer()


# ---------------------------------------------------------------------------
# 合成产物
# ---------------------------------------------------------------------------


def _job(name: str, start: str, end: str, conclusion: str = "success") -> dict[str, Any]:
    """一个 job 的原始 JSON（形态与归档里的 ``round<N>_jobs.json`` 一致）。"""
    return {
        "attempt": None,
        "completedAt": end,
        "conclusion": conclusion,
        "name": name,
        "startedAt": start,
    }


def _writeRounds(roundsDir: Path, payloads: dict[int, list[dict[str, Any]]]) -> Path:
    """写 ``round<N>_jobs.json``（一行一个 JSON 对象）。"""
    roundsDir.mkdir(parents=True, exist_ok=True)
    for index, jobs in payloads.items():
        path = roundsDir / f"round{index}_jobs.json"
        path.write_text(
            "\n".join(json.dumps(job) for job in jobs) + "\n",
            encoding="utf-8",
        )
    return roundsDir


def _fourShardJobs(walls: dict[int, int], start: str = "2026-12-17T10:00:00Z") -> list[dict[str, Any]]:
    """按给定墙钟（秒）造四个 integration 分片 job。

    ⚠️ **故意乱序**（GitHub 的完成顺序）：用来验证脚本按分片号归位。
    """
    from datetime import datetime, timedelta

    base = datetime.strptime(start, "%Y-%m-%dT%H:%M:%SZ")
    jobs = []
    for shard, wall in walls.items():
        began = base + timedelta(seconds=shard)
        ended = began + timedelta(seconds=wall)
        jobs.append(
            _job(
                f"Backend / integration shard {shard}",
                began.strftime("%Y-%m-%dT%H:%M:%SZ"),
                ended.strftime("%Y-%m-%dT%H:%M:%SZ"),
            )
        )
    jobs.reverse()
    return jobs


# ---------------------------------------------------------------------------
# 偏斜复算
# ---------------------------------------------------------------------------


def test_skew_is_slowest_over_mean_minus_one(tmp_path: Path) -> None:
    """偏斜 = 最慢分片 ÷ 均值 − 1（不是最慢 ÷ 最慢，不是方差）。"""
    roundsDir = _writeRounds(
        tmp_path / "rounds", {1: _fourShardJobs({0: 100, 1: 200, 2: 300, 3: 400})}
    )
    rounds = analyzer.loadRounds(roundsDir)
    stats = analyzer.computeSkew(rounds)[0]

    assert stats.shardWalls == (100.0, 200.0, 300.0, 400.0)
    assert stats.meanWall == pytest.approx(250.0)
    assert stats.maxWall == pytest.approx(400.0)
    assert stats.skew == pytest.approx(400.0 / 250.0 - 1.0)


def test_shards_are_indexed_by_shard_number_not_by_file_order(tmp_path: Path) -> None:
    """归档里 job 是**完成顺序** ⇒ 脚本必须按分片号归位。

    回归症状：把「分片 3 的时间」当成「分片 0 的时间」⇒
    最慢分片与 argmax 全错 ⇒ 偏斜结论反了。
    """
    roundsDir = _writeRounds(
        tmp_path / "rounds", {1: _fourShardJobs({0: 100, 1: 200, 2: 300, 3: 400})}
    )
    rounds = analyzer.loadRounds(roundsDir)
    stats = analyzer.computeSkew(rounds)[0]

    assert stats.shardWalls == (100.0, 200.0, 300.0, 400.0)
    assert stats.maxWall == pytest.approx(400.0)
    assert stats.skew == pytest.approx(0.6)


def test_pytest_time_and_job_wall_are_not_mixed(tmp_path: Path) -> None:
    """作业墙钟与 pytest 时间**分别**报，不互相替代（B05-C02）。"""
    roundsDir = _writeRounds(
        tmp_path / "rounds", {1: _fourShardJobs({0: 100, 1: 200, 2: 300, 3: 400})}
    )
    rounds = analyzer.loadRounds(roundsDir)
    stats = analyzer.computeSkew(rounds)[0]

    # 没有采集产物 ⇒ pytest 口径**没有值**（不是 0，也不是拿墙钟顶替）。
    assert stats.pytestSeconds == {}
    assert stats.pytestSkew is None

    # 给了 pytest 时间 ⇒ 两个口径各自成立，且值不同（证明没混用）。
    withPytest = analyzer.SkewStats(
        roundIndex=1,
        shardWalls=stats.shardWalls,
        pytestSeconds={0: 10.0, 1: 20.0, 2: 30.0, 3: 40.0},
    )
    assert withPytest.skew == pytest.approx(0.6)
    assert withPytest.pytestSkew == pytest.approx(0.6)

    # 只有部分分片有 pytest 时间 ⇒ 整个口径不可用（不拿残缺数据算偏斜）。
    partial = analyzer.SkewStats(roundIndex=1, shardWalls=stats.shardWalls, pytestSeconds={0: 10.0})
    assert partial.pytestSkew is None


def test_each_round_is_computed_separately(tmp_path: Path) -> None:
    """三轮分别算，不合并（B05-C02「三轮分别计算」）。"""
    roundsDir = _writeRounds(
        tmp_path / "rounds",
        {
            1: _fourShardJobs({0: 100, 1: 200, 2: 300, 3: 400}),
            2: _fourShardJobs({0: 400, 1: 300, 2: 200, 3: 100}),
            3: _fourShardJobs({0: 100, 1: 200, 2: 300, 3: 400}),
        },
    )
    stats = analyzer.computeSkew(analyzer.loadRounds(roundsDir))

    assert [item.roundIndex for item in stats] == [1, 2, 3]
    assert stats[0].skew == pytest.approx(0.6)
    assert stats[1].skew == pytest.approx(0.6)


# ---------------------------------------------------------------------------
# 调用总量核对（B05-C01）
# ---------------------------------------------------------------------------


def _logWithSummary(path: Path, passed: int, skipped: int) -> Path:
    """造一份含 pytest 汇总行的 CI job 日志。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "2026-12-17T10:00:00.0000000Z some noise\n"
        f"2026-12-17T10:30:00.0000000Z {passed} passed, {skipped} skipped, 10 warnings in 100.00s (0:01:40)\n",
        encoding="utf-8",
    )
    return path


def test_call_volume_is_equal_across_rounds(tmp_path: Path) -> None:
    """三轮调用总量逐轮相等 ⇒ T05 前置条件满足。"""
    roundsDir = _writeRounds(
        tmp_path / "rounds",
        {index: _fourShardJobs({0: 100, 1: 200, 2: 300, 3: 400}) for index in (1, 2, 3)},
    )
    logsRoot = tmp_path / "logs"
    for index in (1, 2, 3):
        for shard in range(4):
            _logWithSummary(logsRoot / str(index) / f"x integration shard {shard}.txt", 100, 2)

    rounds = analyzer.loadRounds(roundsDir)
    volumes = [
        analyzer.readCallVolume(index, logsRoot / str(index)) for index in sorted(rounds)
    ]

    assert {volume.collected for volume in volumes} == {408}
    assert all(volume.perShard.keys() == {0, 1, 2, 3} for volume in volumes)


def test_call_volume_difference_blocks_shard_switch(tmp_path: Path) -> None:
    """调用总量不等 ⇒ **不切分片**，只列缺件（B05-C01）。"""
    roundsDir = _writeRounds(
        tmp_path / "rounds",
        {index: _fourShardJobs({0: 100, 1: 200, 2: 300, 3: 400}) for index in (1, 2, 3)},
    )
    logsRoot = tmp_path / "logs"
    for index in (1, 2, 3):
        for shard in range(4):
            # 第三轮少跑了一个分片的用例 ⇒ 调用总量不等。
            passed = 100 if not (index == 3 and shard == 2) else 80
            _logWithSummary(logsRoot / str(index) / f"x integration shard {shard}.txt", passed, 2)

    rounds = analyzer.loadRounds(roundsDir)
    volumes = [
        analyzer.readCallVolume(index, logsRoot / str(index)) for index in sorted(rounds)
    ]

    assert volumes[0].collected != volumes[2].collected

    outDir = tmp_path / "out"
    analyzer.main(
        [
            "--rounds",
            str(roundsDir),
            "--out",
            str(outDir),
            "--logs-root",
            str(logsRoot),
        ]
    )
    findings = (outDir / "findings.md").read_text(encoding="utf-8")
    assert "T05 前置条件不满足" in findings
    assert "不切分片" in findings


def test_missing_shard_is_detected_and_excluded(tmp_path: Path) -> None:
    """某轮缺一个分片 ⇒ 该轮被识别为缺片，不参与三轮比较。"""
    roundsDir = _writeRounds(
        tmp_path / "rounds",
        {
            1: _fourShardJobs({0: 100, 1: 200, 2: 300, 3: 400}),
            2: _fourShardJobs({0: 100, 1: 200, 2: 300}),  # 缺 shard 3
            3: _fourShardJobs({0: 100, 1: 200, 2: 300, 3: 400}),
        },
    )
    rounds = analyzer.loadRounds(roundsDir)

    # 第 2 轮缺 shard 3 ⇒ 缺片被识别；第 1、3 轮完整。
    assert rounds[2].missingShards == (3,)
    assert rounds[1].missingShards == ()
    assert rounds[3].missingShards == ()
    assert len(rounds[2].integrationJobs) == 3
    assert len(rounds[1].integrationJobs) == 4


# ---------------------------------------------------------------------------
# 区间
# ---------------------------------------------------------------------------


def test_bootstrap_interval_is_within_observed_range() -> None:
    """bootstrap 区间落在观测范围内（n 小时区间本质是观测范围）。"""
    values = [0.1668, 0.5898, 0.4847]
    low, high = analyzer.bootstrapMeanCI(values)

    assert min(values) <= low <= high <= max(values)


def test_measurement_noise_interval_is_narrower_than_round_variation() -> None:
    """测量噪声（时间戳 1s）远窄于轮次间差异 ⇒ 差异是**真实的**。

    这条是「不要以单次最慢用例认定根因」的对偶：
    若两者同宽 ⇒ 观察到的偏斜可能只是计时抖动。
    """
    walls = [3387.0, 2632.0, 2954.0, 2638.0]
    noiseLow, noiseHigh = analyzer.measurementNoiseInterval(walls)
    noiseWidth = noiseHigh - noiseLow

    roundWidth = max(0.1668, 0.5898, 0.4847) - min(0.1668, 0.5898, 0.4847)
    assert noiseWidth < 0.01
    assert noiseWidth < roundWidth / 10.0


# ---------------------------------------------------------------------------
# 离线模拟（T05）
# ---------------------------------------------------------------------------


def test_lpt_simulation_balances_loads_better_than_current(tmp_path: Path) -> None:
    """模拟方案（LPT 降序）的偏斜 ≤ 现行方案。"""
    filesByShard = {0: ["a", "b"], 1: ["c"], 2: ["d"], 3: ["e"]}
    weights = {"a": 100.0, "b": 100.0, "c": 50.0, "d": 50.0, "e": 50.0}

    current = analyzer.currentPlan(filesByShard, weights)
    simulated = analyzer.simulateLptPlan(weights, filesByShard, fallbackMedian=50.0)

    assert current.skew() > 0.0
    assert simulated.skew() <= current.skew()
    assert set(simulated.assignment) == set(weights)


def test_simulation_preserves_file_uniqueness_and_shard_count(tmp_path: Path) -> None:
    """模拟不得丢文件、不得重复放文件。"""
    filesByShard = {shard: [f"f{shard}_{index}" for index in range(4)] for shard in range(4)}
    weights = {file: float(index + 1) for index, file in enumerate(sorted(sum(filesByShard.values(), [])))}

    simulated = analyzer.simulateLptPlan(weights, filesByShard, fallbackMedian=0.0)

    assert len(simulated.assignment) == len(weights)
    for file in weights:
        assert file in simulated.assignment
    assert set(simulated.assignment.values()) <= {0, 1, 2, 3}


def test_simulation_keeps_every_shard_non_empty(tmp_path: Path) -> None:
    """模拟不得让某个分片空掉（空分片在 CI 里会直接失败）。"""
    filesByShard = {0: [f"f{index}" for index in range(8)]}
    weights = {file: 100.0 for file in filesByShard[0]}

    simulated = analyzer.simulateLptPlan(weights, filesByShard, fallbackMedian=0.0)

    occupied = set(simulated.assignment.values())
    assert len(occupied) == 4


def test_simulation_uses_fallback_median_for_unknown_files() -> None:
    """无耗时数据的新文件 ⇒ 用兜底中位数（任务书 B05.04「新文件用同类中位数」）。

    ⚠️ 兜底值必须**同时**进入「排序时的权重」与「负载累加」——
    两处口径不一致 ⇒ 预测负载与实际分到的文件对不上（曾被守卫抓到）。
    """
    filesByShard = {0: ["known"], 1: ["unknown"]}
    weights = {"known": 100.0}

    simulated = analyzer.simulateLptPlan(weights, filesByShard, fallbackMedian=42.0)

    assert simulated.assignment["unknown"] in {0, 1, 2, 3}
    assert simulated.effectiveWeights["unknown"] == pytest.approx(42.0)
    loads = simulated.loads()
    assert sum(loads) == pytest.approx(142.0)


def test_simulation_does_not_modify_the_current_algorithm(tmp_path: Path) -> None:
    """模拟**只是对照**：现行方案对象不被改动（不可变语义）。"""
    filesByShard = {0: ["a"], 1: ["b"]}
    weights = {"a": 10.0, "b": 20.0}

    current = analyzer.currentPlan(filesByShard, weights)
    before = dict(current.assignment)
    analyzer.simulateLptPlan(weights, filesByShard, fallbackMedian=0.0)

    assert current.assignment == before
    assert current.name == "current-index-mod-4"


# ---------------------------------------------------------------------------
# 偏斜来源判定（静态预测 vs 实测残差）
# ---------------------------------------------------------------------------


def test_static_cross_check_distinguishes_weight_from_environment(tmp_path: Path) -> None:
    """残差表能把「文件分布造成的偏斜」与「运行环境造成的偏斜」分开。

    * 残差小 + 最慢分片一致 ⇒ 偏斜由**文件分布**解释（换分片算法有用）；
    * 残差大 + 最慢分片**不一致** ⇒ 偏斜由**运行环境**解释（换分片算法没用）。
    """
    filesByShard = {0: ["a"], 1: ["b"], 2: ["c"], 3: ["d"]}
    weights = {"a": 100.0, "b": 400.0, "c": 100.0, "d": 100.0}

    # 与静态预测一致 ⇒ 残差 ~0、最慢分片一致（文件分布解释）。
    matching = {1: (110.0, 410.0, 110.0, 110.0)}
    # 与静态预测不一致 ⇒ 残差大、最慢分片不同（环境解释）。
    mismatching = {1: (110.0, 110.0, 410.0, 110.0)}

    outPath = tmp_path / "cross.csv"
    analyzer.writeStaticCrossCheck(outPath, matching, weights, filesByShard)
    with outPath.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert rows
    assert all(row["argmax_agrees"] == "True" for row in rows)
    assert all(abs(float(row["residual_s"])) < 20.0 for row in rows)

    analyzer.writeStaticCrossCheck(outPath, mismatching, weights, filesByShard)
    with outPath.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert any(row["argmax_agrees"] == "False" for row in rows)


def test_static_cross_check_is_empty_without_weights(tmp_path: Path) -> None:
    """没有耗时数据 ⇒ 残差表只有表头（不产出误导性的零残差）。"""
    outPath = tmp_path / "cross.csv"
    analyzer.writeStaticCrossCheck(outPath, {1: (1.0, 2.0, 3.0, 4.0)}, {}, {})

    with outPath.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert rows == []


# ---------------------------------------------------------------------------
# 端到端
# ---------------------------------------------------------------------------


def test_end_to_end_writes_all_reports(tmp_path: Path) -> None:
    """端到端：四张报表齐备，且偏斜是**脚本自己算的**。"""
    roundsDir = _writeRounds(
        tmp_path / "rounds",
        {
            1: _fourShardJobs({0: 3387, 1: 2632, 2: 2954, 3: 2638}),
            2: _fourShardJobs({0: 2032, 1: 4217, 2: 2473, 3: 1888}),
            3: _fourShardJobs({0: 2042, 1: 4184, 2: 2710, 3: 2336}),
        },
    )
    logsRoot = tmp_path / "logs"
    for index in (1, 2, 3):
        for shard in range(4):
            _logWithSummary(logsRoot / str(index) / f"x integration shard {shard}.txt", 100, 2)

    outDir = tmp_path / "out"
    exitCode = analyzer.main(
        ["--rounds", str(roundsDir), "--out", str(outDir), "--logs-root", str(logsRoot)]
    )
    assert exitCode == 0

    for name in ("round-skew.csv", "call-volume.csv", "findings.md"):
        assert (outDir / name).is_file(), name

    with (outDir / "round-skew.csv").open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert [row["round"] for row in rows] == ["1", "2", "3"]
    # 偏斜由脚本从 job 产物重算（不是抄任何历史报告）。
    assert float(rows[0]["skew_wall_pct"]) == pytest.approx(16.68, abs=0.01)
    assert float(rows[1]["skew_wall_pct"]) == pytest.approx(58.98, abs=0.01)
    assert float(rows[2]["skew_wall_pct"]) == pytest.approx(48.47, abs=0.01)

    findings = (outDir / "findings.md").read_text(encoding="utf-8")
    assert "调用总量逐轮相同" in findings
    assert "连续三轮偏斜均 > 15%" in findings
