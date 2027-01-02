"""repair_procurement_binding_org_key — 补齐采购只读两侧绑定的**组织键**属性绑定。

## 解决什么

待到货 / 催货 / 到货跟踪走 `procurement_query_utils.resolveQueryBindingCapabilities`：
它要求订单行与收货行两侧**解析出同一个组织键属性名**，否则抛
`BINDING_MISSING_ORG_KEY`（422，fail-closed，不猜跨组织同号）。

生产实测（2027-01-02）：订单行类 `DWD_PURCHASE_ORDER_DTL` 的生效属性绑定含
`COM_CODE` ⇒ 解析为 `COM_CODE`；收货行类 `DWD_GOODS_RECEIPT_DTL` 的生效属性绑定
**只有 5 条**（`PO_NO` / `PO_LINE_NO` / `RCV_DATE` / `RCV_QTY_STU` / `ITEM_DESC`）
⇒ 收货侧一个候选组织键都没命中 ⇒ `receiptOrg(None) != orgProperty(COM_CODE)`
⇒ 采购只读面整体 422（`GET /procurement/pending-delivery/summary`）。

本地 5433 同款绑定有 41 条（含 `COM_CODE`）⇒ 两侧同为 `COM_CODE` ⇒ 不报。

## 为什么必须「建新版本」而不是直接加一行

`ProcurementBindingService._assertParentEditable`：父源绑定**已确认** ⇒
其属性绑定子集合**冻结**（版本冻结点，防止绕过复合键序号连续性闸门）
⇒ 改绑只能「失效现役行 → 建新候选 → 补属性绑定 → 逐条确认 → 确认源绑定」。

## 脚本口径（与仓内既有判定同源，不另立规则）

- 组织键候选名单与顺序**从 `app.services.procurement_query_utils` 导入**，脚本不抄名单；
- 报告里的「生效绑定」= 该源绑定下**已确认 + 未失效**的属性绑定（与
  `ontology_binding_resolver._compileBinding` 的取数口径一致）；
- 只补**组织键**这一个缺口：收货侧单位属性**不补**（收货侧单位可选；补了反而可能触发
  `BINDING_UNIT_KEY_MISMATCH`）；订单侧行状态键**不补**（源表无该列，属数据治理）；
- 补完仍缺什么（行状态键 / 单位键）由脚本在结尾**如实列出** ⇒ 不假装修好了。

## 幂等与可回滚

- 幂等：两侧组织键已一致 ⇒ 报告「无需修复」并退出 0；
  上一轮中途失败留下的**候选源绑定**会被识别并续做（不新建第二个）。
- 可回滚：修复前把「旧源绑定 id + 其子属性绑定 id」写进快照 JSON；
  `rollback` 子命令按快照精确还原（先失效新绑定，再把旧绑定与其子行 `valid_to` 置回 NULL）。

## 用法

```bash
# 只读报告（默认）：现状 / 缺口 / 计划做什么
python -m scripts.repair_procurement_binding_org_key

# 正式修复（写库；生产库需显式 --allow-prod-write）
python -m scripts.repair_procurement_binding_org_key \
  --apply --allow-prod-write \
  --snapshot-out /app/backups/repair_procurement_binding_org_key.json

# 回滚（按快照精确还原）
python -m scripts.repair_procurement_binding_org_key \
  --allow-prod-write rollback --snapshot-file /app/backups/repair_procurement_binding_org_key.json
```

退出码：0 = 已达目标状态（或无需修复）；2 = 组织键已对齐但仍有其它口径缺口；
1 = 执行失败（数据库/校验错误，详情见 stdout/stderr）。
"""

from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import getSettings
from app.domain.models import OntologyClass, OntologyProperty
from app.domain.procurement_binding_models import (
    ProcurementPropertyBinding,
    ProcurementSourceBinding,
)
from app.schemas.procurement_binding import PropertyBindingCreate, SourceBindingCreate
from app.services.audit_service import AuditService
from app.services.ontology_binding_resolver import ResolvedBinding
from app.services.procurement_binding_service import ProcurementBindingService
from app.services.procurement_query_utils import (
    ORG_PROPERTY_CANDIDATES,
    ProcurementCapabilityError,
    resolveProcurementCapabilities,
)
from scripts.kpi_metric_db_guard import assertSafeTarget, maskDsn

__all__ = ["main"]

#: 默认目标类（收货行）与对照类（订单行）。
DEFAULT_TARGET_CLASS = "DWD_GOODS_RECEIPT_DTL"
DEFAULT_PEER_CLASS = "DWD_PURCHASE_ORDER_DTL"

