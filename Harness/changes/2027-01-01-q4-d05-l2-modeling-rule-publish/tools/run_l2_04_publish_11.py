"""D05 · L2.04 第11行：以真实草稿键（ont08-34 / candidate #34）批准并发布本体。

同时抓 L2.05 第13行的「起点」读数（同一身份 l2_reader 查 PDF 页区 / Excel 单元格）。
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
CANVAS = "/api/v1/ontology/canvas"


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


async def documentFacts(ac, identity: str, labelPrefix: str, catalogId: int, docName: str) -> dict:
    """同一身份读目录 + 版本 + 解析块（PDF 页区 / Excel 单元格）。"""
    detail = await E.req(ac, "GET", f"/api/v1/documents/{catalogId}", identity=identity,
                         label=f"{labelPrefix}.doc-{catalogId}-detail")
    versions = await E.req(ac, "GET", f"/api/v1/documents/{catalogId}/versions", identity=identity,
                           label=f"{labelPrefix}.doc-{catalogId}-versions")
    vlist = versions.json() if isinstance(versions.json(), list) else []
    versionId = vlist[0]["id"] if vlist else None
    blocks = None
    runs = None
    if versionId is not None:
        runs = await E.req(ac, "GET", f"/api/v1/documents/{catalogId}/versions/{versionId}/runs",
                           identity=identity, label=f"{labelPrefix}.doc-{catalogId}-runs")
        blocks = await E.req(ac, "GET", f"/api/v1/documents/{catalogId}/versions/{versionId}/blocks",
                             identity=identity, label=f"{labelPrefix}.doc-{catalogId}-blocks",
                             params={"limit": 20})
    bjson = blocks.json() if blocks is not None else {}
    blk = bjson.get("blocks") if isinstance(bjson, dict) else None
    return {
        "catalogId": catalogId,
        "documentName": docName,
        "detailStatus": detail.status_code,
        "detail": {k: (detail.json().get(k) if detail.status_code == 200 else None)
                   for k in ("documentId", "documentName", "securityLevel", "status",
                             "publishedVersionId", "versionNo", "aiContextEnabled")},
        "versionsStatus": versions.status_code,
        "versions": [{"id": v.get("id"), "versionNo": v.get("versionNo"),
                      "status": v.get("status"), "fileName": v.get("fileName")}
                     for v in vlist],
        "versionId": versionId,
        "runsStatus": runs.status_code if runs is not None else None,
        "blocksStatus": blocks.status_code if blocks is not None else None,
        "blockCount": bjson.get("total") if isinstance(bjson, dict) else None,
        "locators": [
            {"blockNo": b.get("blockNo"), "blockId": b.get("blockId"),
             "blockType": b.get("blockType"), "locator": b.get("locator"),
             "textHead": (b.get("text") or "")[:60]}
            for b in (blk or [])[:6]
        ] if isinstance(blk, list) else None,
    }


async def main() -> int:
    out: dict = {"pre": snap()}
    async with E.apiClient() as ac:
        # ---------- L2.05 第13行 · 起点读数（同一身份 l2_reader）----------
        start13: dict = {}
        start13["pdf"] = await documentFacts(ac, "l2_reader", "L2.05-13.start", 288, "DOC-EVAL-002 PDF")
        start13["excel"] = await documentFacts(ac, "l2_reader", "L2.05-13.start", 375, "DOC-EVAL-047 XLSX")
        # 普通用户（无 L2 密级）对照：应 403
        ordDoc = await E.req(ac, "GET", "/api/v1/documents/288", identity="ordinary",
                             label="L2.05-13.start.ordinary-doc288")
        start13["ordinaryDoc288"] = {"status": ordDoc.status_code, "body": ordDoc.json()}
        # 同一身份画布/本体查询
        n1 = await E.req(ac, "GET", f"{CANVAS}/classes/DWD_BOM", identity="l2_reader",
                         label="L2.05-13.start.l2reader-node-DWD_BOM")
        l1 = await E.req(ac, "GET", f"{CANVAS}/list", identity="l2_reader",
                         label="L2.05-13.start.l2reader-canvas-list")
        start13["canvasNodeDwdBom"] = {"status": n1.status_code,
                                       "objectKey": n1.json().get("objectKey"),
                                       "baseDigest": n1.json().get("baseDigest"),
                                       "validityAt": n1.json().get("validityAt")}
        start13["canvasListStatus"] = l1.status_code
        start13["canvasListTotal"] = l1.json().get("total")
        out["L2_05_row13_start"] = start13

        # ---------- L2.04 第11行：以真实草稿键批准并发布 ----------
        r11: dict = {}
        draftKey = "ont08-34"
        d0 = await E.req(ac, "GET", f"{DRAFTS}/{draftKey}", identity="admin",
                         label="L2.04-11.draft-before")
        r11["draftBefore"] = {"status": d0.status_code, "body": d0.json()}
        active0 = await E.req(ac, "GET", f"{SEMREL}/active", identity="admin",
                              label="L2.04-11.active-before")
        r11["activeBefore"] = {"status": active0.status_code,
                               "id": (active0.json() or {}).get("id"),
                               "version": (active0.json() or {}).get("version"),
                               "manifestHash": (active0.json() or {}).get("manifest_hash")}
        # 未审批不能发布（审批门）
        early = await E.req(ac, "POST", f"{DRAFTS}/{draftKey}/publish", identity="admin",
                            label="L2.04-11.publish-before-approve",
                            json={"version": "v2027-d05-11"})
        r11["publishBeforeApprove"] = {"status": early.status_code, "body": early.json()}
        # 批准：绑定候选摘要
        appr = await E.req(ac, "POST", f"{DRAFTS}/{draftKey}/approve", identity="admin",
                           label="L2.04-11.approve-draft")
        apprBody = appr.json()
        r11["approve"] = {
            "status": appr.status_code, "groupStatus": apprBody.get("status"),
            "items": [
                {"kind": i.get("kind"), "operation": i.get("operation"),
                 "status": i.get("status"), "candidateDigest": i.get("candidateDigest"),
                 "reviewedBy": i.get("reviewedBy")}
                for i in (apprBody.get("items") or [])
            ],
        }
        # 批准后 ACTIVE 不变直到发布
        active1 = await E.req(ac, "GET", f"{SEMREL}/active", identity="admin",
                              label="L2.04-11.active-after-approve")
        r11["activeAfterApprove"] = {"status": active1.status_code,
                                     "id": (active1.json() or {}).get("id"),
                                     "manifestHash": (active1.json() or {}).get("manifest_hash")}
        # 发布
        pub = await E.req(ac, "POST", f"{DRAFTS}/{draftKey}/publish", identity="admin",
                          label="L2.04-11.publish-draft", json={"version": "v2027-d05-11"})
        pubBody = pub.json()
        r11["publish"] = {"status": pub.status_code, "body": pubBody}
        releaseId = pubBody.get("releaseId")
        r11["releaseId"] = releaseId
        if releaseId:
            # 发布读回：release / active / 反查草稿 / 投影分列
            rel = await E.req(ac, "GET", f"{SEMREL}/{releaseId}", identity="admin",
                              label="L2.04-11.get-release")
            r11["release"] = {"status": rel.status_code,
                              "id": rel.json().get("id"), "version": rel.json().get("version"),
                              "statusField": rel.json().get("status"),
                              "manifestHash": rel.json().get("manifest_hash"),
                              "activatedTime": rel.json().get("activated_time"),
                              "manifestClasses": [c.get("className") for c in
                                                  ((rel.json().get("manifest") or {}).get("classes") or [])][-10:]}
            active2 = await E.req(ac, "GET", f"{SEMREL}/active", identity="admin",
                                  label="L2.04-11.active-after-publish")
            r11["activeAfterPublish"] = {"status": active2.status_code,
                                         "id": (active2.json() or {}).get("id"),
                                         "manifestHash": (active2.json() or {}).get("manifest_hash")}
            rev = await E.req(ac, "GET", DRAFTS, identity="admin",
                              label="L2.04-11.drafts-by-release", params={"releaseId": releaseId})
            r11["draftsByRelease"] = {
                "status": rev.status_code,
                "draftKeys": [(g.get("draftKey"), g.get("status"), g.get("releaseId"),
                               g.get("sourceType"), g.get("sourceRef"))
                              for g in (rev.json() or [])],
            }
            proj = await E.req(ac, "GET", f"{DRAFTS}/releases/{releaseId}/projections",
                               identity="admin", label="L2.04-11.projections")
            r11["projections"] = {"status": proj.status_code, "body": proj.json()}
            d1 = await E.req(ac, "GET", f"{DRAFTS}/{draftKey}", identity="admin",
                             label="L2.04-11.draft-after")
            r11["draftAfter"] = {
                "status": d1.status_code, "groupStatus": d1.json().get("status"),
                "releaseId": d1.json().get("releaseId"),
                "itemsStatus": [i.get("status") for i in (d1.json().get("items") or [])],
                "publishedAt": [i.get("publishedAt") for i in (d1.json().get("items") or [])],
            }
            # 四视图同一稳定键（卡片/列表/树/画布）
            views = {}
            v_args = {
                "cards": (f"{CANVAS}/cards", {}),
                "list": (f"{CANVAS}/list", {}),
                "tree": (f"{CANVAS}/tree", {}),
                "graph": (f"{CANVAS}", {}),
            }
            for name, (path, params) in v_args.items():
                resp = await E.req(ac, "GET", path, identity="admin",
                                   label=f"L2.04-11.view-{name}", params=params or None)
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
                    "hasClassKey": "class:PurchaseOrder" in keys,
                    "keySample": sorted(k for k in keys if k and "PurchaseOrder" in k)[:5],
                }
            r11["views"] = views
            node = await E.req(ac, "GET", f"{CANVAS}/classes/PurchaseOrder", identity="admin",
                               label="L2.04-11.node-detail-PurchaseOrder")
            nbj = node.json()
            r11["nodeDetailPurchaseOrder"] = {
                "status": node.status_code,
                "objectKey": nbj.get("objectKey"), "code": nbj.get("code"),
                "alias": nbj.get("alias"), "sourceTable": nbj.get("sourceTable"),
                "validityAt": nbj.get("validityAt"), "baseDigest": nbj.get("baseDigest"),
            }
            # 有效期（类行 valid_from / valid_to）
            r11["classRow"] = _sqlJson(
                "select json_build_object('id',id,'className',class_name,'validFrom',valid_from,'validTo',valid_to,'sourceTable',source_table) "
                "from ontology_class where class_name='PurchaseOrder' order by id desc limit 1;"
            )
            # 投影状态分列摘要
            states = {p.get("target"): p.get("status") for p in (proj.json() or [])}
            r11["projectionStates"] = states
        out["L2_04_row11"] = r11
        out["post"] = snap()
        E.writeEvidence("l2_04_publish_draft.json", out)
        print(json.dumps({
            "start13": {
                "pdf": {k: out["L2_05_row13_start"]["pdf"][k] for k in
                        ("detailStatus", "versionsStatus", "blocksStatus", "blockCount")},
                "pdfLocators": out["L2_05_row13_start"]["pdf"]["locators"][:2],
                "excel": {k: out["L2_05_row13_start"]["excel"][k] for k in
                          ("detailStatus", "versionsStatus", "blocksStatus", "blockCount")},
                "excelLocators": out["L2_05_row13_start"]["excel"]["locators"][:2],
                "ordinaryDoc288": out["L2_05_row13_start"]["ordinaryDoc288"]["status"],
                "l2CanvasNode": out["L2_05_row13_start"]["canvasNodeDwdBom"],
            },
            "row11": {
                "publishBeforeApprove": r11["publishBeforeApprove"]["status"],
                "approve": r11["approve"]["status"],
                "approveGroupStatus": r11["approve"]["groupStatus"],
                "approveDigests": [i["candidateDigest"] for i in r11["approve"]["items"]],
                "activeBefore": r11["activeBefore"],
                "activeAfterApprove": r11["activeAfterApprove"],
                "publish": r11["publish"]["status"],
                "publishBody": r11["publish"]["body"],
                "release": r11.get("release"),
                "activeAfterPublish": r11.get("activeAfterPublish"),
                "draftsByRelease": r11.get("draftsByRelease"),
                "draftAfter": r11.get("draftAfter"),
                "views": r11.get("views"),
                "nodeDetail": r11.get("nodeDetailPurchaseOrder"),
                "classRow": r11.get("classRow"),
                "projections": r11.get("projections"),
            },
            "snap": {"pre": out["pre"], "post": out["post"]},
        }, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
