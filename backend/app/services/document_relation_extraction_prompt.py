"""文档→本体自动关联抽取：提示词 + 回复解析 + 白名单校验（纯函数）。

⚠️ **白名单纪律**：抽取出的 entityKey 必须命中本体真实名称集合
（类名 / 指标名 / 「类名.属性名」）——调用方（service 层）负责对字典校验；
本模块只做**形态级**校验（类型枚举 / key 形态 / 置信度区间 / 关系类型枚举）。
非法逐条丢弃 ⇒ 宁可少关联，不可错关联。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

AUTO_RELATION_THRESHOLD = 0.85

VALID_ENTITY_TYPES: frozenset[str] = frozenset({
    "ONTOLOGY_CLASS", "ONTOLOGY_METRIC", "ONTOLOGY_PROPERTY",
})

#: 与 ``domain/enums.py`` 的 DocEntityRelationType 取值一致。
VALID_RELATION_TYPES: frozenset[str] = frozenset({
    "CONTRACT", "8D_REPORT", "AUDIT_REPORT", "SPEC", "SOP",
    "QUALITY_AGREEMENT", "INSPECTION_SPEC", "REMEDIATION_REPORT", "OTHER",
})

_SYSTEM_PROMPT = (
    "你是文档结构化助手。只输出 JSON 对象，不要解释。"
    "输出 {\"relations\": [...]}，每个元素含："
    "entityType(ONTOLOGY_CLASS|ONTOLOGY_METRIC|ONTOLOGY_PROPERTY)、"
    "entityKey(类名 或 指标名 或 类名.属性名)、"
    "relationType(CONTRACT|8D_REPORT|AUDIT_REPORT|SPEC|SOP|"
    "QUALITY_AGREEMENT|INSPECTION_SPEC|REMEDIATION_REPORT|OTHER)、"
    "confidence(0~1)、reason(中文一句话依据)。"
    "只列文档真正讲到的本体对象；文档没讲到就不要编。"
)


class JudgmentFormatError(Exception):
    """LLM 回复整体不合法（顶层非对象 / relations 非数组）。"""


def extractionMessages(title: str, blocks: Sequence[str]) -> list[dict[str, str]]:
    """构造 LLM 消息。blocks 为文档块文本（调用方已截断总量）。"""
    joined = "\n".join(f"[块{i+1}] {b}" for i, b in enumerate(blocks[:20]))
    return [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": f"文档标题：{title}\n\n{joined}"},
    ]


def parseExtractionReply(raw: Mapping[str, Any]) -> list[dict[str, Any]]:
    """逐条校验；非法**丢弃该条**（不整批失败），全部非法 ⇒ 空列表。

    整批异常边界（``JudgmentFormatError``）：
    - 顶层非 JSON 对象（非 Mapping）⇒ raise；
    - 显式 ``relations`` 键但值不是数组（含 None/字符串）⇒ raise；
    - ``relations`` **键缺失** ⇒ 返回空列表（视为模型没报任何关联）。
    """
    if not isinstance(raw, Mapping):
        raise JudgmentFormatError("LLM 回复必须是 JSON 对象")
    if "relations" not in raw:
        # 回复缺失 relations 字段 ⇒ 视为「没有任何合法关联」，返回空列表。
        return []
    relations = raw["relations"]
    if not isinstance(relations, list):
        raise JudgmentFormatError("relations 必须是数组")

    out: list[dict[str, Any]] = []
    for item in relations:
        if not isinstance(item, Mapping):
            continue
        entityType = str(item.get("entityType") or "").strip().upper()
        if entityType not in VALID_ENTITY_TYPES:
            continue
        entityKey = str(item.get("entityKey") or "").strip()
        if not entityKey or len(entityKey) > 100:
            continue
        if entityType == "ONTOLOGY_PROPERTY" and "." not in entityKey:
            # 属性 key 约定 = 「类名.属性名」（document_relation_targets.py:145-149）
            continue
        relationType = str(item.get("relationType") or "").strip().upper()
        if relationType not in VALID_RELATION_TYPES:
            continue
        confidence = item.get("confidence")
        if not isinstance(confidence, (int, float)) or isinstance(confidence, bool) \
                or not (0 <= float(confidence) <= 1):
            continue
        reason = str(item.get("reason") or "").strip() or None
        out.append({
            "entityType": entityType,
            "entityKey": entityKey,
            "relationType": relationType,
            "confidence": float(confidence),
            "reason": reason,
        })
    return out
