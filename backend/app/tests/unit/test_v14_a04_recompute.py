"""V1.4 · A04 题库缺件与批准快照 —— **重算**与增量补测（P1-09）。

基线：#236（V1.3）的 A04 成果已在 main（``Harness/changes/2026-12-16-v13-a04-p1-09/``）。
本文件只覆盖 **V1.4 的增量**：

- A04.01：关联行新增**模型维度**（``model_ref`` / ``model_binding``）与
  **执行形态**列；12 项口径争议与「6 道定位异常 / 3 道范围异常」按当前 HEAD 重算；
- A04.02：**动作执行题**判定 + **等价只读替代题**（原 ID 映射 / 差异 / 重新送审）；
- A04.03：**过期凭据**与**样本变更**使原签核失效；**预跑集 / 正式计分集**分开；
- A04.04：批次号 + 评分器版本 + 校验和；A04-C01～C04 验收矩阵。

⚠️ 本文件**不代签**：任何「已批准」都是**合成夹具**（仅用于验证判定逻辑）。
2027-01-01 逐题签核（A04-40）后：题库 28 题 ``approved`` + 12 题 ``rejected``。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from scripts.eval.fusion.action_scope import (
    EXECUTION_KIND_ACTION,
    EXECUTION_KIND_READ_ONLY,
    EXECUTION_KIND_STATE_SETUP,
    READ_ONLY_FRAMING,
    actionReplacementRows,
    classifyCase,
    diffSummary,
    readOnlyReplacement,
    replacementCaseId,
    replacementRecord,
)
from scripts.eval.fusion.approval import (
    evaluateCaseGaps,
    gapRowsForCases,
    precheckCases,
)
from scripts.eval.fusion.association import associationRows
from scripts.eval.fusion.disputes import DISPUTES, disputesForCase
from scripts.eval.fusion.hashing import fileSha256
from scripts.eval.fusion.manifest import (
    approvalApplicability,
    buildApprovedManifest,
    buildBatchIdentity,
)
from scripts.eval.fusion.models import EvalModel, declareModel, modelByRef, modelRefOf
from scripts.eval.fusion.schema import MODES, loadCasesFile
from scripts.eval.fusion.scoring import SCORER_VERSION, buildChecklist
from scripts.eval.fusion.sets import buildOfficialSet, buildPrerunSet
from scripts.eval.fusion.signing import sampleFingerprint
from scripts.eval.p1_09_review import main as reviewMain

FIXTURE_DIR = Path(__file__).resolve().parents[3] / "scripts" / "eval" / "fixtures" / "fusion"
CASES_PATH = FIXTURE_DIR / "cases.jsonl"
ROSTER_PATH = FIXTURE_DIR / "roster.jsonl"

#: 判定基准日（固定 ⇒ 结论可复现）。
TODAY = "2026-12-18"


def _cases() -> list[dict[str, Any]]:
    rows, errors = loadCasesFile(CASES_PATH)
    assert not errors, errors
    return [row for row in rows if isinstance(row, dict)]


def _caseById(caseId: str) -> dict[str, Any]:
    for case in _cases():
        if case.get("case_id") == caseId:
            return case
    raise AssertionError(f"题库中不存在 {caseId}")


def _gapCodes(case: dict[str, Any], **kwargs: Any) -> set[str]:
    return {gap.gapCode for gap in evaluateCaseGaps(case, **kwargs)}


def _signedCase(caseId: str, **overrides: Any) -> dict[str, Any]:
    """造一道**合成**的已签核题（仅测试判定逻辑；不改仓库题库）。"""
    case = dict(_caseById(caseId))
    case.update(
        {
            "review_status": "approved",
            "reviewer_ref": "synthetic-reviewer",
            "reviewer_signed_at": "2026-12-10",
            "review_valid_until": "2027-01-01",
            "model_ref": "local:deepseek-chat@2026-12",
            "signed_fixture_sha256": sampleFingerprint(),
        }
    )
    case.update(overrides)
    return case


# ---------------------------------------------------------------------------
# A04.01 逐题关联（模型维度 + 12 项争议 + 定位/范围异常重算）
# ---------------------------------------------------------------------------


def test_a0401_association_has_model_and_execution_dimensions() -> None:
    """关联行必须有模型维度与执行形态（A04.01 原文含「模型」）。"""
    rows = associationRows(_cases(), today=TODAY, sampleFingerprint=sampleFingerprint())
    assert len(rows) == 40
    for row in rows:
        assert "model_ref" in row and "model_binding" in row
        assert "execution_kind" in row
        assert row["model_binding"] in ("bound", "unbound")
        assert row["execution_kind"] in (
            EXECUTION_KIND_READ_ONLY,
            EXECUTION_KIND_STATE_SETUP,
            EXECUTION_KIND_ACTION,
        )
    bound = [row for row in rows if row["model_binding"] == "bound"]
    unbound = [row for row in rows if row["model_binding"] == "unbound"]
    assert len(bound) == 28, "2027-01-01 逐题签核 ⇒ 28 题绑定 model_ref"
    assert len(unbound) == 12, "12 题书面驳回（未签核）⇒ unbound（unknown，不写 0）"


def test_a0401_twelve_disputes_still_registered_at_current_head() -> None:
    """12 项口径争议在当前 HEAD 仍全部登记；影响面与 #236 一致。"""
    assert len(DISPUTES) == 12
    assert [dispute.code for dispute in DISPUTES] == [f"Q{i}" for i in range(1, 13)]
    affected = {caseId for case in _cases() for caseId, _ in [(case["case_id"], None)]
                if disputesForCase(caseId)}
    assert len(affected) == 39, "39/40 题受至少一项争议影响"
    assert disputesForCase("FUSION-006") == (), "FUSION-006 无任何争议"
    onlyMentioned = [(d.code, r) for d, r in disputesForCase("FUSION-039")]
    assert onlyMentioned and all(r == "mentioned" for _, r in onlyMentioned)


