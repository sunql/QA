"""Q4-D07 · 第 10 行（L3.05）与边界观察：双向导航 / 回链参数 / 审计 + 反馈执行归属观察。"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import d07_env as E  # noqa: E402

ISSUES = "/api/v1/governance/quality/issues"
OPS = "/api/v1/ops-feedback"
ANSWER_FEEDBACK = "/api/v1/answer-feedback"


async def main() -> int:
    from sqlalchemy import select

    from app.domain.ai_application_models import AiApplicationRun
    from app.domain.gov_quality_models import GovQualityIssue, GovQualityIssueEvent
    from app.domain.ops_feedback_models import OpsFeedbackCase, OpsFeedbackEvent

    chain = json.loads((E.EVIDENCE / "chain_identifiers.json").read_text(encoding="utf-8"))
    row9 = json.loads((E.EVIDENCE / "row_09_L3_04.json").read_text(encoding="utf-8"))
    index = json.loads((E.EVIDENCE / "scan_issue_index.json").read_text(encoding="utf-8"))
    caseId = int(chain["caseId"])
    caseB = int(row9["replay"]["replayCaseId"])
    executionA = chain["executionId"]

    async with E.apiClient() as ac, E.dbSession() as session:
        tokens = {u: await E.signToken(session, u) for u in ("d07-ops", "d07-user-a", "d07-user-b")}
        ops = E.bearer(tokens["d07-ops"])
        userA = E.bearer(tokens["d07-user-a"])

        # ---- 双向回链：反馈 trace → 质量页参数；质量页详情 → 回链 ----
        traceA = (await E.req(ac, "GET", f"{OPS}/cases/{caseId}/trace", headers=ops, label="L3.05.trace.caseA")).json()
        backLink = traceA["navigation"]["backLink"]
        parsed = urlparse(backLink["path"])
        qs = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        assert parsed.path == "/data-quality" and qs["tab"] == "governanceQuality"
        assert qs["objectKey"] == f"answer:{executionA}"
        assert qs["versionKey"] == f"exec:{executionA}"
        assert qs["executionId"] == executionA
        assert qs["caseId"] == str(caseId)
        # 按该回链参数查质量台账：因 D-Q4D07-01 无 answer 问题（缺陷，不是导航问题）
        byLink = await E.req(
            ac,
            "GET",
            ISSUES,
            headers=ops,
            label="L3.05.issues.by-backlink",
            params={k: qs[k] for k in ("objectKey", "versionKey")},
        )
        assert byLink.status_code == 200
        byLinkRows = byLink.json()

        # 正向对照：在真实扫描问题上，回链参数精确定位 + 详情回链（issueId）
        orphanKey = "class:D07-ORPHAN-BAD"
        orphan = (
            await session.execute(
                select(GovQualityIssue).where(
                    GovQualityIssue.object_key == orphanKey,
                    GovQualityIssue.rule_key == "ONTOLOGY_ORPHAN",
                )
            )
        ).scalars().first()
        assert orphan is not None
        detail = await E.req(ac, "GET", f"{ISSUES}/{orphan.id}", headers=ops, label="L3.05.issue.detail")
        assert detail.status_code == 200, detail.text
        detailBody = detail.json()
        assert detailBody["backLink"]["issueId"] == orphan.id
        assert detailBody["backLink"]["objectKey"] == orphanKey
        assert detailBody["backLink"]["versionKey"] == orphan.version_key
        # 该问题无显式执行号 / answer 对象键 ⇒ sourceRun 必须为 None（不猜）
        assert detailBody["sourceRun"] is None, detailBody["sourceRun"]
        assert detailBody["feedbackLinks"] == []

        # 审计可复核：反馈案件事件流水 + 问题事件流水
        caseAEvents = (await E.req(ac, "GET", f"{OPS}/cases/{caseId}", headers=ops, label="L3.05.caseA.detail")).json()
        caseBDetail = (await E.req(ac, "GET", f"{OPS}/cases/{caseB}", headers=ops, label="L3.05.caseB.detail")).json()
        issueEvents = (
            await E.req(ac, "GET", f"{ISSUES}/{orphan.id}/events", headers=ops, label="L3.05.issue.events")
        ).json()
        assert [e["eventType"] for e in caseAEvents["events"]] == [
            "INGESTED",
            "ATTRIBUTED",
            "APPROVED",
            "REPLAY_REGISTERED",
        ], caseAEvents["events"]
        assert [e["eventType"] for e in caseBDetail["events"]] == ["INGESTED"]
        assert any(e["eventType"] == "DETECTED" for e in issueEvents)
        # DB 证据一致性
        runs = (
            await session.execute(
                select(AiApplicationRun).where(
                    AiApplicationRun.execution_id.in_(
                        [executionA, row9["replay"]["new"]["executionId"]]
                    )
                )
            )
        ).scalars().all()
        assert len(runs) == 2
        assert len(
            (
                await session.execute(
                    select(OpsFeedbackCase).where(OpsFeedbackCase.id.in_([caseId, caseB]))
                )
            ).scalars().all()
        ) == 2

        # ---- 边界观察 O-Q4D07-01：answer-feedback 不校验执行号归属/存在 ----
        otherRun = (
            await session.execute(
                select(AiApplicationRun)
                .where(AiApplicationRun.execution_id != executionA)
                .order_by(AiApplicationRun.id)
            )
        ).scalars().first()
        assert otherRun is not None
        crossUserFeedback = await E.req(
            ac,
            "POST",
            ANSWER_FEEDBACK,
            headers=userA,
            label="O-Q4D07-01.feedback.cross-user-execution",
            json={"executionId": otherRun.execution_id, "rating": "down", "reasonCode": "OTHER"},
        )
        ghostFeedback = await E.req(
            ac,
            "POST",
            ANSWER_FEEDBACK,
            headers=userA,
            label="O-Q4D07-01.feedback.nonexistent-execution",
            json={"executionId": "00000000-0000-0000-0000-00000000dead", "rating": "down", "reasonCode": "OTHER"},
        )
        observation = {
            "id": "O-Q4D07-01",
            "title": "POST /answer-feedback 不校验 executionId 的归属与存在性",
            "crossUserExecutionFeedbackStatus": crossUserFeedback.status_code,
            "nonexistentExecutionFeedbackStatus": ghostFeedback.status_code,
            "impact": "普通用户可对他人执行号或不存在的执行号写反馈行（actor 服务端派生，不冒充他人；但执行归属未校验）；OPS-01 导入后可能产生无运行行的案件（trace.runId=null）",
            "owner": "CHAT-01 / OPS-01（D3/A 线）",
            "severity": "低-中（观察）",
        }

        row10 = {
            "row": 10,
            "l3Id": "L3.05",
            "result": "失败",
            "failureDefect": "D-Q4D07-01",
            "failureSummary": "反馈→质量页回链参数/深链/审计可复核均通过（含组件级导航），但问题页→原运行不可达：无 answer:<executionId> 问题，sourceRun=None、linkedIssues=[]",
            "feedbackToQuality": {
                "caseId": caseId,
                "traceBackLink": backLink,
                "pathParsed": {"path": parsed.path, "tab": qs["tab"], "objectKey": qs["objectKey"], "versionKey": qs["versionKey"], "executionId": qs["executionId"], "caseId": qs["caseId"]},
                "issuesByBacklink": byLinkRows,
            },
            "qualityToRun": {
                "scannedIssueId": orphan.id,
                "detailBackLink": detailBody["backLink"],
                "sourceRun": detailBody["sourceRun"],
                "feedbackLinks": detailBody["feedbackLinks"],
                "note": "扫描问题无显式执行号 ⇒ sourceRun=None（不猜）；应用回答对象问题缺失 ⇒ 无法回到原运行",
            },
            "audit": {
                "caseAEvents": [e["eventType"] for e in caseAEvents["events"]],
                "caseBEvents": [e["eventType"] for e in caseBDetail["events"]],
                "issueEvents": [e["eventType"] for e in issueEvents],
                "replayCase": caseB,
            },
            "frontendComponentEvidence": {
                "vitestLog": "logs/vitest_feedback_quality.log",
                "files": [
                    "frontend/src/tests/GovernanceQualityPanel.test.tsx",
                    "frontend/src/pages/__tests__/v15_ops_01.test.tsx",
                    "frontend/src/tests/governanceQualityApi.test.ts",
                ],
                "result": "57 passed / exit 0",
                "covers": [
                    "回链参数 objectKey/versionKey 精确过滤",
                    "问题详情去反馈页带 caseId（返回原反馈并自动打开追踪）",
                    "深链 caseId 自动打开对应反馈追踪；非法 caseId 不发请求",
                    "追溯弹窗消费 backLink 站内导航（href 与导航后 URL 精确等于契约路径）",
                    "切换记录与迟到响应不串单",
                    "撤权 403 清空旧证据",
                ],
                "realBrowser": "待验（本环境无真实浏览器驱动；jsdom 组件级 + 真实 API 链路）",
            },
        }
        E.writeEvidence("row_10_L3_05.json", row10)
        E.writeEvidence("observation_o_q4d07_01.json", observation)
        print("[row 10] FAIL(defect D-Q4D07-01) component/backlink pass; observation O-Q4D07-01 recorded")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
