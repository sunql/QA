"""V1.5.2 R13 · RULE 候选转业务规则草稿 —— 真实 PG + 完整 API 链路。

覆盖 R13.C02–C06 的跨包链路（C4 建模候选 → B2 ``POST /business-rules/from-candidate``）：

- C02 真实建模产出 RULE 候选（含合法 ``payload.definition``）可回读；普通类路径保持原样；
- C03 合法定义可转草稿并回读；缺定义 / 非法运算 / 跨域来源 / 自然语言伪定义不生成草稿；
- C04 专用动作只生成 DRAFT 规则版本（候选 ACCEPTED + draftRef；无本体写入 / 自动审批 / 发布）；
- C05 普通接受 RULE 仍 409（旧「B2 审阅契约尚未合入」提示已替换）；普通用户 403；
      过期文档来源 / 已驳回 / 不存在按实际契约提示且不泄漏内部信息；
- C06 幂等：双击 / 并发 / 重试 ⇒ 至多一个 DRAFT、一个 ACCEPTED 事件；冲突明确；
      非 RULE 转换零写入。

⚠️ 新增 integration 测试文件 ⇒ 合并后需重算 CI 基线（交 B5 统一核对）。
"""

from __future__ import annotations

import asyncio
import copy
import json
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.business_rule_models import BusinessRuleSet
from app.domain.knowledge_draft_models import KnowledgeDraftChange
from app.domain.models import (
    OntologyClass,
    OntologyRelation,
)
from app.domain.ontology_modeling_models import (
    CANDIDATE_TYPE_OBJECT,
    CANDIDATE_TYPE_RULE,
    EVENT_ACCEPTED,
    ModelingCandidate,
    ModelingCandidateEvent,
    ModelingRun,
)
from app.domain.semantic_release_models import SemanticRelease
from app.services.business_rule.procurement_rules import PROCUREMENT_RULE_TEMPLATE
from app.tests.integration._v152_ont08_support import (
    ADMIN,
    PREFIX,
    READER,
    buildModelingApp,
    candidateJson,
    installFakeModel,
    runOnce,
    seedDocument,
    seedModelingData,
)

pytestmark = pytest.mark.asyncio

RULE_BASE = "/api/v1/business-rules"


@pytest.fixture()
async def modelingClient(
    monkeypatch: pytest.MonkeyPatch,
    client: AsyncClient,
) -> AsyncIterator[AsyncClient]:
    """建模 + 草稿开关**打开**的测试客户端（业务规则路由始终注册）。"""
    monkeypatch.setenv("ENABLE_ONTOLOGY_MODELING", "true")
    monkeypatch.setenv("ENABLE_KNOWLEDGE_DRAFT", "true")
    getSettings.cache_clear()
    app = buildModelingApp()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac
    getSettings.cache_clear()


def _definition(code: str = "R13_PROCUREMENT_RULE") -> dict[str, Any]:
    """合法决策表定义（服务端模板为真值源；只改 code）。"""
    table = copy.deepcopy(PROCUREMENT_RULE_TEMPLATE)
    table["code"] = code
    return table


def _rulePayload(definition: dict[str, Any]) -> dict[str, Any]:
    return {
        "ruleCode": definition["code"],
        "ruleName": definition["name"],
        "domain": definition["domain"],
        "definition": definition,
        "description": "R13 规则候选：人工审阅后经四眼审批与发布生效",
    }


def _multiCandidates(*items: dict[str, Any]) -> str:
    bodies = [json.loads(candidateJson(**item))["candidates"][0] for item in items]
    return json.dumps({"candidates": bodies}, ensure_ascii=False)


