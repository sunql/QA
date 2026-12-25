"""P1-08 · 应用清单规范化、摘要、差异与引用校验（纯逻辑 + DB 引用解析）。

设计要点：
- **稳定摘要**：递归按 key 排序、数组按规范化元素排序后做紧凑 JSON SHA-256；
  同一清单调整键顺序/数组顺序摘要不变，任一资源（如工具版本）变更摘要改变。
- **报告标识单独关联**：``candidateDigest`` = 去掉 ``evaluationReports`` 分区后的
  清单摘要；评测报告行保存该摘要 ⇒ 清单不存储自身摘要，避免自引用。
- **逐项引用与状态**：语义发布 / 对象 / 指标 / 知识快照 / 工具只读性 / 模型 /
  提示模板 / 角色策略 / 评测报告 / 查询配置逐项解析；错误带字段路径、原因码与修复入口。
- **空集永不代表全量**：任何资源分区为空时**必须**给出非空 ``emptyReason``。
"""

from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.ai_application_models import (
    AiApplication,
    AiApplicationEvalReport,
    AiKnowledgeSnapshot,
)
from app.domain.models import (
    AgentToolConfig,
    BusinessObject,
    KpiCatalog,
    LlmConfig,
    OntologyClass,
    Organization,
)
from app.domain.semantic_release_models import SemanticRelease
from app.services.agent_orchestration_validation import READ_ONLY_HANDLER_REFS

MANIFEST_SCHEMA_VERSION = "ai-app-manifest/v1"
SUPPORTED_QUERY_KINDS = frozenset({"OVERDUE_OPEN_LINES", "RATIO_AGGREGATE"})
BLOCKED_TOOL_CATEGORIES = ("RFQ", "CHASE", "APPROVAL", "SEND", "WRITE")

_RESOURCE_SECTIONS = (
    "semanticRelease",
    "objects",
    "metrics",
    "knowledgeSnapshots",
    "tools",
    "modelConfigs",
    "promptTemplates",
    "evaluationReports",
)

#: **可选**资源分区：只有清单里出现该键才校验。
#:
#: - ``rules``：APP-01 · V1.5.1 A 线接 RULE-01（决策表）。规则集归属 B 线，
#:   本包只**引用已发布规则**（code + version），不改规则契约；未选规则时
#:   整段缺省 ⇒ 既有清单逐字不变（摘要不变）。
#:
#: ⚠️ 可选分区**不得**加入 ``_RESOURCE_SECTIONS`` —— 那会让「缺分区」变成
#: 校验错误 ⇒ 所有既有清单（无该键）全部失效。
_OPTIONAL_RESOURCE_SECTIONS = ("rules",)

#: 向导过程态分区：只记录「走到第几步」，**不参与候选内容摘要**
#: ⇒ 步骤推进不会作废既有评测批准（配置内容变了才会）。
DESIGN_SECTION = "design"

#: 过程态分区里的「待维护项」键：向导**还没填完**的字段清单。
#:
#: ⚠️ 为什么清单要带它：发布闸门只认清单（``validateManifest``）⇒ 待维护项
#: 必须**随清单落库**，否则「只填了第 1 步」的草稿能在发布这一步蒙混过关。
PENDING_ISSUES_KEY = "pendingIssues"

#: 问题严重度：
#: - ``INCOMPLETE``：**还没填**（待维护）——向导允许继续推进，发布时拦住；
#: - ``INVALID``：**填了但不对**——当场阻断（预览 / 存草稿都 422）。
SEVERITY_INCOMPLETE = "INCOMPLETE"
SEVERITY_INVALID = "INVALID"

_WRITE_TOOL_MARKERS = (
    "rfq",
    "chase",
    "approve",
    "approval",
    "send",
    "submit",
    "write",
    "update",
    "delete",
    "create",
)

