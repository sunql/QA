"""ONT-01 本体门户与对象目录验收（V1.1）.

当前覆盖：T01 核实目录基线（ORM 查询数 10 vs 30 条对象）。
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import BusinessObject, OntologyClass
from app.infrastructure import database as dbModule
from app.services.business_object_registry import businessObjectRegistry

pytestmark = pytest.mark.asyncio


async def _addObjects(
    dbSession: AsyncSession, *, count: int, start: int
) -> None:
    """追加 count 个业务对象（每个对象一个独立 header 类 —— 唯一索引）。"""
    for i in range(start, start + count):
        cls = OntologyClass(
            class_name=f"ONT01CLS{i}", created_by="ont01", version=1
        )
        dbSession.add(cls)
        await dbSession.flush()
        code = f"ONT01{i:03d}"
        dbSession.add(
            BusinessObject(
                code=code,
                name=f"对象{i}",
                header_class_id=cls.id,
                primary_domain_id="PROCUREMENT",
                graph_label=f"ONT01CLS{i}",
            )
        )
        await dbSession.flush()
        await businessObjectRegistry.reloadOne(dbSession, code)
    await dbSession.commit()


async def _measureList(
    client: AsyncClient, dbSession: AsyncSession, *, total: int
) -> tuple[int, int, int]:
    """把对象补到 total 个，调列表接口，返回 (对象数, 总 SQL 数, attached 查询数)。"""
    existing = (
        await dbSession.execute(select(BusinessObject.code))
    ).scalars().all()
    missing = total - len(existing)
    if missing > 0:
        await _addObjects(dbSession, count=missing, start=len(existing) + 1000)
    engine = dbModule.getEngine()
    seen: list[str] = []

    def _record(conn, cursor, statement, params, context, executemany):
        seen.append(" ".join(statement.split()))

    event.listen(engine.sync_engine, "before_cursor_execute", _record)
    try:
        resp = await client.get("/api/v1/business-objects")
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", _record)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    attachedQueries = [
        s for s in seen if "business_object_domain" in s.lower() and "select" in s.lower()
    ]
    return len(body), len(seen), len(attachedQueries)


class TestT01Baseline:
    """T01：目录基线（ORM 查询数随对象数线性增长 = N+1）。"""

    async def test_query_count_for_10_vs_30_objects(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        n10, total10, attached10 = await _measureList(client, dbSession, total=10)
        n30, total30, attached30 = await _measureList(client, dbSession, total=30)
        print(
            f"\n[ONT-01 T01] 10 objects: returned={n10} sql={total10} attachedSelects={attached10}"
            f"\n[ONT-01 T01] 30 objects: returned={n30} sql={total30} attachedSelects={attached30}"
        )
        assert n10 == 10
        assert n30 == 30


# ---------------------------------------------------------------------------
# T02 冻结样本与键（六对象 + 主附域 + 全权6/限权2/无权0）
# ---------------------------------------------------------------------------

import json  # noqa: E402
from pathlib import Path  # noqa: E402

from sqlalchemy import delete  # noqa: E402

from app.domain.models import BusinessObjectDomain  # noqa: E402

_SCOPE_FIXTURE = (
    Path(__file__).resolve().parents[4]
    / "Harness"
    / "changes"
    / "2026-12-15-ont-01"
    / "scope-expectation.json"
)


def _loadScopeSpec() -> dict:
    return json.loads(_SCOPE_FIXTURE.read_text(encoding="utf-8"))


async def _ensureClass(dbSession: AsyncSession, className: str) -> int:
    existing = (
        await dbSession.execute(
            select(OntologyClass).where(OntologyClass.class_name == className)
        )
    ).scalars().first()
    if existing is not None:
        return existing.id
    cls = OntologyClass(class_name=className, created_by="ont01", version=1)
    dbSession.add(cls)
    await dbSession.flush()
    return cls.id


async def _seedSixObjectSamples(dbSession: AsyncSession) -> dict:
    spec = _loadScopeSpec()
    await dbSession.execute(delete(BusinessObjectDomain))
    await dbSession.execute(delete(BusinessObject))
    for obj in spec["objects"]:
        header = obj["headerClass"]
        if header is not None:
            await _ensureClass(dbSession, header)
    await _ensureClass(dbSession, spec["orphanClass"])
    for obj in spec["objects"]:
        header = obj["headerClass"]
        clsId = None
        if header is not None:
            clsId = (
                await dbSession.execute(
                    select(OntologyClass.id).where(
                        OntologyClass.class_name == header
                    )
                )
            ).scalar_one()
        dbSession.add(
            BusinessObject(
                code=obj["code"],
                name=obj["name"],
                header_class_id=clsId,
                primary_domain_id=obj["primaryDomainId"],
                graph_label=header,
            )
        )
        await dbSession.flush()
        for domainId in obj["attachedDomainIds"]:
            dbSession.add(
                BusinessObjectDomain(bo_code=obj["code"], domain_id=domainId)
            )
    await dbSession.commit()
    businessObjectRegistry.invalidate()
    await businessObjectRegistry.warmUp(dbSession)
    return spec


class TestT02Samples:
    """T02：六对象冻结样本 + 期望清单按 code 固定。"""

    async def test_six_object_samples_and_scope_expectation(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        spec = await _seedSixObjectSamples(dbSession)
        resp = await client.get("/api/v1/business-objects")
        assert resp.status_code == 200, resp.text
        rows = resp.json()
        codes = [r["code"] for r in rows]
        assert codes == spec["scopes"]["full"]["codes"]
        assert len(codes) == spec["scopes"]["full"]["count"] == 6

        byCode = {r["code"]: r for r in rows}
        supplier = byCode["SUPPLIER"]
        assert supplier["primaryDomainId"] == "PROCUREMENT"
        assert supplier["attachedDomainIds"] == ["QUALITY"]
        # 异常无主类
        assert byCode["NCR"]["headerClassId"] is None
        # 孤立类：存在但没有业务对象绑它
        orphanCount = (
            await dbSession.execute(
                select(OntologyClass).where(
                    OntologyClass.class_name == spec["orphanClass"]
                )
            )
        ).scalars().all()
        assert len(orphanCount) == 1
        assert all(r["headerClassId"] != orphanCount[0].id for r in rows)

        # 限权2 / 无权0 的期望清单（按 code 固定）
        assert spec["scopes"]["two"]["codes"] == ["PO", "PO_LINE"]
        assert spec["scopes"]["two"]["count"] == 2
        assert spec["scopes"]["none"]["codes"] == []
        assert spec["scopes"]["none"]["count"] == 0


class TestT05BatchLoad:
    """T05：列表批量装配 —— 查询数不随对象数线性增长。"""

    async def test_list_query_count_is_constant_10_vs_30(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        await _seedSixObjectSamples(dbSession)
        n10, total10, attached10 = await _measureList(client, dbSession, total=10)
        n30, total30, attached30 = await _measureList(client, dbSession, total=30)
        print(
            f"\n[ONT-01 T05] 10 objects: returned={n10} sql={total10} attachedSelects={attached10}"
            f"\n[ONT-01 T05] 30 objects: returned={n30} sql={total30} attachedSelects={attached30}"
        )
        assert (n10, n30) == (10, 30)
        # 批量装配后：10 / 30 条对象的 SQL 数相同，且附域查询恒 1 条
        assert total10 == total30
        assert attached10 == attached30 == 1
