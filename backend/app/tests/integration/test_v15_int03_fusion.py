"""V1.5 INT-03 集成测试（**真实 PostgreSQL** + 生产检索/闸门链）。

覆盖：

- **INT-03.C02**：A 身份下 D1～D7 ⇒ 2 行 60 件、D4 单列、D5 不可见（真实 PG 只读链路）；
- **INT-03.C03**：制度原件可撤销 ⇒ 撤权后**不进答案 prompt**（生产目录闸判定）；
- 受控数据模型名单闸（fail-closed）；
- 真实模型档（``real_model`` 标记）：端点不可达 ⇒ skip 并点名端点。

⚠️ 本文件**不**替代生成与引用的正式验收：真实模型档只验证「链路可跑通 + 引用锚点
落在允许范围内」，正式得分由 CLI 跑批 + A04 评分器给出。
"""

from __future__ import annotations

import os
import socket
from urllib.parse import urlsplit

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.tests._pg_support import resolveTestDatabaseUrl
from scripts.eval.fusion.contract_fixture import (
    CONTRACT_DOCUMENT_ID,
    contractSearchStub,
    restoreContractDocument,
    revokeContractDocument,
    seedContractDocument,
)
from scripts.eval.fusion.policy_fixture import (
    POLICY_DOCUMENT_ID,
    installSearchStub,
    policySearchStub,
    restorePolicyDocument,
    revokePolicyDocument,
    seedPolicyDocument,
)
from scripts.eval.fusion.procurement_db_fixture import (
    seedProcurementFixture,
)
from scripts.eval.fusion.procurement_fixture import aggregateOverdue
from scripts.eval.fusion.v15_samples import sampleById
from scripts.eval.fusion.v152_contract_samples import CONTRACT_SAMPLES

pytestmark = pytest.mark.integration


@pytest.fixture
def testDbUrl() -> str:
    return resolveTestDatabaseUrl()


@pytest.fixture
async def engine(testDbUrl: str):
    eng = create_async_engine(testDbUrl)
    yield eng
    await eng.dispose()


async def _runSql(url: str, sql: str) -> list[dict]:
    """真实只读链路（守卫 + 库侧只读）。"""
    from urllib.parse import urlparse

    from app.infrastructure.business_db_pool import build_adapter
    from app.infrastructure.request_scope import RequestScope, resetScope, setScope

    parsed = urlparse(url)
    adapter = build_adapter(
        "postgresql",
        parsed.hostname or "localhost",
        parsed.port or 5433,
        (parsed.path or "").lstrip("/"),
        parsed.username or "",
        parsed.password or "",
    )
    token = setScope(RequestScope(scope_kind="system", application="v15-int03-itest"))
    try:
        return await adapter.execute_read_only(sql)
    finally:
        resetScope(token)
        await adapter.dispose()