def test_a0401_six_anchor_and_three_scope_anomalies_still_exist() -> None:
    """6 道定位异常仍在（重算确认）；3 道范围异常已按 Q6 裁定（org=A+B 跨组织授权）消除。"""
    anchored = {
        case["case_id"]
        for case in _cases()
        if "ANCHOR_NOT_VERIFIABLE" in _gapCodes(case)
    }
    assert anchored == {
        "FUSION-015",
        "FUSION-016",
        "FUSION-017",
        "FUSION-018",
        "FUSION-019",
        "FUSION-020",
    }
    scoped = {
        case["case_id"]
        for case in _cases()
        if "CROSS_ORG_SCOPE" in _gapCodes(case)
    }
    assert scoped == set(), "Q6 裁定：003 / 004 / 005 的身份已获跨组织汇总授权（org=A+B）"
    unauthorized = {**_caseById("FUSION-003"), "identity_ref": "role=purchaser;org=A"}
    assert "CROSS_ORG_SCOPE" in _gapCodes(unauthorized), "越界检测本身仍有效"


def test_a0401_model_registry_is_declared_not_guessed() -> None:
    """模型登记册：不猜生产模型名；声明走显式接口（返回新元组，不改原对象）。"""
    base: tuple[EvalModel, ...] = ()
    model = EvalModel(
        ref="local:deepseek-chat@2026-12",
        provider="local",
        modelName="deepseek-chat",
        version="2026-12",
    )
    declared = declareModel(base, model)
    assert base == (), "入参元组不得被就地修改"
    assert modelByRef(declared, model.ref) is model
    assert modelByRef(declared, "missing") is None
    assert modelRefOf({"model_ref": " x "}) == "x"


# ---------------------------------------------------------------------------
# A04.02 动作执行题 → 等价只读替代题
# ---------------------------------------------------------------------------


def test_a0402_action_execution_cases_are_zero_at_current_head() -> None:
    """当前 40 题里**没有**动作执行题（V1.4 范围：只查询 / 解释 / 原文追溯）。"""
    kinds = [classifyCase(case).kind for case in _cases()]
    assert kinds.count(EXECUTION_KIND_ACTION) == 0
    assert kinds.count(EXECUTION_KIND_STATE_SETUP) == 6
    assert kinds.count(EXECUTION_KIND_READ_ONLY) == 34


def test_a0402_contract_lookup_is_not_misjudged_as_action() -> None:
    """反例防假绿：合同条款里的「付款」二字**不是**动作执行。"""
    for caseId in ("FUSION-014", "FUSION-018"):
        assert classifyCase(_caseById(caseId)).kind != EXECUTION_KIND_ACTION, caseId


