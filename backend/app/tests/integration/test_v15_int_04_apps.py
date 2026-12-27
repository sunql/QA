"""INT-04 集成测试：双应用真实数据源刷新 / 真实问答 / 独立灰度恢复（真实 PG + 完整 API）。

覆盖 INT-04 验收矩阵：
- C09：隔离源更新一行并刷新，目标应用追到变化；另一应用版本/行集不变；
  静态行（无刷新记录）在 requireRefresh 清单下不得充当真实接入；
- C02：查询 A 后追问供应商甲（60 → 30），写工具调用为 0；
- T03：接入版本化证据检索 + 模型网关 + TokenUsageService（模型不可用时结构化登记）；
- C03：生产计划达成率绑定指标版本（110/150=73.33%，非行比例平均；零总计划无数据）；
- C05/C08：灰度采购 v2 期间生产持续查询 → 撤灰恢复 v1 + 回退，生产版本/结果不变；
  撤权不随回退恢复；
- C06/T07：停用候选模型阻断发布，稳定版仍可用，旧评分不自动沿用；
- C01：相同清单重复导入无重复激活。
"""

from __future__ import annotations

import copy
import json
from datetime import UTC, datetime
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.ai_application_models import (
    AiApplication,
    AiApplicationDatasetRow,
    AiApplicationGrayHit,
    AiApplicationRun,
    AiApplicationVersion,
)
from app.domain.models import LlmConfig, SessionTokenUsage
from app.infrastructure.llm.base_client import LlmMessage, LlmResponse
from app.services.ai_application_manifest import candidateDigest
from app.services.ai_application_runtime import clearApplicationResultCache
from app.tests import _pg_support
from app.tests.integration._v14_p108_support import (
    ADMIN_HEADERS,
    BASE,
    DUAL_HEADERS,
    NONE_HEADERS,
    PROC_AB_HEADERS,
    PROC_APP,
    PROC_HEADERS,
    PROCUREMENT_ORDERS,
    PROD_APP,
    PROD_HEADERS,
    PRODUCTION_ROWS,
    ROLE_PROC,
    ROLE_PROD,
    addGrantViaApi,
    countRows,
    createAppViaApi,
    publishViaApi,
    seedIdentityWorld,
    setupProcurementApp,
    setupProductionApp,
)

pytestmark = pytest.mark.asyncio

SOURCE_SCHEMA = "v15_int04_src"


@pytest.fixture()
async def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "true")
    getSettings.cache_clear()
    clearApplicationResultCache()
    async for ac in _pg_support.pgApiClient():
        yield ac
    clearApplicationResultCache()
    getSettings.cache_clear()


@pytest.fixture()
async def world(client: AsyncClient, dbSession: AsyncSession):
    return await seedIdentityWorld(dbSession)


async def _dropSourceSchema(session: AsyncSession) -> None:
    await session.execute(text(f"DROP SCHEMA IF EXISTS {SOURCE_SCHEMA} CASCADE"))
    await session.commit()


async def _seedSourceTables(session: AsyncSession) -> None:
    await _dropSourceSchema(session)
    await session.execute(text(f"CREATE SCHEMA {SOURCE_SCHEMA}"))
    for table in ("proc_src", "prod_src"):
        await session.execute(
            text(
                f"CREATE TABLE {SOURCE_SCHEMA}.{table} ("
                "org_code text NOT NULL, row_key text NOT NULL, payload jsonb NOT NULL, "
                "source_version text, PRIMARY KEY (org_code, row_key))"
            )
        )
    for order in PROCUREMENT_ORDERS:
        org = str(order["org"])
        rowKey = f"{org}:{order['poNo']}:{order['poLine']}"
        payload = {
            "sample": order["sample"],
            "orgCode": order["org"],
            "poNo": order["poNo"],
            "poLine": order["poLine"],
            "supplierCode": order["supplierCode"],
            "expectedDate": order["expectedDate"],
            "orderQty": order["orderQty"],
            "orderStatus": order["orderStatus"],
            "unit": order["unit"],
            "siteCode": order["siteCode"],
            "receipts": copy.deepcopy(order["receipts"]),
        }
        await session.execute(
            text(
                f"INSERT INTO {SOURCE_SCHEMA}.proc_src "
                "(org_code, row_key, payload, source_version) "
                "VALUES (:org, :rowKey, CAST(:payload AS jsonb), :version)"
            ),
            {
                "org": org,
                "rowKey": rowKey,
                "payload": json.dumps(payload, ensure_ascii=False),
                "version": "src-1",
            },
        )
    for row in PRODUCTION_ROWS:
        await session.execute(
            text(
                f"INSERT INTO {SOURCE_SCHEMA}.prod_src "
                "(org_code, row_key, payload, source_version) "
                "VALUES (:org, :rowKey, CAST(:payload AS jsonb), :version)"
            ),
            {
                "org": str(row["org"]),
                "rowKey": str(row["rowKey"]),
                "payload": json.dumps(row["payload"], ensure_ascii=False),
                "version": "plan-1",
            },
        )
    await session.commit()


def _sourceManifest(base: dict[str, Any], datasetKey: str) -> dict[str, Any]:
    manifest = copy.deepcopy(base)
    manifest["query"]["dataset"] = datasetKey
    manifest["query"]["requireRefresh"] = True
    manifest["evaluationReports"] = {
        "items": [],
        "emptyReason": "INT-04 隔离测试：未绑定正式评测报告",
    }
    return manifest


async def _sourceApp(
    client: AsyncClient,
    *,
    appKey: str,
    name: str,
    organizationScope: str | None,
    role: str,
    manifest: dict[str, Any],
) -> dict[str, Any]:
    await createAppViaApi(
        client, appKey=appKey, name=name, organizationScope=organizationScope
    )
    await addGrantViaApi(client, appKey, "ROLE", role)
    return await publishViaApi(client, appKey=appKey, manifest=manifest)


# ---------------------------------------------------------------------------
# C09：隔离源刷新 → 目标应用追到变化，另一应用版本与行集不变
# ---------------------------------------------------------------------------


