"""A04.04 带哈希的批准题快照（``approved-manifest.json`` 的内容）。

**当前业务批准数为 0 ⇒ 快照是空集**（如实登记，不代签）。

## 哈希口径

| 字段 | 覆盖范围 | 含义 |
|---|---|---|
| ``approvedSetSha256`` | 已批准题逐题内容哈希排序后汇总 | **空集 = ``sha256(空串)``**（有确定值，不写 0） |
| ``manifestSha256`` | 除 ``generatedAt`` 与自身外的全部字段 | **同内容可复现**；真值变更 ⇒ 哈希变 ⇒ 必须出新版本 |
| ``sourceFiles[*].sha256`` | 三个题库夹具文件 | 指纹核对（前序交接用前 16 位对齐） |

## 「已批准但仍带缺件」

业务勾「通过」≠ 该题没有未决口径。快照在 ``approvedCases[].gapCodes`` 与
``gapSummary.approvedWithOpenGaps`` 里**点名**这类题 ⇒ 下游（A05）不得只看
``approvedCaseIds`` 就当正式集。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from scripts.eval.fusion.approval import evaluateCaseGaps, isBusinessApproved
from scripts.eval.fusion.association import aggregateText

__all__ = [
    "approvedCaseIds",
    "approvedSetSha256",
    "canonicalJson",
    "fileSha256",
    "buildApprovedManifest",
]


def canonicalJson(payload: Any) -> str:
    """规范化 JSON（键排序、无多余空白）—— 哈希用的唯一序列化口径。"""
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def fileSha256(path: str) -> str:
    """文件 SHA-256（十六进制全量）。"""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def approvedCaseIds(cases: list[dict[str, Any]]) -> list[str]:
    """已批准题号（排序）；空集即「当前无业务批准」。"""
    return sorted(
        str(case.get("case_id"))
        for case in cases
        if isinstance(case, dict) and isBusinessApproved(case)
    )


def approvedSetSha256(cases: list[dict[str, Any]]) -> str:
    """已批准题集合的 SHA-256（逐题内容哈希排序后汇总）。"""
    lines: list[str] = []
    for case in cases:
        if not isinstance(case, dict) or not isBusinessApproved(case):
            continue
        caseHash = hashlib.sha256(canonicalJson(case).encode("utf-8")).hexdigest()
        lines.append(f"{case.get('case_id')}:{caseHash}")
    return hashlib.sha256("\n".join(sorted(lines)).encode("utf-8")).hexdigest()


def _approvedCaseEntry(case: dict[str, Any]) -> dict[str, Any]:
    """快照里的一条批准题（含逐题内容哈希与缺件码）。"""
    gapCodes = sorted({gap.gapCode for gap in evaluateCaseGaps(case)})
    return {
        "case_id": case.get("case_id"),
        "domain": case.get("domain"),
        "expected_decision": case.get("expected_decision"),
        "expected_aggregate": aggregateText(case.get("expected_rows") or []),
        "evidence_refs": case.get("evidence_refs") or [],
        "review_status": case.get("review_status"),
        "reviewer_ref": case.get("reviewer_ref"),
        "gapCodes": gapCodes,
        "sha256": hashlib.sha256(canonicalJson(case).encode("utf-8")).hexdigest(),
    }


def buildApprovedManifest(
    cases: list[dict[str, Any]],
    *,
    roster: list[dict[str, Any]] | None = None,
    sourceFiles: dict[str, Any] | None = None,
    generatedAt: str = "",
) -> dict[str, Any]:
    """带哈希的批准题快照。"""
    approved = approvedCaseIds(cases)
    approvedCases = [
        case for case in cases if isinstance(case, dict) and isBusinessApproved(case)
    ]
    entries = [_approvedCaseEntry(case) for case in approvedCases]
    withOpenGaps = sorted(entry["case_id"] for entry in entries if entry["gapCodes"])
    manifest: dict[str, Any] = {
        "contract": "fusion-case-v1",
        "kind": "approved-case-manifest",
        "generatedAt": generatedAt,
        "generator": "backend/scripts/eval/p1_09_review.py manifest",
        "dataVersion": {
            "approvedVersions": sorted(
                {f"{case.get('as_of')}|{case.get('snapshot')}" for case in approvedCases}
            ),
            "allCandidateVersions": sorted(
                {
                    f"{case.get('as_of')}|{case.get('snapshot')}"
                    for case in cases
                    if isinstance(case, dict)
                }
            ),
            "note": "as_of + snapshot 决定期望值成立时点；真值变更必须出新版本。",
        },
        "approvedCount": len(approved),
        "approvedCaseIds": approved,
        "approvedCases": entries,
        "approvedReadyCaseIds": sorted(
            entry["case_id"] for entry in entries if not entry["gapCodes"]
        ),
        "approvedSetSha256": approvedSetSha256(cases),
        "sourceFiles": dict(sourceFiles or {}),
        "candidatesPending": sum(
            1
            for entry in (roster or [])
            if isinstance(entry, dict) and str(entry.get("case_id") or "").startswith("CAND-")
        ),
        "note": (
            "仅登记**已有业务签核**的题目；candidate 一律不计批准。"
            "approvedCount=0 时本快照为空集（空集哈希 = sha256(空串)）。"
        ),
        "manifestSha256Note": (
            "哈希覆盖除 generatedAt 外的全部字段 ⇒ 同内容可复现；真值变更 ⇒ 哈希变 ⇒ 必须出新版本。"
        ),
    }
    manifest["gapSummary"] = {
        "approvedWithOpenGaps": withOpenGaps,
        "note": "已批准但仍带缺件（未决口径 / 锚点不可核等）的题号；下游不得只看 approvedCaseIds。",
    }
    manifest["manifestSha256"] = hashlib.sha256(
        canonicalJson(
            {
                key: value
                for key, value in manifest.items()
                if key not in ("generatedAt", "manifestSha256")
            }
        ).encode("utf-8")
    ).hexdigest()
    return manifest
