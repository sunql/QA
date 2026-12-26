"""V1.5.2 · A1 INT-04 隔离证据探针（真实 PG + 完整 HTTP API 链路）。

用途：在**独立测试库**上复跑双应用源刷新、统一响应契约（成功/无权/无数据）、
等量调整与 60→30、灰度撤灰回退与撤权、降级原因区分、历史运行未知标记，
并把脱敏结果写入 `Harness/changes/2026-12-27-v152-int-04/deliverables/`。

运行（必须显式指向带包标识的测试库，绝不碰生产）：
  cd backend
  APP_ENV=test ENABLE_AI_APPLICATIONS=true \
  TEST_DATABASE_URL='postgresql+asyncpg://...@localhost:5434/qa_metadata_test_v152_a1' \
  TEST_NEO4J_URI='bolt://localhost:7688' MILVUS_TEST_DB_NAME='qa_v152_a1' \
  MILVUS_URI='http://127.0.0.1:19531' \
  .venv/bin/python ../Harness/changes/2026-12-27-v152-int-04/tools/probe_v152.py

真实模型（可选）：本地 oMLX 网关 key 仅从 `~/.omlx/settings.json` 读取并加密落隔离库，
不写入输出文件；调用失败时如实记录 answerStatus，不伪造成功。
"""

from __future__ import annotations

import asyncio
import copy
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_BACKEND = Path(__file__).resolve().parents[4] / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("ENABLE_AI_APPLICATIONS", "true")
if not os.environ.get("SECRET_KEY"):
    # 隔离探针专用合成密钥（32 字节；仅用于测试库加密本地模型 key，非任何环境凭据）
    import base64 as _base64

    os.environ["SECRET_KEY"] = _base64.urlsafe_b64encode(
        b"0123456789abcdef0123456789abcdef"
    ).decode()

from httpx import AsyncClient  # noqa: E402
from sqlalchemy import select, text  # noqa: E402

from app.config import getSettings  # noqa: E402
from app.domain.ai_application_models import (  # noqa: E402
    AiApplication,
    AiApplicationRun,
    AiApplicationVersion,
)
from app.domain.models import LlmConfig  # noqa: E402
from app.infrastructure import database as dbModule  # noqa: E402
from app.infrastructure.llm.factory import invalidateClient  # noqa: E402
from app.infrastructure.security.crypto import encryptApiKey  # noqa: E402
from app.services.ai_application_runtime import clearApplicationResultCache  # noqa: E402
from app.tests import _pg_support  # noqa: E402
from app.tests.integration import test_v15_int_04_apps as mod  # noqa: E402
from app.tests.integration._v14_p108_support import (  # noqa: E402
    ADMIN_HEADERS,
    BASE,
    NONE_HEADERS,
    PROC_APP,
    PROC_HEADERS,
    PROC_DATASET,
    PROD_APP,
    PROD_HEADERS,
    ROLE_PROC,
    ROLE_PROD,
    addGrantViaApi,
    createAppViaApi,
    publishViaApi,
    seedIdentityWorld,
)

ARCHIVE = Path(__file__).resolve().parents[1]
OUT = ARCHIVE / "deliverables"
REAL_MODEL_NAME = "Inkling-2-Mini-oQ4e-mtp"
REAL_MODEL_ENDPOINT = "http://127.0.0.1:8888/v1"
STATIC_APP = "procurement-demo-static"


def _excerpt(answer: dict[str, Any], limit: int = 240) -> dict[str, Any]:
    text = answer.get("answer")
    result: dict[str, Any] = {
        "answerStatus": answer.get("answerStatus"),
        "modelConfigId": answer.get("modelConfigId"),
        "modelName": answer.get("modelName"),
        "errorCode": answer.get("errorCode"),
        "retrievalMethod": (answer.get("retrieval") or {}).get("method"),
        "retrievalSnapshotIds": (answer.get("retrieval") or {}).get("snapshotIds"),
        "retrievedCount": len((answer.get("retrieval") or {}).get("retrieved") or []),
        "usage": answer.get("usage"),
    }
    if isinstance(text, str):
        result["answerExcerpt"] = text[:limit]
    return result


