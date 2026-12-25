"""APP-01 · V1.5.1 A 线 · 低代码应用设计器 · **核心**（常量 / 闸门 / 扫描 / 摘要）。

设计原则（与任务书「禁止自行录入连接串、任意 SQL、脚本及未批准工具」对齐）：

1. **服务端是唯一事实源**：向导只提交「选择键」（发布版本号 / 对象编码 /
   指标编码 / 快照 ID / 模型配置 ID / 工具名 / 角色码 / 规则 code+version），
   其余字段（版本号、摘要、模型名、提示清单结构、查询口径）**全部由服务端
   从数据库推导** ⇒ 前端无法注入任意内容。
2. **获准资源白名单**：只有「已发布 / 已启用 / 只读白名单内」的资源才会出现在
   目录（catalog）里；前端只能从目录里选。
3. **越界即拒**：选择键必须命中获准清单，否则报**字段级**问题（field/reason/
   message/fixEntry），不静默丢弃、不回退到「全量资源」。
4. **凭据不入清单**：自由文本（提示模板内容）经凭据/连接串/SQL 特征扫描，
   命中即拒。
5. **过程态与内容态分离**：向导步骤写入 ``design`` 分区，**不参与**候选内容
   摘要 ⇒ 推进步骤不会作废既有评测批准；改了资源版本/提示词/规则才会作废。

模块划分（**每个文件 < 400 行**）：

- 本文件：常量、开关闸门、问题构造、凭据/SQL 扫描、配置摘要、载荷键收集；
- ``ai_application_designer_catalog``：获准资源目录；
- ``ai_application_designer_build``：选择键 ⇒ 清单（推导）/ 清单 ⇒ 选择键；
- ``ai_application_designer_draft``：预检（不写库）、幂等草稿保存、版本反解。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.config import getSettings
from app.domain.ai_application_models import AiApplicationDatasetRow
from app.domain.exceptions import ValidationError
from app.services.ai_application_manifest import (
    DESIGN_SECTION,
    SEVERITY_INCOMPLETE,
    SEVERITY_INVALID,
    manifestDigest,
)

#: 八步向导（顺序即任务书「建设顺序」）。
DESIGNER_STEPS: tuple[str, ...] = (
    "BASIC",
    "OBJECTS",
    "KNOWLEDGE_METRICS",
    "MODEL_PROMPT",
    "TOOLS",
    "ROLES",
    "TRIAL_EVAL",
    "PUBLISH",
)

#: 查询口径白名单（与清单校验一致）。
SUPPORTED_QUERY_KINDS: tuple[str, ...] = ("OVERDUE_OPEN_LINES", "RATIO_AGGREGATE")

#: **未选择口径**时清单里的兜底口径（只是占位 ⇒ 「待维护」清单里会列出
#: ``query.kind`` 缺口，发布闸门据此拦住 ⇒ 该占位永远不会进入已发布清单）。
DEFAULT_QUERY_KIND = "OVERDUE_OPEN_LINES"

#: 只读应用的「已关闭」状态口径（服务端常量 ⇒ 前端不可改写口径）。
DEFAULT_CLOSED_STATUSES: tuple[str, ...] = (
    "CLOSED",
    "CLOSE",
    "CANCELLED",
    "CANCELED",
    "已关闭",
)

#: 允许进入清单的**载荷字段名**（分子/分母指标字段）—— 标识符形态，
#: 且必须是数据集载荷里真实存在的键 ⇒ 不能是任意表达式/SQL 片段。
SAFE_FIELD_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")

#: 清单字段名（camelCase）→ 选择 DTO 字段名（snake_case）。
_SNAKE_OF: dict[str, str] = {
    "numeratorMetric": "numerator_metric",
    "denominatorMetric": "denominator_metric",
}

#: 凭据/连接串/私钥特征（命中即拒 ⇒ 凭据不入清单）。
_CREDENTIAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\b(password|passwd|pwd|secret|api[_-]?key|access[_-]?key|token)\s*[:=]"),
    re.compile(r"(?i)\b(jdbc|odbc|mongodb|redis|amqp|postgres(?:ql)?|mysql|mssql|oracle)\s*:\/\/"),
    re.compile(r"(?i)\b[a-z0-9._%+-]{1,64}:[^@\s/]{1,64}@[a-z0-9.-]{2,64}"),
    re.compile(r"(?i)\bsk-[A-Za-z0-9]{12,}"),
    re.compile(r"(?i)-----BEGIN\s+(RSA|OPENSSH|EC|DSA)?\s*PRIVATE KEY-----"),
)

#: 任意 SQL 片段特征（提示词里粘贴 SQL ⇒ 越界）。
_SQL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?is)\bselect\s+[\s\S]{1,200}?\bfrom\b"),
    re.compile(r"(?is)\binsert\s+into\b"),
    re.compile(r"(?is)\bupdate\s+[A-Za-z_][\w.]*\s+set\b"),
    re.compile(r"(?is)\bdelete\s+from\b"),
    re.compile(r"(?is)\bdrop\s+table\b"),
    re.compile(r"(?is)\btruncate\s+table\b"),
    re.compile(r"(?is)\balter\s+table\b"),
)


@dataclass(frozen=True)
class DesignerProblem:
    """字段级问题（与清单校验同一套形状）。

    ``severity`` 区分两类问题（APP-01 需求 2）：

    - ``INCOMPLETE``：**还没选 / 还是空** ⇒ 待维护 ⇒ **不抛异常**，随清单返回，
      向导允许继续推进（发布这一步才被拦住）；
    - ``INVALID``：**填了但不对**（非法枚举 / 资源失效 / 越界）⇒ 仍然 422。
    """

    field: str
    reason: str
    message: str
    fixEntry: str
    severity: str = SEVERITY_INVALID

    def asDict(self) -> dict[str, str]:
        return {
            "field": self.field,
            "reason": self.reason,
            "message": self.message,
            "fixEntry": self.fixEntry,
            "severity": self.severity,
        }


def designerEnabled() -> bool:
    """设计器入口开关（**每次读当前设置**，不在 import 期固化）。"""
    return bool(getSettings().enableAiAppDesigner)


def _problem(
    field: str,
    reason: str,
    message: str,
    fix: str,
    severity: str = SEVERITY_INVALID,
) -> DesignerProblem:
    return DesignerProblem(
        field=field,
        reason=reason,
        message=message,
        fixEntry=fix,
        severity=severity,
    )


def _incompleteProblem(
    field: str, reason: str, message: str, fix: str
) -> DesignerProblem:
    """「还没填」类问题（待维护）⇒ 不阻断向导推进。"""
    return _problem(field, reason, message, fix, severity=SEVERITY_INCOMPLETE)


def incompleteProblems(problems: list[DesignerProblem]) -> list[DesignerProblem]:
    """挑出「待维护」问题（其余为硬错误）。"""
    return [item for item in problems if item.severity == SEVERITY_INCOMPLETE]


def _raiseProblems(problems: list[DesignerProblem]) -> None:
    """**只有存在硬错误（INVALID）才抛**；待维护项不阻断向导推进。"""
    invalid = [item for item in problems if item.severity != SEVERITY_INCOMPLETE]
    if not invalid:
        return
    raise ValidationError(
        "设计器配置不合法",
        details={"errors": [item.asDict() for item in problems]},
    )


def containsCredentialLikeText(text: str) -> bool:
    """自由文本是否含凭据/连接串/私钥。"""
    return any(pattern.search(text) for pattern in _CREDENTIAL_PATTERNS)


def containsSqlLikeText(text: str) -> bool:
    """自由文本是否含任意 SQL 片段。"""
    return any(pattern.search(text) for pattern in _SQL_PATTERNS)


def designerConfigDigest(manifest: dict[str, Any]) -> str:
    """配置内容摘要（去掉向导过程态 ``design``）⇒ 幂等保存的判定键。"""
    stripped = {key: value for key, value in manifest.items() if key != DESIGN_SECTION}
    return manifestDigest(stripped)

# ---------------------------------------------------------------------------
# 载荷字段（分子/分母）—— 必须是数据集里真实存在的键
# ---------------------------------------------------------------------------


def collectPayloadKeys(rows: list[AiApplicationDatasetRow]) -> set[str]:
    """递归收集数据集载荷里的全部字符串键（供分子/分母白名单校验）。"""

    def walk(value: Any, out: set[str]) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                out.add(str(key))
                walk(item, out)
        elif isinstance(value, list):
            for item in value[:5]:
                walk(item, out)

    keys: set[str] = set()
    for row in rows:
        walk(row.payload or {}, keys)
    return keys
