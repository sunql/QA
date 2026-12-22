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

import socket
from urllib.parse import urlsplit

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.tests._pg_support import resolveTestDatabaseUrl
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
        self, engine, testDbUrl: str
    ) -> None:
        from app.services.chat_document_context import buildDocumentContextResult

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

    async def test_revokedDocumentNeverEntersPrompt(self, engine, testDbUrl: str) -> None:
        """★ INT-03.C03：撤权后制度原件**不进答案 prompt**（生产目录闸判定）。"""
        from app.services.chat_document_context import buildDocumentContextResult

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
    async def test_realModelProducesCitationWithinAllowedAnchors(
        self, engine, testDbUrl: str
    ) -> None:
        """真实模型档：链路可跑通 + 引用落在**本次可用**来源内。"""
        modelName, endpoint = await _realModelBinding(engine)
        if not modelName:
            pytest.skip("测试库未登记本地模型（llm_config 无 127.0.0.1 端点）")
        if not _isReachable(endpoint):
            pytest.skip(f"真实模型端点不可达（TCP 探活超时）：{endpoint}")
        from sqlalchemy import select

        from app.domain.models import LlmConfig
        from app.infrastructure.llm.factory import createClient
        from scripts.eval.fusion.generation import (
            AnswerRequest,
            generateAnswer,
            metricLabelsFor,
            resolveModelBinding,
        )
        from scripts.eval.run_fusion_v15 import _allowedCitations, _injectedRefs

        sample = sampleById("V15-ORG-A")
        async with AsyncSession(engine) as session:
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
            allowed = _allowedCitations(sample, _injectedRefs(contextResult))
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


async def _realModelBinding(engine) -> tuple[str, str]:
    """测试库里登记的本地模型（名 + 端点）；**不猜生产模型名**。"""
    async with AsyncSession(engine) as session:
        row = await session.execute(
            text(
                "SELECT model_name, api_endpoint FROM llm_config WHERE is_active "
                "AND api_endpoint LIKE 'http://127.0.0.1%' LIMIT 1"
            )
        )
        found = row.mappings().first()
    if found is None:
        return "", ""
    return str(found["model_name"]), str(found["api_endpoint"] or "")


def _isReachable(endpoint: str) -> bool:
    """TCP 探活（不触发业务请求）。"""
    parts = urlsplit(endpoint)
    port = parts.port or (443 if parts.scheme == "https" else 80)
    try:
        with socket.create_connection((parts.hostname or "", port), timeout=2.0):
            return True
    except OSError:
        return False
