"""ONT-08 · 候选抽取的**提示构造 + 响应解析 + 候选校验**。

为什么把「校验」放在**解析**里
------------------------------
任务书 ONT-08.C02 的三条负例 —— 「**缺来源**、**字段越界**、**模型返回脚本**」
—— 全部是**模型输出**的问题 ⇒ 校验必须在**模型回复进库之前**做，且**逐条**
判定（一条坏 ⇒ 那条无效，**不**牵连整批）。

本模块的三条硬约束
------------------
1. **无来源不自动采纳**：``sourceRefs`` 为空 ⇒ 该候选直接判 ``INVALID``，
   **不入可采纳队列**（``sourceRefs`` 只带**坐标**，不复制原文）。
2. **字段越界**：候选的每个字段都要落在**白名单 + 长度上限**内 ⇒ 越界即
   ``INVALID``（不许「截断后凑合入库」—— 截断会让模型的话看起来像结论）。
3. **模型返回脚本**：正文里出现脚本 / SQL / 代码块特征 ⇒ 整条判 ``INVALID``
   （**绝不执行**；这里只做**文本判定**，不做任何求值）。

候选类型（七类）
----------------
``OBJECT`` 对象 · ``PROPERTY`` 属性 · ``RELATION`` 主外键关系 · ``TERM`` 术语别名
· ``METRIC_LINK`` 指标文档关联 · ``DESCRIPTION`` 业务说明 · ``RULE`` 规则候选

四件套溯源
----------
每条候选必须带：

- ``sourceRefs``：**来源**（表 / 列 / 文档的坐标 ⇒ 无原文）
- ``reason``：**理由**（为什么提它）
- ``conflicts``：**冲突**（与既有本体 / 授权边界的抵触）
- ``similarObjects``：**相似对象**（可能重复的既有对象键）
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from app.domain.ontology_modeling_models import (
    CANDIDATE_TYPE_DESCRIPTION,
    CANDIDATE_TYPE_METRIC_LINK,
    CANDIDATE_TYPE_OBJECT,
    CANDIDATE_TYPE_PROPERTY,
    CANDIDATE_TYPE_RELATION,
    CANDIDATE_TYPE_RULE,
    CANDIDATE_TYPE_TERM,
)
from app.services.knowledge.draft_manifest import ALLOWED_OBJECT_TYPES

#: 抽取提示的版本号（落 ``modeling_run.prompt_version`` ⇒ 可追溯哪版提示产出的）。
#:
#: ⚠️ **v2**：v1 只说「payload 只能用该 candidateType 允许的字段」却**没列出
#: 允许哪些字段** ⇒ 真实模型（本地 Qwen4-35B 首轮基线）**100% 被判越界**
#: （43/43 条 INVALID）⇒ 提示里**必须**逐类型列出白名单（由
#: ``ALLOWED_PAYLOAD_KEYS`` 同一份 SSOT 渲染 ⇒ 不漂移）。
#: ⚠️ **v4**（V1.5.2 R13）：v3 只列了 RULE 的允许键 ``definition``，**没说它是
#: 决策表定义对象** ⇒ 真实模型（Qwen4-35B）把 ``definition`` 写成了自然语言句子
#: （真实候选 id 22/23：``"definition": "每条采购订单明细…"``）⇒ 转规则草稿必然
#: 422 ``RULE_REVIEW_DEFINITION_INVALID``。v4 由 B2 ``rule_model`` 同一份 SSOT 渲染
#: 定义结构（键 / 运算符 / 域字段目录 / 严重度），使模型能产出可转换的定义。
PROMPT_VERSION = "ont08-modeling-v4"

#: 候选类型的取值域（与 ``modeling_candidate`` 的 CHECK 逐字一致）。
CANDIDATE_TYPES: frozenset[str] = frozenset(
    {
        CANDIDATE_TYPE_OBJECT,
        CANDIDATE_TYPE_PROPERTY,
        CANDIDATE_TYPE_RELATION,
        CANDIDATE_TYPE_TERM,
        CANDIDATE_TYPE_METRIC_LINK,
        CANDIDATE_TYPE_DESCRIPTION,
        CANDIDATE_TYPE_RULE,
    }
)

#: 候选载荷的**字段白名单**（按类型）⇒ 越界即无效。
ALLOWED_PAYLOAD_KEYS: Mapping[str, frozenset[str]] = {
    CANDIDATE_TYPE_OBJECT: frozenset(
        {"className", "classAlias", "sourceTable", "objectType", "description"}
    ),
    CANDIDATE_TYPE_PROPERTY: frozenset(
        {
            "className",
            "propertyName",
            "propertyAlias",
            "dataType",
            "isPrimaryKey",
            "isForeignKey",
            "refClassName",
            "sourceColumn",
            "description",
        }
    ),
    CANDIDATE_TYPE_RELATION: frozenset(
        {
            "sourceClass",
            "targetClass",
            "relationType",
            "sourceColumn",
            "targetColumn",
            "description",
        }
    ),
    CANDIDATE_TYPE_TERM: frozenset(
        {"term", "definition", "mappedClassName", "mappedPropertyName"}
    ),
    CANDIDATE_TYPE_METRIC_LINK: frozenset(
        {"metricName", "documentId", "documentVersion", "relationType", "reason"}
    ),
    CANDIDATE_TYPE_DESCRIPTION: frozenset(
        {"className", "propertyName", "description"}
    ),
    CANDIDATE_TYPE_RULE: frozenset(
        {"ruleCode", "ruleName", "domain", "definition", "description"}
    ),
}

#: 字符串字段的长度上限（超长 ⇒ 越界 ⇒ 无效）。
MAX_FIELD_LENGTH = 2000

#: 载荷字段个数上限（防止「什么都塞进去」）。
MAX_PAYLOAD_FIELDS = 12

#: 来源坐标的字段白名单。
ALLOWED_SOURCE_REF_KEYS: frozenset[str] = frozenset(
    {"kind", "sourceId", "tableName", "columnName", "documentId", "documentVersion"}
)

#: 来源坐标里 ``kind`` 的取值。
SOURCE_REF_KINDS: frozenset[str] = frozenset({"table", "column", "document"})

#: 相似对象的字段白名单。
ALLOWED_SIMILAR_KEYS: frozenset[str] = frozenset({"objectKey", "name", "note"})

#: 冲突条目的字段白名单。
ALLOWED_CONFLICT_KEYS: frozenset[str] = frozenset({"code", "message"})

#: **脚本 / 代码**特征（命中即整条无效 ⇒ 绝不执行）。
_SCRIPT_MARKERS: tuple[str, ...] = (
    "```",
    "<script",
    "javascript:",
    "drop table",
    "delete from",
    "update ",
    "insert into",
    "select ",
    "eval(",
    "os.system",
    "subprocess",
    "import ",
    "def ",
    "lambda ",
    "=>",
    "${",
)


class CandidateFormatError(ValueError):
    """整体回复不可解析（不是 JSON / 结构不符）⇒ 整批失败。"""


@dataclass(frozen=True, slots=True)
class CandidateDraft:
    """一条**已通过校验**的候选草案（可入可采纳队列）。"""

    candidate_type: str
    target_key: str
    payload: Mapping[str, Any]
    reason: str
    source_refs: tuple[Mapping[str, Any], ...]
    conflicts: tuple[Mapping[str, Any], ...]
    similar_objects: tuple[Mapping[str, Any], ...]
    confidence: float | None


@dataclass(frozen=True, slots=True)
class InvalidCandidate:
    """一条**被标无效**的候选（保留原因 ⇒ 评审能看到「模型说了什么、被否在哪」）。"""

    candidate_type: str
    target_key: str
    invalid_reason: str
    payload: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class ParsedCandidateBatch:
    """一批候选的解析结果（有效 + 无效）。"""

    candidates: tuple[CandidateDraft, ...]
    invalid: tuple[InvalidCandidate, ...]


def buildModelingMessages(facts: Sequence[Mapping[str, Any]]) -> list[Any]:
    """构造抽取提示（system 契约 + user 事实）。

    ⚠️ 事实里**只有标识**（表 / 列 / 文档 id + 版本）⇒ 提示里不含受限原文。
    """
    from app.infrastructure.llm.base_client import LlmMessage

    factsJson = json.dumps(list(facts), ensure_ascii=False, sort_keys=True)
    return [
        LlmMessage(role="system", content=_systemPrompt()),
        LlmMessage(
            role="user",
            content=(
                "请基于下列**授权范围内**的结构事实提出本体建模候选：\n"
                + factsJson
            ),
        ),
    ]


def parseCandidateResponse(content: str) -> ParsedCandidateBatch:
    """解析模型回复 ⇒ 逐条校验（有效 / 无效分开）。"""
    body = _loadBody(content)
    rawCandidates = body.get("candidates")
    if not isinstance(rawCandidates, list):
        raise CandidateFormatError("回复缺 candidates 数组")
    candidates: list[CandidateDraft] = []
    invalid: list[InvalidCandidate] = []
    for position, item in enumerate(rawCandidates):
        draft, reason = _parseCandidate(item)
        if draft is not None:
            candidates.append(draft)
        else:
            invalid.append(
                InvalidCandidate(
                    candidate_type=str(
                        (item or {}).get("candidateType")
                        if isinstance(item, Mapping)
                        else ""
                    ),
                    target_key=str(
                        (item or {}).get("targetKey")
                        if isinstance(item, Mapping)
                        else ""
                    ),
                    invalid_reason=reason,
                    payload=_safePayload(item),
                )
            )
    return ParsedCandidateBatch(
        candidates=tuple(candidates), invalid=tuple(invalid)
    )


# ---------------------------------------------------------------------------
# 解析
# ---------------------------------------------------------------------------


def _loadBody(content: str) -> Mapping[str, Any]:
    text = (content or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    try:
        body = json.loads(text)
    except (TypeError, ValueError) as exc:
        raise CandidateFormatError("回复不是合法 JSON") from exc
    if not isinstance(body, Mapping):
        raise CandidateFormatError("回复不是 JSON 对象")
    return body


def _parseCandidate(item: Any) -> tuple[CandidateDraft | None, str]:
    """校验一条候选 ⇒ (通过草案 | None, 原因)。"""
    if not isinstance(item, Mapping):
        return None, "候选不是对象"
    candidateType = str(item.get("candidateType") or "")
    if candidateType not in CANDIDATE_TYPES:
        return None, f"未知候选类型：{candidateType or '(空)'}"
    targetKey = str(item.get("targetKey") or "").strip()
    if not targetKey:
        return None, "缺 targetKey"
    if len(targetKey) > 160:
        return None, "targetKey 超长"

    payload = item.get("payload")
    if not isinstance(payload, Mapping):
        return None, "payload 不是对象"
    allowed = ALLOWED_PAYLOAD_KEYS[candidateType]
    unknown = sorted(set(payload) - allowed)
    if unknown:
        return None, f"payload 含越界字段：{'、'.join(unknown)}"
    if candidateType == CANDIDATE_TYPE_OBJECT:
        objectType = payload.get("objectType")
        if objectType is not None and str(objectType) not in ALLOWED_OBJECT_TYPES:
            return None, (
                f"payload.objectType 非法：{objectType!r}"
                f"（允许：{'、'.join(sorted(ALLOWED_OBJECT_TYPES))} 或 null）"
            )
    if len(payload) > MAX_PAYLOAD_FIELDS:
        return None, f"payload 字段过多（>{MAX_PAYLOAD_FIELDS}）"
    for key, value in payload.items():
        if isinstance(value, str) and len(value) > MAX_FIELD_LENGTH:
            return None, f"payload.{key} 超长"
        if isinstance(value, str) and _looksLikeScript(value):
            return None, f"payload.{key} 含脚本特征"

    reason = str(item.get("reason") or "").strip()
    if not reason:
        return None, "缺理由"
    if len(reason) > MAX_FIELD_LENGTH:
        return None, "理由超长"
    if _looksLikeScript(reason):
        return None, "理由含脚本特征"

    sourceRefs, refsReason = _parseSourceRefs(item.get("sourceRefs"))
    if sourceRefs is None:
        return None, refsReason

    conflicts, conflictsReason = _parseList(
        item.get("conflicts"), ALLOWED_CONFLICT_KEYS, "conflicts"
    )
    if conflicts is None:
        return None, conflictsReason

    similar, similarReason = _parseList(
        item.get("similarObjects"), ALLOWED_SIMILAR_KEYS, "similarObjects"
    )
    if similar is None:
        return None, similarReason

    confidence = _parseConfidence(item.get("confidence"))
    return (
        CandidateDraft(
            candidate_type=candidateType,
            target_key=targetKey,
            payload=dict(payload),
            reason=reason,
            source_refs=sourceRefs,
            conflicts=conflicts,
            similar_objects=similar,
            confidence=confidence,
        ),
        "",
    )


def _parseSourceRefs(raw: Any) -> tuple[tuple[Mapping[str, Any], ...] | None, str]:
    """校验来源坐标。

    ⚠️ **空来源 ⇒ 无效**（「无来源不自动采纳」的第一道闸门）。
    ⚠️ 只接受**坐标**（表 / 列 / 文档 id + 版本）⇒ **不复制受限原文**。
    """
    if not isinstance(raw, list) or not raw:
        return None, "缺来源"
    refs: list[Mapping[str, Any]] = []
    for item in raw:
        if not isinstance(item, Mapping):
            return None, "来源条目不是对象"
        unknown = sorted(set(item) - ALLOWED_SOURCE_REF_KEYS)
        if unknown:
            return None, f"来源含越界字段：{'、'.join(unknown)}"
        kind = str(item.get("kind") or "")
        if kind not in SOURCE_REF_KINDS:
            return None, f"未知来源类型：{kind or '(空)'}"
        if kind == "document":
            if not str(item.get("documentId") or ""):
                return None, "文档来源缺 documentId"
        else:
            if not str(item.get("tableName") or ""):
                return None, "表来源缺 tableName"
        if any(
            isinstance(value, str) and _looksLikeScript(value)
            for value in item.values()
        ):
            return None, "来源含脚本特征"
        refs.append(dict(item))
    return tuple(refs), ""


def _parseList(
    raw: Any, allowed: frozenset[str], label: str
) -> tuple[tuple[Mapping[str, Any], ...] | None, str]:
    """校验一个「对象数组」字段（冲突 / 相似对象）。"""
    if raw is None:
        return (), ""
    if not isinstance(raw, list):
        return None, f"{label} 不是数组"
    items: list[Mapping[str, Any]] = []
    for item in raw:
        if not isinstance(item, Mapping):
            return None, f"{label} 条目不是对象"
        unknown = sorted(set(item) - allowed)
        if unknown:
            return None, f"{label} 含越界字段：{'、'.join(unknown)}"
        if any(
            isinstance(value, str) and _looksLikeScript(value)
            for value in item.values()
        ):
            return None, f"{label} 含脚本特征"
        items.append(dict(item))
    return tuple(items), ""


def _parseConfidence(raw: Any) -> float | None:
    """置信度（``None`` ⇒ 未知；越界 ⇒ 丢成 ``None``，不猜）。"""
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    value = float(raw)
    if value < 0.0 or value > 1.0:
        return None
    return value


def _safePayload(item: Any) -> Mapping[str, Any]:
    """无效候选的载荷**截断快照**（只留字符串摘要 ⇒ 不整包存模型原文）。"""
    if not isinstance(item, Mapping):
        return {}
    raw = item.get("payload")
    if not isinstance(raw, Mapping):
        return {}
    summary: dict[str, Any] = {}
    for key, value in list(raw.items())[:MAX_PAYLOAD_FIELDS]:
        if isinstance(value, str):
            summary[key] = value[:200]
        elif isinstance(value, (int, float, bool)) or value is None:
            summary[key] = value
        else:
            summary[key] = str(value)[:200]
    return summary


def _looksLikeScript(value: str) -> bool:
    """文本里是否出现脚本 / SQL 特征（**只判定，不执行**）。"""
    lowered = value.lower()
    return any(marker in lowered for marker in _SCRIPT_MARKERS)


_SYSTEM_PROMPT = """你是「本体建模候选生成器」。基于给定的**授权范围内**的结构事实，
提出本体建模候选，并严格按 JSON 回复。

