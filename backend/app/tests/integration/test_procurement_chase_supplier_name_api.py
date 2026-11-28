"""催货单列表/详情返回供应商名称 + 新编号字段（真实 PostgreSQL + 完整 API 链路）。

覆盖（每条都是会咬人的失败模式）：

1. **列表带供应商名**：MDM 目录里查得到 ⇒ `supplierName` 是名称；
2. **列表带新编号字段**：`chaseNo` / `requestNo` 出现在响应里（存量行才是 NULL）；
3. **批量查（无 N+1）**：两张单 ⇒ `loadMdmDirectory` **只被调用一次**
   （带全部编码）—— 逐条查会在列表变长时把目录查询放大成 N 次；
4. **查不到 ⇒ 回落**：`loadMdmDirectory` 返回空 ⇒ `supplierName` 为 None
   （前端回落显示编码），**不报错**；
5. **MDM 查询抛异常 ⇒ 列表不失败**：仍 200，`supplierName` 为 None
   （供应商名只是展示字段，目录读故障不能把整张列表打成 500）；
6. **详情同样带名**：详情也查一次目录并填入；
7. **详情在 MDM 异常时仍 200**；
8. **幂等复用单保留自己的批次号**：`createDraftFromPending` 命中幂等键
   （`reused=True`）时，那张单保留**它自己原来的** `request_no`；本次请求
   新算的批次号被丢弃 ⇒ 响应里的 `requestNo` **可能早于**本次请求的批次。
   列表/详情返回各单**自己**的 `request_no`（不是本次请求的）—— 这是正确
   语义，**不要**为了「同批一致」去改写既有单。
"""

from __future__ import annotations

from datetime import datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.domain.models import EntityMapping
from app.domain.procurement_chase_models import ProcurementChaseDraft
from app.services.procurement_chase_numbering import BUSINESS_TZ
from app.tests.integration.test_procurement_chase_api import _seedOntologyAndBindings

ADMIN = {"X-User-Id": "chase-admin", "X-User-Roles": "admin"}

_SUPPLIER_A = "Q1630"
_SUPPLIER_B = "Q202"
_SUPPLIER_A_KEY = 900123456
_SUPPLIER_B_KEY = 900123457
_SUPPLIER_A_NAME = "青岛海信家电有限公司"
_SUPPLIER_B_NAME = "上海联信电子科技有限公司"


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
    """回查桩：两个供应商 ⇒ 一次创建出两张单。"""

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


async def _seedSuppliers(dbSession) -> None:
    """种两个供应商的统一映射（**带 name** ⇒ MDM 目录能查到名称）。"""
    for code, key, name in (
        (_SUPPLIER_A, _SUPPLIER_A_KEY, _SUPPLIER_A_NAME),
        (_SUPPLIER_B, _SUPPLIER_B_KEY, _SUPPLIER_B_NAME),
    ):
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
                    name=name,
                )
            )
    await dbSession.commit()


async def _createDrafts(
    client: AsyncClient, dbSession, stubAdapter: _StubAdapter
) -> list[dict]:
    """走完整 HTTP 链路创建两张单（两个供应商）⇒ 返回响应里的 drafts。"""
    await _seedOntologyAndBindings(dbSession)
    await _seedSuppliers(dbSession)
    resp = await client.post(
        "/api/v1/procurement/chase/from-pending",
        headers=ADMIN,
        json={
            "lines": [
                {"poNo": "PO1", "poLine": "1"},
                {"poNo": "PO2", "poLine": "1"},
            ],
            "notes": "供应商名称用例",
        },
    )
    assert resp.status_code == 201, resp.text
    drafts = resp.json()["drafts"]
    assert len(drafts) == 2, resp.text
    return drafts


@pytest.fixture()
async def seeded_chase_draft(
    client: AsyncClient, dbSession, stubAdapter: _StubAdapter
) -> list[dict]:
    """两张催货单（A/B 两个供应商）—— 走真实 HTTP 创建链路。"""
    return await _createDrafts(client, dbSession, stubAdapter)


