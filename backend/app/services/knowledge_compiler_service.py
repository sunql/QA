"""M8 Knowledge Compiler 统一门面（v3.1 任务 A5）。

把散在 ontology_service / embedding+wiki_compile / metric_promotion+kpi_catalog
的编译逻辑收编为统一入口（v3.1 蓝图 §4.14：3 种核心产物 + 运维约束）：

- ``compileObject(unifiedId)``：单对象增量编译，分发到三个编译器角色——
  graph（Semantic Graph / Neo4j）、vector（Vector Index / Milvus）、
  sql_metadata（SQL Metadata / PG KpiCatalog 挂靠）。门面只做分发与聚合，
  不复制编译逻辑；每角色独立 success/failed/skipped（multistep 失败隔离同款）。
- ``reconcile()``：三库对账巡检（只读）——PG / Neo4j / Milvus 三库 count 比对，
  不一致即 warning，结果落 audit_history。
- 调度纯函数（``nextReconcileRun`` / ``isReconcileDue``）：借
  agent_scheduler_service 模式（croniter）；每日执行由独立 worker
  （``app.workers.knowledge_reconcile_worker``）驱动，测试环境不真挂 cron。

不新增任何 LLM 调用：收编入口内部的 embedding 生成保持原样。
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from croniter import croniter
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import NotFoundError, ValidationError
from app.domain.models import (
    KpiCatalog,
    OntologyClass,
    OntologyMetric,
    OntologyProperty,
)
from app.domain.schemas import IdMappingCreate
from app.infrastructure import neo4j_client as neo4j
from app.infrastructure.milvus_client import (
    _CLASS_COLLECTION_NAME,
    _KPI_COLLECTION_NAME,
    _METRIC_COLLECTION_NAME,
    _PROPERTY_COLLECTION_NAME,
    _connAlias,
    _connect,
)
from app.services.audit_service import AuditService
from app.services.embedding_service import EmbeddingService
from app.services.id_mapping_service import IdMappingService
from app.services.kpi_contract_reconcile import reconcileKpiContract
from app.services.kpi_match_cache import get_kpi_match_cache
from app.services.messages_zh import (
    MSG_ONTOLOGY_CLASS_NOT_FOUND,
    MSG_ONTOLOGY_METRIC_NOT_FOUND,
    MSG_ONTOLOGY_PROPERTY_NOT_FOUND,
)
from app.services.ontology_service import (
    OntologyService,
    _metricEmbeddingText,
    _propertyEmbeddingText,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

_ROLE_GRAPH = "graph"
_ROLE_VECTOR = "vector"
_ROLE_SQL_METADATA = "sql_metadata"
_STATUS_SUCCESS = "success"
_STATUS_FAILED = "failed"
_STATUS_SKIPPED = "skipped"

# 每日对账 cron（03:00，避开业务高峰）；执行节奏由 worker 轮询驱动
_DAILY_RECONCILE_CRON = "0 3 * * *"
_RECONCILE_ACTOR = "system:knowledge-compiler"
_RECONCILE_ENTITY_TYPE = "knowledge_compile_reconcile"
_RECONCILE_ENTITY_ID = 0

# unified_id 格式 obj:{type}:{ontology_id}（type ∈ class/property/metric）
_UNIFIED_ID_PREFIX = "obj"
_TYPE_TO_BUSINESS_OBJECT = {"class": "CLASS", "property": "PROPERTY", "metric": "METRIC"}
_TYPE_TO_MODEL = {
    "class": OntologyClass,
    "property": OntologyProperty,
    "metric": OntologyMetric,
}
_TYPE_TO_PG_TABLE = {
    "class": "ontology_class",
    "property": "ontology_property",
    "metric": "ontology_metric",
}
_TYPE_TO_COLLECTION = {
    "class": _CLASS_COLLECTION_NAME,
    "property": _PROPERTY_COLLECTION_NAME,
    "metric": _METRIC_COLLECTION_NAME,
}
_NOT_FOUND_BY_TYPE = {
    "class": MSG_ONTOLOGY_CLASS_NOT_FOUND,
    "property": MSG_ONTOLOGY_PROPERTY_NOT_FOUND,
    "metric": MSG_ONTOLOGY_METRIC_NOT_FOUND,
}
_TYPE_TO_EMBEDDING_TEXT = {
    "property": _propertyEmbeddingText,
    "metric": _metricEmbeddingText,
}

_MSG_INVALID_UNIFIED_ID = (
    "非法 unified_id（期望 obj:{{type}}:{{id}}，type ∈ class/property/metric）：{unified_id}"
)
_MSG_TOMBSTONE_NOT_FOUND = (
    "OntologyClass id={id} 已软删（valid_to 非空），编译目标不存在"
)
_MSG_RECONCILE_STORE_UNAVAILABLE = "对账：{store} 不可达，本轮跳过其比对：{error}"
_MSG_RECONCILE_MISMATCH = "对账不一致 {object_type}: {counts}"
_MSG_RECONCILE_MISSING_COLLECTION = "Milvus 集合缺失: {collection}"

# B2：KPI 治理契约 ↔ 本体指标技术公式 对账（编译期，只读，不阻断编译）
_RECON_KPI_ENTITY_TYPE = "kpi_metric_reconcile"
_RECON_CHECK_FORMULA = "formula_semantics"
_RECON_CHECK_GRAIN = "grain"
_RECON_CHECK_MIXING = "formula_mixing"
_RECON_VERDICT_MISMATCH = "mismatch"
_RECON_VERDICT_UNKNOWN = "unknown"
_MSG_RECON_FORMULA_MISMATCH = (
    "numerator/denominator 中的列 {extras} 不在 metric.formula 列集合 {cols} 内"
)
_MSG_RECON_FORMULA_UNKNOWN = (
    "numerator/denominator（{kpi_side!r}）与 metric.formula（{metric_side!r}）"
    "结构解析不可判定（无列名可抽取）——未判等，标注 unknown"
)
_MSG_RECON_GRAIN = (
    "grain={grain!r} 未覆盖 metric.dimension_defaults 的键 {missing}"
    "（复用 B5 中文别名表判定）"
)
_MSG_RECON_MIXING = (
    "kpi.formula 与 metric.formula 文本相同——概念混用嫌疑"
    "（kpi.formula 的契约语义是 FeatureDefinition 锚文本，不应存 SQL 公式）"
)

# 运行日志错误信息截断长度（与 agent_scheduler 同口径，避免堆栈细节外泄）
_MAX_ERROR_LEN = 500


# ---------------------------------------------------------------------------
# 异常
# ---------------------------------------------------------------------------


class _TombstoneNotFoundError(NotFoundError):
    """软删墓碑对象（valid_to 非空）对编译不可见（R1 I-1）。

    继承 NotFoundError：API 层 404 映射与「对象不存在」语义一致；单独建类
    是为了让 compileObject 能区分「墓碑（三角色统一 failed，不跑角色）」与
    「真不存在（直接 404 抛出）」。
    """


# ---------------------------------------------------------------------------
# 结果结构（frozen，不可变）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CompileRoleResult:
    """单编译角色结果：status ∈ success / failed / skipped。"""

    role: str
    status: str
    error: str | None = None
    detail: str | None = None


@dataclass(frozen=True)
class CompileObjectResult:
    """compileObject 聚合结果：每角色独立，单角色失败不拖垮其他角色。"""

    unified_id: str
    object_type: str
    ontology_id: int
    roles: tuple[CompileRoleResult, ...] = ()

    @property
    def isFullySuccessful(self) -> bool:
        """无 failed 角色即视为整体成功（skipped 不算失败）。"""
        return all(r.status != _STATUS_FAILED for r in self.roles)

    def toDict(self) -> dict[str, Any]:
        return {
            "unified_id": self.unified_id,
            "object_type": self.object_type,
            "ontology_id": self.ontology_id,
            "roles": [
                {"role": r.role, "status": r.status, "error": r.error, "detail": r.detail}
                for r in self.roles
            ],
        }


@dataclass(frozen=True)
class ReconcileSummary:
    """三库对账摘要。某库不可达时对应 counts 为 None（warning 已记录）。"""

    pg_counts: Mapping[str, int] | None
    neo4j_counts: Mapping[str, int] | None
    milvus_counts: Mapping[str, int] | None
    warnings: tuple[str, ...] = ()

    @property
    def isConsistent(self) -> bool:
        """无任何 warning（含库不可达 / count 不一致）即一致。"""
        return not self.warnings

    def toDict(self) -> dict[str, Any]:
        return {
            "pg_counts": dict(self.pg_counts) if self.pg_counts is not None else None,
            "neo4j_counts": dict(self.neo4j_counts) if self.neo4j_counts is not None else None,
            "milvus_counts": dict(self.milvus_counts) if self.milvus_counts is not None else None,
            "warnings": list(self.warnings),
            "is_consistent": self.isConsistent,
        }


def parseUnifiedId(unifiedId: str) -> tuple[str, int]:
    """``obj:{type}:{ontology_id}`` → (type, ontology_id)；非法格式 fail-fast。"""
    parts = unifiedId.split(":") if isinstance(unifiedId, str) else []
    if (
        len(parts) != 3
        or parts[0] != _UNIFIED_ID_PREFIX
        or parts[1] not in _TYPE_TO_BUSINESS_OBJECT
    ):
        raise ValidationError(
            _MSG_INVALID_UNIFIED_ID.format(unified_id=repr(unifiedId))
        )
    try:
        ontologyId = int(parts[2])
    except ValueError as exc:
        raise ValidationError(
            _MSG_INVALID_UNIFIED_ID.format(unified_id=repr(unifiedId))
        ) from exc
    if ontologyId <= 0:
        raise ValidationError(_MSG_INVALID_UNIFIED_ID.format(unified_id=repr(unifiedId)))
    return parts[1], ontologyId


# ---------------------------------------------------------------------------
# 门面
# ---------------------------------------------------------------------------


class KnowledgeCompilerService:
    """知识编译统一门面：只做分发与聚合，不复制编译逻辑（DRY）。"""

    def __init__(
        self,
        *,
        ontology: OntologyService | None = None,
        idMapping: IdMappingService | None = None,
        audit: AuditService | None = None,
    ) -> None:
        self._ontology = ontology or OntologyService()
        self._idMapping = idMapping or IdMappingService()
        self._audit = audit or AuditService()

    # ------------------------------------------------------------------
    # compileObject：单对象增量编译（三角色分发 + 失败隔离）
    # ------------------------------------------------------------------

    async def compileObject(
        self, session: AsyncSession, unifiedId: str
    ) -> CompileObjectResult:
        """按 unifiedId 增量编译一个本体对象，返回三角色聚合结果。"""
        objectType, ontologyId = parseUnifiedId(unifiedId)
        try:
            entity = await self._loadEntity(session, objectType, ontologyId)
        except _TombstoneNotFoundError as exc:
            # 墓碑（软删）对象对编译不可见：三角色统一 failed（失败隔离同款
            # 结构），不触碰 Neo4j/Milvus —— 否则会把 deleteClass 刚清掉的
            # 图节点复活，且 vector 会因 getClass 拒绝墓碑而自相矛盾。
            return self._tombstoneResult(unifiedId, objectType, ontologyId, exc)
        roles = (
            await self._runRole(_ROLE_GRAPH, self._compileGraph, session, objectType, entity),
            await self._runRole(_ROLE_VECTOR, self._compileVector, session, objectType, entity),
            await self._runRole(
                _ROLE_SQL_METADATA, self._compileSqlMetadata, session, objectType, entity
            ),
        )
        return CompileObjectResult(
            unified_id=unifiedId,
            object_type=objectType,
            ontology_id=ontologyId,
            roles=roles,
        )

    def _tombstoneResult(
        self,
        unifiedId: str,
        objectType: str,
        ontologyId: int,
        exc: NotFoundError,
    ) -> CompileObjectResult:
        """墓碑聚合结果：三角色全 failed + error message（不跑任何角色）。"""
        errMsg = f"{type(exc).__name__}: {exc}"[:_MAX_ERROR_LEN]
        roles = tuple(
            CompileRoleResult(role=roleName, status=_STATUS_FAILED, error=errMsg)
            for roleName in (_ROLE_GRAPH, _ROLE_VECTOR, _ROLE_SQL_METADATA)
        )
        logger.warning("编译目标为软删墓碑，跳过三角色: %s", unifiedId)
        return CompileObjectResult(
            unified_id=unifiedId,
            object_type=objectType,
            ontology_id=ontologyId,
            roles=roles,
        )

    async def _loadEntity(
        self, session: AsyncSession, objectType: str, ontologyId: int
    ):
        """PG 真源加载本体对象；不存在或软删墓碑抛 NotFoundError（fail-fast）。

        墓碑（valid_to 非空，仅 class 有软删）按不存在处理，与 listClasses /
        _countPg 对账口径一致（R1 I-1）。
        """
        entity = await session.get(_TYPE_TO_MODEL[objectType], ontologyId)
        if entity is None:
            raise NotFoundError(
                _NOT_FOUND_BY_TYPE[objectType].format(id=ontologyId)
            )
        if objectType == "class" and entity.valid_to is not None:
            raise _TombstoneNotFoundError(
                _MSG_TOMBSTONE_NOT_FOUND.format(id=ontologyId)
            )
        return entity

    async def _runRole(
        self,
        roleName: str,
        roleFn,
        session: AsyncSession,
        objectType: str,
        entity,
    ) -> CompileRoleResult:
        """单角色执行 + 全兜底：失败只记录，不拖垮其他角色，不留半成品。"""
        try:
            return await roleFn(session, objectType, entity)
        except Exception as exc:  # noqa: BLE001 - 兜底 except 必须执行（僵尸任务教训）
            logger.warning(
                "编译角色 %s 失败 type=%s id=%s: %s",
                roleName, objectType, entity.id, exc, exc_info=True,
            )
            errMsg = f"{type(exc).__name__}: {exc}"
            return CompileRoleResult(
                role=roleName,
                status=_STATUS_FAILED,
                error=errMsg[:_MAX_ERROR_LEN],
            )

    # ------------------------------------------------------------------
    # 角色 1：Semantic Graph 编译器（Neo4j，薄包装 ontology 图同步）
    # ------------------------------------------------------------------

    async def _compileGraph(
        self, session: AsyncSession, objectType: str, entity
    ) -> CompileRoleResult:
        """按类型 upsert 图节点 + 幂等重建边（与 syncMissingGraph 同款函数）。"""
        uid = await self._resolveUid(session, objectType, entity.id)
        if objectType == "class":
            neo4j.upsertClassNode(
                unified_id=uid,
                name=entity.class_name,
                alias=entity.class_alias,
                description=entity.description,
                sourceTable=entity.source_table,
            )
            await self._linkClassParent(session, uid, entity)
            detail = "class 图节点已 upsert"
        elif objectType == "property":
            neo4j.upsertPropertyNode(
                unified_id=uid,
                name=entity.property_name,
                alias=entity.property_alias,
                dataType=entity.data_type,
                sourceColumn=entity.source_column,
                isPrimaryKey=bool(entity.is_primary_key),
                isForeignKey=bool(entity.is_foreign_key),
            )
            await self._linkPropertyEdges(session, uid, entity)
            detail = "property 图节点已 upsert"
        else:
            neo4j.upsertMetricNode(
                unified_id=uid,
                name=entity.metric_name,
                alias=entity.metric_alias,
                formula=entity.formula,
                aggFunction=entity.agg_function,
            )
            await self._linkMetricTarget(session, uid, entity)
            detail = "metric 图节点已 upsert"
        return CompileRoleResult(role=_ROLE_GRAPH, status=_STATUS_SUCCESS, detail=detail)

    async def _resolveUid(
        self, session: AsyncSession, objectType: str, ontologyId: int
    ) -> str:
        """解析 unified_id；未注册时补注册（与 syncMissingGraph 同口径）。"""
        businessObject = _TYPE_TO_BUSINESS_OBJECT[objectType]
        mapping = await self._idMapping.resolveByExternal(
            session, businessObject, str(ontologyId)
        )
        if mapping is not None:
            return mapping.unified_id
        created = await self._idMapping.register(
            session,
            IdMappingCreate(
                business_object=businessObject,
                external_id=str(ontologyId),
            ),
            pg_table=_TYPE_TO_PG_TABLE[objectType],
            pg_id=str(ontologyId),
        )
        return created.unified_id

    async def _linkClassParent(
        self, session: AsyncSession, uid: str, entity: OntologyClass
    ) -> None:
        """Class SUBCLASS_OF 边（父类未注册映射时跳过，同 syncMissingGraph）。"""
        if entity.parent_class_id is None:
            return
        parent = await self._idMapping.resolveByExternal(
            session, "CLASS", str(entity.parent_class_id)
        )
        if parent is not None:
            neo4j.reconcileClassSubclassOf(uid, parent.unified_id)

    async def _linkPropertyEdges(
        self, session: AsyncSession, uid: str, entity: OntologyProperty
    ) -> None:
        """Property 的 HAS_PROPERTY / REFERENCES 边（映射缺失跳过）。"""
        owner = await self._idMapping.resolveByExternal(
            session, "CLASS", str(entity.class_id)
        )
        if owner is not None:
            neo4j.linkClassHasProperty(owner.unified_id, uid)
        if entity.ref_class_id is not None:
            ref = await self._idMapping.resolveByExternal(
                session, "CLASS", str(entity.ref_class_id)
            )
            if ref is not None:
                neo4j.linkPropertyReferences(uid, ref.unified_id)

    async def _linkMetricTarget(
        self, session: AsyncSession, uid: str, entity: OntologyMetric
    ) -> None:
        """Metric DERIVED_FROM 边（目标类映射缺失跳过）。"""
        if entity.target_class_id is None:
            return
        target = await self._idMapping.resolveByExternal(
            session, "CLASS", str(entity.target_class_id)
        )
        if target is not None:
            neo4j.reconcileMetricDerivedFrom(uid, target.unified_id)

    # ------------------------------------------------------------------
    # 角色 2：Vector Index 编译器（Milvus，薄包装 embedding 同步入口）
    # ------------------------------------------------------------------

    async def _compileVector(
        self, session: AsyncSession, objectType: str, entity
    ) -> CompileRoleResult:
        """类走现有干净入口 syncClassEmbedding；属性/指标走同口径薄包装。"""
        if objectType == "class":
            await self._ontology.syncClassEmbedding(session, entity.id)
            return CompileRoleResult(
                role=_ROLE_VECTOR, status=_STATUS_SUCCESS, detail="class 向量已同步"
            )
        embeddingText = _TYPE_TO_EMBEDDING_TEXT[objectType](entity)
        vec = await EmbeddingService().generateEmbedding(
            embeddingText, purpose="knowledge_compile"
        )
        if objectType == "property":
            # Milvus 是同步 SDK ⇒ 走 async 入口（移出事件循环 + 集合级串行化）
            await self._ontology.syncEmbeddingAsync(
                ontologyId=entity.id,
                type="property",
                name=entity.property_name,
                alias=entity.property_alias,
                description=entity.description,
                embedding=vec,
            )
            # P3a 双写：v2 集合（带治理维度）。
            await self._ontology.syncEmbeddingToRegistryV2(
                ontologyId=entity.id,
                type="property",
                name=entity.property_name,
                alias=entity.property_alias,
                description=entity.description,
                embedding=vec,
                session=session,
            )
        else:
            # Milvus 是同步 SDK ⇒ 走 async 入口（移出事件循环 + 集合级串行化）
            await self._ontology.syncEmbeddingAsync(
                ontologyId=entity.id,
                type="metric",
                name=entity.metric_name,
                alias=entity.metric_alias,
                description=entity.agg_function,
                embedding=vec,
            )
            # P3a 双写：v2 集合（带治理维度）。
            await self._ontology.syncEmbeddingToRegistryV2(
                ontologyId=entity.id,
                type="metric",
                name=entity.metric_name,
                alias=entity.metric_alias,
                description=entity.agg_function,
                embedding=vec,
                session=session,
            )
        return CompileRoleResult(
            role=_ROLE_VECTOR, status=_STATUS_SUCCESS, detail=f"{objectType} 向量已同步"
        )

    # ------------------------------------------------------------------
    # 角色 3：SQL Metadata 编译器（PG KpiCatalog 挂靠刷新）
    # ------------------------------------------------------------------

    async def _compileSqlMetadata(
        self, session: AsyncSession, objectType: str, entity
    ) -> CompileRoleResult:
        """metric → 刷新其挂靠 KpiCatalog 的匹配缓存；class/property 无此产物。"""
        if objectType != "metric":
            return CompileRoleResult(
                role=_ROLE_SQL_METADATA,
                status=_STATUS_SKIPPED,
                detail=f"{objectType} 无 SQL Metadata 编译产物",
            )
        rows = (
            await session.execute(
                select(KpiCatalog).where(KpiCatalog.metric_id == entity.id)
            )
        ).scalars().all()
        if not rows:
            return CompileRoleResult(
                role=_ROLE_SQL_METADATA,
                status=_STATUS_SKIPPED,
                detail="metric 未挂靠 kpi_catalog 行",
            )
        codes = [row.kpi_code for row in rows]
        cache = get_kpi_match_cache()
        for row in rows:
            # 同时传 kpiId：只按 code 失效摘不掉「改名后旧 code」的残留条目（C1）
            await cache.refreshOne(session, row.kpi_code, kpiId=row.id)
        # B2：治理契约对账（只读附加工序）——失败不阻断编译（主产物是缓存刷新）
        try:
            await reconcileKpiContract(session, self._audit, entity, rows)
        except Exception as exc:  # noqa: BLE001 - 对账失败不影响编译角色成败
            logger.warning(
                "KPI 契约对账失败（不阻断编译）metric_id=%d: %s", entity.id, exc
            )
        return CompileRoleResult(
            role=_ROLE_SQL_METADATA,
            status=_STATUS_SUCCESS,
            detail=f"已刷新 KPI 匹配缓存: {','.join(codes)}",
        )

    # ------------------------------------------------------------------
    # reconcile：三库对账巡检（只读）+ audit_history 落库
    # ------------------------------------------------------------------

    async def reconcile(self, session: AsyncSession) -> ReconcileSummary:
        """三库 count 比对（只读）：不一致即 warning，结果落 audit_history。"""
        warnings: list[str] = []
        pgCounts = await self._safePgCounts(session, warnings)
        neo4jCounts = self._safeStoreCounts(
            self._countNeo4j, "neo4j", warnings
        )
        milvusCounts = self._safeStoreCounts(
            self._countMilvus, "milvus", warnings
        )
        warnings.extend(self._compareCounts(pgCounts, neo4jCounts, milvusCounts))
        summary = ReconcileSummary(
            pg_counts=pgCounts,
            neo4j_counts=neo4jCounts,
            milvus_counts=milvusCounts,
            warnings=tuple(warnings),
        )
        await self._audit.record(
            session,
            entity_type=_RECONCILE_ENTITY_TYPE,
            entity_id=_RECONCILE_ENTITY_ID,
            action="CREATE",
            actor=_RECONCILE_ACTOR,
            after=summary.toDict(),
        )
        await session.commit()
        logger.info("知识三库对账完成: %s", summary.toDict())
        return summary

    async def _safePgCounts(
        self, session: AsyncSession, warnings: list[str]
    ) -> Mapping[str, int] | None:
        try:
            return await self._countPg(session)
        except Exception as exc:  # noqa: BLE001 - 巡检不因单库不可达而中断
            warnings.append(
                _MSG_RECONCILE_STORE_UNAVAILABLE.format(store="pg", error=exc)
            )
            return None

    def _safeStoreCounts(
        self, countFn, storeName: str, warnings: list[str]
    ) -> Mapping[str, int] | None:
        try:
            return countFn()
        except Exception as exc:  # noqa: BLE001 - 巡检不因单库不可达而中断
            warnings.append(
                _MSG_RECONCILE_STORE_UNAVAILABLE.format(store=storeName, error=exc)
            )
            return None

    @staticmethod
    def _compareCounts(*storeCounts: Mapping[str, int] | None) -> list[str]:
        """逐类型三方比对：可用库之间 count 不一致即 warning。

        KPI 走**两两**比对（kpi_published↔milvus、kpi_total↔neo4j），
        **刻意不进** `_TYPE_TO_BUSINESS_OBJECT` 的三方循环 —— 那张表同时被
        统一 ID 解析（unified_id 形如 obj:{type}:{id}）复用，把 KPI 卷进去会
        波及那边的守卫。口径说明见 _countPg 的注释。
        """
        mismatches: list[str] = []
        stores = dict(zip(("pg", "neo4j", "milvus"), storeCounts, strict=True))
        for objectType in _TYPE_TO_BUSINESS_OBJECT:
            values = {
                name: counts[objectType]
                for name, counts in zip(("pg", "neo4j", "milvus"), storeCounts, strict=True)
                if counts is not None
            }
            if len(set(values.values())) > 1:
                rendered = ", ".join(f"{name}={count}" for name, count in values.items())
                mismatches.append(
                    _MSG_RECONCILE_MISMATCH.format(object_type=objectType, counts=rendered)
                )
        pgCounts = stores.get("pg") or {}
        for pgKey, storeName in (
            ("kpi_published", "milvus"),
            ("kpi_total", "neo4j"),
        ):
            storeMap = stores.get(storeName) or {}
            pgValue = pgCounts.get(pgKey)
            storeValue = storeMap.get("kpi")
            if pgValue is None or storeValue is None:
                # 该侧不可用或缺 kpi 键 ⇒ 跳过，不误报
                continue
            if pgValue != storeValue:
                mismatches.append(
                    _MSG_RECONCILE_MISMATCH.format(
                        object_type=pgKey,
                        counts=f"pg={pgValue}, {storeName}={storeValue}",
                    )
                )
        return mismatches

    @staticmethod
    async def _countPg(session: AsyncSession) -> dict[str, int]:
        """PG 三类本体行数（真源；类与 listClasses 同口径排除软删墓碑）。"""
        counts: dict[str, int] = {}
        for objectType, model in _TYPE_TO_MODEL.items():
            stmt = select(func.count(model.id))
            if model is OntologyClass:
                stmt = stmt.where(OntologyClass.valid_to.is_(None))
            counts[objectType] = (await session.execute(stmt)).scalar_one()
        # D3：KPI 向量只索引 PUBLISHED（与 KPI 匹配缓存同口径）⇒ 向量侧对
        # kpi_published；KPI 转 DRAFT/DEPRECATED 时删向量但**图节点保留**
        # ⇒ 图侧对 kpi_total。
        # status 用字面量而非 KpiStatus 枚举：避免本模块在 import 期与枚举耦合。
        counts["kpi_published"] = int(
            (
                await session.execute(
                    select(func.count(KpiCatalog.id)).where(
                        KpiCatalog.status == "PUBLISHED"
                    )
                )
            ).scalar_one()
        )
        counts["kpi_total"] = int(
            (await session.execute(select(func.count(KpiCatalog.id)))).scalar_one()
        )
        return counts

    @staticmethod
    def _countNeo4j() -> dict[str, int]:
        """Neo4j 本体节点数（Class/Property/Metric/KpiCatalog label）。"""
        return {
            "class": len(neo4j.getClassIds()),
            "property": len(neo4j.getPropertyIds()),
            "metric": len(neo4j.listNodesByLabel("Metric")),
            # D3：KPI 转 DRAFT/DEPRECATED 时图节点保留 ⇒ 对齐 PG 的 kpi_total
            "kpi": len(neo4j.getKpiCatalogIds()),
        }

    @staticmethod
    def _countMilvus() -> dict[str, int]:
        """Milvus 4-collection 行数（只读 num_entities；缺集合计 0）。"""
        _connect()
        counts: dict[str, int] = {}
        for objectType, collectionName in _TYPE_TO_COLLECTION.items():
            counts[objectType] = _milvusCollectionCount(collectionName)
        # KPI 集合单独追加：不进 _TYPE_TO_COLLECTION（那张表只映射 class/property/metric）
        counts["kpi"] = _milvusCollectionCount(_KPI_COLLECTION_NAME)
        return counts

    # ------------------------------------------------------------------
    # 每日调度纯函数（借 agent_scheduler_service 模式：croniter）
    # ------------------------------------------------------------------

    @staticmethod
    def nextReconcileRun(fromTime: datetime) -> datetime:
        """fromTime 之后的下一个每日对账触发时刻（严格大于，UTC aware）。"""
        return croniter(_DAILY_RECONCILE_CRON, fromTime).get_next(datetime)

    @staticmethod
    def isReconcileDue(lastRunAt: datetime | None, now: datetime) -> bool:
        """从未跑过立即到期；否则过了上一个触发点即到期。"""
        if lastRunAt is None:
            return True
        return KnowledgeCompilerService.nextReconcileRun(lastRunAt) <= now


def _milvusCollectionCount(collectionName: str) -> int:
    """单个 Milvus 集合行数；集合缺失视为 0（交由 mismatch warning 呈现）。"""
    from pymilvus import Collection, utility

    if not utility.has_collection(collectionName, using=_connAlias()):
        logger.warning(_MSG_RECONCILE_MISSING_COLLECTION.format(collection=collectionName))
        return 0
    return Collection(collectionName, using=_connAlias()).num_entities


__all__ = [
    "CompileObjectResult",
    "CompileRoleResult",
    "KnowledgeCompilerService",
    "ReconcileSummary",
    "parseUnifiedId",
]