async def _seedRuleCandidate(
    dbSession: AsyncSession,
    *,
    scopeKey: str,
    payload: dict[str, Any],
    candidateType: str = CANDIDATE_TYPE_RULE,
    status: str = "PROPOSED",
    targetKey: str | None = None,
    sourceRefs: list[dict[str, Any]] | None = None,
    sourceId: int = 1,
) -> int:
    """种一条运行 + 候选（Arrange 落真实 PG 行；动作仍全走 HTTP）。"""
    run = ModelingRun(
        scope_key=scopeKey,
        status="SUCCEEDED",
        source_ids=[sourceId],
        table_names=["T_PO"],
        document_ids=[],
        model_version="fake-model-v1",
        prompt_version="ont08-modeling-v4",
        prompt_tokens=120,
        completion_tokens=45,
        cost=Decimal("0"),
        elapsed_ms=10,
        created_by="r13-modeler",
    )
    dbSession.add(run)
    await dbSession.flush()
    candidate = ModelingCandidate(
        run_id=run.id,
        scope_key=scopeKey,
        candidate_type=candidateType,
        target_key=targetKey or f"rule:{payload.get('ruleCode') or 'R13'}",
        payload=payload,
        reason="从授权表结构抽取的规则方案",
        source_refs=list(
            sourceRefs
            if sourceRefs is not None
            else [{"kind": "table", "sourceId": 1, "tableName": "T_PO"}]
        ),
        conflicts=[],
        similar_objects=[],
        confidence=Decimal("0.900"),
        status=status,
        revision_count=1,
    )
    dbSession.add(candidate)
    await dbSession.flush()
    dbSession.add(
        ModelingCandidateEvent(
            candidate_id=candidate.id,
            action="PROPOSED",
            actor="r13-modeler",
            note="候选提出",
            snapshot={"targetKey": candidate.target_key},
        )
    )
    await dbSession.commit()
    return candidate.id


async def _count(dbSession: AsyncSession, model: Any) -> int:
    return (await dbSession.execute(select(func.count()).select_from(model))).scalar_one()


async def _intake(
    client: AsyncClient, candidateId: int, *, headers: dict[str, str] = ADMIN
):
    return await client.post(
        f"{RULE_BASE}/from-candidate/{candidateId}", headers=headers, json={}
    )


def _assertNoInternalLeak(response: Any) -> None:
    text = response.text
    for marker in ("Traceback", "sqlalchemy", 'File "', "SELECT ", "/backend/"):
        assert marker not in text, f"响应泄漏内部信息（{marker}）：{text}"


# ---------------------------------------------------------------------------
# C03 / C04 · 合法定义回读 + 转规则草稿 + 双向定位 + 零本体写入 / 零发布
# ---------------------------------------------------------------------------


