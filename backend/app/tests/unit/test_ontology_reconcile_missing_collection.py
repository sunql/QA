"""对账入口在 Milvus 核心集合缺失时不得 500（自愈先建集合）。

背景：读路径对 class/property/metric 三集合是「缺失即抛」严格语义
（见 ``test_milvus_optional_collection.py`` 钉死的契约），而
``syncMissingClassEmbeddings`` 第一句就是全量读三集合 ⇒ 新环境 / 集合被
drop 后，对账接口直接 ``SchemaNotReadyException`` 未捕获 ⇒ HTTP 500，
永远走不到写路径的 ``ensure*`` 自愈。
"""

from __future__ import annotations

import pytest
from pymilvus.exceptions import SchemaNotReadyException
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import OntologyClass
from app.services import ontology_service as ontologyServiceModule
from app.services.ontology_service import OntologyService


class _FakeEmbedding:
    async def generateEmbedding(self, text: str, **_kw)-> list[float]:
        return [0.1, 0.2]


def _stubReconcileDeps(
    service: OntologyService, monkeypatch: pytest.MonkeyPatch
) -> list[list[dict]]:
    monkeypatch.setattr(service, "_ensureEmbedding", lambda: _FakeEmbedding())

    async def _noopV2(records, session=None, **kwargs) -> None:
        return None

    monkeypatch.setattr(
        ontologyServiceModule, "syncRegistryV2Embeddings", _noopV2
    )
    inserted: list[list[dict]] = []
    monkeypatch.setattr(
        ontologyServiceModule.milvus,
        "insertEmbeddingsDual",
        lambda records: inserted.append(list(records)),
    )
    return inserted


@pytest.mark.asyncio
async def test_reconcile_ensures_core_collections_before_reading(
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """集合缺失时先 ensure 三核心集合，再读全量；对账正常返回摘要而非抛错。"""
    owner = OntologyClass(class_name="缺集合对账类", created_by="tester")
    dbSession.add(owner)
    await dbSession.commit()
    await dbSession.refresh(owner)

    service = OntologyService()
    inserted = _stubReconcileDeps(service, monkeypatch)

    events: list[str] = []
    present: set[str] = set()

    def _ensure(name: str):
        def _fn() -> None:
            events.append(f"ensure:{name}")
            present.add(name)

        return _fn

    monkeypatch.setattr(
        ontologyServiceModule.milvus,
        "ensureClassCollection",
        _ensure("class"),
    )
    monkeypatch.setattr(
        ontologyServiceModule.milvus,
        "ensurePropertyCollection",
        _ensure("property"),
    )
    monkeypatch.setattr(
        ontologyServiceModule.milvus,
        "ensureMetricCollection",
        _ensure("metric"),
    )

    def _listRows() -> list[dict]:
        if "class" not in present:
            raise SchemaNotReadyException(
                message="Collection 'ontology_class_embeddings' not exist"
            )
        events.append("list")
        return []

    monkeypatch.setattr(
        ontologyServiceModule.milvus,
        "listEmbeddingsAcross3Collections",
        _listRows,
    )

    summary = await service.syncMissingClassEmbeddings(dbSession)

    assert events[:3] == [
        "ensure:class",
        "ensure:property",
        "ensure:metric",
    ]
    assert events.index("list") > events.index("ensure:class")
    assert summary["missingCount"] >= 1
    assert owner.id in [
        r["ontology_id"] for batch in inserted for r in batch if r["type"] == "class"
    ]
