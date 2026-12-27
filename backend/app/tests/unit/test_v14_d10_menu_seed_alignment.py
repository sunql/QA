"""D10 · V27 「菜单基线数字」文档 ↔ 程序定义对齐守卫。

**背景（V27）**：``backend/scripts/seed_menu_config.py`` 的函数 docstring 写
「幂等 upsert 9 个一级类 + 60 个叶子项。返回总行数（69）」，而同文件的模块
docstring 与 ``SECTIONS`` / ``ITEMS`` 常量实际是 **13 类 + 68 项 = 81 行**
⇒ 文档数字与程序定义漂移。

**本守卫的口径**（遵任务书 D10.02「引用程序定义替代硬编码统计」）：
所有数量**从程序定义推导**（``len(SECTIONS)`` / ``len(ITEMS)``），
文档里的数字只作为「被校验对象」——一旦代码改了菜单而文档没跟上（或反之），
本用例变红 ⇒ 漂移无法再悄悄溜过去。

**不覆盖**：菜单行是否真的落库（那是 ``test_seed_menu_config.py`` 的职责，
需要真实 PG）；本用例只管「文档数字 vs 程序定义」这一层。
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from scripts.seed_agent_orchestration_menu import ITEMS as ORCHESTRATION_ITEMS
from scripts.seed_menu_config import ITEMS, SECTIONS

_ROOT = Path(__file__).resolve().parents[4]
_SEED_FILE = _ROOT / "backend" / "scripts" / "seed_menu_config.py"

_MODULE_COUNT_PATTERN = re.compile(r"(\d+)\s*类\s*(\d+)\s*项")
_MODULE_TOTAL_PATTERN = re.compile(r"共\s*(\d+)\s*行")
_FUNCTION_COUNT_PATTERN = re.compile(r"(\d+)\s*个一级类\s*\+\s*(\d+)\s*个叶子项")
_FUNCTION_TOTAL_PATTERN = re.compile(r"总行数（(\d+)）")


def _readDocstrings() -> tuple[str, str]:
    """返回 (模块 docstring, seed_menu_config 函数 docstring)。"""
    source = _SEED_FILE.read_text(encoding="utf-8")
    tree = ast.parse(source)
    moduleDoc = ast.get_docstring(tree) or ""
    functionDoc = ""
    for node in ast.walk(tree):
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "seed_menu_config":
            functionDoc = ast.get_docstring(node) or ""
    return moduleDoc, functionDoc


class TestMenuSeedDocstringAlignment:
    def test_module_docstring_counts_match_program_definition(self) -> None:
        """模块 docstring 的「N 类 M 项」必须等于 len(SECTIONS) / len(ITEMS)。"""
        moduleDoc, _ = _readDocstrings()
        matched = _MODULE_COUNT_PATTERN.search(moduleDoc)
        assert matched is not None, f"模块 docstring 找不到「N 类 M 项」写法：{moduleDoc[:200]!r}"

        docSections, docItems = int(matched.group(1)), int(matched.group(2))
        assert docSections == len(SECTIONS), (
            f"模块 docstring 说 {docSections} 个一级类，程序定义是 {len(SECTIONS)} 个"
        )
        assert docItems == len(ITEMS), (
            f"模块 docstring 说 {docItems} 个叶子项，程序定义是 {len(ITEMS)} 个"
        )

    def test_module_docstring_total_matches_program_definition(self) -> None:
        """模块 docstring 的「共 N 行」= len(SECTIONS) + len(ITEMS)。"""
        moduleDoc, _ = _readDocstrings()
        matched = _MODULE_TOTAL_PATTERN.search(moduleDoc)
        assert matched is not None, f"模块 docstring 找不到「共 N 行」写法：{moduleDoc[:200]!r}"

        docTotal = int(matched.group(1))
        programTotal = len(SECTIONS) + len(ITEMS)
        assert docTotal == programTotal, (
            f"模块 docstring 说共 {docTotal} 行，程序定义是 {programTotal} 行"
        )

    def test_seed_function_docstring_counts_match_program_definition(self) -> None:
        """函数 docstring 的「N 个一级类 + M 个叶子项（总 K）」必须等于程序定义。"""
        _, functionDoc = _readDocstrings()
        countMatched = _FUNCTION_COUNT_PATTERN.search(functionDoc)
        totalMatched = _FUNCTION_TOTAL_PATTERN.search(functionDoc)
        assert countMatched is not None, (
            f"函数 docstring 找不到「N 个一级类 + M 个叶子项」写法：{functionDoc[:200]!r}"
        )
        assert totalMatched is not None, (
            f"函数 docstring 找不到「总行数（K）」写法：{functionDoc[:200]!r}"
        )

        docSections, docItems = int(countMatched.group(1)), int(countMatched.group(2))
        docTotal = int(totalMatched.group(1))

        assert docSections == len(SECTIONS), (
            f"函数 docstring 说 {docSections} 个一级类，程序定义是 {len(SECTIONS)} 个"
        )
        assert docItems == len(ITEMS), (
            f"函数 docstring 说 {docItems} 个叶子项，程序定义是 {len(ITEMS)} 个"
        )
        assert docTotal == len(SECTIONS) + len(ITEMS), (
            f"函数 docstring 说总行数 {docTotal}，程序定义是 {len(SECTIONS) + len(ITEMS)}"
        )

    def test_menu_baseline_total_includes_orchestration_script(self) -> None:
        """默认 seed 77 行 + 编排脚本 2 行 = 菜单基线快照 79 行（文档口径）。

        2026-12-27 智能分析收口：移除 section.analytics 与 3 个入口
        （supplier360/supplierRisk/reports） ⇒ 默认 seed 81 → 77，基线 83 → 79。
        """
        moduleDoc, _ = _readDocstrings()
        matched = _MODULE_TOTAL_PATTERN.search(moduleDoc)
        assert matched is not None
        defaultTotal = int(matched.group(1))
        baselineTotal = defaultTotal + len(ORCHESTRATION_ITEMS)
        assert baselineTotal == 79, (
            f"菜单基线快照应为 79 行（默认 seed {defaultTotal} + 编排 {len(ORCHESTRATION_ITEMS)}）"
        )


class TestMenuSeedProgramDefinition:
    def test_section_and_item_codes_are_unique(self) -> None:
        """程序定义自身的一致性（数字能对上之前，先保证清单本身无重复）。"""
        sectionCodes = [s["code"] for s in SECTIONS]
        itemCodes = [i["code"] for i in ITEMS]
        assert len(set(sectionCodes)) == len(sectionCodes)
        assert len(set(itemCodes)) == len(itemCodes)

    @pytest.mark.parametrize("item", ITEMS, ids=lambda i: i["code"])
    def test_every_item_parent_is_a_known_section(self, item: dict) -> None:
        """叶子项的 parent 必须能在 SECTIONS 里找到（防止「数字对但结构错」）。"""
        assert item["parent"] in {s["code"] for s in SECTIONS}
