"""批 2b-iii-b Task 5：作业指导书复核 API（真实 PG + 完整 API 链路）。

覆盖 brief 的验收面：

1. GET bundle：``template/templateStatus/templateCandidates/issues/relations/
   evidence`` 形状、camelCase、排序、版式重识别（MATCHED / UNKNOWN）；
2. 关系决策：CAS ``expectedRevision`` 过期 ⇒ 409；CONFIRM/REJECT 确认链同事务
   同步 ``graphic_evidence.confirmation_status``；``expectedRevision`` 可省略；
   终态不可翻转；非 admin ⇒ 403；CAS 令牌（``updated_time`` 微秒）决策后必须
   推进（单调性护栏）；同一证据被多条关系引用时证据状态取关系集合聚合
   （拒绝兄弟关系不得覆盖已确认证据）；
3. 问题关闭：OPEN → RESOLVED、重复调用幂等、不存在 ⇒ 404；
4. reassign：未知版式 400；清旧 CANDIDATE/OPEN 重生成、CONFIRMED 关系与
   RESOLVED 问题保留；admin 守卫；
5. ACL/404：查看走密级（viewer 可看 L1、L3 ⇒ 403），决策/关闭/重选非 admin
   ⇒ 403，catalog 不存在 ⇒ 404，无 READY run ⇒ 404。

数据全部 ORM 直插（真实表结构）；被测代码只走 HTTP 入口。造数/HTTP 辅助见
``_workbook_review_support``。
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.tests.integration._workbook_review_support import (
    VIEWER,
    _decide,
    _fetch,
    _getBundle,
    _injectionGrid,
    _reassign,
    _resolve,
    _scenario,
    _seedCatalog,
    _seedEvidence,
    _seedIssue,
    _seedRelation,
    _seedRun,
    _seedTableBlock,
    _seedVersion,
    _stampingGrid,
)

# ---------------------------------------------------------------------------
# 1) GET bundle 形状 / 版式重识别
# ---------------------------------------------------------------------------


async def test_bundle_shape_and_template_reidentification(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    from app.domain.document_pipeline_models import (
        GraphicEvidence,
        GraphicRelation,
        WorkbookIssue,
    )

    catalog, version, run = await _scenario(dbSession)
    block = await _stampingGrid(dbSession, run)
    evidence1 = await _seedEvidence(dbSession, version, run, cellRange="A2")
    evidence2 = await _seedEvidence(
        dbSession, version, run, cellRange="B3", objectId="2", extractedText="图2"
    )
    relation1 = await _seedRelation(
        dbSession, version, run, stepBlockId=block.id, evidenceId=evidence1.id
    )
    relation2 = await _seedRelation(
        dbSession, version, run, stepBlockId=block.id, evidenceId=evidence2.id,
        figureNo="图2", reviewStatus="CONFIRMED",
    )
    await _seedIssue(dbSession, version, run, issueCode="MISSING_FIELD")
    await _seedIssue(
        dbSession, version, run, issueCode="UNKNOWN_TEMPLATE",
        reviewStatus="RESOLVED", detail={"status": "UNKNOWN"},
    )

    resp = await _getBundle(client, catalog.id)
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert set(body) >= {
        "template", "templateStatus", "templateCandidates",
        "issues", "relations", "evidence",
    }

    template = body["template"]
    assert template["templateKey"] == "stamping"
    assert template["templateName"] == "冲压"
    assert template["status"] == "MATCHED"
    assert template["score"] == pytest.approx(1.0)
    assert template["candidates"][0]["templateKey"] == "stamping"
    assert body["templateStatus"] == "MATCHED"

    candidateKeys = {item["templateKey"] for item in body["templateCandidates"]}
    assert candidateKeys == {"stamping", "injection", "assembly_packaging"}
    assert all("templateName" in item for item in body["templateCandidates"])

    relations = body["relations"]
    assert [item["id"] for item in relations] == [relation1.id, relation2.id]
    first = relations[0]
    assert set(first) >= {
        "id", "versionId", "parseRunId", "stepBlockId", "figureNo",
        "evidenceId", "role", "matchBasis", "reviewStatus", "revision",
    }
    assert first["reviewStatus"] == "CANDIDATE"
    assert isinstance(first["revision"], int)
    assert relations[1]["reviewStatus"] == "CONFIRMED"

    evidence = body["evidence"]
    assert [item["id"] for item in evidence] == [evidence1.id, evidence2.id]
    ev = evidence[0]
    assert set(ev) >= {
        "id", "versionId", "parseRunId", "sheetName", "cellRange",
        "objectId", "anchorType", "pageCoords", "objectRole",
        "extractedText", "mediaKey", "previewKey", "sourceType",
        "confirmationStatus", "mediaSha256", "mediaSize",
    }
    assert ev["confirmationStatus"] == "AUTO"
    assert ev["sheetName"] == "AA版"

    issues = body["issues"]
    assert {item["reviewStatus"] for item in issues} == {"OPEN", "RESOLVED"}
    assert all(item["issueCode"] in {
        "MISSING_FIELD", "IMAGE_MISMATCH", "PARAM_CONFLICT",
        "POSSIBLE_MISSING_PAGE", "DUPLICATE_PAGE", "UNKNOWN_TEMPLATE",
    } for item in issues)

    # DB 未被 GET 修改
    assert (
        await _fetch(dbSession, GraphicRelation, relation1.id)
    ).scalars().one().review_status == "CANDIDATE"
    assert (
        await _fetch(dbSession, GraphicEvidence, evidence1.id)
    ).scalars().one().confirmation_status == "AUTO"
    assert (
        await _fetch(dbSession, WorkbookIssue, issues[0]["id"])
    ).scalars().one().review_status in {"OPEN", "RESOLVED"}


async def test_bundle_without_grid_is_unknown_template(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """无网格块（AUTO 未跑）⇒ template=null + UNKNOWN，四列表为空。"""
    catalog, version, run = await _scenario(dbSession)

    resp = await _getBundle(client, catalog.id)
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert body["template"] is None
    assert body["templateStatus"] == "UNKNOWN"
    assert body["templateCandidates"]
    assert body["relations"] == []
    assert body["evidence"] == []
    assert body["issues"] == []


async def test_bundle_ambiguous_template_returns_null(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """两版式并列命中 ⇒ template=null + AMBIGUOUS（等待人工重选）。"""
    from app.domain.document_pipeline_models import WorkbookTemplate

    catalog, version, run = await _scenario(dbSession)
    # 表头同时命中 stamping 与 injection 的定位词组
    await _seedTableBlock(
        dbSession,
        run,
        sheet="S1",
        header=["作业顺序", "操作步骤", "图片说明", "控制重点", "制品常见缺陷"],
        rows=[["1、上料", "图1", "", "", ""]],
    )
    # 让两版式词组总数一致（各 3 条）：injection 临时补一条可命中的短语
    injection = (
        (await dbSession.execute(
            select(WorkbookTemplate).where(WorkbookTemplate.template_key == "injection")
        )).scalars().one()
    )
    injection.locate_phrases = ["操作步骤", "制品常见缺陷", "作业顺序"]
    await dbSession.commit()

    resp = await _getBundle(client, catalog.id)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["template"] is None
    assert body["templateStatus"] == "AMBIGUOUS"
    assert {item["templateKey"] for item in body["templateCandidates"]} == {
        "stamping", "injection", "assembly_packaging"
    }


# ---------------------------------------------------------------------------
# 2) 关系决策：CAS + 确认链
# ---------------------------------------------------------------------------


async def test_relation_decision_cas_conflict_and_evidence_chain(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    from app.domain.document_pipeline_models import GraphicEvidence, GraphicRelation

    catalog, version, run = await _scenario(dbSession)
    block = await _stampingGrid(dbSession, run)
    evidence = await _seedEvidence(dbSession, version, run, cellRange="A2")
    relation = await _seedRelation(
        dbSession, version, run, stepBlockId=block.id, evidenceId=evidence.id
    )

    bundle = (await _getBundle(client, catalog.id)).json()
    revision = next(
        item["revision"] for item in bundle["relations"] if item["id"] == relation.id
    )

    # CAS 过期 ⇒ 409，两侧状态都不动
    stale = await _decide(
        client, catalog.id, relation.id,
        {"action": "CONFIRM", "expectedRevision": revision - 1},
    )
    assert stale.status_code == 409, stale.text
    assert "已被他人" in stale.json()["detail"]
    assert (
        await _fetch(dbSession, GraphicRelation, relation.id)
    ).scalars().one().review_status == "CANDIDATE"
    assert (
        await _fetch(dbSession, GraphicEvidence, evidence.id)
    ).scalars().one().confirmation_status == "AUTO"

    # 正确 revision ⇒ CONFIRMED，同事务确认证据
    ok = await _decide(
        client, catalog.id, relation.id,
        {"action": "CONFIRM", "expectedRevision": revision},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["reviewStatus"] == "CONFIRMED"
    assert (
        await _fetch(dbSession, GraphicRelation, relation.id)
    ).scalars().one().review_status == "CONFIRMED"
    assert (
        await _fetch(dbSession, GraphicEvidence, evidence.id)
    ).scalars().one().confirmation_status == "CONFIRMED"

    # expectedRevision 可省略：重复 CONFIRM 幂等
    again = await _decide(
        client, catalog.id, relation.id, {"action": "CONFIRM"}
    )
    assert again.status_code == 200, again.text

    # 终态不可翻转 ⇒ 409
    flip = await _decide(
        client, catalog.id, relation.id, {"action": "REJECT"}
    )
    assert flip.status_code == 409, flip.text


async def test_relation_reject_sets_evidence_rejected(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    from app.domain.document_pipeline_models import GraphicEvidence, GraphicRelation

    catalog, version, run = await _scenario(dbSession)
    block = await _stampingGrid(dbSession, run)
    evidence = await _seedEvidence(dbSession, version, run, cellRange="A2")
    relation = await _seedRelation(
        dbSession, version, run, stepBlockId=block.id, evidenceId=evidence.id
    )

    bundle = (await _getBundle(client, catalog.id)).json()
    revision = next(
        item["revision"] for item in bundle["relations"] if item["id"] == relation.id
    )

    resp = await _decide(
        client, catalog.id, relation.id,
        {"action": "REJECT", "expectedRevision": revision},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["reviewStatus"] == "REJECTED"
    assert (
        await _fetch(dbSession, GraphicRelation, relation.id)
    ).scalars().one().review_status == "REJECTED"
    assert (
        await _fetch(dbSession, GraphicEvidence, evidence.id)
    ).scalars().one().confirmation_status == "REJECTED"


async def test_relation_decision_404_and_body_validation(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    catalog, version, run = await _scenario(dbSession)

    missing = await _decide(
        client, catalog.id, 999999999, {"action": "CONFIRM"}
    )
    assert missing.status_code == 404, missing.text

    invalid = await _decide(
        client, catalog.id, 999999999, {"action": "DELETE"}
    )
    assert invalid.status_code == 422, invalid.text


async def test_relation_revision_changes_after_decision(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """CAS 令牌单调性护栏。

    ``graphic_relation`` 无 ``revision`` 列，令牌由 ``updated_time`` 微秒派生。
    若后人把 ``updated_time`` 改成 ``server_onupdate`` 或改走批量更新路径，
    令牌会静默停滞 ⇒ CAS 永远放行陈旧令牌，而其余用例照样全绿。故此处显式
    断言「决策后令牌必须推进」。
    """
    catalog, version, run = await _scenario(dbSession)
    block = await _stampingGrid(dbSession, run)
    evidence = await _seedEvidence(dbSession, version, run, cellRange="A2")
    relation = await _seedRelation(
        dbSession, version, run, stepBlockId=block.id, evidenceId=evidence.id
    )

    before = next(
        item["revision"]
        for item in (await _getBundle(client, catalog.id)).json()["relations"]
        if item["id"] == relation.id
    )

    ok = await _decide(
        client, catalog.id, relation.id,
        {"action": "CONFIRM", "expectedRevision": before},
    )
    assert ok.status_code == 200, ok.text

    after = next(
        item["revision"]
        for item in (await _getBundle(client, catalog.id)).json()["relations"]
        if item["id"] == relation.id
    )
    assert after != before, "决策后 CAS 令牌未变化"
    assert after > before, "CAS 令牌未单调递增"

    # 令牌确实推进 ⇒ 陈旧令牌被拒（否则 CAS 形同虚设）
    stale = await _decide(
        client, catalog.id, relation.id,
        {"action": "CONFIRM", "expectedRevision": before},
    )
    assert stale.status_code == 409, stale.text
    assert "已被他人" in stale.json()["detail"]


async def test_shared_evidence_status_not_overwritten_by_sibling_reject(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """同一证据被多条关系引用时，证据状态取关系集合的聚合。

    ``graphic_relation`` 去重键 ``(evidence_id, step_block_id, figure_no)``
    ⇒ 一个证据可被多条关系引用（E245「重复图5 多行共存」即此形态）。
    确认关系 A、拒绝关系 B 不得把证据打成 REJECTED —— 否则复核包会同时出现
    「CONFIRMED 关系」与「REJECTED 证据」的自相矛盾。
    """
    from app.domain.document_pipeline_models import GraphicEvidence

    catalog, version, run = await _scenario(dbSession)
    block1 = await _stampingGrid(dbSession, run, blockNo=1)
    block2 = await _stampingGrid(dbSession, run, blockNo=2)
    evidence = await _seedEvidence(
        dbSession, version, run, cellRange="A2", extractedText="图5"
    )
    confirmedRelation = await _seedRelation(
        dbSession, version, run, stepBlockId=block1.id,
        evidenceId=evidence.id, figureNo="图5",
    )
    rejectedRelation = await _seedRelation(
        dbSession, version, run, stepBlockId=block2.id,
        evidenceId=evidence.id, figureNo="图5",
    )

    bundle = (await _getBundle(client, catalog.id)).json()
    revisions = {item["id"]: item["revision"] for item in bundle["relations"]}

    ok = await _decide(
        client, catalog.id, confirmedRelation.id,
        {"action": "CONFIRM", "expectedRevision": revisions[confirmedRelation.id]},
    )
    assert ok.status_code == 200, ok.text

    rejected = await _decide(
        client, catalog.id, rejectedRelation.id,
        {"action": "REJECT", "expectedRevision": revisions[rejectedRelation.id]},
    )
    assert rejected.status_code == 200, rejected.text

    assert (
        await _fetch(dbSession, GraphicEvidence, evidence.id)
    ).scalars().one().confirmation_status == "CONFIRMED"

    bundle = (await _getBundle(client, catalog.id)).json()
    relations = {item["id"]: item for item in bundle["relations"]}
    assert relations[confirmedRelation.id]["reviewStatus"] == "CONFIRMED"
    assert relations[rejectedRelation.id]["reviewStatus"] == "REJECTED"
    evidenceRow = next(
        item for item in bundle["evidence"] if item["id"] == evidence.id
    )
    assert evidenceRow["confirmationStatus"] == "CONFIRMED"

    # 复核包整体一致性：证据状态与其关系集合不矛盾
    for ev in bundle["evidence"]:
        siblings = [
            item for item in bundle["relations"]
            if item["evidenceId"] == ev["id"]
        ]
        statuses = {item["reviewStatus"] for item in siblings}
        if "CONFIRMED" in statuses:
            assert ev["confirmationStatus"] == "CONFIRMED", ev
        elif statuses == {"REJECTED"}:
            assert ev["confirmationStatus"] == "REJECTED", ev


# ---------------------------------------------------------------------------
# 3) 问题关闭
# ---------------------------------------------------------------------------


async def test_resolve_issue_and_idempotent(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    from app.domain.document_pipeline_models import WorkbookIssue

    catalog, version, run = await _scenario(dbSession)
    issue = await _seedIssue(
        dbSession, version, run, issueCode="IMAGE_MISMATCH",
        detail={"figure_no": "图9"},
    )

    resp = await _resolve(client, catalog.id, issue.id)
    assert resp.status_code == 200, resp.text
    assert resp.json()["reviewStatus"] == "RESOLVED"
    assert (
        await _fetch(dbSession, WorkbookIssue, issue.id)
    ).scalars().one().review_status == "RESOLVED"

    # 幂等
    again = await _resolve(client, catalog.id, issue.id)
    assert again.status_code == 200, again.text
    assert again.json()["reviewStatus"] == "RESOLVED"

    missing = await _resolve(client, catalog.id, 999999999)
    assert missing.status_code == 404, missing.text


# ---------------------------------------------------------------------------
# 4) reassign：清旧 CANDIDATE/OPEN、保留 CONFIRMED/RESOLVED
# ---------------------------------------------------------------------------


async def test_reassign_template_regenerates_candidates_preserving_decisions(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    from app.domain.document_pipeline_models import (
        GraphicRelation,
        InspectionItem,
        ProcessStep,
        WorkbookIssue,
    )

    catalog, version, run = await _scenario(dbSession)
    block = await _injectionGrid(dbSession, run)

    # 关联会重新生成的证据（图1/图2/图5）
    await _seedEvidence(dbSession, version, run, cellRange="A2", extractedText="图1")
    await _seedEvidence(
        dbSession, version, run, cellRange="A3", objectId="2", extractedText="图2"
    )
    await _seedEvidence(
        dbSession, version, run, cellRange="A4", objectId="3", extractedText="图5"
    )
    # 与新版式无关的证据：用于保留 CONFIRMED / 旧 CANDIDATE
    staleEvidence = await _seedEvidence(
        dbSession, version, run, cellRange="Z9", objectId="9",
        extractedText="图88",
    )

    keptConfirmed = await _seedRelation(
        dbSession, version, run, stepBlockId=block.id,
        evidenceId=staleEvidence.id, figureNo="图88",
        reviewStatus="CONFIRMED",
    )
    staleCandidate = await _seedRelation(
        dbSession, version, run, stepBlockId=block.id,
        evidenceId=staleEvidence.id, figureNo="图99", role="stale",
    )
    staledOpen = await _seedIssue(
        dbSession, version, run, issueCode="MISSING_FIELD",
        detail={"marker": "stale-open"},
    )
    keptResolved = await _seedIssue(
        dbSession, version, run, issueCode="DUPLICATE_PAGE",
        detail={"marker": "kept-resolved"}, reviewStatus="RESOLVED",
    )

    resp = await _reassign(
        client, catalog.id, {"templateKey": "injection"}
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "REASSIGNED"
    assert body["templateKey"] == "injection"
    assert body["steps"] >= 3
    assert body["relations"] >= 3

    relations = (
        await dbSession.execute(
            select(GraphicRelation)
            .where(GraphicRelation.parse_run_id == run.id)
            .execution_options(populate_existing=True)
        )
    ).scalars().all()
    relationIds = {row.id for row in relations}
    assert staleCandidate.id not in relationIds
    assert keptConfirmed.id in relationIds
    assert (
        await _fetch(dbSession, GraphicRelation, keptConfirmed.id)
    ).scalars().one().review_status == "CONFIRMED"

    newCandidates = [row for row in relations if row.review_status == "CANDIDATE"]
    assert len(newCandidates) >= 3
    assert {row.figure_no for row in newCandidates} >= {"图1", "图2", "图5"}

    issues = (
        await dbSession.execute(
            select(WorkbookIssue)
            .where(WorkbookIssue.parse_run_id == run.id)
            .execution_options(populate_existing=True)
        )
    ).scalars().all()
    issueIds = {row.id for row in issues}
    assert staledOpen.id not in issueIds
    assert keptResolved.id in issueIds
    assert (
        await _fetch(dbSession, WorkbookIssue, keptResolved.id)
    ).scalars().one().review_status == "RESOLVED"

    steps = (
        await dbSession.execute(
            select(ProcessStep)
            .where(ProcessStep.parse_run_id == run.id)
            .execution_options(populate_existing=True)
        )
    ).scalars().all()
    assert len(steps) >= 3
    inspections = (
        await dbSession.execute(
            select(InspectionItem)
            .where(InspectionItem.parse_run_id == run.id)
        )
    ).scalars().all()
    assert inspections == []


async def test_reassign_unknown_template_400(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    catalog, version, run = await _scenario(dbSession)
    await _injectionGrid(dbSession, run)

    resp = await _reassign(client, catalog.id, {"templateKey": "nope"})
    assert resp.status_code == 400, resp.text

    missing = await _reassign(client, catalog.id, {})
    assert missing.status_code == 422, missing.text


# ---------------------------------------------------------------------------
# 5) ACL / 404
# ---------------------------------------------------------------------------


async def test_acl_and_not_found(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    from app.domain.document_pipeline_models import GraphicRelation, WorkbookIssue

    catalog, version, run = await _scenario(dbSession)
    block = await _stampingGrid(dbSession, run)
    evidence = await _seedEvidence(dbSession, version, run, cellRange="A2")
    relation = await _seedRelation(
        dbSession, version, run, stepBlockId=block.id, evidenceId=evidence.id
    )
    issue = await _seedIssue(dbSession, version, run, issueCode="MISSING_FIELD")

    # 查看走密级：viewer 可看 L1
    assert (await _getBundle(client, catalog.id, headers=VIEWER)).status_code == 200

    # 决策/关闭/重选 = admin
    assert (
        await _decide(
            client, catalog.id, relation.id, {"action": "CONFIRM"},
            headers=VIEWER,
        )
    ).status_code == 403
    assert (
        await _resolve(client, catalog.id, issue.id, headers=VIEWER)
    ).status_code == 403
    assert (
        await _reassign(
            client, catalog.id, {"templateKey": "injection"}, headers=VIEWER
        )
    ).status_code == 403

    # 无密级 GET ⇒ 403
    l3Catalog, l3Version, l3Run = await _scenario(
        dbSession, securityLevel="L3"
    )
    assert (
        await _getBundle(client, l3Catalog.id, headers=VIEWER)
    ).status_code == 403

    # catalog 不存在 ⇒ 404（GET 与 POST 同口径）
    assert (await _getBundle(client, 999999999)).status_code == 404
    assert (
        await _decide(client, 999999999, relation.id, {"action": "CONFIRM"})
    ).status_code == 404
    assert (await _resolve(client, 999999999, issue.id)).status_code == 404
    assert (
        await _reassign(client, 999999999, {"templateKey": "injection"})
    ).status_code == 404

    # 无 READY run ⇒ 404（PENDING 不算可复核）
    pendingCatalog = await _seedCatalog(dbSession)
    pendingVersion = await _seedVersion(dbSession, pendingCatalog)
    await _seedRun(dbSession, pendingVersion, qualityStatus="PENDING")
    assert (await _getBundle(client, pendingCatalog.id)).status_code == 404

    # 关系/问题不属于该 run ⇒ 404（跨版本不泄露）
    otherCatalog = await _seedCatalog(dbSession)
    otherVersion = await _seedVersion(dbSession, otherCatalog)
    otherRun = await _seedRun(dbSession, otherVersion)
    otherBlock = await _stampingGrid(dbSession, otherRun, blockNo=2)
    otherEvidence = await _seedEvidence(dbSession, otherVersion, otherRun)
    otherRelation = await _seedRelation(
        dbSession, otherVersion, otherRun,
        stepBlockId=otherBlock.id, evidenceId=otherEvidence.id,
    )
    otherIssue = await _seedIssue(dbSession, otherVersion, otherRun, issueCode="MISSING_FIELD")
    assert (
        await _decide(client, catalog.id, otherRelation.id, {"action": "CONFIRM"})
    ).status_code == 404
    assert (await _resolve(client, catalog.id, otherIssue.id)).status_code == 404

    # 原行未被跨目录决策污染
    assert (
        await _fetch(dbSession, GraphicRelation, relation.id)
    ).scalars().one().review_status == "CANDIDATE"
    assert (
        await _fetch(dbSession, WorkbookIssue, issue.id)
    ).scalars().one().review_status == "OPEN"
