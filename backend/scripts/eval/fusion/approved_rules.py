"""V1.5.2 R17 · 获准规则来源读取（``--approved-rules`` 的 R13 交付格式）。

## R13 交付的 ``approved-rules.json`` 形状（schemaVersion ``v152-r13/1.0``）

```json
{
  "schemaVersion": "v152-r13/1.0",
  "authorization": {"businessApproval": "...", "...": "..."},
  "rules": [
    {
      "ruleCode": "RULE-001",
      "formalVersion": "1",
      "effectiveFromUtc": "2026-12-01",
      "effectiveToUtc": "2027-01-01",
      "approvedBy": "procurement-owner",
      "source": "candidate-17/v152-rule01/1.0"
    }
  ],
  "pending": []
}
```

## 口径（R17.T05 增补条文）

- ``--approved-rules`` **必须**取 R13 交付的已批准规则登记（规则号、正式版、
  生效起止 UTC、批准人、来源）——六个字段**缺一不可**；
- 空表 / 文件缺失 / 解析失败 / 非 R13 形状 / 裸字符串列表（旧格式或草稿）
  ⇒ 视为**无批准来源** ⇒ 调用方对规则相关变化一律记 ``UNTRACEABLE``；
- 生效起止必须是 **UTC**，且左闭右开（``effectiveFromUtc < effectiveToUtc``）；
  支持 ``YYYY-MM-DD``（按 UTC 零点）与带 UTC 时区的 ISO-8601 时间戳；
- **不得**用候选预跑或草稿规则充当已批准：只有通过本模块校验的条目才计入。

⚠️ 本模块**只读**登记文件，不写回、不补签、不改变任何评测阈值或算法。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

__all__ = [
    "APPROVED_RULE_REQUIRED_FIELDS",
    "ApprovedRule",
    "loadApprovedRules",
    "approvedRuleTrace",
    "approvedRuleTraces",
]

#: R13 ``approved-rules.json`` 的 ``rules[]`` 条目必备字段（缺一不可）。
APPROVED_RULE_REQUIRED_FIELDS: tuple[str, ...] = (
    "ruleCode",
    "formalVersion",
    "effectiveFromUtc",
    "effectiveToUtc",
    "approvedBy",
    "source",
)


@dataclass(frozen=True)
class ApprovedRule:
    """一条**已批准**规则登记（不可变；只由 :func:`loadApprovedRules` 构造）。"""

    ruleCode: str
    formalVersion: str
    effectiveFromUtc: str
    effectiveToUtc: str
    approvedBy: str
    source: str

    def trace(self) -> str:
        """稳定的追溯串（写入 ``rule_trace``；不含分号以保持列拼接可逆）。"""
        return (
            f"{self.ruleCode}@{self.formalVersion}"
            f"|from={self.effectiveFromUtc}|to={self.effectiveToUtc}"
            f"|approvedBy={self.approvedBy}|source={self.source}"
        )


def _parseUtc(raw: str) -> datetime | None:
    """解析 UTC 时间（``YYYY-MM-DD`` 或带 UTC 偏移的 ISO-8601）；非法 ⇒ ``None``。"""
    text = (raw or "").strip()
    if not text:
        return None
    candidate = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return None
    if "T" not in text and " " not in text:
        # 纯日期按 UTC 零点（左闭右开）
        parsed = parsed.replace(tzinfo=UTC)
    if parsed.tzinfo is None or parsed.utcoffset() != UTC.utcoffset(parsed):
        return None
    return parsed.astimezone(UTC)


def _validRule(item: object) -> ApprovedRule | None:
    """校验单条规则登记；任一必备字段缺失 / 非法有效期 ⇒ ``None``（不计已批准）。"""
    if not isinstance(item, dict):
        return None
    values: dict[str, str] = {}
    for field in APPROVED_RULE_REQUIRED_FIELDS:
        raw = item.get(field)
        if not isinstance(raw, (str, int, float)) or isinstance(raw, bool):
            return None
        text = str(raw).strip()
        if not text:
            return None
        values[field] = text
    start = _parseUtc(values["effectiveFromUtc"])
    end = _parseUtc(values["effectiveToUtc"])
    if start is None or end is None or start >= end:
        return None
    return ApprovedRule(
        ruleCode=values["ruleCode"],
        formalVersion=values["formalVersion"],
        effectiveFromUtc=values["effectiveFromUtc"],
        effectiveToUtc=values["effectiveToUtc"],
        approvedBy=values["approvedBy"],
        source=values["source"],
    )


def loadApprovedRules(path: str) -> tuple[ApprovedRule, ...]:
    """读取 R13 交付的已批准规则；无有效批准来源 ⇒ 空元组（fail-closed）。"""
    if not path:
        return ()
    target = Path(path)
    if not target.is_file():
        return ()
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ()
    if not isinstance(payload, dict):
        return ()
    rawRules = payload.get("rules")
    if not isinstance(rawRules, list):
        return ()
    rules: list[ApprovedRule] = []
    for item in rawRules:
        rule = _validRule(item)
        if rule is not None:
            rules.append(rule)
    return tuple(rules)


def approvedRuleTraces(path: str) -> tuple[str, ...]:
    """已批准规则的追溯串（每条一个，保持登记顺序）。"""
    return tuple(rule.trace() for rule in loadApprovedRules(path))


def approvedRuleTrace(path: str) -> str:
    """已批准规则追溯串拼接（无批准来源 ⇒ 空串 ⇒ 规则相关变化记 UNTRACEABLE）。"""
    return ";".join(approvedRuleTraces(path))
