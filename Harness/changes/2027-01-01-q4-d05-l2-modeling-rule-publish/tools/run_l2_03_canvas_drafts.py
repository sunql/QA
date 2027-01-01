"""D05 · L2.03 第8行（画布→C5草稿）+ 第10行（预检/冲突/撤销/无权/模板 JOIN 边界）。"""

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
CANVAS = "/api/v1/ontology/canvas"
IMPORT = "/api/v1/ontology/import"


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
        "'classes', (select count(*) from ontology_class where valid_to is null),"
        "'relations', (select count(*) from ontology_relation),"
        "'releases', (select count(*) from semantic_release),"
        "'activeReleases', (select coalesce(json_agg(json_build_object('id',id,'hash',manifest_hash) order by id),'[]'::json) from semantic_release where status='ACTIVE'),"
        "'draftRows', (select count(*) from knowledge_draft_change),"
        "'draftKeys', (select coalesce(json_agg(distinct draft_key order by draft_key),'[]'::json) from knowledge_draft_change),"
        "'relTriples', (select coalesce(json_agg(s.class_name||'>'||r.relation_type||'>'||t.class_name order by r.id),'[]'::json) from ontology_relation r join ontology_class s on s.id=r.source_class_id join ontology_class t on t.id=r.target_class_id)"
        ");"
    )


