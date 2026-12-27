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
import json
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.ai_application_models import AiApplicationDatasetRow, AiApplicationGrant, AiApplicationRun
from app.domain.business_rule_models import BusinessRuleSet
from app.services.ai_application_query import _evaluateOverdue
from app.services.ai_application_rule_guard import today as ruleGuardToday
from app.services.ai_application_runtime import clearApplicationResultCache
from app.services.business_rule.procurement_rules import (
    OUTCOME_DUE_TODAY,
    OUTCOME_MISSING_DATE,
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
    PROC_AB_HEADERS,
    PROC_APP,
    PROC_DATASET,
    PROC_HEADERS,
    PROD_APP,
    ROLE_PROC,
    ROLE_PROD,
    addGrantViaApi,
    buildProcurementManifest,
    buildProductionManifest,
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
from app.tests.integration._v152_int_05_support import (
    DELEGATION_EVENT,
    PROD_INTERNAL_FILTERS,
    PROD_QUESTION,
    auditRows,
    categoryOf,
    errorCodeOf,
    internalQuery,
    internalRun,
    loginToken,
    mcpAppQuery,
    portSwitch,
    restOpenQuery,
    tableCounts,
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
# R16 · 运行时规则实际执行（原执行断点已补：清单锁定版本 → 求值 → 参与筛选汇总）
# ---------------------------------------------------------------------------


async def test_l1_rule_reference_is_stored_and_evaluated_by_execution_end(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """**执行端消费规则引用**（R16 目标：原「只存不执行」断点已补）。

    三种状态可区分：

    1. **仅引用**：清单 ``rules.items`` 存下 ``{code, version}``；
    2. **有效性校验**：发布 / 解析路径经 ``ai_application_rule_guard``（退役 / 过期 /
       未生效拦下，409 ``VERSION_RESOURCES_UNAVAILABLE``）；
    3. **执行参与答案**：运行时按清单锁定的 ``(code, version)`` 精确载入规则版本，
       调用 B2 既有求值器一次，确定性结论参与行筛选与汇总；运行结果与
       ``runContract`` 均可追到 ``ruleCode`` / ``ruleVersion`` / 命中分支 / 行键 /
       输入摘要（``factsDigest``）。

    ⚠️ 本用例由原特征测试（刻画「未执行」断点）改写为「已执行」断言；
    其余断言（清单引用 / 数据集口径 / 60 件真值）保留。
    """
    await seedSecondAdmin(dbSession)
    published = await publishRealProcurementRule(client)
    parsed = await _parsePublishedRule(client, published["code"])

    selections = _ruleSelectionsFor(world, parsed["code"], parsed["version"])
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

    # ① 清单侧：引用**确实**被存下来了（仅引用状态）
    manifest = await _publishedManifest(dbSession, PROC_APP)
    assert manifest["rules"]["items"] == [
        {"code": parsed["code"], "version": parsed["version"]}
    ], manifest["rules"]

    # ② 执行侧：按锁定版本求值，结论与命中可追溯
    assert result["ruleCode"] == parsed["code"], result
    assert result["ruleVersion"] == parsed["version"], result
    trace = result.get("ruleEvaluation")
    assert isinstance(trace, dict), result
    assert trace["ruleCode"] == parsed["code"], trace
    assert trace["ruleVersion"] == parsed["version"], trace
    assert trace["ruleDigest"] == parsed["digest"], trace
    assert isinstance(trace["factsDigest"], str) and len(trace["factsDigest"]) == 64, trace
    assert trace["overdueRowKeys"] == ["A:PO01:10", "A:PO04:10"], trace
    conclusions = {item["rowKey"]: item for item in trace["conclusions"]}
    assert conclusions["A:PO01:10"]["conclusion"] == OUTCOME_OVERDUE, conclusions
    assert conclusions["A:PO01:10"]["matchedRowId"] == "overdue", conclusions
    assert conclusions["A:PO01:20"]["conclusion"] == OUTCOME_DUE_TODAY, conclusions
    assert conclusions["A:PO01:20"]["matchedRowId"] == "due-today", conclusions
    # 缺事实（D4 无承诺日）⇒ 确定性分类为 MISSING_DATE，不并入逾期
    assert conclusions["A:PO03:10"]["conclusion"] == OUTCOME_MISSING_DATE, conclusions

    rowsByKey = {row["rowKey"]: row for row in result["rows"]}
    assert set(rowsByKey) == {"A:PO01:10", "A:PO04:10"}, rowsByKey
    assert rowsByKey["A:PO01:10"]["ruleConclusion"] == OUTCOME_OVERDUE, rowsByKey
    assert rowsByKey["A:PO01:10"]["ruleHitRowId"] == "overdue", rowsByKey

    # ③ 运行契约可追到具体规则版本
    contract = result.get("runContract")
    assert isinstance(contract, dict), result
    assert contract["ruleCode"] == parsed["code"], contract
    assert contract["ruleVersion"] == parsed["version"], contract
    assert contract["ruleDigest"] == parsed["digest"], contract
    assert contract["ruleFactsDigest"] == trace["factsDigest"], contract

    # ④ 运行结果来自数据集口径 + 规则筛选（60 件真值不变）
    assert result["kind"] == "OVERDUE_OPEN_LINES", result
    assert result["overdueQty"] == 60, result
    assert result["overdueLines"] == 2, result

    # ⑤ 重开运行：持久化记录保留同一规则追踪与契约
    reopened = await client.get(
        f"{BASE}/{PROC_APP}/runs/{body['runId']}", headers=PROC_HEADERS
    )
    assert reopened.status_code == 200, reopened.text
    reopenedResult = reopened.json()["result"]
    assert reopenedResult["ruleEvaluation"] == trace, reopenedResult
    assert reopenedResult["runContract"]["ruleCode"] == parsed["code"], reopenedResult
    assert reopenedResult["runContract"]["ruleVersion"] == parsed["version"], reopenedResult

    # ⑥ 证据与恢复：引用仅来自当前版本清单快照；恢复重验保留同一规则追踪
    evidence = await client.get(
        f"{BASE}/{PROC_APP}/runs/{body['runId']}/evidence", headers=PROC_HEADERS
    )
    assert evidence.status_code == 200, evidence.text
    evidenceBody = evidence.json()
    assert evidenceBody["runId"] == body["runId"]
    assert {item["snapshotId"] for item in evidenceBody["citations"]} == {
        "ont06-policy-v1"
    }
    resumed = await client.post(
        f"{BASE}/{PROC_APP}/runs/{body['runId']}/resume", headers=PROC_HEADERS
    )
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["resumed"] is True
    assert resumed.json()["result"]["ruleEvaluation"] == trace, resumed.json()
    _captureEvidence(
        "c02_runtime_trace.json",
        {
            "manifestRules": manifest["rules"],
            "status": run.status_code,
            "sessionId": body["sessionId"],
            "runId": body["runId"],
            "executionId": body["executionId"],
            "result": {
                "ruleCode": result["ruleCode"],
                "ruleVersion": result["ruleVersion"],
                "ruleEvaluation": trace,
                "rows": result["rows"],
                "overdueLines": result["overdueLines"],
                "overdueQty": result["overdueQty"],
                "runContract": contract,
                "answerStatus": result["answer"]["answerStatus"],
                "toolCalls": result["toolCalls"],
                "writeToolCalls": result["writeToolCalls"],
            },
            "reopened": {
                "status": reopened.status_code,
                "ruleEvaluation": reopenedResult["ruleEvaluation"],
                "runContractRule": {
                    "ruleCode": reopenedResult["runContract"]["ruleCode"],
                    "ruleVersion": reopenedResult["runContract"]["ruleVersion"],
                    "ruleDigest": reopenedResult["runContract"]["ruleDigest"],
                    "ruleFactsDigest": reopenedResult["runContract"]["ruleFactsDigest"],
                },
            },
            "evidence": {
                "status": evidence.status_code,
                "citations": evidenceBody["citations"],
            },
            "resumed": {
                "status": resumed.status_code,
                "resumed": resumed.json()["resumed"],
            },
        },
    )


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


# ---------------------------------------------------------------------------
# R16 · 运行时规则实际执行核验（T03–T08 / C03–C08）
# ---------------------------------------------------------------------------


def _captureEvidence(name: str, payload: dict[str, Any]) -> None:
    """设置 ``R16_EVIDENCE_DIR`` 时落脱敏证据 JSON（未设置则无副作用）。"""
    directory = os.environ.get("R16_EVIDENCE_DIR")
    if not directory:
        return
    Path(directory).mkdir(parents=True, exist_ok=True)
    (Path(directory) / name).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )


def _ruleSelectionsFor(
    world: dict[str, Any], code: str, version: int
) -> dict[str, Any]:
    """采购只读样例的选择键 + 指定已发布规则版本。"""
    selections = procSelections(world)
    selections["ruleCode"] = code
    selections["ruleVersion"] = version
    return selections


def _drillV2Definition() -> dict[str, Any]:
    """V2 演练口径（仅演练）：承诺日 = 当天也判逾期。

    V1（生产模板）里 ``due-today`` 行为 ``DUE_TODAY``；V2 把该行改为
    ``OVERDUE``（rowId 改名以示命中分支可区分），其余行（含 ``overdue``）
    逐字不变 ⇒ D1 / D6 结论与命中分支不变，仅 D2 由不逾期变为逾期。
    """
    changed = copy.deepcopy(PROCUREMENT_RULE_TEMPLATE)
    changed["code"] = PROCUREMENT_RULE_CODE
    rows: list[dict[str, Any]] = []
    for row in changed["rows"]:
        if row["rowId"] == "due-today":
            rows.append(
                {
                    **row,
                    "rowId": "overdue-including-today",
                    "conclusion": OUTCOME_OVERDUE,
                    "severity": "HIGH",
                    "explanation": "演练口径（含当日）：承诺日 = 当天且未交量 > 0 ⇒ 逾期",
                }
            )
        else:
            rows.append(row)
    changed["rows"] = rows
    changed["description"] = str(changed.get("description") or "") + "（演练口径：含当日）"
    return changed


async def _publishRuleDefinition(
    client: AsyncClient,
    definition: dict[str, Any],
    *,
    effectiveFrom: date | None = None,
    effectiveTo: date | None = None,
) -> dict[str, Any]:
    """经真实 REST 链路发布一张决策表（建草稿 → 四眼审批 → 发布）。"""
    created = await client.post(
        RULE_BASE, headers=ADMIN_HEADERS, json={"definition": definition}
    )
    assert created.status_code == 201, created.text
    code = str(definition["code"])
    approved = await client.post(
        f"{RULE_BASE}/{code}/approve", headers=ADMIN2_HEADERS
    )
    assert approved.status_code == 200, approved.text
    published = await client.post(
        f"{RULE_BASE}/{code}/publish",
        headers=ADMIN_HEADERS,
        json={
            "effectiveFrom": effectiveFrom.isoformat() if effectiveFrom else None,
            "effectiveTo": effectiveTo.isoformat() if effectiveTo else None,
        },
    )
    assert published.status_code == 200, published.text
    return published.json()


async def _switchToDrillV2(client: AsyncClient) -> dict[str, Any]:
    """下线正式 V1 后发布 V2 演练版（同 code 新版本）。"""
    retired = await client.post(
        f"{RULE_BASE}/{PROCUREMENT_RULE_CODE}/retire", headers=ADMIN_HEADERS
    )
    assert retired.status_code == 200, retired.text
    return await _publishRuleDefinition(client, _drillV2Definition())


async def _createRuleApp(
    client: AsyncClient,
    dbSession: AsyncSession,
    world: dict[str, Any],
    appKey: str,
    *,
    ruleCode: str,
    ruleVersion: int,
    name: str,
) -> int:
    """新建采购只读应用并发布（经设计器草稿 + 校验 + 发布）。"""
    await createAppViaApi(client, appKey=appKey, name=name, organizationScope=None)
    await addGrantViaApi(client, appKey, "ROLE", ROLE_PROC)
    versionNo = await _saveDraft(
        client, appKey, _ruleSelectionsFor(world, ruleCode, ruleVersion)
    )
    await _publishDraft(client, dbSession, appKey, versionNo)
    return versionNo


async def _queryApp(
    client: AsyncClient,
    appKey: str,
    *,
    headers: dict[str, str] = PROC_HEADERS,
    filters: dict[str, Any] | None = None,
    question: str = "A 组织当前逾期未交行",
    sessionId: str | None = None,
):
    payload: dict[str, Any] = {
        "question": question,
        "filters": filters or {},
    }
    if sessionId is not None:
        payload["sessionId"] = sessionId
    return await client.post(f"{BASE}/{appKey}/query", headers=headers, json=payload)


async def _countRuns(dbSession: AsyncSession) -> int:
    rows = (await dbSession.execute(select(AiApplicationRun))).scalars().all()
    return len(rows)


def _stableOpenPayload(payload: dict[str, Any]) -> dict[str, Any]:
    """去掉每次运行独有的标识后，做字段级深度相等比较。"""
    volatile = {"requestId", "runId", "executionId"}
    return {key: value for key, value in payload.items() if key not in volatile}


def _parseMcpErrorText(text: str) -> dict[str, str]:
    """严格解析 MCP 工具拒绝文案（非子串匹配）。"""
    import re

    matched = re.match(r"^\[([A-Z_]+)\]\s+([A-Z_]+):\s+(.*)$", text, re.S)
    if matched:
        return {
            "category": matched.group(1),
            "code": matched.group(2),
            "message": matched.group(3),
        }
    fallback = re.match(r"^\[([A-Z_]+)\]\s+(.*)$", text, re.S)
    if fallback:
        return {
            "category": fallback.group(1),
            "code": fallback.group(1),
            "message": fallback.group(2),
        }
    raise AssertionError(f"MCP 错误文案形状不符：{text!r}")


# ---------------------------------------------------------------------------
# C03 · 可辨识对照：V1 A=60；V2（含当日）D2 40 → A=100；D1/D6 不变；无规则原逻辑
# ---------------------------------------------------------------------------


async def test_c03_rule_ab_v1_60_v2_100_d1d6_unchanged_and_noRuleOriginal(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """固定身份 / 快照 / 日期下，V1 与 V2 演练规则差异可辨识；无规则组不虚构命中。"""
    await seedSecondAdmin(dbSession)
    v1 = await publishRealProcurementRule(client)
    assert int(v1["version"]) == 1, v1
    await _createRuleApp(
        client,
        dbSession,
        world,
        PROC_APP,
        ruleCode=PROCUREMENT_RULE_CODE,
        ruleVersion=int(v1["version"]),
        name="采购只读问答",
    )

    # ① V1（早于当日才算逾期）：A = 2 行 60 件
    v1Run = await _queryApp(client, PROC_APP, filters={"organizationCodes": ["A"]})
    assert v1Run.status_code == 200, v1Run.text
    v1Result = v1Run.json()["result"]
    assert v1Result["overdueQty"] == 60, v1Result
    assert v1Result["overdueLines"] == 2, v1Result
    assert sorted(row["sample"] for row in v1Result["rows"]) == ["D1", "D6"]
    assert {row["ruleConclusion"] for row in v1Result["rows"]} == {OUTCOME_OVERDUE}
    assert {row["ruleHitRowId"] for row in v1Result["rows"]} == {"overdue"}
    assert v1Result["ruleVersion"] == 1, v1Result
    v1Conclusions = {
        item["rowKey"]: item for item in v1Result["ruleEvaluation"]["conclusions"]
    }
    assert v1Conclusions["A:PO01:20"]["conclusion"] == OUTCOME_DUE_TODAY, v1Conclusions
    assert v1Conclusions["A:PO01:20"]["matchedRowId"] == "due-today", v1Conclusions
    assert v1Conclusions["A:PO01:10"]["conclusion"] == OUTCOME_OVERDUE
    assert v1Conclusions["A:PO01:10"]["matchedRowId"] == "overdue"
    assert v1Conclusions["A:PO04:10"]["conclusion"] == OUTCOME_OVERDUE
    assert v1Conclusions["A:PO04:10"]["matchedRowId"] == "overdue"

    # 追问甲（供应商收窄）：1 行 30 件
    jin = await _queryApp(
        client,
        PROC_APP,
        filters={"organizationCodes": ["A"], "supplierKeys": ["甲"]},
    )
    assert jin.status_code == 200, jin.text
    jinResult = jin.json()["result"]
    assert jinResult["overdueLines"] == 1, jinResult
    assert jinResult["overdueQty"] == 30, jinResult
    assert [row["sample"] for row in jinResult["rows"]] == ["D1"]

    # ② 无规则应用：遵循原逻辑（A = 60），且不虚构规则命中字段
    noRuleKey = f"{PROC_APP}-norule"
    await createAppViaApi(
        client, appKey=noRuleKey, name="采购只读问答（无规则对照）", organizationScope=None
    )
    await addGrantViaApi(client, noRuleKey, "ROLE", ROLE_PROC)
    noRuleManifest = buildProcurementManifest(
        releaseItem=world["releaseItem"],
        snapshotDigest=world["procSnapshotDigest"],
        modelId=world["modelId"],
        reportId=None,
        appKey=noRuleKey,
    )
    await publishViaApi(client, appKey=noRuleKey, manifest=noRuleManifest)
    noRuleRun = await _queryApp(client, noRuleKey, filters={"organizationCodes": ["A"]})
    assert noRuleRun.status_code == 200, noRuleRun.text
    noRuleResult = noRuleRun.json()["result"]
    assert noRuleResult["overdueQty"] == 60, noRuleResult
    assert noRuleResult["overdueLines"] == 2, noRuleResult
    assert "ruleCode" not in noRuleResult and "ruleEvaluation" not in noRuleResult
    assert noRuleResult["runContract"]["ruleCode"] is None, noRuleResult["runContract"]
    assert noRuleResult["runContract"]["ruleVersion"] is None
    assert all("ruleConclusion" not in row for row in noRuleResult["rows"])

    # ③ V2 演练（含当日）：D2 的 40 变逾期 ⇒ A = 3 行 100 件；D1/D6 仍 30
    v2 = await _switchToDrillV2(client)
    assert int(v2["version"]) == 2, v2
    assert v2["digest"] != v1["digest"], (v1, v2)
    drillKey = f"{PROC_APP}-v2-drill"
    await _createRuleApp(
        client,
        dbSession,
        world,
        drillKey,
        ruleCode=PROCUREMENT_RULE_CODE,
        ruleVersion=int(v2["version"]),
        name="采购只读问答（V2 演练：含当日）",
    )
    v2Run = await _queryApp(client, drillKey, filters={"organizationCodes": ["A"]})
    assert v2Run.status_code == 200, v2Run.text
    v2Result = v2Run.json()["result"]
    assert v2Result["overdueQty"] == 100, v2Result
    assert v2Result["overdueLines"] == 3, v2Result
    assert v2Result["ruleVersion"] == 2, v2Result
    rowsBySample = {row["sample"]: row for row in v2Result["rows"]}
    assert set(rowsBySample) == {"D1", "D2", "D6"}, rowsBySample
    assert rowsBySample["D2"]["openQty"] == 40, rowsBySample["D2"]
    assert rowsBySample["D2"]["ruleConclusion"] == OUTCOME_OVERDUE
    assert rowsBySample["D2"]["ruleHitRowId"] == "overdue-including-today"
    assert rowsBySample["D1"]["openQty"] == 30 and rowsBySample["D6"]["openQty"] == 30
    assert rowsBySample["D1"]["ruleHitRowId"] == "overdue"
    assert rowsBySample["D6"]["ruleHitRowId"] == "overdue"
    v2Conclusions = {
        item["rowKey"]: item for item in v2Result["ruleEvaluation"]["conclusions"]
    }
    assert v2Conclusions["A:PO01:20"]["conclusion"] == OUTCOME_OVERDUE
    assert v2Conclusions["A:PO01:20"]["matchedRowId"] == "overdue-including-today"
    # D1 / D6 的结论与命中分支逐项不变
    for rowKey in ("A:PO01:10", "A:PO04:10"):
        assert v2Conclusions[rowKey]["conclusion"] == v1Conclusions[rowKey]["conclusion"]
        assert v2Conclusions[rowKey]["matchedRowId"] == v1Conclusions[rowKey]["matchedRowId"]

    # ④ 正式口径仍为 V1：老 V1 应用明确阻止（不静默换成同名最新版 V2）
    blocked = await _queryApp(client, PROC_APP, filters={"organizationCodes": ["A"]})
    assert blocked.status_code == 409, blocked.text
    details = blocked.json()["details"]
    assert details["code"] == "VERSION_RESOURCES_UNAVAILABLE", details
    assert "RULE_RETIRED" in {item["reason"] for item in details["errors"]}, details

    # ⑤ 恢复正式 V1：回退规则版本 ⇒ 老应用恢复 60 件
    rolled = await client.post(
        f"{RULE_BASE}/{PROCUREMENT_RULE_CODE}/rollback", headers=ADMIN_HEADERS
    )
    assert rolled.status_code == 200, rolled.text
    assert int(rolled.json()["version"]) == 1, rolled.json()
    restored = await _queryApp(client, PROC_APP, filters={"organizationCodes": ["A"]})
    assert restored.status_code == 200, restored.text
    restoredResult = restored.json()["result"]
    assert restoredResult["overdueQty"] == 60, restoredResult
    assert restoredResult["ruleVersion"] == 1, restoredResult
    _captureEvidence(
        "c03_rule_ab.json",
        {
            "v1": {
                "status": v1Run.status_code,
                "runId": v1Run.json()["runId"],
                "ruleVersion": v1Result["ruleVersion"],
                "overdueLines": v1Result["overdueLines"],
                "overdueQty": v1Result["overdueQty"],
                "rows": v1Result["rows"],
                "ruleEvaluation": v1Result["ruleEvaluation"],
            },
            "v1Jin": {
                "status": jin.status_code,
                "runId": jin.json()["runId"],
                "overdueQty": jinResult["overdueQty"],
                "rows": jinResult["rows"],
            },
            "noRule": {
                "status": noRuleRun.status_code,
                "runId": noRuleRun.json()["runId"],
                "overdueQty": noRuleResult["overdueQty"],
                "ruleCode": noRuleResult.get("ruleCode"),
                "runContractRuleCode": noRuleResult["runContract"]["ruleCode"],
                "rowKeys": [row["rowKey"] for row in noRuleResult["rows"]],
            },
            "v2Drill": {
                "status": v2Run.status_code,
                "runId": v2Run.json()["runId"],
                "ruleVersion": v2Result["ruleVersion"],
                "overdueLines": v2Result["overdueLines"],
                "overdueQty": v2Result["overdueQty"],
                "rows": v2Result["rows"],
                "ruleEvaluation": v2Result["ruleEvaluation"],
            },
            "v1BlockedAfterV2": {
                "status": blocked.status_code,
                "details": blocked.json()["details"],
            },
            "restored": {
                "status": restored.status_code,
                "runId": restored.json()["runId"],
                "ruleVersion": restoredResult["ruleVersion"],
                "overdueQty": restoredResult["overdueQty"],
            },
        },
    )


# ---------------------------------------------------------------------------
# C03/C06 · 有效期基准日：UTC 当日 + 左闭右开（与 guard 同一把尺）
# ---------------------------------------------------------------------------


async def test_c03_rule_validity_uses_utc_today_leftClosedRightOpen(
    client: AsyncClient,
    dbSession: AsyncSession,
    world,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """规则有效期按 **UTC 当日**、**左闭右开**：生效日当天有效，截止日当天已过期。"""
    await seedSecondAdmin(dbSession)
    # UTC 基准日（与 guard 现有口径一致；本地时区不得参与）
    fixedToday = datetime.now(UTC).date()
    assert ruleGuardToday() == datetime.now(UTC).date()
    monkeypatch.setattr(
        "app.services.ai_application_rule_guard.today", lambda: fixedToday
    )

    tomorrow = fixedToday + timedelta(days=1)
    published = await publishRealProcurementRule(
        client, effectiveFrom=fixedToday, effectiveTo=tomorrow
    )
    assert published["effectiveFrom"] == fixedToday.isoformat(), published
    assert published["effectiveTo"] == tomorrow.isoformat(), published
    await _createRuleApp(
        client,
        dbSession,
        world,
        PROC_APP,
        ruleCode=PROCUREMENT_RULE_CODE,
        ruleVersion=int(published["version"]),
        name="采购只读问答",
    )

    # 左闭：生效日 = 今天 ⇒ 仍有效
    ok = await _queryApp(client, PROC_APP, filters={"organizationCodes": ["A"]})
    assert ok.status_code == 200, ok.text
    assert ok.json()["result"]["overdueQty"] == 60

    # 右开：到达 effective_to 当天 ⇒ 已过期（409 复用既有资源不可用契约）
    monkeypatch.setattr(
        "app.services.ai_application_rule_guard.today", lambda: tomorrow
    )
    runsBefore = await _countRuns(dbSession)
    expired = await _queryApp(client, PROC_APP, filters={"organizationCodes": ["A"]})
    assert expired.status_code == 409, expired.text
    details = expired.json()["details"]
    assert details["code"] == "VERSION_RESOURCES_UNAVAILABLE", details
    assert "RULE_EXPIRED" in {item["reason"] for item in details["errors"]}, details
    assert "result" not in expired.json(), expired.json()
    assert await _countRuns(dbSession) == runsBefore


# ---------------------------------------------------------------------------
# C04 · 最小执行缺口：复用 B2 既有求值器一次；模型不替代裁决；双路径一致
# ---------------------------------------------------------------------------


async def test_c04_rule_usesExistingEvaluatorOnce_onDirectAndUnifiedPaths(
    client: AsyncClient,
    dbSession: AsyncSession,
    world,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """每次运行只调用 B2 既有求值器一次；直查与统一路径都执行同一确定性裁决。"""
    await seedSecondAdmin(dbSession)
    await publishRealProcurementRule(client)
    await _createRuleApp(
        client,
        dbSession,
        world,
        PROC_APP,
        ruleCode=PROCUREMENT_RULE_CODE,
        ruleVersion=1,
        name="采购只读问答",
    )
    import app.services.ai_application_rule_execution as ruleExecution

    calls: list[int] = []
    original = ruleExecution.evaluateAll

    def countingEvaluateAll(table: Any, factList: Any) -> list[Any]:
        calls.append(1)
        return original(table, factList)

    monkeypatch.setattr(ruleExecution, "evaluateAll", countingEvaluateAll)

    # ① 旧直查路径：一次求值
    direct = await _queryApp(client, PROC_APP, filters={"organizationCodes": ["A"]})
    assert direct.status_code == 200, direct.text
    directBody = direct.json()
    directResult = directBody["result"]
    assert len(calls) == 1, calls
    assert directResult["overdueQty"] == 60, directResult
    assert directResult["ruleVersion"] == 1, directResult
    # 模型不可用（LLM_UNAVAILABLE）时确定性规则结果仍正确 ⇒ 模型不替代裁决
    assert directResult["answer"]["answerStatus"] != "OK", directResult["answer"]
    assert directResult["ruleEvaluation"]["overdueRowKeys"] == [
        "A:PO01:10",
        "A:PO04:10",
    ]

    # ② 统一语义查询路径：同一编排点再调用一次既有求值器，结论一致
    monkeypatch.setenv("UNIFIED_SEMANTIC_QUERY_ENTRIES", "ai_application")
    getSettings.cache_clear()
    clearApplicationResultCache()
    clearUnifiedQueryCache()
    unified = await _queryApp(client, PROC_APP, filters={"organizationCodes": ["A"]})
    assert unified.status_code == 200, unified.text
    unifiedResult = unified.json()["result"]
    assert len(calls) == 2, calls
    assert isinstance(unifiedResult.get("unifiedQuery"), dict), unifiedResult
    assert unifiedResult["overdueQty"] == directResult["overdueQty"] == 60
    assert unifiedResult["ruleVersion"] == 1
    assert (
        unifiedResult["ruleEvaluation"]["factsDigest"]
        == directResult["ruleEvaluation"]["factsDigest"]
    )
    assert unifiedResult["ruleEvaluation"]["overdueRowKeys"] == [
        "A:PO01:10",
        "A:PO04:10",
    ]


async def test_c04_ruleSummaryMultiUnit_doesNotSumDifferentUnits(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """规则筛选后的汇总按单位分组：不同单位不直接相加（多单位 ⇒ 不产出单值总量）。"""
    await seedSecondAdmin(dbSession)
    await publishRealProcurementRule(client)
    await _createRuleApp(
        client,
        dbSession,
        world,
        PROC_APP,
        ruleCode=PROCUREMENT_RULE_CODE,
        ruleVersion=1,
        name="采购只读问答",
    )
    dbSession.add(
        AiApplicationDatasetRow(
            dataset_key=PROC_DATASET,
            org_code="A",
            row_key="A:PO06:10",
            payload={
                "sample": "D8-箱",
                "orgCode": "A",
                "poNo": "PO06",
                "poLine": "10",
                "supplierCode": "乙",
                "expectedDate": "2026-12-12",
                "orderQty": 5,
                "orderStatus": "OPEN",
                "unit": "箱",
                "siteCode": "SITE_A",
                "receipts": [],
            },
            created_by="p108-admin",
        )
    )
    await dbSession.commit()

    run = await _queryApp(client, PROC_APP, filters={"organizationCodes": ["A"]})
    assert run.status_code == 200, run.text
    result = run.json()["result"]
    assert result["overdueLines"] == 3, result
    assert result["overdueByUnit"] == [
        {"unit": "件", "lines": 2, "qty": 60},
        {"unit": "箱", "lines": 1, "qty": 5},
    ], result["overdueByUnit"]
    assert result["overdueQty"] is None, result
    assert result["ruleEvaluation"]["overdueRowKeys"] == [
        "A:PO01:10",
        "A:PO04:10",
        "A:PO06:10",
    ]
    _captureEvidence(
        "c04_multi_unit.json",
        {
            "status": run.status_code,
            "runId": run.json()["runId"],
            "overdueLines": result["overdueLines"],
            "overdueByUnit": result["overdueByUnit"],
            "overdueQty": result["overdueQty"],
            "overdueRowKeys": result["ruleEvaluation"]["overdueRowKeys"],
        },
    )


# ---------------------------------------------------------------------------
# C05 · 版本与证据：同应用发布 V2、旧会话明确阻止、锁定版不替换、缓存隔离
# ---------------------------------------------------------------------------


async def test_c05_sameAppV2_versionTrace_oldSessionBlocked_cachesIsolated(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """同应用发布 V2：旧会话按原契约明确阻止；新会话走 V2；运行可追到具体版本。"""
    await seedSecondAdmin(dbSession)
    v1 = await publishRealProcurementRule(client)
    await _createRuleApp(
        client,
        dbSession,
        world,
        PROC_APP,
        ruleCode=PROCUREMENT_RULE_CODE,
        ruleVersion=int(v1["version"]),
        name="采购只读问答",
    )

    # ① 旧会话固定在 app v1 / rule v1 ⇒ 60 件，运行记录落真实库
    created = await client.post(f"{BASE}/{PROC_APP}/sessions", headers=PROC_HEADERS)
    assert created.status_code == 201, created.text
    sessionId = created.json()["sessionId"]
    runV1 = await _queryApp(
        client,
        PROC_APP,
        sessionId=sessionId,
        filters={"organizationCodes": ["A"]},
        question="哪些订单逾期？",
    )
    assert runV1.status_code == 200, runV1.text
    bodyV1 = runV1.json()
    resultV1 = bodyV1["result"]
    assert resultV1["overdueQty"] == 60, resultV1
    assert resultV1["ruleVersion"] == 1, resultV1
    traceV1 = resultV1["ruleEvaluation"]
    dbV1 = (
        await dbSession.execute(
            select(AiApplicationRun).where(AiApplicationRun.run_id == bodyV1["runId"])
        )
    ).scalars().one()
    assert dbV1.result["ruleCode"] == PROCUREMENT_RULE_CODE, dbV1.result
    assert dbV1.result["ruleVersion"] == 1, dbV1.result
    assert dbV1.result["runContract"]["ruleVersion"] == 1, dbV1.result
    assert dbV1.result["ruleEvaluation"]["factsDigest"] == traceV1["factsDigest"]
    assert dbV1.result["ruleEvaluation"]["overdueRowKeys"] == [
        "A:PO01:10",
        "A:PO04:10",
    ]
    from app.services import ai_application_runtime as runtimeModule

    keysV1 = set(runtimeModule._RESULT_CACHE)
    assert keysV1, "V1 基础结果应进入结果缓存"

    # ② 同应用发布 V2（引用同名规则新版本）；旧会话按原契约保留，但锁定规则已退役 ⇒ 明确阻止
    v2 = await _switchToDrillV2(client)
    versionNo2 = await _saveDraft(
        client,
        PROC_APP,
        _ruleSelectionsFor(world, PROCUREMENT_RULE_CODE, int(v2["version"])),
    )
    await _publishDraft(client, dbSession, PROC_APP, versionNo2)
    # 发布换版 ⇒ 该应用旧版本缓存失效（不把 v1 结果当 v2 复用）
    assert keysV1.isdisjoint(set(runtimeModule._RESULT_CACHE))

    runsBefore = await _countRuns(dbSession)
    oldSession = await _queryApp(
        client,
        PROC_APP,
        sessionId=sessionId,
        filters={"organizationCodes": ["A"]},
        question="哪些订单逾期？",
    )
    assert oldSession.status_code == 409, oldSession.text
    details = oldSession.json()["details"]
    assert details["code"] == "VERSION_RESOURCES_UNAVAILABLE", details
    assert "RULE_RETIRED" in {item["reason"] for item in details["errors"]}, details
    assert "result" not in oldSession.json()
    assert await _countRuns(dbSession) == runsBefore

    # ③ 新会话 / 新解析命中 app V2 ⇒ 100 件（不把最新版塞给旧会话）
    runV2 = await _queryApp(
        client, PROC_APP, filters={"organizationCodes": ["A"]}, question="哪些订单逾期？"
    )
    assert runV2.status_code == 200, runV2.text
    bodyV2 = runV2.json()
    resultV2 = bodyV2["result"]
    assert bodyV2["runId"] != bodyV1["runId"]
    assert resultV2["overdueQty"] == 100, resultV2
    assert resultV2["ruleVersion"] == 2, resultV2
    assert resultV2["ruleEvaluation"]["ruleCode"] == PROCUREMENT_RULE_CODE

    # ④ 旧运行记录保留原锁定版本与输入摘要（不被最新同名版替换）
    dbSession.expire_all()
    dbV1Again = (
        await dbSession.execute(
            select(AiApplicationRun).where(AiApplicationRun.run_id == bodyV1["runId"])
        )
    ).scalars().one()
    assert dbV1Again.result["ruleVersion"] == 1, dbV1Again.result
    assert dbV1Again.result["overdueQty"] == 60, dbV1Again.result
    assert (
        dbV1Again.result["ruleEvaluation"]["factsDigest"]
        == dbV1.result["ruleEvaluation"]["factsDigest"]
    )
    dbV2 = (
        await dbSession.execute(
            select(AiApplicationRun).where(AiApplicationRun.run_id == bodyV2["runId"])
        )
    ).scalars().one()
    assert dbV2.result["ruleVersion"] == 2, dbV2.result
    assert dbV2.result["overdueQty"] == 100, dbV2.result

    # ⑥ 规则版本行各有独立摘要与状态（未互相覆盖）
    ruleRows = (
        await dbSession.execute(
            select(BusinessRuleSet).where(BusinessRuleSet.code == PROCUREMENT_RULE_CODE)
        )
    ).scalars().all()
    byVersion = {int(row.version): row for row in ruleRows}
    assert byVersion[1].status == "ARCHIVED" and byVersion[2].status == "PUBLISHED"
    assert byVersion[1].digest == v1["digest"]
    assert byVersion[2].digest == v2["digest"]

    # ⑤ 不同版本基础结果缓存隔离：v2 缓存键与 v1 缓存键不相交
    keysV2 = set(runtimeModule._RESULT_CACHE)
    assert keysV2 and keysV1.isdisjoint(keysV2), (keysV1, keysV2)
    assert dbV1.result["ruleVersion"] == 1 and dbV2.result["ruleVersion"] == 2

    # ⑦ 恢复原应用版本与正式 V1（T08 前置）
    ruleRolled = await client.post(
        f"{RULE_BASE}/{PROCUREMENT_RULE_CODE}/rollback", headers=ADMIN_HEADERS
    )
    assert ruleRolled.status_code == 200, ruleRolled.text
    current = await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)
    assert current.status_code == 200, current.text
    rolledBack = await client.post(
        f"{BASE}/{PROC_APP}/rollback",
        headers=ADMIN_HEADERS,
        json={"targetVersionNo": 1, "expectedRevision": current.json()["revision"]},
    )
    assert rolledBack.status_code == 200, rolledBack.text
    assert rolledBack.json()["activeVersionNo"] == 1, rolledBack.json()
    restored = await _queryApp(client, PROC_APP, filters={"organizationCodes": ["A"]})
    assert restored.status_code == 200, restored.text
    assert restored.json()["result"]["overdueQty"] == 60
    assert restored.json()["result"]["ruleVersion"] == 1
    keysRestored = set(runtimeModule._RESULT_CACHE)
    assert keysRestored == keysV1, (keysRestored, keysV1)
    assert keysRestored.isdisjoint(keysV2)
    _captureEvidence(
        "c05_version_evidence.json",
        {
            "v1": {
                "status": runV1.status_code,
                "sessionId": sessionId,
                "runId": bodyV1["runId"],
                "executionId": bodyV1["executionId"],
                "ruleVersion": resultV1["ruleVersion"],
                "overdueQty": resultV1["overdueQty"],
                "ruleEvaluation": traceV1,
                "dbRuleVersion": dbV1.result["ruleVersion"],
                "runContractRule": {
                    "ruleCode": dbV1.result["runContract"]["ruleCode"],
                    "ruleVersion": dbV1.result["runContract"]["ruleVersion"],
                },
            },
            "publishedV2": {
                "ruleVersion": int(v2["version"]),
                "ruleDigest": v2["digest"],
                "appVersionNo": versionNo2,
                "ruleRows": {
                    "v1Status": byVersion[1].status,
                    "v2Status": byVersion[2].status,
                },
            },
            "oldSessionBlocked": {
                "status": oldSession.status_code,
                "details": details,
                "runCountUnchanged": True,
            },
            "v2": {
                "status": runV2.status_code,
                "runId": bodyV2["runId"],
                "executionId": bodyV2["executionId"],
                "ruleVersion": resultV2["ruleVersion"],
                "overdueQty": resultV2["overdueQty"],
                "ruleEvaluation": resultV2["ruleEvaluation"],
                "dbRuleVersion": dbV2.result["ruleVersion"],
            },
            "cache": {
                "v1Keys": sorted(keysV1),
                "v2Keys": sorted(keysV2),
                "restoredKeys": sorted(keysRestored),
                "v1V2Disjoint": keysV1.isdisjoint(keysV2),
                "restoredEqualsV1": keysRestored == keysV1,
            },
            "restored": {
                "status": restored.status_code,
                "ruleVersion": restored.json()["result"]["ruleVersion"],
                "overdueQty": restored.json()["result"]["overdueQty"],
            },
        },
    )


# ---------------------------------------------------------------------------
# C06 · 异常与撤权：求值失败 / 事实映射未批准 / 缺事实 / 撤权 / 不泄露
# ---------------------------------------------------------------------------


async def test_c06_ruleFailures_failClosed_noFakeNormalNumbers(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """依赖规则无法执行时 **409 fail closed**，不输出假正常数、不伪造命中。"""
    await seedSecondAdmin(dbSession)
    # ① 事实映射未批准（generic 域规则）⇒ RULE_FACT_MAPPING_UNAVAILABLE
    genericDef = {
        "code": "GENERIC_R16_DEMO",
        "name": "通用演示规则（事实映射未批准）",
        "domain": "generic",
        "fields": ["outcome", "value"],
        "rows": [
            {
                "rowId": "r1",
                "priority": 10,
                "whenAll": [
                    {"field": "outcome", "operator": "eq", "value": "X"},
                ],
                "conclusion": "Y",
                "severity": "INFO",
                "explanation": "通用域示例行",
            }
        ],
        "defaultConclusion": "NO_MATCH",
    }
    publishedGeneric = await _publishRuleDefinition(client, genericDef)
    assert int(publishedGeneric["version"]) == 1
    genericKey = f"{PROC_APP}-generic"
    await _createRuleApp(
        client,
        dbSession,
        world,
        genericKey,
        ruleCode="GENERIC_R16_DEMO",
        ruleVersion=1,
        name="采购只读问答（通用规则）",
    )
    runsBefore = await _countRuns(dbSession)
    rejects = await _queryApp(client, genericKey, filters={"organizationCodes": ["A"]})
    assert rejects.status_code == 409, rejects.text
    assert rejects.json()["details"]["code"] == "RULE_FACT_MAPPING_UNAVAILABLE"
    assert "result" not in rejects.json()
    assert await _countRuns(dbSession) == runsBefore

    # ② 正常规则 + 缺事实（D4 无日期）⇒ MISSING_DATE 确定性分类，不并入逾期
    v1 = await publishRealProcurementRule(client)
    await _createRuleApp(
        client,
        dbSession,
        world,
        PROC_APP,
        ruleCode=PROCUREMENT_RULE_CODE,
        ruleVersion=int(v1["version"]),
        name="采购只读问答",
    )
    okRun = await _queryApp(client, PROC_APP, filters={"organizationCodes": ["A"]})
    assert okRun.status_code == 200, okRun.text
    okResult = okRun.json()["result"]
    conclusions = {
        item["rowKey"]: item for item in okResult["ruleEvaluation"]["conclusions"]
    }
    assert conclusions["A:PO03:10"]["conclusion"] == OUTCOME_MISSING_DATE, conclusions
    assert "A:PO03:10" not in okResult["ruleEvaluation"]["overdueRowKeys"]
    assert any(
        row["rowKey"] == "A:PO03:10" for row in okResult["anomaliesNoDate"]
    )

    # ②b 多规则组合语义未批准 ⇒ 409 RULE_EVALUATION_FAILED（不擅自定义组合裁决）
    multiKey = f"{PROC_APP}-multi"
    await createAppViaApi(
        client, appKey=multiKey, name="采购只读问答（多规则）", organizationScope=None
    )
    await addGrantViaApi(client, multiKey, "ROLE", ROLE_PROC)
    multiManifest = buildProcurementManifest(
        releaseItem=world["releaseItem"],
        snapshotDigest=world["procSnapshotDigest"],
        modelId=world["modelId"],
        reportId=None,
        appKey=multiKey,
    )
    multiManifest["rules"] = {
        "items": [
            {"code": PROCUREMENT_RULE_CODE, "version": int(v1["version"])},
            {"code": "GENERIC_R16_DEMO", "version": 1},
        ],
        "emptyReason": None,
    }
    await publishViaApi(client, appKey=multiKey, manifest=multiManifest)
    multiRunsBefore = await _countRuns(dbSession)
    multiReject = await _queryApp(
        client, multiKey, filters={"organizationCodes": ["A"]}
    )
    assert multiReject.status_code == 409, multiReject.text
    assert multiReject.json()["details"]["code"] == "RULE_EVALUATION_FAILED"
    assert "result" not in multiReject.json()
    assert await _countRuns(dbSession) == multiRunsBefore

    # ③ 求值失败（已发布定义在存储中被破坏）⇒ RULE_EVALUATION_FAILED，不输出旧正常数
    runsBefore = await _countRuns(dbSession)
    await dbSession.execute(
        text(
            "UPDATE business_rule_set SET definition = CAST(:payload AS jsonb) "
            "WHERE code = :code AND version = :version"
        ),
        {
            "payload": '{"badKey": 1}',
            "code": PROCUREMENT_RULE_CODE,
            "version": int(v1["version"]),
        },
    )
    await dbSession.commit()
    # 命中基础结果缓存也必须复验/求值规则（fail closed，不返回旧正常数）
    broken = await _queryApp(client, PROC_APP, filters={"organizationCodes": ["A"]})
    assert broken.status_code == 409, broken.text
    brokenBody = broken.json()
    assert brokenBody["details"]["code"] == "RULE_EVALUATION_FAILED", brokenBody
    assert brokenBody["details"]["reason"] == "RULE_DIGEST_MISMATCH", brokenBody
    assert "result" not in brokenBody
    serializedBroken = json.dumps(brokenBody, ensure_ascii=False)
    assert "Traceback" not in serializedBroken and "app/services" not in serializedBroken
    assert await _countRuns(dbSession) == runsBefore

    # ④ 退役：既有 409 契约（运行面不静默按无规则继续跑）
    retired = await client.post(
        f"{RULE_BASE}/{PROCUREMENT_RULE_CODE}/retire", headers=ADMIN_HEADERS
    )
    assert retired.status_code == 200, retired.text
    afterRetire = await _queryApp(client, PROC_APP, filters={"organizationCodes": ["A"]})
    assert afterRetire.status_code == 409, afterRetire.text
    assert afterRetire.json()["details"]["code"] == "VERSION_RESOURCES_UNAVAILABLE"
    assert "RULE_RETIRED" in {
        item["reason"] for item in afterRetire.json()["details"]["errors"]
    }
    assert await _countRuns(dbSession) == runsBefore
    _captureEvidence(
        "c06_fail_closed.json",
        {
            "mappingUnavailable": {
                "status": rejects.status_code,
                "details": rejects.json()["details"],
                "hasResult": "result" in rejects.json(),
            },
            "missingFact": {
                "status": okRun.status_code,
                "runId": okRun.json()["runId"],
                "conclusionA_PO03_10": conclusions["A:PO03:10"],
                "overdueRowKeys": okResult["ruleEvaluation"]["overdueRowKeys"],
                "anomaliesNoDateRowKeys": [
                    row["rowKey"] for row in okResult["anomaliesNoDate"]
                ],
            },
            "multiRuleUnsupported": {
                "status": multiReject.status_code,
                "details": multiReject.json()["details"],
                "hasResult": "result" in multiReject.json(),
            },
            "evaluationFailed": {
                "status": broken.status_code,
                "details": brokenBody["details"],
                "hasResult": "result" in brokenBody,
            },
            "retired": {
                "status": afterRetire.status_code,
                "details": afterRetire.json()["details"],
                "hasResult": "result" in afterRetire.json(),
            },
        },
    )


async def test_c06_ruleScope_noCrossOrg_noCrossUserLeak_revokeImmediate(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """规则参与后仍不扩权：跨组织 403、跨用户/跨应用不可见、撤权立即 403 且不增运行。"""
    await seedSecondAdmin(dbSession)
    await publishRealProcurementRule(client)
    await _createRuleApp(
        client,
        dbSession,
        world,
        PROC_APP,
        ruleCode=PROCUREMENT_RULE_CODE,
        ruleVersion=1,
        name="采购只读问答",
    )

    # A 身份：2 行 60 件；授权 A+B 身份：3 行 140 件（含 B:PO01:10，无跨组织泄露）
    aRun = await _queryApp(client, PROC_APP, filters={"organizationCodes": ["A"]})
    assert aRun.status_code == 200, aRun.text
    aBody = aRun.json()
    aResult = aBody["result"]
    assert aResult["overdueQty"] == 60 and aResult["overdueLines"] == 2
    assert "B:PO01:10" not in {
        item["rowKey"] for item in aResult["ruleEvaluation"]["conclusions"]
    }

    # 同参数不同主体：缓存按主体/授权范围隔离（不复用他人条目）
    from app.services import ai_application_runtime as runtimeModule

    keysAfterA = set(runtimeModule._RESULT_CACHE)
    abSameA = await _queryApp(
        client,
        PROC_APP,
        headers=PROC_AB_HEADERS,
        filters={"organizationCodes": ["A"]},
    )
    assert abSameA.status_code == 200, abSameA.text
    assert abSameA.json()["result"]["overdueQty"] == 60
    assert set(runtimeModule._RESULT_CACHE) - keysAfterA

    abRun = await _queryApp(
        client,
        PROC_APP,
        headers=PROC_AB_HEADERS,
        filters={"organizationCodes": ["A", "B"]},
    )
    assert abRun.status_code == 200, abRun.text
    abResult = abRun.json()["result"]
    assert abResult["overdueQty"] == 140 and abResult["overdueLines"] == 3
    assert "B:PO01:10" in {
        item["rowKey"] for item in abResult["ruleEvaluation"]["conclusions"]
    }
    assert (
        abResult["ruleEvaluation"]["factsDigest"]
        != aResult["ruleEvaluation"]["factsDigest"]
    )

    # A 身份请求 B 组织 ⇒ 403 ORGANIZATION_OUT_OF_SCOPE（不扩权）
    outOfScope = await _queryApp(
        client, PROC_APP, filters={"organizationCodes": ["B"]}
    )
    assert outOfScope.status_code == 403, outOfScope.text
    assert outOfScope.json()["details"]["code"] == "ORGANIZATION_OUT_OF_SCOPE"

    # 跨用户读取运行 / 证据 ⇒ 404 不泄露存在性
    crossUser = await client.get(
        f"{BASE}/{PROC_APP}/runs/{aBody['runId']}", headers=PROC_AB_HEADERS
    )
    assert crossUser.status_code == 404, crossUser.text
    crossEvidence = await client.get(
        f"{BASE}/{PROC_APP}/runs/{aBody['runId']}/evidence",
        headers=PROC_AB_HEADERS,
    )
    assert crossEvidence.status_code == 404, crossEvidence.text

    # 撤权（删除授权行）⇒ 同一身份立即 403，且不新增运行
    runsBefore = await _countRuns(dbSession)
    app = await appRow(dbSession, PROC_APP)
    grant = (
        await dbSession.execute(
            select(AiApplicationGrant).where(AiApplicationGrant.application_id == app.id)
        )
    ).scalars().first()
    assert grant is not None
    revoked = await client.delete(
        f"{BASE}/{PROC_APP}/grants/{grant.id}", headers=ADMIN_HEADERS
    )
    assert revoked.status_code == 200, revoked.text
    afterRevoke = await _queryApp(client, PROC_APP, filters={"organizationCodes": ["A"]})
    assert afterRevoke.status_code == 403, afterRevoke.text
    assert afterRevoke.json()["details"]["code"] == "APPLICATION_NOT_AUTHORIZED"
    assert await _countRuns(dbSession) == runsBefore
    _captureEvidence(
        "c06_scope_revocation.json",
        {
            "aRun": {
                "status": aRun.status_code,
                "runId": aBody["runId"],
                "overdueQty": aResult["overdueQty"],
                "overdueRowKeys": aResult["ruleEvaluation"]["overdueRowKeys"],
                "factsDigest": aResult["ruleEvaluation"]["factsDigest"],
            },
            "abRun": {
                "status": abRun.status_code,
                "runId": abRun.json()["runId"],
                "overdueQty": abResult["overdueQty"],
                "overdueRowKeys": abResult["ruleEvaluation"]["overdueRowKeys"],
                "factsDigest": abResult["ruleEvaluation"]["factsDigest"],
            },
            "outOfScope": {
                "status": outOfScope.status_code,
                "code": outOfScope.json()["details"]["code"],
            },
            "crossUserRun": crossUser.status_code,
            "crossUserEvidence": crossEvidence.status_code,
            "afterRevoke": {
                "status": afterRevoke.status_code,
                "code": afterRevoke.json()["details"]["code"],
            },
        },
    )


# ---------------------------------------------------------------------------
# C07 / C08 · 恢复 V1 联验（内部/REST/MCP 字段级一致）与回退保留证据
# ---------------------------------------------------------------------------


async def test_c07_restoreV1_threeEnds_fieldLevel_zeroWrites_switches_and_rollback(
    client: AsyncClient,
    dbSession: AsyncSession,
    world,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """恢复 V1 后：采购 60/甲 30、生产 73.33%、内部/REST/MCP 逐字段一致、零业务写入。"""
    if not getSettings().jwtSecret:
        monkeypatch.setenv("JWT_SECRET", "x" * 32)
        getSettings.cache_clear()
    await seedSecondAdmin(dbSession)

    # ① 发布正式 V1 采购规则 + 采购应用；生产应用无规则
    v1 = await publishRealProcurementRule(client)
    await _createRuleApp(
        client,
        dbSession,
        world,
        PROC_APP,
        ruleCode=PROCUREMENT_RULE_CODE,
        ruleVersion=int(v1["version"]),
        name="采购只读问答",
    )
    await createAppViaApi(
        client,
        appKey=PROD_APP,
        name="生产计划达成率",
        organizationScope="PLANT",
    )
    await addGrantViaApi(client, PROD_APP, "ROLE", ROLE_PROD)
    prodManifest = buildProductionManifest(
        releaseItem=world["releaseItem"],
        snapshotDigest=world["prodSnapshotDigest"],
        modelId=world["modelId"],
        reportId=None,
        appKey=PROD_APP,
    )
    await publishViaApi(client, appKey=PROD_APP, manifest=prodManifest)

    # ② 演练 V2 后恢复正式 V1（规则版本回退 + 应用版本回退），保留旧运行记录
    v1Run = await _queryApp(client, PROC_APP, filters={"organizationCodes": ["A"]})
    assert v1Run.status_code == 200, v1Run.text
    v1RunBody = v1Run.json()
    v2 = await _switchToDrillV2(client)
    appVersion2 = await _saveDraft(
        client,
        PROC_APP,
        _ruleSelectionsFor(world, PROCUREMENT_RULE_CODE, int(v2["version"])),
    )
    await _publishDraft(client, dbSession, PROC_APP, appVersion2)
    drillRun = await _queryApp(client, PROC_APP, filters={"organizationCodes": ["A"]})
    assert drillRun.status_code == 200, drillRun.text
    drillBody = drillRun.json()
    assert drillBody["result"]["overdueQty"] == 100, drillBody["result"]

    ruleRolled = await client.post(
        f"{RULE_BASE}/{PROCUREMENT_RULE_CODE}/rollback", headers=ADMIN_HEADERS
    )
    assert ruleRolled.status_code == 200, ruleRolled.text
    appReload = await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)
    assert appReload.status_code == 200, appReload.text
    appRolled = await client.post(
        f"{BASE}/{PROC_APP}/rollback",
        headers=ADMIN_HEADERS,
        json={"targetVersionNo": 1, "expectedRevision": appReload.json()["revision"]},
    )
    assert appRolled.status_code == 200, appRolled.text
    assert appRolled.json()["activeVersionNo"] == 1, appRolled.json()

    # ③ 三端鉴权用真实 Bearer；REST/MCP 需打开开放面端口开关
    procToken = await loginToken(dbSession, "p108-proc")
    prodToken = await loginToken(dbSession, "p108-prod")
    noneToken = await loginToken(dbSession, "p108-none")
    probeBefore = await tableCounts(dbSession)
    auditBefore = {row.id for row in await auditRows(dbSession)}

    with portSwitch(True):
        # ---- 采购：内部 / REST / MCP ----
        internal = await internalQuery(
            client,
            token=procToken,
            appKey=PROC_APP,
            question="哪些订单逾期？",
            filters={"organizationCodes": ["A"]},
        )
        assert internal.status_code == 200, internal.text
        internalBody = internal.json()
        internalResult = internalBody["result"]
        assert internalResult["overdueQty"] == 60, internalResult
        assert internalResult["ruleVersion"] == 1, internalResult
        assert sorted(row["rowKey"] for row in internalResult["rows"]) == [
            "A:PO01:10",
            "A:PO04:10",
        ]
        assert internalResult["toolCalls"] == [] and internalResult["writeToolCalls"] == 0

        rest = await restOpenQuery(
            client,
            appId=PROC_APP,
            token=procToken,
            question="哪些订单逾期？",
            filters={"organizationCodes": ["A"]},
        )
        assert rest.status_code == 200, rest.text
        restBody = rest.json()
        mcp = await mcpAppQuery(
            procToken, PROC_APP, "哪些订单逾期？", {"organizationCodes": ["A"]}
        )
        assert mcp["isError"] is not True, mcp["text"]
        mcpBody = mcp["parsed"]
        assert isinstance(mcpBody, dict)

        # 字段级深度一致（去掉每次运行独有的 runId/executionId/requestId）
        assert _stableOpenPayload(mcpBody) == _stableOpenPayload(restBody), (
            restBody,
            mcpBody,
        )
        expectedProcFacts = sorted(
            [
                {
                    "organization": "A",
                    "rowKey": "A:PO01:10",
                    "metric": "OVERDUE_OPEN_QTY",
                    "value": "30",
                    "unit": "件",
                },
                {
                    "organization": "A",
                    "rowKey": "A:PO04:10",
                    "metric": "OVERDUE_OPEN_QTY",
                    "value": "30",
                    "unit": "件",
                },
            ],
            key=lambda item: item["rowKey"],
        )
        restFacts = sorted(
            (
                {
                    "organization": item["organization"],
                    "rowKey": item["rowKey"],
                    "metric": item["metric"],
                    "value": str(item["value"]),
                    "unit": item["unit"],
                }
                for item in restBody["facts"]
            ),
            key=lambda item: item["rowKey"],
        )
        assert restFacts == expectedProcFacts, restBody["facts"]
        assert restBody["appVersion"] == "1" and mcpBody["appVersion"] == "1"
        assert _stableOpenPayload(mcpBody)["citations"] == restBody["citations"]

        # 三端各自独立运行，但输入摘要 / 规则版本 / 行键摘要完全一致
        runs = {}
        for end, runId in (
            ("internal", internalBody["runId"]),
            ("rest", restBody["runId"]),
            ("mcp", mcpBody["runId"]),
        ):
            fetched = await internalRun(
                client, token=procToken, appKey=PROC_APP, runId=runId
            )
            assert fetched.status_code == 200, fetched.text
            runs[end] = fetched.json()
        assert len({item["runId"] for item in runs.values()}) == 3
        ruleTraces = [
            runs[end]["result"]["ruleEvaluation"] for end in ("internal", "rest", "mcp")
        ]
        assert {item["ruleCode"] for item in ruleTraces} == {PROCUREMENT_RULE_CODE}
        assert {item["ruleVersion"] for item in ruleTraces} == {1}
        assert len({item["factsDigest"] for item in ruleTraces}) == 1
        contracts = [
            runs[end]["result"]["runContract"] for end in ("internal", "rest", "mcp")
        ]
        assert {item["ruleCode"] for item in contracts} == {PROCUREMENT_RULE_CODE}
        assert {item["ruleVersion"] for item in contracts} == {1}
        assert len({item["rowKeysDigest"] for item in contracts}) == 1

        # 追问甲：1 行 30 件，三端字段级一致
        restJin = await restOpenQuery(
            client,
            appId=PROC_APP,
            token=procToken,
            question="哪些订单逾期？",
            filters={"organizationCodes": ["A"], "supplierKeys": ["甲"]},
        )
        assert restJin.status_code == 200, restJin.text
        restJinBody = restJin.json()
        mcpJin = await mcpAppQuery(
            procToken,
            PROC_APP,
            "哪些订单逾期？",
            {"organizationCodes": ["A"], "supplierKeys": ["甲"]},
        )
        assert mcpJin["isError"] is not True, mcpJin["text"]
        mcpJinBody = mcpJin["parsed"]
        assert _stableOpenPayload(mcpJinBody) == _stableOpenPayload(restJinBody)
        assert sorted(
            (item["rowKey"], str(item["value"])) for item in restJinBody["facts"]
        ) == [("A:PO01:10", "30")], restJinBody["facts"]

        # ---- 生产：内部 / REST / MCP 73.33% 不受影响 ----
        prodInternal = await internalQuery(
            client,
            token=prodToken,
            appKey=PROD_APP,
            question=PROD_QUESTION,
            filters=dict(PROD_INTERNAL_FILTERS),
        )
        assert prodInternal.status_code == 200, prodInternal.text
        prodInternalResult = prodInternal.json()["result"]
        assert prodInternalResult["numerator"] == 110, prodInternalResult
        assert prodInternalResult["denominator"] == 150, prodInternalResult
        assert prodInternalResult["value"] == 73.33, prodInternalResult
        assert prodInternalResult["displayText"] == "73.33%", prodInternalResult

        prodOpenFilters = {
            "period": "2026-12",
            "siteCode": "PLANT1",
            "unit": "件",
        }
        prodRest = await restOpenQuery(
            client,
            appId=PROD_APP,
            token=prodToken,
            question=PROD_QUESTION,
            filters=prodOpenFilters,
        )
        assert prodRest.status_code == 200, prodRest.text
        prodRestBody = prodRest.json()
        prodMcp = await mcpAppQuery(
            prodToken, PROD_APP, PROD_QUESTION, prodOpenFilters
        )
        assert prodMcp["isError"] is not True, prodMcp["text"]
        prodMcpBody = prodMcp["parsed"]
        assert _stableOpenPayload(prodMcpBody) == _stableOpenPayload(prodRestBody)
        assert sorted(
            (item["rowKey"], item["metric"], str(item["value"]), item["unit"])
            for item in prodRestBody["facts"]
        ) == [
            ("aggregate:line1,line2", "PRODUCTION_PLAN_ATTAINMENT", "73.33", "%")
        ], prodRestBody["facts"]

        # ---- 拒绝语义逐 reasonCode / 字段级一致（未授权身份）----
        deniedRest = await restOpenQuery(
            client, appId=PROC_APP, token=noneToken, question="哪些订单逾期？"
        )
        assert deniedRest.status_code == 403, deniedRest.text
        deniedRestBody = deniedRest.json()
        deniedMcp = await mcpAppQuery(noneToken, PROC_APP, "哪些订单逾期？")
        assert deniedMcp["isError"] is True, deniedMcp
        parsedDenied = _parseMcpErrorText(deniedMcp["text"])
        assert parsedDenied == {
            "category": deniedRestBody["details"]["category"],
            "code": deniedRestBody["details"]["code"],
            "message": deniedRestBody["error"],
        }, (parsedDenied, deniedRestBody)
        assert parsedDenied["code"] == "APPLICATION_NOT_AUTHORIZED"
        assert parsedDenied["category"] == "SCOPE_INSUFFICIENT"
        assert categoryOf(deniedRest) == parsedDenied["category"]
        assert errorCodeOf(deniedRest) == parsedDenied["code"]

    # ④ 零业务写入 / 零外发：探针表计数不变；无工具调用；无外发类审计事件
    probeAfter = await tableCounts(dbSession)
    assert probeAfter == probeBefore
    dbSession.expire_all()
    newAudit = [
        row for row in await auditRows(dbSession) if row.id not in auditBefore
    ]
    newAuditEventTypes = [row.event_type for row in newAudit]
    assert all(eventType == DELEGATION_EVENT for eventType in newAuditEventTypes), (
        newAuditEventTypes
    )
    delegationPayloads = [dict(row.payload or {}) for row in newAudit]
    assert any(
        payload.get("decision") == "ALLOW"
        and payload.get("reasonCode") == "DELEGATED"
        and payload.get("appKey") == PROC_APP
        for payload in delegationPayloads
    )
    assert any(
        payload.get("decision") == "DENY"
        and payload.get("reasonCode") == "APPLICATION_NOT_AUTHORIZED"
        for payload in delegationPayloads
    )

    # ⑤ 开关关闭行为：内部面仍可用；REST 503 DOMAIN_PORT_UNBOUND；
    #    MCP 外部面默认拒绝（MCP_TOOL_NOT_ALLOWED，发现面即关闭）
    with portSwitch(False):
        internalStill = await internalQuery(
            client,
            token=procToken,
            appKey=PROC_APP,
            question="哪些订单逾期？",
            filters={"organizationCodes": ["A"]},
        )
        assert internalStill.status_code == 200, internalStill.text
        restOff = await restOpenQuery(
            client, appId=PROC_APP, token=procToken, question="哪些订单逾期？"
        )
        assert restOff.status_code == 503, restOff.text
        assert errorCodeOf(restOff) == "DOMAIN_PORT_UNBOUND"
        assert categoryOf(restOff) == "DEPENDENCY_UNAVAILABLE"
        mcpOff = await mcpAppQuery(procToken, PROC_APP, "哪些订单逾期？")
        assert mcpOff["isError"] is True, mcpOff
        parsedOff = _parseMcpErrorText(mcpOff["text"])
        assert parsedOff["code"] == "MCP_TOOL_NOT_ALLOWED", parsedOff
        assert parsedOff["category"] == "SCOPE_INSUFFICIENT", parsedOff

    # ⑥ 旧运行记录保留（可读取 V1 运行；演练 V2 运行行仍保留在库中）
    oldV1 = await internalRun(
        client, token=procToken, appKey=PROC_APP, runId=v1RunBody["runId"]
    )
    assert oldV1.status_code == 200, oldV1.text
    assert oldV1.json()["result"]["ruleVersion"] == 1
    dbSession.expire_all()
    drillRow = (
        await dbSession.execute(
            select(AiApplicationRun).where(AiApplicationRun.run_id == drillBody["runId"])
        )
    ).scalars().one()
    assert drillRow.result["ruleVersion"] == 2, drillRow.result
    assert drillRow.result["overdueQty"] == 100, drillRow.result
    _captureEvidence(
        "c07_three_ends.json",
        {
            "procurement": {
                "internal": {
                    "status": internal.status_code,
                    "runId": internalBody["runId"],
                    "executionId": internalBody["executionId"],
                    "result": {
                        "overdueQty": internalResult["overdueQty"],
                        "ruleVersion": internalResult["ruleVersion"],
                        "rows": internalResult["rows"],
                        "ruleEvaluation": internalResult["ruleEvaluation"],
                        "toolCalls": internalResult["toolCalls"],
                        "writeToolCalls": internalResult["writeToolCalls"],
                    },
                },
                "rest": {
                    "status": rest.status_code,
                    "body": restBody,
                },
                "mcp": mcpBody,
                "restJin": restJinBody,
                "mcpJin": mcpJinBody,
                "runsRuleTraces": ruleTraces,
                "runsContractsRule": {
                    "ruleCode": [item["ruleCode"] for item in contracts],
                    "ruleVersion": [item["ruleVersion"] for item in contracts],
                    "rowKeysDigest": [item["rowKeysDigest"] for item in contracts],
                },
            },
            "production": {
                "internal": {
                    "status": prodInternal.status_code,
                    "runId": prodInternal.json()["runId"],
                    "numerator": prodInternalResult["numerator"],
                    "denominator": prodInternalResult["denominator"],
                    "value": prodInternalResult["value"],
                    "displayText": prodInternalResult["displayText"],
                },
                "rest": {"status": prodRest.status_code, "body": prodRestBody},
                "mcp": prodMcpBody,
            },
            "denied": {
                "restStatus": deniedRest.status_code,
                "restDetails": deniedRestBody["details"],
                "restError": deniedRestBody["error"],
                "mcpErrorText": deniedMcp["text"],
                "mcpParsed": parsedDenied,
            },
            "switchOff": {
                "internalStatus": internalStill.status_code,
                "restStatus": restOff.status_code,
                "restCode": errorCodeOf(restOff),
                "restCategory": categoryOf(restOff),
                "mcpParsed": parsedOff,
            },
            "zeroWrites": {
                "probeBefore": probeBefore,
                "probeAfter": probeAfter,
                "newAuditEventTypes": newAuditEventTypes,
                "delegationPayloads": delegationPayloads,
            },
            "oldRunsPreserved": {
                "v1RunId": v1RunBody["runId"],
                "v1ReadableStatus": oldV1.status_code,
                "v1RuleVersion": oldV1.json()["result"]["ruleVersion"],
                "v2RunId": drillBody["runId"],
                "v2RuleVersion": drillRow.result["ruleVersion"],
                "v2OverdueQty": drillRow.result["overdueQty"],
            },
        },
    )