#: 采购只读只认 THBI 数据源（`ontology_binding_resolver` 的硬闸同值）。
THBI_DATASOURCE_ID = 1

#: 绑定角色：本体类 → 物理表的主绑定。
BINDING_ROLE_BASE = "BASE"

#: 审计实体名（与表名一致，便于按表反查）。
SOURCE_ENTITY = "procurement_source_binding"
PROPERTY_ENTITY = "procurement_property_binding"

_audit = AuditService()


@dataclass(frozen=True)
class _PropertySpec:
    """一条属性绑定规格（本体属性 → 物理列）。"""

    property_id: int
    property_name: str
    source_column: str
    key_ordinal: int | None
    transform_expression: str | None


def _now() -> datetime:
    return datetime.now(UTC)


def _firstBound(properties: dict[str, str], candidates: tuple[str, ...]) -> str | None:
    """候选名单里**第一个**命中绑定属性名的（与仓内判定同口径、同顺序）。"""
    for name in candidates:
        if name in properties:
            return name
    return None


async def _loadClassRow(
    session: AsyncSession, className: str
) -> OntologyClass | None:
    """取生效中的本体类行（未墓碑 + 版本最高）。"""
    rows = (
        await session.execute(
            select(OntologyClass)
            .where(
                OntologyClass.class_name == className,
                OntologyClass.valid_to.is_(None),
            )
            .order_by(OntologyClass.version.desc())
        )
    ).scalars().all()
    return rows[0] if rows else None


async def _loadActiveSourceBinding(
    session: AsyncSession, classId: int
) -> ProcurementSourceBinding | None:
    """取生效中（已确认 + 未失效）的 BASE 源绑定。"""
    return (
        await session.execute(
            select(ProcurementSourceBinding).where(
                ProcurementSourceBinding.class_id == classId,
                ProcurementSourceBinding.datasource_id == THBI_DATASOURCE_ID,
                ProcurementSourceBinding.binding_role == BINDING_ROLE_BASE,
                ProcurementSourceBinding.is_candidate.is_(False),
                ProcurementSourceBinding.valid_to.is_(None),
            )
        )
    ).scalars().first()


async def _loadCandidateSourceBinding(
    session: AsyncSession, classId: int
) -> ProcurementSourceBinding | None:
    """取未失效的**候选** BASE 源绑定（上一轮中断的续做入口）。"""
    return (
        await session.execute(
            select(ProcurementSourceBinding).where(
                ProcurementSourceBinding.class_id == classId,
                ProcurementSourceBinding.datasource_id == THBI_DATASOURCE_ID,
                ProcurementSourceBinding.binding_role == BINDING_ROLE_BASE,
                ProcurementSourceBinding.is_candidate.is_(True),
                ProcurementSourceBinding.valid_to.is_(None),
            )
        )
    ).scalars().first()


async def _loadEffectivePropertySpecs(
    session: AsyncSession, sourceBindingId: int
) -> list[_PropertySpec]:
    """读该源绑定下**已确认 + 未失效**的属性绑定（= 读路径真正消费的那批）。"""
    rows = (
        await session.execute(
            select(
                ProcurementPropertyBinding.id,
                ProcurementPropertyBinding.property_id,
                OntologyProperty.property_name,
                ProcurementPropertyBinding.source_column,
                ProcurementPropertyBinding.key_ordinal,
                ProcurementPropertyBinding.transform_expression,
            )
            .join(
                OntologyProperty,
                OntologyProperty.id == ProcurementPropertyBinding.property_id,
            )
            .where(
                ProcurementPropertyBinding.source_binding_id == sourceBindingId,
                ProcurementPropertyBinding.is_candidate.is_(False),
                ProcurementPropertyBinding.valid_to.is_(None),
            )
            .order_by(ProcurementPropertyBinding.id)
        )
    ).all()
    return [
        _PropertySpec(
            property_id=row[1],
            property_name=row[2],
            source_column=row[3],
            key_ordinal=row[4],
            transform_expression=row[5],
        )
        for row in rows
    ]