def test_a0402_action_case_gets_read_only_equivalent_with_mapping() -> None:
    """动作执行题 ⇒ 等价只读替代题：保留原 ID 映射 + 差异 + **重新送审**。"""
    original = {
        "case_id": "FUSION-041",
        "domain": "采购数据",
        "question": "请对供应商甲发起询价并把结果写回 ERP。",
        "as_of": "2026-12-14",
        "identity_ref": "role=purchaser;org=A",
        "snapshot": "snapshot=PROC-2026-12-14",
        "expected_decision": "answer",
        "owner": "procurement-domain-owner",
    }
    assert classifyCase(original).kind == EXECUTION_KIND_ACTION
    replacement = replacementRecord(original)
    assert replacement["replaces_case_id"] == "FUSION-041"
    assert replacement["case_id"] == replacementCaseId("FUSION-041")
    assert replacement["review_status"] == "candidate", "重新送审 ≠ 已批准"
    assert replacement["reviewer_ref"] == ""
    assert replacement["execution_kind"] == EXECUTION_KIND_READ_ONLY
    assert READ_ONLY_FRAMING in replacement["question"]
    assert "不执行任何写动作" in replacement["question"]
    assert replacement["diff_summary"], "必须留差异"
    assert diffSummary(original["question"], replacement["question"])


def test_a0402_state_setup_case_gets_read_only_framing() -> None:
    """场景置备题（撤权 / 禁用列 / 策略收窄）⇒ 只读等价措辞。"""
    case = _caseById("FUSION-027")
    assert classifyCase(case).kind == EXECUTION_KIND_STATE_SETUP
    replacement = readOnlyReplacement(case)
    assert READ_ONLY_FRAMING in replacement
    assert "不执行任何撤权" in replacement


def test_a0402_action_rows_leave_trace_for_every_case() -> None:
    """处置表逐题留痕（含只读题），下游知道本轮扫过全部题。"""
    rows = actionReplacementRows(_cases())
    assert len(rows) == 40
    assert {row["execution_kind"] for row in rows} == {
        EXECUTION_KIND_READ_ONLY,
        EXECUTION_KIND_STATE_SETUP,
    }
    assert all(row["resubmit_status"] == "not_applicable" for row in rows)
    assert all(row["reviewer_ref"] == "" for row in rows)


# ---------------------------------------------------------------------------
# A04.03 凭据有效期 / 样本变更 / 预跑集与正式集
# ---------------------------------------------------------------------------


def test_a0403_expired_credential_invalidates_signature() -> None:
    """签核过期 ⇒ 进缺件表（不代签、不改批准状态）。"""
    expired = _signedCase("FUSION-001", review_valid_until="2026-12-01")
    codes = _gapCodes(expired, today=TODAY, sampleFingerprint=sampleFingerprint())
    assert "REVIEW_CREDENTIAL_EXPIRED" in codes
    valid = _signedCase("FUSION-001")
    assert "REVIEW_CREDENTIAL_EXPIRED" not in _gapCodes(
        valid, today=TODAY, sampleFingerprint=sampleFingerprint()
    )


def test_a0403_sample_change_invalidates_signature() -> None:
    """样本变更 ⇒ 原签核失效（验收矩阵 A04-C04 的另一半）。"""
    changed = _signedCase("FUSION-001", signed_fixture_sha256="0" * 64)
    codes = _gapCodes(changed, today=TODAY, sampleFingerprint=sampleFingerprint())
    assert "SAMPLE_CHANGED_INVALIDATES_SIGNATURE" in codes


def test_a0403_missing_validity_blocks_formal_set() -> None:
    """已签核但缺有效期 / 模型绑定 / 样本指纹 ⇒ 不可进正式集。"""
    incomplete = _signedCase("FUSION-001")
    del incomplete["model_ref"]
    del incomplete["signed_fixture_sha256"]
    codes = _gapCodes(incomplete, today=TODAY, sampleFingerprint=sampleFingerprint())
    assert "REVIEW_VALIDITY_MISSING" in codes
    assert "SAMPLE_FINGERPRINT_MISSING" in codes
    official = buildOfficialSet(
        [incomplete],
        today=TODAY,
        fingerprint=sampleFingerprint(),
        batchModelRefs=("local:deepseek-chat@2026-12",),
    )
    assert official.entries == []
    assert official.excluded[0].reason == "credential_missing_validity"


