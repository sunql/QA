"""D05 · 规则回滚演练（隔离库：PO_TOTAL_QTY_CHECK v1→v2→回滚到 v1）+ 锁定最终生效规则摘要 + 5433 只读核对。"""

from __future__ import annotations

import asyncio
import copy
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import q4d05_env as E

RULE_BASE = "/api/v1/business-rules"
DRILL_CODE = "PO_TOTAL_QTY_CHECK"
FORMAL_CODE = "PROCUREMENT_LINE_JUDGEMENT"
EFFECTIVE_FROM = "2027-01-01"
EFFECTIVE_TO = "2028-01-01"


def _psql(port: int, db: str, sql: str):
    out = subprocess.run(
        ["psql", "-h", "localhost", "-p", str(port), "-U", "qa_user", "-d", db, "-Atc", sql],
        env={"PGPASSWORD": os.environ.get("PGPASSWORD", ""), "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"},
        capture_output=True, text=True, check=True,
    )
    return json.loads(out.stdout.strip())


def isoRuleState() -> dict:
    return _psql(5434, "qa_metadata_test_q4d05",
                 "select json_build_object("
                 "'rows', (select coalesce(json_agg(json_build_object('code',code,'version',version,'status',status,"
                 "'createdBy',created_by,'approvedBy',approved_by,'publishedBy',published_by,"
                 "'effectiveFrom',effective_from,'effectiveTo',effective_to,'digest',digest) order by code,version),'[]'::json) "
                 "from business_rule_set),"
                 "'drafts', (select count(*) from knowledge_draft_change)"
                 ");")


def sharedState() -> dict:
    return _psql(5433, "qa_metadata",
                 "select json_build_object("
                 "'ruleRows', (select coalesce(json_agg(json_build_object('id',id,'code',code,'version',version,'status',status,'createdBy',created_by,'approvedBy',approved_by,'publishedBy',published_by,'effectiveFrom',effective_from,'effectiveTo',effective_to,'digest',digest) order by id),'[]'::json) from business_rule_set),"
                 "'modelingRun', (select count(*) from modeling_run),"
                 "'candidates', (select count(*) from modeling_candidate),"
                 "'candidateStatuses', (select coalesce(json_object_agg(status, cnt),'{}'::json) from (select status, count(*) cnt from modeling_candidate group by 1) x),"
                 "'drafts', (select count(*) from knowledge_draft_change),"
                 "'semrel', (select count(*) from semantic_release),"
                 "'classes', (select count(*) from ontology_class),"
                 "'relations', (select count(*) from ontology_relation),"
                 "'apps', (select count(*) from ai_application),"
                 "'datasets', (select count(*) from ai_application_dataset_row)"
                 ");")


