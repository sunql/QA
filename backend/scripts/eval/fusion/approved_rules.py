"""V1.5.2 R17 / V1.0 B02 · 获准规则来源读取与合同校验（``--approved-rules``）。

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
  "revocations": [
    {
      "ruleCode": "RULE-001",
      "formalVersion": "1",
      "revokedAtUtc": "2026-12-20",
      "revokedBy": "procurement-owner",
      "reason": "撤回批准"
    }
  ],
  "pending": []
}
```

## 口径（R17.T05 + B02 收口）

- ``--approved-rules`` **必须**取 R13 交付的已批准规则登记（规则号、正式版、
  生效起止 UTC、批准人、来源）——六个字段**缺一不可**；
- 空表 / 文件缺失 / 解析失败 / 非 R13 形状 / 裸字符串列表（旧格式或草稿）
  ⇒ 视为**无批准来源** ⇒ 调用方对规则相关变化一律记 ``UNTRACEABLE``；
- 生效起止必须是 **UTC**，且左闭右开（``effectiveFromUtc < effectiveToUtc``）；
  支持 ``YYYY-MM-DD``（按 UTC 零点）与带 UTC 时区的 ISO-8601 时间戳；
- **失效 / 未生效**：相对 ``asOf``（默认当前 UTC）判定——``asOf >= effectiveToUtc``
  ⇒ ``EXPIRED``；``asOf < effectiveFromUtc`` ⇒ ``NOT_YET_EFFECTIVE``；
  两者均**不计入**有效规则（``loadApprovedRules`` 返回空）；
- **冲突**：同一 ``ruleCode`` 存在有效期重叠的两条登记（或同
  ``ruleCode+formalVersion`` 重复）⇒ ``CONFLICT``，**整组 fail-closed 丢弃**
  （不得静默挑一条）；
- **撤销**：支持顶层 ``revocations[]``（``ruleCode`` / ``formalVersion`` /
  ``revokedAtUtc`` / ``revokedBy`` 必填，UTC）或条目内可选 ``revokedAtUtc`` +
  ``revokedBy``；撤销时刻 ≤ ``asOf`` ⇒ ``REVOKED`` 并从有效规则剔除；
  撤销登记本身非法（缺字段 / 非 UTC）⇒ ``INVALID_REVOCATION``，若可定位到规则
  则一并 fail-closed 剔除；
- **不得**用候选预跑或草稿规则充当已批准：只有通过本模块校验的条目才计入；
- 空表 ``rules=[]`` **不是通过**：:func:`validateApprovedRules` 报 ``EMPTY_RULES``，
  ``passed`` 为 ``False``（R17 仍保持返回空 ⇒ ``UNTRACEABLE``）。

⚠️ 本模块**只读**登记文件，不写回、不补签、不改变任何评测阈值或算法。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from pathlib import Path

__all__ = [
    "APPROVED_RULE_REQUIRED_FIELDS",
    "ApprovedRule",
    "RuleIssue",
    "ApprovedRuleValidation",
    "loadApprovedRules",
    "validateApprovedRules",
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

#: 稳定问题码（证据/交接引用）。
ISSUE_FILE_MISSING = "FILE_MISSING"
ISSUE_INVALID_JSON = "INVALID_JSON"
ISSUE_INVALID_SHAPE = "INVALID_SHAPE"
ISSUE_EMPTY_RULES = "EMPTY_RULES"
ISSUE_MISSING_FIELDS = "MISSING_FIELDS"
ISSUE_INVALID_UTC_WINDOW = "INVALID_UTC_WINDOW"
ISSUE_NOT_YET_EFFECTIVE = "NOT_YET_EFFECTIVE"
ISSUE_EXPIRED = "EXPIRED"
ISSUE_CONFLICT = "CONFLICT"
ISSUE_REVOKED = "REVOKED"
ISSUE_INVALID_REVOCATION = "INVALID_REVOCATION"
ISSUE_REVOCATION_TARGET_UNKNOWN = "REVOCATION_TARGET_UNKNOWN"


@dataclass(frozen=True)
class ApprovedRule:
    """一条**已批准**规则登记（不可变；只由校验通过后构造）。"""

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


@dataclass(frozen=True)
class RuleIssue:
    """一条校验问题（明确、可定位；不吞错误）。"""

    code: str
    detail: str
    ruleCode: str = ""
    formalVersion: str = ""


@dataclass(frozen=True)
class ApprovedRuleValidation:
    """一次校验的完整结果（``passed`` 才可作为批准来源）。"""

    path: str
    asOf: datetime
    rulesCount: int
    activeRules: tuple[ApprovedRule, ...]
    issues: tuple[RuleIssue, ...]

    @property
    def passed(self) -> bool:
        """非空且没有任何阻断问题 ⇒ 才可视为有效批准来源。"""
        return bool(self.activeRules) and not self.issues

    def issueCodes(self) -> tuple[str, ...]:
        return tuple(sorted({issue.code for issue in self.issues}))

    def asDict(self) -> dict[str, object]:
        return {
            "path": self.path,
            "asOfUtc": self.asOf.isoformat(timespec="seconds"),
            "rulesCount": self.rulesCount,
            "activeRules": [rule.trace() for rule in self.activeRules],
            "issueCodes": list(self.issueCodes()),
            "issues": [
                {
                    "code": issue.code,
                    "ruleCode": issue.ruleCode,
                    "formalVersion": issue.formalVersion,
                    "detail": issue.detail,
                }
                for issue in self.issues
            ],
            "passed": self.passed,
        }


_PURE_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _parseUtc(raw: str) -> datetime | None:
    """解析 UTC 时间（``YYYY-MM-DD`` 或带 UTC 偏移的 ISO-8601）；非法 ⇒ ``None``。

    ⚠️ 纯日期必须严格匹配 ``YYYY-MM-DD``（Python 3.12 的 ``fromisoformat`` 会把
    ``2026-12-10+08:00`` 当成带时间的无时区值 ⇒ 旧实现误判为 UTC）；其余输入
    必须显式带时区且偏移为 0。
    """
    text = (raw or "").strip()
    if not text:
        return None
    if _PURE_DATE.fullmatch(text):
        try:
            parsedDate = date.fromisoformat(text)
        except ValueError:
            return None
        return datetime.combine(parsedDate, time.min, tzinfo=UTC)
    candidate = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() != UTC.utcoffset(parsed):
        return None
    return parsed.astimezone(UTC)


def _validFields(item: object) -> tuple[dict[str, str] | None, str]:
    """校验六字段是否齐全且非空；失败 ⇒ ``(None, 缺失/非法字段说明)``。"""
    if not isinstance(item, dict):
        return None, "条目不是对象"
    values: dict[str, str] = {}
    for field in APPROVED_RULE_REQUIRED_FIELDS:
        raw = item.get(field)
        if not isinstance(raw, (str, int, float)) or isinstance(raw, bool):
            return None, f"字段 {field} 缺失或类型非法"
        text = str(raw).strip()
        if not text:
            return None, f"字段 {field} 为空"
        values[field] = text
    return values, ""


def _revocationTargets(
    raw: object, moment: datetime
) -> tuple[set[tuple[str, str]], list[RuleIssue]]:
    """解析顶层 ``revocations[]`` ⇒ ``(截至 asOf 已生效的被撤销键, 问题列表)``。

    非法撤销条目（缺字段 / 非 UTC）记 ``INVALID_REVOCATION``，并在能定位到
    ``ruleCode+formalVersion`` 时同样剔除该规则（fail-closed）；撤销时刻晚于
    ``asOf`` 的登记不提前生效（仍按原有效期窗口判定）。
    """
    if raw is None:
        return set(), []
    if not isinstance(raw, list):
        return set(), [RuleIssue(ISSUE_INVALID_REVOCATION, "revocations 必须是数组")]
    targets: set[tuple[str, str]] = set()
    issues: list[RuleIssue] = []
    for index, entry in enumerate(raw):
        if not isinstance(entry, dict):
            issues.append(
                RuleIssue(ISSUE_INVALID_REVOCATION, f"revocations[{index}] 不是对象")
            )
            continue
        ruleCode = str(entry.get("ruleCode") or "").strip()
        version = str(entry.get("formalVersion") or "").strip()
        revokedAtRaw = str(entry.get("revokedAtUtc") or "").strip()
        revokedBy = str(entry.get("revokedBy") or "").strip()
        revokedAt = _parseUtc(revokedAtRaw)
        if not ruleCode or not version or not revokedBy or revokedAt is None:
            issues.append(
                RuleIssue(
                    ISSUE_INVALID_REVOCATION,
                    f"revocations[{index}] 缺 ruleCode/formalVersion/revokedBy "
                    "或 revokedAtUtc 非 UTC",
                    ruleCode=ruleCode,
                    formalVersion=version,
                )
            )
            if ruleCode and version:
                targets.add((ruleCode, version))
            continue
        if revokedAt <= moment:
            targets.add((ruleCode, version))
    return targets, issues


def _entryRevoked(entry: object, asOf: datetime) -> tuple[bool, list[RuleIssue]]:
    """条目内可选 ``revokedAtUtc`` + ``revokedBy`` 的撤销判定。"""
    if not isinstance(entry, dict):
        return False, []
    rawAt = entry.get("revokedAtUtc")
    rawBy = entry.get("revokedBy")
    if rawAt in (None, "") and rawBy in (None, ""):
        return False, []
    ruleCode = str(entry.get("ruleCode") or "").strip()
    version = str(entry.get("formalVersion") or "").strip()
    revokedAt = _parseUtc(str(rawAt or ""))
    revokedBy = str(rawBy or "").strip()
    if revokedAt is None or not revokedBy:
        return True, [
            RuleIssue(
                ISSUE_INVALID_REVOCATION,
                "条目 revokedAtUtc 非 UTC 或 revokedBy 为空 ⇒ fail-closed 剔除",
                ruleCode=ruleCode,
                formalVersion=version,
            )
        ]
    if revokedAt <= asOf:
        return True, [
            RuleIssue(
                ISSUE_REVOKED,
                f"规则已于 {revokedAt.isoformat(timespec='seconds')} 撤销（by {revokedBy}）",
                ruleCode=ruleCode,
                formalVersion=version,
            )
        ]
    return False, []


@dataclass(frozen=True)
class _Candidate:
    order: int
    rule: ApprovedRule
    start: datetime
    end: datetime


def _overlaps(left: _Candidate, right: _Candidate) -> bool:
    return left.start < right.end and right.start < left.end


def _hasConflict(group: list[_Candidate]) -> str:
    """同 ruleCode 组的冲突判定（重叠窗口或同版本重复）⇒ 冲突说明，否则空串。"""
    versions: dict[str, int] = {}
    for item in group:
        versions[item.rule.formalVersion] = (
            versions.get(item.rule.formalVersion, 0) + 1
        )
    duplicated = [version for version, count in versions.items() if count > 1]
    if duplicated:
        return f"formalVersion 重复：{','.join(sorted(duplicated))}"
    for index, left in enumerate(group):
        for right in group[index + 1 :]:
            if _overlaps(left, right):
                return (
                    f"{left.rule.formalVersion} 与 {right.rule.formalVersion} "
                    "有效期重叠"
                )
    return ""


def validateApprovedRules(
    path: str, *, asOf: datetime | None = None
) -> ApprovedRuleValidation:
    """读取并校验 R13 规则登记；返回完整问题报告（不抛错、不吞错）。"""
    if asOf is None:
        moment = datetime.now(UTC)
    elif asOf.tzinfo is None:
        moment = asOf.replace(tzinfo=UTC)
    else:
        moment = asOf.astimezone(UTC)
    if not path:
        return ApprovedRuleValidation(
            path="", asOf=moment, rulesCount=0, activeRules=(),
            issues=(RuleIssue(ISSUE_FILE_MISSING, "未提供 --approved-rules 路径"),),
        )
    target = Path(path)
    if not target.is_file():
        return ApprovedRuleValidation(
            path=path, asOf=moment, rulesCount=0, activeRules=(),
            issues=(RuleIssue(ISSUE_FILE_MISSING, f"文件不存在：{path}"),),
        )
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return ApprovedRuleValidation(
            path=path, asOf=moment, rulesCount=0, activeRules=(),
            issues=(RuleIssue(ISSUE_INVALID_JSON, type(exc).__name__),),
        )
    if not isinstance(payload, dict):
        return ApprovedRuleValidation(
            path=path, asOf=moment, rulesCount=0, activeRules=(),
            issues=(RuleIssue(ISSUE_INVALID_SHAPE, "顶层必须是对象"),),
        )
    if payload.get("schemaVersion") != "v152-r13/1.0":
        return ApprovedRuleValidation(
            path=path, asOf=moment, rulesCount=0, activeRules=(),
            issues=(
                RuleIssue(
                    ISSUE_INVALID_SHAPE,
                    "schemaVersion 必须为 'v152-r13/1.0'（草稿/其它形状不得充当已批准）",
                ),
            ),
        )
    rawRules = payload.get("rules")
    if not isinstance(rawRules, list):
        return ApprovedRuleValidation(
            path=path, asOf=moment, rulesCount=0, activeRules=(),
            issues=(RuleIssue(ISSUE_INVALID_SHAPE, "rules 必须是数组"),),
        )
    if not rawRules:
        return ApprovedRuleValidation(
            path=path, asOf=moment, rulesCount=0, activeRules=(),
            issues=(
                RuleIssue(
                    ISSUE_EMPTY_RULES,
                    "rules=[]（业务尚未批准/发布任何规则）⇒ 无批准来源，不判通过",
                ),
            ),
        )

    revocationTargets, issues = _revocationTargets(payload.get("revocations"), moment)
    issues = list(issues)
    candidates: list[_Candidate] = []
    knownKeys: set[tuple[str, str]] = set()
    for order, raw in enumerate(rawRules):
        fields, problem = _validFields(raw)
        if fields is None:
            if not isinstance(raw, dict):
                issues.append(
                    RuleIssue(
                        ISSUE_INVALID_SHAPE,
                        f"rules[{order}] 不是对象（非 R13 形状/草稿列表）",
                    )
                )
                continue
            ruleCode = str(raw.get("ruleCode") or "").strip()
            version = str(raw.get("formalVersion") or "").strip()
            issues.append(
                RuleIssue(
                    ISSUE_MISSING_FIELDS, problem,
                    ruleCode=ruleCode, formalVersion=version,
                )
            )
            continue
        start = _parseUtc(fields["effectiveFromUtc"])
        end = _parseUtc(fields["effectiveToUtc"])
        rule = ApprovedRule(**fields)
        if start is None or end is None or start >= end:
            issues.append(
                RuleIssue(
                    ISSUE_INVALID_UTC_WINDOW,
                    "生效起止必须是 UTC 且 from < to（左闭右开）",
                    ruleCode=rule.ruleCode,
                    formalVersion=rule.formalVersion,
                )
            )
            continue
        key = (rule.ruleCode, rule.formalVersion)
        knownKeys.add(key)
        if key in revocationTargets:
            issues.append(
                RuleIssue(
                    ISSUE_REVOKED, "命中 revocations[] 撤销登记",
                    ruleCode=rule.ruleCode, formalVersion=rule.formalVersion,
                )
            )
            continue
        entryRevoked, entryIssues = _entryRevoked(raw, moment)
        issues.extend(entryIssues)
        if entryRevoked:
            continue
        candidates.append(_Candidate(order=order, rule=rule, start=start, end=end))

    # 冲突检测：同 ruleCode 重叠窗口 / 同版本重复 ⇒ 整组丢弃（fail-closed）
    conflictCodes: set[str] = set()
    grouped: dict[str, list[_Candidate]] = {}
    for candidate in candidates:
        grouped.setdefault(candidate.rule.ruleCode, []).append(candidate)
    for ruleCode, group in sorted(grouped.items()):
        reason = _hasConflict(group)
        if reason:
            conflictCodes.add(ruleCode)
            issues.append(
                RuleIssue(
                    ISSUE_CONFLICT,
                    reason,
                    ruleCode=ruleCode,
                    formalVersion=",".join(
                        item.rule.formalVersion for item in group
                    ),
                )
            )

    # 已登记撤销目标若在 rules 中不存在 ⇒ 报告（配置卫生问题）
    for targetKey in sorted(revocationTargets):
        if targetKey not in knownKeys:
            issues.append(
                RuleIssue(
                    ISSUE_REVOCATION_TARGET_UNKNOWN,
                    "撤销登记指向的规则号/版本不在 rules[] 中",
                    ruleCode=targetKey[0],
                    formalVersion=targetKey[1],
                )
            )

    active: list[ApprovedRule] = []
    for candidate in candidates:
        rule = candidate.rule
        if rule.ruleCode in conflictCodes:
            continue
        if moment >= candidate.end:
            issues.append(
                RuleIssue(
                    ISSUE_EXPIRED,
                    f"已于 {rule.effectiveToUtc} 失效（asOf={moment.isoformat()}）",
                    ruleCode=rule.ruleCode,
                    formalVersion=rule.formalVersion,
                )
            )
            continue
        if moment < candidate.start:
            issues.append(
                RuleIssue(
                    ISSUE_NOT_YET_EFFECTIVE,
                    f"尚未生效（from={rule.effectiveFromUtc}）",
                    ruleCode=rule.ruleCode,
                    formalVersion=rule.formalVersion,
                )
            )
            continue
        active.append(rule)

    return ApprovedRuleValidation(
        path=path,
        asOf=moment,
        rulesCount=len(rawRules),
        activeRules=tuple(active),
        issues=tuple(issues),
    )


def loadApprovedRules(
    path: str, *, asOf: datetime | None = None
) -> tuple[ApprovedRule, ...]:
    """读取 R13 交付的已批准规则；无有效批准来源 ⇒ 空元组（fail-closed）。

    ⚠️ 只有 ``validateApprovedRules(...).passed`` 为真才返回规则：任何问题
    （空表 / 缺字段 / 非法有效期 / 失效 / 冲突 / 撤销 / 非法撤销 / 未知撤销目标）
    都使整份登记 fail-closed ⇒ 调用方记 ``UNTRACEABLE``，不得挑剩余规则放行。
    """
    report = validateApprovedRules(path, asOf=asOf)
    return report.activeRules if report.passed else ()


def approvedRuleTraces(
    path: str, *, asOf: datetime | None = None
) -> tuple[str, ...]:
    """已批准规则的追溯串（每条一个，保持登记顺序）。"""
    return tuple(
        rule.trace() for rule in loadApprovedRules(path, asOf=asOf)
    )


def approvedRuleTrace(path: str, *, asOf: datetime | None = None) -> str:
    """已批准规则追溯串拼接（无批准来源 ⇒ 空串 ⇒ 规则相关变化记 UNTRACEABLE）。"""
    return ";".join(approvedRuleTraces(path, asOf=asOf))