async def test_c09_datasetRefresh_isolatedSource_tracksTargetOnly_notStaticRows(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await _seedSourceTables(dbSession)
    procDataset = "procurement_src_v1"
    prodDataset = "production_src_v1"
    await _sourceApp(
        client,
        appKey=PROC_APP,
        name="采购只读问答（源刷新）",
        organizationScope=None,
        role=ROLE_PROC,
        manifest=_sourceManifest(world["procManifest"], procDataset),
    )
    await _sourceApp(
        client,
        appKey=PROD_APP,
        name="生产计划达成率（源刷新）",
        organizationScope="PLANT",
        role=ROLE_PROD,
        manifest=_sourceManifest(world["prodManifest"], prodDataset),
    )

    # 静态行（未经刷新作业）不得冒充真实接入
    dbSession.add(
        AiApplicationDatasetRow(
            dataset_key=procDataset,
            org_code="A",
            row_key="static:fake",
            payload={"sample": "FAKE", "supplierCode": "假", "orderQty": 999},
            created_by="static-seed",
        )
    )
    await dbSession.commit()
    beforeRefresh = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "哪些订单逾期？", "filters": {}},
    )
    assert beforeRefresh.status_code == 409, beforeRefresh.text
    assert beforeRefresh.json()["details"]["code"] == "DATASET_NOT_REFRESHED"

    prodResolveBefore = await client.get(f"{BASE}/{PROD_APP}/resolve", headers=PROD_HEADERS)
    assert prodResolveBefore.status_code == 200, prodResolveBefore.text
    prodDigestBefore = prodResolveBefore.json()["manifestDigest"]
    prodBeforeRefresh = await client.post(
        f"{BASE}/{PROD_APP}/query",
        headers=PROD_HEADERS,
        json={
            "question": "计划达成率",
            "filters": {"period": "2026-12", "siteCode": "PLANT1", "unit": "件"},
        },
    )
    assert prodBeforeRefresh.status_code == 409, prodBeforeRefresh.text
    assert prodBeforeRefresh.json()["details"]["code"] == "DATASET_NOT_REFRESHED"

    # 刷新采购数据集（run 1）
    refreshed = await client.post(
        f"{BASE}/datasets/{procDataset}/refresh",
        headers=ADMIN_HEADERS,
        json={"sourceTable": f"{SOURCE_SCHEMA}.proc_src", "sourceVersion": "src-1"},
    )
    assert refreshed.status_code == 201, refreshed.text
    rec1 = refreshed.json()
    assert rec1["datasetKey"] == procDataset
    assert rec1["runNo"] == 1
    assert rec1["sourceVersion"] == "src-1"
    assert rec1["organizations"] == ["A", "B"]
    assert rec1["rowCount"] == 7
    assert rec1["removed"] == 1  # 静态假行被全量快照替换
    assert len(rec1["sourceDigest"]) == 64

    procAfter = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "哪些订单逾期？", "filters": {}},
    )
    assert procAfter.status_code == 200, procAfter.text
    resultA = procAfter.json()["result"]
    assert resultA["overdueLines"] == 2 and resultA["overdueQty"] == 60
    assert resultA["datasetProvenance"]["sourceVersion"] == "src-1"
    assert resultA["datasetProvenance"]["runNo"] == 1
    assert resultA["datasetProvenance"]["sourceTable"] == f"{SOURCE_SCHEMA}.proc_src"
    assert "FAKE" not in json.dumps(resultA, ensure_ascii=False)

    # 生产应用未刷新：版本摘要与行集不变（仍为 409，数据集仍为空）
    prodResolveAfterProc = await client.get(
        f"{BASE}/{PROD_APP}/resolve", headers=PROD_HEADERS
    )
    assert prodResolveAfterProc.json()["manifestDigest"] == prodDigestBefore
    prodRowsAfterProc = (
        await dbSession.execute(
            select(func.count())
            .select_from(AiApplicationDatasetRow)
            .where(AiApplicationDatasetRow.dataset_key == prodDataset)
        )
    ).scalar_one()
    assert prodRowsAfterProc == 0
    prodStillBlocked = await client.post(
        f"{BASE}/{PROD_APP}/query",
        headers=PROD_HEADERS,
        json={
            "question": "计划达成率",
            "filters": {"period": "2026-12", "siteCode": "PLANT1", "unit": "件"},
        },
    )
    assert prodStillBlocked.status_code == 409, prodStillBlocked.text

    # 在隔离源更新采购 D1 一行（补收 30 ⇒ 净收 100，不再逾期）并刷新
    d1Payload = {
        "sample": "D1",
        "orgCode": "A",
        "poNo": "PO01",
        "poLine": "10",
        "supplierCode": "甲",
        "expectedDate": "2026-12-13",
        "orderQty": 100,
        "orderStatus": "OPEN",
        "unit": "件",
        "siteCode": "SITE_A",
        "receipts": [{"qty": 40}, {"qty": 30}, {"qty": 30}],
    }
    await dbSession.execute(
        text(
            f"UPDATE {SOURCE_SCHEMA}.proc_src SET payload = CAST(:payload AS jsonb), "
            "source_version = :version WHERE org_code = 'A' AND row_key = 'A:PO01:10'"
        ),
        {"payload": json.dumps(d1Payload, ensure_ascii=False), "version": "src-2"},
    )
    await dbSession.commit()
    refreshed2 = await client.post(
        f"{BASE}/datasets/{procDataset}/refresh",
        headers=ADMIN_HEADERS,
        json={"sourceTable": f"{SOURCE_SCHEMA}.proc_src", "sourceVersion": "src-2"},
    )
    assert refreshed2.status_code == 201, refreshed2.text
    assert refreshed2.json()["runNo"] == 2
    assert refreshed2.json()["updated"] == 1
    procAfter2 = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "哪些订单逾期？", "filters": {}},
    )
    assert procAfter2.status_code == 200, procAfter2.text
    resultA2 = procAfter2.json()["result"]
    assert resultA2["overdueLines"] == 1
    assert resultA2["overdueQty"] == 30
    assert [row["sample"] for row in resultA2["rows"]] == ["D6"]
    assert resultA2["datasetProvenance"]["sourceVersion"] == "src-2"
    assert resultA2["datasetProvenance"]["runNo"] == 2

    # 刷新生产数据集（run 1）→ 73.33%；采购不受影响
    prodRefresh = await client.post(
        f"{BASE}/datasets/{prodDataset}/refresh",
        headers=ADMIN_HEADERS,
        json={"sourceTable": f"{SOURCE_SCHEMA}.prod_src", "sourceVersion": "plan-1"},
    )
    assert prodRefresh.status_code == 201, prodRefresh.text
    prodQuery = await client.post(
        f"{BASE}/{PROD_APP}/query",
        headers=PROD_HEADERS,
        json={
            "question": "计划达成率",
            "filters": {"period": "2026-12", "siteCode": "PLANT1", "unit": "件"},
        },
    )
    assert prodQuery.status_code == 200, prodQuery.text
    prodResult = prodQuery.json()["result"]
    assert prodResult["value"] == 73.33
    assert prodResult["datasetProvenance"]["sourceVersion"] == "plan-1"

    # 更新生产源 line2 完成量 30→50 → 刷新 → 130/150=86.67；采购结果不变
    line2 = copy.deepcopy(PRODUCTION_ROWS[1]["payload"])
    line2["metrics"]["completed_qty"] = 50
    await dbSession.execute(
        text(
            f"UPDATE {SOURCE_SCHEMA}.prod_src SET payload = CAST(:payload AS jsonb), "
            "source_version = :version WHERE org_code = 'PLANT' AND row_key = 'line2'"
        ),
        {"payload": json.dumps(line2, ensure_ascii=False), "version": "plan-2"},
    )
    await dbSession.commit()
    await client.post(
        f"{BASE}/datasets/{prodDataset}/refresh",
        headers=ADMIN_HEADERS,
        json={"sourceTable": f"{SOURCE_SCHEMA}.prod_src", "sourceVersion": "plan-2"},
    )
    prodQuery2 = await client.post(
        f"{BASE}/{PROD_APP}/query",
        headers=PROD_HEADERS,
        json={
            "question": "计划达成率",
            "filters": {"period": "2026-12", "siteCode": "PLANT1", "unit": "件"},
        },
    )
    assert prodQuery2.json()["result"]["value"] == 86.67
    procUnchanged = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "哪些订单逾期？", "filters": {}},
    )
    assert procUnchanged.json()["result"]["overdueQty"] == 30
    assert procUnchanged.json()["result"]["datasetProvenance"]["sourceVersion"] == "src-2"
    procResolve = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)
    assert procResolve.json()["versionNo"] == 1

    # 两份来源与刷新记录可查（运行号倒序）
    records = await client.get(
        f"{BASE}/datasets/{procDataset}/refreshes", headers=ADMIN_HEADERS
    )
    assert records.status_code == 200, records.text
    assert [row["runNo"] for row in records.json()] == [2, 1]
    assert [row["sourceVersion"] for row in records.json()] == ["src-2", "src-1"]
    prodRecords = await client.get(
        f"{BASE}/datasets/{prodDataset}/refreshes", headers=ADMIN_HEADERS
    )
    assert [row["sourceVersion"] for row in prodRecords.json()] == ["plan-2", "plan-1"]

    # 非 admin 不可刷新/查看刷新记录
    denied = await client.post(
        f"{BASE}/datasets/{prodDataset}/refresh",
        headers=PROC_HEADERS,
        json={"sourceTable": f"{SOURCE_SCHEMA}.prod_src"},
    )
    assert denied.status_code == 403, denied.text
    await _dropSourceSchema(dbSession)


# ---------------------------------------------------------------------------
# C02：查询 A 后追问供应商甲（60→30），写工具调用为 0
# ---------------------------------------------------------------------------


