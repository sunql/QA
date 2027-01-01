"""V1.5.2 R18 · 三条业务路径联合验收台账守卫（纯逻辑，无业务写面）。

校验对象：`Harness/changes/2026-12-27-v152-r18/` 的 5 个 CSV 台账
（L1/L2/L3/chain-index/evidence-index）。本文件只读台账并调用同目录归档工具
`tools/validate_ledger.py`，不触碰业务模块与既有测试断言。
"""

from __future__ import annotations

import csv
import importlib.util
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[4]
_ARCHIVE_DIR = _REPO_ROOT / "Harness/changes/2026-12-27-v152-r18"
_VALIDATOR_PATH = _ARCHIVE_DIR / "tools" / "validate_ledger.py"
_LEDGER_FILES = ("L1.csv", "L2.csv", "L3.csv", "chain-index.csv", "evidence-index.csv")


def _loadValidator() -> Any:
    spec = importlib.util.spec_from_file_location("r18ValidateLedger", _VALIDATOR_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载校验器：{_VALIDATOR_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _readRows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), [dict(row) for row in reader]


def _writeRows(path: Path, header: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=header)
        writer.writeheader()
        writer.writerows(rows)


def _copyLedger(tmpPath: Path) -> Path:
    for name in _LEDGER_FILES:
        shutil.copyfile(_ARCHIVE_DIR / name, tmpPath / name)
    return tmpPath


def _mutateCsv(path: Path, mutate: Callable[[list[dict[str, str]]], None]) -> None:
    header, rows = _readRows(path)
    mutate(rows)
    _writeRows(path, header, rows)


def test_r18_台账通过校验器() -> None:
    validator = _loadValidator()
    errors = validator.validateLedger(_ARCHIVE_DIR)
    assert errors == [], f"R18 台账校验失败：{errors}"


def test_三条路径18步全覆盖且首波均为待验() -> None:
    # Q4-A05（2027-01-01）：L2.06 三行已按任务书落盘（原「全部行必须待验」不再成立）；
    # 其余首波行仍须为待验且不得预填运行号。
    executedSteps: set[tuple[str, str]] = set()
    for fileName, prefix in (("L1.csv", "L1"), ("L2.csv", "L2"), ("L3.csv", "L3")):
        _, rows = _readRows(_ARCHIVE_DIR / fileName)
        steps = {row["step"] for row in rows}
        assert steps == {f"{prefix}.0{i}" for i in range(1, 7)}, f"{fileName} 步骤覆盖不全"
        for row in rows:
            if fileName == "L2.csv" and row["step"] == "L2.06":
                executedSteps.add((fileName, row["step"]))
                assert row["result"] in {"通过", "失败"}, "已执行行结果须为通过/失败"
                assert row["stage"] in {"isolated", "real_joint"}
                assert row["evidence"].strip(), "通过/失败行必须提供证据"
                continue
            assert row["result"] == "待验", f"{fileName}:{row['step']} 首波只能是待验"
            assert row["stage"] == "real_joint"
            for field in ("sessionId", "runId", "executionId", "caseId", "issueId"):
                assert row[field] in ("-", ""), f"待验行不得预填 {field}"
    assert executedSteps == {("L2.csv", "L2.06")}, "只允许 L2.06 已执行"


def test_样本链真值与任务书一致() -> None:
    _, rows = _readRows(_ARCHIVE_DIR / "chain-index.csv")
    byId = {row["chainId"]: row for row in rows}
    procTruth = byId["R18-CH-SAMPLE-PROC-D1D7"]["expected"]
    for needle in ("D1", "D2", "D3", "D4", "D5", "D6", "D7", "2 行 60 件", "1 行 30 件", "3 行 140 件"):
        assert needle in procTruth, f"采购样本真值缺少 {needle}"
    prodTruth = byId["R18-CH-SAMPLE-PROD-73"]["expected"]
    for needle in ("110/150 = 73.33%", "零总计划显示无数据", "跨期记录排除"):
        assert needle in prodTruth, f"生产样本真值缺少 {needle}"


def test_校验器拒绝非法结果与未登记chainId(tmp_path: Path) -> None:
    validator = _loadValidator()
    _copyLedger(tmp_path)

    def mutate(rows: list[dict[str, str]]) -> None:
        rows[0]["result"] = "未知状态"
        rows[0]["chainId"] = "R18-CH-NOT-REGISTERED"

    _mutateCsv(tmp_path / "L1.csv", mutate)
    errors = validator.validateLedger(tmp_path)
    assert any("result 非法" in error for error in errors)
    assert any("chainId 未在 chain-index.csv 登记" in error for error in errors)


def test_校验器拒绝待验行伪造运行号(tmp_path: Path) -> None:
    validator = _loadValidator()
    _copyLedger(tmp_path)
    _mutateCsv(
        tmp_path / "L1.csv",
        lambda rows: rows[0].__setitem__("runId", "run-forged-123"),
    )
    errors = validator.validateLedger(tmp_path)
    assert any("待验行不得预填 runId" in error for error in errors)


def test_校验器拒绝缺失步骤(tmp_path: Path) -> None:
    validator = _loadValidator()
    _copyLedger(tmp_path)

    def mutate(rows: list[dict[str, str]]) -> None:
        rows[:] = [row for row in rows if row["step"] != "L2.06"]

    _mutateCsv(tmp_path / "L2.csv", mutate)
    errors = validator.validateLedger(tmp_path)
    assert any("L2.csv: 缺少步骤 L2.06" in error for error in errors)


def test_校验器拒绝缺少证据的通过行(tmp_path: Path) -> None:
    validator = _loadValidator()
    _copyLedger(tmp_path)

    def mutate(rows: list[dict[str, str]]) -> None:
        rows[0]["result"] = "通过"
        rows[0]["evidence"] = ""

    _mutateCsv(tmp_path / "L3.csv", mutate)
    errors = validator.validateLedger(tmp_path)
    assert any("evidence" in error for error in errors)
