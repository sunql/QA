"""Q4-D07 · 第 9/11 行（L3.04 / L3.05）：问题页复检 + 真实新会话重放 + 复发可追。

第 9 行：
- 问题页复检：仍错保持开放（RESOLVED→IN_PROGRESS），修复后 NOT_HIT 才关闭；
- 真实新会话重放：原题 / 相同口径 / 同一快照 / 新的 runId、executionId、sessionId；
  唯一预期变化 = 隔离副本数据集行 A:PO02:10 恢复（其余模型/提示/规则/应用版本不变）；
  原 run 与旧答案不被覆盖；业务真值（A 2 行 60 件）命中；
- 登记真实重放（新案件，同 sampleKey，原案保持 APPROVED）。
第 11 行：
- 再次引入同类异常（DQ 评分由 100→40）⇒ 同一问题 REOPENED 且保留前次 RECHECK_CLOSED 历史；
- 重复反馈 / 读历史不增加运行次数；
- 真实重放有独立计量（新 runId / executionId 在运行表与运营执行事实中各自独立）。
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import d07_common as C  # noqa: E402
import d07_env as E  # noqa: E402

PROC_APP = "procurement-readonly"
QUESTION = "哪些订单逾期？"
TRUTH_ROW_KEYS = ["A:PO01:10", "A:PO04:10"]
ISSUES = "/api/v1/governance/quality/issues"
OPS = "/api/v1/ops-feedback"
ONTOLOGY = "/api/v1/ontology"


def _rowsFacts(payload: dict[str, Any]) -> tuple[list[str], int]:
    container = payload.get("result") if isinstance(payload.get("result"), dict) else payload
    rows = (container or {}).get("rows") or []
    facts = sorted((str(r.get("rowKey")), int(r.get("openQty"))) for r in rows)
    return [k for k, _ in facts], sum(q for _, q in facts)


async def main() -> int:
    from sqlalchemy import func, select

    from app.domain.ai_application_models import AiApplicationDatasetRow, AiApplicationRun
    from app.domain.models import DataQualityScore, OntologyClass
    from app.domain.ops_feedback_models import OpsFeedbackCase

    chain = json.loads((E.EVIDENCE / "chain_identifiers.json").read_text(encoding="utf-8"))
    seed = json.loads((E.EVIDENCE / "seed_categories.json").read_text(encoding="utf-8"))
    index = json.loads((E.EVIDENCE / "scan_issue_index.json").read_text(encoding="utf-8"))
    caseA = int(chain["caseId"])
    executionA = chain["executionId"]
    runIdA = chain["runId"]

    async with E.apiClient() as ac, E.dbSession() as session:
        tokens = {
            u: await E.signToken(session, u)
            for u in ("d07-ops", "d07-user-a", "d07-maint-ontology")
        }
        ops = E.bearer(tokens["d07-ops"])
        userA = E.bearer(tokens["d07-user-a"])
        maintOnto = E.bearer(tokens["d07-maint-ontology"])

        # ---- 原始运行 / 原始答案快照（用于证明不被覆盖）----
        origRun = (
            await session.execute(
                select(AiApplicationRun).where(AiApplicationRun.execution_id == executionA)
            )
        ).scalars().first()
        assert origRun is not None
        origResultHash = hashlib.sha256(
            json.dumps(origRun.result, sort_keys=True, ensure_ascii=False, default=str).encode()
        ).hexdigest()
        origRowKeys, origQty = _rowsFacts(origRun.result)
        assert "A:PO02:10" in origRowKeys and origQty == 110, (origRowKeys, origQty)

        # ---- 第 9 行：问题页复检（仍错保持开放）----
        retestIssue = None
        for meta in index["byObjectRule"].values():
            if meta["objectKey"] == "class:D07-RETEST-CLASS" and meta["ruleKey"] == "OWNER_MISSING":
                retestIssue = meta
                break
        assert retestIssue is not None, "缺少 D07-RETEST-CLASS 的 OWNER_MISSING 问题"
        retestId = int(retestIssue["id"])

        detailPre = await E.req(ac, "GET", f"{ISSUES}/{retestId}", headers=ops, label="L3.04.detail.precheck")
        preBody = detailPre.json()
        lastPre = preBody.get("lastRecheck")
        alreadyStillHit = (
            preBody["status"] == "IN_PROGRESS"
            and isinstance(lastPre, dict)
            and lastPre.get("outcome") == "STILL_HIT"
        )
        if alreadyStillHit:
            # 断点续跑：上一轮已完成 RESOLVED + 复检仍命中（事件流水保留）
            resolvedStatus = "RESOLVED（上一轮已执行，事件留痕）"
            stillHitBody = {"status": preBody["status"], "resumed": True}
            detailStillJson = preBody
        else:
            resolved = await E.req(
                ac,
                "POST",
                f"{ISSUES}/{retestId}/resolve",
                headers=ops,
                label="L3.04.resolve.before-fix",
                params={"note": "待整改：补责任部门/责任人"},
            )
            assert resolved.status_code == 200 and resolved.json()["status"] == "RESOLVED", resolved.text
            resolvedStatus = resolved.json()["status"]
            stillHit = await E.req(ac, "POST", f"{ISSUES}/{retestId}/recheck", headers=ops, label="L3.04.recheck.still-hit")
            assert stillHit.status_code == 200, stillHit.text
            assert stillHit.json()["status"] == "IN_PROGRESS", stillHit.json()
            stillHitBody = stillHit.json()
            detailStill = await E.req(ac, "GET", f"{ISSUES}/{retestId}", headers=ops, label="L3.04.detail.still-hit")
            detailStillJson = detailStill.json()
            assert detailStillJson["lastRecheck"]["outcome"] == "STILL_HIT", detailStillJson

        # ---- 整改（唯一预期变化）：恢复隔离副本数据集行 + 本体类补责任人 ----
        dsRow = (
            await session.execute(
                select(AiApplicationDatasetRow).where(
                    AiApplicationDatasetRow.dataset_key == "procurement_demo_v1",
                    AiApplicationDatasetRow.row_key == "A:PO02:10",
                )
            )
        ).scalar_one()
        currentReceipts = dsRow.payload.get("receipts")
        row1Evidence = json.loads((E.EVIDENCE / "row_01_L3_01.json").read_text(encoding="utf-8"))
        injectedReceipts = row1Evidence["injection"]["diff"]["after"]["receipts"]
        if currentReceipts == [{"qty": 60}]:
            datasetDiff = {
                "rowKey": "A:PO02:10",
                "before": injectedReceipts,
                "after": currentReceipts,
                "resumed": True,
                "note": "恢复为真值口径（D3 已结清 60/60）；唯一预期变化（上一轮已恢复）",
            }
        else:
            restoredPayload = copy.deepcopy(dsRow.payload)
            restoredPayload["receipts"] = [{"qty": 60}]
            dsRow.payload = restoredPayload
            await session.commit()
            datasetDiff = {
                "rowKey": "A:PO02:10",
                "before": injectedReceipts,
                "after": restoredPayload.get("receipts"),
                "note": "恢复为真值口径（D3 已结清 60/60）；唯一预期变化",
            }

        retestClass = await session.get(OntologyClass, int(seed["classes"]["RETEST"]))
        assert retestClass is not None
        if (
            retestClass.responsible_department == "A"
            and retestClass.responsible_user == "d07-maint-ontology"
        ):
            fetched = await E.req(
                ac, "GET", f"{ONTOLOGY}/classes/{retestClass.id}", headers=ops, label="L3.04.ontology.fixed-read"
            )
            assert fetched.status_code == 200, fetched.text
            fixedBody = fetched.json()
            ontologyFixStatus = "resumed"
        else:
            fixed = await E.req(
                ac,
                "PUT",
                f"{ONTOLOGY}/classes/{retestClass.id}",
                headers=maintOnto,
                label="L3.04.ontology.fix-responsibility",
                json={
                    "responsibleDepartment": "A",
                    "responsibleUser": "d07-maint-ontology",
                },
            )
            assert fixed.status_code == 200, fixed.text
            fixedBody = fixed.json()
            ontologyFixStatus = "updated"
        assert fixedBody["responsibleDepartment"] == "A"
        assert fixedBody["responsibleUser"] == "d07-maint-ontology"

        # ---- 真实新会话重放（同题/同口径/同快照/新运行）----
        resolve, query = await C.internalQuery(
            ac,
            tokens["d07-user-a"],
            PROC_APP,
            QUESTION,
            filters={"organizationCodes": ["A"]},
            label="L3.04.replay.new-session",
        )
        assert resolve.status_code == 200 and query.status_code == 200, (resolve.text, query.text)
        replayRun = query.json()
        newExec = replayRun["executionId"]
        newRunId = replayRun["runId"]
        newSession = replayRun["sessionId"]
        assert newExec != executionA and newRunId != runIdA and newSession != chain["sessionId"]
        newRowKeys, newQty = _rowsFacts(replayRun)
        assert newRowKeys == TRUTH_ROW_KEYS and newQty == 60, (newRowKeys, newQty)
        # 可比快照 / 同口径：版本、digest、规则版本一致
        assert replayRun.get("versionNo") == chain["versionNo"]
        assert replayRun.get("manifestDigest") == chain["manifestDigest"]
        assert (replayRun.get("result") or {}).get("ruleVersion") == 1
        assert (replayRun.get("result") or {}).get("dataset") == "procurement_demo_v1"

        # 原运行与旧答案不被覆盖
        await session.refresh(origRun)
        afterHash = hashlib.sha256(
            json.dumps(origRun.result, sort_keys=True, ensure_ascii=False, default=str).encode()
        ).hexdigest()
        assert afterHash == origResultHash, "原运行结果被覆盖"
        assert origRun.run_id == runIdA

        # ---- 反馈案件审批 → 真实重放登记（新案件，原案保留）----
        approved = await E.req(
            ac,
            "POST",
            f"{OPS}/cases/{caseA}/approval",
            headers=ops,
            label="L3.04.case.approve",
            json={"approved": True, "note": "根因已定位并整改；批准进入重放"},
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["state"] == "APPROVED"

        officialBefore = await E.req(ac, "GET", f"{OPS}/official-samples", headers=ops, label="L3.04.official.before-replay")
        assert officialBefore.status_code == 200, officialBefore.text

        replayResp = await E.req(
            ac,
            "POST",
            f"{OPS}/cases/{caseA}/replay",
            headers=ops,
            label="L3.04.case.replay",
            json={"executionId": newExec, "note": "整改后新会话重放：数据行恢复（唯一预期变化）"},
        )
        assert replayResp.status_code == 200, replayResp.text
        replayBody = replayResp.json()
        caseB = int(replayBody["replay"]["id"])
        assert caseB != caseA
        assert replayBody["replay"]["sampleKey"] == replayBody["original"]["sampleKey"]
        assert replayBody["replay"]["replayOfCaseId"] == caseA
        assert replayBody["replay"]["executionId"] == newExec
        assert replayBody["original"]["executionId"] == executionA
        assert replayBody["original"]["state"] == "APPROVED"

        # 重复登记同一重放被拒（不增运行/不重复入题）
        dupReplay = await E.req(
            ac,
            "POST",
            f"{OPS}/cases/{caseA}/replay",
            headers=ops,
            label="L3.04.case.replay.duplicate",
            json={"executionId": newExec},
        )
        assert dupReplay.status_code == 409, dupReplay.text

        officialAfter = await E.req(ac, "GET", f"{OPS}/official-samples", headers=ops, label="L3.04.official.after-replay")
        assert officialAfter.json()["officialSampleCount"] == officialBefore.json()["officialSampleCount"], (
            officialBefore.json(),
            officialAfter.json(),
        )

        comparison = await E.req(
            ac, "GET", f"{OPS}/cases/{caseA}/comparison", headers=ops, label="L3.04.case.comparison"
        )
        assert comparison.status_code == 200, comparison.text
        compBody = comparison.json()

        # ---- 复检通过（复检 + 业务真值均通过）→ 关单 ----
        closed = await E.req(ac, "POST", f"{ISSUES}/{retestId}/recheck", headers=ops, label="L3.04.recheck.after-fix")
        assert closed.status_code == 200, closed.text
        closedBody = closed.json()
        assert closedBody["status"] == "CLOSED", closedBody
        detailClosed = await E.req(ac, "GET", f"{ISSUES}/{retestId}", headers=ops, label="L3.04.detail.closed")
        assert detailClosed.json()["lastRecheck"]["outcome"] == "NOT_HIT", detailClosed.json()
        assert detailClosed.json()["closeEvidence"]["recheck"] == "NOT_HIT", detailClosed.json()

        events = await E.req(ac, "GET", f"{ISSUES}/{retestId}/events", headers=ops, label="L3.04.events.retest")
        assert events.status_code == 200, events.text
        eventTypes = [e["eventType"] for e in events.json()]
        assert "RECHECK_CLOSED" in eventTypes, eventTypes

        row9 = {
            "row": 9,
            "l3Id": "L3.04",
            "result": "通过",
            "note": "问题页复检（仍错保持开放→修复后 NOT_HIT 关单）与真实新会话重放（业务真值命中）均通过后关单",
            "retest": {
                "issueId": retestId,
                "objectKey": retestIssue["objectKey"],
                "versionKey": retestIssue["versionKey"],
                "resolvedStatus": resolvedStatus,
                "stillHitStatus": stillHitBody["status"],
                "stillHitOutcome": detailStillJson["lastRecheck"]["outcome"],
                "fixedClassId": fixedBody["id"],
                "fixedClassVersion": int(fixedBody["version"]),
                "ontologyFixStatus": ontologyFixStatus,
                "ontologyVersionNote": "本体类原地更新（版本管理已移除；id 稳定 v1），责任人已落库",
                "closedStatus": closedBody["status"],
                "closeEvidence": detailClosed.json()["closeEvidence"],
                "events": eventTypes,
            },
            "replay": {
                "question": QUESTION,
                "filters": {"organizationCodes": ["A"]},
                "snapshot": "ont06-policy-v1",
                "original": {
                    "runId": runIdA,
                    "executionId": executionA,
                    "sessionId": chain["sessionId"],
                    "factRowKeys": origRowKeys,
                    "factQty": origQty,
                    "resultHash": origResultHash,
                },
                "new": {
                    "runId": newRunId,
                    "executionId": newExec,
                    "sessionId": newSession,
                    "versionNo": replayRun.get("versionNo"),
                    "manifestDigest": replayRun.get("manifestDigest"),
                    "factRowKeys": newRowKeys,
                    "factQty": newQty,
                    "ruleVersion": (replayRun.get("result") or {}).get("ruleVersion"),
                },
                "originalNotOverwritten": {
                    "resultHashBefore": origResultHash,
                    "resultHashAfter": afterHash,
                    "same": afterHash == origResultHash,
                },
                "uniqueExpectedChange": datasetDiff,
                "newVersionNote": "应用版本 v1 / manifestDigest 不变（唯一变化是隔离副本数据集行恢复）；本体类原地更新（id 稳定 v1）已补责任人",
                "truthMatch": True,
                "replayCaseId": caseB,
                "duplicateReplayStatus": dupReplay.status_code,
                "officialSamples": {
                    "before": officialBefore.json(),
                    "after": officialAfter.json(),
                },
                "comparison": compBody,
            },
        }
        E.writeEvidence("row_09_L3_04.json", row9)
        print(f"[row 09] pass retestIssue={retestId} newExec={newExec} replayCase={caseB}")

        # ================= 第 11 行 =================
        # (a) 复发：DQ_SCORE_LOW on D07-Q-RECUR（versionKey=rules，同键）→ 修好关单 → 再引入重开
        recurIssue = None
        for meta in index["byObjectRule"].values():
            if meta["objectKey"] == "class:D07-Q-RECUR" and meta["ruleKey"] == "DQ_SCORE_LOW":
                recurIssue = meta
                break
        assert recurIssue is not None
        recurId = int(recurIssue["id"])
        scoreRow = (
            await session.execute(
                select(DataQualityScore).where(
                    DataQualityScore.target_table == "T_D07_Q_RECUR",
                    DataQualityScore.score_type == "TABLE",
                )
            )
        ).scalars().first()
        assert scoreRow is not None and float(scoreRow.overall_score) == 40.0

        # 修好（100 ≥ 阈值 95）→ 扫描关单
        scoreRow.overall_score = 100.0
        await session.commit()
        scanE = await E.req(ac, "POST", "/api/v1/governance/quality/scan", headers=ops, label="L3.05.scan.fixed")
        assert scanE.status_code == 200, scanE.text
        detailFixed = await E.req(ac, "GET", f"{ISSUES}/{recurId}", headers=ops, label="L3.05.detail.fixed")
        assert detailFixed.json()["status"] == "CLOSED", detailFixed.json()
        closeEvidenceFirst = detailFixed.json()["closeEvidence"]

        # 再次引入同类异常（40 < 95）→ 扫描重开同一问题（REOPENED 保留历史）
        recurScore = (
            await session.execute(
                select(DataQualityScore).where(
                    DataQualityScore.target_table == "T_D07_Q_RECUR",
                    DataQualityScore.score_type == "TABLE",
                )
            )
        ).scalars().first()
        recurScore.overall_score = 40.0
        await session.commit()
        scanF = await E.req(ac, "POST", "/api/v1/governance/quality/scan", headers=ops, label="L3.05.scan.reintroduced")
        assert scanF.status_code == 200, scanF.text
        assert scanF.json()["reopened"] >= 1, scanF.json()
        detailReopened = await E.req(ac, "GET", f"{ISSUES}/{recurId}", headers=ops, label="L3.05.detail.reopened")
        reopenedBody = detailReopened.json()
        assert reopenedBody["id"] == recurId, reopenedBody
        assert reopenedBody["status"] == "OPEN", reopenedBody
        assert reopenedBody["occurrenceCount"] >= 3, reopenedBody["occurrenceCount"]
        eventsAfter = await E.req(ac, "GET", f"{ISSUES}/{recurId}/events", headers=ops, label="L3.05.events.reopened")
        eventList = eventsAfter.json()
        typesList = [e["eventType"] for e in eventList]
        assert "REOPENED" in typesList and "RECHECK_CLOSED" in typesList and "DETECTED" in typesList, typesList
        # REOPENED 保留前次整改：关闭证据事件仍在时间线上（且早于 REOPENED）
        closedEventIdx = next(i for i, e in enumerate(eventList) if e["eventType"] == "RECHECK_CLOSED")
        reopenedEventIdx = next(i for i, e in enumerate(eventList) if e["eventType"] == "REOPENED")
        assert closedEventIdx < reopenedEventIdx, (closedEventIdx, reopenedEventIdx)
        reopenedEvent = eventList[reopenedEventIdx]

        # (b) 重复反馈 / 读历史不增加运行次数
        runCountBefore = int(
            (await session.execute(select(func.count()).select_from(AiApplicationRun))).scalar_one()
        )
        dupFeedback = await E.req(
            ac,
            "POST",
            "/api/v1/answer-feedback",
            headers=userA,
            label="L3.05.feedback.duplicate-after-replay",
            json={"executionId": executionA, "sessionId": chain["sessionId"], "rating": "down", "reasonCode": "WRONG_METRIC"},
        )
        assert dupFeedback.status_code == 201, dupFeedback.text
        ingestAgain = await E.req(ac, "POST", f"{OPS}/ingest", headers=ops, label="L3.05.ingest.repeat", json={})
        assert ingestAgain.status_code == 200, ingestAgain.text
        traceAgain = await E.req(ac, "GET", f"{OPS}/cases/{caseA}/trace", headers=ops, label="L3.05.trace.repeat")
        assert traceAgain.status_code == 200
        detailReopenedAgain = await E.req(ac, "GET", f"{ISSUES}/{recurId}", headers=ops, label="L3.05.detail.repeat")
        assert detailReopenedAgain.status_code == 200
        runCountAfter = int(
            (await session.execute(select(func.count()).select_from(AiApplicationRun))).scalar_one()
        )
        assert runCountAfter == runCountBefore, (runCountBefore, runCountAfter)
        caseCount = int(
            (await session.execute(select(func.count()).select_from(OpsFeedbackCase))).scalar_one()
        )
        assert caseCount == 2, caseCount  # caseA + replay caseB（重复反馈不建新案）

        # (c) 真实重放独立计量（新 runId/executionId；运营执行事实独立）
        runs = (
            await session.execute(
                select(AiApplicationRun)
                .where(AiApplicationRun.execution_id.in_([executionA, newExec]))
                .order_by(AiApplicationRun.id)
            )
        ).scalars().all()
        execSet = {r.execution_id for r in runs}
        runIdSet = {r.run_id for r in runs}
        assert execSet == {executionA, newExec} and runIdSet == {runIdA, newRunId}

        metrics = await E.req(
            ac,
            "GET",
            "/api/v1/ops-metrics/executions",
            headers=ops,
            label="L3.05.metrics.executions",
            params={"limit": 200},
        )
        assert metrics.status_code == 200, metrics.text
        metricRows = metrics.json()["rows"]
        byExec = {r["executionId"]: r for r in metricRows}
        assert executionA in byExec and newExec in byExec, sorted(byExec)[:5]
        assert byExec[executionA]["runId"] == runIdA
        assert byExec[newExec]["runId"] == newRunId
        assert byExec[executionA]["executionId"] != byExec[newExec]["executionId"]

        row11 = {
            "row": 11,
            "l3Id": "L3.05",
            "result": "通过",
            "recurrence": {
                "issueId": recurId,
                "objectKey": recurIssue["objectKey"],
                "ruleKey": recurIssue["ruleKey"],
                "versionKey": recurIssue["versionKey"],
                "firstCloseEvidence": closeEvidenceFirst,
                "scanFixedCounts": scanE.json()["counts"],
                "scanReintroducedCounts": scanF.json()["counts"],
                "statusAfterReintroduce": reopenedBody["status"],
                "occurrenceCount": reopenedBody["occurrenceCount"],
                "sameIssueId": reopenedBody["id"] == recurId,
                "events": typesList,
                "reopenedEventIndex": reopenedEventIdx,
                "closedEventIndex": closedEventIdx,
                "reopenedEvent": reopenedEvent,
            },
            "noExtraRuns": {
                "runCountBefore": runCountBefore,
                "runCountAfter": runCountAfter,
                "duplicateFeedbackStatus": dupFeedback.status_code,
                "ingestRepeatScanned": ingestAgain.json().get("scanned"),
                "casesTotal": caseCount,
            },
            "independentMetering": {
                "original": {"executionId": executionA, "runId": runIdA},
                "replay": {"executionId": newExec, "runId": newRunId},
                "distinctExecutionAndRunIds": True,
                "metricsRows": {
                    executionA: {"runId": byExec[executionA].get("runId"), "classification": byExec[executionA].get("classification")},
                    newExec: {"runId": byExec[newExec].get("runId"), "classification": byExec[newExec].get("classification")},
                },
            },
        }
        E.writeEvidence("row_11_L3_05.json", row11)
        print("[row 11] pass")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
