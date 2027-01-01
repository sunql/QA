"""D05 · L2.04 第11行（续）：真实候选 #35 修改后接受 → 草稿 ont08-35 → 批准 → 发布。

说明：草稿 ont08-34（候选 #34，objectType=ENTITY）在 publish 时 422（Manifest 契约
不接受 ENTITY）——已作为产品缺陷登记（见 deliverables/defect-ont08-objecttype-preflight-gap.md）。
本脚本用真实候选 #35（class:PurchaseOrderLine）在审阅阶段「修改后接受」
（objectType 改为契约内 Transaction）→ 走完整草稿审批/发布链路。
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

CAND = "/api/v1/ontology-modeling/candidates"
DRAFTS = "/api/v1/knowledge-drafts"
SEMREL = "/api/v1/semantic/releases"
CANVAS = "/api/v1/ontology/canvas"
CAND_ID = 35
DRAFT_KEY = "ont08-35"
VERSION = "v2027-d05-11"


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
        "'classesLive', (select count(*) from ontology_class where valid_to is null),"
        "'relations', (select count(*) from ontology_relation),"
        "'releases', (select count(*) from semantic_release),"
        "'active', (select coalesce(json_agg(json_build_object('id',id,'version',version,'hash',manifest_hash) order by id),'[]'::json) from semantic_release where status='ACTIVE'),"
        "'projectionRows', (select count(*) from release_projection_state)"
        ");"
    )


async def main() -> int:
    out: dict = {"pre": snap()}
    async with E.apiClient() as ac:
        r: dict = {}
        # 修改候选 #35：objectType 改为 manifest 契约内取值
        mod = await E.req(ac, "POST", f"{CAND}/{CAND_ID}/modify", identity="admin",
                          label="L2.04-11b.modify-candidate-35",
                          json={"payloadPatch": {"objectType": "Transaction"},
                                "note": "审阅阶段修正 objectType 到契约枚举内"})
        r["modifyCandidate35"] = {"status": mod.status_code, "body": mod.json()}
        # 草稿读回
        d0 = await E.req(ac, "GET", f"{DRAFTS}/{DRAFT_KEY}", identity="admin",
                         label="L2.04-11b.draft-before")
        r["draftBefore"] = {"status": d0.status_code, "body": d0.json()}
        # 未审批不能发布
        early = await E.req(ac, "POST", f"{DRAFTS}/{DRAFT_KEY}/publish", identity="admin",
                            label="L2.04-11b.publish-before-approve", json={"version": VERSION})
        r["publishBeforeApprove"] = {"status": early.status_code, "body": early.json()}
        # 批准
        appr = await E.req(ac, "POST", f"{DRAFTS}/{DRAFT_KEY}/approve", identity="admin",
                           label="L2.04-11b.approve-draft")
        ab = appr.json()
        r["approve"] = {
            "status": appr.status_code, "groupStatus": ab.get("status"),
            "items": [{"kind": i.get("kind"), "status": i.get("status"),
                       "candidateDigest": i.get("candidateDigest"),
                       "reviewedBy": i.get("reviewedBy")}
                      for i in (ab.get("items") or [])],
        }
        active1 = await E.req(ac, "GET", f"{SEMREL}/active", identity="admin",
                              label="L2.04-11b.active-after-approve")
        r["activeAfterApprove"] = {"status": active1.status_code,
                                   "id": (active1.json() or {}).get("id")}
        # 发布
        pub = await E.req(ac, "POST", f"{DRAFTS}/{DRAFT_KEY}/publish", identity="admin",
                          label="L2.04-11b.publish-draft", json={"version": VERSION})
        pb = pub.json()
        r["publish"] = {"status": pub.status_code, "body": pb}
        releaseId = pb.get("releaseId")
        r["releaseId"] = releaseId
        if releaseId:
            rel = await E.req(ac, "GET", f"{SEMREL}/{releaseId}", identity="admin",
                              label="L2.04-11b.get-release")
            rb = rel.json()
            r["release"] = {
                "status": rel.status_code, "id": rb.get("id"), "version": rb.get("version"),
                "statusField": rb.get("status"), "manifestHash": rb.get("manifest_hash"),
                "activatedTime": rb.get("activated_time"),
                "classNames": [c.get("className") for c in
                               ((rb.get("manifest") or {}).get("classes") or [])][-8:],
                "hasPurchaseOrderLine": any(
                    c.get("className") == "PurchaseOrderLine"
                    for c in ((rb.get("manifest") or {}).get("classes") or [])),
            }
            active2 = await E.req(ac, "GET", f"{SEMREL}/active", identity="admin",
                                  label="L2.04-11b.active-after-publish")
            r["activeAfterPublish"] = {"status": active2.status_code,
                                       "id": (active2.json() or {}).get("id"),
                                       "manifestHash": (active2.json() or {}).get("manifest_hash")}
            rev = await E.req(ac, "GET", DRAFTS, identity="admin",
                              label="L2.04-11b.drafts-by-release",
                              params={"releaseId": releaseId})
            r["draftsByRelease"] = {
                "status": rev.status_code,
                "groups": [(g.get("draftKey"), g.get("status"), g.get("releaseId"),
                            g.get("sourceType"), g.get("sourceRef"))
                           for g in (rev.json() or [])],
            }
            proj = await E.req(ac, "GET", f"{DRAFTS}/releases/{releaseId}/projections",
                               identity="admin", label="L2.04-11b.projections")
            r["projections"] = {"status": proj.status_code, "body": proj.json()}
            d1 = await E.req(ac, "GET", f"{DRAFTS}/{DRAFT_KEY}", identity="admin",
                             label="L2.04-11b.draft-after")
            r["draftAfter"] = {
                "status": d1.status_code, "groupStatus": d1.json().get("status"),
                "releaseId": d1.json().get("releaseId"),
                "itemsStatus": [i.get("status") for i in (d1.json().get("items") or [])],
                "publishedAt": [i.get("publishedAt") for i in (d1.json().get("items") or [])],
            }
            # 四视图同一稳定键
            views = {}
            for name, path in (("cards", f"{CANVAS}/cards"), ("list", f"{CANVAS}/list"),
                               ("tree", f"{CANVAS}/tree"), ("graph", CANVAS)):
                resp = await E.req(ac, "GET", path, identity="admin",
                                   label=f"L2.04-11b.view-{name}")
                body = resp.json()
                keys = set()
                if name == "cards":
                    for g in body.get("groups") or []:
                        keys.update(g.get("nodeKeys") or [])
                elif name == "list":
                    keys.update(n.get("objectKey") for n in (body.get("nodes") or []))
                elif name == "tree":
                    def walk(nodes, keys=keys):
                        for n in nodes or []:
                            keys.add(n.get("objectKey"))
                            walk(n.get("children"))
                    walk(body.get("roots"))
                else:
                    keys.update(n.get("objectKey") for n in (body.get("nodes") or []))
                views[name] = {
                    "status": resp.status_code,
                    "hasClassKey": "class:PurchaseOrderLine" in keys,
                    "matchedKeys": sorted(k for k in keys if k and "PurchaseOrderLine" in k)[:5],
                }
            r["views"] = views
            node = await E.req(ac, "GET", f"{CANVAS}/classes/PurchaseOrderLine", identity="admin",
                               label="L2.04-11b.node-detail")
            nb = node.json()
            r["nodeDetail"] = {
                "status": node.status_code, "objectKey": nb.get("objectKey"),
                "code": nb.get("code"), "alias": nb.get("alias"),
                "sourceTable": nb.get("sourceTable"), "validityAt": nb.get("validityAt"),
                "baseDigest": nb.get("baseDigest"),
                "propertyCount": len(nb.get("properties") or []),
            }
            r["classRow"] = _sqlJson(
                "select json_build_object('id',id,'className',class_name,'alias',class_alias,"
                "'sourceTable',source_table,'objectType',object_type,'version',version,"
                "'validFrom',valid_from,'validTo',valid_to) "
                "from ontology_class where class_name='PurchaseOrderLine' order by id desc limit 1;"
            )
        out["L2_04_row11b"] = r
        out["post"] = snap()
        E.writeEvidence("l2_04_publish_draft_b.json", out)
        print(json.dumps({
            "modify": r["modifyCandidate35"]["status"],
            "publishBeforeApprove": r["publishBeforeApprove"]["status"],
            "approve": r["approve"]["status"],
            "digests": [i["candidateDigest"] for i in r["approve"]["items"]],
            "activeAfterApprove": r["activeAfterApprove"],
            "publish": r["publish"]["status"],
            "publishBody": r["publish"]["body"],
            "release": r.get("release"),
            "activeAfterPublish": r.get("activeAfterPublish"),
            "draftsByRelease": r.get("draftsByRelease"),
            "projections": r.get("projections"),
            "draftAfter": r.get("draftAfter"),
            "views": r.get("views"),
            "nodeDetail": r.get("nodeDetail"),
            "classRow": r.get("classRow"),
            "snap": {"pre": out["pre"], "post": out["post"]},
        }, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
