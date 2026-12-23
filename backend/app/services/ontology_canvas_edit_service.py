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

⚠️ **当前草稿类型只覆盖类 / 属性**：画布的「连线」若是**语义关系**
（``ontology_relation``），INT-02 草稿**没有对应类型** ⇒ 本包**不新造类型**
（那是 INT-02 契约变更，需主控裁决）⇒ 语义连线在本包**只读 + 可校验**，
真正落草稿的部分 = **类层级改父类**（KIND_CLASS）与 **属性改引用类**
（KIND_PROPERTY）——这两类**已能**落 INT-02 草稿。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.models import OntologyClass, OntologyProperty, OntologyRelation
from app.services.ontology_object_key import classObjectKey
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

#: 画布编辑的问题码（与 ONT-09 模板问题码同形 ⇒ 前端一套提示）。
ISSUE_CYCLE = "CYCLIC_INHERITANCE"
ISSUE_MISSING_REFERENCE = "MISSING_REFERENCE"
ISSUE_DUPLICATE = "DUPLICATE_CODE"
ISSUE_STALE = "STALE_REVISION"
ISSUE_UNKNOWN_CLASS = "UNKNOWN_CLASS"
ISSUE_UNKNOWN_PROPERTY = "UNKNOWN_PROPERTY"
ISSUE_INVALID_RELATION_TYPE = "INVALID_RELATION_TYPE"
ISSUE_SELF_RELATION = "SELF_RELATION"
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

    #: INT-02 草稿类型（``PROPERTY`` / ``CLASS``）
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

        if templateClasses or templateRelations:
            parsed: ParsedTemplate = finalizeTemplate(
                _asRawTemplate(templateClasses, templateRelations),
                existing_class_names=set(byCode),
                existing_parent_by_code=existingParent,
            )
            issues.extend(_issuesFromTemplate(parsed))

        issues.extend(await self._duplicateRelationIssues(session, edits, byCode))
        issues.extend(await self._staleIssues(session, edits, byCode))
        return CanvasValidation(
            issues=tuple(issues), affectedClassCodes=tuple(sorted(affected))
        )

    async def _duplicateRelationIssues(
        self,
        session: AsyncSession,
        edits: list[CanvasEdit],
        byCode: dict[str, OntologyClass],
    ) -> list[CanvasIssue]:
        """重复边：同一 ``(source, target, relationType)`` 三元组已存在。

        ⚠️ 与 ``ontology_relation`` 的唯一约束同口径（``uq_ontology_relation_triple``）。
        """
        issues: list[CanvasIssue] = []
        existing = {
            (rel.source_class_id, rel.target_class_id, rel.relation_type)
            for rel in (
                (await session.execute(select(OntologyRelation))).scalars().all()
            )
        }
        seen: set[tuple[int, int, str]] = set()
        for edit in edits:
            if edit.kind != EDIT_KIND_CREATE_RELATION:
                continue
            source = byCode.get(edit.sourceCode or "")
            target = byCode.get(edit.targetCode or "")
            if source is None or target is None:
                continue
            triple = (source.id, target.id, edit.relationType or "")
            if triple in existing or triple in seen:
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
    ) -> list[CanvasIssue]:
        """过期修订：打开画布后目标行已被改动（INT-02 ``base_digest`` 口径）。"""
        from app.services.knowledge.draft_change_service import effectiveDigest

        issues: list[CanvasIssue] = []
        for edit in edits:
            if not edit.baseDigest:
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

        ⚠️ 语义关系连线（``CREATE_RELATION``）在 INT-02 草稿里**没有对应类型**
        ⇒ 本包**不新造类型**（契约变更需主控裁决）⇒ 标 ``ONT07_EDIT_NOT_DRAFTABLE``
        并**不**落草稿（⇒ 不产生半成品草稿）。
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

        items: list[CanvasDraftItem] = []
        blocked: list[CanvasIssue] = []
        for edit in edits:
            if edit.kind == EDIT_KIND_SET_PARENT:
                child = byCode.get(edit.sourceCode or "")
                if child is None:
                    continue
                items.append(
                    CanvasDraftItem(
                        kind="CLASS",
                        operation="UPDATE",
                        targetId=child.id,
                        payload={"parentClassName": edit.targetCode},
                        objectKey=f"class:{child.class_name}",
                    )
                )
            elif edit.kind == EDIT_KIND_SET_PROPERTY_REF:
                prop = await self._findProperty(
                    session, byCode, edit.sourceCode or "", edit.propertyCode or ""
                )
                if prop is None:
                    blocked.append(
                        CanvasIssue(
                            code=ISSUE_UNKNOWN_PROPERTY,
                            message=(
                                f"属性 {edit.sourceCode}.{edit.propertyCode} 不存在"
                            ),
                            field="propertyCode",
                            fixHint="先在本体页创建该属性",
                        )
                    )
                    continue
                items.append(
                    CanvasDraftItem(
                        kind="PROPERTY",
                        operation="UPDATE",
                        targetId=prop.id,
                        payload={
                            "refClassName": edit.targetCode,
                            "isForeignKey": True,
                        },
                        objectKey=f"property:{prop.class_id}:{prop.property_name}",
                    )
                )
            elif edit.kind == EDIT_KIND_CREATE_RELATION:
                blocked.append(
                    CanvasIssue(
                        code=ISSUE_NOT_DRAFTABLE,
                        message=(
                            "语义关系连线暂不支持写入草稿："
                            "INT-02 草稿类型尚未覆盖关系类变更"
                        ),
                        field="kind",
                        fixHint="请在本体页「语义关系」页签维护，或由主控裁决扩展草稿类型",
                    )
                )
        return CanvasDraftPlan(items=tuple(items), blocked=tuple(blocked))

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
    "EDIT_KIND_SET_PARENT",
    "EDIT_KIND_SET_PROPERTY_REF",
    "ISSUE_CYCLE",
    "ISSUE_DUPLICATE",
    "ISSUE_INVALID_RELATION_TYPE",
    "ISSUE_MISSING_REFERENCE",
    "ISSUE_NOT_DRAFTABLE",
    "ISSUE_SELF_RELATION",
    "ISSUE_STALE",
    "ISSUE_UNKNOWN_CLASS",
    "ISSUE_UNKNOWN_PROPERTY",
    "OntologyCanvasEditService",
]
