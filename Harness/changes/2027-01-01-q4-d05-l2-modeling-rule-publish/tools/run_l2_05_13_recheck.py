"""D05 · L2.05 第13行终点复读（同一身份 l2_reader，恢复演练后的最终状态）：
PDF 页区 / Excel 单元格回查、旧版/发布版/恢复版行键与版本、缓存新度、无重复关系。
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

SEMREL = "/api/v1/semantic/releases"
CANVAS = "/api/v1/ontology/canvas"
DRAFTS = "/api/v1/knowledge-drafts"


def _sqlJson(sql: str):
    out = subprocess.run(
        ["psql", "-h", "localhost", "-p", "5434", "-U", "qa_user",
         "-d", "qa_metadata_test_q4d05", "-Atc", sql],
        env={"PGPASSWORD": os.environ.get("PGPASSWORD", ""), "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"},
        capture_output=True, text=True, check=True,
    )
    return json.loads(out.stdout.strip())


async def docRead(ac, identity: str, labelPrefix: str, catalogId: int) -> dict:
    detail = await E.req(ac, "GET", f"/api/v1/documents/{catalogId}", identity=identity,
                         label=f"{labelPrefix}.doc-{catalogId}-detail")
    versions = await E.req(ac, "GET", f"/api/v1/documents/{catalogId}/versions", identity=identity,
                           label=f"{labelPrefix}.doc-{catalogId}-versions")
    vlist = versions.json() if isinstance(versions.json(), list) else []
    vid = vlist[0]["id"] if vlist else None
    blocks = await E.req(ac, "GET", f"/api/v1/documents/{catalogId}/versions/{vid}/blocks",
                         identity=identity, label=f"{labelPrefix}.doc-{catalogId}-blocks",
                         params={"limit": 50}) if vid else None
    bj = blocks.json() if blocks is not None else {}
    return {
        "catalogId": catalogId,
        "detailStatus": detail.status_code,
        "documentId": (detail.json() or {}).get("documentId") if detail.status_code == 200 else None,
        "versionsStatus": versions.status_code,
        "versions": [{"id": v.get("id"), "versionNo": v.get("versionNo"),
                      "status": v.get("status")} for v in vlist],
        "versionId": vid,
        "blocksStatus": blocks.status_code if blocks is not None else None,
        "run": {k: (bj.get("run") or {}).get(k)
                for k in ("id", "runNo", "blockCount", "pageCount", "qualityStatus")},
        "locators": [
            {"blockNo": b.get("blockNo"), "blockId": b.get("blockId"),
             "locator": b.get("locator")}
            for b in (bj.get("blocks") or [])
        ],
    }


async def main() -> int:
    out: dict = {}
    async with E.apiClient() as ac:
        # 1) 终点读数（同一身份 l2_reader）
        end: dict = {}
        end["pdf"] = await docRead(ac, "l2_reader", "L2.05-13.final", 288)
        end["excel"] = await docRead(ac, "l2_reader", "L2.05-13.final", 375)
        n1 = await E.req(ac, "GET", f"{CANVAS}/classes/DWD_BOM", identity="l2_reader",
                         label="L2.05-13.final.node-DWD_BOM")
        l1 = await E.req(ac, "GET", f"{CANVAS}/list", identity="l2_reader",
                         label="L2.05-13.final.canvas-list")
        end["canvasNodeDwdBom"] = {
            "status": n1.status_code, "objectKey": n1.json().get("objectKey"),
            "baseDigest": n1.json().get("baseDigest"),
        }
        end["canvasList"] = {"status": l1.status_code, "total": l1.json().get("total")}
        # 普通用户对照（无 L2 权限）仍 403
        ordDoc = await E.req(ac, "GET", "/api/v1/documents/288", identity="ordinary",
                             label="L2.05-13.final.ordinary-doc288")
        end["ordinaryDoc288"] = ordDoc.status_code

        # 2) 起点证据对比（规范化：blockNo+locator / version id+no+status）
        startPath = E.EVIDENCE / "l2_04_publish_draft.json"
        start = json.loads(startPath.read_text(encoding="utf-8"))["L2_05_row13_start"]
        def normLocs(doc):
            return {b.get("blockNo"): json.dumps(b.get("locator"), sort_keys=True)
                    for b in (doc.get("locators") or [])}
        def normVers(doc):
            return [(v.get("id"), v.get("versionNo"), v.get("status"))
                    for v in (doc.get("versions") or [])]
        end["compareWithStart"] = {
            "pdfLocatorsSame": normLocs(start["pdf"]) == normLocs(end["pdf"]),
            "excelLocatorsSame": normLocs(start["excel"]) == normLocs(end["excel"]),
            "pdfVersionsSame": normVers(start["pdf"]) == normVers(end["pdf"]),
            "excelVersionsSame": normVers(start["excel"]) == normVers(end["excel"]),
            "pdfBlocks": (len(normLocs(start["pdf"])), len(normLocs(end["pdf"]))),
            "excelBlocks": (len(normLocs(start["excel"])), len(normLocs(end["excel"]))),
            "dwdBomBaseDigestSame": (
                start["canvasNodeDwdBom"]["baseDigest"]
                == end["canvasNodeDwdBom"]["baseDigest"]),
            "startCanvasListTotal": start.get("canvasListTotal"),
            "endCanvasListTotal": end["canvasList"]["total"],
            "ordinaryDoc288Start": start["ordinaryDoc288"]["status"],
            "ordinaryDoc288End": end["ordinaryDoc288"],
        }
        out["L2_05_row13_final"] = end

        # 3) 旧版 / 发布版 / 恢复版：行键（manifest objects）与版本（hash / status）
        relIds = [1, 25, 26, 27, 28, 29]
        relInfo = {}
        for rid in relIds:
            resp = await E.req(ac, "GET", f"{SEMREL}/{rid}", identity="admin",
                               label=f"L2.05-13.final.release-{rid}")
            if resp.status_code != 200:
                relInfo[str(rid)] = {"status": resp.status_code}
                continue
            j = resp.json()
            manifest = j.get("manifest") or {}
            classes = sorted(c.get("className") for c in (manifest.get("classes") or []))
            relInfo[str(rid)] = {
                "id": j.get("id"), "version": j.get("version"), "status": j.get("status"),
                "manifestHash": j.get("manifestHash") or j.get("manifest_hash"),
                "classCount": len(classes),
                "classKeysHead": classes[:3],
                "hasPurchaseOrderLine": "PurchaseOrderLine" in classes,
                "tplClasses": [c for c in classes if c.startswith("Q4D05_TPL")],
                "r14Classes": [c for c in classes if c.startswith("Q4D05_R14")],
                "kpiCount": len(manifest.get("kpis") or []),
                "joinCount": len(manifest.get("joins") or []),
            }
        out["versionRowKeys"] = relInfo
        out["versionRelations"] = {
            "restored29_eq_27": (
                relInfo["29"]["manifestHash"] == relInfo["27"]["manifestHash"]),
            "restored29_eq_25": (
                relInfo["29"]["manifestHash"] == relInfo["25"]["manifestHash"]),
            "changed_25_vs_1": relInfo["25"]["manifestHash"] != relInfo["1"]["manifestHash"],
            "changed_26_vs_25": relInfo["26"]["manifestHash"] != relInfo["25"]["manifestHash"],
            "changed_28_vs_27": relInfo["28"]["manifestHash"] != relInfo["27"]["manifestHash"],
        }
        # 4) 当前状态：active / 缓存新度 / 无重复关系 / 文档关联
        act = await E.req(ac, "GET", f"{SEMREL}/active", identity="admin",
                          label="L2.05-13.final.active")
        aj = act.json() or {}
        out["activeNow"] = {
            "status": act.status_code, "id": aj.get("id"), "version": aj.get("version"),
            "manifestHash": aj.get("manifestHash") or aj.get("manifest_hash"),
        }
        out["dbState"] = _sqlJson(
            "select json_build_object("
            "'classesLive', (select count(*) from ontology_class where valid_to is null),"
            "'relations', (select count(*) from ontology_relation),"
            "'relTriples', (select coalesce(json_agg(s.class_name||'>'||r.relation_type||'>'||t.class_name order by r.id),'[]'::json) from ontology_relation r join ontology_class s on s.id=r.source_class_id join ontology_class t on t.id=r.target_class_id),"
            "'dupRelTriples', (select count(*) from (select s.class_name, t.class_name, r.relation_type, count(*) c from ontology_relation r join ontology_class s on s.id=r.source_class_id join ontology_class t on t.id=r.target_class_id group by 1,2,3 having count(*) > 1) x),"
            "'docEntityRelations', (select count(*) from document_entity_relation),"
            "'evidenceRows', (select count(*) from evidence),"
            "'releases', (select count(*) from semantic_release),"
            "'r14ClassStates', (select coalesce(json_agg(json_build_object('name',class_name,'validTo',valid_to) order by id),'[]'::json) from ontology_class where class_name like 'Q4D05_R14%'),"
            "'tplClassStates', (select coalesce(json_agg(json_build_object('name',class_name,'validFrom',valid_from,'validTo',valid_to) order by id),'[]'::json) from ontology_class where class_name like 'Q4D05_TPL%')"
            ");"
        )
        E.writeEvidence("l2_05_13_final.json", out)
        print(json.dumps({
            "compareWithStart": end["compareWithStart"],
            "pdfRun": end["pdf"]["run"], "excelRun": end["excel"]["run"],
            "pdfLocators": end["pdf"]["locators"],
            "excelLocators": end["excel"]["locators"][:2],
            "canvas": {"node": end["canvasNodeDwdBom"], "list": end["canvasList"]},
            "versionRowKeys": relInfo,
            "versionRelations": out["versionRelations"],
            "activeNow": out["activeNow"],
            "dbState": out["dbState"],
        }, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
