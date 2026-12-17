"""P1-03.V1.3 A03 · 回退演练（任务书 §6）。

> **回退演练**　停用新增预览和写适配，保留快照。旧数据缺证据明确标未知。

本文件把「回退」落成**可跑的判据**，而不是文字承诺：

1. **停用新增预览**（`GET /evidences/{id}/target`）：对**没有信封**的存量行
   ⇒ 404「证据未绑定资产」（**不是** 500、不是「按最新版顶替」）；
2. **停用新增写适配**（`persistDocumentEvidence` 不被调用）：证据表照常可用，
   `EvidenceRead` 仍能校验（新增字段全 NULL = **未知**）；
3. **保留快照**（0218 的列不删）：回退后仍能说清「当时指哪一份原件」
   ——回退**不删数据**，只停用新面；
4. **旧路径不受影响**：`/documents/{key}/source`（不传 versionId）
   仍按现状行为返回当前版字节。

打桩形态：真实 PostgreSQL（迁移 0218）。
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.wiki_models import Evidence
from app.services.document_evidence_service import (
    resolveEvidenceTarget,
)
from app.tests._p103_v13_a03_support import seedDocumentWithVersions

pytestmark = pytest.mark.asyncio

_TARGET_PATH = "/api/v1/evidences/{evidenceId}/target"


async def test_legacy_evidence_without_envelope_is_reported_unknown(
    dbSession: AsyncSession,
) -> None:
    """**旧数据缺证据 ⇒ 明确标未知**（不是崩溃、不是「按最新版顶替」）。"""
    evidence = Evidence(
        claim_id=None,
        source_type="SQL_QUERY",
        payload={"sql": "select 1", "result_hash": "h", "datasource_id": 1},
        execution_id=None,
    )
    dbSession.add(evidence)
    await dbSession.commit()
    await dbSession.refresh(evidence)

    # 新列全 NULL = 未知
    assert evidence.asset_id is None
    assert evidence.version_id is None
    assert evidence.segment_id is None
    assert evidence.original_pointer is None
    assert evidence.step_id is None
    assert evidence.locator is None

    target = await resolveEvidenceTarget(dbSession, evidence)
    assert target.versionId is None
    assert target.originalPointer is None
    assert target.locator is None


async def test_rollback_target_endpoint_refuses_legacy_row(
    client: Any, dbSession: AsyncSession
) -> None:
    """停用新增预览后：**没有信封**的行 ⇒ 404（不泄露、不兜底到最新版）。"""
    seeded = await seedDocumentWithVersions(dbSession)
    legacy = Evidence(
        claim_id=None,
        source_type="DOCUMENT",
        source_id=seeded.documentId,
        payload=None,
    )
    dbSession.add(legacy)
    await dbSession.commit()
    await dbSession.refresh(legacy)

    resp = await client.get(_TARGET_PATH.format(evidenceId=legacy.id))

    assert resp.status_code == 404, resp.text
    assert seeded.v1Pointer not in resp.text
    assert seeded.v2Pointer not in resp.text


async def test_rollback_keeps_snapshot_columns_readable(
    dbSession: AsyncSession,
) -> None:
    """回退**不删数据**：0218 的列仍在，读出来是快照（不是被清空）。"""
    import uuid

    executionId = uuid.uuid4()
    seeded = await seedDocumentWithVersions(dbSession)
    evidence = Evidence(
        claim_id=None,
        source_type="DOCUMENT",
        source_id=seeded.documentId,
        asset_id=seeded.documentId,
        version_id=seeded.v1Id,
        segment_id=seeded.v1BlockId,
        original_pointer=seeded.v1Pointer,
        execution_id=executionId,
        step_id="step-1",
        locator={"kind": "pdf", "page": 3},
    )
    dbSession.add(evidence)
    await dbSession.commit()
    await dbSession.refresh(evidence)

    target = await resolveEvidenceTarget(dbSession, evidence)

    assert target.assetId == seeded.documentId
    assert target.versionId == seeded.v1Id
    assert target.originalPointer == seeded.v1Pointer
    assert target.locator == {"kind": "pdf", "page": 3}


async def test_rollback_legacy_source_route_still_serves_current_version(
    client: Any, dbSession: AsyncSession
) -> None:
    """旧路径不受影响：不传 versionId ⇒ 现状行为（当前版字节）。

    ⚠️ 这里**不**校验字节内容（需要对象存储）；只断言端点仍按现状语义
    受理（403/404 之外的既有分支）。回退演练的要点是「旧面没被新面顶掉」。
    """
    seeded = await seedDocumentWithVersions(dbSession)

    resp = await client.get(
        f"/api/v1/documents/{seeded.catalogId}/source"
    )

    # 三档语义不变：200（取到字节）/ 404（无源对象）/ 503（对象存储不可用）；
    # ⚠️ 本机未配置 MINIO_ENDPOINT ⇒ 503（基础设施不可用，不是「文件没了」）。
    # 关键断言：**不是 500、不是 403**（旧面没被新面顶掉，也没被误判成无权）。
    assert resp.status_code in (200, 404, 503), resp.text
    assert resp.status_code != 500
