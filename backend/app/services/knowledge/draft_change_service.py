"""**草稿隔离**的写路径（V1.5 INT-02 · C 线主责）。

一句话
------
「**编辑草稿期间，生效数据一个字都不变**；发布时**成组原子切换**，
切换失败不留半生效状态。」

三条不可让步的口径
------------------
1. **草稿不写生效表**：草稿项只落 ``knowledge_draft_change`` ⇒ 生效对象、
   生效快照（``semantic_release`` ACTIVE）、向量索引、图投影**全部不变**。
2. **草稿指向发布基线**：打开草稿时记下当前 ACTIVE 发布 id（``base_release_id``）
   ⇒ 发布时若基线已漂移 ⇒ **拒绝**（旧批准不得覆盖新基线）。
3. **修订号只用于并发控制**：``base_digest`` 是**并发令牌**（不是版本号）；
   **候选摘要** ``candidate_digest`` 是**审批绑定** ⇒ 审批后改动 ⇒ 旧批准失效。

发布链（复用既有 ONT-03 资产，**不建第二份**）
------------------------------------------------
    草稿（已批准）
      → 候选快照 = 基线快照 + 草稿候选（纯变换，见 ``draft_manifest``）
      → Schema 闸（``semantic_manifest_schema.validateManifest``）
      → 影响面核验（``ontology_impact_service.assessReleaseImpact``；未知/不完整 ⇒ 不激活）
      → ``semantic_release`` DRAFT → VALIDATED → ACTIVE（既有状态机；切换原子）
      → 投影（工作副本外的派生面）按版本记录 + 可重放

⚠️ **不代签**：审批、发布都是**显式动作**，本服务只提供机制与判据；
谁审批、谁发布由调用方（角色/权限）决定。

⚠️ **不改其他线的契约**：发布闸门 / 差异 / 影响面 / 基线判定全部**调用**既有
模块，不改其判定逻辑；查询时点（B 线）与维护/发布权限（D 线）由各自负责。
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import ConflictError, NotFoundError, ValidationError
from app.domain.knowledge_draft_models import KnowledgeDraftChange
from app.domain.models import (
    AuditLog,
    DocumentEntityRelation,
    OntologyClass,
    OntologyProperty,
    OntologyRelation,
)
from app.domain.ontology_modeling_models import ModelingCandidate
from app.domain.semantic_manifest_schema import SCHEMA_VERSION, validateManifest
from app.services.knowledge.draft_batch_context import (
    BatchContext,
    analyzeDraftBatch,
    raiseForBatchIssue,
)
from app.services.knowledge.draft_manifest import (
    KIND_CLASS,
    KIND_DOCUMENT_RELATION,
    KIND_PROPERTY,
    KIND_SEMANTIC_RELATION,
    OPERATION_CREATE,
    OPERATION_DELETE,
    OPERATION_UPDATE,
    DraftPayloadError,
    ResolvedDraftItem,
    applyDraftItemsToManifest,
    validatePayload,
)
from app.services.knowledge.draft_semantic_relation import (
    raiseForSemanticIssue,
    relationTypeText,
    semanticRelationObjectKey,
    validateSemanticRelationItem,
)
from app.services.messages_zh import (
    MSG_DOCUMENT_REL_VALIDITY_OVERLAP,
    MSG_DRAFT_ALREADY_PUBLISHED,
    MSG_DRAFT_APPROVAL_STALE,
    MSG_DRAFT_BASE_STALE,
    MSG_DRAFT_BASELINE_DRIFTED,
    MSG_DRAFT_BLOCKS_DIRECT_WRITE,
    MSG_DRAFT_PUBLISH_BUSY,
    MSG_DRAFT_REVOKED,
    MSG_DRAFT_STATUS_INVALID,
)
from app.services.ontology_impact_service import assessReleaseImpact
from app.services.semantic_registry_service import semanticRegistry
from app.services.semantic_release_baseline import decideBaseline
from app.services.semantic_release_service import semanticReleaseService

logger = logging.getLogger(__name__)

#: 草稿项状态。
STATUS_DRAFT = "DRAFT"
STATUS_APPROVED = "APPROVED"
STATUS_REJECTED = "REJECTED"
STATUS_PUBLISHING = "PUBLISHING"
STATUS_PUBLISHED = "PUBLISHED"
#: 批次撤销（未发布草稿整批作废；保留行与审计，不删历史）。
STATUS_REVOKED = "REVOKED"

#: 「未发布」= 仍然占着目标的草稿状态（⇒ 旧写入口不得绕行）。
OPEN_DRAFT_STATUSES = (STATUS_DRAFT, STATUS_APPROVED, STATUS_PUBLISHING)

#: 一个草稿组最多多少项（防体量失控）。
MAX_DRAFT_ITEMS = 200

#: 草稿键的最大长度（与列宽一致）。
MAX_DRAFT_KEY_LENGTH = 64

#: 可核实来源类型（只认**真实记录**：建模候选 / 模板导入审计）；
#: 缺记录的来源（如画布草稿）返回 ``None``，绝不按键前缀推断。
SOURCE_TYPE_AI_MODELING = "AI_MODELING"
SOURCE_TYPE_TEMPLATE_IMPORT = "TEMPLATE_IMPORT"

#: 模板导入审计的实体类型（与 ``ontology_import_audit.AUDIT_ENTITY`` 一致）。
_IMPORT_AUDIT_ENTITY = "ONTOLOGY_IMPORT"


class DraftError(ConflictError):
    """草稿相关的冲突（复用 409 语义）。"""


@dataclass(frozen=True, slots=True)
class DraftItemInput:
    """一条草稿项的**输入**（不可变）。

    Attributes:
        kind: 变更对象类型（PROPERTY / CLASS / DOCUMENT_RELATION /
            SEMANTIC_RELATION）。
        operation: 变更类型（CREATE / UPDATE / DELETE）。
        targetId: 生效行 id（``CREATE`` 时可空）。
        payload: 候选内容。
    """

    kind: str
    operation: str
    targetId: int | None
    payload: dict[str, Any]


@dataclass(frozen=True, slots=True)
class DraftItemView:
    """一条草稿项的**读模型**（不可变）。"""

    id: int
    itemOrder: int
    kind: str
    operation: str
    targetId: int | None
    payload: dict[str, Any]
    baseDigest: str
    baseReleaseId: int | None
    candidateDigest: str | None
    status: str
    createdBy: str
    reviewedBy: str | None
    publishedAt: datetime | None

    def asJson(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "itemOrder": self.itemOrder,
            "kind": self.kind,
            "operation": self.operation,
            "targetId": self.targetId,
            "payload": self.payload,
            "baseDigest": self.baseDigest,
            "baseReleaseId": self.baseReleaseId,
            "candidateDigest": self.candidateDigest,
            "status": self.status,
            "createdBy": self.createdBy,
            "reviewedBy": self.reviewedBy,
            "publishedAt": self.publishedAt.isoformat() if self.publishedAt else None,
        }


@dataclass(frozen=True, slots=True)
class DraftGroupView:
    """一个草稿组（成组发布单元）的读模型（不可变）。

    ``releaseId`` 是**发布产物**的真实归属（取自组内一致的 ``release_id``）：
    - 未发布 / 历史未记录 ⇒ ``None``；
    - 组内归属不一致 ⇒ ``None`` + ``releaseIdConflict=True``（告警，不自动挑最大值）；
    - 绝不是创建时基线 ``baseReleaseId`` 的替代品。
    """

    draftKey: str
    status: str
    baseReleaseId: int | None
    createdBy: str
    items: tuple[DraftItemView, ...]
    releaseId: int | None = None
    releaseIdConflict: bool = False
    createdTime: datetime | None = None
    sourceType: str | None = None
    sourceRef: str | None = None

    def asJson(self) -> dict[str, Any]:
        return {
            "draftKey": self.draftKey,
            "status": self.status,
            "baseReleaseId": self.baseReleaseId,
            "createdBy": self.createdBy,
            "items": [item.asJson() for item in self.items],
            "releaseId": self.releaseId,
            "releaseIdConflict": self.releaseIdConflict,
            "createdTime": self.createdTime.isoformat() if self.createdTime else None,
            "sourceType": self.sourceType,
            "sourceRef": self.sourceRef,
        }


@dataclass(frozen=True, slots=True)
class DraftPublishResult:
    """一次成组发布的结果（不可变）。"""

    draftKey: str
    releaseId: int
    version: str
    manifestHash: str
    previousReleaseId: int | None
    projectionStates: tuple[tuple[str, str], ...]

    def asJson(self) -> dict[str, Any]:
        return {
            "draftKey": self.draftKey,
            "releaseId": self.releaseId,
            "version": self.version,
            "manifestHash": self.manifestHash,
            "previousReleaseId": self.previousReleaseId,
            "projections": [
                {"target": target, "status": status}
                for target, status in self.projectionStates
            ],
        }


# ---------------------------------------------------------------------------
# 摘要（并发控制 / 审批绑定）
# ---------------------------------------------------------------------------


def digestOf(payload: dict[str, Any]) -> str:
    """候选内容的**稳定摘要**（规范化 JSON 的 SHA-256）。

    ⚠️ 与 ``manifestHash`` **同算法**（规范化 JSON + SHA-256）⇒ 同一份内容
    在任何环境都得到同一个摘要 ⇒ 审批绑定可跨进程核对。
    """
    raw = json.dumps(
        payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def effectiveDigest(
    session: AsyncSession, *, kind: str, targetId: int | None
) -> str:
    """生效行的**内容摘要**（并发控制基线）。

    ⚠️ **只含内容，不含 ``updated_time``**：草稿要回答的是「我看到的那个值
    还在不在」，而不是「这行有没有被碰过」⇒ 无关的触碰不该让草稿失效。

    Args:
        session: 数据库会话。
        kind: 变更对象类型。
        targetId: 生效行 id。

    Returns:
        64 位小写十六进制摘要；目标不存在 ⇒ 空串（``CREATE`` 场景）。
    """
    if targetId is None:
        return digestOf({})
    if kind == KIND_PROPERTY:
        row = await session.get(OntologyProperty, targetId)
        if row is None:
            return digestOf({})
        return digestOf(
            {
                "propertyName": row.property_name,
                "propertyAlias": row.property_alias,
                "businessAliases": list(row.business_aliases or []),
                "description": row.description,
                "dataType": row.data_type,
                "isPrimaryKey": bool(row.is_primary_key),
                "isForeignKey": bool(row.is_foreign_key),
                "sourceColumn": row.source_column,
                "unit": row.unit,
                "allowedValues": list(row.allowed_values or []),
                "isNotNull": row.is_not_null,
                "minValue": row.min_value,
                "maxValue": row.max_value,
                "regexPattern": row.regex_pattern,
            }
        )
    if kind == KIND_CLASS:
        row = await session.get(OntologyClass, targetId)
        if row is None:
            return digestOf({})
        return digestOf(
            {
                "className": row.class_name,
                "classAlias": row.class_alias,
                "description": row.description,
                "sourceTable": row.source_table,
                "objectType": row.object_type,
                "objectOwner": row.object_owner,
                "parentClassId": row.parent_class_id,
                "validTo": row.valid_to.isoformat() if row.valid_to else None,
            }
        )
    if kind == KIND_DOCUMENT_RELATION:
        row = await session.get(DocumentEntityRelation, targetId)
        if row is None:
            return digestOf({})
        return digestOf(
            {
                "documentId": row.document_id,
                "entityType": row.entity_type,
                "entityKey": row.entity_key,
                "relationType": str(row.relation_type),
                "validFrom": row.valid_from.isoformat() if row.valid_from else None,
                "validTo": row.valid_to.isoformat() if row.valid_to else None,
            }
        )
    if kind == KIND_SEMANTIC_RELATION:
        row = await session.get(OntologyRelation, targetId)
        if row is None:
            return digestOf({})
        return digestOf(
            {
                "sourceClassId": row.source_class_id,
                "targetClassId": row.target_class_id,
                "relationType": relationTypeText(row.relation_type),
                "description": row.description,
            }
        )
    raise ValidationError(f"未知的变更对象类型：{kind}")


# ---------------------------------------------------------------------------
# 直写旁路守卫
# ---------------------------------------------------------------------------


async def findOpenDraft(
    session: AsyncSession, *, kind: str, targetId: int | None
) -> KnowledgeDraftChange | None:
    """找该目标上**未发布**的草稿项（没有 ⇒ ``None``）。"""
    if targetId is None:
        return None
    # 用 ``.first()`` 取首行（返回 Row，``row[0]`` 是 ORM 实体）：既有单测的
    # 最小 fake session 只实现 ``first()`` / ``scalar_one_or_none()``，没有
    # ``scalars()``（test_governance_extension_acl 的 _Result）⇒ 不用 ``scalars()``
    # 才不会把大量无 DB 直写用例打红。
    row = (
        await session.execute(
            select(KnowledgeDraftChange)
            .where(
                KnowledgeDraftChange.target_kind == kind,
                KnowledgeDraftChange.target_id == targetId,
                KnowledgeDraftChange.status.in_(OPEN_DRAFT_STATUSES),
            )
            .order_by(KnowledgeDraftChange.id.desc())
            .limit(1)
        )
    ).first()
    return row[0] if row is not None else None


async def assertNoOpenDraft(
    session: AsyncSession, *, kind: str, targetId: int | None
) -> None:
    """**旧写入口不得绕行**：目标上有未发布草稿 ⇒ 拒绝直写（409）。

    为什么只在「有草稿时」才拦：本包**不**改既有直写语义（存量接口的行为、
    既有测试都不变）⇒ 只有当有人**已经用草稿流程**接管了这个目标时，才禁止
    直写绕过草稿发布。
    """
    draft = await findOpenDraft(session, kind=kind, targetId=targetId)
    if draft is None:
        return
    raise DraftError(
        MSG_DRAFT_BLOCKS_DIRECT_WRITE.format(
            kind=kind, targetId=targetId, draftKey=draft.draft_key
        ),
        details={
            "code": "DRAFT_BLOCKS_DIRECT_WRITE",
            "draftKey": draft.draft_key,
            "targetKind": kind,
            "targetId": targetId,
        },
    )


async def assertNoOpenSemanticRelationDraft(
    session: AsyncSession,
    *,
    sourceClassName: str,
    targetClassName: str,
    relationType: str,
) -> None:
    """**旧写入口不得绕行草稿**（语义关系按**三元组身份**匹配）。

    新建语义关系时目标行还不存在 ⇒ 按草稿载荷里的
    ``sourceClassName / targetClassName / relationType`` 匹配（未发布状态的草稿
    ⇒ 409）。
    """
    rows = (
        await session.execute(
            select(KnowledgeDraftChange).where(
                KnowledgeDraftChange.target_kind == KIND_SEMANTIC_RELATION,
                KnowledgeDraftChange.operation == OPERATION_CREATE,
                KnowledgeDraftChange.status.in_(OPEN_DRAFT_STATUSES),
            )
        )
    ).scalars().all()
    for row in rows:
        payload = row.payload or {}
        if (
            payload.get("sourceClassName") == sourceClassName
            and payload.get("targetClassName") == targetClassName
            and str(payload.get("relationType")) == str(relationType)
        ):
            raise DraftError(
                f"语义关系 {sourceClassName} → {targetClassName}（{relationType}）"
                f"存在未发布的草稿（draftKey={row.draft_key}）⇒ 旧写入口不得绕行",
                details={
                    "code": "DRAFT_BLOCKS_DIRECT_WRITE",
                    "draftKey": row.draft_key,
                    "targetKind": KIND_SEMANTIC_RELATION,
                    "objectKey": semanticRelationObjectKey(
                        sourceClassName, targetClassName, relationType
                    ),
                },
            )


# ---------------------------------------------------------------------------
# 草稿服务
# ---------------------------------------------------------------------------


class DraftChangeService:
    """草稿的建 / 批 / 驳回 / 成组发布。"""

    async def openDraft(
        self,
        session: AsyncSession,
        *,
        draftKey: str,
        items: list[DraftItemInput],
        actor: str,
    ) -> DraftGroupView:
        """建一个草稿组（**不写生效表**）。

        Args:
            session: 数据库会话。
            draftKey: 草稿键（成组发布单元；同一键只允许存在一组）。
            items: 草稿项。
            actor: 操作人。

        Returns:
            草稿组读模型。
        """
        key = (draftKey or "").strip()
        if not key or len(key) > MAX_DRAFT_KEY_LENGTH:
            raise ValidationError(
                f"draftKey 必须非空且不超过 {MAX_DRAFT_KEY_LENGTH} 字符"
            )
        if not items:
            raise ValidationError("草稿至少要有一项变更")
        if len(items) > MAX_DRAFT_ITEMS:
            raise ValidationError(f"草稿项数超过上限 {MAX_DRAFT_ITEMS}")
        existing = await self._loadItems(session, key)
        if existing:
            raise DraftError(
                MSG_DRAFT_STATUS_INVALID.format(
                    draftKey=key, status=existing[0].status, action="重复建草稿"
                )
            )
        snapshot = await semanticRegistry.getActive(session, domainCode=None)
        baseReleaseId = snapshot.id if snapshot is not None else None
        batchContext = await analyzeDraftBatch(session, items, excludeDraftKey=key)
        if batchContext.issues:
            raiseForBatchIssue(batchContext.issues[0])
        resolved = await self._resolveItems(session, items, batchContext=batchContext)
        rows: list[KnowledgeDraftChange] = []
        for order, (item, target) in enumerate(zip(items, resolved, strict=True), start=1):
            baseDigest = await effectiveDigest(
                session, kind=item.kind, targetId=target.targetId
            )
            rows.append(
                KnowledgeDraftChange(
                    draft_key=key,
                    item_order=order,
                    target_kind=item.kind,
                    target_id=target.targetId,
                    operation=item.operation,
                    payload=dict(item.payload),
                    base_digest=baseDigest,
                    base_release_id=baseReleaseId,
                    status=STATUS_DRAFT,
                    created_by=actor,
                )
            )
        session.add_all(rows)
        await session.commit()
        for row in rows:
            await session.refresh(row)
        logger.info(
            "草稿已建立：key=%s items=%s baseRelease=%s actor=%s",
            key,
            len(rows),
            baseReleaseId,
            actor,
        )
        return await self.getDraft(session, draftKey=key)

    async def listDrafts(
        self,
        session: AsyncSession,
        *,
        limit: int = 50,
        offset: int = 0,
        releaseId: int | None = None,
    ) -> list[DraftGroupView]:
        """列草稿组（按草稿键倒序）。

        ``releaseId`` 可选**精确过滤**：只返回「组内归属一致且等于该版本」的草稿组
        ⇒ 语义发布详情可据此反查来源草稿。**先过滤再分页**（HAVING 在
        LIMIT/OFFSET 之前生效），且不依据键前缀推断来源。
        """
        groupQuery = select(KnowledgeDraftChange.draft_key).group_by(
            KnowledgeDraftChange.draft_key
        )
        if releaseId is not None:
            groupQuery = groupQuery.having(
                # 全部行都有 release_id（无历史空值混入）
                func.count(KnowledgeDraftChange.id)
                == func.count(KnowledgeDraftChange.release_id),
                # 仅一个取值，且等于目标版本
                func.count(func.distinct(KnowledgeDraftChange.release_id)) == 1,
                func.min(KnowledgeDraftChange.release_id) == releaseId,
            )
        keys = (
            await session.execute(
                groupQuery.order_by(KnowledgeDraftChange.draft_key.desc())
                .limit(limit)
                .offset(offset)
            )
        ).scalars().all()
        if not keys:
            return []
        groups = [
            _toGroupView(await self._loadItems(session, key)) for key in keys
        ]
        sources = await resolveDraftSources(session, list(keys))
        return [
            _withSource(group, sources.get(group.draftKey)) for group in groups
        ]

    async def getDraft(self, session: AsyncSession, *, draftKey: str) -> DraftGroupView:
        """取一个草稿组（不存在 ⇒ 404）。"""
        rows = await self._loadItems(session, draftKey)
        if not rows:
            raise NotFoundError(f"草稿 {draftKey} 不存在")
        group = _toGroupView(rows)
        sources = await resolveDraftSources(session, [draftKey])
        return _withSource(group, sources.get(draftKey))

    async def approveDraft(
        self, session: AsyncSession, *, draftKey: str, actor: str
    ) -> DraftGroupView:
        """审批：把**候选摘要**绑定到每一项（此后改动 ⇒ 旧批准失效）。"""
        rows = await self._loadItems(session, draftKey, forUpdate=True)
        if not rows:
            raise NotFoundError(f"草稿 {draftKey} 不存在")
        for row in rows:
            if row.status == STATUS_REVOKED:
                raise DraftError(
                    MSG_DRAFT_REVOKED.format(draftKey=draftKey, action="审批"),
                    details={"code": "DRAFT_REVOKED", "draftKey": draftKey},
                )
            if row.status not in (STATUS_DRAFT, STATUS_APPROVED):
                raise DraftError(
                    MSG_DRAFT_STATUS_INVALID.format(
                        draftKey=draftKey, status=row.status, action="审批"
                    )
                )
        for row in rows:
            row.candidate_digest = digestOf(dict(row.payload))
            row.status = STATUS_APPROVED
            row.reviewed_by = actor
        await session.commit()
        logger.info("草稿已批准：key=%s items=%s actor=%s", draftKey, len(rows), actor)
        return await self.getDraft(session, draftKey=draftKey)

    async def rejectDraft(
        self, session: AsyncSession, *, draftKey: str, actor: str
    ) -> DraftGroupView:
        """驳回：草稿项置 ``REJECTED``（**历史保留**，不删）。"""
        rows = await self._loadItems(session, draftKey, forUpdate=True)
        if not rows:
            raise NotFoundError(f"草稿 {draftKey} 不存在")
        # 发布占用中（PUBLISHING）⇒ 并发驳回不得打断发布事务（与撤销/重复发布同码）。
        if any(row.status == STATUS_PUBLISHING for row in rows):
            raise DraftError(
                MSG_DRAFT_PUBLISH_BUSY.format(draftKey=draftKey),
                details={"code": "DRAFT_PUBLISH_BUSY", "draftKey": draftKey},
            )
        for row in rows:
            if row.status in (STATUS_PUBLISHED, STATUS_REVOKED):
                raise DraftError(
                    MSG_DRAFT_STATUS_INVALID.format(
                        draftKey=draftKey, status=row.status, action="驳回"
                    )
                )
            row.status = STATUS_REJECTED
            row.reviewed_by = actor
        await session.commit()
        logger.info("草稿已驳回：key=%s items=%s actor=%s", draftKey, len(rows), actor)
        return await self.getDraft(session, draftKey=draftKey)

    async def revokeDraft(
        self, session: AsyncSession, *, draftKey: str, actor: str
    ) -> DraftGroupView:
        """**批次撤销**：整批未发布草稿作废（置 ``REVOKED``，**不删行 / 不删历史**）。

        口径：
        - **只按 draftKey 作用域** ⇒ 保留其他操作者 / 其他批次的草稿与后续修订；
        - 已发布批次 ⇒ 409 ``DRAFT_ALREADY_PUBLISHED``（禁止删除历史版本）；
        - 幂等：已全部 ``REVOKED`` ⇒ 原样返回（不报错）；
        - 发布中（``PUBLISHING``）⇒ 409 ``DRAFT_PUBLISH_BUSY``（避免与并发发布交错）。
        """
        rows = await self._loadItems(session, draftKey, forUpdate=True)
        if not rows:
            raise NotFoundError(f"草稿 {draftKey} 不存在")
        published = next((row for row in rows if row.status == STATUS_PUBLISHED), None)
        if published is not None:
            raise DraftError(
                MSG_DRAFT_ALREADY_PUBLISHED.format(
                    draftKey=draftKey, releaseId=published.release_id or "-"
                ),
                details={
                    "code": "DRAFT_ALREADY_PUBLISHED",
                    "draftKey": draftKey,
                    "releaseId": published.release_id,
                },
            )
        if any(row.status == STATUS_PUBLISHING for row in rows):
            raise DraftError(
                MSG_DRAFT_PUBLISH_BUSY.format(draftKey=draftKey),
                details={"code": "DRAFT_PUBLISH_BUSY", "draftKey": draftKey},
            )
        if all(row.status == STATUS_REVOKED for row in rows):
            return _toGroupView(rows)
        for row in rows:
            row.status = STATUS_REVOKED
            row.reviewed_by = actor
        await session.commit()
        logger.info("草稿已批次撤销：key=%s items=%s actor=%s", draftKey, len(rows), actor)
        return await self.getDraft(session, draftKey=draftKey)

    async def publishDraft(
        self,
        session: AsyncSession,
        *,
        draftKey: str,
        version: str,
        actor: str,
    ) -> DraftPublishResult:
        """**成组发布**：候选快照 → 校验 → 影响面 → 切换 → 记录投影。

        并发口径：先在事务里把草稿项「占住」（``APPROVED → PUBLISHING``）⇒
        两个并发发布**只有一个**能进入切换（另一个看到 ``PUBLISHING`` ⇒ 409）。
        切换失败会把草稿项退回 ``APPROVED`` ⇒ 可重试。
        """
        rows = await self._loadItems(session, draftKey, forUpdate=True)
        if not rows:
            raise NotFoundError(f"草稿 {draftKey} 不存在")
        if any(row.status == STATUS_PUBLISHING for row in rows):
            raise DraftError(
                MSG_DRAFT_PUBLISH_BUSY.format(draftKey=draftKey),
                details={"code": "DRAFT_PUBLISH_BUSY", "draftKey": draftKey},
            )
        if any(row.status == STATUS_REVOKED for row in rows):
            raise DraftError(
                MSG_DRAFT_REVOKED.format(draftKey=draftKey, action="发布"),
                details={"code": "DRAFT_REVOKED", "draftKey": draftKey},
            )
        if any(row.status != STATUS_APPROVED for row in rows):
            raise DraftError(
                MSG_DRAFT_STATUS_INVALID.format(
                    draftKey=draftKey,
                    status=",".join(sorted({row.status for row in rows})),
                    action="发布",
                ),
                details={
                    "code": "DRAFT_NOT_APPROVED",
                    "draftKey": draftKey,
                    "statuses": sorted({row.status for row in rows}),
                },
            )
        # 候选摘要复核：审批后被改过 ⇒ 旧批准失效。
        for row in rows:
            current = digestOf(dict(row.payload))
            if row.candidate_digest != current:
                raise DraftError(
                    MSG_DRAFT_APPROVAL_STALE.format(
                        draftKey=draftKey, itemOrder=row.item_order
                    ),
                    details={
                        "code": "DRAFT_APPROVAL_STALE",
                        "draftKey": draftKey,
                        "itemOrder": row.item_order,
                    },
                )
        # 生效行复核：草稿打开后生效数据被改过 ⇒ 草稿陈旧（并发控制）。
        resolved = await self._resolveRows(session, rows)
        for row, target in zip(rows, resolved, strict=True):
            current = await effectiveDigest(
                session, kind=row.target_kind, targetId=target.targetId
            )
            if current != row.base_digest:
                raise DraftError(
                    MSG_DRAFT_BASE_STALE.format(
                        draftKey=draftKey, itemOrder=row.item_order
                    ),
                    details={
                        "code": "DRAFT_BASE_STALE",
                        "draftKey": draftKey,
                        "itemOrder": row.item_order,
                    },
                )
        # 占住草稿（并发发布只有一个成功）。
        rowIds = [row.id for row in rows]
        for row in rows:
            row.status = STATUS_PUBLISHING
        await session.commit()

        try:
            result = await self._publishResolved(
                session,
                draftKey=draftKey,
                rows=rows,
                resolved=resolved,
                version=version,
                actor=actor,
            )
        except Exception:
            # 切换失败 ⇒ 草稿项退回「已批准」⇒ 可重试（**不删历史**）。
            await self._releaseClaim(session, rowIds)
            raise
        # 用 UPDATE 落状态（投影失败分支回过滚，ORM 行对象可能已过期 ⇒
        # 不依赖对象属性赋值，避免 async MissingGreenlet）。
        await session.execute(
            update(KnowledgeDraftChange)
            .where(KnowledgeDraftChange.id.in_(rowIds))
            .values(status=STATUS_PUBLISHED, published_at=datetime.now(UTC))
        )
        await session.commit()
        return result

    async def _publishResolved(
        self,
        session: AsyncSession,
        *,
        draftKey: str,
        rows: list[KnowledgeDraftChange],
        resolved: list[ResolvedDraftItem],
        version: str,
        actor: str,
    ) -> DraftPublishResult:
        """发布的主体（**不含**草稿状态迁移；失败时由调用方退回占住状态）。"""
        snapshot = await semanticRegistry.getActive(session, domainCode=None)
        currentActiveId = snapshot.id if snapshot is not None else None
        baseManifest = snapshot.manifest if snapshot is not None else _emptyManifest()
        # 基线漂移 ⇒ 旧批准不得覆盖新基线（复用 ONT-03 的唯一判定口径）。
        decision = decideBaseline(
            boundBaseReleaseId=rows[0].base_release_id,
            currentActiveReleaseId=currentActiveId,
        )
        if decision.blocksActivation:
            raise DraftError(
                MSG_DRAFT_BASELINE_DRIFTED.format(
                    draftKey=draftKey,
                    expected=decision.expectedReleaseId,
                    current=decision.currentReleaseId,
                ),
                details={
                    "code": "DRAFT_BASELINE_DRIFTED",
                    "draftKey": draftKey,
                    "expectedReleaseId": decision.expectedReleaseId,
                    "currentReleaseId": decision.currentReleaseId,
                },
            )
        candidateManifest = applyDraftItemsToManifest(baseManifest, resolved)
        try:
            validateManifest(candidateManifest)
        except Exception as exc:  # noqa: BLE001 - Schema 错误要转成领域错误
            raise ValidationError(f"候选快照不合法：{exc}") from exc
        # 关联有效期区间冲突：必须在**切换之前**判 ⇒ 冲突时什么都没发生
        # （不留半生效状态）。
        await self._assertNoRelationConflict(session, resolved)
        # 影响面核验：未知 / 不完整 / 截断 ⇒ 不激活（fail-closed）。
        assessment = await assessReleaseImpact(
            session,
            baselineManifest=baseManifest,
            candidateManifest=candidateManifest,
        )
        if assessment.blocksActivation:
            raise DraftError(
                f"草稿 {draftKey} 的影响面核验未通过（状态={assessment.state}）："
                f"{assessment.detail} ⇒ 影响未知或不完整时不得激活",
                details={
                    "code": "DRAFT_IMPACT_BLOCKED",
                    "draftKey": draftKey,
                    "state": assessment.state,
                    "detail": assessment.detail,
                },
            )
        operation = await semanticReleaseService.createDraftFromManifest(
            session,
            version=version,
            manifest=candidateManifest,
            actor=actor,
            baseReleaseId=currentActiveId,
        )
        releaseId = operation.release.id
        await semanticReleaseService.markValidated(
            session, releaseId, actor=actor
        )
        activated = await semanticReleaseService.activate(
            session, releaseId, actor=actor
        )
        # 投影失败会 rollback 会话（ORM 行过期）⇒ 先取出原始值，不依赖过期对象。
        releaseId = activated.release.id
        releaseVersion = activated.release.version
        manifestHash = activated.release.manifest_hash
        # 草稿项归属发布版本（投影重放按 release_id 回查）⇒ 先提交，避免后续
        # 投影失败回滚把它一并退回。
        for row in rows:
            row.release_id = releaseId
        await session.commit()
        projectionStates = await self._recordProjections(
            session,
            releaseId=releaseId,
            manifestHash=manifestHash,
            draftKey=draftKey,
            resolved=resolved,
            candidateManifest=candidateManifest,
            actor=actor,
        )
        logger.info(
            "草稿已成组发布：key=%s release=%s version=%s base=%s actor=%s",
            draftKey,
            releaseId,
            releaseVersion,
            currentActiveId,
            actor,
        )
        return DraftPublishResult(
            draftKey=draftKey,
            releaseId=releaseId,
            version=releaseVersion,
            manifestHash=manifestHash,
            previousReleaseId=currentActiveId,
            projectionStates=projectionStates,
        )

    async def _recordProjections(
        self,
        session: AsyncSession,
        *,
        releaseId: int,
        manifestHash: str,
        draftKey: str,
        resolved: list[ResolvedDraftItem],
        candidateManifest: dict[str, Any] | None = None,
        actor: str | None = None,
    ) -> tuple[tuple[str, str], ...]:
        """登记本次发布的**投影**（按版本核对 + 可重放 + 记录对象键 / 源摘要）。

        投影目标：
        - ``DOCUMENT_RELATION``：文档知识关联（窗口 / 增删）落到生效关联表；
        - ``SEMANTIC_RELATION``：本体语义关系（增删改）落到 ``ontology_relation``；
        - ``GRAPH`` / ``VECTOR``：图投影与向量索引 ⇒ 记 ``PENDING``（可经重放入口
          调用**现有同步执行器**：``syncMissingGraph`` / ``syncMissingClassEmbeddings``）。

        ⚠️ **投影失败不阻塞发布**：权威版本已经切换成功 ⇒ 投影只是派生面
        ⇒ 记 ``FAILED`` + 原因即可，绝不把已生效的版本回滚掉；失败可重放。
        """
        from app.services.knowledge.release_projection_service import (
            PROJECTION_DOCUMENT_RELATION,
            PROJECTION_GRAPH,
            PROJECTION_SEMANTIC_RELATION,
            PROJECTION_TARGETS,
            PROJECTION_VECTOR,
            STATUS_FAILED,
            STATUS_PENDING,
            manifestObjectKeys,
            recordProjection,
            relationObjectKeys,
            relationSourceDigest,
            runDocumentRelationProjection,
            runSemanticRelationProjection,
        )

        docItems = [i for i in resolved if i.kind == KIND_DOCUMENT_RELATION]
        semanticItems = [i for i in resolved if i.kind == KIND_SEMANTIC_RELATION]
        manifestKeys = manifestObjectKeys(candidateManifest or {})
        sources: dict[str, tuple[str, list[str]]] = {
            PROJECTION_DOCUMENT_RELATION: (
                relationSourceDigest(docItems),
                relationObjectKeys(PROJECTION_DOCUMENT_RELATION, docItems),
            ),
            PROJECTION_SEMANTIC_RELATION: (
                relationSourceDigest(semanticItems),
                relationObjectKeys(PROJECTION_SEMANTIC_RELATION, semanticItems),
            ),
            PROJECTION_GRAPH: (manifestHash, manifestKeys),
            PROJECTION_VECTOR: (manifestHash, manifestKeys),
        }
        for target in PROJECTION_TARGETS:
            sourceDigest, objectKeys = sources[target]
            await recordProjection(
                session,
                releaseId=releaseId,
                target=target,
                manifestHash=manifestHash,
                sourceDigest=sourceDigest,
                objectKeys=objectKeys,
            )
        await session.commit()

        results: dict[str, str] = {}
        runners = (
            (PROJECTION_DOCUMENT_RELATION, runDocumentRelationProjection),
            (PROJECTION_SEMANTIC_RELATION, runSemanticRelationProjection),
        )
        for target, runner in runners:
            sourceDigest, objectKeys = sources[target]
            try:
                results[target] = await runner(
                    session,
                    releaseId=releaseId,
                    manifestHash=manifestHash,
                    items=resolved,
                    actor=actor,
                )
                await session.commit()
            except Exception as exc:  # noqa: BLE001 - 投影失败不得回滚已生效版本
                await session.rollback()
                row = await recordProjection(
                    session,
                    releaseId=releaseId,
                    target=target,
                    manifestHash=manifestHash,
                    sourceDigest=sourceDigest,
                    objectKeys=objectKeys,
                )
                row.status = STATUS_FAILED
                row.last_error = f"{type(exc).__name__}: {exc}"
                await session.commit()
                results[target] = STATUS_FAILED
                logger.warning(
                    "发布后投影失败（可重放）：draft=%s release=%s target=%s error=%s",
                    draftKey,
                    releaseId,
                    target,
                    row.last_error,
                )
        return tuple(
            (target, results.get(target, STATUS_PENDING))
            for target in PROJECTION_TARGETS
        )

    async def _assertNoRelationConflict(
        self, session: AsyncSession, resolved: list[ResolvedDraftItem]
    ) -> None:
        """关系类草稿的**冲突 / 端点引用**复核（切换之前判 ⇒ 不留半生效）。

        - 文档关联：同一关系的有效期区间不得重叠；
        - 语义关系：端点类引用 / 自环 / 关系类型 / 三元组唯一。
        """
        from app.services.knowledge.relation_validity import intervalsOverlap

        seenSemanticTriples: set[tuple[str, str, str]] = set()
        batchContext = BatchContext(
            new_classes=frozenset(
                item.className
                for item in resolved
                if item.kind == KIND_CLASS
                and item.operation == OPERATION_CREATE
                and item.className
            )
        )
        for item in resolved:
            if item.kind == KIND_SEMANTIC_RELATION:
                _, issues = await validateSemanticRelationItem(
                    session,
                    operation=item.operation,
                    targetId=item.targetId,
                    payload=dict(item.payload),
                    seenTriples=seenSemanticTriples,
                    batchContext=batchContext,
                )
                if issues:
                    issue = issues[0]
                    raise DraftError(
                        issue.message,
                        details={
                            "code": issue.code,
                            **(issue.details or {}),
                        },
                    )
                continue
            if item.kind != KIND_DOCUMENT_RELATION:
                continue
            if item.operation == OPERATION_DELETE:
                continue
            newFrom = _parseInstant(item.payload.get("validFrom"))
            newTo = _parseInstant(item.payload.get("validTo"))
            if item.operation == OPERATION_CREATE:
                documentId = item.payload.get("documentId")
                entityType = item.payload.get("entityType")
                entityKey = item.payload.get("entityKey")
                relationType = item.payload.get("relationType")
                siblings = (
                    await session.execute(
                        select(DocumentEntityRelation).where(
                            DocumentEntityRelation.document_id == documentId,
                            DocumentEntityRelation.entity_type == entityType,
                            DocumentEntityRelation.entity_key == entityKey,
                            DocumentEntityRelation.relation_type == relationType,
                        )
                    )
                ).scalars().all()
            else:
                if item.relationId is None:
                    continue
                relation = await session.get(DocumentEntityRelation, item.relationId)
                if relation is None:
                    continue
                siblings = (
                    await session.execute(
                        select(DocumentEntityRelation).where(
                            DocumentEntityRelation.document_id == relation.document_id,
                            DocumentEntityRelation.entity_type == relation.entity_type,
                            DocumentEntityRelation.entity_key == relation.entity_key,
                            DocumentEntityRelation.relation_type == relation.relation_type,
                            DocumentEntityRelation.id != relation.id,
                        )
                    )
                ).scalars().all()
            for sibling in siblings:
                if intervalsOverlap(
                    leftFrom=newFrom,
                    leftTo=newTo,
                    rightFrom=sibling.valid_from,
                    rightTo=sibling.valid_to,
                ):
                    raise DraftError(
                        MSG_DOCUMENT_REL_VALIDITY_OVERLAP.format(
                            documentId=sibling.document_id,
                            entityType=sibling.entity_type,
                            entityKey=sibling.entity_key,
                            existingFrom=(
                                sibling.valid_from.isoformat()
                                if sibling.valid_from
                                else "（无起点）"
                            ),
                            existingTo=(
                                sibling.valid_to.isoformat()
                                if sibling.valid_to
                                else "（长期有效）"
                            ),
                            newFrom=newFrom.isoformat() if newFrom else "（无起点）",
                            newTo=newTo.isoformat() if newTo else "（长期有效）",
                        ),
                        details={
                            "code": "RELATION_VALIDITY_OVERLAP",
                            "relationId": (
                                relation.id
                                if item.operation != OPERATION_CREATE and relation
                                else sibling.id
                            ),
                        },
                    )

    async def _releaseClaim(
        self, session: AsyncSession, rowIds: list[int]
    ) -> None:
        """发布失败 ⇒ 把草稿项退回「已批准」（可重试；**不删历史**）。"""
        try:
            await session.execute(
                update(KnowledgeDraftChange)
                .where(KnowledgeDraftChange.id.in_(rowIds))
                .values(status=STATUS_APPROVED)
            )
            await session.commit()
        except Exception:  # noqa: BLE001 - 退回失败不应掩盖原始异常
            logger.exception("草稿占住状态退回失败：ids=%s", rowIds)
            await session.rollback()

    # ------------------------------------------------------------------
    # 内部
    # ------------------------------------------------------------------

    async def _loadItems(
        self,
        session: AsyncSession,
        draftKey: str,
        *,
        forUpdate: bool = False,
    ) -> list[KnowledgeDraftChange]:
        statement = (
            select(KnowledgeDraftChange)
            .where(KnowledgeDraftChange.draft_key == draftKey)
            .order_by(KnowledgeDraftChange.item_order)
        )
        if forUpdate:
            statement = statement.with_for_update()
        return list((await session.execute(statement)).scalars().all())

    async def _resolveItems(
        self,
        session: AsyncSession,
        items: list[DraftItemInput],
        *,
        batchContext: BatchContext | None = None,
    ) -> list[ResolvedDraftItem]:
        """把输入项解析成**已解析项**（解析目标行 + 校验载荷）。"""
        resolved: list[ResolvedDraftItem] = []
        seenSemanticTriples: set[tuple[str, str, str]] = set()
        for item in items:
            resolved.append(
                await self._resolve(
                    session,
                    kind=item.kind,
                    operation=item.operation,
                    targetId=item.targetId,
                    payload=dict(item.payload),
                    seenTriples=seenSemanticTriples,
                    batchContext=batchContext,
                )
            )
        return resolved

    async def _resolveRows(
        self, session: AsyncSession, rows: list[KnowledgeDraftChange]
    ) -> list[ResolvedDraftItem]:
        """把草稿行解析成**已解析项**（读生效行 ⇒ 拿到类名 / 属性名 / 关联行）。"""
        batchContext = await analyzeDraftBatch(
            session,
            rows,
            excludeDraftKey=rows[0].draft_key if rows else None,
        )
        resolved: list[ResolvedDraftItem] = []
        seenSemanticTriples: set[tuple[str, str, str]] = set()
        for row in rows:
            resolved.append(
                await self._resolve(
                    session,
                    kind=row.target_kind,
                    operation=row.operation,
                    targetId=row.target_id,
                    payload=dict(row.payload),
                    seenTriples=seenSemanticTriples,
                    batchContext=batchContext,
                )
            )
        return resolved

    async def _resolve(
        self,
        session: AsyncSession,
        *,
        kind: str,
        operation: str,
        targetId: int | None,
        payload: dict[str, Any],
        seenTriples: set[tuple[str, str, str]] | None = None,
        batchContext: BatchContext | None = None,
    ) -> ResolvedDraftItem:
        """解析一条草稿项（校验载荷 + 读生效行拿到定位信息）。"""
        try:
            validatePayload(kind, payload, operation=operation)
        except DraftPayloadError as exc:
            raise ValidationError(
                str(exc), details={"code": "INVALID_PAYLOAD"}
            ) from exc
        if operation not in (OPERATION_CREATE, OPERATION_UPDATE, OPERATION_DELETE):
            raise ValidationError(f"未知的变更类型：{operation}")
        if kind == KIND_PROPERTY:
            if operation == OPERATION_CREATE:
                return await self._resolvePropertyCreate(
                    session, payload=payload, batchContext=batchContext
                )
            prop = await session.get(OntologyProperty, targetId) if targetId else None
            if prop is None:
                raise NotFoundError(f"本体属性 {targetId} 不存在")
            owner = await session.get(OntologyClass, prop.class_id)
            return ResolvedDraftItem(
                kind=kind,
                operation=operation,
                payload=payload,
                targetId=targetId,
                className=owner.class_name if owner is not None else None,
                propertyName=prop.property_name,
            )
        if kind == KIND_CLASS:
            return await self._resolveClass(
                session,
                operation=operation,
                targetId=targetId,
                payload=payload,
                batchContext=batchContext,
            )
        if kind == KIND_DOCUMENT_RELATION:
            if operation == OPERATION_CREATE:
                # 新建关联没有行 id ⇒ 身份写在载荷里（documentId / entityType /
                # entityKey / relationType）⇒ 直写守卫也能按身份匹配上。
                missing = sorted(
                    {
                        "documentId",
                        "entityType",
                        "entityKey",
                        "relationType",
                    }
                    - set(payload)
                )
                if missing:
                    raise ValidationError(
                        "文档关联的新建草稿必须给出身份字段："
                        + "、".join(missing)
                    )
                return ResolvedDraftItem(
                    kind=kind,
                    operation=operation,
                    payload=payload,
                    targetId=None,
                    relationId=None,
                )
            relation = (
                await session.get(DocumentEntityRelation, targetId) if targetId else None
            )
            if relation is None:
                raise NotFoundError(f"文档关联 {targetId} 不存在")
            return ResolvedDraftItem(
                kind=kind,
                operation=operation,
                payload=payload,
                targetId=targetId,
                relationId=relation.id if relation is not None else None,
            )
        if kind == KIND_SEMANTIC_RELATION:
            resolved, issues = await validateSemanticRelationItem(
                session,
                operation=operation,
                targetId=targetId,
                payload=payload,
                seenTriples=seenTriples,
                batchContext=batchContext,
            )
            if issues:
                raiseForSemanticIssue(issues[0])
            assert resolved is not None
            return resolved
        raise ValidationError(f"未知的变更对象类型：{kind}")


    async def _resolveClass(
        self,
        session: AsyncSession,
        *,
        operation: str,
        targetId: int | None,
        payload: dict[str, Any],
        batchContext: BatchContext | None,
    ) -> ResolvedDraftItem:
        cls = await session.get(OntologyClass, targetId) if targetId else None
        if cls is None and operation != OPERATION_CREATE:
            raise NotFoundError(f"本体类 {targetId} 不存在")
        className = (
            cls.class_name if cls is not None else str(payload.get("className") or "").strip()
        )
        if operation == OPERATION_CREATE:
            if not className:
                raise ValidationError("新建类的草稿载荷必须带 className")
            await _assertBatchClassRef(
                session, className, batchContext, field="className"
            )
            existing = (
                await session.execute(
                    select(OntologyClass.id).where(
                        OntologyClass.class_name == className
                    )
                )
            ).first()
            if existing is not None:
                raise ConflictError(
                    f"类编码 {className!r} 已存在（含已删除墓碑）",
                    details={"code": "DUPLICATE_CODE"},
                )
        parentName = payload.get("parentClassName")
        if parentName:
            if parentName == className:
                raise ValidationError(
                    f"类 {className!r} 不能以自身为父类",
                    details={"code": "CYCLIC_INHERITANCE"},
                )
            parent = await _resolveBatchClassRef(
                session, str(parentName), batchContext, field="parentClassName"
            )
            if parent is None and not (
                batchContext is not None and batchContext.hasBatchClass(str(parentName))
            ):
                raise ValidationError(
                    f"父类 {parentName!r} 不存在或已删除",
                    details={"code": "MISSING_REFERENCE"},
                )
        return ResolvedDraftItem(
            kind=KIND_CLASS,
            operation=operation,
            payload=payload,
            targetId=targetId,
            className=className or None,
        )

    async def _resolvePropertyCreate(
        self,
        session: AsyncSession,
        *,
        payload: dict[str, Any],
        batchContext: BatchContext | None,
    ) -> ResolvedDraftItem:
        className = str(payload.get("className") or "").strip()
        propertyName = str(payload.get("propertyName") or "").strip()
        if not className or not propertyName:
            raise ValidationError(
                "新建属性的草稿载荷必须带 className 与 propertyName",
                details={"code": "MISSING_REFERENCE"},
            )
        owner = await _resolveBatchClassRef(
            session, className, batchContext, field="className"
        )
        if owner is None and not (
            batchContext is not None and batchContext.hasBatchClass(className)
        ):
            raise ValidationError(
                f"本体类 {className} 不存在或已删除",
                details={"code": "UNKNOWN_CLASS"},
            )
        if owner is not None:
            dup = (
                await session.execute(
                    select(OntologyProperty.id).where(
                        OntologyProperty.class_id == owner.id,
                        OntologyProperty.property_name == propertyName,
                    )
                )
            ).first()
            if dup is not None:
                raise ConflictError(
                    f"属性 {className}.{propertyName} 已存在",
                    details={"code": "DUPLICATE_CODE"},
                )
        refName = payload.get("refClassName")
        if refName:
            ref = await _resolveBatchClassRef(
                session, str(refName), batchContext, field="refClassName"
            )
            if ref is None and not (
                batchContext is not None and batchContext.hasBatchClass(str(refName))
            ):
                raise ValidationError(
                    f"引用类 {refName!r} 不存在或已删除",
                    details={"code": "MISSING_REFERENCE"},
                )
        return ResolvedDraftItem(
            kind=KIND_PROPERTY,
            operation=OPERATION_CREATE,
            payload=payload,
            targetId=None,
            className=className,
            propertyName=propertyName,
        )


async def _assertBatchClassRef(
    session: AsyncSession,
    name: str,
    batchContext: BatchContext | None,
    *,
    field: str,
) -> None:
    """歧义/跨域类引用直接拒绝（活类重复 / 其他草稿 / 属性域键）。"""
    if batchContext is None:
        return
    issue = batchContext.classRefIssue(
        name,
        field=field,
        itemOrder=None,
        targetKind=KIND_CLASS,
    )
    if issue is not None:
        raiseForBatchIssue(issue)


async def _resolveBatchClassRef(
    session: AsyncSession,
    name: str,
    batchContext: BatchContext | None,
    *,
    field: str,
) -> OntologyClass | None:
    """解析类引用：歧义/跨域先拒；活类唯一返回；同批新建返回 None。"""
    await _assertBatchClassRef(session, name, batchContext, field=field)
    live = (
        await session.execute(
            select(OntologyClass)
            .where(
                OntologyClass.class_name == name,
                OntologyClass.valid_to.is_(None),
            )
            .order_by(OntologyClass.id.desc())
            .limit(1)
        )
    ).scalars().first()
    return live


def _emptyManifest() -> dict[str, Any]:
    """空快照（还没有任何生效发布时的基线）。"""
    return {
        "schemaVersion": SCHEMA_VERSION,
        "domains": [],
        "classes": [],
        "joins": [],
        "metrics": [],
        "kpis": [],
        "businessObjects": [],
        "sourceBindings": [],
    }


def _parseInstant(value: Any) -> datetime | None:
    """把载荷里的时刻解析成带时区的 ``datetime``（naive 视作 UTC）。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value)
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
    raise ValidationError(f"无法解析有效期时刻：{value!r}")