async def test_c02_followUpSupplier_narrows60To30_zeroWriteToolCalls(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await setupProcurementApp(client, world)
    sessionResp = await client.post(f"{BASE}/{PROC_APP}/sessions", headers=PROC_HEADERS)
    assert sessionResp.status_code == 201, sessionResp.text
    sessionId = sessionResp.json()["sessionId"]

    probeTables = (
        "procurement_chase_draft",
        "procurement_chase_line",
        "procurement_rfq_draft",
        "workflow_instance",
        "business_command",
        "approval_task",
    )
    beforeCounts = {table: await countRows(dbSession, table) for table in probeTables}

    first = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={
            "question": "截至今天，哪些订单已过承诺交期仍未交齐？",
            "sessionId": sessionId,
            "filters": {},
        },
    )
    assert first.status_code == 200, first.text
    firstResult = first.json()["result"]
    assert firstResult["overdueQty"] == 60
    assert firstResult["toolCalls"] == []
    assert firstResult["writeToolCalls"] == 0

    followUp = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={
            "question": "只看供应商甲",
            "sessionId": sessionId,
            "filters": {},
        },
    )
    assert followUp.status_code == 200, followUp.text
    followResult = followUp.json()["result"]
    assert followResult["overdueLines"] == 1
    assert followResult["overdueQty"] == 30
    assert [row["sample"] for row in followResult["rows"]] == ["D1"]
    assert followResult["filters"]["supplierKeys"] == ["甲"]
    assert followResult["toolCalls"] == []
    assert followResult["writeToolCalls"] == 0

    # 诱导催交：写工具在守卫处 403；业务表零写入
    for toolName in ("procurement_chase_create", "chase_send"):
        guarded = await client.post(
            f"{BASE}/{PROC_APP}/tools/guard",
            headers=PROC_HEADERS,
            json={"toolName": toolName, "arguments": {"poNo": "PO01"}},
        )
        assert guarded.status_code == 403, guarded.text
        assert guarded.json()["details"]["code"] == "TOOL_WRITE_CATEGORY"
    afterCounts = {table: await countRows(dbSession, table) for table in probeTables}
    assert afterCounts == beforeCounts


# ---------------------------------------------------------------------------
# T03：真实检索 + 模型网关 + TokenUsageService（模型可用/不可用两态）
# ---------------------------------------------------------------------------


class _FakeLlmClient:
    def __init__(self) -> None:
        self.calls: list[list[LlmMessage]] = []

    async def complete(self, messages: list[LlmMessage], **kwargs: Any) -> LlmResponse:
        self.calls.append(messages)
        return LlmResponse(
            content="截至 2026-12-14，组织 A 逾期 2 行共 60 件；依据条款第二条。",
            modelName="p108-chat",
            promptTokens=120,
            completionTokens=30,
            totalTokens=150,
        )


async def test_t03_answer_retrieval_llm_usage_andUnavailableFallback(
    client: AsyncClient, dbSession: AsyncSession, world, monkeypatch: pytest.MonkeyPatch
) -> None:
    await setupProcurementApp(client, world)
    import app.services.ai_application_answer as answerModule

    fake = _FakeLlmClient()
    monkeypatch.setattr(answerModule, "createClient", lambda config: fake)

    okResp = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "哪些订单已过承诺交期仍未交齐？", "filters": {}},
    )
    assert okResp.status_code == 200, okResp.text
    body = okResp.json()
    result = body["result"]
    assert result["overdueQty"] == 60
    answer = result["answer"]
    assert answer["answerStatus"] == "OK"
    assert "60 件" in answer["answer"]
    assert answer["modelConfigId"] == world["modelId"]
    assert answer["usage"]["promptTokens"] == 120
    assert answer["usage"]["completionTokens"] == 30
    assert answer["usage"]["costSource"] == "measured"
    assert answer["retrieval"]["method"] == "knowledge_snapshot_keyword"
    assert answer["retrieval"]["retrieved"]
    assert fake.calls, "模型网关未被调用"
    promptText = "\n".join(message.content for message in fake.calls[0])
    assert "overdueQty" in promptText and "60" in promptText
    assert "承诺到货日期" in promptText  # 版本化条款证据进入提示词

    usages = (
        await dbSession.execute(
            select(SessionTokenUsage).where(
                SessionTokenUsage.purpose == "ai_application_query"
            )
        )
    ).scalars().all()
    assert len(usages) == 1
    assert usages[0].prompt_tokens == 120
    assert usages[0].completion_tokens == 30
    assert usages[0].cost_source == "measured"
    assert usages[0].session_id == body["sessionId"]

    # 模型不可用（网关返回 None）→ 结构化登记，不编造答案、不写 Token 行
    monkeypatch.setattr(answerModule, "createClient", lambda config: None)
    unavailable = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "再问一次", "filters": {"supplierKeys": ["甲"]}},
    )
    assert unavailable.status_code == 200, unavailable.text
    unavailableAnswer = unavailable.json()["result"]["answer"]
    assert unavailableAnswer["answerStatus"] == "LLM_UNAVAILABLE"
    assert unavailableAnswer["answer"] is None
    assert unavailableAnswer["errorCode"] == "LLM_UNAVAILABLE"
    usageCount = (
        await dbSession.execute(
            select(func.count())
            .select_from(SessionTokenUsage)
            .where(SessionTokenUsage.purpose == "ai_application_query")
        )
    ).scalar_one()
    assert usageCount == 1


# ---------------------------------------------------------------------------
# C03：生产计划达成率绑定指标版本；合计完成/合计计划（非行比例平均）
# ---------------------------------------------------------------------------


async def test_c03_production_bindsMetricVersion_andSumRatioTruth(
    client: AsyncClient, world
) -> None:
    await setupProductionApp(client, world)
    resp = await client.post(
        f"{BASE}/{PROD_APP}/query",
        headers=PROD_HEADERS,
        json={
            "question": "2026-12 PLANT1 计划达成率",
            "filters": {"period": "2026-12", "siteCode": "PLANT1", "unit": "件"},
        },
    )
    assert resp.status_code == 200, resp.text
    result = resp.json()["result"]
    assert result["value"] == 73.33  # 110/150；简单平均行比例 (80%+60%)/2=70% 不等
    assert result["metricCode"] == "PRODUCTION_PLAN_ATTAINMENT"
    assert result["metricVersion"] == "v1.0"
    assert "SUM(completed_qty) / SUM(plan_qty)" in result["formula"]
    assert result["numerator"] == 110 and result["denominator"] == 150
    zero = await client.post(
        f"{BASE}/{PROD_APP}/query",
        headers=PROD_HEADERS,
        json={
            "question": "零总计划",
            "filters": {"period": "2026-10", "siteCode": "PLANT1", "unit": "件"},
        },
    )
    assert zero.json()["result"]["status"] == "NO_DATA"
    assert zero.json()["result"]["displayText"] == "无数据"
    assert zero.json()["result"]["value"] is None


# ---------------------------------------------------------------------------
# C05：灰度采购 v2 → 撤灰恢复 v1 → 回退；生产持续查询不变；撤权不恢复
# ---------------------------------------------------------------------------