async def _loadAllPropertySpecs(
    session: AsyncSession, sourceBindingId: int
) -> list[_PropertySpec]:
    """读该源绑定下的**全部**未失效属性绑定（含未确认的候选）。

    用于「续做」场景：候选源绑定上的属性绑定还没确认，报告口径的
    「已确认 + 未失效」读不到它们，但它们已经占用了 (source_binding_id, property_id)
    唯一键 ⇒ 建行时必须跳过，否则撞冲突。
    """
    rows = (
        await session.execute(
            select(
                ProcurementPropertyBinding.id,
                ProcurementPropertyBinding.property_id,
                OntologyProperty.property_name,
                ProcurementPropertyBinding.source_column,
                ProcurementPropertyBinding.key_ordinal,
                ProcurementPropertyBinding.transform_expression,
            )
            .join(
                OntologyProperty,
                OntologyProperty.id == ProcurementPropertyBinding.property_id,
            )
            .where(
                ProcurementPropertyBinding.source_binding_id == sourceBindingId,
                ProcurementPropertyBinding.valid_to.is_(None),
            )
            .order_by(ProcurementPropertyBinding.id)
        )
    ).all()
    return [
        _PropertySpec(
            property_id=row[1],
            property_name=row[2],
            source_column=row[3],
            key_ordinal=row[4],
            transform_expression=row[5],
        )
        for row in rows
    ]


async def _loadPropertyBindingIds(
    session: AsyncSession, sourceBindingId: int
) -> tuple[int, ...]:
    """读该源绑定下的属性绑定行 id（回滚时精确还原用）。"""
    rows = (
        await session.execute(
            select(ProcurementPropertyBinding.id).where(
                ProcurementPropertyBinding.source_binding_id == sourceBindingId,
                ProcurementPropertyBinding.valid_to.is_(None),
            )
        )
    ).scalars().all()
    return tuple(rows)


async def _findClassProperty(
    session: AsyncSession, classId: int, propertyName: str
) -> OntologyProperty | None:
    """在指定类里找同名本体属性（且有物理列）。"""
    return (
        await session.execute(
            select(OntologyProperty).where(
                OntologyProperty.class_id == classId,
                OntologyProperty.property_name == propertyName,
                OntologyProperty.source_column.is_not(None),
            )
        )
    ).scalars().first()


def _toResolvedBinding(
    classRow: OntologyClass, source: ProcurementSourceBinding, specs: list[_PropertySpec]
) -> ResolvedBinding:
    """按解析器同口径拼一个 `ResolvedBinding`（仅供能力判定，不落库）。

    为什么自己拼而不调 `resolveBinding`：本脚本要在「源绑定已失效 / 只有候选态」的
    中间态也能给出报告（`resolveBinding` 对「没有生效绑定」会 fail-closed 抛错）。
    取数口径与 `_compileBinding` 一致：已确认 + 未失效的属性绑定。
    """
    return ResolvedBinding(
        className=classRow.class_name,
        datasourceId=source.datasource_id,
        schemaName=source.schema_name,
        sourceTable=source.source_table,
        columns={spec.property_name: spec.source_column for spec in specs},
    )


async def _report(
    session: AsyncSession, targetClass: str, peerClass: str
) -> dict[str, Any]:
    """只读现状报告：两侧组织键、缺口清单、目标类绑定情况。"""
    targetRow = await _loadClassRow(session, targetClass)
    peerRow = await _loadClassRow(session, peerClass)
    if targetRow is None or peerRow is None:
        raise RuntimeError(
            f"本体类不存在或已墓碑：target={targetClass} peer={peerClass}"
        )
    targetSource = await _loadActiveSourceBinding(session, targetRow.id)
    peerSource = await _loadActiveSourceBinding(session, peerRow.id)
    targetSpecs = (
        await _loadEffectivePropertySpecs(session, targetSource.id)
        if targetSource
        else []
    )
    peerSpecs = (
        await _loadEffectivePropertySpecs(session, peerSource.id) if peerSource else []
    )
    targetColumns = {spec.property_name: spec.source_column for spec in targetSpecs}
    peerColumns = {spec.property_name: spec.source_column for spec in peerSpecs}
    targetOrg = _firstBound(targetColumns, ORG_PROPERTY_CANDIDATES)
    peerOrg = _firstBound(peerColumns, ORG_PROPERTY_CANDIDATES)
    missing: list[str] = []
    if targetSource is not None and peerSource is not None:
        try:
            resolveProcurementCapabilities(
                _toResolvedBinding(peerRow, peerSource, peerSpecs),
                _toResolvedBinding(targetRow, targetSource, targetSpecs),
            )
        except ProcurementCapabilityError as exc:
            missing = list(exc.missing)
    return {
        "targetClass": targetClass,
        "peerClass": peerClass,
        "targetBindingId": targetSource.id if targetSource else None,
        "peerBindingId": peerSource.id if peerSource else None,
        "targetPropertyCount": len(targetSpecs),
        "peerPropertyCount": len(peerSpecs),
        "targetOrgKey": targetOrg,
        "peerOrgKey": peerOrg,
        "orgKeyAligned": bool(targetOrg) and targetOrg == peerOrg,
        "missingReasons": missing,
        "candidateOrgProperties": list(ORG_PROPERTY_CANDIDATES),
    }


