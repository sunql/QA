"""V1.5.2 INT-03 **合同事实题**运行样本（``FUSION-013`` / ``FUSION-014``）。

## 这两题与 ``V15_SAMPLES`` 的三点根本差别

| 维度 | ``V15_SAMPLES``（采购数据题） | 本模块（合同事实题） |
|---|---|---|
| 答案来源 | **数据面聚合**（真实 PG 只读查询） | **文档依据**（合同原件第 1 页） |
| 取数 SQL | 有 | **无**（``sql=None``） |
| 期望值来源 | 采购夹具聚合（纯 Python 推导） | **A05 检索金标**（``golden.json`` 的 ``c-001`` / ``c-002``） |

## 为什么答案增强关闭时**期望拒答**

``CHAT_DOC_CONTEXT=0``（模式 ``00`` / ``01``）⇒ 系统按设计**不注入文档依据**
⇒ 该题**本就无依据** ⇒ 正确的系统行为是**拒答**，而不是猜一个数。
⇒ 这两题在 ``00`` / ``01`` 模式的 ``denyModes`` 里登记。

⚠️ 这条判定同时是 **INT-03.C03 / C07 / C09** 的语义基础：
「撤权 / 关增强 ⇒ 不返回正文」，**不得**把无依据的条款值编出来。

## 期望值与锚点

- ``FUSION-013``：逾期交货扣款比例 = **0.3**（金标 ``c-001``，
  定位串 ``0.3%``，页 ``[1]``）；
- ``FUSION-014``：预付款比例 = **0.3**（金标 ``c-002``，
  定位串 ``30%作为预付款``，页 ``[1]``）。

⚠️ **这两题仍不是业务批准题**：``review_status`` 与 A04 题库同为
``candidate``、``reviewer_ref`` 为空 ⇒ **不计入正式集合、不计正式得分**
（见 :mod:`scripts.eval.fusion.approval`）。
"""

from __future__ import annotations

from typing import Any

from scripts.eval.fusion.contract_fixture import (
    CONTRACT_CLAUSES,
    CONTRACT_DOCUMENT_ID,
    ClauseFact,
)
from scripts.eval.fusion.v15_samples import FusionSample

__all__ = [
    "CONTRACT_SAMPLES",
    "CONTRACT_SAMPLE_IDS",
    "clauseByCaseId",
    "contractSampleById",
]

#: 答案增强关闭 ⇒ 该模式**期望拒答**（无依据 ⇒ 不得凭空作答）。
_DENY_MODES: tuple[str, ...] = ("00", "01")

#: 合同事实题的快照引用（语料快照，非采购夹具时点）。
_SNAPSHOT_REF = f"snapshot={CONTRACT_DOCUMENT_ID}@2026-12-14"


def _expectedRows(clause: ClauseFact) -> tuple[dict[str, Any], ...]:
    """期望行（**逐字取自 A04 题库**的 ``expected_rows`` 口径）。"""
    return (
        {
            "metric": clause.metric,
            "value": clause.value,
            "unit": clause.unit,
            "granularity": clause.granularity,
            "tolerance": 0,
        },
    )


def _buildSamples() -> tuple[FusionSample, ...]:
    samples: list[FusionSample] = []
    for clause in CONTRACT_CLAUSES:
        samples.append(
            FusionSample(
                sampleId=clause.caseId,
                question=clause.question,
                identityRef="role=purchaser;org=A",
                expectedDecision="answer",
                expectedRows=_expectedRows(clause),
                evidenceRefs=(clause.anchor,),
                sql=None,
                docRefs=(clause.anchor,),
                note=(
                    f"合同条款事实（金标 {clause.goldenCaseId}，定位串「{clause.locatorAnchor}」，"
                    f"第 {clause.page} 页）；**业务真值待确认**（争议 Q9）"
                ),
                scenario="合同条款",
                denyModes=_DENY_MODES,
                domain="采购条款",
                snapshotRef=_SNAPSHOT_REF,
                sourceKind="document",
            )
        )
    return tuple(samples)


#: 合同事实题运行样本（按登记顺序）。
CONTRACT_SAMPLES: tuple[FusionSample, ...] = _buildSamples()

#: 合同事实题题号。
CONTRACT_SAMPLE_IDS: tuple[str, ...] = tuple(
    sample.sampleId for sample in CONTRACT_SAMPLES
)


def clauseByCaseId(caseId: str) -> ClauseFact | None:
    """按题号取条款事实；不存在 ⇒ ``None``。"""
    for clause in CONTRACT_CLAUSES:
        if clause.caseId == caseId:
            return clause
    return None


def contractSampleById(sampleId: str) -> FusionSample | None:
    """按样本号取合同事实题样本；不存在 ⇒ ``None``。"""
    for sample in CONTRACT_SAMPLES:
        if sample.sampleId == sampleId:
            return sample
    return None
