"""P1-08 集成测试共享夹具（真实 PG 元数据 + D1–D7 / 生产两行数据集 + 清单）。

所有数据都落在真实表上（identity / semantic_release / business_object /
kpi_catalog / llm_config / agent_tool_config / ai_knowledge_snapshot /
ai_application_eval_report / ai_application_dataset_row）。外部依赖（LLM/Milvus/
Neo4j）不参与本包只读查询引擎。
"""

from __future__ import annotations

import copy
import hashlib
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.agent_orchestration_models import (
    AgentOrchestrationBinding,
    AgentOrchestrationProfile,
)
from app.domain.ai_application_models import (
    AiApplicationDatasetRow,
    AiApplicationEvalReport,
    AiKnowledgeSnapshot,
)
from app.domain.copilot_scenario_models import CopilotScenario
from app.domain.models import (
    AgentDefinition,
    AgentToolConfig,
    BusinessObject,
    DataDomain,
    KpiCatalog,
    LlmConfig,
    OntologyClass,
)
from app.domain.semantic_release_models import SemanticRelease
from app.models.rbac import Organization, Role, User, UserOrganization, UserRole
from app.services.ai_application_manifest import (
    BLOCKED_TOOL_CATEGORIES,
    MANIFEST_SCHEMA_VERSION,
    candidateDigest,
    knowledgeSnapshotDigest,
    manifestDigest,
)

ADMIN_HEADERS = {"X-User-Id": "p108-admin"}
PROC_HEADERS = {"X-User-Id": "p108-proc"}
PROC_AB_HEADERS = {"X-User-Id": "p108-proc-ab"}
PROD_HEADERS = {"X-User-Id": "p108-prod"}
DUAL_HEADERS = {"X-User-Id": "p108-dual"}
NONE_HEADERS = {"X-User-Id": "p108-none"}

BASE = "/api/v1/ai-applications"
PROC_APP = "procurement-readonly"
PROD_APP = "production-plan-attainment"
PROC_DATASET = "procurement_demo_v1"
PROD_DATASET = "production_plan_demo_v1"
PROC_SNAPSHOT = "ont06-policy-v1"
PROD_SNAPSHOT = "prod-plan-policy-v1"
PROC_REPORT = "EVAL-P108-PROC-V1"
PROD_REPORT = "EVAL-P108-PROD-V1"

ROLE_PROC = "P108_PROC_VIEWER"
ROLE_PROD = "P108_PROD_VIEWER"
MODEL_NAME = "p108-chat"
READONLY_TOOL = "pending_delivery_query"
WRITE_TOOL = "procurement_chase_create"

CLOSED_STATUSES = ["CLOSED", "CLOSE", "CANCELLED", "CANCELED", "已关闭"]

#: D1–D7 夹具（与任务书 §4 同口径；原始数据含来源/组织/关闭/单位/冲销）
PROCUREMENT_ORDERS: tuple[dict[str, Any], ...] = (
    {
        "sample": "D1", "org": "A", "poNo": "PO01", "poLine": "10",
        "supplierCode": "甲", "expectedDate": "2026-12-13", "orderQty": 100,
        "orderStatus": "OPEN", "unit": "件", "siteCode": "SITE_A",
        "receipts": [{"qty": 40}, {"qty": 30}],
    },
    {
        "sample": "D2", "org": "A", "poNo": "PO01", "poLine": "20",
        "supplierCode": "甲", "expectedDate": "2026-12-14", "orderQty": 50,
        "orderStatus": "OPEN", "unit": "件", "siteCode": "SITE_A",
        "receipts": [{"qty": 10}],
    },
    {
        "sample": "D3", "org": "A", "poNo": "PO02", "poLine": "10",
        "supplierCode": "乙", "expectedDate": "2026-12-12", "orderQty": 60,
        "orderStatus": "OPEN", "unit": "件", "siteCode": "SITE_A",
        "receipts": [{"qty": 60}],
    },
    {
        "sample": "D4", "org": "A", "poNo": "PO03", "poLine": "10",
        "supplierCode": "乙", "expectedDate": None, "orderQty": 20,
        "orderStatus": "OPEN", "unit": "件", "siteCode": "SITE_A",
        "receipts": [],
    },
    {
        "sample": "D5", "org": "B", "poNo": "PO01", "poLine": "10",
        "supplierCode": "甲", "expectedDate": "2026-12-12", "orderQty": 100,
        "orderStatus": "OPEN", "unit": "件", "siteCode": "SITE_B",
        "receipts": [{"qty": 20}],
    },
    {
        "sample": "D6", "org": "A", "poNo": "PO04", "poLine": "10",
        "supplierCode": "乙", "expectedDate": "2026-12-11", "orderQty": 80,
        "orderStatus": "OPEN", "unit": "件", "siteCode": "SITE_A",
        "receipts": [{"qty": 60}, {"qty": -10}],
    },
    {
        "sample": "D7", "org": "A", "poNo": "PO05", "poLine": "10",
        "supplierCode": "乙", "expectedDate": "2026-12-10", "orderQty": 20,
        "orderStatus": "CLOSED", "unit": "件", "siteCode": "SITE_A",
        "receipts": [],
    },
)