async def main() -> int:
    out: dict = {"pre": snap()}
    async with E.apiClient() as ac:
        # ---------- L2.03 第8行：画布合法入口 → 草稿 ----------
        r8: dict = {}
        graph = await E.req(ac, "GET", f"{CANVAS}", identity="admin", label="L2.03-8.canvas-graph")
        lst = await E.req(ac, "GET", f"{CANVAS}/list", identity="admin", label="L2.03-8.canvas-list")
        cards = await E.req(ac, "GET", f"{CANVAS}/cards", identity="admin", label="L2.03-8.canvas-cards")
        tree = await E.req(ac, "GET", f"{CANVAS}/tree", identity="admin", label="L2.03-8.canvas-tree")
        nodeDetail = await E.req(ac, "GET", f"{CANVAS}/classes/DIM_FACILITY", identity="admin",
                                 label="L2.03-8.canvas-node-detail")
        r8["viewsStatus"] = {"graph": graph.status_code, "list": lst.status_code,
                             "cards": cards.status_code, "tree": tree.status_code,
                             "nodeDetail": nodeDetail.status_code}
        nd = nodeDetail.json()
        r8["nodeDetail"] = {k: nd.get(k) for k in ("objectKey", "code", "baseDigest",
                                                     "validityAt", "parentCode")}
        # 校验（零写入）
        edits = [{
            "kind": "CREATE_RELATION", "sourceCode": "DIM_FACILITY",
            "targetCode": "DIM_SUPPLIER", "relationType": "SUPPLIES",
            "baseDigest": nd.get("baseDigest"),
        }]
        val = await E.req(ac, "POST", f"{CANVAS}/validate", identity="admin",
                          label="L2.03-8.canvas-validate", json={"edits": edits})
        r8["validate"] = {"status": val.status_code, "body": val.json()}
        # 非法入口（不存在类）→ 阻断，不落草稿
        bad = await E.req(ac, "POST", f"{CANVAS}/drafts", identity="admin",
                          label="L2.03-8.canvas-draft-invalid",
                          json={"draft_key": "q4d05-canvas-invalid",
                                "edits": [{**edits[0], "targetCode": "NOPE_CLASS"}]})
        r8["invalidEntry"] = {"status": bad.status_code, "body": bad.json()}
        # 合法入口：draft_key 故意用 ont08- 前缀 ⇒ 证明不从键前缀推断来源
        draftKey = "ont08-canvas-d05-1"
        created = await E.req(ac, "POST", f"{CANVAS}/drafts", identity="admin",
                              label="L2.03-8.canvas-draft-create",
                              json={"draft_key": draftKey, "edits": edits})
        r8["create"] = {"status": created.status_code, "body": created.json()}
        readback = await E.req(ac, "GET", f"{DRAFTS}/{draftKey}", identity="admin",
                               label="L2.03-8.draft-readback")
        rb = readback.json()
        r8["readback"] = {
            "status": readback.status_code,
            "draftKey": rb.get("draftKey"), "statusField": rb.get("status"),
            "sourceType": rb.get("sourceType"), "sourceRef": rb.get("sourceRef"),
            "baseReleaseId": rb.get("baseReleaseId"), "releaseId": rb.get("releaseId"),
            "items": [
                {"kind": i.get("kind"), "operation": i.get("operation"),
                 "payload": i.get("payload"), "status": i.get("status"),
                 "baseDigest": i.get("baseDigest"),
                 "candidateDigest": i.get("candidateDigest")}
                for i in (rb.get("items") or [])
            ],
        }
        # 普通用户无权 → 403 零写入
        oDraft = await E.req(ac, "POST", f"{CANVAS}/drafts", identity="ordinary",
                             label="L2.03-8.ordinary-canvas-draft",
                             json={"draft_key": "q4d05-user-canvas", "edits": edits})
        r8["ordinaryDenied"] = {"status": oDraft.status_code, "body": oDraft.json()}
        r8["noWriteAfterOrdinary"] = snap()
        out["L2_03_row8"] = r8

        # ---------- L2.03 第10行：预检 / 冲突 / 撤销 / JOIN 边界 ----------
        r10: dict = {}
        # 取 live 类 id（DIM_FACILITY）
        classRow = _sqlJson("select json_build_object('id', id) from ontology_class where class_name='DIM_FACILITY' and valid_to is null limit 1;")
        # 1) 合法 PROPERTY 预检（在生类 DWD_BOM 新属性）
        propItem = {
            "kind": "PROPERTY", "operation": "CREATE",
            "payload": {"className": "DWD_BOM", "propertyName": "L2D05_PREFLIGHT_OK",
                        "propertyAlias": "预检通过属性", "dataType": "VARCHAR2"},
        }
        pfOk = await E.req(ac, "POST", f"{DRAFTS}/preflight", identity="admin",
                           label="L2.03-10.preflight-valid-property",
                           json={"items": [propItem]})
        r10["preflightPropOk"] = {"status": pfOk.status_code, "body": pfOk.json()}
        # 2) STALE_REVISION（base_digest 过期）
        staleItem = {
            "kind": "CLASS", "operation": "UPDATE", "targetId": classRow["id"],
            "payload": {"description": "stale 测试"}, "baseDigest": "0" * 64,
        }
        pfStale = await E.req(ac, "POST", f"{DRAFTS}/preflight", identity="admin",
                              label="L2.03-10.preflight-stale-revision",
                              json={"items": [staleItem]})
        r10["preflightStale"] = {"status": pfStale.status_code, "body": pfStale.json()}
        # 3) 跨批冲突 CROSS_DOMAIN_REFERENCE：另开一批占用同名类
        openA = await E.req(ac, "POST", DRAFTS, identity="admin",
                            label="L2.03-10.open-draft-a",
                            json={"draftKey": "q4d05-open-a",
                                  "items": [{"kind": "CLASS", "operation": "CREATE",
                                             "payload": {"className": "Q4D05_CROSS_CLASS"}}]})
        r10["openDraftA"] = {"status": openA.status_code, "body": openA.json()}
        pfCross = await E.req(ac, "POST", f"{DRAFTS}/preflight", identity="admin",
                              label="L2.03-10.preflight-cross-domain",
                              params={"draftKey": "q4d05-open-b"},
                              json={"items": [{"kind": "CLASS", "operation": "CREATE",
                                               "payload": {"className": "Q4D05_CROSS_CLASS"}}]})
        r10["preflightCross"] = {"status": pfCross.status_code, "body": pfCross.json()}
        # 4) 重复行（同批两条同名类）→ DUPLICATE_CODE
        dupItem = {"kind": "CLASS", "operation": "CREATE",
                   "payload": {"className": "Q4D05_DUP_ROW_CLASS"}}
        pfDup = await E.req(ac, "POST", f"{DRAFTS}/preflight", identity="admin",
                            label="L2.03-10.preflight-duplicate-rows",
                            json={"items": [dupItem, dupItem]})
        r10["preflightDuplicate"] = {"status": pfDup.status_code, "body": pfDup.json()}
        # 5) JOIN 模板预检/确认（设计边界 ONT09_JOIN_NOT_DRAFTABLE，书面结论见 R15 C1-review）
        joinTpl = {
            "schemaVersion": "ont-template/v1",
            "templateCode": "q4d05-join-boundary",
            "templateName": "Q4-D05 JOIN 边界样本",
            "templateVersion": "1.0.0",
            "classes": [
                {"code": "Q4D05_JOIN_A", "sourceTable": "Q4D05_JOIN_A"},
                {"code": "Q4D05_JOIN_B", "sourceTable": "Q4D05_JOIN_B"},
            ],
            "properties": [],
            "joins": [{
                "sourceClassCode": "Q4D05_JOIN_A", "sourceColumns": ["ID"],
                "targetClassCode": "Q4D05_JOIN_B", "targetColumns": ["ID"],
            }],
            "relations": [],
        }
        jp = await E.req(ac, "POST", f"{IMPORT}/preview", identity="admin",
                         label="L2.03-10.join-template-preview", json=joinTpl)
        jpb = jp.json()
        r10["joinPreview"] = {
            "status": jp.status_code,
            "hasErrors": jpb.get("hasErrors"), "summary": jpb.get("summary"),
            "unsupported": (jpb.get("apply") or {}).get("unsupported"),
            "issues": jpb.get("issues"),
        }
        jaBody = {"template": joinTpl, "inputDigest": jpb.get("inputDigest"),
                  "previewDigest": jpb.get("previewDigest"),
                  "baseReleaseId": jpb.get("baseReleaseId")}
        ja = await E.req(ac, "POST", f"{IMPORT}/apply", identity="admin",
                         label="L2.03-10.join-template-apply", json=jaBody)
        r10["joinApply"] = {"status": ja.status_code, "body": ja.json()}
        # 6) 草稿撤销（q4d05-open-a）：REVOKED，行保留，重复撤销幂等
        rev = await E.req(ac, "POST", f"{DRAFTS}/q4d05-open-a/revoke", identity="admin",
                          label="L2.03-10.revoke-open-a")
        rev2 = await E.req(ac, "POST", f"{DRAFTS}/q4d05-open-a/revoke", identity="admin",
                           label="L2.03-10.revoke-open-a-repeat")
        revRead = await E.req(ac, "GET", f"{DRAFTS}/q4d05-open-a", identity="admin",
                              label="L2.03-10.revoke-readback")
        r10["revoke"] = {"status": rev.status_code, "body": rev.json()}
        r10["revokeRepeat"] = {"status": rev2.status_code, "statusField": rev2.json().get("status")}
        r10["revokeReadback"] = {"status": revRead.status_code,
                                 "groupStatus": revRead.json().get("status"),
                                 "itemStatuses": [i.get("status") for i in (revRead.json().get("items") or [])]}
        # 7) 普通用户无权（knowledge-drafts 写）→ 403
        oOpen = await E.req(ac, "POST", DRAFTS, identity="ordinary",
                            label="L2.03-10.ordinary-create-draft",
                            json={"draftKey": "q4d05-user-draft",
                                  "items": [{"kind": "CLASS", "operation": "CREATE",
                                             "payload": {"className": "Q4D05_USER_CLASS"}}]})
        r10["ordinaryDenied"] = {"status": oOpen.status_code, "body": oOpen.json()}
        r10["post"] = snap()
        out["L2_03_row10"] = r10
        out["post"] = snap()
        out["effectiveUnchanged"] = {
            k: out["pre"][k] == out["post"][k]
            for k in ("classes", "relations", "releases", "activeReleases", "relTriples")
        }
        E.writeEvidence("l2_03_canvas_drafts.json", out)
        print(json.dumps({
            "row8_views": r8["viewsStatus"],
            "row8_validate": r8["validate"],
            "row8_invalid": r8["invalidEntry"]["status"],
            "row8_create": r8["create"]["status"],
            "row8_readback": r8["readback"],
            "row8_ordinary": r8["ordinaryDenied"]["status"],
            "row10_propOk": r10["preflightPropOk"]["status"],
            "row10_stale": r10["preflightStale"]["body"],
            "row10_cross": r10["preflightCross"]["body"],
            "row10_dup": r10["preflightDuplicate"]["body"],
            "row10_joinPreview": r10["joinPreview"],
            "row10_joinApply": r10["joinApply"],
            "row10_revoke": [r10["revoke"]["status"], r10["revokeRepeat"]["status"],
                             r10["revokeReadback"]["groupStatus"],
                             r10["revokeReadback"]["itemStatuses"]],
            "row10_ordinary": r10["ordinaryDenied"]["status"],
            "effectiveUnchanged": out["effectiveUnchanged"],
            "prePost": {"draftRows": (out["pre"]["draftRows"], out["post"]["draftRows"]),
                        "draftKeys": out["post"]["draftKeys"],
                        "active": out["post"]["activeReleases"]},
        }, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
