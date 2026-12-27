"""ONT-09 模板导入预检与导出服务（只读；零写入）。

- 预检：解析 JSON / xlsx → 复用 ``ontology_template_validation`` 校验 →
  与现行生效版（valid_to IS NULL）对比，输出新增 / 修改 / 冲突 / 无变化计数
  与行级差异，**不写库、不 commit**（``writesPerformed`` 恒为 0）。
- 缺行策略：模板中缺失的对象默认**不删除**（``deletion.policy = "none"``）。
- 导出：生成版本化 JSON / Excel，字段白名单构造 + ``redactSecrets`` 脱敏；
  非 admin 仅导出自己部门（object_owner ∈ departments）拥有的类及其依赖闭包，
  排除墓碑与无权资源。
- 批量确认（草稿写入）：调用统一草稿服务（INT-02），只生成草稿。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.models import (
    OntologyClass,
    OntologyJoin,
    OntologyProperty,
    OntologyRelation,
)
from app.schemas.ontology_template import (
    OntologyTemplate,
    TemplateApplyInfo,
    TemplateChangeField,
    TemplateChangeItem,
    TemplateDeletionPolicy,
    TemplateDiffCounts,
    TemplatePreviewResult,
)
from app.services.ontology_service import makeJoinKey
from app.services.ontology_template_digest import (
    IMPORT_PROTOCOL_VERSION,
    previewDigestOf,
    templateInputDigest,
)
from app.services.ontology_template_excel import parseExcelTemplate
from app.services.ontology_template_json import parseJsonTemplate
from app.services.ontology_template_validation import (
    ParsedTemplate,
    SourceLocation,
)

#: 草稿写入关闭时的 blocker / 提示（`ENABLE_KNOWLEDGE_DRAFT=false`）。
DRAFT_WRITE_BLOCKER = "ENABLE_KNOWLEDGE_DRAFT"
DRAFT_WRITE_MESSAGE = (
    "草稿层未启用（ENABLE_KNOWLEDGE_DRAFT 关闭）：暂不能提交导入草稿"
)
#: 草稿写入可用时的提示（成功仅生成草稿，审批发布前生效版不变）。
DRAFT_READY_MESSAGE = "批量确认仅生成草稿：审批发布前生效版不变"
ENTITY_KEYS = ("classes", "properties", "joins", "relations")


@dataclass(frozen=True)
class LiveSnapshot:
    """现行生效版本体快照（只读数据；用于预检对比与导出）。"""

    liveClasses: tuple[OntologyClass, ...]
    classesByName: dict[str, OntologyClass]
    classNamesById: dict[int, str]
    parentNamesById: dict[int, str | None]
    tombstoneNames: frozenset[str]
    propertiesByKey: dict[tuple[str, str], OntologyProperty]
    joinsByKey: dict[str, OntologyJoin]
    liveJoinKeys: frozenset[str]
    relationsByTriple: dict[tuple[str, str, str], OntologyRelation]
    existingParentByCode: dict[str, str | None]

    @property
    def existingClassNames(self) -> set[str]:
        return set(self.classesByName.keys())


def _jsonValue(value: Any) -> Any:
    """把 ORM / Enum / 时间 / Decimal 转成 JSON 友好的值。"""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, list):
        return [_jsonValue(v) for v in value]
    return value


def _diffFields(pairs: list[tuple[str, Any, Any]]) -> list[TemplateChangeField]:
    """模板值为 None 表示「未指定，不覆盖」；仅非 None 且不同才计差异。"""
    diffs: list[TemplateChangeField] = []
    for fieldName, before, after in pairs:
        if after is None:
            continue
        if before != after:
            diffs.append(
                TemplateChangeField(
                    field=fieldName,
                    before=_jsonValue(before),
                    after=_jsonValue(after),
                )
            )
    return diffs


def _relationTypeText(value: Any) -> str:
    return value.value if isinstance(value, Enum) else str(value)


class OntologyTemplateService:
    """模板预检 / 导出服务（只读）。"""

    # ------------------------------------------------------------------
    # 快照加载
    # ------------------------------------------------------------------

    async def loadLiveSnapshot(self, session: AsyncSession) -> LiveSnapshot:
        allClasses = (
            await session.execute(select(OntologyClass).order_by(OntologyClass.id))
        ).scalars().all()
        classNamesById = {c.id: c.class_name for c in allClasses}
        parentNamesById = {
            c.id: (classNamesById.get(c.parent_class_id) if c.parent_class_id else None)
            for c in allClasses
        }
        liveClasses = [c for c in allClasses if c.valid_to is None]
        classesByName: dict[str, OntologyClass] = {}
        for c in sorted(liveClasses, key=lambda c: (-(c.version or 0), c.id)):
            classesByName.setdefault(c.class_name, c)
        tombstoneNames = frozenset(
            c.class_name for c in allClasses if c.valid_to is not None
        )
        liveIds = {c.id for c in liveClasses}

        allProps = (
            await session.execute(select(OntologyProperty).order_by(OntologyProperty.id))
        ).scalars().all()
        propertiesByKey: dict[tuple[str, str], OntologyProperty] = {}
        for p in allProps:
            if p.class_id not in liveIds:
                continue
            className = classNamesById.get(p.class_id)
            if className is None:
                continue
            propertiesByKey.setdefault((className, p.property_name), p)

        allJoins = (
            await session.execute(select(OntologyJoin).order_by(OntologyJoin.id))
        ).scalars().all()
        joinsByKey = {j.join_key: j for j in allJoins}
        liveJoinKeys = frozenset(
            j.join_key
            for j in allJoins
            if j.source_class_id in liveIds and j.target_class_id in liveIds
        )

        allRelations = (
            await session.execute(select(OntologyRelation).order_by(OntologyRelation.id))
        ).scalars().all()
        relationsByTriple: dict[tuple[str, str, str], OntologyRelation] = {}
        for r in allRelations:
            if r.source_class_id not in liveIds or r.target_class_id not in liveIds:
                continue
            srcName = classNamesById.get(r.source_class_id)
            tgtName = classNamesById.get(r.target_class_id)
            if srcName is None or tgtName is None:
                continue
            relationsByTriple.setdefault(
                (srcName, tgtName, _relationTypeText(r.relation_type)), r
            )

        existingParentByCode = {
            c.class_name: parentNamesById.get(c.id) for c in liveClasses
        }
        return LiveSnapshot(
            liveClasses=tuple(liveClasses),
            classesByName=classesByName,
            classNamesById=classNamesById,
            parentNamesById=parentNamesById,
            tombstoneNames=tombstoneNames,
            propertiesByKey=propertiesByKey,
            joinsByKey=joinsByKey,
            liveJoinKeys=liveJoinKeys,
            relationsByTriple=relationsByTriple,
            existingParentByCode=existingParentByCode,
        )

    # ------------------------------------------------------------------
    # 预检入口（JSON / Excel）
    # ------------------------------------------------------------------

    async def activeReleaseId(self, session: AsyncSession) -> int | None:
        """当前 ACTIVE 语义发布 id（无发布 ⇒ ``None``）—— 预览基线号。"""
        from app.services.semantic_registry_service import semanticRegistry

        snapshot = await semanticRegistry.getActive(session, domainCode=None)
        return snapshot.id if snapshot is not None else None

    async def previewJson(
        self,
        session: AsyncSession,
        payload: Any,
        *,
        file_name: str = "template.json",
    ) -> TemplatePreviewResult:
        snapshot = await self.loadLiveSnapshot(session)
        parsed = parseJsonTemplate(
            payload,
            file_name=file_name,
            existing_class_names=snapshot.existingClassNames,
            existing_parent_by_code=snapshot.existingParentByCode,
        )
        baseReleaseId = await self.activeReleaseId(session)
        return self.buildPreview(parsed, snapshot, baseReleaseId=baseReleaseId)

    async def previewExcel(
        self,
        session: AsyncSession,
        data: bytes,
        *,
        file_name: str = "template.xlsx",
    ) -> TemplatePreviewResult:
        snapshot = await self.loadLiveSnapshot(session)
        parsed = parseExcelTemplate(
            data,
            file_name=file_name,
            existing_class_names=snapshot.existingClassNames,
            existing_parent_by_code=snapshot.existingParentByCode,
        )
        baseReleaseId = await self.activeReleaseId(session)
        return self.buildPreview(parsed, snapshot, baseReleaseId=baseReleaseId)

    # ------------------------------------------------------------------
    # 预检构建（无 DB 访问，纯对比）
    # ------------------------------------------------------------------

    def buildPreview(
        self,
        parsed: ParsedTemplate,
        snapshot: LiveSnapshot,
        *,
        baseReleaseId: int | None = None,
    ) -> TemplatePreviewResult:
        applyAvailable = bool(getSettings().enableKnowledgeDraft)
        applyInfo = TemplateApplyInfo(
            available=applyAvailable,
            blocker=None if applyAvailable else DRAFT_WRITE_BLOCKER,
            message=DRAFT_READY_MESSAGE if applyAvailable else DRAFT_WRITE_MESSAGE,
        )
        base = TemplatePreviewResult(
            protocol_version=IMPORT_PROTOCOL_VERSION,
            schema_version=parsed.meta.get("schemaVersion"),
            template_code=parsed.meta.get("templateCode"),
            template_version=parsed.meta.get("templateVersion"),
            issues=list(parsed.issues),
            error_count=parsed.errorCount,
            warning_count=parsed.warningCount,
            resolved_order=list(parsed.resolved_order),
            apply=applyInfo,
            base_release_id=baseReleaseId,
        )
        emptySummary = {key: TemplateDiffCounts() for key in ENTITY_KEYS}
        if parsed.hasErrors or parsed.template is None:
            return base.model_copy(
                update={
                    "has_errors": True,
                    "diff_skipped": True,
                    "writes_performed": 0,
                    "summary": emptySummary,
                    "deletion": TemplateDeletionPolicy(
                        policy="none", would_delete=0, existing_not_in_template={}
                    ),
                    "input_digest": None,
                    "preview_digest": None,
                }
            )
        template = parsed.template
        changes: list[TemplateChangeItem] = []
        classStatus = self._diffClasses(
            template, parsed.class_locs, parsed.resolved_order, snapshot, changes
        )
        self._diffProperties(
            template, parsed.property_locs, snapshot, classStatus, changes
        )
        self._diffJoins(parsed, template, snapshot, classStatus, changes)
        self._diffRelations(parsed, template, snapshot, classStatus, changes)

        summary = {key: TemplateDiffCounts() for key in ENTITY_KEYS}
        typeToBucket = {
            "class": "classes", "property": "properties",
            "join": "joins", "relation": "relations",
        }
        for item in changes:
            bucket = summary[typeToBucket[item.entity_type]]
            setattr(bucket, item.status, getattr(bucket, item.status) + 1)
            bucket.total += 1

        deletion = self._deletionPolicy(template, snapshot)
        result = base.model_copy(
            update={
                "dry_run": True,
                "writes_performed": 0,
                "has_errors": False,
                "diff_skipped": False,
                "summary": summary,
                "changes": changes,
                "deletion": deletion,
            }
        )
        inputDigest = templateInputDigest(template)
        result = result.model_copy(update={"input_digest": inputDigest})
        previewDigest = previewDigestOf(
            result, baseReleaseId=baseReleaseId, inputDigest=inputDigest
        )
        return result.model_copy(update={"preview_digest": previewDigest})

    # ------------------------------------------------------------------
    # 各类实体差异
    # ------------------------------------------------------------------

    def _diffClasses(
        self,
        template: OntologyTemplate,
        locs: list[SourceLocation],
        resolvedOrder: list[str],
        snapshot: LiveSnapshot,
        changes: list[TemplateChangeItem],
    ) -> dict[str, str]:
        locByCode = {c.code: loc for c, loc in zip(template.classes, locs)}
        byCode = {c.code: c for c in template.classes}
        orderedCodes = [code for code in resolvedOrder if code in byCode]
        orderedCodes += [c.code for c in template.classes if c.code not in orderedCodes]
        statusByCode: dict[str, str] = {}
        for code in orderedCodes:
            cls = byCode[code]
            loc = locByCode.get(code)
            existing = snapshot.classesByName.get(code)
            if existing is None:
                if code in snapshot.tombstoneNames:
                    item = TemplateChangeItem(
                        entity_type="class", code=code, status="conflict",
                        sheet=loc.sheet if loc else None,
                        row=loc.row if loc else None,
                        reason="同名类已被软删除（墓碑占名），无法直接新建",
                        fix_hint="恢复该墓碑类，或改用其他稳定编码",
                    )
                else:
                    item = TemplateChangeItem(
                        entity_type="class", code=code, status="added",
                        sheet=loc.sheet if loc else None,
                        row=loc.row if loc else None,
                        depends_on=(
                            [cls.parent_code]
                            if cls.parent_code and cls.parent_code not in snapshot.classesByName
                            else []
                        ),
                    )
                statusByCode[code] = item.status
                changes.append(item)
                continue
            existingParent = (
                snapshot.classNamesById.get(existing.parent_class_id)
                if existing.parent_class_id else None
            )
            diffs = _diffFields([
                ("alias", existing.class_alias, cls.alias),
                ("description", existing.description, cls.description),
                ("sourceTable", existing.source_table, cls.source_table),
                ("objectType", existing.object_type, cls.object_type),
                ("parentCode", existingParent, cls.parent_code),
                ("responsibleDepartment", existing.responsible_department,
                 cls.responsible_department),
                ("responsibleUser", existing.responsible_user, cls.responsible_user),
            ])
            status = "modified" if diffs else "unchanged"
            statusByCode[code] = status
            changes.append(
                TemplateChangeItem(
                    entity_type="class", code=code, status=status,
                    sheet=loc.sheet if loc else None,
                    row=loc.row if loc else None,
                    fields=diffs,
                )
            )
        return statusByCode

    def _diffProperties(
        self,
        template: OntologyTemplate,
        locs: list[SourceLocation],
        snapshot: LiveSnapshot,
        classStatus: dict[str, str],
        changes: list[TemplateChangeItem],
    ) -> None:
        classOrder = {
            c.code: i for i, c in enumerate(template.classes)
        }
        paddedLocs = _padLocs(locs, len(template.properties))
        indexed = [
            (i, prop, paddedLocs[i])
            for i, prop in enumerate(template.properties)
        ]
        indexed.sort(key=lambda row: (classOrder.get(row[1].class_code, 10**6), row[0]))
        for _, prop, loc in indexed:
            code = f"{prop.class_code}.{prop.code}"
            parentStatus = classStatus.get(prop.class_code)
            if parentStatus == "conflict":
                changes.append(TemplateChangeItem(
                    entity_type="property", code=code, status="conflict",
                    sheet=loc.sheet if loc else None, row=loc.row if loc else None,
                    reason=f"所属类 {prop.class_code} 存在冲突，属性依赖不可满足",
                    fix_hint=f"先解决类 {prop.class_code} 的冲突/错误",
                    depends_on=[prop.class_code],
                ))
                continue
            existingClass = snapshot.classesByName.get(prop.class_code)
            if existingClass is None:
                if prop.class_code in classStatus:
                    status = "added"
                else:
                    status = "conflict"
                changes.append(TemplateChangeItem(
                    entity_type="property", code=code, status=status,
                    sheet=loc.sheet if loc else None, row=loc.row if loc else None,
                    reason=(
                        f"依赖新增类 {prop.class_code}" if status == "added"
                        else f"所属类 {prop.class_code} 不存在"
                    ),
                    fix_hint=(
                        f"需先创建类 {prop.class_code}" if status == "added"
                        else "补充所属类定义或修正 classCode"
                    ),
                    depends_on=[prop.class_code],
                ))
                continue
            existing = snapshot.propertiesByKey.get((prop.class_code, prop.code))
            if existing is None:
                changes.append(TemplateChangeItem(
                    entity_type="property", code=code, status="added",
                    sheet=loc.sheet if loc else None, row=loc.row if loc else None,
                    depends_on=[prop.class_code],
                ))
                continue
            existingRefName = (
                snapshot.classNamesById.get(existing.ref_class_id)
                if existing.ref_class_id else None
            )
            constraints = prop.constraints
            diffs = _diffFields([
                ("alias", existing.property_alias, prop.alias),
                ("description", existing.description, prop.description),
                ("dataType", existing.data_type, prop.data_type),
                ("isPrimaryKey", existing.is_primary_key, prop.is_primary_key),
                ("isForeignKey", existing.is_foreign_key, prop.is_foreign_key),
                ("refClassCode", existingRefName, prop.ref_class_code),
                ("sourceColumn", existing.source_column, prop.source_column),
                ("unit", existing.unit, prop.unit),
                (
                    "businessAliases",
                    list(existing.business_aliases) if existing.business_aliases is not None
                    else None,
                    list(prop.business_aliases) if prop.business_aliases is not None
                    else None,
                ),
                (
                    "constraints.notNull", existing.is_not_null,
                    constraints.not_null if constraints else None,
                ),
                (
                    "constraints.min", existing.min_value,
                    constraints.min if constraints else None,
                ),
                (
                    "constraints.max", existing.max_value,
                    constraints.max if constraints else None,
                ),
                (
                    "constraints.pattern", existing.regex_pattern,
                    constraints.pattern if constraints else None,
                ),
                (
                    "constraints.allowedValues",
                    list(existing.allowed_values) if existing.allowed_values is not None
                    else None,
                    list(constraints.allowed_values)
                    if constraints and constraints.allowed_values is not None
                    else None,
                ),
            ])
            status = "modified" if diffs else "unchanged"
            changes.append(TemplateChangeItem(
                entity_type="property", code=code, status=status,
                sheet=loc.sheet if loc else None, row=loc.row if loc else None,
                fields=diffs, depends_on=[prop.class_code],
            ))

    def _endpointStatus(
        self, code: str, snapshot: LiveSnapshot, classStatus: dict[str, str]
    ) -> str:
        """端点类状态：live / added / conflict。"""
        if code in snapshot.classesByName:
            return "live"
        if classStatus.get(code) == "added":
            return "added"
        if classStatus.get(code) in ("modified", "unchanged"):
            return "live"
        return "conflict"

    def _diffJoins(
        self,
        parsed: ParsedTemplate,
        template: OntologyTemplate,
        snapshot: LiveSnapshot,
        classStatus: dict[str, str],
        changes: list[TemplateChangeItem],
    ) -> None:
        locByJoin = _pairLocations(template.joins, parsed.join_locs,
                                   lambda j: _joinIdentity(j.source_class_code,
                                                           j.source_columns,
                                                           j.target_class_code,
                                                           j.target_columns))
        for join in template.joins:
            code = join.code or (
                f"{join.source_class_code}({','.join(join.source_columns)})->"
                f"{join.target_class_code}({','.join(join.target_columns)})"
            )
            loc = locByJoin.get(_joinIdentity(
                join.source_class_code, join.source_columns,
                join.target_class_code, join.target_columns,
            ))
            srcStatus = self._endpointStatus(join.source_class_code, snapshot, classStatus)
            tgtStatus = self._endpointStatus(join.target_class_code, snapshot, classStatus)
            sheet = loc.sheet if loc else None
            row = loc.row if loc else None
            if "conflict" in (srcStatus, tgtStatus):
                changes.append(TemplateChangeItem(
                    entity_type="join", code=code, status="conflict",
                    sheet=sheet, row=row,
                    reason="join 端点类存在冲突或不存在",
                    fix_hint="先解决端点类的冲突/错误",
                    depends_on=[join.source_class_code, join.target_class_code],
                ))
                continue
            if "added" in (srcStatus, tgtStatus):
                changes.append(TemplateChangeItem(
                    entity_type="join", code=code, status="added",
                    sheet=sheet, row=row,
                    reason="依赖新增类，类创建后可建立该 join",
                    depends_on=sorted({
                        c for c, st in (
                            (join.source_class_code, srcStatus),
                            (join.target_class_code, tgtStatus),
                        ) if st == "added"
                    }),
                ))
                continue
            srcClass = snapshot.classesByName[join.source_class_code]
            tgtClass = snapshot.classesByName[join.target_class_code]
            joinKey = makeJoinKey(
                srcClass.id, list(join.source_columns),
                tgtClass.id, list(join.target_columns),
            )
            existing = snapshot.joinsByKey.get(joinKey)
            if existing is None:
                changes.append(TemplateChangeItem(
                    entity_type="join", code=code, status="added",
                    sheet=sheet, row=row, depends_on=[join.source_class_code],
                ))
                continue
            diffs = _diffFields([
                ("joinType", existing.join_type, join.join_type),
                ("relationType", existing.relation_type, join.relation_type),
                ("description", existing.description, join.description),
            ])
            status = "modified" if diffs else "unchanged"
            changes.append(TemplateChangeItem(
                entity_type="join", code=code, status=status,
                sheet=sheet, row=row, fields=diffs,
            ))

    def _diffRelations(
        self,
        parsed: ParsedTemplate,
        template: OntologyTemplate,
        snapshot: LiveSnapshot,
        classStatus: dict[str, str],
        changes: list[TemplateChangeItem],
    ) -> None:
        locByTriple = _pairLocations(
            template.relations, parsed.relation_locs,
            lambda r: (r.source_class_code, r.target_class_code, r.relation_type),
        )
        for rel in template.relations:
            code = rel.code or (
                f"{rel.source_class_code}-[{rel.relation_type}]->{rel.target_class_code}"
            )
            triple = (rel.source_class_code, rel.target_class_code, rel.relation_type)
            loc = locByTriple.get(triple)
            srcStatus = self._endpointStatus(rel.source_class_code, snapshot, classStatus)
            tgtStatus = self._endpointStatus(rel.target_class_code, snapshot, classStatus)
            sheet = loc.sheet if loc else None
            row = loc.row if loc else None
            if "conflict" in (srcStatus, tgtStatus):
                changes.append(TemplateChangeItem(
                    entity_type="relation", code=code, status="conflict",
                    sheet=sheet, row=row,
                    reason="语义关系端点类存在冲突或不存在",
                    fix_hint="先解决端点类的冲突/错误",
                    depends_on=[rel.source_class_code, rel.target_class_code],
                ))
                continue
            if "added" in (srcStatus, tgtStatus):
                changes.append(TemplateChangeItem(
                    entity_type="relation", code=code, status="added",
                    sheet=sheet, row=row,
                    reason="依赖新增类，类创建后可建立该关系",
                    depends_on=sorted({
                        c for c, st in (
                            (rel.source_class_code, srcStatus),
                            (rel.target_class_code, tgtStatus),
                        ) if st == "added"
                    }),
                ))
                continue
            existing = snapshot.relationsByTriple.get(triple)
            if existing is None:
                changes.append(TemplateChangeItem(
                    entity_type="relation", code=code, status="added",
                    sheet=sheet, row=row, depends_on=[rel.source_class_code],
                ))
                continue
            diffs = _diffFields([
                ("description", existing.description, rel.description),
            ])
            status = "modified" if diffs else "unchanged"
            changes.append(TemplateChangeItem(
                entity_type="relation", code=code, status=status,
                sheet=sheet, row=row, fields=diffs,
            ))

    def _deletionPolicy(
        self, template: OntologyTemplate, snapshot: LiveSnapshot
    ) -> TemplateDeletionPolicy:
        templateClassCodes = {c.code for c in template.classes}
        templatePropertyKeys = {(p.class_code, p.code) for p in template.properties}
        templateJoinKeys: set[str] = set()
        for join in template.joins:
            src = snapshot.classesByName.get(join.source_class_code)
            tgt = snapshot.classesByName.get(join.target_class_code)
            if src is not None and tgt is not None:
                templateJoinKeys.add(makeJoinKey(
                    src.id, list(join.source_columns),
                    tgt.id, list(join.target_columns),
                ))
        templateRelationTriples = {
            (r.source_class_code, r.target_class_code, r.relation_type)
            for r in template.relations
        }
        notInTemplate = {
            "classes": sum(
                1 for name in snapshot.classesByName
                if name not in templateClassCodes
            ),
            "properties": sum(
                1 for key in snapshot.propertiesByKey
                if key not in templatePropertyKeys
            ),
            "joins": sum(
                1 for key in snapshot.liveJoinKeys if key not in templateJoinKeys
            ),
            "relations": sum(
                1 for triple in snapshot.relationsByTriple
                if triple not in templateRelationTriples
            ),
        }
        return TemplateDeletionPolicy(
            policy="none",
            would_delete=0,
            existing_not_in_template=notInTemplate,
        )

def _padLocs(locs: list[SourceLocation], size: int) -> list[SourceLocation | None]:
    padded: list[SourceLocation | None] = list(locs[:size])
    while len(padded) < size:
        padded.append(None)
    return padded


def _joinIdentity(
    sourceClassCode: str,
    sourceColumns: list[str],
    targetClassCode: str,
    targetColumns: list[str],
) -> tuple:
    return (
        sourceClassCode, tuple(sourceColumns),
        targetClassCode, tuple(targetColumns),
    )


def _pairLocations(items, locs, keyFn) -> dict:
    mapping = {}
    for index, item in enumerate(items):
        loc = locs[index] if index < len(locs) else None
        mapping.setdefault(keyFn(item), loc)
    return mapping
