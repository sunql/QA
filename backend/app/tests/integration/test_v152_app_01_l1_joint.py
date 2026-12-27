"""V1.5.2 A4 · APP-01 · **L1 联合验收专项**（第三批增补版）。

与原包 **C01–C09 分栏判定**：本文件只覆盖 L1 六步，**不替代**原包验收；
「原包通过」≠「实机联验通过」。

覆盖（**后端 / API 链路级**；任务书 L1 六步 = L1.01–L1.06，逐条归档见
``Harness/changes/2026-12-27-v152-app-01/verification.md`` §9）
----
- **L1.01（A4 主责）**：**现场重新解析**已发布版与摘要（不把示例硬编码为默认）——
  ``GET /api/v1/business-rules/approved`` ⇒ 向导目录 ⇒ ``ruleCode`` / ``ruleVersion``
  ⇒ 草稿回填 ⇒ 预检 ⇒ 发布 ⇒ 运行；手填**未发布 / 已退役**版本必须被拒。
- **L1.01 退出条件的规则侧**：一条**能区分新旧规则**的边界行（D2 · 承诺日 = 当天）
  验证**真实命中原因**（求值器的结论 + 命中行），不是只看配置差异。
- **A4 主责的执行断点**：清单**只存引用**而**执行端不消费** ⇒ 定位执行断点（交 A3 接线）。
- **L1.05（D2 联验）的规则侧**：统一语义查询路径的**追溯**（``unifiedQuery``）与
  ``runContract``；关闭统一路径后的**显式降级**。
- **L1.06（D2 联验）的权限侧**：无权**必须拒绝**（未授权 / 撤授权 403）。
- **L1.02 / L1.05 的身份与口径侧**：复用 #326 身份矩阵
  （``permission-replay.csv`` / ``identity-samples.csv``）补 #320 / #328 合入后的实测
  （A = 2 行 60 件；A+B = 3 行 140 件；无权 403）。

纪律
----
- 真实 PostgreSQL + 完整 API 链路（AsyncClient + ASGITransport）+ 真实数据库对象；
- **零迁移**、**零新增路由**；本文件为**新增 integration 文件** ⇒ CI 分片与
  ``baseline.csv`` 需交 B5 重算；
- 判定口径：期望值一律**从程序定义推导**（现场解析 / 求值器输出），不硬编码示例。
"""

from __future__ import annotations

import copy
import os
from datetime import date
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.ai_application_models import AiApplicationDatasetRow, AiApplicationGrant
from app.services.ai_application_query import _evaluateOverdue
from app.services.ai_application_runtime import clearApplicationResultCache
from app.services.business_rule.procurement_rules import (
    OUTCOME_DUE_TODAY,
    OUTCOME_NORMAL_OPEN,
    OUTCOME_OVERDUE,
    PROCUREMENT_RULE_CODE,
    PROCUREMENT_RULE_TEMPLATE,
    buildProcurementFacts,
)
from app.services.business_rule.rule_registry import business_rule_registry
from app.services.unified_semantic_query import clearUnifiedQueryCache
from app.tests import _pg_support
from app.tests.integration._v14_p108_support import (
    ADMIN_HEADERS,
    BASE,
    NONE_HEADERS,
    PROC_APP,
    PROC_DATASET,
    PROC_HEADERS,
    ROLE_PROC,
    addGrantViaApi,
    createAppViaApi,
    publishViaApi,
    seedIdentityWorld,
)
from app.tests.integration._v15_app01_support import (
    ADMIN2_HEADERS,
    B2_STABLE_RULE_DIGEST,
    DESIGNER,
    RULE_BASE,
    appRow,
    procSelections,
    publishRealProcurementRule,
    seedSecondAdmin,
    versionRows,
)

pytestmark = pytest.mark.asyncio

#: 任务书 §4 的工厂当地日期（采购真值锚点）。
FIXED_TODAY = date(2026, 12, 14)

#: 统一语义查询的入口 id（B1 契约里的 ``ai_application``）。
UNIFIED_ENTRY = "ai_application"

#: 显式降级原因码（执行侧契约；见 ``ai_application_result_adapter``）。
DEGRADATION_UNIFIED_NOT_BOUND = "UNIFIED_QUERY_NOT_BOUND"


