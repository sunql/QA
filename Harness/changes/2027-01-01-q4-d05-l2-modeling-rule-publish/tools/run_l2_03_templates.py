"""D05 · L2.03 第9行：合法模板导入往返（同批两类一边）、幂等、缺行不删、发布只改快照、来源反查。"""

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

IMPORT = "/api/v1/ontology/import"
DRAFTS = "/api/v1/knowledge-drafts"
SEMREL = "/api/v1/semantic/releases"
VERSION = "v2027-d05-9"
KEY_A = "q4d05-tpl-9-a"
KEY_B = "q4d05-tpl-9-b"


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
        "'draftRows', (select count(*) from knowledge_draft_change),"
        "'auditImportRows', (select count(*) from audit_log where entity_type='ONTOLOGY_IMPORT' and action='CREATE')"
        ");"
    )


def _template(templateCode: str, classA: str, classB: str) -> dict:
    return {
        "schemaVersion": "ont-template/v1",
        "templateCode": templateCode,
        "templateName": "Q4-D05 模板往返样本（同批两类一边）",
        "templateVersion": "1.0.0",
        "classes": [
            {"code": classA, "alias": "模板导入类A", "description": "Q4-D05 模板样本类 A",
             "sourceTable": classA, "objectType": "Master"},
            {"code": classB, "alias": "模板导入类B", "description": "Q4-D05 模板样本类 B",
             "sourceTable": classB, "objectType": "Master"},
        ],
        "properties": [],
        "joins": [],
        "relations": [
            {"sourceClassCode": "DIM_FACILITY", "targetClassCode": "DIM_SUPPLIER",
             "relationType": "SUPPLIES", "description": "模板样本：工厂供应供应商（D05 样本）"}
        ],
    }


