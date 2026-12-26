"""本体服务（Ontology Service）。

协调 PostgreSQL（持久化）与 Neo4j（图谱）双写，保持关系一致性。
Milvus 仅在调用方提供 embedding 时同步写入向量。

主要职责：
- Class / Property / Metric 的 CRUD（PG + Neo4j）
- 关系维护（HAS_PROPERTY / REFERENCES / DERIVED_FROM）
- 语义搜索（Milvus，向量由调用方提供）

Phase 4.5 扩展：updateClass / deleteClass 走 AclService.assertCanModify
（基于 ontology_class.object_owner 字段，Phase 3.4 已加）。CREATE 不走 ACL。
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, NamedTuple, Sequence

from neo4j.exceptions import AuthError, ServiceUnavailable
from pymilvus.exceptions import MilvusException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import lazyload, selectinload

from app.dependencies import CurrentUser
from app.domain.enums import ClassRelationType, MetricStatus, MetricType
from app.domain.exceptions import (
    MilvusError,
    NotFoundError,
    OntologyError,
    ValidationError,
)
from app.domain.models import (
    KpiCatalog,
    OntologyClass,
    OntologyJoin,
    OntologyMetric,
    OntologyProperty,
    OntologyRelation,
)
from app.domain.registry_filter import RegistryFilter
from app.domain.schemas import (
    IdMappingCreate,
    OntologyClassCreate,
    OntologyClassUpdate,
    OntologyJoinCreate,
    OntologyJoinUpdate,
    OntologyMetricCreate,
    OntologyMetricUpdate,
    OntologyPropertyCreate,
    OntologyPropertyUpdate,
    OntologyRelationCreate,
    OntologySearchResult,
)
from app.infrastructure import milvus_client as milvus
from app.infrastructure import neo4j_client as neo4j
from app.infrastructure.database import ownSession
from app.infrastructure.milvus_collections import embeddingCollectionForType
from app.infrastructure.milvus_write_lock import (
    MilvusWriteLockTimeout,
    milvusWriteLock,
    milvusWriteLocks,
)
from app.services.acl_service import AclService
from app.services.audit_service import AuditService
from app.services.embedding_service import EmbeddingService
from app.services.id_mapping_service import IdMappingService
from app.services.join_inference import SAGE_X3_REFERENCE_MAP
from app.services.knowledge.draft_change_service import (
    KIND_CLASS,
    KIND_PROPERTY,
    KIND_SEMANTIC_RELATION,
    assertNoOpenDraft,
)
from app.services.kpi_metric_publish_gate import enforceMetricPublishGate
from app.services.kpi_metric_reconcile import MeasureSpec, MetricTechnique
from app.services.kpi_status_machine import assertMetricTransition
from app.services.kpi_vector_graph_sync import reconcileKpiGraph
from app.services.messages_zh import (
    MSG_CLASS_ALREADY_EXPIRED,
    MSG_CLASS_INHERIT_CYCLE,
    MSG_CLASS_INHERIT_SELF,
    MSG_CLASS_NAME_EXISTS,
    MSG_CLASS_NAME_OCCUPIED_BY_TOMBSTONE,
    MSG_CLASS_NAME_OCCUPIED_BY_TOMBSTONE_RENAME,
    MSG_CLASS_NOT_EXPIRED,
    MSG_INHERIT_CHECK_UNAVAILABLE,
    MSG_KPI_METRIC_STATUS_NULL,
    MSG_METRIC_TIME_SCOPE_PLACEHOLDER_REQUIRES_COLUMN,
    MSG_ONTOLOGY_CLASS_EXPIRED,
    MSG_ONTOLOGY_CLASS_NOT_FOUND,
    MSG_ONTOLOGY_JOIN_COLUMN_COUNT_MISMATCH,
    MSG_ONTOLOGY_JOIN_DUP,
    MSG_ONTOLOGY_JOIN_NOT_FOUND,
    MSG_ONTOLOGY_METRIC_NOT_FOUND,
    MSG_ONTOLOGY_PROPERTY_NOT_FOUND,
    MSG_ONTOLOGY_RELATION_DUP,
    MSG_ONTOLOGY_RELATION_INVALID_TYPE,
    MSG_ONTOLOGY_RELATION_NOT_FOUND,
    MSG_ONTOLOGY_RELATION_SELF,
    MSG_PARENT_CLASS_EXPIRED,
    MSG_PARENT_CLASS_NOT_FOUND,
    MSG_VECTOR_SEARCH_FAILED,
    MSG_VECTOR_SYNC_FAILED,
)
from app.services.registry_v2_write import (
    deleteRegistryV2Embedding,
    syncRegistryV2Embeddings,
)
from app.services.semantic_registry_rag_gate import searchRegistryEmbeddings
from app.services.time_scope_renderer import TIME_SCOPE_PLACEHOLDER
from app.services.vector_similarity import distanceToSimilarity

# 语义关系类型词表（与 ClassRelationType 对齐；用于 service 层校验，返回友好中文 422）
_CLASS_RELATION_VALUES = frozenset(rel.value for rel in ClassRelationType)


def _utcnow() -> datetime:
    """时区感知的当前 UTC 时间。与 models._utcnow 同实现（避免循环导入）。"""
    from datetime import UTC

    return datetime.now(UTC)

logger = logging.getLogger(__name__)

_audit = AuditService()


def _entityToDict(entity: Any) -> dict[str, Any]:
    """Convert a SQLAlchemy model instance to a JSON-serializable dict for audit_log.

    datetime → ISO string; Decimal → float; everything else passed through as-is.
    This avoids ``Object of type X is not JSON serializable`` when writing to the
    JSONB ``before_json`` / ``after_json`` columns.
    """
    out: dict[str, Any] = {}
    for col in entity.__table__.columns.keys():
        v = getattr(entity, col)
        if isinstance(v, datetime):
            out[col] = v.isoformat()
        elif isinstance(v, Decimal):
            out[col] = float(v)
        else:
            out[col] = v
    return out


def _logNeo4jFailure(operation: str, entityId: int, exc: Exception) -> None:
    """按失败类型分级记录 Neo4j 同步失败，避免认证/不可达等安全相关错误被掩盖。"""
    if isinstance(exc, AuthError):
        logger.critical("Neo4j 认证失败 %s id=%d: %s（请检查凭据）", operation, entityId, exc)
    elif isinstance(exc, ServiceUnavailable):
        logger.error("Neo4j 不可达 %s id=%d: %s（图谱同步已跳过）", operation, entityId, exc)
    else:
        logger.warning("Neo4j %s 失败 id=%d: %s", operation, entityId, exc)


def _classEmbeddingText(cls: OntologyClass) -> str:
    """类向量文本：类名 + 别名 + 描述（与 backfill_milvus_embeddings.py 同口径）。

    中英文混合召回：类名保英文命中（PurchaseOrder），别名/描述保中文命中（采购订单）。
    """
    return " ".join(
        x for x in (cls.class_name, cls.class_alias, cls.description) if x
    )


def _propertyEmbeddingText(prop: OntologyProperty) -> str:
    """属性向量文本：属性名 + 业务别名 + 描述（与 backfill_milvus_embeddings.py 同口径）。"""
    return " ".join(
        filter(
            None,
            [
                prop.property_name,
                *(prop.business_aliases or []),
                prop.description or "",
            ],
        )
    )


def _metricEmbeddingText(metric: OntologyMetric) -> str:
    """指标向量文本：指标名 + 别名 + 公式（M0-P0.4 升 3-collection 后口径）。

    公式必填（领域建模要求），是检索召回的关键信号：用户在问「占比」
    「环比」时，metric_name 中文别名命中是表象，formula（如
    SUM(quantity)/SUM(SUM(quantity)) OVER ()）才是模型识别「这是
    占比公式」的依据。agg_function 也进入文本，提示聚合方式。
    """
    return " ".join(
        x for x in (
            metric.metric_name,
            metric.metric_alias,
            f"agg={metric.agg_function}",
            metric.formula,
        ) if x
    )


def _ensureCoreEmbeddingCollections() -> None:
    """确保 class/property/metric 三个核心向量集合存在（不存在则建）。

    读路径对这三个集合是「缺失即抛」严格语义（``Collection(name)`` 抛
    ``SchemaNotReadyException``），而 ``syncMissingClassEmbeddings`` 以全量读
    开头 ⇒ 集合缺失时若不在读前 ensure，对账入口直接 500，永远走不到写路径
    的自愈。KPI 集合是可选集合，读路径已有存在性探针，不在此列。
    """
    milvus.ensureClassCollection()
    milvus.ensurePropertyCollection()
    milvus.ensureMetricCollection()


# 自动同步后台任务的强引用集合（create_task 弱引用会被 GC，需持握防丢失）
_PENDING_SYNC_TASKS: set[asyncio.Task] = set()


@dataclass(frozen=True)
class _VectorSnapshot:
    """向量同步所需的**不可变快照**（后台任务专用；类/属性/指标同形）。

    为什么是快照而不是 ORM 实体：后台任务要跨一次 **10-25s 的 embedding 网络
    调用** + 一次 **10-25s 的 Milvus flush**。若把 ORM 实体带出会话，
    ① 期间会话一旦过期/关闭就是 ``DetachedInstanceError``；② 会话/连接会被
    长时间占住（连接池 30 条，批量导入时 N 个属性任务会把池打满 ⇒
    ``pool_timeout`` ⇒ 向量静默写不进去）。快照在**会话内**取好、**会话外**使用。

    三个类型同形（字段名/语义一致，只是取值来源不同：指标的历史口径是把
    ``agg_function`` 放进 description），故共用一个 dataclass，不重复三份。
    """

    ontologyId: int
    name: str
    alias: str | None
    description: str | None
    embeddingText: str


# 每 (事件循环, 类型, 实体 id) 一把写入锁：同一实体的向量写入串行化。
# asyncio.Lock 在 Python 3.10+ 构造时不绑 loop，但**首次使用**时绑定当时的
# loop ⇒ 跨 loop 复用会抛 RuntimeError（pytest-asyncio 每测试一个新 loop）。
# 故 key 里带 loop；引用计数归零即删除 ⇒ 既不跨 loop 误用，也不泄漏。
_VECTOR_SYNC_LOCKS: dict[tuple[asyncio.AbstractEventLoop, str, int], asyncio.Lock] = {}
_VECTOR_SYNC_LOCK_USERS: dict[tuple[asyncio.AbstractEventLoop, str, int], int] = {}


@asynccontextmanager
async def _vectorSyncLock(type_: str, entityId: int):
    """同一实体的向量写入**串行化**（防「旧快照后写」覆盖新向量）。

    为什么需要：后台任务在**自己读到的那一版**行上生成向量，而 create/update
    连着来时两个任务会并发跑。若不加串行化，慢的那个任务（读的是**旧**行）
    可能后写 Milvus ⇒ 最终向量是旧描述 ⇒ 语义检索永远拿旧含义
    （2026-09-18 报障的形状）。``syncMissingClassEmbeddings`` 只补**缺失**向量，
    发现不了「已存在但过期」的向量 ⇒ 陈旧向量会长期滞留。

    为什么「锁内重读」就够：拿到锁之后再读一次行，读到的必然是该实体**当时
    已提交的最新**状态；而同一实体的写入被这把锁串起来 ⇒ 最后写入的那次
    一定带着最新状态 ⇒ 与任务到达顺序无关。

    锁的粒度是 (类型, id) ⇒ 不同实体互不阻塞（批量导入 N 个属性仍是并行的）。
    """
    loop = asyncio.get_running_loop()
    key = (loop, type_, entityId)
    lock = _VECTOR_SYNC_LOCKS.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _VECTOR_SYNC_LOCKS[key] = lock
    _VECTOR_SYNC_LOCK_USERS[key] = _VECTOR_SYNC_LOCK_USERS.get(key, 0) + 1
    try:
        async with lock:
            yield
    finally:
        remaining = _VECTOR_SYNC_LOCK_USERS.get(key, 1) - 1
        if remaining <= 0:
            _VECTOR_SYNC_LOCK_USERS.pop(key, None)
            _VECTOR_SYNC_LOCKS.pop(key, None)
        else:
            _VECTOR_SYNC_LOCK_USERS[key] = remaining


async def _deleteMilvusVectorUnderLock(type_: str, entityId: int) -> None:
    """在**同一把实体锁**下删除 Milvus 向量。

    删除路径必须与后台同步共用 ``_vectorSyncLock``，否则存在「复活」竞态：
    后台同步在锁内读到实体仍存活 → 停在 10-25s 的 embedding 调用 → 删除路径
    提交并删掉 Milvus 向量 → 同步任务恢复并 ``syncEmbedding``（delete+insert）
    把**已删实体**的向量写回去 ⇒ 语义召回永远命中一个不存在的属性/指标；
    而 ``syncMissingClassEmbeddings`` 只补缺失、不删多余 ⇒ 孤儿向量长期滞留。

    拿同一把锁后，删除必然发生在任何在途写入**之后** ⇒ 最终态 = 已删。
    代价：若恰有该实体的写入在途，删除请求要等它写完（上限 ≈ 一次 Milvus 写入）。
    这是刻意取舍——正确的最终态优先于删除延迟。

    Milvus 是同步 SDK ⇒ ``asyncio.to_thread``，不阻塞事件循环。

    v1 与 v2（P3a 语义注册表）**两个集合都在同一把锁内删**：后台同步的 v2 双写
    也持这把锁 ⇒ 否则在途双写会把 v2 侧的向量写回来（v1 已删、v2 残留）。
    """
    async with _vectorSyncLock(type_, entityId):
        # 集合级串行化：删除路径也会 flush ⇒ 与同集合的写入互斥
        # （Milvus flush 令牌桶 0.1 qps ⇒ 并发写互相抢令牌）。
        async with milvusWriteLock(embeddingCollectionForType(type_)):
            await asyncio.to_thread(milvus.deleteByOntologyIdDual, entityId, type_)
        # P3a 双写：v2 集合同删（软删除的类不该再被召回）。
        await deleteRegistryV2Embedding(entityId, type_)


def _mergedTechnique(entity: OntologyMetric, updates: dict) -> MetricTechnique:
    """「实体现值 + 本次请求新值」合并出的技术形态快照（**不改实体**）。

    发布闸门要在落属性**之前**按新值判定（否则「同一请求里补结构化列 + 发布」
    会被旧口径拦下），但闸门失败时不能留下脏的实体属性 ⇒ 用快照代替改实体。
    """
    return MetricTechnique(
        metric_type=(
            updates.get("metric_type")
            or entity.metric_type
            or MetricType.MEASURE.value
        ),
        numerator=MeasureSpec.fromRaw(
            updates.get("numerator_measure", entity.numerator_measure)
        ),
        denominator=MeasureSpec.fromRaw(
            updates.get("denominator_measure", entity.denominator_measure)
        ),
        aggregation_order=updates.get("aggregation_order", entity.aggregation_order),
        grain_keys=tuple(updates.get("grain_keys", entity.grain_keys) or ()),
        filter_expression=updates.get("filter_expression", entity.filter_expression),
        formula=updates.get("formula", entity.formula),
        execution_source=updates.get("execution_source", entity.execution_source),
        # P3：技术侧时间粒度/时间列也要按本次请求的新值进闸门
        time_grain=updates.get("time_grain", entity.time_grain),
        time_column=updates.get("time_column", entity.time_column),
    )


def makeJoinKey(
    sourceClassId: int,
    sourceColumns: list[str],
    targetClassId: int,
    targetColumns: list[str],
) -> str:
    """生成 join 边的幂等去重键（列按配对顺序拼接，不排序）。

    用普通文本列做唯一键，跨 PG/SQLite 都能比较（种子单测用 SQLite，
    JSONB 等值比较有方言差异）。种子与 service 共用，保证幂等口径一致。
    """
    src = ",".join(sourceColumns)
    tgt = ",".join(targetColumns)
    return f"{sourceClassId}|{src}->{targetClassId}|{tgt}"


def _assertTimeScopePlaceholderConsistency(
    *, formula: str | None, timeColumn: str | None
) -> None:
    """P4a 写入校验：formula 含时间占位符 ⇒ time_column 必填（反向不强制）。"""
    if TIME_SCOPE_PLACEHOLDER in (formula or "") and not (timeColumn or "").strip():
        raise ValidationError(MSG_METRIC_TIME_SCOPE_PLACEHOLDER_REQUIRES_COLUMN)


class _ClassOccupant(NamedTuple):
    """占住类名的那一行（只取需要的列，避免把整个实体连同 selectin 关系拉进来）。"""

    id: int
    class_name: str | None
    valid_to: datetime | None


def _isoUtc(value: datetime) -> str:
    """把时间戳格式化成**带时区偏移**的 ISO 串。

    DB 列是 timestamptz（asyncpg 返回 aware）⇒ 线上恒带偏移量。
    但若混入 naive 值，`isoformat()` 会输出不带偏移的串 ⇒ 前端
    `new Date(...)` 按**本地时区**解析 ⇒ 显示时间凭空差一个时区。
    ⇒ naive 一律按 UTC 解释（与 PG 对 timestamptz 的口径一致）。
    """
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def _searchRegistryEmbeddings(
    queryEmbedding: list[float],
    topK: int,
    typeFilter: str | None,
    registryFilter: RegistryFilter | None,
    classOntologyIds: Sequence[int] | None,
) -> Any:
    """调语义注册表闸门；**无作用域时调用形态逐字不变**（不多传 kwarg）。

    与闸门层的 ``_routedSearch`` 同一口径：作用域缺失 ⇒ 不往下游多传参数，
    于是「无作用域 = 与今天逐字节一致」这条不变量在**每一层调用形态**上都成立。
    """
    if classOntologyIds is None:
        return searchRegistryEmbeddings(queryEmbedding, topK, typeFilter, registryFilter)
    return searchRegistryEmbeddings(
        queryEmbedding, topK, typeFilter, registryFilter, classOntologyIds
    )


def _classNameConflictError(
    occupant: _ClassOccupant, name: str, *, renaming: bool = False
) -> ValidationError:
    """类名占用的统一错误（fix-import-tombstone-name-guard）。

    占用者分两种，用户处境完全不同：
    - **活类**（valid_to IS NULL）：真的同名类存在 ⇒ 「类名 X 已存在」；
    - **软删墓碑**（valid_to 非空）：行还在、仍占着类名（业务层的类名判重 +
      DB 唯一约束 ``uq_ontology_class_name_version``），但「本体管理」页默认
      过滤 valid_to ⇒ 用户**查不到**。只说「已存在」会让用户反复撞墙 ⇒ 专用
      文案点名墓碑 id + 删除时间 + 处置路径。
      ⚠️ 处置路径写全：``恢复`` 只是把墓碑复活成**活类**，类名**照样被占**
      ⇒ 真正释放类名还要「恢复后**改名**」⇒ 只写「恢复」会把用户送进第二个死胡同。

    renaming=True（改名路径）：用户正在把类改成这个名字，处置路径要写成
    「恢复**那个**类并给它改名」——否则读起来像让用户再改一次同名。
    """
    if occupant.valid_to is not None:
        template = (
            MSG_CLASS_NAME_OCCUPIED_BY_TOMBSTONE_RENAME
            if renaming
            else MSG_CLASS_NAME_OCCUPIED_BY_TOMBSTONE
        )
        return ValidationError(
            template.format(
                name=name,
                id=occupant.id,
                when=_isoUtc(occupant.valid_to),
            )
        )
    return ValidationError(MSG_CLASS_NAME_EXISTS.format(name=name))


async def _resolveAliveParent(
    session: AsyncSession, parentId: int
) -> OntologyClass:
    """取**活着的**父类（D03 · V1.4）。

    「新建要求父类存在」的口径有两层：
    1. **存在**（行在）—— 原来只查这一层；
    2. **有效**（``valid_to IS NULL``）—— **墓碑父类**（软删除）此前也能被选为父类
       ⇒ 子类指着一个**已失效**的父类（继承链在墓碑上悬空）。

    为什么必须分开报：墓碑父类在「本体管理」页默认**不可见**（valid_to 过滤）
    ⇒ 只说「父类不存在」会让用户既查不到父类、又建不出子类 ⇒ 死结。
    ⇒ 墓碑单独给文案（点名 id + 失效时间 + 处置路径）。

    校验顺序：**先查存在**（不存在 ⇒ 404 语义的 ValidationError），
    **再查有效**（墓碑 ⇒ 专用文案）—— 与既有 ``MSG_PARENT_CLASS_NOT_FOUND`` 口径一致。
    """
    parent = await session.get(OntologyClass, parentId)
    if parent is None:
        raise ValidationError(MSG_PARENT_CLASS_NOT_FOUND.format(id=parentId))
    if parent.valid_to is not None:
        raise ValidationError(
            MSG_PARENT_CLASS_EXPIRED.format(id=parentId, valid_to=_isoUtc(parent.valid_to))
        )
    return parent


# =============================================================================
# Class
# =============================================================================


class OntologyService:
    """本体服务：Class / Property / Metric CRUD。"""

    def __init__(
        self,
        *,
        embeddingService: EmbeddingService | None = None,
        acl: AclService | None = None,
    ) -> None:
        # EmbeddingService 延迟到首次语义检索时构造（未注入则按需创建）
        self._embedding: EmbeddingService | None = embeddingService
        # AclService 默认实例：service 内部 new；测试可注入 mock
        self._acl = acl or AclService()

    def _ensureEmbedding(self) -> EmbeddingService:
        if self._embedding is None:
            self._embedding = EmbeddingService()
        return self._embedding

    async def createClass(
        self,
        session: AsyncSession,
        dto: OntologyClassCreate,
        *,
        actor: str,
        actor_departments: str | None = None,
        sync_embedding: bool = True,
    ) -> OntologyClass:
        """创建本体类（起始 version=1, validFrom=now, validTo=None）。

        重名校验：class_name 一旦被占用（含软删除墓碑）即拒绝——DB 唯一约束
        (class_name, version) 使墓碑名称无法复用（复用会 IntegrityError 500），
        故此处统一拦截为干净的 ValidationError。

        Phase 4.5：object_owner 由 actor.departments[0] 派生，**不接受**
        client body 中的 object_owner（DTO 已移除），防止越权。
        """
        # 名称占用校验：任一行（含墓碑）同名即拒绝
        # fix-import-tombstone-name-guard：占用者是**软删除墓碑**时给专用文案 ——
        # 墓碑行在「本体管理」页默认不可见（valid_to 过滤），只说「已存在」会让
        # 用户既查不到也建不了 ⇒ 死结。故点名墓碑 id + 删除时间 + 处置路径。
        existing = await session.execute(
            # 只取判重需要的 3 列：不加载整个实体（否则会连带拉起 selectin 关系）。
            select(OntologyClass.id, OntologyClass.class_name, OntologyClass.valid_to)
            .where(OntologyClass.class_name == dto.class_name)
            # 同名多行时**活类优先**（valid_to NULLS FIRST）：活类是用户看得见的
            # 占用者（能改名/能删除），报它才可执行；也与导入预览的判定口径一致。
            # 排序还让报错在同名多行时**确定**（无序 first() 是任意的）：
            # valid_to NULLS FIRST → version DESC → id ASC ⇒ 全序。
            # 口径与 import_conflict_resolver._occupantOrderKey 一致 ⇒ 预览期
            # 报出的占用者 id 就是这里报错的那一行。
            .order_by(
                OntologyClass.valid_to.asc().nullsfirst(),
                OntologyClass.version.desc(),
                OntologyClass.id.asc(),
            )
        )
        # first() 而非 scalar_one_or_none()：同名多行不应炸 500
        row = existing.first()
        if row is not None:
            raise _classNameConflictError(_ClassOccupant(*row), dto.class_name)

        # 校验父类存在**且有效**（D03 · V1.4：墓碑父类不能当父类）
        if dto.parent_class_id is not None:
            await _resolveAliveParent(session, dto.parent_class_id)

        derivedOwner = actor_departments.split(",")[0] if actor_departments else None
        entity = OntologyClass(
            class_name=dto.class_name,
            class_alias=dto.class_alias,
            description=dto.description,
            source_table=dto.source_table,
            object_type=dto.object_type.value if dto.object_type is not None else None,
            object_owner=derivedOwner,
            # 责任部门 / 责任人（V1.2 §3.1）：维护元数据，与 ACL 归属列分开存
            responsible_department=dto.responsible_department,
            responsible_user=dto.responsible_user,
            parent_class_id=dto.parent_class_id,
            created_by=dto.created_by,
            version=1,
            valid_from=_utcnow(),
            valid_to=None,
        )
        session.add(entity)
        await session.flush()
        await _audit.record(
            session,
            entity_type="ONTOLOGY_CLASS",
            entity_id=entity.id,
            action="CREATE",
            actor=actor,
            actor_departments=actor_departments,
            after=_entityToDict(entity),
        )
        await session.commit()
        await session.refresh(entity)

        # 注册 unified_id → id_mapping 表（在 PG 事务内与 entity 同批次提交，
        # 保证原子性：entity 提交则 id_mapping 必提交，任一失败则同回滚）
        id_mapping_svc = IdMappingService()
        mapping = await id_mapping_svc.register(
            session,
            IdMappingCreate(
                business_object="CLASS",
                external_id=str(entity.id),
            ),
            pg_table="ontology_class",
            pg_id=str(entity.id),
        )
        unified_id = mapping.unified_id

        # Neo4j 节点 + 继承边（upsert 幂等：重复创建/重跑不冲突）
        try:
            neo4j.upsertClassNode(
                unified_id=unified_id,
                name=entity.class_name,
                alias=entity.class_alias,
                description=entity.description,
                sourceTable=entity.source_table,
            )
            if entity.parent_class_id:
                # 父类的 unified_id 需要从 id_mapping 表查到（父类必已存在，否则 FK 约束早失败）
                parent_mapping = await id_mapping_svc.resolveByExternal(
                    session, "CLASS", str(entity.parent_class_id)
                )
                if parent_mapping is not None:
                    neo4j.reconcileClassSubclassOf(unified_id, parent_mapping.unified_id)
        except Exception as exc:  # noqa: BLE001
            _logNeo4jFailure("节点创建", entity.id, exc)

        logger.info("创建本体类 id=%d name=%s version=1", entity.id, entity.class_name)

        # Milvus 类向量自动同步（best-effort，与 Neo4j 同策略：
        # 向量缺失会让 chat 类召回裁剪看不到该类——历史事故见 backfill_milvus_embeddings.py）
        # 批量导入路径传 sync_embedding=False 抑制逐类后台同步，改由导入完成后
        # 一次性整批补齐（syncMissingClassEmbeddingsBestEffort，单次 flush）
        if sync_embedding:
            await self._syncClassEmbeddingBestEffort(entity)

        return entity

    async def getClass(self, session: AsyncSession, id: int) -> OntologyClass:
        row = await session.get(OntologyClass, id, options=[selectinload(OntologyClass.properties)])
        if row is None:
            raise NotFoundError(MSG_ONTOLOGY_CLASS_NOT_FOUND.format(id=id))
        return row

    async def listClasses(
        self, session: AsyncSession, *, includeExpired: bool = False
    ) -> list[OntologyClass]:
        """列出本体类。

        includeExpired=False（默认）：仅返回未软删除的行（valid_to IS NULL），
        墓碑行默认不返回。版本管理移除后每类仅一行，includeExpired 仅作兼容保留。
        """
        stmt = select(OntologyClass).options(selectinload(OntologyClass.properties))
        if not includeExpired:
            stmt = stmt.where(OntologyClass.valid_to.is_(None))
        stmt = stmt.order_by(OntologyClass.class_name, OntologyClass.version.desc())
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def listVersions(
        self, session: AsyncSession, className: str
    ) -> list[OntologyClass]:
        """按 class_name 列出全部行（含软删除墓碑；版本管理移除后兼容保留）。"""
        result = await session.execute(
            select(OntologyClass)
            .options(selectinload(OntologyClass.properties))
            .where(OntologyClass.class_name == className)
            .order_by(OntologyClass.version.desc())
        )
        return list(result.scalars().all())

    async def updateClass(
        self,
        session: AsyncSession,
        id: int,
        dto: OntologyClassUpdate,
        *,
        actor: CurrentUser,
    ) -> OntologyClass:
        """更新本体类：原地 UPDATE，主键 id 稳定（版本管理已移除）。

        版本管理移除原因（运维报障根因）：原实现 INSERT 新行 + 克隆属性 +
        重映射引用，引入 id 漂移——Milvus 向量仍指向旧 id、新版本属性因克隆
        时序成为空壳、入边引用悬空，最终智能问答持续报"无法生成通过校验的
        查询计划"且属性视图为空。原地更新后 id 不变，属性与引用天然保持有效。

        流程（单事务）：
        1. **行锁**（``SELECT ... FOR UPDATE``）：同一行的并发更新在 PG 层排队
           ⇒ 「读-判-写」不交错（D03 · V1.4 并发改父）。
        2. ACL 校验（Phase 4.5：owner 不匹配 + 非 admin → 403）。
        3. 校验 id 存在且未被软删除（valid_to IS NULL）。
        4. 继承校验（同 Phase 1，仅在显式更新 parent_class_id 时执行）。
        5. 逐字段覆盖到原行并提交。
        6. 父类变化时，Neo4j 重建 SUBCLASS_OF 边（id 不变，按原 id 同步）。

        返回更新后的同一行（id 与调用方传入一致）。
        """
        # ⚠️ **行锁必须最先拿**：环检测是「读图 → 判 → 写库」，不串行化时两个
        # 并发改父请求可能都基于同一份旧图通过检测，最后写者静默覆盖前者的
        # parent_class_id（丢失更新）。行锁把同一行的更新排成队列 ⇒ PG 侧
        # 「最后提交者生效」是确定的。
        # V1.5 INT-02：**旧写入口不得绕行草稿**（该类已有未发布草稿 ⇒ 409）。
        await assertNoOpenDraft(session, kind=KIND_CLASS, targetId=id)
        await session.execute(
            select(OntologyClass.id).where(OntologyClass.id == id).with_for_update()
        )
        existing = await self.getClass(session, id)
        # ACL 用端点传入的真实 CurrentUser（含 roles）。此前从 actor str 重建
        # CurrentUser 会落入 DEFAULT_STUB_ROLES（含 admin）→ ACL 恒通过（越权洞）。
        self._acl.assertCanModify(
            actor,
            entity_owner=existing.object_owner,
            entity_label="ONTOLOGY_CLASS",
            entity_code=existing.class_name,
        )
        if existing.valid_to is not None:
            raise ValidationError(
                MSG_ONTOLOGY_CLASS_EXPIRED.format(id=id, valid_to=existing.valid_to)
            )

        updates = dto.model_dump(exclude_unset=True)

        # 治理字段归一化：object_type 为枚举成员，DB 列存字符串值（"Master"/...）
        if updates.get("object_type") is not None:
            updates["object_type"] = updates["object_type"].value

        # 改名重名校验：原地更新后 class_name 无 DB 唯一约束，若改名为另一行
        # 的同名（含墓碑），会产生同名双行（或 IntegrityError 500）。与 createClass
        # 同口径：class_name 被任一行占用（含软删除墓碑）即拒绝。
        # fix-import-tombstone-name-guard：占用者是墓碑时同样给专用文案（口径统一）。
        # ⚠️ **只在真的改名时校验**：本体编辑表单**每次都提交 className**（原样回传），
        # 若不区分「真改名」与「原样回传」，则「活类 X v2 + 同名墓碑 X v1」这种形态下，
        # 用户只想改描述也会被拦，并被告知「去恢复那个类并改名」——用户**根本没在改名**，
        # 且改不动的活类比看不见的墓碑更难办。原样回传不产生新的占名冲突 ⇒ 跳过。
        if "class_name" in updates:
            newName = updates["class_name"]
            if newName is not None and newName != existing.class_name:
                clash = await session.execute(
                    # 同 createClass：只取 3 列，不加载整个实体。
                    select(
                        OntologyClass.id,
                        OntologyClass.class_name,
                        OntologyClass.valid_to,
                    )
                    .where(
                        OntologyClass.class_name == newName,
                        OntologyClass.id != id,
                    )
                    # 同 createClass：同名多行时活类优先，报错确定（全序）
                    .order_by(
                        OntologyClass.valid_to.asc().nullsfirst(),
                        OntologyClass.version.desc(),
                        OntologyClass.id.asc(),
                    )
                )
                # first() 而非 scalar_one_or_none()：同名多行不应炸 500
                row = clash.first()
                if row is not None:
                    raise _classNameConflictError(_ClassOccupant(*row), newName, renaming=True)

        # 继承校验：仅在显式更新 parent_class_id 时执行
        id_mapping_svc = IdMappingService()
        class_uid: str | None = None
        if "parent_class_id" in updates:
            newParentId = updates["parent_class_id"]
            if newParentId is not None:
                if newParentId == id:
                    raise ValidationError(MSG_CLASS_INHERIT_SELF)
                # 父类必须**存在且有效**（D03 · V1.4：墓碑父类 ⇒ 继承链悬空）
                await _resolveAliveParent(session, newParentId)
                try:
                    # 统一通过 id_mapping 查 unified_id
                    class_uid_row = await id_mapping_svc.resolveByExternal(
                        session, "CLASS", str(id)
                    )
                    parent_uid_row = await id_mapping_svc.resolveByExternal(
                        session, "CLASS", str(newParentId)
                    )
                    if class_uid_row and parent_uid_row:
                        if neo4j.detectInheritanceCycle(class_uid_row.unified_id, parent_uid_row.unified_id):
                            raise ValidationError(
                                MSG_CLASS_INHERIT_CYCLE.format(id=newParentId)
                            )
                except ValidationError:
                    raise
                except Exception as exc:  # noqa: BLE001
                    _logNeo4jFailure("继承环检测", id, exc)
                    raise ValidationError(MSG_INHERIT_CHECK_UNAVAILABLE) from exc

        # 原地覆盖字段：id 不变，属性与入边引用保持有效，无需克隆/重映射
        before = _entityToDict(existing)
        for key, value in updates.items():
            setattr(existing, key, value)
        await session.flush()
        await _audit.record(
            session,
            entity_type="ONTOLOGY_CLASS",
            entity_id=existing.id,
            action="UPDATE",
            actor=actor.userId,
            actor_departments=actor.departments,
            before=before,
            after=_entityToDict(existing),
        )
        await session.commit()
        await session.refresh(existing)

        # Neo4j 节点属性 + 继承边同步（id 不变，best-effort）
        try:
            class_uid_row = await id_mapping_svc.resolveByExternal(
                session, "CLASS", str(existing.id)
            )
            if class_uid_row is None:
                raise RuntimeError(f"id_mapping not found for CLASS:{existing.id}")
            neo4j.upsertClassNode(
                unified_id=class_uid_row.unified_id,
                name=existing.class_name,
                alias=existing.class_alias,
                description=existing.description,
                sourceTable=existing.source_table,
            )
            if "parent_class_id" in updates:
                if existing.parent_class_id is not None:
                    parent_uid_row = await id_mapping_svc.resolveByExternal(
                        session, "CLASS", str(existing.parent_class_id)
                    )
                    neo4j.reconcileClassSubclassOf(
                        class_uid_row.unified_id,
                        parent_uid_row.unified_id if parent_uid_row else None,
                    )
                else:
                    neo4j.reconcileClassSubclassOf(class_uid_row.unified_id, None)
        except Exception as exc:  # noqa: BLE001
            _logNeo4jFailure("节点更新", existing.id, exc)

        logger.info("更新本体类 id=%d name=%s", existing.id, existing.class_name)

        # Milvus 类向量自动重同步（id 不变，先删后插幂等覆盖旧向量）
        await self._syncClassEmbeddingBestEffort(existing)

        return existing

    async def deleteClass(
        self,
        session: AsyncSession,
        id: int,
        *,
        actor: CurrentUser,
    ) -> None:
        """软删除本体类：valid_to = now()（墓碑标记），listClasses 默认不再返回。

        版本管理移除后 valid_to 退化为软删除标记。同步清理 Neo4j 节点与
        Milvus 向量（best-effort，避免图谱/向量悬空引用）。

        Phase 4.5 扩展：先 ACL 检查（object_owner 不匹配 + 非 admin → 403）。
        """
        entity = await self.getClass(session, id)
        # ACL 用端点传入的真实 CurrentUser（含 roles）——同 updateClass 越权洞修复
        self._acl.assertCanModify(
            actor,
            entity_owner=entity.object_owner,
            entity_label="ONTOLOGY_CLASS",
            entity_code=entity.class_name,
        )
        if entity.valid_to is not None:
            raise ValidationError(MSG_CLASS_ALREADY_EXPIRED.format(id=id))
        before = _entityToDict(entity)
        entity.valid_to = _utcnow()
        await session.flush()
        await _audit.record(
            session,
            entity_type="ONTOLOGY_CLASS",
            entity_id=entity.id,
            action="DELETE",
            actor=actor.userId,
            actor_departments=actor.departments,
            before=before,
        )
        await session.commit()
        # 通过 id_mapping 表查到 unified_id
        id_mapping_svc = IdMappingService()
        class_uid_row = await id_mapping_svc.resolveByExternal(
            session, "CLASS", str(id)
        )
        try:
            if class_uid_row is not None:
                neo4j.deleteNode("Class", class_uid_row.unified_id)
        except Exception as exc:  # noqa: BLE001
            _logNeo4jFailure("节点删除", id, exc)
        try:
            await _deleteMilvusVectorUnderLock("class", id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Milvus 记录删除失败 id=%d: %s", id, exc)
        logger.info("软删除本体类 id=%d（valid_to=%s）", id, entity.valid_to)

    async def restoreClass(
        self,
        session: AsyncSession,
        id: int,
        *,
        actor: CurrentUser,
    ) -> None:
        """恢复软删除类：valid_to = NULL（fix-class-tombstone-restore）。

        镜像 deleteClass 的动作流，但方向相反：
          1. ACL 守卫（owner 部门或 admin）
          2. 状态校验：已活则抛 MSG_CLASS_NOT_EXPIRED
          3. valid_to = NULL + audit("RESTORE") + commit
          4. Neo4j 节点复活（upsertClassNode 幂等：若 delete 已删则 create，
             否则覆盖更新）
          5. Milvus 向量复活（best-effort 后台同步）

        createClass / deleteClass 在 §7 不动 createClass 占名校验的前提下，
        本接口是**让被删的类重新可见**的唯一入口。
        ⚠️ **它不是「释放类名」的入口**（fix-import-tombstone-name-guard 订正）：
        恢复只是把 `valid_to` 置空 ⇒ 墓碑复活成**活类** ⇒ 该 `class_name`
        **照样被占用**（createClass 只按 class_name 判重，含活类与墓碑）
        ⇒ 真正释放类名还要「**恢复后改名**」⇒ 只写「恢复」会把用户送进第二个死胡同。
        """
        entity = await self.getClass(session, id)
        self._acl.assertCanModify(
            actor,
            entity_owner=entity.object_owner,
            entity_label="ONTOLOGY_CLASS",
            entity_code=entity.class_name,
        )
        if entity.valid_to is None:
            raise ValidationError(MSG_CLASS_NOT_EXPIRED.format(id=id))
        before = _entityToDict(entity)
        entity.valid_to = None
        await session.flush()
        await _audit.record(
            session,
            entity_type="ONTOLOGY_CLASS",
            entity_id=entity.id,
            action="RESTORE",
            actor=actor.userId,
            actor_departments=actor.departments,
            before=before,
        )
        await session.commit()
        await session.refresh(entity)

        # Neo4j 节点复活。id_mapping 行**未必存在**：该特性晚于部分老类落库，
        # 且历史回填只覆盖活类（活类 32 行 vs 全量 34 类）。缺失时补注册——
        # 否则 Neo4j 拿不到 unified_id，restore 会产出「PG 可见但图不可达」的
        # 半残类，且 updateClass 的 resolveByExternal 会抛 RuntimeError 被
        # best-effort 静默吞掉，Neo4j 属性永远不再同步。
        id_mapping_svc = IdMappingService()
        class_uid_row = await id_mapping_svc.resolveByExternal(
            session, "CLASS", str(id)
        )
        if class_uid_row is None:
            mapping = await id_mapping_svc.register(
                session,
                IdMappingCreate(
                    business_object="CLASS",
                    external_id=str(entity.id),
                ),
                pg_table="ontology_class",
                pg_id=str(entity.id),
            )
            unified_id = mapping.unified_id
        else:
            unified_id = class_uid_row.unified_id
        try:
            neo4j.upsertClassNode(
                unified_id=unified_id,
                name=entity.class_name,
                alias=entity.class_alias,
                description=entity.description,
                sourceTable=entity.source_table,
            )
            if entity.parent_class_id:
                parent_mapping = await id_mapping_svc.resolveByExternal(
                    session, "CLASS", str(entity.parent_class_id)
                )
                if parent_mapping is not None:
                    neo4j.reconcileClassSubclassOf(
                        unified_id, parent_mapping.unified_id
                    )
        except Exception as exc:  # noqa: BLE001
            _logNeo4jFailure("节点恢复", id, exc)

        # Milvus 向量复活（deleteClass 时一并清；best-effort 后台执行，
        # 与 createClass 同语义 —— 失败仅告警，不影响 CRUD 响应）
        await self._syncClassEmbeddingBestEffort(entity)

        logger.info("恢复本体类 id=%d", id)

    # =============================================================================
    # Property
    # =============================================================================

    async def createProperty(
        self,
        session: AsyncSession,
        dto: OntologyPropertyCreate,
        *,
        actor: str,
        actor_departments: str | None = None,
        sync_embedding: bool = True,
    ) -> OntologyProperty:
        """创建属性：写入 PG + Neo4j 节点 + 建立与 Class 的 HAS_PROPERTY 关系。

        ``sync_embedding=False`` 抑制**逐条**后台向量同步 —— 批量导入路径用
        （循环结束后由 ``syncMissingClassEmbeddingsBestEffort`` 整批补齐，单次
        flush）。不抑制的话 N 个属性各起一个后台任务 ⇒ N 个并发 flush 同一集合
        ⇒ 抢 Milvus 集合级 flush 令牌（出厂 0.1 qps ⇒ 每 10 秒 1 次）⇒ 有人把
        pymilvus 的 75 次重试预算耗光 ⇒ 该属性的向量同步**硬失败**
        （2026-11-17 生产事故）。
        """
        # 验证 class 存在并拿到实体，供内存关系维护
        cls = await self.getClass(session, dto.class_id)

        entity = OntologyProperty(
            class_id=dto.class_id,
            property_name=dto.property_name,
            property_alias=dto.property_alias,
            business_aliases=dto.business_aliases,
            description=dto.description,
            data_type=dto.data_type,
            is_primary_key=dto.is_primary_key,
            is_foreign_key=dto.is_foreign_key,
            ref_class_id=dto.ref_class_id,
            source_column=dto.source_column,
            unit=dto.unit,
        )
        # 维持会话内关系一致性：不 append 则本会话后续读 cls.properties 拿到陈旧空集合
        # （只写 class_id FK 不会触发 back_populates）。长事务/批量导入会因此漏读新属性。
        cls.properties.append(entity)
        session.add(entity)
        await session.flush()
        await _audit.record(
            session,
            entity_type="ONTOLOGY_PROPERTY",
            entity_id=entity.id,
            action="CREATE",
            actor=actor,
            actor_departments=actor_departments,
            after=_entityToDict(entity),
        )
        await session.commit()
        await session.refresh(entity)

        # 注册 unified_id → id_mapping 表
        id_mapping_svc = IdMappingService()
        mapping = await id_mapping_svc.register(
            session,
            IdMappingCreate(
                business_object="PROPERTY",
                external_id=str(entity.id),
            ),
            pg_table="ontology_property",
            pg_id=str(entity.id),
        )
        unified_id = mapping.unified_id

        # 宿主类的 unified_id
        class_mapping = await id_mapping_svc.resolveByExternal(
            session, "CLASS", str(dto.class_id)
        )

        try:
            neo4j.upsertPropertyNode(
                unified_id=unified_id,
                name=entity.property_name,
                alias=entity.property_alias,
                dataType=entity.data_type,
                sourceColumn=entity.source_column,
                isPrimaryKey=entity.is_primary_key,
                isForeignKey=entity.is_foreign_key,
            )
            if class_mapping is not None:
                neo4j.linkClassHasProperty(class_mapping.unified_id, unified_id)
            if entity.ref_class_id:
                ref_mapping = await id_mapping_svc.resolveByExternal(
                    session, "CLASS", str(entity.ref_class_id)
                )
                if ref_mapping is not None:
                    neo4j.linkPropertyReferences(unified_id, ref_mapping.unified_id)
        except Exception as exc:  # noqa: BLE001
            _logNeo4jFailure("节点/关系创建", entity.id, exc)

        # 属性向量自动同步（best-effort，后台执行）：createProperty 此前漏调，
        # 导致属性语义召回永远找不到新建属性（必须等 syncMissingClassEmbeddings 兜底）。
        # 现在与 createClass / updateProperty 同款，后台异步落 Milvus。
        # 批量导入路径传 sync_embedding=False 抑制（改由导入后整批补齐）。
        if sync_embedding:
            await self._syncPropertyEmbeddingBestEffort(entity)

        logger.info("创建本体属性 id=%d name=%s", entity.id, entity.property_name)
        return entity

    async def getProperty(self, session: AsyncSession, id: int) -> OntologyProperty:
        row = await session.get(OntologyProperty, id)
        if row is None:
            raise NotFoundError(MSG_ONTOLOGY_PROPERTY_NOT_FOUND.format(id=id))
        return row

    async def listPropertiesByClass(
        self, session: AsyncSession, classId: int
    ) -> list[OntologyProperty]:
        result = await session.execute(
            select(OntologyProperty)
            .where(OntologyProperty.class_id == classId)
            .order_by(OntologyProperty.property_name)
        )
        return list(result.scalars().all())

    async def listAllProperties(
        self, session: AsyncSession
    ) -> list[OntologyProperty]:
        """跨类列出全部本体属性（本体属性管理页专用）。"""
        result = await session.execute(
            select(OntologyProperty)
            .order_by(OntologyProperty.class_id, OntologyProperty.property_name)
        )
        return list(result.scalars().all())

    async def updateProperty(
        self,
        session: AsyncSession,
        id: int,
        dto: OntologyPropertyUpdate,
        *,
        actor: str,
        actor_departments: str | None = None,
    ) -> OntologyProperty:
        # V1.5 INT-02：**旧写入口不得绕行草稿** —— 该属性已有未发布草稿时，
        # 直写被拒（409）⇒ 草稿流程与直写入口不会同时改同一个生效对象。
        await assertNoOpenDraft(session, kind=KIND_PROPERTY, targetId=id)
        entity = await self.getProperty(session, id)
        before = _entityToDict(entity)
        updates = dto.model_dump(exclude_unset=True)
        for key, value in updates.items():
            setattr(entity, key, value)
        await session.flush()
        await _audit.record(
            session,
            entity_type="ONTOLOGY_PROPERTY",
            entity_id=entity.id,
            action="UPDATE",
            actor=actor,
            actor_departments=actor_departments,
            before=before,
            after=_entityToDict(entity),
        )
        await session.commit()
        await session.refresh(entity)

        # Neo4j 节点属性 + 关系同步（best-effort）
        id_mapping_svc = IdMappingService()
        prop_uid_row = await id_mapping_svc.resolveByExternal(
            session, "PROPERTY", str(entity.id)
        )
        class_uid_row = await id_mapping_svc.resolveByExternal(
            session, "CLASS", str(entity.class_id)
        )
        if prop_uid_row is not None and class_uid_row is not None:
            try:
                neo4j.upsertPropertyNode(
                    unified_id=prop_uid_row.unified_id,
                    name=entity.property_name,
                    alias=entity.property_alias,
                    dataType=entity.data_type,
                    sourceColumn=entity.source_column,
                    isPrimaryKey=entity.is_primary_key,
                    isForeignKey=entity.is_foreign_key,
                )
                # 幂等 MERGE，自愈 create 阶段若中断而缺失的 HAS_PROPERTY 边
                neo4j.linkClassHasProperty(class_uid_row.unified_id, prop_uid_row.unified_id)
                # 外键/引用类变化时重建 REFERENCES；目标以 is_foreign_key 为准，
                # 避免 is_foreign_key=False 时仍残留 REFERENCES 边
                if "is_foreign_key" in updates or "ref_class_id" in updates:
                    target = entity.ref_class_id if entity.is_foreign_key else None
                    if target is not None:
                        ref_class_uid_row = await id_mapping_svc.resolveByExternal(
                            session, "CLASS", str(target)
                        )
                        if ref_class_uid_row is not None:
                            neo4j.reconcilePropertyReferences(
                                prop_uid_row.unified_id, ref_class_uid_row.unified_id
                            )
                    else:
                        neo4j.reconcilePropertyReferences(prop_uid_row.unified_id, None)
            except Exception as exc:  # noqa: BLE001
                _logNeo4jFailure("更新", id, exc)

        logger.info("更新本体属性 id=%d", id)

        # 属性向量自动重同步（best-effort，后台执行）：description/business_aliases
        # 是 _propertyEmbeddingText 的组成部分，不重刷则语义检索永远拿到旧含义
        # （2026-09-18 报障：编辑属性描述后「没办法生成向量信息」）。
        await self._syncPropertyEmbeddingBestEffort(entity)

        return entity

    async def deleteProperty(
        self,
        session: AsyncSession,
        id: int,
        *,
        actor: str,
        actor_departments: str | None = None,
    ) -> None:
        entity = await self.getProperty(session, id)
        before = _entityToDict(entity)
        await session.flush()
        await _audit.record(
            session,
            entity_type="ONTOLOGY_PROPERTY",
            entity_id=entity.id,
            action="DELETE",
            actor=actor,
            actor_departments=actor_departments,
            before=before,
        )
        await session.delete(entity)
        await session.commit()
        id_mapping_svc = IdMappingService()
        prop_uid_row = await id_mapping_svc.resolveByExternal(
            session, "PROPERTY", str(id)
        )
        try:
            if prop_uid_row is not None:
                neo4j.deleteNode("Property", prop_uid_row.unified_id)
        except Exception as exc:  # noqa: BLE001
            _logNeo4jFailure("节点删除", id, exc)
        try:
            await _deleteMilvusVectorUnderLock("property", id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Milvus 记录删除失败 id=%d: %s", id, exc)
        logger.info("删除本体属性 id=%d", id)

    # =============================================================================
    # Metric
    # =============================================================================

    async def createMetric(
        self,
        session: AsyncSession,
        dto: OntologyMetricCreate,
        *,
        actor: str,
        actor_departments: str | None = None,
    ) -> OntologyMetric:
        """创建指标：写入 PG + Neo4j 节点 + DERIVED_FROM 关系。"""
        if dto.target_class_id:
            await self.getClass(session, dto.target_class_id)

        # P4a：占位符 ⇔ time_column 一致性（写入校验，spec §5.4）。
        _assertTimeScopePlaceholderConsistency(
            formula=dto.formula, timeColumn=dto.time_column
        )

        entity = OntologyMetric(
            metric_name=dto.metric_name,
            metric_alias=dto.metric_alias,
            formula=dto.formula,
            agg_function=dto.agg_function,
            target_class_id=dto.target_class_id,
            dimension_defaults=dto.dimension_defaults,
            created_by=dto.created_by,
            # ── P1 指标技术形态（显式列清单：漏写 ⇒ DB 里是 NULL，
            #    对账 / 契约注入 / 发布闸门读到的全是空值）──────────────
            metric_type=dto.metric_type.value,
            numerator_measure=(
                dto.numerator_measure.model_dump() if dto.numerator_measure else None
            ),
            denominator_measure=(
                dto.denominator_measure.model_dump()
                if dto.denominator_measure
                else None
            ),
            aggregation_order=(
                dto.aggregation_order.value if dto.aggregation_order else None
            ),
            grain_keys=dto.grain_keys,
            filter_expression=dto.filter_expression,
            status=dto.status.value,
            owner=dto.owner,
            execution_source=(
                dto.execution_source.value if dto.execution_source else None
            ),
            # P3 时间粒度（0143）：显式列清单，漏写 ⇒ DB NULL ⇒ 对账/契约读到空值
            time_grain=dto.time_grain,
            time_column=dto.time_column,
        )
        # P1 发布闸门：创建即 PUBLISHED 也要过闸（不通过 ⇒ 409，且不入库）
        if dto.status == MetricStatus.PUBLISHED:
            await enforceMetricPublishGate(session, entity)
        session.add(entity)
        await session.flush()
        await _audit.record(
            session,
            entity_type="ONTOLOGY_METRIC",
            entity_id=entity.id,
            action="CREATE",
            actor=actor,
            actor_departments=actor_departments,
            after=_entityToDict(entity),
        )
        await session.commit()
        await session.refresh(entity)

        # 注册 unified_id → id_mapping 表
        id_mapping_svc = IdMappingService()
        mapping = await id_mapping_svc.register(
            session,
            IdMappingCreate(
                business_object="METRIC",
                external_id=str(entity.id),
            ),
            pg_table="ontology_metric",
            pg_id=str(entity.id),
        )
        unified_id = mapping.unified_id

        try:
            neo4j.upsertMetricNode(
                unified_id=unified_id,
                name=entity.metric_name,
                alias=entity.metric_alias,
                formula=entity.formula,
                aggFunction=entity.agg_function,
            )
            if entity.target_class_id:
                target_mapping = await id_mapping_svc.resolveByExternal(
                    session, "CLASS", str(entity.target_class_id)
                )
                if target_mapping is not None:
                    neo4j.linkMetricDerivedFrom(unified_id, target_mapping.unified_id)
        except Exception as exc:  # noqa: BLE001
            _logNeo4jFailure("节点/关系创建", entity.id, exc)

        # 指标向量自动同步（best-effort，后台执行）：与 createClass / createProperty 同款。
        # 此前漏调导致指标语义召回永远找不到新指标（公式文本是模型识别「占比」等
        # 派生指标形态的关键信号），只能靠 syncMissingClassEmbeddings 兜底。
        await self._syncMetricEmbeddingBestEffort(entity)

        logger.info("创建本体指标 id=%d name=%s", entity.id, entity.metric_name)
        return entity

    async def getMetric(self, session: AsyncSession, id: int) -> OntologyMetric:
        row = await session.get(OntologyMetric, id)
        if row is None:
            raise NotFoundError(MSG_ONTOLOGY_METRIC_NOT_FOUND.format(id=id))
        return row

    async def listMetrics(self, session: AsyncSession) -> list[OntologyMetric]:
        result = await session.execute(
            select(OntologyMetric)
            .options(selectinload(OntologyMetric.target_class))
            .order_by(OntologyMetric.metric_name)
        )
        return list(result.scalars().all())

    async def updateMetric(
        self,
        session: AsyncSession,
        id: int,
        dto: OntologyMetricUpdate,
        *,
        actor: str,
        actor_departments: str | None = None,
    ) -> OntologyMetric:
        entity = await self.getMetric(session, id)
        before = _entityToDict(entity)
        updates = dto.model_dump(exclude_unset=True)
        # status 是 NOT NULL 列；显式 null 必须是受治理的 4xx，不能落到 NOT NULL 500。
        # 前端清空表单用「不改」，不想改状态应省略该字段。
        if "status" in updates and updates["status"] is None:
            raise ValidationError(MSG_KPI_METRIC_STATUS_NULL)
        # 目标状态（枚举成员，归一前取）—— 发布闸门据此判断是否要过闸
        targetStatus = updates.get("status")
        # 枚举列归一为字符串：model_dump(python 模式) 返回枚举成员而非 .value
        for key in ("metric_type", "aggregation_order", "status", "execution_source"):
            value = updates.get(key)
            if value is not None and hasattr(value, "value"):
                updates[key] = value.value
        # P5 状态流转矩阵：非法流转在写库 / 审计 / 图谱同步之前拒绝（409，零副作用）。
        # 指标退回 DRAFT 仅当没有已发布 KPI 挂靠 —— 否则已发布 KPI 会指向草稿口径。
        if targetStatus is not None:
            publishedKpiCount = int(
                (
                    await session.execute(
                        select(func.count(KpiCatalog.id)).where(
                            KpiCatalog.metric_id == entity.id,
                            KpiCatalog.status == "PUBLISHED",
                        )
                    )
                ).scalar_one()
            )
            assertMetricTransition(
                entity.status,
                updates["status"],  # 已归一化的字符串（兼容 plain str DTO）
                publishedKpiCount=publishedKpiCount,
            )
        # P4a：合并后的 formula/time_column 一致性（partial update 用原值补位）。
        _assertTimeScopePlaceholderConsistency(
            formula=updates.get("formula", entity.formula),
            timeColumn=updates.get("time_column", entity.time_column),
        )
        # P1 发布闸门：**先过闸再落属性** —— 闸门失败时实体保持原样
        #（不留下「内存已改、库里没改」的脏状态），且按**新值**判定。
        if targetStatus == MetricStatus.PUBLISHED:
            await enforceMetricPublishGate(
                session, entity, technique=_mergedTechnique(entity, updates)
            )
        for key, value in updates.items():
            setattr(entity, key, value)
        await session.flush()
        await _audit.record(
            session,
            entity_type="ONTOLOGY_METRIC",
            entity_id=entity.id,
            action="UPDATE",
            actor=actor,
            actor_departments=actor_departments,
            before=before,
            after=_entityToDict(entity),
        )
        await session.commit()
        await session.refresh(entity)

        # Neo4j 节点属性 + 关系同步（best-effort）
        id_mapping_svc = IdMappingService()
        metric_uid_row = await id_mapping_svc.resolveByExternal(
            session, "METRIC", str(entity.id)
        )
        if metric_uid_row is not None:
            try:
                neo4j.upsertMetricNode(
                    unified_id=metric_uid_row.unified_id,
                    name=entity.metric_name,
                    alias=entity.metric_alias,
                    formula=entity.formula,
                    aggFunction=entity.agg_function,
                )
                # 目标类变化时重建 DERIVED_FROM 关系
                if "target_class_id" in updates and entity.target_class_id is not None:
                    target_uid_row = await id_mapping_svc.resolveByExternal(
                        session, "CLASS", str(entity.target_class_id)
                    )
                    if target_uid_row is not None:
                        neo4j.reconcileMetricDerivedFrom(
                            metric_uid_row.unified_id, target_uid_row.unified_id
                        )
            except Exception as exc:  # noqa: BLE001
                _logNeo4jFailure("更新", id, exc)

        # 指标向量自动重同步（best-effort，后台执行）：formula / agg_function 变化
        # 不重刷则语义检索永远拿到旧公式形态（与 updateProperty 同款）。
        await self._syncMetricEmbeddingBestEffort(entity)

        logger.info("更新本体指标 id=%d", id)
        return entity

    async def deleteMetric(
        self,
        session: AsyncSession,
        id: int,
        *,
        actor: str,
        actor_departments: str | None = None,
    ) -> None:
        entity = await self.getMetric(session, id)
        before = _entityToDict(entity)
        await session.flush()
        await _audit.record(
            session,
            entity_type="ONTOLOGY_METRIC",
            entity_id=entity.id,
            action="DELETE",
            actor=actor,
            actor_departments=actor_departments,
            before=before,
        )
        await session.delete(entity)
        await session.commit()
        id_mapping_svc = IdMappingService()
        metric_uid_row = await id_mapping_svc.resolveByExternal(
            session, "METRIC", str(id)
        )
        try:
            if metric_uid_row is not None:
                neo4j.deleteNode("Metric", metric_uid_row.unified_id)
        except Exception as exc:  # noqa: BLE001
            _logNeo4jFailure("节点删除", id, exc)
        try:
            await _deleteMilvusVectorUnderLock("metric", id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Milvus 记录删除失败 id=%d: %s", id, exc)
        logger.info("删除本体指标 id=%d", id)

    # =============================================================================
    # Join（关联关系目录）
    # =============================================================================

    async def listJoins(self, session: AsyncSession) -> list[OntologyJoin]:
        """列出全部 join 边（按 id 升序，供 NL2SQL 渲染 + 前端目录页）。"""
        result = await session.execute(
            select(OntologyJoin).order_by(OntologyJoin.id)
        )
        return list(result.scalars().all())

    async def createJoin(
        self,
        session: AsyncSession,
        dto: OntologyJoinCreate,
        *,
        actor: str,
        actor_departments: str | None = None,
    ) -> OntologyJoin:
        """创建 join 边：校验两端类存在、列数一致、去重后写入 PG。

        除 NL2SQL 消费外，同步 (:Class)-[:JOIN]->(:Class) 图边（Phase 5.6 关联入图；
        best-effort，Neo4j 不可达不阻断 PG，图边留待 backfill 补）。
        """
        # 两端类存在性：复用 getClass，缺失抛 NotFoundError（404）
        await self.getClass(session, dto.source_class_id)
        await self.getClass(session, dto.target_class_id)
        if len(dto.source_columns) != len(dto.target_columns):
            raise ValidationError(MSG_ONTOLOGY_JOIN_COLUMN_COUNT_MISMATCH)

        joinKey = makeJoinKey(
            dto.source_class_id, dto.source_columns,
            dto.target_class_id, dto.target_columns,
        )
        existing = await session.execute(
            select(OntologyJoin).where(OntologyJoin.join_key == joinKey)
        )
        if existing.scalar_one_or_none() is not None:
            raise ValidationError(MSG_ONTOLOGY_JOIN_DUP)

        entity = OntologyJoin(
            source_class_id=dto.source_class_id,
            source_columns=dto.source_columns,
            target_class_id=dto.target_class_id,
            target_columns=dto.target_columns,
            join_type=dto.join_type,
            relation_type=dto.relation_type,
            description=dto.description,
            join_key=joinKey,
        )
        session.add(entity)
        await session.flush()
        await _audit.record(
            session,
            entity_type="ONTOLOGY_JOIN",
            entity_id=entity.id,
            action="CREATE",
            actor=actor,
            actor_departments=actor_departments,
            after=_entityToDict(entity),
        )
        await session.commit()
        await session.refresh(entity)
        try:
            id_mapping_svc = IdMappingService()
            src_uid = await id_mapping_svc.resolveByExternal(
                session, "CLASS", str(entity.source_class_id)
            )
            tgt_uid = await id_mapping_svc.resolveByExternal(
                session, "CLASS", str(entity.target_class_id)
            )
            if src_uid and tgt_uid:
                neo4j.linkClassJoin(src_uid.unified_id, tgt_uid.unified_id)
        except Exception as exc:  # noqa: BLE001
            _logNeo4jFailure("关联入图", entity.id, exc)
        logger.info(
            "创建关联关系 id=%d %d->%d type=%s",
            entity.id, entity.source_class_id, entity.target_class_id, entity.join_type,
        )
        return entity

    async def updateJoin(
        self,
        session: AsyncSession,
        id: int,
        dto: OntologyJoinUpdate,
        *,
        actor: str,
        actor_departments: str | None = None,
    ) -> OntologyJoin:
        """更新 join 边：仅允许更新 join_type / relation_type / description（join_key 不可变）。"""
        entity = await session.get(OntologyJoin, id)
        if entity is None:
            raise NotFoundError(MSG_ONTOLOGY_JOIN_NOT_FOUND.format(id=id))
        before = _entityToDict(entity)
        updates = dto.model_dump(exclude_unset=True)
        for key, value in updates.items():
            setattr(entity, key, value)
        await session.flush()
        await _audit.record(
            session,
            entity_type="ONTOLOGY_JOIN",
            entity_id=entity.id,
            action="UPDATE",
            actor=actor,
            actor_departments=actor_departments,
            before=before,
            after=_entityToDict(entity),
        )
        await session.commit()
        await session.refresh(entity)
        # 幂等 MERGE 自愈：updateJoin 不改端点，但保证 JOIN 边存在
        try:
            id_mapping_svc = IdMappingService()
            src_uid = await id_mapping_svc.resolveByExternal(
                session, "CLASS", str(entity.source_class_id)
            )
            tgt_uid = await id_mapping_svc.resolveByExternal(
                session, "CLASS", str(entity.target_class_id)
            )
            if src_uid and tgt_uid:
                neo4j.linkClassJoin(src_uid.unified_id, tgt_uid.unified_id)
        except Exception as exc:  # noqa: BLE001
            _logNeo4jFailure("关联入图", entity.id, exc)
        logger.info("更新关联关系 id=%d", id)
        return entity

    async def deleteJoin(
        self,
        session: AsyncSession,
        id: int,
        *,
        actor: str,
        actor_departments: str | None = None,
    ) -> None:
        """删除 join 边，并同步删除 (:Class)-[:JOIN]->(:Class) 图边。"""
        entity = await session.get(OntologyJoin, id)
        if entity is None:
            raise NotFoundError(MSG_ONTOLOGY_JOIN_NOT_FOUND.format(id=id))
        before = _entityToDict(entity)
        await session.flush()
        await _audit.record(
            session,
            entity_type="ONTOLOGY_JOIN",
            entity_id=entity.id,
            action="DELETE",
            actor=actor,
            actor_departments=actor_departments,
            before=before,
        )
        await session.delete(entity)
        await session.commit()
        try:
            id_mapping_svc = IdMappingService()
            src_uid = await id_mapping_svc.resolveByExternal(
                session, "CLASS", str(entity.source_class_id)
            )
            tgt_uid = await id_mapping_svc.resolveByExternal(
                session, "CLASS", str(entity.target_class_id)
            )
            if src_uid and tgt_uid:
                neo4j.deleteClassJoin(src_uid.unified_id, tgt_uid.unified_id)
        except Exception as exc:  # noqa: BLE001
            _logNeo4jFailure("删除关联图边", id, exc)
        logger.info("删除关联关系 id=%d", id)

    # =============================================================================
    # Semantic Relation（类 × 类语义关系，ontology_relation）
    # =============================================================================

    async def listRelations(self, session: AsyncSession) -> list[OntologyRelation]:
        """列出全部类级语义关系（按 id 升序，供前端语义关系 Tab）。"""
        result = await session.execute(
            select(OntologyRelation).order_by(OntologyRelation.id)
        )
        return list(result.scalars().all())

    async def createRelation(
        self,
        session: AsyncSession,
        dto: OntologyRelationCreate,
        *,
        actor: str,
        actor_departments: str | None = None,
    ) -> OntologyRelation:
        """创建类级语义关系：类型词表校验、两端类存在、非自环、三元组去重后写 PG。

        PG 为 SSOT（+ audit）；同步 (:Class)-[:{relation_type}]->(:Class) 图边，
        best-effort（Neo4j 不可达不阻断 PG）。
        """
        if dto.relation_type not in _CLASS_RELATION_VALUES:
            raise ValidationError(
                MSG_ONTOLOGY_RELATION_INVALID_TYPE.format(relationType=dto.relation_type)
            )
        # 两端类存在性：复用 getClass，缺失抛 NotFoundError（404）
        sourceClass = await self.getClass(session, dto.source_class_id)
        targetClass = await self.getClass(session, dto.target_class_id)
        if dto.source_class_id == dto.target_class_id:
            raise ValidationError(MSG_ONTOLOGY_RELATION_SELF)
        # V1.5.2 INT-02：**旧写入口不得绕行草稿**（同三元组已有未发布草稿 ⇒ 409）。
        from app.services.knowledge.draft_change_service import (
            assertNoOpenSemanticRelationDraft,
        )

        relationTypeValue = (
            dto.relation_type.value
            if hasattr(dto.relation_type, "value")
            else str(dto.relation_type)
        )
        await assertNoOpenSemanticRelationDraft(
            session,
            sourceClassName=sourceClass.class_name,
            targetClassName=targetClass.class_name,
            relationType=relationTypeValue,
        )

        existing = await session.execute(
            select(OntologyRelation).where(
                OntologyRelation.source_class_id == dto.source_class_id,
                OntologyRelation.target_class_id == dto.target_class_id,
                OntologyRelation.relation_type == dto.relation_type,
            )
        )
        if existing.scalar_one_or_none() is not None:
            raise ValidationError(MSG_ONTOLOGY_RELATION_DUP)

        entity = OntologyRelation(
            source_class_id=dto.source_class_id,
            target_class_id=dto.target_class_id,
            relation_type=dto.relation_type,
            description=dto.description,
        )
        session.add(entity)
        await session.flush()
        await _audit.record(
            session,
            entity_type="ONTOLOGY_RELATION",
            entity_id=entity.id,
            action="CREATE",
            actor=actor,
            actor_departments=actor_departments,
            after=_entityToDict(entity),
        )
        await session.commit()
        await session.refresh(entity)
        try:
            id_mapping_svc = IdMappingService()
            src_uid = await id_mapping_svc.resolveByExternal(
                session, "CLASS", str(entity.source_class_id)
            )
            tgt_uid = await id_mapping_svc.resolveByExternal(
                session, "CLASS", str(entity.target_class_id)
            )
            if src_uid and tgt_uid:
                neo4j.linkClassRelation(
                    src_uid.unified_id, tgt_uid.unified_id, entity.relation_type
                )
        except Exception as exc:  # noqa: BLE001
            _logNeo4jFailure("语义关系入图", entity.id, exc)
        logger.info(
            "创建语义关系 id=%d %d-[%s]->%d",
            entity.id, entity.source_class_id, entity.relation_type, entity.target_class_id,
        )
        return entity

    async def deleteRelation(
        self,
        session: AsyncSession,
        id: int,
        *,
        actor: str,
        actor_departments: str | None = None,
    ) -> None:
        """删除类级语义关系，并同步删除 (:Class)-[:relType]->(:Class) 图边。"""
        entity = await session.get(OntologyRelation, id)
        if entity is None:
            raise NotFoundError(MSG_ONTOLOGY_RELATION_NOT_FOUND.format(id=id))
        # V1.5.2 INT-02：**旧写入口不得绕行草稿**（该语义关系有未发布草稿 ⇒ 409）。
        await assertNoOpenDraft(session, kind=KIND_SEMANTIC_RELATION, targetId=id)
        relType = entity.relation_type
        before = _entityToDict(entity)
        await session.flush()
        await _audit.record(
            session,
            entity_type="ONTOLOGY_RELATION",
            entity_id=entity.id,
            action="DELETE",
            actor=actor,
            actor_departments=actor_departments,
            before=before,
        )
        await session.delete(entity)
        await session.commit()
        try:
            id_mapping_svc = IdMappingService()
            src_uid = await id_mapping_svc.resolveByExternal(
                session, "CLASS", str(entity.source_class_id)
            )
            tgt_uid = await id_mapping_svc.resolveByExternal(
                session, "CLASS", str(entity.target_class_id)
            )
            if src_uid and tgt_uid:
                neo4j.deleteClassRelation(src_uid.unified_id, tgt_uid.unified_id, relType)
        except Exception as exc:  # noqa: BLE001
            _logNeo4jFailure("删除语义关系图边", id, exc)
        logger.info("删除语义关系 id=%d", id)

    async def backfillRelations(
        self,
        session: AsyncSession,
        *,
        actor: str,
        actor_departments: str | None = None,
    ) -> dict[str, int]:
        """一键补关系（幂等修复，供「语义关系」Tab 按钮 + 迁移式调用）：

        ① 把全部 ontology_join 同步为 (:Class)-[:JOIN]->(:Class) 边（幂等 MERGE）；
        ② 对 is_foreign_key=True 且 ref_class_id IS NULL 的属性，按 SAGE_X3_REFERENCE_MAP
           用 source_column 反解目标类（source_table 去 schema 前缀后精确匹配），
           落 ref_class_id + (:Property)-[:REFERENCES]->(:Class) 边。

        actor 归属：② 每次真正补全 ref_class_id 都会写一条 ONTOLOGY_PROPERTY UPDATE
        审计（before/after），落库谁在何时触发、改了哪些外键引用 —— 批量修复也应可追溯。
        ① 只镜像 join 到 Neo4j（无 PG 变更），不另记审计。

        返回不可变计数 dict {"synced_joins": n, "backfilled_references": n}。
        n 语义：synced_joins = 本次参与同步的 join 行数（幂等，行在即在）；
        backfilled_references = 本次新补的引用数（二次调用为 0，因 ref 已设）。
        Neo4j 不可达不阻断 PG（仅图边缺失，计数如实返回）。
        """
        # ① join 全量入图
        id_mapping_svc = IdMappingService()
        synced = 0
        joins = await self.listJoins(session)
        for join in joins:
            try:
                src_uid = await id_mapping_svc.resolveByExternal(
                    session, "CLASS", str(join.source_class_id)
                )
                tgt_uid = await id_mapping_svc.resolveByExternal(
                    session, "CLASS", str(join.target_class_id)
                )
                if src_uid and tgt_uid:
                    neo4j.linkClassJoin(src_uid.unified_id, tgt_uid.unified_id)
                    synced += 1
            except Exception as exc:  # noqa: BLE001
                _logNeo4jFailure("join 入图", join.id, exc)

        # ② 补 ref_class_id：仅处理仍缺目标的外键属性
        missing = (
            await session.execute(
                select(OntologyProperty).where(
                    OntologyProperty.is_foreign_key.is_(True),
                    OntologyProperty.ref_class_id.is_(None),
                )
            )
        ).scalars().all()
        if not missing:
            await session.commit()
            return {"synced_joins": synced, "backfilled_references": 0}

        # 类级索引：仅未软删除类（valid_to IS NULL），source_table 去「schema.」前缀后小写
        # → 类 id 列表（首个为确定目标）。排除墓碑（deleteClass 软删）：否则 ref_class_id
        # 可能指向已删类，或「活类 + 墓碑同表」重导入时误选墓碑（与 listClasses 默认一致）。
        classByTable: dict[str, list[int]] = {}
        classes = (
            await session.execute(
                select(OntologyClass).where(OntologyClass.valid_to.is_(None))
            )
        ).scalars().all()
        for cls in classes:
            if not cls.source_table:
                continue
            key = cls.source_table.rsplit(".", 1)[-1].lower()
            classByTable.setdefault(key, []).append(cls.id)

        backfilled = 0
        for prop in missing:
            if not prop.source_column:
                continue
            ref = SAGE_X3_REFERENCE_MAP.get(prop.source_column.upper())
            if ref is None:
                continue
            targetTable, _targetKey = ref
            candidates = classByTable.get(targetTable.lower())
            if not candidates:
                continue
            targetClassId = candidates[0]
            if prop.ref_class_id == targetClassId:
                continue
            before = _entityToDict(prop)
            prop.ref_class_id = targetClassId
            backfilled += 1
            await _audit.record(
                session,
                entity_type="ONTOLOGY_PROPERTY",
                entity_id=prop.id,
                action="UPDATE",
                actor=actor,
                actor_departments=actor_departments,
                before=before,
                after=_entityToDict(prop),
            )
            try:
                prop_uid_row = await id_mapping_svc.resolveByExternal(
                    session, "PROPERTY", str(prop.id)
                )
                target_uid_row = await id_mapping_svc.resolveByExternal(
                    session, "CLASS", str(targetClassId)
                )
                if prop_uid_row and target_uid_row:
                    neo4j.linkPropertyReferences(prop_uid_row.unified_id, target_uid_row.unified_id)
            except Exception as exc:  # noqa: BLE001
                _logNeo4jFailure("REFERENCES 边补建", prop.id, exc)

        if backfilled:
            await session.commit()
        logger.info(
            "一键补关系：syncedJoins=%d backfilledReferences=%d", synced, backfilled
        )
        return {"synced_joins": synced, "backfilled_references": backfilled}

    # =============================================================================
    # Semantic Search (Milvus)
    # =============================================================================

    async def searchByKeyword(
        self,
        query: str,
        *,
        topK: int = 5,
        typeFilter: str | None = None,
        registryFilter: RegistryFilter | None = None,
        classOntologyIds: Sequence[int] | None = None,
    ) -> list[OntologySearchResult]:
        """端到端语义检索：文本 -> embedding -> Milvus 近邻搜索。

        相比 searchByEmbedding（需调用方预生成向量），此方法封装了 embedding 生成，
        供 API 层直接以关键词调用。embedding 生成失败抛 LlmClientError，
        Milvus 检索失败抛 MilvusError（均为领域异常，由全局处理器转 4xx）。

        P3a：检索经**语义注册表 RAG 闸门**（读 v1 还是读带治理维度的 v2、
        要不要带过滤维度，由闸门按开关决定）。开关关 ⇒ 与今天逐字节一致。

        Args:
            query: 自然语言关键词。
            topK: 返回条数。
            typeFilter: 可选，限定类型（class/property/metric）。
            registryFilter: 可选，治理维度过滤（``None`` = 不收窄）。
            classOntologyIds: 可选，**本体类 id 作用域**（Gap A）：只保留这些
                本体类的向量。``None`` = 不限；空集 = deny-all（恒空）。
                **只作用于 class 集合**。
        """
        embedding = await self._ensureEmbedding().generateEmbedding(
            query, purpose="ontology_semantic_search"
        )
        try:
            result = await asyncio.to_thread(
                _searchRegistryEmbeddings, embedding, topK, typeFilter, registryFilter,
                classOntologyIds,
            )
        except (MilvusException, OSError, ValueError, TypeError) as exc:
            raise MilvusError(MSG_VECTOR_SEARCH_FAILED, detail=str(exc)) from exc
        hits = result.hits

        # L2 距离 -> [0,1] 相似度（口径单源：services/vector_similarity.py）
        return [
            OntologySearchResult(
                id=h["ontology_id"],
                type=h["type"],
                name=h["name"],
                alias=h.get("alias") or None,
                description=h.get("description") or None,
                score=distanceToSimilarity(h["distance"]),
            )
            for h in hits
        ]

    def searchByEmbedding(
        self,
        queryEmbedding: list[float],
        topK: int = 5,
        typeFilter: str | None = None,
        registryFilter: RegistryFilter | None = None,
    ) -> list[dict[str, Any]]:
        """向量相似度搜索（embedding 由调用方通过 LLM 生成）。

        P3a：经语义注册表 RAG 闸门（开关关 ⇒ 与今天逐字节一致）。
        """
        return searchRegistryEmbeddings(
            queryEmbedding, topK, typeFilter, registryFilter
        ).hits

    def syncEmbedding(
        self,
        ontologyId: int,
        type: str,
        name: str,
        alias: str | None,
        description: str | None,
        embedding: list[float],
    ) -> None:
        """同步单条 embedding 到 Milvus（新建或覆盖）。

        **写路径是「先删后插」的两步，各带一次 flush**（Milvus 的 flush 是
        **集合级**的 ⇒ 两次 flush = 同一集合 2 个令牌）。这是**刻意的**，不要
        「优化」成一次 flush：

        - Milvus 不保证「同一次 flush 里 delete 与 insert 的先后」⇒ 合并成一次
          flush 时，先落地的 delete 表达式（``ontology_id == X``）有可能把
          **同一次 flush 里新插入的那一行**一起删掉 ⇒ 向量静默消失（比现在
          更难查）。
        - 本地 Milvus（19530）是**生产数据面**，禁写测试 ⇒ 这种顺序语义无法在
          本仓库实测验证 ⇒ 不做无法验证的语义改动。

        真正让这条路径在配额下**不失败**的是「同集合写入串行化」
        （``syncEmbeddingAsync`` 取集合级写入锁）：服务端限流是**拒绝**不是排队
        ⇒ 并发写者互相抢令牌 ⇒ 有人把 pymilvus 的 75 次重试预算耗光 ⇒ 硬失败
        （2026-11-17 生产事故）。串行化后同一时刻只有一个 flush 在飞 ⇒ 令牌不会
        被兄弟请求抢走 ⇒ 重试必然在预算内拿到令牌。

        本方法**不负责并发串行化**（它是同步函数，拿不到 async 锁）⇒ 调用方
        走 ``syncEmbeddingAsync``（取集合级写入锁）或自行保证不并发。
        """
        try:
            milvus.deleteByOntologyIdDual(ontologyId, type)
            milvus.insertEmbeddingsDual([{
                "ontology_id": ontologyId,
                "type": type,
                "name": name,
                "alias": alias,
                "description": description,
                "embedding": embedding,
            }])
            logger.info("Milvus embedding 已同步 id=%d type=%s", ontologyId, type)
        except Exception as exc:  # noqa: BLE001
            logger.error("Milvus embedding 同步失败 id=%d: %s", ontologyId, exc)
            raise OntologyError(MSG_VECTOR_SYNC_FAILED.format(exc=exc)) from exc

    async def syncEmbeddingAsync(
        self,
        ontologyId: int,
        type: str,
        name: str,
        alias: str | None,
        description: str | None,
        embedding: list[float],
    ) -> None:
        """同步单条 embedding 到 Milvus（**集合级串行化** + 移出事件循环）。

        为什么必须有这把锁：Milvus 的 flush 令牌桶是**每集合**的
        （0.1 qps ⇒ 每 10 秒 1 次），而服务端限流是**拒绝**不是排队 ⇒ N 个并发
        写者各自重试、互相抢令牌 ⇒ 必然有人把 75 次重试预算耗光 ⇒ 硬失败。
        客户端把同集合的写入串起来 ⇒ 任一时刻只有一个 flush 在飞 ⇒ 令牌不会被
        兄弟请求抢走 ⇒ 最终必成功。

        Milvus 是同步 SDK ⇒ ``asyncio.to_thread`` 移出事件循环（否则一次写入
        会堵住该 worker 上的所有其它请求）。

        等锁有上限（``milvus_write_lock.WRITE_LOCK_TIMEOUT_SECONDS``）⇒ 排队过久
        时转成 ``OntologyError``（业务错误、可重试 / 可由对账补齐），**不让请求
        无限挂起**。
        """
        collection = embeddingCollectionForType(type)
        try:
            async with milvusWriteLock(collection):
                await asyncio.to_thread(
                    self.syncEmbedding,
                    ontologyId=ontologyId,
                    type=type,
                    name=name,
                    alias=alias,
                    description=description,
                    embedding=embedding,
                )
        except MilvusWriteLockTimeout as exc:
            logger.error(
                "Milvus 集合写入锁等待超时 id=%d type=%s collection=%s: %s",
                ontologyId, type, collection, exc,
            )
            raise OntologyError(MSG_VECTOR_SYNC_FAILED.format(exc=exc)) from exc

    async def syncEmbeddingToRegistryV2(
        self,
        ontologyId: int,
        type: str,
        name: str,
        alias: str | None,
        description: str | None,
        embedding: list[float],
        *,
        session: AsyncSession | None = None,
    ) -> None:
        """v2 双写（best-effort）：同一条 embedding 连同治理维度写进 v2 集合。

        开关关时**不写**（P3a 整体未启用 ⇒ 写路径也与今天逐字节一致）。
        v2 写失败只告警（影子副本挂了不该拖垮 CRUD）——「能不能用 v2 召回」
        由读路径闸门 fail-closed 兜底。

        ``session`` 省略时自开短会话（短会话看不到未提交的行 ⇒ 调用方应在
        **提交后**调用；CRUD 路径的 commit 都在 Milvus 同步之前 ✓）。
        """
        await syncRegistryV2Embeddings(
            [
                {
                    "ontology_id": ontologyId,
                    "type": type,
                    "name": name,
                    "alias": alias,
                    "description": description,
                    "embedding": embedding,
                }
            ],
            session=session,
        )

    async def syncClassEmbedding(self, session: AsyncSession, id: int) -> None:
        """手动同步单个类的向量：以 PG 当前数据重新生成 embedding 并覆盖 Milvus。

        类不存在时抛 NotFoundError（404）。

        手动路径与后台同步**共用同一把实体锁**：否则管理员触发的同步可能与在途
        后台任务乱序落库，或把刚被删除的类向量写回（见 ``_deleteMilvusVectorUnderLock``）。
        读 + 生成 + 写整段在锁内，保证「最后写入者携带读取时的最新状态」。
        """
        async with _vectorSyncLock("class", id):
            entity = await self.getClass(session, id)
            # 先在会话内取快照：跨 embedding / Milvus 两个 await 都不再碰 ORM 实体
            snapshot = _VectorSnapshot(
                ontologyId=entity.id,
                name=entity.class_name,
                alias=entity.class_alias,
                description=entity.description,
                embeddingText=_classEmbeddingText(entity),
            )
            vec = await self._ensureEmbedding().generateEmbedding(
                snapshot.embeddingText, purpose="ontology_vector_sync"
            )
            # Milvus 是同步 SDK ⇒ 移出事件循环；同一集合的写入串行化
            # （集合级 flush 令牌桶 0.1 qps ⇒ 并发写会互相抢令牌，见
            #  syncEmbeddingAsync 的说明）。
            await self.syncEmbeddingAsync(
                ontologyId=snapshot.ontologyId,
                type="class",
                name=snapshot.name,
                alias=snapshot.alias,
                description=snapshot.description,
                embedding=vec,
            )
            # P3a 双写：同一条向量连同治理维度写进 v2 集合（开关关时不写）。
            # 与 v1 同在锁内 ⇒ 删除不会与双写交错。
            await self.syncEmbeddingToRegistryV2(
                ontologyId=snapshot.ontologyId,
                type="class",
                name=snapshot.name,
                alias=snapshot.alias,
                description=snapshot.description,
                embedding=vec,
                session=session,
            )

    async def syncMissingClassEmbeddings(
        self, session: AsyncSession
    ) -> dict[str, Any]:
        """向量对账：为 PG 有而 Milvus 无向量 未软删的类、属性、指标补生成向量。

        以 PG 为唯一真源（与 scripts/backfill_milvus_embeddings.py --cleanup 同口径）。
        缺失实体无需先 delete，直接整批插入（单次 flush）——逐条 syncEmbedding
        在当前 Milvus 部署下单条可达 10-25s，批量场景必须整批。单条向量生成
        失败不中断，错误聚合进 failures/propertyFailures/metricFailures。
        返回对账摘要（类：total/missing/synced/failed；属性：totalProperties/
        missingPropertyCount/syncedPropertyCount/failedPropertyCount；
        指标：totalMetrics/missingMetricCount/syncedMetricCount/failedMetricCount）。
        M0-P0.4 升 3-collection 后 metric 也走同一对账入口，不再靠 backfill 脚本。
        """
        classes = await self.listClasses(session)
        # Milvus 是同步 SDK ⇒ ensure/全量读都移出事件循环。先 ensure 再读：
        # 集合缺失（新环境 / 被 drop）时读路径严格抛错，不先建集合直接 500。
        await asyncio.to_thread(_ensureCoreEmbeddingCollections)
        rows = await asyncio.to_thread(milvus.listEmbeddingsAcross3Collections)
        presentClassIds = {
            r["ontology_id"] for r in rows if r.get("type") == "class"
        }
        missing = [c for c in classes if c.id not in presentClassIds]

        records: list[dict[str, Any]] = []
        failures: list[dict[str, Any]] = []
        for cls in missing:
            try:
                vec = await self._ensureEmbedding().generateEmbedding(
                    _classEmbeddingText(cls), purpose="ontology_vector_sync"
                )
                records.append({
                    "ontology_id": cls.id,
                    "type": "class",
                    "name": cls.class_name,
                    "alias": cls.class_alias,
                    "description": cls.description,
                    "embedding": vec,
                })
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "缺失类向量生成失败 id=%d name=%s: %s",
                    cls.id, cls.class_name, exc,
                )
                failures.append({
                    "classId": cls.id,
                    "className": cls.class_name,
                    "error": str(exc),
                })

        # 属性对账：类之后补齐（属性向量此前只能靠 backfill 脚本手工收敛）。
        # 必须联到未软删的父类：`OntologyProperty` 是**硬删**、没有 valid_to，而
        # 类删除只删类向量、**不删其属性向量** ⇒ 不过滤父类的话，墓碑类的属性
        # 一旦缺向量就会被对账**重新写回** ⇒ 墓碑实体的向量复活（召回层面
        # 重新出现已删除的类）。
        props = list(
            (
                await session.execute(
                    select(OntologyProperty)
                    .join(
                        OntologyClass,
                        OntologyProperty.class_id == OntologyClass.id,
                    )
                    .where(OntologyClass.valid_to.is_(None))
                )
            )
            .scalars()
            .all()
        )
        presentPropIds = {
            r["ontology_id"] for r in rows if r.get("type") == "property"
        }
        missingProps = [p for p in props if p.id not in presentPropIds]

        propertyFailures: list[dict[str, Any]] = []
        for prop in missingProps:
            try:
                vec = await self._ensureEmbedding().generateEmbedding(
                    _propertyEmbeddingText(prop), purpose="ontology_vector_sync"
                )
                records.append({
                    "ontology_id": prop.id,
                    "type": "property",
                    "name": prop.property_name,
                    "alias": prop.property_alias,
                    "description": prop.description,
                    "embedding": vec,
                })
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "缺失属性向量生成失败 id=%d name=%s: %s",
                    prop.id, prop.property_name, exc,
                )
                propertyFailures.append({
                    "propertyId": prop.id,
                    "propertyName": prop.property_name,
                    "error": str(exc),
                })

        # 指标对账：M0-P0.4 升 3-collection 后必须走同一对账入口（M0-P0.4 之前
        # syncMissingClassEmbeddings 只补类，metric 缺口只能靠 backfill 脚本）。
        # 公式文本是检索召回关键信号（占比 / 环比 / 排名等派生指标形态）。
        metrics = list(
            (await session.execute(select(OntologyMetric))).scalars().all()
        )
        presentMetricIds = {
            r["ontology_id"] for r in rows if r.get("type") == "metric"
        }
        missingMetrics = [m for m in metrics if m.id not in presentMetricIds]

        metricFailures: list[dict[str, Any]] = []
        for metric in missingMetrics:
            try:
                vec = await self._ensureEmbedding().generateEmbedding(
                    _metricEmbeddingText(metric), purpose="ontology_vector_sync"
                )
                records.append({
                    "ontology_id": metric.id,
                    "type": "metric",
                    "name": metric.metric_name,
                    "alias": metric.metric_alias,
                    "description": metric.agg_function,
                    "embedding": vec,
                })
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "缺失指标向量生成失败 id=%d name=%s: %s",
                    metric.id, metric.metric_name, exc,
                )
                metricFailures.append({
                    "metricId": metric.id,
                    "metricName": metric.metric_name,
                    "error": str(exc),
                })

        syncedClasses = 0
        syncedProps = 0
        syncedMetrics = 0
        if records:
            try:
                # 集合级串行化：整批写横跨 class/property/metric 三个集合 ⇒ 按
                # **固定顺序**取三把锁（milvusWriteLocks 内部排序 ⇒ 不会死锁）。
                # 目的：批量补齐与在线单条写入**不并发 flush 同一集合**
                # （Milvus flush 令牌桶 0.1 qps ⇒ 并发写互相抢令牌 ⇒ 硬失败，
                #  2026-11-17 生产事故）。
                collections = sorted({
                    embeddingCollectionForType(r["type"]) for r in records
                })
                async with milvusWriteLocks(collections):
                    # 锁内**重读**一次存在性再插入：上面的 `rows` 快照是在
                    # 生成 N 条 embedding（秒~分钟级）**之前**取的，持锁只保护
                    # 写入、不保护「读-判-写」⇒ 两个并发对账（或对账与在线
                    # syncEmbedding 交错）会各自认为「缺失」⇒ 同一 ontology_id
                    # **重复写两行**（本仓已有 698 组重复向量的历史）。
                    # 对账路径只补不删 ⇒ 重复行会长期滞留 ⇒ 必须在锁内重判。
                    refreshed = await asyncio.to_thread(
                        milvus.listEmbeddingsAcross3Collections
                    )
                    presentKeys = {
                        (r.get("type"), r["ontology_id"]) for r in refreshed
                    }
                    toInsert = [
                        r for r in records
                        if (r["type"], r["ontology_id"]) not in presentKeys
                    ]
                    if toInsert:
                        # Milvus 是同步 SDK ⇒ 移出事件循环（整批 insert 可达数秒）
                        await asyncio.to_thread(
                            milvus.insertEmbeddingsDual, toInsert
                        )
                    records = toInsert
                # P3a 双写：同批记录连同治理维度写进 v2 集合（开关关时不写）。
                await syncRegistryV2Embeddings(records, session=session)
                syncedClasses = sum(1 for r in records if r["type"] == "class")
                syncedProps = sum(1 for r in records if r["type"] == "property")
                syncedMetrics = sum(1 for r in records if r["type"] == "metric")
            except Exception as exc:  # noqa: BLE001
                logger.warning("缺失向量整批插入失败 %d 条: %s", len(records), exc)
                failures.extend(
                    {
                        "classId": r["ontology_id"],
                        "className": r["name"],
                        "error": str(exc),
                    }
                    for r in records
                    if r["type"] == "class"
                )
                propertyFailures.extend(
                    {
                        "propertyId": r["ontology_id"],
                        "propertyName": r["name"],
                        "error": str(exc),
                    }
                    for r in records
                    if r["type"] == "property"
                )
                metricFailures.extend(
                    {
                        "metricId": r["ontology_id"],
                        "metricName": r["name"],
                        "error": str(exc),
                    }
                    for r in records
                    if r["type"] == "metric"
                )
                records = []

        logger.info(
            "向量对账完成 total=%d missing=%d synced=%d failed=%d;"
            " 属性 total=%d missing=%d synced=%d failed=%d;"
            " 指标 total=%d missing=%d synced=%d failed=%d",
            len(classes), len(missing), syncedClasses + syncedProps, len(failures),
            len(props), len(missingProps),
            syncedProps, len(propertyFailures),
            len(metrics), len(missingMetrics),
            syncedMetrics, len(metricFailures),
        )
        return {
            "totalClasses": len(classes),
            "missingCount": len(missing),
            "syncedCount": syncedClasses + syncedProps + syncedMetrics,
            "failedCount": len(failures),
            "failures": failures,
            "totalProperties": len(props),
            "missingPropertyCount": len(missingProps),
            "syncedPropertyCount": syncedProps,
            "failedPropertyCount": len(propertyFailures),
            "propertyFailures": propertyFailures,
            "totalMetrics": len(metrics),
            "missingMetricCount": len(missingMetrics),
            "syncedMetricCount": syncedMetrics,
            "failedMetricCount": len(metricFailures),
            "metricFailures": metricFailures,
        }

    async def syncMissingGraph(self, session: AsyncSession) -> dict[str, Any]:
        """Neo4j 图谱对账：以 PG 为真源补齐缺失的节点与边。

        背景：直写 PG 的修补脚本（手工 id）与导入失败重试会绕过 createClass/
        createProperty/createJoin 的 best-effort 入图，图库留下缺口。本方法
        diff PG 与 Neo4j 的 id/边集合，只补缺失（幂等 upsert/MERGE，不删陈旧）。
        单条写入失败不中断，错误聚合进 failures（entityType/entityId/error）。
        """
        classes = await self.listClasses(session)
        props = list(
            (await session.execute(select(OntologyProperty))).scalars().all()
        )
        joins = await self.listJoins(session)
        relations = await self.listRelations(session)
        metrics = await self.listMetrics(session)

        existingClassUids = neo4j.getClassIds()
        existingPropUids = neo4j.getPropertyIds()
        existingJoinPairs = neo4j.getJoinPairs()
        existingRelTriples = neo4j.getRelationTriples()
        existingMetricUids = neo4j.getMetricIds()

        id_mapping_svc = IdMappingService()
        failures: list[dict[str, Any]] = []
        syncedClasses = 0
        for cls in classes:
            # 解析 unified_id（从 id_mapping 表，类创建时已注册）
            cls_uid_row = await id_mapping_svc.resolveByExternal(
                session, "CLASS", str(cls.id)
            )
            if cls_uid_row is None:
                # 未注册：注册后再同步（极少数边界情况，如直写 PG 的修补脚本）
                try:
                    mapping = await id_mapping_svc.register(
                        session,
                        IdMappingCreate(
                            business_object="CLASS",
                            external_id=str(cls.id),
                        ),
                        pg_table="ontology_class",
                        pg_id=str(cls.id),
                    )
                    cls_uid = mapping.unified_id
                except Exception as exc:  # noqa: BLE001
                    failures.append({
                        "entityType": "class", "entityId": cls.id,
                        "error": f"id_mapping 注册失败: {exc}",
                    })
                    continue
            else:
                cls_uid = cls_uid_row.unified_id

            if cls_uid in existingClassUids:
                continue
            try:
                neo4j.upsertClassNode(
                    unified_id=cls_uid,
                    name=cls.class_name,
                    alias=cls.class_alias,
                    description=cls.description,
                    sourceTable=cls.source_table,
                )
                if cls.parent_class_id:
                    parent_uid_row = await id_mapping_svc.resolveByExternal(
                        session, "CLASS", str(cls.parent_class_id)
                    )
                    if parent_uid_row:
                        neo4j.reconcileClassSubclassOf(cls_uid, parent_uid_row.unified_id)
                syncedClasses += 1
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "图对账：类入图失败 id=%d name=%s: %s",
                    cls.id, cls.class_name, exc,
                )
                failures.append({
                    "entityType": "class", "entityId": cls.id, "error": str(exc),
                })

        syncedProps = 0
        for prop in props:
            prop_uid_row = await id_mapping_svc.resolveByExternal(
                session, "PROPERTY", str(prop.id)
            )
            if prop_uid_row is None:
                try:
                    mapping = await id_mapping_svc.register(
                        session,
                        IdMappingCreate(
                            business_object="PROPERTY",
                            external_id=str(prop.id),
                        ),
                        pg_table="ontology_property",
                        pg_id=str(prop.id),
                    )
                    prop_uid = mapping.unified_id
                except Exception as exc:  # noqa: BLE001
                    failures.append({
                        "entityType": "property", "entityId": prop.id,
                        "error": f"id_mapping 注册失败: {exc}",
                    })
                    continue
            else:
                prop_uid = prop_uid_row.unified_id

            if prop_uid in existingPropUids:
                continue
            try:
                neo4j.upsertPropertyNode(
                    unified_id=prop_uid,
                    name=prop.property_name,
                    alias=prop.property_alias,
                    dataType=prop.data_type,
                    sourceColumn=prop.source_column,
                    isPrimaryKey=bool(prop.is_primary_key),
                    isForeignKey=bool(prop.is_foreign_key),
                )
                class_uid_row = await id_mapping_svc.resolveByExternal(
                    session, "CLASS", str(prop.class_id)
                )
                if class_uid_row:
                    neo4j.linkClassHasProperty(class_uid_row.unified_id, prop_uid)
                if prop.ref_class_id:
                    ref_uid_row = await id_mapping_svc.resolveByExternal(
                        session, "CLASS", str(prop.ref_class_id)
                    )
                    if ref_uid_row:
                        neo4j.linkPropertyReferences(prop_uid, ref_uid_row.unified_id)
                syncedProps += 1
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "图对账：属性入图失败 id=%d name=%s: %s",
                    prop.id, prop.property_name, exc,
                )
                failures.append({
                    "entityType": "property", "entityId": prop.id, "error": str(exc),
                })

        joinTotal, missingJoins, syncedJoins, joinFailures = await self._reconcileJoins(
            session, id_mapping_svc, joins, existingJoinPairs
        )
        relTotal, missingRelations, syncedRelations, relFailures = (
            await self._reconcileRelations(
                session, id_mapping_svc, relations, existingRelTriples
            )
        )
        failures = [*failures, *joinFailures, *relFailures]

        syncedMetrics, metricFailures = await self._reconcileMetrics(
            session, id_mapping_svc, metrics, existingMetricUids
        )
        kpiSummary = await reconcileKpiGraph(session, neo4jClient=neo4j)
        failures = [*failures, *metricFailures, *kpiSummary["failures"]]

        logger.info(
            "图对账完成 类 missing=%d/%d JOIN missing=%d/%d"
            " 属性 missing=%d/%d 关系 missing=%d/%d"
            " 指标 missing=%d/%d KPI missing=%d/%d failed=%d",
            syncedClasses, len(classes),
            missingJoins, joinTotal,
            syncedProps, len(props),
            missingRelations, relTotal,
            syncedMetrics, len(metrics),
            kpiSummary["syncedKpiCount"], kpiSummary["totalKpis"],
            len(failures),
        )
        return {
            "totalClasses": len(classes),
            "missingClassCount": syncedClasses,
            "syncedClassCount": syncedClasses,
            "totalProperties": len(props),
            "missingPropertyCount": syncedProps,
            "syncedPropertyCount": syncedProps,
            "totalJoins": joinTotal,
            "missingJoinCount": missingJoins,
            "syncedJoinCount": syncedJoins,
            "totalRelations": relTotal,
            "missingRelationCount": missingRelations,
            "syncedRelationCount": syncedRelations,
            "totalMetrics": len(metrics),
            "missingMetricCount": syncedMetrics,
            "syncedMetricCount": syncedMetrics,
            "totalKpis": kpiSummary["totalKpis"],
            "missingKpiCount": kpiSummary["missingKpiCount"],
            "syncedKpiCount": kpiSummary["syncedKpiCount"],
            "failedCount": len(failures),
            "failures": failures,
        }

    async def _reconcileMetrics(
        self,
        session: AsyncSession,
        idMappingSvc: IdMappingService,
        metrics: list[OntologyMetric],
        existingMetricUids: set[str],
    ) -> tuple[int, list[dict[str, Any]]]:
        """Metric 图节点对账：解析/注册 uid → 补缺失节点 → DERIVED_FROM 边。

        D3：metric 维持现状（**DRAFT 也建节点**）⇒ 不按 status 过滤，口径是
        `ontology_metric` 全表。

        返回 (本次补齐数, 失败明细)；单条失败不中断其余指标。
        """
        synced = 0
        failures: list[dict[str, Any]] = []
        for metric in metrics:
            # 先取快照：id_mapping 注册失败时 session 被 rollback ⇒ 实例过期，
            # 之后再读属性会触发异步懒加载（MissingGreenletError）掩盖真实错误。
            metricId = metric.id
            metricName = metric.metric_name
            try:
                metricUid = await self._resolveOrRegisterMetricUid(
                    session, idMappingSvc, metric
                )
            except Exception as exc:  # noqa: BLE001
                failures.append({
                    "entityType": "metric", "entityId": metricId,
                    "error": f"id_mapping 注册失败: {exc}",
                })
                continue
            if metricUid in existingMetricUids:
                continue
            try:
                neo4j.upsertMetricNode(
                    unified_id=metricUid,
                    name=metricName,
                    alias=metric.metric_alias,
                    formula=metric.formula,
                    aggFunction=metric.agg_function,
                )
                await self._linkMetricDerivedFrom(
                    session, idMappingSvc, metric, metricUid
                )
                synced += 1
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "图对账：指标入图失败 id=%d name=%s: %s",
                    metricId, metricName, exc,
                )
                failures.append({
                    "entityType": "metric", "entityId": metricId, "error": str(exc),
                })
        return synced, failures

    async def _resolveOrRegisterMetricUid(
        self,
        session: AsyncSession,
        idMappingSvc: IdMappingService,
        metric: OntologyMetric,
    ) -> str:
        """指标 unified_id；未在 id_mapping 注册则补注册（落 ontology_metric）。

        ⚠️ 注册走 `IdMappingService.register`，而 register **内部会 commit** ⇒
        传入的事务 session 会提前提交（对账路径可接受，见 reconcileKpiGraph 同款）。
        """
        row = await idMappingSvc.resolveByExternal(
            session, "METRIC", str(metric.id)
        )
        if row is not None:
            return row.unified_id
        mapping = await idMappingSvc.register(
            session,
            IdMappingCreate(
                business_object="METRIC",
                external_id=str(metric.id),
            ),
            pg_table="ontology_metric",
            pg_id=str(metric.id),
        )
        return mapping.unified_id

    async def _linkMetricDerivedFrom(
        self,
        session: AsyncSession,
        idMappingSvc: IdMappingService,
        metric: OntologyMetric,
        metricUid: str,
    ) -> None:
        """Metric → Class 的 DERIVED_FROM 边（目标类未注册映射则跳过）。"""
        if not metric.target_class_id:
            return
        classUid = await self._resolveClassUid(
            session, idMappingSvc, metric.target_class_id
        )
        if classUid:
            neo4j.linkMetricDerivedFrom(metricUid, classUid)

    async def _resolveClassUid(
        self,
        session: AsyncSession,
        idMappingSvc: IdMappingService,
        classId: int | None,
    ) -> str | None:
        """PG 类 id → unified_id；未注册返回 None（调用方按 unresolved 处理）。"""
        if classId is None:
            return None
        row = await idMappingSvc.resolveByExternal(session, "CLASS", str(classId))
        return row.unified_id if row else None

    async def _reconcileJoins(
        self,
        session: AsyncSession,
        idMappingSvc: IdMappingService,
        joins: list[Any],
        existingJoinPairs: set[tuple[str, str]],
    ) -> tuple[int, int, int, list[dict[str, Any]]]:
        """补齐缺失 JOIN 边；返回 (PG 总对数, 缺失对数, 补齐数, 失败列表)。

        **差分必须两边同类型**：`existingJoinPairs` 来自 `neo4j.getJoinPairs()`，
        元素是 unified_id 字符串（`COALESCE(unified_id, toString(id))`）。此前直接用
        PG bigint 去减 ⇒ 差集恒等于全集 ⇒ 永不幂等，且 `missingJoinCount` 恒等于总数
        （假成功）。见 Harness/changes/fix-m0-graph-key-consistency。
        """
        pairs: dict[tuple[str, str], int] = {}
        for join in joins:
            srcUid = await self._resolveClassUid(session, idMappingSvc, join.source_class_id)
            tgtUid = await self._resolveClassUid(session, idMappingSvc, join.target_class_id)
            if srcUid is None or tgtUid is None:
                continue
            pairs.setdefault((srcUid, tgtUid), join.source_class_id)

        missing = {p: eid for p, eid in pairs.items() if p not in existingJoinPairs}
        synced = 0
        failures: list[dict[str, Any]] = []
        for (srcUid, tgtUid), entityId in sorted(missing.items()):
            try:
                neo4j.linkClassJoin(srcUid, tgtUid)
                synced += 1
            except Exception as exc:  # noqa: BLE001
                logger.warning("图对账：JOIN 边入图失败 %s->%s: %s", srcUid, tgtUid, exc)
                failures.append({
                    "entityType": "join", "entityId": entityId, "error": str(exc),
                })
        return len(pairs), len(missing), synced, failures

    async def _reconcileRelations(
        self,
        session: AsyncSession,
        idMappingSvc: IdMappingService,
        relations: list[Any],
        existingRelTriples: set[tuple[str, str, str]],
    ) -> tuple[int, int, int, list[dict[str, Any]]]:
        """补齐缺失语义关系边；返回 (PG 总数, 缺失数, 补齐数, 失败列表)。

        同 `_reconcileJoins`：`existingRelTriples` 是 unified_id 三元组，PG id 必须
        先解析再差分。计数只在实际写入成功后 +1（此前 `syncedRelations += 1` 写在
        if 内外各一次，uid 解析失败也照加，且成功时重复计数）。
        """
        triples: dict[tuple[str, str, str], int] = {}
        for rel in relations:
            relType = (
                rel.relation_type.value
                if hasattr(rel.relation_type, "value")
                else str(rel.relation_type)
            )
            srcUid = await self._resolveClassUid(session, idMappingSvc, rel.source_class_id)
            tgtUid = await self._resolveClassUid(session, idMappingSvc, rel.target_class_id)
            if srcUid is None or tgtUid is None:
                continue
            triples.setdefault((srcUid, tgtUid, relType), rel.id)

        missing = {t: eid for t, eid in triples.items() if t not in existingRelTriples}
        synced = 0
        failures: list[dict[str, Any]] = []
        for (srcUid, tgtUid, relType), entityId in sorted(missing.items()):
            try:
                neo4j.linkClassRelation(srcUid, tgtUid, relType)
                synced += 1
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "图对账：语义关系入图失败 id=%d %s: %s", entityId,
                    (srcUid, tgtUid, relType), exc,
                )
                failures.append({
                    "entityType": "relation", "entityId": entityId, "error": str(exc),
                })
        return len(triples), len(missing), synced, failures

    async def _syncClassEmbeddingBestEffort(self, entity: OntologyClass) -> None:
        """类向量自动同步（best-effort，后台执行）：失败仅告警，不影响 CRUD。

        后台任务原因：syncEmbedding 的 delete+insert+flush 在当前 Milvus 部署
        下单次可达 10-25s，await 会把类的新增/保存响应拖到同一量级。向量晚
        数十秒落地对语义召回无感（chat 检索同样容忍 Neo4j/向量的最终一致）。
        任务引用挂到模块级集合防 GC，完成即回收。

        传给后台任务的是**实体 id**（不是 ORM 实例）—— 任务自开会话重读，
        详见 ``_syncClassEmbeddingNow`` 与 ``app.infrastructure.database.ownSession``。
        """
        task = asyncio.create_task(self._syncClassEmbeddingNow(entity.id))
        _PENDING_SYNC_TASKS.add(task)
        task.add_done_callback(_PENDING_SYNC_TASKS.discard)

    async def _readClassForSync(self, entityId: int) -> _VectorSnapshot | None:
        """读类向量所需字段（**读完即关会话**）。

        返回 None ⇒ 类已软删除（墓碑，``deleteClass`` 已删过向量）⇒ 调用方跳过。
        类行不存在 ⇒ 抛 ``NotFoundError`` ⇒ 调用方跳过。

        为什么用 ``session.get`` + ``lazyload('*')`` 而不是 ``getClass``：
        ``OntologyClass`` 的 ``parent/children/properties/metrics`` 全是
        ``lazy="selectin"``（见 ``domain/models.py``）⇒ 平凡 ``session.get`` 也会
        连带发多条二级 SELECT，甚至沿 ``parent`` 逐层展开图谱；而向量文本只用到
        三个标量列。``lazyload('*')`` 把这些关系压成惰性加载，本方法只读标量 ⇒
        不会触发懒加载 IO。⚠️ 将来若在此之后要读关系字段，必须显式
        ``selectinload``，否则异步上下文里会 ``MissingGreenlet``。

        为什么必须在会话内取好文本：``embeddingText`` 由共享口径函数
        ``_classEmbeddingText`` 产出（与 backfill 脚本同口径），它要读 ORM 实体；
        会话一关实体就 detached，再读属性会 ``DetachedInstanceError``。
        """
        async with ownSession() as session:
            cls = await session.get(
                OntologyClass, entityId, options=[lazyload("*")]
            )
            if cls is None:
                raise NotFoundError(MSG_ONTOLOGY_CLASS_NOT_FOUND.format(id=entityId))
            if cls.valid_to is not None:
                logger.info("Milvus 类向量自动同步跳过 id=%d：类已软删除", entityId)
                return None
            return _VectorSnapshot(
                ontologyId=cls.id,
                name=cls.class_name,
                alias=cls.class_alias,
                description=cls.description,
                embeddingText=_classEmbeddingText(cls),
            )

    async def _syncClassEmbeddingNow(self, entityId: int) -> None:
        """在**自开会话**里重读类再落向量（2026-11-16 事故修复）。

        为什么不能直接用请求会话里的 ORM 实例：请求失败 ⇒ ``getDb`` rollback
        ⇒ SQLAlchemy 把 identity map 全部 expire ⇒ 任务访问 ``entity.id``
        触发同步懒加载 ⇒ async 上下文里 IO ⇒ ``MissingGreenlet``（且 except
        分支再访问一次 ⇒ 原始异常被盖掉）。详见
        ``app.infrastructure.database.ownSession``。

        为什么锁内重读：重读拿到的是**读到那一刻**已提交的状态；锁把同一实体
        的写入串起来 ⇒ 最后写入的那次一定带最新状态 ⇒ 不会把旧描述写回去
        （create / update 连着来的场景）。详见 ``_vectorSyncLock``。

        为什么读和写要分开：embedding 网络调用 + Milvus flush 各 10-25s，
        全程占着 PG 连接会把连接池（20+10）打满（批量导入 N 个属性 ⇒ N 个
        任务）⇒ ``pool_timeout`` ⇒ 向量静默写不进去。故**读完立刻关会话**，
        慢活在外面干。
        """
        snapshot: _VectorSnapshot | None = None
        try:
            async with _vectorSyncLock("class", entityId):
                snapshot = await self._readClassForSync(entityId)
                if snapshot is None:
                    return
                vec = await self._ensureEmbedding().generateEmbedding(
                    snapshot.embeddingText, purpose="ontology_vector_sync"
                )
                # Milvus 是同步 SDK ⇒ 移出事件循环（与 kpi_vector_graph_sync 同款）；
                # 同一集合的写入串行化（flush 令牌桶 0.1 qps ⇒ 并发写互相抢令牌）
                await self.syncEmbeddingAsync(
                    ontologyId=snapshot.ontologyId,
                    type="class",
                    name=snapshot.name,
                    alias=snapshot.alias,
                    description=snapshot.description,
                    embedding=vec,
                )
                # P3a 双写：v2 集合（带治理维度）。类行此时**已提交**
                # （CRUD 先 commit 再同步向量）⇒ 自开短会话能查到治理事实。
                await self.syncEmbeddingToRegistryV2(
                    ontologyId=snapshot.ontologyId,
                    type="class",
                    name=snapshot.name,
                    alias=snapshot.alias,
                    description=snapshot.description,
                    embedding=vec,
                )
        except NotFoundError:
            # 实体已被硬删除 ⇒ 删除路径已删向量，无需补写
            logger.info("Milvus 类向量自动同步跳过 id=%d：类已删除", entityId)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Milvus 类向量自动同步失败 id=%d name=%s: %s",
                entityId, snapshot.name if snapshot else "-", exc,
            )

    async def _syncPropertyEmbeddingBestEffort(self, entity: OntologyProperty) -> None:
        """属性向量自动同步（best-effort，后台执行）：与类同款，失败仅告警。

        embedding 文本口径 = property_name + business_aliases + description
        （与 backfill_milvus_embeddings.py 同口径）。

        传给后台任务的是**实体 id**（不是 ORM 实例）—— 任务自开会话重读，
        详见 ``_syncPropertyEmbeddingNow`` 与 ``app.infrastructure.database.ownSession``。
        """
        task = asyncio.create_task(self._syncPropertyEmbeddingNow(entity.id))
        _PENDING_SYNC_TASKS.add(task)
        task.add_done_callback(_PENDING_SYNC_TASKS.discard)

    async def _readPropertyForSync(self, entityId: int) -> _VectorSnapshot:
        """读属性向量所需字段（读完即关会话，见 ``_readClassForSync``）。"""
        async with ownSession() as session:
            prop = await session.get(OntologyProperty, entityId)
            if prop is None:
                raise NotFoundError(MSG_ONTOLOGY_PROPERTY_NOT_FOUND.format(id=entityId))
            return _VectorSnapshot(
                ontologyId=prop.id,
                name=prop.property_name,
                alias=prop.property_alias,
                description=prop.description,
                embeddingText=_propertyEmbeddingText(prop),
            )

    async def _syncPropertyEmbeddingNow(self, entityId: int) -> None:
        """在**自开会话**里重读属性再落向量（2026-11-16 事故修复）。

        同 ``_syncClassEmbeddingNow``：不碰请求会话的 ORM 状态（rollback 会
        expire 掉 ⇒ MissingGreenlet），改为自开会话重读当前状态；同一属性的
        写入在 ``_vectorSyncLock`` 里串行化 ⇒ 不会把旧描述写回去。
        """
        snapshot: _VectorSnapshot | None = None
        try:
            async with _vectorSyncLock("property", entityId):
                snapshot = await self._readPropertyForSync(entityId)
                vec = await self._ensureEmbedding().generateEmbedding(
                    snapshot.embeddingText, purpose="ontology_vector_sync"
                )
                # Milvus 是同步 SDK ⇒ 移出事件循环（与 kpi_vector_graph_sync 同款）；
                # 同一集合的写入串行化（flush 令牌桶 0.1 qps ⇒ 并发写互相抢令牌）
                await self.syncEmbeddingAsync(
                    ontologyId=snapshot.ontologyId,
                    type="property",
                    name=snapshot.name,
                    alias=snapshot.alias,
                    description=snapshot.description,
                    embedding=vec,
                )
                # P3a 双写：v2 集合（带治理维度，继承其 class 的维度）。
                await self.syncEmbeddingToRegistryV2(
                    ontologyId=snapshot.ontologyId,
                    type="property",
                    name=snapshot.name,
                    alias=snapshot.alias,
                    description=snapshot.description,
                    embedding=vec,
                )
        except NotFoundError:
            # 属性已被硬删除 ⇒ 删除路径已删向量，无需补写
            logger.info("Milvus 属性向量自动同步跳过 id=%d：属性已删除", entityId)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Milvus 属性向量自动同步失败 id=%d name=%s: %s",
                entityId, snapshot.name if snapshot else "-", exc,
            )

    async def _syncMetricEmbeddingBestEffort(self, entity: OntologyMetric) -> None:
        """指标向量自动同步（best-effort，后台执行）：与类/属性同款，失败仅告警。

        embedding 文本口径 = metric_name + metric_alias + agg=<agg_function> + formula
        （公式是检索召回关键信号，「占比」「环比」等术语走 alias，公式让模型识别形态）。

        传给后台任务的是**实体 id**（不是 ORM 实例）—— 任务自开会话重读，
        详见 ``_syncMetricEmbeddingNow`` 与 ``app.infrastructure.database.ownSession``。
        """
        task = asyncio.create_task(self._syncMetricEmbeddingNow(entity.id))
        _PENDING_SYNC_TASKS.add(task)
        task.add_done_callback(_PENDING_SYNC_TASKS.discard)

    async def _readMetricForSync(self, entityId: int) -> _VectorSnapshot:
        """读指标向量所需字段（读完即关会话，见 ``_readClassForSync``）。"""
        async with ownSession() as session:
            metric = await session.get(OntologyMetric, entityId)
            if metric is None:
                raise NotFoundError(MSG_ONTOLOGY_METRIC_NOT_FOUND.format(id=entityId))
            return _VectorSnapshot(
                ontologyId=metric.id,
                name=metric.metric_name,
                alias=metric.metric_alias,
                # 历史口径：指标的 Milvus description 存的是聚合方式（见 backfill 脚本）
                description=metric.agg_function,
                embeddingText=_metricEmbeddingText(metric),
            )

    async def _syncMetricEmbeddingNow(self, entityId: int) -> None:
        """在**自开会话**里重读指标再落向量（2026-11-16 事故修复）。

        同 ``_syncClassEmbeddingNow``：不碰请求会话里的 ORM 状态（rollback 会
        expire 掉 ⇒ MissingGreenlet），改为自开会话重读当前状态；同一指标的
        写入在 ``_vectorSyncLock`` 里串行化 ⇒ 不会把旧描述写回去。
        """
        snapshot: _VectorSnapshot | None = None
        try:
            async with _vectorSyncLock("metric", entityId):
                snapshot = await self._readMetricForSync(entityId)
                vec = await self._ensureEmbedding().generateEmbedding(
                    snapshot.embeddingText, purpose="ontology_vector_sync"
                )
                # Milvus 是同步 SDK ⇒ 移出事件循环（与 kpi_vector_graph_sync 同款）；
                # 同一集合的写入串行化（flush 令牌桶 0.1 qps ⇒ 并发写互相抢令牌）
                await self.syncEmbeddingAsync(
                    ontologyId=snapshot.ontologyId,
                    type="metric",
                    name=snapshot.name,
                    alias=snapshot.alias,
                    description=snapshot.description,
                    embedding=vec,
                )
                # P3a 双写：v2 集合（带治理维度，继承其目标类的维度）。
                await self.syncEmbeddingToRegistryV2(
                    ontologyId=snapshot.ontologyId,
                    type="metric",
                    name=snapshot.name,
                    alias=snapshot.alias,
                    description=snapshot.description,
                    embedding=vec,
                )
        except NotFoundError:
            # 指标已被硬删除 ⇒ 删除路径已删向量，无需补写
            logger.info("Milvus 指标向量自动同步跳过 id=%d：指标已删除", entityId)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Milvus 指标向量自动同步失败 id=%d name=%s: %s",
                entityId, snapshot.name if snapshot else "-", exc,
            )

    def syncMissingClassEmbeddingsBestEffort(self) -> None:
        """批量路径（导入向导等）的向量补齐：后台整批对账，单次 flush。

        与逐类 _syncClassEmbeddingBestEffort 的区别：N 个类只做一次
        listClasses/listEmbeddingsAcross3Collections 对账 + 一次整批 insert（单次 flush），
        避免 N 个后台任务并发 flush（单次 flush 8-25s）拖垮 Milvus。
        best-effort：失败仅告警，不影响调用方响应。
        """
        task = asyncio.create_task(self._syncMissingClassEmbeddingsNow())
        _PENDING_SYNC_TASKS.add(task)
        task.add_done_callback(_PENDING_SYNC_TASKS.discard)

    async def _syncMissingClassEmbeddingsNow(self) -> None:
        from app.infrastructure.database import getSessionFactory

        try:
            factory = getSessionFactory()
            async with factory() as session:
                summary = await self.syncMissingClassEmbeddings(session)
        except Exception as exc:  # noqa: BLE001
            logger.warning("批量类向量补齐失败: %s", exc)
            return
        if summary["failedCount"]:
            logger.warning("批量类向量补齐部分失败: %s", summary)

