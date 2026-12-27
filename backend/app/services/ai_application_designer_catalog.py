"""APP-01 · 设计器 · **获准资源目录**（只列可选项，不含任何凭据）。

只列：已发布语义版本 / 已登记业务对象 / 已发布 KPI 指标 / 有效知识快照 /
启用中的 chat·vision 模型 / 已启用且在只读白名单内的工具 / 角色 /
已发布决策表（RULE-01） / 已登记数据集。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import distinct, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.ai_application_models import AiApplicationDatasetRow, AiKnowledgeSnapshot
from app.domain.business_rule_models import BusinessRuleSet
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
from app.services.ai_application_designer import DESIGNER_STEPS, SUPPORTED_QUERY_KINDS
from app.services.ai_application_manifest import knowledgeSnapshotDigest
from app.services.ai_application_rule_guard import ruleCatalogFlags


async def loadDesignerCatalog(session: AsyncSession) -> dict[str, Any]:
    """读取**已获准**的资源目录（只列可选项，不含任何凭据）。"""
    releases = (
        await session.execute(
            select(SemanticRelease)
            .where(SemanticRelease.status.in_(("ACTIVE", "ARCHIVED")))
            .order_by(SemanticRelease.version)
        )
    ).scalars().all()

    objects = (
        await session.execute(select(BusinessObject).order_by(BusinessObject.code))
    ).scalars().all()
    classIds = [row.header_class_id for row in objects if row.header_class_id is not None]
    classRows: dict[int, OntologyClass] = {}
    if classIds:
        for row in (
            await session.execute(select(OntologyClass).where(OntologyClass.id.in_(classIds)))
        ).scalars().all():
            classRows[int(row.id)] = row

    metrics = (
        await session.execute(
            select(KpiCatalog)
            .where(KpiCatalog.status == "PUBLISHED")
            .order_by(KpiCatalog.kpi_code, KpiCatalog.version)
        )
    ).scalars().all()

    snapshots = (
        await session.execute(
            select(AiKnowledgeSnapshot)
            .where(AiKnowledgeSnapshot.status == "VALID")
            .order_by(AiKnowledgeSnapshot.snapshot_id, AiKnowledgeSnapshot.item_key)
        )
    ).scalars().all()
    snapshotItems: dict[str, list[AiKnowledgeSnapshot]] = {}
    for row in snapshots:
        snapshotItems.setdefault(row.snapshot_id, []).append(row)

    models = (
        await session.execute(
            select(LlmConfig)
            .where(
                LlmConfig.is_active.is_(True),
                LlmConfig.capability_type.in_(("chat", "vision")),
            )
            .order_by(LlmConfig.model_name)
        )
    ).scalars().all()

    tools = (
        await session.execute(
            select(AgentToolConfig)
            .where(
                AgentToolConfig.enabled.is_(True),
                AgentToolConfig.handler_kind == "BUILTIN",
                AgentToolConfig.handler_ref.in_(sorted(READ_ONLY_HANDLER_REFS)),
            )
            .order_by(AgentToolConfig.name)
        )
    ).scalars().all()

    roles = (await session.execute(select(Role).order_by(Role.code))).scalars().all()

    rules = (
        await session.execute(
            select(BusinessRuleSet)
            .where(BusinessRuleSet.status.in_(("PUBLISHED", "ARCHIVED")))
            .order_by(BusinessRuleSet.code, BusinessRuleSet.version)
        )
    ).scalars().all()

    datasets = (
        await session.execute(
            select(distinct(AiApplicationDatasetRow.dataset_key)).order_by(
                AiApplicationDatasetRow.dataset_key
            )
        )
    ).scalars().all()

    now = datetime.now(UTC)
    catalog: dict[str, Any] = {
        "steps": list(DESIGNER_STEPS),
        "queryKinds": list(SUPPORTED_QUERY_KINDS),
        "semanticReleases": [
            {
                "releaseId": int(row.id),
                "version": row.version,
                "manifestHash": row.manifest_hash,
                "status": row.status,
                "label": f"{row.version}（{row.status}）",
            }
            for row in releases
        ],
        "objects": [
            {
                "objectCode": row.code,
                "name": row.name,
                "version": int(classRows[int(row.header_class_id)].version)
                if row.header_class_id is not None and int(row.header_class_id) in classRows
                else 1,
                "domain": row.primary_domain_id,
                "label": f"{row.code} · {row.name}",
            }
            for row in objects
        ],
        "metrics": [
            {
                "metricCode": row.kpi_code,
                "version": row.version,
                "name": row.kpi_name,
                "unit": row.unit,
                "label": f"{row.kpi_code}@{row.version} · {row.kpi_name}",
            }
            for row in metrics
        ],
        "knowledgeSnapshots": [
            {
                "snapshotId": snapshotId,
                "itemCount": len(rows),
                "snapshotDigest": knowledgeSnapshotDigest(rows),
                "expired": any(
                    row.effective_to is not None and row.effective_to <= now for row in rows
                ),
                "label": f"{snapshotId}（{len(rows)} 条）",
            }
            for snapshotId, rows in sorted(snapshotItems.items())
        ],
        "modelConfigs": [
            {
                "modelConfigId": int(row.id),
                "modelName": row.model_name,
                "provider": row.provider,
                "capabilityType": row.capability_type,
                "label": f"{row.model_name}（{row.capability_type}）",
            }
            for row in models
        ],
        "tools": [
            {
                "name": row.name,
                "version": int(row.version),
                "description": row.description,
                "label": f"{row.name}@{int(row.version)}",
            }
            for row in tools
        ],
        "roles": [
            {"roleCode": row.code, "name": row.name, "label": f"{row.code} · {row.name}"}
            for row in roles
        ],
        "rules": [
            {
                "code": row.code,
                "version": int(row.version),
                "name": row.name,
                "status": row.status,
                "label": f"{row.code}@{int(row.version)} · {row.name}",
                # 有效期与「是否可选」的提示标记（界面须据此禁用并给出中文说明）。
                # ⚠️ 判定基准日与发布侧**同一把尺**（guard 内部统一取 UTC 日期）。
                **ruleCatalogFlags(row),
            }
            for row in rules
        ],
        "datasets": [{"datasetKey": key, "label": key} for key in datasets],
    }
    return catalog