_FIX_ENTRIES: dict[str, str] = {
    "MANIFEST_INVALID": "提交对象形式的清单",
    "SCHEMA_VERSION_INVALID": "清单 schemaVersion 必须为 ai-app-manifest/v1",
    "APP_KEY_MISMATCH": "清单 appKey 必须与应用稳定键一致",
    "ORG_SCOPE_MISMATCH": "清单 organizationScope 必须与应用组织范围一致",
    "ORGANIZATION_NOT_FOUND": "在组织管理中创建该组织或调整应用 organizationScope",
    "SECTION_MISSING": "补齐资源分区（items 数组）",
    "EMPTY_REASON_REQUIRED": "空集必须显式填写 emptyReason，说明该应用不适用该资源的原因",
    "TOO_MANY_ITEMS": "该分区只允许引用一个项目",
    "SEMANTIC_RELEASE_NOT_FOUND": "选择已存在且已发布的语义发布版本（semantic_release.id）",
    "SEMANTIC_RELEASE_VERSION_MISMATCH": "更新清单 semanticRelease.version 与发布行一致",
    "SEMANTIC_RELEASE_HASH_MISMATCH": "更新清单 semanticRelease.manifestHash 与发布行一致",
    "SEMANTIC_RELEASE_NOT_PUBLISHED": "先激活语义发布（ACTIVE/ARCHIVED）后再引用",
    "OBJECT_NOT_FOUND": "选择已存在的业务对象编码（business_object.code）",
    "OBJECT_VERSION_MISMATCH": "更新对象版本引用与本体类 version 一致",
    "METRIC_NOT_FOUND": "选择已存在的 KPI 指标编码与版本（kpi_catalog）",
    "METRIC_NOT_PUBLISHED": "先发布该 KPI 指标（status=PUBLISHED）",
    "METRIC_DEPRECATED": "更换为未停用的指标版本",
    "KNOWLEDGE_SNAPSHOT_NOT_FOUND": "登记知识快照引用或修正 snapshotId",
    "KNOWLEDGE_REF_INVALID": "替换已撤销/过期的知识引用或重建快照",
    "KNOWLEDGE_DIGEST_MISMATCH": "更新清单 knowledgeSnapshots.snapshotDigest 与快照内容一致",
    "TOOL_NOT_FOUND": "在工具配置中登记该只读工具",
    "TOOL_DISABLED": "启用该工具或从清单移除",
    "TOOL_NOT_READONLY": "只读应用只能引用只读白名单内的 BUILTIN 工具",
    "TOOL_WRITE_CATEGORY": "写/审批/催交/询价/发送类工具禁止进入清单",
    "TOOL_VERSION_MISMATCH": "更新清单 tools.version 与工具配置当前版本一致",
    "DUPLICATE_TOOL": "移除重复的工具条目",
    "BLOCKED_CATEGORIES_INCOMPLETE": "在 tools.blockedCategories 声明全部写类屏蔽类别（RFQ/CHASE/APPROVAL/SEND/WRITE）",
    "MODEL_NOT_FOUND": "在模型配置中选择已存在的模型（llm_config.id）",
    "MODEL_DISABLED": "启用模型配置或更换模型",
    "MODEL_NOT_CHAT": "只读问答应用只能引用 chat/vision 能力模型",
    "MODEL_NAME_MISMATCH": "更新清单 modelName 与模型配置一致",
    "PROMPT_TEMPLATE_INVALID": "补齐 promptTemplates 的 templateId/version/content",
    "EVAL_REPORT_NOT_FOUND": "在评测报告中登记该 reportId（含 candidateDigest）",
    "EVAL_REPORT_REVOKED": "更换未撤销的评测报告",
    "EVAL_REPORT_CANDIDATE_MISMATCH": "重新评测并登记对应当前候选内容摘要的报告；旧评分不可放行",
    "ACTIONS_NOT_ALLOWED": "两只读应用的动作集合必须为空（items: []）",
    "ROLE_POLICY_INVALID": "rolePolicy.allowedRoles 必须为字符串数组",
    "QUERY_INVALID": "补齐 query.kind/dataset 与对应参数定义",
    "QUERY_KIND_UNSUPPORTED": "使用受支持的 query.kind（OVERDUE_OPEN_LINES / RATIO_AGGREGATE）",
    "METRIC_NOT_REFERENCED": "query.metricCode 必须出现在 metrics.items 中",
    "METRIC_VERSION_MISMATCH": "query.metricVersion 必须与 metrics.items 中该指标的 version 一致",
    "RULES_SECTION_INVALID": "补齐 rules.items 数组（每项含 code 与 version）",
    "RULE_NOT_FOUND": "选择已存在且已发布的决策表（business_rule_set 的 code 与 version）",
    "RULE_NOT_PUBLISHED": "先发布该决策表（status=PUBLISHED/ARCHIVED）后再引用",
    "RULE_VERSION_MISMATCH": "更新清单 rules.version 与规则集当前版本一致",
}


def makeIssue(field: str, reason: str, message: str) -> Issue:
    """对外暴露的问题构造器（设计器等包复用同一套字段/原因码/修复入口）。"""
    return _issue(field, reason, message)


@dataclass(frozen=True)
class Issue:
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


def _issue(field: str, reason: str, message: str) -> Issue:
    return Issue(field=field, reason=reason, message=message, fixEntry=_FIX_ENTRIES.get(reason, "修正该字段"))


def _incompleteIssue(field: str, reason: str, message: str) -> Issue:
    """「还没填」类问题（待维护）：不阻断向导推进，但拦住发布。"""
    return Issue(
        field=field,
        reason=reason,
        message=message,
        fixEntry=_FIX_ENTRIES.get(reason, "补齐该字段"),
        severity=SEVERITY_INCOMPLETE,
    )


def canonicalize(value: Any) -> Any:
    """递归规范化：dict 键排序；list 按规范化元素排序（清单数组均为集合语义）。"""
    if isinstance(value, dict):
        return {str(key): canonicalize(value[key]) for key in sorted(value, key=str)}
    if isinstance(value, list):
        normalized = [canonicalize(item) for item in value]
        normalized.sort(key=lambda item: _dumps(item))
        return normalized
    return value


def _dumps(value: Any) -> str:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def canonicalManifestJson(manifest: dict[str, Any]) -> str:
    return _dumps(canonicalize(manifest))


def manifestDigest(manifest: dict[str, Any]) -> str:
    """清单规范化摘要（SHA-256 小写十六进制）。"""
    return hashlib.sha256(canonicalManifestJson(manifest).encode("utf-8")).hexdigest()


