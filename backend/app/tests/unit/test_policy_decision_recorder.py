"""P1-03.T01：依赖快照契约的单元测试。

覆盖：
1. 记录器三原语（record / peek / clear）；
2. ``dependency-v1.json`` 契约夹具的形状与三样例语义（完整/未知/收窄）；
3. SessionMessage 三个快照列的可空契约（未知 = NULL）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.domain.models import SessionMessage
from app.services.policy_decision_recorder import (
    PolicyDecisionSnapshot,
    clearPolicyDecision,
    peekPolicyDecision,
    peekStepDecision,
    peekStepDecisions,
    recordPolicyDecision,
    stepDependencyScope,
)

CONTRACT_PATH = (
    Path(__file__).resolve().parents[4]
    / "Harness"
    / "changes"
    / "2026-12-14-p103-t01-dependency-contract"
    / "dependency-v1.json"
)


@pytest.fixture(autouse=True)
def _cleanRecorder() -> None:
    clearPolicyDecision()
    yield
    clearPolicyDecision()


def test_record_peek_roundtrip() -> None:
    assert peekPolicyDecision() is None

    snapshot = PolicyDecisionSnapshot(
        datasourceId=1,
        fingerprint="ab12cd34ef567890",
        assets=frozenset({"v1:UNKNOWN:THBI:PURCHASE:ORDER_DETAIL"}),
    )
    recordPolicyDecision(snapshot)

    assert peekPolicyDecision() == snapshot


def test_record_overwrites_previous() -> None:
    recordPolicyDecision(
        PolicyDecisionSnapshot(datasourceId=1, fingerprint="aaaa")
    )
    recordPolicyDecision(
        PolicyDecisionSnapshot(datasourceId=2, fingerprint="bbbb")
    )
    assert peekPolicyDecision() is not None
    assert peekPolicyDecision().fingerprint == "bbbb"


def test_clear_resets_to_unknown() -> None:
    recordPolicyDecision(
        PolicyDecisionSnapshot(datasourceId=1, fingerprint="aaaa")
    )
    clearPolicyDecision()
    assert peekPolicyDecision() is None


def test_contract_fixture_has_three_samples_with_status_semantics() -> None:
    """契约夹具（P1-03.T01 交付物）：三样例 = 完整 / 未知 / 收窄。"""
    contract = json.loads(CONTRACT_PATH.read_text())

    assert contract["contract"] == "dependency-v1"
    statuses = {s["name"]: s for s in contract["samples"]}
    assert set(statuses) == {"complete", "unknown", "narrowed"}

    # complete：指纹与版本齐备
    complete = statuses["complete"]
    assert complete["fingerprint"] and complete["policyVersion"]
    assert complete["assets"], "完整样例必须带资产键"
    assert complete["status"] == "complete"

    # unknown：三列全 NULL（存量/无身份/无数据执行）——消息行落库即三列 NULL
    unknown = statuses["unknown"]
    assert unknown["fingerprint"] is None
    assert unknown["policyVersion"] is None
    assert unknown["assets"] is None
    assert unknown["status"] == "unknown"
    assert unknown["unknownCauses"], "未知语义必须列举成因"

    # narrowed：消费侧派生——资产仍在授权内但指纹变了
    narrowed = statuses["narrowed"]
    assert narrowed["maskedColumns"], "收窄样例必须体现脱敏"
    assert narrowed["rowPredicates"], "收窄样例必须体现行谓词"
    assert narrowed["status"] == "narrowed"


def test_session_message_snapshot_columns_default_null() -> None:
    """未知语义的落库形态：三列**默认 NULL**（不传即未知）。"""
    msg = SessionMessage(
        session_id="s", role="assistant", content="x"
    )
    assert msg.policy_fingerprint is None
    assert msg.policy_version is None
    assert msg.policy_assets is None


def test_session_message_accepts_snapshot_columns() -> None:
    msg = SessionMessage(
        session_id="s",
        role="assistant",
        content="x",
        policy_fingerprint="3f9a1c2d4e5b6071",
        policy_version=42,
        policy_assets=["v1:UNKNOWN:THBI:PURCHASE:ORDER_DETAIL"],
    )
    assert msg.policy_fingerprint == "3f9a1c2d4e5b6071"
    assert msg.policy_version == 42
    assert msg.policy_assets == ["v1:UNKNOWN:THBI:PURCHASE:ORDER_DETAIL"]


# ---------------------------------------------------------------------------
# P1-03 V1.2：逐步依赖记录（stepDependencyScope）
# ---------------------------------------------------------------------------


def test_two_steps_keep_distinct_snapshots() -> None:
    first = PolicyDecisionSnapshot(datasourceId=1, fingerprint="aaa1", assets=frozenset({"A"}))
    second = PolicyDecisionSnapshot(datasourceId=1, fingerprint="bbb2", assets=frozenset({"B"}))
    with stepDependencyScope("step-a"):
        recordPolicyDecision(first)
    with stepDependencyScope("step-b"):
        recordPolicyDecision(second)

    assert peekStepDecision("step-a") == first
    assert peekStepDecision("step-b") == second
    assert peekStepDecisions() == {"step-a": first, "step-b": second}
    # last 仍为最后一次（旧三列兼容）
    assert peekPolicyDecision() == second


def test_same_step_retry_replaces_only_that_step() -> None:
    old = PolicyDecisionSnapshot(datasourceId=1, fingerprint="old1")
    new = PolicyDecisionSnapshot(datasourceId=1, fingerprint="new2")
    other = PolicyDecisionSnapshot(datasourceId=1, fingerprint="oth3")
    with stepDependencyScope("step-a"):
        recordPolicyDecision(old)
    with stepDependencyScope("step-b"):
        recordPolicyDecision(other)
    with stepDependencyScope("step-a"):
        recordPolicyDecision(new)

    decisions = peekStepDecisions()
    assert decisions == {"step-b": other, "step-a": new}
    assert len(decisions) == 2, "同一步重试只留一份有效依赖"


def test_clear_resets_scope_and_step_snapshots() -> None:
    with stepDependencyScope("step-a"):
        recordPolicyDecision(PolicyDecisionSnapshot(datasourceId=1, fingerprint="aaa1"))
    clearPolicyDecision()
    assert peekStepDecisions() == {}
    assert peekStepDecision("step-a") is None
    assert peekPolicyDecision() is None
