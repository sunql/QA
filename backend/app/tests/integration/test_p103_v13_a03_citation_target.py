"""P1-03.V1.3 A03.03：预览**从证据绑定版本**解析；拒绝无权 / 未知版本 / 已失效链接。

任务书 A03.03 完成判据：

> T06 预览从证据绑定版本解析，拒绝无权、未知版本或已失效链接。验证导出、复制、
> 续问、重试各路径，不能用最新版替换旧引用。

覆盖：

1. **回查目标**按 (文档, 版本) 解析：命中 / 无版本维度 / 版本未知 / 跨文档；
2. **换版后旧证据仍指旧版**（回查目标不随发布指针漂移）；
3. **HTTP 面** ``GET /api/v1/evidences/{id}/target``：
   命中 ⇒ 200；**无权（L3）⇒ 403**；**版本已被清理 ⇒ 404**；非文档证据 ⇒ 404；
4. **历史可见性**：带版本号但版本行已被清理的引用 ⇒ 该条回答**隔离**
   （不可追溯 ⇒ 不得继续展示）；
5. **导出 / 续问 / 重试** 各路径**不会**把旧引用换成最新版
   （导出丢引用、续问不带引用、多步续跑不涉引用 ⇒ 均无「顶替」）。

打桩形态：真实 PostgreSQL（迁移 0218）+ 真 HTTP 链路。
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.wiki_models import Evidence
from app.services.citation_target_service import (
    CITATION_TARGET_NO_VERSION,
    CITATION_TARGET_RESOLVED,
    CITATION_TARGET_UNKNOWN_VERSION,
    resolveCitationTarget,
)
from app.services.document_evidence_service import (
    persistDocumentEvidence,
    resolveEvidenceTarget,
)
from app.tests._p103_v13_a03_support import (
    purgeVersion,
    seedDocumentWithVersions,
    seedUser,
)

pytestmark = pytest.mark.asyncio

_TARGET_PATH = "/api/v1/evidences/{evidenceId}/target"


async def _documentEvidence(
    dbSession: AsyncSession, seeded: Any, *, executionId: uuid.UUID
) -> Evidence:
    """一份绑定了版本与原件指针的文档证据。"""
    return await persistDocumentEvidence(
        dbSession,
        assetId=seeded.documentId,
        versionId=seeded.v1Id,
        segmentId=seeded.v1BlockId,
        originalPointer=seeded.v1Pointer,
        locator={"kind": "pdf", "page": 3, "coordSystem": "normalized-0-1-top-left"},
        parseRunId=seeded.v1RunId,
        content="合同付款条件条款正文。",
        contentHash="t" * 64,
        pageNumber=3,
        executionId=executionId,
        stepId="step-1",
    )


# ---------------------------------------------------------------------------
# (1) 回查目标解析
# ---------------------------------------------------------------------------


async def test_citation_target_resolves_bound_version(
    dbSession: AsyncSession,
) -> None:
    """引用带版本号且版本存在 ⇒ 解析成功并带出原件指针。"""
    seeded = await seedDocumentWithVersions(dbSession)

    target = await resolveCitationTarget(
        dbSession,
        {"document_id": seeded.documentId, "versionId": seeded.v1Id},
    )

    assert target.status == CITATION_TARGET_RESOLVED
    assert target.versionId == seeded.v1Id
    assert target.originalPointer == seeded.v1Pointer
    assert target.isVersionPinned is True
    assert target.isTraceable is True


async def test_citation_target_without_version_is_not_traceable(
    dbSession: AsyncSession,
) -> None:
    """引用**没有版本维度**（v1 检索态）⇒ 版本未知，**不可追溯**。

    ⚠️ 这里**不能**判成「可追溯到当前版」——那正是「用最新版替换旧引用」。
    """
    seeded = await seedDocumentWithVersions(dbSession)

    target = await resolveCitationTarget(
        dbSession, {"document_id": seeded.documentId}
    )

    assert target.status == CITATION_TARGET_NO_VERSION
    assert target.versionId is None
    assert target.isTraceable is False


async def test_citation_target_unknown_version_is_rejected(
    dbSession: AsyncSession,
) -> None:
    """引用带了**不存在的版本号** ⇒ 不可追溯（未知版本）。"""
    seeded = await seedDocumentWithVersions(dbSession)

    target = await resolveCitationTarget(
        dbSession,
        {"document_id": seeded.documentId, "versionId": 999999},
    )

    assert target.status == CITATION_TARGET_UNKNOWN_VERSION
    assert target.isTraceable is False


async def test_citation_target_cross_document_version_is_rejected(
    dbSession: AsyncSession,
) -> None:
    """跨文档版本号 ⇒ 与「不存在」同样处置（不泄露存在性）。"""
    first = await seedDocumentWithVersions(dbSession, documentId="DOC-A03-C1")
    second = await seedDocumentWithVersions(dbSession, documentId="DOC-A03-C2")

    target = await resolveCitationTarget(
        dbSession,
        {"document_id": first.documentId, "versionId": second.v1Id},
    )

    assert target.status == CITATION_TARGET_UNKNOWN_VERSION


async def test_evidence_target_keeps_old_version_after_republish(
    dbSession: AsyncSession,
) -> None:
    """换版后旧证据仍指旧版（**不用最新版替换旧引用**）。"""
    executionId = uuid.uuid4()
    seeded = await seedDocumentWithVersions(dbSession)
    evidence = await _documentEvidence(
        dbSession, seeded, executionId=executionId
    )

    target = await resolveEvidenceTarget(dbSession, evidence)

    assert target.versionId == seeded.v1Id
    assert target.originalPointer == seeded.v1Pointer


# ---------------------------------------------------------------------------
# (2) HTTP 面：证据 ⇒ 回查目标
# ---------------------------------------------------------------------------


async def test_evidence_target_endpoint_resolves_bound_version(
    client: Any, dbSession: AsyncSession
) -> None:
    """命中 ⇒ 200，带版本号与定位符。"""
    executionId = uuid.uuid4()
    seeded = await seedDocumentWithVersions(dbSession)
    evidence = await _documentEvidence(
        dbSession, seeded, executionId=executionId
    )

    resp = await client.get(
        _TARGET_PATH.format(evidenceId=evidence.id)
    )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == CITATION_TARGET_RESOLVED
    assert body["versionId"] == seeded.v1Id
    assert body["documentKey"] == seeded.documentId
    assert body["segmentId"] == seeded.v1BlockId
    assert body["locator"]["kind"] == "pdf"


async def test_evidence_target_endpoint_denies_unauthorized_document(
    client: Any, dbSession: AsyncSession
) -> None:
    """**无权 ⇒ 403**（密级闸；不回显任何原件信息）。"""
    executionId = uuid.uuid4()
    seeded = await seedDocumentWithVersions(
        dbSession, documentId="DOC-A03-L3", securityLevel="L3"
    )
    evidence = await _documentEvidence(
        dbSession, seeded, executionId=executionId
    )

    resp = await client.get(
        _TARGET_PATH.format(evidenceId=evidence.id)
    )

    assert resp.status_code == 403, resp.text
    assert seeded.v1Pointer not in resp.text


async def test_evidence_target_endpoint_rejects_deleted_version(
    client: Any, dbSession: AsyncSession
) -> None:
    """**版本已被清理 ⇒ 404**（已失效链接不得回查）。"""
    executionId = uuid.uuid4()
    seeded = await seedDocumentWithVersions(dbSession)
    evidence = await _documentEvidence(
        dbSession, seeded, executionId=executionId
    )
    await purgeVersion(dbSession, versionId=seeded.v1Id)

    resp = await client.get(
        _TARGET_PATH.format(evidenceId=evidence.id)
    )

    assert resp.status_code == 404, resp.text


async def test_evidence_target_endpoint_rejects_non_document_evidence(
    client: Any, dbSession: AsyncSession
) -> None:
    """非文档型证据（SQL）⇒ 404（没有原件可回查）。"""
    evidence = Evidence(
        claim_id=None,
        source_type="SQL_QUERY",
        payload={"sql": "select 1", "datasource_id": 1},
    )
    dbSession.add(evidence)
    await dbSession.commit()
    await dbSession.refresh(evidence)

    resp = await client.get(
        _TARGET_PATH.format(evidenceId=evidence.id)
    )

    assert resp.status_code == 404, resp.text


# ---------------------------------------------------------------------------
# (3) 历史可见性：版本已清理的引用 ⇒ 隔离
# ---------------------------------------------------------------------------


async def test_history_isolates_citation_whose_version_was_deleted(
    client: Any, dbSession: AsyncSession
) -> None:
    """引用带版本号但版本行已清理 ⇒ 该条回答**隔离**（不可追溯）。"""
    from app.dependencies import CurrentUser
    from app.domain.models import SessionMessage
    from app.services.history_visibility import isolateUnverifiableHistory
    from app.services.session_history_service import SessionHistoryService

    seeded = await seedDocumentWithVersions(dbSession)
    sessionId = "s-a03-dead-version"
    await dbSession.execute(
        delete(SessionMessage).where(SessionMessage.session_id == sessionId)
    )
    dbSession.add(
        SessionMessage(
            session_id=sessionId,
            role="assistant",
            content="按合同条款，逾期 2 行 60 件。",
            citations=[
                {
                    "id": 1,
                    "document_id": seeded.documentId,
                    "document_name": "合同与送货表",
                    "chunk_text": "合同付款条件条款正文。",
                    "score": 0.9,
                    "versionId": seeded.v1Id,
                }
            ],
        )
    )
    await dbSession.commit()
    await purgeVersion(dbSession, versionId=seeded.v1Id)

    svc = SessionHistoryService()
    response = await svc.loadFullMessages(dbSession, sessionId)
    user = await seedUser(dbSession)
    currentUser = CurrentUser(
        userId=user.username, roles=(), dbUserId=user.id
    )

    result = await isolateUnverifiableHistory(
        dbSession, sessionId=sessionId, user=currentUser, response=response
    )

    assert result.messages[0].citations is None
    assert "逾期 2 行 60 件" not in (result.messages[0].content or "")


async def test_history_keeps_citation_without_version_dimension(
    client: Any, dbSession: AsyncSession
) -> None:
    """引用**没有版本号** ⇒ 不因此隔离（v1 检索态的既有口径不被打乱）。"""
    from app.dependencies import CurrentUser
    from app.domain.models import SessionMessage
    from app.services.history_visibility import isolateUnverifiableHistory
    from app.services.session_history_service import SessionHistoryService

    seeded = await seedDocumentWithVersions(dbSession)
    sessionId = "s-a03-no-version"
    await dbSession.execute(
        delete(SessionMessage).where(SessionMessage.session_id == sessionId)
    )
    dbSession.add(
        SessionMessage(
            session_id=sessionId,
            role="assistant",
            content="按合同条款，逾期 2 行 60 件。",
            citations=[
                {
                    "id": 1,
                    "document_id": seeded.documentId,
                    "document_name": "合同与送货表",
                    "chunk_text": "合同付款条件条款正文。",
                    "score": 0.9,
                }
            ],
        )
    )
    await dbSession.commit()

    svc = SessionHistoryService()
    response = await svc.loadFullMessages(dbSession, sessionId)
    user = await seedUser(dbSession)
    currentUser = CurrentUser(
        userId=user.username, roles=(), dbUserId=user.id
    )

    result = await isolateUnverifiableHistory(
        dbSession, sessionId=sessionId, user=currentUser, response=response
    )

    assert result.messages[0].citations is not None
    assert "逾期 2 行 60 件" in (result.messages[0].content or "")


# ---------------------------------------------------------------------------
# (4) 导出 / 续问 / 重试：不把旧引用换成最新版
# ---------------------------------------------------------------------------


async def test_export_path_does_not_replace_old_citation_with_latest(
    dbSession: AsyncSession,
) -> None:
    """导出路径：引用**带原版本**，**不**被换成最新版。

    ⚠️ **V1.4 A03.03 变更**（V1.3 缺口 G1 已修）：导出 payload 的
    ``ChatExportTurn`` **现在带 citations**（V1.3 时是整体丢弃）。此用例
    的判据从「不带引用」改为「**带原引用且不顶替**」——防止将来有人「顺手
    补上最新版本引用」而造成静默顶替。

    ⇒ 断言：引用里仍是 ``v1`` 的版本号，且**不含** v2 的任何痕迹。
    """
    from app.domain.models import SessionMessage
    from app.services.session_history_service import SessionHistoryService

    seeded = await seedDocumentWithVersions(dbSession)
    sessionId = "s-a03-export"
    await dbSession.execute(
        delete(SessionMessage).where(SessionMessage.session_id == sessionId)
    )
    dbSession.add(
        SessionMessage(
            session_id=sessionId,
            role="user",
            content="A 组织逾期多少件？",
        )
    )
    dbSession.add(
        SessionMessage(
            session_id=sessionId,
            role="assistant",
            content="逾期 2 行 60 件。",
            citations=[
                {
                    "id": 1,
                    "document_id": seeded.documentId,
                    "document_name": "合同与送货表",
                    "chunk_text": "合同付款条件条款正文。",
                    "score": 0.9,
                    "versionId": seeded.v1Id,
                }
            ],
        )
    )
    await dbSession.commit()

    payload = await SessionHistoryService().buildExportPayload(
        dbSession, sessionId
    )

    assert payload is not None
    for turn in payload.turns:
        citations = getattr(turn, "citations", None)
        assert citations is not None
        # 引用仍是**当时那一版**
        assert citations[0]["versionId"] == seeded.v1Id
        assert seeded.v2Pointer not in repr(turn)
        # 导出件里的回查入口钉住 v1（不是最新版 v2）
        from app.services.export_citation_lines import buildCitationLines

        lines = buildCitationLines(citations)
        assert lines and f"versionId={seeded.v1Id}" in lines[0]


async def test_follow_up_history_does_not_carry_citations(
    dbSession: AsyncSession,
) -> None:
    """续问路径：历史只带 role + content ⇒ **不重解析**旧引用。

    ⇒ 旧引用既不会被顶替成最新版，也不会在续问里被误当新依据。
    """
    from app.domain.models import SessionMessage
    from app.services.rag_qa_service import RagQaService

    seeded = await seedDocumentWithVersions(dbSession)
    sessionId = "s-a03-followup"
    await dbSession.execute(
        delete(SessionMessage).where(SessionMessage.session_id == sessionId)
    )
    dbSession.add(
        SessionMessage(
            session_id=sessionId,
            role="assistant",
            channel="doc_qa",
            content="逾期 2 行 60 件。",
            citations=[
                {
                    "id": 1,
                    "document_id": seeded.documentId,
                    "document_name": "合同与送货表",
                    "chunk_text": "合同付款条件条款正文。",
                    "score": 0.9,
                    "versionId": seeded.v1Id,
                }
            ],
        )
    )
    await dbSession.commit()

    history = await RagQaService().load_history(
        dbSession, sessionId, user=None
    )

    assert history
    for turn in history:
        assert set(turn.keys()) <= {"role", "content"}
        assert seeded.v2Pointer not in str(turn)
