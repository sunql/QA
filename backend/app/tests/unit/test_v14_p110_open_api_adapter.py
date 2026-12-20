"""P1-10 · T04 只读 REST 适配器单元测试（隔离替身端口，无网络/无业务副作用）。"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from app.domain.open_api_schemas import (
    OpenCitation,
    OpenEvidenceItem,
    OpenFact,
    OpenQueryFilters,
    OpenQueryRequest,
)
from app.services.open_api_adapter import (
    SCOPE_OPEN_EVIDENCE,
    SCOPE_OPEN_QUERY,
    OpenApiPrincipal,
    OpenApiReadOnlyAdapter,
    OpenDomainEvidenceResult,
    OpenDomainQueryResult,
    validatePrincipal,
)
from app.services.open_api_errors import ErrorCategory, OpenApiException

pytestmark = pytest.mark.asyncio


def _principal(**overrides) -> OpenApiPrincipal:
    base = dict(
        client_id="client-a",
        user_id="alice",
        app_id="app-procurement",
        app_version="v1.2.3",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
        scopes=frozenset({SCOPE_OPEN_QUERY, SCOPE_OPEN_EVIDENCE}),
        allowed_organizations=frozenset({"A"}),
        revoked=False,
    )
    base.update(overrides)
    return OpenApiPrincipal(**base)


class _RecordingPort:
    def __init__(self, *, queryResult=None, evidenceResult=None, delay=0.0, error=None):
        self.queryCalls: list[dict] = []
        self.evidenceCalls: list[dict] = []
        self._queryResult = queryResult
        self._evidenceResult = evidenceResult
        self._delay = delay
        self._error = error

    async def executeQuery(self, principal, **kwargs):
        self.queryCalls.append({"principal": principal, **kwargs})
        if self._delay:
            await asyncio.sleep(self._delay)
        if self._error:
            raise self._error
        if self._queryResult is not None:
            return self._queryResult
        fact = OpenFact(
            organization="A",
            row_key="PO01-10",
            metric="overdue_open_qty",
            value=30,
            unit="件",
            citations=[OpenCitation(document_id="DOC-1", version_id="v1", locator="p1")],
        )
        return OpenDomainQueryResult(
            answer="A 逾期 1 行共 30 件",
            facts=(fact,),
            execution_id="exec-1",
            run_id="run-1",
        )

    async def loadEvidence(self, principal, **kwargs):
        self.evidenceCalls.append({"principal": principal, **kwargs})
        if self._delay:
            await asyncio.sleep(self._delay)
        if self._error:
            raise self._error
        if self._evidenceResult is not None:
            return self._evidenceResult
        return OpenDomainEvidenceResult(
            run_id=kwargs["runId"],
            execution_id=kwargs.get("executionId") or "exec-1",
            items=(
                OpenEvidenceItem(
                    evidence_id="ev-1",
                    document_id="DOC-1",
                    version_id="v1",
                    locator="p1",
                    source_type="document",
                ),
            ),
            total=1,
        )


async def test_query_happyPath_returnsAuthorizedFieldsAndBoundVersion() -> None:
    port = _RecordingPort()
    adapter = OpenApiReadOnlyAdapter(port)
    dto = OpenQueryRequest(
        question="哪些订单逾期？",
        filters=OpenQueryFilters(organization_codes=["A"]),
    )
    response = await adapter.query(
        principal=_principal(), appId="app-procurement", dto=dto, requestId="req-1"
    )
    assert response.answer
    assert response.app_version == "v1.2.3"
    assert response.execution_id == "exec-1"
    assert response.run_id == "run-1"
    assert response.request_id == "req-1"
    assert response.facts[0].citations[0].locator == "p1"
    call = port.queryCalls[0]
    assert call["principal"].user_id == "alice"
    assert call["question"] == "哪些订单逾期？"
    assert call["requestId"] == "req-1"
    assert call["timeoutSeconds"] == 10.0


async def test_sameAdapter_servesTwoApplicationsWithBoundPrincipals() -> None:
    port = _RecordingPort()
    adapter = OpenApiReadOnlyAdapter(port)
    openA = await adapter.query(
        principal=_principal(app_id="app-procurement", app_version="v1.0.0"),
        appId="app-procurement",
        dto=OpenQueryRequest(question="q1"),
        requestId="r1",
    )
    openB = await adapter.query(
        principal=_principal(
            app_id="app-production-plan",
            app_version="v2.0.0",
            allowed_organizations=frozenset({"B"}),
        ),
        appId="app-production-plan",
        dto=OpenQueryRequest(question="q2", filters=OpenQueryFilters(organization_codes=["B"])),
        requestId="r2",
    )
    assert openA.app_version == "v1.0.0"
    assert openB.app_version == "v2.0.0"
    assert port.queryCalls[0]["principal"].app_id == "app-procurement"
    assert port.queryCalls[1]["principal"].app_id == "app-production-plan"


async def test_principalValidation_rejectsBeforePortCall() -> None:
    cases = [
        (_principal(user_id=""), ErrorCategory.AUTH_INVALID, 401),
        (_principal(client_id=""), ErrorCategory.AUTH_INVALID, 401),
        (
            _principal(expires_at=datetime.now(UTC) - timedelta(seconds=1)),
            ErrorCategory.AUTH_INVALID,
            401,
        ),
        (_principal(revoked=True), ErrorCategory.AUTH_INVALID, 401),
        (_principal(scopes=frozenset()), ErrorCategory.SCOPE_INSUFFICIENT, 403),
    ]
    for principal, category, status in cases:
        port = _RecordingPort()
        adapter = OpenApiReadOnlyAdapter(port)
        with pytest.raises(OpenApiException) as excInfo:
            await adapter.query(
                principal=principal,
                appId="app-procurement",
                dto=OpenQueryRequest(question="q"),
                requestId="r",
            )
        assert excInfo.value.failure.category == category
        assert excInfo.value.failure.httpStatus == status
        assert port.queryCalls == []


async def test_crossAppAppIdMismatch_isResourceNotVisible_noPortCall() -> None:
    port = _RecordingPort()
    adapter = OpenApiReadOnlyAdapter(port)
    with pytest.raises(OpenApiException) as excInfo:
        await adapter.query(
            principal=_principal(app_id="app-procurement"),
            appId="app-production-plan",
            dto=OpenQueryRequest(question="q"),
            requestId="r",
        )
    assert excInfo.value.failure.category == ErrorCategory.RESOURCE_NOT_VISIBLE
    assert excInfo.value.failure.httpStatus == 404
    assert port.queryCalls == []


async def test_filterScopeExpansion_rejectedBeforePortCall() -> None:
    port = _RecordingPort()
    adapter = OpenApiReadOnlyAdapter(port)
    with pytest.raises(OpenApiException) as excInfo:
        await adapter.query(
            principal=_principal(allowed_organizations=frozenset({"A"})),
            appId="app-procurement",
            dto=OpenQueryRequest(
                question="q", filters=OpenQueryFilters(organization_codes=["B"])
            ),
            requestId="r",
        )
    assert excInfo.value.failure.category == ErrorCategory.SCOPE_INSUFFICIENT
    assert port.queryCalls == []


async def test_queryTimeout_mapsToTimeoutCategory_noRetry() -> None:
    port = _RecordingPort(delay=0.5)
    adapter = OpenApiReadOnlyAdapter(port)
    dto = OpenQueryRequest(question="q", timeout_ms=100)
    with pytest.raises(OpenApiException) as excInfo:
        await adapter.query(
            principal=_principal(), appId="app-procurement", dto=dto, requestId="r"
        )
    assert excInfo.value.failure.category == ErrorCategory.TIMEOUT
    assert excInfo.value.failure.httpStatus == 504
    assert len(port.queryCalls) == 1


async def test_portError_sanitizedNoSecretOrStack() -> None:
    port = _RecordingPort(error=RuntimeError("Traceback ... sk-supersecret at /srv/x.py"))
    adapter = OpenApiReadOnlyAdapter(port)
    with pytest.raises(OpenApiException) as excInfo:
        await adapter.query(
            principal=_principal(),
            appId="app-procurement",
            dto=OpenQueryRequest(question="q"),
            requestId="r",
        )
    failure = excInfo.value.failure
    assert failure.category == ErrorCategory.DEPENDENCY_UNAVAILABLE
    assert "sk-supersecret" not in failure.message
    assert "Traceback" not in failure.message
    assert "/srv/x.py" not in failure.message


async def test_evidence_crossAppRunIdExchange_rejectedAsNotVisible() -> None:
    port = _RecordingPort(
        evidenceResult=OpenDomainEvidenceResult(
            run_id="run-of-another-app",
            execution_id="exec-x",
            items=(),
            total=0,
        )
    )
    adapter = OpenApiReadOnlyAdapter(port)
    with pytest.raises(OpenApiException) as excInfo:
        await adapter.evidence(
            principal=_principal(),
            appId="app-procurement",
            runId="run-1",
            executionId=None,
            requestId="r",
        )
    assert excInfo.value.failure.category == ErrorCategory.RESOURCE_NOT_VISIBLE
    assert excInfo.value.failure.httpStatus == 404


async def test_evidence_revalidatesPrincipalEachCall() -> None:
    port = _RecordingPort()
    adapter = OpenApiReadOnlyAdapter(port)
    response = await adapter.evidence(
        principal=_principal(),
        appId="app-procurement",
        runId="run-1",
        executionId=None,
        requestId="r1",
    )
    assert response.run_id == "run-1"
    assert len(port.evidenceCalls) == 1

    # 下一次证据查询携带已撤销/过期主体 → 拒绝且不再调用端口
    for bad in (
        _principal(revoked=True),
        _principal(expires_at=datetime.now(UTC) - timedelta(seconds=5)),
    ):
        with pytest.raises(OpenApiException) as excInfo:
            await adapter.evidence(
                principal=bad,
                appId="app-procurement",
                runId="run-1",
                executionId=None,
                requestId="r2",
            )
        assert excInfo.value.failure.category == ErrorCategory.AUTH_INVALID
    assert len(port.evidenceCalls) == 1


async def test_evidence_paginationLimitsAndRunMatching() -> None:
    port = _RecordingPort()
    adapter = OpenApiReadOnlyAdapter(port)
    with pytest.raises(OpenApiException) as excInfo:
        await adapter.evidence(
            principal=_principal(),
            appId="app-procurement",
            runId="run-1",
            executionId=None,
            limit=101,
            offset=0,
            requestId="r",
        )
    assert excInfo.value.failure.category == ErrorCategory.INVALID_ARGUMENT
    assert port.evidenceCalls == []

    mismatch = _RecordingPort(
        evidenceResult=OpenDomainEvidenceResult(
            run_id="run-1", execution_id="exec-other", items=(), total=0
        )
    )
    adapter2 = OpenApiReadOnlyAdapter(mismatch)
    with pytest.raises(OpenApiException) as excInfo:
        await adapter2.evidence(
            principal=_principal(),
            appId="app-procurement",
            runId="run-1",
            executionId="exec-1",
            requestId="r",
        )
    assert excInfo.value.failure.category == ErrorCategory.RESOURCE_NOT_VISIBLE


async def test_validatePrincipal_acceptsValidAndRejectsMissingAppVersion() -> None:
    validatePrincipal(
        _principal(), appId="app-procurement", requiredScope=SCOPE_OPEN_QUERY
    )
    with pytest.raises(OpenApiException) as excInfo:
        validatePrincipal(
            _principal(app_version=""),
            appId="app-procurement",
            requiredScope=SCOPE_OPEN_QUERY,
        )
    assert excInfo.value.failure.category == ErrorCategory.DEPENDENCY_UNAVAILABLE


async def test_c02_missingFinalUserOrExpiredDelegation_rejected_noServiceAccountFallback() -> None:
    """C02 契约：缺最终用户或委托过期 → 拒绝，不回退服务账号。"""
    for principal in (
        _principal(user_id=""),
        _principal(expires_at=datetime.now(UTC) - timedelta(seconds=1)),
    ):
        port = _RecordingPort()
        adapter = OpenApiReadOnlyAdapter(port)
        with pytest.raises(OpenApiException) as excInfo:
            await adapter.query(
                principal=principal,
                appId="app-procurement",
                dto=OpenQueryRequest(question="q"),
                requestId="r-c02",
            )
        assert excInfo.value.failure.category == ErrorCategory.AUTH_INVALID
        assert excInfo.value.failure.httpStatus == 401
        assert port.queryCalls == []
        assert "service" not in excInfo.value.failure.message.lower()
