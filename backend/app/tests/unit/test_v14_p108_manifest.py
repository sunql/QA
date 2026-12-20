"""P1-08 单元测试（纯逻辑）：清单规范化/摘要/差异、通用查询引擎、T01 旧入口盘点。

不触 DB / 网络（覆写 conftest 的 autouse DB 夹具）。
"""

from __future__ import annotations

import ast
import copy
from types import SimpleNamespace
from typing import Any

import pytest

from app import __file__ as appInitFile
from app.services.ai_application_manifest import (
    BLOCKED_TOOL_CATEGORIES,
    candidateDigest,
    canonicalManifestJson,
    diffManifests,
    manifestDigest,
)
from app.services.ai_application_query import _evaluateOverdue, _evaluateRatio


@pytest.fixture()
def dbSession() -> Any:
    return None


@pytest.fixture()
async def seedEngine() -> Any:
    return None


@pytest.fixture()
async def warmBusinessObjectRegistry() -> Any:
    yield


def _reordered(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _reordered(value[key]) for key in reversed(list(value.keys()))}
    if isinstance(value, list):
        return [_reordered(item) for item in reversed(value)]
    return value


def _baseManifest() -> dict[str, Any]:
    return {
        "schemaVersion": "ai-app-manifest/v1",
        "appKey": "any-app",
        "tools": {"items": [{"name": "pending_delivery_query", "version": 1}], "emptyReason": None},
        "rolePolicy": {"allowedRoles": ["R1", "R2"], "deniedRoles": []},
        "evaluationReports": {"items": [{"reportId": "EVAL-1"}], "emptyReason": None},
        "query": {"kind": "RATIO_AGGREGATE", "dataset": "d"},
    }


def test_canonicalDigest_isStableAcrossKeyAndArrayOrder() -> None:
    manifest = _baseManifest()
    reordered = _reordered(manifest)
    assert manifestDigest(manifest) == manifestDigest(reordered)
    assert canonicalManifestJson(manifest) == canonicalManifestJson(reordered)
    # 数组顺序调整（角色顺序）摘要不变
    swappedRoles = copy.deepcopy(manifest)
    swappedRoles["rolePolicy"]["allowedRoles"] = ["R2", "R1"]
    assert manifestDigest(manifest) == manifestDigest(swappedRoles)


def test_canonicalDigest_changesWhenToolVersionChanges() -> None:
    manifest = _baseManifest()
    changed = copy.deepcopy(manifest)
    changed["tools"]["items"][0]["version"] = 2
    assert manifestDigest(changed) != manifestDigest(manifest)


def test_candidateDigest_excludesEvaluationReportsSection() -> None:
    manifest = _baseManifest()
    otherReport = copy.deepcopy(manifest)
    otherReport["evaluationReports"]["items"][0]["reportId"] = "EVAL-OTHER"
    # 报告标识单独关联：换报告不改变候选内容摘要，但改变完整清单摘要
    assert candidateDigest(manifest) == candidateDigest(otherReport)
    assert manifestDigest(manifest) != manifestDigest(otherReport)
    # 工具版本变化会改变候选内容摘要（旧评分摘要不匹配）
    changedTool = copy.deepcopy(manifest)
    changedTool["tools"]["items"][0]["version"] = 2
    assert candidateDigest(changedTool) != candidateDigest(manifest)


def test_diffManifests_reportsNestedPathsAndValues() -> None:
    before = _baseManifest()
    after = copy.deepcopy(before)
    after["tools"]["items"][0]["version"] = 3
    after["rolePolicy"]["allowedRoles"] = ["R1"]
    changes = diffManifests(before, after)
    paths = {change["path"] for change in changes}
    assert "tools.items" in paths
    assert "rolePolicy.allowedRoles" in paths
    assert all(change["before"] != change["after"] for change in changes)


def test_blockedCategories_coverWriteClasses() -> None:
    assert set(BLOCKED_TOOL_CATEGORIES) == {"RFQ", "CHASE", "APPROVAL", "SEND", "WRITE"}


# ---------------------------------------------------------------------------
# 通用查询引擎（不按应用编码写特殊分支）
# ---------------------------------------------------------------------------


def _row(rowKey: str, payload: dict[str, Any]) -> Any:
    return SimpleNamespace(row_key=rowKey, payload=payload, org_code="X")


def test_queryEngine_ratioAggregate_genericConfig_noAppBranch() -> None:
    rows = [
        _row("l1", {"period": "2026-12", "siteCode": "P", "unit": "件", "metrics": {"plan": 100, "done": 80}}),
        _row("l2", {"period": "2026-12", "siteCode": "P", "unit": "件", "metrics": {"plan": 50, "done": 30}}),
        _row("x1", {"period": "2026-11", "siteCode": "P", "unit": "件", "metrics": {"plan": 999, "done": 0}}),
    ]
    config = {
        "numeratorMetric": "done",
        "denominatorMetric": "plan",
        "periodField": "period",
        "siteField": "siteCode",
        "unitField": "unit",
        "percent": True,
        "scale": 2,
        "requiredParameters": ["period", "siteCode", "unit"],
    }
    result = _evaluateRatio(
        None,
        config,
        rows,
        {"period": "2026-12", "siteCode": "P", "unit": "件"},
        {},
        ["X"],
    )
    assert result["status"] == "OK"
    assert result["value"] == 73.33
    assert result["numerator"] == 110
    assert result["denominator"] == 150
    assert result["evidenceRows"] == ["l1", "l2"]

    zero = _evaluateRatio(
        None,
        config,
        rows,
        {"period": "2026-10", "siteCode": "P", "unit": "件"},
        {},
        ["X"],
    )
    assert zero["status"] == "NO_DATA"
    assert zero["value"] is None
    assert zero["displayText"] == "无数据"


