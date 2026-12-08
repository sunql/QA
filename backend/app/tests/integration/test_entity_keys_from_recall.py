"""Task 2.1 收尾（R1/5）：实体键构造的真实 PG 测试 + C-1 大小写归一回归。

覆盖 `ChatService._buildEntityKeysFromRecall` 的三条语义（真实 ORM 行驱动）：

1. 类名直取 + metric/property 的 **id → 名称反查**；
2. 开关关闭 ⇒ 早退（不召回）；
3. 召回抛错 ⇒ 降级为空列表（增强项不阻断问答）。

另含 C-1 回归：写入侧 `document_entity_relation.entity_key` 存的是本体**真实名**
（如 PascalCase ``Supplier``），而请求侧产出大写键；消费侧必须同样归一，
否则集合交集恒空、按对象定位静默失效。
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from app.domain.models import (
    DocumentCatalog,
    DocumentEntityRelation,
    OntologyClass,
    OntologyMetric,
    OntologyProperty,
)
from app.services.chat_service import ChatService
from app.services.knowledge.document_search import searchProcurementDocuments
from app.services.wiki_injector import ScoredOntology

FLAG = "CHAT_DOC_CONTEXT_SQL"


def _suffix() -> str:
    """唯一后缀：db_session 不逐测试 TRUNCATE，名字唯一避免跨测试撞唯一约束。"""
    return uuid.uuid4().hex[:10]


async def _seedOntology(dbSession, suffix: str):
    cls = OntologyClass(class_name=f"Supplier{suffix}", class_alias="供应商")
    dbSession.add(cls)
    await dbSession.flush()

    metric = OntologyMetric(
        metric_name=f"到货及时率{suffix}",
        formula="SUM(ontime)/SUM(total)",
    )
    prop = OntologyProperty(
        class_id=cls.id,
        property_name="QTY",
        data_type="NUMBER",
    )
    dbSession.add_all([metric, prop])
    await dbSession.flush()
    return cls, metric, prop


def _fakeRecall(*scored: ScoredOntology):
    async def recall(session, question, types):
        assert types == {"property", "metric"}
        return list(scored)

    return recall


@pytest.mark.asyncio
async def test_buildEntityKeysFromRecallResolvesNamesFromPg(db_session, monkeypatch) -> None:
    """类名直取；metric/property 的 id 反查名称后拼成大写 `TYPE:KEY`。"""
    monkeypatch.setenv(FLAG, "1")
    suffix = _suffix()
    cls, metric, prop = await _seedOntology(db_session, suffix)

    service = ChatService()
    monkeypatch.setattr(
        service,
        "_recallExtraOntologyScores",
        _fakeRecall(
            ScoredOntology(type="metric", id=metric.id, recall_score=0.9),
            ScoredOntology(type="property", id=prop.id, recall_score=0.8),
        ),
    )

    keys = await service._buildEntityKeysFromRecall(
        db_session, SimpleNamespace(classes=[cls]), "供应商到货及时率",
    )

    upperSuffix = suffix.upper()
    assert keys == [
        f"ONTOLOGY_CLASS:SUPPLIER{upperSuffix}",
        f"ONTOLOGY_METRIC:到货及时率{upperSuffix}",
        f"ONTOLOGY_PROPERTY:SUPPLIER{upperSuffix}.QTY",
    ]


@pytest.mark.asyncio
async def test_buildEntityKeysReturnsEmptyWhenFlagOff(db_session, monkeypatch) -> None:
    """开关关 ⇒ 早退；不得触发召回（否则白花 embedding + Milvus）。"""
    monkeypatch.delenv(FLAG, raising=False)
    service = ChatService()

    async def explode(*args, **kwargs):
        raise AssertionError("开关关时不得召回")

    monkeypatch.setattr(service, "_recallExtraOntologyScores", explode)

    keys = await service._buildEntityKeysFromRecall(
        db_session, SimpleNamespace(classes=[]), "q",
    )
    assert keys == []


@pytest.mark.asyncio
async def test_buildEntityKeysDegradesOnRecallFailure(db_session, monkeypatch) -> None:
    """召回/反查抛错 ⇒ 空列表 + 不抛出（增强项失败不阻断问答）。"""
    monkeypatch.setenv(FLAG, "1")
    service = ChatService()

    async def boom(*args, **kwargs):
        raise RuntimeError("milvus down")

    monkeypatch.setattr(service, "_recallExtraOntologyScores", boom)

    keys = await service._buildEntityKeysFromRecall(
        db_session, SimpleNamespace(classes=[]), "q",
    )
    assert keys == []


@pytest.mark.asyncio
async def test_entityKeysMatchPascalCaseRelationAndFilterDocs(db_session, monkeypatch) -> None:
    """C-1 回归：PascalCase 本体名（真实写入形态）必须能命中并参与过滤。"""
    monkeypatch.setenv(FLAG, "1")
    suffix = _suffix()
    cls, metric, _prop = await _seedOntology(db_session, suffix)

    relatedDoc = f"DOC-REL-{suffix}"
    unrelatedDoc = f"DOC-OTHER-{suffix}"
    db_session.add_all([
        DocumentCatalog(
            document_id=relatedDoc,
            document_name="供应商合同",
            document_type="CONTRACT",
            status="ACTIVE",
            security_level="L1",
            ai_context_enabled=True,
        ),
        DocumentCatalog(
            document_id=unrelatedDoc,
            document_name="无关制度",
            document_type="SOP",
            status="ACTIVE",
            security_level="L1",
            ai_context_enabled=True,
        ),
        # 写入侧存本体**真实名**（PascalCase），不是请求侧的大写键 —— 这正是 C-1 的雷。
        DocumentEntityRelation(
            document_id=relatedDoc,
            entity_type="ONTOLOGY_CLASS",
            entity_key=cls.class_name,
            relation_type="CONTRACT",
        ),
        DocumentEntityRelation(
            document_id=unrelatedDoc,
            entity_type="ONTOLOGY_METRIC",
            entity_key=f"无关指标{suffix}",
            relation_type="SOP",
        ),
    ])
    await db_session.flush()

    service = ChatService()
    monkeypatch.setattr(
        service,
        "_recallExtraOntologyScores",
        _fakeRecall(ScoredOntology(type="metric", id=metric.id, recall_score=0.9)),
    )
    keys = await service._buildEntityKeysFromRecall(
        db_session, SimpleNamespace(classes=[cls]), "供应商",
    )
    assert f"ONTOLOGY_CLASS:SUPPLIER{suffix.upper()}" in keys

    async def fakeSearch(query, *, user, session, top_k):
        return [
            {"document_id": relatedDoc, "chunk_text": "供应商须…", "distance": 0.1},
            {"document_id": unrelatedDoc, "chunk_text": "无关条款", "distance": 0.1},
        ]

    evidences = await searchProcurementDocuments(
        db_session,
        SimpleNamespace(),
        query="供应商",
        entityKeys=keys,
        searchFn=fakeSearch,
    )

    assert [e.ref for e in evidences] == [relatedDoc], (
        "PascalCase 本体名（Supplier）应被大写键命中；无关文档必须剔除"
    )