def candidateDigest(manifest: dict[str, Any]) -> str:
    """候选内容摘要 = 去掉 ``evaluationReports`` 与 ``design`` 分区后的清单摘要。

    - ``evaluationReports``：报告引用自引用（报告行本身按候选摘要索引）。
    - ``design``：向导**过程态**（走到第几步）。步骤推进不改变配置内容 ⇒
      不得作废既有评测批准（否则「保存草稿换个步骤」会误伤已批准评测）。

    ⚠️ 这两个键之外的任何改动（资源版本、工具版本、提示模板、规则引用……）
      都会改变候选摘要 ⇒ 旧评测批准自动失效。
    """
    stripped = {
        key: value
        for key, value in manifest.items()
        if key not in ("evaluationReports", DESIGN_SECTION)
    }
    return manifestDigest(stripped)


def knowledgeSnapshotDigest(rows: list[Any]) -> str:
    """知识快照内容摘要（按 item_key 稳定排序）。"""
    items = [
        {
            "itemKey": row.item_key,
            "documentId": row.document_id,
            "versionId": row.version_id,
            "locator": row.locator,
            "text": row.text,
            "status": row.status,
        }
        for row in rows
    ]
    return manifestDigest({"items": items})


def diffManifests(before: Any, after: Any, path: str = "") -> list[dict[str, Any]]:
    """递归差异（字段路径 + 前后值）；数组按规范化整体比较。"""
    if isinstance(before, dict) and isinstance(after, dict):
        changes: list[dict[str, Any]] = []
        for key in sorted(set(before) | set(after)):
            child = f"{path}.{key}" if path else str(key)
            if key not in before:
                changes.append({"path": child, "before": None, "after": copy.deepcopy(after[key])})
            elif key not in after:
                changes.append({"path": child, "before": copy.deepcopy(before[key]), "after": None})
            else:
                changes.extend(diffManifests(before[key], after[key], child))
        return changes
    if _dumps(canonicalize(before)) != _dumps(canonicalize(after)):
        return [{"path": path or "$", "before": copy.deepcopy(before), "after": copy.deepcopy(after)}]
    return []


def _sectionItems(
    manifest: dict[str, Any], section: str, errors: list[Issue], warnings: list[Issue]
) -> list[Any] | None:
    raw = manifest.get(section)
    if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
        errors.append(_issue(section, "SECTION_MISSING", f"缺少 {section}.items 数组"))
        return None
    items = raw["items"]
    if not items:
        reason = raw.get("emptyReason")
        if not isinstance(reason, str) or not reason.strip():
            errors.append(
                _issue(
                    f"{section}.emptyReason",
                    "EMPTY_REASON_REQUIRED",
                    f"{section} 为空集时必须给出非空 emptyReason（空集不代表全量）",
                )
            )
        if section == "evaluationReports":
            warnings.append(
                _issue(
                    "evaluationReports",
                    "EVAL_REPORT_EMPTY",
                    "未引用评测报告：正式评分/G3 结论待 P1-09 批准后补充",
                )
            )
    return items


async def _validateSemanticRelease(
    session: AsyncSession,
    items: list[Any],
    errors: list[Issue],
) -> None:
    if len(items) > 1:
        errors.append(_issue("semanticRelease.items", "TOO_MANY_ITEMS", "semanticRelease 只允许引用一个发布版本"))
    for index, item in enumerate(items):
        base = f"semanticRelease.items[{index}]"
        if not isinstance(item, dict):
            errors.append(_issue(base, "SEMANTIC_RELEASE_NOT_FOUND", "语义发布引用必须为对象"))
            continue
        releaseId = item.get("releaseId")
        version = item.get("version")
        manifestHash = item.get("manifestHash")
        if not isinstance(releaseId, int) or releaseId <= 0:
            errors.append(_issue(f"{base}.releaseId", "SEMANTIC_RELEASE_NOT_FOUND", "releaseId 缺失或非法"))
            continue
        row = await session.get(SemanticRelease, releaseId)
        if row is None:
            errors.append(_issue(f"{base}.releaseId", "SEMANTIC_RELEASE_NOT_FOUND", f"语义发布 {releaseId} 不存在"))
            continue
        if version != row.version:
            errors.append(_issue(f"{base}.version", "SEMANTIC_RELEASE_VERSION_MISMATCH", f"版本应为 {row.version}"))
        if manifestHash != row.manifest_hash:
            errors.append(
                _issue(f"{base}.manifestHash", "SEMANTIC_RELEASE_HASH_MISMATCH", "发布快照摘要不一致")
            )
        if row.status not in ("ACTIVE", "ARCHIVED"):
            errors.append(
                _issue(f"{base}.releaseId", "SEMANTIC_RELEASE_NOT_PUBLISHED", f"语义发布当前状态 {row.status} 不可引用")
            )


