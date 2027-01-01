"""Q4-D06 · 第 2–3 行：L1.02 并发修订 / 旧批准失效 / 灰度与撤灰。"""

from __future__ import annotations

import asyncio
import copy
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import d06_common as C  # noqa: E402
import d06_env as E  # noqa: E402
from provision_apps import procSelections  # noqa: E402


async def _createRuleVersion(ac: Any, definition: dict[str, Any], *, approveBy: str, publishBy: str, effectiveFrom: date | None = None, effectiveTo: date | None = None) -> dict[str, Any]:
    created = await E.req(
        ac, "POST", C.RULE_BASE, headers=E.stub("admin"), label=f"rule.create.{definition['code']}", json={"definition": definition}
    )
    assert created.status_code == 201, created.text
    code = definition["code"]
    approved = await E.req(ac, "POST", f"{C.RULE_BASE}/{code}/approve", headers=E.stub(approveBy), label=f"rule.approve.{code}")
    assert approved.status_code == 200, approved.text
    published = await E.req(
        ac,
        "POST",
        f"{C.RULE_BASE}/{code}/publish",
        headers=E.stub(publishBy),
        label=f"rule.publish.{code}",
        json={
            "effectiveFrom": effectiveFrom.isoformat() if effectiveFrom else None,
            "effectiveTo": effectiveTo.isoformat() if effectiveTo else None,
        },
    )
    assert published.status_code == 200, published.text
    return published.json()