def _toGroupView(rows: list[KnowledgeDraftChange]) -> DraftGroupView:
    items = tuple(
        DraftItemView(
            id=row.id,
            itemOrder=row.item_order,
            kind=row.target_kind,
            operation=row.operation,
            targetId=row.target_id,
            payload=dict(row.payload),
            baseDigest=row.base_digest,
            baseReleaseId=row.base_release_id,
            candidateDigest=row.candidate_digest,
            status=row.status,
            createdBy=row.created_by,
            reviewedBy=row.reviewed_by,
            publishedAt=row.published_at,
        )
        for row in rows
    )
    statuses = {row.status for row in rows}
    if statuses == {STATUS_PUBLISHED}:
        status = STATUS_PUBLISHED
    elif STATUS_PUBLISHING in statuses:
        # 发布占用中（占位事务已提交）⇒ 组状态必须显示「发布中」，
        # 不得回落成 DRAFT（否则页面会误给驳回 / 撤销 / 发布入口）。
        status = STATUS_PUBLISHING
    elif STATUS_REVOKED in statuses:
        status = STATUS_REVOKED
    elif STATUS_REJECTED in statuses:
        status = STATUS_REJECTED
    elif STATUS_APPROVED in statuses:
        status = STATUS_APPROVED
    else:
        status = STATUS_DRAFT
    releaseId, releaseIdConflict = _resolveReleaseId(rows)
    createdTimes = [row.created_time for row in rows if row.created_time is not None]
    return DraftGroupView(
        draftKey=rows[0].draft_key,
        status=status,
        baseReleaseId=rows[0].base_release_id,
        createdBy=rows[0].created_by,
        items=items,
        releaseId=releaseId,
        releaseIdConflict=releaseIdConflict,
        createdTime=min(createdTimes) if createdTimes else None,
    )


