"""P1-05 · 关联的「生效判定」与「授权查询」（T03 / T07）。

两个职责，一个模块（都在关联读面上，共享同一批读库原语）

T03 · 生效判定（**统一服务端状态检查**）
--------------------------------------
生效关联表 ``document_entity_relation`` 只有**生效行**，没有状态列 ⇒
「这一行到底算不算已批准」不能靠看行是否存在来判断。仓内有**三个写入口**
（人工维护 / 高置信自动转正 / 候选复核 ACCEPT），只有第三个走过审核。

本模块给出**唯一**的服务端口径：

- ``resolveEffectiveRelations``：读出生效行，并**排除**
  「文档已不存在」与「同三元组仍有未决候选」的行；
- ``assertNoPendingCandidate``：**写入口**用 —— 有未决（PENDING）候选的
  三元组不许被旁路直接写进生效表（人工维护入口此前可以绕过复核）。

T07 · 授权关联查询
------------------
「对象权限 ∩ 文档权限」：

- **文档权限** = 文档密级 ≤ 调用方上限 **且** ``ai_context_enabled`` 显式为真
  （与 ``knowledge/clause_evidence._accessByDocument`` 同一 fail-closed 口径）；
- **对象权限** = 调用方可见的业务对象码集合（``permission.resolveKnowledgeScope``
  推导出的 ``entity_types``）。**admin 不收窄**。

⚠️ 已知限制 L-P105-1
--------------------
``business_object`` 注册表为空时，「可见业务对象集合」为空**且不可判定**
（是「没有业务对象」还是「没有授权」）⇒ 此时**不收窄**（否则任何非 admin
在未初始化库里会看到零关联）。生产库注册表非空 ⇒ 走 fail-closed。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import DocumentEntityRelationCandidate
from app.domain.exceptions import ConflictError
from app.domain.models import (
    BusinessObject,
    DocumentCatalog,
    DocumentEntityRelation,
)

from .relation_keys import (
    isBusinessEntityType,
    relationTriple,
)

logger = logging.getLogger(__name__)

#: 候选状态：待复核（未决）。
CANDIDATE_STATUS_PENDING = "PENDING"

#: 冲突文案（未决候选挡住旁路写入）。
MSG_PENDING_CANDIDATE_BLOCKS = (
    "三元组 {documentId}/{entityType}/{entityKey}/{relationType} 仍有待复核候选"
    "（candidateId={candidateId}）⇒ 未审项不得直接生效，请先在关系评审页决策"
)

#: 密级顺序（数字大 = 可见面大）。
_SECURITY_LEVEL_ORDER: dict[str, int] = {"L1": 1, "L2": 2, "L3": 3}

#: 未在册密级的兜底序（与 ``knowledge/permission`` 同口径）。
_DEFAULT_SECURITY_LEVEL = "L1"


def _plain(value: object) -> str:
    """枚举 / 字符串统一取值（DB 行返回纯 ``str``）。"""
    inner = getattr(value, "value", value)
    return str(inner) if inner is not None else ""


def _levelOrder(level: str | None) -> int:
    return _SECURITY_LEVEL_ORDER.get(
        (level or "").strip().upper(), _SECURITY_LEVEL_ORDER[_DEFAULT_SECURITY_LEVEL]
    )


def isLevelVisible(level: str | None, maxLevel: str) -> bool:
    """文档密级是否对当前口径可见（``level ≤ maxLevel``，未知密级按最低档处理）。"""
    return _levelOrder(level) <= _levelOrder(maxLevel)


@dataclass(frozen=True, slots=True)
class RelationAccessScope:
    """一次关联查询的授权口径（不可变）。

    Attributes:
        visibleEntityTypes: 可见业务对象码集合；**空元组**表示「未收窄」。
        maxSecurityLevel: 可见文档的最高密级。
        isAdmin: 是否 admin（admin 不做实体类型收窄）。
        registryLoaded: ``business_object`` 注册表是否非空（决定空集合的语义）。
    """

    visibleEntityTypes: frozenset[str]
    maxSecurityLevel: str
    isAdmin: bool
    registryLoaded: bool

    def allowsEntityType(self, entityType: str) -> bool:
        """该实体类型的关联是否对当前口径可见。

        - **admin** ⇒ 全部可见；
        - **知识对象类型**（本体类 / 指标 / 属性）⇒ 可见（由发布面治理，
          不由业务对象码域治理）；
        - 业务对象码域 ⇒ 必须在 ``visibleEntityTypes`` 内；
        - **注册表为空**（口径不可判定）⇒ 放行（L-P105-1）。
        """
        if self.isAdmin:
            return True
        if not isBusinessEntityType(entityType):
            return True
        if not self.registryLoaded:
            return True
        return entityType in self.visibleEntityTypes


async def deriveRelationAccessScope(
    session: AsyncSession, user: Any
) -> RelationAccessScope:
    """推导关联查询的授权口径（读库）。

    复用 ``knowledge.permission.resolveKnowledgeScope`` ⇒ **与四路知识查询
    同一权限口径**（不另造一套推导）。

    Args:
        session: 数据库会话。
        user: 当前调用方（需要 ``roles`` / ``departments``；缺失按空集处理）。

    Returns:
        `RelationAccessScope`。
    """
    from app.services.knowledge.permission import resolveKnowledgeScope

    roles = tuple(getattr(user, "roles", ()) or ())
    departments = tuple(getattr(user, "departments", ()) or ())
    registryCount = int(
        await session.scalar(select(func.count()).select_from(BusinessObject)) or 0
    )
    scope = await resolveKnowledgeScope(
        session, roles=roles, departments=departments, requestScope=None
    )
    return RelationAccessScope(
        visibleEntityTypes=frozenset(scope.entity_types),
        maxSecurityLevel=scope.max_security_level,
        isAdmin=scope.is_admin,
        registryLoaded=registryCount > 0,
    )


async def _pendingCandidateIds(
    session: AsyncSession,
    *,
    documentId: str,
    entityType: str,
    entityKey: str,
    relationType: str,
) -> list[int]:
    """同三元组上仍处于 PENDING 的候选 id（升序）。"""
    rows = (
        await session.execute(
            select(DocumentEntityRelationCandidate.id).where(
                DocumentEntityRelationCandidate.document_id == documentId,
                DocumentEntityRelationCandidate.entity_type == entityType,
                DocumentEntityRelationCandidate.entity_key == entityKey,
                DocumentEntityRelationCandidate.relation_type == relationType,
                DocumentEntityRelationCandidate.status == CANDIDATE_STATUS_PENDING,
            )
        )
    ).all()
    return [int(row[0]) for row in rows]


async def assertNoPendingCandidate(
    session: AsyncSession,
    *,
    documentId: str,
    entityType: str,
    entityKey: str,
    relationType: str,
) -> None:
    """写入口的统一状态检查：同三元组有**未决候选** ⇒ 拒绝旁路写入。

    口径说明（为什么只挡 PENDING，不挡 REJECTED）：

    - **PENDING（未审）**：候选还没人决策 ⇒ 此刻把它写进生效表 = 让未审项
      对普通查询生效 ⇒ 必须挡住（任务书 T03 完成判据第 1 句）；
    - **REJECTED（已拒）**：拒绝本身**不产生**生效行（拒绝项不对普通查询
      生效由「拒绝不写生效表」保证）。仓内既有设计允许被拒三元组**重新
      抽取进队**为新 PENDING（``document_relation_extraction_service``
      的 dedupe 只含生效行 + PENDING 候选）⇒ 若这里连人工维护也一并挡死，
      该三元组将**再无任何**生效路径 ⇒ 挡 PENDING 即已满足「未审不得生效」，
      且不制造死胡同。

    Raises:
        ConflictError: 存在未决候选时（⇒ HTTP 409）。
    """
    candidateIds = await _pendingCandidateIds(
        session,
        documentId=documentId,
        entityType=entityType,
        entityKey=entityKey,
        relationType=relationType,
    )
    if not candidateIds:
        return
    raise ConflictError(
        MSG_PENDING_CANDIDATE_BLOCKS.format(
            documentId=documentId,
            entityType=entityType,
            entityKey=entityKey,
            relationType=relationType,
            candidateId=candidateIds[0],
        )
    )


async def resolveEffectiveRelations(
    session: AsyncSession,
    *,
    documentIds: tuple[str, ...] | list[str] | None = None,
) -> dict[str, tuple[tuple[str, str], ...]]:
    """读出生效关联（**唯一**的服务端口径）。

    与「直接 SELECT 表」的差别：

    1. 排除**文档已不存在**的行（否则检索侧会拿到悬空关联）；
    2. 排除**同三元组仍有未决候选**的行（未审项不得对普通查询生效）；
    3. 两侧大写归一（与 ``document_search.filterDocumentHits`` 的请求侧
       归一口径一致 ⇒ 交集不会恒空）。

    Args:
        session: 数据库会话。
        documentIds: 限定文档；``None`` = 全量。

    Returns:
        ``documentId → ((entityType, entityKey), ...)``（去重、确定性排序）。
    """
    if documentIds is not None and not documentIds:
        return {}
    stmt = select(DocumentEntityRelation)
    if documentIds is not None:
        stmt = stmt.where(DocumentEntityRelation.document_id.in_(tuple(documentIds)))
    rows = (await session.execute(stmt)).scalars().all()
    if not rows:
        return {}

    catalogIds = {
        str(row[0])
        for row in (await session.execute(select(DocumentCatalog.document_id))).all()
    }
    pendingKeys = {
        (str(row[0]), str(row[1]), str(row[2]), _plain(row[3]))
        for row in (
            await session.execute(
                select(
                    DocumentEntityRelationCandidate.document_id,
                    DocumentEntityRelationCandidate.entity_type,
                    DocumentEntityRelationCandidate.entity_key,
                    DocumentEntityRelationCandidate.relation_type,
                ).where(
                    DocumentEntityRelationCandidate.status == CANDIDATE_STATUS_PENDING
                )
            )
        ).all()
    }

    result: dict[str, set[tuple[str, str]]] = {}
    for row in rows:
        documentId = str(row.document_id)
        if documentId not in catalogIds:
            continue
        relationType = _plain(row.relation_type)
        triple = (documentId, str(row.entity_type), str(row.entity_key), relationType)
        if triple in pendingKeys:
            continue
        result.setdefault(documentId, set()).add(
            (str(row.entity_type).upper(), str(row.entity_key).upper())
        )
    return {
        documentId: tuple(sorted(values)) for documentId, values in sorted(result.items())
    }


async def listAuthorizedRelations(
    session: AsyncSession,
    *,
    scope: RelationAccessScope,
    documentIds: tuple[str, ...] | list[str] | None = None,
    entityType: str | None = None,
    entityKey: str | None = None,
    limit: int = 200,
    offset: int = 0,
) -> tuple[DocumentEntityRelation, ...]:
    """授权关联查询（对象权限 ∩ 文档权限）。

    - **文档权限**：文档必须存在、``ai_context_enabled`` 显式为真、且密级
      ≤ ``scope.maxSecurityLevel``（三者任一不满足 ⇒ 不返回，fail-closed）；
    - **对象权限**：业务对象码域的关联按 ``scope.visibleEntityTypes`` 收窄
      （admin / 口径不可判定时不收窄，见 `RelationAccessScope`）。

    ⚠️ **计数与分页同口径**：过滤发生在分页**之前** ⇒ ``limit/offset``
    作用在**已授权**的行上 ⇒ 受限用户既看不到隐藏名称，也看不到隐藏**数量**
    （不会有「空页但总数很大」的现象）。
    """
    limit = max(1, min(int(limit), 1000))
    offset = max(0, int(offset))
    stmt = select(DocumentEntityRelation).order_by(DocumentEntityRelation.id)
    if documentIds is not None:
        if not documentIds:
            return ()
        stmt = stmt.where(DocumentEntityRelation.document_id.in_(tuple(documentIds)))
    if entityType is not None:
        stmt = stmt.where(DocumentEntityRelation.entity_type == entityType)
    if entityKey is not None:
        stmt = stmt.where(DocumentEntityRelation.entity_key == entityKey)
    rows = (await session.execute(stmt)).scalars().all()
    if not rows:
        return ()

    catalogRows = (
        await session.execute(
            select(
                DocumentCatalog.document_id,
                DocumentCatalog.security_level,
                DocumentCatalog.ai_context_enabled,
            ).where(
                DocumentCatalog.document_id.in_(
                    tuple({str(row.document_id) for row in rows})
                )
            )
        )
    ).all()
    catalogById = {
        str(row[0]): (row[1], row[2]) for row in catalogRows
    }

    visible: list[DocumentEntityRelation] = []
    for row in rows:
        documentId = str(row.document_id)
        catalogRow = catalogById.get(documentId)
        if catalogRow is None:
            continue
        level, aiEnabled = catalogRow
        if aiEnabled is not True:
            continue
        if not isLevelVisible(_plain(level) or None, scope.maxSecurityLevel):
            continue
        if not scope.allowsEntityType(str(row.entity_type)):
            continue
        visible.append(row)
    return tuple(visible[offset : offset + limit])


async def countAuthorizedRelations(
    session: AsyncSession,
    *,
    scope: RelationAccessScope,
    documentIds: tuple[str, ...] | list[str] | None = None,
    entityType: str | None = None,
    entityKey: str | None = None,
) -> int:
    """授权关联**计数**（与 `listAuthorizedRelations` 同一口径）。

    ⚠️ 计数也必须走过滤后集合 ⇒ 受限用户看到的总数**不含**被裁剪的行。
    """
    rows = await listAuthorizedRelations(
        session,
        scope=scope,
        documentIds=documentIds,
        entityType=entityType,
        entityKey=entityKey,
        limit=1000,
        offset=0,
    )
    return len(rows)


__all__ = [
    "CANDIDATE_STATUS_PENDING",
    "MSG_PENDING_CANDIDATE_BLOCKS",
    "RelationAccessScope",
    "assertNoPendingCandidate",
    "countAuthorizedRelations",
    "deriveRelationAccessScope",
    "isLevelVisible",
    "listAuthorizedRelations",
    "resolveEffectiveRelations",
]