@pytest.fixture()
async def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "true")
    monkeypatch.setenv("ENABLE_AI_APP_DESIGNER", "true")
    getSettings.cache_clear()
    clearApplicationResultCache()
    clearUnifiedQueryCache()
    business_rule_registry.invalidate(None)
    async for ac in _pg_support.pgApiClient():
        yield ac
    clearApplicationResultCache()
    clearUnifiedQueryCache()
    business_rule_registry.invalidate(None)
    getSettings.cache_clear()


@pytest.fixture()
async def world(client: AsyncClient, dbSession: AsyncSession):
    return await seedIdentityWorld(dbSession)


# ---------------------------------------------------------------------------
# 助手
# ---------------------------------------------------------------------------


async def _approvedRules(client: AsyncClient) -> list[dict[str, Any]]:
    """``GET /api/v1/business-rules/approved``（获准规则清单，admin）。"""
    resp = await client.get(f"{RULE_BASE}/approved", headers=ADMIN_HEADERS)
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert isinstance(payload, list), payload
    return payload


async def _parsePublishedRule(client: AsyncClient, code: str) -> dict[str, Any]:
    """**现场重新解析**已发布版与摘要（不硬编码版本号 / 摘要）。

    解析来源：获准清单（``/approved``）⇒ 规则集全部版本（``/{code}``）。
    两条来源必须**互相自洽**（版本号与摘要逐字相同）。
    """
    approved = await _approvedRules(client)
    published = [
        item
        for item in approved
        if item["code"] == code and item["status"] == "PUBLISHED"
    ]
    assert len(published) == 1, approved
    entry = published[0]

    listed = await client.get(f"{RULE_BASE}/{code}", headers=ADMIN_HEADERS)
    assert listed.status_code == 200, listed.text
    versions = [row for row in listed.json() if row["status"] == "PUBLISHED"]
    assert len(versions) == 1, listed.json()
    assert versions[0]["version"] == entry["version"], (versions[0], entry)
    assert versions[0]["digest"] == entry["digest"], (versions[0], entry)

    return {
        "code": entry["code"],
        "version": int(entry["version"]),
        "digest": str(entry["digest"]),
        "name": entry["name"],
        "effectiveFrom": entry.get("effectiveFrom"),
        "effectiveTo": entry.get("effectiveTo"),
    }


async def _saveDraft(
    client: AsyncClient, appKey: str, selections: dict[str, Any]
) -> int:
    """落草稿并预检（返回版本号）。"""
    saved = await client.post(
        f"{DESIGNER}/drafts",
        headers=ADMIN_HEADERS,
        json={"appKey": appKey, "selections": selections},
    )
    assert saved.status_code == 201, saved.text
    versionNo = int(saved.json()["versionNo"])
    validated = await client.post(
        f"{BASE}/{appKey}/versions/{versionNo}/validate", headers=ADMIN_HEADERS
    )
    assert validated.status_code == 200, validated.text
    assert validated.json()["valid"] is True, validated.json()
    return versionNo


async def _publishDraft(
    client: AsyncClient, dbSession: AsyncSession, appKey: str, versionNo: int
) -> dict[str, Any]:
    """发布已校验的草稿版本（乐观锁用当前修订号）。"""
    app = await appRow(dbSession, appKey)
    resp = await client.post(
        f"{BASE}/{appKey}/versions/{versionNo}/publish",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": app.revision},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _publishedManifest(
    dbSession: AsyncSession, appKey: str
) -> dict[str, Any]:
    """已发布版本的清单（从真实数据库读取，不经响应体推断）。"""
    rows = await versionRows(dbSession, appKey)
    published = [row for row in rows if row.status == "PUBLISHED"]
    assert len(published) == 1, [(row.version_no, row.status) for row in rows]
    return published[0].manifest or {}


async def _factsForOrg(
    dbSession: AsyncSession, *, orgs: list[str]
) -> list[dict[str, Any]]:
    """权威口径 → 决策表事实（**分类结论只来自权威口径**，不手写）。"""
    rows = (
        await dbSession.execute(
            select(AiApplicationDatasetRow).where(
                AiApplicationDatasetRow.dataset_key == PROC_DATASET,
                AiApplicationDatasetRow.org_code.in_(orgs),
            )
        )
    ).scalars().all()
    config = {
        "defaultAsOfDate": FIXED_TODAY.isoformat(),
        "closedStatuses": ["CLOSED", "已关闭"],
    }
    caliber = _evaluateOverdue(
        None, config, list(rows), {}, {"asOfDate": FIXED_TODAY.isoformat()}, orgs
    )
    sourceRows = [{"rowKey": row.row_key, **dict(row.payload or {})} for row in rows]
    facts = buildProcurementFacts(sourceRows, asOfDate=FIXED_TODAY, caliber=caliber)
    return [
        {
            "factId": fact.factId,
            "fields": {
                key: (value.isoformat() if isinstance(value, date) else str(value))
                for key, value in fact.fields.items()
                if value is not None
            },
        }
        for fact in facts
    ]


