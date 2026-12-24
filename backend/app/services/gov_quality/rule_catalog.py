"""GOV-01 · **质量联查规则清单**（七类 × 规则定义）。

这是什么
--------
质量联查的**规则清单**是本包的「口径 SSOT」：每条规则说清

- **查什么**（哪张表、哪个字段）；
- **对象是谁**（产出哪个统一对象键 —— 见 ``object_key.py``）；
- **版本是什么**（同一对象同一规则的**版本键** —— 决定去重粒度）；
- **谁来负责**（owner 怎么取 —— 责任部门 / 责任人）；
- **发现后怎么办**（severity + 处置建议 + 复检入口）。

为什么规则要「有清单」而不是散在代码里
------------------------------------
验收要求「**每类至少植入一正一反样例**」「**交付规则清单**」⇒ 规则必须是
**可枚举、可核对**的清单，而不是藏在 ``if`` 分支里的隐式逻辑。本模块把规则
做成**不可变数据**（``RuleSpec``），扫描器按清单驱动 ⇒ 「清单里没有的规则」
永远不会被执行（新增规则必须先进清单）。

⚠️ **只保存必要标识**：规则的 ``evidenceFields`` 只列**标识级**字段
（表名 / 列名 / 状态码 / 计数），**不含任何受限正文**（文档正文 / 回答正文 /
指标公式 / 连接串）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

# ---------------------------------------------------------------------------
# 七大类别（与任务书「建设顺序」逐条对应）
# ---------------------------------------------------------------------------

CATEGORY_DATA_QUALITY = "DATA_QUALITY"  # 一、数据空值与重复
CATEGORY_ASSET_OWNER = "ASSET_OWNER"  # 二、资产责任缺失
CATEGORY_ONTOLOGY_ISOLATION = "ONTOLOGY_ISOLATION"  # 三、本体孤立与失效映射
CATEGORY_DOCUMENT_STALE = "DOCUMENT_STALE"  # 四、文档过期或解析失败
CATEGORY_VECTOR_VERSION = "VECTOR_VERSION"  # 五、向量版本错位
CATEGORY_METRIC_DEPENDENCY = "METRIC_DEPENDENCY"  # 六、指标依赖失效
CATEGORY_ANSWER_EVIDENCE = "ANSWER_EVIDENCE"  # 七、回答证据缺失

#: 七类的固定顺序（前端分组 / 归档清单按此顺序输出）。
CATEGORY_ORDER: tuple[str, ...] = (
    CATEGORY_DATA_QUALITY,
    CATEGORY_ASSET_OWNER,
    CATEGORY_ONTOLOGY_ISOLATION,
    CATEGORY_DOCUMENT_STALE,
    CATEGORY_VECTOR_VERSION,
    CATEGORY_METRIC_DEPENDENCY,
    CATEGORY_ANSWER_EVIDENCE,
)

#: 类别中文名（前端 i18n 只覆盖界面文案；这里的名称是**归档口径**）。
CATEGORY_TITLES: dict[str, str] = {
    CATEGORY_DATA_QUALITY: "数据空值与重复",
    CATEGORY_ASSET_OWNER: "资产责任缺失",
    CATEGORY_ONTOLOGY_ISOLATION: "本体孤立与失效映射",
    CATEGORY_DOCUMENT_STALE: "文档过期或解析失败",
    CATEGORY_VECTOR_VERSION: "向量版本错位",
    CATEGORY_METRIC_DEPENDENCY: "指标依赖失效",
    CATEGORY_ANSWER_EVIDENCE: "回答证据缺失",
}

#: 单类检查状态（**未运行 ≠ 零问题** 的分离点）。
CHECK_STATE_OK = "OK"  # 跑了，且零问题
CHECK_STATE_FINDINGS = "FINDINGS"  # 跑了，且有问题
CHECK_STATE_NOT_RUN = "NOT_RUN"  # **没跑**（前提不具备 / 本类未启用）⇒ 不得记零
CHECK_STATE_ERROR = "ERROR"  # 跑了但出错 / 超时 ⇒ 不得记零

CHECK_STATES: tuple[str, ...] = (
    CHECK_STATE_OK,
    CHECK_STATE_FINDINGS,
    CHECK_STATE_NOT_RUN,
    CHECK_STATE_ERROR,
)


@dataclass(frozen=True, slots=True)
class RuleSpec:
    """一条**质量联查规则**的不可变定义。"""

    #: 规则键（稳定标识，去重与台账里的 ``rule_key``）。
    key: str
    #: 所属类别（七类之一）。
    category: str
    #: 规则标题（中文，**不含正文**）。
    title: str
    #: 严重度（HIGH / MEDIUM / LOW / INFO）。
    severity: str
    #: 产出对象的 kind（``class`` / ``property`` / ``document`` / ``metric`` /
    #: ``answer`` / ``business`` / ``join`` / ``relation``）。
    objectKind: str
    #: **版本键**的取法（同名函数名，见 ``checks.py``）：版本是「同一对象
    #: 同一规则」的**去重粒度** —— 同一对象同一规则的**不同版本**是**不同**
    #: 问题（对象已经变了 ⇒ 老问题不该被新问题顶掉）。
    versionOf: str
    #: 命中时产出的**标识级证据字段**（只列名字，不取正文）。
    evidenceFields: tuple[str, ...]
    #: 责任归属取法：``department`` = 责任部门；``user`` = 责任人；
    #: ``owner`` = ACL 归属（**不是**维护责任）；``none`` = 不派生。
    ownerFrom: str
    #: 处置建议（跳回有权维护页的动作提示）。
    remediation: str
    #: 「跳回有权维护页」的目标路由（**前端页面路由**；无对应页则为空）。
    #:
    #: ⚠️ 这里是**前端路由**，**不是** REST 接口路径 —— 两者长得像但不是一回事：
    #: 本体的属性 REST 接口是 ``/ontology/properties``，而它的**前端页面**
    #: 是 ``/ontology``（本体页的「属性」tab）与 ``/ontology-properties``
    #: （属性治理页）。写成 REST 路径 ⇒ 前端跳过去会落到 ``*`` 兜底路由
    #: ⇒ 「跳回有权维护页」形同虚设。
    maintenancePath: str = ""

    @property
    def categoryTitle(self) -> str:
        """类别中文名（未知类别回退为键本身 ⇒ 不静默吞掉新类别）。"""
        return CATEGORY_TITLES.get(self.category, self.category)


#: **规则清单**（七类，逐条对应任务书「建设顺序」）。
#:
#: ⚠️ 顺序 = 归档与前端分组的展示顺序；**清单即口径** ⇒ 新增规则必须先登记。
RULES: tuple[RuleSpec, ...] = (
    # 一、数据空值与重复
    RuleSpec(
        key="DQ_RULE_DUPLICATE",
        category=CATEGORY_DATA_QUALITY,
        title="同一张表同一列存在重复启用的质量规则",
        severity="MEDIUM",
        objectKind="class",
        versionOf="classVersion",
        evidenceFields=("table", "column", "ruleCodes"),
        ownerFrom="department",
        remediation="停用重复规则，只保留一条口径",
        maintenancePath="/data-quality",
    ),
    RuleSpec(
        key="DQ_SCORE_LOW",
        category=CATEGORY_DATA_QUALITY,
        title="质量评分低于阈值（空值 / 重复维度）",
        severity="MEDIUM",
        objectKind="class",
        versionOf="classVersion",
        evidenceFields=("table", "overallScore", "threshold"),
        ownerFrom="department",
        remediation="修数据后重算评分",
        maintenancePath="/data-quality",
    ),
    # 二、资产责任缺失
    RuleSpec(
        key="OWNER_MISSING",
        category=CATEGORY_ASSET_OWNER,
        title="资产缺少责任部门或责任人",
        severity="HIGH",
        objectKind="class",
        versionOf="classVersion",
        evidenceFields=("className", "missingFields"),
        ownerFrom="none",
        remediation="在本体类卡片补责任部门与责任人",
        maintenancePath="/ontology",
    ),
    # 三、本体孤立与失效映射
    RuleSpec(
        key="ONTOLOGY_ORPHAN",
        category=CATEGORY_ONTOLOGY_ISOLATION,
        title="本体类没有任何属性也没有任何关系（孤立对象）",
        severity="MEDIUM",
        objectKind="class",
        versionOf="classVersion",
        evidenceFields=("className", "propertyCount", "relationCount"),
        ownerFrom="department",
        remediation="补属性或删除孤立类",
        maintenancePath="/ontology",
    ),
    RuleSpec(
        key="MAPPING_INVALID",
        category=CATEGORY_ONTOLOGY_ISOLATION,
        title="实体映射指向不存在的本体类（失效映射）",
        severity="HIGH",
        objectKind="class",
        versionOf="classVersion",
        evidenceFields=("entityType", "sourceCode", "targetClass"),
        ownerFrom="department",
        remediation="修正映射指向或补建目标类",
        maintenancePath="/entity-mapping",
    ),
    # 四、文档过期或解析失败
    RuleSpec(
        key="DOCUMENT_EXPIRED",
        category=CATEGORY_DOCUMENT_STALE,
        title="文档已过期或已归档",
        severity="LOW",
        objectKind="document",
        versionOf="documentVersion",
        evidenceFields=("documentId", "status", "effectiveDate"),
        ownerFrom="owner",
        remediation="确认是否需要换发新版本",
        maintenancePath="/documents",
    ),
    RuleSpec(
        key="DOCUMENT_PARSE_FAILED",
        category=CATEGORY_DOCUMENT_STALE,
        title="文档解析失败",
        severity="HIGH",
        objectKind="document",
        versionOf="documentVersion",
        evidenceFields=("documentId", "errorCode"),
        ownerFrom="owner",
        remediation="重跑解析或换解析引擎",
        maintenancePath="/documents",
    ),
    # 五、向量版本错位
    RuleSpec(
        key="VECTOR_MODEL_STALE",
        category=CATEGORY_VECTOR_VERSION,
        title="生效向量批次与当前嵌入模型不一致（换版未重建）",
        severity="HIGH",
        objectKind="document",
        versionOf="documentVersion",
        evidenceFields=("documentId", "runModel", "activeModel"),
        ownerFrom="owner",
        remediation="用当前嵌入模型重建向量",
        maintenancePath="/documents",
    ),
    # 六、指标依赖失效
    RuleSpec(
        key="METRIC_SOURCE_MISSING",
        category=CATEGORY_METRIC_DEPENDENCY,
        title="指标依赖的本体类已失效（墓碑 / 缺失）",
        severity="HIGH",
        objectKind="metric",
        versionOf="metricVersion",
        evidenceFields=("metricName", "missingClasses"),
        ownerFrom="owner",
        remediation="改挂有效类或下架指标",
        maintenancePath="/ontology",
    ),
    # 七、回答证据缺失
    RuleSpec(
        key="ANSWER_EVIDENCE_MISSING",
        category=CATEGORY_ANSWER_EVIDENCE,
        title="回答结论缺少证据绑定",
        severity="HIGH",
        objectKind="answer",
        versionOf="answerVersion",
        evidenceFields=("executionId", "claimCount", "evidenceCount"),
        ownerFrom="owner",
        remediation="补证据绑定后再发布结论",
        maintenancePath="/admin/wiki-pages",
    ),
)

#: 规则键 → 规则定义（不可变索引）。
RULES_BY_KEY: dict[str, RuleSpec] = {rule.key: rule for rule in RULES}

#: 规则键 → 类别（不可变索引）。
#:
#: ⚠️ 扫描器关单时需要「这条问题属于哪一类」⇒ 才能判断「本批次该类是否
#: 真的跑过」（跑过才能判「已修复」；没跑过 ⇒ 不记零、不关单）。
RULE_CATEGORY_BY_KEY: dict[str, str] = {
    rule.key: rule.category for rule in RULES
}


def ruleByKey(key: str) -> RuleSpec | None:
    """按规则键取规则定义；未知键返回 ``None``（**不抛异常**）。

    为什么返回 ``None`` 而不是抛：规则清单可能被**外部**扩展（下一批包
    追加规则），扫描器遇到未知键应当**跳过并记录**，而不是让整次扫描崩掉。
    """
    return RULES_BY_KEY.get(key)


def rulesOfCategory(category: str) -> tuple[RuleSpec, ...]:
    """取某类别的全部规则（按清单顺序）。"""
    return tuple(rule for rule in RULES if rule.category == category)


def categorySummary() -> tuple[dict[str, object], ...]:
    """逐类摘要（规则数 + 类别名）—— 归档「规则清单」交付物用。"""
    return tuple(
        {
            "category": category,
            "title": CATEGORY_TITLES.get(category, category),
            "ruleCount": len(rulesOfCategory(category)),
            "ruleKeys": tuple(rule.key for rule in rulesOfCategory(category)),
        }
        for category in CATEGORY_ORDER
    )


__all__ = [
    "CATEGORY_ANSWER_EVIDENCE",
    "CATEGORY_ASSET_OWNER",
    "CATEGORY_DATA_QUALITY",
    "CATEGORY_DOCUMENT_STALE",
    "CATEGORY_METRIC_DEPENDENCY",
    "CATEGORY_ORDER",
    "CATEGORY_ONTOLOGY_ISOLATION",
    "CATEGORY_TITLES",
    "CATEGORY_VECTOR_VERSION",
    "CHECK_STATE_ERROR",
    "CHECK_STATE_FINDINGS",
    "CHECK_STATE_NOT_RUN",
    "CHECK_STATE_OK",
    "CHECK_STATES",
    "RULES",
    "RULES_BY_KEY",
    "RULE_CATEGORY_BY_KEY",
    "RuleSpec",
    "categorySummary",
    "ruleByKey",
    "rulesOfCategory",
]
