"""发布影响面评估（ONT-03 · V1.4 T04「展示 C3」+ T05「激活前重验」）。

为什么要有它
------------
「未经批准的变化不进入正式查询」的第二道保险：**切换前**必须知道这次切换
会碰到哪些下游（对象 / 指标 / 清单 / 应用 / 文档）。既有实现只回答
「快照本身是否合规」（`semantic_release_checks`），**不回答「切了会伤谁」**。

本模块提供**一次评估**（纯查询 + 纯计算，不写库）：

    assessReleaseImpact(session, baseline, candidate) -> ImpactAssessment

## 状态机（ImpactState）

======================  ==========================================  ==========
状态                    含义                                        阻断激活
======================  ==========================================  ==========
``VERIFIED_NO_IMPACT``  已核验，候选相对基线**没有**下游影响           否
``IMPACTED``            已核验，存在下游影响（条目在 ``items`` 里）    否
``UNKNOWN``             **无法核验**（读取失败 / 评估器异常）          **是**
``INCOMPLETE``          **核验不完整**（必需维度没算出来）            **是**
``TRUNCATED``           结果**被截断**（条目超过上限）                 **是**
======================  ==========================================  ==========

⇒ 「影响未知或不完整时禁用激活」是**服务端**判据（``blocksActivation``），
不依赖前端按钮是否置灰。

## 维度（dimension）与「必需维度」

维度 = 一类下游。**本模块本地可算**的三个：

- ``OBJECTS``：受影响类所挂的**业务对象**（``business_object.header_class_id``）；
- ``METRICS``：这些对象**显式挂载**的业务指标（``business_object_kpi`` → ``kpi_catalog``）；
- ``RELATIONS``：受影响类参与的**语义关系**（``ontology_relation``）。

**尚未可算**的三个（= 第五批 P1-05「C3 影响数据」的交付面）：

- ``LISTS``（催交清单等清单类下游）、``APPLICATIONS``（采购助手等应用）、
  ``DOCUMENTS``（文档引用）。

⚠️ 这三个维度**不是「已核验无影响」**，而是「**尚未核验**」⇒ 一律进
``pendingDimensions`` 并在响应里如实披露。**默认不阻断**激活：阻断它们
会让「P1-05 未交付 ⇒ 任何发布都发不出去」，而既有发布检查（发布闸门）
必须保留。⇒ 「必需维度」做成**显式常量**：P1-05 接入后把 ``LISTS`` /
``APPLICATIONS`` / ``DOCUMENTS`` 加进 ``REQUIRED_DIMENSIONS_DEFAULT`` 即可
立即生效，激活路径无需改动。

## 授权与「权限不可解析 ≠ 无依赖」（A01 · DENIED ≡ EMPTY）

影响面**在服务端按权威事实算**（不受调用方权限影响）⇒
「权限不可解析」**不可能**被当成「无依赖」：

- 计算只用 ``business_object`` / ``business_object_kpi`` / ``ontology_relation``
  三张**治理元数据**表，不做行级权限过滤；
- 行级裁剪只发生在**展示层**（``redactForActor``）：不可见条目被**替换成
  计数与占位说明**，不删除、不静默 ⇒ 调用方能区分「无影响」与「有但被裁剪」。

## 截断

条目数超过 ``MAX_IMPACT_ITEMS`` ⇒ 状态 ``TRUNCATED``（**不是** IMPACTED）
⇒ 阻断激活：截断掉的影响不可见 ⇒ 不能据此说「可以切」。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import (
    BusinessObject,
    BusinessObjectKpi,
    KpiCatalog,
    OntologyClass,
    OntologyRelation,
)
from app.services.semantic_diff_service import SECTION_CLASSES, diffManifests
from app.services.semantic_release_check_types import (
    RESULT_FAIL,
    RESULT_PASS,
    SEVERITY_ERROR,
    TARGET_RELEASE,
    PublishCheck,
)

logger = logging.getLogger(__name__)

#: 校验项编码（机器可读）——影响面核验结论落进 ``semantic_release_check``。
CHECK_IMPACT_ASSESSMENT = "IMPACT_ASSESSMENT"
#: 校验项名称（中文）。
ITEM_IMPACT_ASSESSMENT = "发布影响面核验"

# ---- 状态 ----
STATE_VERIFIED_NO_IMPACT = "VERIFIED_NO_IMPACT"
STATE_IMPACTED = "IMPACTED"
STATE_UNKNOWN = "UNKNOWN"
STATE_INCOMPLETE = "INCOMPLETE"
STATE_TRUNCATED = "TRUNCATED"

#: **阻断激活**的状态集合（fail-closed：无法核验 ⇒ 不许切）。
BLOCKING_STATES = frozenset({STATE_UNKNOWN, STATE_INCOMPLETE, STATE_TRUNCATED})

# ---- 维度 ----
DIMENSION_OBJECTS = "OBJECTS"
DIMENSION_METRICS = "METRICS"
DIMENSION_RELATIONS = "RELATIONS"
DIMENSION_LISTS = "LISTS"
DIMENSION_APPLICATIONS = "APPLICATIONS"
DIMENSION_DOCUMENTS = "DOCUMENTS"

#: 本模块**本地可算**的维度。
COMPUTED_DIMENSIONS = (
    DIMENSION_OBJECTS,
    DIMENSION_METRICS,
    DIMENSION_RELATIONS,
)

#: 第五批 P1-05「C3 影响数据」交付后才可算的维度（当前**尚未核验**）。
PENDING_C3_DIMENSIONS = (
    DIMENSION_LISTS,
    DIMENSION_APPLICATIONS,
    DIMENSION_DOCUMENTS,
)

#: 激活闸门的**必需维度**默认集合 = 本地可算的那三个。
#:
#: ⚠️ **不放** ``PENDING_C3_DIMENSIONS``：放了 ⇒ P1-05 未交付时任何发布都被
#: 阻断，既有发布检查（发布闸门）就形同虚设 ⇒ 违反「保留原有发布检查」。
#: P1-05 接入时把三个维度加进来即可**立即生效**（闸门读的是这个常量）。
REQUIRED_DIMENSIONS_DEFAULT = COMPUTED_DIMENSIONS

#: 一次评估最多返回多少条目（超限 ⇒ TRUNCATED ⇒ 阻断）。
MAX_IMPACT_ITEMS = 200

# ---- 条目种类 ----
KIND_OBJECT = "OBJECT"
KIND_METRIC = "METRIC"
KIND_RELATION = "RELATION"

#: 前端可访问路径（真实路由，见 ``frontend/src/App.tsx``）。
_PATH_OBJECT = "/business-objects/{code}"
_PATH_METRIC = "/kpi-catalog?kpiCode={kpiCode}"
_PATH_RELATION = "/ontology?relationId={id}"


@dataclass(frozen=True, slots=True)
class ImpactItem:
    """一条下游影响（不可变）。"""

    kind: str
    key: str
    label: str
    path: str
    #: 命中该条目的**变更类名**（可多个）⇒ 评审能看出「哪次改动打到了它」。
    classNames: tuple[str, ...] = ()
    #: 该条目**依附的业务对象** code ⇒ 展示层按它做可见性裁剪。
    ownerObjectCodes: tuple[str, ...] = ()

    def asJson(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "key": self.key,
            "label": self.label,
            "path": self.path,
            "classNames": list(self.classNames),
        }


@dataclass(frozen=True, slots=True)
class ImpactAssessment:
    """一次影响面评估的结论（不可变）。"""

    state: str
    coveredDimensions: tuple[str, ...] = ()
    pendingDimensions: tuple[str, ...] = ()
    items: tuple[ImpactItem, ...] = ()
    truncatedCount: int = 0
    changedClassNames: tuple[str, ...] = ()
    detail: str = ""

    @property
    def blocksActivation(self) -> bool:
        """是否**阻断激活**（服务端判据）。"""
        return self.state in BLOCKING_STATES

    def asJson(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "blocksActivation": self.blocksActivation,
            "coveredDimensions": list(self.coveredDimensions),
            "pendingDimensions": list(self.pendingDimensions),
            "items": [item.asJson() for item in self.items],
            "truncatedCount": self.truncatedCount,
            "changedClassNames": list(self.changedClassNames),
            "detail": self.detail,
        }


def impactCheck(assessment: ImpactAssessment) -> PublishCheck:
    """把影响面核验结论落成一条校验项（证据先行 ⇒ 可查）。

    ⚠️ **阻断只在服务端**：``blocksActivation`` 为真 ⇒ FAIL/ERROR ⇒ 闸门阻断。
    前端按钮置灰只是**表现**，不是判据。
    """
    return PublishCheck(
        code=CHECK_IMPACT_ASSESSMENT,
        item=ITEM_IMPACT_ASSESSMENT,
        severity=SEVERITY_ERROR,
        result=RESULT_FAIL if assessment.blocksActivation else RESULT_PASS,
        targetType=TARGET_RELEASE,
        detail=(
            f"{assessment.state}：{assessment.detail}"
            f"（已覆盖维度 {','.join(assessment.coveredDimensions) or '无'}；"
            f"尚未核验维度 {','.join(assessment.pendingDimensions) or '无'}）"
        ),
    )


def redactForActor(
    assessment: ImpactAssessment,
    *,
    visibleObjectCodes: frozenset[str] | None,
) -> tuple[ImpactAssessment, int]:
    """按调用方可见范围**服务端裁剪**条目。

    ⚠️ **裁剪只在展示层发生**：被裁掉的条目不会让结论从「有影响」变成
    「无影响」——状态保持原样，另附裁剪条数 ⇒ 调用方能区分
    「已核验无影响」与「有影响但部分不可见」。

    ``visibleObjectCodes=None`` ⇒ 调用方是管理员（不做裁剪）。
    条目**依附于业务对象**：依附对象全部可见才算可见；依附对象**未知**
    （空集）⇒ 保守裁剪（宁可少给，不可越权）。
    """
    if visibleObjectCodes is None:
        return assessment, 0
    kept: list[ImpactItem] = []
    redacted = 0
    for item in assessment.items:
        if not item.ownerObjectCodes:
            redacted += 1
            continue
        if all(code in visibleObjectCodes for code in item.ownerObjectCodes):
            kept.append(item)
        else:
            redacted += 1
    return (
        ImpactAssessment(
            state=assessment.state,
            coveredDimensions=assessment.coveredDimensions,
            pendingDimensions=assessment.pendingDimensions,
            items=tuple(kept),
            truncatedCount=assessment.truncatedCount,
            changedClassNames=assessment.changedClassNames,
            detail=assessment.detail,
        ),
        redacted,
    )


async def assessReleaseImpact(
    session: AsyncSession,
    *,
    baselineManifest: dict[str, Any] | None,
    candidateManifest: dict[str, Any],
    requiredDimensions: tuple[str, ...] = REQUIRED_DIMENSIONS_DEFAULT,
) -> ImpactAssessment:
    """评估「从基线切到候选」的下游影响。

    ⚠️ **异常一律降级为 ``UNKNOWN``**（fail-closed）：评估读不出来时
    「不知道有没有影响」必须阻断切换，而不是当成「没有影响」。
    """
    try:
        base = baselineManifest or {}
        changedClassNames = _changedClassNames(base, candidateManifest)
        missing = tuple(
            dimension
            for dimension in requiredDimensions
            if dimension not in COMPUTED_DIMENSIONS
        )
        if missing:
            return ImpactAssessment(
                state=STATE_INCOMPLETE,
                coveredDimensions=COMPUTED_DIMENSIONS,
                pendingDimensions=PENDING_C3_DIMENSIONS,
                detail=(
                    "必需维度尚未接入，影响面核验不完整：" + "、".join(missing)
                ),
            )
        if not changedClassNames:
            return ImpactAssessment(
                state=STATE_VERIFIED_NO_IMPACT,
                coveredDimensions=COMPUTED_DIMENSIONS,
                pendingDimensions=PENDING_C3_DIMENSIONS,
                detail="候选相对基线没有类级变更，未发现下游影响。",
            )
        items = await _collectImpactItems(session, changedClassNames)
        truncated = max(0, len(items) - MAX_IMPACT_ITEMS)
        kept = tuple(items[:MAX_IMPACT_ITEMS])
        if truncated:
            return ImpactAssessment(
                state=STATE_TRUNCATED,
                coveredDimensions=COMPUTED_DIMENSIONS,
                pendingDimensions=PENDING_C3_DIMENSIONS,
                items=kept,
                truncatedCount=truncated,
                changedClassNames=changedClassNames,
                detail=(
                    f"下游影响条目超过上限 {MAX_IMPACT_ITEMS}，已截断 {truncated} 条"
                    "（截断即不可见 ⇒ 不得据此放行切换）。"
                ),
            )
        return ImpactAssessment(
            state=STATE_IMPACTED if kept else STATE_VERIFIED_NO_IMPACT,
            coveredDimensions=COMPUTED_DIMENSIONS,
            pendingDimensions=PENDING_C3_DIMENSIONS,
            items=kept,
            truncatedCount=0,
            changedClassNames=changedClassNames,
            detail=(
                f"命中 {len(kept)} 条下游影响（类变更 {len(changedClassNames)} 个）。"
                if kept
                else "类级变更未命中任何已登记的下游对象。"
            ),
        )
    except Exception as exc:  # noqa: BLE001 - 评估失败必须 fail-closed
        logger.warning("影响面评估失败（按 UNKNOWN 阻断）", exc_info=True)
        return ImpactAssessment(
            state=STATE_UNKNOWN,
            coveredDimensions=(),
            pendingDimensions=PENDING_C3_DIMENSIONS,
            detail=f"影响面评估未能完成（{type(exc).__name__}）⇒ 按「影响未知」处理。",
        )


def _changedClassNames(
    base: dict[str, Any], candidate: dict[str, Any]
) -> tuple[str, ...]:
    """候选相对基线**变更涉及的类名**（按类分组，不按变更条数）。

    ⚠️ 类的**属性**变更也算「这个类变了」⇒ 该类的下游对象都要被报出来
    （任务书 C01：改「承诺交期」字段 ⇒ 逾期行数 / 催交清单 / 采购助手命中）。
    """
    diff = diffManifests(base, candidate)
    names: set[str] = set()
    for change in diff.changes:
        if change.section == SECTION_CLASSES:
            names.add(change.target)
            continue
        # 属性 / JOIN / 绑定条目的 target 形如 `Class.prop` 或 `Class#prop`。
        target = change.target
        for separator in (".", "#"):
            if separator in target:
                names.add(target.split(separator, 1)[0])
                break
    return tuple(sorted(names))


async def _collectImpactItems(
    session: AsyncSession, classNames: tuple[str, ...]
) -> list[ImpactItem]:
    """按变更类名收集下游影响条目（对象 / 指标 / 语义关系）。"""
    if not classNames:
        return []
    classRows = (
        await session.execute(
            select(OntologyClass.id, OntologyClass.class_name).where(
                OntologyClass.class_name.in_(classNames),
                OntologyClass.valid_to.is_(None),
            )
        )
    ).all()
    classIdByName = {row[1]: row[0] for row in classRows}
    nameByClassId = {classId: name for name, classId in classIdByName.items()}
    classIds = list(classIdByName.values())
    items: list[ImpactItem] = []
    if not classIds:
        return items

    # 对象行**连头类 id 一起取** ⇒ 命中类名不必二次反查（也不需要任何缓存）。
    objectRows = (
        await session.execute(
            select(
                BusinessObject.code,
                BusinessObject.name,
                BusinessObject.header_class_id,
            ).where(BusinessObject.header_class_id.in_(classIds))
        )
    ).all()
    classNameByObjectCode: dict[str, str] = {}
    for code, name, headerClassId in objectRows:
        className = nameByClassId.get(headerClassId)
        if className is None:
            continue
        classNameByObjectCode[code] = className
        items.append(
            ImpactItem(
                kind=KIND_OBJECT,
                key=code,
                label=name or code,
                path=_PATH_OBJECT.format(code=code),
                classNames=(className,),
                ownerObjectCodes=(code,),
            )
        )

    objectCodes = sorted(classNameByObjectCode)
    if objectCodes:
        metricRows = (
            await session.execute(
                select(
                    BusinessObjectKpi.bo_code,
                    BusinessObjectKpi.kpi_id,
                    KpiCatalog.kpi_code,
                    KpiCatalog.kpi_name,
                )
                .join(KpiCatalog, KpiCatalog.id == BusinessObjectKpi.kpi_id)
                .where(BusinessObjectKpi.bo_code.in_(objectCodes))
            )
        ).all()
        for boCode, kpiId, kpiCode, kpiName in metricRows:
            items.append(
                ImpactItem(
                    kind=KIND_METRIC,
                    key=str(kpiId),
                    label=kpiName or kpiCode or str(kpiId),
                    path=_PATH_METRIC.format(kpiCode=kpiCode or kpiId),
                    classNames=(classNameByObjectCode.get(boCode, ""),),
                    ownerObjectCodes=(boCode,),
                )
            )

    relationRows = (
        await session.execute(
            select(
                OntologyRelation.id,
                OntologyRelation.source_class_id,
                OntologyRelation.target_class_id,
                OntologyRelation.relation_type,
            ).where(
                (OntologyRelation.source_class_id.in_(classIds))
                | (OntologyRelation.target_class_id.in_(classIds))
            )
        )
    ).all()
    for relationId, sourceId, targetId, relationType in relationRows:
        touched = tuple(
            sorted(
                {
                    name
                    for name in (
                        nameByClassId.get(sourceId),
                        nameByClassId.get(targetId),
                    )
                    if name
                }
            )
        )
        owners = tuple(
            sorted(
                code
                for code, className in classNameByObjectCode.items()
                if className in touched
            )
        )
        items.append(
            ImpactItem(
                kind=KIND_RELATION,
                key=str(relationId),
                label=f"{nameByClassId.get(sourceId, sourceId)}"
                f"-[{relationType}]->{nameByClassId.get(targetId, targetId)}",
                path=_PATH_RELATION.format(id=relationId),
                classNames=touched,
                ownerObjectCodes=owners,
            )
        )
    return items