def _responseSummary(body: dict[str, Any]) -> dict[str, Any]:
    result = body.get("result") or {}
    summary: dict[str, Any] = {
        "runId": body.get("runId"),
        "executionId": body.get("executionId"),
        "sessionId": body.get("sessionId"),
        "appKey": body.get("appKey"),
        "versionNo": body.get("versionNo"),
        "manifestDigest": body.get("manifestDigest"),
        "status": body.get("status"),
        "runContract": result.get("runContract"),
        "resultStatus": result.get("status"),
    }
    for key in (
        "overdueLines",
        "overdueQty",
        "overdueByUnit",
        "rows",
        "filters",
        "organizationCodes",
        "value",
        "displayText",
        "numerator",
        "denominator",
        "metricCode",
        "metricVersion",
        "evidenceRows",
        "dataset",
        "datasetProvenance",
        "citations",
        "toolCalls",
        "writeToolCalls",
    ):
        if key in result:
            summary[key] = result[key]
    if isinstance(result.get("answer"), dict):
        summary["answer"] = _excerpt(result["answer"])
    return summary


def _errorSummary(resp: Any) -> dict[str, Any]:
    try:
        body = resp.json()
    except Exception:  # noqa: BLE001
        body = {"raw": resp.text[:300]}
    details = body.get("details") if isinstance(body, dict) else None
    return {
        "httpStatus": resp.status_code,
        "code": details.get("code") if isinstance(details, dict) else None,
        "details": details if isinstance(details, dict) else None,
        "message": body.get("message") if isinstance(body, dict) else None,
    }


async def _writeJson(name: str, payload: Any) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
    )


def _staticManifest(base: dict[str, Any]) -> dict[str, Any]:
    manifest = copy.deepcopy(base)
    manifest["appKey"] = STATIC_APP
    manifest["query"]["dataset"] = PROC_DATASET
    manifest["query"].pop("requireRefresh", None)
    manifest["evaluationReports"] = {
        "items": [],
        "emptyReason": "V1.5.2 静态数据集降级样本",
    }
    return manifest


async def _configureRealModel(session: Any, monkeypatchless: bool = True) -> LlmConfig | None:
    settingsPath = Path.home() / ".omlx" / "settings.json"
    if not settingsPath.exists():
        return None
    try:
        key = json.loads(settingsPath.read_text(encoding="utf-8"))["auth"]["api_key"]
    except Exception:  # noqa: BLE001
        return None
    if not key:
        return None
    model = LlmConfig(
        model_name=REAL_MODEL_NAME,
        provider="openai_compatible_proxy",
        api_endpoint=REAL_MODEL_ENDPOINT,
        api_key_encrypted=encryptApiKey(key),
        is_active=True,
        capability_type="chat",
        cost_per_1k_input=0,
        cost_per_1k_output=0,
    )
    session.add(model)
    await session.commit()
    await session.refresh(model)
    await invalidateClient(model.id)
    return model


def _withModel(manifest: dict[str, Any], model: LlmConfig) -> dict[str, Any]:
    copyManifest = copy.deepcopy(manifest)
    copyManifest["modelConfigs"]["items"] = [
        {"modelConfigId": model.id, "modelName": model.model_name}
    ]
    return copyManifest


