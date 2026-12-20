"""M5-1 询价草稿数据面单元守卫（真实 PG）。

判据要点（设计 §M5-1 + DoD）：
1. **幂等（DoD 3）**：同 Idempotency-Key + 同 payload ⇒ 返回**同一** rfqDraftId；
   同 key 异 payload ⇒ **409**（ConflictError）；
2. **状态机（D-4）**：DRAFT→VALIDATING→PENDING_APPROVAL 合法；
   READY_TO_SEND ⇒ 无出口（SENDING 在 M5 不可达）⇒ 尝试推进 ⇒ 拒绝；
   REJECTED/CANCELLED 终态 ⇒ 不可再迁；
3. **validate**：必填/供应商存在性（entity_mapping）不通过 ⇒ NEEDS_CORRECTION；
   通过 ⇒ 回 DRAFT（提交审批在 M5-2）；
4. 版本乐观锁：version 不符 ⇒ 409。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.domain.enums import MatchRule, SourceSystem
from app.domain.exceptions import ConflictError
from app.domain.schemas import EntityMappingCreate
from app.services.entity_mapping_service import EntityMappingService
from app.services.procurement_rfq_service import (
    ProcurementRfqService,
    computePayloadHash,
)


def _payload(suppliers: list[int] | None = None) -> dict:
    return {
        "supplierKeys": suppliers or [900001],
        "lineItems": [
            {"materialKey": 500001, "quantity": 100, "unit": "TON",
             "deliveryDate": "2026-12-05"}
        ],
    }


def _createArgs(*, suppliers: list[int] | None = None, **extra) -> dict:
    """构造 createDraft 参数；suppliers 覆盖进 payload（不是顶层 kwarg）。

    deadline 用**相对未来**（now + 30 天）：此前硬编码 `2026-12-20 09:00 UTC`，
    到点后 `_validationProblems` 判 `deadline 已过期` ⇒ 15 条用例集体转红（时间炸弹）。
    """
    payload = _payload(suppliers)
    return {
        "request_id": extra.pop("request_id", "PR-2026-0031"),
        "deadline": extra.pop(
            "deadline", datetime.now(UTC) + timedelta(days=30)
        ),
        "payload": extra.pop("payload", payload),
        "notes": extra.pop("notes", "请按附件技术要求报价"),
        **extra,
    }


def _hash(payload: dict) -> str:
    return computePayloadHash(payload)


async def _seedSupplier(dbSession) -> None:
    await EntityMappingService().createMapping(
        dbSession,
        EntityMappingCreate(
            entity_type="SUPPLIER",
            enterprise_key=900001,
            enterprise_code="SUP001",
            source_system=SourceSystem.ERP,
            source_key="ERP-900001",
            source_code="ERP-SUP001",
            match_rule=MatchRule.MDM_MASTER,
            name="泰鸿钢铁",
        ),
        actor=SimpleNamespaceActor(),  # type: ignore[arg-type]
    )


class SimpleNamespaceActor:
    userId = "m5-1-test"
    departments: tuple = ()


# ── 1. 创建 + 幂等（DoD 3）────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_create_returns_draft_with_idempotent_key(dbSession) -> None:
    svc = ProcurementRfqService()
    args = _createArgs()
    d1 = await svc.createDraft(dbSession, **args, idempotencyKey="idem-1", actor="m5-1-test")
    assert d1.status == "DRAFT"
    assert d1.payload_hash == _hash(args["payload"])
    assert d1.version == 1
    assert d1.created_by == "m5-1-test"


@pytest.mark.asyncio
async def test_same_key_same_payload_returns_same_draft(dbSession) -> None:
    svc = ProcurementRfqService()
    args = _createArgs()
    d1 = await svc.createDraft(dbSession, **args, idempotencyKey="idem-2", actor="a")
    d2 = await svc.createDraft(dbSession, **args, idempotencyKey="idem-2", actor="a")
    assert d1.rfq_draft_id == d2.rfq_draft_id, (
        "同 key + 同 payload ⇒ 返回同一草稿（DoD 3）"
    )


@pytest.mark.asyncio
async def test_same_key_different_payload_conflicts(dbSession) -> None:
    svc = ProcurementRfqService()
    await svc.createDraft(
        dbSession, **_createArgs(), idempotencyKey="idem-3", actor="a"
    )
    with pytest.raises(ConflictError):
        await svc.createDraft(
            dbSession,
            **_createArgs(suppliers=[900002]),
            idempotencyKey="idem-3",
            actor="a",
        )


# ── 2. 状态机（D-4）────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_validate_pass_stays_validating(dbSession) -> None:
    await _seedSupplier(dbSession)
    svc = ProcurementRfqService()
    d = await svc.createDraft(
        dbSession, **_createArgs(), idempotencyKey="idem-4", actor="a"
    )
    result = await svc.validateDraft(dbSession, d.rfq_draft_id, actor="a")
    assert result.status == "VALIDATING", (
        "校验通过 ⇒ 驻留 VALIDATING（「已通过、待提交」，M5-2 submit 从此态进）"
    )
    assert result.version == 2, "validate 落版本推进（可追溯）"


@pytest.mark.asyncio
async def test_validate_unknown_supplier_goes_needs_correction(dbSession) -> None:
    svc = ProcurementRfqService()
    payload = _payload(suppliers=[999999])  # 未 seed ⇒ 不存在
    d = await svc.createDraft(
        dbSession, **_createArgs(payload=payload), idempotencyKey="idem-5", actor="a"
    )
    result = await svc.validateDraft(dbSession, d.rfq_draft_id, actor="a")
    assert result.status == "NEEDS_CORRECTION"


@pytest.mark.asyncio
async def test_ready_to_send_outbound_is_gated_not_open(dbSession) -> None:
    """D-4 负向用例（**M6-1 更新**）：SENDING 出口存在，但**不可跳过发送前置**。

    D-4 的原始约束是「状态机无 SENDING 出口」；M6-1 接入 ERP/SRM 命令端口后
    允许 READY_TO_SEND→SENDING ⇒ 约束**下沉**为发送前置三条：
    ①已审批（状态必须 READY_TO_SEND）②二次确认 ③幂等键
    （另：发送需审批角色）。本用例钉住「跳不过去」：
    - DRAFT 不能直接进 SENDING（未审批）；
    - READY_TO_SEND 不能直接进 SENT（必须经 SENDING ⇒ 经端口）。
    """
    from app.services.procurement_rfq_state_machine import (
        allowedRfqTransitions,
        assertRfqTransition,
    )

    assert "SENDING" in allowedRfqTransitions("READY_TO_SEND"), "M6-1：允许进入 SENDING"
    with pytest.raises(ValueError):
        assertRfqTransition("DRAFT", "SENDING"), "未审批不得发送"
    with pytest.raises(ValueError):
        assertRfqTransition("READY_TO_SEND", "SENT"), "必须经 SENDING（经端口）"


@pytest.mark.asyncio
async def test_terminal_states_are_immutable() -> None:
    from app.services.procurement_rfq_state_machine import assertRfqTransition

    for terminal in ("REJECTED", "CANCELLED", "CLOSED"):
        with pytest.raises(ValueError):
            assertRfqTransition(terminal, "DRAFT")


# ── 3. 版本乐观锁 ─────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_transition_with_stale_version_conflicts(dbSession) -> None:
    await _seedSupplier(dbSession)
    svc = ProcurementRfqService()
    d = await svc.createDraft(
        dbSession, **_createArgs(), idempotencyKey="idem-6", actor="a"
    )
    with pytest.raises(ConflictError):
        await svc.validateDraft(
            dbSession, d.rfq_draft_id, actor="a", expectedVersion=99
        )


# ── M5-2：审批闭环（submit/approve/reject + 决策留痕）──────────────────────


@pytest.mark.asyncio
async def test_submit_approval_requires_validated_draft(dbSession) -> None:
    """未 validate 的 DRAFT 直接 submit ⇒ 409（先校验再审批）。"""
    svc = ProcurementRfqService()
    d = await svc.createDraft(
        dbSession, **_createArgs(), idempotencyKey="idem-m5-2a", actor="creator"
    )
    with pytest.raises(ConflictError):
        await svc.submitForApproval(dbSession, d.rfq_draft_id, actor="creator")
    assert d.status == "DRAFT"


@pytest.mark.asyncio
async def test_submit_after_validate_enters_pending_approval(dbSession) -> None:
    await _seedSupplier(dbSession)
    svc = ProcurementRfqService()
    d = await svc.createDraft(
        dbSession, **_createArgs(), idempotencyKey="idem-m5-2b", actor="creator"
    )
    await svc.validateDraft(dbSession, d.rfq_draft_id, actor="creator")
    result = await svc.submitForApproval(dbSession, d.rfq_draft_id, actor="creator")
    assert result.status == "PENDING_APPROVAL"
    decisions = await svc.listDecisions(dbSession, d.rfq_draft_id)
    assert [x.decision for x in decisions] == ["SUBMIT"]
    assert decisions[0].actor == "creator", "DoD 4：审批链留痕（谁/何时/动作）"


@pytest.mark.asyncio
async def test_submit_is_idempotent_in_pending_state(dbSession) -> None:
    await _seedSupplier(dbSession)
    svc = ProcurementRfqService()
    d = await svc.createDraft(
        dbSession, **_createArgs(), idempotencyKey="idem-m5-2c", actor="creator"
    )
    await svc.validateDraft(dbSession, d.rfq_draft_id, actor="creator")
    r1 = await svc.submitForApproval(dbSession, d.rfq_draft_id, actor="creator")
    r2 = await svc.submitForApproval(dbSession, d.rfq_draft_id, actor="creator")
    assert r1.rfq_draft_id == r2.rfq_draft_id and r1.status == "PENDING_APPROVAL"


@pytest.mark.asyncio
async def test_approve_moves_to_ready_to_send_and_records(dbSession) -> None:
    await _seedSupplier(dbSession)
    svc = ProcurementRfqService()
    d = await svc.createDraft(
        dbSession, **_createArgs(), idempotencyKey="idem-m5-2d", actor="creator"
    )
    await svc.validateDraft(dbSession, d.rfq_draft_id, actor="creator")
    await svc.submitForApproval(dbSession, d.rfq_draft_id, actor="creator")

    result = await svc.decideApproval(
        dbSession, d.rfq_draft_id, decision="APPROVE",
        actor="approver-1", note="供应商已核验", roles=("admin",),
    )
    assert result.status == "READY_TO_SEND"
    decisions = await svc.listDecisions(dbSession, d.rfq_draft_id)
    assert [x.decision for x in decisions] == ["SUBMIT", "APPROVE"]
    assert decisions[-1].note == "供应商已核验"


@pytest.mark.asyncio
async def test_reject_moves_to_rejected(dbSession) -> None:
    await _seedSupplier(dbSession)
    svc = ProcurementRfqService()
    d = await svc.createDraft(
        dbSession, **_createArgs(), idempotencyKey="idem-m5-2e", actor="creator"
    )
    await svc.validateDraft(dbSession, d.rfq_draft_id, actor="creator")
    await svc.submitForApproval(dbSession, d.rfq_draft_id, actor="creator")
    result = await svc.decideApproval(
        dbSession, d.rfq_draft_id, decision="REJECT",
        actor="approver-1", roles=("procurement-approver",),
    )
    assert result.status == "REJECTED"


@pytest.mark.asyncio
async def test_self_approval_forbidden(dbSession) -> None:
    """自批禁止：决策人 = 提交人 ⇒ 409。"""
    await _seedSupplier(dbSession)
    svc = ProcurementRfqService()
    d = await svc.createDraft(
        dbSession, **_createArgs(), idempotencyKey="idem-m5-2f", actor="creator"
    )
    await svc.validateDraft(dbSession, d.rfq_draft_id, actor="creator")
    await svc.submitForApproval(dbSession, d.rfq_draft_id, actor="creator")
    with pytest.raises(ConflictError):
        await svc.decideApproval(
            dbSession, d.rfq_draft_id, decision="APPROVE",
            actor="creator", roles=("admin",),
        )


@pytest.mark.asyncio
async def test_double_decision_conflicts(dbSession) -> None:
    """已终态（REJECTED）⇒ 再决策 409（状态机 fail-closed）。"""
    await _seedSupplier(dbSession)
    svc = ProcurementRfqService()
    d = await svc.createDraft(
        dbSession, **_createArgs(), idempotencyKey="idem-m5-2g", actor="creator"
    )
    await svc.validateDraft(dbSession, d.rfq_draft_id, actor="creator")
    await svc.submitForApproval(dbSession, d.rfq_draft_id, actor="creator")
    await svc.decideApproval(dbSession, d.rfq_draft_id, decision="REJECT", actor="ap", roles=("admin",))
    with pytest.raises(ConflictError):
        await svc.decideApproval(
            dbSession, d.rfq_draft_id, decision="APPROVE",
            actor="ap2", roles=("admin",),
        )


# ── M5-4：outbox 事件 + 消费者 + 角色闭环（DoD 6）─────────────────────────


@pytest.mark.asyncio
async def test_approval_decision_writes_outbox_event(dbSession) -> None:
    from app.domain.workflow_models import WorkflowOutbox

    await _seedSupplier(dbSession)
    svc = ProcurementRfqService()
    d = await svc.createDraft(
        dbSession, **_createArgs(), idempotencyKey="idem-m5-4a", actor="creator"
    )
    await svc.validateDraft(dbSession, d.rfq_draft_id, actor="creator")
    await svc.submitForApproval(dbSession, d.rfq_draft_id, actor="creator")
    await svc.decideApproval(
        dbSession, d.rfq_draft_id, decision="APPROVE",
        actor="ap", roles=("admin",),
    )
    events = (
        await dbSession.execute(
            select(WorkflowOutbox).where(
                WorkflowOutbox.event_type == "rfq.decision"
            )
        )
    ).scalars().all()
    assert len(events) == 2, "SUBMIT + APPROVE 各写一条（决策事件全量入 outbox）"

    payload = events[-1].payload
    assert payload["decision"] == "APPROVE"
    assert payload["rfqDraftId"] == str(d.rfq_draft_id)


@pytest.mark.asyncio
async def test_outbox_consumer_processes_and_is_idempotent(dbSession) -> None:
    """DoD 6：消费者按事件标识幂等——重复轮询不产生二次效果。"""
    from app.services.procurement_rfq_outbox_consumer import pollRfqOutboxOnce

    await _seedSupplier(dbSession)
    svc = ProcurementRfqService()
    d = await svc.createDraft(
        dbSession, **_createArgs(), idempotencyKey="idem-m5-4b", actor="creator"
    )
    await svc.validateDraft(dbSession, d.rfq_draft_id, actor="creator")
    await svc.submitForApproval(dbSession, d.rfq_draft_id, actor="creator")

    processed1 = await pollRfqOutboxOnce(dbSession, workerId="w1")
    assert processed1 >= 1, "首轮：SUBMIT 事件被消费"
    processed2 = await pollRfqOutboxOnce(dbSession, workerId="w2")
    assert processed2 == 0, "第二轮：已处理事件不得重复消费（event 幂等）"


@pytest.mark.asyncio
async def test_decide_approval_requires_role(dbSession) -> None:
    """角色闭环：无 admin/procurement-approver 角色 ⇒ PermissionDeniedError。"""
    from app.domain.exceptions import PermissionDeniedError

    await _seedSupplier(dbSession)
    svc = ProcurementRfqService()
    d = await svc.createDraft(
        dbSession, **_createArgs(), idempotencyKey="idem-m5-4c", actor="creator"
    )
    await svc.validateDraft(dbSession, d.rfq_draft_id, actor="creator")
    await svc.submitForApproval(
        dbSession, d.rfq_draft_id, actor="creator", roles=("procurement",)
    )
    with pytest.raises(PermissionDeniedError):
        await svc.decideApproval(
            dbSession, d.rfq_draft_id, decision="APPROVE",
            actor="ap", roles=("procurement",),
        )
    # admin 角色 ⇒ 放行
    result = await svc.decideApproval(
        dbSession, d.rfq_draft_id, decision="APPROVE",
        actor="ap", roles=("admin",),
    )
    assert result.status == "READY_TO_SEND"


# ── M6-1：发送（ERP/SRM 命令端口）─────────────────────────────────────────


@pytest.mark.asyncio
async def test_send_requires_ready_to_send_state(dbSession) -> None:
    """未审批 ⇒ 不可发送（DoD 2 在发送路径同样成立）。"""
    from app.domain.exceptions import ConflictError
    from app.services.procurement_rfq_service import ProcurementRfqService

    svc = ProcurementRfqService()
    d = await svc.createDraft(
        dbSession, **_createArgs(), idempotencyKey="idem-m6-1a", actor="creator"
    )
    with pytest.raises(ConflictError):
        await svc.sendRfq(
            dbSession, d.rfq_draft_id, actor="creator",
            idempotencyKey="send-1", confirm=True, roles=("procurement-approver",),
        )


@pytest.mark.asyncio
async def test_send_requires_confirmation(dbSession) -> None:
    """二次确认闸：confirm=False ⇒ 拒绝（防误触）。"""
    from app.domain.exceptions import ValidationError
    from app.services.procurement_rfq_service import ProcurementRfqService

    await _seedSupplier(dbSession)
    svc = ProcurementRfqService()
    d = await svc.createDraft(
        dbSession, **_createArgs(), idempotencyKey="idem-m6-1b", actor="creator"
    )
    await svc.validateDraft(dbSession, d.rfq_draft_id, actor="creator")
    await svc.submitForApproval(dbSession, d.rfq_draft_id, actor="creator")
    await svc.decideApproval(
        dbSession, d.rfq_draft_id, decision="APPROVE", actor="approver",
        roles=("procurement-approver",),
    )
    with pytest.raises(ValidationError):
        await svc.sendRfq(
            dbSession, d.rfq_draft_id, actor="approver",
            idempotencyKey="send-1", confirm=False, roles=("procurement-approver",),
        )


@pytest.mark.asyncio
async def test_send_via_port_transitions_to_sent(dbSession) -> None:
    """已审批 ⇒ 经端口发送 ⇒ SENT + SEND 决策留痕 + 外部引用可追溯。"""
    from app.services.procurement_command_port import SimulatedErpSrmAdapter
    from app.services.procurement_rfq_service import ProcurementRfqService

    await _seedSupplier(dbSession)
    svc = ProcurementRfqService()
    d = await svc.createDraft(
        dbSession, **_createArgs(), idempotencyKey="idem-m6-1c", actor="creator"
    )
    await svc.validateDraft(dbSession, d.rfq_draft_id, actor="creator")
    await svc.submitForApproval(dbSession, d.rfq_draft_id, actor="creator")
    await svc.decideApproval(
        dbSession, d.rfq_draft_id, decision="APPROVE", actor="approver",
        roles=("procurement-approver",),
    )
    port = SimulatedErpSrmAdapter()
    result = await svc.sendRfq(
        dbSession, d.rfq_draft_id, actor="approver",
        idempotencyKey="send-1", confirm=True,
        roles=("procurement-approver",), port=port,
    )
    assert result.status == "SENT"
    assert port.sentKeys == ["send-1"], "端口只被调用一次"
    decisions = await svc.listDecisions(dbSession, d.rfq_draft_id)
    assert [x.decision for x in decisions] == ["SUBMIT", "APPROVE", "SEND"]


@pytest.mark.asyncio
async def test_send_requires_approver_role(dbSession) -> None:
    """发送属外部副作用 ⇒ 需审批角色（无角色 ⇒ 403 语义）。"""
    from app.domain.exceptions import PermissionDeniedError
    from app.services.procurement_rfq_service import ProcurementRfqService

    await _seedSupplier(dbSession)
    svc = ProcurementRfqService()
    d = await svc.createDraft(
        dbSession, **_createArgs(), idempotencyKey="idem-m6-1d", actor="creator"
    )
    await svc.validateDraft(dbSession, d.rfq_draft_id, actor="creator")
    await svc.submitForApproval(dbSession, d.rfq_draft_id, actor="creator")
    await svc.decideApproval(
        dbSession, d.rfq_draft_id, decision="APPROVE", actor="approver",
        roles=("procurement-approver",),
    )
    with pytest.raises(PermissionDeniedError):
        await svc.sendRfq(
            dbSession, d.rfq_draft_id, actor="plain",
            idempotencyKey="send-1", confirm=True, roles=("procurement",),
        )