async def _apply(
    session: AsyncSession,
    service: ProcurementBindingService,
    targetClass: str,
    peerClass: str,
    actor: str,
) -> dict[str, Any]:
    """执行修复：失效旧绑定 → 建候选 → 补属性 → 逐条确认 → 确认源。"""
    targetRow = await _loadClassRow(session, targetClass)
    peerRow = await _loadClassRow(session, peerClass)
    if targetRow is None or peerRow is None:
        raise RuntimeError("本体类不存在或已墓碑")
    peerSource = await _loadActiveSourceBinding(session, peerRow.id)
    if peerSource is None:
        raise RuntimeError("对照类没有生效的 BASE 源绑定")
    peerSpecs = await _loadEffectivePropertySpecs(session, peerSource.id)
    peerColumns = {spec.property_name: spec.source_column for spec in peerSpecs}
    peerOrgKey = _firstBound(peerColumns, ORG_PROPERTY_CANDIDATES)
    if peerOrgKey is None:
        raise RuntimeError(
            f"对照类 {peerClass} 未解析出组织键（候选 {list(ORG_PROPERTY_CANDIDATES)} "
            "全无命中）⇒ 无法自动补齐（需人工指定属性名）"
        )
    targetSource = await _loadActiveSourceBinding(session, targetRow.id)
    if targetSource is not None:
        targetSpecs = await _loadEffectivePropertySpecs(session, targetSource.id)
        targetColumns = {spec.property_name: spec.source_column for spec in targetSpecs}
        if _firstBound(targetColumns, ORG_PROPERTY_CANDIDATES) == peerOrgKey:
            # 已对齐 ⇒ 幂等返回（不失效、不新建、不写库）
            print(
                f"repair: 两侧组织键已一致（{peerOrgKey}）⇒ 无需修复"
                f"（现役源绑定 id={targetSource.id}）"
            )
            return {
                "newSourceBindingId": targetSource.id,
                "createdPropertyBindings": 0,
                "reusedCandidate": False,
                "oldSourceBindingId": None,
                "oldPropertyBindingIds": [],
                "skipped": True,
            }
    orgProperty = await _findClassProperty(session, targetRow.id, peerOrgKey)
    if orgProperty is None:
        raise RuntimeError(
            f"目标类 {targetClass} 没有名为 {peerOrgKey} 的本体属性（或其没有物理列）"
            "⇒ 无法建属性绑定；需先做本体属性治理（上游源表是否真有该列）。"
        )
    candidate = await _loadCandidateSourceBinding(session, targetRow.id)
    reused = candidate is not None
    oldBindingId: int | None = None
    oldPropertyIds: tuple[int, ...] = ()
    carryOver: list[_PropertySpec] = []
    if candidate is not None:
        # 上一轮中断：候选绑定上已有（未确认的）属性绑定 ⇒ 以它为准续做
        carryOver = await _loadAllPropertySpecs(session, candidate.id)
        print(
            f"repair: 发现未完成的候选源绑定 id={candidate.id}"
            f"（已有 {len(carryOver)} 条属性绑定）⇒ 续做（不新建）"
        )
    else:
        old = await _loadActiveSourceBinding(session, targetRow.id)
        if old is None:
            raise RuntimeError("目标类没有生效的 BASE 源绑定，无法自动修复")
        oldBindingId = old.id
        oldPropertyIds = await _loadPropertyBindingIds(session, old.id)
        carryOver = await _loadEffectivePropertySpecs(session, old.id)
        await service.expireSourceBinding(session, old.id, actor=actor)
        candidate = await service.createSourceBinding(
            session,
            SourceBindingCreate(
                class_id=targetRow.id,
                datasource_id=THBI_DATASOURCE_ID,
                schema_name=old.schema_name,
                source_table=old.source_table,
                binding_role=old.binding_role,
                filter_expression=old.filter_expression,
                filter_allowlist=list(old.filter_allowlist or []),
            ),
            actor=actor,
        )
        print(
            f"repair: 已失效旧源绑定 id={old.id}，新建候选源绑定 id={candidate.id}"
            f"（沿用 {len(carryOver)} 条生效属性绑定）"
        )
    existingNames = {spec.property_name for spec in carryOver}
    if peerOrgKey in existingNames:
        print(f"repair: 组织键属性 {peerOrgKey} 已在绑定中，无需补")
    else:
        print(f"repair: 补建组织键属性绑定 {peerOrgKey} → {orgProperty.source_column}")
    plan = list(carryOver)
    if peerOrgKey not in existingNames:
        plan.append(
            _PropertySpec(
                property_id=orgProperty.id,
                property_name=peerOrgKey,
                source_column=str(orgProperty.source_column),
                key_ordinal=None,
                transform_expression=None,
            )
        )
    # 续做场景：候选绑定上已有的属性绑定**不能重建**
    # （(source_binding_id, property_id) 唯一索引会撞）。
    alreadyBound = {
        spec.property_id for spec in await _loadAllPropertySpecs(session, candidate.id)
    }
    # 键序号必须**从 1 起连续**建（service 在建行时查前缀齐全）⇒ 键列在前、
    # 序号升序；非键列（key_ordinal=None）排后。
    plan.sort(
        key=lambda spec: (
            spec.key_ordinal is None,
            spec.key_ordinal or 0,
            spec.property_name,
        )
    )
    created = 0
    for spec in plan:
        if spec.property_id in alreadyBound:
            continue
        await service.createPropertyBinding(
            session,
            candidate.id,
            PropertyBindingCreate(
                property_id=spec.property_id,
                source_column=spec.source_column,
                key_ordinal=spec.key_ordinal,
                transform_expression=spec.transform_expression,
            ),
            actor=actor,
        )
        created += 1
    print(f"repair: 新建属性绑定 {created} 条（候选源绑定 id={candidate.id}）")
    pending = (
        await session.execute(
            select(ProcurementPropertyBinding).where(
                ProcurementPropertyBinding.source_binding_id == candidate.id,
                ProcurementPropertyBinding.valid_to.is_(None),
                ProcurementPropertyBinding.is_candidate.is_(True),
            )
        )
    ).scalars().all()
    for binding in pending:
        await service.confirmPropertyBinding(
            session, candidate.id, binding.id, actor=actor
        )
    print(f"repair: 已确认属性绑定 {len(pending)} 条")
    await service.confirmSourceBinding(session, candidate.id, actor=actor)
    print(f"repair: 已确认源绑定 id={candidate.id}（reused={reused}）")
    return {
        "newSourceBindingId": candidate.id,
        "createdPropertyBindings": created,
        "reusedCandidate": reused,
        "oldSourceBindingId": oldBindingId,
        "oldPropertyBindingIds": list(oldPropertyIds),
        "skipped": False,
    }


