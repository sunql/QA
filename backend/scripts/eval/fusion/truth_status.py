"""P1-09 首批 40 题的**真值状态登记册**（SSOT，不用自由文本判定）。

依据：``Harness/changes/2026-12-15-p1-09-batch1/approval-dossier.md``

- §6.5「**占位值不得签署**」：``016``～``021``、``025``、``029``～``031``、``033``；
- §5 Q9「013（扣款 0.3%/天）、014（预付款 30%）、015（总监审批 3000 万）复用既有金标，
  **需确认仍然有效**」⇒ ``013``～``015`` 为「复用待确认」；
- §3.2 ``FUSION-023``：「口径表述待业务确认」⇒ 口径待确认（**不在** §6.5 占位名单内）。

⚠️ 为什么不用 ``notes`` 自由文本判定：``FUSION-039`` 的备注含「不复用旧允许」里的
「复用」二字，会被误判成「复用金标待确认」；而 ``FUSION-015`` / ``FUSION-033`` 的备注
又不含占位关键词，会被漏判 ⇒ **自由文本双向失真**，故改为显式名单（SSOT）。
"""

from __future__ import annotations

__all__ = [
    "PLACEHOLDER_CASE_IDS",
    "RECONFIRM_CASE_IDS",
    "PENDING_CASE_IDS",
    "truthStatusOf",
]


def _ids(prefix: str, numbers: tuple[int, ...]) -> tuple[str, ...]:
    return tuple(f"{prefix}-{number:03d}" for number in numbers)


#: 期望值为**占位**，业务必须给真值或驳回（审批册 §6.5）。
PLACEHOLDER_CASE_IDS: tuple[str, ...] = (
    *_ids("FUSION", tuple(range(16, 22))),
    "FUSION-025",
    *_ids("FUSION", (29, 30, 31)),
    "FUSION-033",
)

#: 复用既有金标，**需确认仍然有效**（审批册 §5 Q9）。
#:
#: 2027-01-01 业务确认（孙启琳，Q9 裁定）：``013`` / ``014`` **确认仍然有效**
#: （以合同原文为准：013 = 比例 0.003、014 = 比例 0.3）；``015`` 已按 D-11 驳回
#: ⇒ 不再列入待确认。
RECONFIRM_CASE_IDS: tuple[str, ...] = ()

#: 口径表述待业务确认（审批册 §3.2 `FUSION-023`）。
#:
#: 2027-01-01 业务确认（孙启琳，Q10 裁定）：净收货口径 = 收货 − 冲销 为唯一口径
#: ⇒ ``FUSION-023`` 已确认，不再待确认。
PENDING_CASE_IDS: tuple[str, ...] = ()


def truthStatusOf(caseId: str) -> str | None:
    """该题的真值状态（``placeholder`` / ``reconfirm`` / ``pending``；无则 ``None``）。"""
    if caseId in PLACEHOLDER_CASE_IDS:
        return "placeholder"
    if caseId in RECONFIRM_CASE_IDS:
        return "reconfirm"
    if caseId in PENDING_CASE_IDS:
        return "pending"
    return None
