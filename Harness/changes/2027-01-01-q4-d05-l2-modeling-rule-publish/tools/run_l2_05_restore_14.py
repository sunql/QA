"""D05 · L2.05 第14行（恢复前一版本副本式 + 重放投影两次）与第13行终点读数
（同一身份 l2_reader 回查 PDF 页区 / Excel 单元格；旧版/发布版/恢复版行键、引用、版本、缓存）。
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
TARGET_RELEASE = 25  # 发布版（v2027-d05-11），当前 active=26 的直接前驱
OLD_RELEASE = 1  # 旧基线（v-p2-d12）
ROLLBACK_VERSION = "v2027-d05-rb-14"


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
        "'releaseRows', (select coalesce(json_agg(json_build_object('id',id,'version',version,'domain',domain_code,'status',status,'hash',manifest_hash,'base',base_release_id) order by id),'[]'::json) from semantic_release),"
        "'active', (select coalesce(json_agg(json_build_object('id',id,'version',version,'hash',manifest_hash) order by id),'[]'::json) from semantic_release where status='ACTIVE'),"
        "'classesLive', (select count(*) from ontology_class where valid_to is null),"
        "'relations', (select count(*) from ontology_relation),"
        "'relTriples', (select coalesce(json_agg(s.class_name||'>'||r.relation_type||'>'||t.class_name order by r.id),'[]'::json) from ontology_relation r join ontology_class s on s.id=r.source_class_id join ontology_class t on t.id=r.target_class_id),"
        "'dupRelTriples', (select count(*) from (select s.class_name, t.class_name, r.relation_type, count(*) c from ontology_relation r join ontology_class s on s.id=r.source_class_id join ontology_class t on t.id=r.target_class_id group by 1,2,3 having count(*) > 1) x),"
        "'projectionRows', (select coalesce(json_agg(json_build_object('releaseId',release_id,'target',target,'status',status,'attempts',attempts) order by release_id,target),'[]'::json) from release_projection_state),"
        "'tplClassRows', (select coalesce(json_agg(json_build_object('id',id,'name',class_name,'validFrom',valid_from,'validTo',valid_to) order by id),'[]'::json) from ontology_class where class_name like 'Q4D05_TPL%'),"
        "'purchaseOrderLineRows', (select coalesce(json_agg(json_build_object('id',id,'name',class_name,'validFrom',valid_from,'validTo',valid_to) order by id),'[]'::json) from ontology_class where class_name='PurchaseOrderLine'),"
        "'auditRollback', (select count(*) from audit_log where entity_type='semantic_release' and action='CREATE')"
        ");"
    )


async def docRead(ac, identity: str, labelPrefix: str, catalogId: int) -> dict:
    detail = await E.req(ac, "GET", f"/api/v1/documents/{catalogId}", identity=identity,
                         label=f"{labelPrefix}.doc-{catalogId}-detail")
    versions = await E.req(ac, "GET", f"/api/v1/documents/{catalogId}/versions", identity=identity,
                           label=f"{labelPrefix}.doc-{catalogId}-versions")
    vlist = versions.json() if isinstance(versions.json(), list) else []
    vid = vlist[0]["id"] if vlist else None
    blocks = await E.req(ac, "GET", f"/api/v1/documents/{catalogId}/versions/{vid}/blocks",
                         identity=identity, label=f"{labelPrefix}.doc-{catalogId}-blocks",
                         params={"limit": 10}) if vid else None
    bj = blocks.json() if blocks is not None else {}
    run = bj.get("run") if isinstance(bj, dict) else None
    return {
        "catalogId": catalogId,
        "detailStatus": detail.status_code,
        "documentId": (detail.json() or {}).get("documentId") if detail.status_code == 200 else None,
        "versionsStatus": versions.status_code,
        "versions": [{"id": v.get("id"), "versionNo": v.get("versionNo"),
                      "status": v.get("status")} for v in vlist],
        "versionId": vid,
        "blocksStatus": blocks.status_code if blocks is not None else None,
        "run": {k: (run or {}).get(k) for k in ("id", "runNo", "blockCount", "pageCount",
                                                "qualityStatus")},
        "locators": [
            {"blockNo": b.get("blockNo"), "blockId": b.get("blockId"),
             "locator": b.get("locator")}
            for b in (bj.get("blocks") or [])[:3]
        ] if isinstance(bj, dict) else None,
    }


async def main() -> int:
    out: dict = {"pre": snap()}
    async with E.apiClient() as ac:
        r14: dict = {}
        # 1) 负例：回滚到非直接前驱（旧基线 1）→ 必须拒绝，不覆盖后续批次
        neg = await E.req(ac, "POST", f"{SEMREL}/{OLD_RELEASE}/rollback", identity="admin",
                          label="L2.05-14.rollback-non-direct-predecessor",
                          json={"version": "q4d05-rb-old", "note": "负例：跨批回滚"})
        r14["rollbackOldRefused"] = {"status": neg.status_code, "body": neg.json()}
        # 2) 恢复前一版本（副本式）：目标 = 25（当前 active 26 的直接前驱）
        rolled = await E.req(ac, "POST", f"{SEMREL}/{TARGET_RELEASE}/rollback", identity="admin",
                             label="L2.05-14.rollback-previous-version",
                             json={"version": ROLLBACK_VERSION, "note": "D05 L2.05 恢复演练"})
        rj = rolled.json()
        r14["rollback"] = {"status": rolled.status_code, "body": rj}
        restoredId = (rj.get("release") or {}).get("id")
        r14["restoredReleaseId"] = restoredId
        # 缓存：同一进程立即读 active 应已切换（semanticRegistry 缓存失效）
        act = await E.req(ac, "GET", f"{SEMREL}/active", identity="admin",
                          label="L2.05-14.active-after-rollback")
        r14["activeAfterRollback"] = {
            "status": act.status_code, "id": (act.json() or {}).get("id"),
            "version": (act.json() or {}).get("version"),
            "manifestHash": (act.json() or {}).get("manifestHash")
            or (act.json() or {}).get("manifest_hash"),
        }
        if restoredId:
            rel = await E.req(ac, "GET", f"{SEMREL}/{restoredId}", identity="admin",
                              label="L2.05-14.get-restored-release")
            r14["restoredRelease"] = {
                "status": rel.status_code, "id": rel.json().get("id"),
                "version": rel.json().get("version"), "statusField": rel.json().get("status"),
                "manifestHash": rel.json().get("manifestHash") or rel.json().get("manifest_hash"),
                "activatedTime": rel.json().get("activatedTime") or rel.json().get("activated_time"),
                "classCount": len((rel.json().get("manifest") or {}).get("classes") or []),
            }
            # 3) 重放投影两次（仅关系类目标：隔离环境不动共享 Neo4j/Milvus）
            rep1 = await E.req(ac, "POST", f"{DRAFTS}/releases/{restoredId}/projections/replay",
                               identity="admin", label="L2.05-14.replay-1",
                               json={"targets": ["DOCUMENT_RELATION", "SEMANTIC_RELATION"]})
            rep2 = await E.req(ac, "POST", f"{DRAFTS}/releases/{restoredId}/projections/replay",
                               identity="admin", label="L2.05-14.replay-2",
                               json={"targets": ["DOCUMENT_RELATION", "SEMANTIC_RELATION"]})
            r14["replay1"] = {"status": rep1.status_code, "body": rep1.json()}
            r14["replay2"] = {"status": rep2.status_code, "body": rep2.json()}
            proj = await E.req(ac, "GET", f"{DRAFTS}/releases/{restoredId}/projections",
                               identity="admin", label="L2.05-14.projections-restored")
            r14["projectionsRestored"] = proj.json()
            # 发布版/旧版 manifest 行键
            oldRel = await E.req(ac, "GET", f"{SEMREL}/{OLD_RELEASE}", identity="admin",
                                 label="L2.05-14.get-old-release")
            pubRel = await E.req(ac, "GET", f"{SEMREL}/{TARGET_RELEASE}", identity="admin",
                                 label="L2.05-14.get-published-release")
            def classNames(resp):
                return sorted(
                    c.get("className") for c in
                    ((resp.json().get("manifest") or {}).get("classes") or [])
                )
            r14["versionKeys"] = {
                "old": {"id": OLD_RELEASE,
                        "classes": sorted(set(classNames(oldRel)) - set(classNames(pubRel))),
                        "classCount": len(classNames(oldRel))},
                "published": {"id": TARGET_RELEASE,
                              "classes": sorted(set(classNames(pubRel)) - set(classNames(oldRel))),
                              "classCount": len(classNames(pubRel))},
                "restored": {"id": restoredId,
                             "classesNew": sorted(set(classNames(rel)) - set(classNames(pubRel))),
                             "sameAsPublished": classNames(rel) == classNames(pubRel),
                             "classCount": len(classNames(rel))},
            }
        out["L2_05_row14"] = r14
        out["post"] = snap()

        # ---------- L2.05 第13行 · 终点读数（同一身份 l2_reader）----------
        end13: dict = {}
        end13["pdf"] = await docRead(ac, "l2_reader", "L2.05-13.end", 288)
        end13["excel"] = await docRead(ac, "l2_reader", "L2.05-13.end", 375)
        n1 = await E.req(ac, "GET", f"{CANVAS}/classes/DWD_BOM", identity="l2_reader",
                         label="L2.05-13.end.l2reader-node-DWD_BOM")
        l1 = await E.req(ac, "GET", f"{CANVAS}/list", identity="l2_reader",
                         label="L2.05-13.end.l2reader-canvas-list")
        end13["canvasNodeDwdBom"] = {
            "status": n1.status_code, "objectKey": n1.json().get("objectKey"),
            "baseDigest": n1.json().get("baseDigest"),
            "validityAt": n1.json().get("validityAt"),
        }
        end13["canvasList"] = {"status": l1.status_code, "total": l1.json().get("total")}
        # 对照起点读数（保存于 l2_04_publish_draft.json）
        startPath = E.EVIDENCE / "l2_04_publish_draft.json"
        if startPath.exists():
            start = json.loads(startPath.read_text(encoding="utf-8")).get("L2_05_row13_start")
            def locOnly(doc):
                return [(b.get("blockNo"), json.dumps(b.get("locator"), sort_keys=True))
                        for b in (doc.get("locators") or [])]
            end13["compareWithStart"] = {
                "pdfLocatorsSame": locOnly(start["pdf"]) == locOnly(end13["pdf"]),
                "excelLocatorsSame": locOnly(start["excel"]) == locOnly(end13["excel"]),
                "pdfVersionsSame": start["pdf"]["versions"] == end13["pdf"]["versions"],
                "excelVersionsSame": start["excel"]["versions"] == end13["excel"]["versions"],
                "dwdBomBaseDigestSame": (
                    start["canvasNodeDwdBom"]["baseDigest"]
                    == end13["canvasNodeDwdBom"]["baseDigest"]),
                "startCanvasListTotal": start.get("canvasListTotal"),
                "endCanvasListTotal": end13["canvasList"]["total"],
                "ordinaryDoc288StartDenied": start["ordinaryDoc288"]["status"],
            }
        # 无重复关系 & 行键核对汇总
        end13["relations"] = {
            "count": out["post"]["relations"],
            "triples": out["post"]["relTriples"],
            "duplicateTriples": out["post"]["dupRelTriples"],
        }
        end13["draft9bState"] = _sqlJson(
            "select coalesce(json_agg(json_build_object('draftKey',draft_key,'status',status,"
            "'releaseId',release_id)),'[]'::json) from knowledge_draft_change "
            "where draft_key='q4d05-tpl-9-b';"
        )
        out["L2_05_row13_end"] = end13
        E.writeEvidence("l2_05_restore_and_recheck.json", out)
        print(json.dumps({
            "row14": {
                "rollbackOldRefused": r14["rollbackOldRefused"],
                "rollback": r14["rollback"]["status"],
                "restored": r14.get("restoredRelease"),
                "activeAfterRollback": r14.get("activeAfterRollback"),
                "replay1": r14.get("replay1"),
                "replay2": r14.get("replay2"),
                "projectionsRestored": r14.get("projectionsRestored"),
                "versionKeys": r14.get("versionKeys"),
            },
            "row13end": {
                "pdf": {k: end13["pdf"][k] for k in ("detailStatus", "versionsStatus", "blocksStatus", "run", "locators")},
                "excel": {k: end13["excel"][k] for k in ("detailStatus", "versionsStatus", "blocksStatus", "run", "locators")},
                "compareWithStart": end13.get("compareWithStart"),
                "canvasNodeDwdBom": end13["canvasNodeDwdBom"],
                "canvasList": end13["canvasList"],
                "relations": end13["relations"],
            },
            "snap": {"pre": out["pre"], "post": out["post"]},
        }, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
