"""V1.5.2 R3 · 有效期统一裁决（ONT-07 承接 C1 INT-02）：真实 PG + 完整 API 链路。

覆盖：
- 同一版本下**画布 / 查询 / 推荐（对象知识正式依据）/ 问答 / 引用**对同一关联在同一
  业务时点的一致结果（左闭右开、无截止、时区换算、文档级闸）；
- 重叠区间拒绝、接续区间允许（写入 API + 草稿预检）；
- 草稿（DOCUMENT_RELATION 窗口变更）未发布不生效；
- 产出可核查 `boundary-matrix.csv`（设置 `V152_C2_EVIDENCE_DIR` 时写出）。

⚠️ 未签认：沿用现行 `VALIDITY_END_IS_INCLUSIVE=False`（左闭右开），不改历史数据；
旧 C02/C09 原断言保持待验（见 `boundary-decision.md`）。
"""

from __future__ import annotations

import csv
import os
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.models import BusinessObject, DataDomain, OntologyClass
from app.services.knowledge.validity_time import businessDateOf, parseValidityAt
from app.tests.integration._v14_ont04_support import (
    seedPolicyDocument,
    seedRelation,
)
from app.tests.integration._v152_ont07_support import _class, openDraftClient

pytestmark = pytest.mark.asyncio

_WINDOW_START = datetime(2026, 12, 14, 11, 0, tzinfo=UTC)
_WINDOW_END = datetime(2026, 12, 14, 13, 0, tzinfo=UTC)
_DOC_DATE = date(2026, 12, 14)
_ACTOR = SimpleNamespace(userId="admin", roles=("admin",), departments=(), dbUserId=1)

_COLUMNS = [
    "sample",
    "scenario",
    "version_scope",
    "validity_at_utc",
    "validity_at_asia_shanghai",
    "relation_window_utc",
    "document_effective_date",
    "expected_relation_state",
    "canvas_knowledge_present",
    "canvas_validity_at_echo",
    "query_entity_keys_hit",
    "query_related_entities_contains",
    "recommendation_formal_present",
    "recommendation_basis_status",
    "recommendation_effective",
    "qa_context_has_document",
    "qa_related_entities_contains",
    "citation_related_entities_contains",
    "legacy_canvas_present",
    "legacy_query_hit",
    "write_status",
    "error_code",
    "all_surfaces_consistent",
    "evidence_node",
    "notes",
]

_EVIDENCE_NODE = (
    "app/tests/integration/test_v152_ont_07_validity.py::"
    "test_r3_validity_boundary_matrix_and_surface_consistency"
)


