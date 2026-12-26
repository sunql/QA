"""ONT-07 · 画布**编辑**：写前校验（复用 ONT-09 校验器）+ 落 INT-02 草稿入口。

一句话
------
画布上的每一次编辑都先过**同一套校验**（与 ONT-09 模板预检**同码**），
通过后落 **INT-02 草稿入口**（本体写面已收 admin-only，见 #286）。

为什么复用 ONT-09 的模板校验器
------------------------------
画布编辑与 ONT-09 模板编辑受**同一组约束**：

- **非法继承环** ⇒ ``CYCLIC_INHERITANCE``；
- **失效父类**（父类不存在 / 已软删）⇒ ``MISSING_REFERENCE``；
- **重复边**（同一 ``(source, target, relationType)`` 三元组）⇒ ``DUPLICATE_CODE``。

⇒ 本模块**不另写一套**：把画布编辑**转成模板形状**后交给
``ontology_template_validation.finalizeTemplate`` 判定 ⇒ 前端在两个入口
拿到**同一个问题码**，只需一套提示文案。

「过期修订」判定
--------------
INT-02 的草稿项携带 ``base_digest``（生效行内容摘要）；发布时复核 ⇒
打开画布后目标行被改过 ⇒ ``STALE_REVISION``。本模块在**校验阶段**就
用同一口径（``effectiveDigest``）提前拦住，不等到发布。

落库路径（唯一写入口）
----------------------
⚠️ **不新造写路径**：画布编辑落 **INT-02 草稿**（``knowledge_drafts``），
不直接写 ``ontology_class`` / ``ontology_relation`` ⇒ 生效版在发布前**不变**
（验收 C03「发布前不影响运行」）。

✅ **V1.5.2 增量（C1 合并后）**：INT-02 已新增 ``SEMANTIC_RELATION`` 草稿类型
（``Harness/changes/2026-12-27-v152-int-02/draft-contract.json``）⇒ 画布
语义连线现在**可落草稿**：

- ``CREATE_RELATION`` ⇒ ``SEMANTIC_RELATION / CREATE``（载荷
  ``sourceClassName / targetClassName / relationType``）；
- ``DELETE_RELATION`` ⇒ ``SEMANTIC_RELATION / DELETE``（``targetId`` =
  既有 ``ontology_relation.id``，载荷 ``{}``）。

⚠️ 画布**不新造类型**：仍复用 C1 的统一草稿契约与问题码；``ONT07_EDIT_NOT_DRAFTABLE``
仅为向后兼容保留（当前路径不再产生）。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.models import OntologyClass, OntologyProperty, OntologyRelation
from app.services.ontology_object_key import (
    classObjectKey,
    propertyObjectKey,
    relationObjectKey,
)
from app.services.ontology_template_common import (
    ParsedTemplate,
    RawEntity,
    RawTemplate,
    SourceLocation,
)
from app.services.ontology_template_validation import finalizeTemplate

#: 画布编辑的种类。
EDIT_KIND_SET_PARENT = "SET_PARENT"
EDIT_KIND_SET_PROPERTY_REF = "SET_PROPERTY_REF"
EDIT_KIND_CREATE_RELATION = "CREATE_RELATION"
EDIT_KIND_DELETE_RELATION = "DELETE_RELATION"

#: 画布编辑的问题码（与 ONT-09 模板问题码同形 ⇒ 前端一套提示）。
ISSUE_CYCLE = "CYCLIC_INHERITANCE"
ISSUE_MISSING_REFERENCE = "MISSING_REFERENCE"
ISSUE_DUPLICATE = "DUPLICATE_CODE"
ISSUE_STALE = "STALE_REVISION"
ISSUE_UNKNOWN_CLASS = "UNKNOWN_CLASS"
ISSUE_UNKNOWN_PROPERTY = "UNKNOWN_PROPERTY"
ISSUE_INVALID_RELATION_TYPE = "INVALID_RELATION_TYPE"
ISSUE_SELF_RELATION = "SELF_RELATION"
ISSUE_TARGET_NOT_FOUND = "TARGET_NOT_FOUND"
#: 向后兼容保留（V1.5.1 语义关系未进草稿时的阻断码；V1.5.2 起不再产生）。
ISSUE_NOT_DRAFTABLE = "ONT07_EDIT_NOT_DRAFTABLE"


@dataclass(frozen=True)
class CanvasEdit:
    """一次画布编辑（写前校验的输入）。

    ``baseDigest`` 是**过期修订**判定用的基线摘要（INT-02 ``base_digest`` 口径）：
    前端在打开节点详情时拿到，服务端在写前复算 ⇒ 不一致即「过期修订」。
    """

    kind: str
    #: 被改动的类编码（``SET_PARENT`` 的子类 / ``CREATE_RELATION`` 的源端）
    sourceCode: str | None = None
    #: 目标类编码（``SET_PARENT`` 的父类 / ``CREATE_RELATION`` 的目标端）
    targetCode: str | None = None
    #: 被改动的属性编码（``SET_PROPERTY_REF``）
    propertyCode: str | None = None
    #: 语义关系类型（``CREATE_RELATION``）
    relationType: str | None = None
    #: 过期修订判定：调用方读到的基线摘要
    baseDigest: str | None = None


@dataclass(frozen=True)
class CanvasIssue:
    """画布编辑的问题（结构与 ONT-09 ``TemplateIssue`` 对齐 ⇒ 两入口同码）。"""

    code: str
    message: str
    severity: Literal["error", "warning"] = "error"
    field: str | None = None
    fixHint: str | None = None


@dataclass(frozen=True)
class CanvasValidation:
    """一次编辑校验的结论。"""

    issues: tuple[CanvasIssue, ...] = ()
    affectedClassCodes: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        """无 error 级问题 ⇒ 可继续（warning 不阻断）。"""
        return not any(issue.severity == "error" for issue in self.issues)


@dataclass(frozen=True)
class CanvasDraftItem:
    """画布编辑 ⇒ INT-02 草稿项（**唯一写入口**）。"""

    #: INT-02 草稿类型（``PROPERTY`` / ``CLASS`` / ``SEMANTIC_RELATION``）
    kind: str
    operation: str
    targetId: int | None
    payload: dict[str, Any]
    #: 供前端展示「这条草稿项对应哪个画布对象」
    objectKey: str


@dataclass(frozen=True)
class CanvasDraftPlan:
    """画布编辑 ⇒ 草稿计划（可落草稿的部分 + 不可落的部分）。"""

    items: tuple[CanvasDraftItem, ...] = ()
    blocked: tuple[CanvasIssue, ...] = ()
    rejected: tuple[CanvasIssue, ...] = ()

    @property
    def ok(self) -> bool:
        """无被拒项 ⇒ 可落草稿。"""
        return not self.rejected


class OntologyCanvasEditService:
    """画布编辑的写前校验 + 草稿计划。"""

    async def validateEdits(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        edits: list[CanvasEdit],
    ) -> CanvasValidation:
        """写前校验（**不写库**）。

        复用 ``ontology_template_validation.finalizeTemplate`` ⇒ 与 ONT-09
        模板预检**同一套问题码**（继承环 / 缺引用 / 重复边）。
        """
        classes = list(
            (
                await session.execute(
                    select(OntologyClass)
                    .where(OntologyClass.valid_to.is_(None))
                    .order_by(OntologyClass.class_name)
                )
            ).scalars().all()
        )
        byCode = {cls.class_name: cls for cls in classes}
        byId = {cls.id: cls for cls in classes}
        existingParent = {
            cls.class_name: (
                byId[cls.parent_class_id].class_name
                if cls.parent_class_id in byId
                else None
            )
            for cls in classes
        }

        existingRelations = list(
            (await session.execute(select(OntologyRelation))).scalars().all()
        )
        relationTriples = _relationTriples(existingRelations)
        issues: list[CanvasIssue] = []
        affected: set[str] = set()
        templateClasses: list[RawEntity] = []
        templateRelations: list[RawEntity] = []

        for edit in edits:
            affected.update(
                code for code in (edit.sourceCode, edit.targetCode) if code
            )
            if edit.kind == EDIT_KIND_SET_PARENT:
                child = byCode.get(edit.sourceCode or "")
                if child is None:
                    issues.append(
                        CanvasIssue(
                            code=ISSUE_UNKNOWN_CLASS,
                            message=f"待改父类的类 {edit.sourceCode!r} 不存在或已删除",
                            field="sourceCode",
                            fixHint="先在本体页创建该类，再回到画布连线",
                        )
                    )
                    continue
                templateClasses.append(
                    RawEntity(
                        data={
                            "code": child.class_name,
                            "parentCode": edit.targetCode,
                        },
                        loc=SourceLocation(path=f"classes[{child.class_name}]"),
                    )
                )
            elif edit.kind == EDIT_KIND_CREATE_RELATION:
                if edit.sourceCode not in byCode or edit.targetCode not in byCode:
                    issues.append(
                        CanvasIssue(
                            code=ISSUE_UNKNOWN_CLASS,
                            message="连线两端必须都是当前存在的本体类",
                            field="sourceCode",
                            fixHint="换一个存在的类，或先在本体页创建该类",
                        )
                    )
                    continue
                templateRelations.append(
                    RawEntity(
                        data={
                            "sourceClassCode": edit.sourceCode,
                            "targetClassCode": edit.targetCode,
                            "relationType": edit.relationType,
                        },
                        loc=SourceLocation(
                            path=f"relations[{edit.sourceCode}->{edit.targetCode}]"
                        ),
                    )
                )
            elif edit.kind == EDIT_KIND_DELETE_RELATION:
                issues.extend(
                    self._deleteRelationIssues(edit, byCode, relationTriples)
                )

        if templateClasses or templateRelations:
            parsed: ParsedTemplate = finalizeTemplate(
                _asRawTemplate(templateClasses, templateRelations),
                existing_class_names=set(byCode),
                existing_parent_by_code=existingParent,
            )
            issues.extend(_issuesFromTemplate(parsed))

        issues.extend(self._duplicateRelationIssues(edits, byCode, relationTriples))
        issues.extend(
            await self._staleIssues(session, edits, byCode, relationTriples)
        )
        return CanvasValidation(
            issues=tuple(issues), affectedClassCodes=tuple(sorted(affected))
        )

    def _deleteRelationIssues(
        self,
        edit: CanvasEdit,
        byCode: dict[str, OntologyClass],
        relationTriples: dict[tuple[int, int, str], OntologyRelation],
    ) -> list[CanvasIssue]:
        """撤销连线（DELETE_RELATION）：两端类与既有三元组都必须存在。"""
        source = byCode.get(edit.sourceCode or "")
        target = byCode.get(edit.targetCode or "")
        if source is None or target is None:
            return [
                CanvasIssue(
                    code=ISSUE_UNKNOWN_CLASS,
                    message="连线两端必须都是当前存在的本体类",
                    field="sourceCode",
                    fixHint="换一个存在的类，或先在本体页创建该类",
                )
            ]
        triple = (source.id, target.id, edit.relationType or "")
        if triple not in relationTriples:
            return [
                CanvasIssue(
                    code=ISSUE_TARGET_NOT_FOUND,
                    message=(
                        f"语义关系 {source.class_name} → {target.class_name}"
                        f"（{edit.relationType}）不存在"
                    ),
                    field="relationType",
                    fixHint="刷新画布后再撤销连线",
                )
            ]
        return []

    def _duplicateRelationIssues(
        self,
        edits: list[CanvasEdit],
        byCode: dict[str, OntologyClass],
        relationTriples: dict[tuple[int, int, str], OntologyRelation],
    ) -> list[CanvasIssue]:
        """重复边：同一 ``(source, target, relationType)`` 三元组已存在。

        ⚠️ 与 ``ontology_relation`` 的唯一约束同口径（``uq_ontology_relation_triple``）。
        """
        issues: list[CanvasIssue] = []
        seen: set[tuple[int, int, str]] = set()
        seenDeletes: set[tuple[int, int, str]] = set()
        for edit in edits:
            source = byCode.get(edit.sourceCode or "")
            target = byCode.get(edit.targetCode or "")
            if source is None or target is None:
                continue
            triple = (source.id, target.id, edit.relationType or "")
            if edit.kind == EDIT_KIND_DELETE_RELATION:
                if triple in seenDeletes:
                    issues.append(
                        CanvasIssue(
                            code=ISSUE_DUPLICATE,
                            message=(
                                f"关系 {source.class_name} → {target.class_name}"
                                f"（{edit.relationType}）被重复撤销"
                            ),
                            field="relationType",
                            fixHint="移除重复的撤销连线编辑",
                        )
                    )
                seenDeletes.add(triple)
                continue
            if edit.kind != EDIT_KIND_CREATE_RELATION:
                continue
            if triple in relationTriples or triple in seen:
                issues.append(
                    CanvasIssue(
                        code=ISSUE_DUPLICATE,
                        message=(
                            f"关系 {source.class_name} → {target.class_name}"
                            f"（{edit.relationType}）已存在"
                        ),
                        field="relationType",
                        fixHint="改关系类型或方向，或删除既有关系后再连",
                    )
                )
            seen.add(triple)
        return issues

    async def _staleIssues(
        self,
        session: AsyncSession,
        edits: list[CanvasEdit],
        byCode: dict[str, OntologyClass],
        relationTriples: dict[tuple[int, int, str], OntologyRelation],
    ) -> list[CanvasIssue]:
        """过期修订：打开画布后目标行已被改动（INT-02 ``base_digest`` 口径）。"""
        from app.services.knowledge.draft_change_service import effectiveDigest

        issues: list[CanvasIssue] = []
        for edit in edits:
            if not edit.baseDigest:
                continue
            if edit.kind == EDIT_KIND_DELETE_RELATION:
                relation = _existingRelation(edit, byCode, relationTriples)
                if relation is None:
                    continue
                current = await effectiveDigest(
                    session, kind="SEMANTIC_RELATION", targetId=relation.id
                )
                if current != edit.baseDigest:
                    issues.append(
                        CanvasIssue(
                            code=ISSUE_STALE,
                            message=(
                                f"语义关系 {edit.sourceCode} → {edit.targetCode}"
                                f"（{edit.relationType}）在你打开画布后已被改动"
                            ),
                            field="baseDigest",
                            fixHint="刷新画布后再编辑",
                        )
                    )
                continue
            cls = byCode.get(edit.sourceCode or "")
            if cls is None:
                continue
            current = await effectiveDigest(
                session, kind="CLASS", targetId=cls.id
            )
            if current != edit.baseDigest:
                issues.append(
                    CanvasIssue(
                        code=ISSUE_STALE,
                        message=f"类 {cls.class_name!r} 在你打开画布后已被改动",
                        field="baseDigest",
                        fixHint="刷新画布后再编辑",
                    )
                )
        return issues

    async def affectedEdgeKeys(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        classCodes: Sequence[str],
    ) -> tuple[str, ...]:
        """受影响边集合（**编辑影响预览**）。

        ⚠️ **与画布同一把键**（``ontology_object_key``）⇒ 前端拿到的边键可以
        直接在画布上高亮 / 定位，不需要另建一套 id 映射。

        ⚠️ 边的口径**唯一来源**是画布读模型（``ontology_canvas_service``）⇒
        「预览里看到的受影响边」与「画布上真实存在的边」**恒等**；不在此处
        另算一套（否则两套口径会漂移 ⇒ 预览指向不存在的边）。
        """
        from app.services.ontology_canvas_service import OntologyCanvasService

        codes = {code for code in classCodes if code}
        if not codes:
            return ()
        graph = await OntologyCanvasService().loadGraph(session, actor)
        classKeys = {classObjectKey(code) for code in codes}
        return tuple(
            edge.objectKey
            for edge in graph.edges
            if edge.sourceKey in classKeys or edge.targetKey in classKeys
        )

    async def planDraft(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        edits: list[CanvasEdit],
    ) -> CanvasDraftPlan:
        """把画布编辑转成 **INT-02 草稿项**（唯一写入口）。

        - ``SET_PARENT`` / ``SET_PROPERTY_REF`` ⇒ ``CLASS`` / ``PROPERTY`` 草稿（既有）；
        - ``CREATE_RELATION`` / ``DELETE_RELATION`` ⇒ ``SEMANTIC_RELATION`` 草稿
          （V1.5.2 C1 契约：``CREATE`` 按三元组身份；``DELETE`` 的 ``targetId`` =
          既有 ``ontology_relation.id``）。

        ⚠️ 画布**不新造类型**、不直接写生效表；任何被拒项 ⇒ 整批不落草稿
        （不产生半成品草稿）。
        """
        validation = await self.validateEdits(session, actor, edits)
        if not validation.ok:
            return CanvasDraftPlan(rejected=validation.issues)

        classes = list(
            (
                await session.execute(
                    select(OntologyClass)
                    .where(OntologyClass.valid_to.is_(None))
                    .order_by(OntologyClass.class_name)
                )
            ).scalars().all()
        )
        byCode = {cls.class_name: cls for cls in classes}
        existingRelations = list(
            (await session.execute(select(OntologyRelation))).scalars().all()
        )
        relationTriples = _relationTriples(existingRelations)

        items: list[CanvasDraftItem] = []
        blocked: list[CanvasIssue] = []
        for edit in edits:
            item, issue = await self._planOne(
                session, edit, byCode, relationTriples
            )
            if item is not None:
                items.append(item)
            if issue is not None:
                blocked.append(issue)
        return CanvasDraftPlan(items=tuple(items), blocked=tuple(blocked))

    async def _planOne(
        self,
        session: AsyncSession,
        edit: CanvasEdit,
        byCode: dict[str, OntologyClass],
        relationTriples: dict[tuple[int, int, str], OntologyRelation],
    ) -> tuple[CanvasDraftItem | None, CanvasIssue | None]:
        """把**一条**画布编辑转成草稿项（或一条阻断说明）。"""
        if edit.kind == EDIT_KIND_SET_PARENT:
            return _planSetParent(edit, byCode), None
        if edit.kind == EDIT_KIND_SET_PROPERTY_REF:
            return await self._planPropertyRef(session, edit, byCode)
        if edit.kind == EDIT_KIND_CREATE_RELATION:
            return _planCreateRelation(edit), None
        if edit.kind == EDIT_KIND_DELETE_RELATION:
            return _planDeleteRelation(edit, byCode, relationTriples)
        return None, CanvasIssue(
            code="INVALID_OPERATION",
            message=f"未知的编辑种类：{edit.kind!r}",
            field="kind",
        )

    async def _planPropertyRef(
        self,
        session: AsyncSession,
        edit: CanvasEdit,
        byCode: dict[str, OntologyClass],
    ) -> tuple[CanvasDraftItem | None, CanvasIssue | None]:
        """属性改引用类 ⇒ ``PROPERTY / UPDATE`` 草稿项。"""
        owner = byCode.get(edit.sourceCode or "")
        prop = await self._findProperty(
            session, byCode, edit.sourceCode or "", edit.propertyCode or ""
        )
        if prop is None or owner is None:
            return None, CanvasIssue(
                code=ISSUE_UNKNOWN_PROPERTY,
                message=f"属性 {edit.sourceCode}.{edit.propertyCode} 不存在",
                field="propertyCode",
                fixHint="先在本体页创建该属性",
            )
        return (
            CanvasDraftItem(
                kind="PROPERTY",
                operation="UPDATE",
                targetId=prop.id,
                payload={"refClassName": edit.targetCode, "isForeignKey": True},
                objectKey=propertyObjectKey(owner.class_name, prop.property_name),
            ),
            None,
        )

    async def _findProperty(
        self,
        session: AsyncSession,
        byCode: dict[str, OntologyClass],
        classCode: str,
        propertyCode: str,
    ) -> OntologyProperty | None:
        cls = byCode.get(classCode)
        if cls is None:
            return None
        return (
            await session.execute(
                select(OntologyProperty).where(
                    OntologyProperty.class_id == cls.id,
                    OntologyProperty.property_name == propertyCode,
                )
            )
        ).scalars().first()


def _relationTriples(
    relations: Sequence[OntologyRelation],
) -> dict[tuple[int, int, str], OntologyRelation]:
    """既有语义关系按 ``(source_id, target_id, relationType)`` 建索引。"""
    return {
        (
            relation.source_class_id,
            relation.target_class_id,
            _relationTypeText(relation.relation_type),
        ): relation
        for relation in relations
    }


def _relationTypeText(value: object) -> str:
    """``ClassRelationType`` / 字符串统一成字符串值。"""
    return str(getattr(value, "value", value))


def _existingRelation(
    edit: CanvasEdit,
    byCode: dict[str, OntologyClass],
    relationTriples: dict[tuple[int, int, str], OntologyRelation],
) -> OntologyRelation | None:
    """按编辑的三元组找既有语义关系（两端类必须都是活类）。"""
    source = byCode.get(edit.sourceCode or "")
    target = byCode.get(edit.targetCode or "")
    if source is None or target is None:
        return None
    return relationTriples.get((source.id, target.id, edit.relationType or ""))


def _planSetParent(
    edit: CanvasEdit, byCode: dict[str, OntologyClass]
) -> CanvasDraftItem | None:
    """改父类 ⇒ ``CLASS / UPDATE`` 草稿项。"""
    child = byCode.get(edit.sourceCode or "")
    if child is None:
        return None
    return CanvasDraftItem(
        kind="CLASS",
        operation="UPDATE",
        targetId=child.id,
        payload={"parentClassName": edit.targetCode},
        objectKey=classObjectKey(child.class_name),
    )


def _planCreateRelation(edit: CanvasEdit) -> CanvasDraftItem:
    """新增语义关系 ⇒ ``SEMANTIC_RELATION / CREATE``（按三元组身份）。"""
    source = edit.sourceCode or ""
    target = edit.targetCode or ""
    relType = edit.relationType or ""
    return CanvasDraftItem(
        kind="SEMANTIC_RELATION",
        operation="CREATE",
        targetId=None,
        payload={
            "sourceClassName": source,
            "targetClassName": target,
            "relationType": relType,
        },
        objectKey=relationObjectKey(source, relType, target),
    )


def _planDeleteRelation(
    edit: CanvasEdit,
    byCode: dict[str, OntologyClass],
    relationTriples: dict[tuple[int, int, str], OntologyRelation],
) -> tuple[CanvasDraftItem | None, CanvasIssue | None]:
    """撤销语义连线 ⇒ ``SEMANTIC_RELATION / DELETE``（targetId = 既有关系行 id）。"""
    relation = _existingRelation(edit, byCode, relationTriples)
    if relation is None:
        return None, CanvasIssue(
            code=ISSUE_TARGET_NOT_FOUND,
            message=(
                f"语义关系 {edit.sourceCode} → {edit.targetCode}"
                f"（{edit.relationType}）不存在"
            ),
            field="relationType",
            fixHint="刷新画布后再撤销连线",
        )
    return (
        CanvasDraftItem(
            kind="SEMANTIC_RELATION",
            operation="DELETE",
            targetId=relation.id,
            payload={},
            objectKey=relationObjectKey(
                edit.sourceCode or "",
                edit.relationType or "",
                edit.targetCode or "",
            ),
        ),
        None,
    )


def _asRawTemplate(
    classes: list[RawEntity],
    relations: list[RawEntity],
) -> RawTemplate:
    """把画布编辑转成 ONT-09 模板形状（⇒ 复用同一套校验器）。"""
    return RawTemplate(
        meta={
            "schemaVersion": "ont-template/v1",
            "templateCode": "ontology-canvas",
            "templateVersion": "1",
        },
        meta_locs={},
        classes=classes,
        properties=[],
        joins=[],
        relations=relations,
        issues=[],
    )


def _issuesFromTemplate(parsed: ParsedTemplate) -> list[CanvasIssue]:
    """把模板问题转成画布问题（保留原码 ⇒ 两个入口一致）。"""
    return [
        CanvasIssue(
            code=issue.code,
            message=issue.message,
            severity=issue.severity,
            field=issue.field,
            fixHint=issue.fix_hint,
        )
        for issue in parsed.issues
        if issue.severity == "error"
    ]


__all__ = [
    "CanvasDraftItem",
    "CanvasDraftPlan",
    "CanvasEdit",
    "CanvasIssue",
    "CanvasValidation",
    "EDIT_KIND_CREATE_RELATION",
    "EDIT_KIND_DELETE_RELATION",
    "EDIT_KIND_SET_PARENT",
    "EDIT_KIND_SET_PROPERTY_REF",
    "ISSUE_CYCLE",
    "ISSUE_DUPLICATE",
    "ISSUE_INVALID_RELATION_TYPE",
    "ISSUE_MISSING_REFERENCE",
    "ISSUE_NOT_DRAFTABLE",
    "ISSUE_SELF_RELATION",
    "ISSUE_STALE",
    "ISSUE_TARGET_NOT_FOUND",
    "ISSUE_UNKNOWN_CLASS",
    "ISSUE_UNKNOWN_PROPERTY",
    "OntologyCanvasEditService",
]
