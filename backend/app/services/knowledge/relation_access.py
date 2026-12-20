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

0224 · 关联有效期（**只增不改**）
--------------------------------
``document_entity_relation`` 在 0224 起带 ``valid_from`` / ``valid_to``
⇒ 本模块的三个读入口（``resolveEffectiveRelations`` /
``listAuthorizedRelations`` / ``countAuthorizedRelations``）新增**可选**参数
``validityAt``：

- ``validityAt=None``（**默认**）⇒ **不启用**有效期过滤 ⇒ 行为与 0224 之前
  **逐条一致**（既有调用方零感知）；
- 给出时刻 ⇒ 只保留该时刻处于有效期内的关联（判定口径唯一定义在
  ``relation_validity``，SQL 谓词与纯函数同口径）。

⚠️ **既有公开语义未改**：本模块**不**默认过滤过期/未生效关联 ⇒
「过期关联仍可被检索侧看到」这一既有行为**保持不变**；有效期裁决由
读侧（ONT-04 依据状态）**逐条**给出，避免一处过滤掉行、另一处看不到
「为什么看不到」。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import DocumentEntityRelationCandidate
from app.domain.exceptions import ConflictError, NotFoundError
from app.domain.models import (
    BusinessObject,
    DocumentCatalog,
    DocumentEntityRelation,
)

from .relation_keys import (
    KNOWLEDGE_ENTITY_TYPES,
    isKnowledgeEntityType,
)
from .relation_validity import relationValidityPredicate

logger = logging.getLogger(__name__)

#: 候选状态：待复核（未决）。
CANDIDATE_STATUS_PENDING = "PENDING"

#: 冲突文案（未决候选挡住旁路写入）。
#: ⚠️ **不含 candidateId**：409 文案会回给调用方 ⇒ 带内部 id 会变成
#: 「该三元组是否存在待复核候选」的**存在性预言机**（安全评审 L2）
#: ⇒ 内部 id 只进服务端日志。
MSG_PENDING_CANDIDATE_BLOCKS = (
    "该三元组仍有待复核候选 ⇒ 未审项不得直接生效，请先在关系评审页决策"
)


class PendingCandidateConflict(ConflictError):
    """同三元组仍有**未决（PENDING）**候选 ⇒ 拒绝写入。

    **专属类型**（不是普通 ``ConflictError``）⇒ 调用方能把
    「被未决候选挡住」与「关联已存在」区分开：
    - ``document_relation_extraction_service.reviewRelationCandidate``
      过去把**任何** ``ConflictError`` 当成「关联已存在 ⇒ 幂等接受」⇒
      若本异常被吞掉，候选会被标成 ACCEPTED **却没有**生效关联
      （安全评审 M3）⇒ 本类型必须**向上抛**。
    """

#: 文档不可见时的对外文案（**不区分「不存在」与「不可见」** ⇒ 不确认存在性）。
MSG_DOCUMENT_NOT_VISIBLE = "文档不存在或对当前身份不可见"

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
    """文档密级是否对当前口径可见（``level ≤ maxLevel``）。

    ⚠️ **未知密级 ⇒ 不可见**（fail-closed，与
    ``knowledge/clause_evidence._accessByDocument`` 同口径：不在
    ``L1/L2/L3`` 内的一律拒绝）。此前把未知密级当成 L1（= 最可见）
    ⇒ 与既有 fail-closed 约定**相反**（安全评审 M1）。
    """
    key = (level or "").strip().upper()
    if key not in _SECURITY_LEVEL_ORDER:
        return False
    return _SECURITY_LEVEL_ORDER[key] <= _levelOrder(maxLevel)


