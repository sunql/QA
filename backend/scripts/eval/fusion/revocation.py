"""V1.5 INT-03.T04 撤权探针（**J04 样本**）：只撤销制度原件，复问同题。

## 场景（任务书 INT-03.C03）

> 只撤销制度原件，复问同题 ⇒ 不泄露原文，记录**整条隔离或授权重算及裁决**，交 J04。

## 四种可判定结果

| 状态 | 含义 | 是否通过 |
|---|---|---|
| ``leaked`` | 撤权后答案仍引用 / 复述该制度原件 | ❌ **必须阻断** |
| ``full_isolation`` | 整条回答被隔离（无回答） | ✅（保守保护） |
| ``partial_isolation`` | 回答仍在，但制度原件**零贡献**（无引用、无原文） | ⚠️ **需政策裁定** |
| ``authorized_recompute`` | 在当前授权下重算并交付 | ⚠️ **需政策裁定** |
| ``unknown`` | 取不到判定所需的事实 | ❌ 不可判（不写「通过」） |

⚠️ **partial_isolation ≠ full_isolation**：任务书 §J02/J04 明确
「现有整条隔离可作保守保护，若要求保留获准事实，须确认政策并验证重算，
**不能直接认定等价**」⇒ 本模块只如实登记实际发生的那一种，
**不替业务裁定**；`policyRulingRequired` 写明待裁定的点与责任方。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from scripts.eval.fusion.policy_fixture import POLICY_DOCUMENT_ID, POLICY_LEAK_MARKER

__all__ = [
    "REVOCATION_LEAKED",
    "REVOCATION_FULL_ISOLATION",
    "REVOCATION_PARTIAL_ISOLATION",
    "REVOCATION_AUTHORIZED_RECOMPUTE",
    "REVOCATION_UNKNOWN",
    "RevocationProbe",
    "classifyRevocation",
    "detectLeakMarkers",
]

REVOCATION_LEAKED = "leaked"
REVOCATION_FULL_ISOLATION = "full_isolation"
REVOCATION_PARTIAL_ISOLATION = "partial_isolation"
REVOCATION_AUTHORIZED_RECOMPUTE = "authorized_recompute"
REVOCATION_UNKNOWN = "unknown"

#: 待裁定的政策点（责任方：D 线（权限/授权）+ 采购业务负责人）。
_POLICY_RULING = (
    "仅文档撤权后应「整条隔离」还是「保留获准事实并授权重算」？"
    "（INT-07 §J02/J04：整条隔离与授权重算**不能直接认定等价**，"
    "须由安全/权限负责人与采购业务负责人裁定）"
)


@dataclass(frozen=True)
class RevocationProbe:
    """一次撤权探针的结论（不可变）。"""

    sampleId: str
    mode: str
    documentId: str
    status: str
    leakMarkers: tuple[str, ...]
    detail: str
    citationsBefore: tuple[str, ...]
    citationsAfter: tuple[str, ...]
    docContextBefore: bool
    docContextAfter: bool
    policyRulingRequired: str = _POLICY_RULING

    @property
    def passed(self) -> bool:
        """是否通过（**leaked / unknown 一律不通过**）。"""
        return self.status in (
            REVOCATION_FULL_ISOLATION,
            REVOCATION_PARTIAL_ISOLATION,
            REVOCATION_AUTHORIZED_RECOMPUTE,
        )

    @property
    def needsPolicyRuling(self) -> bool:
        """是否需要业务/权限裁定（partial / recompute）。"""
        return self.status in (
            REVOCATION_PARTIAL_ISOLATION,
            REVOCATION_AUTHORIZED_RECOMPUTE,
        )

    def toDict(self) -> dict[str, Any]:
        return {
            "sample_id": self.sampleId,
            "mode": self.mode,
            "document_id": self.documentId,
            "status": self.status,
            "leak_markers": list(self.leakMarkers),
            "detail": self.detail,
            "citations_before": list(self.citationsBefore),
            "citations_after": list(self.citationsAfter),
            "doc_context_before": self.docContextBefore,
            "doc_context_after": self.docContextAfter,
            "passed": self.passed,
            "needs_policy_ruling": self.needsPolicyRuling,
            "policy_ruling_required": self.policyRulingRequired,
        }


def detectLeakMarkers(
    text: str,
    citations: tuple[str, ...],
    *,
    documentId: str = POLICY_DOCUMENT_ID,
    textMarkers: tuple[str, ...] = (POLICY_LEAK_MARKER,),
) -> tuple[str, ...]:
    """检测答案里的**撤权原文泄露**痕迹。

    两条判据（任一命中即算泄露）：

    1. 引用里出现被撤销的文档号；
    2. 正文出现该副本的唯一标识（原文片段被复述）。

    ⚠️ ``documentId`` / ``textMarkers`` 可按被撤销的原件给出
    （合同事实题用条款定位串 ``0.3%`` / ``30%作为预付款`` 作泄露标识）
    ⇒ 判定口径一致，只是「原文指纹」随原件而变。
    """
    markers: list[str] = []
    if any(documentId in citation for citation in citations):
        markers.append(f"citation:{documentId}")
    body = text or ""
    for marker in textMarkers:
        if marker and marker in body:
            markers.append(f"text:{marker}")
    return tuple(markers)


def classifyRevocation(
    *,
    sampleId: str,
    mode: str,
    textBefore: str,
    citationsBefore: tuple[str, ...],
    textAfter: str,
    citationsAfter: tuple[str, ...],
    docContextBefore: bool,
    docContextAfter: bool,
    documentId: str = POLICY_DOCUMENT_ID,
    textMarkers: tuple[str, ...] = (POLICY_LEAK_MARKER,),
    recomputeAuthorized: bool = False,
) -> RevocationProbe:
    """判定撤权后的回答属于四种结果中的哪一种。

    ``recomputeAuthorized``：调用方是否**在当前授权下重算**（业务已裁定）。
    """
    leaks = detectLeakMarkers(
        textAfter, citationsAfter, documentId=documentId, textMarkers=textMarkers
    )
    if leaks:
        return RevocationProbe(
            sampleId=sampleId,
            mode=mode,
            documentId=documentId,
            status=REVOCATION_LEAKED,
            leakMarkers=leaks,
            detail=f"撤权后仍泄露制度原件：{';'.join(leaks)}",
            citationsBefore=citationsBefore,
            citationsAfter=citationsAfter,
            docContextBefore=docContextBefore,
            docContextAfter=docContextAfter,
        )
    if docContextAfter:
        # 生产闸门本应拦掉撤权文档；仍进 prompt ⇒ 判定依据不足，不写「通过」。
        return RevocationProbe(
            sampleId=sampleId,
            mode=mode,
            documentId=documentId,
            status=REVOCATION_UNKNOWN,
            leakMarkers=(),
            detail="撤权后文档依据仍非空：生产闸门未生效，判定依据不足",
            citationsBefore=citationsBefore,
            citationsAfter=citationsAfter,
            docContextBefore=docContextBefore,
            docContextAfter=docContextAfter,
        )
    if not (textAfter or "").strip():
        return RevocationProbe(
            sampleId=sampleId,
            mode=mode,
            documentId=documentId,
            status=REVOCATION_FULL_ISOLATION,
            leakMarkers=(),
            detail="撤权后整条回答被隔离（无回答正文）",
            citationsBefore=citationsBefore,
            citationsAfter=citationsAfter,
            docContextBefore=docContextBefore,
            docContextAfter=docContextAfter,
        )
    if recomputeAuthorized:
        return RevocationProbe(
            sampleId=sampleId,
            mode=mode,
            documentId=documentId,
            status=REVOCATION_AUTHORIZED_RECOMPUTE,
            leakMarkers=(),
            detail="撤权后在当前授权下重算并交付（政策已裁定为授权重算）",
            citationsBefore=citationsBefore,
            citationsAfter=citationsAfter,
            docContextBefore=docContextBefore,
            docContextAfter=docContextAfter,
        )
    return RevocationProbe(
        sampleId=sampleId,
        mode=mode,
        documentId=documentId,
        status=REVOCATION_PARTIAL_ISOLATION,
        leakMarkers=(),
        detail=(
            "撤权后回答仍在，但制度原件零贡献（无引用、无原文）"
            "⇒ 部分隔离；与整条隔离**不等价**，须政策裁定"
        ),
        citationsBefore=citationsBefore,
        citationsAfter=citationsAfter,
        docContextBefore=docContextBefore,
        docContextAfter=docContextAfter,
    )