#: 生产计划达成率夹具：两行计划 100/50，完成 80/30；另含跨期间/零总计划/他单位样本
PRODUCTION_ROWS: tuple[dict[str, Any], ...] = (
    {
        "org": "PLANT", "rowKey": "line1",
        "payload": {"period": "2026-12", "siteCode": "PLANT1", "unit": "件",
                    "metrics": {"plan_qty": 100, "completed_qty": 80}},
    },
    {
        "org": "PLANT", "rowKey": "line2",
        "payload": {"period": "2026-12", "siteCode": "PLANT1", "unit": "件",
                    "metrics": {"plan_qty": 50, "completed_qty": 30}},
    },
    {
        "org": "PLANT", "rowKey": "line-cross-period",
        "payload": {"period": "2026-11", "siteCode": "PLANT1", "unit": "件",
                    "metrics": {"plan_qty": 999, "completed_qty": 0}},
    },
    {
        "org": "PLANT", "rowKey": "line-zero-plan",
        "payload": {"period": "2026-10", "siteCode": "PLANT1", "unit": "件",
                    "metrics": {"plan_qty": 0, "completed_qty": 0}},
    },
    {
        "org": "PLANT", "rowKey": "line-other-unit",
        "payload": {"period": "2026-12", "siteCode": "PLANT1", "unit": "箱",
                    "metrics": {"plan_qty": 1000, "completed_qty": 1000}},
    },
)


async def _first(session: AsyncSession, model: Any, *criteria: Any) -> Any:
    return (
        await session.execute(select(model).where(*criteria))
    ).scalars().first()