class TestSampleTruthAgainstRealPg:
    async def test_orgAAggregateIsTwoRowsSixtyUnits(self, testDbUrl: str) -> None:
        sample = sampleById("V15-ORG-A")
        assert sample is not None
        await seedProcurementFixture(testDbUrl)
        rows = await _runSql(testDbUrl, sample.sql)
        expected = {row["metric"]: row["value"] for row in sample.expectedRows}
        assert rows[0]["overdue_rows"] == expected["overdue_rows"] == 2
        assert rows[0]["overdue_units"] == expected["overdue_units"] == 60

    async def test_crossOrgAggregateIsThreeRows140Units(self, testDbUrl: str) -> None:
        sample = sampleById("V15-CROSS-ORG")
        assert sample is not None
        await seedProcurementFixture(testDbUrl)
        rows = await _runSql(testDbUrl, sample.sql)
        assert rows[0]["overdue_rows"] == 3
        assert rows[0]["overdue_units"] == 140

    async def test_sqlMatchesPurePythonAggregate(self, testDbUrl: str) -> None:
        """期望值与夹具聚合同源（SQL 与纯 Python 不得漂移）。"""
        await seedProcurementFixture(testDbUrl)
        rows = await _runSql(testDbUrl, sampleById("V15-ORG-A").sql)
        truth = aggregateOverdue(orgCode="A")
        assert rows[0]["overdue_rows"] == truth["rowCount"]
        assert rows[0]["overdue_units"] == truth["openUnits"]

    async def test_supplierFollowUpIsOneRowThirtyUnits(self, testDbUrl: str) -> None:
        sample = sampleById("V15-SUPPLIER-A")
        await seedProcurementFixture(testDbUrl)
        rows = await _runSql(testDbUrl, sample.sql)
        assert rows[0]["overdue_rows"] == 1
        assert rows[0]["overdue_units"] == 30

    async def test_d5IsInvisibleUnderOrgAPredicate(self, testDbUrl: str) -> None:
        """D5 属 B 组织 ⇒ A 身份的聚合里**不含** 80 件。"""
        await seedProcurementFixture(testDbUrl)
        rows = await _runSql(testDbUrl, sampleById("V15-ORG-A").sql)
        assert rows[0]["overdue_units"] == 60
        visible = await _runSql(
            testDbUrl,
            "SELECT COUNT(*) AS matched_rows FROM v14a05_proc.proc_order_line "
            "WHERE org_code = 'A' AND sample_id = 'D5'",
        )
        assert visible[0]["matched_rows"] == 0

    async def test_d4IsAnomalyNotOverdue(self, testDbUrl: str) -> None:
        sample = sampleById("V15-ANOMALY")
        await seedProcurementFixture(testDbUrl)
        rows = await _runSql(testDbUrl, sample.sql)
        assert rows[0]["anomaly_rows"] == 1
        overdue = await _runSql(
            testDbUrl,
            "SELECT COUNT(*) AS overdue_rows FROM v14a05_proc.proc_order_line "
            "WHERE org_code = 'A' AND closed = FALSE AND promised_at IS NOT NULL "
            "AND promised_at < DATE '2026-12-14' "
            "AND (ordered_qty - received_qty + reversed_qty) > 0",
        )
        assert overdue[0]["overdue_rows"] == 2  # D4 不在逾期集

    async def test_sameDayExtraReceiptLeavesOnlyD6(self, testDbUrl: str) -> None:
        sample = sampleById("V15-SAME-DAY")
        assert sample is not None
        await seedProcurementFixture(testDbUrl, sample.fixtureOverrides)
        rows = await _runSql(testDbUrl, sample.sql)
        assert rows[0]["overdue_rows"] == 1
        assert rows[0]["overdue_units"] == 30

    async def test_closedOrderIsExcluded(self, testDbUrl: str) -> None:
        await seedProcurementFixture(testDbUrl)
        rows = await _runSql(
            testDbUrl,
            "SELECT COUNT(*) AS overdue_rows FROM v14a05_proc.proc_order_line "
            "WHERE sample_id = 'D7' AND closed = FALSE AND promised_at IS NOT NULL "
            "AND promised_at < DATE '2026-12-14' "
            "AND (ordered_qty - received_qty + reversed_qty) > 0",
        )
        assert rows[0]["overdue_rows"] == 0


