"""P1-08 · T05 采购旧配置迁移（只读清单导出 / 预览 / 幂等导入）。

导出只读取现有采购域配置（Agent 定义 / 编排 profile 与工具绑定 / 工具配置 /
Copilot 场景），生成**只读清单草稿**：

- 只纳入只读白名单内、启用且非写类别的工具（屏蔽询价、催交、审批、发送及写工具）；
- 无适用资源显式空集并给出原因（空集不代表全量）；
- 导入按 ``manifestDigest`` 幂等：已存在同摘要版本 ⇒ 不新建重复版本；
- 只创建草稿/校验，不自动发布（禁止用占位值放行）。
"""

from __future__ import annotations

import copy
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.agent_orchestration_models import (
    AgentOrchestrationBinding,
    AgentOrchestrationProfile,
)
from app.domain.ai_application_models import AiApplication, AiApplicationVersion
from app.domain.ai_application_schemas import (
    ProcurementBlockedToolRead,
    ProcurementExportPreviewRead,
    ProcurementExportRead,
    ProcurementImportRead,
    ProcurementMigrationImportRequest,
    ProcurementPreviewRead,
    ValidationResultRead,
)
from app.domain.ai_application_schemas import (
    ProcurementMigrationPreviewRequest as _PreviewReq,
)
from app.domain.copilot_scenario_models import CopilotScenario
from app.domain.exceptions import ValidationError
from app.domain.models import AgentDefinition, AgentToolConfig
from app.domain.semantic_release_models import SemanticRelease
from app.services.agent_orchestration_validation import READ_ONLY_HANDLER_REFS
from app.services.ai_application_manifest import (
    BLOCKED_TOOL_CATEGORIES,
    MANIFEST_SCHEMA_VERSION,
    _isWriteLikeToolName,
    diffManifests,
    manifestDigest,
    validateManifest,
)
from app.services.ai_application_resolution import requireApplicationAdmin
from app.services.ai_application_service import AiApplicationService

PROCUREMENT_AGENT_PREFIX = "PROCUREMENT_"
DEFAULT_APP_KEY = "procurement-readonly"
DEFAULT_DATASET = "procurement_demo_v1"
DEFAULT_AS_OF_DATE = "2026-12-14"
CLOSED_STATUSES = ["CLOSED", "CLOSE", "CANCELLED", "CANCELED", "已关闭"]


def _emptySection(reason: str) -> dict[str, Any]:
    return {"items": [], "emptyReason": reason}


def _toolReason(row: AgentToolConfig | None, name: str) -> str | None:
    if _isWriteLikeToolName(name):
        return "WRITE_CATEGORY"
    if row is None:
        return "TOOL_NOT_FOUND"
    if not row.enabled:
        return "TOOL_DISABLED"
    if row.handler_kind != "BUILTIN" or row.handler_ref not in READ_ONLY_HANDLER_REFS:
        return "TOOL_NOT_READONLY"
    return None


