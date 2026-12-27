"""V1.5.1 ONT-08 · AI 辅助本体建模 —— **纯逻辑单测**（不触库）。

覆盖的验收编号
--------------
===========  ==================================================================
C02         **缺来源** / **字段越界** / **模型返回脚本** ⇒ 标**无效**，不执行、不采纳
C03         候选**类型化**比对：真值 vs 候选 ⇒ 正确 / 遗漏 / 误判（不虚设准确率）
C06         **采纳率**分母 = 已决数；未评审候选不稀释采纳率
===========  ==================================================================

⚠️ 本文件属 ``unit/`` ⇒ **不**重算 CI 基线（unit 分片按路径 sha256 哈希切）。
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from app.domain.ontology_modeling_models import (
    CANDIDATE_STATUS_ACCEPTED,
    CANDIDATE_STATUS_INVALID,
    CANDIDATE_STATUS_MERGED,
    CANDIDATE_STATUS_MODIFIED,
    CANDIDATE_STATUS_PROPOSED,
    CANDIDATE_STATUS_REJECTED,
)
from app.services.ontology_modeling.modeling_evaluation import (
    OntologyTruthSet,
    TruthEntry,
    evaluateCandidates,
)
from app.services.ontology_modeling.modeling_prompt import (
    CandidateFormatError,
    buildModelingMessages,
    parseCandidateResponse,
)


def _candidate(
    *,
    candidateType: str = "OBJECT",
    targetKey: str = "class:PurOrder",
    status: str = CANDIDATE_STATUS_PROPOSED,
    invalidReason: str | None = None,
):
    """造一条候选（**只带必要字段** ⇒ 够评估用）。"""
    from app.domain.ontology_modeling_models import ModelingCandidate

    candidate = ModelingCandidate(
        run_id=1,
        scope_key="scope-1",
        candidate_type=candidateType,
        target_key=targetKey,
        payload={},
        reason="理由",
        source_refs=[{"kind": "table", "tableName": "T_PO"}],
        conflicts=[],
        similar_objects=[],
        status=status,
        invalid_reason=invalidReason,
    )
    return candidate


def _response(candidates: list[dict]) -> str:
    return json.dumps({"candidates": candidates}, ensure_ascii=False)


# ---------------------------------------------------------------------------
# C02 · 候选校验
# ---------------------------------------------------------------------------


def test_valid_candidate_is_parsed_with_four_part_provenance() -> None:
    """合格候选 ⇒ 四件套（来源 / 理由 / 冲突 / 相似对象）齐全。"""
    batch = parseCandidateResponse(
        _response(
            [
                {
                    "candidateType": "OBJECT",
                    "targetKey": "class:PurOrder",
                    "payload": {"className": "PurOrder", "sourceTable": "T_PO"},
                    "reason": "T_PO 是采购订单主表",
                    "sourceRefs": [
                        {"kind": "table", "sourceId": 1, "tableName": "T_PO"}
                    ],
                    "conflicts": [{"code": "X", "message": "同名类已存在"}],
                    "similarObjects": [{"objectKey": "class:PurOrderOld"}],
                    "confidence": 0.8,
                }
            ]
        )
    )
    assert len(batch.candidates) == 1
    draft = batch.candidates[0]
    assert draft.candidate_type == "OBJECT"
    assert draft.target_key == "class:PurOrder"
    assert draft.source_refs[0]["tableName"] == "T_PO"
    assert draft.conflicts[0]["code"] == "X"
    assert draft.similar_objects[0]["objectKey"] == "class:PurOrderOld"
    assert draft.confidence == pytest.approx(0.8)
    assert batch.invalid == ()


def test_candidate_without_source_is_invalid() -> None:
    """**缺来源** ⇒ 标无效（无来源不得自动采纳）。"""
    batch = parseCandidateResponse(
        _response(
            [
                {
                    "candidateType": "OBJECT",
                    "targetKey": "class:PurOrder",
                    "payload": {"className": "PurOrder"},
                    "reason": "看起来像订单表",
                    "sourceRefs": [],
                }
            ]
        )
    )
    assert batch.candidates == ()
    assert len(batch.invalid) == 1
    assert "来源" in batch.invalid[0].invalid_reason


def test_candidate_with_out_of_range_field_is_invalid() -> None:
    """**字段越界** ⇒ 标无效（不许截断凑合入库）。"""
    batch = parseCandidateResponse(
        _response(
            [
                {
                    "candidateType": "OBJECT",
                    "targetKey": "class:PurOrder",
                    "payload": {"className": "PurOrder", "unexpectedField": "x"},
                    "reason": "理由",
                    "sourceRefs": [{"kind": "table", "tableName": "T_PO"}],
                }
            ]
        )
    )
    assert batch.candidates == ()
    assert len(batch.invalid) == 1
    assert "越界" in batch.invalid[0].invalid_reason


def test_candidate_with_script_payload_is_invalid() -> None:
    """**模型返回脚本** ⇒ 标无效（绝不执行）。"""
    batch = parseCandidateResponse(
        _response(
            [
                {
                    "candidateType": "OBJECT",
                    "targetKey": "class:PurOrder",
                    "payload": {"className": "PurOrder", "description": "```sql\\nDROP TABLE x```"},
                    "reason": "理由",
                    "sourceRefs": [{"kind": "table", "tableName": "T_PO"}],
                }
            ]
        )
    )
    assert batch.candidates == ()
    assert len(batch.invalid) == 1
    assert "脚本" in batch.invalid[0].invalid_reason


def test_candidate_with_script_reason_is_invalid() -> None:
    """理由里的脚本同样作废（脚本特征不放过任何字段）。"""
    batch = parseCandidateResponse(
        _response(
            [
                {
                    "candidateType": "OBJECT",
                    "targetKey": "class:PurOrder",
                    "payload": {"className": "PurOrder"},
                    "reason": "eval(open('/etc/passwd'))",
                    "sourceRefs": [{"kind": "table", "tableName": "T_PO"}],
                }
            ]
        )
    )
    assert batch.candidates == ()
    assert len(batch.invalid) == 1


def test_unknown_candidate_type_is_invalid() -> None:
    """未知候选类型 ⇒ 标无效（类型封闭）。"""
    batch = parseCandidateResponse(
        _response(
            [
                {
                    "candidateType": "MYSTERY",
                    "targetKey": "x",
                    "payload": {},
                    "reason": "理由",
                    "sourceRefs": [{"kind": "table", "tableName": "T_PO"}],
                }
            ]
        )
    )
    assert batch.candidates == ()
    assert len(batch.invalid) == 1
    assert "候选类型" in batch.invalid[0].invalid_reason


def test_source_ref_with_unknown_key_is_invalid() -> None:
    """来源坐标带越界字段 ⇒ 标无效（来源只允许坐标）。"""
    batch = parseCandidateResponse(
        _response(
            [
                {
                    "candidateType": "OBJECT",
                    "targetKey": "class:PurOrder",
                    "payload": {"className": "PurOrder"},
                    "reason": "理由",
                    "sourceRefs": [
                        {
                            "kind": "table",
                            "tableName": "T_PO",
                            "rawContent": "受限原文",
                        }
                    ],
                }
            ]
        )
    )
    assert batch.candidates == ()
    assert len(batch.invalid) == 1
    assert "越界" in batch.invalid[0].invalid_reason


def test_non_json_response_raises_format_error() -> None:
    """整体回复不是 JSON ⇒ 整批失败（调用方据此记 FAILED + 计量不丢）。"""
    with pytest.raises(CandidateFormatError):
        parseCandidateResponse("这不是 JSON")


def test_build_messages_carries_only_identifiers() -> None:
    """提示里**只有标识**（表 / 列 / 文档 id + 版本）⇒ 无原文。"""
    facts = [
        {
            "kind": "table",
            "sourceId": 1,
            "tableName": "T_PO",
            "columns": [
                {
                    "columnName": "QTY",
                    "dataType": "NUMBER",
                    "isPrimaryKey": False,
                    "isForeignKey": False,
                }
            ],
        },
        {
            "kind": "document",
            "sourceId": 1,
            "documentId": "DOC-1",
            "version": "v1",
        },
    ]
    messages = buildModelingMessages(facts)
    assert len(messages) == 2
    assert messages[0].role == "system"
    body = messages[1].content
    assert "T_PO" in body
    assert "DOC-1" in body
    assert "受限原文" not in body


def test_prompt_enumerates_allowed_payload_keys_per_type() -> None:
    """提示里**逐类型列出 payload 白名单**（模型不知道允许哪些键 ⇒ 全判越界）。

    ⚠️ **首轮真跑教训**：v1 提示只说「只能用允许的字段」却没列出是哪些
    ⇒ 真实模型 43/43 条被判越界（本地 Qwen4-35B，2026-12-24）。
    ⇒ 白名单必须**逐字出现在提示里** ⇒ 此断言防回归。
    """
    from app.services.ontology_modeling.modeling_prompt import (
        ALLOWED_PAYLOAD_KEYS,
    )

    system = buildModelingMessages([])[0].content
    for candidateType, keys in ALLOWED_PAYLOAD_KEYS.items():
        assert f"- {candidateType}:" in system, f"提示未列出 {candidateType} 的白名单"
        for key in keys:
            assert key in system, f"提示未列出 {candidateType} 的允许键 {key}"


def test_prompt_states_target_key_convention() -> None:
    """提示里写死 ``targetKey`` 写法（与仓内统一对象键同口径）。"""
    system = buildModelingMessages([])[0].content
    assert "class:<类名>" in system
    assert "property:<类名>.<属性名>" in system
    assert "relation:<起点>#<关系类型>#<终点>" in system


def test_prompt_enumerates_allowed_relation_types() -> None:
    """RELATION 的 ``relationType`` 白名单必须进提示（与 C1 同一份 SSOT）。"""
    from app.services.knowledge.draft_semantic_relation import (
        SEMANTIC_RELATION_TYPES,
    )

    system = buildModelingMessages([])[0].content
    for relation_type in SEMANTIC_RELATION_TYPES:
        assert relation_type in system


def test_prompt_enumerates_rule_definition_contract_from_rule_model_ssot() -> None:
    """RULE 的 ``definition`` 结构必须进提示（与 B2 ``rule_model`` 同一份 SSOT）。

    ⚠️ 真实模型（v3，Qwen4-35B）把 ``definition`` 写成了自然语言句子
    （真实候选 id 22/23）⇒ 转规则草稿必然 422 ``RULE_REVIEW_DEFINITION_INVALID``
    ⇒ v4 提示必须写清：对象结构 / 行与条件键 / 运算符 / 域字段目录。
    """
    from app.services.business_rule.rule_model import (
        CONDITION_KEYS,
        FIELD_CATALOGS,
        ROW_KEYS,
        RULE_OPERATORS,
        RULE_SEVERITIES,
        TABLE_KEYS,
    )

    system = buildModelingMessages([])[0].content
    assert "payload.definition" in system
    assert "不是自然语言字符串" in system
    for key in TABLE_KEYS | ROW_KEYS | CONDITION_KEYS:
        assert key in system, f"提示未列出规则定义键 {key}"
    for operator in RULE_OPERATORS:
        assert operator in system, f"提示未列出规则运算符 {operator}"
    for severity in RULE_SEVERITIES:
        assert severity in system
    for domain, fields in FIELD_CATALOGS.items():
        assert f"domain={domain}" in system
        for fieldName in fields:
            assert fieldName in system, f"提示未列出 {domain} 域字段 {fieldName}"


def test_prompt_version_is_bumped_when_contract_changes() -> None:
    """提示契约变了 ⇒ 版本号必须变（否则数字不可追溯）。"""
    from app.services.ontology_modeling.modeling_prompt import PROMPT_VERSION

    assert PROMPT_VERSION == "ont08-modeling-v4"


# ---------------------------------------------------------------------------
# C03 / C06 · 效果基线（真值对照）
# ---------------------------------------------------------------------------


def test_evaluation_compares_against_truth_by_type() -> None:
    """**类型化**比对：真值里的条目按类型算正确 / 遗漏 / 误判。"""
    truth = OntologyTruthSet(
        version="proc-v1",
        scope_note="采购表真值",
        entries=(
            TruthEntry("OBJECT", "class:PurOrder", "采购订单"),
            TruthEntry("OBJECT", "class:PurOrderDetail", "采购订单明细"),
            TruthEntry("PROPERTY", "property:PurOrder.qty", "订购数量"),
        ),
    )
    candidates = [
        _candidate(candidateType="OBJECT", targetKey="class:PurOrder"),
        _candidate(candidateType="OBJECT", targetKey="class:PurOrderWrong"),
        _candidate(candidateType="PROPERTY", targetKey="property:PurOrder.qty"),
    ]
    metrics = evaluateCandidates(candidates, truth, elapsedMs=1234)
    objectMetrics = next(
        item for item in metrics.by_type if item.candidate_type == "OBJECT"
    )
    assert objectMetrics.recommended == 2
    assert objectMetrics.correct == 1
    assert objectMetrics.missed == 1  # PurOrderDetail 没被推荐
    assert objectMetrics.false_positive == 1  # PurOrderWrong 是误判
    assert metrics.total_recommended == 3
    assert metrics.total_correct == 2
    assert metrics.total_missed == 1
    assert metrics.total_false_positive == 1
    assert metrics.elapsed_ms == 1234


def test_evaluation_does_not_count_invalid_candidates() -> None:
    """``INVALID`` 候选**不算推荐**（否则「模型乱说」会污染分母）。"""
    truth = OntologyTruthSet(
        version="v1", entries=(TruthEntry("OBJECT", "class:PurOrder"),)
    )
    candidates = [
        _candidate(candidateType="OBJECT", targetKey="class:PurOrder"),
        _candidate(
            candidateType="OBJECT",
            targetKey="class:Bad",
            status=CANDIDATE_STATUS_INVALID,
            invalidReason="缺来源",
        ),
    ]
    metrics = evaluateCandidates(candidates, truth)
    assert metrics.total_recommended == 1
    assert metrics.total_correct == 1
    assert metrics.total_false_positive == 0


def test_adoption_rate_denominator_is_decided_only() -> None:
    """采纳率分母 = **已决数** ⇒ 未评审候选不稀释采纳率。"""
    truth = OntologyTruthSet(version="v1", entries=())
    candidates = [
        _candidate(targetKey="class:A", status=CANDIDATE_STATUS_ACCEPTED),
        _candidate(targetKey="class:B", status=CANDIDATE_STATUS_MODIFIED),
        _candidate(targetKey="class:C", status=CANDIDATE_STATUS_MERGED),
        _candidate(targetKey="class:D", status=CANDIDATE_STATUS_REJECTED),
        _candidate(targetKey="class:E", status=CANDIDATE_STATUS_PROPOSED),
    ]
    metrics = evaluateCandidates(candidates, truth)
    assert metrics.decided == 4
    assert metrics.adopted == 3
    assert metrics.adoption_rate == pytest.approx(0.75)


def test_adoption_rate_is_none_when_nothing_decided() -> None:
    """无人评审 ⇒ 采纳率**未知**（``None``）而不是 0（0 会被误读成「全被拒」）。"""
    truth = OntologyTruthSet(version="v1", entries=())
    metrics = evaluateCandidates(
        [_candidate(targetKey="class:E", status=CANDIDATE_STATUS_PROPOSED)], truth
    )
    assert metrics.decided == 0
    assert metrics.adoption_rate is None


def test_evaluation_is_reproducible() -> None:
    """同一输入 ⇒ 同一输出（数字可复算 ⇒ 不是虚设的）。"""
    truth = OntologyTruthSet(
        version="v1", entries=(TruthEntry("OBJECT", "class:PurOrder"),)
    )
    candidates = [_candidate(targetKey="class:PurOrder")]
    first = evaluateCandidates(candidates, truth, elapsedMs=10)
    second = evaluateCandidates(candidates, truth, elapsedMs=10)
    assert first.asDict() == second.asDict()