async def main() -> int:
    out: dict = {"preIsolated": isoRuleState(), "preShared5433": sharedState()}
    async with E.apiClient() as ac:
        r: dict = {}
        # 取 v1 定义（真实候选 #55 转出的决策表）
        v1 = await E.req(ac, "GET", f"{RULE_BASE}/{DRILL_CODE}", identity="admin",
                         label="rule-rb.get-v1")
        r["v1Before"] = [(x.get("version"), x.get("status"), x.get("digest"),
                          x.get("effectiveFrom"), x.get("effectiveTo"))
                         for x in v1.json()]
        definition = copy.deepcopy(v1.json()[0]["definition"])
        # 1) 归档 v1
        ret = await E.req(ac, "POST", f"{RULE_BASE}/{DRILL_CODE}/retire", identity="publisher",
                          label="rule-rb.retire-v1")
        r["retire"] = {"status": ret.status_code, "body": {k: ret.json().get(k) for k in
                                                            ("code", "version", "status",
                                                             "effectiveFrom", "effectiveTo")}}
        # 2) 建 v2 草稿（定义小改动：说明变更）
        definition2 = copy.deepcopy(definition)
        definition2["description"] = (definition.get("description") or "") + "（v2 回滚演练）"
        mk = await E.req(ac, "POST", RULE_BASE, identity="admin",
                         label="rule-rb.create-v2-draft", json={"definition": definition2})
        r["createV2"] = {"status": mk.status_code,
                         "body": {k: mk.json().get(k) for k in ("code", "version", "status", "digest")}}
        appr = await E.req(ac, "POST", f"{RULE_BASE}/{DRILL_CODE}/approve", identity="approver",
                           label="rule-rb.approve-v2")
        r["approveV2"] = {"status": appr.status_code,
                          "body": {k: appr.json().get(k) for k in ("code", "version", "status", "approvedBy")}}
        pub = await E.req(ac, "POST", f"{RULE_BASE}/{DRILL_CODE}/publish", identity="publisher",
                          label="rule-rb.publish-v2",
                          json={"effectiveFrom": EFFECTIVE_FROM, "effectiveTo": EFFECTIVE_TO})
        r["publishV2"] = {"status": pub.status_code,
                          "body": {k: pub.json().get(k) for k in ("code", "version", "status",
                                                                  "publishedBy", "digest",
                                                                  "effectiveFrom", "effectiveTo")}}
        evV2 = await E.req(ac, "POST", f"{RULE_BASE}/{DRILL_CODE}/evaluate", identity="admin",
                           label="rule-rb.evaluate-default-after-v2",
                           json={"facts": [{"factId": "F1", "fields": {"orderQty": 5, "openQty": 1}}]})
        r["evaluateDefaultAfterV2"] = {"status": evV2.status_code,
                                       "ruleVersion": (evV2.json() or [{}])[0].get("ruleVersion"),
                                       "conclusion": (evV2.json() or [{}])[0].get("conclusion")}
        # 3) 回滚到 v1
        rb = await E.req(ac, "POST", f"{RULE_BASE}/{DRILL_CODE}/rollback", identity="publisher",
                         label="rule-rb.rollback-to-v1")
        r["rollback"] = {"status": rb.status_code,
                         "body": {k: rb.json().get(k) for k in ("code", "version", "status",
                                                                "publishedBy", "digest",
                                                                "effectiveFrom", "effectiveTo")}}
        ev = await E.req(ac, "POST", f"{RULE_BASE}/{DRILL_CODE}/evaluate", identity="admin",
                         label="rule-rb.evaluate-default-after-rollback",
                         json={"facts": [{"factId": "F1", "fields": {"orderQty": 5, "openQty": 1}}]})
        r["evaluateDefaultAfterRollback"] = {
            "status": ev.status_code,
            "ruleVersion": (ev.json() or [{}])[0].get("ruleVersion"),
            "conclusion": (ev.json() or [{}])[0].get("conclusion"),
        }
        rules = await E.req(ac, "GET", f"{RULE_BASE}/{DRILL_CODE}", identity="admin",
                            label="rule-rb.list-versions-after")
        r["versionsAfter"] = [
            {k: x.get(k) for k in ("code", "version", "status", "approvedBy", "publishedBy",
                                   "effectiveFrom", "effectiveTo", "digest")}
            for x in rules.json()
        ]
        approved = await E.req(ac, "GET", f"{RULE_BASE}/approved", identity="admin",
                               label="rule-rb.approved-after")
        r["approvedAfter"] = [
            {k: x.get(k) for k in ("code", "version", "status", "approvedBy", "publishedBy",
                                   "effectiveFrom", "effectiveTo", "digest")}
            for x in approved.json()
        ]
        formal = await E.req(ac, "GET", f"{RULE_BASE}/{FORMAL_CODE}", identity="admin",
                             label="rule-rb.formal-rule-final")
        r["formalRule"] = [
            {k: x.get(k) for k in ("code", "version", "status", "createdBy", "approvedBy",
                                   "publishedBy", "effectiveFrom", "effectiveTo", "digest",
                                   "approvedDigest")}
            for x in formal.json()
        ]
        # 显式按版本读历史（回放面）vs 默认执行面
        evV2explicit = await E.req(ac, "POST", f"{RULE_BASE}/{DRILL_CODE}/evaluate", identity="admin",
                                   label="rule-rb.evaluate-explicit-v2",
                                   json={"version": 2,
                                         "facts": [{"factId": "F1", "fields": {"orderQty": 5, "openQty": 1}}]})
        r["evaluateExplicitV2"] = {
            "status": evV2explicit.status_code,
            "ruleVersion": (evV2explicit.json() or [{}])[0].get("ruleVersion")
            if evV2explicit.status_code == 200 else None,
            "note": "显式 version 读取历史版本属审阅回放面；默认执行路径只取 PUBLISHED",
        }
        out["ruleRollback"] = r
    out["postIsolated"] = isoRuleState()
    out["postShared5433"] = sharedState()
    out["sharedUnchanged"] = out["preShared5433"] == out["postShared5433"]
    # 锁定最终生效批准规则（正式集 = 5433 business_rule_set；隔离演练规则单列）
    sharedRules = out["postShared5433"]["ruleRows"]
    out["finalEffectiveRules"] = {
        "formalEffectiveSet_from_5433": sharedRules,
        "formalDigest": sharedRules[0]["digest"] if sharedRules else None,
        "isolatedOnlyDrillRule": [x for x in out["postIsolated"]["rows"]
                                  if x["code"] == DRILL_CODE],
        "note": "下游 A05 / D06 / D08 应使用 PROCUREMENT_LINE_JUDGEMENT v1（digest d51192c9…）；"
                "PO_TOTAL_QTY_CHECK 仅存在于本包隔离库，属 L2 实测演练规则，不进 5433 / approved-rules.json",
    }
    E.writeEvidence("rule_rollback_and_lock.json", out)
    print(json.dumps({
        "retire": r["retire"],
        "createV2": r["createV2"],
        "approveV2": r["approveV2"],
        "publishV2": r["publishV2"],
        "evaluateDefaultAfterV2": r["evaluateDefaultAfterV2"],
        "rollback": r["rollback"],
        "evaluateDefaultAfterRollback": r["evaluateDefaultAfterRollback"],
        "versionsAfter": r["versionsAfter"],
        "approvedAfter": r["approvedAfter"],
        "formalRule": r["formalRule"],
        "evaluateExplicitV2": r["evaluateExplicitV2"],
        "sharedUnchanged": out["sharedUnchanged"],
        "shared5433": out["postShared5433"],
        "finalEffective": out["finalEffectiveRules"],
    }, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