async def test_rule_candidate_definition_roundtrips_and_converts_to_draft(
    modelingClient: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ids = await seedModelingData(dbSession)
    beforeClasses = await _count(dbSession, OntologyClass)
    beforeRelations = await _count(dbSession, OntologyRelation)
    beforeReleases = await _count(dbSession, SemanticRelease)
    beforeDrafts = await _count(dbSession, KnowledgeDraftChange)
    definition = _definition("R13_DEMO_RULE")
    installFakeModel(
        monkeypatch,
        [
            candidateJson(
                candidateType="RULE",
                targetKey="rule:R13_DEMO_RULE",
                payload=_rulePayload(definition),
                reason="采购订单行逾期判定",
                sourceRefs=[
                    {"kind": "table", "tableName": "T_PO"},
                    {"kind": "column", "tableName": "T_PO", "columnName": "PO_NO"},
                ],
            )
        ],
    )

    run = await runOnce(modelingClient, ids["sourceId"])
    assert run["promptVersion"] == "ont08-modeling-v4"
    candidates = (
        await modelingClient.get(f"{PREFIX}/candidates", headers=ADMIN)
    ).json()
    assert len(candidates) == 1
    candidate = candidates[0]
    # 真实合法样本能回读：definition 原样往返（对象，不是字符串 / 不丢字段）。
    assert isinstance(candidate["payload"]["definition"], dict)
    assert candidate["payload"]["definition"] == definition
    detail = await modelingClient.get(
        f"{PREFIX}/candidates/{candidate['id']}", headers=ADMIN
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["payload"]["definition"] == definition

    # 普通用户直调专用动作 ⇒ 403（前端禁用 + 后端拒绝）。
    denied = await _intake(modelingClient, candidate["id"], headers=READER)
    assert denied.status_code == 403, denied.text
    assert await _count(dbSession, BusinessRuleSet) == 0

    created = await _intake(modelingClient, candidate["id"])
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["protocolVersion"] == "v152-rule01/1.0"
    assert body["candidateId"] == candidate["id"]
    assert body["draftRef"] == "rule:R13_DEMO_RULE@1"
    assert body["rule"]["code"] == "R13_DEMO_RULE"
    assert body["rule"]["version"] == 1
    assert body["rule"]["status"] == "DRAFT"

    # 刷新能定位原候选与 DRAFT。
    refreshed = (
        await modelingClient.get(
            f"{PREFIX}/candidates/{candidate['id']}", headers=ADMIN
        )
    ).json()
    assert refreshed["status"] == "ACCEPTED"
    assert refreshed["draftRef"] == "rule:R13_DEMO_RULE@1"
    assert refreshed["decidedBy"] == ADMIN["X-User-Id"]
    events = (
        await modelingClient.get(
            f"{PREFIX}/candidates/{candidate['id']}/events", headers=ADMIN
        )
    ).json()
    assert [event["action"] for event in events] == ["PROPOSED", "ACCEPTED"]
    assert events[-1]["draftRef"] == "rule:R13_DEMO_RULE@1"

    versions = (
        await modelingClient.get(f"{RULE_BASE}/R13_DEMO_RULE", headers=READER)
    ).json()
    assert [(row["code"], row["version"], row["status"]) for row in versions] == [
        ("R13_DEMO_RULE", 1, "DRAFT")
    ]
    review = await modelingClient.get(
        f"{RULE_BASE}/R13_DEMO_RULE/review", headers=ADMIN
    )
    assert review.status_code == 200, review.text
    reviewBody = review.json()
    assert reviewBody["status"] == "DRAFT"
    assert reviewBody["approvedBy"] is None
    assert reviewBody["publishedBy"] is None
    assert reviewBody["reviewLink"]["candidateId"] == candidate["id"]
    assert reviewBody["reviewLink"]["sourceRefs"] == candidate["sourceRefs"]
    assert reviewBody["reviewLink"]["inputVersion"]["runId"] == candidate["runId"]

    # 只创建规则草稿：无自动审批 / 无发布 / 无生效版本 / 无本体写入。
    approved = await modelingClient.get(f"{RULE_BASE}/approved", headers=ADMIN)
    assert approved.status_code == 200 and approved.json() == []
    evaluated = await modelingClient.post(
        f"{RULE_BASE}/R13_DEMO_RULE/evaluate",
        headers=READER,
        json={"facts": []},
    )
    assert evaluated.status_code == 404, evaluated.text
    assert await _count(dbSession, BusinessRuleSet) == 1
    assert await _count(dbSession, OntologyClass) == beforeClasses
    assert await _count(dbSession, OntologyRelation) == beforeRelations
    assert await _count(dbSession, SemanticRelease) == beforeReleases
    assert await _count(dbSession, KnowledgeDraftChange) == beforeDrafts


# ---------------------------------------------------------------------------
# C03 · 缺定义 / 非法运算符 / 跨域来源 / 自然语言伪定义 ⇒ 不生成草稿
# ---------------------------------------------------------------------------


async def test_rule_candidate_invalid_definitions_create_no_draft(
    modelingClient: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ids = await seedModelingData(dbSession)
    missingPayload = {
        "ruleCode": "R13_NO_DEF",
        "ruleName": "缺定义规则",
        "domain": "procurement",
    }
    badOperator = _definition("R13_BAD_OPERATOR")
    badOperator["rows"][0]["whenAll"].append(
        {"field": "openQty", "operator": "matches_regex", "value": "x"}
    )
    crossDomain = {
        "code": "R13_CROSS_DOMAIN",
        "name": "跨域字段规则",
        "domain": "generic",
        "fields": ["value"],
        "rows": [
            {
                "rowId": "uses-procurement-field",
                "priority": 10,
                "whenAll": [{"field": "openQty", "operator": "gt", "value": 0}],
                "conclusion": "OVERDUE",
                "severity": "HIGH",
            }
        ],
    }
    naturalLanguage = {
        "ruleCode": "R13_NL_TEXT",
        "ruleName": "自然语言伪定义",
        "domain": "procurement",
        # 真实模型 v3 基线候选 id 22/23 的实际形态（definition 是一句中文）：
        "definition": "每条采购订单明细必须归属于一张已存在的采购订单，不允许孤立明细。",
    }
    installFakeModel(
        monkeypatch,
        [
            _multiCandidates(
                {"candidateType": "RULE", "targetKey": "rule:R13_NO_DEF", "payload": missingPayload},
                {"candidateType": "RULE", "targetKey": "rule:R13_BAD_OPERATOR", "payload": _rulePayload(badOperator)},
                {"candidateType": "RULE", "targetKey": "rule:R13_CROSS_DOMAIN", "payload": _rulePayload(crossDomain)},
                {"candidateType": "RULE", "targetKey": "rule:R13_NL_TEXT", "payload": naturalLanguage},
            )
        ],
    )
    await runOnce(modelingClient, ids["sourceId"])
    candidates = (
        await modelingClient.get(f"{PREFIX}/candidates", headers=ADMIN)
    ).json()
    byKey = {row["targetKey"]: row for row in candidates}
    assert set(byKey) == {
        "rule:R13_NO_DEF",
        "rule:R13_BAD_OPERATOR",
        "rule:R13_CROSS_DOMAIN",
        "rule:R13_NL_TEXT",
    }

    missing = await _intake(modelingClient, byKey["rule:R13_NO_DEF"]["id"])
    assert missing.status_code == 422, missing.text
    assert missing.json()["details"]["code"] == "RULE_REVIEW_DEFINITION_MISSING"

    badOp = await _intake(modelingClient, byKey["rule:R13_BAD_OPERATOR"]["id"])
    assert badOp.status_code == 422, badOp.text
    badBody = badOp.json()["details"]
    assert badBody["code"] == "RULE_REVIEW_DEFINITION_INVALID"
    assert "OPERATOR_NOT_ALLOWED" in {
        issue["code"] for issue in badBody.get("issues", [])
    }

    cross = await _intake(modelingClient, byKey["rule:R13_CROSS_DOMAIN"]["id"])
    assert cross.status_code == 422, cross.text
    crossBody = cross.json()["details"]
    assert crossBody["code"] == "RULE_REVIEW_DEFINITION_INVALID"
    assert "FIELD_NOT_AUTHORIZED" in {
        issue["code"] for issue in crossBody.get("issues", [])
    }

    natural = await _intake(modelingClient, byKey["rule:R13_NL_TEXT"]["id"])
    assert natural.status_code == 422, natural.text
    assert natural.json()["details"]["code"] == "RULE_REVIEW_DEFINITION_INVALID"

    for response in (missing, badOp, cross, natural):
        _assertNoInternalLeak(response)
    assert await _count(dbSession, BusinessRuleSet) == 0
    assert await _count(dbSession, KnowledgeDraftChange) == 0
    for row in candidates:
        fresh = await dbSession.get(ModelingCandidate, row["id"])
        assert fresh is not None and fresh.status == "PROPOSED"
        assert fresh.draft_ref is None


# ---------------------------------------------------------------------------
# C02 · 同一建模运行里的 RULE 与 CLASS 对照：各自路径互不干扰
# ---------------------------------------------------------------------------


async def test_rule_and_class_candidates_share_run_but_use_separate_paths(
    modelingClient: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ids = await seedModelingData(dbSession)
    installFakeModel(
        monkeypatch,
        [
            _multiCandidates(
                {
                    "candidateType": "OBJECT",
                    "targetKey": "class:PurOrder",
                    "payload": {"className": "PurOrder"},
                    "reason": "T_PO 是采购订单主表",
                },
                {
                    "candidateType": "RULE",
                    "targetKey": "rule:R13_CONTRAST",
                    "payload": _rulePayload(_definition("R13_CONTRAST")),
                    "reason": "采购订单行逾期判定",
                },
            )
        ],
    )
    beforeClasses = await _count(dbSession, OntologyClass)
    beforeRelations = await _count(dbSession, OntologyRelation)
    beforeReleases = await _count(dbSession, SemanticRelease)
    beforeDrafts = await _count(dbSession, KnowledgeDraftChange)

    await runOnce(modelingClient, ids["sourceId"])
    candidates = (
        await modelingClient.get(f"{PREFIX}/candidates", headers=ADMIN)
    ).json()
    byType = {row["candidateType"]: row for row in candidates}
    assert set(byType) == {"OBJECT", "RULE"}

    # 普通类路径保持原样：接受 ⇒ 本体草稿（CLASS/CREATE），可回读。
    acceptedClass = await modelingClient.post(
        f"{PREFIX}/candidates/{byType['OBJECT']['id']}/accept",
        headers=ADMIN,
        json={"note": "接受对象候选"},
    )
    assert acceptedClass.status_code == 200, acceptedClass.text
    classDraftRef = acceptedClass.json()["draftRef"]
    assert classDraftRef == f"ont08-{byType['OBJECT']['id']}"
    readback = await modelingClient.get(
        f"/api/v1/knowledge-drafts/{classDraftRef}", headers=ADMIN
    )
    assert readback.status_code == 200, readback.text
    item = readback.json()["items"][0]
    assert (item["kind"], item["operation"]) == ("CLASS", "CREATE")
    assert item["payload"]["className"] == "PurOrder"

    # 规则候选走专用路径：只生成规则草稿（DRAFT），不进本体草稿。
    createdRule = await _intake(modelingClient, byType["RULE"]["id"])
    assert createdRule.status_code == 201, createdRule.text
    assert createdRule.json()["draftRef"] == "rule:R13_CONTRAST@1"
    ruleVersions = (
        await modelingClient.get(f"{RULE_BASE}/R13_CONTRAST", headers=READER)
    ).json()
    assert [(row["version"], row["status"]) for row in ruleVersions] == [
        (1, "DRAFT")
    ]

    # 两条路径互不干扰：各 1 份草稿；生效本体 / 发布计数不变。
    assert await _count(dbSession, KnowledgeDraftChange) == beforeDrafts + 1
    assert await _count(dbSession, BusinessRuleSet) == 1
    assert await _count(dbSession, OntologyClass) == beforeClasses
    assert await _count(dbSession, OntologyRelation) == beforeRelations
    assert await _count(dbSession, SemanticRelease) == beforeReleases
    classRow = await dbSession.get(ModelingCandidate, byType["OBJECT"]["id"])
    ruleRow = await dbSession.get(ModelingCandidate, byType["RULE"]["id"])
    assert classRow is not None and classRow.draft_ref == classDraftRef
    assert ruleRow is not None and ruleRow.draft_ref == "rule:R13_CONTRAST@1"


# ---------------------------------------------------------------------------
# C05 · 普通接受仍拒 RULE（旧提示已替换）· 过期 / 驳回 / 不存在·403
# ---------------------------------------------------------------------------


async def test_ordinary_accept_rejects_rule_with_current_hint(
    modelingClient: AsyncClient, dbSession: AsyncSession
) -> None:
    ids = await seedModelingData(dbSession)
    payload = _rulePayload(_definition("R13_ORDINARY_ACCEPT"))
    candidateId = await _seedRuleCandidate(
        dbSession,
        scopeKey="scope-r13-ordinary",
        payload=payload,
        sourceId=ids["sourceId"],
    )

    accepted = await modelingClient.post(
        f"{PREFIX}/candidates/{candidateId}/accept",
        headers=ADMIN,
        json={"note": "尝试普通接受"},
    )
    assert accepted.status_code == 409, accepted.text
    body = accepted.json()
    assert "ONT08_EDIT_NOT_DRAFTABLE" in accepted.text
    assert body["details"]["code"] == "ONT08_EDIT_NOT_DRAFTABLE"
    assert body["details"]["candidateType"] == "RULE"
    # 过期提示已替换：不再说「B2 审阅契约尚未合入」/ pendingPackage。
    assert "尚未合入" not in accepted.text
    assert "pendingPackage" not in body["details"]
    assert "转业务规则草稿" in body["error"]
    assert body["details"]["dedicatedAction"] == (
        "POST /api/v1/business-rules/from-candidate/{candidateId}"
    )
    modified = await modelingClient.post(
        f"{PREFIX}/candidates/{candidateId}/modify",
        headers=ADMIN,
        json={"payloadPatch": {"description": "尝试修改规则候选"}, "note": "尝试修改"},
    )
    assert modified.status_code == 409, modified.text
    assert modified.json()["details"]["code"] == "ONT08_EDIT_NOT_DRAFTABLE"

    # 防绕过：普通接受 / 修改零写入（无本体草稿 / 无规则版本）。
    assert await _count(dbSession, KnowledgeDraftChange) == 0
    assert await _count(dbSession, BusinessRuleSet) == 0
    fresh = await dbSession.get(ModelingCandidate, candidateId)
    assert fresh is not None and fresh.status == "PROPOSED"

    # 普通用户直调专用动作 ⇒ 403。
    denied = await _intake(modelingClient, candidateId, headers=READER)
    assert denied.status_code == 403

    # 专用动作可正常转草稿（普通接受被拒不影响专用路径）。
    created = await _intake(modelingClient, candidateId)
    assert created.status_code == 201, created.text
    assert created.json()["draftRef"] == "rule:R13_ORDINARY_ACCEPT@1"


async def test_rule_conversion_error_contract_for_expired_rejected_missing(
    modelingClient: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 不存在 ⇒ 404 RULE_REVIEW_CANDIDATE_NOT_FOUND（不泄漏内部信息）。
    missing = await _intake(modelingClient, 999999)
    assert missing.status_code == 404, missing.text
    assert missing.json()["details"]["code"] == "RULE_REVIEW_CANDIDATE_NOT_FOUND"
    _assertNoInternalLeak(missing)

    ids = await seedModelingData(dbSession)

    # 已驳回 ⇒ 409 RULE_REVIEW_CANDIDATE_NOT_PENDING（按实际契约提示）。
    rejectedId = await _seedRuleCandidate(
        dbSession,
        scopeKey="scope-r13-rejected",
        payload=_rulePayload(_definition("R13_REJECTED")),
        sourceId=ids["sourceId"],
    )
    rejected = await modelingClient.post(
        f"{PREFIX}/candidates/{rejectedId}/reject",
        headers=ADMIN,
        json={"note": "不采纳"},
    )
    assert rejected.status_code == 200, rejected.text
    afterReject = await _intake(modelingClient, rejectedId)
    assert afterReject.status_code == 409, afterReject.text
    rejectBody = afterReject.json()
    assert rejectBody["details"]["code"] == "RULE_REVIEW_CANDIDATE_NOT_PENDING"
    assert rejectBody["details"]["status"] == "REJECTED"
    assert rejectBody["details"]["draftRef"] is None
    _assertNoInternalLeak(afterReject)

    # 已作废（过期 / 失效处置）⇒ 409 NOT_PENDING（同样无内部信息泄漏）。
    voidId = await _seedRuleCandidate(
        dbSession,
        scopeKey="scope-r13-void",
        payload=_rulePayload(_definition("R13_VOID")),
        sourceId=ids["sourceId"],
    )
    voided = await modelingClient.post(
        f"{PREFIX}/candidates/void",
        headers=ADMIN,
        json={"candidateIds": [voidId], "note": "过期作废"},
    )
    assert voided.status_code == 200, voided.text
    afterVoid = await _intake(modelingClient, voidId)
    assert afterVoid.status_code == 409, afterVoid.text
    assert afterVoid.json()["details"]["code"] == "RULE_REVIEW_CANDIDATE_NOT_PENDING"
    assert afterVoid.json()["details"]["status"] == "VOID"
    _assertNoInternalLeak(afterVoid)

    # 来源文档过期 ⇒ 与建模读面同口径按「不存在」处理（404，不泄露来源坐标）。
    doc = await seedDocument(dbSession, "DOC-R13-EXPIRED")
    installFakeModel(
        monkeypatch,
        [
            candidateJson(
                candidateType="RULE",
                targetKey="rule:R13_EXPIRED_DOC",
                payload=_rulePayload(_definition("R13_EXPIRED_DOC")),
                sourceRefs=[
                    {
                        "kind": "document",
                        "documentId": "DOC-R13-EXPIRED",
                        "documentVersion": "v1.0",
                    }
                ],
            )
        ],
    )
    await runOnce(modelingClient, ids["sourceId"], document_ids=["DOC-R13-EXPIRED"])
    listed = await modelingClient.get(f"{PREFIX}/candidates", headers=ADMIN)
    expiredCandidate = next(
        row for row in listed.json() if row["targetKey"] == "rule:R13_EXPIRED_DOC"
    )
    expiredId = expiredCandidate["id"]

    doc.status = "EXPIRED"
    await dbSession.commit()
    afterExpiry = (
        await modelingClient.get(f"{PREFIX}/candidates", headers=ADMIN)
    ).json()
    assert all(row["targetKey"] != "rule:R13_EXPIRED_DOC" for row in afterExpiry)
    expired = await _intake(modelingClient, expiredId)
    assert expired.status_code == 404, expired.text
    assert expired.json()["details"]["code"] == "RULE_REVIEW_CANDIDATE_NOT_FOUND"
    assert "DOC-R13-EXPIRED" not in expired.text
    _assertNoInternalLeak(expired)

    assert await _count(dbSession, BusinessRuleSet) == 0


# ---------------------------------------------------------------------------
# C06 · 幂等 / 并发 / 重试 / 非 RULE 零写入
# ---------------------------------------------------------------------------


async def test_rule_conversion_retry_and_concurrency_keep_single_mapping(
    modelingClient: AsyncClient,
    dbSession: AsyncSession,
) -> None:
    payload = _rulePayload(_definition("R13_IDEMPOTENT"))
    candidateId = await _seedRuleCandidate(
        dbSession, scopeKey="scope-r13-idem", payload=payload
    )

    first = await _intake(modelingClient, candidateId)
    assert first.status_code == 201, first.text
    # 超时重试 / 双击：同一候选 ⇒ 明确冲突 + 可回到已有草稿引用。
    retry = await _intake(modelingClient, candidateId)
    assert retry.status_code == 409, retry.text
    retryBody = retry.json()["details"]
    assert retryBody["code"] == "RULE_REVIEW_CANDIDATE_NOT_PENDING"
    assert retryBody["draftRef"] == "rule:R13_IDEMPOTENT@1"
    assert await _count(dbSession, BusinessRuleSet) == 1
    acceptedEvents = (
        await dbSession.execute(
            select(func.count())
            .select_from(ModelingCandidateEvent)
            .where(
                ModelingCandidateEvent.candidate_id == candidateId,
                ModelingCandidateEvent.action == EVENT_ACCEPTED,
            )
        )
    ).scalar_one()
    assert acceptedEvents == 1

    # 同一候选的并发请求：至多一个 201，另一个 409（不是 500、不重复建单）。
    concurrentId = await _seedRuleCandidate(
        dbSession,
        scopeKey="scope-r13-concurrent",
        payload=_rulePayload(_definition("R13_CONCURRENT")),
    )
    responses = await asyncio.gather(
        _intake(modelingClient, concurrentId),
        _intake(modelingClient, concurrentId),
    )
    statuses = sorted(item.status_code for item in responses)
    assert statuses == [201, 409], [item.text for item in responses]
    conflict = next(item for item in responses if item.status_code == 409).json()
    assert conflict["details"]["code"] == "RULE_REVIEW_CANDIDATE_NOT_PENDING"
    rows = (
        await dbSession.execute(
            select(BusinessRuleSet).where(BusinessRuleSet.code == "R13_CONCURRENT")
        )
    ).scalars().all()
    assert [(row.version, row.status) for row in rows] == [(1, "DRAFT")]
    events = (
        await dbSession.execute(
            select(func.count())
            .select_from(ModelingCandidateEvent)
            .where(
                ModelingCandidateEvent.candidate_id == concurrentId,
                ModelingCandidateEvent.action == EVENT_ACCEPTED,
            )
        )
    ).scalar_one()
    assert events == 1

    # 不同候选撞同一 ruleCode（并发）：唯一约束 ⇒ 409 RULE_REVIEW_DRAFT_EXISTS（不是 500）。
    sameA = await _seedRuleCandidate(
        dbSession,
        scopeKey="scope-r13-same-code-a",
        payload=_rulePayload(_definition("R13_SAME_CODE")),
    )
    sameB = await _seedRuleCandidate(
        dbSession,
        scopeKey="scope-r13-same-code-b",
        payload=_rulePayload(_definition("R13_SAME_CODE")),
    )
    sameResponses = await asyncio.gather(
        _intake(modelingClient, sameA),
        _intake(modelingClient, sameB),
    )
    assert sorted(item.status_code for item in sameResponses) == [201, 409], [
        item.text for item in sameResponses
    ]
    loser = next(item for item in sameResponses if item.status_code == 409).json()
    assert loser["details"]["code"] == "RULE_REVIEW_DRAFT_EXISTS"
    rows = (
        await dbSession.execute(
            select(BusinessRuleSet).where(BusinessRuleSet.code == "R13_SAME_CODE")
        )
    ).scalars().all()
    assert [(row.version, row.status) for row in rows] == [(1, "DRAFT")]
    sameARow = await dbSession.get(ModelingCandidate, sameA)
    sameBRow = await dbSession.get(ModelingCandidate, sameB)
    assert sameARow is not None and sameBRow is not None
    assert sorted([sameARow.status, sameBRow.status]) == ["ACCEPTED", "PROPOSED"]
    loserRow = sameBRow if sameARow.status == "ACCEPTED" else sameARow
    assert loserRow.status == "PROPOSED"
    assert loserRow.draft_ref is None

    # 非 RULE 转换零写入。
    objectId = await _seedRuleCandidate(
        dbSession,
        scopeKey="scope-r13-object",
        payload={"className": "PurOrder"},
        candidateType=CANDIDATE_TYPE_OBJECT,
        targetKey="class:PurOrder",
    )
    notRule = await _intake(modelingClient, objectId)
    assert notRule.status_code == 422, notRule.text
    assert notRule.json()["details"]["code"] == "RULE_REVIEW_CANDIDATE_NOT_RULE"
    objectRow = await dbSession.get(ModelingCandidate, objectId)
    assert objectRow is not None and objectRow.status == "PROPOSED"
    assert objectRow.draft_ref is None
    assert await _count(dbSession, KnowledgeDraftChange) == 0
    assert await _count(dbSession, BusinessRuleSet) == 3