async def _validateObjects(
    session: AsyncSession, items: list[Any], errors: list[Issue]
) -> None:
    for index, item in enumerate(items):
        base = f"objects.items[{index}]"
        if not isinstance(item, dict):
            errors.append(_issue(base, "OBJECT_NOT_FOUND", "对象引用必须为对象"))
            continue
        code = item.get("objectCode")
        version = item.get("version")
        if not isinstance(code, str) or not code:
            errors.append(_issue(f"{base}.objectCode", "OBJECT_NOT_FOUND", "objectCode 缺失"))
            continue
        if not isinstance(version, int) or version < 1:
            errors.append(_issue(f"{base}.version", "OBJECT_VERSION_MISMATCH", "对象版本必须为正整数"))
            continue
        obj = await session.get(BusinessObject, code)
        if obj is None:
            errors.append(_issue(f"{base}.objectCode", "OBJECT_NOT_FOUND", f"业务对象 {code} 不存在"))
            continue
        if obj.header_class_id is not None:
            cls = await session.get(OntologyClass, obj.header_class_id)
            if cls is not None and int(cls.version) != version:
                errors.append(
                    _issue(
                        f"{base}.version",
                        "OBJECT_VERSION_MISMATCH",
                        f"对象 {code} 本体版本为 {cls.version}，清单声明 {version}",
                    )
                )


async def _validateMetrics(
    session: AsyncSession, items: list[Any], errors: list[Issue]
) -> None:
    for index, item in enumerate(items):
        base = f"metrics.items[{index}]"
        if not isinstance(item, dict):
            errors.append(_issue(base, "METRIC_NOT_FOUND", "指标引用必须为对象"))
            continue
        code = item.get("metricCode")
        version = item.get("version")
        if not isinstance(code, str) or not code:
            errors.append(_issue(f"{base}.metricCode", "METRIC_NOT_FOUND", "metricCode 缺失"))
            continue
        if not isinstance(version, str) or not version:
            errors.append(_issue(f"{base}.version", "METRIC_NOT_FOUND", "指标版本必须为非空字符串"))
            continue
        row = (
            await session.execute(
                select(KpiCatalog).where(
                    KpiCatalog.kpi_code == code,
                    KpiCatalog.version == version,
                )
            )
        ).scalars().first()
        if row is None:
            errors.append(
                _issue(f"{base}.metricCode", "METRIC_NOT_FOUND", f"KPI 指标 {code}@{version} 不存在")
            )
            continue
        if row.status == "DEPRECATED":
            errors.append(_issue(f"{base}.metricCode", "METRIC_DEPRECATED", f"指标 {code} 已停用"))
        elif row.status != "PUBLISHED":
            errors.append(
                _issue(f"{base}.metricCode", "METRIC_NOT_PUBLISHED", f"指标 {code} 当前状态 {row.status} 未发布")
            )


async def _validateKnowledge(
    session: AsyncSession, items: list[Any], errors: list[Issue]
) -> None:
    for index, item in enumerate(items):
        base = f"knowledgeSnapshots.items[{index}]"
        if not isinstance(item, dict):
            errors.append(_issue(base, "KNOWLEDGE_SNAPSHOT_NOT_FOUND", "知识快照引用必须为对象"))
            continue
        snapshotId = item.get("snapshotId")
        if not isinstance(snapshotId, str) or not snapshotId:
            errors.append(_issue(f"{base}.snapshotId", "KNOWLEDGE_SNAPSHOT_NOT_FOUND", "snapshotId 缺失"))
            continue
        rows = (
            await session.execute(
                select(AiKnowledgeSnapshot)
                .where(AiKnowledgeSnapshot.snapshot_id == snapshotId)
                .order_by(AiKnowledgeSnapshot.item_key)
            )
        ).scalars().all()
        if not rows:
            errors.append(
                _issue(f"{base}.snapshotId", "KNOWLEDGE_SNAPSHOT_NOT_FOUND", f"知识快照 {snapshotId} 不存在")
            )
            continue
        now = datetime.now(UTC)
        for row in rows:
            expired = row.effective_to is not None and row.effective_to <= now
            if row.status != "VALID" or expired:
                errors.append(
                    _issue(
                        f"{base}.snapshotId",
                        "KNOWLEDGE_REF_INVALID",
                        f"知识引用 {row.item_key} 状态 {row.status} 或已过期",
                    )
                )
                break
        expectedDigest = item.get("snapshotDigest")
        if expectedDigest is not None and expectedDigest != knowledgeSnapshotDigest(list(rows)):
            errors.append(
                _issue(f"{base}.snapshotDigest", "KNOWLEDGE_DIGEST_MISMATCH", "知识快照摘要与内容不一致")
            )


def _isWriteLikeToolName(name: str) -> bool:
    lowered = name.lower()
    return any(marker in lowered for marker in _WRITE_TOOL_MARKERS)


