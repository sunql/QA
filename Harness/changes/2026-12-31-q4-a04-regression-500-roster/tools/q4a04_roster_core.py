"""Q4-A04 · 500 题名册准备核心：常量 / 映射 / 行构造 / 去重（只读）。"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

PACKAGE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = PACKAGE_DIR.parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from scripts.eval.fusion.approval import (  # noqa: E402
    CANDIDATE_GAP_CODES,
    evaluateCaseGaps,
)
from scripts.eval.fusion.disputes import disputesForCase  # noqa: E402
from scripts.eval.fusion.schema import loadCasesFile, normalizeQuestion  # noqa: E402
from scripts.eval.fusion.signing import sampleFingerprint  # noqa: E402
from scripts.eval.fusion.sources import sourceForRef  # noqa: E402
from scripts.eval.fusion.truth_status import truthStatusOf  # noqa: E402

CASES_PATH = BACKEND_DIR / "scripts/eval/fixtures/fusion/cases.jsonl"
ROSTER_PATH = BACKEND_DIR / "scripts/eval/fixtures/fusion/roster.jsonl"
PLANS_PATH = BACKEND_DIR / "scripts/eval/fixtures/fusion/plans.jsonl"
A02_ROSTER_MATRIX = (
    REPO_ROOT
    / "Harness/changes/2026-12-31-q4-a02-semantic-rule-doc-check/artifacts/roster-matrix.csv"
)
PENDING_SIGNATURES = (
    REPO_ROOT / "Harness/changes/2026-12-27-v152-r17/pending-signatures.csv"
)

TODAY = "2026-12-31"
FIVE_HUNDRED_TARGET = 500
FUSION_TARGET = 100

#: 六个题库 domain → 任务书五分层（数据异常归入「规则冲突」，属 A04 建议映射，待业务确认）。
STRATUM_BY_DOMAIN: dict[str, str] = {
    "采购数据": "采购",
    "采购条款": "采购",
    "数据冲突": "规则冲突",
    "数据异常": "规则冲突",
    "权限撤权": "越权拒答",
    "追问继承": "历史引用",
}
STRATA: tuple[str, ...] = ("采购", "生产", "规则冲突", "历史引用", "越权拒答")

#: 建议目标（**待业务确认**，不是已批准口径）；合计 500。
PROPOSED_STRATUM_TARGET: dict[str, int] = {
    "采购": 180,
    "生产": 100,
    "规则冲突": 90,
    "历史引用": 65,
    "越权拒答": 65,
}
#: 融合题建议目标（**待业务确认**）；合计 100，其中现有结构化 40。
PROPOSED_FUSION_TARGET: dict[str, int] = {
    "采购": 40,
    "生产": 20,
    "规则冲突": 20,
    "历史引用": 10,
    "越权拒答": 10,
}

#: 260 候选题的域 → 五类业务签核角色（单一主责，QA 落账另计）。
SIGNER_BY_DOMAIN: dict[str, str] = {
    "采购数据": "采购业务负责人",
    "采购条款": "法务 / 合同负责人",
    "数据冲突": "数据 / 口径负责人",
    "数据异常": "数据 / 口径负责人",
    "权限撤权": "安全 / 权限负责人",
    "追问继承": "会话 / 追问产品负责人",
}
SIGNER_ROLES: tuple[str, ...] = (
    "采购业务负责人",
    "法务 / 合同负责人",
    "安全 / 权限负责人",
    "数据 / 口径负责人",
    "会话 / 追问产品负责人",
)

ROSTER_COLUMNS: tuple[str, ...] = (
    "roster_id",
    "case_id",
    "source",
    "domain",
    "stratum",
    "question",
    "semantic_key",
    "metric_key",
    "role",
    "org",
    "as_of",
    "caliber_version",
    "snapshot",
    "expected_decision",
    "expected_value",
    "evidence_refs",
    "evidence_prefixes",
    "criteria",
    "three_layer_readiness",
    "approval_category",
    "approval_flags",
    "executability_primary",
    "prerun_executable",
    "formal_executable",
    "gap_codes",
    "gap_detail",
    "resolver",
    "owner",
    "dedupe_key",
    "dedupe_key_complete",
    "duplicate_of",
    "approved",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _readJsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for lineNo, raw in enumerate(handle, start=1):
            text = raw.strip()
            if not text:
                continue
            try:
                value = json.loads(text)
            except json.JSONDecodeError as exc:
                raise SystemExit(f"拒绝：{path} 第 {lineNo} 行非法 JSON：{exc}")
            if not isinstance(value, dict):
                raise SystemExit(f"拒绝：{path} 第 {lineNo} 行不是对象")
            rows.append(value)
    return rows


def _readCsv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _writeCsv(path: Path, rows: list[dict[str, Any]], columns: tuple[str, ...]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(columns), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in columns})


def _formatExpectedValue(case: dict[str, Any]) -> str:
    decision = str(case.get("expected_decision") or "")
    if decision == "deny":
        return "deny（拒答；无真值）"
    parts: list[str] = []
    for row in case.get("expected_rows") or []:
        if not isinstance(row, dict):
            continue
        text = f"{row.get('metric')}={row.get('value')}{row.get('unit')}@{row.get('granularity')}"
        breakdown = row.get("breakdown")
        if isinstance(breakdown, dict) and breakdown:
            text += f" breakdown={json.dumps(breakdown, ensure_ascii=False, sort_keys=True)}"
        parts.append(text)
    return "; ".join(parts) if parts else ""


def _formatCriteria(case: dict[str, Any]) -> str:
    decision = str(case.get("expected_decision") or "")
    if decision == "deny":
        return "deny；不得作答、不得回带数值/引用、正文不得泄真值"
    rows = [row for row in (case.get("expected_rows") or []) if isinstance(row, dict)]
    tolerances = sorted({row.get("tolerance", 0) for row in rows})
    toleranceText = ",".join(str(item) for item in tolerances) if tolerances else "0"
    refs = ";".join(str(ref) for ref in (case.get("evidence_refs") or []))
    return (
        f"answer；数值/单位/粒度一致；tolerance={toleranceText}；"
        f"引用须在允许锚点内（{refs or '无'}）"
    )


def _metricKey(case: dict[str, Any]) -> str:
    decision = str(case.get("expected_decision") or "")
    if decision == "deny":
        return "deny"
    metrics = sorted(
        {
            str(row.get("metric"))
            for row in (case.get("expected_rows") or [])
            if isinstance(row, dict) and row.get("metric")
        }
    )
    return ";".join(metrics)


def _identityRoleOrg(case: dict[str, Any]) -> tuple[str, str]:
    identity = str(case.get("identity_ref") or "")
    role = ""
    org = ""
    for part in identity.split(";"):
        if part.startswith("role="):
            role = part.split("=", 1)[1]
        elif part.startswith("org="):
            org = part.split("=", 1)[1]
        elif part.startswith("user="):
            role = f"{role}(user={part.split('=', 1)[1]})" if role else f"user={part.split('=', 1)[1]}"
    return role, org


def _canonicalSigner(signerRole: str) -> str:
    if signerRole.startswith("采购业务"):
        return "采购业务负责人"
    if signerRole.startswith("法务"):
        return "法务 / 合同负责人"
    if signerRole.startswith("安全"):
        return "安全 / 权限负责人"
    if signerRole.startswith("数据"):
        return "数据 / 口径负责人"
    if signerRole.startswith("会话"):
        return "会话 / 追问产品负责人"
    return signerRole.split("（", 1)[0]


def _gapResolvers(
    gapCodes: list[str],
    disputeOwners: list[str],
    *,
    caseId: str,
    signerRole: str,
    extra: list[str] | None = None,
) -> str:
    owners: list[str] = []
    if signerRole:
        owners.append(signerRole)
    for owner in disputeOwners:
        if owner and owner not in owners:
            owners.append(owner)
    if "ANCHOR_NOT_VERIFIABLE" in gapCodes:
        owners.append("C 线（原件与锚点）")
    if "MODEL_REF_UNBOUND" in gapCodes:
        owners.append("A 线 / 环境方（绑定 model_ref）")
    if caseId in {"FUSION-013", "FUSION-014"}:
        owners.append("法务 / 合同负责人 + A04（量纲裁定）")
    for item in extra or []:
        if item and item not in owners:
            owners.append(item)
    return "; ".join(dict.fromkeys(owners))


def _candidateRow(
    entry: dict[str, Any],
    *,
    index: int,
    rosterSha: str,
) -> dict[str, Any]:
    domain = str(entry.get("domain") or "")
    question = str(entry.get("question") or "")
    signer = SIGNER_BY_DOMAIN.get(domain, "业务负责人")
    gapCodes = list(CANDIDATE_GAP_CODES) + [
        "MISSING_IDENTITY_REF",
        "MISSING_SNAPSHOT",
    ]
    semanticKey = f"{domain}::{normalizeQuestion(question)}"
    return {
        "roster_id": f"R-{index:03d}",
        "case_id": str(entry.get("case_id") or ""),
        "source": str(entry.get("source") or "candidate"),
        "domain": domain,
        "stratum": STRATUM_BY_DOMAIN.get(domain, "UNMAPPED"),
        "question": question,
        "semantic_key": semanticKey,
        "metric_key": "",
        "role": "",
        "org": "",
        "as_of": "",
        "caliber_version": "",
        "snapshot": "",
        "expected_decision": "",
        "expected_value": "",
        "evidence_refs": "",
        "evidence_prefixes": "",
        "criteria": "待补：无期望值、无证据引用、无身份/快照/口径版本",
        "three_layer_readiness": "INCOMPLETE",
        "approval_category": "缺依据",
        "approval_flags": "缺依据",
        "executability_primary": "缺真实素材",
        "prerun_executable": "no",
        "formal_executable": "no",
        "gap_codes": ";".join(gapCodes),
        "gap_detail": (
            "名册候选题（CAND-*）：未分配正式 FUSION-xxx 题号、未给期望真值、"
            "未给证据引用、未给身份(role/org)、未给数据快照(snapshot)、"
            "未登记逐题口径版本、未给审核凭据、未绑定模型版本、未经业务签核；"
            f"待补字段：{entry.get('missing_input') or '业务真值与审核凭据'}"
        ),
        "resolver": (
            f"{signer}; QA 评测负责人（落账）；"
            "D 总控（汇总扩容与版本）"
        ),
        "owner": str(entry.get("owner") or ""),
        "dedupe_key": f"{entry.get('case_id')}|{semanticKey}|||",
        "dedupe_key_complete": "no",
        "duplicate_of": "",
        "approved": "no",
        "_gapCodeSet": gapCodes,
        "_disputeOwners": [],
        "_signerRole": signer,
        "_rosterSha": rosterSha,
    }


def _structuredRow(
    case: dict[str, Any],
    *,
    index: int,
    matrix: dict[str, dict[str, str]],
    pending: dict[str, dict[str, str]],
    casesSha: str,
    snapshotNow: str,
) -> dict[str, Any]:
    caseId = str(case.get("case_id") or "")
    domain = str(case.get("domain") or "")
    question = str(case.get("question") or "")
    semanticKey = f"{domain}::{normalizeQuestion(question)}"
    role, org = _identityRoleOrg(case)
    snapshot = str(case.get("snapshot") or "")
    contract = str(case.get("contract") or "")
    caliberVersion = f"{contract}@cases:{casesSha[:12]}" if contract else ""
    gaps = evaluateCaseGaps(
        case, today=TODAY, sampleFingerprint=sampleFingerprint()
    )
    gapCodes = sorted({gap.gapCode for gap in gaps})
    disputeOwners = sorted({gap.disputeOwner for gap in gaps if gap.disputeOwner})
    disputeDetails: list[str] = []
    for gap in gaps:
        if gap.gapCode.startswith("DISPUTE_") and gap.disputeOwner:
            disputeDetails.append(gap.disputeOwner)
    signerRaw = str(pending.get(caseId, {}).get("signer_role") or "")
    signerCanonical = _canonicalSigner(signerRaw) if signerRaw else ""
    evidenceRefs = [str(ref) for ref in (case.get("evidence_refs") or [])]
    prefixes = sorted(
        {
            (sourceForRef(ref).refPrefix if sourceForRef(ref) else "UNREGISTERED")
            for ref in evidenceRefs
        }
    )
    hits = disputesForCase(caseId)
    hasConflict = any(rel in {"direct", "linked"} for _, rel in hits)
    truth = truthStatusOf(caseId)
    hasBasisGap = bool(
        truth
        or "TRUTH_PENDING" in gapCodes
        or "TRUTH_PLACEHOLDER" in gapCodes
        or "ANCHOR_NOT_VERIFIABLE" in gapCodes
        or "CROSS_ORG_SCOPE" in gapCodes
    ) or not evidenceRefs and str(case.get("expected_decision")) == "answer"
    hasExpired = bool(
        {"REVIEW_CREDENTIAL_EXPIRED", "SAMPLE_CHANGED_INVALIDATES_SIGNATURE"}
        & set(gapCodes)
    )
    flags: list[str] = []
    if str(case.get("review_status")) == "approved" and str(case.get("reviewer_ref") or "").strip():
        flags.append("已批")
    if hasConflict:
        flags.append("冲突")
    if hasExpired:
        flags.append("过期")
    if hasBasisGap:
        flags.append("缺依据")
    if not hasConflict and not hasExpired and not hasBasisGap:
        flags.append("待批")
    if "已批" in flags:
        category = "已批"
    elif "冲突" in flags:
        category = "冲突"
    elif "过期" in flags:
        category = "过期"
    elif "缺依据" in flags:
        category = "缺依据"
    else:
        category = "待批"
    matrixRow = matrix.get(caseId, {})
    threeLayer = matrixRow.get("three_layer_verdict") or "UNKNOWN"
    dedupeKey = "|".join([caseId, semanticKey, f"{role}@{org}", caliberVersion, snapshot])
    complete = all([caseId, semanticKey, role, caliberVersion, snapshot])
    resolver = _gapResolvers(
        gapCodes,
        disputeOwners,
        caseId=caseId,
        signerRole=signerRaw,
        extra=["业务签核（五类签核角色） + QA 评测负责人（落账）"],
    )
    return {
        "roster_id": f"R-{index:03d}",
        "case_id": caseId,
        "source": "batch1-gold",
        "domain": domain,
        "stratum": STRATUM_BY_DOMAIN.get(domain, "UNMAPPED"),
        "question": question,
        "semantic_key": semanticKey,
        "metric_key": _metricKey(case),
        "role": role,
        "org": org,
        "as_of": str(case.get("as_of") or ""),
        "caliber_version": caliberVersion,
        "snapshot": snapshot,
        "expected_decision": str(case.get("expected_decision") or ""),
        "expected_value": _formatExpectedValue(case),
        "evidence_refs": ";".join(evidenceRefs),
        "evidence_prefixes": ";".join(prefixes),
        "criteria": _formatCriteria(case),
        "three_layer_readiness": threeLayer,
        "approval_category": category,
        "approval_flags": ";".join(flags),
        "executability_primary": (
            "缺真实素材" if "ANCHOR_NOT_VERIFIABLE" in gapCodes else "缺业务批准"
        ),
        "prerun_executable": "yes",
        "formal_executable": "no",
        "gap_codes": ";".join(gapCodes),
        "gap_detail": " | ".join(dict.fromkeys(gap.gapDetail for gap in gaps)),
        "resolver": resolver,
        "owner": str(case.get("owner") or ""),
        "dedupe_key": dedupeKey,
        "dedupe_key_complete": "yes" if complete else "no",
        "duplicate_of": "",
        "approved": "yes"
        if str(case.get("review_status")) == "approved" and str(case.get("reviewer_ref") or "").strip()
        else "no",
        "_gapCodeSet": gapCodes,
        "_disputeOwners": [item for item in disputeDetails if item],
        "_signerRole": signerCanonical,
        "_truthStatus": truth or "",
        "_snapshotNow": snapshotNow,
    }


def _dedupeCheck(rows: list[dict[str, Any]]) -> dict[str, Any]:
    byCaseId = Counter(row["case_id"] for row in rows)
    bySemantic = Counter(row["semantic_key"] for row in rows)
    completeRows = [row for row in rows if row["dedupe_key_complete"] == "yes"]
    byFullKey = Counter(row["dedupe_key"] for row in completeRows)
    dupCaseIds = sorted(key for key, count in byCaseId.items() if count > 1)
    dupSemantic = sorted(key for key, count in bySemantic.items() if count > 1)
    dupFullKeys = sorted(key for key, count in byFullKey.items() if count > 1)
    return {
        "total_rows": len(rows),
        "unique_case_ids": len(byCaseId),
        "duplicate_case_ids": dupCaseIds,
        "unique_semantic_keys": len(bySemantic),
        "duplicate_semantic_keys": dupSemantic,
        "complete_five_dimension_keys": len(completeRows),
        "duplicate_five_dimension_keys": dupFullKeys,
        "missing_five_dimension_keys": len(rows) - len(completeRows),
    }


def _summarize(
    rows: list[dict[str, Any]],
    *,
    cases: list[dict[str, Any]],
    roster: list[dict[str, Any]],
    plans: list[dict[str, Any]],
    candidateSha: str,
) -> dict[str, Any]:
    caseIds = {str(case.get("case_id")) for case in cases}
    rosterIds = {str(entry.get("case_id")) for entry in roster}
    planCaseIds = {str(plan.get("case_id")) for plan in plans}
    planKeys = {(str(plan.get("case_id")), str(plan.get("mode"))) for plan in plans}
    categoryTally = Counter(row["approval_category"] for row in rows)
    flagTally = Counter()
    for row in rows:
        for flag in str(row["approval_flags"]).split(";"):
            if flag:
                flagTally[flag] += 1
    stratumTally: dict[str, dict[str, int]] = {}
    for stratum in STRATA:
        subset = [row for row in rows if row["stratum"] == stratum]
        gold = [row for row in subset if row["source"] == "batch1-gold"]
        structured = [row for row in gold if row["expected_decision"]]
        withEvidence = [
            row
            for row in structured
            if row["evidence_refs"] or row["expected_decision"] == "deny"
        ]
        stratumTally[stratum] = {
            "existing_total": len(subset),
            "structured_gold": len(gold),
            "candidate_stems": len(subset) - len(gold),
            "structured_with_criteria": len(structured),
            "structured_with_evidence_or_deny": len(withEvidence),
            "candidate_with_evidence": 0,
        }
    fusionStructured = [
        row for row in rows if row["source"] == "batch1-gold" and row["expected_decision"]
    ]
    fusionWithRefs = [row for row in fusionStructured if row["evidence_refs"]]
    fusionDeny = [
        row for row in fusionStructured if row["expected_decision"] == "deny"
    ]
    gaps = {
        "to_500": max(0, FIVE_HUNDRED_TARGET - len(rosterIds)),
        "fusion_gap_to_100": max(0, FUSION_TARGET - len(fusionStructured)),
        "fusion_gap_to_100_with_evidence_refs": max(
            0, FUSION_TARGET - len(fusionWithRefs)
        ),
        "stratum_gaps_proposed": {
            stratum: max(
                0, PROPOSED_STRATUM_TARGET[stratum] - stratumTally[stratum]["existing_total"]
            )
            for stratum in STRATA
        },
        "fusion_gaps_proposed": {
            stratum: max(
                0,
                PROPOSED_FUSION_TARGET[stratum] - stratumTally[stratum]["structured_gold"],
            )
            for stratum in STRATA
        },
    }
    return {
        "generated_for": "Q4-A04",
        "generated_at": TODAY,
        "candidate_sha": candidateSha,
        "inputs": {
            "cases_jsonl_sha256": _sha256(CASES_PATH),
            "roster_jsonl_sha256": _sha256(ROSTER_PATH),
            "plans_jsonl_sha256": _sha256(PLANS_PATH),
            "a02_roster_matrix_sha256": _sha256(A02_ROSTER_MATRIX)
            if A02_ROSTER_MATRIX.exists()
            else "",
            "pending_signatures_sha256": _sha256(PENDING_SIGNATURES)
            if PENDING_SIGNATURES.exists()
            else "",
        },
        "counts": {
            "cases_40": len(cases),
            "roster_300": len(roster),
            "roster_rows_with_cases": len(rosterIds & caseIds),
            "cases_not_in_roster": sorted(caseIds - rosterIds),
            "roster_candidates_only": len(rosterIds - caseIds),
            "union_unique_case_ids": len(caseIds | rosterIds),
            "plans_rows": len(plans),
            "plans_unique_case_ids": len(planCaseIds),
            "plans_unique_case_mode_keys": len(planKeys),
            "plans_modes_per_question": (
                round(len(planKeys) / len(planCaseIds), 4) if planCaseIds else 0
            ),
            "effective_unique_question_count": len(rosterIds),
            "approved_count": sum(1 for row in rows if row["approved"] == "yes"),
            "fusion_structured_total": len(fusionStructured),
            "fusion_with_evidence_refs": len(fusionWithRefs),
            "fusion_deny_no_evidence_by_contract": len(fusionDeny),
            "candidates_with_evidence_refs": 0,
        },
        "dedupe": _dedupeCheck(rows),
        "categories": {
            "primary_tally": {
                key: categoryTally.get(key, 0)
                for key in ("已批", "待批", "冲突", "过期", "缺依据")
            },
            "flag_tally": dict(flagTally),
            "rules": {
                "已批": "review_status=approved 且 reviewer_ref 非空（并须凭据有效）",
                "冲突": "存在直接/连带影响本题的未裁定口径争议（direct/linked）或真值冲突；仅 mentioned 不单列",
                "过期": "签核凭据过期或样本指纹变更使原签核失效（当前无已签核题 ⇒ 0；快照龄期待业务定阈值）",
                "缺依据": "缺期望真值/证据引用/锚点不可核/占位/真值待确认/结构字段缺失",
                "待批": "结构齐备且无上述阻断、仅缺业务签核与模型绑定",
            },
        },
        "executability": {
            "primary_tally": dict(
                Counter(row["executability_primary"] for row in rows)
            ),
            "prerun_executable": sum(
                1 for row in rows if row["prerun_executable"] == "yes"
            ),
            "formal_executable": sum(
                1 for row in rows if row["formal_executable"] == "yes"
            ),
            "env_account_only": 0,
            "global_env_account_blockers": [
                "获准模型端点与凭据登记（D03-MODEL）",
                "评测身份口径书面指定（B03-CAND-VIS）",
                "五类业务签核角色平台身份（B03-ROLE）",
                "015~020 需 ≥L2 授权身份（B03-L2，仅涉 6 题，且同缺条款锚点素材）",
            ],
            "rules": {
                "缺真实素材": "260 候选题干（无期望真值/证据/身份/快照/正式题号）+ 6 题锚点不可核（FUSION-015~020）",
                "缺业务批准": "结构化且证据链可核，但 0/40 已批准（含未裁定争议/占位/真值待确认）",
                "只差环境/账号": "仅缺环境或账号即可释放的题（当前 0：环境/账号缺口为全局项，不单独释放任何题）",
                "现在就能跑": "可作候选预跑（official=false，非正式成绩）的结构化题 40；正式可执行 0",
            },
            "note": "分层互斥主因；40 题结构有效均可候选预跑（prerun=yes），但正式计分 0（formal=no）",
        },
        "strata": {
            "mapping": STRATUM_BY_DOMAIN,
            "mapping_note": "数据异常→规则冲突为 A04 建议映射（待业务确认）；生产分层无现成题",
            "tally": stratumTally,
            "proposed_stratum_target": PROPOSED_STRATUM_TARGET,
            "proposed_fusion_target": PROPOSED_FUSION_TARGET,
            "proposal_status": "PROPOSED_PENDING_BUSINESS_APPROVAL（非已批准口径）",
        },
        "gaps": gaps,
        "five_hundred_roster": {
            "path": "",
            "rows": 0,
            "status": "NOT_PRESENT（仓库内无 500 题名册文件；不编造缺的 200 题）",
            "existing_max_roster": "backend/scripts/eval/fixtures/fusion/roster.jsonl（300 行）",
        },
        "three_layer_readiness_tally": dict(
            Counter(row["three_layer_readiness"] for row in rows)
        ),
        "g5_blockers": [
            f"有效唯一题 {len(rosterIds)} < 500（缺 {gaps['to_500']}）⇒ 阻断 G5",
            f"融合题结构完整 {len(fusionStructured)} < 100（缺 {gaps['fusion_gap_to_100']}；有证据引用者 {len(fusionWithRefs)}）⇒ 阻断 G5",
            "40 题业务签核 0/40（review_status 全 candidate、reviewer_ref 全空）⇒ 正式计分集为空",
            "260 候选题 0 道有期望真值/证据引用/身份/快照 ⇒ 不可计入有效名册",
            "生产分层 0 题（现有 300 题全为采购/冲突/权限/追问域）",
            "12 项口径争议 0/12 裁定；11 道占位题 0/11 给真值或驳回",
        ],
    }
