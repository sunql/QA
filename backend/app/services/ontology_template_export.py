"""ONT-09 导出服务：当前生效版 → 版本化模板 JSON / Excel（只读）。

- 字段白名单构造（不含 object_owner / 凭据 / 数据源连接）；
- 文本经 ``redactSecrets`` 脱敏（URL userinfo / query 凭据 / 裸 sk- 密钥）；
- 非 admin 仅导出 object_owner ∈ user.departments 的类及其依赖闭包；
- 显式排除软删墓碑；排序确定（重复导出逐字节稳定）。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.models import (
    OntologyClass,
    OntologyJoin,
    OntologyProperty,
    OntologyRelation,
)
from app.infrastructure.security.redaction import redactSecrets
from app.schemas.ontology_template import (
    OntologyTemplate,
    TemplateClass,
    TemplateConstraints,
    TemplateJoin,
    TemplateProperty,
    TemplateRelation,
)
from app.services.ontology_template_excel import buildTemplateWorkbook
from app.services.ontology_template_service import (
    LiveSnapshot,
    OntologyTemplateService,
    _relationTypeText,
)
from app.services.ontology_template_validation import TEMPLATE_SCHEMA_VERSION

EXPORT_TEMPLATE_CODE = "ontology-export"
EXPORT_TEMPLATE_NAME = "本体导出"
EXPORT_TEMPLATE_VERSION = "1.0.0"


class OntologyTemplateExporter:
    """导出模板（脱敏 + 权限收窄）。"""

    def __init__(self, templateService: OntologyTemplateService | None = None) -> None:
        self._templateService = templateService or OntologyTemplateService()

    # ------------------------------------------------------------------
    # 导出（脱敏 + 权限收窄）
    # ------------------------------------------------------------------

    def _visibleLiveClasses(
        self, snapshot: LiveSnapshot, actor: CurrentUser
    ) -> list[OntologyClass]:
        live = list(snapshot.liveClasses)
        if "admin" in (actor.roles or ()):
            return live
        departments = {d.strip() for d in (actor.departments or ()) if d.strip()}
        visibleIds = {
            c.id for c in live
            if (c.object_owner or "").strip() in departments
        }
        # 父类不可见的类一并排除（避免导出指向无权父类的悬空继承）
        changed = True
        while changed:
            changed = False
            for c in live:
                if c.id not in visibleIds:
                    continue
                if c.parent_class_id is not None and c.parent_class_id not in visibleIds:
                    visibleIds.discard(c.id)
                    changed = True
        return [c for c in live if c.id in visibleIds]

    async def exportTemplate(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        *,
        templateCode: str = EXPORT_TEMPLATE_CODE,
        templateName: str = EXPORT_TEMPLATE_NAME,
        templateVersion: str = EXPORT_TEMPLATE_VERSION,
    ) -> OntologyTemplate:
        """按现行生效版导出模板（已排除密钥与无权资源）。"""
        snapshot = await self._templateService.loadLiveSnapshot(session)
        visibleClasses = self._visibleLiveClasses(snapshot, actor)
        visibleById = {c.id: c for c in visibleClasses}
        visibleIds = set(visibleById)

        props = (
            await session.execute(select(OntologyProperty).order_by(OntologyProperty.id))
        ).scalars().all()
        joins = (
            await session.execute(select(OntologyJoin).order_by(OntologyJoin.id))
        ).scalars().all()
        relations = (
            await session.execute(select(OntologyRelation).order_by(OntologyRelation.id))
        ).scalars().all()

        def _classCode(classId: int | None) -> str | None:
            if classId is None or classId not in visibleIds:
                return None
            return snapshot.classNamesById.get(classId)

        templateClasses = sorted(
            (
                TemplateClass(
                    code=c.class_name,
                    alias=_scrub(c.class_alias),
                    description=_scrub(c.description),
                    sourceTable=_scrub(c.source_table),
                    objectType=c.object_type,
                    parentCode=_classCode(c.parent_class_id),
                    responsibleDepartment=_scrub(c.responsible_department),
                    responsibleUser=_scrub(c.responsible_user),
                )
                for c in visibleClasses
            ),
            key=lambda c: c.code,
        )

        templateProperties: list[TemplateProperty] = []
        for p in props:
            if p.class_id not in visibleIds:
                continue
            className = snapshot.classNamesById.get(p.class_id)
            if className is None:
                continue
            constraints = _constraintsOf(p)
            templateProperties.append(
                TemplateProperty(
                    classCode=className,
                    code=p.property_name,
                    alias=_scrub(p.property_alias),
                    description=_scrub(p.description),
                    dataType=p.data_type,
                    isPrimaryKey=bool(p.is_primary_key),
                    isForeignKey=bool(p.is_foreign_key),
                    refClassCode=_classCode(p.ref_class_id),
                    sourceColumn=_scrub(p.source_column),
                    unit=_scrub(p.unit),
                    businessAliases=(
                        [_scrub(a) for a in p.business_aliases]
                        if p.business_aliases is not None else None
                    ),
                    constraints=constraints,
                )
            )
        templateProperties.sort(key=lambda p: (p.class_code, p.code))

        templateJoins: list[TemplateJoin] = []
        for j in joins:
            srcName = _classCode(j.source_class_id)
            tgtName = _classCode(j.target_class_id)
            if srcName is None or tgtName is None:
                continue
            templateJoins.append(
                TemplateJoin(
                    code=j.join_key,
                    sourceClassCode=srcName,
                    sourceColumns=list(j.source_columns or []),
                    targetClassCode=tgtName,
                    targetColumns=list(j.target_columns or []),
                    joinType=j.join_type,
                    relationType=j.relation_type,
                    description=_scrub(j.description),
                )
            )
        templateJoins.sort(key=lambda j: j.code or "")

        templateRelations: list[TemplateRelation] = []
        for r in relations:
            srcName = _classCode(r.source_class_id)
            tgtName = _classCode(r.target_class_id)
            if srcName is None or tgtName is None:
                continue
            relationType = _relationTypeText(r.relation_type)
            templateRelations.append(
                TemplateRelation(
                    code=f"{srcName}-[{relationType}]->{tgtName}",
                    sourceClassCode=srcName,
                    targetClassCode=tgtName,
                    relationType=relationType,
                    description=_scrub(r.description),
                )
            )
        templateRelations.sort(
            key=lambda r: (r.source_class_code, r.target_class_code, r.relation_type)
        )

        return OntologyTemplate(
            schemaVersion=TEMPLATE_SCHEMA_VERSION,
            templateCode=templateCode,
            templateName=templateName,
            templateVersion=templateVersion,
            description="从现行生效版导出的本体结构（已排除密钥与无权资源）",
            classes=templateClasses,
            properties=templateProperties,
            joins=templateJoins,
            relations=templateRelations,
        )

    def exportWorkbook(self, template: OntologyTemplate) -> bytes:
        return buildTemplateWorkbook(template)


def _scrub(value: str | None) -> str | None:
    """导出脱敏：URL userinfo / query 凭据 / 裸密钥形态一律抹掉。"""
    if not value:
        return value
    return redactSecrets(value)


def _constraintsOf(p: OntologyProperty) -> TemplateConstraints | None:
    if all(
        v is None
        for v in (p.is_not_null, p.min_value, p.max_value, p.regex_pattern,
                  p.allowed_values)
    ):
        return None
    return TemplateConstraints(
        notNull=p.is_not_null,
        min=p.min_value,
        max=p.max_value,
        pattern=p.regex_pattern,
        allowedValues=(
            list(p.allowed_values) if p.allowed_values is not None else None
        ),
    )


def _scrub(value: str | None) -> str | None:
    """导出脱敏：URL userinfo / query 凭据 / 裸密钥形态一律抹掉。"""
    if not value:
        return value
    return redactSecrets(value)


def _constraintsOf(p: OntologyProperty) -> TemplateConstraints | None:
    if all(
        v is None
        for v in (p.is_not_null, p.min_value, p.max_value, p.regex_pattern,
                  p.allowed_values)
    ):
        return None
    return TemplateConstraints(
        notNull=p.is_not_null,
        min=p.min_value,
        max=p.max_value,
        pattern=p.regex_pattern,
        allowedValues=(
            list(p.allowed_values) if p.allowed_values is not None else None
        ),
    )
