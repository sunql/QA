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