@dataclass(frozen=True, slots=True)
class RelationAccessScope:
    """一次关联查询的授权口径（不可变）。

    Attributes:
        visibleEntityTypes: 可见业务对象码集合。
        maxSecurityLevel: 可见文档的最高密级。
        isAdmin: 是否 admin（admin 不做实体类型收窄）。
        registryLoaded: ``business_object`` 注册表是否非空（决定空集合的语义）。
        registryEntityTypes: **注册表里真实存在的业务对象码**（动态注册表，
            不是写死的枚举！⇒ 判定「这是不是业务对象」必须查表）。
    """

    visibleEntityTypes: frozenset[str]
    maxSecurityLevel: str
    isAdmin: bool
    registryLoaded: bool
    registryEntityTypes: frozenset[str] = frozenset()

    def allowsEntityType(self, entityType: str) -> bool:
        """该实体类型的关联是否对当前口径可见。

        - **admin** ⇒ 全部可见；
        - **知识对象类型**（本体类 / 指标 / 属性）⇒ 可见（由发布面治理，
          不由业务对象码域治理）；
        - **注册表里的业务对象码** ⇒ 必须在 ``visibleEntityTypes`` 内；
        - **未注册的类型**（既不在注册表、也不是知识对象）⇒ **不可见**
          （fail-closed；这类行本身是脏数据）；
        - **注册表为空**（口径不可判定）⇒ 放行（L-P105-1，已登记）。

        ⚠️ 判定**必须查注册表**：``business_object.code`` 是可运行时创建的
        （迁移 0158 就插了 ``PR`` / ``QUOT`` / ``POL`` / ``PAY``，并把
        ``INVOICE`` 改指）⇒ 写死的枚举会让**不在枚举里的业务对象类型**
        **无条件放行**（安全评审 H1）。
        """
        if self.isAdmin:
            return True
        if isKnowledgeEntityType(entityType):
            return True
        if entityType in self.registryEntityTypes:
            return entityType in self.visibleEntityTypes
        # 注册表为空 ⇒ 口径**不可判定**（L-P105-1）⇒ 放行并登记。
        return not self.registryLoaded

    def allowedEntityTypes(self) -> frozenset[str] | None:
        """可见的实体类型集合（供 SQL 收窄用）。

        Returns:
            ``None`` ⇒ 不收窄（admin / 注册表为空）；否则是**白名单**
            （可见业务对象码 ∪ 三个知识对象类型）。
        """
        if self.isAdmin or not self.registryLoaded:
            return None
        return frozenset(self.visibleEntityTypes) | frozenset(KNOWLEDGE_ENTITY_TYPES)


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
    # ⚠️ 读**注册表的真实集合**（不是写死的枚举，也不是只读个数）：
    # 「这是不是业务对象」必须查表（``business_object.code`` 可运行时创建）。
    registryRows = (await session.execute(select(BusinessObject.code))).all()
    registryCodes = frozenset(str(row[0]) for row in registryRows)
    scope = await resolveKnowledgeScope(
        session, roles=roles, departments=departments, requestScope=None
    )
    return RelationAccessScope(
        visibleEntityTypes=frozenset(scope.entity_types),
        maxSecurityLevel=scope.max_security_level,
        isAdmin=scope.is_admin,
        registryLoaded=bool(registryCodes),
        registryEntityTypes=registryCodes,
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
    # ⚠️ 内部 id 只进**服务端日志**（409 文案回给调用方 ⇒ 带 id 会变成
    # 「该三元组是否存在待复核候选」的存在性预言机）。
    logger.info(
        "关联写入被未决候选挡住 document=%s type=%s key=%s relation=%s candidateIds=%s",
        documentId,
        entityType,
        entityKey,
        relationType,
        candidateIds,
    )
    raise PendingCandidateConflict(MSG_PENDING_CANDIDATE_BLOCKS)


async def resolveEffectiveRelations(
    session: AsyncSession,
    *,
    documentIds: tuple[str, ...] | list[str] | None = None,
    validityAt: datetime | None = None,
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
        validityAt: **可选**有效期判定时刻（0224 起）。``None``（默认）⇒
            **不启用**有效期过滤 ⇒ 行为与 0224 之前**逐条一致**（既有调用方
            不受影响）。给出时刻 ⇒ 只保留该时刻处于有效期内的关联
            （口径唯一定义在 ``relation_validity``）。

    Returns:
        ``documentId → ((entityType, entityKey), ...)``（去重、确定性排序）。
    """
    if documentIds is not None and not documentIds:
        return {}
    stmt = select(DocumentEntityRelation)
    if documentIds is not None:
        stmt = stmt.where(DocumentEntityRelation.document_id.in_(tuple(documentIds)))
    if validityAt is not None:
        stmt = stmt.where(
            relationValidityPredicate(
                validFrom=DocumentEntityRelation.valid_from,
                validTo=DocumentEntityRelation.valid_to,
                now=validityAt,
            )
        )
    rows = (await session.execute(stmt)).scalars().all()
    if not rows:
        return {}

    # ⚠️ 目录与候选查询都**按 documentIds 收窄**（此前是无条件全表扫描
    # ⇒ 每次文档检索都要扫三张全表；安全评审 M2）。
    scopedIds = tuple({str(row.document_id) for row in rows})
    catalogIds = {
        str(row[0])
        for row in (
            await session.execute(
                select(DocumentCatalog.document_id).where(
                    DocumentCatalog.document_id.in_(scopedIds)
                )
            )
        ).all()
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
                    DocumentEntityRelationCandidate.status == CANDIDATE_STATUS_PENDING,
                    DocumentEntityRelationCandidate.document_id.in_(scopedIds),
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
    validityAt: datetime | None = None,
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

    Args:
        validityAt: **可选**有效期判定时刻（0224 起）。``None``（默认）⇒
            不启用有效期过滤 ⇒ 与 0224 之前行为一致。
    """
    limit = max(1, min(int(limit), 1000))
    offset = max(0, int(offset))
    stmt = _authorizedStatement(
        session,
        scope,
        documentIds=documentIds,
        entityType=entityType,
        entityKey=entityKey,
        validityAt=validityAt,
    )
    if stmt is None:
        return ()
    rows = (await session.execute(stmt.limit(limit).offset(offset))).scalars().all()
    return tuple(rows)


def _authorizedStatement(
    session: AsyncSession,
    scope: RelationAccessScope,
    *,
    documentIds: tuple[str, ...] | list[str] | None,
    entityType: str | None,
    entityKey: str | None,
    validityAt: datetime | None = None,
) -> Any:
    """授权关联查询的 **SQL 口径**（过滤全部下推到 DB）。

    - **文档权限**下推：``JOIN document_catalog`` + ``ai_context_enabled IS TRUE``
      + ``security_level IN (可见密级)``（未知密级不在白名单 ⇒ 天然 fail-closed）；
    - **对象权限**下推：``entity_type IN (可见白名单)``（白名单 = 可见业务
      对象码 ∪ 三个知识对象类型）；口径不可判定（admin / 注册表为空）⇒ 不下推。

    ⇒ 分页与计数都作用在**已授权**的行上（安全评审 M2：避免全表扫描 +
    保证计数不被 1000 上限截断）。
    """
    allowed = scope.allowedEntityTypes()
    visibleLevels = tuple(
        level for level in _SECURITY_LEVEL_ORDER if _SECURITY_LEVEL_ORDER[level] <= _levelOrder(scope.maxSecurityLevel)
    )
    stmt = (
        select(DocumentEntityRelation)
        .join(
            DocumentCatalog,
            DocumentCatalog.document_id == DocumentEntityRelation.document_id,
        )
        .where(
            DocumentCatalog.ai_context_enabled.is_(True),
            DocumentCatalog.security_level.in_(visibleLevels),
        )
        .order_by(DocumentEntityRelation.id)
    )
    if documentIds is not None:
        if not documentIds:
            return None
        stmt = stmt.where(DocumentEntityRelation.document_id.in_(tuple(documentIds)))
    if entityType is not None:
        stmt = stmt.where(DocumentEntityRelation.entity_type == entityType)
    if entityKey is not None:
        stmt = stmt.where(DocumentEntityRelation.entity_key == entityKey)
    if allowed is not None:
        stmt = stmt.where(DocumentEntityRelation.entity_type.in_(tuple(allowed)))
    if validityAt is not None:
        stmt = stmt.where(
            relationValidityPredicate(
                validFrom=DocumentEntityRelation.valid_from,
                validTo=DocumentEntityRelation.valid_to,
                now=validityAt,
            )
        )
    return stmt


async def countAuthorizedRelations(
    session: AsyncSession,
    *,
    scope: RelationAccessScope,
    documentIds: tuple[str, ...] | list[str] | None = None,
    entityType: str | None = None,
    entityKey: str | None = None,
    validityAt: datetime | None = None,
) -> int:
    """授权关联**计数**（与 `listAuthorizedRelations` 同一 SQL 口径）。

    ⚠️ 计数也必须走过滤后的集合 ⇒ 受限用户看到的总数**不含**被裁剪的行。
    """
    stmt = _authorizedStatement(
        session,
        scope,
        documentIds=documentIds,
        entityType=entityType,
        entityKey=entityKey,
        validityAt=validityAt,
    )
    if stmt is None:
        return 0
    counted = stmt.with_only_columns(func.count()).order_by(None)
    return int(await session.scalar(counted) or 0)


async def assertDocumentVisible(
    session: AsyncSession,
    *,
    scope: RelationAccessScope,
    documentId: str,
) -> None:
    """写入口的**文档可见性**检查（对象权限 ∩ 文档权限在写面同样成立）。

    用于：新建 / 改 / 删关联时，确认调用方**看得见**目标文档
    ⇒ 否则任何登录用户都能对**看不见的文档**写关联（安全评审 H2）。

    Raises:
        NotFoundError: 文档不存在 / 不可见（**404 而非 403** ⇒ 不确认存在性）。
    """
    if scope.isAdmin:
        return
    rows = (
        await session.execute(
            select(
                DocumentCatalog.security_level,
                DocumentCatalog.ai_context_enabled,
            ).where(DocumentCatalog.document_id == documentId)
        )
    ).all()
    if not rows:
        raise NotFoundError(MSG_DOCUMENT_NOT_VISIBLE)
    level, aiEnabled = rows[0]
    if aiEnabled is not True:
        raise NotFoundError(MSG_DOCUMENT_NOT_VISIBLE)
    if not isLevelVisible(_plain(level) or None, scope.maxSecurityLevel):
        raise NotFoundError(MSG_DOCUMENT_NOT_VISIBLE)


async def relationIsVisible(
    session: AsyncSession,
    *,
    scope: RelationAccessScope,
    relationId: int,
) -> bool:
    """某条关联对当前口径是否可见（读单条时的统一判定）。"""
    stmt = _authorizedStatement(
        session, scope, documentIds=None, entityType=None, entityKey=None
    )
    if stmt is None:
        return True
    return (
        await session.execute(stmt.where(DocumentEntityRelation.id == relationId))
    ).scalar_one_or_none() is not None


__all__ = [
    "CANDIDATE_STATUS_PENDING",
    "MSG_DOCUMENT_NOT_VISIBLE",
    "MSG_PENDING_CANDIDATE_BLOCKS",
    "PendingCandidateConflict",
    "RelationAccessScope",
    "assertDocumentVisible",
    "assertNoPendingCandidate",
    "countAuthorizedRelations",
    "deriveRelationAccessScope",
    "isLevelVisible",
    "listAuthorizedRelations",
    "relationIsVisible",
    "resolveEffectiveRelations",
]
