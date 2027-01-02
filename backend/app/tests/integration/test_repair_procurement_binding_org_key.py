"""repair_procurement_binding_org_key 脚本的修复逻辑测试（真实 PG + 真实服务层）。

覆盖生产实测到的场景（2027-01-02）：
- 订单行类绑定含组织键 ``COM_CODE``；收货行类绑定**只有工具必需属性**（无组织键）
  ⇒ 报告：两侧组织键不对齐 + 缺口含 ``BINDING_MISSING_ORG_KEY``；
- 执行修复后：收货行**新版本**绑定含同名组织键 ⇒ 两侧对齐；
- 幂等：再跑一次报告 ⇒ 已对齐（无需修复）；
- 回滚：按快照还原 ⇒ 旧绑定重新生效、旧子属性绑定恢复；
- 目标类没有同名组织属性 ⇒ 明确报错（不猜、不乱绑）。

用真实 PG（5434 测试库）+ 真实 `ProcurementBindingService`（含审计与版本冻结闸门），
不 mock 服务层 ⇒ 覆盖「父已确认 ⇒ 子集合冻结 ⇒ 必须建新版本」这条真规则。
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.domain.enums import DataSourceType
from app.domain.models import DataSource, OntologyClass, OntologyProperty
from app.domain.procurement_binding_models import (
    ProcurementPropertyBinding,
    ProcurementSourceBinding,
)
from app.services.procurement_binding_service import ProcurementBindingService
from scripts.repair_procurement_binding_org_key import (
    _apply,
    _loadActiveSourceBinding,
    _loadClassRow,
    _report,
    _rollback,
)

ORDER_CLASS = "DWD_PURCHASE_ORDER_DTL"
RECEIPT_CLASS = "DWD_GOODS_RECEIPT_DTL"
THBI_DATASOURCE_ID = 1
ACTOR = "repair-test"

#: 收货行侧「只有工具必需属性」= 生产实测的缺口形态。
RECEIPT_MINIMAL_PROPERTIES: tuple[str, ...] = (
    "PO_NO",
    "PO_LINE_NO",
    "RCV_DATE",
    "RCV_QTY_STU",
    "ITEM_DESC",
)


async def _seedDatasource(session) -> DataSource:
    """建 THBI 数据源（id 固定为 1，脚本按 id 直取）。"""
    existing = await session.get(DataSource, THBI_DATASOURCE_ID)
    if existing is not None:
        return existing
    row = DataSource(
        id=THBI_DATASOURCE_ID,
        name="THBI Oracle",
        type=DataSourceType.ORACLE,
        host="oracle-thbi.internal",
        port=1521,
        database_name="THBI",
        username="THBI",
        password_encrypted="placeholder",
        is_active=True,
        table_acl_enabled=True,
    )
    session.add(row)
    await session.commit()
    return row


async def _seedClass(
    session, className: str, propertyNames: tuple[str, ...]
) -> OntologyClass:
    """建本体类 + 同名物理列属性（``source_column`` = 属性名）。"""
    cls = OntologyClass(
        class_name=className,
        source_table=className,
        version=1,
        created_by="repair-test",
    )
    session.add(cls)
    await session.flush()
    for propertyName in propertyNames:
        session.add(
            OntologyProperty(
                class_id=cls.id,
                property_name=propertyName,
                data_type="string",
                is_primary_key=False,
                is_foreign_key=False,
                source_column=propertyName,
            )
        )
    await session.commit()
    return cls


async def _seedBinding(
    session, cls: OntologyClass, propertyNames: tuple[str, ...]
) -> ProcurementSourceBinding:
    """建**已确认生效**的 BASE 源绑定 + 同名属性绑定（组织键缺哪条就不建哪条）。"""
    source = ProcurementSourceBinding(
        class_id=cls.id,
        datasource_id=THBI_DATASOURCE_ID,
        schema_name="THBI",
        source_table=cls.source_table,
        binding_role="BASE",
        is_candidate=False,
        confirmed_by=ACTOR,
        confirmed_time=datetime.now(UTC),
    )
    session.add(source)
    await session.flush()
    for propertyName in propertyNames:
        prop = (
            await session.execute(
                select(OntologyProperty).where(
                    OntologyProperty.class_id == cls.id,
                    OntologyProperty.property_name == propertyName,
                )
            )
        ).scalars().first()
        session.add(
            ProcurementPropertyBinding(
                source_binding_id=source.id,
                property_id=prop.id,
                source_column=propertyName,
                key_ordinal=None,
                is_candidate=False,
                confirmed_by=ACTOR,
                confirmed_time=datetime.now(UTC),
            )
        )
    await session.commit()
    return source


@pytest.mark.asyncio
class TestRepairOrgKeyBinding:
    """补齐收货行侧组织键属性绑定。"""

    async def _seedGap(self, session) -> None:
        """造生产同款缺口：订单行有 COM_CODE，收货行只有 5 条必需属性。"""
        await _seedDatasource(session)
        orderCls = await _seedClass(
            session, ORDER_CLASS, ("PO_NO", "COM_CODE", "LINE_STATUS")
        )
        receiptCls = await _seedClass(
            session,
            RECEIPT_CLASS,
            (*RECEIPT_MINIMAL_PROPERTIES, "COM_CODE", "LINE_STATUS"),
        )
        await _seedBinding(
            session, orderCls, ("PO_NO", "COM_CODE", "LINE_STATUS")
        )
        await _seedBinding(session, receiptCls, RECEIPT_MINIMAL_PROPERTIES)

    async def test_report_detects_missing_org_key(self, dbSession) -> None:
        """报告：收货行无组织键 ⇒ 两侧不对齐 + 缺口含 BINDING_MISSING_ORG_KEY。"""
        await self._seedGap(dbSession)
        report = await _report(dbSession, RECEIPT_CLASS, ORDER_CLASS)
        assert report["peerOrgKey"] == "COM_CODE"
        assert report["targetOrgKey"] is None
        assert report["orgKeyAligned"] is False
        assert "BINDING_MISSING_ORG_KEY" in report["missingReasons"]

    async def test_apply_creates_new_version_with_org_key(self, dbSession) -> None:
        """修复：旧绑定失效、新版本含同名组织键 ⇒ 两侧对齐（父冻结规则被真实触发）。"""
        await self._seedGap(dbSession)
        oldBinding = await _loadActiveSourceBinding(
            dbSession, (await _loadClassRow(dbSession, RECEIPT_CLASS)).id
        )
        assert oldBinding is not None
        outcome = await _apply(
            dbSession, ProcurementBindingService(), RECEIPT_CLASS, ORDER_CLASS, ACTOR
        )
        assert outcome["oldSourceBindingId"] == oldBinding.id
        assert outcome["newSourceBindingId"] != oldBinding.id
        # 旧绑定已失效（软失效，不删行）
        await dbSession.refresh(oldBinding)
        assert oldBinding.valid_to is not None
        report = await _report(dbSession, RECEIPT_CLASS, ORDER_CLASS)
        assert report["targetOrgKey"] == "COM_CODE"
        assert report["orgKeyAligned"] is True

    async def test_apply_is_idempotent(self, dbSession) -> None:
        """幂等：已对齐后再跑修复 ⇒ 报告「无需修复」，不产生新版本。"""
        await self._seedGap(dbSession)
        await _apply(
            dbSession, ProcurementBindingService(), RECEIPT_CLASS, ORDER_CLASS, ACTOR
        )
        report = await _report(dbSession, RECEIPT_CLASS, ORDER_CLASS)
        assert report["orgKeyAligned"] is True
        newId = report["targetBindingId"]
        outcome = await _apply(
            dbSession, ProcurementBindingService(), RECEIPT_CLASS, ORDER_CLASS, ACTOR
        )
        # 已对齐时 CLI 层会提前返回；这里直接调 _apply 也不应新建第二个绑定版本
        assert outcome["newSourceBindingId"] == newId

    async def test_rollback_restores_previous_binding(self, dbSession) -> None:
        """回滚：新绑定失效 + 旧绑定与其子行恢复生效 ⇒ 回到缺口原状。"""
        await self._seedGap(dbSession)
        receiptCls = await _loadClassRow(dbSession, RECEIPT_CLASS)
        oldBinding = await _loadActiveSourceBinding(dbSession, receiptCls.id)
        oldPropertyIds = tuple(
            (
                await dbSession.execute(
                    select(ProcurementPropertyBinding.id).where(
                        ProcurementPropertyBinding.source_binding_id == oldBinding.id,
                        ProcurementPropertyBinding.valid_to.is_(None),
                    )
                )
            ).scalars().all()
        )
        outcome = await _apply(
            dbSession, ProcurementBindingService(), RECEIPT_CLASS, ORDER_CLASS, ACTOR
        )
        await _rollback(
            dbSession,
            ProcurementBindingService(),
            {
                "sourceBindingId": oldBinding.id,
                "propertyBindingIds": list(oldPropertyIds),
                "newSourceBindingId": outcome["newSourceBindingId"],
            },
            ACTOR,
        )
        await dbSession.refresh(oldBinding)
        assert oldBinding.valid_to is None
        restored = (
            await dbSession.execute(
                select(ProcurementPropertyBinding.id).where(
                    ProcurementPropertyBinding.source_binding_id == oldBinding.id,
                    ProcurementPropertyBinding.valid_to.is_(None),
                )
            )
        ).scalars().all()
        assert set(restored) == set(oldPropertyIds)
        report = await _report(dbSession, RECEIPT_CLASS, ORDER_CLASS)
        assert report["targetOrgKey"] is None
        assert report["orgKeyAligned"] is False

    async def test_apply_fails_when_target_lacks_org_property(self, dbSession) -> None:
        """目标类本体属性里没有同名组织属性 ⇒ 明确报错（不猜、不乱绑）。"""
        await _seedDatasource(session=dbSession)
        orderCls = await _seedClass(dbSession, ORDER_CLASS, ("PO_NO", "COM_CODE"))
        receiptCls = await _seedClass(
            dbSession, RECEIPT_CLASS, RECEIPT_MINIMAL_PROPERTIES
        )
        await _seedBinding(dbSession, orderCls, ("PO_NO", "COM_CODE"))
        await _seedBinding(dbSession, receiptCls, RECEIPT_MINIMAL_PROPERTIES)
        with pytest.raises(RuntimeError, match="COM_CODE"):
            await _apply(
                dbSession,
                ProcurementBindingService(),
                RECEIPT_CLASS,
                ORDER_CLASS,
                ACTOR,
            )