async def _validateTools(
    session: AsyncSession,
    items: list[Any],
    section: dict[str, Any],
    errors: list[Issue],
) -> None:
    categories = section.get("blockedCategories")
    declared = set(categories) if isinstance(categories, list) else set()
    missing = [cat for cat in BLOCKED_TOOL_CATEGORIES if cat not in declared]
    if missing:
        errors.append(
            _issue(
                "tools.blockedCategories",
                "BLOCKED_CATEGORIES_INCOMPLETE",
                f"缺少屏蔽类别：{', '.join(missing)}",
            )
        )
    seen: set[str] = set()
    for index, item in enumerate(items):
        base = f"tools.items[{index}]"
        if not isinstance(item, dict):
            errors.append(_issue(base, "TOOL_NOT_FOUND", "工具引用必须为对象"))
            continue
        name = item.get("name")
        version = item.get("version")
        if not isinstance(name, str) or not name:
            errors.append(_issue(f"{base}.name", "TOOL_NOT_FOUND", "工具名缺失"))
            continue
        if name in seen:
            errors.append(_issue(f"{base}.name", "DUPLICATE_TOOL", f"工具 {name} 重复"))
        seen.add(name)
        if _isWriteLikeToolName(name):
            errors.append(
                _issue(f"{base}.name", "TOOL_WRITE_CATEGORY", f"工具 {name} 属于写/审批/催交/询价/发送类，禁止引用")
            )
        if not isinstance(version, int) or version < 1:
            errors.append(_issue(f"{base}.version", "TOOL_VERSION_MISMATCH", "工具版本必须为正整数"))
            continue
        row = (
            await session.execute(select(AgentToolConfig).where(AgentToolConfig.name == name))
        ).scalars().first()
        if row is None:
            errors.append(_issue(f"{base}.name", "TOOL_NOT_FOUND", f"工具 {name} 不存在"))
            continue
        if not row.enabled:
            errors.append(_issue(f"{base}.name", "TOOL_DISABLED", f"工具 {name} 已禁用"))
        if row.handler_kind != "BUILTIN" or row.handler_ref not in READ_ONLY_HANDLER_REFS:
            errors.append(
                _issue(f"{base}.name", "TOOL_NOT_READONLY", f"工具 {name} 不在只读白名单内")
            )
        if int(row.version) != version:
            errors.append(
                _issue(
                    f"{base}.version",
                    "TOOL_VERSION_MISMATCH",
                    f"工具 {name} 当前版本为 {row.version}，清单声明 {version}",
                )
            )


async def _validateModels(
    session: AsyncSession, items: list[Any], errors: list[Issue]
) -> None:
    if len(items) > 1:
        errors.append(_issue("modelConfigs.items", "TOO_MANY_ITEMS", "模型配置只允许引用一个"))
    for index, item in enumerate(items):
        base = f"modelConfigs.items[{index}]"
        if not isinstance(item, dict):
            errors.append(_issue(base, "MODEL_NOT_FOUND", "模型引用必须为对象"))
            continue
        modelId = item.get("modelConfigId")
        if not isinstance(modelId, int) or modelId <= 0:
            errors.append(_issue(f"{base}.modelConfigId", "MODEL_NOT_FOUND", "modelConfigId 缺失或非法"))
            continue
        row = await session.get(LlmConfig, modelId)
        if row is None:
            errors.append(_issue(f"{base}.modelConfigId", "MODEL_NOT_FOUND", f"模型配置 {modelId} 不存在"))
            continue
        if not row.is_active:
            errors.append(_issue(f"{base}.modelConfigId", "MODEL_DISABLED", f"模型配置 {modelId} 已停用"))
        if row.capability_type not in ("chat", "vision"):
            errors.append(
                _issue(f"{base}.modelConfigId", "MODEL_NOT_CHAT", f"模型能力 {row.capability_type} 不支持问答")
            )
        declaredName = item.get("modelName")
        if declaredName is not None and declaredName != row.model_name:
            errors.append(
                _issue(
                    f"{base}.modelName",
                    "MODEL_NAME_MISMATCH",
                    f"模型名应为 {row.model_name}",
                )
            )


def _validatePrompts(items: list[Any], errors: list[Issue]) -> None:
    for index, item in enumerate(items):
        base = f"promptTemplates.items[{index}]"
        if not isinstance(item, dict):
            errors.append(_issue(base, "PROMPT_TEMPLATE_INVALID", "提示模板必须为对象"))
            continue
        templateId = item.get("templateId")
        version = item.get("version")
        content = item.get("content")
        if not isinstance(templateId, str) or not templateId:
            errors.append(_issue(f"{base}.templateId", "PROMPT_TEMPLATE_INVALID", "templateId 缺失"))
        if not isinstance(version, int) or version < 1:
            errors.append(_issue(f"{base}.version", "PROMPT_TEMPLATE_INVALID", "模板版本必须为正整数"))
        if not isinstance(content, str) or not content.strip():
            errors.append(_issue(f"{base}.content", "PROMPT_TEMPLATE_INVALID", "模板内容不能为空"))