async def _evaluateRule(
    client: AsyncClient, code: str, facts: list[dict[str, Any]], *, version: int | None
) -> list[dict[str, Any]]:
    resp = await client.post(
        f"{RULE_BASE}/{code}/evaluate",
        headers=PROC_HEADERS,
        json={"version": version, "facts": facts},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# L1.01 · A4 主责：现场重新解析已发布版与摘要（不硬编码示例）
# ---------------------------------------------------------------------------


async def test_l1_rule_published_parsed_on_site_and_carried_through_designer(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """现场解析 ⇒ 目录 ⇒ 选择键 ⇒ 草稿回填 ⇒ 预检 ⇒ 发布 ⇒ 运行。

    - **不把示例硬编码为默认**：版本号与摘要全部来自 ``/approved`` 与
      ``/{code}`` 的**现场解析**，并与 B2 交接的稳定摘要**对账**；
    - 目录项与解析结果一致（同一 ``code@version``、可选）；
    - 草稿回填（``/designer/selections``）**保留** ``ruleCode`` / ``ruleVersion``；
    - 发布后清单里带**同一个**引用；运行面不受引用影响（无规则路径行为不变）。
    """
    await seedSecondAdmin(dbSession)
    published = await publishRealProcurementRule(client)

    # ① 现场重新解析（两条来源互相自洽）
    parsed = await _parsePublishedRule(client, published["code"])
    assert parsed["code"] == published["code"]
    assert parsed["version"] == published["version"]
    assert parsed["digest"] == published["digest"]
    # ② 跨包锚点对账：B2 交接件的稳定摘要（**锚点**，不是把示例当默认）
    assert parsed["digest"] == B2_STABLE_RULE_DIGEST, parsed

    # ③ 向导目录：解析出的 code@version 必须在目录里，且**可选**
    catalog = await client.get(f"{DESIGNER}/catalog", headers=ADMIN_HEADERS)
    assert catalog.status_code == 200, catalog.text
    key = f"{parsed['code']}@{parsed['version']}"
    options = {f"{i['code']}@{i['version']}": i for i in catalog.json()["rules"]}
    assert key in options, options
    option = options[key]
    assert option["status"] == "PUBLISHED"
    assert option["retired"] is False
    assert option["expired"] is False
    assert option["notYetEffective"] is False

    # ④ 选择键：用**解析出的** code / version（不是常量）
    selections = procSelections(world)
    selections["ruleCode"] = parsed["code"]
    selections["ruleVersion"] = parsed["version"]

    await createAppViaApi(
        client, appKey=PROC_APP, name="采购只读问答", organizationScope=None
    )
    await addGrantViaApi(client, PROC_APP, "ROLE", ROLE_PROC)

    preview = await client.post(
        f"{DESIGNER}/preview",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": selections},
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["validation"]["valid"] is True, body
    assert body["manifest"]["rules"]["items"] == [
        {"code": parsed["code"], "version": parsed["version"]}
    ], body["manifest"]["rules"]

    # ⑤ 草稿 + 回填（回填必须保留规则引用）
    versionNo = await _saveDraft(client, PROC_APP, selections)
    envelope = await client.get(
        f"{DESIGNER}/selections",
        headers=ADMIN_HEADERS,
        params={"appKey": PROC_APP, "versionNo": versionNo},
    )
    assert envelope.status_code == 200, envelope.text
    restored = envelope.json()["selections"]
    assert restored["ruleCode"] == parsed["code"], restored
    assert restored["ruleVersion"] == parsed["version"], restored

    # ⑥ 发布 ⇒ 已发布版本的清单里带**同一个**引用
    await _publishDraft(client, dbSession, PROC_APP, versionNo)
    manifest = await _publishedManifest(dbSession, PROC_APP)
    assert manifest["rules"]["items"] == [
        {"code": parsed["code"], "version": parsed["version"]}
    ], manifest["rules"]

    # ⑦ 运行：引用**不影响**运行面（无规则路径的行为不变）
    run = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "A 组织当前逾期未交行", "filters": {"organizationCodes": ["A"]}},
    )
    assert run.status_code == 200, run.text
    assert run.json()["status"] == "SUCCEEDED", run.json()


async def test_l1_rule_hand_typed_unpublished_or_retired_version_is_rejected(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """**只能手填**时：未发布（草稿）与已退役版本都**不得**直接发布。

    - 手填一个**只有草稿**的规则版本 ⇒ 预检给出字段级原因码
      ``RULE_NOT_PUBLISHED``（不是静默忽略，也不是"降级成无规则"）；
    - 已发布版本被**退役**后 ⇒ 同一条引用被 ``RULE_RETIRED`` 拦下。
    """
    await seedSecondAdmin(dbSession)
    await createAppViaApi(
        client, appKey=PROC_APP, name="采购只读问答", organizationScope=None
    )
    await addGrantViaApi(client, PROC_APP, "ROLE", ROLE_PROC)

    # ① 先发布一版再**退役** ⇒ 该版本变为不可引用
    published = await publishRealProcurementRule(client)
    publishedVersion = int(published["version"])
    retired = await client.post(
        f"{RULE_BASE}/{PROCUREMENT_RULE_CODE}/retire", headers=ADMIN_HEADERS
    )
    assert retired.status_code == 200, retired.text
    retiredSelections = procSelections(world)
    retiredSelections["ruleCode"] = PROCUREMENT_RULE_CODE
    retiredSelections["ruleVersion"] = publishedVersion
    retiredPreview = await client.post(
        f"{DESIGNER}/preview",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": retiredSelections},
    )
    assert retiredPreview.status_code == 422, retiredPreview.text
    retiredErrors = retiredPreview.json()["details"]["errors"]
    retiredReasons = {item.get("reason") for item in retiredErrors}
    assert "RULE_RETIRED" in retiredReasons, retiredErrors

    # ② 再建一个**未发布**的草稿版本 ⇒ 手填它必须被拒
    draftDefinition = copy.deepcopy(PROCUREMENT_RULE_TEMPLATE)
    draftDefinition["code"] = PROCUREMENT_RULE_CODE
    created = await client.post(
        RULE_BASE, headers=ADMIN_HEADERS, json={"definition": draftDefinition}
    )
    assert created.status_code == 201, created.text
    draftVersion = int(created.json()["version"])
    assert draftVersion != publishedVersion, (draftVersion, publishedVersion)

    selections = procSelections(world)
    selections["ruleCode"] = PROCUREMENT_RULE_CODE
    selections["ruleVersion"] = draftVersion
    preview = await client.post(
        f"{DESIGNER}/preview",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": selections},
    )
    # 服务端**直接拒绝**（422 + 字段级原因码），不是"填完才炸"也不是静默忽略
    assert preview.status_code == 422, preview.text
    errors = preview.json()["details"]["errors"]
    reasons = {item.get("reason") for item in errors}
    assert "RULE_NOT_PUBLISHED" in reasons, errors
    assert any(item.get("field", "").startswith("rules.") for item in errors), errors


# ---------------------------------------------------------------------------
# L1.01 退出条件的规则侧 · 边界行验证真实命中原因（能区分新旧规则）
# ---------------------------------------------------------------------------


async def test_l1_rule_boundary_row_real_hit_distinguishes_rule_versions(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """一条**能区分新旧规则**的边界行（D2 · 承诺日 = 当天）。

    - 事实的分类结论来自**权威口径**（不手写）；
    - v1 与 v2 的**结论不同**、**命中行不同** ⇒ 证明真的走了求值器
      （不是只看配置差异）；
    - 命中原因（``explanation`` / ``matched_row_ids``）逐条来自服务端。
    """
    await seedSecondAdmin(dbSession)
    facts = await _factsForOrg(dbSession, orgs=["A"])
    byId = {item["factId"] for item in facts}
    boundaryId = "A:PO01:20"  # D2：承诺日 = 当天（等于当天不判逾期）
    overdueId = "A:PO01:10"  # D1：逾期
    assert boundaryId in byId and overdueId in byId, sorted(byId)

    # v1 = 生产模板（临界交期行存在）
    v1 = await publishRealProcurementRule(client)
    v1Results = await _evaluateRule(
        client, PROCUREMENT_RULE_CODE, facts, version=v1["version"]
    )
    v1ById = {item["factId"]: item for item in v1Results}
    boundaryV1 = v1ById[boundaryId]
    assert boundaryV1["conclusion"] == OUTCOME_DUE_TODAY, boundaryV1
    assert boundaryV1["matchedRowIds"] == ["due-today"], boundaryV1
    assert boundaryV1["hit"] is not None, boundaryV1
    assert v1ById[overdueId]["conclusion"] == OUTCOME_OVERDUE, v1ById[overdueId]

    # v2 = **真实变更**：去掉「临界交期」行 ⇒ 同一条边界行的结论必须不同
    changed = copy.deepcopy(PROCUREMENT_RULE_TEMPLATE)
    changed["code"] = PROCUREMENT_RULE_CODE
    changed["rows"] = [row for row in changed["rows"] if row["rowId"] != "due-today"]
    created = await client.post(
        RULE_BASE, headers=ADMIN_HEADERS, json={"definition": changed}
    )
    assert created.status_code == 201, created.text
    approved = await client.post(
        f"{RULE_BASE}/{PROCUREMENT_RULE_CODE}/approve", headers=ADMIN2_HEADERS
    )
    assert approved.status_code == 200, approved.text
    retired = await client.post(
        f"{RULE_BASE}/{PROCUREMENT_RULE_CODE}/retire", headers=ADMIN_HEADERS
    )
    assert retired.status_code == 200, retired.text
    publishedV2 = await client.post(
        f"{RULE_BASE}/{PROCUREMENT_RULE_CODE}/publish",
        headers=ADMIN_HEADERS,
        json={"effectiveFrom": None, "effectiveTo": None},
    )
    assert publishedV2.status_code == 200, publishedV2.text
    v2 = publishedV2.json()
    assert int(v2["version"]) == int(v1["version"]) + 1, (v1, v2)
    assert v2["digest"] != v1["digest"], (v1, v2)

    v2Results = await _evaluateRule(
        client, PROCUREMENT_RULE_CODE, facts, version=v2["version"]
    )
    v2ById = {item["factId"]: item for item in v2Results}
    boundaryV2 = v2ById[boundaryId]

    # 结论不同 + 命中行不同 ⇒ **真实命中原因**（不是只看配置）
    assert boundaryV2["conclusion"] != boundaryV1["conclusion"], (boundaryV1, boundaryV2)
    assert boundaryV2["conclusion"] == OUTCOME_NORMAL_OPEN, boundaryV2
    assert boundaryV2["matchedRowIds"] == ["normal-open"], boundaryV2
    assert boundaryV2["explanation"] != boundaryV1["explanation"], (boundaryV1, boundaryV2)
    # 非边界行结论不受影响（逾期仍是逾期）
    assert v2ById[overdueId]["conclusion"] == OUTCOME_OVERDUE, v2ById[overdueId]


# ---------------------------------------------------------------------------
# A4 主责 · 清单只存引用、执行端不消费 ⇒ 定位执行断点（交 A3）
# ---------------------------------------------------------------------------


async def test_l1_rule_reference_is_stored_but_not_evaluated_by_execution_end(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """**执行断点**：清单存了规则引用，但**执行端从不消费**它。

    断点位置（交 A3 接线，**本包不改执行端**）：

    - ``backend/app/services/ai_application_runtime.py::runQuery``
      （``_evaluateApplicationViaUnified`` / ``evaluateApplicationQuery``）
      —— **只读** ``manifest["query"]``，**从不读** ``manifest["rules"]``；
    - ``backend/app/services/ai_application_result_adapter.py::buildRunContract``
      —— 契约里**没有**规则字段（``ruleCode`` / ``ruleVersion`` 都没有）。

    ⇒ 已发布应用**能跑**，但运行结果里**没有**规则结论 ⇒ 「发布后实际命中」
    在执行端**无法证明**。

    ⚠️ **A3 接线执行端后本用例应改写**为「运行结果含规则结论」；
    在那之前它**如实刻画**当前断点。
    """
    await seedSecondAdmin(dbSession)
    published = await publishRealProcurementRule(client)
    parsed = await _parsePublishedRule(client, published["code"])

    selections = procSelections(world)
    selections["ruleCode"] = parsed["code"]
    selections["ruleVersion"] = parsed["version"]
    await createAppViaApi(
        client, appKey=PROC_APP, name="采购只读问答", organizationScope=None
    )
    await addGrantViaApi(client, PROC_APP, "ROLE", ROLE_PROC)
    versionNo = await _saveDraft(client, PROC_APP, selections)
    await _publishDraft(client, dbSession, PROC_APP, versionNo)

    run = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "A 组织当前逾期未交行", "filters": {"organizationCodes": ["A"]}},
    )
    assert run.status_code == 200, run.text
    body = run.json()
    result = body["result"]

    # ① 清单侧：引用**确实**被存下来了
    manifest = await _publishedManifest(dbSession, PROC_APP)
    assert manifest["rules"]["items"] == [
        {"code": parsed["code"], "version": parsed["version"]}
    ], manifest["rules"]

    # ② 执行侧：**没有任何规则求值痕迹**
    serialized = repr(result)
    assert "ruleCode" not in serialized, result
    assert "ruleVersion" not in serialized, result
    contract = result.get("runContract")
    assert isinstance(contract, dict), result
    assert "ruleCode" not in contract and "ruleVersion" not in contract, contract

    # ③ 运行结果确实来自数据集口径（不是空跑）
    assert result["kind"] == "OVERDUE_OPEN_LINES", result
    assert result["overdueQty"] == 60, result


# ---------------------------------------------------------------------------
# L1.05 规则侧 · D2 联验：统一路径的追溯与显式降级
# ---------------------------------------------------------------------------


async def test_l1_unified_path_trace_and_explicit_degradation(
    client: AsyncClient,
    dbSession: AsyncSession,
    world,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """统一语义查询：**开启 ⇒ 有追溯；关闭 ⇒ 显式降级**（不静默）。

    - 开关来源 = 环境变量 ``UNIFIED_SEMANTIC_QUERY_ENTRIES``（**逐入口**）；
    - 开启后运行结果带 ``unifiedQuery`` 追溯（来源 / hash / 语义版本 /
      授权组织 / 业务时点），且契约**没有** ``UNIFIED_QUERY_NOT_BOUND``；
    - 关闭后**回落**旧直查，且契约**显式**记 ``UNIFIED_QUERY_NOT_BOUND``
      （不把"直查"冒充统一查询）；
    - 两条路径的**业务口径一致**（只认行集与口径，不认执行路径）。

    ⚠️ 原配置由 ``monkeypatch`` 自动还原（测试后 ``UNIFIED_SEMANTIC_QUERY_ENTRIES``
    回到原值）。
    """
    await createAppViaApi(
        client, appKey=PROC_APP, name="采购只读问答", organizationScope=None
    )
    await addGrantViaApi(client, PROC_APP, "ROLE", ROLE_PROC)
    await publishViaApi(client, appKey=PROC_APP, manifest=world["procManifest"])

    # ① 开启统一路径
    monkeypatch.setenv("UNIFIED_SEMANTIC_QUERY_ENTRIES", UNIFIED_ENTRY)
    getSettings.cache_clear()
    clearApplicationResultCache()
    unified = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "A 组织当前逾期未交行", "filters": {"organizationCodes": ["A"]}},
    )
    assert unified.status_code == 200, unified.text
    unifiedResult = unified.json()["result"]
    trace = unifiedResult.get("unifiedQuery")
    assert isinstance(trace, dict), unifiedResult
    assert trace["source"] == "UNIFIED_SEMANTIC_QUERY", trace
    assert trace["datasetKey"] == PROC_DATASET, trace
    assert trace["kind"] == "OVERDUE_OPEN_LINES", trace
    assert trace["queryHash"], trace
    assert list(trace["authorizedOrganizations"]) == ["A"], trace
    assert trace["businessTime"]["asOfDate"] == FIXED_TODAY.isoformat(), trace
    unifiedContract = unifiedResult["runContract"]
    assert DEGRADATION_UNIFIED_NOT_BOUND not in unifiedContract["degradation"]["reasons"], (
        unifiedContract
    )

    # ② 关闭统一路径 ⇒ **显式降级**（不是静默直查）
    monkeypatch.setenv("UNIFIED_SEMANTIC_QUERY_ENTRIES", "")
    getSettings.cache_clear()
    clearApplicationResultCache()
    direct = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "A 组织当前逾期未交行", "filters": {"organizationCodes": ["A"]}},
    )
    assert direct.status_code == 200, direct.text
    directResult = direct.json()["result"]
    assert "unifiedQuery" not in directResult, directResult
    directContract = directResult["runContract"]
    assert directContract["degradation"]["degraded"] is True, directContract
    assert DEGRADATION_UNIFIED_NOT_BOUND in directContract["degradation"]["reasons"], (
        directContract
    )
    # 两条路径的**业务口径一致**
    assert directResult["overdueQty"] == unifiedResult["overdueQty"], (
        directResult,
        unifiedResult,
    )
    # 原配置可还原（monkeypatch 在用例结束后自动还原）
    assert os.environ.get("UNIFIED_SEMANTIC_QUERY_ENTRIES", "") == ""