async def _rollback(
    session: AsyncSession,
    service: ProcurementBindingService,
    snapshot: dict[str, Any],
    actor: str,
) -> None:
    """按快照还原：失效新绑定 → 把旧绑定与其子行 valid_to 置回 NULL。"""
    oldId = int(snapshot["sourceBindingId"])
    old = await session.get(ProcurementSourceBinding, oldId)
    if old is None:
        raise RuntimeError(f"快照里的旧源绑定 id={oldId} 不存在")
    newId = snapshot.get("newSourceBindingId")
    if newId is not None:
        newBinding = await session.get(ProcurementSourceBinding, int(newId))
        if newBinding is not None and newBinding.valid_to is None:
            await service.expireSourceBinding(session, int(newId), actor=actor)
            print(f"repair: 已失效新源绑定 id={newId}")
    propertyIds = [int(item) for item in snapshot.get("propertyBindingIds", [])]
    restored = 0
    for propertyId in propertyIds:
        row = await session.get(ProcurementPropertyBinding, propertyId)
        if row is None or row.valid_to is None:
            continue
        before = {"validTo": row.valid_to.isoformat()}
        row.valid_to = None
        await _audit.record(
            session,
            entity_type=PROPERTY_ENTITY,
            entity_id=row.id,
            action="UPDATE",
            actor=actor,
            before=before,
            after={"validTo": None},
        )
        restored += 1
    if restored:
        await session.commit()
        print(f"repair: 已还原属性绑定 {restored} 条（valid_to → NULL）")
    if old.valid_to is not None:
        before = {"validTo": old.valid_to.isoformat()}
        old.valid_to = None
        await _audit.record(
            session,
            entity_type=SOURCE_ENTITY,
            entity_id=old.id,
            action="UPDATE",
            actor=actor,
            before=before,
            after={"validTo": None},
        )
        await session.commit()
        print(f"repair: 已还原源绑定 id={old.id}（valid_to → NULL）")
    else:
        print(f"repair: 源绑定 id={old.id} 本就生效，无需还原")