async def _validateEvalReports(
    session: AsyncSession,
    items: list[Any],
    candidate: str,
    errors: list[Issue],
) -> None:
    if len(items) > 1:
        errors.append(_issue("evaluationReports.items", "TOO_MANY_ITEMS", "评测报告只允许引用一个"))
    for index, item in enumerate(items):
        base = f"evaluationReports.items[{index}]"
        if not isinstance(item, dict) or not isinstance(item.get("reportId"), str) or not item["reportId"]:
            errors.append(_issue(f"{base}.reportId", "EVAL_REPORT_NOT_FOUND", "reportId 缺失"))
            continue
        reportId = item["reportId"]
        row = (
            await session.execute(
                select(AiApplicationEvalReport).where(AiApplicationEvalReport.report_id == reportId)
            )
        ).scalars().first()
        if row is None:
            errors.append(_issue(f"{base}.reportId", "EVAL_REPORT_NOT_FOUND", f"评测报告 {reportId} 不存在"))
            continue
        if row.status == "REVOKED":
            errors.append(_issue(f"{base}.reportId", "EVAL_REPORT_REVOKED", f"评测报告 {reportId} 已撤销"))
        if row.candidate_digest != candidate:
            errors.append(
                _issue(
                    f"{base}.reportId",
                    "EVAL_REPORT_CANDIDATE_MISMATCH",
                    "评测报告对应的候选内容摘要与当前清单不一致（资源/工具版本已变更），旧评分不可放行",
                )
            )


async def _validateRules(
    session: AsyncSession,
    items: list[Any],
    errors: list[Issue],
) -> None:
    """校验可选的规则分区（APP-01 · 接 RULE-01 已发布决策表）。

    只读引用：``{code, version}``；规则集必须存在且已发布/已归档。
    """
    from app.domain.business_rule_models import BusinessRuleSet

    for index, item in enumerate(items):
        base = f"rules.items[{index}]"
        if not isinstance(item, dict):
            errors.append(_issue(base, "RULE_NOT_FOUND", "规则引用必须为对象"))
            continue
        code = item.get("code")
        version = item.get("version")
        if not isinstance(code, str) or not code:
            errors.append(_issue(f"{base}.code", "RULE_NOT_FOUND", "规则编码缺失"))
            continue
        if not isinstance(version, int) or version < 1:
            errors.append(_issue(f"{base}.version", "RULE_VERSION_MISMATCH", "规则版本必须为正整数"))
            continue
        row = (
            await session.execute(
                select(BusinessRuleSet).where(
                    BusinessRuleSet.code == code,
                    BusinessRuleSet.version == version,
                )
            )
        ).scalars().first()
        if row is None:
            errors.append(_issue(f"{base}.code", "RULE_NOT_FOUND", f"决策表 {code}@{version} 不存在"))
            continue
        if row.status not in ("PUBLISHED", "ARCHIVED"):
            errors.append(
                _issue(
                    f"{base}.code",
                    "RULE_NOT_PUBLISHED",
                    f"决策表 {code}@{version} 当前状态 {row.status} 未发布",
                )
            )


def _validateRolePolicy(manifest: dict[str, Any], errors: list[Issue]) -> None:
    raw = manifest.get("rolePolicy")
    if not isinstance(raw, dict):
        errors.append(_issue("rolePolicy", "ROLE_POLICY_INVALID", "缺少 rolePolicy 分区"))
        return
    allowed = raw.get("allowedRoles")
    denied = raw.get("deniedRoles", [])
    if not isinstance(allowed, list) or any(not isinstance(r, str) or not r.strip() for r in allowed):
        errors.append(_issue("rolePolicy.allowedRoles", "ROLE_POLICY_INVALID", "allowedRoles 必须为字符串数组"))
        return
    if not isinstance(denied, list) or any(not isinstance(r, str) or not r.strip() for r in denied):
        errors.append(_issue("rolePolicy.deniedRoles", "ROLE_POLICY_INVALID", "deniedRoles 必须为字符串数组"))
    if not allowed:
        reason = raw.get("emptyReason")
        if not isinstance(reason, str) or not reason.strip():
            errors.append(
                _issue(
                    "rolePolicy.emptyReason",
                    "EMPTY_REASON_REQUIRED",
                    "allowedRoles 为空时须显式 emptyReason（空集不代表全员可用）",
                )
            )


def _validateActions(manifest: dict[str, Any], errors: list[Issue]) -> None:
    raw = manifest.get("actions")
    if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
        errors.append(_issue("actions", "SECTION_MISSING", "缺少 actions 分区"))
        return
    if raw["items"]:
        errors.append(_issue("actions.items", "ACTIONS_NOT_ALLOWED", "只读应用的动作集合必须为空"))
    elif not isinstance(raw.get("emptyReason"), str) or not raw["emptyReason"].strip():
        errors.append(
            _issue("actions.emptyReason", "EMPTY_REASON_REQUIRED", "空动作集合必须给出 emptyReason")
        )