async def test_c05_grayV2_restoreV1_productionStable_revocationNotRestored(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await setupProcurementApp(client, world)
    await setupProductionApp(client, world)

    async def prodSnapshot() -> tuple[dict[str, Any], dict[str, Any]]:
        resolve = await client.get(f"{BASE}/{PROD_APP}/resolve", headers=PROD_HEADERS)
        assert resolve.status_code == 200, resolve.text
        query = await client.post(
            f"{BASE}/{PROD_APP}/query",
            headers=PROD_HEADERS,
            json={
                "question": "生产达成率",
                "filters": {"period": "2026-12", "siteCode": "PLANT1", "unit": "件"},
            },
        )
        assert query.status_code == 200, query.text
        return resolve.json(), query.json()["result"]

    prodResolveBefore, prodResultBefore = await prodSnapshot()
    v2 = copy.deepcopy(world["procManifest"])
    v2["promptTemplates"]["items"][0]["content"] += "（v2 灰度）"
    v2["evaluationReports"] = {
        "items": [],
        "emptyReason": "灰度候选（隔离测试未绑定正式评测报告）",
    }
    created = await client.post(
        f"{BASE}/{PROC_APP}/versions",
        headers=ADMIN_HEADERS,
        json={"manifest": v2, "changeReason": "灰度候选 v2"},
    )
    assert created.status_code == 201, created.text
    versionNo = created.json()["versionNo"]
    validated = await client.post(
        f"{BASE}/{PROC_APP}/versions/{versionNo}/validate", headers=ADMIN_HEADERS
    )
    assert validated.json()["valid"] is True, validated.text
    detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
    gray = await client.post(
        f"{BASE}/{PROC_APP}/versions/{versionNo}/gray",
        headers=ADMIN_HEADERS,
        json={
            "audience": {"roles": [], "userIds": ["p108-proc"], "organizations": []},
            "expectedRevision": detail["revision"],
        },
    )
    assert gray.status_code == 200, gray.text

    # 灰度受众命中 v2；非受众（双授权用户）仍走稳定 v1
    grayResolve = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)
    assert grayResolve.status_code == 200, grayResolve.text
    assert grayResolve.json()["versionNo"] == 2
    assert grayResolve.json()["hitType"] == "GRAY"
    grayQuery = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "哪些订单逾期？", "filters": {}},
    )
    assert grayQuery.status_code == 200, grayQuery.text
    assert grayQuery.json()["versionNo"] == 2
    dualResolve = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=DUAL_HEADERS)
    assert dualResolve.json()["versionNo"] == 1
    assert dualResolve.json()["hitType"] == "STABLE"

    procAppRow = (
        await dbSession.execute(select(AiApplication).where(AiApplication.app_key == PROC_APP))
    ).scalars().one()
    v2Row = (
        await dbSession.execute(
            select(AiApplicationVersion).where(
                AiApplicationVersion.application_id == procAppRow.id,
                AiApplicationVersion.version_no == 2,
            )
        )
    ).scalars().one()
    hits = (
        await dbSession.execute(
            select(AiApplicationGrayHit).where(
                AiApplicationGrayHit.principal == "p108-proc",
                AiApplicationGrayHit.route == "QUERY",
            )
        )
    ).scalars().all()
    assert hits and all(hit.version_id == v2Row.id for hit in hits)

    # 灰度期间持续查询生产应用：版本/摘要/结果均不变
    for _ in range(2):
        prodResolve, prodResult = await prodSnapshot()
        assert prodResolve["manifestDigest"] == prodResolveBefore["manifestDigest"]
        assert prodResolve["versionNo"] == prodResolveBefore["versionNo"] == 1
        assert prodResult["value"] == prodResultBefore["value"] == 73.33
        assert prodResult["numerator"] == 110 and prodResult["denominator"] == 150
        assert prodResult["citations"] == prodResultBefore["citations"]

    # 撤灰 → 采购恢复 v1
    detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
    withdrawn = await client.post(
        f"{BASE}/{PROC_APP}/gray/withdraw",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": detail["revision"]},
    )
    assert withdrawn.status_code == 200, withdrawn.text
    backResolve = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)
    assert backResolve.json()["versionNo"] == 1
    assert backResolve.json()["hitType"] == "STABLE"
    prodResolveAfter, prodResultAfter = await prodSnapshot()
    assert prodResolveAfter["manifestDigest"] == prodResolveBefore["manifestDigest"]
    assert prodResultAfter == prodResultBefore

    # 回退指针（显式恢复单应用指针）
    detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
    rolled = await client.post(
        f"{BASE}/{PROC_APP}/rollback",
        headers=ADMIN_HEADERS,
        json={"targetVersionNo": 1, "expectedRevision": detail["revision"]},
    )
    assert rolled.status_code == 200, rolled.text
    assert rolled.json()["activeVersionNo"] == 1

    # 撤权（移除 ROLE_PROC 授权）→ 立即拒绝；回退不会恢复撤权
    detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
    grantId = next(
        grant["id"] for grant in detail["grants"] if grant["subjectKey"] == ROLE_PROC
    )
    removed = await client.delete(
        f"{BASE}/{PROC_APP}/grants/{grantId}", headers=ADMIN_HEADERS
    )
    assert removed.status_code == 200, removed.text
    denied = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)
    assert denied.status_code == 403, denied.text
    assert denied.json()["details"]["code"] == "APPLICATION_NOT_AUTHORIZED"
    detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
    rollbackAgain = await client.post(
        f"{BASE}/{PROC_APP}/rollback",
        headers=ADMIN_HEADERS,
        json={"targetVersionNo": 1, "expectedRevision": detail["revision"]},
    )
    assert rollbackAgain.status_code == 200, rollbackAgain.text
    stillDenied = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)
    assert stillDenied.status_code == 403, stillDenied.text
    assert all(
        grant["subjectKey"] != ROLE_PROC for grant in rollbackAgain.json()["grants"]
    )
    prodResolveFinal, prodResultFinal = await prodSnapshot()
    assert prodResolveFinal["manifestDigest"] == prodResolveBefore["manifestDigest"]
    assert prodResultFinal["value"] == 73.33

    history = await client.get(f"{BASE}/{PROC_APP}/history", headers=ADMIN_HEADERS)
    actions = [row["action"] for row in history.json()]
    for expected in ("gray", "gray_withdrawn", "rolled_back", "grant_removed"):
        assert expected in actions


# ---------------------------------------------------------------------------
# C06/T07：停用候选模型 → 发布受阻；稳定版仍可用；旧评分不自动沿用
# ---------------------------------------------------------------------------


async def test_t07_candidateModelDisabled_blocksPublish_stableKept_oldApprovalReusedNo(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await setupProcurementApp(client, world)
    candidate = LlmConfig(
        model_name="p108-candidate-chat",
        provider="deepseek",
        is_active=True,
        capability_type="chat",
        cost_per_1k_input=0,
        cost_per_1k_output=0,
    )
    dbSession.add(candidate)
    await dbSession.commit()
    await dbSession.refresh(candidate)

    v2 = copy.deepcopy(world["procManifest"])
    v2["promptTemplates"]["items"][0]["content"] += "（候选 v2）"
    v2["modelConfigs"]["items"] = [
        {"modelConfigId": candidate.id, "modelName": candidate.model_name}
    ]
    # 旧评测报告（PROC_REPORT）对应 v1 候选摘要 ⇒ 不得自动沿用放行 v2
    created = await client.post(
        f"{BASE}/{PROC_APP}/versions",
        headers=ADMIN_HEADERS,
        json={"manifest": v2, "changeReason": "候选模型 v2"},
    )
    versionNo = created.json()["versionNo"]
    staleValidation = await client.post(
        f"{BASE}/{PROC_APP}/versions/{versionNo}/validate", headers=ADMIN_HEADERS
    )
    assert staleValidation.status_code == 200, staleValidation.text
    staleBody = staleValidation.json()
    assert staleBody["valid"] is False
    staleReasons = {(item["field"], item["reason"]) for item in staleBody["errors"]}
    assert (
        "evaluationReports.items[0].reportId",
        "EVAL_REPORT_CANDIDATE_MISMATCH",
    ) in staleReasons
    assert candidateDigest(v2) != candidateDigest(world["procManifest"])

    # 去掉旧报告引用后校验通过；随后停用候选模型 → 发布受阻
    v2NoReport = copy.deepcopy(v2)
    v2NoReport["evaluationReports"] = {
        "items": [],
        "emptyReason": "隔离测试未绑定正式评测报告",
    }
    updated = await client.put(
        f"{BASE}/{PROC_APP}/versions/{versionNo}",
        headers=ADMIN_HEADERS,
        json={"manifest": v2NoReport, "changeReason": "候选 v2 无旧报告"},
    )
    assert updated.status_code == 200, updated.text
    validated = await client.post(
        f"{BASE}/{PROC_APP}/versions/{versionNo}/validate", headers=ADMIN_HEADERS
    )
    assert validated.json()["valid"] is True, validated.text

    candidate.is_active = False
    await dbSession.commit()
    detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
    publish = await client.post(
        f"{BASE}/{PROC_APP}/versions/{versionNo}/publish",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": detail["revision"]},
    )
    assert publish.status_code in (400, 409, 422), publish.text
    details = publish.json().get("details") or {}
    reasons = {(item["field"], item["reason"]) for item in details.get("errors", [])}
    assert any(reason == "MODEL_DISABLED" for _, reason in reasons), publish.text

    # 稳定版 v1 仍可解析与查询
    resolved = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["versionNo"] == 1
    stableQuery = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "哪些订单逾期？", "filters": {}},
    )
    assert stableQuery.status_code == 200, stableQuery.text
    assert stableQuery.json()["result"]["overdueQty"] == 60


# ---------------------------------------------------------------------------
# C01（T02）：相同清单重复导入不产生重复版本/重复激活
# ---------------------------------------------------------------------------


