"""INT-05 · 开放面只读执行端口单元测试（映射口径 + 开关 + 默认拒绝）。

覆盖：
- 内部结果 → 开放面事实/引用的**映射口径**（行键 / 指标 / 数值 / 单位）；
- 比率型结果的单位口径（比率单位是 ``%``，不是聚合单位「件」）；
- 筛选维度 → 内部维度的映射（period / siteCode / unit / asOfDate）；
- ``ENABLE_OPEN_API_DOMAIN_PORT`` **默认关** ⇒ 端口未装配（默认拒绝）；
- 委托主体携带 DB 权威主键（执行期重验的载体）。

这些是**纯函数**断言（无 DB、无网络）；DB 侧证据见
``app/tests/integration/test_v15_int_05_open_api_mcp.py``。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.config import getSettings
from app.domain.open_api_schemas import OpenQueryFilters
from app.services.open_api_adapter import UnboundOpenApiDomainPort
from app.services.open_api_delegation import buildPrincipal
from app.services.open_api_domain_port import (
    AGGREGATE_ROW_KEY_PREFIX,
    FALLBACK_RATIO_METRIC_CODE,
    OVERDUE_METRIC_CODE,
    _answerText,
    _citationList,
    _factsFromResult,
    _filtersToInternal,
    _parametersFromFilters,
    buildOpenApiDomainPort,
    openApiDomainPortEnabled,
)


@pytest.fixture(autouse=True)
def _cleanSettings(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("ENABLE_OPEN_API_DOMAIN_PORT", raising=False)
    monkeypatch.delenv("ENABLE_AI_APPLICATIONS", raising=False)
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


def test_overdueResult_mapsToFactsWithRowKeyMetricValueAndUnit() -> None:
    result = {
        "kind": "OVERDUE_OPEN_LINES",
        "rows": [
            {
                "orgCode": "A",
                "rowKey": "A:PO01:10",
                "openQty": 30,
                "unit": "件",
            }
        ],
        "citations": [
            {
                "citationId": "c1",
                "documentId": "doc-1",
                "versionId": "v1",
                "locator": "page:1",
            }
        ],
    }
    citations = _citationList(result)
    assert citations[0].document_id == "doc-1"
    assert citations[0].version_id == "v1"
    assert citations[0].locator == "page:1"

    facts = _factsFromResult(result, citations)
    assert len(facts) == 1
    assert facts[0].organization == "A"
    assert facts[0].row_key == "A:PO01:10"
    assert facts[0].metric == OVERDUE_METRIC_CODE
    assert str(facts[0].value) == "30"
    assert facts[0].unit == "件"
    assert len(facts[0].citations) == 1


def test_ratioResult_mapsToSingleAggregateFact_andUnitIsPercent() -> None:
    result = {
        "kind": "RATIO_AGGREGATE",
        "metricCode": "PRODUCTION_PLAN_ATTAINMENT",
        "value": 73.33,
        "unit": "件",
        "displayText": "73.33%",
        "organizationCodes": ["PLANT"],
        "evidenceRows": ["line1", "line2"],
    }
    facts = _factsFromResult(result, ())
    assert len(facts) == 1
    assert facts[0].row_key == AGGREGATE_ROW_KEY_PREFIX + "line1,line2"
    assert facts[0].metric == "PRODUCTION_PLAN_ATTAINMENT"
    assert str(facts[0].value) == "73.33"
    # 比率的单位是百分比（**不是**聚合单位「件」）
    assert facts[0].unit == "%"
    assert facts[0].organization == "PLANT"


def test_ratioResult_withoutMetricCode_fallsBackToStableMetricCode() -> None:
    facts = _factsFromResult(
        {"kind": "RATIO_AGGREGATE", "value": None, "unit": "件"}, ()
    )
    assert facts[0].metric == FALLBACK_RATIO_METRIC_CODE
    assert facts[0].value is None
    assert facts[0].unit == "件"


def test_unknownResultKind_doesNotFabricateFacts() -> None:
    assert _factsFromResult({"kind": "SOMETHING_ELSE"}, ()) == ()


def test_answerText_neverFabricatesWhenModelUnavailable() -> None:
    assert _answerText({"answer": {"answerStatus": "LLM_UNAVAILABLE", "answer": None}}) == ""
    assert _answerText({"answer": {"answerStatus": "OK", "answer": "文本"}}) == "文本"
    assert _answerText({}) == ""


def test_filtersMapToInternalDimensions() -> None:
    filters = OpenQueryFilters(
        organization_codes=["A"],
        supplier_keys=["甲"],
        period="2026-12",
        site_code="PLANT1",
        unit="件",
        as_of_date="2026-12-14",
    )
    internal = _filtersToInternal(filters)
    assert internal.organization_codes == ["A"]
    assert internal.supplier_keys == ["甲"]
    assert internal.period == "2026-12"
    assert internal.site_code == "PLANT1"
    assert internal.unit == "件"

    parameters = _parametersFromFilters(filters)
    assert parameters["asOfDate"] == "2026-12-14"


def test_filtersSiteKeysFallbackToSiteCode() -> None:
    internal = _filtersToInternal(OpenQueryFilters(site_keys=["SITE_A"]))
    assert internal.site_code == "SITE_A"


def test_domainPortEnabled_requiresBothSwitches(monkeypatch: pytest.MonkeyPatch) -> None:
    assert openApiDomainPortEnabled() is False

    monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "true")
    getSettings.cache_clear()
    assert openApiDomainPortEnabled() is False  # 端口开关仍关

    monkeypatch.setenv("ENABLE_OPEN_API_DOMAIN_PORT", "true")
    getSettings.cache_clear()
    assert openApiDomainPortEnabled() is True

    monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "false")
    getSettings.cache_clear()
    assert openApiDomainPortEnabled() is False


def test_buildDomainPort_defaultsToUnboundDenyPort() -> None:
    port = buildOpenApiDomainPort()
    assert isinstance(port, UnboundOpenApiDomainPort)


def test_buildDomainPort_bindsRealPortWhenBothSwitchesOn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.open_api_domain_port import AiApplicationOpenApiDomainPort

    monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "true")
    monkeypatch.setenv("ENABLE_OPEN_API_DOMAIN_PORT", "true")
    getSettings.cache_clear()
    port = buildOpenApiDomainPort()
    assert isinstance(port, AiApplicationOpenApiDomainPort)


def test_buildPrincipal_carriesDbAuthoritativeUserId() -> None:
    class _Identity:
        userId = "alice"
        dbUserId = 42
        roles = frozenset({"viewer"})
        organizations = frozenset({"A"})

    class _App:
        app_key = "app-1"

    class _Version:
        version_no = 3

    class _Resolved:
        app = _App()
        version = _Version()
        identity = _Identity()
        manifestDigest = "digest"
        authorizedOrganizations = ("A",)
        effectiveRoles = ("viewer",)
        hitType = "STABLE"

    principal = buildPrincipal(
        _Resolved(),  # type: ignore[arg-type]
        expiresAt=datetime.now(UTC) + timedelta(hours=1),
    )
    assert principal.db_user_id == 42
    assert principal.user_id == "alice"
    assert principal.app_id == "app-1"
    assert principal.app_version == "3"