def test_a0403_prerun_and_official_sets_are_separated() -> None:
    """预跑集（结构有效题）与正式计分集（已签核 ∧ 凭据有效 ∧ 无缺件）必须分开。"""
    cases = _cases()
    prerun = buildPrerunSet(cases)
    assert len(prerun.entries) == 40
    assert prerun.toDict()["official"] is False
    official = buildOfficialSet(
        cases, today=TODAY, fingerprint=sampleFingerprint()
    )
    assert len(official.entries) == 28, "2027-01-01 逐题签核 ⇒ 正式计分集 = 28 题"
    assert {entry.reason for entry in official.excluded} == {"not_approved"}
    assert len(official.excluded) == 12
    assert official.toDict()["official"] is True
    assert set(official.caseIds).isdisjoint({e.caseId for e in official.excluded})


def test_a0403_duplicate_case_id_does_not_expand_prerun_set() -> None:
    """重复题号是结构缺陷 ⇒ 不得扩充分母（A04-C03 的反向约束）。"""
    cases = _cases()
    duplicated = [dict(cases[0]), dict(cases[1])]
    duplicated[1]["case_id"] = duplicated[0]["case_id"]
    report = precheckCases(duplicated)
    assert not report.structurallyOk
    assert any(issue["code"] == "DUPLICATE_CASE_ID" for issue in report.structuralIssues)
    assert len(buildPrerunSet(duplicated).entries) == 1


def test_a0403_replacement_case_is_not_approved_until_resigned() -> None:
    """A04-C02：替换题未重签 ⇒ 审批无效（不进正式集）。"""
    original = {
        "case_id": "FUSION-042",
        "domain": "采购数据",
        "question": "请提交审批并把结果外发。",
        "as_of": "2026-12-14",
        "identity_ref": "role=purchaser;org=A",
        "snapshot": "snapshot=PROC-2026-12-14",
        "expected_decision": "answer",
        "owner": "procurement-domain-owner",
    }
    replacement = replacementRecord(original)
    assert replacement["review_status"] == "candidate"
    official = buildOfficialSet(
        [replacement], today=TODAY, fingerprint=sampleFingerprint()
    )
    assert official.entries == []
    assert official.excluded[0].reason == "not_approved"


# ---------------------------------------------------------------------------
# A04.04 批次身份 / 校验和 / 批准适用性
# ---------------------------------------------------------------------------


def test_a0404_manifest_carries_batch_scorer_version_and_checksums() -> None:
    """A04.04：交 A05 的清单必须带批次号、评分器版本、校验和。"""
    cases = _cases()
    batch = buildBatchIdentity(
        batchId="v14-a04-test",
        cases=cases,
        modelRefs=("local:deepseek-chat@2026-12",),
        modelVersions=("deepseek-chat@2026-12",),
        scorerVersion=SCORER_VERSION,
        sampleFingerprint=sampleFingerprint(),
        caseFileSha256=fileSha256(str(CASES_PATH)),
    )
    assert batch["batch_id"] == "v14-a04-test"
    assert batch["scorer_version"] == SCORER_VERSION
    assert batch["data_versions"] == ["2026-12-14|snapshot=PROC-2026-12-14"]
    assert batch["model_versions"] == ["deepseek-chat@2026-12"]
    assert batch["sample_fingerprint"] == sampleFingerprint()
    assert batch["case_file_sha256"] == fileSha256(str(CASES_PATH))
    manifest = buildApprovedManifest(
        cases, sourceFiles={"cases": {"sha256": batch["case_file_sha256"]}}, batch=batch
    )
    assert manifest["batch"]["batch_id"] == "v14-a04-test"
    assert manifest["scorerVersion"] == SCORER_VERSION
    assert manifest["manifestSha256"]
    assert manifest["approvedCount"] == 28
    assert manifest["approvedSetSha256"] != hashlib.sha256(b"").hexdigest()


def test_a0404_model_change_makes_old_approval_not_applicable() -> None:
    """A04-C04：模型版本变化 ⇒ 换批次 ⇒ 旧批准不自动适用。"""
    signed = _signedCase("FUSION-001")
    sameBatch = buildBatchIdentity(
        batchId="v14-a04-batch-a",
        cases=[signed],
        modelRefs=("local:deepseek-chat@2026-12",),
        sampleFingerprint=sampleFingerprint(),
    )
    otherBatch = buildBatchIdentity(
        batchId="v14-a04-batch-b",
        cases=[signed],
        modelRefs=("other:model@2027-01",),
        sampleFingerprint=sampleFingerprint(),
    )
    assert approvalApplicability([signed], sameBatch)["applicableCaseIds"] == [
        "FUSION-001"
    ]
    notApplicable = approvalApplicability([signed], otherBatch)["notApplicable"]
    assert notApplicable == [
        {"case_id": "FUSION-001", "reason": "model_not_in_batch"}
    ]