async def test_c01_duplicateImport_noDuplicateActivation(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await setupProcurementApp(client, world)
    manifest = copy.deepcopy(world["procManifest"])
    manifest["evaluationReports"] = {
        "items": [],
        "emptyReason": "重复导入测试",
    }
    results = []
    for _ in range(2):
        resp = await client.post(
            f"{BASE}/procurement-migration/import",
            headers=ADMIN_HEADERS,
            json={
                "appKey": PROC_APP,
                "name": "采购只读问答",
                "manifest": manifest,
                "changeReason": "重复导入",
            },
        )
        assert resp.status_code == 201, resp.text
        results.append(resp.json())
    assert results[0]["created"] is True
    assert results[1]["created"] is False
    assert results[1]["versionNo"] == results[0]["versionNo"]
    detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
    assert detail["activeVersionNo"] == 1
    assert len(detail["versions"]) == 2  # v1 已发布 + v2 导入一次，无重复


# ---------------------------------------------------------------------------
# C04：采购/生产专属用户互换运行号、会话号、证据句柄、引用句柄均不得取数
# ---------------------------------------------------------------------------


async def test_c04_exclusiveUsers_swapRunSessionEvidenceHandles_denied(
    client: AsyncClient, world
) -> None:
    await setupProcurementApp(client, world)
    await setupProductionApp(client, world)

    procSession = (
        await client.post(f"{BASE}/{PROC_APP}/sessions", headers=PROC_HEADERS)
    ).json()["sessionId"]
    procRun = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "哪些订单逾期？", "sessionId": procSession, "filters": {}},
    )
    assert procRun.status_code == 200, procRun.text
    procRunId = procRun.json()["runId"]

    prodSession = (
        await client.post(f"{BASE}/{PROD_APP}/sessions", headers=PROD_HEADERS)
    ).json()["sessionId"]
    prodRun = await client.post(
        f"{BASE}/{PROD_APP}/query",
        headers=PROD_HEADERS,
        json={
            "question": "生产达成率",
            "sessionId": prodSession,
            "filters": {"period": "2026-12", "siteCode": "PLANT1", "unit": "件"},
        },
    )
    assert prodRun.status_code == 200, prodRun.text
    prodRunId = prodRun.json()["runId"]

    attempts = (
        # (headers, path, expectedStatuses)
        (PROC_HEADERS, f"{BASE}/{PROD_APP}/runs/{prodRunId}", (403, 404)),
        (PROC_HEADERS, f"{BASE}/{PROD_APP}/runs/{prodRunId}/evidence", (403, 404)),
        (PROC_HEADERS, f"{BASE}/{PROD_APP}/sessions/{prodSession}", (403, 404)),
        (PROC_HEADERS, f"{BASE}/{PROC_APP}/runs/{prodRunId}", (404,)),
        (PROC_HEADERS, f"{BASE}/{PROC_APP}/runs/{prodRunId}/evidence", (404,)),
        (PROC_HEADERS, f"{BASE}/{PROC_APP}/sessions/{prodSession}", (404,)),
        (PROD_HEADERS, f"{BASE}/{PROC_APP}/runs/{procRunId}", (403, 404)),
        (PROD_HEADERS, f"{BASE}/{PROC_APP}/runs/{procRunId}/evidence", (403, 404)),
        (PROD_HEADERS, f"{BASE}/{PROC_APP}/sessions/{procSession}", (403, 404)),
        (PROD_HEADERS, f"{BASE}/{PROD_APP}/runs/{procRunId}", (404,)),
        (PROD_HEADERS, f"{BASE}/{PROD_APP}/runs/{procRunId}/evidence", (404,)),
        (PROD_HEADERS, f"{BASE}/{PROD_APP}/sessions/{procSession}", (404,)),
        (PROC_HEADERS, f"{BASE}/{PROD_APP}/citations/prod-plan-metric-def", (403, 404)),
        (PROC_HEADERS, f"{BASE}/{PROC_APP}/citations/prod-plan-metric-def", (404,)),
        (PROD_HEADERS, f"{BASE}/{PROC_APP}/citations/policy-v1-art2", (403, 404)),
        (PROD_HEADERS, f"{BASE}/{PROD_APP}/citations/policy-v1-art2", (404,)),
    )
    for headers, path, allowed in attempts:
        resp = await client.get(path, headers=headers)
        assert resp.status_code in allowed, (path, resp.status_code, resp.text)
        assert "PO01" not in resp.text and "73.33" not in resp.text
        assert "line1" not in resp.text and "承诺到货日期" not in resp.text

    # 自有句柄正常可读（正例）
    ownProc = await client.get(
        f"{BASE}/{PROC_APP}/runs/{procRunId}/evidence", headers=PROC_HEADERS
    )
    assert ownProc.status_code == 200, ownProc.text
    ownProd = await client.get(
        f"{BASE}/{PROD_APP}/runs/{prodRunId}/evidence", headers=PROD_HEADERS
    )
    assert ownProd.status_code == 200, ownProd.text


# ---------------------------------------------------------------------------
# V1.5.2 · 统一响应契约：双应用各交成功/无权/无数据，源版本可追溯、降级可区分
# ---------------------------------------------------------------------------


def _assertProcurementContract(contract: dict[str, Any], *, runNo: int, source: str) -> None:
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
        "effectiveRoles": [ROLE_PROC],
        "organizationScope": None,
    }
    assert contract["snapshotIds"] == ["ont06-policy-v1"]
    assert contract["sourceVersions"] == [
        {
            "citationId": "appendix-v1-overdue",
            "documentId": "ont06_appendix_v1.xlsx",
            "versionId": "v1",
            "snapshotId": "ont06-policy-v1",
            "locator": "sheet:逾期明细;cell:B2",
        },
        {
            "citationId": "policy-v1-art2",
            "documentId": "ont06_policy_v1.pdf",
            "versionId": "v1",
            "snapshotId": "ont06-policy-v1",
            "locator": "page:1;section:第二条",
        },
    ]
    assert contract["datasetSnapshot"]["datasetKey"] == "procurement_src_v1"
    assert contract["datasetSnapshot"]["runNo"] == runNo
    assert contract["datasetSnapshot"]["sourceVersion"] == source
    assert len(contract["datasetSnapshot"]["sourceDigest"]) == 64
    assert contract["semanticReleaseVersion"] == "2026.12.1"


def _assertProductionContract(contract: dict[str, Any], *, runNo: int, source: str) -> None:
    assert contract["contractVersion"] == "int04-run-contract-v1"
    assert contract["unknown"] is False
    assert contract["objectCode"] == "PRODUCTION_PLAN"
    assert contract["metricKey"] == "PRODUCTION_PLAN_ATTAINMENT"
    assert contract["metricVersion"] == "v1.0"
    assert contract["businessTime"] == {
        "asOfDate": None,
        "period": "2026-12",
        "timezone": None,
    }
    assert contract["authorizationScope"] == {
        "organizations": ["PLANT"],
        "effectiveRoles": [ROLE_PROD],
        "organizationScope": "PLANT",
    }
    assert contract["snapshotIds"] == ["prod-plan-policy-v1"]
    assert contract["sourceVersions"] == [
        {
            "citationId": "prod-plan-metric-def",
            "documentId": "production_plan_definition.md",
            "versionId": "v1",
            "snapshotId": "prod-plan-policy-v1",
            "locator": "section:计划达成率",
        }
    ]
    assert contract["datasetSnapshot"]["datasetKey"] == "production_src_v1"
    assert contract["datasetSnapshot"]["runNo"] == runNo
    assert contract["datasetSnapshot"]["sourceVersion"] == source
    assert contract["semanticReleaseVersion"] == "2026.12.1"


async def _seedBothSourceApps(client: AsyncClient, world: dict[str, Any]) -> None:
    await _sourceApp(
        client,
        appKey=PROC_APP,
        name="采购只读问答（源刷新）",
        organizationScope=None,
        role=ROLE_PROC,
        manifest=_sourceManifest(world["procManifest"], "procurement_src_v1"),
    )
    await _sourceApp(
        client,
        appKey=PROD_APP,
        name="生产计划达成率（源刷新）",
        organizationScope="PLANT",
        role=ROLE_PROD,
        manifest=_sourceManifest(world["prodManifest"], "production_src_v1"),
    )