class ProcurementMigrationService:
    def __init__(self, *, service: AiApplicationService | None = None) -> None:
        self._service = service or AiApplicationService()

    # ------------------------------------------------------------------
    # 导出
    # ------------------------------------------------------------------

    async def exportManifest(
        self, session: AsyncSession, actor: CurrentUser
    ) -> ProcurementExportRead:
        await requireApplicationAdmin(session, actor)
        agents = (
            await session.execute(
                select(AgentDefinition)
                .where(AgentDefinition.agent_code.like(f"{PROCUREMENT_AGENT_PREFIX}%"))
                .order_by(AgentDefinition.agent_code)
            )
        ).scalars().all()
        agentIds = [row.id for row in agents]
        profiles = (
            (
                await session.execute(
                    select(AgentOrchestrationProfile)
                    .where(AgentOrchestrationProfile.agent_id.in_(agentIds))
                    .order_by(AgentOrchestrationProfile.id)
                )
            ).scalars().all()
            if agentIds
            else []
        )
        profileIds = [row.id for row in profiles]
        bindings = (
            (
                await session.execute(
                    select(AgentOrchestrationBinding)
                    .where(AgentOrchestrationBinding.profile_id.in_(profileIds))
                    .order_by(AgentOrchestrationBinding.id)
                )
            ).scalars().all()
            if profileIds
            else []
        )
        scenarios = (
            await session.execute(
                select(CopilotScenario)
                .where(CopilotScenario.enabled.is_(True))
                .order_by(CopilotScenario.sort_order, CopilotScenario.id)
            )
        ).scalars().all()
        toolRows = (
            await session.execute(select(AgentToolConfig).order_by(AgentToolConfig.name))
        ).scalars().all()
        toolsByName = {row.name: row for row in toolRows}

        boundNames = sorted({binding.tool_name for binding in bindings})
        candidateNames = boundNames if boundNames else sorted(toolsByName.keys())
        readOnlyTools: list[dict[str, Any]] = []
        blockedTools: list[ProcurementBlockedToolRead] = []
        for name in candidateNames:
            row = toolsByName.get(name)
            reason = _toolReason(row, name)
            if reason is not None:
                blockedTools.append(ProcurementBlockedToolRead(name=name, reason=reason))
                continue
            readOnlyTools.append({"name": name, "version": int(row.version)})

        roles = sorted(
            {str(row.required_role) for row in scenarios if row.required_role}
        )
        promptItems = [
            {
                "templateId": f"{agent.agent_code}:profile",
                "version": int(profile.revision),
                "content": profile.instructions,
            }
            for profile, agent in (
                (p, next((a for a in agents if a.id == p.agent_id), None))
                for p in profiles
            )
            if agent is not None
        ]
        activeRelease = (
            await session.execute(
                select(SemanticRelease)
                .where(SemanticRelease.status == "ACTIVE")
                .order_by(SemanticRelease.id.desc())
            )
        ).scalars().first()
        semanticItems = (
            [
                {
                    "releaseId": activeRelease.id,
                    "version": activeRelease.version,
                    "manifestHash": activeRelease.manifest_hash,
                }
            ]
            if activeRelease is not None
            else []
        )
        manifest: dict[str, Any] = {
            "schemaVersion": MANIFEST_SCHEMA_VERSION,
            "appKey": DEFAULT_APP_KEY,
            "organizationScope": None,
            "semanticRelease": (
                {"items": semanticItems, "emptyReason": None}
                if semanticItems
                else _emptySection("当前无激活的语义发布版本")
            ),
            "objects": _emptySection("旧采购配置未声明业务对象版本引用"),
            "metrics": _emptySection("旧采购配置未声明指标版本引用"),
            "knowledgeSnapshots": _emptySection("旧采购配置未声明知识快照引用"),
            "tools": {
                "items": readOnlyTools,
                "emptyReason": None if readOnlyTools else "旧采购配置没有可用的只读工具绑定",
                "blockedCategories": list(BLOCKED_TOOL_CATEGORIES),
                "blockedTools": [item.model_dump() for item in blockedTools],
            },
            "modelConfigs": _emptySection("旧采购配置由请求传入 modelConfigId，未固定模型配置"),
            "promptTemplates": (
                {"items": promptItems, "emptyReason": None}
                if promptItems
                else _emptySection("旧采购配置没有启用中的采购编排 profile")
            ),
            "rolePolicy": (
                {"allowedRoles": roles, "deniedRoles": [], "emptyReason": None}
                if roles
                else {
                    "allowedRoles": [],
                    "deniedRoles": [],
                    "emptyReason": "旧采购配置未声明角色策略（按场景 required_role 控可见性）",
                }
            ),
            "evaluationReports": _emptySection("P1-09 正式批准题=0，未引用正式评测报告"),
            "actions": _emptySection("采购只读演示：动作集合为空，不开放催交/询价/审批/发送/写动作"),
            "query": {
                "kind": "OVERDUE_OPEN_LINES",
                "dataset": DEFAULT_DATASET,
                "defaultAsOfDate": DEFAULT_AS_OF_DATE,
                "closedStatuses": CLOSED_STATUSES,
                "requiredParameters": [],
            },
        }
        digest = manifestDigest(manifest)
        emptySections = [
            name
            for name in (
                "semanticRelease",
                "objects",
                "metrics",
                "knowledgeSnapshots",
                "tools",
                "modelConfigs",
                "promptTemplates",
                "evaluationReports",
            )
            if isinstance(manifest[name], dict) and not manifest[name].get("items")
        ]
        preview = ProcurementExportPreviewRead(
            manifest_digest=digest,
            read_only_tools=list(readOnlyTools),
            blocked_tools=blockedTools,
            blocked_categories=list(BLOCKED_TOOL_CATEGORIES),
            empty_sections=emptySections,
            legacy_counts={
                "agents": len(agents),
                "profiles": len(profiles),
                "scenarios": len(scenarios),
                "tools": len(toolRows),
            },
        )
        return ProcurementExportRead(manifest=manifest, manifest_digest=digest, preview=preview)

    # ------------------------------------------------------------------
    # 预览 / 导入
    # ------------------------------------------------------------------

    async def previewManifest(
        self,
        session: AsyncSession,
        dto: _PreviewReq,
        actor: CurrentUser,
    ) -> ProcurementPreviewRead:
        await requireApplicationAdmin(session, actor)
        manifest = copy.deepcopy(dto.manifest)
        appKey = dto.app_key or manifest.get("appKey")
        if not isinstance(appKey, str) or not appKey:
            raise ValidationError("预览需要 appKey", details={"field": "appKey"})
        app = (
            await session.execute(select(AiApplication).where(AiApplication.app_key == appKey))
        ).scalars().first()
        if app is None:
            app = AiApplication(
                app_key=appKey,
                name=appKey,
                organization_scope=manifest.get("organizationScope"),
                status="ACTIVE",
                revision=1,
                created_by=actor.userId,
            )
        validation = await validateManifest(session, app, manifest)
        diff = None
        if app.id is not None and app.active_version_id is not None:
            active = await session.get(AiApplicationVersion, app.active_version_id)
            if active is not None:
                changes = diffManifests(active.manifest or {}, manifest)
                from app.domain.ai_application_schemas import VersionDiffRead

                diff = VersionDiffRead(
                    from_version_no=active.version_no,
                    to_version_no=0,
                    from_digest=active.manifest_digest,
                    to_digest=validation["manifestDigest"],
                    changes=changes,
                )
        blocked = _blockedToolsFromManifest(manifest, validation)
        return ProcurementPreviewRead(
            manifest_digest=validation["manifestDigest"],
            validation=ValidationResultRead(**validation),
            diff=diff,
            blocked_tools=blocked,
        )

    async def importManifest(
        self,
        session: AsyncSession,
        dto: ProcurementMigrationImportRequest,
        actor: CurrentUser,
    ) -> ProcurementImportRead:
        await requireApplicationAdmin(session, actor)
        manifest = copy.deepcopy(dto.manifest)
        manifest["appKey"] = dto.app_key
        app = (
            await session.execute(
                select(AiApplication)
                .where(AiApplication.app_key == dto.app_key)
                .with_for_update()
            )
        ).scalars().first()
        if app is None:
            app = AiApplication(
                app_key=dto.app_key,
                name=dto.name,
                description="采购只读应用（迁移导入）",
                organization_scope=dto.organization_scope,
                owner=dto.owner,
                status="ACTIVE",
                revision=1,
                created_by=actor.userId,
                created_time=datetime.now(UTC),
            )
            session.add(app)
            await session.flush()
            await self._service._audit(
                session,
                app,
                actor,
                action="created",
                before=None,
                after={
                    "appKey": app.app_key,
                    "name": app.name,
                    "status": app.status,
                    "revision": app.revision,
                },
                eventAction="created",
            )
        if app.organization_scope is not None and manifest.get("organizationScope") is None:
            manifest["organizationScope"] = app.organization_scope
        digest = manifestDigest(manifest)
        existing = (
            await session.execute(
                select(AiApplicationVersion).where(
                    AiApplicationVersion.application_id == app.id,
                    AiApplicationVersion.manifest_digest == digest,
                )
            )
        ).scalars().first()
        if existing is not None:
            result = existing.validation_result or await validateManifest(session, app, manifest)
            await session.commit()
            return ProcurementImportRead(
                app_key=app.app_key,
                version_no=existing.version_no,
                created=False,
                status=existing.status,
                manifest_digest=existing.manifest_digest,
                validation=ValidationResultRead(**result),
            )
        maxNo = (
            await session.execute(
                select(func.coalesce(func.max(AiApplicationVersion.version_no), 0)).where(
                    AiApplicationVersion.application_id == app.id
                )
            )
        ).scalar_one()
        result = await validateManifest(session, app, manifest)
        version = AiApplicationVersion(
            application_id=app.id,
            version_no=int(maxNo) + 1,
            parent_version_id=app.active_version_id,
            status="VALIDATED" if result["valid"] else "DRAFT",
            manifest=manifest,
            manifest_digest=digest,
            validation_status="VALID" if result["valid"] else "INVALID",
            validated_digest=digest if result["valid"] else None,
            validation_result=result,
            change_reason=dto.change_reason or "采购旧配置迁移导入",
            created_by=actor.userId,
            revision=1,
            created_time=datetime.now(UTC),
        )
        session.add(version)
        await session.flush()
        await self._service._audit(
            session,
            app,
            actor,
            action="procurement_imported",
            before=None,
            after={
                "versionNo": version.version_no,
                "status": version.status,
                "manifestDigest": digest,
                "valid": result["valid"],
            },
            extra={"versionNo": version.version_no},
        )
        await session.commit()
        return ProcurementImportRead(
            app_key=app.app_key,
            version_no=version.version_no,
            created=True,
            status=version.status,
            manifest_digest=digest,
            validation=ValidationResultRead(**result),
        )


def _blockedToolsFromManifest(
    manifest: dict[str, Any], validation: dict[str, Any]
) -> list[ProcurementBlockedToolRead]:
    tools = manifest.get("tools") if isinstance(manifest.get("tools"), dict) else {}
    blocked: list[ProcurementBlockedToolRead] = []
    for item in tools.get("blockedTools") or []:
        if isinstance(item, dict) and isinstance(item.get("name"), str):
            blocked.append(
                ProcurementBlockedToolRead(
                    name=item["name"], reason=str(item.get("reason") or "BLOCKED")
                )
            )
    for issue in validation.get("errors", []):
        if issue["reason"] in (
            "TOOL_NOT_READONLY",
            "TOOL_WRITE_CATEGORY",
            "TOOL_DISABLED",
            "TOOL_NOT_FOUND",
        ):
            blocked.append(
                ProcurementBlockedToolRead(name=issue["field"], reason=issue["reason"])
            )
    return blocked
