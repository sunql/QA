"""语义发布的**基线绑定**（ONT-03 · V1.4 T05）。

要解决的问题（已复现的功能缺口）
--------------------------------
审批人批准的是「**相对 V1** 的变更」；激活路径此前**不比较当前生效基线**：

    V1 ACTIVE ──┬── 提案 P1（base=V1）→ 批准 → 发布 V2（ACTIVE）
                └── 提案 P2（base=V1）→ 批准 → 发布 V3（ACTIVE）

P2 的批准依据是 V1，却把 P1 刚发布的 V2 切掉了 ⇒ **旧批准覆盖新基线**。
审批与生效不是同一件事。

本模块提供**纯判定**（零 IO）：

    decideBaseline(boundBaseReleaseId, currentActiveReleaseId) -> BaselineDecision

调用方（`semantic_release_service.activate`）负责取「当前生效基线 id」
并把结论落成一条校验项（``BASELINE_MATCH``）。

口径
----
- **未绑定基线**（``boundBaseReleaseId is None``）⇒ **不阻断**。
  手工草稿（``createDraft``，从治理表现场编译）没有审批基线，
  ``NULL`` 的语义是「本条发布没有绑定基线」，**不是**「基线校验已通过」。
- **已绑定基线但当前没有生效发布**（``currentActiveReleaseId is None``）⇒
  **阻断**：候选声称基于某一版，而那一版已不是当前生效版本 ⇒ 基线漂移。
- **已绑定基线且与当前生效发布不同** ⇒ **阻断**（提示重审）。
"""

from __future__ import annotations

from dataclasses import dataclass

from app.services.semantic_release_check_types import (
    RESULT_FAIL,
    RESULT_PASS,
    SEVERITY_ERROR,
    TARGET_RELEASE,
    PublishCheck,
)

#: 校验项编码（机器可读）。
CHECK_BASELINE_MATCH = "BASELINE_MATCH"
#: 校验项名称（中文）。
ITEM_BASELINE_MATCH = "批准基线与当前生效基线"

#: 状态（与 `ontology_impact_service` 的口径不同：这里是**基线**判定）。
BASELINE_UNBOUND = "UNBOUND"
BASELINE_MATCHED = "MATCHED"
BASELINE_DRIFTED = "DRIFTED"


@dataclass(frozen=True, slots=True)
class BaselineDecision:
    """一次基线判定的结论（不可变）。"""

    state: str
    expectedReleaseId: int | None
    currentReleaseId: int | None

    @property
    def ok(self) -> bool:
        """是否允许按当前基线继续（未绑定 ⇒ 允许，但**如实标注**）。"""
        return self.state in (BASELINE_UNBOUND, BASELINE_MATCHED)

    @property
    def blocksActivation(self) -> bool:
        return not self.ok

    def detail(self) -> str:
        if self.state == BASELINE_UNBOUND:
            return "本条发布未绑定审批基线（手工草稿路径）⇒ 不做基线一致性判定。"
        if self.state == BASELINE_MATCHED:
            return (
                f"审批基线与当前生效发布一致（release #{self.expectedReleaseId}）"
                "⇒ 基线未漂移。"
            )
        return (
            f"审批基线为 release #{self.expectedReleaseId}，"
            f"但当前生效发布是 #{self.currentReleaseId if self.currentReleaseId is not None else '（无）'}"
            "⇒ 基线已漂移，原批准不再适用，须重新评审后发布。"
        )


def decideBaseline(
    *,
    boundBaseReleaseId: int | None,
    currentActiveReleaseId: int | None,
) -> BaselineDecision:
    """判定「候选所绑定的审批基线」与「当前生效发布」是否一致（纯函数）。"""
    if boundBaseReleaseId is None:
        return BaselineDecision(
            state=BASELINE_UNBOUND,
            expectedReleaseId=None,
            currentReleaseId=currentActiveReleaseId,
        )
    if currentActiveReleaseId == boundBaseReleaseId:
        return BaselineDecision(
            state=BASELINE_MATCHED,
            expectedReleaseId=boundBaseReleaseId,
            currentReleaseId=currentActiveReleaseId,
        )
    return BaselineDecision(
        state=BASELINE_DRIFTED,
        expectedReleaseId=boundBaseReleaseId,
        currentReleaseId=currentActiveReleaseId,
    )


def baselineCheck(decision: BaselineDecision) -> PublishCheck:
    """把基线判定落成一条校验项（证据先行 ⇒ 可查）。"""
    return PublishCheck(
        code=CHECK_BASELINE_MATCH,
        item=ITEM_BASELINE_MATCH,
        severity=SEVERITY_ERROR,
        result=RESULT_PASS if decision.ok else RESULT_FAIL,
        targetType=TARGET_RELEASE,
        detail=decision.detail(),
    )
