"""Q4 第四批缺陷修复单测（D05 · ONT-08 候选 objectType 预检放行、发布才 422）。

**纯离线**（不连 DB、不调模型、不写业务数据）。

缺陷链（2027-01-01 实测）：
1. 真实建模产出 OBJECT 候选 ``payload.objectType = "ENTITY"``；
2. 接受 → 草稿（CREATE）→ 审批 → **发布 422**（manifest 枚举只收
   ``Master/Transaction/Reference/Event``）。

修复口径：**与 manifest 同源枚举**在草稿载荷校验（``validatePayload``）里
提前拦截 ⇒ 候选接受 / 草稿预检 / 发布前的变更应用三处同一份判据。
"""

from __future__ import annotations

import json

import pytest

from app.services.knowledge.draft_manifest import (
    ALLOWED_OBJECT_TYPES,
    KIND_CLASS,
    OPERATION_CREATE,
    DraftPayloadError,
    ResolvedDraftItem,
    applyDraftItemsToManifest,
    validatePayload,
)
from app.services.knowledge.draft_preflight import preflightItems
from app.services.ontology_modeling.modeling_prompt import parseCandidateResponse


def _candidate_payload(**kwargs) -> str:
    payload = {
        "candidateType": "OBJECT",
        "targetKey": "class:PurchaseOrder",
        "payload": {
            "className": "PurchaseOrder",
            "sourceTable": "T_PO",
            "objectType": kwargs.get("objectType", "ENTITY"),
        },
        "reason": "采购订单主表",
        "sourceRefs": [{"kind": "table", "sourceId": 1, "tableName": "T_PO"}],
    }
    return json.dumps({"candidates": [payload]}, ensure_ascii=False)


def test_allowed_object_types_matches_manifest_enum() -> None:
    """枚举与 ``semantic_manifest_schema`` 的 objectType 取值域同源。"""
    assert frozenset(
        {"Master", "Transaction", "Reference", "Event"}
    ) == ALLOWED_OBJECT_TYPES


def test_class_create_rejects_model_domain_object_type() -> None:
    """模型域取值（ENTITY/DIM/BIZ_HEADER…）在载荷校验即被拒（提前 422）。"""
    for value in ("ENTITY", "DIM", "BIZ_HEADER", "DIMENSION"):
        with pytest.raises(DraftPayloadError) as exc:
            validatePayload(
                KIND_CLASS,
                {"className": "PurchaseOrder", "objectType": value},
                operation=OPERATION_CREATE,
            )
        assert "objectType" in str(exc.value)


def test_class_create_accepts_manifest_enum_and_null() -> None:
    for value in ("Master", "Transaction", "Reference", "Event", None):
        validatePayload(
            KIND_CLASS,
            {"className": "PurchaseOrder", "objectType": value},
            operation=OPERATION_CREATE,
        )


def test_apply_draft_item_rejects_invalid_object_type_before_publish() -> None:
    item = ResolvedDraftItem(
        kind=KIND_CLASS,
        operation=OPERATION_CREATE,
        payload={"className": "PurchaseOrder", "objectType": "ENTITY"},
        className="PurchaseOrder",
    )
    with pytest.raises(DraftPayloadError):
        applyDraftItemsToManifest({"classes": []}, [item])


def test_modeling_parse_marks_invalid_object_type_candidate_invalid() -> None:
    """建模候选在解析阶段即标 INVALID（不进入可接受集合）。"""
    batch = parseCandidateResponse(_candidate_payload(objectType="ENTITY"))
    assert len(batch.candidates) == 0
    assert len(batch.invalid) == 1
    assert "objectType" in batch.invalid[0].invalid_reason

    ok = parseCandidateResponse(_candidate_payload(objectType="Transaction"))
    assert len(ok.candidates) == 1
    assert ok.invalid == ()


@pytest.mark.asyncio
async def test_preflight_reports_invalid_payload_for_object_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """草稿预检（零写入）对非法 objectType 给出 INVALID_PAYLOAD（预检早期拦截）。"""
    from types import SimpleNamespace

    from app.services.knowledge import draft_preflight

    async def _emptyBatch(*_args, **_kwargs):
        return SimpleNamespace(issues=())

    monkeypatch.setattr(draft_preflight, "analyzeDraftBatch", _emptyBatch)

    class _Item:
        kind = KIND_CLASS
        operation = OPERATION_CREATE
        targetId = None
        payload = {"className": "Q4PreflightOrder", "objectType": "ENTITY"}

    result = await preflightItems(None, [_Item()])  # type: ignore[arg-type]
    assert result.ok is False
    assert any(
        issue.code == "INVALID_PAYLOAD" and "objectType" in issue.message
        for issue in result.issues
    )