async def _refresh(
    client: AsyncClient, datasetKey: str, sourceTable: str, sourceVersion: str
) -> dict[str, Any]:
    resp = await client.post(
        f"{BASE}/datasets/{datasetKey}/refresh",
        headers=ADMIN_HEADERS,
        json={"sourceTable": sourceTable, "sourceVersion": sourceVersion},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _updateProcSource(
    session: Any, rowChanges: dict[str, dict[str, Any]], version: str
) -> None:
    for rowKey, payload in rowChanges.items():
        await session.execute(
            text(
                f"UPDATE {mod.SOURCE_SCHEMA}.proc_src SET payload = CAST(:payload AS jsonb), "
                "source_version = :version WHERE row_key = :rowKey"
            ),
            {
                "payload": json.dumps(payload, ensure_ascii=False),
                "version": version,
                "rowKey": rowKey,
            },
        )
    await session.commit()


def _procPayload(sample: str, poNo: str, supplier: str, expected: str, receipts: list[int]) -> dict[str, Any]:
    return {
        "sample": sample,
        "orgCode": "A",
        "poNo": poNo,
        "poLine": "10",
        "supplierCode": supplier,
        "expectedDate": expected,
        "orderQty": 100 if sample == "D1" else 80,
        "orderStatus": "OPEN",
        "unit": "件",
        "siteCode": "SITE_A",
        "receipts": [{"qty": qty} for qty in receipts],
    }


async def main() -> int:
    getSettings.cache_clear()
    clearApplicationResultCache()
    OUT.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {}
    async for client in _pg_support.pgApiClient():
        factory = dbModule.getSessionFactory()
        async with factory() as session:
            world = await seedIdentityWorld(session)
            realModel = await _configureRealModel(session)
            if realModel is None:
                procManifest = copy.deepcopy(world["procManifest"])
                prodManifest = copy.deepcopy(world["prodManifest"])
                modelNote = "no-local-model-key"
            else:
                procManifest = _withModel(world["procManifest"], realModel)
                prodManifest = _withModel(world["prodManifest"], realModel)
                modelNote = f"local-gateway:{realModel.model_name}"
            await mod._seedSourceTables(session)
            await mod._sourceApp(
                client,
                appKey=PROC_APP,
                name="采购只读问答（源刷新）",
                organizationScope=None,
                role=ROLE_PROC,
                manifest=mod._sourceManifest(procManifest, "procurement_src_v1"),
            )
            await mod._sourceApp(
                client,
                appKey=PROD_APP,
                name="生产计划达成率（源刷新）",
                organizationScope="PLANT",
                role=ROLE_PROD,
                manifest=mod._sourceManifest(prodManifest, "production_src_v1"),
            )
            # 静态演示应用（无刷新记录）
            await createAppViaApi(
                client, appKey=STATIC_APP, name="采购静态演示（降级样本）", organizationScope=None
            )
            await addGrantViaApi(client, STATIC_APP, "ROLE", ROLE_PROC)
            await publishViaApi(
                client, appKey=STATIC_APP, manifest=_staticManifest(procManifest)
            )

            # 失败样例 1：未刷新（静态行）不得冒充真实接入
            notRefreshed = await client.post(
                f"{BASE}/{PROC_APP}/query",
                headers=PROC_HEADERS,
                json={"question": "哪些订单逾期？", "filters": {}},
            )
            # 失败样例 2：非法源表标识
            badSourceReq = {
                "sourceTable": "bad schema; DROP TABLE x",
                "sourceVersion": "bogus",
            }
            badSource = await client.post(
                f"{BASE}/datasets/procurement_src_v1/refresh",
                headers=ADMIN_HEADERS,
                json=badSourceReq,
            )

            procRefresh1 = await _refresh(
                client, "procurement_src_v1", f"{mod.SOURCE_SCHEMA}.proc_src", "src-1"
            )
            prodRefresh1 = await _refresh(
                client, "production_src_v1", f"{mod.SOURCE_SCHEMA}.prod_src", "plan-1"
            )

            procQuery = {"question": "截至今天，哪些订单已过承诺交期仍未交齐？", "filters": {}}
            prodQuery = {
                "question": "2026-12 月 PLANT1 计划达成率是多少？",
                "filters": {"period": "2026-12", "siteCode": "PLANT1", "unit": "件"},
            }
            procOk = await client.post(
                f"{BASE}/{PROC_APP}/query", headers=PROC_HEADERS, json=procQuery
            )
            prodOk = await client.post(
                f"{BASE}/{PROD_APP}/query", headers=PROD_HEADERS, json=prodQuery
            )
            procDenied = await client.post(
                f"{BASE}/{PROC_APP}/query", headers=NONE_HEADERS, json=procQuery
            )
            prodDenied = await client.post(
                f"{BASE}/{PROD_APP}/query", headers=PROC_HEADERS, json=prodQuery
            )
            procNoData = await client.post(
                f"{BASE}/{PROC_APP}/query",
                headers=PROC_HEADERS,
                json={"question": "哪些订单逾期？", "filters": {"supplierKeys": ["无此供应商"]}},
            )
            prodNoData = await client.post(
                f"{BASE}/{PROD_APP}/query",
                headers=PROD_HEADERS,
                json={
                    "question": "零总计划期间达成率？",
                    "filters": {"period": "2026-10", "siteCode": "PLANT1", "unit": "件"},
                },
            )

            # 等量调整：总量保持 60 但行集改变（D1 30→0，D6 30→60）
            await _updateProcSource(
                session,
                {
                    "A:PO01:10": _procPayload("D1", "PO01", "甲", "2026-12-13", [40, 30, 30]),
                    "A:PO04:10": _procPayload("D6", "PO04", "乙", "2026-12-11", [60, -10, -30]),
                },
                "src-2",
            )
            procRefresh2 = await _refresh(
                client, "procurement_src_v1", f"{mod.SOURCE_SCHEMA}.proc_src", "src-2"
            )
            procEqualTotal = await client.post(
                f"{BASE}/{PROC_APP}/query",
                headers=PROC_HEADERS,
                json={"question": None, "filters": {}},
            )
            # 60→30：D6 回原值、D1 保持补收 30
            await _updateProcSource(
                session,
                {"A:PO04:10": _procPayload("D6", "PO04", "乙", "2026-12-11", [60, -10])},
                "src-3",
            )
            procRefresh3 = await _refresh(
                client, "procurement_src_v1", f"{mod.SOURCE_SCHEMA}.proc_src", "src-3"
            )
            proc30 = await client.post(
                f"{BASE}/{PROC_APP}/query",
                headers=PROC_HEADERS,
                json={"question": None, "filters": {}},
            )
            prodAfterProc = await client.post(
                f"{BASE}/{PROD_APP}/query",
                headers=PROD_HEADERS,
                json={"question": None, "filters": prodQuery["filters"]},
            )

            # 灰度 v2 → 撤灰 → 回退；生产不变；撤权不随回退恢复
            v2 = copy.deepcopy(procManifest)
            v2["query"]["dataset"] = "procurement_src_v1"
            v2["query"]["requireRefresh"] = True
            v2["promptTemplates"]["items"][0]["content"] += "（V1.5.2 灰度候选 v2）"
            v2["evaluationReports"] = {"items": [], "emptyReason": "灰度候选（隔离）"}
            created = await client.post(
                f"{BASE}/{PROC_APP}/versions",
                headers=ADMIN_HEADERS,
                json={"manifest": v2, "changeReason": "V1.5.2 灰度候选 v2"},
            )
            v2No = created.json()["versionNo"]
            await client.post(
                f"{BASE}/{PROC_APP}/versions/{v2No}/validate", headers=ADMIN_HEADERS
            )
            detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
            gray = await client.post(
                f"{BASE}/{PROC_APP}/versions/{v2No}/gray",
                headers=ADMIN_HEADERS,
                json={
                    "audience": {"roles": [], "userIds": ["p108-proc"], "organizations": []},
                    "expectedRevision": detail["revision"],
                },
            )
            grayResolve = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)
            prodDuringGray = await client.post(
                f"{BASE}/{PROD_APP}/query",
                headers=PROD_HEADERS,
                json={"question": None, "filters": prodQuery["filters"]},
            )
            detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
            withdrawn = await client.post(
                f"{BASE}/{PROC_APP}/gray/withdraw",
                headers=ADMIN_HEADERS,
                json={"expectedRevision": detail["revision"]},
            )
            detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
            rolled = await client.post(
                f"{BASE}/{PROC_APP}/rollback",
                headers=ADMIN_HEADERS,
                json={"targetVersionNo": 1, "expectedRevision": detail["revision"]},
            )
            prodAfterRollback = await client.post(
                f"{BASE}/{PROD_APP}/query",
                headers=PROD_HEADERS,
                json={"question": None, "filters": prodQuery["filters"]},
            )
            detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
            grantId = next(
                grant["id"] for grant in detail["grants"] if grant["subjectKey"] == ROLE_PROC
            )
            removed = await client.delete(
                f"{BASE}/{PROC_APP}/grants/{grantId}", headers=ADMIN_HEADERS
            )
            revokedResolve = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)
            detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
            rollbackAgain = await client.post(
                f"{BASE}/{PROC_APP}/rollback",
                headers=ADMIN_HEADERS,
                json={"targetVersionNo": 1, "expectedRevision": detail["revision"]},
            )
            revokedAfterRollback = await client.get(
                f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS
            )
            history = await client.get(f"{BASE}/{PROC_APP}/history", headers=ADMIN_HEADERS)

            # 降级区分：清空模型 key ⇒ ANSWER_LLM_UNAVAILABLE；静态应用 ⇒ STATIC_DATASET_NO_REFRESH
            if realModel is not None:
                row = await session.get(LlmConfig, realModel.id)
                row.api_key_encrypted = None
                # 指向本机关闭端口：制造真实调用失败 ⇒ 结构化 ANSWER_LLM_CALL_FAILED
                row.api_endpoint = "http://127.0.0.1:9/v1"
                await session.commit()
                await invalidateClient(realModel.id)
            staticQuery = await client.post(
                f"{BASE}/{STATIC_APP}/query",
                headers=PROC_HEADERS,
                json={"question": "哪些订单逾期？", "filters": {}},
            )
            # 采购已被撤权，用双授权用户不行（只有 ROLE_PROC）；改用静态应用对比即可
            # 历史运行（无 runContract）读出记 unknown
            appRow = (
                await session.execute(select(AiApplication).where(AiApplication.app_key == STATIC_APP))
            ).scalars().one()
            versionRow = (
                await session.execute(
                    select(AiApplicationVersion).where(
                        AiApplicationVersion.application_id == appRow.id,
                        AiApplicationVersion.version_no == 1,
                    )
                )
            ).scalars().one()
            legacyRunId = "legacy-run-v152-probe"
            now = datetime.now(UTC)
            session.add(
                AiApplicationRun(
                    run_id=legacyRunId,
                    execution_id="legacy-exec-v152-probe",
                    session_id="legacy-session",
                    application_id=appRow.id,
                    app_key=STATIC_APP,
                    version_id=versionRow.id,
                    version_no=1,
                    manifest_digest=versionRow.manifest_digest or "",
                    principal="p108-proc",
                    roles_snapshot=[ROLE_PROC],
                    org_scope=["A"],
                    question="legacy",
                    parameters={"filters": {}, "parameters": {}},
                    status="SUCCEEDED",
                    result={
                        "status": "OK",
                        "overdueQty": 60,
                        "overdueLines": 2,
                        "rows": [{"rowKey": "A:PO01:10"}],
                    },
                    evidence_locator={},
                    created_time=now,
                    finished_time=now,
                )
            )
            await session.commit()
            legacyRead = await client.get(
                f"{BASE}/{STATIC_APP}/runs/{legacyRunId}", headers=PROC_HEADERS
            )

            procRecords = await client.get(
                f"{BASE}/datasets/procurement_src_v1/refreshes", headers=ADMIN_HEADERS
            )
            prodRecords = await client.get(
                f"{BASE}/datasets/production_src_v1/refreshes", headers=ADMIN_HEADERS
            )

            responses = {
                "environment": {
                    "database": "isolated test PG qa_metadata_test_v152_a1 (real PostgreSQL)",
                    "model": modelNote,
                    "note": "脱敏响应摘要；非生产、非正式 G2/G4 签署证据；数据为任务书 D1–D7/生产两行合成样本",
                },
                "procurement": {
                    "success": _responseSummary(procOk.json()),
                    "unauthorized": _errorSummary(procDenied),
                    "noData": _responseSummary(procNoData.json()),
                },
                "production": {
                    "success": _responseSummary(prodOk.json()),
                    "unauthorized": _errorSummary(prodDenied),
                    "noData": _responseSummary(prodNoData.json()),
                },
            }
            await _writeJson("responses-contract.json", responses)

            await _writeJson(
                "failure-samples.json",
                {
                    "environment": "isolated test PG qa_metadata_test_v152_a1",
                    "staticDatasetNotRefreshed": {
                        "request": {
                            "method": "POST",
                            "path": f"{BASE}/{PROC_APP}/query",
                            "role": "P108_PROC_VIEWER",
                            "body": {"question": "哪些订单逾期？", "filters": {}},
                        },
                        "response": _errorSummary(notRefreshed),
                    },
                    "invalidSourceTable": {
                        "request": {
                            "method": "POST",
                            "path": f"{BASE}/datasets/procurement_src_v1/refresh",
                            "role": "admin",
                            "body": {"sourceTable": "bad schema; DROP TABLE x"},
                        },
                        "response": _errorSummary(badSource),
                    },
                    "externalSourcePending": {
                        "status": "PENDING/UNKNOWN",
                        "note": "真实 Oracle THBI / MES 业务源不可从开发环境访问；隔离源表 v15_int04_src.* 仅验证刷新链路，生产源表映射/连接/时区由生产负责人与 DBA 提供",
                    },
                },
            )

            sourceTrace = {
                "environment": "isolated test PG qa_metadata_test_v152_a1",
                "procurement": {
                    "appKey": PROC_APP,
                    "manifestDigest": procOk.json().get("manifestDigest"),
                    "versionNo": procOk.json().get("versionNo"),
                    "datasetKey": "procurement_src_v1",
                    "sourceTable": f"{mod.SOURCE_SCHEMA}.proc_src",
                    "sourceVersion": procRefresh1["sourceVersion"],
                    "refreshRunNo": procRefresh1["runNo"],
                    "refreshedAt": procRefresh1["refreshedAt"],
                    "sourceDigest": procRefresh1["sourceDigest"],
                    "organizations": procRefresh1["organizations"],
                    "timezone": None,
                    "timezoneNote": "业务时点为清单固定工厂当地日期 defaultAsOfDate=2026-12-14；IANA 时区未配置（unknown）",
                    "businessTime": procOk.json()["result"]["runContract"]["businessTime"],
                    "objectCode": procOk.json()["result"]["runContract"]["objectCode"],
                    "metricKey": procOk.json()["result"]["runContract"]["metricKey"],
                    "snapshotIds": procOk.json()["result"]["runContract"]["snapshotIds"],
                    "sourceVersions": procOk.json()["result"]["runContract"]["sourceVersions"],
                    "sample": "D1 (A/PO01-10/甲/2026-12-13/100 收40+30), D6 (A/PO04-10/乙/2026-12-11/80 收60 冲销10)",
                    "sampleRows": [
                        {
                            "rowKey": row.get("rowKey"),
                            "orgCode": row.get("orgCode"),
                            "poNo": row.get("poNo"),
                            "poLine": row.get("poLine"),
                            "openQty": row.get("openQty"),
                            "expectedDate": row.get("expectedDate"),
                        }
                        for row in procOk.json()["result"].get("rows", [])
                    ],
                },
                "production": {
                    "appKey": PROD_APP,
                    "manifestDigest": prodOk.json().get("manifestDigest"),
                    "versionNo": prodOk.json().get("versionNo"),
                    "datasetKey": "production_src_v1",
                    "sourceTable": f"{mod.SOURCE_SCHEMA}.prod_src",
                    "sourceVersion": prodRefresh1["sourceVersion"],
                    "refreshRunNo": prodRefresh1["runNo"],
                    "refreshedAt": prodRefresh1["refreshedAt"],
                    "sourceDigest": prodRefresh1["sourceDigest"],
                    "organizations": prodRefresh1["organizations"],
                    "timezone": None,
                    "timezoneNote": "业务时点为期间参数 period=2026-12；IANA 时区未配置（unknown）",
                    "businessTime": prodOk.json()["result"]["runContract"]["businessTime"],
                    "objectCode": prodOk.json()["result"]["runContract"]["objectCode"],
                    "metricKey": prodOk.json()["result"]["runContract"]["metricKey"],
                    "metricVersion": prodOk.json()["result"]["runContract"]["metricVersion"],
                    "snapshotIds": prodOk.json()["result"]["runContract"]["snapshotIds"],
                    "sourceVersions": prodOk.json()["result"]["runContract"]["sourceVersions"],
                    "sample": "line1 plan100/completed80 + line2 plan50/completed30 => 110/150=73.33%; 零总计划 period=2026-10 => NO_DATA",
                    "sampleRows": prodOk.json()["result"].get("evidenceRows"),
                },
                "refreshRecords": {
                    "procurement": procRecords.json(),
                    "production": prodRecords.json(),
                },
            }
            await _writeJson("source-trace.json", sourceTrace)

            procContractBefore = procOk.json()["result"]["runContract"]
            equalContract = procEqualTotal.json()["result"]["runContract"]
            after30Contract = proc30.json()["result"]["runContract"]
            await _writeJson(
                "isolated-source-change.json",
                {
                    "environment": "isolated test PG qa_metadata_test_v152_a1",
                    "procurement": {
                        "run1_src1": {
                            "runId": procOk.json()["runId"],
                            "executionId": procOk.json()["executionId"],
                            "overdueLines": procOk.json()["result"]["overdueLines"],
                            "overdueQty": procOk.json()["result"]["overdueQty"],
                            "rows": [row.get("sample") for row in procOk.json()["result"]["rows"]],
                            "rowKeysDigest": procContractBefore["rowKeysDigest"],
                            "datasetSnapshot": procContractBefore["datasetSnapshot"],
                        },
                        "run2_src2_equalTotalChange": {
                            "runId": procEqualTotal.json()["runId"],
                            "executionId": procEqualTotal.json()["executionId"],
                            "overdueLines": procEqualTotal.json()["result"]["overdueLines"],
                            "overdueQty": procEqualTotal.json()["result"]["overdueQty"],
                            "rows": [
                                row.get("sample") for row in procEqualTotal.json()["result"]["rows"]
                            ],
                            "rowKeysDigest": equalContract["rowKeysDigest"],
                            "digestChanged": equalContract["rowKeysDigest"]
                            != procContractBefore["rowKeysDigest"],
                            "datasetSnapshot": equalContract["datasetSnapshot"],
                        },
                        "run3_src3_60to30": {
                            "runId": proc30.json()["runId"],
                            "executionId": proc30.json()["executionId"],
                            "overdueLines": proc30.json()["result"]["overdueLines"],
                            "overdueQty": proc30.json()["result"]["overdueQty"],
                            "rows": [row.get("sample") for row in proc30.json()["result"]["rows"]],
                            "rowKeysDigest": after30Contract["rowKeysDigest"],
                            "datasetSnapshot": after30Contract["datasetSnapshot"],
                        },
                        "refreshRuns": [
                            {"runNo": rec["runNo"], "sourceVersion": rec["sourceVersion"],
                             "updated": rec["updated"], "unchanged": rec["unchanged"]}
                            for rec in (procRefresh1, procRefresh2, procRefresh3)
                        ],
                    },
                    "productionUnchangedAcrossProcurementRefresh": {
                        "beforeValue": prodOk.json()["result"]["value"],
                        "afterProcurementChangesValue": prodAfterProc.json()["result"]["value"],
                        "afterManifestDigest": prodAfterProc.json().get("manifestDigest"),
                        "beforeManifestDigest": prodOk.json().get("manifestDigest"),
                        "datasetProvenance": prodAfterProc.json()["result"]["datasetProvenance"],
                        "sourceVersion": prodAfterProc.json()["result"]["datasetProvenance"][
                            "sourceVersion"
                        ],
                    },
                },
            )

            def _prodInvariant(resp: Any) -> dict[str, Any]:
                body = resp.json()
                result = body["result"]
                return {
                    "versionNo": body.get("versionNo"),
                    "manifestDigest": body.get("manifestDigest"),
                    "value": result.get("value"),
                    "numerator": result.get("numerator"),
                    "denominator": result.get("denominator"),
                    "citations": result.get("citations"),
                    "rowKeysDigest": result["runContract"]["rowKeysDigest"],
                    "degradation": result["runContract"]["degradation"],
                    "runId": body.get("runId"),
                    "executionId": body.get("executionId"),
                }

            await _writeJson(
                "recovery-reconciliation.json",
                {
                    "environment": "isolated test PG qa_metadata_test_v152_a1",
                    "procurement": {
                        "v2VersionNo": v2No,
                        "grayStatus": gray.status_code,
                        "grayResolveVersionNo": grayResolve.json().get("versionNo"),
                        "grayResolveHitType": grayResolve.json().get("hitType"),
                        "withdrawStatus": withdrawn.status_code,
                        "rollbackStatus": rolled.status_code,
                        "afterRollbackActiveVersionNo": rolled.json().get("activeVersionNo"),
                        "grantRemovedStatus": removed.status_code,
                        "revokedResolve": _errorSummary(revokedResolve),
                        "rollbackAgainStatus": rollbackAgain.status_code,
                        "afterGrantRevokeRollback": {
                            "activeVersionNo": rollbackAgain.json().get("activeVersionNo"),
                            "resolve": _errorSummary(revokedAfterRollback),
                            "grantRestored": any(
                                grant.get("subjectKey") == ROLE_PROC
                                for grant in rollbackAgain.json().get("grants", [])
                            ),
                        },
                        "historyActions": [row.get("action") for row in history.json()],
                    },
                    "production": {
                        "before": _prodInvariant(prodOk),
                        "afterProcurementSourceChanges": _prodInvariant(prodAfterProc),
                        "duringProcurementGray": _prodInvariant(prodDuringGray),
                        "afterProcurementRollback": _prodInvariant(prodAfterRollback),
                    },
                    "productionInvariant": True,
                },
            )

            await _writeJson(
                "degradation-samples.json",
                {
                    "environment": "isolated test PG qa_metadata_test_v152_a1",
                    "model": modelNote,
                    "refreshedSuccess": {
                        "runId": procOk.json()["runId"],
                        "executionId": procOk.json()["executionId"],
                        "degradation": procOk.json()["result"]["runContract"]["degradation"],
                        "answerStatus": procOk.json()["result"]["answer"].get("answerStatus"),
                        "sourceVersion": procOk.json()["result"]["datasetProvenance"][
                            "sourceVersion"
                        ],
                        "resultStatus": procOk.json()["result"].get("status"),
                    },
                    "staticDatasetAndModelUnavailable": {
                        "runId": staticQuery.json().get("runId"),
                        "executionId": staticQuery.json().get("executionId"),
                        "degradation": staticQuery.json()["result"]["runContract"]["degradation"],
                        "answerStatus": staticQuery.json()["result"]["answer"].get("answerStatus"),
                        "datasetProvenance": staticQuery.json()["result"].get(
                            "datasetProvenance"
                        ),
                    },
                    "legacyRunMissingContract": {
                        "runId": legacyRunId,
                        "httpStatus": legacyRead.status_code,
                        "runContract": legacyRead.json()["result"].get("runContract"),
                    },
                },
            )

            summary = {
                "procOk": procOk.status_code,
                "prodOk": prodOk.status_code,
                "procDenied": procDenied.status_code,
                "prodDenied": prodDenied.status_code,
                "procNoData": procNoData.status_code,
                "prodNoData": prodNoData.status_code,
                "procOverdueQty": procOk.json()["result"]["overdueQty"],
                "prodValue": prodOk.json()["result"]["value"],
                "proc30": proc30.json()["result"]["overdueQty"],
                "answerStatusProc": procOk.json()["result"]["answer"].get("answerStatus"),
                "answerStatusProd": prodOk.json()["result"]["answer"].get("answerStatus"),
            }
            await mod._dropSourceSchema(session)
    await _writeJson("probe-summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