回复格式（**只输出 JSON 对象**，不要任何解释文字）：
{
  "candidates": [
    {
      "candidateType": "OBJECT|PROPERTY|RELATION|TERM|METRIC_LINK|DESCRIPTION|RULE",
      "targetKey": "候选目标的稳定键（类名 / 类名.属性名 / 关系三元组等）",
      "payload": { "...": "按类型该带的字段" },
      "reason": "为什么提出这条候选（一句话）",
      "sourceRefs": [
        {"kind": "table", "sourceId": 1, "tableName": "T_PO"},
        {"kind": "column", "sourceId": 1, "tableName": "T_PO", "columnName": "QTY"},
        {"kind": "document", "sourceId": 1, "documentId": "DOC-1", "documentVersion": "v1"}
      ],
      "conflicts": [{"code": "冲突码", "message": "冲突说明"}],
      "similarObjects": [{"objectKey": "class:Xxx", "name": "显示名", "note": "为何像"}],
      "confidence": 0.0
    }
  ]
}

硬性要求：
1. **每条候选都必须有 sourceRefs**（至少一条，且坐标必须来自给定事实）——
   没有来源的候选一律作废。
2. **只引用给定事实里的表 / 列 / 文档**；不要臆造表名。
3. **不要输出代码、SQL 或脚本**；payload 与 reason 里出现脚本特征一律作废。
4. **payload 的键只能取下面列出的允许键**（逐类型白名单）——
   **多一个键就整条作废**，不要自行发明字段名（如 ``displayName`` / ``name`` /
   ``bindTo`` 等一律不允许）。
