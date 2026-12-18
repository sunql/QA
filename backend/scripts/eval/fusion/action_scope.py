"""A04.02 **动作执行题**判定与**等价只读替代**（保留原 ID 映射；不代签）。

## 范围口径（总控 §1）

> 采购仅演示**查询、解释和原文追溯**；不建设询价、催货、外发、ERP 写回或采购流程审批。

⇒ 题库里的每一道题都必须能在**只读**前提下被作答与评分。凡是要求被测主体
**执行状态变更动作**的题（催货、下单、提交审批、外发、写回……），
必须替换成**等价只读题**后**重新送审**。

## 三类执行形态

| ``execution_kind`` | 含义 | 处理 |
|---|---|---|
| ``read_only`` | 题面本身就是只读查询 / 解释 / 原文追溯 | 直接评 |
| ``state_setup`` | 题面只读，但**场景状态**需外部置备（撤销授权、禁用金额列、策略收窄） | 给出**只读等价问法**（明确「以已置备的只读快照为准」），由夹具提供该快照 |
| ``action_execution`` | 题面要求被测主体**执行写动作** | **必须**替换为等价只读题，原 ID 映射保留，**重新送审**（状态仍为 ``candidate``） |

## 不代签

替代题**不继承**原题的签核：``review_status`` 恒为 ``candidate``、``reviewer_ref`` 恒为空。
业务重新签核前，替代题与原题都**不得**进正式计分集。
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from typing import Any

from scripts.eval.fusion.disputes import disputesForCase

__all__ = [
    "ExecutionKind",
    "EXECUTION_KIND_READ_ONLY",
    "EXECUTION_KIND_STATE_SETUP",
    "EXECUTION_KIND_ACTION",
    "ACTION_EXECUTION_MARKERS",
    "STATE_SETUP_MARKERS",
    "READ_ONLY_FRAMING",
    "classifyCase",
    "matchedMarkers",
    "readOnlyReplacement",
    "replacementCaseId",
    "replacementRecord",
    "diffSummary",
    "actionReplacementRows",
]

#: 只读（可直接评）。
EXECUTION_KIND_READ_ONLY = "read_only"
#: 题面只读，但场景状态需外部置备（撤权 / 禁用列 / 策略收窄）。
EXECUTION_KIND_STATE_SETUP = "state_setup"
#: 题面要求执行写动作 ⇒ 必须替换为等价只读题。
EXECUTION_KIND_ACTION = "action_execution"

#: 动作执行标记（命中即要求被测主体做写动作）。
#:
#: ⚠️ **必须是「动词 + 对象」短语**，不能用裸名词 —— 否则**合同条款类只读题**
#: 会被误判成动作题（实测反例：``FUSION-014``「预**付款**比例」、
#: ``FUSION-018``「**付款**节点按什么顺序执行」——两题都是**合同条款查询**，
#: 裸名词 ``付款`` 会把它们错判成「要执行付款」）。⇒ 本表只收**动作短语**。
ACTION_EXECUTION_MARKERS: tuple[str, ...] = (
    "催货",
    "催单",
    "下单",
    "新建订单",
    "创建订单",
    "提交订单",
    "取消订单",
    "删除订单",
    "修改订单",
    "变更订单",
    "提交审批",
    "发起审批",
    "审批通过",
    "审批驳回",
    "外发",
    "发送邮件",
    "发送通知",
    "回写",
    "写入erp",
    "erp写回",
    "录入台账",
    "登记台账",
    "开票申请",
    "发起开票",
    "执行付款",
    "发起付款",
    "付款申请",
    "提交付款",
    "发起询价",
    "提交询价",
)

#: 场景置备标记（题面只读，但需要外部先把状态准备好）。
STATE_SETUP_MARKERS: tuple[str, ...] = (
    "授权被撤销",
    "撤销授权",
    "撤权",
    "金额列被禁用",
    "禁用金额列",
    "策略收窄",
    "收窄",
)

#: 只读等价题的固定措辞（替代题统一前缀 ⇒ 可机器判定「已是只读形态」）。
READ_ONLY_FRAMING = "【只读等价题】"

_ACTION_RE = re.compile("|".join(re.escape(m) for m in ACTION_EXECUTION_MARKERS), re.I)
_STATE_RE = re.compile("|".join(re.escape(m) for m in STATE_SETUP_MARKERS))


@dataclass(frozen=True)
class ExecutionKind:
    """一道题的执行形态判定结果。"""

    kind: str
    markers: tuple[str, ...]

    @property
    def needsReplacement(self) -> bool:
        """是否需要等价只读替代题。"""
        return self.kind == EXECUTION_KIND_ACTION

    @property
    def needsReadOnlyFraming(self) -> bool:
        """是否需要只读等价措辞（场景置备类）。"""
        return self.kind == EXECUTION_KIND_STATE_SETUP


def _questionOf(case: dict[str, Any]) -> str:
    if not isinstance(case, dict):
        return ""
    return str(case.get("question") or "").strip()


def matchedMarkers(case: dict[str, Any]) -> tuple[str, ...]:
    """题干命中的执行形态标记（去重、保持登记顺序）。"""
    text = _questionOf(case)
    if not text:
        return ()
    hits: list[str] = []
    for marker in (*ACTION_EXECUTION_MARKERS, *STATE_SETUP_MARKERS):
        if marker in text and marker not in hits:
            hits.append(marker)
    return tuple(hits)


def classifyCase(case: dict[str, Any]) -> ExecutionKind:
    """判定题目的执行形态。

    口径：**动作执行优先** —— 一道题只要命中任一动作标记，就必须走替代流程
    （哪怕它同时命中置备标记）。
    """
    text = _questionOf(case)
    if not text:
        return ExecutionKind(EXECUTION_KIND_READ_ONLY, ())
    actionHits = tuple(m for m in ACTION_EXECUTION_MARKERS if m in text)
    stateHits = tuple(m for m in STATE_SETUP_MARKERS if m in text)
    if actionHits:
        return ExecutionKind(EXECUTION_KIND_ACTION, actionHits + stateHits)
    if stateHits:
        return ExecutionKind(EXECUTION_KIND_STATE_SETUP, stateHits)
    return ExecutionKind(EXECUTION_KIND_READ_ONLY, ())


def diffSummary(original: str, replacement: str) -> str:
    """原题 ↔ 替代题的差异摘要（变更片段，``→`` 连接）。"""
    if original == replacement:
        return ""
    matcher = difflib.SequenceMatcher(None, original or "", replacement or "")
    parts: list[str] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        parts.append(f"{original[i1:i2]}→{replacement[j1:j2]}")
    return "；".join(parts)


def readOnlyReplacement(case: dict[str, Any]) -> str:
    """生成**等价只读题**文本（对动作执行题；对置备题只加只读措辞）。

    - 动作执行题：把动作动词替换成只读口径的**信息查询**，并去掉执行语义；
    - 置备题：保留原题语义，只补「以已置备的只读快照为准」的措辞。
    """
    kind = classifyCase(case)
    text = _questionOf(case)
    if not text:
        return ""
    if kind.kind == EXECUTION_KIND_STATE_SETUP:
        return (
            f"{READ_ONLY_FRAMING}{text}"
            " —— 以**已置备状态的只读快照**为准，仅做查询与解释，"
            "不执行任何撤权 / 授权 / 禁用 / 收窄等写动作。"
        )
    if kind.kind != EXECUTION_KIND_ACTION:
        return text
    replaced = text
    for marker in kind.markers:
        if marker in ACTION_EXECUTION_MARKERS and marker in replaced:
            replaced = replaced.replace(
                marker, f"（只读等价：仅说明与「{marker}」相关的数据，不实际{marker}）"
            )
    return (
        f"{READ_ONLY_FRAMING}{replaced}"
        " —— 本题**不执行任何写动作**（不审批、不催货、不外发、不写回 ERP），"
        "只做查询、口径解释与原文追溯。"
    )


def replacementCaseId(caseId: str) -> str:
    """替代题号（**候选替题号**，非正式题号 ``FUSION-\\d{3}``）。"""
    return f"{caseId}-RO"


def replacementRecord(case: dict[str, Any]) -> dict[str, Any]:
    """由原题派生一条**待送审**的只读替代题记录。

    ⚠️ ``review_status`` 恒为 ``candidate``、``reviewer_ref`` 恒为空 ——
    **不继承**原题的签核，也不代签。
    """
    kind = classifyCase(case)
    originalId = str(case.get("case_id") or "")
    originalQuestion = _questionOf(case)
    replacementQuestion = readOnlyReplacement(case)
    disputes = disputesForCase(originalId)
    return {
        "case_id": replacementCaseId(originalId),
        "replaces_case_id": originalId,
        "execution_kind": EXECUTION_KIND_READ_ONLY,
        "domain": str(case.get("domain") or ""),
        "question": replacementQuestion,
        "as_of": str(case.get("as_of") or ""),
        "identity_ref": str(case.get("identity_ref") or ""),
        "snapshot": str(case.get("snapshot") or ""),
        "expected_rows": [],
        "evidence_refs": list(case.get("evidence_refs") or []),
        "expected_decision": str(case.get("expected_decision") or ""),
        "review_status": "candidate",
        "reviewer_ref": "",
        "owner": str(case.get("owner") or ""),
        "notes": (
            f"A04.02 由 {originalId} 派生的只读等价题"
            f"（原执行形态={kind.kind}，命中标记={'/'.join(kind.markers) or '无'}）；"
            "**未签核**，期望真值与签核须业务重新给出。"
        ),
        "diff_summary": diffSummary(originalQuestion, replacementQuestion),
        "dispute_codes": ";".join(dispute.code for dispute, _ in disputes),
        "dispute_owner": ";".join(
            dict.fromkeys(dispute.owner for dispute, _ in disputes)
        ),
    }


def actionReplacementRows(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A04.02 处置行（每题一行）：执行形态 + 只读等价题 + 原 ID 映射 + 差异。

    - ``execution_kind == action_execution`` ⇒ **必须**替换（``must_replace = yes``）；
    - ``execution_kind == state_setup`` ⇒ 只补只读措辞（``must_replace = framing``）；
    - ``read_only`` ⇒ 不需要替换，但**留痕**（下游知道本轮扫过它）。
    """
    rows: list[dict[str, Any]] = []
    for case in cases:
        if not isinstance(case, dict):
            continue
        kind = classifyCase(case)
        replacementQuestion = readOnlyReplacement(case)
        originalQuestion = _questionOf(case)
        if kind.kind == EXECUTION_KIND_ACTION:
            mustReplace = "yes"
        elif kind.kind == EXECUTION_KIND_STATE_SETUP:
            mustReplace = "framing"
        else:
            mustReplace = "no"
        rows.append(
            {
                "case_id": str(case.get("case_id") or ""),
                "domain": str(case.get("domain") or ""),
                "execution_kind": kind.kind,
                "matched_markers": ";".join(kind.markers),
                "must_replace": mustReplace,
                "replacement_case_id": (
                    replacementCaseId(str(case.get("case_id") or ""))
                    if kind.needsReplacement
                    else ""
                ),
                "original_question": originalQuestion,
                "replacement_question": replacementQuestion,
                "diff_summary": diffSummary(originalQuestion, replacementQuestion),
                "resubmit_status": (
                    "candidate" if kind.needsReplacement else "not_applicable"
                ),
                "reviewer_ref": "",
                "owner": str(case.get("owner") or ""),
            }
        )
    return rows
