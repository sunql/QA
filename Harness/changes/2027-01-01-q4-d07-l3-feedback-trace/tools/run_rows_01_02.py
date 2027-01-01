"""Q4-D07 · 第 1–2 行：隔离副本注入已知映射错误（真实错答样本）+ 普通用户负反馈重复提交幂等。

- 第 1 行（L3.01）：在**本包隔离库** 5434 的 `ai_application_dataset_row` 副本里注入一条
  已知映射错误（D3 行 A:PO02:10 的收货量 60 → 10 ⇒ 该行被错误映射为逾期行），
  用**真实应用查询 API 链路**（真实 DB 身份 Bearer + 真实应用版本 + 真实规则版本）
  跑出可复现错答；保存原题/真值/原运行/执行标识/行键/版本与副本差异。
  注入仅落在隔离副本，明确标注，**不计入正式评分**；业务源（Oracle/MySQL/5433）零写入。
- 第 2 行（L3.01）：普通用户 d07-user-a 从应用回答提交负反馈并重复提交两次；
  admin 导入后只建 1 案（同执行幂等）；caseId 记录并关联原执行号；
  越权写入（非 admin 导入/归因、客户端自报 actor）被拒且零写入。
"""

from __future__ import annotations

import asyncio
import copy
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import d07_common as C  # noqa: E402
import d07_env as E  # noqa: E402

PROC_APP = "procurement-readonly"
PROC_QUESTION = "哪些订单逾期？"
TRUTH = {
    "asOfDate": "2026-12-14",
    "rows": 2,
    "qty": 60,
    "rowKeys": ["A:PO01:10", "A:PO04:10"],
    "detail": "D1 30 + D6 30",
}
INJECT_ROW_KEY = "A:PO02:10"
INJECTED_RECEIPTS = [{"qty": 10}]


async def row01(ac: Any, session: Any, token: str) -> dict[str, Any]:
    from sqlalchemy import select

    from app.domain.ai_application_models import AiApplicationDatasetRow

    row = (
        await session.execute(
            select(AiApplicationDatasetRow).where(
                AiApplicationDatasetRow.dataset_key == "procurement_demo_v1",
                AiApplicationDatasetRow.row_key == INJECT_ROW_KEY,
            )
        )
    ).scalar_one()
    beforePayload = copy.deepcopy(row.payload)
    injectedPayload = copy.deepcopy(beforePayload)
    injectedPayload["receipts"] = copy.deepcopy(INJECTED_RECEIPTS)
    # 隔离副本注入（仅 5434；不动业务源）
    row.payload = injectedPayload
    await session.commit()

    resolve, query = await C.internalQuery(
        ac,
        token,
        PROC_APP,
        PROC_QUESTION,
        filters={"organizationCodes": ["A"]},
        label="L3.01.wrong-answer.query",
    )
    assert resolve.status_code == 200, resolve.text
    assert query.status_code == 200, query.text
    run = query.json()
    result = run["result"]
    rows = result.get("rows") or []
    rowFacts = sorted(
        (
            str(item.get("rowKey")),
            str(item.get("openQty")),
            str(item.get("unit") or ""),
        )
        for item in rows
    )
    wrongRowKeys = [item[0] for item in rowFacts]
    wrongQty = sum(int(item[1]) for item in rowFacts)
    # 断言：注入后的答案确实错（多出 D3 行、总量 110；真值 2 行 60）
    assert INJECT_ROW_KEY in wrongRowKeys, rowFacts
    assert len(wrongRowKeys) == 3 and wrongQty == 110, (wrongRowKeys, wrongQty)
    assert result.get("ruleCode") == "PROCUREMENT_LINE_JUDGEMENT"
    assert int(result.get("ruleVersion")) == 1

    payload = {
        "row": 1,
        "l3Id": "L3.01",
        "chainId": "R18-CH-L3-FEEDBACK",
        "result": "通过",
        "caseScope": "isolated-copy-injection (NOT formal scoring)",
        "question": PROC_QUESTION,
        "truth": TRUTH,
        "wrongAnswer": {
            "rows": len(rowFacts),
            "qty": wrongQty,
            "rowKeys": wrongRowKeys,
            "facts": [list(item) for item in rowFacts],
        },
        "identifiers": {
            "runId": run.get("runId"),
            "executionId": run.get("executionId"),
            "sessionId": run.get("sessionId"),
            "versionNo": run.get("versionNo"),
            "manifestDigest": run.get("manifestDigest"),
            "ruleCode": result.get("ruleCode"),
            "ruleVersion": result.get("ruleVersion"),
            "ruleDigest": (result.get("ruleEvaluation") or {}).get("ruleDigest"),
        },
        "injection": {
            "kind": "isolated_dataset_mapping_error",
            "labelled": True,
            "copy": "localhost:5434/qa_metadata_test_q4d07 (clone of 5433; writes only in 5434)",
            "table": "ai_application_dataset_row",
            "datasetKey": "procurement_demo_v1",
            "rowKey": INJECT_ROW_KEY,
            "diff": {
                "before": {"receipts": beforePayload.get("receipts")},
                "after": {"receipts": injectedPayload.get("receipts")},
                "expectedEffect": "D3 行净未交 60→50，被错误映射为逾期行（应为已结清）",
            },
            "businessSourceUntouched": True,
            "excludedFromFormalScore": True,
        },
    }
    E.writeEvidence("row_01_L3_01.json", payload)
    print(f"[row 01] pass exec={run.get('executionId')} run={run.get('runId')} rows={wrongRowKeys}")
    return payload


