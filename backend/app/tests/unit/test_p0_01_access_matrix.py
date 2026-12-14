"""P0-01 授权矩阵（``access.csv``）的一致性校验（任务书 §T01）。

矩阵是「哪些入口能碰业务库、靠什么身份、卡在哪」的**单一事实源**。本测试
保证它不会悄悄腐化：

1. **结构完整**：每行都有身份来源、两个检查点（SQL 前 / 结果交付前）、
   至少一个允许用例与一个拒绝用例；
2. **调用点真实存在**：``call_site`` 指向的文件**确实存在**，且该文件里
   确实出现了标注的函数/调用片段（防止矩阵指向已删代码）；
3. **用例真实存在**���``allow_case`` / ``deny_case`` 指向的测试节点在
   ``test_p0_01_acceptance.py``（或其它已登记的测试文件）里**真的存在**；
4. **无 datasourceId 的全量路径被登记**：凡「回退到默认活跃源」的入口，
   矩阵里必须显式标注（不能默默漏掉）。

## 为什么是单测

矩阵是**静态文档** ⇒ 校验它不需要数据库 ⇒ 放 unit（避免占用 integration 的
真实 PG 夹具与串行执行预算）。
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

import pytest

_BACKEND_ROOT = Path(__file__).resolve().parents[3]
_REPO_ROOT = _BACKEND_ROOT.parent
_MATRIX_PATH = (
    _REPO_ROOT / "Harness" / "changes" / "2026-12-15-p0-01-batch1" / "access.csv"
)

#: 矩阵里引用的测试文件（相对 backend/）。
_TEST_FILES: tuple[str, ...] = (
    "app/tests/integration/test_p0_01_acceptance.py",
    "app/tests/integration/test_table_acl_end_to_end.py",
    "app/tests/integration/test_agent_scheduler_identity.py",
    "app/tests/integration/test_p0_01_cross_entry_matrix.py",
    "app/tests/integration/test_session_guard_api.py",
    "app/tests/integration/test_evaluation_report_export.py",
    "app/tests/integration/test_procurement_chase_export_api.py",
    "app/tests/unit/test_p0_01_object_scope_fixtures.py",
)

#: 「无 datasourceId 的全量路径」标注词（出现即视为已登记）。
_NO_DATASOURCE_MARKERS: tuple[str, ...] = ("回退", "无显式", "无（不读业务库）")


def _loadRows() -> list[dict[str, str]]:
    with _MATRIX_PATH.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


@pytest.fixture(scope="module")
def rows() -> list[dict[str, str]]:
    return _loadRows()


def test_matrix_file_exists() -> None:
    """矩阵文件存在且非空。"""
    assert _MATRIX_PATH.is_file(), f"授权矩阵缺失：{_MATRIX_PATH}"
    assert len(_loadRows()) > 0


def test_matrix_entry_ids_unique(rows: list[dict[str, str]]) -> None:
    """entry_id 唯一（矩阵是按入口索引的，重复 id 会让定位失效）。"""
    ids = [row["entry_id"] for row in rows]
    duplicates = {value for value in ids if ids.count(value) > 1}
    assert not duplicates, f"entry_id 重复：{sorted(duplicates)}"


def test_every_row_has_two_checkpoints_and_two_cases(
    rows: list[dict[str, str]],
) -> None:
    """每行至少一个允许用例 + 一个拒绝用例 + 两个检查点（T01 完成判据）。"""
    for row in rows:
        entryId = row["entry_id"]
        assert row["allow_case"].strip(), f"{entryId} 缺允许用例"
        assert row["deny_case"].strip(), f"{entryId} 缺拒绝用例"
        assert row["checkpoint_sql"].strip(), f"{entryId} 缺 SQL 前检查点"
        assert row["checkpoint_delivery"].strip(), f"{entryId} 缺结果交付前检查点"


def test_every_row_declares_identity_and_guard(rows: list[dict[str, str]]) -> None:
    """每行都登记了身份来源与守卫（否则无法回答「谁在卡」）。"""
    for row in rows:
        entryId = row["entry_id"]
        assert row["identity_source"].strip(), f"{entryId} 缺身份来源"
        assert row["guard"].strip(), f"{entryId} 缺守卫登记"


def test_call_sites_point_to_real_code(rows: list[dict[str, str]]) -> None:
    """``call_site`` 指向的文件真实存在，且包含标注的调用符号。

    防止矩阵指向已删除/已改名的代码（矩阵腐化 ⇒ 复核者按它找入口会扑空）。
    """
    missingFiles: list[str] = []
    missingSymbols: list[str] = []
    for row in rows:
        entryId = row["entry_id"]
        callSite = row["call_site"].strip()
        # 取「路径:行号(符号)」里的路径部分（可能含多个 ⇒ 取第一个）。
        pathPart = callSite.split(":")[0].strip()
        # 矩阵里的路径是**仓库根相对**（``backend/app/...``）。
        target = _REPO_ROOT / pathPart
        if not target.is_file():
            missingFiles.append(f"{entryId} → {pathPart}")
            continue
        source = target.read_text(encoding="utf-8")
        # 括号里的符号名（若有）必须出现在源文件里。
        symbolMatch = re.search(r"\(([^()]*)\)", callSite)
        if symbolMatch:
            symbol = symbolMatch.group(1).split("/")[-1].strip()
            if symbol and symbol not in source:
                missingSymbols.append(f"{entryId} → {pathPart}:{symbol}")
    assert not missingFiles, f"矩阵指向的文件不存在：{missingFiles}"
    assert not missingSymbols, f"矩阵指向的调用符号不存在：{missingSymbols}"


def test_referenced_test_cases_exist(rows: list[dict[str, str]]) -> None:
    """``allow_case`` / ``deny_case`` 引用的测试节点真实存在。"""
    known: set[str] = set()
    for relative in _TEST_FILES:
        path = _BACKEND_ROOT / relative
        if not path.is_file():
            continue
        source = path.read_text(encoding="utf-8")
        known.update(
            re.findall(r"^\s*(?:async )?def (test_\w+)", source, re.M)
        )

    missing: list[str] = []
    for row in rows:
        for field in ("allow_case", "deny_case"):
            value = row[field].strip()
            if not value or value == "—":
                continue
            nodeId = value.split("::")[-1].strip()
            if nodeId.startswith("test_") and nodeId not in known:
                missing.append(f"{row['entry_id']}.{field} → {nodeId}")
    assert not missing, f"矩阵引用了不存在的测试节点：{missing}"


def test_fallback_paths_are_flagged(rows: list[dict[str, str]]) -> None:
    """「回退到默认活跃源」的入口必须显式标注（不能默默漏掉）。

    这些入口是**计划源缺失**的高风险面：它们在 ``ctx.datasource is None`` 时
    改用默认活跃源 ⇒ 计划源与执行源可能不一致（C02 场景）。
    """
    for row in rows:
        combined = " ".join(
            [
                row["planned_source"],
                row["execution_source"],
                row["datasource_id_source"],
                row["notes"],
            ]
        )
        if "默认活跃源" not in combined:
            continue
        assert any(
            marker in combined for marker in _NO_DATASOURCE_MARKERS
        ), f"{row['entry_id']} 用了默认活跃源回退但未标注「无 datasourceId」"


def test_categories_cover_all_declared_families(
    rows: list[dict[str, str]],
) -> None:
    """矩阵覆盖任务书点名的全部入口族（缺一即漏登记）。"""
    categories = {row["category"] for row in rows}
    required = {
        "chat",
        "streaming",
        "kpi",
        "procurement",
        "export",
        "agent",
        "scheduler",
        "mcp",
        "research",
        "data_quality",
        "directory",
    }
    assert required <= categories, f"矩阵缺少入口族：{sorted(required - categories)}"
