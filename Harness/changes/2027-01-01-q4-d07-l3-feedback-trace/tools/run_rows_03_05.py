"""Q4-D07 · 第 3/4/5 行（L3.02）：反馈 trace 回链、同对象异版本 / 人工确认、越权与缺失拒绝。

关键口径（不得手工修台账）：
- 真实错误用例已由第 1/2 行产出（真实 run/execution + 真实 feedback + 真实 case）；
- 真实质量问题由第 6 行的真实扫描产生（未直接插入 gov_quality_issue）；
- **复现缺陷 D-Q4D07-01**：`answer:<executionId>` 对象无任何生产产生链路（扫描只产
  wiki 结论 `answer:<pageId>#<claimId>`）⇒ trace 的 linkedIssues 为空、/data-quality
  找不到该执行的原对象/版本/规则，且 confirm-link 正向路径无对象可确认。
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import d07_env as E  # noqa: E402

OPS = "/api/v1/ops-feedback"
ISSUES = "/api/v1/governance/quality/issues"
SUMMARY = "/api/v1/governance/quality/summary"


async def _listAll(ac: Any, hdr: dict[str, str], path: str, **params: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    offset = 0
    while True:
        resp = await E.req(
            ac, "GET", path, headers=hdr, label="L3.02.issues.list", params={**params, "limit": 200, "offset": offset}
        )
        assert resp.status_code == 200, resp.text
        page = resp.json()
        out.extend(page)
        if len(page) < 200:
            break
        offset += 200
    return out


async def main() -> int:
    from sqlalchemy import select

    from app.domain.ai_application_models import AiApplicationRun
    from app.domain.gov_quality_models import GovQualityIssue, GovQualityIssueEvent

    chain = json.loads((E.EVIDENCE / "chain_identifiers.json").read_text(encoding="utf-8"))
    index = json.loads((E.EVIDENCE / "scan_issue_index.json").read_text(encoding="utf-8"))
    caseId = int(chain["caseId"])
    executionId = chain["executionId"]
    runId = chain["runId"]
    answerKey = f"answer:{executionId}"
    execVersion = f"exec:{executionId}"

    async with E.apiClient() as ac, E.dbSession() as session:
        tokens = {
            u: await E.signToken(session, u)
            for u in ("d07-ops", "d07-user-a", "d07-user-b", "d07-user-none")
        }
        ops = E.bearer(tokens["d07-ops"])
        userA = E.bearer(tokens["d07-user-a"])
        userB = E.bearer(tokens["d07-user-b"])
        userNone = E.bearer(tokens["d07-user-none"])

        # ================= 第 3 行 =================
        trace = await E.req(ac, "GET", f"{OPS}/cases/{caseId}/trace", headers=ops, label="L3.02.trace")
        assert trace.status_code == 200, trace.text
        tr = trace.json()
        ids = tr["identifiers"]
        assert tr["caseId"] == caseId
        assert ids["feedbackId"] == chain["feedbackId"], ids
        assert ids["executionId"] == executionId, ids
        assert ids["runId"] == runId, ids
        assert ids["sampleKey"] == executionId and ids["questionKey"] == executionId
        assert ids["answerObjectKey"] == answerKey
        runRow = (
            await session.execute(
                select(AiApplicationRun).where(AiApplicationRun.execution_id == executionId)
            )
        ).scalars().first()
        assert runRow is not None and runRow.run_id == runId, runRow

        backLink = tr["navigation"]["backLink"]
        assert backLink["protocolVersion"] == "gov01-quality-link/v1"
        assert backLink["objectKey"] == answerKey
        assert backLink["versionKey"] == execVersion
        assert backLink["executionId"] == executionId
        assert backLink["caseId"] == caseId
        assert backLink["path"].startswith("/data-quality?tab=governanceQuality&")
        for needle in (
            f"objectKey=answer%3A{executionId}",
            f"versionKey=exec%3A{executionId}",
            f"executionId={executionId}",
            f"caseId={caseId}",
        ):
            assert needle in backLink["path"], (needle, backLink["path"])

        # 从 /data-quality 找原对象/版本/规则 —— 真实扫描后台账里没有 answer:<exec> 问题
        filtered = await _listAll(ac, ops, ISSUES, objectKey=answerKey, versionKey=execVersion)
        filteredByObject = await _listAll(ac, ops, ISSUES, objectKey=answerKey)
        allIssues = await _listAll(ac, ops, ISSUES)
        answerIssues = [r for r in allIssues if r["objectKey"].startswith("answer:")]
        # 只存在 wiki 结论对象（answer:<pageId>#<claimId>），不存在 answer:<executionId>
        assert not any(r["objectKey"] == answerKey for r in allIssues)
        assert tr["linkedIssues"] == [], tr["linkedIssues"]
        assert filtered == [] and filteredByObject == []

        # 回链参数精确定位（在真实扫描问题上的正向对照）
        orphanKey = "class:D07-ORPHAN-BAD"
        exact = await _listAll(ac, ops, ISSUES, objectKey=orphanKey, versionKey="v1")
        assert exact and all(r["objectKey"] == orphanKey for r in exact), [r["objectKey"] for r in exact]
        wrongVersion = await _listAll(ac, ops, ISSUES, objectKey=orphanKey, versionKey="v2")
        assert wrongVersion == []
        orphanIssue = next(r for r in exact if r["ruleKey"] == "ONTOLOGY_ORPHAN")

        row3 = {
            "row": 3,
            "l3Id": "L3.02",
            "result": "失败",
            "failureDefect": "D-Q4D07-01",
            "failureSummary": "case→feedback→execution→run 关联通过；但 /data-quality 无 answer:<executionId> 问题（无生产产生链路）⇒ trace.linkedIssues 为空，case→issue 环节断裂",
            "trace": {
                "caseId": tr["caseId"],
                "state": tr["state"],
                "identifiers": ids,
                "linkedIssues": tr["linkedIssues"],
                "backLink": backLink,
            },
            "dataQualityLookup": {
                "objectKey": answerKey,
                "versionKey": execVersion,
                "reply": filtered,
                "replyByObjectKeyOnly": filteredByObject,
                "answerObjectIssuesInLedger": [
                    {"id": r["id"], "objectKey": r["objectKey"], "ruleKey": r["ruleKey"]}
                    for r in answerIssues
                ],
                "note": "扫描只产 wiki 结论对象 answer:<pageId>#<claimId>；无 answer:<executionId> 生产者",
            },
            "backLinkPrecisionControl": {
                "objectKey": orphanKey,
                "versionKey": "v1",
                "matchedIssueId": orphanIssue["id"],
                "wrongVersionResult": wrongVersion,
            },
        }
        E.writeEvidence("row_03_L3_02.json", row3)
        print(f"[row 03] FAIL(defect D-Q4D07-01) trace ok, linkedIssues={len(tr['linkedIssues'])}")

        # ================= 第 4 行 =================
        # 同对象另一版本问题：无真实产生链路（同一缺陷）。
        # 人工确认接口：负例（不可核不写）可真实执行；正向可核路径无对象可确认。
        confirmBase = f"{ISSUES}/{orphanIssue['id']}/confirm-link"
        nonAdmin = await E.req(
            ac, "POST", confirmBase, headers=userA, label="L3.02.confirm.non-admin", params={"caseId": caseId}
        )
        assert nonAdmin.status_code == 403, nonAdmin.text
        missingCaseId = await E.req(ac, "POST", confirmBase, headers=ops, label="L3.02.confirm.missing-caseId")
        assert missingCaseId.status_code == 422, missingCaseId.text
        noCase = await E.req(
            ac, "POST", confirmBase, headers=ops, label="L3.02.confirm.no-case", params={"caseId": 99999999}
        )
        assert noCase.status_code == 404, noCase.text
        execMismatch = await E.req(
            ac,
            "POST",
            confirmBase,
            headers=ops,
            label="L3.02.confirm.exec-mismatch",
            params={"caseId": caseId, "executionId": "00000000-0000-0000-0000-000000000000"},
        )
        assert execMismatch.status_code == 422, execMismatch.text
        # 非 answer 对象 / 版本不一致 ⇒ 422，不写证据、不写事件
        objectMismatch = await E.req(
            ac, "POST", confirmBase, headers=ops, label="L3.02.confirm.object-mismatch", params={"caseId": caseId}
        )
        assert objectMismatch.status_code == 422, objectMismatch.text
        assert (objectMismatch.json().get("details") or {}).get("code") == "LINK_OBJECT_MISMATCH", objectMismatch.text
        after = await session.get(GovQualityIssue, orphanIssue["id"])
        await session.refresh(after)
        events = (
            await session.execute(
                select(GovQualityIssueEvent).where(GovQualityIssueEvent.issue_id == orphanIssue["id"])
            )
        ).scalars().all()
        assert after.evidence is None or "executionId" not in after.evidence
        assert all(e.event_type != "REVIEWED" for e in events), [e.event_type for e in events]

        row4 = {
            "row": 4,
            "l3Id": "L3.02",
            "result": "失败",
            "failureDefect": "D-Q4D07-01",
            "failureSummary": "同对象另一版本问题与人工确认正向路径（可核才写 CONFIRMED）无真实 answer 对象问题可测；负例（403/404/422 + 零写入）通过",
            "negativeSamples": {
                "nonAdmin": nonAdmin.status_code,
                "missingCaseId": missingCaseId.status_code,
                "caseNotFound": noCase.status_code,
                "executionMismatch": execMismatch.status_code,
                "objectMismatch": objectMismatch.status_code,
                "objectMismatchCode": (objectMismatch.json().get("details") or {}).get("code"),
                "evidenceUnchanged": after.evidence is None or "executionId" not in after.evidence,
                "reviewEventsAdded": 0,
            },
            "sameObjectOtherVersion": {
                "expected": "POSSIBLE / versionMatch=false（未经人工确认不算 CONFIRMED）",
                "actual": "无法产生（无 answer:<executionId> 问题生产者）",
                "relatedDefect": "D-Q4D07-01",
            },
        }
        E.writeEvidence("row_04_L3_02.json", row4)
        print("[row 04] FAIL(defect D-Q4D07-01) negatives pass")

        # ================= 第 5 行 =================
        deniedTrace = await E.req(
            ac, "GET", f"{OPS}/cases/{caseId}/trace", headers=userA, label="L3.02.trace.non-admin"
        )
        assert deniedTrace.status_code == 403, deniedTrace.text
        for leak in (executionId, runId, str(caseId), "哪些订单逾期"):
            assert leak not in deniedTrace.text, (leak, deniedTrace.text)
        missingTrace = await E.req(
            ac, "GET", f"{OPS}/cases/99999999/trace", headers=ops, label="L3.02.trace.missing"
        )
        assert missingTrace.status_code == 404, missingTrace.text

        # 跨部门（user-b，org B）看不到 org A 问题
        userBList = await _listAll(ac, userB, ISSUES)
        userBSummary = await E.req(ac, "GET", SUMMARY, headers=userB, label="L3.02.summary.user-b")
        assert userBSummary.status_code == 200, userBSummary.text
        sb = userBSummary.json()
        assert all(r["owner"] == "B" for r in userBList), [r["owner"] for r in userBList]
        assert sb["totalVisible"] == len(userBList), (sb["totalVisible"], len(userBList))
        assert "totalAll" not in sb and "hiddenCount" not in sb
        crossFiltered = await _listAll(ac, userB, ISSUES, objectKey=orphanKey, versionKey="v1")
        assert crossFiltered == [], crossFiltered
        crossDetail = await E.req(
            ac, "GET", f"{ISSUES}/{orphanIssue['id']}", headers=userB, label="L3.02.detail.cross-dept"
        )
        assert crossDetail.status_code == 404, crossDetail.text
        for leak in (orphanKey, "本体类没有任何属性也没有任何关系（孤立对象）", '"versionKey"', "backLink", "v1"):
            assert leak not in crossDetail.text, (leak, crossDetail.text)

        # 无部门用户（user-none）⇒ 空集 / total 0 / 详情 404
        noneList = await _listAll(ac, userNone, ISSUES)
        noneSummary = await E.req(ac, "GET", SUMMARY, headers=userNone, label="L3.02.summary.user-none")
        assert noneList == []
        assert noneSummary.json()["totalVisible"] == 0
        noneDetail = await E.req(
            ac, "GET", f"{ISSUES}/{orphanIssue['id']}", headers=userNone, label="L3.02.detail.no-dept"
        )
        assert noneDetail.status_code == 404

        # 同部门（user-a，org A）可见 owner A 问题且可精确回链定位
        userAList = await _listAll(ac, userA, ISSUES)
        assert all(r["owner"] == "A" for r in userAList), sorted({r["owner"] for r in userAList})
        userADetail = await E.req(
            ac, "GET", f"{ISSUES}/{orphanIssue['id']}", headers=userA, label="L3.02.detail.owner-a"
        )
        assert userADetail.status_code == 200, userADetail.text
        dbody = userADetail.json()
        assert dbody["objectKey"] == orphanKey and dbody["versionKey"] == "v1"
        assert dbody["backLink"]["protocolVersion"] == "gov01-quality-link/v1"
        assert dbody["backLink"]["issueId"] == orphanIssue["id"]
        # 非 admin 不返回反馈回链（admin-only 面）
        assert dbody["feedbackLinks"] == []
        # 跨部门 owner B 问题对 user-a 404
        ownerBIssueId = index["ownerBIssueIds"][0] if index["ownerBIssueIds"] else None
        bHidden = None
        if ownerBIssueId is not None:
            bHidden = await E.req(
                ac, "GET", f"{ISSUES}/{ownerBIssueId}", headers=userA, label="L3.02.detail.owner-b-hidden"
            )
            assert bHidden.status_code == 404

        row5 = {
            "row": 5,
            "l3Id": "L3.02",
            "result": "通过",
            "negativeSamples": {
                "nonAdminTrace": {"status": deniedTrace.status_code, "leakedIdentifiers": False},
                "missingCaseTrace": {"status": missingTrace.status_code},
                "crossDeptFilteredList": {"status": 200, "body": crossFiltered},
                "crossDeptSummary": {"totalVisible": sb["totalVisible"], "visibleRows": len(userBList), "noTotalAll": True},
                "crossDeptDetail": {"status": crossDetail.status_code, "leaks": []},
                "noDeptUser": {"list": noneList, "totalVisible": 0, "detailStatus": noneDetail.status_code},
                "ownerBHiddenFromUserA": bHidden.status_code if bHidden else None,
            },
            "visibleControl": {
                "userA_visibleIssues": len(userAList),
                "userA_detailStatus": userADetail.status_code,
                "backLink": dbody["backLink"],
                "feedbackLinksForNonAdmin": dbody["feedbackLinks"],
            },
        }
        E.writeEvidence("row_05_L3_02.json", row5)
        print("[row 05] pass")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