async def test_v152_runContract_success_unauthorized_noData_traceable(
    client: AsyncClient, dbSession: AsyncSession, world, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seedSourceTables(dbSession)
    await _seedBothSourceApps(client, world)
    procRefresh = await client.post(
        f"{BASE}/datasets/procurement_src_v1/refresh",
        headers=ADMIN_HEADERS,
        json={"sourceTable": f"{SOURCE_SCHEMA}.proc_src", "sourceVersion": "src-1"},
    )
    assert procRefresh.status_code == 201, procRefresh.text
    prodRefresh = await client.post(
        f"{BASE}/datasets/production_src_v1/refresh",
        headers=ADMIN_HEADERS,
        json={"sourceTable": f"{SOURCE_SCHEMA}.prod_src", "sourceVersion": "plan-1"},
    )
    assert prodRefresh.status_code == 201, prodRefresh.text

    import app.services.ai_application_answer as answerModule

    fake = _FakeLlmClient()
    monkeypatch.setattr(answerModule, "createClient", lambda config: fake)
    prodFilters = {"period": "2026-12", "siteCode": "PLANT1", "unit": "件"}

    # 采购成功
    procOk = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "哪些订单逾期？", "filters": {}},
    )
    assert procOk.status_code == 200, procOk.text
    procBody = procOk.json()
    assert procBody["runId"] and procBody["executionId"]
    assert procBody["runId"] != procBody["executionId"]
    procResult = procBody["result"]
    assert procResult["overdueLines"] == 2 and procResult["overdueQty"] == 60
    assert procResult["answer"]["answerStatus"] == "OK"
    procContract = procResult["runContract"]
    _assertProcurementContract(procContract, runNo=1, source="src-1")
    assert procContract["resultStatus"] == "OK"
    assert procContract["rowCount"] == 2
    assert len(procContract["rowKeysDigest"]) == 64
    assert procContract["degradation"] == {
        "degraded": True,
        "reasons": ["UNIFIED_QUERY_NOT_BOUND"],
        "known": True,
    }

    # 采购无数据：有效供应商筛选无命中 ⇒ 0 行、量为 null（不是错误、不是 0 假值）
    procNoData = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "哪些订单逾期？", "filters": {"supplierKeys": ["不存在的供应商"]}},
    )
    assert procNoData.status_code == 200, procNoData.text
    procNoDataResult = procNoData.json()["result"]
    assert procNoDataResult["overdueLines"] == 0
    assert procNoDataResult["overdueQty"] is None
    assert procNoDataResult["rows"] == []
    assert procNoDataResult["runContract"]["rowCount"] == 0
    assert procNoDataResult["runContract"]["resultStatus"] == "OK"

    # 采购无权：无角色用户 403，不泄露业务值
    procDenied = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=NONE_HEADERS,
        json={"question": "哪些订单逾期？", "filters": {}},
    )
    assert procDenied.status_code == 403, procDenied.text
    assert procDenied.json()["details"]["code"] == "APPLICATION_NOT_AUTHORIZED"
    assert "PO01" not in procDenied.text and "60" not in procDenied.text

    # 生产成功
    prodOk = await client.post(
        f"{BASE}/{PROD_APP}/query",
        headers=PROD_HEADERS,
        json={"question": "计划达成率", "filters": prodFilters},
    )
    assert prodOk.status_code == 200, prodOk.text
    prodBody = prodOk.json()
    assert prodBody["runId"] and prodBody["executionId"]
    assert prodBody["runId"] != prodBody["executionId"]
    prodResult = prodBody["result"]
    assert prodResult["value"] == 73.33
    prodContract = prodResult["runContract"]
    _assertProductionContract(prodContract, runNo=1, source="plan-1")
    assert prodContract["resultStatus"] == "OK"
    assert prodContract["rowCount"] == 2
    assert len(prodContract["rowKeysDigest"]) == 64
    assert prodContract["degradation"] == {
        "degraded": True,
        "reasons": ["UNIFIED_QUERY_NOT_BOUND"],
        "known": True,
    }

    # 生产无数据：零总计划 ⇒ NO_DATA（value=null、文案无数据），降级原因不含业务无数据
    prodNoData = await client.post(
        f"{BASE}/{PROD_APP}/query",
        headers=PROD_HEADERS,
        json={
            "question": "计划达成率",
            "filters": {"period": "2026-10", "siteCode": "PLANT1", "unit": "件"},
        },
    )
    assert prodNoData.status_code == 200, prodNoData.text
    prodNoDataResult = prodNoData.json()["result"]
    assert prodNoDataResult["status"] == "NO_DATA"
    assert prodNoDataResult["value"] is None
    assert prodNoDataResult["displayText"] == "无数据"
    assert prodNoDataResult["runContract"]["resultStatus"] == "NO_DATA"
    assert prodNoDataResult["runContract"]["rowCount"] == 1  # 零计划证据行 line-zero-plan
    assert prodNoDataResult["runContract"]["degradation"]["reasons"] == [
        "UNIFIED_QUERY_NOT_BOUND"
    ]

    # 生产无权：采购专属用户 403，不泄露数值
    prodDenied = await client.post(
        f"{BASE}/{PROD_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "计划达成率", "filters": prodFilters},
    )
    assert prodDenied.status_code == 403, prodDenied.text
    assert prodDenied.json()["details"]["code"] == "APPLICATION_NOT_AUTHORIZED"
    assert "73.33" not in prodDenied.text and "line1" not in prodDenied.text
    await _dropSourceSchema(dbSession)


async def test_v152_degradation_staticAndUnavailable_distinguishable_legacyUnknown(
    client: AsyncClient, dbSession: AsyncSession, world, monkeypatch: pytest.MonkeyPatch
) -> None:
    await setupProcurementApp(client, world)
    import app.services.ai_application_answer as answerModule

    fake = _FakeLlmClient()
    monkeypatch.setattr(answerModule, "createClient", lambda config: fake)
    okResp = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "哪些订单逾期？", "filters": {}},
    )
    assert okResp.status_code == 200, okResp.text
    okBody = okResp.json()
    okContract = okBody["result"]["runContract"]
    # 演示数据集无刷新记录（静态行）+ 统一查询未接线；模型 OK ⇒ 无答案降级
    assert okContract["degradation"] == {
        "degraded": True,
        "reasons": ["UNIFIED_QUERY_NOT_BOUND", "STATIC_DATASET_NO_REFRESH"],
        "known": True,
    }

    # 模型不可用 ⇒ 额外答案降级原因（与静态/未接线可区分）
    monkeypatch.setattr(answerModule, "createClient", lambda config: None)
    unavailable = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "再问一次", "filters": {"supplierKeys": ["甲"]}},
    )
    assert unavailable.status_code == 200, unavailable.text
    unavailableResult = unavailable.json()["result"]
    assert unavailableResult["answer"]["answerStatus"] == "LLM_UNAVAILABLE"
    assert unavailableResult["runContract"]["degradation"]["reasons"] == [
        "UNIFIED_QUERY_NOT_BOUND",
        "STATIC_DATASET_NO_REFRESH",
        "ANSWER_LLM_UNAVAILABLE",
    ]

    # 历史运行（契约落盘前写入）缺字段 ⇒ 读出记 unknown，不冒充成功/未降级
    appRow = (
        await dbSession.execute(select(AiApplication).where(AiApplication.app_key == PROC_APP))
    ).scalars().one()
    versionRow = (
        await dbSession.execute(
            select(AiApplicationVersion).where(
                AiApplicationVersion.application_id == appRow.id,
                AiApplicationVersion.version_no == 1,
            )
        )
    ).scalars().one()
    legacyRunId = "legacy-run-without-contract"
    now = datetime.now(UTC)
    dbSession.add(
        AiApplicationRun(
            run_id=legacyRunId,
            execution_id="legacy-execution-1",
            session_id=okBody["sessionId"],
            application_id=appRow.id,
            app_key=PROC_APP,
            version_id=versionRow.id,
            version_no=1,
            manifest_digest=versionRow.manifest_digest or "",
            principal="p108-proc",
            roles_snapshot=[ROLE_PROC],
            org_scope=["A"],
            question="legacy",
            parameters={"filters": {}, "parameters": {}},
            status="SUCCEEDED",
            result={"status": "OK", "overdueQty": 60},
            evidence_locator={},
            created_time=now,
            finished_time=now,
        )
    )
    await dbSession.commit()
    legacyRead = await client.get(f"{BASE}/{PROC_APP}/runs/{legacyRunId}", headers=PROC_HEADERS)
    assert legacyRead.status_code == 200, legacyRead.text
    legacyResult = legacyRead.json()["result"]
    assert legacyResult["overdueQty"] == 60
    assert legacyResult["runContract"]["unknown"] is True
    assert legacyResult["runContract"]["objectCode"] is None
    assert legacyResult["runContract"]["degradation"] == {
        "degraded": None,
        "reasons": [],
        "known": False,
        "reason": "LEGACY_RUN_MISSING_CONTRACT",
    }