@pytest.fixture()
def mdmCalls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, ...]]:
    """记录 `loadMdmDirectory` 的每次调用（codes 元组）⇒ 验「批量、无 N+1」。"""
    from app.services.entity_mapping_names import loadMdmDirectory as realLoad

    calls: list[tuple[str, ...]] = []

    async def spy(session, *, entityType, codes):
        calls.append(tuple(codes))
        return await realLoad(session, entityType=entityType, codes=codes)

    monkeypatch.setattr(
        "app.api.v1.procurement_chase.loadMdmDirectory", spy
    )
    return calls


def _byCode(drafts: list[dict]) -> dict[str, dict]:
    return {item["supplierCode"]: item for item in drafts}


@pytest.mark.asyncio
class TestSupplierNameInList:
    async def test_list_includes_supplier_name(
        self, client: AsyncClient, seeded_chase_draft: list[dict]
    ) -> None:
        """列表里每张单都带 MDM 目录里的供应商名称。"""
        resp = await client.get(
            "/api/v1/procurement/chase/drafts", headers=ADMIN
        )
        assert resp.status_code == 200, resp.text
        items = _byCode(resp.json())
        assert items[_SUPPLIER_A]["supplierName"] == _SUPPLIER_A_NAME
        assert items[_SUPPLIER_B]["supplierName"] == _SUPPLIER_B_NAME

    async def test_list_includes_numbering_fields(
        self, client: AsyncClient, seeded_chase_draft: list[dict]
    ) -> None:
        """新建的单带 `chaseNo` / `requestNo`（存量行才可能是 NULL）。"""
        resp = await client.get(
            "/api/v1/procurement/chase/drafts", headers=ADMIN
        )
        assert resp.status_code == 200, resp.text
        for item in resp.json():
            assert item.get("chaseNo"), item
            assert item.get("requestNo"), item

    async def test_create_response_includes_supplier_name(
        self, client: AsyncClient, dbSession, stubAdapter: _StubAdapter
    ) -> None:
        """创建响应里的单也带供应商名（与列表/详情同一口径）。"""
        drafts = _byCode(await _createDrafts(client, dbSession, stubAdapter))
        assert drafts[_SUPPLIER_A]["supplierName"] == _SUPPLIER_A_NAME
        assert drafts[_SUPPLIER_B]["supplierName"] == _SUPPLIER_B_NAME

    async def test_list_queries_mdm_directory_once(
        self, client: AsyncClient, seeded_chase_draft: list[dict], mdmCalls
    ) -> None:
        """两张单 ⇒ 目录查询**只发生一次**（批量，无 N+1）。"""
        mdmCalls.clear()
        resp = await client.get(
            "/api/v1/procurement/chase/drafts", headers=ADMIN
        )
        assert resp.status_code == 200, resp.text
        assert len(resp.json()) == 2
        assert len(mdmCalls) == 1, f"目录查询应只发生一次，实得 {mdmCalls}"
        assert set(mdmCalls[0]) == {_SUPPLIER_A, _SUPPLIER_B}

    async def test_supplier_name_falls_back_to_none_when_mdm_missing(
        self, client: AsyncClient, seeded_chase_draft: list[dict], monkeypatch
    ) -> None:
        """MDM 查不到 ⇒ `supplierName` 为 None（前端回落编码），不报错。"""

        async def emptyLoad(session, *, entityType, codes):
            return {}

        monkeypatch.setattr(
            "app.api.v1.procurement_chase.loadMdmDirectory", emptyLoad
        )
        resp = await client.get(
            "/api/v1/procurement/chase/drafts", headers=ADMIN
        )
        assert resp.status_code == 200, resp.text
        for item in resp.json():
            assert item["supplierName"] is None

    async def test_list_survives_mdm_failure(
        self, client: AsyncClient, seeded_chase_draft: list[dict], monkeypatch
    ) -> None:
        """MDM 查询抛异常 ⇒ 列表**仍然 200**（供应商名只是展示字段）。"""

        async def boom(session, *, entityType, codes):
            raise RuntimeError("MDM 目录不可用")

        monkeypatch.setattr(
            "app.api.v1.procurement_chase.loadMdmDirectory", boom
        )
        resp = await client.get(
            "/api/v1/procurement/chase/drafts", headers=ADMIN
        )
        assert resp.status_code == 200, resp.text
        for item in resp.json():
            assert item["supplierName"] is None
            # 编号字段不受 MDM 故障影响
            assert item.get("chaseNo")


