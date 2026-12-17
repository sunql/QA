"""`scripts/ci/summarize_integration.py` 的**行为**守卫（T06 · B03 CI 性能专项）。

T06 要求（逐条对应下面的用例）：

- **性能报告可从原始产物重建** ⇒ 只喂原始产物目录 ⇒ 四个报表都能重建出来；
- 覆盖 **成功 / 失败 / 跳过 / setup 失败 / 取消** 五种情形；
- **非零退出码与完成标记语义不变** ⇒ 由 ``test_ci_perf_workflow.py`` 守卫；
- 新增脚本测试至少覆盖 **空清单 / 重复文件 / 缺片 / 旧权重 / 新文件 / 取消**。

⚠️ 这里**不**连任何外部服务：全部用合成产物目录 ⇒ 快、稳、可重复。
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
_SCRIPT_PATH = _REPO_ROOT / "scripts" / "ci" / "summarize_integration.py"


def _loadSummarizer():
    """按文件路径加载被测脚本（它不在 backend 的 import 路径上）。

    ⚠️ 必须先塞进 ``sys.modules``：``@dataclass`` 会回头查
    ``sys.modules[cls.__module__].__dict__`` ⇒ 没登记 ⇒ AttributeError。
    """
    spec = importlib.util.spec_from_file_location("summarize_integration_under_test", _SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


summarizer = _loadSummarizer()


def _phaseRow(
    fileName: str,
    testName: str,
    phase: str,
    outcome: str,
    seconds: float,
    case: str = "case000000000000000",
) -> dict[str, Any]:
    """构造一条 phase 行（字段与插件写出的完全一致）。"""
    return {
        "kind": "phase",
        "file": fileName,
        "test": f"{fileName}::{testName}",
        "case": case,
        "phase": phase,
        "outcome": outcome,
        "seconds": seconds,
        "timestamp": 0.0,
    }


def _writeShard(
    root: Path,
    *,
    sha: str = "sha1",
    run: str = "1000",
    attempt: str = "1",
    shard: str = "0",
    files: list[str] | None = None,
    phases: list[dict[str, Any]] | None = None,
    operations: list[dict[str, Any]] | None = None,
    session: bool = True,
    exitStatus: int = 0,
    totalSeconds: float = 100.0,
    collectionSeconds: float = 5.0,
) -> Path:
    """写一个分片产物目录。"""
    shardDir = root / sha / run / attempt / shard
    shardDir.mkdir(parents=True, exist_ok=True)
    fileList = files if files is not None else ["backend/app/tests/integration/test_a.py"]
    (shardDir / "files.nul").write_bytes(
        b"".join(name.encode("utf-8") + b"\0" for name in fileList)
    )
    (shardDir / "files.txt").write_text("\n".join(fileList) + "\n", encoding="utf-8")
    phaseList = phases if phases is not None else []
    (shardDir / "phases.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in phaseList),
        encoding="utf-8",
    )
    if operations:
        (shardDir / "operations.jsonl").write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in operations),
            encoding="utf-8",
        )
    if session:
        (shardDir / "session.json").write_text(
            json.dumps(
                {
                    "run": run,
                    "attempt": attempt,
                    "shard": shard,
                    "sha": sha,
                    "exit_status": exitStatus,
                    "total_seconds": totalSeconds,
                    "collection_seconds": collectionSeconds,
                }
            ),
            encoding="utf-8",
        )
    return shardDir


def _readCsv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


# ---------------------------------------------------------------------------
# 重建能力
# ---------------------------------------------------------------------------


def test_report_is_rebuilt_from_raw_artifacts(tmp_path: Path) -> None:
    """只喂原始产物 ⇒ 四个报表都能重建出来。"""
    root = tmp_path / "artifacts"
    _writeShard(
        root,
        shard="0",
        files=["backend/app/tests/integration/test_a.py"],
        phases=[
            _phaseRow("backend/app/tests/integration/test_a.py", "test_pass", "setup", "passed", 1.0),
            _phaseRow("backend/app/tests/integration/test_a.py", "test_pass", "call", "passed", 2.0),
            _phaseRow("backend/app/tests/integration/test_a.py", "test_pass", "teardown", "passed", 0.5),
        ],
    )
    outDir = tmp_path / "out"

    exitCode = summarizer.main([str(root), "--out", str(outDir)])

    assert exitCode == 0
    for name in ("file-times.csv", "slow-tests.csv", "shards.csv", "findings.md"):
        assert (outDir / name).exists(), f"缺少 {name}"

    fileRows = _readCsv(outDir / "file-times.csv")
    assert len(fileRows) == 1
    assert fileRows[0]["file"] == "backend/app/tests/integration/test_a.py"
    assert float(fileRows[0]["call_total_s"]) == 2.0
    assert float(fileRows[0]["setup_p95_s"]) == 1.0
    assert float(fileRows[0]["call_max_s"]) == 2.0

    slowRows = _readCsv(outDir / "slow-tests.csv")
    assert slowRows and slowRows[0]["test"].endswith("::test_pass")

    shardRows = _readCsv(outDir / "shards.csv")
    assert len(shardRows) == 1
    assert shardRows[0]["complete"] == "True"
    assert shardRows[0]["usable_for_comparison"] == "True"


@pytest.mark.parametrize(
    ("outcome", "phase"),
    [
        ("passed", "call"),
        ("failed", "call"),
        ("skipped", "call"),
        ("failed", "setup"),
    ],
)
def test_report_covers_success_failure_skip_and_setup_failure(
    tmp_path: Path, outcome: str, phase: str
) -> None:
    """成功 / 失败 / 跳过 / setup 失败 四种情形都能进报表。"""
    root = tmp_path / "artifacts"
    _writeShard(
        root,
        shard="0",
        phases=[
            _phaseRow("backend/app/tests/integration/test_a.py", "test_case", "setup", "passed", 0.2),
            _phaseRow("backend/app/tests/integration/test_a.py", "test_case", phase, outcome, 1.5),
        ],
        exitStatus=0 if outcome == "passed" else 1,
    )
    outDir = tmp_path / "out"
    summarizer.main([str(root), "--out", str(outDir)])

    shardRows = _readCsv(outDir / "shards.csv")
    assert shardRows[0]["failed"] == ("1" if outcome == "failed" else "0")
    assert shardRows[0]["skipped"] == ("1" if outcome == "skipped" else "0")

    slowRows = _readCsv(outDir / "slow-tests.csv")
    assert slowRows[0]["outcome"] == outcome


def test_cancelled_shard_is_flagged_and_excluded_from_comparison(tmp_path: Path) -> None:
    """被取消的分片（缺 ``session.json``）⇒ 标 incomplete，**不参与**三轮比较。"""
    root = tmp_path / "artifacts"
    _writeShard(root, shard="0", totalSeconds=100.0)
    _writeShard(root, shard="1", session=False)  # 取消：没有 session.json

    outDir = tmp_path / "out"
    summarizer.main([str(root), "--out", str(outDir)])

    shardRows = _readCsv(outDir / "shards.csv")
    cancelled = [row for row in shardRows if row["shard"] == "1"][0]
    assert cancelled["complete"] == "False"
    assert cancelled["usable_for_comparison"] == "False"
    assert "缺 session.json" in cancelled["issues"]

    findings = (outDir / "findings.md").read_text(encoding="utf-8")
    assert "缺 session.json" in findings


# ---------------------------------------------------------------------------
# T06 点名的六种清单/权重情形
# ---------------------------------------------------------------------------


def test_empty_manifest_is_reported(tmp_path: Path) -> None:
    """空清单 ⇒ 报问题（CI 里对应步骤会直接失败）。"""
    root = tmp_path / "artifacts"
    _writeShard(root, shard="0", files=[], phases=[])

    outDir = tmp_path / "out"
    summarizer.main([str(root), "--out", str(outDir)])

    shardRows = _readCsv(outDir / "shards.csv")
    assert "空清单" in shardRows[0]["issues"]
    assert shardRows[0]["valid"] == "False"
    assert shardRows[0]["usable_for_comparison"] == "False"


def test_duplicate_files_are_reported_and_counted_once(tmp_path: Path) -> None:
    """重复文件 ⇒ 报问题，且**只计一次**。"""
    root = tmp_path / "artifacts"
    duplicated = "backend/app/tests/integration/test_a.py"
    _writeShard(
        root,
        shard="0",
        files=[duplicated, duplicated],
        phases=[_phaseRow(duplicated, "test_x", "call", "passed", 1.0)],
    )

    outDir = tmp_path / "out"
    summarizer.main([str(root), "--out", str(outDir)])

    shardRows = _readCsv(outDir / "shards.csv")
    assert "重复文件" in shardRows[0]["issues"]
    assert shardRows[0]["file_count"] == "2"
    assert shardRows[0]["unique_file_count"] == "1"

    fileRows = _readCsv(outDir / "file-times.csv")
    assert len(fileRows) == 1, "重复文件不得导致重复计数"


def test_missing_shard_is_reported(tmp_path: Path) -> None:
    """缺片 ⇒ 在报告里点名（不能默默当成「这轮只有 1 片」）。"""
    root = tmp_path / "artifacts"
    _writeShard(root, shard="0")
    _writeShard(root, shard="2")

    outDir = tmp_path / "out"
    summarizer.main([str(root), "--out", str(outDir)])

    findings = (outDir / "findings.md").read_text(encoding="utf-8")
    assert "缺片" in findings
    assert "'1'" in findings or "1" in findings


def test_old_weights_are_ignored_for_current_ranking(tmp_path: Path) -> None:
    """历史权重（**旧版本**的）只作对照列，不影响排行；过期条目被忽略。"""
    root = tmp_path / "artifacts"
    current = "backend/app/tests/integration/test_a.py"
    _writeShard(
        root,
        shard="0",
        files=[current],
        phases=[_phaseRow(current, "test_x", "call", "passed", 1.0)],
    )
    weightsPath = tmp_path / "weights.json"
    weightsPath.write_text(
        json.dumps({current: 2.0, "backend/app/tests/integration/test_gone.py": 99.0}),
        encoding="utf-8",
    )

    outDir = tmp_path / "out"
    summarizer.main([str(root), "--out", str(outDir), "--weights", str(weightsPath)])

    fileRows = _readCsv(outDir / "file-times.csv")
    assert fileRows[0]["historical_p50_s"] == "2.0"

    findings = (outDir / "findings.md").read_text(encoding="utf-8")
    assert "旧权重" in findings
    assert "test_gone.py" in findings


def test_new_files_without_history_are_reported(tmp_path: Path) -> None:
    """历史权重里没有的**新文件** ⇒ 对照列为空，并被点名。"""
    root = tmp_path / "artifacts"
    fresh = "backend/app/tests/integration/test_new.py"
    _writeShard(
        root,
        shard="0",
        files=[fresh],
        phases=[_phaseRow(fresh, "test_x", "call", "passed", 1.0)],
    )
    weightsPath = tmp_path / "weights.json"
    weightsPath.write_text(
        json.dumps({"backend/app/tests/integration/test_old.py": 3.0}), encoding="utf-8"
    )

    outDir = tmp_path / "out"
    summarizer.main([str(root), "--out", str(outDir), "--weights", str(weightsPath)])

    fileRows = _readCsv(outDir / "file-times.csv")
    assert fileRows[0]["historical_p50_s"] == ""

    findings = (outDir / "findings.md").read_text(encoding="utf-8")
    assert "新增文件" in findings
    assert "test_new.py" in findings


# ---------------------------------------------------------------------------
# 口径
# ---------------------------------------------------------------------------


def test_session_fixture_cost_is_not_charged_to_the_test(tmp_path: Path) -> None:
    """session fixture 的成本单列 ⇒ 不把首个触发它的用例永久当成慢文件。"""
    root = tmp_path / "artifacts"
    target = "backend/app/tests/integration/test_a.py"
    _writeShard(
        root,
        shard="0",
        files=[target],
        phases=[
            _phaseRow(target, "test_first", "setup", "passed", 30.0),
            _phaseRow(target, "test_first", "call", "passed", 1.0),
            {
                "kind": "fixture",
                "scope": "session",
                "fixture": "heavySessionFixture",
                "file": target,
                "test": f"{target}::test_first",
                "case": "case000000000000000",
                "phase": "setup",
                "outcome": "ok",
                "seconds": 28.0,
                "timestamp": 0.0,
            },
        ],
    )

    outDir = tmp_path / "out"
    summarizer.main([str(root), "--out", str(outDir)])

    fileRows = _readCsv(outDir / "file-times.csv")
    assert float(fileRows[0]["session_fixture_s"]) == 28.0
    assert float(fileRows[0]["own_setup_total_s"]) == 2.0

    slowRows = _readCsv(outDir / "slow-tests.csv")
    assert float(slowRows[0]["own_total_s"]) == 31.0

    findings = (outDir / "findings.md").read_text(encoding="utf-8")
    assert "session fixture" in findings


def test_step_times_are_reported_separately(tmp_path: Path) -> None:
    """服务启动 / 依赖安装 与用例耗时**分开**报。"""
    root = tmp_path / "artifacts"
    (root).mkdir(parents=True, exist_ok=True)
    (root / "step-times.tsv").write_text(
        "service_start_milvus\t42.5\ndependency_install\t13.25\n", encoding="utf-8"
    )
    _writeShard(root, shard="0", totalSeconds=100.0)

    outDir = tmp_path / "out"
    summarizer.main([str(root), "--out", str(outDir)])

    findings = (outDir / "findings.md").read_text(encoding="utf-8")
    assert "service_start_milvus" in findings
    assert "dependency_install" in findings
    assert "42.500" in findings


def test_multiple_attempts_are_grouped(tmp_path: Path) -> None:
    """三轮（三个 attempt）按轮分组，并算偏斜率。"""
    root = tmp_path / "artifacts"
    for attempt, total in (("1", 100.0), ("2", 120.0), ("3", 110.0)):
        _writeShard(root, attempt=attempt, shard="0", totalSeconds=total)
        _writeShard(root, attempt=attempt, shard="1", totalSeconds=total)

    outDir = tmp_path / "out"
    summarizer.main([str(root), "--out", str(outDir)])

    shardRows = _readCsv(outDir / "shards.csv")
    assert len({row["attempt"] for row in shardRows}) == 3
    findings = (outDir / "findings.md").read_text(encoding="utf-8")
    assert "偏斜率" in findings