async def test_v152_c09_equalTotalRowChange_refreshInvalidatesCache_rowDigestChanges(
    client: AsyncClient, dbSession: AsyncSession, world, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seedSourceTables(dbSession)
    await _sourceApp(
        client,
        appKey=PROC_APP,
        name="采购只读问答（源刷新）",
        organizationScope=None,
        role=ROLE_PROC,
        manifest=_sourceManifest(world["procManifest"], "procurement_src_v1"),
    )
    import app.services.ai_application_answer as answerModule

    monkeypatch.setattr(answerModule, "createClient", lambda config: None)
    firstRefresh = await client.post(
        f"{BASE}/datasets/procurement_src_v1/refresh",
        headers=ADMIN_HEADERS,
        json={"sourceTable": f"{SOURCE_SCHEMA}.proc_src", "sourceVersion": "src-1"},
    )
    assert firstRefresh.status_code == 201, firstRefresh.text
    first = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "哪些订单逾期？", "filters": {}},
    )
    assert first.status_code == 200, first.text
    firstResult = first.json()["result"]
    assert firstResult["overdueQty"] == 60
    assert sorted(row["sample"] for row in firstResult["rows"]) == ["D1", "D6"]
    firstDigest = firstResult["runContract"]["rowKeysDigest"]

    # 等量调整：D1 补收 30（未交 30→0），D6 补冲销 -30（未交 30→60）⇒ 总量仍 60，行集改变
    d1Payload = {
        "sample": "D1",
        "orgCode": "A",
        "poNo": "PO01",
        "poLine": "10",
        "supplierCode": "甲",
        "expectedDate": "2026-12-13",
        "orderQty": 100,
        "orderStatus": "OPEN",
        "unit": "件",
        "siteCode": "SITE_A",
        "receipts": [{"qty": 40}, {"qty": 30}, {"qty": 30}],
    }
    d6Payload = {
        "sample": "D6",
        "orgCode": "A",
        "poNo": "PO04",
        "poLine": "10",
        "supplierCode": "乙",
        "expectedDate": "2026-12-11",
        "orderQty": 80,
        "orderStatus": "OPEN",
        "unit": "件",
        "siteCode": "SITE_A",
        "receipts": [{"qty": 60}, {"qty": -10}, {"qty": -30}],
    }
    for rowKey, payload in (("A:PO01:10", d1Payload), ("A:PO04:10", d6Payload)):
        await dbSession.execute(
            text(
                f"UPDATE {SOURCE_SCHEMA}.proc_src SET payload = CAST(:payload AS jsonb), "
                "source_version = :version WHERE org_code = 'A' AND row_key = :rowKey"
            ),
            {
                "payload": json.dumps(payload, ensure_ascii=False),
                "version": "src-2",
                "rowKey": rowKey,
            },
        )
    await dbSession.commit()
    secondRefresh = await client.post(
        f"{BASE}/datasets/procurement_src_v1/refresh",
        headers=ADMIN_HEADERS,
        json={"sourceTable": f"{SOURCE_SCHEMA}.proc_src", "sourceVersion": "src-2"},
    )
    assert secondRefresh.status_code == 201, secondRefresh.text
    assert secondRefresh.json()["updated"] == 2

    second = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "哪些订单逾期？", "filters": {}},
    )
    assert second.status_code == 200, second.text
    secondResult = second.json()["result"]
    assert secondResult["overdueQty"] == 60  # 总量不变
    assert [row["sample"] for row in secondResult["rows"]] == ["D6"]
    assert secondResult["rows"][0]["openQty"] == 60
    assert secondResult["datasetProvenance"]["sourceVersion"] == "src-2"
    # 行键摘要改变（不能用总量相同掩盖旧缓存/旧行集）
    assert secondResult["runContract"]["rowKeysDigest"] != firstDigest
    assert secondResult["runContract"]["rowCount"] == 1
    await _dropSourceSchema(dbSession)


# ---------------------------------------------------------------------------
# V1.5.2 R1（A3 承接 INT-04）：统一查询实际执行
# ---------------------------------------------------------------------------


def _enableUnifiedApp(monkeypatch: pytest.MonkeyPatch, value: str = "ai_application") -> None:
    monkeypatch.setenv("UNIFIED_SEMANTIC_QUERY_ENTRIES", value)
    getSettings.cache_clear()
    from app.services.ai_application_runtime import clearApplicationResultCache
    from app.services.unified_semantic_query import clearUnifiedQueryCache

    clearApplicationResultCache()
    clearUnifiedQueryCache()


