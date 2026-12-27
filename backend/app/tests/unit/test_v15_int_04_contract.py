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


# ---------------------------------------------------------------------------
# V1.5.2 · 运行结果适配层契约（对象/指标/业务时点/行键摘要/发布号/降级/未知）
# ---------------------------------------------------------------------------


def _resolvedStub(*, manifest: dict[str, Any], semanticVersion: str | None = "2026.12.1") -> Any:
    return SimpleNamespace(
        manifest=manifest,
        authorizedOrganizations=("A",),
        effectiveRoles=("P108_PROC_VIEWER",),
        citationSnapshotIds=("ont06-policy-v1",),
        semanticReleaseVersion=semanticVersion,
        app=SimpleNamespace(organization_scope=None),
    )


def _citationStub() -> Any:
    return SimpleNamespace(
        item_key="policy-v1-art2",
        snapshot_id="ont06-policy-v1",
        document_id="ont06_policy_v1.pdf",
        version_id="v1",
        locator="page:1;section:第二条",
    )


_PROC_MANIFEST = {
    "objects": {"items": [{"objectCode": "PO", "version": 1}]},
    "metrics": {"items": [{"metricCode": "PROCUREMENT_OVERDUE_LINES", "version": "v1.0"}]},
    "query": {"kind": "OVERDUE_OPEN_LINES", "defaultAsOfDate": "2026-12-14"},
}


def test_runContract_mapsObjectMetricBusinessTimeRowKeysReleaseAndSourceVersions() -> None:
    from app.services.ai_application_result_adapter import buildRunContract

    result = {
        "status": "OK",
        "asOfDate": "2026-12-14",
        "rows": [
            {"rowKey": "A:PO01:10"},
            {"rowKey": "A:PO04:10"},
        ],
        "anomaliesNoDate": [{"rowKey": "A:PO03:10"}],
        "excludedClosed": [{"rowKey": "A:PO05:10"}],
        "settled": [{"rowKey": "A:PO02:10"}],
        "dataset": "procurement_src_v1",
        "datasetProvenance": {
            "datasetKey": "procurement_src_v1",
            "runNo": 2,
            "sourceTable": "v15_int04_src.proc_src",
            "sourceVersion": "src-2",
            "sourceDigest": "d" * 64,
            "refreshedAt": "2026-12-27T00:00:00+00:00",
        },
        "answer": {"answerStatus": "OK"},
    }
    contract = buildRunContract(
        resolved=_resolvedStub(manifest=_PROC_MANIFEST),
        result=result,
        citationRows=[_citationStub()],
        querySource="APP_DATASET_DIRECT_READ",
    )
    assert contract["contractVersion"] == "int04-run-contract-v1"
    assert contract["unknown"] is False
    assert contract["objectCode"] == "PO"
    assert contract["metricKey"] == "PROCUREMENT_OVERDUE_LINES"
    assert contract["metricVersion"] == "v1.0"
    assert contract["businessTime"] == {
        "asOfDate": "2026-12-14",
        "period": None,
        "timezone": None,
    }
    assert contract["authorizationScope"] == {
        "organizations": ["A"],
        "effectiveRoles": ["P108_PROC_VIEWER"],
        "organizationScope": None,
    }
    assert contract["snapshotIds"] == ["ont06-policy-v1"]
    assert contract["sourceVersions"] == [
        {
            "citationId": "policy-v1-art2",
            "documentId": "ont06_policy_v1.pdf",
            "versionId": "v1",
            "snapshotId": "ont06-policy-v1",
            "locator": "page:1;section:第二条",
        }
    ]
    assert contract["datasetSnapshot"]["runNo"] == 2
    assert contract["datasetSnapshot"]["sourceVersion"] == "src-2"
    assert contract["rowCount"] == 2  # 仅逾期行（不含异常/排除/结清）
    assert len(contract["rowKeysDigest"]) == 64
    assert contract["semanticReleaseVersion"] == "2026.12.1"
    assert contract["resultStatus"] == "OK"
    # 统一查询入口未接线 ⇒ 显式标降级；已刷新数据集不算静态行；模型 OK 不记答案降级
    assert contract["degradation"] == {
        "degraded": True,
        "reasons": ["UNIFIED_QUERY_NOT_BOUND"],
        "known": True,
    }
    # 确定性：同输入两次构造摘要相同
    again = buildRunContract(
        resolved=_resolvedStub(manifest=_PROC_MANIFEST),
        result=result,
        citationRows=[_citationStub()],
        querySource="APP_DATASET_DIRECT_READ",
    )
    assert again == contract


