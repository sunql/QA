"""INT-04 单元测试（纯逻辑，不触 DB/网络）：开关默认、源表校验、清单校验、证据排序。"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.config import Settings
from app.domain.exceptions import ValidationError
from app.services.ai_application_answer import rankEvidence
from app.services.ai_application_dataset_refresh import validateSourceTable
from app.services.ai_application_manifest import (
    Issue,
    _validateQuery,
)


@pytest.fixture()
def dbSession() -> Any:
    return None


@pytest.fixture()
async def seedEngine() -> Any:
    return None


@pytest.fixture()
async def warmBusinessObjectRegistry() -> Any:
    yield


def test_aiApplicationsFeatureFlag_defaultsFalse(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ENABLE_AI_APPLICATIONS", raising=False)
    settings = Settings(_env_file=None)
    assert settings.enableAiApplications is False


def test_validateSourceTable_acceptsSchemaTable_rejectsInjectionAndSystemSchema() -> None:
    assert validateSourceTable("v15_int04_src.proc_src") == "v15_int04_src.proc_src"
    for bad in (
        "public.t; DROP TABLE x",
        "a.b.c",
        "Upper.case",
        "pg_catalog.pg_class",
        "information_schema.tables",
        "noschema",
        "schema.table name",
        "",
    ):
        with pytest.raises(ValidationError):
            validateSourceTable(bad)


def _manifestWithQuery(query: dict[str, Any]) -> dict[str, Any]:
    return {
        "metrics": {
            "items": [{"metricCode": "PRODUCTION_PLAN_ATTAINMENT", "version": "v1.0"}],
            "emptyReason": None,
        },
        "query": query,
    }


def test_validateQuery_requireRefreshAndMetricVersionBinding() -> None:
    errors: list[Issue] = []
    _validateQuery(
        _manifestWithQuery(
            {
                "kind": "RATIO_AGGREGATE",
                "dataset": "production_plan_demo_v1",
                "metricCode": "PRODUCTION_PLAN_ATTAINMENT",
                "metricVersion": "v1.0",
                "requireRefresh": True,
                "numeratorMetric": "completed_qty",
                "denominatorMetric": "plan_qty",
            }
        ),
        errors,
    )
    assert not errors

    bad: list[Issue] = []
    _validateQuery(
        _manifestWithQuery(
            {
                "kind": "RATIO_AGGREGATE",
                "dataset": "production_plan_demo_v1",
                "metricCode": "PRODUCTION_PLAN_ATTAINMENT",
                "metricVersion": "v9.9",
                "requireRefresh": "yes",
                "numeratorMetric": "completed_qty",
                "denominatorMetric": "plan_qty",
            }
        ),
        bad,
    )
    reasons = {(issue.field, issue.reason) for issue in bad}
    assert ("query.metricVersion", "METRIC_VERSION_MISMATCH") in reasons
    assert ("query.requireRefresh", "QUERY_INVALID") in reasons


def test_rankEvidence_ordersByQuestionRelevance() -> None:
    rows = [
        SimpleNamespace(
            item_key="policy-art2",
            snapshot_id="s1",
            document_id="d1",
            version_id="v1",
            locator="page:1",
            text="承诺到货日期早于当天且未交数量大于 0 判定为逾期。",
        ),
        SimpleNamespace(
            item_key="appendix",
            snapshot_id="s1",
            document_id="d2",
            version_id="v1",
            locator="sheet:B2",
            text="A / PO01-10 / 2026-12-13 / 30",
        ),
    ]
    ranked = rankEvidence(rows, "哪些订单已过承诺交期仍未交齐？")
    assert ranked[0]["citationId"] == "policy-art2"
    assert ranked[0]["score"] > ranked[1]["score"]
    assert [item["citationId"] for item in rankEvidence(rows, "")] == [
        "appendix",
        "policy-art2",
    ]


def test_answerAndRefreshModules_haveNoAppKeySpecialBranch() -> None:
    services = Path(__file__).resolve().parents[2] / "services"
    for filename in ("ai_application_answer.py", "ai_application_dataset_refresh.py"):
        source = (services / filename).read_text(encoding="utf-8")
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.If):
                dumped = ast.dump(node.test)
                assert "app_key" not in dumped and "appKey" not in dumped, filename
        for literal in ("procurement-readonly", "production-plan-attainment"):
            assert literal not in source, filename