async def row02(ac: Any, session: Any) -> None:
    from app.domain.ai_application_models import AiApplicationEvalReport
    from app.services.business_rule.procurement_rules import PROCUREMENT_RULE_TEMPLATE
    from sqlalchemy import func, select

    from app.domain.ai_application_models import AiApplicationVersion
    from app.domain.models import AuditOutbox

    tokens = await C.tokensFor(session, ["admin", "smoke4a_admin", "d06-proc-a"])
    adminHdr = E.bearer(tokens["admin"])
    admin2Hdr = E.bearer(tokens["smoke4a_admin"])
    ev: dict[str, Any] = {}

    async def countVersions(appKey: str) -> int:
        resp = await E.req(ac, "GET", f"{C.BASE}/{appKey}", headers=adminHdr, label=f"row02.detail.{appKey}")
        return len(resp.json().get("versions") or [])

    async def auditCount() -> int:
        return int((await session.execute(select(func.count()).select_from(AuditOutbox))).scalar_one())

    # ── A. 两管理员基于同一修订并发发布：只成功一次 ────────────────────────
    detail = await C.adminDetail(ac, C.PROC_APP, adminHdr)
    revision = int(detail["revision"])
    selA = procSelections()
    selA["promptTemplateId"] = "d06-conc-a"
    selA["promptContent"] = selA["promptContent"] + "（并发修订 A）"
    selB = procSelections()
    selB["promptTemplateId"] = "d06-conc-b"
    selB["promptContent"] = selB["promptContent"] + "（并发修订 B）"
    draftA = await E.req(ac, "POST", f"{C.DESIGNER}/drafts", headers=adminHdr, label="row02.draftA", json={"appKey": C.PROC_APP, "selections": selA})
    draftB = await E.req(ac, "POST", f"{C.DESIGNER}/drafts", headers=admin2Hdr, label="row02.draftB", json={"appKey": C.PROC_APP, "selections": selB})
    assert draftA.status_code == 201, draftA.text
    assert draftB.status_code == 201, draftB.text
    versionA = int(draftA.json()["versionNo"])
    versionB = int(draftB.json()["versionNo"])
    assert versionA != versionB
    for versionNo in (versionA, versionB):
        validated = await E.req(ac, "POST", f"{C.BASE}/{C.PROC_APP}/versions/{versionNo}/validate", headers=adminHdr, label="row02.validate")
        assert validated.status_code == 200 and validated.json()["valid"] is True, validated.text
    auditBefore = await auditCount()
    first, second = await asyncio.gather(
        E.req(ac, "POST", f"{C.BASE}/{C.PROC_APP}/versions/{versionA}/publish", headers=adminHdr, label="row02.publishA", json={"expectedRevision": revision}),
        E.req(ac, "POST", f"{C.BASE}/{C.PROC_APP}/versions/{versionB}/publish", headers=admin2Hdr, label="row02.publishB", json={"expectedRevision": revision}),
    )
    codes = sorted([first.status_code, second.status_code])
    assert codes == [200, 409], (first.text, second.text)
    winner = versionA if first.status_code == 200 else versionB
    loser = versionB if winner == versionA else versionA
    after = await C.adminDetail(ac, C.PROC_APP, adminHdr)
    assert int(after["activeVersionNo"]) == winner, after.get("activeVersionNo")
    assert int(after["revision"]) == revision + 1, (detail.get("revision"), after.get("revision"))
    assert await auditCount() == auditBefore + 1
    loserRow = next(v for v in after["versions"] if int(v["versionNo"]) == loser)
    assert loserRow["status"] == "VALIDATED", loserRow
    # 冲突方零写入：用旧修订再发布 ⇒ 409
    stalePublish = await E.req(
        ac, "POST", f"{C.BASE}/{C.PROC_APP}/versions/{loser}/publish", headers=admin2Hdr, label="row02.publish-stale", json={"expectedRevision": revision}
    )
    assert stalePublish.status_code == 409, stalePublish.text
    ev["concurrentPublish"] = {
        "revisionBefore": revision,
        "versionA": versionA,
        "versionB": versionB,
        "statuses": [first.status_code, second.status_code],
        "winner": winner,
        "loser": loser,
        "activeVersionNo": after["activeVersionNo"],
        "revisionAfter": after["revision"],
        "auditDelta": 1,
        "loserStatus": loserRow["status"],
        "stalePublishStatus": stalePublish.status_code,
    }
    # 回退到稳定 v1（并发演练清理；保留历史）
    rollback = await E.req(
        ac,
        "POST",
        f"{C.BASE}/{C.PROC_APP}/rollback",
        headers=adminHdr,
        label="row02.rollback-to-v1",
        json={"targetVersionNo": 1, "expectedRevision": int(after["revision"])},
    )
    assert rollback.status_code == 200, rollback.text
    assert int(rollback.json()["activeVersionNo"]) == 1
    ev["rollbackToStable"] = {"status": 200, "activeVersionNo": 1, "versionCount": len(rollback.json().get("versions") or [])}

    # ── B. 修改规则后沿用旧评测 ⇒ 旧批准失效 ─────────────────────────────
    copyDef = copy.deepcopy(PROCUREMENT_RULE_TEMPLATE)
    copyDef["code"] = "Q4D06_RULE_COPY"
    copyDef["name"] = "D06 评测绑定规则副本"
    ruleV1 = await _createRuleVersion(
        ac, copyDef, approveBy="smoke4a_admin", publishBy="admin",
        effectiveFrom=date(2027, 1, 1), effectiveTo=date(2027, 12, 31),
    )
    assert int(ruleV1["version"]) == 1 and ruleV1["status"] == "PUBLISHED", ruleV1
    selCopy = procSelections()
    selCopy["ruleCode"] = "Q4D06_RULE_COPY"
    selCopy["ruleVersion"] = 1
    previewV1 = await E.req(ac, "POST", f"{C.DESIGNER}/preview", headers=adminHdr, label="row02.preview-copy-v1", json={"appKey": C.PROC_APP, "selections": selCopy})
    assert previewV1.status_code == 200 and previewV1.json()["validation"]["valid"] is True, previewV1.text
    digestV1 = previewV1.json()["candidateDigest"]
    session.add(
        AiApplicationEvalReport(
            report_id="EVAL-D06-RULE-V1",
            candidate_digest=digestV1,
            status="APPROVED",
            sample_count=7,
            approved_count=7,
            note="D06 隔离评测报告（旧批准）",
            created_by="d06",
        )
    )
    await session.commit()
    selWithEval = dict(selCopy)
    selWithEval["evaluationReportId"] = "EVAL-D06-RULE-V1"
    previewApproved = await E.req(ac, "POST", f"{C.DESIGNER}/preview", headers=adminHdr, label="row02.preview-with-eval", json={"appKey": C.PROC_APP, "selections": selWithEval})
    assert previewApproved.status_code == 200 and previewApproved.json()["validation"]["valid"] is True, previewApproved.text
    # 修改规则：下线 v1 并发布 v2（同 code 新版本）后沿用旧评测
    copyDefV2 = copy.deepcopy(copyDef)
    copyDefV2["description"] = str(copyDefV2.get("description") or "") + "（v2 修改：换行说明）"
    createdV2 = await E.req(
        ac, "POST", C.RULE_BASE, headers=E.stub("admin"), label="row02.create-rule-copy-v2", json={"definition": copyDefV2}
    )
    assert createdV2.status_code == 201, createdV2.text
    approvedV2 = await E.req(ac, "POST", f"{C.RULE_BASE}/Q4D06_RULE_COPY/approve", headers=E.stub("smoke4a_admin"), label="row02.approve-rule-copy-v2")
    assert approvedV2.status_code == 200, approvedV2.text
    retiredV1 = await E.req(ac, "POST", f"{C.RULE_BASE}/Q4D06_RULE_COPY/retire", headers=E.stub("admin"), label="row02.retire-rule-copy-v1")
    assert retiredV1.status_code == 200, retiredV1.text
    publishedV2 = await E.req(
        ac, "POST", f"{C.RULE_BASE}/Q4D06_RULE_COPY/publish", headers=E.stub("admin"), label="row02.publish-rule-copy-v2",
        json={"effectiveFrom": date(2027, 1, 1).isoformat(), "effectiveTo": date(2027, 12, 31).isoformat()},
    )
    assert publishedV2.status_code == 200, publishedV2.text
    ruleV2 = publishedV2.json()
    assert int(ruleV2["version"]) == 2 and ruleV2["status"] == "PUBLISHED", ruleV2
    # v2 本身配置合法（不带旧评测时通过）
    selV2NoEval = dict(selCopy)
    selV2NoEval["ruleVersion"] = 2
    previewV2Clean = await E.req(ac, "POST", f"{C.DESIGNER}/preview", headers=adminHdr, label="row02.preview-v2-clean", json={"appKey": C.PROC_APP, "selections": selV2NoEval})
    assert previewV2Clean.status_code == 200 and previewV2Clean.json()["validation"]["valid"] is True, previewV2Clean.text
    selV2 = dict(selWithEval)
    selV2["ruleVersion"] = 2
    previewV2 = await E.req(ac, "POST", f"{C.DESIGNER}/preview", headers=adminHdr, label="row02.preview-v2-old-eval", json={"appKey": C.PROC_APP, "selections": selV2})
    assert previewV2.status_code == 200, previewV2.text
    pv2 = previewV2.json()
    reasons = {(e["field"], e["reason"]) for e in pv2["validation"]["errors"]}
    assert pv2["validation"]["valid"] is False
    assert ("evaluationReports.items[0].reportId", "EVAL_REPORT_CANDIDATE_MISMATCH") in reasons, pv2["validation"]["errors"]
    revBefore = int((await C.adminDetail(ac, C.PROC_APP, adminHdr))["revision"])
    activeBefore = (await C.adminDetail(ac, C.PROC_APP, adminHdr)).get("activeVersionNo")
    saveStaleEval = await E.req(ac, "POST", f"{C.DESIGNER}/drafts", headers=adminHdr, label="row02.save-v2-old-eval", json={"appKey": C.PROC_APP, "selections": selV2})
    # 草稿可落（草稿过程态允许待审），但校验不得通过、发布必须被拦、活动版本不得改变
    assert saveStaleEval.status_code in (200, 201), saveStaleEval.text
    staleDraftNo = int(saveStaleEval.json()["versionNo"])
    staleVal = await E.req(ac, "POST", f"{C.BASE}/{C.PROC_APP}/versions/{staleDraftNo}/validate", headers=adminHdr, label="row02.validate-v2-old-eval")
    assert staleVal.status_code == 200 and staleVal.json()["valid"] is False, staleVal.text
    staleReasons = {(e["field"], e["reason"]) for e in staleVal.json()["errors"]}
    assert ("evaluationReports.items[0].reportId", "EVAL_REPORT_CANDIDATE_MISMATCH") in staleReasons, staleVal.json()
    stalePub = await E.req(
        ac, "POST", f"{C.BASE}/{C.PROC_APP}/versions/{staleDraftNo}/publish", headers=adminHdr,
        label="row02.publish-v2-old-eval", json={"expectedRevision": revBefore},
    )
    assert stalePub.status_code in (409, 422), stalePub.text
    assert "VERSION_NOT_VALIDATED" in stalePub.text or "EVAL_REPORT_CANDIDATE_MISMATCH" in stalePub.text, stalePub.text
    afterEval = await C.adminDetail(ac, C.PROC_APP, adminHdr)
    assert int(afterEval["revision"]) == revBefore and afterEval.get("activeVersionNo") == activeBefore
    ev["oldEvalInvalidated"] = {
        "ruleCopyV1": {"version": ruleV1["version"], "digest": ruleV1["digest"]},
        "ruleCopyV2": {"version": ruleV2["version"], "digest": ruleV2["digest"]},
        "ruleV1Retired": True,
        "previewV2WithoutOldEvalValid": previewV2Clean.json()["validation"]["valid"],
        "candidateDigestV1": digestV1,
        "candidateDigestV2": pv2["candidateDigest"],
        "approvedWithOldEvalValid": previewApproved.json()["validation"]["valid"],
        "afterRuleChangeValid": pv2["validation"]["valid"],
        "previewErrors": pv2["validation"]["errors"],
        "draftSavedVersionNo": staleDraftNo,
        "validateValid": staleVal.json()["valid"],
        "validateErrors": staleVal.json()["errors"],
        "publishStatus": stalePub.status_code,
        "publishBody": stalePub.text[:400],
        "activeVersionUnchanged": afterEval.get("activeVersionNo") == activeBefore,
        "revisionUnchanged": int(afterEval["revision"]) == revBefore,
    }

    # ── C. 非法 / 过期修订被拒 409/422 且零写入 ─────────────────────────
    selBadVer = procSelections()
    selBadVer["ruleVersion"] = 99
    versionsBeforeBad = await countVersions(C.PROC_APP)
    badVer = await E.req(ac, "POST", f"{C.DESIGNER}/preview", headers=adminHdr, label="row02.preview-bad-rule-version", json={"appKey": C.PROC_APP, "selections": selBadVer})
    assert badVer.status_code == 422, badVer.text
    badDraft = await E.req(ac, "POST", f"{C.DESIGNER}/drafts", headers=adminHdr, label="row02.save-bad-rule-version", json={"appKey": C.PROC_APP, "selections": selBadVer})
    assert badDraft.status_code == 422, badDraft.text
    assert await countVersions(C.PROC_APP) == versionsBeforeBad
    expiredDef = copy.deepcopy(PROCUREMENT_RULE_TEMPLATE)
    expiredDef["code"] = "Q4D06_EXPIRED_RULE"
    expiredDef["name"] = "D06 过期规则负例"
    today = date.today()
    expired = await _createRuleVersion(
        ac, expiredDef, approveBy="smoke4a_admin", publishBy="admin",
        effectiveFrom=today - timedelta(days=30), effectiveTo=today - timedelta(days=10),
    )
    assert expired["status"] == "PUBLISHED", expired
    catalog = await E.req(ac, "GET", f"{C.DESIGNER}/catalog", headers=adminHdr, label="row02.catalog-expired")
    expiredItem = next((r for r in catalog.json()["rules"] if r["code"] == "Q4D06_EXPIRED_RULE"), None)
    assert expiredItem is not None and expiredItem["expired"] is True, expiredItem
    selExpired = procSelections()
    selExpired["ruleCode"] = "Q4D06_EXPIRED_RULE"
    selExpired["ruleVersion"] = 1
    expPreview = await E.req(ac, "POST", f"{C.DESIGNER}/preview", headers=adminHdr, label="row02.preview-expired-rule", json={"appKey": C.PROC_APP, "selections": selExpired})
    assert expPreview.status_code == 422, expPreview.text
    assert "RULE_EXPIRED" in expPreview.text
    envExpDraft = await E.req(ac, "POST", f"{C.DESIGNER}/drafts", headers=adminHdr, label="row02.save-expired-rule", json={"appKey": C.PROC_APP, "selections": selExpired})
    assert envExpDraft.status_code == 422, envExpDraft.text
    assert "RULE_EXPIRED" in envExpDraft.text
    assert await countVersions(C.PROC_APP) == versionsBeforeBad
    # 过期修订：PUT 旧修订 ⇒ 409 零写入
    cur = await C.adminDetail(ac, C.PROC_APP, adminHdr)
    staleUpdate = await E.req(
        ac, "PUT", f"{C.BASE}/{C.PROC_APP}", headers=adminHdr, label="row02.update-stale-revision",
        json={"name": cur["name"], "expectedRevision": int(cur["revision"]) - 1},
    )
    assert staleUpdate.status_code == 409, staleUpdate.text
    curAfter = await C.adminDetail(ac, C.PROC_APP, adminHdr)
    assert curAfter["revision"] == cur["revision"] and curAfter["name"] == cur["name"]
    ev["illegalAndExpired"] = {
        "badRuleVersionPreview": {"status": badVer.status_code, "body": badVer.text[:400]},
        "expiredRule": {"catalogExpired": expiredItem["expired"], "previewStatus": expPreview.status_code, "body": expPreview.text[:400]},
        "staleUpdate": {"status": staleUpdate.status_code, "revisionUnchanged": curAfter["revision"] == cur["revision"]},
    }
    C.writeRow(
        2, "L1.02", "R18-CH-L1-PROC",
        "两管理员并发只成功一次；改规则后旧评测失效；非法/过期修订 409/422 零写入",
        result="通过",
        evidence=ev,
        ids={
            "appKey": C.PROC_APP,
            "versions": [versionA, versionB],
            "winner": winner,
            "loser": loser,
            "evalReport": "EVAL-D06-RULE-V1",
            "copyRule": {"code": "Q4D06_RULE_COPY", "v1": ruleV1["digest"], "v2": ruleV2["digest"]},
        },
    )