def test_runContract_degradationReasons_distinguishStaticUnavailableAndUnboundRelease() -> None:
    from app.services.ai_application_result_adapter import buildRunContract

    result = {
        "status": "OK",
        "asOfDate": "2026-12-14",
        "rows": [],
        "dataset": "procurement_demo_v1",
        "datasetProvenance": None,
        "answer": {"answerStatus": "LLM_UNAVAILABLE"},
    }
    contract = buildRunContract(
        resolved=_resolvedStub(manifest=_PROC_MANIFEST, semanticVersion=None),
        result=result,
        citationRows=[],
        querySource="APP_DATASET_DIRECT_READ",
    )
    assert contract["degradation"]["degraded"] is True
    assert contract["degradation"]["reasons"] == [
        "UNIFIED_QUERY_NOT_BOUND",
        "STATIC_DATASET_NO_REFRESH",
        "SEMANTIC_RELEASE_UNBOUND",
        "ANSWER_LLM_UNAVAILABLE",
    ]
    assert contract["datasetSnapshot"] is None


def test_legacyRun_missingContract_markedUnknown_notSuccess() -> None:
    from app.services.ai_application_result_adapter import withRunContract

    legacy = {"status": "OK", "overdueQty": 60}
    upgraded = withRunContract(legacy)
    assert upgraded["overdueQty"] == 60
    assert "runContract" not in legacy  # 不原地修改入参
    contract = upgraded["runContract"]
    assert contract["unknown"] is True
    assert contract["objectCode"] is None
    assert contract["metricKey"] is None
    assert contract["rowKeysDigest"] is None
    assert contract["degradation"] == {
        "degraded": None,
        "reasons": [],
        "known": False,
        "reason": "LEGACY_RUN_MISSING_CONTRACT",
    }
    assert withRunContract(None) is None


def test_queryEngine_reusesSharedProcurementCaliber_noAppLayerRecompute() -> None:
    from app.services import ai_application_query

    source = Path(ai_application_query.__file__).read_text(encoding="utf-8")
    for symbol in ("netReceivedQty", "openQtyOf", "isClosedStatus", "closedStatusSet"):
        assert symbol in source, symbol
    assert "from app.services.procurement_caliber import" in source


def test_runContract_carriesRuleVersionTrace_andNullWhenNoRule() -> None:
    from app.services.ai_application_result_adapter import buildRunContract

    result = {
        "status": "OK",
        "asOfDate": "2026-12-14",
        "rows": [{"rowKey": "A:PO01:10"}],
        "dataset": "procurement_demo_v1",
        "ruleCode": "PROCUREMENT_LINE_JUDGEMENT",
        "ruleVersion": 1,
        "ruleEvaluation": {
            "ruleCode": "PROCUREMENT_LINE_JUDGEMENT",
            "ruleVersion": 1,
            "ruleDigest": "d" * 64,
            "factsDigest": "f" * 64,
            "overdueRowKeys": ["A:PO01:10"],
        },
        "answer": {"answerStatus": "OK"},
    }
    contract = buildRunContract(
        resolved=_resolvedStub(manifest=_PROC_MANIFEST),
        result=result,
        citationRows=[],
        querySource="APP_DATASET_DIRECT_READ",
    )
    assert contract["ruleCode"] == "PROCUREMENT_LINE_JUDGEMENT"
    assert contract["ruleVersion"] == 1
    assert contract["ruleDigest"] == "d" * 64
    assert contract["ruleFactsDigest"] == "f" * 64

    noRule = buildRunContract(
        resolved=_resolvedStub(manifest=_PROC_MANIFEST),
        result={"status": "OK", "rows": [], "answer": {"answerStatus": "SKIPPED"}},
        citationRows=[],
        querySource="APP_DATASET_DIRECT_READ",
    )
    assert noRule["ruleCode"] is None
    assert noRule["ruleVersion"] is None
    assert noRule["ruleDigest"] is None
    assert noRule["ruleFactsDigest"] is None


def test_ruleExecutionModule_reusesExistingEvaluator_noNewDsl() -> None:
    from app.services import ai_application_rule_execution

    source = Path(ai_application_rule_execution.__file__).read_text(encoding="utf-8")
    assert "from app.services.business_rule.rule_evaluator import evaluateAll" in source
    assert "buildProcurementFacts" in source
    assert "ruleReferenceProblem" in source
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id not in {"eval", "exec", "compile"}, node.func.id
    for forbidden in ("ast.literal_eval", "subprocess", "os.system"):
        assert forbidden not in source


def test_ruleRefsOf_strictShape_andEmptySectionIsNoRule() -> None:
    from app.domain.exceptions import ConflictError
    from app.services.ai_application_rule_execution import ruleRefsOf

    assert ruleRefsOf({"query": {}}) == []
    assert ruleRefsOf({"rules": {"items": [], "emptyReason": "无规则"}}) == []
    assert ruleRefsOf(
        {"rules": {"items": [{"code": "R1", "version": 2}], "emptyReason": None}}
    ) == [{"code": "R1", "version": 2}]
    for bad in (
        {"rules": "bad"},
        {"rules": {"items": [{"code": "", "version": 1}]}},
        {"rules": {"items": [{"code": "R1", "version": 0}]}},
        {"rules": {"items": [{"code": "R1", "version": True}]}},
    ):
        with pytest.raises(ConflictError):
            ruleRefsOf(bad)