def _validateQuery(manifest: dict[str, Any], errors: list[Issue]) -> None:
    """查询口径校验。

    ⚠️ **「缺失」= 待维护（INCOMPLETE）**，不是硬错误：向导第 1 步还没走到
    第 7 步时 query 必然不完整 ⇒ 预览不得因此 422，但发布仍被拦住
    （errors 非空 ⇒ ``valid`` 为 false）。
    「填了但不对」（不支持的查询类型 / 日期格式错 / 类型错）仍是 INVALID。
    """
    raw = manifest.get("query")
    if not isinstance(raw, dict):
        errors.append(_incompleteIssue("query", "QUERY_INVALID", "缺少 query 配置"))
        return
    kind = raw.get("kind")
    if not isinstance(kind, str) or not kind:
        errors.append(_incompleteIssue("query.kind", "QUERY_INVALID", "query.kind 缺失"))
        return
    if kind not in SUPPORTED_QUERY_KINDS:
        errors.append(_issue("query.kind", "QUERY_KIND_UNSUPPORTED", f"不支持的查询类型 {kind}"))
        return
    dataset = raw.get("dataset")
    if not isinstance(dataset, str) or not dataset.strip():
        errors.append(_incompleteIssue("query.dataset", "QUERY_INVALID", "query.dataset 缺失"))
    requireRefresh = raw.get("requireRefresh")
    if requireRefresh is not None and not isinstance(requireRefresh, bool):
        errors.append(
            _issue("query.requireRefresh", "QUERY_INVALID", "requireRefresh 必须为布尔值")
        )
    if kind == "OVERDUE_OPEN_LINES":
        defaultDate = raw.get("defaultAsOfDate")
        if defaultDate is not None:
            try:
                date.fromisoformat(str(defaultDate))
            except ValueError:
                errors.append(
                    _issue("query.defaultAsOfDate", "QUERY_INVALID", "defaultAsOfDate 必须为 YYYY-MM-DD")
                )
        closed = raw.get("closedStatuses", [])
        if not isinstance(closed, list) or any(not isinstance(s, str) for s in closed):
            errors.append(_issue("query.closedStatuses", "QUERY_INVALID", "closedStatuses 必须为字符串数组"))
    if kind == "RATIO_AGGREGATE":
        for field in ("numeratorMetric", "denominatorMetric"):
            value = raw.get(field)
            if not isinstance(value, str) or not value.strip():
                errors.append(_incompleteIssue(f"query.{field}", "QUERY_INVALID", f"query.{field} 缺失"))
        metricCode = raw.get("metricCode")
        if metricCode is not None:
            metricsSection = manifest.get("metrics")
            items = metricsSection.get("items", []) if isinstance(metricsSection, dict) else []
            codes = {
                item.get("metricCode")
                for item in items
                if isinstance(item, dict) and isinstance(item.get("metricCode"), str)
            }
            if metricCode not in codes:
                errors.append(
                    _issue(
                        "query.metricCode",
                        "METRIC_NOT_REFERENCED",
                        f"query.metricCode {metricCode} 未在 metrics.items 中声明",
                    )
                )
            declaredVersion = raw.get("metricVersion")
            if declaredVersion is not None:
                declaredItems = [
                    item
                    for item in items
                    if isinstance(item, dict) and item.get("metricCode") == metricCode
                ]
                expected = declaredItems[0].get("version") if declaredItems else None
                if not isinstance(declaredVersion, str) or not declaredVersion.strip():
                    errors.append(
                        _issue(
                            "query.metricVersion",
                            "QUERY_INVALID",
                            "query.metricVersion 必须为非空字符串",
                        )
                    )
                elif expected is not None and declaredVersion != expected:
                    errors.append(
                        _issue(
                            "query.metricVersion",
                            "METRIC_VERSION_MISMATCH",
                            f"指标 {metricCode} 版本应为 {expected}",
                        )
                    )


async def validateManifest(
    session: AsyncSession,
    app: AiApplication,
    manifest: Any,
) -> dict[str, Any]:
    """逐项校验清单引用/状态/只读性/报告摘要，返回结构化结果（不抛异常）。"""
    errors: list[Issue] = []
    warnings: list[Issue] = []
    if not isinstance(manifest, dict):
        errors.append(_issue("$", "MANIFEST_INVALID", "清单必须为对象"))
        return _result(manifest if isinstance(manifest, dict) else {}, errors, warnings)

    if manifest.get("schemaVersion") != MANIFEST_SCHEMA_VERSION:
        errors.append(
            _issue("schemaVersion", "SCHEMA_VERSION_INVALID", f"schemaVersion 必须为 {MANIFEST_SCHEMA_VERSION}")
        )
    if manifest.get("appKey") != app.app_key:
        errors.append(_issue("appKey", "APP_KEY_MISMATCH", f"清单 appKey 应为 {app.app_key}"))
    declaredOrg = manifest.get("organizationScope")
    if declaredOrg is not None and declaredOrg != app.organization_scope:
        errors.append(
            _issue("organizationScope", "ORG_SCOPE_MISMATCH", "清单 organizationScope 与应用不一致")
        )
    if app.organization_scope is not None:
        org = (
            await session.execute(
                select(Organization).where(Organization.code == app.organization_scope)
            )
        ).scalars().first()
        if org is None:
            errors.append(
                _issue("organizationScope", "ORGANIZATION_NOT_FOUND", f"组织 {app.organization_scope} 不存在")
            )

    sections: dict[str, list[Any] | None] = {}
    for section in _RESOURCE_SECTIONS:
        sections[section] = _sectionItems(manifest, section, errors, warnings)

    if sections["semanticRelease"] is not None:
        await _validateSemanticRelease(session, sections["semanticRelease"], errors)
    if sections["objects"] is not None:
        await _validateObjects(session, sections["objects"], errors)
    if sections["metrics"] is not None:
        await _validateMetrics(session, sections["metrics"], errors)
    if sections["knowledgeSnapshots"] is not None:
        await _validateKnowledge(session, sections["knowledgeSnapshots"], errors)
    if sections["tools"] is not None:
        await _validateTools(session, sections["tools"], manifest["tools"], errors)
    if sections["modelConfigs"] is not None:
        await _validateModels(session, sections["modelConfigs"], errors)
    if sections["promptTemplates"] is not None:
        _validatePrompts(sections["promptTemplates"], errors)
    if sections["evaluationReports"] is not None:
        await _validateEvalReports(
            session, sections["evaluationReports"], candidateDigest(manifest), errors
        )
    _validateRolePolicy(manifest, errors)
    _validateActions(manifest, errors)
    _validateQuery(manifest, errors)
    _validatePendingIssues(manifest, errors)
    for optional in _OPTIONAL_RESOURCE_SECTIONS:
        if optional not in manifest:
            continue
        raw = manifest.get(optional)
        if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
            errors.append(_issue(optional, "RULES_SECTION_INVALID", f"缺少 {optional}.items 数组"))
            continue
        items = raw["items"]
        if not items:
            reason = raw.get("emptyReason")
            if not isinstance(reason, str) or not reason.strip():
                errors.append(
                    _issue(
                        f"{optional}.emptyReason",
                        "EMPTY_REASON_REQUIRED",
                        f"{optional} 为空集时必须给出非空 emptyReason（空集不代表全量）",
                    )
                )
            continue
        await _validateRules(session, items, errors)
    return _result(manifest, errors, warnings)


