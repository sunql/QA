"""D05 · L2.02 第3行（续）：属性/关系/说明分组处置 + 重复采纳不增单 + 双向可查。

上一次遗留：克隆库 234 个生效类中候选 #25/#22 的目标类已 tombstone（valid_to 非空）
⇒ 预检 UNKNOWN_CLASS（真实行为，已记证据）。本轮改用**真实候选 + 真实在生类**：
- 关系：#23 relation:DWD_BOM#CONTAINS#DWD_BOM_DETAIL（两端类 live）
- 属性：#42 modify 改挂到在生类 DWD_BOM（真实修改后接受）
- 驳回：#46（属性候选）/#24（关系候选）
- 重复采纳：#23 再次 accept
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


def snap() -> dict:
    return _sqlJson(
        "select json_build_object("
        "'classes', (select count(*) from ontology_class),"
        "'liveClasses', (select count(*) from ontology_class where valid_to is null),"
        "'relations', (select count(*) from ontology_relation),"
        "'releases', (select count(*) from semantic_release),"
        "'activeReleases', (select coalesce(json_agg(id order by id),'[]'::json) from semantic_release where status='ACTIVE'),"
        "'draftRows', (select count(*) from knowledge_draft_change),"
        "'draftsKeys', (select coalesce(json_agg(distinct draft_key order by draft_key),'[]'::json) from knowledge_draft_change)"
        ");"
    )


async def main() -> int:
    out: dict = {"pre": snap()}
    async with E.apiClient() as ac:
        r: dict = {}
        # 关系：真实候选 #23（类 live）
        acc23 = await E.req(ac, "POST", f"{CAND}/23/accept", identity="admin",
                            label="L2.02-3b.accept-relation-23", json={"note": "关系分组接受"})
        r["accept_relation_23"] = {"status": acc23.status_code, "body": acc23.json()}
        # 属性：真实候选 #42 修改后接受（改挂到在生类 DWD_BOM 的新属性）
        mod42 = await E.req(ac, "POST", f"{CAND}/42/modify", identity="admin",
                            label="L2.02-3b.modify-property-42",
                            json={"payloadPatch": {
                                "className": "DWD_BOM",
                                "propertyName": "L2D05_PO_NO_ALIAS",
                                "propertyAlias": "订单号（L2.02 修改后接受）",
                            }, "note": "修改 className/propertyName 后接受（原目标类不在生）"})
        r["modify_property_42"] = {"status": mod42.status_code, "body": mod42.json()}
        # 驳回：属性 #46 / 关系 #24
        rej46 = await E.req(ac, "POST", f"{CAND}/46/reject", identity="admin",
                            label="L2.02-3b.reject-property-46", json={"note": "属性分组驳回"})
        r["reject_property_46"] = {"status": rej46.status_code, "body": rej46.json()}
        rej24 = await E.req(ac, "POST", f"{CAND}/24/reject", identity="admin",
                            label="L2.02-3b.reject-relation-24", json={"note": "关系分组驳回"})
        r["reject_relation_24"] = {"status": rej24.status_code, "body": rej24.json()}
        # 重复采纳：#23 再次 accept（已 ACCEPTED ⇒ 409，不增单）
        dup23 = await E.req(ac, "POST", f"{CAND}/23/accept", identity="admin",
                            label="L2.02-3b.duplicate-accept-23", json={"note": "重复采纳"})
        r["duplicate_accept_23"] = {"status": dup23.status_code, "body": dup23.json()}
        # 读回候选（双向）
        reads = {}
        for cid in (34, 23, 42, 46, 24, 17, 19, 28, 33):
            cr = await E.req(ac, "GET", f"{CAND}/{cid}", identity="admin",
                             label=f"L2.02-3b.read-candidate-{cid}")
            b = cr.json()
            reads[str(cid)] = {
                "status": b.get("status"), "draftRef": b.get("draftRef"),
                "mergedInto": b.get("mergedInto"), "decidedBy": b.get("decidedBy"),
                "decisionNote": b.get("decisionNote"),
            }
        r["candidateReads"] = reads
        # 草稿列表 + 详情
        dl = await E.req(ac, "GET", DRAFTS, identity="admin",
                         label="L2.02-3b.list-drafts", params={"limit": 200})
        groups = dl.json()
        r["draftList"] = [
            {"draftKey": g.get("draftKey"), "status": g.get("status"),
             "sourceType": g.get("sourceType"), "sourceRef": g.get("sourceRef"),
             "releaseId": g.get("releaseId"), "createdBy": g.get("createdBy"),
             "items": [
                 {"kind": i.get("kind"), "operation": i.get("operation"),
                  "payload": i.get("payload"), "status": i.get("status"),
                  "baseReleaseId": i.get("baseReleaseId"),
                  "candidateDigest": i.get("candidateDigest")}
                 for i in (g.get("items") or [])
             ]}
            for g in (groups or [])
        ]
        out["L2_02_row3b"] = r
        out["post"] = snap()
        out["effectiveUnchanged"] = {
            k: out["pre"][k] == out["post"][k]
            for k in ("classes", "liveClasses", "relations", "releases", "activeReleases")
        }
        E.writeEvidence("l2_02_candidates_b.json", out)
        print(json.dumps({
            "statuses": {k: v["status"] for k, v in r.items() if isinstance(v, dict) and "status" in v},
            "bodies": {k: v["body"] for k, v in r.items() if isinstance(v, dict) and "status" in v},
            "candidateReads": reads,
            "draftList": [(g["draftKey"], g["status"], g["sourceType"], g["sourceRef"], g["items"]) for g in r["draftList"]],
            "effectiveUnchanged": out["effectiveUnchanged"],
            "snap": {"pre": out["pre"], "post": out["post"]},
        }, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
