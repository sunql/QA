"""APP-01 · 设计器 · **选择键 ⇒ 清单**（服务端推导）与 **清单 ⇒ 选择键**。

- 派生字段（版本号 / 摘要 / 模型名 / 口径常量）**只从生效表推导**；
- 选择键必须命中获准集合，否则抛字段级问题（不静默丢弃、不回退全量）；
- 自由文本（提示模板内容）过凭据 / 连接串 / SQL 特征扫描；
- ``design`` 分区记录向导步骤（**过程态**，不参与候选内容摘要）。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.ai_application_models import (
    AiApplication,
    AiApplicationDatasetRow,
    AiKnowledgeSnapshot,
)
from app.domain.ai_application_schemas import AiAppDesignerSelections
from app.domain.business_rule_models import BusinessRuleSet
from app.domain.exceptions import ValidationError
from app.domain.models import (
    AgentToolConfig,
    BusinessObject,
    KpiCatalog,
    LlmConfig,
    OntologyClass,
)
from app.domain.semantic_release_models import SemanticRelease
from app.models.rbac import Role
from app.services.agent_orchestration_validation import READ_ONLY_HANDLER_REFS
from app.services.ai_application_designer import (
    _SNAKE_OF,
    DEFAULT_CLOSED_STATUSES,
    DESIGNER_STEPS,
    SAFE_FIELD_PATTERN,
    SUPPORTED_QUERY_KINDS,
    DesignerProblem,
    _incompleteProblem,
    _problem,
    _raiseProblems,
    collectPayloadKeys,
    containsCredentialLikeText,
    containsSqlLikeText,
    incompleteProblems,
)
from app.services.ai_application_manifest import (
    BLOCKED_TOOL_CATEGORIES,
    DESIGN_SECTION,
    MANIFEST_SCHEMA_VERSION,
    PENDING_ISSUES_KEY,
    knowledgeSnapshotDigest,
)
from app.services.ai_application_rule_guard import ruleReferenceProblem


async def buildDesignerManifest(
    session: AsyncSession,
    app: AiApplication,
    selections: AiAppDesignerSelections,
) -> dict[str, Any]:
    """把「选择键」推导成完整清单。

    - 任何选择键必须命中获准资源，否则抛字段级问题（不静默丢弃）。
    - 客户端**不能**覆盖服务端推导字段（版本号 / 摘要 / 模型名 / 口径）。
    """
    problems: list[DesignerProblem] = []

    manifest: dict[str, Any] = {
        "schemaVersion": MANIFEST_SCHEMA_VERSION,
        "appKey": app.app_key,
        "organizationScope": app.organization_scope,
    }

    # --- 语义发布（已发布版本） -------------------------------------------
    if selections.release_id is None:
        manifest["semanticRelease"] = {
            "items": [],
            "emptyReason": "本应用不引用语义发布版本（空集不代表全量）",
        }
    else:
        release = await session.get(SemanticRelease, selections.release_id)
        if release is None or release.status not in ("ACTIVE", "ARCHIVED"):
            problems.append(
                _problem(
                    "semanticRelease.releaseId",
                    "SEMANTIC_RELEASE_NOT_PUBLISHED",
                    f"语义发布 {selections.release_id} 不存在或未发布",
                    "选择已发布（ACTIVE/ARCHIVED）的语义发布版本",
                )
            )
        else:
            manifest["semanticRelease"] = {
                "items": [
                    {
                        "releaseId": int(release.id),
                        "version": release.version,
                        "manifestHash": release.manifest_hash,
                    }
                ],
                "emptyReason": None,
            }

    # --- 本体对象 ---------------------------------------------------------
    objectItems: list[dict[str, Any]] = []
    for code in selections.object_codes:
        row = await session.get(BusinessObject, code)
        if row is None:
            problems.append(
                _problem(
                    "objects.objectCodes",
                    "OBJECT_NOT_FOUND",
                    f"业务对象 {code} 不存在",
                    "从目录中选择已存在的业务对象",
                )
            )
            continue
        version = 1
        if row.header_class_id is not None:
            cls = await session.get(OntologyClass, int(row.header_class_id))
            if cls is not None:
                version = int(cls.version)
        objectItems.append({"objectCode": row.code, "version": version})
    manifest["objects"] = (
        {"items": objectItems, "emptyReason": None}
        if objectItems
        else {"items": [], "emptyReason": "本应用不引用业务对象（空集不代表全量）"}
    )

    # --- 指标（PUBLISHED） ----------------------------------------------
    metricItems: list[dict[str, Any]] = []
    for selection in selections.metrics:
        stmt = select(KpiCatalog).where(
            KpiCatalog.kpi_code == selection.metric_code,
            KpiCatalog.status == "PUBLISHED",
        )
        if selection.version:
            stmt = stmt.where(KpiCatalog.version == selection.version)
        rows = (await session.execute(stmt.order_by(KpiCatalog.version))).scalars().all()
        if not rows:
            problems.append(
                _problem(
                    "metrics.metrics",
                    "METRIC_NOT_PUBLISHED",
                    f"指标 {selection.metric_code}"
                    + (f"@{selection.version}" if selection.version else "")
                    + " 不存在或未发布",
                    "选择已发布（PUBLISHED）的 KPI 指标",
                )
            )
            continue
        row = rows[-1]
        metricItems.append({"metricCode": row.kpi_code, "version": row.version})
    manifest["metrics"] = (
        {"items": metricItems, "emptyReason": None}
        if metricItems
        else {"items": [], "emptyReason": "本应用不引用指标（空集不代表全量）"}
    )

    # --- 知识快照 ---------------------------------------------------------
    snapshotItems: list[dict[str, Any]] = []
    now = datetime.now(UTC)
    for snapshotId in selections.snapshot_ids:
        rows = (
            await session.execute(
                select(AiKnowledgeSnapshot)
                .where(AiKnowledgeSnapshot.snapshot_id == snapshotId)
                .order_by(AiKnowledgeSnapshot.item_key)
            )
        ).scalars().all()
        if not rows:
            problems.append(
                _problem(
                    "knowledgeSnapshots.snapshotIds",
                    "KNOWLEDGE_SNAPSHOT_NOT_FOUND",
                    f"知识快照 {snapshotId} 不存在",
                    "选择目录中已登记的知识快照",
                )
            )
            continue
        invalid = [
            row.item_key
            for row in rows
            if row.status != "VALID"
            or (row.effective_to is not None and row.effective_to <= now)
        ]
        if invalid:
            problems.append(
                _problem(
                    "knowledgeSnapshots.snapshotIds",
                    "KNOWLEDGE_REF_INVALID",
                    f"知识快照 {snapshotId} 中条目已失效：{', '.join(invalid)}",
                    "更换为仍然有效的知识快照或重建快照",
                )
            )
            continue
        snapshotItems.append(
            {"snapshotId": snapshotId, "snapshotDigest": knowledgeSnapshotDigest(list(rows))}
        )
    manifest["knowledgeSnapshots"] = (
        {"items": snapshotItems, "emptyReason": None}
        if snapshotItems
        else {"items": [], "emptyReason": "本应用不引用知识快照（空集不代表全量）"}
    )

    # --- 获准工具（只读白名单） ------------------------------------------
    toolItems: list[dict[str, Any]] = []
    for name in selections.tool_names:
        row = (
            await session.execute(select(AgentToolConfig).where(AgentToolConfig.name == name))
        ).scalars().first()
        if row is None:
            problems.append(
                _problem(
                    "tools.toolNames",
                    "TOOL_NOT_FOUND",
                    f"工具 {name} 不在获准清单中",
                    "只能选择目录中列出的只读获准工具",
                )
            )
            continue
        if not row.enabled:
            problems.append(
                _problem(
                    "tools.toolNames",
                    "TOOL_DISABLED",
                    f"工具 {name} 已禁用",
                    "启用该工具或从清单移除",
                )
            )
            continue
        if row.handler_kind != "BUILTIN" or row.handler_ref not in READ_ONLY_HANDLER_REFS:
            problems.append(
                _problem(
                    "tools.toolNames",
                    "TOOL_NOT_READONLY",
                    f"工具 {name} 不在只读白名单内",
                    "只读应用只能引用目录中列出的只读工具",
                )
            )
            continue
        toolItems.append({"name": row.name, "version": int(row.version)})
    manifest["tools"] = {
        "items": toolItems,
        "emptyReason": None if toolItems else "本应用不绑定任何工具（空集不代表全量）",
        "blockedCategories": list(BLOCKED_TOOL_CATEGORIES),
    }

    # --- 模型（启用中的 chat/vision） -------------------------------------
    if selections.model_config_id is None:
        manifest["modelConfigs"] = {
            "items": [],
            "emptyReason": "本应用不绑定模型（空集不代表全量）",
        }
        problems.append(
            _incompleteProblem(
                "modelConfigs.modelConfigId",
                "MODEL_NOT_SELECTED",
                "未选择模型配置",
                "在向导第 4 步选择已启用的 chat/vision 模型配置",
            )
        )
    else:
        model = await session.get(LlmConfig, selections.model_config_id)
        if model is None or not model.is_active:
            problems.append(
                _problem(
                    "modelConfigs.modelConfigId",
                    "MODEL_DISABLED",
                    f"模型配置 {selections.model_config_id} 不存在或已停用",
                    "选择目录中已启用的模型配置",
                )
            )
        elif model.capability_type not in ("chat", "vision"):
            problems.append(
                _problem(
                    "modelConfigs.modelConfigId",
                    "MODEL_NOT_CHAT",
                    f"模型能力 {model.capability_type} 不支持问答",
                    "只读问答应用只能引用 chat/vision 能力模型",
                )
            )
        else:
            manifest["modelConfigs"] = {
                "items": [
                    {
                        "modelConfigId": int(model.id),
                        "modelName": model.model_name,
                    }
                ],
                "emptyReason": None,
            }

    # --- 提示模板（自由文本 ⇒ 凭据/SQL 扫描） ---------------------------
    promptItems: list[dict[str, Any]] = []
    content = selections.prompt_content
    if content is not None and content.strip():
        if containsCredentialLikeText(content):
            problems.append(
                _problem(
                    "promptTemplates.content",
                    "CREDENTIAL_IN_TEXT",
                    "提示模板内容疑似含凭据/连接串，已拒绝",
                    "移除凭据、连接串与私钥后重试（凭据不得进入应用清单）",
                )
            )
        elif containsSqlLikeText(content):
            problems.append(
                _problem(
                    "promptTemplates.content",
                    "SQL_IN_TEXT",
                    "提示模板内容疑似含任意 SQL，已拒绝",
                    "改为自然语言指令；数据访问一律走获准资源",
                )
            )
        else:
            promptItems.append(
                {
                    "templateId": selections.prompt_template_id or app.app_key,
                    "version": int(selections.prompt_version),
                    "content": content,
                }
            )
    else:
        problems.append(
            _incompleteProblem(
                "promptTemplates.content",
                "PROMPT_NOT_FILLED",
                "未填写提示模板内容",
                "在向导第 4 步填写提示模板内容（不得含凭据 / SQL）",
            )
        )
    manifest["promptTemplates"] = (
        {"items": promptItems, "emptyReason": None}
        if promptItems
        else {"items": [], "emptyReason": "本应用不绑定提示模板（空集不代表全量）"}
    )

    # --- 角色（目录内的角色码） ------------------------------------------
    allowedRoles: list[str] = []
    for code in selections.allowed_roles:
        role = (
            await session.execute(select(Role).where(Role.code == code))
        ).scalars().first()
        if role is None:
            problems.append(
                _problem(
                    "rolePolicy.allowedRoles",
                    "ROLE_NOT_FOUND",
                    f"角色 {code} 不存在",
                    "从目录中选择已存在的角色",
                )
            )
            continue
        allowedRoles.append(role.code)
    manifest["rolePolicy"] = {
        "allowedRoles": sorted(set(allowedRoles)),
        "deniedRoles": [],
        "emptyReason": None
        if allowedRoles
        else "本应用尚未指定可用角色（空集不代表全员可用）",
    }

    # --- 规则（RULE-01 已发布决策表；可选分区） --------------------------
    if selections.rule_code and selections.rule_version:
        rule = (
            await session.execute(
                select(BusinessRuleSet).where(
                    BusinessRuleSet.code == selections.rule_code,
                    BusinessRuleSet.version == selections.rule_version,
                )
            )
        ).scalars().first()
        if rule is None:
            problems.append(
                _problem(
                    "rules.code",
                    "RULE_NOT_FOUND",
                    f"决策表 {selections.rule_code}@{selections.rule_version} 不存在",
                    "选择目录中已发布的决策表",
                )
            )
        else:
            # 判定口径与发布前的清单校验**同一处**（退役 / 过期 / 尚未生效都拦下）。
            problem = ruleReferenceProblem(rule)
            if problem is not None:
                problems.append(
                    _problem(
                        "rules.code",
                        problem.reason,
                        problem.message,
                        "改选目录中当前已发布且在有效期内的决策表",
                    )
                )
            else:
                manifest["rules"] = {
                    "items": [
                        {"code": rule.code, "version": int(rule.version)}
                    ],
                    "emptyReason": None,
                }
    else:
        manifest["rules"] = {
            "items": [],
            "emptyReason": "本应用不引用决策表（空集不代表全量）",
        }

    # --- 查询口径 ---------------------------------------------------------
    manifest["query"] = await _buildQuery(session, selections, metricItems, problems)

    # --- 评测报告 ---------------------------------------------------------
    if selections.evaluation_report_id:
        manifest["evaluationReports"] = {
            "items": [{"reportId": selections.evaluation_report_id}],
            "emptyReason": None,
        }
    else:
        manifest["evaluationReports"] = {
            "items": [],
            "emptyReason": "未引用评测报告：正式评分结论待审核批准后补充",
        }

    # --- 动作（只读 ⇒ 空集） ---------------------------------------------
    manifest["actions"] = {
        "items": [],
        "emptyReason": "只读应用：动作集合为空（禁止询价/催交/审批/发送/写动作）",
    }

    # --- 向导过程态（不参与候选内容摘要） --------------------------------
    # 硬错误（填了但不对）⇒ 422；待维护项（还没填）⇒ 随清单落库，
    # 由 ``validateManifest`` 读回 ⇒ 预览可见、发布被拦住。
    _raiseProblems(problems)
    pending = incompleteProblems(problems)
    design: dict[str, Any] = {"step": selections.step or DESIGNER_STEPS[0]}
    if pending:
        design[PENDING_ISSUES_KEY] = [item.asDict() for item in pending]
    manifest[DESIGN_SECTION] = design
    return manifest


async def _buildQuery(
    session: AsyncSession,
    selections: AiAppDesignerSelections,
    metricItems: list[dict[str, Any]],
    problems: list[DesignerProblem],
) -> dict[str, Any]:
    """推导查询口径（数据集必须是已登记数据集；分子/分母必须是载荷真实字段）。

    ⚠️ **两类问题**（APP-01 需求 2）：
    - 「还没选 / 还是空」⇒ ``INCOMPLETE``（待维护）⇒ 不阻断向导推进；
    - 「填了但不对」（未登记数据集 / 非法字段名 / 不在载荷里）⇒ ``INVALID`` ⇒ 422。
    """
    kind = selections.query_kind
    if kind is None:
        problems.append(
            _incompleteProblem(
                "query.kind",
                "QUERY_INVALID",
                "未选择查询口径",
                "在向导第 7 步选择查询类型",
            )
        )
    elif kind not in SUPPORTED_QUERY_KINDS:
        problems.append(
            _problem(
                "query.kind",
                "QUERY_KIND_UNSUPPORTED",
                f"不支持的查询类型 {kind}",
                "使用受支持的查询类型（OVERDUE_OPEN_LINES / RATIO_AGGREGATE）",
            )
        )
        return {"kind": kind, "dataset": ""}

    dataset = (selections.dataset or "").strip()
    datasetRows = (
        await session.execute(
            select(AiApplicationDatasetRow).where(
                AiApplicationDatasetRow.dataset_key == dataset
            )
        )
    ).scalars().all()
    if not dataset:
        problems.append(
            _incompleteProblem(
                "query.dataset",
                "QUERY_INVALID",
                "未选择数据集",
                "从目录中选择已登记的数据集",
            )
        )
    elif not datasetRows:
        problems.append(
            _problem(
                "query.dataset",
                "DATASET_NOT_FOUND",
                f"数据集 {dataset} 未登记",
                "只能使用已登记的数据集（由受控 SELECT 源刷新）",
            )
        )

    # ⚠️ 未选口径时**不写占位值**（写空串）⇒ 清单层 ``_validateQuery`` 自己就会报
    # 「query.kind 缺失」⇒ 发布闸门**内容驱动**，不依赖清单里自带的待维护清单
    # （待维护清单可被客户端整份 manifest 覆盖剥离，占位值不会被）。
    query: dict[str, Any] = {"kind": kind or "", "dataset": dataset}
    if kind is None:
        # 口径未定 ⇒ 其余口径字段（分子/分母/基准日期）不推导，但缺口仍列为待维护。
        return query
    if kind == "OVERDUE_OPEN_LINES":
        query["closedStatuses"] = list(DEFAULT_CLOSED_STATUSES)
        if selections.default_as_of_date:
            query["defaultAsOfDate"] = selections.default_as_of_date
    else:
        metricCodes = {item["metricCode"] for item in metricItems}
        chosen = _selectedMetricCode(selections, metricCodes)
        if chosen is None and selections.query_metric_code:
            # 填了但不在已选指标里 ⇒ **值填了但不对** ⇒ 硬错误（422）
            problems.append(
                _problem(
                    "query.metricCode",
                    "METRIC_NOT_REFERENCED",
                    f"指标 {selections.query_metric_code} 不在第 3 步已选指标中",
                    "先选择指标，再配置比例口径（或改选已选中的指标）",
                )
            )
        elif chosen is None:
            # 还没填 ⇒ 待维护（不阻断推进，发布时拦住）
            problems.append(
                _incompleteProblem(
                    "query.metricCode",
                    "METRIC_NOT_REFERENCED",
                    "比例口径必须在第 3 步选中所引用的指标",
                    "先选择指标，再配置比例口径",
                )
            )
        else:
            query["metricCode"] = chosen
            version = next(
                (item["version"] for item in metricItems if item["metricCode"] == chosen),
                None,
            )
            if version:
                query["metricVersion"] = version
            payloadKeys = collectPayloadKeys(list(datasetRows))
            for field in ("numeratorMetric", "denominatorMetric"):
                value = getattr(selections, _SNAKE_OF[field])
                if not value:
                    problems.append(
                        _incompleteProblem(
                            f"query.{field}",
                            "QUERY_INVALID",
                            f"缺少 {field}",
                            "指定分子/分母字段（必须存在于该数据集载荷中）",
                        )
                    )
                    continue
                if not SAFE_FIELD_PATTERN.match(value):
                    problems.append(
                        _problem(
                            f"query.{field}",
                            "QUERY_INVALID",
                            f"{field} 不是合法字段名",
                            "只允许字母、数字与下划线组成的字段名",
                        )
                    )
                    continue
                if payloadKeys and value not in payloadKeys:
                    problems.append(
                        _problem(
                            f"query.{field}",
                            "FIELD_NOT_IN_DATASET",
                            f"{field}={value} 不在数据集 {dataset} 的载荷字段中",
                            "改用该数据集载荷中真实存在的字段名",
                        )
                    )
                    continue
                query[field] = value
    return query


def _selectedMetricCode(
    selections: AiAppDesignerSelections, metricCodes: set[str]
) -> str | None:
    """比例口径引用的指标（必须是已选指标之一）。"""
    if selections.query_metric_code:
        return (
            selections.query_metric_code
            if selections.query_metric_code in metricCodes
            else None
        )
    for item in selections.metrics:
        if item.metric_code in metricCodes:
            return item.metric_code
    return None


# ---------------------------------------------------------------------------
# 清单 → 选择（复制已发布版 / 恢复草稿）
# ---------------------------------------------------------------------------


def selectionsFromManifest(manifest: dict[str, Any]) -> AiAppDesignerSelections:
    """把清单反解成选择键（复制已发布版 ⇒ 新草稿起点）。"""
    if not isinstance(manifest, dict):
        raise ValidationError("清单不是对象", details={"field": "manifest"})

    def items(section: str) -> list[dict[str, Any]]:
        raw = manifest.get(section)
        if not isinstance(raw, dict):
            return []
        values = raw.get("items")
        return [item for item in values if isinstance(item, dict)] if isinstance(values, list) else []

    releaseItems = items("semanticRelease")
    modelItems = items("modelConfigs")
    promptItems = items("promptTemplates")
    ruleItems = items("rules")
    reportItems = items("evaluationReports")
    policy = manifest.get("rolePolicy")
    query = manifest.get("query")
    design = manifest.get(DESIGN_SECTION)

    return AiAppDesignerSelections(
        release_id=releaseItems[0].get("releaseId") if releaseItems else None,
        object_codes=[str(item.get("objectCode")) for item in items("objects")],
        metrics=[
            {"metricCode": str(item.get("metricCode")), "version": item.get("version")}
            for item in items("metrics")
        ],
        snapshot_ids=[str(item.get("snapshotId")) for item in items("knowledgeSnapshots")],
        model_config_id=modelItems[0].get("modelConfigId") if modelItems else None,
        prompt_template_id=str(promptItems[0].get("templateId")) if promptItems else None,
        prompt_version=int(promptItems[0].get("version") or 1) if promptItems else 1,
        prompt_content=str(promptItems[0].get("content")) if promptItems else None,
        tool_names=[str(item.get("name")) for item in items("tools")],
        allowed_roles=[str(role) for role in (policy or {}).get("allowedRoles", []) or []],
        rule_code=str(ruleItems[0].get("code")) if ruleItems else None,
        rule_version=int(ruleItems[0].get("version")) if ruleItems else None,
        query_kind=(query or {}).get("kind") or None,
        dataset=(query or {}).get("dataset"),
        default_as_of_date=(query or {}).get("defaultAsOfDate"),
        numerator_metric=(query or {}).get("numeratorMetric"),
        denominator_metric=(query or {}).get("denominatorMetric"),
        evaluation_report_id=str(reportItems[0].get("reportId")) if reportItems else None,
        step=str(design.get("step")) if isinstance(design, dict) else None,
    )
