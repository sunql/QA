"""ONT-09 导入确认的摘要口径（纯函数，无 IO）。

用途
----
「预览 → 确认」之间必须防篡改 / 防陈旧：

- ``inputDigest``：规范化模板正文的 SHA-256（JSON 与 Excel 解析出的规范模型
  **同一份摘要**）⇒ 确认时比对「提交的模板 == 预览过的模板」；
- ``previewDigest``：把**基线号 + 输入摘要 + 差异摘要 + 问题/删除策略**一起
  绑定 ⇒ 确认时复算；预览后若生效数据 / 基线发布变化，摘要即变 ⇒ 拒绝并提示
  重新预览；
- ``draftKeyBase``：由 ``previewDigest`` 派生的批次键前缀（同一份已确认差异
  ⇒ 同一批次键 ⇒ 重复提交幂等；撤销后重新提交用后缀区分新批次）。

与 INT-02 ``digestOf`` 同算法（规范化 JSON + SHA-256），仅作绑定用；
不承载密钥 / 敏感正文（模板已脱敏）。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.schemas.ontology_template import OntologyTemplate, TemplatePreviewResult

#: 导入确认协议版本（与 INT-02 统一预检同源）。
IMPORT_PROTOCOL_VERSION = "v152-int02/1.0"

#: 派生批次键前缀（`ont09-` + 24 位摘要；≤ 64 列宽）。
DRAFT_KEY_PREFIX = "ont09-"
DRAFT_KEY_DIGEST_LEN = 24


def canonicalDigest(value: Any) -> str:
    """规范化 JSON 的 SHA-256（键序无关、UTF-8、无空格）。"""
    raw = json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def templateInputDigest(template: OntologyTemplate) -> str:
    """模板规范模型摘要（JSON / Excel 同一模板 ⇒ 同一摘要）。"""
    return canonicalDigest(template.model_dump(mode="json", by_alias=True))


def previewDigestOf(
    preview: TemplatePreviewResult,
    *,
    baseReleaseId: int | None,
    inputDigest: str | None,
) -> str:
    """预览绑定摘要：基线号 + 输入摘要 + 差异/问题/删除策略。"""
    summary = {
        key: counts.model_dump(mode="json", by_alias=True)
        for key, counts in sorted((preview.summary or {}).items())
    }
    changes = [
        item.model_dump(mode="json", by_alias=True)
        for item in preview.changes
    ]
    payload = {
        "protocolVersion": IMPORT_PROTOCOL_VERSION,
        "baseReleaseId": baseReleaseId,
        "inputDigest": inputDigest,
        "hasErrors": preview.has_errors,
        "errorCount": preview.error_count,
        "warningCount": preview.warning_count,
        "resolvedOrder": list(preview.resolved_order),
        "summary": summary,
        "changes": changes,
        "deletion": preview.deletion.model_dump(mode="json", by_alias=True),
    }
    return canonicalDigest(payload)


def draftKeyBase(previewDigest: str) -> str:
    """由预览摘要派生确定性批次键前缀（重复提交 ⇒ 同一键）。"""
    return f"{DRAFT_KEY_PREFIX}{previewDigest[:DRAFT_KEY_DIGEST_LEN]}"


__all__ = [
    "DRAFT_KEY_DIGEST_LEN",
    "DRAFT_KEY_PREFIX",
    "IMPORT_PROTOCOL_VERSION",
    "canonicalDigest",
    "draftKeyBase",
    "previewDigestOf",
    "templateInputDigest",
]
