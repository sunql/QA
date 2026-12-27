"""R4 · 同批稳定键解析与批内校验（共享草稿服务侧，只读分析）。

在同一次草稿批次（``draftKey``）内：
- **批内新建类**（``CLASS/CREATE`` 的 ``className``）可作为**同批**属性所属类、
  父类、引用类与语义关系端点 ⇒ 同批端点不再要求「必须已发布到治理表」；
- 写入前先校验四类问题：**重复**（同批同类/属性键重复）、**缺失**（引用既不在
  活类也不在本批）、**跨域**（引用命中属性域键，或只存在于**其他**未发布草稿）、
  **歧义**（活类同名多行）。

⚠️ 本模块只做分析（SELECT）；写入由草稿服务 / 治理投影按依赖顺序完成。
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import ConflictError, ValidationError
from app.domain.knowledge_draft_models import KnowledgeDraftChange
from app.domain.models import OntologyClass
from app.services.knowledge.draft_manifest import (
    KIND_CLASS,
    KIND_PROPERTY,
    OPERATION_CREATE,
)

#: 批内校验问题码（与统一预检同码族）。
CODE_DUPLICATE = "DUPLICATE_CODE"
CODE_AMBIGUOUS = "AMBIGUOUS_KEY"
CODE_CROSS_DOMAIN = "CROSS_DOMAIN_REFERENCE"

_OPEN_STATUSES = ("DRAFT", "APPROVED", "PUBLISHING")


@dataclass(frozen=True, slots=True)
class BatchIssue:
    """一条批内校验问题（不可变）。"""

    code: str
    message: str
    field: str | None = None
    fixHint: str | None = None
    itemOrder: int | None = None
    targetKind: str | None = None
    details: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class BatchContext:
    """一个批次的稳定键上下文（不可变）。"""

    new_classes: frozenset[str] = frozenset()
    ambiguous_classes: frozenset[str] = frozenset()
    cross_batch_owners: Mapping[str, str] = field(default_factory=dict)
    property_names: frozenset[str] = frozenset()
    issues: tuple[BatchIssue, ...] = ()

    def hasBatchClass(self, name: str | None) -> bool:
        return bool(name) and name in self.new_classes

    def classRefIssue(
        self,
        name: str | None,
        *,
        field: str | None,
        itemOrder: int | None,
        targetKind: str | None,
    ) -> BatchIssue | None:
        """引用类名但既非活类也非本批新建时的细分类问题。"""
        if not name or name in self.new_classes:
            return None
        if name in self.ambiguous_classes:
            return BatchIssue(
                code=CODE_AMBIGUOUS,
                message=f"类 {name!r} 存在多条同名活类（歧义引用）",
                field=field,
                fixHint="先清理同名活类（保留唯一活版本）后再引用",
                itemOrder=itemOrder,
                targetKind=targetKind,
            )
        owner = self.cross_batch_owners.get(name)
        if owner is not None:
            return BatchIssue(
                code=CODE_CROSS_DOMAIN,
                message=(
                    f"类 {name!r} 仅存在于另一未发布草稿（draftKey={owner}）"
                    "⇒ 跨批次/跨域引用"
                ),
                field=field,
                fixHint="先发布该草稿，或把类创建并入本批后再引用",
                itemOrder=itemOrder,
                targetKind=targetKind,
                details={"otherDraftKey": owner},
            )
        if name in self.property_names:
            return BatchIssue(
                code=CODE_CROSS_DOMAIN,
                message=f"引用 {name!r} 属于属性域（不是本体类）⇒ 跨域引用",
                field=field,
                fixHint="语义关系端点/父类/引用类必须是本体类编码，不能填属性编码",
                itemOrder=itemOrder,
                targetKind=targetKind,
            )
        return None


def _kindOf(item: Any) -> str:
    return str(getattr(item, "kind", None) or getattr(item, "target_kind", None) or "")


def _payloadOf(item: Any) -> dict[str, Any]:
    payload = getattr(item, "payload", {}) or {}
    return dict(payload) if isinstance(payload, Mapping) else {}


def _operationOf(item: Any) -> str:
    return str(getattr(item, "operation", "") or "")


async def _liveAmbiguousClasses(session: AsyncSession) -> frozenset[str]:
    rows = (
        await session.execute(
            select(OntologyClass.class_name)
            .where(OntologyClass.valid_to.is_(None))
            .group_by(OntologyClass.class_name)
            .having(func.count(OntologyClass.id) > 1)
        )
    ).scalars().all()
    return frozenset(str(name) for name in rows)


async def _otherDraftClassOwners(
    session: AsyncSession, *, excludeDraftKey: str | None
) -> dict[str, str]:
    stmt = select(KnowledgeDraftChange).where(
        KnowledgeDraftChange.target_kind == KIND_CLASS,
        KnowledgeDraftChange.operation == OPERATION_CREATE,
        KnowledgeDraftChange.status.in_(_OPEN_STATUSES),
    )
    if excludeDraftKey:
        stmt = stmt.where(KnowledgeDraftChange.draft_key != excludeDraftKey)
    rows = (await session.execute(stmt.order_by(KnowledgeDraftChange.id))).scalars().all()
    owners: dict[str, str] = {}
    for row in rows:
        name = _payloadOf(row).get("className")
        if isinstance(name, str) and name.strip():
            owners.setdefault(name.strip(), row.draft_key)
    return owners


def _batchDuplicates(
    newClasses: list[str], propertyKeys: list[tuple[str, str]]
) -> list[BatchIssue]:
    issues: list[BatchIssue] = []
    for name, count in Counter(newClasses).items():
        if count > 1:
            issues.append(
                BatchIssue(
                    code=CODE_DUPLICATE,
                    message=f"同批新建类编码 {name!r} 重复出现（{count} 次）",
                    field="className",
                    fixHint="同一批内类编码必须唯一：合并或删除重复项",
                    targetKind=KIND_CLASS,
                )
            )
    for key, count in Counter(propertyKeys).items():
        if count > 1:
            issues.append(
                BatchIssue(
                    code=CODE_DUPLICATE,
                    message=f"同批新建属性 {key[0]}.{key[1]} 重复出现（{count} 次）",
                    field="propertyName",
                    fixHint="同一批内（类, 属性）编码必须唯一：合并或删除重复项",
                    targetKind=KIND_PROPERTY,
                )
            )
    return issues


async def analyzeDraftBatch(
    session: AsyncSession,
    items: Sequence[Any],
    *,
    excludeDraftKey: str | None = None,
) -> BatchContext:
    """分析一组草稿项的批内稳定键（只读）。"""
    newClassNames: list[str] = []
    propertyKeys: list[tuple[str, str]] = []
    propertyNames: set[str] = set()
    for item in items:
        kind, operation, payload = _kindOf(item), _operationOf(item), _payloadOf(item)
        if kind == KIND_CLASS and operation == OPERATION_CREATE:
            name = payload.get("className")
            if isinstance(name, str) and name.strip():
                newClassNames.append(name.strip())
        if kind == KIND_PROPERTY and operation == OPERATION_CREATE:
            cls = payload.get("className")
            prop = payload.get("propertyName")
            if isinstance(cls, str) and isinstance(prop, str) and cls.strip() and prop.strip():
                propertyKeys.append((cls.strip(), prop.strip()))
                propertyNames.add(prop.strip())
                propertyNames.add(f"{cls.strip()}.{prop.strip()}")
    issues = _batchDuplicates(newClassNames, propertyKeys)
    owners = await _otherDraftClassOwners(session, excludeDraftKey=excludeDraftKey)
    for name in sorted(set(newClassNames)):
        owner = owners.get(name)
        if owner is not None:
            issues.append(
                BatchIssue(
                    code=CODE_CROSS_DOMAIN,
                    message=(
                        f"类编码 {name!r} 已被另一未发布草稿（draftKey={owner}）"
                        "占用 ⇒ 跨批次/跨域冲突"
                    ),
                    field="className",
                    fixHint="先发布或撤销该草稿后再使用该编码",
                    targetKind=KIND_CLASS,
                    details={"otherDraftKey": owner},
                )
            )
    return BatchContext(
        new_classes=frozenset(newClassNames),
        ambiguous_classes=await _liveAmbiguousClasses(session),
        cross_batch_owners=owners,
        property_names=frozenset(propertyNames),
        issues=tuple(issues),
    )


def raiseForBatchIssue(issue: BatchIssue) -> None:
    """把批内问题转成领域异常（带机器可读 details.code）。"""
    details: dict[str, Any] = {"code": issue.code}
    if issue.details:
        details.update(issue.details)
    if issue.code == CODE_DUPLICATE:
        raise ConflictError(issue.message, details=details)
    if issue.code == CODE_AMBIGUOUS:
        raise ConflictError(issue.message, details=details)
    if issue.code == CODE_CROSS_DOMAIN:
        raise ConflictError(issue.message, details=details)
    raise ValidationError(issue.message, details=details)


__all__ = [
    "CODE_AMBIGUOUS",
    "CODE_CROSS_DOMAIN",
    "CODE_DUPLICATE",
    "BatchContext",
    "BatchIssue",
    "analyzeDraftBatch",
    "raiseForBatchIssue",
]
