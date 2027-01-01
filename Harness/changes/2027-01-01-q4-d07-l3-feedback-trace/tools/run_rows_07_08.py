"""Q4-D07 · 第 7/8 行（L3.03 / L3.04）：指派四类维护者落库 + 责任人修订/审批/发布与差异。

- 第 7 行：把真实扫描产生的已确认问题分别指派给 数据 / 规则 / 本体 / 知识 维护者，
  责任人落库并在详情显示；非 admin 指派 403 零写入；反馈案件默认**不**归错数据
  （attribution 默认 null；显式归因才写，非法值 422）；同键开放问题不重复。
- 第 8 行：维护者在授权维护页（业务规则 REST）修订并审批发布：记录新版本号 /
  审批人 / 发布时间；无权限 403 零写入；整改前后差异（版本 diff）可查。
"""

from __future__ import annotations

import asyncio
import copy
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import d07_env as E  # noqa: E402

OPS = "/api/v1/ops-feedback"
ISSUES = "/api/v1/governance/quality/issues"
RULES = "/api/v1/business-rules"
NEW_RULE = "D07_FEEDBACK_FIX_RULE"


async def _listAll(ac: Any, hdr: dict[str, str], **params: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    offset = 0
    while True:
        resp = await E.req(ac, "GET", ISSUES, headers=hdr, label="L3.03.issues.list", params={**params, "limit": 200, "offset": offset})
        assert resp.status_code == 200, resp.text
        page = resp.json()
        out.extend(page)
        if len(page) < 200:
            break
        offset += 200
    return out


async def main() -> int:
    from sqlalchemy import select

    from app.domain.business_rule_models import BusinessRuleSet
    from app.services.business_rule.procurement_rules import PROCUREMENT_RULE_TEMPLATE

    chain = json.loads((E.EVIDENCE / "chain_identifiers.json").read_text(encoding="utf-8"))
    caseId = int(chain["caseId"])

    async with E.apiClient() as ac, E.dbSession() as session:
        tokens = {
            u: await E.signToken(session, u)
            for u in (
                "d07-ops",
                "d07-user-a",
                "d07-maint-data",
                "d07-maint-rule",
                "d07-maint-ontology",
                "d07-maint-knowledge",
            )
        }
        ops = E.bearer(tokens["d07-ops"])
        userA = E.bearer(tokens["d07-user-a"])

        # ================= 第 7 行 =================
        allIssues = await _listAll(ac, ops)
        byObjRule = {(r["objectKey"], r["ruleKey"]): r for r in allIssues}
        targets = [
            ("data", "d07-maint-data", ("class:D07-Q-BAD", "DQ_RULE_DUPLICATE")),
            ("rule", "d07-maint-rule", ("class:D07-Q-RECUR", "DQ_SCORE_LOW")),
            ("ontology", "d07-maint-ontology", ("class:D07-OWNER-BAD", "OWNER_MISSING")),
            ("knowledge", "d07-maint-knowledge", ("answer:D07-PAGE-A#60", "ANSWER_EVIDENCE_MISSING")),
        ]
        assignments: list[dict[str, Any]] = []
        for domain, maintainer, key in targets:
            issue = byObjRule.get(key)
            assert issue is not None, (key, sorted(byObjRule)[:5])
            # 非 admin 指派 ⇒ 403 且零写入
            denied = await E.req(
                ac,
                "POST",
                f"{ISSUES}/{issue['id']}/acknowledge",
                headers=userA,
                label="L3.03.acknowledge.non-admin",
                params={"responsibleUser": maintainer},
            )
            assert denied.status_code == 403, denied.text
            before = await E.req(ac, "GET", f"{ISSUES}/{issue['id']}", headers=ops, label="L3.03.detail.before")
            assert before.json()["responsibleUser"] is None or before.json()["responsibleUser"] != maintainer

            resp = await E.req(
                ac,
                "POST",
                f"{ISSUES}/{issue['id']}/acknowledge",
                headers=ops,
                label=f"L3.03.acknowledge.{domain}",
                params={"responsibleUser": maintainer},
            )
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["responsibleUser"] == maintainer, body
            assert body["status"] == "IN_PROGRESS", body
            detail = await E.req(ac, "GET", f"{ISSUES}/{issue['id']}", headers=ops, label="L3.03.detail.after")
            assert detail.json()["responsibleUser"] == maintainer
            assignments.append(
                {
                    "domain": domain,
                    "maintainer": maintainer,
                    "issueId": issue["id"],
                    "objectKey": issue["objectKey"],
                    "ruleKey": issue["ruleKey"],
                    "versionKey": issue["versionKey"],
                    "nonAdminStatus": denied.status_code,
                    "statusAfterAssign": body["status"],
                    "responsibleUserPersisted": detail.json()["responsibleUser"],
                }
            )

        # 同键开放问题不重复（指派前后各一条）
        afterAssign = await _listAll(ac, ops)
        keys = [(r["objectKey"], r["ruleKey"], r["versionKey"]) for r in afterAssign]
        assert len(keys) == len(set(keys))
        for item in assignments:
            same = [
                r for r in afterAssign
                if r["objectKey"] == item["objectKey"]
                and r["ruleKey"] == item["ruleKey"]
                and r["versionKey"] == item["versionKey"]
            ]
            assert len(same) == 1, same

        # 未定位原因不得默认归错数据：案件默认 attribution=null；非法归因 422；显式归因才写
        caseDetail = await E.req(ac, "GET", f"{OPS}/cases/{caseId}", headers=ops, label="L3.03.case.detail")
        assert caseDetail.status_code == 200, caseDetail.text
        caseBefore = caseDetail.json()["case"]
        assert caseBefore["attribution"] is None, caseBefore
        badAttr = await E.req(
            ac,
            "POST",
            f"{OPS}/cases/{caseId}/attribution",
            headers=ops,
            label="L3.03.attribution.invalid",
            json={"attribution": "AUTO_BLAME_DATA"},
        )
        assert badAttr.status_code == 422, badAttr.text
        stillOpen = await E.req(ac, "GET", f"{OPS}/cases/{caseId}", headers=ops, label="L3.03.case.still-open")
        assert stillOpen.json()["case"]["state"] == "OPEN"
        assert stillOpen.json()["case"]["attribution"] is None
        attributed = await E.req(
            ac,
            "POST",
            f"{OPS}/cases/{caseId}/attribution",
            headers=ops,
            label="L3.03.attribution.explicit",
            json={
                "attribution": "DATA_QUALITY",
                "ownerPackage": "D07",
                "note": "根因已定位：隔离副本 ai_application_dataset_row A:PO02:10 映射错误（见 row_01 injection）",
                "firstFailureNote": "A:PO02:10 被计入逾期（错误映射）",
            },
        )
        assert attributed.status_code == 200, attributed.text
        attrBody = attributed.json()
        assert attrBody["state"] == "ATTRIBUTED" and attrBody["attribution"] == "DATA_QUALITY"

        row7 = {
            "row": 7,
            "l3Id": "L3.03",
            "result": "通过",
            "assignments": assignments,
            "sameKeyOpenDuplicates": 0,
            "attribution": {
                "defaultBeforeAttribution": caseBefore["attribution"],
                "invalidAttributionStatus": badAttr.status_code,
                "stateAfterInvalid": stillOpen.json()["case"]["state"],
                "explicit": {
                    "attribution": attrBody["attribution"],
                    "ownerPackage": attrBody["ownerPackage"],
                    "state": attrBody["state"],
                    "noteRecorded": bool(attrBody.get("attributionNote")),
                },
            },
        }
        E.writeEvidence("row_07_L3_03.json", row7)
        print(f"[row 07] pass assigned={len(assignments)}")

        # ================= 第 8 行 =================
        definition = copy.deepcopy(PROCUREMENT_RULE_TEMPLATE)
        definition["code"] = NEW_RULE
        definition["name"] = "D07 反馈整改规则 v1"
        definition["description"] = "D07 隔离整改演练：v1 初始定义（不进入正式业务规则集）。"

        # 无权限创建/修订/审批/发布 ⇒ 403 零写入
        deniedCreate = await E.req(
            ac, "POST", RULES, headers=userA, label="L3.04.rule.create.non-admin", json={"definition": definition}
        )
        assert deniedCreate.status_code == 403, deniedCreate.text

        created = await E.req(
            ac, "POST", RULES, headers=ops, label="L3.04.rule.create.v1", json={"definition": definition}
        )
        assert created.status_code == 201, created.text
        v1 = created.json()
        assert v1["version"] == 1 and v1["status"] == "DRAFT"
        assert v1["createdBy"] == "d07-ops"

        deniedUpdate = await E.req(
            ac,
            "PUT",
            f"{RULES}/{NEW_RULE}",
            headers=userA,
            label="L3.04.rule.update.non-admin",
            json={"definition": definition},
        )
        assert deniedUpdate.status_code == 403, deniedUpdate.text

        # 审批人 ≠ 创建人（四眼）：d07-maint-rule 审批
        approved1 = await E.req(
            ac, "POST", f"{RULES}/{NEW_RULE}/approve", headers=E.bearer(tokens["d07-maint-rule"]), label="L3.04.rule.approve.v1"
        )
        assert approved1.status_code == 200, approved1.text
        a1 = approved1.json()
        assert a1["status"] == "APPROVED" and a1["approvedBy"] == "d07-maint-rule"

        # 发布人 d07-ops（审批≠发布）
        published1 = await E.req(
            ac,
            "POST",
            f"{RULES}/{NEW_RULE}/publish",
            headers=ops,
            label="L3.04.rule.publish.v1",
            json={"effective_from": "2027-01-01", "effective_to": "2028-01-01"},
        )
        assert published1.status_code == 200, published1.text
        p1 = published1.json()
        assert p1["status"] == "PUBLISHED" and p1["publishedBy"] == "d07-ops"

        # 修订：v2 草稿（修改描述/名称 ⇒ 可 diff）
        definition2 = copy.deepcopy(definition)
        definition2["name"] = "D07 反馈整改规则 v2（整改后）"
        definition2["description"] = "D07 隔离整改演练：v2 仅修正描述与阈值说明（唯一变化）。"
        draft2 = await E.req(
            ac, "POST", RULES, headers=ops, label="L3.04.rule.create.v2", json={"definition": definition2}
        )
        assert draft2.status_code == 201, draft2.text
        d2 = draft2.json()
        assert d2["version"] == 2 and d2["status"] == "DRAFT"

        deniedApprove = await E.req(
            ac, "POST", f"{RULES}/{NEW_RULE}/approve", headers=userA, label="L3.04.rule.approve.non-admin"
        )
        assert deniedApprove.status_code == 403, deniedApprove.text
        deniedPublish = await E.req(
            ac,
            "POST",
            f"{RULES}/{NEW_RULE}/publish",
            headers=userA,
            label="L3.04.rule.publish.non-admin",
            json={"effective_from": "2028-01-01", "effective_to": "2029-01-01"},
        )
        assert deniedPublish.status_code == 403, deniedPublish.text

        approved2 = await E.req(
            ac, "POST", f"{RULES}/{NEW_RULE}/approve", headers=E.bearer(tokens["d07-maint-rule"]), label="L3.04.rule.approve.v2"
        )
        assert approved2.status_code == 200, approved2.text
        published2 = await E.req(
            ac,
            "POST",
            f"{RULES}/{NEW_RULE}/publish",
            headers=ops,
            label="L3.04.rule.publish.v2",
            json={"effective_from": "2028-01-01", "effective_to": "2029-01-01"},
        )
        assert published2.status_code == 200, published2.text
        p2 = published2.json()
        assert p2["version"] == 2 and p2["status"] == "PUBLISHED"
        assert p2["approvedBy"] == "d07-maint-rule" and p2["publishedBy"] == "d07-ops"

        ruleRows = (
            await session.execute(
                select(BusinessRuleSet)
                .where(BusinessRuleSet.code == NEW_RULE)
                .order_by(BusinessRuleSet.version)
            )
        ).scalars().all()
        assert [int(r.version) for r in ruleRows] == [1, 2]
        persistedTimestamps = {
            int(r.version): {
                "createdBy": r.created_by,
                "approvedBy": r.approved_by,
                "approvedAt": r.approved_at.isoformat() if r.approved_at else None,
                "publishedBy": r.published_by,
                "publishedAt": r.published_at.isoformat() if r.published_at else None,
                "status": r.status,
                "effectiveFrom": r.effective_from.isoformat() if r.effective_from else None,
                "effectiveTo": r.effective_to.isoformat() if r.effective_to else None,
            }
            for r in ruleRows
        }
        versions = await E.req(ac, "GET", f"{RULES}/{NEW_RULE}", headers=ops, label="L3.04.rule.versions")
        assert versions.status_code == 200, versions.text
        vlist = versions.json()
        assert sorted(int(v["version"]) for v in vlist) == [1, 2]
        assert all(v["approvedBy"] == "d07-maint-rule" for v in vlist)
        assert all(v["publishedBy"] == "d07-ops" for v in vlist)

        diff = await E.req(
            ac,
            "GET",
            f"{RULES}/{NEW_RULE}/diff",
            headers=ops,
            label="L3.04.rule.diff",
            params={"from_version": 1, "to_version": 2},
        )
        assert diff.status_code == 200, diff.text
        diffBody = diff.json()
        assert diffBody["fromVersion"] == 1 and diffBody["toVersion"] == 2
        assert diffBody["table"], diffBody

        row8 = {
            "row": 8,
            "l3Id": "L3.04",
            "result": "通过",
            "ruleCode": NEW_RULE,
            "revision": {
                "v1": {
                    "status": p1["status"],
                    "createdBy": v1["createdBy"],
                    "approvedBy": p1["approvedBy"],
                    "approvedByDb": persistedTimestamps[1]["approvedBy"],
                    "approvedAt": persistedTimestamps[1]["approvedAt"],
                    "publishedBy": p1["publishedBy"],
                    "publishedAt": persistedTimestamps[1]["publishedAt"],
                    "digest": p1["digest"],
                },
                "v2": {
                    "status": p2["status"],
                    "createdBy": p2["createdBy"],
                    "approvedBy": p2["approvedBy"],
                    "approvedAt": persistedTimestamps[2]["approvedAt"],
                    "publishedBy": p2["publishedBy"],
                    "publishedAt": persistedTimestamps[2]["publishedAt"],
                    "digest": p2["digest"],
                },
            },
            "fourEyes": {"creator": "d07-ops", "approver": "d07-maint-rule", "publisher": "d07-ops"},
            "persistedTimestamps": persistedTimestamps,
            "beforeAfterDiff": diffBody,
            "unauthorizedZeroWrite": {
                "nonAdminCreate": deniedCreate.status_code,
                "nonAdminUpdate": deniedUpdate.status_code,
                "nonAdminApprove": deniedApprove.status_code,
                "nonAdminPublish": deniedPublish.status_code,
                "versionsAfter": [int(v["version"]) for v in vlist],
            },
        }
        E.writeEvidence("row_08_L3_04.json", row8)
        print("[row 08] pass")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