def _validatePendingIssues(manifest: dict[str, Any], errors: list[Issue]) -> None:
    """向导「待维护项」⇒ 校验错误（发布闸门据此拦住未填完的草稿）。

    ⚠️ **为什么待维护项要随清单落库**：发布只认清单（``validateManifest``），
    清单里没有「还没填」的痕迹 ⇒ 「只填了第 1 步」的草稿就能蒙混发布。
    ⇒ 设计器把待维护项写进过程态分区 ``design.pendingIssues``，这里读回来。

    严重度恒为 ``INCOMPLETE``：它**不阻断**向导推进（预览 200），但
    ``errors`` 非空 ⇒ ``valid`` 为 false ⇒ 发布/校验不通过。
    """
    design = manifest.get(DESIGN_SECTION)
    if not isinstance(design, dict):
        return
    pending = design.get(PENDING_ISSUES_KEY)
    if not isinstance(pending, list):
        return
    for entry in pending:
        if not isinstance(entry, dict):
            continue
        field = str(entry.get("field") or "")
        reason = str(entry.get("reason") or "QUERY_INVALID")
        message = str(entry.get("message") or "")
        if not field or not message:
            continue
        # 修复入口沿用设计器写入清单时的原文（不重新按 reason 推导 ⇒ 不丢信息）
        fixEntry = str(entry.get("fixEntry") or "") or _FIX_ENTRIES.get(reason, "补齐该字段")
        errors.append(
            Issue(
                field=field,
                reason=reason,
                message=message,
                fixEntry=fixEntry,
                severity=SEVERITY_INCOMPLETE,
            )
        )


def _result(
    manifest: dict[str, Any], errors: list[Issue], warnings: list[Issue]
) -> dict[str, Any]:
    return {
        "valid": not errors,
        "manifestDigest": manifestDigest(manifest),
        "candidateDigest": candidateDigest(manifest),
        "checkedAt": datetime.now(UTC).isoformat(),
        "errors": [issue.asDict() for issue in errors],
        "warnings": [issue.asDict() for issue in warnings],
    }


def manifestReferenceSummary(manifest: dict[str, Any]) -> dict[str, Any]:
    """从清单提取运行/展示需要的引用摘要（不执行任何外部调用）。"""
    toolsSection = manifest.get("tools", {})
    toolNames = [
        item.get("name")
        for item in (toolsSection.get("items") or [])
        if isinstance(item, dict) and isinstance(item.get("name"), str)
    ]
    knowledgeIds: list[str] = []
    for entry in (manifest.get("knowledgeSnapshots", {}).get("items") or []):
        if isinstance(entry, dict) and isinstance(entry.get("snapshotId"), str):
            knowledgeIds.append(entry["snapshotId"])
    semanticVersion: str | None = None
    for entry in (manifest.get("semanticRelease", {}).get("items") or []):
        if isinstance(entry, dict) and isinstance(entry.get("version"), str):
            semanticVersion = entry["version"]
            break
    evalReportId: str | None = None
    for entry in (manifest.get("evaluationReports", {}).get("items") or []):
        if isinstance(entry, dict) and isinstance(entry.get("reportId"), str):
            evalReportId = entry["reportId"]
            break
    policy = manifest.get("rolePolicy") or {}
    allowedRoles = [r for r in (policy.get("allowedRoles") or []) if isinstance(r, str)]
    return {
        "toolNames": sorted(toolNames),
        "citationSnapshotIds": sorted(set(knowledgeIds)),
        "semanticReleaseVersion": semanticVersion,
        "evaluationReportId": evalReportId,
        "allowedRoles": sorted(set(allowedRoles)),
    }
