"""R4 同批端点与关系恢复测试共享夹具（非 test_ 文件 ⇒ 不进 CI 分片收集）。"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import (
    DocumentCatalog,
    DocumentEntityRelation,
    OntologyClass,
    OntologyRelation,
)
from app.tests.integration._v152_ont_09_support import (
    _ADMIN,
    _approveAndPublish,
)

_SAMPLE = "v152-ont09-sample/v1"
_CLASS_A = "V152_R4_PURCHASE_ORDER"
_CLASS_B = "V152_R4_SUPPLIER"
_EVIDENCE: dict[str, Any] = {}


def _record(section: str, value: Any) -> None:
    _EVIDENCE[section] = value


def flushRecoveryEvidence() -> None:
    directory = os.environ.get("V152_C3_EVIDENCE_DIR")
    if not directory:
        return
    target = Path(directory)
    target.mkdir(parents=True, exist_ok=True)
    payload = {
        "protocolVersion": "v152-int02/1.0",
        "package": "V1.5.2 C3 · R4 同批端点与关系恢复",
        "sampleVersion": _SAMPLE,
        "generatedBy": "pytest app/tests/integration/test_v152_r4_batch_recovery.py",
        **_EVIDENCE,
    }
    (target / "batch-recovery.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _batchItems(
    classA: str = _CLASS_A,
    classB: str = _CLASS_B,
    *,
    relationType: str = "SUPPLIES",
    description: str = "R4 同批关系：采购订单由供应商供应",
    withClasses: bool = True,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if withClasses:
        items.extend(
            [
                {
                    "kind": "CLASS",
                    "operation": "CREATE",
                    "payload": {
                        "className": classA,
                        "classAlias": "采购订单",
                        "description": "R4 同批新建类 A",
                        "sourceTable": classA,
                        "objectType": "Master",
                    },
                },
                {
                    "kind": "CLASS",
                    "operation": "CREATE",
                    "payload": {
                        "className": classB,
                        "classAlias": "供应商",
                        "description": "R4 同批新建类 B",
                        "sourceTable": classB,
                        "objectType": "Master",
                    },
                },
            ]
        )
    items.append(
        {
            "kind": "SEMANTIC_RELATION",
            "operation": "CREATE",
            "payload": {
                "sourceClassName": classA,
                "targetClassName": classB,
                "relationType": relationType,
                "description": description,
            },
        }
    )
    return items


def sameBatchTemplate(classA: str = _CLASS_A, classB: str = _CLASS_B) -> dict[str, Any]:
    """同批两类一边的 ONT-09 模板（端点在批内解析）。"""
    return {
        "schemaVersion": "ont-template/v1",
        "templateCode": "r4-same-batch",
        "templateName": "R4 同批端点模板",
        "templateVersion": "1.0.0",
        "classes": [
            {
                "code": classA,
                "alias": "采购订单",
                "description": "R4 模板同批类 A",
                "sourceTable": classA,
                "objectType": "Master",
            },
            {
                "code": classB,
                "alias": "供应商",
                "description": "R4 模板同批类 B",
                "sourceTable": classB,
                "objectType": "Master",
            },
        ],
        "properties": [],
        "joins": [],
        "relations": [
            {
                "sourceClassCode": classA,
                "targetClassCode": classB,
                "relationType": "SUPPLIES",
                "description": "R4 模板同批关系",
            }
        ],
    }


async def createDraft(
    ac: AsyncClient,
    draftKey: str,
    items: list[dict[str, Any]],
    headers: dict[str, str] | None = None,
) -> Any:
    return await ac.post(
        "/api/v1/knowledge-drafts",
        headers=headers or _ADMIN,
        json={"draftKey": draftKey, "items": items},
    )


async def publishDraft(ac: AsyncClient, key: str, version: str) -> Any:
    return await _approveAndPublish(ac, key, version)


async def liveClassNames(session: AsyncSession, names: list[str]) -> list[str]:
    rows = (
        await session.execute(
            select(OntologyClass.class_name).where(
                OntologyClass.class_name.in_(names),
                OntologyClass.valid_to.is_(None),
            )
        )
    ).scalars().all()
    return sorted(str(n) for n in rows)


async def relationRows(session: AsyncSession) -> list[dict[str, Any]]:
    classNames = {
        c.id: c.class_name
        for c in (await session.execute(select(OntologyClass))).scalars().all()
    }
    rows = (await session.execute(select(OntologyRelation))).scalars().all()
    return [
        {
            "sourceClassName": classNames.get(r.source_class_id),
            "targetClassName": classNames.get(r.target_class_id),
            "relationType": str(getattr(r.relation_type, "value", r.relation_type)),
            "description": r.description,
        }
        for r in rows
    ]


async def seedDocumentRelation(session: AsyncSession) -> DocumentEntityRelation:
    session.add(
        DocumentCatalog(
            document_id="R4-DOC-1",
            document_name="R4 合同",
            document_type="CONTRACT",
            version="v1.0",
            owner="ont09",
            security_level="L1",
            ai_context_enabled=True,
        )
    )
    relation = DocumentEntityRelation(
        document_id="R4-DOC-1",
        entity_type="SUPPLIER",
        entity_key="S-R4",
        relation_type="CONTRACT",
        valid_from=datetime(2026, 1, 1, tzinfo=UTC),
        valid_to=datetime(2026, 6, 1, tzinfo=UTC),
    )
    session.add(relation)
    await session.commit()
    await session.refresh(relation)
    return relation


async def projectionRows(ac: AsyncClient, releaseId: int) -> list[dict[str, Any]]:
    resp = await ac.get(
        f"/api/v1/knowledge-drafts/releases/{releaseId}/projections",
        headers=_ADMIN,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


# 兼容测试模块的旧下划线下标（与 _v152_ont_09_support 命名风格一致）
_liveClassNames = liveClassNames
_relationRows = relationRows
_projectionRows = projectionRows
_seedDocumentRelation = seedDocumentRelation
_createDraft = createDraft
_publishDraft = publishDraft