async def row03(ac: Any, session: Any) -> None:
    tokens = await C.tokensFor(session, ["admin", "d06-proc-gray", "d06-proc-stable", "d06-none"])
    adminHdr = E.bearer(tokens["admin"])
    detail = await C.adminDetail(ac, C.PROC_APP, adminHdr)
    grayCandidate = next((v for v in detail["versions"] if v["status"] == "VALIDATED" and int(v["versionNo"]) != 1), None)
    assert grayCandidate is not None, [v["status"] for v in detail["versions"]]
    grayVersionNo = int(grayCandidate["versionNo"])
    gray = await E.req(
        ac, "POST", f"{C.BASE}/{C.PROC_APP}/versions/{grayVersionNo}/gray",
        headers=adminHdr, label="row03.gray",
        json={"audience": {"userIds": ["d06-proc-gray"], "roles": [], "organizations": []}, "expectedRevision": int(detail["revision"])},
    )
    assert gray.status_code == 200, gray.text

    async def resolveOf(username: str) -> Any:
        return await E.req(ac, "GET", f"{C.BASE}/{C.PROC_APP}/resolve", headers=E.bearer(tokens[username]), label=f"row03.resolve.{username}")

    async def queryOf(username: str, *, sessionId: str | None = None) -> Any:
        payload: dict[str, Any] = {"question": C.PROC_QUESTION, "filters": {"organizationCodes": ["A"]}, "parameters": {}}
        if sessionId:
            payload["sessionId"] = sessionId
        return await E.req(ac, "POST", f"{C.BASE}/{C.PROC_APP}/query", headers=E.bearer(tokens[username]), label=f"row03.query.{username}", json=payload)

    jiaResolve = await resolveOf("d06-proc-gray")
    assert jiaResolve.status_code == 200, jiaResolve.text
    assert int(jiaResolve.json()["versionNo"]) == grayVersionNo and jiaResolve.json()["hitType"] == "GRAY", jiaResolve.json()
    yiResolve = await resolveOf("d06-proc-stable")
    assert yiResolve.status_code == 200 and int(yiResolve.json()["versionNo"]) == 1 and yiResolve.json()["hitType"] == "STABLE", yiResolve.json()
    bingResolve = await resolveOf("d06-none")
    assert bingResolve.status_code == 403, bingResolve.text
    bingCatalog = await E.req(ac, "GET", C.ME_BASE, headers=E.bearer(tokens["d06-none"]), label="row03.catalog-none")
    assert bingCatalog.status_code == 200 and int(bingCatalog.json()["total"]) == 0, bingCatalog.text
    bingQuery = await queryOf("d06-none")
    assert bingQuery.status_code == 403, bingQuery.text

    # 甲在灰度期建会话并运行（固定灰度版本快照）
    graySession = await E.req(ac, "POST", f"{C.BASE}/{C.PROC_APP}/sessions", headers=E.bearer(tokens["d06-proc-gray"]), label="row03.gray-session")
    assert graySession.status_code == 201, graySession.text
    graySessionId = graySession.json()["sessionId"]
    jiaQuery = await queryOf("d06-proc-gray", sessionId=graySessionId)
    assert jiaQuery.status_code == 200, jiaQuery.text
    jiaBody = jiaQuery.json()
    assert int(jiaBody["versionNo"]) == grayVersionNo
    assert jiaBody["result"]["overdueQty"] == 60
    grayRunId = jiaBody["runId"]

    # 撤灰
    detail2 = await C.adminDetail(ac, C.PROC_APP, adminHdr)
    withdrawn = await E.req(
        ac, "POST", f"{C.BASE}/{C.PROC_APP}/gray/withdraw", headers=adminHdr,
        label="row03.withdraw", json={"expectedRevision": int(detail2["revision"])},
    )
    assert withdrawn.status_code == 200, withdrawn.text
    # 撤灰后新会话归稳定版 v1
    jiaAfter = await queryOf("d06-proc-gray")
    assert jiaAfter.status_code == 200 and int(jiaAfter.json()["versionNo"]) == 1, jiaAfter.text
    yiAfter = await queryOf("d06-proc-stable")
    assert yiAfter.status_code == 200 and int(yiAfter.json()["versionNo"]) == 1, yiAfter.text
    # 旧灰度会话按原快照重验（不静默迁移）
    oldSession = await E.req(ac, "GET", f"{C.BASE}/{C.PROC_APP}/sessions/{graySessionId}", headers=E.bearer(tokens["d06-proc-gray"]), label="row03.old-session")
    assert oldSession.status_code == 200, oldSession.text
    assert int(oldSession.json()["versionNo"]) == grayVersionNo, oldSession.json()
    oldQuery = await queryOf("d06-proc-gray", sessionId=graySessionId)
    assert oldQuery.status_code == 200, oldQuery.text
    assert int(oldQuery.json()["versionNo"]) == grayVersionNo, oldQuery.json()
    assert oldQuery.json()["result"]["overdueQty"] == 60
    oldRun = await E.req(ac, "GET", f"{C.BASE}/{C.PROC_APP}/runs/{grayRunId}", headers=E.bearer(tokens["d06-proc-gray"]), label="row03.old-run")
    assert oldRun.status_code == 200 and int(oldRun.json()["versionNo"]) == grayVersionNo, oldRun.text
    C.writeRow(
        3, "L1.02", "R18-CH-L1-PROC",
        "灰度甲命中新版本/乙稳稳定版/丙无权；撤灰新会话回稳定版；旧灰度会话按原快照不迁移",
        result="通过",
        evidence={
            "grayVersionNo": grayVersionNo,
            "grayAudience": {"userIds": ["d06-proc-gray"]},
            "jiaGrayResolve": {"versionNo": jiaResolve.json()["versionNo"], "hitType": jiaResolve.json()["hitType"]},
            "yiStableResolve": {"versionNo": yiResolve.json()["versionNo"], "hitType": yiResolve.json()["hitType"]},
            "bing": {"resolveStatus": bingResolve.status_code, "catalogTotal": bingCatalog.json()["total"], "queryStatus": bingQuery.status_code},
            "graySession": {"sessionId": graySessionId, "runId": grayRunId, "executionId": jiaBody["executionId"], "versionNo": jiaBody["versionNo"], "overdueQty": jiaBody["result"]["overdueQty"]},
            "afterWithdraw": {
                "newSessionVersionNo": jiaAfter.json()["versionNo"],
                "stableUserVersionNo": yiAfter.json()["versionNo"],
                "oldSessionVersionNo": oldSession.json()["versionNo"],
                "oldQueryVersionNo": oldQuery.json()["versionNo"],
                "oldRunVersionNo": oldRun.json()["versionNo"],
            },
        },
        ids={"appKey": C.PROC_APP, "grayVersionNo": grayVersionNo, "graySessionId": graySessionId, "grayRunId": grayRunId},
    )


async def main() -> int:
    C.installFakeLlm()
    async with E.apiClient() as ac, E.dbSession() as session:
        await row02(ac, session)
        await row03(ac, session)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