class TestPolicyDocumentRevocation:
    async def test_documentContextIsInjectedBeforeRevocation(
        self, engine, testDbUrl: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """答案阶段开关**开** ⇒ 制度原件进 prompt（生产装配链）。"""
        from app.services.chat_document_context import buildDocumentContextResult

        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
        async with AsyncSession(engine) as session:
            await seedPolicyDocument(session)
            restore = installSearchStub(policySearchStub())
            try:
                result = await buildDocumentContextResult(
                    session, _user(), "逾期口径是什么？", topK=3, forSql=False
                )
            finally:
                restore()
        assert result.context is not None
        assert POLICY_DOCUMENT_ID in result.context

    async def test_flagOffMeansNoDocumentContext(
        self, engine, testDbUrl: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """答案阶段开关**关** ⇒ 文档依据为空（00 模式的结构）。"""
        from app.services.chat_document_context import buildDocumentContextResult

        monkeypatch.setenv("CHAT_DOC_CONTEXT", "0")
        async with AsyncSession(engine) as session:
            await seedPolicyDocument(session)
            restore = installSearchStub(policySearchStub())
            try:
                result = await buildDocumentContextResult(
                    session, _user(), "逾期口径是什么？", topK=3, forSql=False
                )
            finally:
                restore()
        assert result.context is None
        assert result.retrieval is None

    async def test_revokedDocumentNeverEntersPrompt(
        self, engine, testDbUrl: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """★ INT-03.C03：撤权后制度原件**不进答案 prompt**（生产目录闸判定）。"""
        from app.services.chat_document_context import buildDocumentContextResult

        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
        async with AsyncSession(engine) as session:
            await seedPolicyDocument(session)
            await revokePolicyDocument(session, note="INT-03 集成测试撤权")
            restore = installSearchStub(policySearchStub())
            try:
                result = await buildDocumentContextResult(
                    session, _user(), "逾期口径是什么？", topK=3, forSql=False
                )
            finally:
                restore()
                await restorePolicyDocument(session)
        assert not result.context or POLICY_DOCUMENT_ID not in result.context
        # 撤权前是能注入的 ⇒ 上面的断言不是「开关没开」的假绿
        assert result.retrieval is None or not result.retrieval.evidence

    async def test_revocationIsReversible(self, engine) -> None:
        async with AsyncSession(engine) as session:
            await seedPolicyDocument(session)
            await revokePolicyDocument(session, note="临时撤权")
            row = await session.execute(
                text(
                    "SELECT ai_context_enabled FROM document_catalog "
                    "WHERE document_id = :docId"
                ),
                {"docId": POLICY_DOCUMENT_ID},
            )
            assert row.scalar_one() is False
            await restorePolicyDocument(session)
            row = await session.execute(
                text(
                    "SELECT ai_context_enabled FROM document_catalog "
                    "WHERE document_id = :docId"
                ),
                {"docId": POLICY_DOCUMENT_ID},
            )
            assert row.scalar_one() is True


class TestControlledModelAllowlist:
    async def test_externalModelWithoutAllowlistIsRejected(self, engine) -> None:
        """受控数据名单闸 fail-closed：不在名单 ⇒ 拒绝调用。"""
        from app.services.model_gateway.sensitivity import (
            assertAuthorizedForControlledData,
        )

        class _Cfg:
            model_name = "not-allowed-model"
            provider = "openai_compatible_proxy"
            api_endpoint = "https://api.example.com/v1"

        from app.domain.exceptions import ControlledDataModelDenied

        with pytest.raises(ControlledDataModelDenied):
            assertAuthorizedForControlledData(_Cfg(), allowlist=frozenset({"other-model"}))

    async def test_internalModelIsAlwaysAuthorized(self, engine) -> None:
        from app.services.model_gateway.sensitivity import (
            assertAuthorizedForControlledData,
        )

        class _Cfg:
            model_name = "local-model"
            provider = "openai_compatible_proxy"
            api_endpoint = "http://127.0.0.1:8888/v1"

        assertAuthorizedForControlledData(_Cfg(), allowlist=frozenset())


@pytest.mark.real_model
class TestRealModelFusion:
    """真实模型档：**端点不可达 ⇒ skip 并点名端点**（不制造误导性红）。

    ⚠️ 测试库的 ``llm_config`` 会被 pytest 的清库流程清掉 ⇒ 本用例**自己**
    播种模型行（凭据走环境变量，**不进仓库**），登记册见
    ``Harness/changes/2026-12-22-v15-int03/verification.md``。
    """

    async def test_realModelProducesCitationWithinAllowedAnchors(
        self, engine, testDbUrl: str
    ) -> None:
        modelName = os.environ.get("V15_INT03_MODEL_NAME", "").strip()
        endpoint = os.environ.get("V15_INT03_MODEL_ENDPOINT", "").strip()
        apiKey = os.environ.get("V15_INT03_MODEL_API_KEY", "").strip()
        if not (modelName and endpoint):
            pytest.skip(
                "未配置 V15_INT03_MODEL_NAME / V15_INT03_MODEL_ENDPOINT；"
                "本用例需真实模型档（凭据只走环境变量，不进仓库）"
            )
        if not _isReachable(endpoint):
            pytest.skip(f"真实模型端点不可达（TCP 探活超时）：{endpoint}")
        from sqlalchemy import select

        from app.domain.models import LlmConfig
        from app.infrastructure.llm.factory import createClient
        from app.infrastructure.security.crypto import encryptApiKey
        from scripts.eval.fusion.generation import (
            AnswerRequest,
            generateAnswer,
            metricLabelsFor,
            resolveModelBinding,
        )
        from scripts.eval.fusion.v15_runner import allowedCitations, injectedRefs

        sample = sampleById("V15-ORG-A")
        async with AsyncSession(engine) as session:
            session.add(
                LlmConfig(
                    model_name=modelName,
                    provider="openai_compatible_proxy",
                    api_endpoint=endpoint,
                    api_key_encrypted=encryptApiKey(apiKey) if apiKey else "",
                    cost_per_1k_input=0,
                    cost_per_1k_output=0,
                    max_input_tokens=8192,
                    weight=10,
                    cost_threshold=100,
                    is_active=True,
                    capability_type="chat",
                )
            )
            await session.commit()
            binding = await resolveModelBinding(session, modelName)
            config = (
                await session.execute(
                    select(LlmConfig).where(LlmConfig.id == binding.configId)
                )
            ).scalar_one()
            client = createClient(config)
            assert client is not None
            from app.services.chat_document_context import buildDocumentContextResult

            await seedPolicyDocument(session)
            await seedProcurementFixture(testDbUrl)
            restore = installSearchStub(policySearchStub())
            try:
                contextResult = await buildDocumentContextResult(
                    session, _user(), sample.question, topK=3, forSql=False
                )
            finally:
                restore()
            allowed = allowedCitations(sample, injectedRefs(contextResult))
            request = AnswerRequest(
                sampleId=sample.sampleId,
                mode="10",
                question=sample.question,
                dataSummary="overdue_rows=2，overdue_units=60",
                documentContext=contextResult.context,
                identityRef=sample.identityRef,
                allowedCitations=allowed,
                metricLabels=metricLabelsFor(list(sample.expectedRows)),
            )
            outcome = await generateAnswer(client, request, binding)
        assert outcome.status == "OK", outcome.error
        assert outcome.citations
        assert set(outcome.citations) <= set(allowed)


def _user():
    from app.dependencies import CurrentUser

    return CurrentUser(
        userId="int03-itest-purchaser",
        tenantId="default",
        roles=("purchaser",),
        departments=("A",),
        dbUserId=0,
        jti=None,
        tokenExp=None,
    )


def _isReachable(endpoint: str) -> bool:
    """TCP 探活（不触发业务请求）。"""
    parts = urlsplit(endpoint)
    port = parts.port or (443 if parts.scheme == "https" else 80)
    try:
        with socket.create_connection((parts.hostname or "", port), timeout=2.0):
            return True
    except OSError:
        return False


class TestContractFactQuestion:
    """V1.5.2 INT-03：合同事实题（``FUSION-013`` / ``FUSION-014``）的真实链路。

    覆盖两件事：

    1. **召回侧通**：合同原件进 prompt，引用可回查原件（生产装配链 + 生产目录闸）；
    2. **撤权即隔离**：只撤销合同原件 ⇒ 依据不再进 prompt（生产闸门判定）。
    """

    async def test_contractDocumentEntersPromptWithLiveRef(
        self, engine, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from app.services.chat_document_context import buildDocumentContextResult

        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
        async with AsyncSession(engine) as session:
            await seedContractDocument(session)
            restore = installSearchStub(contractSearchStub())
            try:
                result = await buildDocumentContextResult(
                    session,
                    _user(),
                    "冷轧钢板采购合同约定的逾期交货扣款比例是多少？",
                    topK=3,
                    forSql=False,
                )
            finally:
                restore()
                await restoreContractDocument(session)
        assert result.context is not None
        assert CONTRACT_DOCUMENT_ID in result.context
        # 原文条款确实进了 prompt（定位串可见）
        assert "0.3%" in result.context
        assert "30%作为预付款" in "".join(result.context.split())

    async def test_productionCitationRefIsPageLevel(
        self, engine, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """★ C03（O-5）：命中带页码 ⇒ 生产证据引用是**页级** ``DOC-EVAL-001#p1``。

        口径与题库 ``citation_locator`` 一致（金标 c-001/c-002 expectedPages=[1]）⇒
        A04 评分器不再因「文档级 vs 页级」结构性判 ``CITATION_ANCHOR_MISMATCH``。
        """
        from app.services.chat_document_context import buildDocumentContextResult

        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
        async with AsyncSession(engine) as session:
            await seedContractDocument(session)
            restore = installSearchStub(contractSearchStub())
            try:
                result = await buildDocumentContextResult(
                    session, _user(), "预付款比例是多少？", topK=3, forSql=False
                )
            finally:
                restore()
                await restoreContractDocument(session)
        refs = [item.ref for item in (result.retrieval.evidence or [])]
        # 替身返回两条 chunk（付款 / 违约条款，均第 1 页）⇒ 两条都产出页级锚点。
        assert refs
        assert set(refs) == {f"{CONTRACT_DOCUMENT_ID}#p1"}
        assert all(item.source_ref is not None and item.source_ref.page == 1
                   for item in result.retrieval.evidence or [])

    async def test_productionCitationRefFallsBackToDocumentLevelWithoutPage(
        self, engine, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """无页码（v1 哨兵 / 旧命中形态）⇒ 文档级 ``DOC-EVAL-001``，不猜页。"""
        from app.services.chat_document_context import buildDocumentContextResult

        base = contractSearchStub()

        async def noPageStub(self, query_text, **kwargs):
            hits = await base(self, query_text, **kwargs)
            return [
                {key: value for key, value in hit.items() if key != "page_number"}
                for hit in hits
            ]

        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
        async with AsyncSession(engine) as session:
            await seedContractDocument(session)
            restore = installSearchStub(noPageStub)
            try:
                result = await buildDocumentContextResult(
                    session, _user(), "预付款比例是多少？", topK=3, forSql=False
                )
            finally:
                restore()
                await restoreContractDocument(session)
        refs = [item.ref for item in (result.retrieval.evidence or [])]
        assert refs
        assert set(refs) == {CONTRACT_DOCUMENT_ID}
        assert all("#" not in ref for ref in refs)

    async def test_revokedContractNeverEntersPrompt(
        self, engine, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """★ 撤权后合同原件**不进答案 prompt**（生产目录闸判定，非替身判定）。"""
        from app.services.chat_document_context import buildDocumentContextResult

        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
        async with AsyncSession(engine) as session:
            await seedContractDocument(session)
            await revokeContractDocument(session, note="INT-03 合同撤权")
            restore = installSearchStub(contractSearchStub())
            try:
                result = await buildDocumentContextResult(
                    session, _user(), "预付款比例是多少？", topK=3, forSql=False
                )
            finally:
                restore()
                await restoreContractDocument(session)
        assert not result.context or CONTRACT_DOCUMENT_ID not in result.context
        assert result.retrieval is None or not result.retrieval.evidence

    async def test_contractSampleHasNoDataQuery(self) -> None:
        """合同事实题**没有数据面聚合** ⇒ 运行器不得对它发查询。"""
        for sample in CONTRACT_SAMPLES:
            assert sample.sql is None
            assert sample.hasDataQuery is False
            assert sample.evidenceRefs == ("DOC-EVAL-001#p1",)
