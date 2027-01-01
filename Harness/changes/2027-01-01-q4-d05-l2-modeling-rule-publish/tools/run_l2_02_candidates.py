"""D05 · L2.02 第3行：候选按类/属性/关系分组处置（接受/修改/驳回/合并/重复采纳）+ 草稿双向可查。

真实候选来源：
- 类：candidate #34 class:PurchaseOrder（真实 v4 建模 run 5 产出）
- 属性：candidate #25 property:DWD_ARRIVAL_NOTICE_LINE.PLANNED_QTY（run 4）
- 关系：candidate #22 relation:DWD_ARRIVAL_NOTICE#CONTAINS#DWD_ARRIVAL_NOTICE_LINE（run 4）
- 修改：candidate #26 property:DWD_ARRIVAL_NOTICE_LINE.ACTUAL_QTY（run 4）
- 驳回：candidate #17 class:DWD_ARRIVAL_NOTICE（run 4，生效类同名 → 只驳回不建草稿）
- 合并：candidate #19 class:DWD_GOODS_RECEIPT → class:GoodsReceipt
- 术语：candidate #28 term:到货通知单（走术语待审候选）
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


def _sqlJson(sql: str):
    out = subprocess.run(
        ["psql", "-h", "localhost", "-p", "5434", "-U", "qa_user",
         "-d", "qa_metadata_test_q4d05", "-Atc", sql],
        env={"PGPASSWORD": os.environ.get("PGPASSWORD", ""), "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"},
        capture_output=True, text=True, check=True,
    )
    return json.loads(out.stdout.strip())


def effectiveSnapshot() -> dict:
    return _sqlJson(
        "select json_build_object("
        "'classes', (select count(*) from ontology_class),"
        "'classDigest', (select md5(string_agg(id||'|'||class_name||'|'||version, ',' order by id)) from ontology_class),"
        "'relations', (select count(*) from ontology_relation),"
        "'relationRows', (select coalesce(json_agg(json_build_object('id',id,'type',relation_type,'s',source_class_id,'t',target_class_id) order by id),'[]'::json) from ontology_relation),"
        "'releases', (select count(*) from semantic_release),"
        "'activeReleases', (select coalesce(json_agg(id order by id),'[]'::json) from semantic_release where status='ACTIVE'),"
        "'draftRows', (select count(*) from knowledge_draft_change),"
        "'termRows', (select count(*) from term_dictionary)"
        ");"
    )


async def main() -> int:
    out: dict = {"candidates": {"class": 34, "property": 25, "relation": 22,
                                "modify": 26, "reject": 17, "merge": 19, "term": 28}}
    out["pre"] = effectiveSnapshot()
    async with E.apiClient() as ac:
        # ---- 接受类 / 属性 / 关系 ----
        r: dict = {}
        for label, cid in (("class", 34), ("property", 25), ("relation", 22)):
            resp = await E.req(ac, "POST", f"{CAND}/{cid}/accept", identity="admin",
                               label=f"L2.02-3.accept-{label}-{cid}", json={"note": f"L2.02 分组接受-{label}"})
            r[f"accept_{label}"] = {"candidateId": cid, "status": resp.status_code, "body": resp.json()}
        # ---- 修改后接受（属性 #26）----
        mod = await E.req(ac, "POST", f"{CAND}/26/modify", identity="admin",
                          label="L2.02-3.modify-property-26",
                          json={"payloadPatch": {"propertyAlias": "实际到货数量（L2.02 修改）"},
                                "note": "修改别名后接受"})
        r["modify_property"] = {"candidateId": 26, "status": mod.status_code, "body": mod.json()}
        # ---- 驳回（类 #17：同名生效类）----
        rej = await E.req(ac, "POST", f"{CAND}/17/reject", identity="admin",
                          label="L2.02-3.reject-class-17", json={"note": "L2.02 驳回样本"})
        r["reject_class"] = {"candidateId": 17, "status": rej.status_code, "body": rej.json()}
        # ---- 合并（#19 → class:GoodsReceipt）----
        mrg = await E.req(ac, "POST", f"{CAND}/19/merge", identity="admin",
                          label="L2.02-3.merge-class-19",
                          json={"mergedIntoKey": "class:GoodsReceipt", "note": "合并到 GoodsReceipt"})
        r["merge_class"] = {"candidateId": 19, "status": mrg.status_code, "body": mrg.json()}
        # ---- 术语候选接受 ----
        term = await E.req(ac, "POST", f"{CAND}/28/accept", identity="admin",
                           label="L2.02-3.accept-term-28", json={"note": "术语候选接受"})
        r["accept_term"] = {"candidateId": 28, "status": term.status_code, "body": term.json()}
        # ---- 重复采纳（#25 再接受一次）----
        dup = await E.req(ac, "POST", f"{CAND}/25/accept", identity="admin",
                          label="L2.02-3.duplicate-accept-25", json={"note": "重复采纳"})
        r["duplicate_accept"] = {"candidateId": 25, "status": dup.status_code, "body": dup.json()}
        # ---- 候选读回（双向可查）----
        candReads = {}
        for cid in (34, 25, 22, 26, 17, 19, 28, 33):
            cr = await E.req(ac, "GET", f"{CAND}/{cid}", identity="admin",
                             label=f"L2.02-3.read-candidate-{cid}")
            b = cr.json()
            candReads[str(cid)] = {
                "httpStatus": cr.status_code, "status": b.get("status"),
                "draftRef": b.get("draftRef"), "mergedInto": b.get("mergedInto"),
                "decisionNote": b.get("decisionNote"), "decidedBy": b.get("decidedBy"),
                "revisionCount": b.get("revisionCount"),
            }
        r["candidateReads"] = candReads
        # ---- 草稿读回（列表 + 详情）----
        dl = await E.req(ac, "GET", DRAFTS, identity="admin",
                         label="L2.02-3.list-drafts", params={"limit": 200})
        draftGroups = dl.json()
        r["draftsListStatus"] = dl.status_code
        r["draftKeys"] = [
            {
                "draftKey": g.get("draftKey"), "status": g.get("status"),
                "createdBy": g.get("createdBy"),
                "sourceType": g.get("sourceType"), "sourceRef": g.get("sourceRef"),
                "releaseId": g.get("releaseId"),
                "items": len(g.get("items") or []),
            }
            for g in (draftGroups or [])
        ]
        detail = {}
        for g in (draftGroups or []):
            dk = g.get("draftKey")
            if dk in ("ont08-34", "ont08-25", "ont08-22", "ont08-26") or dk.startswith("ont08-"):
                dr = await E.req(ac, "GET", f"{DRAFTS}/{dk}", identity="admin",
                                 label=f"L2.02-3.get-draft-{dk}")
                detail[dk] = dr.json() if dr.status_code == 200 else dr.text
        r["draftDetail"] = detail
        # ---- 生效表不变 ----
        out["L2_02_row3"] = r
        out["post"] = effectiveSnapshot()
        out["effectiveUnchanged"] = {
            k: out["pre"][k] == out["post"][k]
            for k in ("classes", "classDigest", "relations", "relationRows",
                      "releases", "activeReleases")
        }
        E.writeEvidence("l2_02_candidates.json", out)
        print(json.dumps({
            "statuses": {
                "accept_class": r["accept_class"]["status"],
                "accept_property": r["accept_property"]["status"],
                "accept_relation": r["accept_relation"]["status"],
                "modify_property": r["modify_property"]["status"],
                "reject_class": r["reject_class"]["status"],
                "merge_class": r["merge_class"]["status"],
                "accept_term": r["accept_term"]["status"],
                "duplicate_accept": r["duplicate_accept"]["status"],
            },
            "bodies": {k: r[k]["body"] for k in ("accept_class", "accept_property",
                                                  "accept_relation", "modify_property",
                                                  "reject_class", "merge_class",
                                                  "accept_term", "duplicate_accept")},
            "candidateReads": candReads,
            "draftKeys": r["draftKeys"],
            "effectiveUnchanged": out["effectiveUnchanged"],
            "prePostCounts": {
                "classes": (out["pre"]["classes"], out["post"]["classes"]),
                "relations": (out["pre"]["relations"], out["post"]["relations"]),
                "draftRows": (out["pre"]["draftRows"], out["post"]["draftRows"]),
                "releases": (out["pre"]["releases"], out["post"]["releases"]),
                "termRows": (out["pre"]["termRows"], out["post"]["termRows"]),
            },
        }, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