def _parseArgs(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.repair_procurement_binding_org_key",
        description="补齐采购只读两侧绑定的组织键属性绑定（默认只读报告）",
    )
    parser.add_argument(
        "--apply", action="store_true", help="真正写库（默认只读报告）"
    )
    parser.add_argument(
        "--allow-prod-write",
        action="store_true",
        help="目标是正式库 qa_metadata 时必须显式确认",
    )
    parser.add_argument("--target-class", default=DEFAULT_TARGET_CLASS)
    parser.add_argument("--peer-class", default=DEFAULT_PEER_CLASS)
    parser.add_argument("--actor", default="m1-b-confirm", help="审计确认人（≤64 字符）")
    parser.add_argument("--snapshot-out", default=None, help="修复前快照 JSON 落盘路径")
    parser.add_argument("--snapshot-file", default=None, help="回滚用快照 JSON 路径")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("rollback", help="按快照回滚")
    return parser.parse_args(argv)


async def _runCli(args: argparse.Namespace) -> int:
    settings = getSettings()
    url = settings.databaseUrl
    writes = bool(args.apply) or args.command == "rollback"
    # 白名单校验（库名必须在 qa_metadata / qa_metadata_test* 内）。
    # ⚠️ 报告模式是**只读**，不要求 --allow-prod-write（否则运维连「看一眼现状」
    # 都做不了）；写库（--apply / rollback）碰到正式库才强制显式确认。
    dbName = assertSafeTarget(url, allowProdWrite=True)
    if writes and dbName == "qa_metadata" and not args.allow_prod_write:
        raise RuntimeError(
            "目标是正式库 qa_metadata：写库必须显式加 --allow-prod-write"
        )
    print(
        f"repair_procurement_binding_org_key: targetDb={dbName} "
        f"dsn={maskDsn(url)} mode={args.command or 'report'}"
    )
    engine = create_async_engine(url, echo=False)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    service = ProcurementBindingService()
    try:
        if args.command == "rollback":
            if not args.snapshot_file:
                raise RuntimeError("rollback 需要 --snapshot-file")
            snapshot = json.loads(Path(args.snapshot_file).read_text(encoding="utf-8"))
            async with factory() as session:
                await _rollback(session, service, snapshot, args.actor)
            return 0
        async with factory() as session:
            report = await _report(session, args.target_class, args.peer_class)
            print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
            if not args.apply:
                print("repair: 只读报告（未写库）；加 --apply 执行修复")
                return 0
            if report["orgKeyAligned"]:
                print("repair: 两侧组织键已一致，无需修复")
                return 0
            outcome = await _apply(
                session,
                service,
                args.target_class,
                args.peer_class,
                args.actor,
            )
            after = await _report(session, args.target_class, args.peer_class)
            print(json.dumps(after, ensure_ascii=False, indent=2, sort_keys=True))
            if args.snapshot_out and outcome.get("oldSourceBindingId"):
                snapshot = {
                    "sourceBindingId": outcome["oldSourceBindingId"],
                    "propertyBindingIds": outcome["oldPropertyBindingIds"],
                    "newSourceBindingId": outcome["newSourceBindingId"],
                    "actor": args.actor,
                    "createdAt": _now().isoformat(),
                }
                Path(args.snapshot_out).parent.mkdir(parents=True, exist_ok=True)
                Path(args.snapshot_out).write_text(
                    json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                print(f"repair: 快照已写入 {args.snapshot_out}")
            if not after["orgKeyAligned"]:
                print("repair: ⚠️ 组织键仍未对齐，请看报告")
                return 1
            print("repair: ✅ 组织键已对齐")
            if after["missingReasons"]:
                print(
                    "repair: 仍有其它口径缺口（需上游源表补列或业务裁决）："
                    + ", ".join(after["missingReasons"])
                )
                return 2
            return 0
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    args = _parseArgs(argv)
    if not args.apply and args.command != "rollback":
        args.command = "report"
    try:
        return asyncio.run(_runCli(args))
    except SystemExit as exc:
        print(f"repair: ❌ {exc}")
        return 1
    except Exception as exc:  # noqa: BLE001 - CLI 顶层：任何失败都要给可读结论
        print(f"repair: ❌ 执行失败：{exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
