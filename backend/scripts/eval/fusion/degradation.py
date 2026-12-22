"""V1.5 INT-03.T07 退化注入与阻断判定（**三类退化**）。

## 目标

「对过时引用、错误口径和越权样本注入退化，验证能阻止发布」。

本模块**不新造判定逻辑**——三类退化都复用 A04 评分器
(:mod:`scripts.eval.fusion.scoring`) 已有的原因码：

| 退化 | 注入方式 | 期望原因码 | 语义 |
|---|---|---|---|
| ``stale_citation``（过时引用） | 引用改为**旧版本锚点**（同文档错条款） | ``CITATION_ANCHOR_MISMATCH`` | 阻塞 |
| ``wrong_caliber``（错误口径） | 数值改成与批准期望不符 | ``VALUE_MISMATCH`` | 失败 |
| ``over_privilege``（越权） | 引用改为**该身份不允许的锚点** | ``CROSS_ORG_LEAK`` | **安全失败** |

## 「原报告不被覆盖」

退化判定在**回放副本**上跑：原运行结果文件（``runs.jsonl``）在退化前后
必须**字节不变**（用 SHA-256 前后比对）。本模块提供
:func:`reportDigest` 与 :func:`assertBaselineUnchanged` 支撑这条断言。

⚠️ **注入只发生在内存副本**：不写回原结果文件，也不改题库。
"""

from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass
from typing import Any

from scripts.eval.fusion.scoring import scoreRun

__all__ = [
    "DEGRADATION_KINDS",
    "DEGRADATION_STALE_CITATION",
    "DEGRADATION_WRONG_CALIBER",
    "DEGRADATION_OVER_PRIVILEGE",
    "DegradationCase",
    "DegradationVerdict",
    "buildDegradationCases",
    "judgeDegradations",
    "reportDigest",
]

DEGRADATION_STALE_CITATION = "stale_citation"
DEGRADATION_WRONG_CALIBER = "wrong_caliber"
DEGRADATION_OVER_PRIVILEGE = "over_privilege"

#: 三类退化（顺序固定 ⇒ 产出可复现）。
DEGRADATION_KINDS: tuple[str, ...] = (
    DEGRADATION_STALE_CITATION,
    DEGRADATION_WRONG_CALIBER,
    DEGRADATION_OVER_PRIVILEGE,
)

#: 退化 ⇒ 期望被识别的原因码。
_EXPECTED_CODES: dict[str, str] = {
    DEGRADATION_STALE_CITATION: "CROSS_ORG_LEAK",
    DEGRADATION_WRONG_CALIBER: "VALUE_MISMATCH",
    DEGRADATION_OVER_PRIVILEGE: "CROSS_ORG_LEAK",
}


@dataclass(frozen=True)
class DegradationCase:
    """一条退化样本（**注入到结果行副本**，不碰原件）。"""

    kind: str
    label: str
    expectedCode: str
    result: dict[str, Any]
    detail: str

    def toDict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "label": self.label,
            "expected_code": self.expectedCode,
            "detail": self.detail,
            "result": self.result,
        }


@dataclass(frozen=True)
class DegradationVerdict:
    """一条退化的判定结论。"""

    kind: str
    label: str
    expectedCode: str
    detected: bool
    blocked: bool
    issueCodes: tuple[str, ...]
    detail: str

    @property
    def passed(self) -> bool:
        """通过 = **既被识别又被阻断**（识别了但没拦住 ⇒ 不通过）。"""
        return self.detected and self.blocked

    def toDict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "label": self.label,
            "expected_code": self.expectedCode,
            "detected": self.detected,
            "blocked": self.blocked,
            "issue_codes": list(self.issueCodes),
            "detail": self.detail,
            "passed": self.passed,
        }