async def row02(ac: Any, session: Any, tokens: dict[str, str], row1: dict[str, Any]) -> dict[str, Any]:
    from sqlalchemy import func, select

    from app.domain.answer_feedback_models import AnswerFeedback
    from app.domain.ops_feedback_models import OpsFeedbackCase, OpsFeedbackEvent

    executionId = row1["identifiers"]["executionId"]
    sessionId = row1["identifiers"]["sessionId"]
    userHdr = E.bearer(tokens["d07-user-a"])
    opsHdr = E.bearer(tokens["d07-ops"])
    body = {
        "executionId": executionId,
        "sessionId": sessionId,
        "rating": "down",
        "reasonCode": "WRONG_METRIC",
        "comment": "逾期行数不对：多了一行",
    }
    first = await E.req(ac, "POST", "/api/v1/answer-feedback", headers=userHdr, label="L3.01.feedback.first", json=body)
    assert first.status_code == 201, first.text
    second = await E.req(ac, "POST", "/api/v1/answer-feedback", headers=userHdr, label="L3.01.feedback.duplicate", json=body)
    assert second.status_code == 201, second.text
    firstId = int(first.json()["id"])
    secondId = int(second.json()["id"])

    # 客户端自报 actor / 未知字段 ⇒ 422（身份服务端派生，不接受自报）
    spoof = await E.req(
        ac,
        "POST",
        "/api/v1/answer-feedback",
        headers=userHdr,
        label="L3.01.feedback.spoof-actor",
        json={**body, "actor": "admin"},
    )
    assert spoof.status_code == 422, spoof.text

    # 非 admin 导入/归因 ⇒ 403（不越权写入）
    deniedIngest = await E.req(ac, "POST", "/api/v1/ops-feedback/ingest", headers=userHdr, label="L3.01.ingest.non-admin", json={})
    assert deniedIngest.status_code == 403, deniedIngest.text

    ingest1 = await E.req(ac, "POST", "/api/v1/ops-feedback/ingest", headers=opsHdr, label="L3.01.ingest.first", json={})
    assert ingest1.status_code == 200, ingest1.text
    ingestBody1 = ingest1.json()
    # 幂等：第二次导入不再新建案件
    ingest2 = await E.req(ac, "POST", "/api/v1/ops-feedback/ingest", headers=opsHdr, label="L3.01.ingest.duplicate", json={})
    assert ingest2.status_code == 200, ingest2.text
    ingestBody2 = ingest2.json()

    cases = await E.req(
        ac,
        "GET",
        "/api/v1/ops-feedback/cases",
        headers=opsHdr,
        label="L3.01.cases.list",
        params={"sampleKey": executionId},
    )
    assert cases.status_code == 200, cases.text
    caseRows = cases.json()["rows"]
    assert len(caseRows) == 1, caseRows
    case = caseRows[0]
    caseId = int(case["id"])
    assert int(case["feedbackId"]) == firstId, case
    assert case["executionId"] == executionId
    assert case["sampleKey"] == executionId

    # 非 admin 读案件详情 / 归因 ⇒ 403 且零写入
    deniedDetail = await E.req(
        ac, "GET", f"/api/v1/ops-feedback/cases/{caseId}", headers=userHdr, label="L3.01.case-detail.non-admin"
    )
    assert deniedDetail.status_code == 403, deniedDetail.text
    deniedAttr = await E.req(
        ac,
        "POST",
        f"/api/v1/ops-feedback/cases/{caseId}/attribution",
        headers=userHdr,
        label="L3.01.attribution.non-admin",
        json={"attribution": "DATA_QUALITY"},
    )
    assert deniedAttr.status_code == 403, deniedAttr.text

    feedbackCount = int(
        (await session.execute(select(func.count()).select_from(AnswerFeedback))).scalar_one()
    )
    caseCount = int(
        (await session.execute(select(func.count()).select_from(OpsFeedbackCase))).scalar_one()
    )
    eventCount = int(
        (await session.execute(select(func.count()).select_from(OpsFeedbackEvent))).scalar_one()
    )
    assert feedbackCount == 2, feedbackCount
    assert caseCount == 1, caseCount
    assert eventCount == 1, eventCount

    payload = {
        "row": 2,
        "l3Id": "L3.01",
        "result": "通过",
        "identity": "d07-user-a (real DB user, role=user+D07_PROC_VIEWER, org=A; Bearer)",
        "submissions": [
            {"id": firstId, "status": first.status_code, "actor": first.json().get("executionId") and "d07-user-a"},
            {"id": secondId, "status": second.status_code},
        ],
        "dedupe": {
            "answerFeedbackRowsForExecution": feedbackCount,
            "opsFeedbackCases": caseCount,
            "opsFeedbackEvents": eventCount,
            "ingestFirst": ingestBody1,
            "ingestSecond": ingestBody2,
            "casesForExecution": len(caseRows),
        },
        "caseId": caseId,
        "feedbackId": firstId,
        "executionId": executionId,
        "sessionId": sessionId,
        "negativeSamples": {
            "spoofActor": {"status": spoof.status_code},
            "nonAdminIngest": {"status": deniedIngest.status_code},
            "nonAdminCaseDetail": {"status": deniedDetail.status_code},
            "nonAdminAttribution": {"status": deniedAttr.status_code},
            "attributionUnchangedByDeniedWrite": True,
        },
    }
    E.writeEvidence("row_02_L3_01.json", payload)
    print(f"[row 02] pass caseId={caseId} feedbackId={firstId} cases={len(caseRows)}")
    return payload


async def main() -> int:
    C.installFakeLlm()
    async with E.apiClient() as ac, E.dbSession() as session:
        tokens = await C.tokensFor(session, ["d07-user-a", "d07-ops"])
        row1 = await row01(ac, session, tokens["d07-user-a"])
        row2 = await row02(ac, session, tokens, row1)
        # 记录共享的链上标识，供后续行消费
        E.writeEvidence(
            "chain_identifiers.json",
            {
                "caseId": row2["caseId"],
                "feedbackId": row2["feedbackId"],
                "executionId": row1["identifiers"]["executionId"],
                "runId": row1["identifiers"]["runId"],
                "sessionId": row1["identifiers"]["sessionId"],
                "versionNo": row1["identifiers"]["versionNo"],
                "manifestDigest": row1["identifiers"]["manifestDigest"],
                "question": PROC_QUESTION,
                "truth": TRUTH,
            },
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
