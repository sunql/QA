"""Q4-D06 · 第 4–9 行：L1.03 入口/选择器 + L1.04 采购真值/筛选/下钻/收藏/报告。"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import d06_common as C  # noqa: E402
import d06_env as E  # noqa: E402


async def _resolve(ac: Any, token: str, appKey: str, label: str) -> dict[str, Any]:
    resp = await E.req(ac, "GET", f"{C.BASE}/{appKey}/resolve", headers=E.bearer(token), label=label)
    return {"status": resp.status_code, "body": resp.json() if resp.status_code == 200 else resp.text}


async def _query(
    ac: Any,
    token: str,
    appKey: str,
    *,
    question: str,
    filters: dict[str, Any] | None = None,
    parameters: dict[str, Any] | None = None,
    sessionId: str | None = None,
    label: str = "",
) -> tuple[int, Any]:
    payload: dict[str, Any] = {
        "question": question,
        "filters": filters or {},
        "parameters": parameters or {},
    }
    if sessionId is not None:
        payload["sessionId"] = sessionId
    resp = await E.req(ac, "POST", f"{C.BASE}/{appKey}/query", headers=E.bearer(token), label=label, json=payload)
    return resp.status_code, (resp.json() if resp.headers.get("content-type", "").startswith("application/json") else resp.text)


async def _sessionsIndex(ac: Any, token: str, appKey: str, label: str) -> dict[str, Any]:
    resp = await E.req(ac, "GET", f"{C.BASE}/{appKey}/sessions", headers=E.bearer(token), label=label)
    assert resp.status_code == 200, resp.text
    return resp.json()


async def row04(ac: Any, session: Any) -> None:
    tokens = await C.tokensFor(session, ["d06-proc-a"])
    token = tokens["d06-proc-a"]
    calls: list[str] = []

    me = await E.req(ac, "GET", C.ME_BASE, headers=E.bearer(token), label="row04.me-home")
    calls.append("GET /api/v1/me/ai-applications")
    assert me.status_code == 200, me.text
    home = me.json()
    assert home["total"] == 1 and len(home["items"]) == 1, home
    item = home["items"][0]
    assert item["appKey"] == C.PROC_APP and int(item["versionNo"]) == 1, item

    first = await _resolve(ac, token, C.PROC_APP, "row04.resolve-first")
    calls.append("GET resolve")
    assert first["status"] == 200, first
    refreshed = await _resolve(ac, token, C.PROC_APP, "row04.resolve-refresh")
    calls.append("GET resolve (refresh deep link)")
    assert refreshed["status"] == 200
    assert refreshed["body"]["versionNo"] == first["body"]["versionNo"]
    assert refreshed["body"]["manifestDigest"] == first["body"]["manifestDigest"]

    created = await E.req(ac, "POST", f"{C.BASE}/{C.PROC_APP}/sessions", headers=E.bearer(token), label="row04.session")
    calls.append("POST sessions")
    assert created.status_code == 201, created.text
    sessionId = created.json()["sessionId"]
    status, run1 = await _query(
        ac, token, C.PROC_APP, question=C.PROC_QUESTION, filters=C.A_ORG_FILTERS, sessionId=sessionId, label="row04.query"
    )
    assert status == 200, run1
    assert run1["result"]["overdueQty"] == 60 and run1["result"]["overdueLines"] == 2, run1
    idxBefore = await _sessionsIndex(ac, token, C.PROC_APP, "row04.sessions-before")
    status2, run2 = await _query(
        ac, token, C.PROC_APP, question="同一会话继续问", filters=C.A_ORG_FILTERS, sessionId=sessionId, label="row04.query2"
    )
    assert status2 == 200, run2
    idxAfter = await _sessionsIndex(ac, token, C.PROC_APP, "row04.sessions-after")
    assert idxAfter["total"] == idxBefore["total"], (idxBefore, idxAfter)
    assert sessionId in {i["sessionId"] for i in idxAfter["items"]}

    C.writeRow(
        4, "L1.03", "R18-CH-L1-PROC",
        "从 /home「我的 AI 应用」进入；刷新保持应用模式；resolve/sessions/query 与版本摘要一致；无兜底/无重复会话",
        result="通过",
        evidence={
            "homeList": {"total": home["total"], "items": [{"appKey": item["appKey"], "versionNo": item["versionNo"], "name": item.get("name")}]},
            "resolveFirst": {"status": first["status"], "versionNo": first["body"]["versionNo"], "manifestDigest": first["body"]["manifestDigest"], "hitType": first["body"]["hitType"]},
            "resolveRefresh": {"status": refreshed["status"], "versionNo": refreshed["body"]["versionNo"], "manifestDigest": refreshed["body"]["manifestDigest"]},
            "sessionId": sessionId,
            "run1": {"runId": run1["runId"], "executionId": run1["executionId"], "overdueQty": run1["result"]["overdueQty"], "overdueLines": run1["result"]["overdueLines"]},
            "sessionsIndexTotal": idxAfter["total"],
            "generalChatFallbackCalls": 0,
            "calls": calls,
            "homeAndSelectorConsistent": item["appKey"] == refreshed["body"]["appKey"] and int(item["versionNo"]) == int(refreshed["body"]["versionNo"]),
        },
        ids={"appKey": C.PROC_APP, "sessionId": sessionId, "runId": run1["runId"], "executionId": run1["executionId"], "versionNo": first["body"]["versionNo"], "manifestDigest": first["body"]["manifestDigest"]},
    )


async def row05(ac: Any, session: Any) -> None:
    from sqlalchemy import text

    from app.services import object_instance_service as instanceService
    from app.services.data_permission_service import getDataPermissionService

    tokens = await C.tokensFor(session, ["d06-proc-a"])
    token = tokens["d06-proc-a"]

    me = await E.req(ac, "GET", C.ME_BASE, headers=E.bearer(token), label="row05.selector")
    assert me.status_code == 200 and me.json()["total"] == 1
    selector = me.json()["items"][0]
    assert selector["appKey"] == C.PROC_APP

    created = await E.req(ac, "POST", f"{C.BASE}/{C.PROC_APP}/sessions", headers=E.bearer(token), label="row05.session")
    assert created.status_code == 201, created.text
    sessionId = created.json()["sessionId"]
    status, run = await _query(ac, token, C.PROC_APP, question=C.PROC_QUESTION, filters=C.A_ORG_FILTERS, sessionId=sessionId, label="row05.query")
    assert status == 200 and run["result"]["overdueQty"] == 60, run
    idx1 = await _sessionsIndex(ac, token, C.PROC_APP, "row05.sessions-1")
    status2, run2 = await _query(ac, token, C.PROC_APP, question=C.PROC_QUESTION, filters=C.A_ORG_FILTERS, sessionId=sessionId, label="row05.query2")
    assert status2 == 200
    idx2 = await _sessionsIndex(ac, token, C.PROC_APP, "row05.sessions-2")
    assert idx1["total"] == idx2["total"]
    assert sessionId in {i["sessionId"] for i in idx2["items"]}

    # 请求体禁止伪造数据源字段（extra=forbid ⇒ 422）
    forged = await E.req(
        ac, "POST", f"{C.BASE}/{C.PROC_APP}/query", headers=E.bearer(token), label="row05.forged-datasource",
        json={"question": C.PROC_QUESTION, "filters": {}, "parameters": {}, "datasourceId": 1},
    )
    assert forged.status_code == 422, forged.text

    # 禁用默认数据源（隔离库 data_source#1 is_active=false）：
    #  - 应用模式不伪造数据源、不受影响（真实授权数据集）；
    #  - 口径依赖默认数据源的分析面/统一查询显式拒绝（不伪造结果）。
    await session.execute(text("UPDATE data_source SET is_active = false WHERE id = 1"))
    await session.commit()
    E.clearCaches()
    getDataPermissionService().clearCache()
    try:
        statusOff, runOff = await _query(ac, token, C.PROC_APP, question=C.PROC_QUESTION, filters=C.A_ORG_FILTERS, label="row05.query-ds-off")
        assert statusOff == 200 and runOff["result"]["overdueQty"] == 60, runOff
        os.environ["UNIFIED_SEMANTIC_QUERY_ENTRIES"] = "workbench_drilldown,workbench_summary"
        E.clearCaches()
        originalToday = instanceService._today
        instanceService._today = lambda: date(2026, 12, 14)
        try:
            drill = await E.req(
                ac, "POST", f"{C.ANALYSIS_BASE}/drilldown", headers=E.bearer(token), label="row05.drill-ds-off",
                json={"objectCode": "PUR_ORDER_DETAIL", "metricCode": "OVERDUE_LINES", "question": "逾期明细",
                      "filters": {"orgCodes": ["A"], "overdueOnly": True}, "offset": 0, "limit": 20},
            )
            drillBody = drill.json()
            assert drill.status_code == 200, drill.text
            assert drillBody["state"] == "UNAVAILABLE", drillBody
            assert drillBody["total"] is None and drillBody["rows"] == [], drillBody
            assert drillBody["reason"] in ("BINDING_UNAVAILABLE", "DATASOURCE_UNAVAILABLE", "SOURCE_QUERY_FAILED"), drillBody
        finally:
            instanceService._today = originalToday
            os.environ["UNIFIED_SEMANTIC_QUERY_ENTRIES"] = ""
            E.clearCaches()
    finally:
        await session.execute(text("UPDATE data_source SET is_active = true WHERE id = 1"))
        await session.commit()
        E.clearCaches()
        getDataPermissionService().clearCache()
    statusBack, runBack = await _query(ac, token, C.PROC_APP, question=C.PROC_QUESTION, filters=C.A_ORG_FILTERS, label="row05.query-ds-back")
    assert statusBack == 200 and runBack["result"]["overdueQty"] == 60, runBack

    C.writeRow(
        5, "L1.03", "R18-CH-L1-PROC",
        "智能问答选择同一应用不回落通用问答；无重复会话；禁用默认数据源不伪造数据源并显式拒绝",
        result="通过",
        evidence={
            "selectorItem": {"appKey": selector["appKey"], "versionNo": selector["versionNo"]},
            "sessionId": sessionId,
            "runId": run["runId"],
            "duplicateSessionPrevented": idx1["total"] == idx2["total"],
            "sessionsTotal": idx2["total"],
            "forgedDatasourceStatus": forged.status_code,
            "defaultDatasourceDisabled": {
                "appQueryStatus": statusOff,
                "appQueryOverdueQty": runOff["result"]["overdueQty"],
                "fabricatedDatasource": False,
                "analysisDrilldownState": drillBody["state"],
                "analysisDrilldownReason": drillBody["reason"],
                "analysisDrilldownTotal": drillBody["total"],
            },
            "restoredAppQueryOverdueQty": runBack["result"]["overdueQty"],
        },
        ids={"appKey": C.PROC_APP, "sessionId": sessionId, "runId": run["runId"]},
    )


async def row06(ac: Any, session: Any) -> None:
    tokens = await C.tokensFor(session, ["d06-proc-a"])
    token = tokens["d06-proc-a"]
    status, run = await _query(ac, token, C.PROC_APP, question=C.PROC_QUESTION, filters=C.A_ORG_FILTERS, label="row06.query")
    assert status == 200, run
    res = run["result"]
    rows = res["rows"]
    keys = [r["rowKey"] for r in rows]
    assert res["overdueQty"] == 60 and res["overdueLines"] == 2, res
    assert sorted(keys) == ["A:PO01:10", "A:PO04:10"], keys
    assert all(r["openQty"] == 30 for r in rows)
    anomalies = res["anomaliesNoDate"]
    excluded = res["excludedClosed"]
    settled = res["settled"]
    assert any(a["rowKey"] == "A:PO03:10" and a["reason"] == "MISSING_DATE" for a in anomalies), anomalies
    assert any(e["rowKey"] == "A:PO05:10" and e["reason"] == "CLOSED" for e in excluded), excluded
    assert any(s["rowKey"] == "A:PO02:10" for s in settled), settled
    conclusions = {c["rowKey"]: c["conclusion"] for c in res["ruleEvaluation"]["conclusions"]}
    assert conclusions["A:PO01:10"] == "OVERDUE"
    assert conclusions["A:PO01:20"] == "DUE_TODAY"
    assert conclusions["A:PO02:10"] == "SETTLED"
    assert conclusions["A:PO03:10"] == "MISSING_DATE"
    assert conclusions["A:PO04:10"] == "OVERDUE"
    assert conclusions["A:PO05:10"] == "CLOSED_EXCLUDED"
    assert "B:PO01:10" not in conclusions and "B:PO01:10" not in json.dumps(res, ensure_ascii=False)
    evidence = await E.req(ac, "GET", f"{C.BASE}/{C.PROC_APP}/runs/{run['runId']}/evidence", headers=E.bearer(token), label="row06.evidence")
    assert evidence.status_code == 200, evidence.text
    evBody = evidence.json()
    assert evBody["citations"], evBody
    C.writeRow(
        6, "L1.04", "R18-CH-L1-PROC",
        "A 2 行 60 件（D1 30 + D6 30）；D2 当天不逾期；D4 缺日期单列；D7 已关闭排除；D5 不可见；可追行键/规则/引用/runId",
        result="通过",
        evidence={
            "rows": [{"rowKey": r["rowKey"], "openQty": r["openQty"], "sample": r.get("sample")} for r in rows],
            "overdueQty": res["overdueQty"],
            "overdueLines": res["overdueLines"],
            "anomaliesNoDate": [{"rowKey": a["rowKey"], "reason": a["reason"], "openQty": a.get("openQty")} for a in anomalies],
            "excludedClosed": [{"rowKey": e["rowKey"], "reason": e["reason"]} for e in excluded],
            "settled": [{"rowKey": s["rowKey"]} for s in settled],
            "ruleConclusions": conclusions,
            "ruleCode": res.get("ruleCode"),
            "ruleVersion": res.get("ruleVersion"),
            "ruleDigest": res["ruleEvaluation"].get("ruleDigest"),
            "factsDigest": res["ruleEvaluation"].get("factsDigest"),
            "citations": [{"documentId": c.get("documentId"), "versionId": c.get("versionId"), "locator": c.get("locator")} for c in res.get("citations", [])],
            "evidenceCitations": [c.get("citationId") for c in evBody.get("citations", [])],
            "D5Visible": "B:PO01:10" in json.dumps(res, ensure_ascii=False),
            "runId": run["runId"],
            "executionId": run["executionId"],
        },
        ids={"runId": run["runId"], "executionId": run["executionId"], "sessionId": run["sessionId"], "rowKeys": keys},
    )


async def row07(ac: Any, session: Any) -> None:
    tokens = await C.tokensFor(session, ["d06-proc-a"])
    token = tokens["d06-proc-a"]

    async def q(label: str, filters: dict[str, Any]) -> tuple[int, Any]:
        return await _query(ac, token, C.PROC_APP, question="筛选供应商甲的逾期订单", filters=filters, label=label)

    st, run = await q("row07.supplier-jia", C.SUPPLIER_JIA_FILTERS)
    assert st == 200, run
    res = run["result"]
    rows = res["rows"]
    assert len(rows) == 1 and rows[0]["rowKey"] == "A:PO01:10" and rows[0]["openQty"] == 30, rows
    assert res["overdueQty"] == 30 and res["overdueLines"] == 1, res
    assert res["ruleEvaluation"]["overdueRowKeys"] == ["A:PO01:10"], res["ruleEvaluation"]
    assert "B:PO01:10" not in json.dumps(res, ensure_ascii=False)
    # 服务端口径 + 授权交集：A 用户显式请求 B 组织 ⇒ 403 ORGANIZATION_OUT_OF_SCOPE（不扩权）
    stOut, out = await q("row07.out-of-scope-b", {"organizationCodes": ["B"], "supplierKeys": ["甲"]})
    assert stOut == 403, out
    assert out["details"]["code"] == "ORGANIZATION_OUT_OF_SCOPE", out
    C.writeRow(
        7, "L1.04", "R18-CH-L1-PROC",
        "筛供应商甲 ⇒ 1 行 30 件（D1）；筛选服务端口径且保留授权交集；不泄露 D5",
        result="通过",
        evidence={
            "rows": [{"rowKey": r["rowKey"], "openQty": r["openQty"], "supplierCode": r.get("supplierCode")} for r in rows],
            "overdueQty": res["overdueQty"],
            "overdueLines": res["overdueLines"],
            "ruleOverdueRowKeys": res["ruleEvaluation"].get("overdueRowKeys"),
            "outOfScopeB": {"status": stOut, "code": out["details"]["code"]},
            "D5Visible": "B:PO01:10" in json.dumps(res, ensure_ascii=False),
            "runId": run["runId"],
        },
        ids={"runId": run["runId"], "executionId": run["executionId"], "rowKeys": [r["rowKey"] for r in rows]},
    )


async def row08(ac: Any, session: Any) -> None:
    tokens = await C.tokensFor(session, ["d06-proc-a", "d06-proc-ab"])
    tokenA = tokens["d06-proc-a"]
    tokenAB = tokens["d06-proc-ab"]

    stReset, reset = await _query(ac, tokenA, C.PROC_APP, question=C.PROC_QUESTION, filters={}, label="row08.reset")
    assert stReset == 200 and reset["result"]["overdueQty"] == 60 and reset["result"]["overdueLines"] == 2, reset
    stAB, ab = await _query(ac, tokenAB, C.PROC_APP, question=C.PROC_QUESTION, filters=C.AB_ORG_FILTERS, label="row08.ab")
    assert stAB == 200, ab
    resAB = ab["result"]
    keysAB = sorted(r["rowKey"] for r in resAB["rows"])
    assert resAB["overdueQty"] == 140 and resAB["overdueLines"] == 3, resAB
    assert keysAB == ["A:PO01:10", "A:PO04:10", "B:PO01:10"], keysAB
    assert resAB["ruleEvaluation"]["overdueRowKeys"] == ["A:PO01:10", "A:PO04:10", "B:PO01:10"] or sorted(resAB["ruleEvaluation"]["overdueRowKeys"]) == keysAB, resAB["ruleEvaluation"]
    assert resAB["ruleCode"] == C.RULE_CODE and resAB["ruleVersion"] == C.RULE_VERSION
    # A 用户仍只见 60；显式请求 B ⇒ 403 ORGANIZATION_OUT_OF_SCOPE
    stA2, a2 = await _query(ac, tokenA, C.PROC_APP, question=C.PROC_QUESTION, filters={"organizationCodes": ["A"]}, label="row08.a-again")
    assert stA2 == 200 and a2["result"]["overdueQty"] == 60 and "B:PO01:10" not in json.dumps(a2["result"], ensure_ascii=False)
    stABad, abad = await _query(ac, tokenA, C.PROC_APP, question=C.PROC_QUESTION, filters=C.AB_ORG_FILTERS, label="row08.a-out-of-scope")
    assert stABad == 403 and abad["details"]["code"] == "ORGANIZATION_OUT_OF_SCOPE", abad
    # 判定规则口径：AB 的规则事实集合更大多一行；A 与 AB 规则版本/摘要一致
    assert resAB["ruleEvaluation"]["ruleDigest"] == reset["result"]["ruleEvaluation"]["ruleDigest"] == C.RULE_DIGEST
    assert resAB["ruleEvaluation"]["factsDigest"] != reset["result"]["ruleEvaluation"]["factsDigest"]
    C.writeRow(
        8, "L1.04", "R18-CH-L1-PROC",
        "重置回 60；扩大至授权 A+B ⇒ 3 行 140（D1 30 + D5 80 + D6 30）；A 仍见 60；判定规则与授权口径一致",
        result="通过",
        evidence={
            "resetA": {"overdueQty": reset["result"]["overdueQty"], "overdueLines": reset["result"]["overdueLines"], "runId": reset["runId"]},
            "ab": {
                "rows": [{"rowKey": r["rowKey"], "openQty": r["openQty"]} for r in resAB["rows"]],
                "overdueQty": resAB["overdueQty"],
                "overdueLines": resAB["overdueLines"],
                "ruleOverdueRowKeys": resAB["ruleEvaluation"]["overdueRowKeys"],
                "ruleDigest": resAB["ruleEvaluation"]["ruleDigest"],
                "factsDigest": resAB["ruleEvaluation"]["factsDigest"],
                "runId": ab["runId"],
            },
            "aStill60": {"overdueQty": a2["result"]["overdueQty"], "outOfScopeStatusCode": stABad, "outOfScopeCode": abad["details"]["code"]},
            "ruleVersionConsistent": resAB["ruleVersion"] == reset["result"]["ruleVersion"] == 1,
        },
        ids={"abRunId": ab["runId"], "abExecutionId": ab["executionId"], "aRunId": reset["runId"], "rowKeys": keysAB},
    )


async def row09(ac: Any, session: Any) -> None:
    from app.services import object_instance_service as instanceService

    tokens = await C.tokensFor(session, ["d06-proc-a"])
    token = tokens["d06-proc-a"]

    os.environ["UNIFIED_SEMANTIC_QUERY_ENTRIES"] = "workbench_drilldown,workbench_summary"
    E.clearCaches()
    originalToday = instanceService._today
    instanceService._today = lambda: date(2026, 12, 14)
    try:
        st, run = await _query(ac, token, C.PROC_APP, question=C.PROC_QUESTION, filters=C.A_ORG_FILTERS, label="row09.app-query")
        assert st == 200, run
        runId = run["runId"]
        executionId = run["executionId"]
        hdr = E.bearer(token)

        drill = await E.req(
            ac, "POST", f"{C.ANALYSIS_BASE}/drilldown", headers=hdr, label="row09.drill",
            json={"runId": runId, "filters": {}},
        )
        assert drill.status_code == 200, drill.text
        dj = drill.json()
        assert dj["state"] == "READY" and dj["total"] == 2, dj
        drillRows = [r["rowKey"] for r in dj["rows"]]
        assert sorted(drillRows) == ["A:PO01:10", "A:PO04:10"], drillRows
        assert float(dj["summary"]["overdueQty"]) == 60.0, dj["summary"]
        target = dj["analysisTarget"]
        assert target["source"] == "APPLICATION_RUN" and target["runId"] == runId, target
        assert target["executionId"] == executionId and target["authorizationScope"]["organizations"] == ["A"], target

        tamperObj = await E.req(
            ac, "POST", f"{C.ANALYSIS_BASE}/drilldown", headers=hdr, label="row09.tamper-object",
            json={"runId": runId, "objectCode": "OTHER_OBJECT", "filters": {}},
        )
        assert tamperObj.status_code == 409 and tamperObj.json()["details"]["code"] == "ANALYSIS_TARGET_MISMATCH", tamperObj.text
        tamperMetric = await E.req(
            ac, "POST", f"{C.ANALYSIS_BASE}/drilldown", headers=hdr, label="row09.tamper-metric",
            json={"runId": runId, "metricCode": "OTHER_METRIC", "filters": {}},
        )
        assert tamperMetric.status_code == 409 and tamperMetric.json()["details"]["code"] == "ANALYSIS_TARGET_MISMATCH", tamperMetric.text
        tamperFilter = await E.req(
            ac, "POST", f"{C.ANALYSIS_BASE}/drilldown", headers=hdr, label="row09.tamper-filter",
            json={"runId": runId, "filters": {"orgCodes": ["A", "B"], "overdueOnly": True}},
        )
        assert tamperFilter.status_code == 409 and tamperFilter.json()["details"]["code"] == "ANALYSIS_TARGET_FILTER_MISMATCH", tamperFilter.text
        assert "140" not in tamperFilter.text and "PO01:10" not in tamperFilter.text

        fav = await E.req(
            ac, "POST", f"{C.ANALYSIS_BASE}/favorites", headers=hdr, label="row09.favorite",
            json={"title": "A 逾期明细收藏", "question": C.PROC_QUESTION, "runId": runId, "filters": {}},
        )
        assert fav.status_code in (200, 201), fav.text
        favBody = fav.json()
        assert "rows" not in favBody and "total" not in favBody and "result" not in favBody, favBody
        assert favBody["question"] == C.PROC_QUESTION and "filters" in favBody, favBody
        favId = favBody["id"]
        favOpen = await E.req(ac, "POST", f"{C.ANALYSIS_BASE}/favorites/{favId}/open", headers=hdr, label="row09.favorite-open")
        assert favOpen.status_code == 200, favOpen.text
        fo = favOpen.json()
        assert fo["drilldown"]["state"] == "READY" and fo["drilldown"]["total"] == 2, fo["drilldown"]
        assert float(fo["drilldown"]["summary"]["overdueQty"]) == 60.0

        export = await E.req(
            ac, "POST", f"{C.ANALYSIS_BASE}/exports", headers=hdr, label="row09.report-create",
            json={"title": "A 逾期分析报告", "question": C.PROC_QUESTION, "runId": runId, "format": "report", "filters": {}},
        )
        assert export.status_code in (200, 201), export.text
        exportBody = export.json()
        exportId = exportBody["id"]
        assert exportBody["format"] == "report"
        download1 = await E.req(ac, "GET", f"{C.ANALYSIS_BASE}/exports/{exportId}/download", headers=hdr, label="row09.report-download")
        assert download1.status_code == 200, download1.text
        downloadBody = download1.text
        assert len(downloadBody) > 20

        # 登出重登（新 Bearer）后：历史分析件可恢复，且仍可下钻
        token2 = await E.signToken(session, "d06-proc-a")
        hdr2 = E.bearer(token2)
        exportsList = await E.req(ac, "GET", f"{C.ANALYSIS_BASE}/exports", headers=hdr2, label="row09.report-list-after-login")
        assert exportsList.status_code == 200, exportsList.text
        listed = exportsList.json()
        items = listed.get("items") if isinstance(listed, dict) else listed
        assert any(int(x["id"]) == int(exportId) for x in items), listed
        download2 = await E.req(ac, "GET", f"{C.ANALYSIS_BASE}/exports/{exportId}/download", headers=hdr2, label="row09.report-download-after-login")
        assert download2.status_code == 200 and len(download2.text) > 20
        drillAfterLogin = await E.req(
            ac, "POST", f"{C.ANALYSIS_BASE}/drilldown", headers=hdr2, label="row09.drill-after-login",
            json={"runId": runId, "filters": {}},
        )
        assert drillAfterLogin.status_code == 200 and drillAfterLogin.json()["state"] == "READY" and drillAfterLogin.json()["total"] == 2

        C.writeRow(
            9, "L1.04", "R18-CH-L1-PROC",
            "数字下钻到 D1/D6 行键/规则/引用/runId；篡改目标 409；收藏只存定义；报告可恢复；历史恢复可下钻",
            result="通过",
            evidence={
                "appRun": {"runId": runId, "executionId": executionId, "ruleCode": run["result"].get("ruleCode"), "ruleVersion": run["result"].get("ruleVersion"), "ruleOverdueKeys": run["result"]["ruleEvaluation"]["overdueRowKeys"], "citations": [c.get("documentId") for c in run["result"].get("citations", [])]},
                "drilldown": {"state": dj["state"], "total": dj["total"], "rowKeys": sorted(drillRows), "overdueQty": dj["summary"]["overdueQty"], "analysisTarget": target},
                "tamper": {
                    "object": {"status": tamperObj.status_code, "code": tamperObj.json()["details"]["code"]},
                    "metric": {"status": tamperMetric.status_code, "code": tamperMetric.json()["details"]["code"]},
                    "filter": {"status": tamperFilter.status_code, "code": tamperFilter.json()["details"]["code"]},
                },
                "favorite": {"id": favId, "keys": sorted(favBody.keys()), "storesResult": False, "openTotal": fo["drilldown"]["total"], "openOverdueQty": fo["drilldown"]["summary"]["overdueQty"]},
                "report": {"id": exportId, "format": exportBody["format"], "downloadLen": len(downloadBody), "recoverableAfterRelogin": True, "downloadLenAfterRelogin": len(download2.text)},
                "historyRestoreDrilldownTotal": drillAfterLogin.json()["total"],
            },
            ids={"runId": runId, "executionId": executionId, "favoriteId": favId, "exportId": exportId},
        )
    finally:
        instanceService._today = originalToday
        os.environ["UNIFIED_SEMANTIC_QUERY_ENTRIES"] = ""
        E.clearCaches()


async def main() -> int:
    C.installFakeLlm()
    async with E.apiClient() as ac, E.dbSession() as session:
        await row04(ac, session)
        await row05(ac, session)
        await row06(ac, session)
        await row07(ac, session)
        await row08(ac, session)
        await row09(ac, session)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
