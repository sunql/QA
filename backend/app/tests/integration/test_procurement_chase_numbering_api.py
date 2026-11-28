"""催货单编号落库（真实 PostgreSQL + 完整 API 链路，2026-11-28 编号体系改造）。

覆盖（每条都是会咬人的失败模式）：

1. **业务单号落库**：`POST /from-pending` 建出的草稿，`chase_no` = 8 位年月日
   + 4 位日内流水（12 位数字），`request_no` = `P` + 14 位时间戳 + 3 位秒内流水
   （共 18 位）—— 日期口径是**业务日（UTC+8）**，不是 UTC 日；
2. **同批多张单共享批次号**：按供应商分组出的多张单，`request_no` 相同；
3. **同批多张单单号各不相同**：`chase_no` 互不相同 ⇒ 守住「先取号再写行 +
   取号前 flush」的顺序（顺序反了 ⇒ 第二张单拿到重复号）；
4. **存量行两列为 NULL**：迁移 0174 不回填 ⇒ 手工造的旧行两列仍是 NULL
   （展示回落 UUID 前 8 位）；
5. **单号唯一**：DB 层 `ix_chase_draft_no` 是 UNIQUE ⇒ 重复单号落库时
   IntegrityError（响亮失败），而不是静默写进两条一样的单号。

⚠️ 本文件**依赖迁移 0174 已落地**（`chase_no` / `request_no` 两列存在）——
集成夹具启动时会跑 `alembic upgrade head`（与生产同路径）⇒ 自动满足。
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.domain.models import ProcurementChaseDraft
from app.tests.integration.test_procurement_chase_api import _seedOntologyAndBindings

ADMIN = {"X-User-Id": "chase-admin", "X-User-Roles": "admin"}

#: 业务时区（UTC+8）——单号/批次号的日期口径（与取号模块同口径）
_BIZ = timezone(timedelta(hours=8))

_SUPPLIER_A = "Q1630"
_SUPPLIER_B = "Q202"
_SUPPLIER_A_KEY = 900123456
_SUPPLIER_B_KEY = 900123457

_CHASE_NO_PATTERN = re.compile(r"^\d{8}\d{4}$")
_REQUEST_NO_PATTERN = re.compile(r"^P\d{8}\d{6}\d{3}$")


def _pendingRow(poNo: str, poLine: str, supplierCode: str) -> dict:
    """adapter 桩返回的欠交行（大写键 = Oracle 形态）。"""
    return {
        "PO_NO": poNo,
        "PO_LINE_NO": poLine,
        "ITEM_CODE": "M001",
        "SUPPLIER_CODE": supplierCode,
        "ORDERED_QTY": 12.0,
        "RECEIVED_QTY": 2.0,
        "OPEN_QTY": 10.0,
        "EXPECTED_DATE": "2026-11-20",
        "OVERDUE_DAYS": 5,
    }


class _StubAdapter:
    """回查桩：两行、**两个不同供应商** ⇒ 一次创建出两张单（多批号/多单号场景）。"""

    def __init__(self) -> None:
        self.sqls: list[str] = []

    async def execute_read_only(self, sql: str, *, maxRows: int | None = None) -> list[dict]:
        self.sqls.append(sql)
        return [
            _pendingRow("PO1", "1", _SUPPLIER_A),
            _pendingRow("PO2", "1", _SUPPLIER_B),
        ]

    async def dispose(self) -> None:  # pragma: no cover
        return None


@pytest.fixture()
async def stubAdapter(monkeypatch: pytest.MonkeyPatch) -> _StubAdapter:
    """把回查链路的 adapter / 数据源加载打桩（SQL 照发，回查管线真跑）。"""
    adapter = _StubAdapter()
    import app.services.procurement_chase_lookup as lookup

    async def fakeLoad(dsId, ds):
        from types import SimpleNamespace

        return SimpleNamespace(
            id=dsId, type="oracle", host="h", port=1521,
            database_name="X", username="U", password_encrypted="x",
            is_active=True,
        )

    monkeypatch.setattr(lookup, "adapterFor", lambda dsId, ds: adapter)
    monkeypatch.setattr(lookup, "loadActiveDatasource", fakeLoad)
    from app.services import pending_delivery_query as pdq

    monkeypatch.setattr(pdq, "loadActiveDatasource", fakeLoad, raising=False)
    return adapter


async def _seedTwoSuppliers(dbSession) -> None:
    """种两个供应商的统一映射 ⇒ 一次创建出两张单（幂等，可重复调用）。"""
    from app.domain.models import EntityMapping

    for code, key in ((_SUPPLIER_A, _SUPPLIER_A_KEY), (_SUPPLIER_B, _SUPPLIER_B_KEY)):
        existing = (
            await dbSession.execute(
                select(EntityMapping).where(
                    EntityMapping.entity_type == "SUPPLIER",
                    EntityMapping.enterprise_code == code,
                )
            )
        ).scalars().first()
        if existing is None:
            dbSession.add(
                EntityMapping(
                    entity_type="SUPPLIER",
                    enterprise_key=key,
                    enterprise_code=code,
                    source_system="ERP",
                    source_key=code,
                    source_code=code,
                    match_rule="MAPPING",
                )
            )
    await dbSession.commit()


async def _createTwoDrafts(
    client: AsyncClient, dbSession, stubAdapter: _StubAdapter
) -> list[ProcurementChaseDraft]:
    """走完整 HTTP 链路创建两张单（两个供应商）⇒ 返回落库的两行。"""
    await _seedOntologyAndBindings(dbSession)
    await _seedTwoSuppliers(dbSession)
    resp = await client.post(
        "/api/v1/procurement/chase/from-pending",
        headers=ADMIN,
        json={
            "lines": [
                {"poNo": "PO1", "poLine": "1"},
                {"poNo": "PO2", "poLine": "1"},
            ],
            "notes": "编号体系改造用例",
        },
    )
    assert resp.status_code == 201, resp.text
    assert len(resp.json()["drafts"]) == 2, resp.text
    rows = (
        await dbSession.execute(
            select(ProcurementChaseDraft).order_by(ProcurementChaseDraft.id)
        )
    ).scalars().all()
    assert len(rows) == 2, rows
    return list(rows)


@pytest.mark.asyncio
class TestChaseNumbering:
    async def test_created_drafts_carry_chase_no_and_request_no(
        self, client: AsyncClient, dbSession, stubAdapter: _StubAdapter
    ) -> None:
        """新建的催货单两列都有值，且**格式**符合编号体系。"""
        rows = await _createTwoDrafts(client, dbSession, stubAdapter)
        for row in rows:
            assert row.chase_no is not None, "业务单号不应为空"
            assert _CHASE_NO_PATTERN.fullmatch(row.chase_no), row.chase_no
            assert row.request_no is not None, "批次号不应为空"
            assert _REQUEST_NO_PATTERN.fullmatch(row.request_no), row.request_no

    async def test_numbering_uses_business_day_not_utc_day(
        self, client: AsyncClient, dbSession, stubAdapter: _StubAdapter
    ) -> None:
        """单号的日期口径是**业务日（UTC+8）** ⇒ 与用户看到的当天日历一致。

        ⚠️ 断言用「请求前后两个业务日」的集合 ⇒ 跨零点/跨秒不会假红。
        """
        bizBefore = datetime.now(_BIZ).strftime("%Y%m%d")
        rows = await _createTwoDrafts(client, dbSession, stubAdapter)
        bizAfter = datetime.now(_BIZ).strftime("%Y%m%d")
        allowed = {bizBefore, bizAfter}
        for row in rows:
            assert row.chase_no is not None
            assert row.request_no is not None
            assert row.chase_no[:8] in allowed, row.chase_no
            assert row.request_no[1:9] in allowed, row.request_no

    async def test_drafts_of_same_batch_share_request_no(
        self, client: AsyncClient, dbSession, stubAdapter: _StubAdapter
    ) -> None:
        """同一批次出的多张单**共享**同一个批次号。"""
        rows = await _createTwoDrafts(client, dbSession, stubAdapter)
        requestNos = {row.request_no for row in rows}
        assert len(requestNos) == 1, f"同批应共享批次号，实得 {requestNos}"

    async def test_drafts_of_same_batch_get_distinct_chase_no(
        self, client: AsyncClient, dbSession, stubAdapter: _StubAdapter
    ) -> None:
        """同批多张单的**业务单号互不相同**。

        守住「先取号再写行 + 取号前 flush」的顺序：顺序反了（先写行再取号）
        ⇒ 第二张单会算出与第一张相同的号。
        """
        rows = await _createTwoDrafts(client, dbSession, stubAdapter)
        chaseNos = [row.chase_no for row in rows]
        assert len(set(chaseNos)) == 2, f"同批的单号不应重复，实得 {chaseNos}"

    async def test_legacy_rows_keep_both_columns_null(
        self, client: AsyncClient, dbSession, stubAdapter: _StubAdapter
    ) -> None:
        """迁移 0174 **不回填** ⇒ 存量行两列仍是 NULL（展示回落 UUID 前 8 位）。"""
        from uuid import uuid4

        legacy = ProcurementChaseDraft(
            chase_draft_id=uuid4(),
            version=1,
            status="DRAFT",
            request_id="CHASE-legacy",
            supplier_enterprise_key=_SUPPLIER_A_KEY,
            supplier_code=_SUPPLIER_A,
            expected_reply_deadline=datetime.now(UTC) + timedelta(days=3),
            payload_json={"lines": []},
            payload_hash="0" * 64,
            idempotency_key=f"legacy-{uuid4().hex}",
            created_by="admin",
        )
        dbSession.add(legacy)
        await dbSession.flush()
        assert legacy.chase_no is None
        assert legacy.request_no is None
        await dbSession.rollback()

    async def test_duplicate_chase_no_is_rejected_by_unique_index(
        self, client: AsyncClient, dbSession, stubAdapter: _StubAdapter
    ) -> None:
        """DB 层兜底：重复的 `chase_no` 落库 ⇒ IntegrityError（不是静默写进去）。

        取号逻辑出偏差（并发/事务边界错）时，这是最后一道防线。
        """
        from uuid import uuid4

        def _row(chaseNo: str, suffix: str) -> ProcurementChaseDraft:
            return ProcurementChaseDraft(
                chase_draft_id=uuid4(),
                version=1,
                status="DRAFT",
                request_id="CHASE-dup",
                chase_no=chaseNo,
                request_no=f"P202601010000000{suffix}",
                supplier_enterprise_key=_SUPPLIER_A_KEY,
                supplier_code=_SUPPLIER_A,
                expected_reply_deadline=datetime.now(UTC) + timedelta(days=3),
                payload_json={"lines": []},
                payload_hash="0" * 64,
                idempotency_key=f"dup-{uuid4().hex}",
                created_by="admin",
            )

        dbSession.add(_row("202601010001", "01"))
        await dbSession.commit()
        dbSession.add(_row("202601010001", "02"))
        with pytest.raises(IntegrityError):
            await dbSession.flush()
        await dbSession.rollback()
