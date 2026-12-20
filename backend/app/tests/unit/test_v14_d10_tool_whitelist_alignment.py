"""D10 · V33 「工具清单 / 白名单」数量可重算守卫。

**背景（V33）**：``Harness/wiki/agent-tool-maintenance.md`` 的白名单快照写
「BUILTIN handler（7）/ NL2SQL handler（1）/ arg_extractor（5）」，
而代码侧实际是 **BUILTIN 17 / NL2SQL 1 / arg_extractor 15** ⇒ 快照过时。
D08 已在 ``d10-sync.md`` 指出：清单 SSOT = 代码侧字典（DB 行是另一口径）。

**本守卫的口径**（遵任务书 D10.02 / D10.03「引用程序定义替代硬编码统计」）：
- 数量一律**从程序定义推导**（``len(BUILTIN_HANDLERS)`` 等），不写死；
- 断言「DB seed 行」「编排只读白名单」都落在代码侧白名单内 ⇒ 数量变化时
  关系守卫先红，而不是等到运行时才发现装不上。

**不覆盖**：工具实际执行行为（那在 ``test_agent_tool_assembly.py`` /
``test_v14_d08_tool_disable_matrix.py``）；本用例只管清单口径与数量可重算性。
"""

from __future__ import annotations

import pytest

from app.services.agent_orchestration_validation import READ_ONLY_HANDLER_REFS
from app.services.agent_tools import (
    ARG_EXTRACTORS,
    BUILTIN_HANDLERS,
    NL2SQL_HANDLERS,
    _VALID_HANDLER_REFS,
)
from scripts.seed_agent_tool_configs import TOOL_SEEDS


class TestHandlerWhitelistIsRecomputable:
    def test_valid_handler_refs_are_derived_from_handler_dicts(self) -> None:
        """``_VALID_HANDLER_REFS`` 必须**等于**两个 handler 字典的 keys（派生，不是手抄）。"""
        assert _VALID_HANDLER_REFS["BUILTIN"] == frozenset(BUILTIN_HANDLERS.keys())
        assert _VALID_HANDLER_REFS["NL2SQL"] == frozenset(NL2SQL_HANDLERS.keys())

    def test_handler_and_extractor_counts_are_positive_and_distinct(self) -> None:
        """数量从程序定义推导（非硬编码）；两族 handler 互不相交。"""
        builtinNames = frozenset(BUILTIN_HANDLERS.keys())
        nl2sqlNames = frozenset(NL2SQL_HANDLERS.keys())
        assert builtinNames, "BUILTIN handler 清单为空（异常）"
        assert nl2sqlNames, "NL2SQL handler 清单为空（异常）"
        assert not (builtinNames & nl2sqlNames), "BUILTIN 与 NL2SQL handler 名重叠"
        assert ARG_EXTRACTORS, "arg_extractor 清单为空（异常）"

    def test_read_only_orchestration_whitelist_is_subset_of_builtin_handlers(self) -> None:
        """编排只读白名单必须落在 BUILTIN handler 内（否则装配期 ValueError）。"""
        assert READ_ONLY_HANDLER_REFS, "编排只读白名单为空（异常）"
        assert READ_ONLY_HANDLER_REFS <= frozenset(BUILTIN_HANDLERS.keys())

    @pytest.mark.parametrize("seed", TOOL_SEEDS, ids=lambda s: s["name"])
    def test_seeded_tool_rows_resolve_against_whitelist(self, seed: dict) -> None:
        """seed 里的 handler_kind/handler_ref/arg_extractor_kind 三级都能在白名单内命中。"""
        kind = seed["handler_kind"]
        assert kind in _VALID_HANDLER_REFS, f"seed {seed['name']} 的 handler_kind 不在白名单"
        assert seed["handler_ref"] in _VALID_HANDLER_REFS[kind], (
            f"seed {seed['name']} 的 handler_ref 不在 {kind} 白名单"
        )
        assert seed["arg_extractor_kind"] in ARG_EXTRACTORS, (
            f"seed {seed['name']} 的 arg_extractor_kind 不在白名单"
        )

    def test_seeded_tool_names_are_unique(self) -> None:
        """seed 行名唯一（工具清单是 DB 唯一键，重复会让 upsert 静默吞行）。"""
        names = [s["name"] for s in TOOL_SEEDS]
        assert len(set(names)) == len(names)