@pytest.fixture()
async def r3Client(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[AsyncClient]:
    """打开对象知识 / 知识 Facade / 草稿层的测试客户端（真实 PG 同工厂）。"""
    from app.services.chat_document_context import FLAG_ENV

    monkeypatch.setenv("ENABLE_KNOWLEDGE_DRAFT", "true")
    monkeypatch.setenv("ENABLE_OBJECT_KNOWLEDGE", "true")
    monkeypatch.setenv("ENABLE_KNOWLEDGE_FACADE", "true")
    monkeypatch.setenv("ENABLE_SEMANTIC_RELEASE", "true")
    monkeypatch.setenv(FLAG_ENV, "1")
    getSettings.cache_clear()
    async with openDraftClient(monkeypatch) as ac:
        # openDraftClient 内部会 cache_clear 并构建 app；env 已就位
        yield ac
    getSettings.cache_clear()


async def _fakeSearchFactory(docId: str) -> Any:
    async def _fakeSearch(
        self: Any,
        query: str,
        *,
        user: Any = None,
        session: Any = None,
        top_k: int = 5,
        **kwargs: Any,
    ) -> list[dict[str, Any]]:
        return [
            {
                "document_id": docId,
                "chunk_text": "有效期边界条款",
                "chunk_sequence": 0,
                "distance": 0.1,
            }
        ]

    return _fakeSearch


async def _seedScenario(
    session: AsyncSession,
    *,
    code: str,
    effectiveDate: date | None = _DOC_DATE,
    docStatus: str = "ACTIVE",
    validFrom: datetime | None = None,
    validTo: datetime | None = None,
) -> tuple[OntologyClass, str, str, Any]:
    cls = await _class(session, code, alias=code)
    exists = (
        await session.execute(select(DataDomain.code).where(DataDomain.code == "PROCUREMENT"))
    ).first()
    if exists is None:
        session.add(DataDomain(code="PROCUREMENT", name="采购"))
    objectCode = f"{code}_OBJ"
    session.add(
        BusinessObject(
            code=objectCode,
            name=f"对象 {code}",
            header_class_id=cls.id,
            primary_domain_id="PROCUREMENT",
        )
    )
    await session.commit()
    docId = f"DOC-{code}"
    await seedPolicyDocument(
        session,
        documentId=docId,
        name=f"制度 {code}",
        status=docStatus,
        effectiveDate=effectiveDate,
        withPublishedVersion=True,
    )
    relation = await seedRelation(
        session,
        documentId=docId,
        entityType="ONTOLOGY_CLASS",
        entityKey=code,
        relationType="CONTRACT",
        validFrom=validFrom,
        validTo=validTo,
    )
    return cls, objectCode, docId, relation


async def _probe(
    client: AsyncClient,
    session: AsyncSession,
    *,
    classCode: str,
    objectCode: str,
    docId: str,
    moment: datetime,
    effectiveAt: date,
    supportsValidity: bool = True,
) -> dict[str, Any]:
    """在五个面上探测同一关联（真实 HTTP / service + 真实 PG）。"""
    from app.services.chat_document_context import buildDocumentContextResult

    entityKey = f"ONTOLOGY_CLASS:{classCode}"
    params: dict[str, Any] = {}
    if supportsValidity:
        params["validityAt"] = moment.isoformat()

    canvas = await client.get(
        f"/api/v1/ontology/canvas/classes/{classCode}", params=params
    )
    assert canvas.status_code == 200, canvas.text
    canvasBody = canvas.json()
    canvasPresent = any(row["documentId"] == docId for row in canvasBody["knowledge"])

    searchBody: dict[str, Any] = {
        "question": "有效期边界",
        "entityKeys": [entityKey],
        "effectiveAt": effectiveAt.isoformat(),
        "topK": 3,
    }
    if supportsValidity:
        searchBody["validityAt"] = moment.isoformat()
    query = await client.post(
        "/api/v1/procurement/knowledge/documents/search", json=searchBody
    )
    assert query.status_code == 200, query.text
    queryEvidence = query.json()
    queryHit = any(item["ref"] == docId for item in queryEvidence)
    matched = next((item for item in queryEvidence if item["ref"] == docId), None)
    relatedItems = (
        matched.get("relatedEntities", matched.get("related_entities", []))
        if matched is not None
        else []
    )
    related = {(item["type"], item["code"]) for item in relatedItems}
    relatedContains = ("ONTOLOGY_CLASS", classCode.upper()) in related

    knowledgeParams: dict[str, Any] = {}
    if supportsValidity:
        knowledgeParams["validityAt"] = moment.isoformat()
    panel = await client.get(
        f"/api/v1/object-knowledge/workbench/{objectCode}/knowledge",
        params=knowledgeParams,
    )
    assert panel.status_code == 200, panel.text
    formal = [item for item in panel.json()["formal"] if item["documentKey"] == docId]
    formalPresent = bool(formal)
    basisStatus = formal[0]["basisStatus"] if formal else None

    context = await buildDocumentContextResult(
        session,
        _ACTOR,
        "有效期边界",
        topK=3,
        entityKeys=[entityKey],
        effectiveAt=effectiveAt,
        validityAt=moment if supportsValidity else None,
        budget=5,
    )
    qaEvidence = list(context.retrieval.evidence) if context.retrieval else []
    qaHasDoc = bool(context.context and docId in context.context)
    qaRelated = False
    citationRelated = False
    for item in qaEvidence:
        if item.ref == docId:
            pairs = {(e.type, e.code) for e in item.related_entities}
            qaRelated = ("ONTOLOGY_CLASS", classCode.upper()) in pairs
            citationRelated = qaRelated

    return {
        "canvas_knowledge_present": canvasPresent,
        "canvas_validity_at_echo": canvasBody.get("validityAt"),
        "query_entity_keys_hit": queryHit,
        "query_related_entities_contains": relatedContains,
        "recommendation_formal_present": formalPresent,
        "recommendation_basis_status": basisStatus,
        "recommendation_effective": basisStatus == "VERIFIED",
        "qa_context_has_document": qaHasDoc,
        "qa_related_entities_contains": qaRelated,
        "citation_related_entities_contains": citationRelated,
    }


async def _matrixRow(
    client: AsyncClient,
    session: AsyncSession,
    *,
    sample: str,
    scenario: str,
    classCode: str,
    objectCode: str,
    docId: str,
    moment: datetime,
    window: tuple[datetime | None, datetime | None],
    expectedEffective: bool,
    expectedState: str,
    effectiveAt: date | None = None,
) -> dict[str, Any]:
    businessDate = effectiveAt or businessDateOf(moment)
    probe = await _probe(
        client,
        session,
        classCode=classCode,
        objectCode=objectCode,
        docId=docId,
        moment=moment,
        effectiveAt=businessDate,
    )
    legacy = await _probe(
        client,
        session,
        classCode=classCode,
        objectCode=objectCode,
        docId=docId,
        moment=moment,
        effectiveAt=businessDate,
        supportsValidity=False,
    )
    consistent = (
        probe["canvas_knowledge_present"] == expectedEffective
        and probe["query_entity_keys_hit"] == expectedEffective
        and probe["query_related_entities_contains"] == expectedEffective
        and probe["recommendation_effective"] == expectedEffective
        and probe["qa_context_has_document"] == expectedEffective
        and probe["qa_related_entities_contains"] == expectedEffective
        and probe["citation_related_entities_contains"] == expectedEffective
    )
    windowText = (
        f"[{window[0].isoformat() if window[0] else 'NULL'},"
        f"{window[1].isoformat() if window[1] else 'NULL'})"
    )
    return {
        "sample": sample,
        "scenario": scenario,
        "version_scope": "current_effective_same_snapshot",
        "validity_at_utc": moment.astimezone(UTC).isoformat(),
        "validity_at_asia_shanghai": parseValidityAt(moment.isoformat())
        .astimezone(ZoneInfo("Asia/Shanghai"))
        .strftime("%Y-%m-%d %H:%M:%S"),
        "relation_window_utc": windowText,
        "document_effective_date": effectiveAt.isoformat() if effectiveAt else "",
        "expected_relation_state": expectedState,
        **probe,
        "legacy_canvas_present": legacy["canvas_knowledge_present"],
        "legacy_query_hit": legacy["query_entity_keys_hit"],
        "write_status": "",
        "error_code": "",
        "all_surfaces_consistent": consistent,
        "evidence_node": _EVIDENCE_NODE,
        "notes": "",
    }


async def test_r3_validity_boundary_matrix_and_surface_consistency(
    r3Client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import rag_service

    docId = "DOC-R3_BOUNDARY"
    _, objectCode, docId, relation = await _seedScenario(
        dbSession,
        code="R3_BOUNDARY",
        validFrom=_WINDOW_START,
        validTo=_WINDOW_END,
    )
    monkeypatch.setattr(
        rag_service.RagService, "searchDocuments", await _fakeSearchFactory(docId)
    )
    rows: list[dict[str, Any]] = []
    window = (_WINDOW_START, _WINDOW_END)
    samples = [
        ("BOUND_BEFORE_START", _WINDOW_START - timedelta(seconds=1), "NOT_YET_EFFECTIVE"),
        ("BOUND_START", _WINDOW_START, "EFFECTIVE"),
        ("BOUND_BEFORE_END", _WINDOW_END - timedelta(seconds=1), "EFFECTIVE"),
        ("BOUND_END", _WINDOW_END, "EXPIRED"),
        ("BOUND_AFTER_END", _WINDOW_END + timedelta(seconds=1), "EXPIRED"),
    ]
    for sample, moment, state in samples:
        row = await _matrixRow(
            r3Client,
            dbSession,
            sample=sample,
            scenario="bounded_relation_window",
            classCode="R3_BOUNDARY",
            objectCode=objectCode,
            docId=docId,
            moment=moment,
            window=window,
            expectedEffective=state == "EFFECTIVE",
            expectedState=state,
        )
        assert row["all_surfaces_consistent"], row
        rows.append(row)

    # 时区换算：naive Asia/Shanghai 19:00 == 11:00Z（起点）；21:00 == 13:00Z（终点）。
    tzCases = [
        ("TZ_NAIVE_START_SHANGHAI", "2026-12-14T19:00:00", True),
        ("TZ_NAIVE_END_SHANGHAI", "2026-12-14T21:00:00", False),
        ("TZ_OFFSET_START_PLUS08", "2026-12-14T19:00:00+08:00", True),
    ]
    for sample, raw, expected in tzCases:
        moment = parseValidityAt(raw)
        row = await _matrixRow(
            r3Client,
            dbSession,
            sample=sample,
            scenario="timezone_conversion",
            classCode="R3_BOUNDARY",
            objectCode=objectCode,
            docId=docId,
            moment=moment,
            window=window,
            expectedEffective=expected,
            expectedState="EFFECTIVE" if expected else "EXPIRED",
        )
        assert row["all_surfaces_consistent"], row
        assert row["canvas_validity_at_echo"].replace("Z", "+00:00") == moment.isoformat()
        assert row["recommendation_effective"] is expected
        rows.append(row)

    # 无截止：两列皆空（恒有效）与仅有起点（长期有效）。
    _, objectUnbounded, docUnbounded, _ = await _seedScenario(
        dbSession, code="R3_UNBOUNDED", validFrom=None, validTo=None
    )
    monkeypatch.setattr(
        rag_service.RagService,
        "searchDocuments",
        await _fakeSearchFactory(docUnbounded),
    )
    row = await _matrixRow(
        r3Client,
        dbSession,
        sample="UNBOUNDED_NO_WINDOW",
        scenario="no_end_bound",
        classCode="R3_UNBOUNDED",
        objectCode=objectUnbounded,
        docId=docUnbounded,
        moment=datetime(2026, 12, 14, 12, 0, tzinfo=UTC),
        window=(None, None),
        expectedEffective=True,
        expectedState="EFFECTIVE",
    )
    assert row["all_surfaces_consistent"], row
    rows.append(row)

    _, objectOpen, docOpen, _ = await _seedScenario(
        dbSession,
        code="R3_OPEN_ENDED",
        validFrom=_WINDOW_START,
        validTo=None,
    )
    monkeypatch.setattr(
        rag_service.RagService,
        "searchDocuments",
        await _fakeSearchFactory(docOpen),
    )
    row = await _matrixRow(
        r3Client,
        dbSession,
        sample="OPEN_ENDED_NO_VALID_TO",
        scenario="no_end_bound",
        classCode="R3_OPEN_ENDED",
        objectCode=objectOpen,
        docId=docOpen,
        moment=_WINDOW_START + timedelta(days=30),
        window=(_WINDOW_START, None),
        expectedEffective=True,
        expectedState="EFFECTIVE",
    )
    assert row["all_surfaces_consistent"], row
    rows.append(row)

    # 文档级闸：生效日前一日 / 生效日当日 / 文档已过期。
    _, objectDoc, docDoc, _ = await _seedScenario(
        dbSession, code="R3_DOC_DATE", effectiveDate=date(2026, 12, 14)
    )
    monkeypatch.setattr(
        rag_service.RagService,
        "searchDocuments",
        await _fakeSearchFactory(docDoc),
    )
    for sample, moment, effectiveAt, expected, state in (
        ("DOC_BEFORE_EFFECTIVE_DATE", datetime(2026, 12, 13, 12, 0, tzinfo=UTC), date(2026, 12, 13), False, "NOT_YET_EFFECTIVE"),
        ("DOC_ON_EFFECTIVE_DATE", datetime(2026, 12, 14, 12, 0, tzinfo=UTC), date(2026, 12, 14), True, "EFFECTIVE"),
    ):
        row = await _matrixRow(
            r3Client,
            dbSession,
            sample=sample,
            scenario="document_effective_date",
            classCode="R3_DOC_DATE",
            objectCode=objectDoc,
            docId=docDoc,
            moment=moment,
            window=(None, None),
            expectedEffective=expected,
            expectedState=state,
            effectiveAt=effectiveAt,
        )
        assert row["all_surfaces_consistent"], row
        rows.append(row)

    _, objectExpired, docExpired, _ = await _seedScenario(
        dbSession, code="R3_DOC_EXPIRED", docStatus="EXPIRED"
    )
    monkeypatch.setattr(
        rag_service.RagService,
        "searchDocuments",
        await _fakeSearchFactory(docExpired),
    )
    row = await _matrixRow(
        r3Client,
        dbSession,
        sample="DOC_STATUS_EXPIRED",
        scenario="document_status_gate",
        classCode="R3_DOC_EXPIRED",
        objectCode=objectExpired,
        docId=docExpired,
        moment=datetime(2026, 12, 14, 12, 0, tzinfo=UTC),
        window=(None, None),
        expectedEffective=False,
        expectedState="EXPIRED",
    )
    assert row["all_surfaces_consistent"], row
    rows.append(row)

    # 重叠拒绝 / 接续允许（真实写入 API + 草稿预检）。
    await seedPolicyDocument(dbSession, documentId="DOC-R3_OVERLAP", name="重叠测试")
    first = await r3Client.post(
        "/api/v1/documents/relations",
        json={
            "documentId": "DOC-R3_OVERLAP",
            "entityType": "SUPPLIER",
            "entityKey": "R3-OV",
            "relationType": "CONTRACT",
            "validFrom": "2026-01-01T00:00:00+00:00",
            "validTo": "2026-06-01T00:00:00+00:00",
        },
    )
    assert first.status_code == 201, first.text
    overlap = await r3Client.post(
        "/api/v1/documents/relations",
        json={
            "documentId": "DOC-R3_OVERLAP",
            "entityType": "SUPPLIER",
            "entityKey": "R3-OV",
            "relationType": "CONTRACT",
            "validFrom": "2026-03-01T00:00:00+00:00",
            "validTo": "2026-09-01T00:00:00+00:00",
        },
    )
    assert overlap.status_code == 409, overlap.text
    assert overlap.json()["details"]["code"] == "RELATION_VALIDITY_OVERLAP"
    adjacent = await r3Client.post(
        "/api/v1/documents/relations",
        json={
            "documentId": "DOC-R3_OVERLAP",
            "entityType": "SUPPLIER",
            "entityKey": "R3-OV",
            "relationType": "CONTRACT",
            "validFrom": "2026-06-01T00:00:00+00:00",
            "validTo": "2026-12-01T00:00:00+00:00",
        },
    )
    assert adjacent.status_code == 201, adjacent.text
    preflight = await r3Client.post(
        "/api/v1/knowledge-drafts/preflight",
        json={
            "items": [
                {
                    "kind": "DOCUMENT_RELATION",
                    "operation": "CREATE",
                    "payload": {
                        "documentId": "DOC-R3_OVERLAP",
                        "entityType": "SUPPLIER",
                        "entityKey": "R3-OV",
                        "relationType": "CONTRACT",
                        "validFrom": "2026-02-01T00:00:00+00:00",
                        "validTo": "2026-04-01T00:00:00+00:00",
                    },
                }
            ]
        },
    )
    assert preflight.status_code == 200, preflight.text
    preflightBody = preflight.json()
    assert preflightBody["ok"] is False
    assert "RELATION_VALIDITY_OVERLAP" in {
        issue["code"] for issue in preflightBody["issues"]
    }
    rows.append(
        {
            "sample": "OVERLAP_REJECTED",
            "scenario": "overlap_vs_adjacent",
            "version_scope": "current_effective_same_snapshot",
            "relation_window_utc": "[2026-03-01T00:00:00+00:00,2026-09-01T00:00:00+00:00)",
            "expected_relation_state": "REJECTED",
            "write_status": overlap.status_code,
            "error_code": overlap.json()["details"]["code"],
            "evidence_node": _EVIDENCE_NODE,
            "notes": "写入 API 重叠区间 409 RELATION_VALIDITY_OVERLAP；草稿预检同码",
        }
    )
    rows.append(
        {
            "sample": "ADJACENT_ALLOWED",
            "scenario": "overlap_vs_adjacent",
            "version_scope": "current_effective_same_snapshot",
            "relation_window_utc": "[2026-06-01T00:00:00+00:00,2026-12-01T00:00:00+00:00)",
            "expected_relation_state": "ALLOWED",
            "write_status": adjacent.status_code,
            "error_code": "",
            "evidence_node": _EVIDENCE_NODE,
            "notes": "左闭右开下 [t1,t2) 与 [t2,t3) 接续不重叠",
        }
    )

    # 草稿窗口变更未发布不生效：同一时点在五面仍按旧窗口（有效）。
    _, objectDraft, docDraft, relDraft = await _seedScenario(
        dbSession,
        code="R3_DRAFT",
        validFrom=_WINDOW_START,
        validTo=_WINDOW_END,
    )
    monkeypatch.setattr(
        rag_service.RagService,
        "searchDocuments",
        await _fakeSearchFactory(docDraft),
    )
    draft = await r3Client.post(
        "/api/v1/knowledge-drafts",
        json={
            "draftKey": "r3-window-draft",
            "items": [
                {
                    "kind": "DOCUMENT_RELATION",
                    "operation": "UPDATE",
                    "targetId": relDraft.id,
                    "payload": {"validTo": _WINDOW_START.isoformat()},
                }
            ],
        },
    )
    assert draft.status_code == 201, draft.text
    assert draft.json()["status"] == "DRAFT"
    row = await _matrixRow(
        r3Client,
        dbSession,
        sample="DRAFT_PENDING_NOT_EFFECTIVE",
        scenario="draft_not_effective",
        classCode="R3_DRAFT",
        objectCode=objectDraft,
        docId=docDraft,
        moment=_WINDOW_START,
        window=(_WINDOW_START, _WINDOW_END),
        expectedEffective=True,
        expectedState="EFFECTIVE",
    )
    assert row["canvas_knowledge_present"] is True, row
    assert row["all_surfaces_consistent"], row
    assert row["expected_relation_state"] == "EFFECTIVE"
    row["notes"] = (
        "草稿 r3-window-draft 打算把 validTo 改为起点（未发布）⇒ 五面仍按旧窗口有效"
    )
    rows.append(row)

    outDir = os.environ.get("V152_C2_EVIDENCE_DIR")
    if outDir:
        target = Path(outDir) / "boundary-matrix.csv"
        with target.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=_COLUMNS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
