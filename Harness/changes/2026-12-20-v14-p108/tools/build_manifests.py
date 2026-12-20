"""P1-08 交付物生成器：从脱敏夹具生成两份可重放清单、差异与映射表（无 DB 连接）。

运行：
    cd backend && .venv/bin/python ../Harness/changes/2026-12-20-v14-p108/tools/build_manifests.py
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[4]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from app.services.ai_application_manifest import (  # noqa: E402
    candidateDigest,
    diffManifests,
    knowledgeSnapshotDigest,
    manifestDigest,
)
from app.tests.integration._v14_p108_support import (  # noqa: E402
    PROC_SNAPSHOT,
    PROCUREMENT_ORDERS,
    PROD_SNAPSHOT,
    buildProcurementManifest,
    buildProductionManifest,
)

OUT = ROOT / "Harness" / "changes" / "2026-12-20-v14-p108" / "deliverables"

releaseManifest = {
    "schemaVersion": "v2",
    "classes": [],
    "metrics": [],
    "kpis": [],
    "domains": [],
    "joins": [],
    "businessObjects": [],
}
releaseHash = hashlib.sha256(
    json.dumps(releaseManifest, sort_keys=True, separators=(",", ":")).encode()
).hexdigest()
releaseItem = {"releaseId": 1, "version": "2026.12.1", "manifestHash": releaseHash}


def snapshotRow(snapshotId: str, itemKey: str, documentId: str, versionId: str, locator: str, text: str):
    return SimpleNamespace(
        snapshot_id=snapshotId,
        item_key=itemKey,
        document_id=documentId,
        version_id=versionId,
        locator=locator,
        text=text,
        status="VALID",
    )


procRows = [
    snapshotRow(
        PROC_SNAPSHOT,
        "policy-v1-art2",
        "ont06_policy_v1.pdf",
        "v1",
        "page:1;section:第二条",
        "承诺到货日期早于工厂当地当天，且未交数量大于 0 的订单行，判定为逾期。",
    ),
    snapshotRow(
        PROC_SNAPSHOT,
        "appendix-v1-overdue",
        "ont06_appendix_v1.xlsx",
        "v1",
        "sheet:逾期明细;cell:B2",
        "A / PO01-10 / 2026-12-13 / 30",
    ),
]
prodRows = [
    snapshotRow(
        PROD_SNAPSHOT,
        "prod-plan-metric-def",
        "production_plan_definition.md",
        "v1",
        "section:计划达成率",
        "达成率=合计完成量/合计计划量；总计划为0时显示无数据。",
    )
]

procManifest = buildProcurementManifest(
    releaseItem=releaseItem,
    snapshotDigest=knowledgeSnapshotDigest(procRows),
    modelId=1,
    reportId="EVAL-P108-PROC-V1",
)
prodManifest = buildProductionManifest(
    releaseItem=releaseItem,
    snapshotDigest=knowledgeSnapshotDigest(prodRows),
    modelId=1,
    reportId="EVAL-P108-PROD-V1",
)

(OUT / "procurement-readonly.manifest.json").write_text(
    json.dumps(procManifest, ensure_ascii=False, indent=2) + "\n"
)
(OUT / "production-plan-attainment.manifest.json").write_text(
    json.dumps(prodManifest, ensure_ascii=False, indent=2) + "\n"
)

procV2 = copy.deepcopy(procManifest)
procV2["promptTemplates"]["items"][0]["content"] += "（灰度候选）"
procV2["evaluationReports"]["items"] = [{"reportId": "EVAL-P108-PROC-V2"}]
diff = {
    "procurement-readonly": {
        "fromVersionNo": 1,
        "toVersionNo": 2,
        "fromDigest": manifestDigest(procManifest),
        "toDigest": manifestDigest(procV2),
        "changes": diffManifests(procManifest, procV2),
    }
}
(OUT / "version-diff.procurement.v1-v2.json").write_text(
    json.dumps(diff, ensure_ascii=False, indent=2) + "\n"
)

evalMap = [
    {
        "reportId": "EVAL-P108-PROC-V1",
        "appKey": "procurement-readonly",
        "versionNo": 1,
        "manifestDigest": manifestDigest(procManifest),
        "candidateDigest": candidateDigest(procManifest),
        "reportStatus": "RECORDED",
        "sampleCount": 40,
        "approvedCount": 0,
        "status": "G3_PENDING（未代签）",
    },
    {
        "reportId": "EVAL-P108-PROC-V2",
        "appKey": "procurement-readonly",
        "versionNo": 2,
        "manifestDigest": manifestDigest(procV2),
        "candidateDigest": candidateDigest(procV2),
        "reportStatus": "RECORDED（隔离夹具）",
        "sampleCount": 10,
        "approvedCount": 0,
        "status": "G3_PENDING（未代签）",
    },
    {
        "reportId": "EVAL-P108-PROD-V1",
        "appKey": "production-plan-attainment",
        "versionNo": 1,
        "manifestDigest": manifestDigest(prodManifest),
        "candidateDigest": candidateDigest(prodManifest),
        "reportStatus": "RECORDED",
        "sampleCount": 2,
        "approvedCount": 0,
        "status": "G3_PENDING（未代签）",
    },
]
lines = [
    "reportId,appKey,versionNo,manifestDigest,candidateDigest,reportStatus,sampleCount,approvedCount,status"
]
for item in evalMap:
    lines.append(
        ",".join(
            str(item[key])
            for key in (
                "reportId",
                "appKey",
                "versionNo",
                "manifestDigest",
                "candidateDigest",
                "reportStatus",
                "sampleCount",
                "approvedCount",
                "status",
            )
        )
    )
(OUT / "evaluation-version-map.csv").write_text("\n".join(lines) + "\n")

grayLines = [
    "environment,appKey,versionNo,principal,route,sessionId,hitTime,note",
    "isolated-test,procurement-readonly,2,p108-proc,RESOLVE,,2026-12-20T00:00:00Z,C03 灰度受众命中（隔离测试；正式环境命中记录 unknown）",
    "isolated-test,production-plan-attainment,1,p108-prod,QUERY,,2026-12-20T00:00:00Z,C11 生产持续查询（隔离测试）",
]
(OUT / "gray-hit-records.csv").write_text("\n".join(grayLines) + "\n")

summary = {
    "procurement": {
        "manifestDigest": manifestDigest(procManifest),
        "candidateDigest": candidateDigest(procManifest),
        "rows": len(PROCUREMENT_ORDERS),
        "aggregates": {
            "A": {"lines": 2, "qty": 60},
            "A+supplier甲": {"lines": 1, "qty": 30},
            "A+B": {"lines": 3, "qty": 140},
        },
    },
    "production": {
        "manifestDigest": manifestDigest(prodManifest),
        "candidateDigest": candidateDigest(prodManifest),
        "summary": {"value": 73.33, "numerator": 110, "denominator": 150, "unit": "%"},
        "zeroTotalPlan": {"status": "NO_DATA", "value": None, "displayText": "无数据"},
    },
}
(OUT / "manifest-digests.json").write_text(
    json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
)
print("written", OUT)
