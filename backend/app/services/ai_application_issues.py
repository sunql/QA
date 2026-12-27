"""P1-08 · 应用清单的**问题（Issue）**模型与待维护项读写。

从 ``ai_application_manifest`` 拆出来的独立小模块（清单校验文件已逼近体积上限）：

- ``Issue``：字段级问题（field / reason / message / fixEntry / severity）；
- 严重度：``INCOMPLETE``（待维护）/ ``INVALID``（硬错误）；
- ``pendingIssues()``：读清单过程态分区里的「待维护项」（设计器写入）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

#: 过程态分区里的「待维护项」键：向导**还没填完**的字段清单。
#:
#: ⚠️ 为什么清单要带它：发布闸门只认清单（``validateManifest``）⇒ 待维护项
#: 必须**随清单落库**，否则「只填了第 1 步」的草稿能在发布这一步蒙混过关。
PENDING_ISSUES_KEY = "pendingIssues"

#: 决策表引用的原因码（与 ``ai_application_rule_guard`` 共用同一套常量，
#: 避免两处各写一份字面量而漂移）。
REASON_RULE_NOT_PUBLISHED = "RULE_NOT_PUBLISHED"
REASON_RULE_RETIRED = "RULE_RETIRED"
REASON_RULE_EXPIRED = "RULE_EXPIRED"
REASON_RULE_NOT_EFFECTIVE = "RULE_NOT_EFFECTIVE"

#: 问题严重度：
#: - ``INCOMPLETE``：**还没填**（待维护）——向导允许继续推进，发布时拦住；
#: - ``INVALID``：**填了但不对**——当场阻断（预览 / 存草稿都 422）。
SEVERITY_INCOMPLETE = "INCOMPLETE"
SEVERITY_INVALID = "INVALID"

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
    REASON_RULE_NOT_PUBLISHED: "先发布该决策表（status=PUBLISHED）后再引用",
    REASON_RULE_RETIRED: "该决策表已退役（归档）⇒ 改选当前已发布版本；旧草稿与旧审批不得直接发布",
    REASON_RULE_EXPIRED: "该决策表已过有效期 ⇒ 重新发布或改选有效期内的版本",
    REASON_RULE_NOT_EFFECTIVE: "该决策表尚未到生效日 ⇒ 改选已生效的版本或等待生效",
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


def pendingIssues(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """清单过程态分区里的待维护项（**形状异常一律忽略** ⇒ 不制造假错误）。"""
    design = manifest.get("design")
    if not isinstance(design, dict):
        return []
    raw = design.get(PENDING_ISSUES_KEY)
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict)]


def pendingIssuesAsIssues(manifest: dict[str, Any]) -> list[Issue]:
    """清单里的待维护项 ⇒ 字段级问题（严重度恒为 ``INCOMPLETE``）。

    ⚠️ **为什么待维护项要随清单落库**：发布只认清单（``validateManifest``），
    清单里没有「还没填」的痕迹 ⇒ 「只填了第 1 步」的草稿就能蒙混发布。
    ⇒ 设计器把待维护项写进过程态分区 ``design.pendingIssues``，这里读回来。

    严重度恒为 ``INCOMPLETE``：它**不阻断**向导推进（预览 200），但
    ``errors`` 非空 ⇒ ``valid`` 为 false ⇒ 发布 / 校验不通过。
    """
    issues: list[Issue] = []
    for entry in pendingIssues(manifest):
        field = str(entry.get("field") or "")
        reason = str(entry.get("reason") or "QUERY_INVALID")
        message = str(entry.get("message") or "")
        if not field or not message:
            continue
        # 修复入口沿用设计器写入清单时的原文（不重新按 reason 推导 ⇒ 不丢信息）
        fixEntry = str(entry.get("fixEntry") or "") or _FIX_ENTRIES.get(reason, "补齐该字段")
        issues.append(
            Issue(
                field=field,
                reason=reason,
                message=message,
                fixEntry=fixEntry,
                severity=SEVERITY_INCOMPLETE,
            )
        )
    return issues
