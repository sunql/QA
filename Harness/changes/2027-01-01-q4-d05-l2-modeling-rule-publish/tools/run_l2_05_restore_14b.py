"""D05 · L2.05 第14行（续）：v2 快照基线下的「不覆盖后续批次」负例 + 副本式恢复 + 投影重放两次。

前一步尝试回滚到 release 25/1 均被 409 拒绝（manifest schemaVersion v1 ≠ 当前 v2 契约）
—— 已保留为负例证据（跨版本契约保护）。本脚本：
1. POST /semantic/releases 编译 v2 DRAFT → validate → activate（R_a）；
2. 草稿发布两次（R_c ← 真实草稿键，R_d ← 另一批），制造「后续批次」；
3. 负例：回滚到非直接前驱 R_a ⇒ 409 CODE_ROLLBACK_NEWER（不覆盖后续批次）；
4. 正例：回滚到直接前驱 R_c（副本式）⇒ 新 ACTIVE 副本 manifestHash == R_c；
5. 重放投影两次（DOCUMENT_RELATION / SEMANTIC_RELATION）：attempts 1→2、状态 OK、无重复。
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
        "'activeGlobal', (select coalesce(json_agg(json_build_object('id',id,'version',version,'hash',manifest_hash) order by id),'[]'::json) from semantic_release where status='ACTIVE' and domain_code is null),"
        "'classesLive', (select count(*) from ontology_class where valid_to is null),"
        "'relations', (select count(*) from ontology_relation),"
        "'r14Classes', (select coalesce(json_agg(json_build_object('name',class_name,'validFrom',valid_from,'validTo',valid_to) order by id),'[]'::json) from ontology_class where class_name like 'Q4D05_R14%'),"
        "'dupRelTriples', (select count(*) from (select s.class_name, t.class_name, r.relation_type, count(*) c from ontology_relation r join ontology_class s on s.id=r.source_class_id join ontology_class t on t.id=r.target_class_id group by 1,2,3 having count(*) > 1) x),"
        "'projectionRows', (select coalesce(json_agg(json_build_object('releaseId',release_id,'target',target,'status',status,'attempts',attempts,'hash',manifest_hash) order by release_id,target),'[]'::json) from release_projection_state)"
        ");"
    )


async def main() -> int:
    out: dict = {"pre": snap()}
    async with E.apiClient() as ac:
        r: dict = {}
        # 1) 编译 v2 DRAFT → VALIDATED → ACTIVE（R_a）
        mk = await E.req(ac, "POST", SEMREL, identity="admin",
                         label="L2.05-14b.create-compiled-draft-a",
                         json={"version": "v2027-d05-14-a", "domain_code": None,
                               "note": "D05 L2.05 恢复演练 v2 基线"})
        r["createDraftA"] = {"status": mk.status_code, "body": mk.json()}
        draftAId = ((mk.json().get("release") or {}).get("id")) if mk.status_code == 201 else None
        if draftAId is None:
            out["L2_05_row14b"] = r
            E.writeEvidence("l2_05_restore_14b.json", out)
            print("createDraftA failed", mk.status_code, mk.text[:400])
            return 1
        valA = await E.req(ac, "POST", f"{SEMREL}/{draftAId}/validate", identity="admin",
                           label="L2.05-14b.validate-a")
        r["validateA"] = {"status": valA.status_code, "body": valA.json()}
        actA = await E.req(ac, "POST", f"{SEMREL}/{draftAId}/activate", identity="admin",
                           label="L2.05-14b.activate-a")
        r["activateA"] = {"status": actA.status_code, "body": actA.json()}
        if actA.status_code != 200:
            out["L2_05_row14b"] = r
            E.writeEvidence("l2_05_restore_14b.json", out)
            print("activateA failed", actA.status_code, actA.text[:500])
            return 1
        relAId = (actA.json().get("release") or {}).get("id")
        r["relAId"] = relAId

        async def publishDraft(draftKey: str, className: str, version: str) -> dict:
            created = await E.req(ac, "POST", DRAFTS, identity="admin",
                                  label=f"L2.05-14b.open-{draftKey}",
                                  json={"draftKey": draftKey, "items": [{
                                      "kind": "CLASS", "operation": "CREATE",
                                      "payload": {"className": className,
                                                  "classAlias": f"{className} 恢复演练类",
                                                  "objectType": "Master",
                                                  "sourceTable": className}}]})
            res = {"create": {"status": created.status_code, "body": created.json()}}
            appr = await E.req(ac, "POST", f"{DRAFTS}/{draftKey}/approve", identity="admin",
                               label=f"L2.05-14b.approve-{draftKey}")
            res["approve"] = {"status": appr.status_code}
            pub = await E.req(ac, "POST", f"{DRAFTS}/{draftKey}/publish", identity="admin",
                              label=f"L2.05-14b.publish-{draftKey}", json={"version": version})
            res["publish"] = {"status": pub.status_code, "body": pub.json()}
            return res

        # 2) 两批真实草稿发布：R_c（base=R_a）→ R_d（base=R_c）
        r["batchC"] = await publishDraft("q4d05-r14-c", "Q4D05_R14_CLASS_A", "v2027-d05-14-c")
        relCId = r["batchC"]["publish"]["body"].get("releaseId")
        r["relCId"] = relCId
        r["batchD"] = await publishDraft("q4d05-r14-d", "Q4D05_R14_CLASS_B", "v2027-d05-14-d")
        relDId = r["batchD"]["publish"]["body"].get("releaseId")
        r["relDId"] = relDId

        # 3) 负例：回滚到非直接前驱 R_a（当前 active R_d，base=R_c）→ 不覆盖后续批次
        neg = await E.req(ac, "POST", f"{SEMREL}/{relAId}/rollback", identity="admin",
                          label="L2.05-14b.rollback-non-direct",
                          json={"version": "q4d05-rb-non-direct", "note": "负例：跨批回滚"})
        r["rollbackNonDirect"] = {"status": neg.status_code, "body": neg.json()}

        # 4) 正例：回滚到直接前驱 R_c（副本式）
        rolled = await E.req(ac, "POST", f"{SEMREL}/{relCId}/rollback", identity="admin",
                             label="L2.05-14b.rollback-previous-copy",
                             json={"version": "v2027-d05-rb-14", "note": "D05 L2.05 恢复演练"})
        rj = rolled.json()
        r["rollback"] = {"status": rolled.status_code, "body": rj}
        restoredId = (rj.get("release") or {}).get("id")
        r["restoredId"] = restoredId
        # 缓存：同进程立即读 active
        act = await E.req(ac, "GET", f"{SEMREL}/active", identity="admin",
                          label="L2.05-14b.active-after-rollback")
        aj = act.json() or {}
        r["activeAfterRollback"] = {
            "status": act.status_code, "id": aj.get("id"), "version": aj.get("version"),
            "manifestHash": aj.get("manifestHash") or aj.get("manifest_hash"),
        }
        if restoredId:
            rel = await E.req(ac, "GET", f"{SEMREL}/{restoredId}", identity="admin",
                              label="L2.05-14b.get-restored")
            relj = rel.json()
            relC = await E.req(ac, "GET", f"{SEMREL}/{relCId}", identity="admin",
                               label="L2.05-14b.get-c")
            relDj = (await E.req(ac, "GET", f"{SEMREL}/{relDId}", identity="admin",
                                 label="L2.05-14b.get-d")).json()
            r["restored"] = {
                "status": rel.status_code, "id": relj.get("id"),
                "version": relj.get("version"), "statusField": relj.get("status"),
                "manifestHash": relj.get("manifestHash") or relj.get("manifest_hash"),
                "activatedTime": relj.get("activatedTime") or relj.get("activated_time"),
            }
            r["hashRelations"] = {
                "restoredEqC": (relj.get("manifestHash") or relj.get("manifest_hash"))
                == (relC.json().get("manifestHash") or relC.json().get("manifest_hash")),
                "cHash": relC.json().get("manifestHash") or relC.json().get("manifest_hash"),
                "dHash": relDj.get("manifestHash") or relDj.get("manifest_hash"),
                "restoredClassesHasA": any(
                    c.get("className") == "Q4D05_R14_CLASS_A"
                    for c in ((relj.get("manifest") or {}).get("classes") or [])),
                "restoredClassesHasB": any(
                    c.get("className") == "Q4D05_R14_CLASS_B"
                    for c in ((relj.get("manifest") or {}).get("classes") or [])),
                "dClassesHasB": any(
                    c.get("className") == "Q4D05_R14_CLASS_B"
                    for c in ((relDj.get("manifest") or {}).get("classes") or [])),
            }
            # 5) 重放投影两次（关系类目标；不动共享 Neo4j/Milvus）
            rep1 = await E.req(ac, "POST", f"{DRAFTS}/releases/{restoredId}/projections/replay",
                               identity="admin", label="L2.05-14b.replay-1",
                               json={"targets": ["DOCUMENT_RELATION", "SEMANTIC_RELATION"]})
            rep2 = await E.req(ac, "POST", f"{DRAFTS}/releases/{restoredId}/projections/replay",
                               identity="admin", label="L2.05-14b.replay-2",
                               json={"targets": ["DOCUMENT_RELATION", "SEMANTIC_RELATION"]})
            r["replay1"] = {"status": rep1.status_code, "body": rep1.json()}
            r["replay2"] = {"status": rep2.status_code, "body": rep2.json()}
            proj = await E.req(ac, "GET", f"{DRAFTS}/releases/{restoredId}/projections",
                               identity="admin", label="L2.05-14b.projections-restored")
            r["projectionsRestored"] = {"status": proj.status_code, "body": proj.json()}
            # 历史版本全保留（不删）
            hist = await E.req(ac, "GET", SEMREL, identity="admin",
                               label="L2.05-14b.list-releases", params={"limit": 50})
            r["history"] = [
                {"id": x.get("id"), "version": x.get("version"),
                 "status": x.get("status"), "domain": x.get("domainCode")}
                for x in (hist.json() or {}).get("rows", [])
            ]
        out["L2_05_row14b"] = r
        out["post"] = snap()
        E.writeEvidence("l2_05_restore_14b.json", out)
        print(json.dumps({
            "createDraftA": r["createDraftA"]["status"],
            "validateA": r["validateA"]["status"],
            "activateA": r["activateA"]["status"],
            "relAId": relAId,
            "batchC": {"create": r["batchC"]["create"]["status"],
                       "approve": r["batchC"]["approve"]["status"],
                       "publish": r["batchC"]["publish"]["status"],
                       "body": r["batchC"]["publish"]["body"]},
            "batchD": {"create": r["batchD"]["create"]["status"],
                       "approve": r["batchD"]["approve"]["status"],
                       "publish": r["batchD"]["publish"]["status"]},
            "relCId": relCId, "relDId": relDId,
            "rollbackNonDirect": r["rollbackNonDirect"],
            "rollback": r["rollback"]["status"],
            "restoredId": restoredId,
            "activeAfterRollback": r.get("activeAfterRollback"),
            "restored": r.get("restored"),
            "hashRelations": r.get("hashRelations"),
            "replay1": r.get("replay1"),
            "replay2": r.get("replay2"),
            "projectionsRestored": r.get("projectionsRestored"),
            "historyStatuses": [(h["id"], h["version"], h["status"]) for h in (r.get("history") or [])],
            "snapPost": {"activeGlobal": out["post"]["activeGlobal"],
                         "releases": out["post"]["releases"],
                         "classesLive": out["post"]["classesLive"],
                         "relations": out["post"]["relations"],
                         "r14Classes": out["post"]["r14Classes"],
                         "dupRelTriples": out["post"]["dupRelTriples"]},
        }, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