@pytest.mark.asyncio
class TestSupplierNameInDetail:
    async def test_detail_includes_supplier_name(
        self, client: AsyncClient, seeded_chase_draft: list[dict]
    ) -> None:
        """详情也查目录并填名。"""
        target = _byCode(seeded_chase_draft)[_SUPPLIER_A]
        resp = await client.get(
            f"/api/v1/procurement/chase/drafts/{target['chaseDraftId']}",
            headers=ADMIN,
        )
        assert resp.status_code == 200, resp.text
        draft = resp.json()["draft"]
        assert draft["supplierName"] == _SUPPLIER_A_NAME
        assert draft["chaseNo"] == target["chaseNo"]
        assert draft["requestNo"] == target["requestNo"]

    async def test_detail_survives_mdm_failure(
        self, client: AsyncClient, seeded_chase_draft: list[dict], monkeypatch
    ) -> None:
        """详情在 MDM 异常时仍 200（名回落 None）。"""

        async def boom(session, *, entityType, codes):
            raise RuntimeError("MDM 目录不可用")

        monkeypatch.setattr(
            "app.api.v1.procurement_chase.loadMdmDirectory", boom
        )
        target = _byCode(seeded_chase_draft)[_SUPPLIER_B]
        resp = await client.get(
            f"/api/v1/procurement/chase/drafts/{target['chaseDraftId']}",
            headers=ADMIN,
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["draft"]["supplierName"] is None


@pytest.mark.asyncio
class TestReusedDraftKeepsOwnRequestNo:
    async def test_reused_draft_keeps_its_own_request_no(
        self,
        client: AsyncClient,
        dbSession,
        stubAdapter: _StubAdapter,
    ) -> None:
        """幂等复用 ⇒ 既有单保留**自己原来的**批次号，本次新算的批次号被丢弃。

        ⚠️ **不依赖跨秒 sleep**：批次号 = ``P`` + 秒级时间戳 + **秒内流水**，
        同一秒内再取一个号也会拿到**不同的**号（流水 +1）⇒ 若实现把「本次请求的
        批次号」写回既有单，两条确定性断言（响应里的 `requestNo` 等于首次的值、
        落库的 `row.request_no` 等于首次的值）就能咬住，**不需要等 1.2 秒**。
        """
        payload = {
            "lines": [
                {"poNo": "PO1", "poLine": "1"},
                {"poNo": "PO2", "poLine": "1"},
            ],
            "notes": "幂等复用用例",
        }
        await _seedOntologyAndBindings(dbSession)
        await _seedSuppliers(dbSession)
        businessDayBefore = datetime.now(BUSINESS_TZ).strftime("%Y%m%d")
        first = await client.post(
            "/api/v1/procurement/chase/from-pending", headers=ADMIN, json=payload
        )
        assert first.status_code == 201, first.text
        firstDrafts = first.json()["drafts"]
        firstRequestNo = firstDrafts[0]["requestNo"]
        businessDayAfter = datetime.now(BUSINESS_TZ).strftime("%Y%m%d")

        second = await client.post(
            "/api/v1/procurement/chase/from-pending", headers=ADMIN, json=payload
        )
        assert second.status_code == 201, second.text
        secondDrafts = second.json()["drafts"]

        # 复用：同一张单
        assert [d["chaseDraftId"] for d in secondDrafts] == [
            d["chaseDraftId"] for d in firstDrafts
        ]
        # 保留的是**原来那个**批次号（不是本次请求新算的）
        assert secondDrafts[0]["requestNo"] == firstRequestNo
        # 批次号的日期段 = **业务日**（UTC+8，不是 UTC 日）
        assert firstRequestNo[1:9] in {businessDayBefore, businessDayAfter}
        # 落库的也是原批次号（没有被改写）
        rows = (
            await dbSession.execute(
                select(ProcurementChaseDraft).order_by(ProcurementChaseDraft.id)
            )
        ).scalars().all()
        assert len(rows) == 2, rows
        assert {row.request_no for row in rows} == {firstRequestNo}

        # 列表返回的也是各单**自己**的 request_no（不是本次请求的）
        listed = await client.get(
            "/api/v1/procurement/chase/drafts", headers=ADMIN
        )
        assert listed.status_code == 200, listed.text
        for item in listed.json():
            assert item["requestNo"] == firstRequestNo
