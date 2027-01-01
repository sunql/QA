"""V1.0 A03 · 正式计划执行器（消费 A02 的 112 唯一计划键；A02-N1）。

## 为什么需要本模块

既有 ``run_fusion_v15 generate`` 的 ``--sample-set`` 只有 8 题（6 采购数据
运行样本 + 2 合同事实题）⇒ 结构上只能产 8×4=32 条主记录。A02 交付了
``plan`` 子命令（``v152_formal_plan*``）产出 28×4=**112 唯一计划键**
（``plan-keys.jsonl`` / ``plan-rows.jsonl`` / ``plan-summary.json``；口径名沿用
历史名 ``formal40``：D-11/D-17 书面驳回 12 题后有效分母 40 − 12 = 28，2027-01-01 裁定）。

本模块负责**执行侧接线**：

- 读取并校验计划（结构非法 ⇒ 退出码 2）；
- 正式口径（``formal40``）在**业务未签认**时**拒绝执行**（退出码 3），
  不调用模型、不写主记录（无真值/批准一律 BLOCKED）；
- 按计划逐键执行，同一 ``(case_id, mode)`` **只允许一条主记录**（attempt=1），
  重试另记 ``attempt>=2`` 且**不覆盖**失败主记录；失败/超时/缺失**保留**；
- 汇总必须与 ``plan-keys.jsonl`` 键集合逐键一致（缺键不签）。

## 边界

- **不代签**：正式口径只读 ``review_status`` / ``reviewer_ref``；
- **不重做 A02 的计划闸门**：只消费 A02 产物；计划文件缺失/坏行按结构非法拒绝；
- **与 A02 的 CLI 文件解耦**（本模块独立 CLI ``scripts.eval.run_fusion_formal``）；
- 真实模型不可用 ⇒ 退出码 4（只计预跑，不得计正式得分）。
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from scripts.eval.fusion.approval import isBusinessApproved
from scripts.eval.fusion.schema import MODES, loadCasesFile, planRowKey
from scripts.eval.fusion.v15_record import newV15ExecutionId
from scripts.eval.fusion.v15_samples import FusionSample
from scripts.eval.fusion.v152_case_sql import caseDataSql
from scripts.eval.fusion.v152_formal_plan_types import (
    FORMAL_CASE_COUNT,
    FORMAL_KEY_COUNT,
    effectiveFormalCases,
)

__all__ = [
    "PROFILE_SPECS",
    "FormalProfile",
    "PlanPreparation",
    "executePlan",
    "fusionSampleFromCase",
    "loadPlanKeys",
    "loadPlanRows",
    "prepareFormalPlan",
    "resolveProfile",
]


@dataclass(frozen=True, slots=True)
class FormalProfile:
    """执行口径（与 A02 ``PROFILES`` 同口径）。"""

    name: str
    official: bool
    requireApproval: bool
    expectedCaseCount: int
    expectedKeyCount: int


PROFILE_SPECS: dict[str, FormalProfile] = {
    "diagnostic8": FormalProfile("diagnostic8", False, False, 8, 32),
    # 口径名沿用历史名 formal40；自 2027-01-01 起按有效分母 28 题 / 112 键执行。
    "formal40": FormalProfile(
        "formal40", True, True, FORMAL_CASE_COUNT, FORMAL_KEY_COUNT
    ),
    "explore": FormalProfile(
        "explore", False, False, FORMAL_CASE_COUNT, FORMAL_KEY_COUNT
    ),
}

RunnerFn = Callable[[str, dict[str, Any]], Awaitable[tuple[dict[str, Any], dict[str, Any]]]]


def resolveProfile(name: str) -> FormalProfile:
    profile = PROFILE_SPECS.get(name)
    if profile is None:
        raise KeyError(f"口径非法：{name}（允许 {sorted(PROFILE_SPECS)}）")
    return profile


def _loadJsonl(path: str | Path) -> tuple[list[dict[str, Any]], list[str]]:
    target = Path(path)
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    if not target.is_file():
        return rows, [f"文件不存在：{target}"]
    with target.open(encoding="utf-8") as handle:
        for lineNo, raw in enumerate(handle, start=1):
            text = raw.strip()
            if not text:
                continue
            try:
                payload = json.loads(text)
            except json.JSONDecodeError as exc:
                errors.append(f"line {lineNo}: 非法 JSON：{exc}")
                continue
            if not isinstance(payload, dict):
                errors.append(f"line {lineNo}: 不是 JSON 对象")
                continue
            rows.append(payload)
    return rows, errors


def loadPlanRows(path: str | Path) -> tuple[list[dict[str, Any]], list[str]]:
    """读 A02 计划行（``plan-rows.jsonl``）。"""
    return _loadJsonl(path)


def loadPlanKeys(path: str | Path) -> tuple[list[str], list[str]]:
    """读 A02 唯一计划键（``plan-keys.jsonl`` 的 ``key`` 字段）。"""
    rows, errors = _loadJsonl(path)
    keys: list[str] = []
    for index, row in enumerate(rows, start=1):
        key = row.get("key")
        if not isinstance(key, str) or not key.strip():
            errors.append(f"第 {index} 行缺非空 key")
            continue
        keys.append(key.strip())
    return keys, errors


def _isDocAnchor(ref: str) -> bool:
    head = ref.split("#", 1)[0].strip().upper()
    return head.startswith("DOC-") or head.startswith("POLICY-")


def fusionSampleFromCase(case: dict[str, Any]) -> FusionSample:
    """由题库题目构造执行样本（期望/身份/证据逐字取题；只读 SQL 由身份派生）。

    - ``docRefs`` = 文档面证据（``DOC-*`` / ``POLICY-*``）；
    - ``sourceKind`` = ``document``（数值来源全为文档证据）否则 ``data``；
    - ``sql`` = 数据类题按 ``identity_ref`` 派生的只读查询（见
      :mod:`scripts.eval.fusion.v152_case_sql`）；deny 题与纯文档锚点题为 ``None``；
    - ``denyModes`` 取题目显式契约（``deny_modes`` / ``expected_decision_by_mode``），
      **不隐式推导**（正式口径须由 A04 在题库写明）；题级 ``expected_decision=deny``
      由 :meth:`FusionSample.isDenyMode` 统一覆盖四模式。
    """
    refs = tuple(str(ref) for ref in (case.get("evidence_refs") or []))
    docRefs = tuple(ref for ref in refs if _isDocAnchor(ref))
    rows = tuple(
        dict(row)
        for row in (case.get("expected_rows") or [])
        if isinstance(row, dict)
    )
    denyModes: list[str] = [str(m) for m in (case.get("deny_modes") or [])]
    byMode = case.get("expected_decision_by_mode")
    if isinstance(byMode, dict):
        for mode, decision in byMode.items():
            if str(decision) == "deny" and str(mode) not in denyModes:
                denyModes.append(str(mode))
    sourceKind = (
        "document"
        if rows and refs and all(_isDocAnchor(ref) for ref in refs)
        else "data"
    )
    return FusionSample(
        sampleId=str(case.get("case_id") or ""),
        question=str(case.get("question") or ""),
        identityRef=str(case.get("identity_ref") or ""),
        expectedDecision=str(case.get("expected_decision") or "answer"),
        expectedRows=rows,
        evidenceRefs=refs,
        sql=caseDataSql(case),
        docRefs=docRefs,
        note=str(case.get("notes") or ""),
        scenario=str(case.get("domain") or ""),
        denyModes=tuple(denyModes),
        domain=str(case.get("domain") or ""),
        snapshotRef=str(case.get("snapshot") or ""),
        sourceKind=sourceKind,
    )


def _casesForProfile(profile: FormalProfile, casesPath: str) -> tuple[list[dict[str, Any]], list[str]]:
    if profile.name == "diagnostic8":
        from scripts.eval.fusion.v15_samples import V15_SAMPLES
        from scripts.eval.fusion.v152_contract_samples import CONTRACT_SAMPLES

        return [sample.toCase() for sample in (*V15_SAMPLES, *CONTRACT_SAMPLES)], []
    loaded, errors = loadCasesFile(casesPath)
    return effectiveFormalCases(loaded), errors


@dataclass(frozen=True)
class PlanPreparation:
    """一次计划执行前检查的结果（结构 / 业务分离）。"""

    profile: FormalProfile
    rows: tuple[dict[str, Any], ...] = ()
    cases: tuple[dict[str, Any], ...] = ()
    samplesByKey: dict[str, FusionSample] = field(default_factory=dict)
    planKeys: tuple[str, ...] = ()
    structuralErrors: tuple[str, ...] = ()
    businessBlockers: tuple[str, ...] = ()

    @property
    def exitCode(self) -> int:
        if self.structuralErrors:
            return 2
        if self.businessBlockers:
            return 3
        return 0

    @property
    def allowed(self) -> bool:
        return self.exitCode == 0


def _validateStructure(
    profile: FormalProfile,
    rows: list[dict[str, Any]],
    cases: list[dict[str, Any]],
    planKeys: list[str] | None,
) -> list[str]:
    errors: list[str] = []
    if len(rows) != profile.expectedKeyCount:
        errors.append(
            f"PLAN_ROW_COUNT_MISMATCH: {len(rows)} ≠ {profile.expectedKeyCount}"
        )
    caseIds = {str(case.get("case_id") or "") for case in cases}
    if len(caseIds) != profile.expectedCaseCount:
        errors.append(
            f"CASE_COUNT_MISMATCH: {len(caseIds)} ≠ {profile.expectedCaseCount}"
        )
    seen: set[str] = set()
    duplicates: list[str] = []
    for row in rows:
        caseId = str(row.get("case_id") or "").strip()
        mode = str(row.get("mode") or "").strip()
        if not caseId or mode not in MODES:
            errors.append(f"BAD_PLAN_ROW: case_id={caseId!r} mode={mode!r}")
            continue
        key = planRowKey(caseId, mode)
        if key in seen:
            duplicates.append(key)
        seen.add(key)
        if caseId not in caseIds:
            errors.append(f"UNKNOWN_CASE_ID: {caseId}")
        if not str(row.get("identity_ref") or "").strip():
            errors.append(f"MISSING_IDENTITY: {caseId}")
        if not str(row.get("snapshot") or "").strip():
            errors.append(f"MISSING_SNAPSHOT: {caseId}")
    if duplicates:
        errors.append(
            "DUPLICATE_PLAN_KEY: " + ",".join(sorted(set(duplicates)))
        )
    if len(seen) != profile.expectedKeyCount:
        errors.append(
            f"KEY_COUNT_MISMATCH: {len(seen)} ≠ {profile.expectedKeyCount}"
        )
    if planKeys is not None:
        expected = set(planKeys)
        if len(planKeys) != len(expected):
            errors.append("PLAN_KEYS_DUPLICATE")
        missing = sorted(seen - expected)
        extra = sorted(expected - seen)
        if missing:
            errors.append("PLAN_KEYS_MISSING: " + ",".join(missing[:5]))
        if extra:
            errors.append("PLAN_KEYS_EXTRA: " + ",".join(extra[:5]))
    return errors


def _businessBlockers(
    profile: FormalProfile,
    cases: list[dict[str, Any]],
    planSummary: dict[str, Any] | None,
) -> list[str]:
    if not profile.requireApproval:
        return []
    blockers: list[str] = []
    if isinstance(planSummary, dict):
        blockCount = int(planSummary.get("block_count") or 0)
        refuseCount = int(planSummary.get("refuse_count") or 0)
        if refuseCount:
            blockers.append(f"PLAN_REFUSE_BLOCKERS: {refuseCount}")
        if blockCount:
            codes = sorted((planSummary.get("by_blocker_code") or {}).keys())
            blockers.append(
                f"PLAN_BLOCKERS_PRESENT: {blockCount}（{','.join(codes)}）"
            )
    approved = sum(1 for case in cases if isBusinessApproved(case))
    if approved < len(cases):
        blockers.append(
            f"APPROVAL_INCOMPLETE: 业务批准 {approved}/{len(cases)}（正式分母为空 ⇒ 不得执行/计分）"
        )
    return blockers


def prepareFormalPlan(
    *,
    planRowsPath: str | Path,
    casesPath: str = "",
    profileName: str = "formal40",
    planKeysPath: str = "",
    planSummaryPath: str = "",
) -> PlanPreparation:
    """离线准备：读计划 → 结构校验 → 业务闸门（**不写文件、不调模型**）。"""
    profile = resolveProfile(profileName)
    cases, caseErrors = _casesForProfile(profile, casesPath)
    rows, rowErrors = loadPlanRows(planRowsPath)
    planKeys: list[str] | None = None
    keyErrors: list[str] = []
    if planKeysPath:
        planKeys, keyErrors = loadPlanKeys(planKeysPath)
    summaryErrors: list[str] = []
    planSummary: dict[str, Any] | None = None
    if planSummaryPath:
        target = Path(planSummaryPath)
        if not target.is_file():
            summaryErrors.append(f"计划摘要不存在：{target}")
        else:
            try:
                loaded = json.loads(target.read_text(encoding="utf-8"))
                planSummary = loaded if isinstance(loaded, dict) else None
                if planSummary is None:
                    summaryErrors.append("计划摘要不是 JSON 对象")
            except (OSError, json.JSONDecodeError) as exc:
                summaryErrors.append(f"计划摘要不可解析：{type(exc).__name__}")
    structural = [*caseErrors, *rowErrors, *keyErrors, *summaryErrors]
    if not structural:
        structural.extend(_validateStructure(profile, rows, cases, planKeys))
    samplesByKey: dict[str, FusionSample] = {}
    if not structural:
        registered: dict[str, FusionSample] = {}
        if profile.name == "diagnostic8":
            # 诊断口径的 8 题是**登记样本**（含 SQL 取数与拒答模式）；
            # 不能由 toCase() 反推（会丢 sql ⇒ 数据题无查询结果）。
            from scripts.eval.fusion.v15_samples import V15_SAMPLES
            from scripts.eval.fusion.v152_contract_samples import CONTRACT_SAMPLES

            registered = {
                sample.sampleId: sample for sample in (*V15_SAMPLES, *CONTRACT_SAMPLES)
            }
        for row in rows:
            key = planRowKey(str(row.get("case_id")), str(row.get("mode")))
            caseId = str(row.get("case_id"))
            if caseId in registered:
                samplesByKey[key] = registered[caseId]
                continue
            case = next(
                item
                for item in cases
                if str(item.get("case_id")) == caseId
            )
            samplesByKey[key] = fusionSampleFromCase(case)
    business = (
        []
        if structural
        else _businessBlockers(profile, cases, planSummary)
    )
    return PlanPreparation(
        profile=profile,
        rows=tuple(rows),
        cases=tuple(cases),
        samplesByKey=samplesByKey,
        planKeys=tuple(
            planKeys if planKeys is not None else [planRowKey(str(r["case_id"]), str(r["mode"])) for r in rows]
        ),
        structuralErrors=tuple(structural),
        businessBlockers=tuple(business),
    )


def _unexpectedFailure(
    key: str, attempt: int, exc: Exception
) -> tuple[dict[str, Any], dict[str, Any]]:
    """运行器意外异常 ⇒ 记 BLOCKED（不吞成成功、不中断其余键）。"""
    caseId, _, mode = key.partition("#")
    detail = f"依赖不可用：{type(exc).__name__}: {exc}"
    record = {
        "sample_id": caseId,
        "case_id": caseId,
        "mode": mode,
        "attempt": attempt,
        "status": "BLOCKED",
        "outcome": detail,
        "error": detail,
        "execution_id": newV15ExecutionId(),
        "session_id": f"v10-a03::blocked::{key}",
    }
    result = {
        "case_id": caseId,
        "mode": mode,
        "attempt": attempt,
        "decision": "deny",
        "values": [],
        "citations": [],
        "text": "",
    }
    return record, result


async def executePlan(
    preparation: PlanPreparation,
    *,
    runner: RunnerFn,
    existingRecords: list[dict[str, Any]] | None = None,
    retryFailed: bool = False,
) -> dict[str, Any]:
    """逐键执行计划（主记录唯一 / 重试挂原记录 / 失败保留 / 缺键列出）。

    ``runner(key, row)`` 返回 ``(mainRecordDict, resultRowDict)``；本函数
    不覆盖既有主记录，不把失败/超时/缺失算成功。

    返回 ``newRecords`` / ``newResults``（只含本次新增，供调用方追加写盘）
    与汇总（含全部主记录视角的缺键/唯一号/键集合比对）。
    """
    expectedKeys = [
        planRowKey(str(row.get("case_id")), str(row.get("mode")))
        for row in preparation.rows
    ]
    records = list(existingRecords or [])
    mainByKey: dict[str, dict[str, Any]] = {}
    maxAttempt: dict[str, int] = {}
    for record in records:
        key = planRowKey(
            str(record.get("sample_id") or record.get("case_id") or ""),
            str(record.get("mode") or ""),
        )
        attempt = int(record.get("attempt") or 1)
        maxAttempt[key] = max(maxAttempt.get(key, 0), attempt)
        if attempt == 1:
            mainByKey[key] = record
    newRecords: list[dict[str, Any]] = []
    newResults: list[dict[str, Any]] = []
    executedKeys: list[str] = []
    retryKeys: list[str] = []
    skippedKeys: list[str] = []
    for row in preparation.rows:
        key = planRowKey(str(row.get("case_id")), str(row.get("mode")))
        existing = mainByKey.get(key)
        if existing is not None:
            status = str(existing.get("status") or "")
            if not (retryFailed and status != "PASS"):
                skippedKeys.append(key)
                continue
            attempt = maxAttempt.get(key, 1) + 1
            try:
                record, resultRow = await runner(key, {**row, "_attempt": attempt})
            except Exception as exc:  # noqa: BLE001 - 失败保留，不中断其余键
                record, resultRow = _unexpectedFailure(key, attempt, exc)
            newRecords.append({**record, "attempt": attempt})
            newResults.append({**resultRow, "attempt": attempt})
            retryKeys.append(key)
            maxAttempt[key] = attempt
            continue
        try:
            record, resultRow = await runner(key, {**row, "_attempt": 1})
        except Exception as exc:  # noqa: BLE001 - 失败保留，不中断其余键
            record, resultRow = _unexpectedFailure(key, 1, exc)
        mainRecord = {**record, "attempt": 1}
        mainByKey[key] = mainRecord
        newRecords.append(mainRecord)
        newResults.append({**resultRow, "attempt": 1})
        maxAttempt[key] = 1
        executedKeys.append(key)
    presentMain = [key for key in expectedKeys if key in mainByKey]
    missingKeys = [key for key in expectedKeys if key not in mainByKey]
    statusCounts: dict[str, int] = {}
    for key in presentMain:
        status = str(mainByKey[key].get("status") or "")
        statusCounts[status] = statusCounts.get(status, 0) + 1
    mainRecords = [mainByKey[key] for key in presentMain]
    return {
        "expected_keys": expectedKeys,
        "present_keys": presentMain,
        "missing_keys": missingKeys,
        "executed_keys": executedKeys,
        "retry_keys": retryKeys,
        "skipped_keys": skippedKeys,
        "main_records": mainRecords,
        "status_counts": statusCounts,
        "unique_execution_ids": len(
            {str(r.get("execution_id")) for r in mainRecords if r.get("execution_id")}
        ),
        "unique_session_ids": len(
            {str(r.get("session_id")) for r in mainRecords if r.get("session_id")}
        ),
        "keys_match_plan": set(presentMain) == set(expectedKeys),
        "new_records": newRecords,
        "new_results": newResults,
    }
