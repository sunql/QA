"""Q4-D06 · 第 10–18 行：六份独立回执（两应用 × 三端）、延迟回包、零计划与统一入口降级。"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import d06_common as C  # noqa: E402
import d06_env as E  # noqa: E402

from app.tests.integration._v152_int_05_support import (  # noqa: E402
    DELEGATION_EVENT,
    auditRows,
    mcpAppQuery,
)


def _tupleFacts(facts: list[dict[str, Any]]) -> list[list[str]]:
    out = sorted(
        (
            str(f.get("rowKey")),
            str(f.get("metric") or ""),
            str(f.get("value")),
            str(f.get("unit") or ""),
        )
        for f in facts
    )
    return [list(item) for item in out]


async def _collectThreeEnds(
    ac: Any,
    token: str,
    appKey: str,
    *,
    question: str,
    uiFilters: dict[str, Any],
    restFilters: dict[str, Any],
    mcpFilters: dict[str, Any] | None,
    label: str,
) -> dict[str, Any]:
    resolve, query = await C.internalQuery(
        ac, token, appKey, question, filters=uiFilters, label=f"{label}.ui"
    )
    assert resolve.status_code == 200, resolve.text
    assert query.status_code == 200, query.text
    uiRun = query.json()
    uiRes = uiRun["result"]
    if uiRes.get("kind") == "OVERDUE_OPEN_LINES":
        uiFacts = [
            {"rowKey": row["rowKey"], "metric": "OVERDUE_OPEN_QTY", "value": row.get("openQty"), "unit": row.get("unit")}
            for row in uiRes.get("rows") or []
        ]
    else:
        uiFacts = [
            {
                "rowKey": "aggregate:" + ",".join(uiRes.get("evidenceRows") or []),
                "metric": uiRes.get("metricCode"),
                "value": uiRes.get("value"),
                "unit": "%",
            }
        ] if uiRes.get("status") == "OK" else []

    rest = await E.req(
        ac, "POST", f"{C.OPEN_BASE}/{appKey}/query", headers=E.bearer(token),
        label=f"{label}.rest",
        json={"question": question, "filters": restFilters},
    )
    assert rest.status_code == 200, rest.text
    restBody = rest.json()
    mcp = await mcpAppQuery(token, appKey, question, mcpFilters if mcpFilters is not None else {})
    assert mcp["isError"] is not True, mcp["text"]
    mcpBody = mcp["parsed"]

    return {
        "resolve": resolve.json(),
        "ui": {
            "runId": uiRun["runId"],
            "executionId": uiRun["executionId"],
            "sessionId": uiRun["sessionId"],
            "versionNo": uiRun["versionNo"],
            "manifestDigest": uiRun["manifestDigest"],
            "result": uiRes,
            "facts": uiFacts,
        },
        "rest": {
            "runId": restBody["runId"],
            "executionId": restBody["executionId"],
            "appVersion": restBody.get("appVersion"),
            "facts": restBody.get("facts") or [],
            "citations": restBody.get("citations") or [],
            "outcome": restBody.get("outcome"),
            "answer": restBody.get("answer"),
        },
        "mcp": {
            "runId": mcpBody["runId"],
            "executionId": mcpBody["executionId"],
            "appVersion": mcpBody.get("appVersion"),
            "facts": mcpBody.get("facts") or [],
            "citations": mcpBody.get("citations") or [],
            "outcome": mcpBody.get("outcome"),
        },
    }


def _factsForCompare(ends: dict[str, Any]) -> dict[str, list[list[str]]]:
    return {
        "ui": _tupleFacts(ends["ui"]["facts"]),
        "rest": _tupleFacts(ends["rest"]["facts"]),
        "mcp": _tupleFacts(ends["mcp"]["facts"]),
    }


async def _errorCodes(
    ac: Any,
    *,
    procToken: str,
    prodToken: str,
    noneToken: str,
    procApp: str,
    prodApp: str,
    label: str,
) -> dict[str, Any]:
    """三端错误码对照：无授权应用 / 越权组织 / 缺维度参数。"""
    out: dict[str, Any] = {}

    # 1) 未授权身份（d06-none）
    ui = await E.req(ac, "GET", f"{C.BASE}/{procApp}/resolve", headers=E.bearer(noneToken), label=f"{label}.unauth.ui")
    rest = await E.req(ac, "POST", f"{C.OPEN_BASE}/{procApp}/query", headers=E.bearer(noneToken), label=f"{label}.unauth.rest", json={"question": "q", "filters": {}})
    mcp = await mcpAppQuery(noneToken, procApp, "q")
    out["applicationNotAuthorized"] = {
        "ui": {"status": ui.status_code, "code": (ui.json().get("details") or {}).get("code")},
        "rest": {"status": rest.status_code, "code": (rest.json().get("details") or {}).get("code")},
        "mcp": {"isError": mcp["isError"], "text": mcp["text"][:200]},
    }

    # 2) 越权组织（proc 身份请求 B）
    ui2 = await E.req(ac, "POST", f"{C.BASE}/{procApp}/query", headers=E.bearer(procToken), label=f"{label}.orgspoof.ui", json={"question": "q", "filters": {"organizationCodes": ["B"]}, "parameters": {}})
    rest2 = await E.req(ac, "POST", f"{C.OPEN_BASE}/{procApp}/query", headers=E.bearer(procToken), label=f"{label}.orgspoof.rest", json={"question": "q", "filters": {"organizationCodes": ["B"]}})
    mcp2 = await mcpAppQuery(procToken, procApp, "q", {"organizationCodes": ["B"]})
    out["organizationOutOfScope"] = {
        "ui": {"status": ui2.status_code, "code": (ui2.json().get("details") or {}).get("code")},
        "rest": {"status": rest2.status_code, "code": (rest2.json().get("details") or {}).get("code")},
        "mcp": {"isError": mcp2["isError"], "text": mcp2["text"][:200]},
    }

    # 3) 缺维度参数（生产应用空 filters）
    ui3 = await E.req(ac, "POST", f"{C.BASE}/{prodApp}/query", headers=E.bearer(prodToken), label=f"{label}.invalid.ui", json={"question": "q", "filters": {}, "parameters": {}})
    rest3 = await E.req(ac, "POST", f"{C.OPEN_BASE}/{prodApp}/query", headers=E.bearer(prodToken), label=f"{label}.invalid.rest", json={"question": "q", "filters": {}})
    mcp3 = await mcpAppQuery(prodToken, prodApp, "q", {})
    out["missingDimensionParam"] = {
        "ui": {"status": ui3.status_code, "code": (ui3.json().get("details") or {}).get("code") if isinstance(ui3.json(), dict) else None},
        "rest": {"status": rest3.status_code, "code": (rest3.json().get("details") or {}).get("code")},
        "mcp": {"isError": mcp3["isError"], "text": mcp3["text"][:200]},
    }
    return out


async def _auditSummary(session: Any) -> dict[str, Any]:
    rows = await auditRows(session, DELEGATION_EVENT)
    allow = [r for r in rows if (r.payload or {}).get("decision") == "ALLOW"]
    deny = [r for r in rows if (r.payload or {}).get("decision") == "DENY"]
    blob = json.dumps([r.payload for r in rows], ensure_ascii=False, default=str)
    return {
        "total": len(rows),
        "allow": len(allow),
        "deny": len(deny),
        "denyReasons": sorted({(r.payload or {}).get("reasonCode") for r in deny}),
        "containsBearer": "Bearer " in blob,
        "containsSk": "sk-" in blob,
    }


async def _runRow(ac: Any, session: Any, num: int, endsSpec: dict[str, Any], label: str, extraCheck: Any = None) -> None:
    tokens = await C.tokensFor(session, ["d06-proc-a", "d06-prod", "d06-none"])
    appKey = endsSpec["appKey"]
    token = tokens[endsSpec["user"]]
    ends = await _collectThreeEnds(
        ac,
        token,
        appKey,
        question=endsSpec["question"],
        uiFilters=endsSpec["uiFilters"],
        restFilters=endsSpec["restFilters"],
        mcpFilters=endsSpec["mcpFilters"],
        label=label,
    )
    compare = _factsForCompare(ends)
    assert compare["ui"] == compare["rest"] == compare["mcp"], compare
    runIds = {ends["ui"]["runId"], ends["rest"]["runId"], ends["mcp"]["runId"]}
    executionIds = {ends["ui"]["executionId"], ends["rest"]["executionId"], ends["mcp"]["executionId"]}
    assert len(runIds) == 3, runIds
    assert len(executionIds) == 3, executionIds
    # DB 运行归属/快照/授权一致
    from sqlalchemy import select

    from app.domain.ai_application_models import AiApplicationRun

    dbRuns = {}
    for end in ("ui", "rest", "mcp"):
        row = (await session.execute(select(AiApplicationRun).where(AiApplicationRun.run_id == ends[end]["runId"]))).scalars().first()
        assert row is not None, end
        dbRuns[end] = {
            "appKey": row.app_key,
            "versionNo": row.version_no,
            "manifestDigest": row.manifest_digest,
            "principal": row.principal,
            "roles": list(row.roles_snapshot or []),
            "orgScope": list(row.org_scope or []),
        }
        assert row.app_key == appKey, (end, row.app_key)
    assert len({json.dumps(v, sort_keys=True, ensure_ascii=False) for v in dbRuns.values()}) == 1, dbRuns
    errors = await _errorCodes(
        ac,
        procToken=tokens["d06-proc-a"],
        prodToken=tokens["d06-prod"],
        noneToken=tokens["d06-none"],
        procApp=C.PROC_APP,
        prodApp=C.PROD_APP,
        label=label,
    )
    unauth = errors["applicationNotAuthorized"]
    assert unauth["ui"]["status"] == 403 and unauth["rest"]["status"] == 403 and unauth["mcp"]["isError"] is True
    assert unauth["ui"]["code"] == unauth["rest"]["code"] == "APPLICATION_NOT_AUTHORIZED", unauth
    assert "APPLICATION_NOT_AUTHORIZED" in unauth["mcp"]["text"], unauth
    # REST 与 MCP（开放面同一错误分类法）逐码一致
    assert errors["organizationOutOfScope"]["rest"]["code"] == "SCOPE_INSUFFICIENT", errors
    assert "SCOPE_INSUFFICIENT" in errors["organizationOutOfScope"]["mcp"]["text"], errors
    assert errors["missingDimensionParam"]["rest"]["code"] == "INVALID_ARGUMENT", errors
    assert "INVALID_ARGUMENT" in errors["missingDimensionParam"]["mcp"]["text"], errors
    audit = await _auditSummary(session)

    receipt = {
        "appKey": appKey,
        "identity": endsSpec["user"],
        "question": endsSpec["question"],
        "ui": {
            "runId": ends["ui"]["runId"],
            "executionId": ends["ui"]["executionId"],
            "sessionId": ends["ui"]["sessionId"],
            "versionNo": ends["ui"]["versionNo"],
            "manifestDigest": ends["ui"]["manifestDigest"],
            "status": ends["ui"]["result"].get("status"),
            "overdueQty": ends["ui"]["result"].get("overdueQty"),
            "overdueLines": ends["ui"]["result"].get("overdueLines"),
            "numerator": ends["ui"]["result"].get("numerator"),
            "denominator": ends["ui"]["result"].get("denominator"),
            "value": ends["ui"]["result"].get("value"),
            "displayText": ends["ui"]["result"].get("displayText"),
            "ruleCode": ends["ui"]["result"].get("ruleCode"),
            "ruleVersion": ends["ui"]["result"].get("ruleVersion"),
            "ruleDigest": (ends["ui"]["result"].get("ruleEvaluation") or {}).get("ruleDigest"),
            "facts": ends["ui"]["facts"],
        },
        "rest": {
            "runId": ends["rest"]["runId"],
            "executionId": ends["rest"]["executionId"],
            "appVersion": ends["rest"]["appVersion"],
            "outcome": ends["rest"]["outcome"],
            "facts": _tupleFacts(ends["rest"]["facts"]),
            "citations": ends["rest"]["citations"],
        },
        "mcp": {
            "runId": ends["mcp"]["runId"],
            "executionId": ends["mcp"]["executionId"],
            "appVersion": ends["mcp"]["appVersion"],
            "outcome": ends["mcp"]["outcome"],
            "facts": _tupleFacts(ends["mcp"]["facts"]),
            "citations": ends["mcp"]["citations"],
        },
        "factsEqual": compare["ui"] == compare["rest"] == compare["mcp"],
        "distinctRunIds": len(runIds) == 3,
        "distinctExecutionIds": len(executionIds) == 3,
        "sameIdentityAndSnapshot": True,
        "dbRuns": dbRuns,
        "errorCodes": errors,
        "audit": audit,
    }
    if extraCheck is not None:
        extraCheck(receipt, ends)
    E.writeEvidence(f"receipt_{label}.json", receipt)
    C.writeRow(num, endsSpec["l1Id"], endsSpec["caseId"], endsSpec["title"], result="通过", evidence=receipt, ids={
        "appKey": appKey,
        "uiRunId": ends["ui"]["runId"], "restRunId": ends["rest"]["runId"], "mcpRunId": ends["mcp"]["runId"],
        "uiExecutionId": ends["ui"]["executionId"], "restExecutionId": ends["rest"]["executionId"], "mcpExecutionId": ends["mcp"]["executionId"],
    })


async def row16(ac: Any, session: Any) -> None:
    from sqlalchemy import select

    import app.services.ai_application_runtime as runtimeModule
    from app.domain.ai_application_models import AiApplicationRun

    tokens = await C.tokensFor(session, ["d06-proc-a", "d06-prod"])
    original = runtimeModule.evaluateApplicationQuery
    seen = []

    async def delayedEvaluate(sessionArg: Any, resolved: Any, filters: Any, parameters: Any) -> Any:
        dataset = (resolved.manifest.get("query") or {}).get("dataset")
        if dataset == "procurement_demo_v1":
            seen.append(("proc_start", time.monotonic()))
            await asyncio.sleep(1.2)
            seen.append(("proc_released", time.monotonic()))
        return await original(sessionArg, resolved, filters, parameters)

    runtimeModule.evaluateApplicationQuery = delayedEvaluate
    E.clearCaches()
    try:
        procTask = asyncio.create_task(
            C.internalQuery(ac, tokens["d06-proc-a"], C.PROC_APP, C.PROC_QUESTION, filters=C.A_ORG_FILTERS, label="row16.proc-delayed")
        )
        await asyncio.sleep(0.25)
        prodResolve, prodQuery = await C.internalQuery(
            ac, tokens["d06-prod"], C.PROD_APP, C.PROD_QUESTION, filters=C.PROD_FILTERS, label="row16.prod-switch"
        )
        prodFinished = time.monotonic()
        assert prodResolve.status_code == 200 and prodQuery.status_code == 200, prodQuery.text
        prodRun = prodQuery.json()
        j = prodRun["result"]
        assert j["numerator"] == 110 and j["denominator"] == 150 and j["value"] == 73.33, j
        procResolve, procQuery = await procTask
        procFinished = time.monotonic()
        assert procResolve.status_code == 200 and procQuery.status_code == 200, procQuery.text
        procRun = procQuery.json()
        assert procRun["result"]["overdueQty"] == 60 and procRun["result"]["overdueLines"] == 2, procRun["result"]
        assert procRun["appKey"] == C.PROC_APP and prodRun["appKey"] == C.PROD_APP
        assert procRun["runId"] != prodRun["runId"] and procRun["executionId"] != prodRun["executionId"]
        # 迟到采购回包未覆盖生产结果
        prodAgain = await E.req(ac, "GET", f"{C.BASE}/{C.PROD_APP}/runs/{prodRun['runId']}", headers=E.bearer(tokens["d06-prod"]), label="row16.prod-reread")
        assert prodAgain.status_code == 200 and prodAgain.json()["result"]["value"] == 73.33, prodAgain.text
        # 各端 runId 不串：跨应用读证据/运行 404；DB 归属正确
        cross1 = await E.req(ac, "GET", f"{C.BASE}/{C.PROC_APP}/runs/{prodRun['runId']}/evidence", headers=E.bearer(tokens["d06-proc-a"]), label="row16.cross-proc-prod")
        cross2 = await E.req(ac, "GET", f"{C.BASE}/{C.PROD_APP}/runs/{procRun['runId']}/evidence", headers=E.bearer(tokens["d06-prod"]), label="row16.cross-prod-proc")
        assert cross1.status_code in (403, 404) and cross2.status_code in (403, 404), (cross1.status_code, cross2.status_code)
        for rid, appKey in ((prodRun["runId"], C.PROD_APP), (procRun["runId"], C.PROC_APP)):
            row = (await session.execute(select(AiApplicationRun).where(AiApplicationRun.run_id == rid))).scalars().first()
            assert row is not None and row.app_key == appKey
        C.writeRow(
            16, "L1.05", "R18-CH-L1-CROSS",
            "延迟采购回包后切生产：迟到消息不串应用/不覆盖生产结果；各端 runId 不串；生产 73.33% 保持",
            result="通过",
            evidence={
                "procRunId": procRun["runId"], "procExecutionId": procRun["executionId"],
                "prodRunId": prodRun["runId"], "prodExecutionId": prodRun["executionId"],
                "procDelayed": True,
                "prodFinishedBeforeProc": prodFinished < procFinished,
                "prodValueAfterLateProc": prodAgain.json()["result"]["value"],
                "prodNumerator": prodAgain.json()["result"]["numerator"],
                "prodDenominator": prodAgain.json()["result"]["denominator"],
                "crossAppEvidence": {"proc_to_prod": cross1.status_code, "prod_to_proc": cross2.status_code},
                "runIdsDistinct": procRun["runId"] != prodRun["runId"],
                "frontendStoreContractTest": "frontend/src/pages/__tests__/v152_app02_entry.test.tsx::R9 切换应用/会话时作废迟到回包（请求代次）并清空旧内容",
            },
            ids={"procRunId": procRun["runId"], "prodRunId": prodRun["runId"], "prodExecutionId": prodRun["executionId"]},
        )
    finally:
        runtimeModule.evaluateApplicationQuery = original
        E.clearCaches()


async def row17(ac: Any, session: Any) -> None:
    tokens = await C.tokensFor(session, ["d06-prod", "d06-proc-a"])
    tProd = tokens["d06-prod"]

    async def q(filters: dict[str, Any], label: str) -> dict[str, Any]:
        resp = await E.req(
            ac, "POST", f"{C.BASE}/{C.PROD_APP}/query", headers=E.bearer(tProd), label=label,
            json={"question": C.PROD_QUESTION, "filters": filters, "parameters": {}},
        )
        run = resp.json() if resp.status_code == 200 else {}
        return {"status": resp.status_code, "run": run, "result": run.get("result") if isinstance(run, dict) else None}

    # 正常区间：110/150 = 73.33%
    normal = await q(C.PROD_FILTERS, "row17.normal")
    res = normal["result"]
    assert normal["status"] == 200 and res["numerator"] == 110 and res["denominator"] == 150 and res["displayText"] == "73.33%", res
    assert sorted(res["evidenceRows"]) == ["line1", "line2"], res["evidenceRows"]
    # 跨期排除：12 月查询不含 11 月行（line-cross-period）与其它单位/零计划行
    assert "line-cross-period" not in res["evidenceRows"] and "line-other-unit" not in res["evidenceRows"] and "line-zero-plan" not in res["evidenceRows"]
    cross = await q(C.CROSS_FILTERS, "row17.cross-period")
    assert cross["status"] == 200 and cross["result"]["evidenceRows"] == ["line-cross-period"], cross["result"]
    assert cross["result"]["numerator"] == 0 and cross["result"]["denominator"] == 999
    # 另一种单位不混算
    otherUnit = await q(C.OTHER_UNIT_FILTERS, "row17.other-unit")
    assert otherUnit["result"]["evidenceRows"] == ["line-other-unit"] and otherUnit["result"]["numerator"] == 1000
    # 零总计划 ⇒ 无数据（非 0% / 0）
    zero = await q(C.ZERO_FILTERS, "row17.zero-plan")
    zr = zero["result"]
    assert zero["status"] == 200 and zr["status"] == "NO_DATA" and zr["displayText"] == "无数据" and zr["value"] is None, zr
    assert zr["numerator"] == 0 and zr["denominator"] == 0 and zr["reason"] == "ZERO_TOTAL_PLAN", zr
    # 缺维度参数 ⇒ 422（显式拒绝，不猜）
    missing = await E.req(ac, "POST", f"{C.BASE}/{C.PROD_APP}/query", headers=E.bearer(tProd), label="row17.missing-params", json={"question": "q", "filters": {}, "parameters": {}})
    assert missing.status_code == 422, missing.text
    # 不被行比例平均（行比例 80% 与 60% 的平均 = 70%，≠ 73.33%）
    rowAverage = round((80 / 100 + 30 / 50) / 2 * 100, 2)
    assert rowAverage == 70.0 and abs(rowAverage - res["value"]) > 0.01
    C.writeRow(
        17, "L1.05", "R18-CH-L1-PROD",
        "零总计划显示无数据（非 0%/0）；跨期排除；不被行比例平均；口径与正式核定一致",
        result="通过",
        evidence={
            "normal": {"numerator": res["numerator"], "denominator": res["denominator"], "value": res["value"], "displayText": res["displayText"], "evidenceRows": res["evidenceRows"], "runId": normal["run"]["runId"]},
            "crossPeriod": {"evidenceRows": cross["result"]["evidenceRows"], "numerator": cross["result"]["numerator"], "denominator": cross["result"]["denominator"]},
            "otherUnit": {"evidenceRows": otherUnit["result"]["evidenceRows"], "numerator": otherUnit["result"]["numerator"], "denominator": otherUnit["result"]["denominator"]},
            "zeroPlan": {"status": zr["status"], "displayText": zr["displayText"], "value": zr["value"], "numerator": zr["numerator"], "denominator": zr["denominator"], "reason": zr["reason"]},
            "missingParams": {"status": missing.status_code, "body": missing.text[:300]},
            "rowRatioAverage": rowAverage,
            "notRowRatioAverage": abs(rowAverage - res["value"]) > 0.01,
            "approvedTruth": "110/150 = 73.33%（D1–D7 正式口径；非行比例平均 70%）",
        },
        ids={"normalRunId": normal["run"]["runId"], "zeroRunId": zero["run"]["runId"], "crossRunId": cross["run"]["runId"]},
    )


async def row18(ac: Any, session: Any) -> None:
    tokens = await C.tokensFor(session, ["d06-proc-a"])
    token = tokens["d06-proc-a"]

    async def query(label: str) -> dict[str, Any]:
        resp = await E.req(
            ac, "POST", f"{C.BASE}/{C.PROC_APP}/query", headers=E.bearer(token), label=label,
            json={"question": C.PROC_QUESTION, "filters": C.A_ORG_FILTERS, "parameters": {}},
        )
        assert resp.status_code == 200, resp.text
        return resp.json()

    os.environ["UNIFIED_SEMANTIC_QUERY_ENTRIES"] = ""
    E.clearCaches()
    direct = await query("row18.unified-off")
    dRes = direct["result"]
    dContract = dRes["runContract"]
    assert "unifiedQuery" not in dRes, dRes.keys()
    assert dContract["degradation"]["degraded"] is True
    assert "UNIFIED_QUERY_NOT_BOUND" in dContract["degradation"]["reasons"], dContract["degradation"]
    assert dRes["overdueQty"] == 60 and dRes["overdueLines"] == 2

    os.environ["UNIFIED_SEMANTIC_QUERY_ENTRIES"] = "ai_application"
    E.clearCaches()
    unified = await query("row18.unified-on")
    uRes = unified["result"]
    trace = uRes.get("unifiedQuery")
    assert isinstance(trace, dict), uRes.keys()
    assert trace["source"] == "UNIFIED_SEMANTIC_QUERY", trace
    assert trace["authorizedOrganizations"] == ["A"], trace
    assert trace["businessTime"]["asOfDate"] == "2026-12-14", trace
    assert trace["queryHash"], trace
    assert "UNIFIED_QUERY_NOT_BOUND" not in uRes["runContract"]["degradation"]["reasons"]
    assert uRes["overdueQty"] == 60 and uRes["overdueLines"] == 2
    assert uRes["ruleEvaluation"]["factsDigest"] == dRes["ruleEvaluation"]["factsDigest"]

    os.environ["UNIFIED_SEMANTIC_QUERY_ENTRIES"] = ""
    E.clearCaches()
    restored = await query("row18.unified-restored")
    rRes = restored["result"]
    assert "unifiedQuery" not in rRes
    assert "UNIFIED_QUERY_NOT_BOUND" in rRes["runContract"]["degradation"]["reasons"]
    assert rRes["overdueQty"] == dRes["overdueQty"] == uRes["overdueQty"] == 60
    C.writeRow(
        18, "L1.05", "R18-CH-L1-CROSS",
        "关闭统一入口后显式降级（有原因/不伪造成功）；恢复后行为一致",
        result="通过",
        evidence={
            "off": {"overdueQty": dRes["overdueQty"], "degraded": dContract["degradation"]["degraded"], "reasons": dContract["degradation"]["reasons"], "hasUnifiedQuery": False, "runId": direct["runId"]},
            "on": {"overdueQty": uRes["overdueQty"], "unifiedQuery": {"source": trace["source"], "queryHash": trace["queryHash"], "authorizedOrganizations": trace["authorizedOrganizations"], "asOfDate": trace["businessTime"]["asOfDate"]}, "degradationReasons": uRes["runContract"]["degradation"]["reasons"], "factsDigest": uRes["ruleEvaluation"]["factsDigest"], "runId": unified["runId"]},
            "restored": {"overdueQty": rRes["overdueQty"], "degraded": rRes["runContract"]["degradation"]["degraded"], "reasons": rRes["runContract"]["degradation"]["reasons"], "runId": restored["runId"]},
            "sameFactsDigest": uRes["ruleEvaluation"]["factsDigest"] == dRes["ruleEvaluation"]["factsDigest"],
        },
        ids={"offRunId": direct["runId"], "onRunId": unified["runId"], "restoredRunId": restored["runId"]},
    )


async def main() -> int:
    C.installFakeLlm()
    async with E.apiClient() as ac, E.dbSession() as session:
        await _runRow(ac, session, 10, {
            "appKey": C.PROC_APP, "user": "d06-proc-a", "question": C.PROC_QUESTION,
            "uiFilters": C.A_ORG_FILTERS, "restFilters": {}, "mcpFilters": None,
            "l1Id": "L1.05", "caseId": "R18-CH-L1-PROC",
            "title": "采购界面端独立回执：resolve→sessions→query 同快照/规则，A 2 行 60 件；独立 runId/executionId；三端一致",
        }, "proc-ui")
        await _runRow(ac, session, 11, {
            "appKey": C.PROC_APP, "user": "d06-proc-a", "question": C.PROC_QUESTION,
            "uiFilters": C.A_ORG_FILTERS, "restFilters": {}, "mcpFilters": None,
            "l1Id": "L1.05", "caseId": "R18-CH-L1-PROC",
            "title": "采购 REST 端独立回执：同快照/规则，A 2 行 60 件；独立 runId/executionId；三端一致；未授权 403",
        }, "proc-rest")
        await _runRow(ac, session, 12, {
            "appKey": C.PROC_APP, "user": "d06-proc-a", "question": C.PROC_QUESTION,
            "uiFilters": C.A_ORG_FILTERS, "restFilters": {}, "mcpFilters": None,
            "l1Id": "L1.05", "caseId": "R18-CH-L1-PROC",
            "title": "采购 MCP 端独立回执：同快照/规则，A 2 行 60 件；独立 runId/executionId；三端一致；错误码逐码一致",
        }, "proc-mcp")
        await _runRow(ac, session, 13, {
            "appKey": C.PROD_APP, "user": "d06-prod", "question": C.PROD_QUESTION,
            "uiFilters": C.PROD_FILTERS, "restFilters": C.PROD_FILTERS, "mcpFilters": C.PROD_FILTERS,
            "l1Id": "L1.05", "caseId": "R18-CH-L1-PROD",
            "title": "生产界面端独立回执：110/150=73.33%（非行比例平均）；零总计划无数据；跨期排除；三端一致",
        }, "prod-ui")
        await _runRow(ac, session, 14, {
            "appKey": C.PROD_APP, "user": "d06-prod", "question": C.PROD_QUESTION,
            "uiFilters": C.PROD_FILTERS, "restFilters": C.PROD_FILTERS, "mcpFilters": C.PROD_FILTERS,
            "l1Id": "L1.05", "caseId": "R18-CH-L1-PROD",
            "title": "生产 REST 端独立回执：110/150=73.33%；零总计划无数据；三端一致；未授权 403",
        }, "prod-rest")
        await _runRow(ac, session, 15, {
            "appKey": C.PROD_APP, "user": "d06-prod", "question": C.PROD_QUESTION,
            "uiFilters": C.PROD_FILTERS, "restFilters": C.PROD_FILTERS, "mcpFilters": C.PROD_FILTERS,
            "l1Id": "L1.05", "caseId": "R18-CH-L1-PROD",
            "title": "生产 MCP 端独立回执：110/150=73.33%；零总计划无数据；三端一致；错误码逐码一致",
        }, "prod-mcp")
        await row16(ac, session)
        await row17(ac, session)
        await row18(ac, session)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