async def main() -> int:
    out: dict = {"pre": snap()}
    tpl = _template("q4d05-template-9", "Q4D05_TPL_CLASS_A", "Q4D05_TPL_CLASS_B")
    async with E.apiClient() as ac:
        r: dict = {}
        # 内置合法模板回读（目录 + 一份 JSON）
        cats = await E.req(ac, "GET", "/api/v1/ontology/templates", identity="admin",
                           label="L2.03-9.builtin-templates-list")
        r["builtinTemplates"] = {"status": cats.status_code,
                                 "codes": [t.get("templateCode") or t.get("template_code")
                                           for t in (cats.json() or [])]}
        builtin = await E.req(ac, "GET", "/api/v1/ontology/templates/procurement", identity="admin",
                              label="L2.03-9.builtin-template-procurement")
        r["builtinProcurementReadback"] = {
            "status": builtin.status_code,
            "templateCode": builtin.json().get("templateCode") if builtin.status_code == 200 else None,
            "classes": len(builtin.json().get("classes") or []) if builtin.status_code == 200 else None,
        }
        # 预检（合法模板，同批两类一边）
        prev = await E.req(ac, "POST", f"{IMPORT}/preview", identity="admin",
                           label="L2.03-9.preview-template", json=tpl)
        pv = prev.json()
        r["preview"] = {
            "status": prev.status_code, "hasErrors": pv.get("hasErrors"),
            "errorCount": pv.get("errorCount"), "issues": pv.get("issues"),
            "summary": pv.get("summary"), "baseReleaseId": pv.get("baseReleaseId"),
            "inputDigest": pv.get("inputDigest"), "previewDigest": pv.get("previewDigest"),
            "deletion": pv.get("deletion"),
        }
        body = {
            "template": tpl,
            "inputDigest": pv.get("inputDigest"),
            "previewDigest": pv.get("previewDigest"),
            "baseReleaseId": pv.get("baseReleaseId"),
            "draftKey": KEY_A,
        }
        # 首次确认 → 201 建草稿
        first = await E.req(ac, "POST", f"{IMPORT}/apply", identity="admin",
                            label="L2.03-9.apply-first", json=body)
        fb = first.json()
        r["applyFirst"] = {"status": first.status_code, "body": fb}
        key = fb.get("draftKey")
        # 草稿读回 + 来源反查
        dk = await E.req(ac, "GET", f"{DRAFTS}/{key}", identity="admin",
                         label="L2.03-9.draft-readback")
        dkb = dk.json()
        r["draftReadback"] = {
            "status": dk.status_code, "draftKey": dkb.get("draftKey"),
            "statusField": dkb.get("status"), "baseReleaseId": dkb.get("baseReleaseId"),
            "sourceType": dkb.get("sourceType"), "sourceRef": dkb.get("sourceRef"),
            "previewDigestMatches": dkb.get("sourceRef") == pv.get("previewDigest"),
            "items": [{"kind": i.get("kind"), "operation": i.get("operation"),
                       "status": i.get("status"), "payload": i.get("payload")}
                      for i in (dkb.get("items") or [])],
        }
        r["auditImport"] = _sqlJson(
            "select coalesce(json_agg(json_build_object('id',id,'action',action,"
            "'draftKey',after_json->>'draftKey','previewDigest',after_json->>'previewDigest')),'[]'::json) "
            "from audit_log where entity_type='ONTOLOGY_IMPORT' and action='CREATE' "
            f"and after_json->>'draftKey' = '{key}';"
        )
        rowsAfterFirst = snap()["draftRows"]
        # 重复提交 → 200 created=false 幂等，同一 key，无重复行
        second = await E.req(ac, "POST", f"{IMPORT}/apply", identity="admin",
                             label="L2.03-9.apply-repeat", json=body)
        sb = second.json()
        r["applyRepeat"] = {
            "status": second.status_code, "created": sb.get("created"),
            "idempotent": sb.get("idempotent"), "draftKey": sb.get("draftKey"),
            "statusField": sb.get("status"),
            "draftRowsBefore": rowsAfterFirst, "draftRowsAfter": snap()["draftRows"],
        }
        # 同内容不同 draftKey → 仍幂等回既有批次（不重复写同一键）
        bodyB = {**body, "draftKey": KEY_B}
        sameB = await E.req(ac, "POST", f"{IMPORT}/apply", identity="admin",
                            label="L2.03-9.apply-other-key-same-content", json=bodyB)
        r["applySameContentOtherKey"] = {
            "status": sameB.status_code, "created": sameB.json().get("created"),
            "idempotent": sameB.json().get("idempotent"),
            "draftKey": sameB.json().get("draftKey"),
        }
        # 不同入口独立样本（不同模板/类名）→ 独立草稿键，不覆盖已有批次
        tpl2 = _template("q4d05-template-9b", "Q4D05_TPL2_CLASS_A", "Q4D05_TPL2_CLASS_B")
        prev2 = await E.req(ac, "POST", f"{IMPORT}/preview", identity="admin",
                            label="L2.03-9.preview-template2", json=tpl2)
        pv2 = prev2.json()
        body2 = {
            "template": tpl2, "inputDigest": pv2.get("inputDigest"),
            "previewDigest": pv2.get("previewDigest"),
            "baseReleaseId": pv2.get("baseReleaseId"), "draftKey": KEY_B,
        }
        secondSample = await E.req(ac, "POST", f"{IMPORT}/apply", identity="admin",
                                   label="L2.03-9.apply-independent-sample", json=body2)
        r["applyIndependentSample"] = {
            "status": secondSample.status_code, "body": secondSample.json(),
            "firstDraftStillDraft": (await E.req(
                ac, "GET", f"{DRAFTS}/{key}", identity="admin",
                label="L2.03-9.first-draft-still-ok")).json().get("status"),
        }
        # 缺行不删（部分模板：无 classes / relations）
        partial = copy.deepcopy(tpl)
        partial["classes"] = []
        partial["relations"] = []
        pprev = await E.req(ac, "POST", f"{IMPORT}/preview", identity="admin",
                            label="L2.03-9.preview-partial", json=partial)
        pp = pprev.json()
        r["partialPreview"] = {
            "status": pprev.status_code, "hasErrors": pp.get("hasErrors"),
            "deletion": pp.get("deletion"),
            "summary": pp.get("summary"),
            "deletedChanges": [c for c in (pp.get("changes") or [])
                               if (c.get("status") or "") == "deleted"],
        }
        # 发布模板草稿（批准 → 发布）
        appr = await E.req(ac, "POST", f"{DRAFTS}/{key}/approve", identity="admin",
                           label="L2.03-9.approve-template-draft")
        r["approve"] = {"status": appr.status_code, "groupStatus": appr.json().get("status")}
        activeBeforePub = (await E.req(ac, "GET", f"{SEMREL}/active", identity="admin",
                                       label="L2.03-9.active-before-publish")).json()
        pub = await E.req(ac, "POST", f"{DRAFTS}/{key}/publish", identity="admin",
                          label="L2.03-9.publish-template-draft", json={"version": VERSION})
        pb = pub.json()
        r["publish"] = {"status": pub.status_code, "body": pb,
                        "activeBeforeId": (activeBeforePub or {}).get("id")}
        releaseId = pb.get("releaseId")
        if releaseId:
            rel = await E.req(ac, "GET", f"{SEMREL}/{releaseId}", identity="admin",
                              label="L2.03-9.get-release")
            rjb = rel.json()
            r["release"] = {
                "status": rel.status_code, "id": rjb.get("id"), "version": rjb.get("version"),
                "statusField": rjb.get("status"),
                "manifestHash": rjb.get("manifestHash") or rjb.get("manifest_hash"),
                "hasTplClasses": sorted(
                    c.get("className") for c in
                    ((rjb.get("manifest") or {}).get("classes") or [])
                    if (c.get("className") or "").startswith("Q4D05_TPL")
                ),
            }
            proj = await E.req(ac, "GET", f"{DRAFTS}/releases/{releaseId}/projections",
                               identity="admin", label="L2.03-9.projections")
            r["projections"] = proj.json()
            rev = await E.req(ac, "GET", DRAFTS, identity="admin",
                              label="L2.03-9.drafts-by-release",
                              params={"releaseId": releaseId})
            r["draftsByRelease"] = [
                (g.get("draftKey"), g.get("status"), g.get("releaseId"),
                 g.get("sourceType"), g.get("sourceRef"))
                for g in (rev.json() or [])
            ]
            dk2 = await E.req(ac, "GET", f"{DRAFTS}/{key}", identity="admin",
                              label="L2.03-9.draft-after-publish")
            r["draftAfterPublish"] = {
                "status": dk2.json().get("status"), "releaseId": dk2.json().get("releaseId"),
                "sourceType": dk2.json().get("sourceType"),
                "sourceRef": dk2.json().get("sourceRef"),
            }
            # 导出往返：导出 → 再预览应 unchanged
            exp = await E.req(ac, "GET", "/api/v1/ontology/export", identity="admin",
                              label="L2.03-9.export-json", params={"format": "json"})
            ej = exp.json()
            rels = [r0 for r0 in (ej.get("relations") or [])
                    if r0.get("sourceClassCode") == "DIM_FACILITY"
                    and r0.get("targetClassCode") == "DIM_SUPPLIER"
                    and r0.get("relationType") == "SUPPLIES"]
            r["export"] = {
                "status": exp.status_code,
                "hasTplClasses": sorted(
                    c.get("code") for c in (ej.get("classes") or [])
                    if (c.get("code") or "").startswith("Q4D05_TPL")
                ),
                "relationCount": len(rels),
            }
            rePrev = await E.req(ac, "POST", f"{IMPORT}/preview", identity="admin",
                                 label="L2.03-9.preview-exported", json=ej)
            rp = rePrev.json()
            r["exportPreview"] = {
                "status": rePrev.status_code, "hasErrors": rp.get("hasErrors"),
                "summary": rp.get("summary"),
            }
            noChange = await E.req(ac, "POST", f"{IMPORT}/apply", identity="admin",
                                   label="L2.03-9.apply-no-change",
                                   json={"template": ej, "inputDigest": rp.get("inputDigest"),
                                         "previewDigest": rp.get("previewDigest"),
                                         "baseReleaseId": rp.get("baseReleaseId")})
            r["applyNoChange"] = {
                "status": noChange.status_code,
                "statusField": noChange.json().get("status"),
                "created": noChange.json().get("created"),
            }
        out["L2_03_row9"] = r
        out["post"] = snap()
        E.writeEvidence("l2_03_templates.json", out)
        print(json.dumps({
            "builtin": r["builtinTemplates"],
            "preview": r["preview"],
            "applyFirst": r["applyFirst"],
            "draftReadback": r["draftReadback"],
            "auditImport": r["auditImport"],
            "applyRepeat": r["applyRepeat"],
            "applySameContentOtherKey": r["applySameContentOtherKey"],
            "applyIndependentSample": r["applyIndependentSample"],
            "partialPreview": r["partialPreview"],
            "approve": r["approve"],
            "publish": r["publish"],
            "release": r.get("release"),
            "projections": [(p.get("target"), p.get("status"), p.get("attempts")) for p in (r.get("projections") or [])],
            "draftsByRelease": r.get("draftsByRelease"),
            "draftAfterPublish": r.get("draftAfterPublish"),
            "export": r.get("export"),
            "exportPreview": r.get("exportPreview"),
            "applyNoChange": r.get("applyNoChange"),
            "snap": {"pre": out["pre"], "post": out["post"]},
        }, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