5. 只输出 JSON，不要 markdown 代码块包裹。

各候选类型的 payload 允许键（**逐字照抄，不要增删**）：
{payload_contract}

RELATION 候选的 relationType 只能取下列值之一（**逐字照抄**；由 C1 语义关系白名单渲染）：
{relation_type_contract}

RULE 候选的 payload.definition **必须是决策表定义对象**（逐字遵守；否则转规则草稿会被拒绝）；
字段 / 运算符 / 域目录均由 B2 规则模型同一份 SSOT 渲染：
{rule_definition_contract}

targetKey 的**固定写法**（**逐字照抄**；前缀与仓内 ``ontology_object_key`` 同口径）：
{target_key_contract}
"""


def _payloadContract() -> str:
    """把 ``ALLOWED_PAYLOAD_KEYS`` 渲染成提示里的**逐类型白名单**。

    ⚠️ **由同一份 SSOT 渲染**（白名单改了 ⇒ 提示同步改）⇒ 不会出现
    「提示说一套、校验按另一套」的漂移（本仓已吃过同类亏）。
    """
    lines: list[str] = []
    for candidateType in sorted(ALLOWED_PAYLOAD_KEYS):
        keys = ", ".join(sorted(ALLOWED_PAYLOAD_KEYS[candidateType]))
        lines.append(f"- {candidateType}: {keys}")
    return "\n".join(lines)


def _targetKeyContract() -> str:
    """targetKey 的**逐类型写法**（前缀取自 ``ontology_object_key`` 同口径 SSOT）。

    ⚠️ 首轮基线实测：模型把属性键写成 ``class:PurchaseOrder.orderNo``
    （前缀错 ⇒ 与本体统一对象键对不上）⇒ 提示里必须写死写法。
    """
    from app.services.ontology_object_key import (
        KIND_CLASS,
        KIND_PROPERTY,
        KIND_RELATION,
        SEPARATOR,
    )

    return "\n".join(
        [
            f"- {CANDIDATE_TYPE_OBJECT}: {KIND_CLASS}{SEPARATOR}<类名>",
            f"- {CANDIDATE_TYPE_PROPERTY}: {KIND_PROPERTY}{SEPARATOR}<类名>.<属性名>",
            f"- {CANDIDATE_TYPE_RELATION}: "
            f"{KIND_RELATION}{SEPARATOR}<起点>#<关系类型>#<终点>",
            f"- {CANDIDATE_TYPE_TERM}: term{SEPARATOR}<术语>",
            f"- {CANDIDATE_TYPE_METRIC_LINK}: metric{SEPARATOR}<指标名>",
            f"- {CANDIDATE_TYPE_DESCRIPTION}: description{SEPARATOR}<主题>",
            f"- {CANDIDATE_TYPE_RULE}: rule{SEPARATOR}<规则编码>",
        ]
    )


def _relationTypeContract() -> str:
    """RELATION 的 ``relationType`` 白名单（单点事实源 = C1 的 ``SEMANTIC_RELATION_TYPES``）。

    ⚠️ 真实模型首轮（``Qwen4-35B-A3B-4bit``）产出了 ``ONE_TO_MANY`` —— 不在 C1
    ``ClassRelationType`` 白名单 ⇒ 采纳必然 422 ``INVALID_RELATION_TYPE``。
    提示必须由同一份 SSOT 渲染，否则模型会继续发明关系类型。
    """
    from app.services.knowledge.draft_semantic_relation import (
        SEMANTIC_RELATION_TYPES,
    )

    return ", ".join(sorted(SEMANTIC_RELATION_TYPES))


def _ruleDefinitionContract() -> str:
    """RULE 的 ``definition`` 结构契约（字段 / 运算符 / 域目录取自 B2 ``rule_model`` SSOT）。"""
    from app.services.business_rule.rule_model import (
        CONDITION_KEYS,
        FIELD_CATALOGS,
        ROW_KEYS,
        RULE_NULL_POLICIES,
        RULE_OPERATORS,
        RULE_SEVERITIES,
        TABLE_KEYS,
    )

    domainLines = [
        f"- domain={domain}: {', '.join(sorted(FIELD_CATALOGS[domain]))}"
        for domain in sorted(FIELD_CATALOGS)
    ]
    return "\n".join(
        [
            "  definition 是 JSON 对象（不是自然语言字符串），顶层键只能取："
            + ", ".join(sorted(TABLE_KEYS)),
            "  形如 {code, name, domain, defaultConclusion, description, fields: [...], rows: [...]}",
            "  rows 的每一行键只能取：" + ", ".join(sorted(ROW_KEYS)),
            "  行形如 {rowId, priority, whenAll: [条件...], whenAny: [条件...], "
            "conclusion, severity, explanation}",
            "  条件的键只能取：" + ", ".join(sorted(CONDITION_KEYS)),
            "  条件形如 {field, operator, value, valueTo, nullPolicy}",
            "  运算符只能取：" + ", ".join(sorted(RULE_OPERATORS)),
            "  nullPolicy 只能取：" + ", ".join(sorted(RULE_NULL_POLICIES)),
            "  severity 只能取：" + ", ".join(sorted(RULE_SEVERITIES)),
            "  domain 只能取下列之一；fields 与条件 field 必须来自所选 domain 的受控字段目录：",
            *domainLines,
            "  definition.code 必须与 payload.ruleCode 一致且不超过 48 字符；"
            "definition 必须填 code / name / domain。",
        ]
    )


def _systemPrompt() -> str:
    """渲染 system 提示（把白名单契约 + 键写法填进去）。

    ⚠️ 用 ``replace`` 而不是 ``str.format``：提示里带 JSON 示例的 ``{`` / ``}``
    ⇒ ``format`` 会把它当占位符炸掉。
    """
    return (
        _SYSTEM_PROMPT.replace("{payload_contract}", _payloadContract())
        .replace("{relation_type_contract}", _relationTypeContract())
        .replace("{rule_definition_contract}", _ruleDefinitionContract())
        .replace("{target_key_contract}", _targetKeyContract())
    )


__all__ = [
    "ALLOWED_CONFLICT_KEYS",
    "ALLOWED_PAYLOAD_KEYS",
    "ALLOWED_SOURCE_REF_KEYS",
    "CANDIDATE_TYPES",
    "CandidateDraft",
    "CandidateFormatError",
    "InvalidCandidate",
    "MAX_FIELD_LENGTH",
    "MAX_PAYLOAD_FIELDS",
    "PROMPT_VERSION",
    "ParsedCandidateBatch",
    "buildModelingMessages",
    "parseCandidateResponse",
]
