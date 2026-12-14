"""依赖范围状态口径单测（P1-03.T02）。

与 P1-03.T01 的契约夹具 ``dependency-v1.json`` **同源**：代码里的状态词
必须与夹具的 ``statusSemantics`` / 样例 ``status`` 逐字一致，否则视为两侧
口径漂移（夹具是 SSOT，见 ``Harness/changes/2026-12-14-p103-t01-dependency-contract/``）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services.dependency_status import (
    DEPENDENCY_STATUS_COMPLETE,
    DEPENDENCY_STATUS_NARROWED,
    DEPENDENCY_STATUS_UNKNOWN,
    DEPENDENCY_STATUSES,
    deriveDependencyStatus,
)

_REPO_ROOT = Path(__file__).resolve().parents[4]
_CONTRACT_FIXTURE = (
    _REPO_ROOT
    / "Harness"
    / "changes"
    / "2026-12-14-p103-t01-dependency-contract"
    / "dependency-v1.json"
)


@pytest.fixture(scope="module")
def contract() -> dict:
    assert _CONTRACT_FIXTURE.is_file(), f"契约夹具缺失：{_CONTRACT_FIXTURE}"
    return json.loads(_CONTRACT_FIXTURE.read_text(encoding="utf-8"))


def test_status_vocabulary_matches_contract(contract: dict) -> None:
    """代码的状态词集合 == 夹具 statusSemantics 的键集合。"""
    assert set(DEPENDENCY_STATUSES) == set(contract["statusSemantics"].keys())


def test_sample_statuses_match_contract(contract: dict) -> None:
    """夹具三个样例的 status 全部是代码认识的状态词。"""
    sampleStatuses = {sample["status"] for sample in contract["samples"]}
    assert sampleStatuses == set(DEPENDENCY_STATUSES)


@pytest.mark.parametrize(
    ("recorded", "current", "expected"),
    [
        ("abc123", "abc123", DEPENDENCY_STATUS_COMPLETE),
        ("abc123", "def456", DEPENDENCY_STATUS_NARROWED),
        # 缺执行时指纹（存量行 / 无身份路径 / 无数据执行）⇒ 不可证
        (None, "abc123", DEPENDENCY_STATUS_UNKNOWN),
        ("", "abc123", DEPENDENCY_STATUS_UNKNOWN),
        # 当前范围重算不出来 ⇒ 不可证
        ("abc123", None, DEPENDENCY_STATUS_UNKNOWN),
        ("abc123", "", DEPENDENCY_STATUS_UNKNOWN),
        (None, None, DEPENDENCY_STATUS_UNKNOWN),
    ],
)
def test_derive_dependency_status(
    recorded: str | None, current: str | None, expected: str
) -> None:
    assert deriveDependencyStatus(recorded=recorded, current=current) == expected


def test_contract_samples_drive_through(contract: dict) -> None:
    """夹具三个样例经派生函数得到同样结论（complete / unknown / narrowed）。"""
    samples = {sample["name"]: sample for sample in contract["samples"]}

    complete = samples["complete"]
    assert (
        deriveDependencyStatus(
            recorded=complete["fingerprint"], current=complete["fingerprint"]
        )
        == complete["status"]
    )

    unknown = samples["unknown"]
    assert (
        deriveDependencyStatus(recorded=unknown["fingerprint"], current=None)
        == unknown["status"]
    )

    narrowed = samples["narrowed"]
    # 收窄 = 执行时指纹与当前重算值不同（夹具给的是另一条执行留下的指纹）。
    otherFingerprint = "0" * len(narrowed["fingerprint"])
    assert narrowed["fingerprint"] != otherFingerprint
    assert (
        deriveDependencyStatus(
            recorded=narrowed["fingerprint"], current=otherFingerprint
        )
        == narrowed["status"]
    )


def test_dto_pins_the_vocabulary() -> None:
    """DTO 边界的 ``Literal`` 与本模块的状态词**同一份**（拼错在构造时报错）。

    这是「状态词汇表唯一来源」在 DTO 层的落地：``ChatMessageRead.policy_status``
    用 ``Literal[...]`` 钉住三个词，而不是裸 ``str``。
    """
    from typing import Literal, get_args, get_origin

    from app.domain.schemas import ChatMessageRead

    annotation = ChatMessageRead.model_fields["policy_status"].annotation
    # ``Literal[...] | None`` ⇒ Literal 嵌在 union 里，要再拆一层
    literalArgs: set[str] = set()
    for arg in get_args(annotation):
        if isinstance(arg, str):
            literalArgs.add(arg)
        elif get_origin(arg) is Literal:
            literalArgs.update(v for v in get_args(arg) if isinstance(v, str))
    assert literalArgs == set(DEPENDENCY_STATUSES), (
        f"DTO 的状态词与 dependency_status 不一致：{literalArgs}"
    )


def test_dto_rejects_unknown_status() -> None:
    """不在词汇表内的状态词**构造时报错**（不是静默序列化出去）。"""
    import pytest
    from pydantic import ValidationError

    from app.domain.schemas import ChatMessageRead

    with pytest.raises(ValidationError):
        ChatMessageRead(id=1, role="assistant", content="x", policy_status="narrows")