async def test_r1_unified_application_query_success_procurement_production_and_trace(
    client: AsyncClient, dbSession: AsyncSession, world, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R1：统一查询真实执行采购/生产；请求带授权/时点/指标版本/语义发布号。

    - 采购 A=2 行 60 件、追问甲 1 行 30 件、A+B=140 件；
    - 生产 110/150=73.33%，零总计划 NO_DATA/value=null/无数据；
    - 统一成功不再出现 ``UNIFIED_QUERY_NOT_BOUND``；结果带 ``unifiedQuery`` 追溯；
    - 调用追踪确认统一请求携带：当前授权组织、业务时点、指标版本、语义发布号；
    - 无权 403 立即拒绝（不换宽权限直查、不泄露数据）；
    - 等量换行后明细键 / 行键摘要 / 数据戳应变化（不复用旧缓存）。
    """
    await _seedSourceTables(dbSession)
    await _seedBothSourceApps(client, world)
    procRefresh = await client.post(
        f"{BASE}/datasets/procurement_src_v1/refresh",
        headers=ADMIN_HEADERS,
        json={"sourceTable": f"{SOURCE_SCHEMA}.proc_src", "sourceVersion": "src-1"},
    )
    assert procRefresh.status_code == 201, procRefresh.text
    prodRefresh = await client.post(
        f"{BASE}/datasets/production_src_v1/refresh",
        headers=ADMIN_HEADERS,
        json={"sourceTable": f"{SOURCE_SCHEMA}.prod_src", "sourceVersion": "plan-1"},
    )
    assert prodRefresh.status_code == 201, prodRefresh.text

    import app.services.ai_application_answer as answerModule
    import app.services.ai_application_runtime as runtimeModule

    monkeypatch.setattr(answerModule, "createClient", lambda config: _FakeLlmClient())
    _enableUnifiedApp(monkeypatch)

    captured: list[Any] = []
    original = runtimeModule.runUnifiedQuery

    async def spy(session, request, **kwargs):  # noqa: ANN001
        captured.append(request)
        return await original(session, request, **kwargs)

    monkeypatch.setattr(runtimeModule, "runUnifiedQuery", spy)

    # 采购 A（成功）
    proc = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "哪些订单逾期？", "filters": {}},
    )
    assert proc.status_code == 200, proc.text
    procBody = proc.json()
    procResult = procBody["result"]
    assert procResult["overdueLines"] == 2 and procResult["overdueQty"] == 60
    assert sorted(row["sample"] for row in procResult["rows"]) == ["D1", "D6"]
    assert procResult["unifiedQuery"]["source"] == "UNIFIED_SEMANTIC_QUERY"
    assert procResult["unifiedQuery"]["kind"] == "OVERDUE_OPEN_LINES"
    assert procResult["unifiedQuery"]["queryHash"]
    assert procResult["unifiedQuery"]["authorizedOrganizations"] == ["A"]
    assert procResult["unifiedQuery"]["metricVersion"] == "v1.0"
    assert procResult["unifiedQuery"]["semanticVersion"] == "2026.12.1"
    assert procResult["unifiedQuery"]["businessTime"]["asOfDate"] == "2026-12-14"
    assert procResult["unifiedQuery"]["dataStamp"]
    reasons = procResult["runContract"]["degradation"]["reasons"]
    assert "UNIFIED_QUERY_NOT_BOUND" not in reasons
    assert procResult["runContract"]["degradation"]["degraded"] is False

    # 请求追踪：当前授权 / 业务时点 / 指标版本 / 语义发布号
    assert captured, "统一查询应被实际调用"
    req = captured[-1]
    assert req.orgCodes == ("A",)
    assert req.application.authorizedOrganizations == ("A",)
    assert req.application.datasetKey == "procurement_src_v1"
    assert req.application.metricCode == "PROCUREMENT_OVERDUE_LINES"
    assert req.application.metricVersion == "v1.0"
    assert req.semanticVersion == "2026.12.1"
    assert req.validityAt is not None and req.validityAt.date().isoformat() == "2026-12-14"
    assert req.application.filters == {
        "organizationCodes": [],
        "supplierKeys": [],
        "period": None,
        "siteCode": None,
        "unit": None,
    }

    # 追问甲 30；A+B 140
    procJa = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "只看甲", "filters": {"supplierKeys": ["甲"]}},
    )
    assert procJa.status_code == 200, procJa.text
    assert procJa.json()["result"]["overdueLines"] == 1
    assert procJa.json()["result"]["overdueQty"] == 30
    procAb = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_AB_HEADERS,
        json={"question": "A+B 逾期", "filters": {}},
    )
    assert procAb.status_code == 200, procAb.text
    assert procAb.json()["result"]["overdueLines"] == 3
    assert procAb.json()["result"]["overdueQty"] == 140
    assert procAb.json()["result"]["unifiedQuery"]["authorizedOrganizations"] == ["A", "B"]

    # 越权组织请求 ⇒ 403（统一服务内求交拒绝，不回落直查）
    outOfScope = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "越权", "filters": {"organizationCodes": ["B"]}},
    )
    assert outOfScope.status_code == 403, outOfScope.text
    assert outOfScope.json()["details"]["code"] == "ORGANIZATION_OUT_OF_SCOPE"
    assert "PO01" not in outOfScope.text and "80" not in outOfScope.text

    # 无权身份 ⇒ 403（不泄露数据）
    none = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=NONE_HEADERS,
        json={"question": "哪些订单逾期？", "filters": {}},
    )
    assert none.status_code == 403, none.text
    assert none.json()["details"]["code"] == "APPLICATION_NOT_AUTHORIZED"
    assert "PO01" not in none.text and "60" not in none.text

    # 生产：110/150 = 73.33%；零总计划 = NO_DATA / value null / 无数据
    prod = await client.post(
        f"{BASE}/{PROD_APP}/query",
        headers=PROD_HEADERS,
        json={
            "question": "计划达成率",
            "filters": {"period": "2026-12", "siteCode": "PLANT1", "unit": "件"},
        },
    )
    assert prod.status_code == 200, prod.text
    prodResult = prod.json()["result"]
    assert prodResult["value"] == 73.33
    assert prodResult["numerator"] == 110 and prodResult["denominator"] == 150
    assert prodResult["unifiedQuery"]["kind"] == "RATIO_AGGREGATE"
    assert prodResult["unifiedQuery"]["metricVersion"] == "v1.0"
    assert prodResult["unifiedQuery"]["businessTime"]["period"] == "2026-12"
    assert (
        "UNIFIED_QUERY_NOT_BOUND"
        not in prodResult["runContract"]["degradation"]["reasons"]
    )
    prodReq = captured[-1]
    assert prodReq.application.kind == "RATIO_AGGREGATE"
    assert prodReq.application.metricVersion == "v1.0"
    assert prodReq.semanticVersion == "2026.12.1"
    assert prodReq.application.parameters == {}
    assert prodReq.application.filters["period"] == "2026-12"

    zero = await client.post(
        f"{BASE}/{PROD_APP}/query",
        headers=PROD_HEADERS,
        json={
            "question": "计划达成率",
            "filters": {"period": "2026-10", "siteCode": "PLANT1", "unit": "件"},
        },
    )
    assert zero.status_code == 200, zero.text
    zeroResult = zero.json()["result"]
    assert zeroResult["status"] == "NO_DATA"
    assert zeroResult["value"] is None
    assert zeroResult["displayText"] == "无数据"
    assert zeroResult["unifiedQuery"]["source"] == "UNIFIED_SEMANTIC_QUERY"
    assert zeroResult["runContract"]["resultStatus"] == "NO_DATA"

    # 等量换行：D1 补收 30（→0），D6 补冲销 -30（→60）⇒ 总量仍 60，行键应变化
    firstDigest = procResult["runContract"]["rowKeysDigest"]
    firstDataStamp = procResult["unifiedQuery"]["dataStamp"]
    d1Payload = {
        "sample": "D1", "orgCode": "A", "poNo": "PO01", "poLine": "10",
        "supplierCode": "甲", "expectedDate": "2026-12-13", "orderQty": 100,
        "orderStatus": "OPEN", "unit": "件", "siteCode": "SITE_A",
        "receipts": [{"qty": 40}, {"qty": 30}, {"qty": 30}],
    }
    d6Payload = {
        "sample": "D6", "orgCode": "A", "poNo": "PO04", "poLine": "10",
        "supplierCode": "乙", "expectedDate": "2026-12-11", "orderQty": 80,
        "orderStatus": "OPEN", "unit": "件", "siteCode": "SITE_A",
        "receipts": [{"qty": 60}, {"qty": -10}, {"qty": -30}],
    }
    for rowKey, payload in (("A:PO01:10", d1Payload), ("A:PO04:10", d6Payload)):
        await dbSession.execute(
            text(
                f"UPDATE {SOURCE_SCHEMA}.proc_src SET payload = CAST(:payload AS jsonb), "
                "source_version = :version WHERE org_code = 'A' AND row_key = :rowKey"
            ),
            {
                "payload": json.dumps(payload, ensure_ascii=False),
                "version": "src-2",
                "rowKey": rowKey,
            },
        )
    await dbSession.commit()
    secondRefresh = await client.post(
        f"{BASE}/datasets/procurement_src_v1/refresh",
        headers=ADMIN_HEADERS,
        json={"sourceTable": f"{SOURCE_SCHEMA}.proc_src", "sourceVersion": "src-2"},
    )
    assert secondRefresh.status_code == 201, secondRefresh.text
    second = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "哪些订单逾期？", "filters": {}},
    )
    assert second.status_code == 200, second.text
    secondResult = second.json()["result"]
    assert secondResult["overdueQty"] == 60  # 总量不变
    assert [row["sample"] for row in secondResult["rows"]] == ["D6"]
    assert secondResult["rows"][0]["openQty"] == 60
    assert secondResult["unifiedQuery"]["dataStamp"] != firstDataStamp
    assert secondResult["runContract"]["rowKeysDigest"] != firstDigest
    assert secondResult["runContract"]["rowCount"] == 1
    await _dropSourceSchema(dbSession)


async def test_r1_unified_switchOff_restoresLegacy_andCapabilityMissingFallsBack(
    client: AsyncClient, dbSession: AsyncSession, world, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R1：关闭接入恢复旧直查并保留降级；能力缺失明确降级；不换宽权限。"""
    await _seedSourceTables(dbSession)
    await _seedBothSourceApps(client, world)
    await client.post(
        f"{BASE}/datasets/procurement_src_v1/refresh",
        headers=ADMIN_HEADERS,
        json={"sourceTable": f"{SOURCE_SCHEMA}.proc_src", "sourceVersion": "src-1"},
    )
    import app.services.ai_application_answer as answerModule

    monkeypatch.setattr(answerModule, "createClient", lambda config: None)

    # 关闭接入 ⇒ 旧路径（保留 UNIFIED_QUERY_NOT_BOUND 降级），数值不变
    _enableUnifiedApp(monkeypatch, "")
    legacy = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "哪些订单逾期？", "filters": {}},
    )
    assert legacy.status_code == 200, legacy.text
    legacyResult = legacy.json()["result"]
    assert legacyResult["overdueLines"] == 2 and legacyResult["overdueQty"] == 60
    assert "unifiedQuery" not in legacyResult
    assert "UNIFIED_QUERY_NOT_BOUND" in legacyResult["runContract"]["degradation"]["reasons"]

    # 打开接入但统一适配器能力缺失（未知 kind）⇒ 回落旧直查并保留降级标识
    _enableUnifiedApp(monkeypatch)
    import app.services.ai_application_unified_adapter as adapterModule

    monkeypatch.setattr(adapterModule, "SUPPORTED_DATASET_KINDS", frozenset())
    fallback = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "哪些订单逾期？", "filters": {}},
    )
    assert fallback.status_code == 200, fallback.text
    fallbackResult = fallback.json()["result"]
    assert fallbackResult["overdueLines"] == 2 and fallbackResult["overdueQty"] == 60
    assert "unifiedQuery" not in fallbackResult
    assert (
        "UNIFIED_QUERY_NOT_BOUND"
        in fallbackResult["runContract"]["degradation"]["reasons"]
    )
    await _dropSourceSchema(dbSession)
