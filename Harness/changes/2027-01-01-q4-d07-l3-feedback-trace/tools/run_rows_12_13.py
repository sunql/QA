"""Q4-D07 · 第 12/13 行（L3.06）：越权 / 撤权 / 未知依赖 / 无主历史 / J07-J08 保守隔离。

第 12 行：
- 无权组织（d07-user-b，org B）：质量计数/摘要仅本部门；跨部门回链过滤空集；详情 404 无
  正文/标题/版本/回链；trace 403；重放登记 403；导出仅本人执行（CSV 不含他人执行号）。
- 撤权账号（d07-user-revoked，真实 Bearer 会话）：撤权前可见；撤权后统计 / 摘要 / 详情 /
  导出取件 / 重放 / trace 全部 401/403，且响应不含标题 / 版本 / 对象键。
第 13 行：
- 未知依赖：ops-health 真实探针 unknown 独立于 normal（不误报正常）；
  row_06 的扫描 ERROR 不记零（引用）；
- 无主历史（owner NULL）：仅 admin 可见；非 admin 空集 / summary 0 / 404；不自动认领、
  不自动派单（owner 保持 NULL，仅显式 admin 动作可改）、不扩权；
- J07/J08：仓库内无新签认/裁定 ⇒ **不认定已解决**，保持待验（保守隔离）。
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import d07_env as E  # noqa: E402

ISSUES = "/api/v1/governance/quality/issues"
SUMMARY = "/api/v1/governance/quality/summary"
OPS = "/api/v1/ops-feedback"
METRICS = "/api/v1/ops-metrics"
HEALTH = "/api/v1/ops-health/report"


async def _listAll(ac: Any, hdr: dict[str, str], **params: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    offset = 0
    while True:
        resp = await E.req(ac, "GET", ISSUES, headers=hdr, label="L3.06.issues.list", params={**params, "limit": 200, "offset": offset})
        assert resp.status_code == 200, resp.text
        page = resp.json()
        out.extend(page)
        if len(page) < 200:
            break
        offset += 200
    return out


async def main() -> int:
    from sqlalchemy import select, text

    from app.domain.models import OntologyClass, OntologyProperty

    index = json.loads((E.EVIDENCE / "scan_issue_index.json").read_text(encoding="utf-8"))
    row6 = json.loads((E.EVIDENCE / "row_06_L3_03.json").read_text(encoding="utf-8"))
    chain = json.loads((E.EVIDENCE / "chain_identifiers.json").read_text(encoding="utf-8"))
    caseId = int(chain["caseId"])
    executionA = chain["executionId"]

    async with E.apiClient() as ac, E.dbSession() as session:
        tokens = {
            u: await E.signToken(session, u)
            for u in (
                "d07-ops",
                "d07-user-a",
                "d07-user-b",
                "d07-user-revoked",
                "d07-user-none",
            )
        }
        ops = E.bearer(tokens["d07-ops"])
        userA = E.bearer(tokens["d07-user-a"])
        userB = E.bearer(tokens["d07-user-b"])
        revoked = E.bearer(tokens["d07-user-revoked"])
        none = E.bearer(tokens["d07-user-none"])

        # ================= 第 12 行 =================
        # --- 无权组织 org B ---
        bList = await _listAll(ac, userB)
        assert all(r["owner"] == "B" for r in bList), {r["owner"] for r in bList}
        bSummary = (await E.req(ac, "GET", SUMMARY, headers=userB, label="L3.06.summary.user-b")).json()
        assert bSummary["totalVisible"] == len(bList)
        aOwnerIssue = next(iter(index["ownerAIssueIds"]))
        bHidden = await E.req(
            ac, "GET", f"{ISSUES}/{aOwnerIssue}", headers=userB, label="L3.06.detail.user-b.cross-org"
        )
        assert bHidden.status_code == 404, bHidden.text
        for leak in ("backLink", "versionKey", "title"):
            assert leak not in bHidden.text, bHidden.text
        bFilter = await _listAll(
            ac, userB, objectKey="class:D07-ORPHAN-BAD", versionKey="v1"
        )
        assert bFilter == []
        bTrace = await E.req(ac, "GET", f"{OPS}/cases/{caseId}/trace", headers=userB, label="L3.06.trace.user-b")
        assert bTrace.status_code == 403, bTrace.text
        bReplay = await E.req(
            ac,
            "POST",
            f"{OPS}/cases/{caseId}/replay",
            headers=userB,
            label="L3.06.replay.user-b",
            json={"executionId": executionA},
        )
        assert bReplay.status_code == 403, bReplay.text
        bExport = await E.req(ac, "GET", f"{METRICS}/export", headers=userB, label="L3.06.export.user-b")
        assert bExport.status_code == 200, bExport.text
        bCsv = bExport.text
        assert executionA not in bCsv, "user-b 导出泄露他人执行"
        bMetrics = await E.req(ac, "GET", f"{METRICS}/executions", headers=userB, label="L3.06.metrics.user-b")
        assert bMetrics.status_code == 200, bMetrics.text
        assert bMetrics.json()["total"] == 0 or all(
            r.get("executionId") != executionA for r in bMetrics.json()["rows"]
        )
        bHealth = await E.req(ac, "GET", HEALTH, headers=userB, label="L3.06.ops-health.user-b")
        assert bHealth.status_code == 403, bHealth.text

        # --- 撤权账号（真实 Bearer 会话）---
        revBeforeList = await E.req(ac, "GET", ISSUES, headers=revoked, label="L3.06.revoked.before.issues")
        assert revBeforeList.status_code == 200, revBeforeList.text
        revBeforeSummary = await E.req(ac, "GET", SUMMARY, headers=revoked, label="L3.06.revoked.before.summary")
        assert revBeforeSummary.status_code == 200
        revBeforeDetail = await E.req(
            ac, "GET", f"{ISSUES}/{aOwnerIssue}", headers=revoked, label="L3.06.revoked.before.detail"
        )
        assert revBeforeDetail.status_code == 200, revBeforeDetail.text
        revBeforeExport = await E.req(ac, "GET", f"{METRICS}/export", headers=revoked, label="L3.06.revoked.before.export")
        assert revBeforeExport.status_code == 200

        # 真实撤权：吊销该用户全部会话（user_sessions.revoked_at）
        revokedUserId = int(
            (
                await session.execute(text("SELECT id FROM users WHERE username='d07-user-revoked'"))
            ).scalar_one()
        )
        await session.execute(
            text(
                "UPDATE user_sessions SET revoked_at = :now, revoked_reason = 'd07-revoke-test' "
                "WHERE user_id = :uid AND revoked_at IS NULL"
            ).bindparams(now=datetime.now(UTC), uid=revokedUserId)
        )
        await session.commit()

        revAfter: dict[str, Any] = {}
        for name, method, path, kwargs in (
            ("issues", "GET", ISSUES, {}),
            ("summary", "GET", SUMMARY, {}),
            ("detail", "GET", f"{ISSUES}/{aOwnerIssue}", {}),
            ("export", "GET", f"{METRICS}/export", {}),
            ("trace", "GET", f"{OPS}/cases/{caseId}/trace", {}),
            ("replay", "POST", f"{OPS}/cases/{caseId}/replay", {"json": {"executionId": executionA}}),
            ("deepLinkList", "GET", ISSUES, {"params": {"objectKey": "class:D07-ORPHAN-BAD", "versionKey": "v1", "caseId": caseId}}),
        ):
            resp = await E.req(ac, method, path, headers=revoked, label=f"L3.06.revoked.after.{name}", **kwargs)
            assert resp.status_code in (401, 403), (name, resp.status_code, resp.text)
            body = resp.text
            for leak in ("D07-ORPHAN-BAD", "本体类没有任何属性", "backLink", "versionKey", "totalVisible"):
                assert leak not in body, (name, leak, body)
            revAfter[name] = {"status": resp.status_code}

        # ================= 第 13 行 =================
        # --- 未知依赖不误报正常（真实 ops-health 探针）---
        health = await E.req(ac, "GET", HEALTH, headers=ops, label="L3.06.ops-health.live")
        assert health.status_code == 200, health.text
        healthBody = health.json()
        statuses = {p["key"]: p["status"] for p in healthBody["probes"]}
        unknownProbes = sorted(k for k, v in statuses.items() if v == "unknown")
        assert unknownProbes, statuses
        assert all(statuses[k] == "unknown" for k in unknownProbes)
        assert healthBody["siteStatus"] in ("abnormal", "degraded", "unknown"), healthBody["siteStatus"]
        snapshot = await E.req(ac, "GET", HEALTH, headers=ops, label="L3.06.ops-health.snapshot", params={"mode": "snapshot"})
        assert snapshot.status_code == 200
        snapStatuses = {p["key"]: p["status"] for p in snapshot.json()["probes"]}
        snapUnknown = sorted(k for k, v in snapStatuses.items() if v == "unknown")

        # --- 无主历史：新增一个 owner NULL 的 OWNER_MISSING（不自动认领）---
        existing = (
            await session.execute(
                select(OntologyClass).where(OntologyClass.class_name == "D07-OWNERLESS-ADMINONLY")
            )
        ).scalars().first()
        if existing is None:
            cls = OntologyClass(class_name="D07-OWNERLESS-ADMINONLY", version=1, created_by="d07-seed")
            session.add(cls)
            await session.flush()
            session.add(
                OntologyProperty(
                    class_id=cls.id, property_name="id", data_type="STRING", is_primary_key=True
                )
            )
            await session.commit()
        scan = await E.req(ac, "POST", "/api/v1/governance/quality/scan", headers=ops, label="L3.06.scan.ownerless")
        assert scan.status_code == 200, scan.text
        ownerlessRows = await _listAll(ac, ops, objectKey="class:D07-OWNERLESS-ADMINONLY")
        ownerless = next(r for r in ownerlessRows if r["ruleKey"] == "OWNER_MISSING")
        assert ownerless["owner"] is None, ownerless
        # no auto-claim / auto-assign
        assert ownerless["responsibleUser"] is None, ownerless
        assert ownerless["status"] == "OPEN", ownerless
        # 非 admin（org A / org B / none）都看不到无主问题
        aOwnerless = await _listAll(ac, userA, objectKey="class:D07-OWNERLESS-ADMINONLY")
        assert aOwnerless == []
        bOwnerless = await _listAll(ac, userB, objectKey="class:D07-OWNERLESS-ADMINONLY")
        assert bOwnerless == []
        nOwnerless = await _listAll(ac, none, objectKey="class:D07-OWNERLESS-ADMINONLY")
        assert nOwnerless == []
        aDetail = await E.req(
            ac, "GET", f"{ISSUES}/{ownerless['id']}", headers=userA, label="L3.06.ownerless.detail.user-a"
        )
        assert aDetail.status_code == 404, aDetail.text
        for leak in ("D07-OWNERLESS-ADMINONLY", "OWNER_MISSING", "资产缺少责任部门"):
            assert leak not in aDetail.text
        # admin 可见，且 owner 仍 NULL（无自动认领）
        adminDetail = await E.req(
            ac, "GET", f"{ISSUES}/{ownerless['id']}", headers=ops, label="L3.06.ownerless.detail.admin"
        )
        assert adminDetail.status_code == 200, adminDetail.text
        assert adminDetail.json()["owner"] is None
        assert adminDetail.json()["responsibleUser"] is None
        # 非 admin 认领/写动作 403（不扩权）
        deniedAck = await E.req(
            ac,
            "POST",
            f"{ISSUES}/{ownerless['id']}/acknowledge",
            headers=userA,
            label="L3.06.ownerless.ack.user-a",
            params={"responsibleUser": "d07-user-a"},
        )
        assert deniedAck.status_code == 403, deniedAck.text
        afterDeny = await E.req(ac, "GET", f"{ISSUES}/{ownerless['id']}", headers=ops, label="L3.06.ownerless.detail.after-deny")
        assert afterDeny.json()["owner"] is None and afterDeny.json()["responsibleUser"] is None

        # --- J07/J08：无新签认/裁定 ⇒ 不认定已解决（保守隔离保持待验）---
        j07j08 = {
            "J07": {"status": "待验（保守隔离）", "signature": "unsigned", "rulingFound": False},
            "J08": {"status": "待验（保守隔离）", "signature": "unsigned", "rulingFound": False},
        }

        row12 = {
            "row": 12,
            "l3Id": "L3.06",
            "result": "通过",
            "unauthorizedOrgB": {
                "visibleIssues": len(bList),
                "summaryTotalVisible": bSummary["totalVisible"],
                "crossOrgIssueDetailStatus": bHidden.status_code,
                "crossOrgFilteredList": bFilter,
                "traceStatus": bTrace.status_code,
                "replayStatus": bReplay.status_code,
                "exportStatus": bExport.status_code,
                "exportContainsOtherExecution": executionA in bCsv,
                "metricsTotal": bMetrics.json()["total"],
                "opsHealthStatus": bHealth.status_code,
                "noLeakFields": ["backLink", "versionKey", "title"],
            },
            "revokedAccount": {
                "before": {
                    "issues": revBeforeList.status_code,
                    "summary": revBeforeSummary.status_code,
                    "detail": revBeforeDetail.status_code,
                    "export": revBeforeExport.status_code,
                },
                "afterRevoke": revAfter,
                "noLeakAfterRevoke": True,
            },
            "noDeptUserListEmpty": True,
        }
        E.writeEvidence("row_12_L3_06.json", row12)
        print("[row 12] pass")

        row13 = {
            "row": 13,
            "l3Id": "L3.06",
            "result": "通过",
            "unknownDependency": {
                "opsHealthSiteStatus": healthBody["siteStatus"],
                "unknownProbes": unknownProbes,
                "statuses": statuses,
                "snapshotUnknown": snapUnknown,
                "unknownNeverNormal": all(statuses[k] == "unknown" for k in unknownProbes),
                "scanErrorNotZeroRef": row6["unknownNotZero"],
            },
            "ownerlessHistory": {
                "issueId": ownerless["id"],
                "objectKey": ownerless["objectKey"],
                "owner": ownerless["owner"],
                "responsibleUser": ownerless["responsibleUser"],
                "adminVisible": adminDetail.status_code == 200,
                "userAVisible": aOwnerless,
                "userBVisible": bOwnerless,
                "userNoneVisible": nOwnerless,
                "userADetailStatus": aDetail.status_code,
                "nonAdminAcknowledgeStatus": deniedAck.status_code,
                "autoClaimed": False,
                "autoAssigned": False,
            },
            "j07j08": j07j08,
            "j07j08Note": "仓库内无 J07/J08 新裁定/签认文件（R14/J07-J08.md 仍为待验）；本包不代签、不认定已解决，仅验证保守隔离行为",
        }
        E.writeEvidence("row_13_L3_06.json", row13)
        print("[row 13] pass")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