def _resolveReleaseId(
    rows: list[KnowledgeDraftChange],
) -> tuple[int | None, bool]:
    """组内一致的发布产物归属 ⇒ ``(releaseId, conflict)``。

    - 全为空 ⇒ 未记录（``None, False``）；
    - 全部行等于同一个非空值 ⇒ ``(该值, False)``；
    - 出现多个取值，或空值与非空混存 ⇒ 冲突（``None, True`` + 告警）；
      **不自动选最大值**，也不回退到 ``base_release_id``。
    """
    values = {row.release_id for row in rows if row.release_id is not None}
    hasNull = any(row.release_id is None for row in rows)
    if not values:
        return None, False
    if len(values) == 1 and not hasNull:
        return next(iter(values)), False
    logger.warning(
        "草稿发布归属不一致（releaseId 置空、不自动挑选）：draftKey=%s values=%s hasNull=%s",
        rows[0].draft_key if rows else "-",
        sorted(values),
        hasNull,
    )
    return None, True


async def resolveDraftSources(
    session: AsyncSession, draftKeys: list[str]
) -> dict[str, tuple[str, str]]:
    """按**真实记录**解析草稿来源（不按键前缀猜测）。

    - AI 建模：``modeling_candidate.draft_ref == draftKey`` ⇒
      ``("AI_MODELING", "candidate:<id>")``；
    - 模板导入：``audit_log``（``ONTOLOGY_IMPORT / CREATE``）的
      ``after_json.draftKey`` 命中 ⇒ ``("TEMPLATE_IMPORT", previewDigest)``；
    - 画布等无记录来源 ⇒ 不在结果中（读模型为 ``None``）。
    """
    keys = sorted({key for key in draftKeys if key})
    if not keys:
        return {}
    sources: dict[str, tuple[str, str]] = {}
    candidateRows = (
        await session.execute(
            select(ModelingCandidate.id, ModelingCandidate.draft_ref)
            .where(ModelingCandidate.draft_ref.in_(keys))
            .order_by(ModelingCandidate.id)
        )
    ).all()
    for candidateId, draftRef in candidateRows:
        if draftRef and draftRef not in sources:
            sources[draftRef] = (SOURCE_TYPE_AI_MODELING, f"candidate:{candidateId}")
    auditRows = (
        await session.execute(
            select(AuditLog.id, AuditLog.after_json)
            .where(
                AuditLog.entity_type == _IMPORT_AUDIT_ENTITY,
                AuditLog.action == "CREATE",
                AuditLog.after_json["draftKey"].astext.in_(keys),
            )
            .order_by(AuditLog.id)
        )
    ).all()
    for auditId, after in auditRows:
        payload = after if isinstance(after, dict) else {}
        draftKey = payload.get("draftKey")
        if not isinstance(draftKey, str) or draftKey in sources:
            continue
        previewDigest = payload.get("previewDigest")
        ref = previewDigest if isinstance(previewDigest, str) and previewDigest else f"audit:{auditId}"
        sources[draftKey] = (SOURCE_TYPE_TEMPLATE_IMPORT, ref)
    return sources


def _withSource(
    group: DraftGroupView, source: tuple[str, str] | None
) -> DraftGroupView:
    if source is None:
        return group
    return dataclasses.replace(group, sourceType=source[0], sourceRef=source[1])


draftChangeService = DraftChangeService()


__all__ = [
    "MAX_DRAFT_ITEMS",
    "OPEN_DRAFT_STATUSES",
    "SOURCE_TYPE_AI_MODELING",
    "SOURCE_TYPE_TEMPLATE_IMPORT",
    "STATUS_APPROVED",
    "STATUS_DRAFT",
    "STATUS_PUBLISHING",
    "STATUS_PUBLISHED",
    "STATUS_REJECTED",
    "STATUS_REVOKED",
    "DraftError",
    "DraftGroupView",
    "DraftItemInput",
    "DraftItemView",
    "DraftPublishResult",
    "assertNoOpenDraft",
    "assertNoOpenSemanticRelationDraft",
    "digestOf",
    "draftChangeService",
    "effectiveDigest",
    "findOpenDraft",
    "resolveDraftSources",
]
