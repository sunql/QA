"""D05 · L2.05 第14行（续2，v2 快照基线）：激活 v2 快照 → 两批草稿发布 → 负例/正例回滚 → 投影重放两次。

采用克隆库中已有的 v2 全局 VALIDATED 语义发布 #23 作为 v2 基线（先真实 API activate），
避免跨 schema（v1→v2）回滚被契约拒绝（前一步已留负例证据）。
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import q4d05_env as E

DRAFTS = "/api/v1/knowledge-drafts"
SEMREL = "/api/v1/semantic/releases"
BASE_V2_RELEASE = 23


def _sqlJson(sql: str):
    out = subprocess.run(
        ["psql", "-h", "localhost", "-p", "5434", "-U", "qa_user",
         "-d", "qa_metadata_test_q4d05", "-Atc", sql],
        env={"PGPASSWORD": os.environ.get("PGPASSWORD", ""), "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"},
        capture_output=True, text=True, check=True,
    )
    return json.loads(out.stdout.strip())


def snap() -> dict:
    return _sqlJson(
        "select json_build_object("
        "'releases', (select count(*) from semantic_release),"
        "'releaseRows', (select coalesce(json_agg(json_build_object('id',id,'version',version,'domain',domain_code,'status',status,'hash',manifest_hash,'base',base_release_id,'schema',manifest_json->>'schemaVersion') order by id),'[]'::json) from semantic_release),"
        "'activeGlobal', (select coalesce(json_agg(json_build_object('id',id,'version',version,'hash',manifest_hash,'schema',manifest_json->>'schemaVersion') order by id),'[]'::json) from semantic_release where status='ACTIVE' and domain_code is null),"
        "'classesLive', (select count(*) from ontology_class where valid_to is null),"
        "'relations', (select count(*) from ontology_relation),"
        "'r14Classes', (select coalesce(json_agg(json_build_object('name',class_name,'validFrom',valid_from,'validTo',valid_to) order by id),'[]'::json) from ontology_class where class_name like 'Q4D05_R14%'),"
        "'dupRelTriples', (select count(*) from (select s.class_name, t.class_name, r.relation_type, count(*) c from ontology_relation r join ontology_class s on s.id=r.source_class_id join ontology_class t on t.id=r.target_class_id group by 1,2,3 having count(*) > 1) x),"
        "'projectionRows', (select coalesce(json_agg(json_build_object('releaseId',release_id,'target',target,'status',status,'attempts',attempts) order by release_id,target),'[]'::json) from release_projection_state)"
        ");"
    )


async def main() -> int:
    out: dict = {"pre": snap()}
    async with E.apiClient() as ac:
        r: dict = {}
        # 0) 激活 v2 全局快照 #23
        act23 = await E.req(ac, "POST", f"{SEMREL}/{BASE_V2_RELEASE}/activate", identity="admin",
                            label="L2.05-14c.activate-v2-base-23")
        r["activate23"] = {"status": act23.status_code, "body": act23.json()}
        if act23.status_code != 200:
            out["L2_05_row14c"] = r
            E.writeEvidence("l2_05_restore_14c.json", out)
            print("activate23 failed", act23.status_code, act23.text[:800])
            return 1

        async def publishClassDraft(draftKey: str, className: str, version: str) -> dict:
            created = await E.req(ac, "POST", DRAFTS, identity="admin",
                                  label=f"L2.05-14c.open-{draftKey}",
                                  json={"draftKey": draftKey, "items": [{
                                      "kind": "CLASS", "operation": "CREATE",
                                      "payload": {"className": className,
                                                  "classAlias": f"{className} 恢复演练类",
                                                  "objectType": "Master",
                                                  "sourceTable": className}}]})
            res = {"create": {"status": created.status_code, "body": created.json()}}
            appr = await E.req(ac, "POST", f"{DRAFTS}/{draftKey}/approve", identity="admin",
                               label=f"L2.05-14c.approve-{draftKey}")
            res["approve"] = {"status": appr.status_code}
            pub = await E.req(ac, "POST", f"{DRAFTS}/{draftKey}/publish", identity="admin",
                              label=f"L2.05-14c.publish-{draftKey}", json={"version": version})
            res["publish"] = {"status": pub.status_code, "body": pub.json()}
            return res

        # 1) 两批发布（R_c base=23 → R_d base=R_c）
        r["batchC"] = await publishClassDraft("q4d05-r14c-c", "Q4D05_R14_CLASS_A", "v2027-d05-14-c")
        relCId = r["batchC"]["publish"]["body"].get("releaseId")
        r["batchD"] = await publishClassDraft("q4d05-r14c-d", "Q4D05_R14_CLASS_B", "v2027-d05-14-d")
        relDId = r["batchD"]["publish"]["body"].get("releaseId")
        r["relCId"] = relCId
        r["relDId"] = relDId
        r["schemaAfterC"] = _sqlJson(
            f"select json_build_object('schemaC', (select manifest_json->>'schemaVersion' from semantic_release where id={relCId}),"
            f"'schemaD', (select manifest_json->>'schemaVersion' from semantic_release where id={relDId}),"
            f"'baseD', (select base_release_id from semantic_release where id={relDId}));"
        )

        # 2) 负例：回滚到非直接前驱（23）⇒ 不覆盖后续批次
        neg = await E.req(ac, "POST", f"{SEMREL}/{BASE_V2_RELEASE}/rollback", identity="admin",
                          label="L2.05-14c.rollback-non-direct",
                          json={"version": "q4d05-rb-non-direct", "note": "负例：跨批回滚"})
        r["rollbackNonDirect"] = {"status": neg.status_code, "body": neg.json()}

        # 3) 正例：回滚到直接前驱 R_c（副本式）
        rolled = await E.req(ac, "POST", f"{SEMREL}/{relCId}/rollback", identity="admin",
                             label="L2.05-14c.rollback-previous-copy",
                             json={"version": "v2027-d05-rb-14", "note": "D05 L2.05 恢复演练"})
        rj = rolled.json()
        r["rollback"] = {"status": rolled.status_code, "body": rj}
        restoredId = (rj.get("release") or {}).get("id")
        r["restoredId"] = restoredId
        # 缓存：同进程立即读 active
        act = await E.req(ac, "GET", f"{SEMREL}/active", identity="admin",
                          label="L2.05-14c.active-after-rollback")
        aj = act.json() or {}
        r["activeAfterRollback"] = {
            "status": act.status_code, "id": aj.get("id"), "version": aj.get("version"),
            "manifestHash": aj.get("manifestHash") or aj.get("manifest_hash"),
        }
        if restoredId:
            relj = (await E.req(ac, "GET", f"{SEMREL}/{restoredId}", identity="admin",
                                label="L2.05-14c.get-restored")).json()
            relCj = (await E.req(ac, "GET", f"{SEMREL}/{relCId}", identity="admin",
                                 label="L2.05-14c.get-c")).json()
            relDj = (await E.req(ac, "GET", f"{SEMREL}/{relDId}", identity="admin",
                                 label="L2.05-14c.get-d")).json()
            h = lambda j: j.get("manifestHash") or j.get("manifest_hash")
            r["restored"] = {
                "id": relj.get("id"), "version": relj.get("version"),
                "statusField": relj.get("status"), "manifestHash": h(relj),
                "activatedTime": relj.get("activatedTime") or relj.get("activated_time"),
            }
            r["hashRelations"] = {
                "restoredEqC": h(relj) == h(relCj),
                "cHash": h(relCj), "dHash": h(relDj),
                "restoredHasA": any(c.get("className") == "Q4D05_R14_CLASS_A"
                                    for c in ((relj.get("manifest") or {}).get("classes") or [])),
                "restoredHasB": any(c.get("className") == "Q4D05_R14_CLASS_B"
                                    for c in ((relj.get("manifest") or {}).get("classes") or [])),
                "dHasB": any(c.get("className") == "Q4D05_R14_CLASS_B"
                             for c in ((relDj.get("manifest") or {}).get("classes") or [])),
            }
            rep1 = await E.req(ac, "POST", f"{DRAFTS}/releases/{restoredId}/projections/replay",
                               identity="admin", label="L2.05-14c.replay-1",
                               json={"targets": ["DOCUMENT_RELATION", "SEMANTIC_RELATION"]})
            rep2 = await E.req(ac, "POST", f"{DRAFTS}/releases/{restoredId}/projections/replay",
                               identity="admin", label="L2.05-14c.replay-2",
                               json={"targets": ["DOCUMENT_RELATION", "SEMANTIC_RELATION"]})
            r["replay1"] = {"status": rep1.status_code, "body": rep1.json()}
            r["replay2"] = {"status": rep2.status_code, "body": rep2.json()}
            proj = await E.req(ac, "GET", f"{DRAFTS}/releases/{restoredId}/projections",
                               identity="admin", label="L2.05-14c.projections-restored")
            r["projectionsRestored"] = {"status": proj.status_code, "body": proj.json()}
            hist = await E.req(ac, "GET", SEMREL, identity="admin",
                               label="L2.05-14c.list-releases", params={"limit": 50})
            r["history"] = [
                {"id": x.get("id"), "version": x.get("version"), "status": x.get("status"),
                 "domain": x.get("domainCode")}
                for x in (hist.json() or {}).get("rows", [])
            ]
        out["L2_05_row14c"] = r
        out["post"] = snap()
        E.writeEvidence("l2_05_restore_14c.json", out)
        print(json.dumps({
            "activate23": r["activate23"]["status"],
            "batchC": [r["batchC"]["create"]["status"], r["batchC"]["approve"]["status"],
                       r["batchC"]["publish"]["status"], r["batchC"]["publish"]["body"].get("releaseId")],
            "batchD": [r["batchD"]["create"]["status"], r["batchD"]["approve"]["status"],
                       r["batchD"]["publish"]["status"], r["batchD"]["publish"]["body"].get("releaseId")],
            "schemaAfterC": r["schemaAfterC"],
            "rollbackNonDirect": r["rollbackNonDirect"],
            "rollback": [r["rollback"]["status"], r["rollback"]["body"].get("release")],
            "activeAfterRollback": r.get("activeAfterRollback"),
            "restored": r.get("restored"),
            "hashRelations": r.get("hashRelations"),
            "replay1": r.get("replay1"),
            "replay2": r.get("replay2"),
            "projectionsRestored": r.get("projectionsRestored"),
            "history": [(h["id"], h["version"], h["status"]) for h in (r.get("history") or [])],
            "snapPost": {k: out["post"][k] for k in ("activeGlobal", "releases", "classesLive",
                                                     "relations", "r14Classes", "dupRelTriples")},
        }, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