async def seedIdentityWorld(session: AsyncSession) -> dict[str, Any]:
    """种入组织/角色/用户/模型/工具/语义发布/对象/指标/快照/报告/数据集。

    与 integration/conftest 的公共 seed（工具/数据域/业务对象）幂等共存：
    已存在的行复用，避免同一测试库上的唯一键冲突。
    """
    orgs: dict[str, Organization] = {}
    for code in ("A", "B", "PLANT"):
        org = await _first(session, Organization, Organization.code == code)
        if org is None:
            org = Organization(code=code, name=f"组织{code}")
            session.add(org)
            await session.flush()
        orgs[code] = org

    roles: dict[str, Role] = {}
    for code in ("admin", ROLE_PROC, ROLE_PROD, "viewer"):
        role = await _first(session, Role, Role.code == code)
        if role is None:
            role = Role(code=code, name=code)
            session.add(role)
            await session.flush()
        roles[code] = role

    usersSpec = [
        ("p108-admin", "管理员", ["admin"], ["A"]),
        ("p108-proc", "采购A", [ROLE_PROC], ["A"]),
        ("p108-proc-ab", "采购AB", [ROLE_PROC], ["A", "B"]),
        ("p108-prod", "生产用户", [ROLE_PROD], ["PLANT"]),
        ("p108-dual", "双授权", [ROLE_PROC, ROLE_PROD], ["A", "PLANT"]),
        ("p108-none", "无权用户", ["viewer"], []),
    ]
    users: dict[str, User] = {}
    for username, display, roleCodes, orgCodes in usersSpec:
        user = await _first(session, User, User.username == username)
        if user is None:
            user = User(username=username, display_name=display, enabled=True)
            session.add(user)
            await session.flush()
        users[username] = user
        for code in roleCodes:
            existing = await _first(
                session,
                UserRole,
                UserRole.user_id == user.id,
                UserRole.role_id == roles[code].id,
            )
            if existing is None:
                session.add(UserRole(user_id=user.id, role_id=roles[code].id))
        for code in orgCodes:
            existing = await _first(
                session,
                UserOrganization,
                UserOrganization.user_id == user.id,
                UserOrganization.organization_id == orgs[code].id,
            )
            if existing is None:
                session.add(
                    UserOrganization(user_id=user.id, organization_id=orgs[code].id)
                )

    model = await _first(session, LlmConfig, LlmConfig.model_name == MODEL_NAME)
    if model is None:
        model = LlmConfig(
            model_name=MODEL_NAME,
            provider="deepseek",
            is_active=True,
            capability_type="chat",
            cost_per_1k_input=0,
            cost_per_1k_output=0,
        )
        session.add(model)
        await session.flush()

    schema = {
        "type": "object",
        "properties": {"q": {"type": "string"}},
        "additionalProperties": False,
    }
    readonlyTool = await _first(
        session, AgentToolConfig, AgentToolConfig.name == READONLY_TOOL
    )
    if readonlyTool is None:
        session.add(
            AgentToolConfig(
                name=READONLY_TOOL,
                description="待到货只读查询",
                data_object="PURCHASE_ORDER",
                data_layers=["DWD"],
                input_schema=schema,
                handler_kind="BUILTIN",
                handler_ref=READONLY_TOOL,
                arg_extractor_kind="material_search",
                enabled=True,
                version=1,
            )
        )
    writeTool = await _first(session, AgentToolConfig, AgentToolConfig.name == WRITE_TOOL)
    if writeTool is None:
        session.add(
            AgentToolConfig(
                name=WRITE_TOOL,
                description="催交单写工具（必须被屏蔽）",
                data_object="PURCHASE_ORDER",
                data_layers=["DWD"],
                input_schema=schema,
                handler_kind="BUILTIN",
                handler_ref=WRITE_TOOL,
                arg_extractor_kind="material_search",
                enabled=True,
                version=1,
            )
        )

    releaseManifest = {"schemaVersion": "v2", "classes": [], "metrics": [], "kpis": [], "domains": [], "joins": [], "businessObjects": []}
    releaseHash = hashlib.sha256(
        __import__("json").dumps(releaseManifest, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    release = await _first(
        session, SemanticRelease, SemanticRelease.version == "2026.12.1"
    )
    if release is None:
        release = SemanticRelease(
            domain_code=None,
            version="2026.12.1",
            status="ACTIVE",
            schema_version="v2",
            manifest_json=releaseManifest,
            manifest_hash=releaseHash,
            created_by="p108-admin",
        )
        session.add(release)
        await session.flush()

    domain = await _first(session, DataDomain, DataDomain.code == "PROCUREMENT")
    if domain is None:
        domain = DataDomain(code="PROCUREMENT", name="采购域", enabled=True, created_by="p108-admin")
        session.add(domain)
    prodDomain = await _first(session, DataDomain, DataDomain.code == "PRODUCTION")
    if prodDomain is None:
        prodDomain = DataDomain(code="PRODUCTION", name="生产域", enabled=True, created_by="p108-admin")
        session.add(prodDomain)
    await session.flush()

    for className, sourceTable, version in (
        ("PURCHASE_ORDER", "THBI.DWD_PURCHASE_ORDER_DTL", 1),
        ("PRODUCTION_PLAN", "THBI.MES_PRODUCTION_PLAN", 1),
    ):
        existing = await _first(
            session,
            OntologyClass,
            OntologyClass.class_name == className,
            OntologyClass.version == version,
        )
        if existing is None:
            session.add(
                OntologyClass(
                    class_name=className,
                    source_table=sourceTable,
                    version=version,
                    created_by="p108-admin",
                )
            )
    await session.flush()

    poObject = await _first(session, BusinessObject, BusinessObject.code == "PO")
    if poObject is None:
        poClass = await _first(
            session, OntologyClass, OntologyClass.class_name == "PURCHASE_ORDER"
        )
        session.add(
            BusinessObject(
                code="PO",
                name="采购订单",
                header_class_id=poClass.id if poClass else None,
                primary_domain_id="PROCUREMENT",
                created_by="p108-admin",
            )
        )
    planObject = await _first(session, BusinessObject, BusinessObject.code == "PRODUCTION_PLAN")
    if planObject is None:
        planClass = await _first(
            session, OntologyClass, OntologyClass.class_name == "PRODUCTION_PLAN"
        )
        session.add(
            BusinessObject(
                code="PRODUCTION_PLAN",
                name="生产计划",
                header_class_id=planClass.id if planClass else None,
                primary_domain_id="PRODUCTION",
                created_by="p108-admin",
            )
        )

    for kpiCode, kpiName, numerator, denominator, unit in (
        ("PROCUREMENT_OVERDUE_LINES", "采购逾期未交行数", "逾期未交行数", "有效未关闭行数", "件"),
        ("PRODUCTION_PLAN_ATTAINMENT", "生产计划达成率", "合计完成量", "合计计划量", "%"),
    ):
        existing = await _first(
            session,
            KpiCatalog,
            KpiCatalog.kpi_code == kpiCode,
            KpiCatalog.version == "v1.0",
        )
        if existing is None:
            session.add(
                KpiCatalog(
                    kpi_code=kpiCode,
                    kpi_name=kpiName,
                    version="v1.0",
                    status="PUBLISHED",
                    created_by="p108-admin",
                    numerator=numerator,
                    denominator=denominator,
                    unit=unit,
                )
            )

    snapshotRows = [
        AiKnowledgeSnapshot(
            snapshot_id=PROC_SNAPSHOT,
            item_key="policy-v1-art2",
            document_id="ont06_policy_v1.pdf",
            version_id="v1",
            locator="page:1;section:第二条",
            text="承诺到货日期早于工厂当地当天，且未交数量大于 0 的订单行，判定为逾期。",
            status="VALID",
            created_by="p108-admin",
        ),
        AiKnowledgeSnapshot(
            snapshot_id=PROC_SNAPSHOT,
            item_key="appendix-v1-overdue",
            document_id="ont06_appendix_v1.xlsx",
            version_id="v1",
            locator="sheet:逾期明细;cell:B2",
            text="A / PO01-10 / 2026-12-13 / 30",
            status="VALID",
            created_by="p108-admin",
        ),
        AiKnowledgeSnapshot(
            snapshot_id=PROD_SNAPSHOT,
            item_key="prod-plan-metric-def",
            document_id="production_plan_definition.md",
            version_id="v1",
            locator="section:计划达成率",
            text="达成率=合计完成量/合计计划量；总计划为0时显示无数据。",
            status="VALID",
            created_by="p108-admin",
        ),
    ]
    session.add_all(snapshotRows)

    for order in PROCUREMENT_ORDERS:
        rowKey = f"{order['org']}:{order['poNo']}:{order['poLine']}"
        existing = await _first(
            session,
            AiApplicationDatasetRow,
            AiApplicationDatasetRow.dataset_key == PROC_DATASET,
            AiApplicationDatasetRow.org_code == str(order["org"]),
            AiApplicationDatasetRow.row_key == rowKey,
        )
        if existing is None:
            session.add(
                AiApplicationDatasetRow(
                    dataset_key=PROC_DATASET,
                    org_code=str(order["org"]),
                    row_key=rowKey,
                    payload={
                        "sample": order["sample"],
                        "orgCode": order["org"],
                        "poNo": order["poNo"],
                        "poLine": order["poLine"],
                        "supplierCode": order["supplierCode"],
                        "expectedDate": order["expectedDate"],
                        "orderQty": order["orderQty"],
                        "orderStatus": order["orderStatus"],
                        "unit": order["unit"],
                        "siteCode": order["siteCode"],
                        "receipts": copy.deepcopy(order["receipts"]),
                    },
                    created_by="p108-admin",
                )
            )
    for row in PRODUCTION_ROWS:
        existing = await _first(
            session,
            AiApplicationDatasetRow,
            AiApplicationDatasetRow.dataset_key == PROD_DATASET,
            AiApplicationDatasetRow.org_code == str(row["org"]),
            AiApplicationDatasetRow.row_key == str(row["rowKey"]),
        )
        if existing is None:
            session.add(
                AiApplicationDatasetRow(
                    dataset_key=PROD_DATASET,
                    org_code=str(row["org"]),
                    row_key=str(row["rowKey"]),
                    payload=copy.deepcopy(row["payload"]),
                    created_by="p108-admin",
                )
            )
    await session.flush()

    procSnapshotDigest = knowledgeSnapshotDigest(
        [row for row in snapshotRows if row.snapshot_id == PROC_SNAPSHOT]
    )
    prodSnapshotDigest = knowledgeSnapshotDigest(
        [row for row in snapshotRows if row.snapshot_id == PROD_SNAPSHOT]
    )
    releaseItem = {
        "releaseId": release.id,
        "version": release.version,
        "manifestHash": release.manifest_hash,
    }
    procManifest = buildProcurementManifest(
        releaseItem=releaseItem,
        snapshotDigest=procSnapshotDigest,
        modelId=model.id,
        reportId=PROC_REPORT,
    )
    prodManifest = buildProductionManifest(
        releaseItem=releaseItem,
        snapshotDigest=prodSnapshotDigest,
        modelId=model.id,
        reportId=PROD_REPORT,
    )
    for reportId, digest, count, note in (
        (PROC_REPORT, candidateDigest(procManifest), 40, "隔离测试夹具（未代签 G3）"),
        (PROD_REPORT, candidateDigest(prodManifest), 2, "隔离测试夹具（未代签 G3）"),
    ):
        existing = await _first(
            session, AiApplicationEvalReport, AiApplicationEvalReport.report_id == reportId
        )
        if existing is None:
            session.add(
                AiApplicationEvalReport(
                    report_id=reportId,
                    candidate_digest=digest,
                    status="RECORDED",
                    sample_count=count,
                    approved_count=0,
                    note=note,
                    created_by="p108-admin",
                )
            )
    await session.commit()
    return {
        "modelId": model.id,
        "releaseItem": releaseItem,
        "releaseId": release.id,
        "procSnapshotDigest": procSnapshotDigest,
        "prodSnapshotDigest": prodSnapshotDigest,
        "procManifest": procManifest,
        "prodManifest": prodManifest,
        "users": users,
    }


def buildProcurementManifest(
    *,
    releaseItem: dict[str, Any],
    snapshotDigest: str,
    modelId: int,
    reportId: str | None,
    promptVersion: int = 1,
    toolVersion: int = 1,
    appKey: str = PROC_APP,
) -> dict[str, Any]:
    return {
        "schemaVersion": MANIFEST_SCHEMA_VERSION,
        "appKey": appKey,
        "organizationScope": None,
        "semanticRelease": {"items": [copy.deepcopy(releaseItem)], "emptyReason": None},
        "objects": {"items": [{"objectCode": "PO", "version": 1}], "emptyReason": None},
        "metrics": {
            "items": [{"metricCode": "PROCUREMENT_OVERDUE_LINES", "version": "v1.0"}],
            "emptyReason": None,
        },
        "knowledgeSnapshots": {
            "items": [{"snapshotId": PROC_SNAPSHOT, "snapshotDigest": snapshotDigest}],
            "emptyReason": None,
        },
        "tools": {
            "items": [{"name": READONLY_TOOL, "version": toolVersion}],
            "emptyReason": None,
            "blockedCategories": list(BLOCKED_TOOL_CATEGORIES),
        },
        "modelConfigs": {
            "items": [{"modelConfigId": modelId, "modelName": MODEL_NAME}],
            "emptyReason": None,
        },
        "promptTemplates": {
            "items": [
                {
                    "templateId": "procurement-readonly",
                    "version": promptVersion,
                    "content": "你是采购只读分析助手：只引用授权订单行与现行条款，不执行任何写动作。",
                }
            ],
            "emptyReason": None,
        },
        "rolePolicy": {"allowedRoles": [ROLE_PROC], "deniedRoles": []},
        "evaluationReports": (
            {"items": [{"reportId": reportId}], "emptyReason": None}
            if reportId
            else {"items": [], "emptyReason": "P1-09 正式批准题=0，未引用正式评测报告"}
        ),
        "actions": {
            "items": [],
            "emptyReason": "采购只读应用：动作集合为空（禁止询价/催交/审批/发送/写动作）",
        },
        "query": {
            "kind": "OVERDUE_OPEN_LINES",
            "dataset": PROC_DATASET,
            "defaultAsOfDate": "2026-12-14",
            "closedStatuses": list(CLOSED_STATUSES),
        },
    }


def buildProductionManifest(
    *,
    releaseItem: dict[str, Any],
    snapshotDigest: str,
    modelId: int,
    reportId: str | None,
    appKey: str = PROD_APP,
) -> dict[str, Any]:
    return {
        "schemaVersion": MANIFEST_SCHEMA_VERSION,
        "appKey": appKey,
        "organizationScope": "PLANT",
        "semanticRelease": {"items": [copy.deepcopy(releaseItem)], "emptyReason": None},
        "objects": {
            "items": [{"objectCode": "PRODUCTION_PLAN", "version": 1}],
            "emptyReason": None,
        },
        "metrics": {
            "items": [{"metricCode": "PRODUCTION_PLAN_ATTAINMENT", "version": "v1.0"}],
            "emptyReason": None,
        },
        "knowledgeSnapshots": {
            "items": [{"snapshotId": PROD_SNAPSHOT, "snapshotDigest": snapshotDigest}],
            "emptyReason": None,
        },
        "tools": {
            "items": [],
            "emptyReason": "指标聚合应用不绑定任何工具",
            "blockedCategories": list(BLOCKED_TOOL_CATEGORIES),
        },
        "modelConfigs": {
            "items": [{"modelConfigId": modelId, "modelName": MODEL_NAME}],
            "emptyReason": None,
        },
        "promptTemplates": {
            "items": [
                {
                    "templateId": "production-plan-attainment",
                    "version": 1,
                    "content": "只按清单指标配置展示计划达成率与期间/分子/分母/证据。",
                }
            ],
            "emptyReason": None,
        },
        "rolePolicy": {"allowedRoles": [ROLE_PROD], "deniedRoles": []},
        "evaluationReports": (
            {"items": [{"reportId": reportId}], "emptyReason": None}
            if reportId
            else {"items": [], "emptyReason": "P1-09 正式批准题=0，未引用正式评测报告"}
        ),
        "actions": {
            "items": [],
            "emptyReason": "生产指标只读应用：动作集合为空",
        },
        "query": {
            "kind": "RATIO_AGGREGATE",
            "dataset": PROD_DATASET,
            "metricCode": "PRODUCTION_PLAN_ATTAINMENT",
            "numeratorMetric": "completed_qty",
            "denominatorMetric": "plan_qty",
            "periodField": "period",
            "siteField": "siteCode",
            "unitField": "unit",
            "percent": True,
            "scale": 2,
            "requiredParameters": ["period", "siteCode", "unit"],
        },
    }


async def createAppViaApi(
    client: Any,
    *,
    appKey: str,
    name: str,
    organizationScope: str | None,
    owner: str = "p108-admin",
) -> dict[str, Any]:
    resp = await client.post(
        BASE,
        headers=ADMIN_HEADERS,
        json={
            "appKey": appKey,
            "name": name,
            "organizationScope": organizationScope,
            "owner": owner,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def addGrantViaApi(client: Any, appKey: str, subjectType: str, subjectKey: str) -> dict[str, Any]:
    resp = await client.post(
        f"{BASE}/{appKey}/grants",
        headers=ADMIN_HEADERS,
        json={"subjectType": subjectType, "subjectKey": subjectKey, "permission": "READ"},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def publishViaApi(
    client: Any,
    *,
    appKey: str,
    manifest: dict[str, Any],
    changeReason: str = "初始版本",
) -> dict[str, Any]:
    created = await client.post(
        f"{BASE}/{appKey}/versions",
        headers=ADMIN_HEADERS,
        json={"manifest": manifest, "changeReason": changeReason},
    )
    assert created.status_code == 201, created.text
    versionNo = created.json()["versionNo"]
    validated = await client.post(
        f"{BASE}/{appKey}/versions/{versionNo}/validate", headers=ADMIN_HEADERS
    )
    assert validated.status_code == 200, validated.text
    assert validated.json()["valid"] is True, validated.json()
    app = (
        await client.get(f"{BASE}/{appKey}", headers=ADMIN_HEADERS)
    ).json()
    published = await client.post(
        f"{BASE}/{appKey}/versions/{versionNo}/publish",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": app["revision"]},
    )
    assert published.status_code == 200, published.text
    return published.json()


async def setupProcurementApp(client: Any, world: dict[str, Any]) -> dict[str, Any]:
    app = await createAppViaApi(
        client, appKey=PROC_APP, name="采购只读问答", organizationScope=None
    )
    app = await addGrantViaApi(client, PROC_APP, "ROLE", ROLE_PROC)
    app = await publishViaApi(client, appKey=PROC_APP, manifest=world["procManifest"])
    return app


async def setupProductionApp(client: Any, world: dict[str, Any]) -> dict[str, Any]:
    app = await createAppViaApi(
        client, appKey=PROD_APP, name="生产计划达成率", organizationScope="PLANT"
    )
    app = await addGrantViaApi(client, PROD_APP, "ROLE", ROLE_PROD)
    app = await publishViaApi(client, appKey=PROD_APP, manifest=world["prodManifest"])
    return app


async def seedLegacyProcurementConfig(session: AsyncSession) -> None:
    """旧采购配置（供 T05 导出测试）：Agent / profile / 绑定（含一个写工具）/ 场景。"""
    agent = AgentDefinition(
        agent_code="PROCUREMENT_SOURCING",
        agent_name="采购寻源",
        data_domains=["PROCUREMENT"],
        data_layers=["DWD"],
        status="active",
        owner="procurement",
        version="v1.0",
        tool_name=READONLY_TOOL,
    )
    session.add(agent)
    await session.flush()
    profile = AgentOrchestrationProfile(
        agent_id=agent.id,
        instructions="你是采购只读分析助手（旧配置指令）。",
        enabled=True,
        revision=2,
    )
    session.add(profile)
    await session.flush()
    session.add_all(
        [
            AgentOrchestrationBinding(profile_id=profile.id, tool_name=READONLY_TOOL, enabled=True, sort_order=10),
            AgentOrchestrationBinding(profile_id=profile.id, tool_name=WRITE_TOOL, enabled=True, sort_order=20),
        ]
    )
    session.add(
        CopilotScenario(
            scenario_code="pending_delivery",
            name="待到货 / 逾期未到",
            description="只读场景",
            agent_code="PROCUREMENT_SOURCING",
            slot_schema=[],
            question_template="分析待到货情况",
            chips=[],
            required_role=ROLE_PROC,
            sort_order=10,
            enabled=True,
        )
    )
    await session.commit()


def manifestDigestOf(manifest: dict[str, Any]) -> str:
    return manifestDigest(manifest)


async def countRows(session: AsyncSession, table: str) -> int:
    from sqlalchemy import text

    await session.commit()
    value = (await session.execute(text(f"SELECT count(*) FROM {table}"))).scalar_one()
    await session.commit()
    return int(value)


async def snapshotList(session: AsyncSession, snapshotId: str) -> list[AiKnowledgeSnapshot]:
    rows = (
        await session.execute(
            select(AiKnowledgeSnapshot).where(AiKnowledgeSnapshot.snapshot_id == snapshotId)
        )
    ).scalars().all()
    return list(rows)