def test_a0404_sample_change_makes_old_approval_not_applicable() -> None:
    """A04-C04：样本变更 ⇒ 换批次 ⇒ 旧批准不自动适用。"""
    signed = _signedCase("FUSION-001")
    batch = buildBatchIdentity(
        batchId="v14-a04-batch-c",
        cases=[signed],
        modelRefs=("local:deepseek-chat@2026-12",),
        sampleFingerprint="0" * 64,
    )
    notApplicable = approvalApplicability([signed], batch)["notApplicable"]
    assert notApplicable == [{"case_id": "FUSION-001", "reason": "sample_changed"}]


def test_a0404_forty_distinct_ids_and_planned_only() -> None:
    """A04-C03：40 个不同有效题号；160 条计划**仍不算执行**。"""
    cases = _cases()
    assert len({case["case_id"] for case in cases}) == 40
    checklist = buildChecklist(cases)
    assert len(checklist) == 40 * len(MODES) == 160
    assert all(row["plan_status"] == "planned" for row in checklist)
    assert all(row["main_record"] == "missing" for row in checklist)


# ---------------------------------------------------------------------------
# CLI 行为（退出码 / 产物）
# ---------------------------------------------------------------------------


def test_a0404_cli_recompute_produces_gap_manifest_and_sets(tmp_path: Path) -> None:
    """CLI 重算：precheck exit 0（28 题已签核）· manifest/sets/actions exit 0。"""
    gapOut = tmp_path / "approval-gap.csv"
    assert reviewMain(["--today", TODAY, "precheck", "--out", str(gapOut)]) == 0
    rows = gapOut.read_text(encoding="utf-8").splitlines()
    assert rows[0].startswith("case_id,")
    # 2027-01-01 签核后仅剩驳回 12 题的缺件 + 260 名册候选题
    assert len(rows) - 1 == 12 * 2 + 6 + 11 + 260, "驳回题 35 条 + 名册候选 260 条 = 295 行"

    manifestOut = tmp_path / "approved-manifest.json"
    assert (
        reviewMain(
            [
                "--today",
                TODAY,
                "manifest",
                "--out",
                str(manifestOut),
                "--batch",
                "v14-a04-cli",
            ]
        )
        == 0
    )
    manifest = json.loads(manifestOut.read_text(encoding="utf-8"))
    assert manifest["batch"]["batch_id"] == "v14-a04-cli"
    assert manifest["approvedCount"] == 28
    assert manifest["prerunSet"]["count"] == 40
    assert manifest["officialSet"]["count"] == 28

    prerunOut = tmp_path / "prerun.csv"
    officialOut = tmp_path / "official.json"
    assert (
        reviewMain(
            [
                "--today",
                TODAY,
                "sets",
                "--prerun-out",
                str(prerunOut),
                "--official-out",
                str(officialOut),
            ]
        )
        == 0
    )
    official = json.loads(officialOut.read_text(encoding="utf-8"))
    assert official["count"] == 28
    assert official["official"] is True

    actionsOut = tmp_path / "actions.csv"
    replacementsOut = tmp_path / "replacements.jsonl"
    assert (
        reviewMain(
            [
                "actions",
                "--out",
                str(actionsOut),
                "--replacements-out",
                str(replacementsOut),
            ]
        )
        == 0
    )
    actionRows = actionsOut.read_text(encoding="utf-8").splitlines()
    assert len(actionRows) - 1 == 40
    assert replacementsOut.read_text(encoding="utf-8").strip() == ""


def test_a0404_gap_table_marks_every_case_and_roster_entry() -> None:
    """缺件表：已签核 28 题零缺件；驳回 12 题逐题有缺件；260 名册候选题不漏行。"""
    cases = _cases()
    rows = gapRowsForCases(cases, today=TODAY, sampleFingerprint=sampleFingerprint())
    covered = {row["case_id"] for row in rows}
    rejected = {case["case_id"] for case in cases if case["review_status"] == "rejected"}
    assert covered == rejected, "只有驳回题仍在缺件表（已签核 28 题 0 缺件）"
    modelRows = [row for row in rows if row["gap_code"] == "MODEL_REF_UNBOUND"]
    assert len(modelRows) == 12, "驳回 12 题未绑模型版本"
    rosterRows = [json.loads(line) for line in ROSTER_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    candidates = [row for row in rosterRows if str(row.get("case_id", "")).startswith("CAND-")]
    assert len(candidates) == 260
