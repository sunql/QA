"""Q4-D06 · 行执行共享助手（常量 / 鉴权 / 三端请求 / 规则假模型 / 证据写盘）。"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import d06_env as E  # noqa: E402

BASE = "/api/v1/ai-applications"
ME_BASE = "/api/v1/me/ai-applications"
RULE_BASE = "/api/v1/business-rules"
DESIGNER = f"{BASE}/designer"
OPEN_BASE = "/api/v1/open/apps"
ANALYSIS_BASE = "/api/v1/chat-analysis"
PROC_APP = "procurement-readonly"
PROD_APP = "production-plan-attainment"
PROC_ROLE = "D06_PROC_VIEWER"
PROD_ROLE = "D06_PROD_VIEWER"
RULE_CODE = "PROCUREMENT_LINE_JUDGEMENT"
RULE_VERSION = 1
RULE_DIGEST = "d51192c962ff0bf04548f29f9983c2a2caf6fb35cdee786eb5d635261cedd2ef"
PROC_QUESTION = "哪些订单逾期？"
PROD_QUESTION = "计划达成率是多少？"
PROD_FILTERS: dict[str, Any] = {"period": "2026-12", "siteCode": "PLANT1", "unit": "件"}
ZERO_FILTERS: dict[str, Any] = {"period": "2026-10", "siteCode": "PLANT1", "unit": "件"}
CROSS_FILTERS: dict[str, Any] = {"period": "2026-11", "siteCode": "PLANT1", "unit": "件"}
OTHER_UNIT_FILTERS: dict[str, Any] = {"period": "2026-12", "siteCode": "PLANT1", "unit": "箱"}
A_ORG_FILTERS: dict[str, Any] = {"organizationCodes": ["A"]}
AB_ORG_FILTERS: dict[str, Any] = {"organizationCodes": ["A", "B"]}
SUPPLIER_JIA_FILTERS: dict[str, Any] = {"organizationCodes": ["A"], "supplierKeys": ["甲"]}
TRUTH_DATE = "2026-12-14"


def installFakeLlm() -> Any:
    """进程内确定性替身模型（不触达外部 API ⇒ 零外发）。"""
    import app.services.ai_application_answer as answerModule
    from app.infrastructure.llm.base_client import LlmResponse

    class Fake:
        calls = 0

        async def complete(self, messages: Any, **kwargs: Any) -> Any:
            Fake.calls += 1
            return LlmResponse(
                content="依据当前授权范围与知识快照条款生成的只读结论（本地替身模型，零外发）。",
                modelName="d06-chat",
                promptTokens=120,
                completionTokens=30,
                totalTokens=150,
            )

    fake = Fake()
    answerModule.createClient = lambda config: fake  # type: ignore[assignment]
    return fake


async def tokensFor(session: Any, usernames: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for username in usernames:
        out[username] = await E.signToken(session, username)
    return out


async def adminDetail(ac: Any, appKey: str, headers: dict[str, str] | None = None) -> dict[str, Any]:
    resp = await E.req(
        ac, "GET", f"{BASE}/{appKey}", headers=headers or E.stub("admin"), label=f"detail.{appKey}"
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


async def internalQuery(
    ac: Any,
    token: str,
    appKey: str,
    question: str,
    *,
    filters: dict[str, Any] | None = None,
    parameters: dict[str, Any] | None = None,
    sessionId: str | None = None,
    label: str = "",
) -> tuple[Any, Any]:
    """界面端/内部入口：GET resolve → POST sessions（缺省）→ POST query。"""
    hdr = E.bearer(token)
    resolve = await E.req(ac, "GET", f"{BASE}/{appKey}/resolve", headers=hdr, label=f"{label}.resolve")
    payload: dict[str, Any] = {
        "question": question,
        "filters": filters or {},
        "parameters": parameters or {},
    }
    if sessionId is None:
        created = await E.req(ac, "POST", f"{BASE}/{appKey}/sessions", headers=hdr, label=f"{label}.session")
        if created.status_code != 201:
            return resolve, created
        sessionId = created.json()["sessionId"]
    payload["sessionId"] = sessionId
    query = await E.req(ac, "POST", f"{BASE}/{appKey}/query", headers=hdr, label=f"{label}.query", json=payload)
    return resolve, query


def factsSummary(payload: dict[str, Any]) -> dict[str, Any]:
    """从任一端的响应里抽出可比对事实/标识。"""
    facts = payload.get("facts")
    if facts is None:
        result = payload.get("result") or {}
        facts = [
            {
                "rowKey": row.get("rowKey"),
                "metric": "OVERDUE_OPEN_QTY",
                "value": row.get("openQty"),
                "unit": row.get("unit"),
            }
            for row in (result.get("rows") or [])
        ]
        if not facts and result.get("kind") == "RATIO_AGGREGATE":
            facts = [
                {
                    "rowKey": "aggregate:" + ",".join(result.get("evidenceRows") or []),
                    "metric": result.get("metricCode"),
                    "value": result.get("value"),
                    "unit": "%",
                }
            ]
    normalized = sorted(
        (
            str(f.get("rowKey")),
            str(f.get("metric") or ""),
            str(f.get("value")),
            str(f.get("unit") or ""),
        )
        for f in facts
    )
    return {
        "facts": [list(item) for item in normalized],
        "runId": payload.get("runId"),
        "executionId": payload.get("executionId"),
        "appVersion": str(payload.get("appVersion") or payload.get("versionNo") or ""),
        "manifestDigest": payload.get("manifestDigest"),
    }


def writeRow(
    num: int,
    l1id: str,
    caseId: str,
    title: str,
    *,
    result: str,
    evidence: dict[str, Any],
    ids: dict[str, Any] | None = None,
    note: str | None = None,
) -> None:
    payload = {
        "row": num,
        "l1Id": l1id,
        "caseId": caseId,
        "title": title,
        "result": result,
        "ids": ids or {},
        "evidence": evidence,
        "note": note,
    }
    E.writeEvidence(f"row_{num:02d}_{l1id.replace('.', '_')}.json", payload)
    print(f"[row {num:02d}] {l1id} {caseId} -> {result}")


def dump(obj: Any, limit: int = 1500) -> str:
    raw = json.dumps(obj, ensure_ascii=False, default=str)
    return raw if len(raw) <= limit else raw[:limit] + "…"
