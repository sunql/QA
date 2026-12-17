"""D08 · 目录 ``runnable`` 判据统一（V1.4 D08.03 / D08-C02）。

任务书已知基础：「目录 runnable 仅由工具状态推导」⇒ 与执行判据（Agent
状态 ACTIVE + 绑定 + 工具 config enabled，``AgentRuntimeService._runInContext``）
不一致：**已废弃 Agent 配启用工具**时目录仍报 runnable=True，运行时却 409
——目录误导场景选择器。

统一后判据（``buildProcurementCatalog``）：runnable = Agent status==ACTIVE
**且** tool config enabled。工具 config 存在时能力说明仍展示（与既有行为一致）。
"""

from __future__ import annotations

from types import SimpleNamespace

from app.services.agent_catalog import buildProcurementCatalog


def _row(code: str, name: str, tool: str | None = None, status: str = "active") -> SimpleNamespace:
    return SimpleNamespace(
        agent_code=code, agent_name=name, description=f"{name} 描述",
        tool_name=tool, status=status,
    )


def _config(name: str, *, enabled: bool = True, obj: str = "SUPPLIER") -> SimpleNamespace:
    return SimpleNamespace(
        name=name, description=f"{name} 工具能力", data_object=obj,
        data_layers=("DIM",), enabled=enabled,
    )


def test_deprecated_agent_with_enabled_tool_is_not_runnable() -> None:
    """D08-C02：已废弃 Agent 配启用工具 → 目录不可运行（能力说明仍展示）。"""
    entries = buildProcurementCatalog(
        [_row("PROCUREMENT_OLD_AGENT", "旧采购 Agent", "supplier_search", status="deprecated")],
        {"supplier_search": _config("supplier_search")},
    )
    assert entries[0].runnable is False, "非 ACTIVE Agent 不得报 runnable"
    assert entries[0].tool is not None, "config 存在 ⇒ 能力说明仍展示"


def test_draft_agent_with_enabled_tool_is_not_runnable() -> None:
    """草稿态同样不得报 runnable（判据与运行时 status 门禁一致）。"""
    entries = buildProcurementCatalog(
        [_row("PROCUREMENT_DRAFT_AGENT", "草稿 Agent", "supplier_search", status="draft")],
        {"supplier_search": _config("supplier_search")},
    )
    assert entries[0].runnable is False


def test_active_agent_with_enabled_tool_remains_runnable() -> None:
    """回归守卫：ACTIVE + enabled 的既有可运行形态不得被破坏。"""
    entries = buildProcurementCatalog(
        [_row("PROCUREMENT_OK_AGENT", "OK", "supplier_search")],
        {"supplier_search": _config("supplier_search")},
    )
    assert entries[0].runnable is True


def test_active_agent_with_disabled_tool_is_not_runnable() -> None:
    """回归守卫：工具禁用不可运行（既有判据保持）。"""
    entries = buildProcurementCatalog(
        [_row("PROCUREMENT_OFF_AGENT", "OFF", "supplier_search")],
        {"supplier_search": _config("supplier_search", enabled=False)},
    )
    assert entries[0].runnable is False
