"""D10 · V27 「菜单基线数字」文档 ↔ 程序定义对齐守卫（NAV-07 目标树）。

所有数量**从程序定义推导**（``len(CENTERS)`` / ``len(GROUPS)`` / ``len(ITEMS)``），
文档里的数字只作为「被校验对象」——代码改了菜单而文档没跟上（或反之）⇒ 红。
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from scripts.seed_agent_orchestration_menu import ITEMS as ORCHESTRATION_ITEMS
from scripts.seed_ai_applications_menu import ITEMS as AI_APPLICATIONS_ITEMS
from scripts.seed_menu_config import CENTERS, GROUPS, ITEMS

_ROOT = Path(__file__).resolve().parents[4]
_SEED_FILE = _ROOT / "backend" / "scripts" / "seed_menu_config.py"

_MODULE_COUNT_PATTERN = re.compile(r"(\d+)\s*中心\s*(\d+)\s*分组\s*(\d+)\s*项")
_MODULE_TOTAL_PATTERN = re.compile(r"共\s*(\d+)\s*行")
_FUNCTION_COUNT_PATTERN = re.compile(
    r"(\d+)\s*个中心\s*(\d+)\s*个分组\s*\+\s*(\d+)\s*个叶子项"
)
_FUNCTION_TOTAL_PATTERN = re.compile(r"总行数（(\d+)）")


def _readDocstrings() -> tuple[str, str]:
    source = _SEED_FILE.read_text(encoding="utf-8")
    tree = ast.parse(source)
    moduleDoc = ast.get_docstring(tree) or ""
    functionDoc = ""
    for node in ast.walk(tree):
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "seed_menu_config":
            functionDoc = ast.get_docstring(node) or ""
    return moduleDoc, functionDoc


def test_module_docstring_counts_match_program_definition() -> None:
    moduleDoc, _ = _readDocstrings()
    matched = _MODULE_COUNT_PATTERN.search(moduleDoc)
    assert matched is not None, f"模块 docstring 找不到「N 中心 M 分组 K 项」：{moduleDoc[:200]!r}"
    docCenters, docGroups, docItems = map(int, matched.groups())
    assert docCenters == len(CENTERS)
    assert docGroups == len(GROUPS)
    assert docItems == len(ITEMS)


def test_module_docstring_total_matches_program_definition() -> None:
    moduleDoc, _ = _readDocstrings()
    matched = _MODULE_TOTAL_PATTERN.search(moduleDoc)
    assert matched is not None
    assert int(matched.group(1)) == len(CENTERS) + len(GROUPS) + len(ITEMS)


def test_seed_function_docstring_counts_match_program_definition() -> None:
    _, functionDoc = _readDocstrings()
    countMatched = _FUNCTION_COUNT_PATTERN.search(functionDoc)
    totalMatched = _FUNCTION_TOTAL_PATTERN.search(functionDoc)
    assert countMatched is not None, f"函数 docstring 缺计数：{functionDoc!r}"
    assert totalMatched is not None
    docs = tuple(map(int, countMatched.groups()))
    assert docs == (len(CENTERS), len(GROUPS), len(ITEMS))
    assert int(totalMatched.group(1)) == len(CENTERS) + len(GROUPS) + len(ITEMS)


def test_optional_seeds_are_separate_from_default_total() -> None:
    """灰度为独立脚本（2 + 1 项）；默认 seed 总数不含灰度项（不提前上线）。"""
    defaultCodes = {i["code"] for i in ITEMS}
    optionalCodes = {i["code"] for i in ORCHESTRATION_ITEMS} | {
        i["code"] for i in AI_APPLICATIONS_ITEMS
    }
    assert defaultCodes.isdisjoint(optionalCodes)
    assert len(ORCHESTRATION_ITEMS) == 2
    assert len(AI_APPLICATIONS_ITEMS) == 1


class TestMenuSeedProgramDefinition:
    def test_tree_codes_are_unique(self) -> None:
        centerCodes = [c["code"] for c in CENTERS]
        groupCodes = [g["code"] for g in GROUPS]
        itemCodes = [i["code"] for i in ITEMS]
        assert len(set(centerCodes)) == len(centerCodes)
        assert len(set(groupCodes)) == len(groupCodes)
        assert len(set(itemCodes)) == len(itemCodes)
        assert set(centerCodes).isdisjoint(groupCodes)
        assert set(centerCodes).isdisjoint(itemCodes)

    @pytest.mark.parametrize("item", ITEMS, ids=lambda i: i["code"])
    def test_every_item_parent_is_a_known_group(self, item: dict) -> None:
        assert item["parent"] in {g["code"] for g in GROUPS}

    @pytest.mark.parametrize("group", GROUPS, ids=lambda g: g["code"])
    def test_every_group_center_is_known(self, group: dict) -> None:
        assert group["center"] in {c["code"] for c in CENTERS}
