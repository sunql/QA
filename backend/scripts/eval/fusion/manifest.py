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
from typing import Any

from scripts.eval.fusion.approval import evaluateCaseGaps, isBusinessApproved
from scripts.eval.fusion.association import aggregateText
from scripts.eval.fusion.hashing import canonicalJson, fileSha256
from scripts.eval.fusion.scoring import SCORER_VERSION

__all__ = [
    "approvedCaseIds",
    "approvedSetSha256",
    "canonicalJson",
    "fileSha256",
    "buildApprovedManifest",
    "buildBatchIdentity",
    "approvalApplicability",
]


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


def _approvedCaseEntry(
    case: dict[str, Any], *, today: str = "", sampleFingerprint: str | None = None
) -> dict[str, Any]:
    """快照里的一条批准题（含逐题内容哈希与缺件码）。

    ``today`` / ``sampleFingerprint`` 与 :func:`approval.evaluateCaseGaps` 同口径：
    已签核题的凭据有效期 / 样本指纹要**传入**才判定（缺省 = 不适用）。
    """
    gapCodes = sorted(
        {
            gap.gapCode
            for gap in evaluateCaseGaps(
                case, today=today, sampleFingerprint=sampleFingerprint
            )
        }
    )
    return {
        "case_id": case.get("case_id"),
        "domain": case.get("domain"),
        "expected_decision": case.get("expected_decision"),
        "expected_aggregate": aggregateText(case.get("expected_rows") or []),
        "evidence_refs": case.get("evidence_refs") or [],
        "review_status": case.get("review_status"),
        "reviewer_ref": case.get("reviewer_ref"),
        "model_ref": case.get("model_ref") or "",
        "gapCodes": gapCodes,
        "sha256": hashlib.sha256(canonicalJson(case).encode("utf-8")).hexdigest(),
    }


def buildBatchIdentity(
    *,
    batchId: str,
    cases: list[dict[str, Any]],
    modelRefs: tuple[str, ...] = (),
    modelVersions: tuple[str, ...] = (),
    scorerVersion: str = SCORER_VERSION,
    sampleFingerprint: str = "",
    caseFileSha256: str = "",
) -> dict[str, Any]:
    """批次身份（A04.04 交 A05 的「批次号 + 校验和 + 评分器版本」）。

    批次身份 = **模型版本** + **数据版本** + **样本指纹** + **题库文件指纹** +
    **评分器版本**。任一变化 ⇒ 换批次号 ⇒ 旧的批准结论**不自动适用**
    （见 :func:`approvalApplicability`，对应验收矩阵 A04-C04）。
    """
    return {
        "batch_id": batchId,
        "scorer_version": scorerVersion,
        "data_versions": sorted(
            {
                f"{case.get('as_of')}|{case.get('snapshot')}"
                for case in cases
                if isinstance(case, dict)
            }
        ),
        "model_refs": sorted({ref for ref in modelRefs if ref}),
        "model_versions": sorted({version for version in modelVersions if version}),
        "sample_fingerprint": sampleFingerprint,
        "case_file_sha256": caseFileSha256,
        "note": (
            "模型版本 / 数据版本 / 样本指纹 / 评分器版本 任一变化 ⇒ 必须换批次号；"
            "换批次后旧批次的批准结论**不自动适用**，须重新核验批准适用性。"
        ),
    }


def approvalApplicability(
    cases: list[dict[str, Any]], batch: dict[str, Any]
) -> dict[str, Any]:
    """核验每道**已签核**题在本批次的适用性（A04-C04）。

    不适用 ⇒ 列入 ``notApplicable`` 并给原因码（**不代签、不改批准状态**）。
    """
    dataVersions = set(batch.get("data_versions") or [])
    modelRefs = set(batch.get("model_refs") or [])
    fingerprint = str(batch.get("sample_fingerprint") or "")
    applicable: list[str] = []
    notApplicable: list[dict[str, Any]] = []
    reasonCounts: dict[str, int] = {}
    for case in cases:
        if not isinstance(case, dict) or not isBusinessApproved(case):
            continue
        caseId = str(case.get("case_id") or "")
        reason = ""
        version = f"{case.get('as_of')}|{case.get('snapshot')}"
        if dataVersions and version not in dataVersions:
            reason = "data_version_not_in_batch"
        elif modelRefs and str(case.get("model_ref") or "") not in modelRefs:
            reason = "model_not_in_batch"
        else:
            signed = str(case.get("signed_fixture_sha256") or "")
            if not signed:
                reason = "sample_fingerprint_missing"
            elif fingerprint and signed != fingerprint:
                reason = "sample_changed"
        if reason:
            notApplicable.append({"case_id": caseId, "reason": reason})
            reasonCounts[reason] = reasonCounts.get(reason, 0) + 1
        else:
            applicable.append(caseId)
    return {
        "applicableCaseIds": sorted(applicable),
        "notApplicable": notApplicable,
        "reasonCounts": reasonCounts,
        "note": (
            "只核验**已签核**题；本批次不适用 ⇒ 不得复用旧批次结论（A04-C04）。"
        ),
    }


def buildApprovedManifest(
    cases: list[dict[str, Any]],
    *,
    roster: list[dict[str, Any]] | None = None,
    sourceFiles: dict[str, Any] | None = None,
    generatedAt: str = "",
    batch: dict[str, Any] | None = None,
    prerunSet: dict[str, Any] | None = None,
    officialSet: dict[str, Any] | None = None,
    today: str = "",
    sampleFingerprint: str | None = None,
) -> dict[str, Any]:
    """带哈希的批准题快照。"""
    approved = approvedCaseIds(cases)
    approvedCases = [
        case for case in cases if isinstance(case, dict) and isBusinessApproved(case)
    ]
    entries = [
        _approvedCaseEntry(case, today=today, sampleFingerprint=sampleFingerprint)
        for case in approvedCases
    ]
    withOpenGaps = sorted(entry["case_id"] for entry in entries if entry["gapCodes"])
    manifest: dict[str, Any] = {
        "contract": "fusion-case-v1",
        "kind": "approved-case-manifest",
        "generatedAt": generatedAt,
        "generator": "backend/scripts/eval/p1_09_review.py manifest",
        "scorerVersion": SCORER_VERSION,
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
    if batch:
        manifest["batch"] = batch
        manifest["approvalApplicability"] = approvalApplicability(cases, batch)
    if prerunSet:
        manifest["prerunSet"] = {
            "count": prerunSet.get("count"),
            "setSha256": prerunSet.get("setSha256"),
            "official": False,
        }
    if officialSet:
        manifest["officialSet"] = {
            "count": officialSet.get("count"),
            "setSha256": officialSet.get("setSha256"),
            "caseIds": officialSet.get("caseIds") or [],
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