def test_queryEngine_overdue_genericConfig_reversalClosedAnomaly() -> None:
    rows = [
        _row("A:PO01:10", {"sample": "D1", "poNo": "PO01", "poLine": "10", "supplierCode": "甲",
                           "expectedDate": "2026-12-13", "orderQty": 100, "orderStatus": "OPEN",
                           "unit": "件", "receipts": [{"qty": 40}, {"qty": 30}]}),
        _row("A:PO01:20", {"sample": "D2", "poNo": "PO01", "poLine": "20", "supplierCode": "甲",
                           "expectedDate": "2026-12-14", "orderQty": 50, "orderStatus": "OPEN",
                           "unit": "件", "receipts": [{"qty": 10}]}),
        _row("A:PO02:10", {"sample": "D3", "poNo": "PO02", "poLine": "10", "supplierCode": "乙",
                           "expectedDate": "2026-12-12", "orderQty": 60, "orderStatus": "OPEN",
                           "unit": "件", "receipts": [{"qty": 60}]}),
        _row("A:PO03:10", {"sample": "D4", "poNo": "PO03", "poLine": "10", "supplierCode": "乙",
                           "expectedDate": None, "orderQty": 20, "orderStatus": "OPEN",
                           "unit": "件", "receipts": []}),
        _row("A:PO04:10", {"sample": "D6", "poNo": "PO04", "poLine": "10", "supplierCode": "乙",
                           "expectedDate": "2026-12-11", "orderQty": 80, "orderStatus": "OPEN",
                           "unit": "件", "receipts": [{"qty": 60}, {"qty": -10}]}),
        _row("A:PO05:10", {"sample": "D7", "poNo": "PO05", "poLine": "10", "supplierCode": "乙",
                           "expectedDate": "2026-12-10", "orderQty": 20, "orderStatus": "CLOSED",
                           "unit": "件", "receipts": []}),
    ]
    config = {
        "defaultAsOfDate": "2026-12-14",
        "closedStatuses": ["CLOSED", "已关闭"],
    }
    result = _evaluateOverdue(
        None, config, rows, {}, {}, ["A"]
    )
    assert result["overdueLines"] == 2
    assert result["overdueQty"] == 60
    assert sorted(row["sample"] for row in result["rows"]) == ["D1", "D6"]
    assert [row["sample"] for row in result["anomaliesNoDate"]] == ["D4"]
    assert [row["sample"] for row in result["excludedClosed"]] == ["D7"]
    assert [row["sample"] for row in result["settled"]] == ["D3"]


def test_queryEngine_sourceHasNoAppKeySpecialCase() -> None:
    """核心查询引擎不得按应用编码分支（T06 判据：核心无按应用编码新增的特殊分支）。"""
    source = (
        __import__("pathlib").Path(__file__).resolve().parents[2]
        / "services"
        / "ai_application_query.py"
    ).read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.If):
            dumped = ast.dump(node.test)
            assert "app_key" not in dumped and "appKey" not in dumped


# ---------------------------------------------------------------------------
# T01：旧入口保留（盘点 + 复用结论）
# ---------------------------------------------------------------------------


def test_t01_legacyEntry_and_orchestration_symbols_preserved() -> None:
    from app.services import agent_catalog
    from app.services.agent_orchestration_run_service import (
        AgentOrchestrationRunService,
        resolveSemanticPin,
    )
    from app.services.procurement_copilot import (
        assertProcurementAgent,
        buildStepsUrl,
    )

    assert callable(agent_catalog.buildProcurementCatalog)
    assert callable(resolveSemanticPin)
    assert hasattr(AgentOrchestrationRunService, "createRun")
    assert hasattr(AgentOrchestrationRunService, "resumeRun")
    assert hasattr(AgentOrchestrationRunService, "_assertResumableConfig")
    assert callable(buildStepsUrl)

    # 旧入口同一用户的拒绝样例（非采购域 Agent 拒绝）
    from app.domain.exceptions import ValidationError

    with pytest.raises(ValidationError):
        assertProcurementAgent("SUPPLIER_RISK_AGENT")
    assertProcurementAgent("PROCUREMENT_SOURCING")

    app = __import__("pathlib").Path(appInitFile).resolve().parent
    for relative in (
        "api/v1/procurement_copilot.py",
        "api/v1/agent_orchestrations.py",
        "api/v1/agent_runs.py",
        "services/agent_orchestration_tool_executor.py",
        "services/agent_runtime_service.py",
    ):
        assert (app / relative).exists()
    frontend = app.parents[1] / "frontend" / "src"
    assert (frontend / "pages" / "ProcurementCopilotPage.tsx").exists()
    assert (frontend / "App.tsx").exists()