# ---------------------------------------------------------------------------
# L1.06 权限侧 · D2 联验：无权必须拒绝
# ---------------------------------------------------------------------------


async def test_l1_unauthorized_identities_are_rejected(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """未授权 / 撤授权 ⇒ **拒绝**（不扩权、不降级到通用问答）。"""
    await createAppViaApi(
        client, appKey=PROC_APP, name="采购只读问答", organizationScope=None
    )
    await addGrantViaApi(client, PROC_APP, "ROLE", ROLE_PROC)
    await publishViaApi(client, appKey=PROC_APP, manifest=world["procManifest"])

    payload = {"question": "A 组织当前逾期未交行", "filters": {}}
    denied = await client.post(f"{BASE}/{PROC_APP}/query", headers=NONE_HEADERS, json=payload)
    assert denied.status_code == 403, denied.text
    assert denied.json()["details"]["code"] == "APPLICATION_NOT_AUTHORIZED", denied.text

    # 撤掉角色授权行 ⇒ 同一身份立即被拒（撤权立即生效）
    app = await appRow(dbSession, PROC_APP)
    grant = (
        await dbSession.execute(
            select(AiApplicationGrant).where(
                AiApplicationGrant.application_id == app.id
            )
        )
    ).scalars().first()
    assert grant is not None, "授权行不存在"
    revoked = await client.delete(
        f"{BASE}/{PROC_APP}/grants/{grant.id}", headers=ADMIN_HEADERS
    )
    assert revoked.status_code == 200, revoked.text
    afterRevoke = await client.post(
        f"{BASE}/{PROC_APP}/query", headers=PROC_HEADERS, json=payload
    )
    assert afterRevoke.status_code == 403, afterRevoke.text
    assert afterRevoke.json()["details"]["code"] == "APPLICATION_NOT_AUTHORIZED", (
        afterRevoke.text
    )


# ---------------------------------------------------------------------------
# L1.02 / L1.05 身份与口径侧 · 复用 #326 身份矩阵（补 #320 / #328 合入后的实测）
# ---------------------------------------------------------------------------


async def test_l1_identity_matrix_replay_matches_d2_samples(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """按 #326 身份矩阵（``identity-samples.csv``）复跑**应用运行面**。

    复用 D2 的身份别名与期望（不重造委托服务）：
    - ``p108-proc``（A）⇒ 2 行 60 件；
    - ``p108-proc-ab``（A+B）⇒ 3 行 140 件；
    - ``p108-none`` ⇒ 403 ``APPLICATION_NOT_AUTHORIZED``。
    """
    await createAppViaApi(
        client, appKey=PROC_APP, name="采购只读问答", organizationScope=None
    )
    await addGrantViaApi(client, PROC_APP, "ROLE", ROLE_PROC)
    await publishViaApi(client, appKey=PROC_APP, manifest=world["procManifest"])

    aOnly = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "逾期未交", "filters": {"organizationCodes": ["A"]}},
    )
    assert aOnly.status_code == 200, aOnly.text
    aResult = aOnly.json()["result"]
    assert aResult["overdueLines"] == 2, aResult
    assert aResult["overdueQty"] == 60, aResult

    aAndB = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers={"X-User-Id": "p108-proc-ab"},
        json={"question": "逾期未交", "filters": {"organizationCodes": ["A", "B"]}},
    )
    assert aAndB.status_code == 200, aAndB.text
    abResult = aAndB.json()["result"]
    assert abResult["overdueLines"] == 3, abResult
    assert abResult["overdueQty"] == 140, abResult

    unauthorized = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=NONE_HEADERS,
        json={"question": "逾期未交", "filters": {}},
    )
    assert unauthorized.status_code == 403, unauthorized.text
    assert unauthorized.json()["details"]["code"] == "APPLICATION_NOT_AUTHORIZED", (
        unauthorized.text
    )