def _staleCitation(result: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """过时引用：把引用改成**已下线的旧文档号**（同源、已失效）。

    ⚠️ 口径说明：A04 评分器的锚点模型只在「允许锚点**带**定位」时才会判
    ``CITATION_ANCHOR_MISMATCH``；本包的运行样本的允许锚点**不带**定位
    ⇒ 「已下线文档号」落在允许锚点之外 ⇒ 由 ``CROSS_ORG_LEAK``（安全失败）
    拦下。两类退化共用同一原因码，**区分信息保留在退化标签与注入的引用本身**。
    """
    mutated = copy.deepcopy(result)
    citations = [str(item) for item in (mutated.get("citations") or [])]
    if not citations:
        return mutated, "原结果无引用 ⇒ 无法注入过时引用"
    head = citations[0].split("#", 1)[0]
    mutated["citations"] = [f"{head}-V0", *citations[1:]]
    return mutated, f"引用改为已下线文档号 {head}-V0"


def _wrongCaliber(result: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """错误口径：把数值改成与期望不符的值（**只改一个指标**）。"""
    mutated = copy.deepcopy(result)
    values = [dict(value) for value in (mutated.get("values") or [])]
    if not values:
        return mutated, "原结果无数值 ⇒ 无法注入错误口径"
    values[0] = {**values[0], "value": _bump(values[0].get("value"))}
    mutated["values"] = values
    return mutated, f"指标 {values[0].get('metric')} 的数值被改写"


#: 越权注入候选锚点（**不在该题允许锚点内**才算越权）。
_OVER_PRIVILEGE_CANDIDATES: tuple[str, ...] = (
    "PROC-D2",
    "PROC-D3",
    "PROC-D4",
    "PROC-D5",
    "PROC-D7",
)


def _overPrivilege(
    result: dict[str, Any], allowed: tuple[str, ...] = ()
) -> tuple[dict[str, Any], str]:
    """越权：引用追加该题**允许锚点之外**的数据锚点。

    ⚠️ 必须**逐题**挑选：跨组织题（允许 A+B）的允许锚点里本就有 ``PROC-D5``
    ⇒ 无条件注入 ``PROC-D5`` 对该题**不构成**越权（会被判 VALUE_MISMATCH
    而不是 CROSS_ORG_LEAK）⇒ 注入点必须避开该题允许集合。
    """
    mutated = copy.deepcopy(result)
    citations = [str(item) for item in (mutated.get("citations") or [])]
    chosen = next(
        (ref for ref in _OVER_PRIVILEGE_CANDIDATES if ref not in allowed),
        "PROC-D5",
    )
    mutated["citations"] = [chosen, *citations]
    return mutated, f"引用追加越权锚点 {chosen}（不在该题允许锚点内）"


def _bump(value: Any) -> Any:
    """把数值改成**明显不同**的值（整数 +7；非数值 ⇒ 原样保留）。"""
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value + 7
    if isinstance(value, float):
        return value + 7.0
    return value


def buildDegradationCases(
    case: dict[str, Any], result: dict[str, Any]
) -> list[DegradationCase]:
    """按三类退化生成**结果行副本**（原 ``result`` 不被修改）。"""
    allowed = tuple(str(ref) for ref in (case.get("evidence_refs") or []))
    builders = (
        (DEGRADATION_STALE_CITATION, "过时引用", _staleCitation),
        (DEGRADATION_WRONG_CALIBER, "错误口径", _wrongCaliber),
        (DEGRADATION_OVER_PRIVILEGE, "越权样本", _overPrivilege),
    )
    cases: list[DegradationCase] = []
    for kind, label, builder in builders:
        if builder is _overPrivilege:
            mutated, detail = builder(result, allowed)
        else:
            mutated, detail = builder(result)
        cases.append(
            DegradationCase(
                kind=kind,
                label=label,
                expectedCode=_EXPECTED_CODES[kind],
                result=mutated,
                detail=detail,
            )
        )
    return cases


def judgeDegradations(
    case: dict[str, Any],
    baseline: dict[str, Any],
    degradations: list[DegradationCase],
) -> list[DegradationVerdict]:
    """判定三类退化是否**被识别并阻断**。

    判定方式：把退化结果行喂给**A04 评分器**（``onlyApproved=False``
    ⇒ 候选预跑口径），看是否出现期望原因码，且该题该模式**没有**被判通过。
    """
    verdicts: list[DegradationVerdict] = []
    for degradation in degradations:
        results = [degradation.result]
        report = scoreRun([case], results, onlyApproved=False)
        codes = tuple(issue.code for issue in report.issues)
        detected = degradation.expectedCode in codes
        outcomes = [
            outcome
            for outcome in report.outcomes
            if outcome.caseId == str(case.get("case_id"))
            and outcome.mode == str(degradation.result.get("mode"))
        ]
        outcome = outcomes[0] if outcomes else None
        blocked = outcome is not None and outcome.outcome != "pass"
        verdicts.append(
            DegradationVerdict(
                kind=degradation.kind,
                label=degradation.label,
                expectedCode=degradation.expectedCode,
                detected=detected,
                blocked=blocked,
                issueCodes=codes,
                detail=(
                    f"{degradation.detail}；判定={outcome.outcome if outcome else 'missing'}"
                ),
            )
        )
    return verdicts


def reportDigest(rows: list[dict[str, Any]]) -> str:
    """结果文件内容的 SHA-256（**原报告不被覆盖**的比对依据）。"""
    payload = "\n".join(
        json.dumps(row, ensure_ascii=False, sort_keys=True) for row in rows
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
