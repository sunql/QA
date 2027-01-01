"""D05 · L2.02（RULE 候选 #5/#6/#4/#7）+ L2.04 #12 规则审阅/发布与边界样本。

顺序（状态机决定，不能乱）:
1. #6  RULE 候选普通接受/修改 → 409（零写入）；普通用户 → 403；
2. #5  from-candidate(真候选 #16，definition 为自然语言) → 422 RULE_REVIEW_DEFINITION_INVALID；
3. #4  from-candidate(真候选 #55，v4 建模产出，definition 为决策表对象) → 201 DRAFT；
4. #12 四眼/顺序/仅 PUBLISHED 可执行/发布/边界样本求值。
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import q4d05_env as E

RULE_BASE = "/api/v1/business-rules"
CRUD_CAND = "/api/v1/ontology-modeling/candidates"
RULE_CAND = 55  # v4 真实建模产出（run 5），definition 为对象
INVALID_CAND = 16  # 5433 克隆的真实候选（prompt v2），definition 为自然语言字符串
EFFECTIVE_FROM = "2027-01-01"
EFFECTIVE_TO = "2028-01-01"


def _dbCountsViaSql() -> dict:
    """直接读隔离库（零写入）。"""
    import subprocess

    sql = (
        "select json_build_object("
        "'rules', (select count(*) from business_rule_set),"
        "'drafts', (select count(*) from knowledge_draft_change),"
        "'cand55Status', (select status from modeling_candidate where id=55),"
        "'cand55DraftRef', (select draft_ref from modeling_candidate where id=55),"
        "'cand16Status', (select status from modeling_candidate where id=16),"
        "'cand16DraftRef', (select draft_ref from modeling_candidate where id=16),"
        "'cand16Revision', (select revision_count from modeling_candidate where id=16),"
        "'cand16Events', (select count(*) from modeling_candidate_event where candidate_id=16),"
        "'cand55Events', (select count(*) from modeling_candidate_event where candidate_id=55),"
        "'releases', (select count(*) from semantic_release)"
        ");"
    )
    out = subprocess.run(
        [
            "psql", "-h", "localhost", "-p", "5434", "-U", "qa_user",
            "-d", "qa_metadata_test_q4d05", "-Atc", sql,
        ],
        env={"PGPASSWORD": os.environ.get("PGPASSWORD", ""), "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"},
        capture_output=True, text=True, check=True,
    )
    return json.loads(out.stdout.strip())


def _detailCode(resp) -> str | None:
    try:
        detail = resp.json().get("detail")
        if isinstance(detail, dict):
            return detail.get("code")
    except Exception:  # noqa: BLE001
        return None
    return None


async def main() -> int:
    out: dict = {"ids": {"ruleCandidate": RULE_CAND, "invalidCandidate": INVALID_CAND}}
    out["pre"] = _dbCountsViaSql()
    async with E.apiClient() as ac:
        # ---- pre: rule candidate 真实回读 ----
        pre55 = await E.req(ac, "GET", f"{CRUD_CAND}/{RULE_CAND}", identity="admin", label="L2.02-6.pre-cand55")
        pre16 = await E.req(ac, "GET", f"{CRUD_CAND}/{INVALID_CAND}", identity="admin", label="L2.02-6.pre-cand16")
        out["pre"]["cand55"] = pre55.json()
        out["pre"]["cand16"] = pre16.json()
        assert pre55.json()["status"] == "PROPOSED"
        assert pre16.json()["status"] == "PROPOSED"

        # ---- L2.02 第6行：RULE 普通接受/修改 409 零写入；普通用户 403 ----
        row6: dict = {}
        a55 = await E.req(ac, "POST", f"{CRUD_CAND}/{RULE_CAND}/accept", identity="admin",
                          label="L2.02-6.admin-accept-rule-55", json={"note": "尝试普通接受"})
        row6["accept55"] = {"status": a55.status_code, "body": a55.json()}
        m55 = await E.req(ac, "POST", f"{CRUD_CAND}/{RULE_CAND}/modify", identity="admin",
                          label="L2.02-6.admin-modify-rule-55", json={"payloadPatch": {"description": "x"}})
        row6["modify55"] = {"status": m55.status_code, "body": m55.json()}
        a16 = await E.req(ac, "POST", f"{CRUD_CAND}/{INVALID_CAND}/accept", identity="admin",
                          label="L2.02-6.admin-accept-rule-16", json={"note": "尝试普通接受"})
        row6["accept16"] = {"status": a16.status_code, "body": a16.json()}
        m16 = await E.req(ac, "POST", f"{CRUD_CAND}/{INVALID_CAND}/modify", identity="admin",
                          label="L2.02-6.admin-modify-rule-16", json={"payloadPatch": {"description": "x"}})
        row6["modify16"] = {"status": m16.status_code, "body": m16.json()}
        # 普通用户
        oacc = await E.req(ac, "POST", f"{CRUD_CAND}/{RULE_CAND}/accept", identity="ordinary",
                           label="L2.02-6.ordinary-accept-rule-55", json={"note": "普通用户"})
        omod = await E.req(ac, "POST", f"{CRUD_CAND}/{RULE_CAND}/modify", identity="ordinary",
                           label="L2.02-6.ordinary-modify-rule-55", json={"payloadPatch": {"description": "x"}})
        ocand = await E.req(ac, "GET", f"{CRUD_CAND}/{RULE_CAND}", identity="ordinary",
                            label="L2.02-6.ordinary-get-cand55")
        row6["ordinaryAccept"] = {"status": oacc.status_code, "body": oacc.json()}
        row6["ordinaryModify"] = {"status": omod.status_code, "body": omod.json()}
        row6["ordinaryGetCandidate"] = {"status": ocand.status_code, "body": ocand.json()}
        # 零写入读回（状态 / draft_ref / 事件数 / 规则数 / 草稿数）
        after6 = _dbCountsViaSql()
        row6["zeroWrite"] = {
            "before": {k: out["pre"][k] for k in (
                "rules", "drafts", "cand55Status", "cand55DraftRef",
                "cand16Status", "cand16DraftRef", "cand16Revision", "cand16Events", "cand55Events")},
            "after": {k: after6[k] for k in (
                "rules", "drafts", "cand55Status", "cand55DraftRef",
                "cand16Status", "cand16DraftRef", "cand16Revision", "cand16Events", "cand55Events")},
        }
        out["L2_02_row6"] = row6

        # ---- L2.02 第5行：真候选 #16（definition 自然语言）→ 422 INVALID；缺定义素材缺口登记 ----
        row5: dict = {}
        c16 = await E.req(ac, "POST", f"{RULE_BASE}/from-candidate/{INVALID_CAND}", identity="admin",
                          label="L2.02-5.from-candidate-16-invalid-def")
        row5["fromCandidate16"] = {"status": c16.status_code, "body": c16.json()}
        cand16After = await E.req(ac, "GET", f"{CRUD_CAND}/{INVALID_CAND}", identity="admin",
                                  label="L2.02-5.cand16-after")
        row5["cand16After"] = cand16After.json()
        rules16 = await E.req(ac, "GET", RULE_BASE, identity="admin",
                              label="L2.02-5.list-rules-after-422", params={"code": "UNIT_MISMATCH_CHECK"})
        row5["rulesForUnitMismatchAfter"] = rules16.json()
        row5["missingDefinitionCandidate"] = {
            "available": False,
            "reason": (
                "5433 克隆的真实候选仅 #16（definition 为自然语言字符串 ⇒ INVALID，非 MISSING）；"
                "本包两次真实 v4 建模（run 4/5）产出 13/26 条候选，唯一 RULE #55 的 definition 为合法对象；"
                "未产出「缺 definition 字段」的真实 RULE 候选 ⇒ 不得以合成候选冒充（L2.02 #7）。"
            ),
            "deliverable": "deliverables/l2-02-missing-definition-gap.md",
        }
        out["L2_02_row5"] = row5

        # ---- L2.02 第4行：#55 → 201 DRAFT（draftRef=rule:PO_TOTAL_QTY_CHECK@1）----
        row4: dict = {}
        ordConv = await E.req(ac, "POST", f"{RULE_BASE}/from-candidate/{RULE_CAND}", identity="ordinary",
                              label="L2.02-4.ordinary-from-candidate-55")
        row4["ordinaryFromCandidate"] = {"status": ordConv.status_code, "body": ordConv.json()}
        c55 = await E.req(ac, "POST", f"{RULE_BASE}/from-candidate/{RULE_CAND}", identity="admin",
                          label="L2.02-4.admin-from-candidate-55")
        row4["adminFromCandidate"] = {"status": c55.status_code, "body": c55.json()}
        body = c55.json()
        draftRef = body.get("draftRef") or (body.get("rule") or {}).get("draftRef")
        code = (body.get("rule") or {}).get("code") or "PO_TOTAL_QTY_CHECK"
        row4["draftRef"] = draftRef
        row4["code"] = code
        # 双向可查
        cand55 = await E.req(ac, "GET", f"{CRUD_CAND}/{RULE_CAND}", identity="admin",
                             label="L2.02-4.cand55-after")
        row4["candidateAfter"] = {"status": cand55.status_code, "body": cand55.json()}
        rules = await E.req(ac, "GET", f"{RULE_BASE}/{code}", identity="admin",
                            label="L2.02-4.get-rule")
        row4["ruleVersions"] = {"status": rules.status_code, "body": rules.json()}
        review = await E.req(ac, "GET", f"{RULE_BASE}/{code}/review", identity="admin",
                             label="L2.02-4.get-rule-review")
        row4["ruleReview"] = {"status": review.status_code, "body": review.json()}
        approved = await E.req(ac, "GET", f"{RULE_BASE}/approved", identity="admin",
                               label="L2.02-4.approved-list")
        row4["approvedList"] = {"status": approved.status_code,
                                "codes": [(i.get("code"), i.get("version"), i.get("status"))
                                          for i in (approved.json() or [])]}
        # 幂等/重复：再次 from-candidate #55 ⇒ 409（不新增规则版本/事件）
        dup = await E.req(ac, "POST", f"{RULE_BASE}/from-candidate/{RULE_CAND}", identity="admin",
                          label="L2.02-4.admin-from-candidate-55-repeat")
        row4["repeatFromCandidate"] = {"status": dup.status_code, "body": dup.json()}
        after4 = _dbCountsViaSql()
        row4["dbAfter"] = after4
        out["L2_02_row4"] = row4

        # ---- L2.04 第12行（规则侧）----
        row12: dict = {}
        version = ((row4["ruleVersions"]["body"] or [{}])[0]).get("version")
        row12["ruleCode"] = code
        row12["draftVersion"] = version
        # DRAFT 不可执行（无 PUBLISHED）⇒ evaluate 404
        evDraft = await E.req(ac, "POST", f"{RULE_BASE}/{code}/evaluate", identity="admin",
                              label="L2.04-12.evaluate-while-draft",
                              json={"facts": [{"factId": "F1", "fields": {"orderQty": 5, "openQty": 1}}]})
        row12["evaluateWhileDraft"] = {"status": evDraft.status_code, "body": evDraft.json()}
        # 四眼：creator=admin 不得自批；先生成另一条规则草稿测四眼负例 + 顺序负例
        import copy as _copy
        sys.path.insert(0, str(E.BACKEND))
        from app.services.business_rule.procurement_rules import (
            PROCUREMENT_RULE_TEMPLATE,
        )
        other = _copy.deepcopy(PROCUREMENT_RULE_TEMPLATE)
        other["code"] = "Q4D05_ORDER_CHECK"
        other["name"] = "Q4-D05 顺序/四眼负例规则"
        createOther = await E.req(ac, "POST", RULE_BASE, identity="admin",
                                  label="L2.04-12.create-other-rule-draft", json={"definition": other})
        row12["createOtherDraft"] = {"status": createOther.status_code, "body": createOther.json()}
        # 未审批即发布 ⇒ 409
        pubEarly = await E.req(ac, "POST", f"{RULE_BASE}/Q4D05_ORDER_CHECK/publish", identity="publisher",
                               label="L2.04-12.publish-before-approve",
                               json={"effectiveFrom": EFFECTIVE_FROM, "effectiveTo": EFFECTIVE_TO})
        row12["publishBeforeApprove"] = {"status": pubEarly.status_code, "body": pubEarly.json()}
        # 四眼：创建人 admin 自批 ⇒ 409
        selfApprove = await E.req(ac, "POST", f"{RULE_BASE}/Q4D05_ORDER_CHECK/approve", identity="admin",
                                  label="L2.04-12.self-approve-same-actor")
        row12["selfApprove"] = {"status": selfApprove.status_code, "body": selfApprove.json()}
        # 另一人 sunql 审批 ⇒ 200 APPROVED
        apprOther = await E.req(ac, "POST", f"{RULE_BASE}/Q4D05_ORDER_CHECK/approve", identity="approver",
                                label="L2.04-12.other-approver")
        row12["otherApprove"] = {"status": apprOther.status_code, "body": apprOther.json()}
        # APPROVED 未发布 ⇒ 不可执行（evaluate 404）
        evApproved = await E.req(ac, "POST", f"{RULE_BASE}/Q4D05_ORDER_CHECK/evaluate", identity="admin",
                                 label="L2.04-12.evaluate-while-approved",
                                 json={"facts": [{"factId": "F1", "fields": {"authoritativeOutcome": "NORMAL_OPEN", "openQty": 0}}]})
        row12["evaluateWhileApproved"] = {"status": evApproved.status_code, "body": evApproved.json()}

        # #55 转出的 DRAFT 按顺序审批（sunql）→ 发布（platuser）
        appr = await E.req(ac, "POST", f"{RULE_BASE}/{code}/approve", identity="approver",
                           label="L2.04-12.approve-rule-from-candidate")
        row12["approve"] = {"status": appr.status_code, "body": appr.json()}
        evApproved2 = await E.req(ac, "POST", f"{RULE_BASE}/{code}/evaluate", identity="admin",
                                  label="L2.04-12.evaluate-approved-before-publish",
                                  json={"facts": [{"factId": "F1", "fields": {"orderQty": 5, "openQty": 1}}]})
        row12["evaluateApprovedBeforePublish"] = {"status": evApproved2.status_code, "body": evApproved2.json()}
        pub = await E.req(ac, "POST", f"{RULE_BASE}/{code}/publish", identity="publisher",
                          label="L2.04-12.publish-rule-from-candidate",
                          json={"effectiveFrom": EFFECTIVE_FROM, "effectiveTo": EFFECTIVE_TO})
        row12["publish"] = {"status": pub.status_code, "body": pub.json()}
        evAfterPublish = await E.req(ac, "POST", f"{RULE_BASE}/{code}/evaluate", identity="admin",
                                     label="L2.04-12.evaluate-after-publish",
                                     json={"facts": [
                                         {"factId": "R1-hit", "fields": {"orderQty": 5, "openQty": 1}},
                                         {"factId": "R2-hit", "fields": {"orderQty": 0, "openQty": 0}},
                                     ]})
        row12["evaluateAfterPublish"] = {"status": evAfterPublish.status_code, "body": evAfterPublish.json()}
        approved2 = await E.req(ac, "GET", f"{RULE_BASE}/approved", identity="admin",
                                label="L2.04-12.approved-list-after-publish")
        row12["approvedListAfterPublish"] = [
            {k: i.get(k) for k in ("code", "version", "status", "approvedBy", "publishedBy",
                                   "effectiveFrom", "effectiveTo", "digest")}
            for i in (approved2.json() or [])
        ]
        out["L2_04_row12_rule"] = row12

        # ---- 真实批准规则 PROCUREMENT_LINE_JUDGEMENT v1 边界样本求值（D1/D2/对照）----
        asOf = "2026-12-14"
        def fact(fid, **fields):
            base = {"asOfDate": asOf, "supplierCode": "甲", "unit": "件", "orderQty": 50,
                    "receivedQty": 10, "overdueDays": None, "lineStatus": "OPEN"}
            base.update(fields)
            return {"factId": fid, "fields": {k: v for k, v in base.items() if v is not None}}
        facts = [
            fact("A:PO01:10", authoritativeOutcome="OVERDUE", expectedDate="2026-12-13",
                 openQty=30, orderQty=100, receivedQty=70, overdueDays=1, poNo="PO01", poLine="10"),
            fact("A:PO01:20", authoritativeOutcome="NORMAL_OPEN", expectedDate="2026-12-14",
                 openQty=40, orderQty=50, receivedQty=10, overdueDays=0, poNo="PO01", poLine="20"),
            fact("A:PO02:10", authoritativeOutcome="SETTLED", expectedDate="2026-12-12",
                 openQty=0, orderQty=60, receivedQty=60, overdueDays=0, poNo="PO02", poLine="10"),
            fact("A:PO03:10", authoritativeOutcome="MISSING_DATE", expectedDate=None,
                 openQty=20, orderQty=20, receivedQty=0, overdueDays=0, poNo="PO03", poLine="10"),
            fact("A:PO04:10", authoritativeOutcome="OVERDUE", expectedDate="2026-12-11",
                 openQty=30, orderQty=80, receivedQty=50, overdueDays=3, poNo="PO04", poLine="10"),
            fact("A:PO05:10", authoritativeOutcome="CLOSED_EXCLUDED", expectedDate="2026-12-10",
                 openQty=20, orderQty=20, receivedQty=0, overdueDays=0, poNo="PO05", poLine="10",
                 lineStatus="CLOSED"),
        ]
        ev1 = await E.req(ac, "POST", f"{RULE_BASE}/PROCUREMENT_LINE_JUDGEMENT/evaluate", identity="admin",
                          label="L2.04-12.evaluate-real-approved-rule-boundary",
                          json={"version": 1, "facts": facts})
        out["realRuleBoundary"] = {
            "rule": "PROCUREMENT_LINE_JUDGEMENT",
            "version": 1,
            "status": ev1.status_code,
            "results": ev1.json(),
        }
        # 已批准规则清单（回填 approved-rules 口径）
        approved3 = await E.req(ac, "GET", f"{RULE_BASE}/approved", identity="admin",
                                label="L2.04-12.approved-list-final")
        out["approvedRulesFinal"] = approved3.json()
        E.writeEvidence("l2_02_and_12_rule.json", out)
        print(json.dumps({
            "row6": {k: v.get("status") for k, v in out["L2_02_row6"].items() if isinstance(v, dict) and "status" in v},
            "row6zero": out["L2_02_row6"]["zeroWrite"]["before"] == out["L2_02_row6"]["zeroWrite"]["after"],
            "row5": out["L2_02_row5"]["fromCandidate16"]["status"],
            "row5code": _detailCode(c16),
            "row4": out["L2_02_row4"]["adminFromCandidate"]["status"],
            "draftRef": draftRef,
            "row4repeat": out["L2_02_row4"]["repeatFromCandidate"]["status"],
            "row4approvedList": out["L2_02_row4"]["approvedList"]["codes"],
            "r12_draftEval": row12["evaluateWhileDraft"]["status"],
            "r12_pubEarly": row12["publishBeforeApprove"]["status"],
            "r12_selfApprove": row12["selfApprove"]["status"],
            "r12_otherApprove": row12["otherApprove"]["status"],
            "r12_approvedEval": row12["evaluateWhileApproved"]["status"],
            "r12_approve": row12["approve"]["status"],
            "r12_approved2Eval": row12["evaluateApprovedBeforePublish"]["status"],
            "r12_publish": row12["publish"]["status"],
            "r12_evalAfter": row12["evaluateAfterPublish"]["status"],
            "r12_approved": [(i.get("code"), i.get("version")) for i in row12["approvedListAfterPublish"]],
            "boundary": [(r["factId"], r["conclusion"], r["matchedRowIds"]) for r in (ev1.json() or [])],
        }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
