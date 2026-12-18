"""A04.01 逐题关联：组织 / 角色 / 数据版本 / 期望决策 / 行数 / 聚合 / 文档锚点，
并对照审批册 12 项口径标注争议、责任与影响题号。

**纯离线**（不连 DB、不调模型、不写业务数据）；只读 ``cases.jsonl``。

口径来源：

- 组织与角色：``identity_ref``（``role=`` / ``org=`` / ``user=``）；
- 数据版本：``as_of``（快照时点）+ ``snapshot``（快照引用）——
  **真值变更必须换版本**，关联行会把这两项一起带出，供快照比对；
- 期望决策：``expected_decision``（``answer`` / ``deny``）；
- 行数：``expected_rows`` 数组长度（**期望结果条目数**，非业务口径的「行」）；
- 聚合：``expected_rows[]`` 的 ``metric=value unit@granularity``（含 ``breakdown``）；
- 文档锚点：``evidence_refs``（拆成 文档号 + 锚点）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from scripts.eval.fusion.action_scope import classifyCase
from scripts.eval.fusion.disputes import disputesForCase
from scripts.eval.fusion.models import modelBindingStatus, modelRefOf
from scripts.eval.fusion.signing import credentialStatus, sampleBindingStatus
from scripts.eval.fusion.sources import splitRef

__all__ = [
    "Identity",
    "parseIdentity",
    "aggregateText",
    "associationRows",
]


@dataclass(frozen=True)
class Identity:
    """``identity_ref`` 解析结果（角色 / 组织 / 用户）。"""

    role: str
    org: str
    user: str

    def text(self) -> str:
        parts = [f"role={self.role}", f"org={self.org}"]
        if self.user:
            parts.append(f"user={self.user}")
        return ";".join(parts)


def parseIdentity(identityRef: str) -> Identity:
    """解析 ``identity_ref``（``role=purchaser;org=A;user=甲``）。"""
    fields: dict[str, str] = {}
    for chunk in (identityRef or "").split(";"):
        key, _, value = chunk.partition("=")
        if key.strip():
            fields[key.strip()] = value.strip()
    return Identity(
        role=fields.get("role", ""),
        org=fields.get("org", ""),
        user=fields.get("user", ""),
    )


def aggregateText(expectedRows: list[dict[str, Any]]) -> str:
    """期望聚合的可读文本（``metric=value unit@granularity``，多条用 ``;`` 分隔）。"""
    parts: list[str] = []
    for row in expectedRows or []:
        if not isinstance(row, dict):
            continue
        text = (
            f"{row.get('metric')}={row.get('value')} "
            f"{row.get('unit', '')}@{row.get('granularity', '')}".strip()
        )
        breakdown = row.get("breakdown")
        if isinstance(breakdown, dict) and breakdown:
            inner = ", ".join(f"{k}={v}" for k, v in breakdown.items())
            text = f"{text}(breakdown:{inner})"
        parts.append(text)
    return "; ".join(parts)


def _anchorCell(evidenceRefs: list[str]) -> tuple[str, str]:
    """返回 ``(锚点串, 文档号串)``。"""
    anchors: list[str] = []
    documents: list[str] = []
    for ref in evidenceRefs or []:
        head, tail = splitRef(str(ref))
        anchors.append(f"{head}#{tail}" if tail else head)
        if head and head not in documents:
            documents.append(head)
    return ";".join(anchors), ";".join(documents)


def associationRows(
    cases: list[dict[str, Any]],
    *,
    today: str = "",
    sampleFingerprint: str | None = None,
) -> list[dict[str, Any]]:
    """逐题关联行（每题一行）。

    字段：

    - ``case_id`` / ``domain`` / ``contract``；
    - ``role`` / ``org`` / ``user`` / ``identity_ref``；
    - ``as_of`` / ``snapshot``（**数据版本**：真值变更须换版本）；
    - ``model_ref`` / ``model_binding``（**模型维度**：A04.01）；
    - ``expected_decision`` / ``expected_row_count`` / ``expected_aggregate``；
    - ``evidence_anchors`` / ``evidence_documents``（**文档锚点**）；
    - ``owner`` / ``review_status`` / ``reviewer_ref``；
    - ``reviewer_signed_at`` / ``review_valid_until`` / ``signed_fixture_sha256`` /
      ``credential_status`` / ``sample_binding_status``（**签核凭据**）；
    - ``execution_kind``（**执行形态**：只读 / 场景置备 / 动作执行）；
    - ``dispute_direct`` / ``dispute_linked`` / ``dispute_mentioned`` /
      ``dispute_owner`` / ``dispute_summary``（**争议标注**）。
    """
    rows: list[dict[str, Any]] = []
    for case in cases:
        if not isinstance(case, dict):
            continue
        identity = parseIdentity(str(case.get("identity_ref") or ""))
        expectedRows = case.get("expected_rows") or []
        evidenceRefs = [str(ref) for ref in (case.get("evidence_refs") or [])]
        anchors, documents = _anchorCell(evidenceRefs)

        direct: list[str] = []
        linked: list[str] = []
        mentioned: list[str] = []
        owners: list[str] = []
        summaries: list[str] = []
        for dispute, relation in disputesForCase(str(case.get("case_id") or "")):
            code = dispute.code
            if relation == "direct":
                direct.append(code)
            elif relation == "linked":
                linked.append(code)
            else:
                mentioned.append(code)
            if dispute.owner not in owners:
                owners.append(dispute.owner)
            summaries.append(f"{code}:{dispute.title}")

        rows.append(
            {
                "case_id": case.get("case_id"),
                "domain": case.get("domain"),
                "contract": case.get("contract"),
                "role": identity.role,
                "org": identity.org,
                "user": identity.user,
                "identity_ref": case.get("identity_ref"),
                "as_of": case.get("as_of"),
                "snapshot": case.get("snapshot"),
                "model_ref": modelRefOf(case),
                "model_binding": modelBindingStatus(case),
                "expected_decision": case.get("expected_decision"),
                "expected_row_count": len(expectedRows),
                "expected_aggregate": aggregateText(expectedRows),
                "evidence_anchors": anchors,
                "evidence_documents": documents,
                "owner": case.get("owner"),
                "review_status": case.get("review_status"),
                "reviewer_ref": case.get("reviewer_ref") or "",
                "reviewer_signed_at": case.get("reviewer_signed_at") or "",
                "review_valid_until": case.get("review_valid_until") or "",
                "signed_fixture_sha256": case.get("signed_fixture_sha256") or "",
                "credential_status": credentialStatus(case, today=today),
                "sample_binding_status": sampleBindingStatus(case, sampleFingerprint),
                "execution_kind": classifyCase(case).kind,
                "dispute_direct": ";".join(direct),
                "dispute_linked": ";".join(linked),
                "dispute_mentioned": ";".join(mentioned),
                "dispute_owner": ";".join(owners),
                "dispute_summary": " | ".join(summaries),
            }
        )
    return rows
