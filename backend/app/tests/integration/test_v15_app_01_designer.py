"""APP-01 · V1.5.1 A 线 · 低代码应用设计器集成测试（配置侧）。

真实 PostgreSQL + 完整 API 链路（AsyncClient + ASGITransport）+ 真实数据库对象。

覆盖：
- 获准资源目录（只列已发布 / 已启用 / 只读白名单资源）
- C01 中途退出再进入 / 复制已发布版（步骤恢复；复制不覆盖原应用）
- C02 选择后资源退役再点下一步（定位失效项，不回退全量）
- C03 粘贴任意地址 / SQL / 未批准工具（后端拒绝；凭据不入清单）
- C04 完成评测后修改资源版本（旧评测不能直接批准新版本）
- 重复保存不重复发布（幂等）

发布 / 并发 / 权限 / 回退场景见 ``test_v15_app_01_designer_publish.py``。
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.ai_application_models import AiApplicationEvalReport, AiApplicationVersion
from app.domain.models import AgentToolConfig, KpiCatalog
from app.services.business_rule.procurement_rules import PROCUREMENT_RULE_CODE
from app.tests import _pg_support
from app.tests.integration._v14_p108_support import (
    PROC_APP,
    READONLY_TOOL,
    createAppViaApi,
    seedIdentityWorld,
)
from app.tests.integration._v15_app01_support import (
    ADMIN_HEADERS,
    B2_STABLE_RULE_DIGEST,
    BASE,
    DESIGNER,
    NONE_HEADERS,
    PROC_METRIC,
    WRITE_TOOL,
    appRow,
    procSelections,
    publishAuditCount,
    publishedCount,
    publishRealProcurementRule,
    ruleSelections,
    seedSecondAdmin,
    versionRows,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture()
async def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "true")
    monkeypatch.setenv("ENABLE_AI_APP_DESIGNER", "true")
    getSettings.cache_clear()
    async for ac in _pg_support.pgApiClient():
        yield ac
    getSettings.cache_clear()


@pytest.fixture()
async def world(client: AsyncClient, dbSession: AsyncSession):
    return await seedIdentityWorld(dbSession)


async def _createProcApp(client: AsyncClient) -> None:
    await createAppViaApi(
        client, appKey=PROC_APP, name="采购只读问答", organizationScope=None
    )


# ---------------------------------------------------------------------------
# 目录（获准资源）
# ---------------------------------------------------------------------------


async def test_catalog_only_lists_approved_resources(
    client: AsyncClient, world
) -> None:
    """目录只列已发布 / 已启用 / 只读白名单资源（写工具与停用指标不得出现）。"""
    resp = await client.get(f"{DESIGNER}/catalog", headers=ADMIN_HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert body["steps"] == [
        "BASIC",
        "OBJECTS",
        "KNOWLEDGE_METRICS",
        "MODEL_PROMPT",
        "TOOLS",
        "ROLES",
        "TRIAL_EVAL",
        "PUBLISH",
    ]
    toolNames = {item["name"] for item in body["tools"]}
    assert READONLY_TOOL in toolNames
    assert WRITE_TOOL not in toolNames, "写工具不得出现在获准目录"
    metricKeys = {f"{item['metricCode']}@{item['version']}" for item in body["metrics"]}
    assert f"{PROC_METRIC}@v1.0" in metricKeys
    assert body["semanticReleases"], "已发布语义版本应出现在目录"
    assert all(
        item["status"] in ("ACTIVE", "ARCHIVED") for item in body["semanticReleases"]
    )


# ---------------------------------------------------------------------------
# C01：中途退出再进入（步骤恢复）/ 复制已发布版（不覆盖原应用）
# ---------------------------------------------------------------------------


async def test_c01_draft_resume_restores_step_and_copy_keeps_original(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await _createProcApp(client)
    selections = procSelections(world)
    selections["step"] = "OBJECTS"
    saved = await client.post(
        f"{DESIGNER}/drafts",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": selections, "changeReason": "中途保存"},
    )
    assert saved.status_code == 201, saved.text
    versionNo = saved.json()["versionNo"]
    assert saved.json()["status"] == "DRAFT"

    # 中途退出再进入：反解选择键 ⇒ 步骤恢复
    resumed = await client.get(
        f"{DESIGNER}/selections",
        headers=ADMIN_HEADERS,
        params={"appKey": PROC_APP, "versionNo": versionNo},
    )
    assert resumed.status_code == 200, resumed.text
    body = resumed.json()
    assert body["selections"]["step"] == "OBJECTS"
    assert body["selections"]["objectCodes"] == ["PO"]
    assert body["selections"]["toolNames"] == [READONLY_TOOL]

    # 推进到下一步：保存新草稿（幂等 ⇒ 不重复建版本）
    selections["step"] = "TOOLS"
    again = await client.post(
        f"{DESIGNER}/drafts",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": selections},
    )
    assert again.status_code == 201, again.text
    assert again.json()["versionNo"] == versionNo, "同一配置重复保存不得新建版本"

    # 复制已发布版 ⇒ 另起新草稿，不覆盖原应用
    validated = await client.post(
        f"{BASE}/{PROC_APP}/versions/{versionNo}/validate", headers=ADMIN_HEADERS
    )
    assert validated.status_code == 200, validated.text
    assert validated.json()["valid"] is True, validated.json()
    app = await appRow(dbSession, PROC_APP)
    published = await client.post(
        f"{BASE}/{PROC_APP}/versions/{versionNo}/publish",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": app.revision},
    )
    assert published.status_code == 200, published.text

    copySelections = dict(selections)
    copySelections["step"] = "BASIC"
    copied = await client.post(
        f"{DESIGNER}/drafts",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": copySelections, "changeReason": "复制为新草稿"},
    )
    assert copied.status_code == 201, copied.text
    rows = await versionRows(dbSession, PROC_APP)
    assert len(rows) == 2, rows
    original = [row for row in rows if row.version_no == versionNo][0]
    assert original.status == "PUBLISHED", "原应用版本不得被复制动作覆盖"
    assert original.published_time is not None
    newDraft = [row for row in rows if row.version_no != versionNo][0]
    assert newDraft.status == "DRAFT"


# ---------------------------------------------------------------------------
# C02：选择后资源退役，再点下一步 ⇒ 定位失效项，不回退全量
# ---------------------------------------------------------------------------


async def test_c02_retired_resource_is_located_not_silently_dropped(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await _createProcApp(client)
    selections = procSelections(world)
    ok = await client.post(
        f"{DESIGNER}/preview",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": selections},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["validation"]["valid"] is True, ok.json()

    # 资源退役：停用获准工具 + 把指标版本停用
    tool = (
        await dbSession.execute(
            select(AgentToolConfig).where(AgentToolConfig.name == READONLY_TOOL)
        )
    ).scalars().one()
    tool.enabled = False
    await dbSession.commit()
    kpi = (
        await dbSession.execute(
            select(KpiCatalog).where(
                KpiCatalog.kpi_code == PROC_METRIC, KpiCatalog.version == "v1.0"
            )
        )
    ).scalars().one()
    kpi.status = "DEPRECATED"
    await dbSession.commit()

    after = await client.post(
        f"{DESIGNER}/preview",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": selections},
    )
    assert after.status_code == 422, after.text
    errors = after.json()["details"]["errors"]
    fields = {(item["field"], item["reason"]) for item in errors}
    assert ("tools.toolNames", "TOOL_DISABLED") in fields, errors
    assert ("metrics.metrics", "METRIC_NOT_PUBLISHED") in fields, errors
    # 失效项被定位，**不回退到默认全量资源**
    assert all(item["field"] for item in errors)
    assert all(item["fixEntry"] for item in errors)

    # 预检失败 ⇒ 不产生草稿
    rows = await versionRows(dbSession, PROC_APP)
    assert rows == []


# ---------------------------------------------------------------------------
# C03：粘贴任意地址 / SQL / 未批准工具 ⇒ 后端拒绝；凭据不入清单
# ---------------------------------------------------------------------------


async def test_c03_out_of_scope_configuration_is_rejected(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await _createProcApp(client)
    base = procSelections(world)

    # 1) 越界字段（连接串 / SQL / 未批准工具配置）⇒ 422（extra=forbid）
    for forbidden in ("sql", "connectionString", "toolUrl", "datasource"):
        payload = dict(base)
        payload[forbidden] = "jdbc:oracle:thin:user/pass@host:1521/orcl"
        resp = await client.post(
            f"{DESIGNER}/preview",
            headers=ADMIN_HEADERS,
            json={"appKey": PROC_APP, "selections": payload},
        )
        assert resp.status_code == 422, (forbidden, resp.text)

    # 2) 未批准工具（写工具）⇒ 字段级拒绝
    payload = dict(base)
    payload["toolNames"] = [WRITE_TOOL]
    resp = await client.post(
        f"{DESIGNER}/preview",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": payload},
    )
    assert resp.status_code == 422, resp.text
    reasons = {item["reason"] for item in resp.json()["details"]["errors"]}
    assert "TOOL_NOT_READONLY" in reasons, resp.json()

    # 3) 提示词里粘贴凭据 / 连接串 ⇒ 拒绝，凭据不入清单
    payload = dict(base)
    payload["promptContent"] = "请使用 jdbc:postgresql://db:5432/prod password=secret 查询"
    resp = await client.post(
        f"{DESIGNER}/preview",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": payload},
    )
    assert resp.status_code == 422, resp.text
    reasons = {item["reason"] for item in resp.json()["details"]["errors"]}
    assert "CREDENTIAL_IN_TEXT" in reasons, resp.json()

    # 4) 提示词里粘贴任意 SQL ⇒ 拒绝
    payload = dict(base)
    payload["promptContent"] = "SELECT * FROM dwd_purchase_order WHERE org='A'"
    resp = await client.post(
        f"{DESIGNER}/preview",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": payload},
    )
    assert resp.status_code == 422, resp.text
    reasons = {item["reason"] for item in resp.json()["details"]["errors"]}
    assert "SQL_IN_TEXT" in reasons, resp.json()

    # 凭据/连接串没有进入任何清单行
    rows = await versionRows(dbSession, PROC_APP)
    assert rows == []
    assert not dbSession.new


# ---------------------------------------------------------------------------
# C04：完成评测后修改一个资源版本 ⇒ 原评测不能直接批准新版本
# ---------------------------------------------------------------------------


async def test_c04_eval_report_does_not_approve_changed_resource_version(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await _createProcApp(client)

    # 先按当前工具版本做出一份「已批准」的评测报告
    base = procSelections(world)
    preview = await client.post(
        f"{DESIGNER}/preview",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": base},
    )
    assert preview.status_code == 200, preview.text
    digestV1 = preview.json()["candidateDigest"]
    reportId = "EVAL-APP01-V1"
    dbSession.add(
        AiApplicationEvalReport(
            report_id=reportId,
            candidate_digest=digestV1,
            status="APPROVED",
            sample_count=7,
            approved_count=7,
            note="隔离测试夹具",
            created_by="p108-admin",
        )
    )
    await dbSession.commit()

    withReport = dict(base)
    withReport["evaluationReportId"] = reportId
    approved = await client.post(
        f"{DESIGNER}/preview",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": withReport},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["validation"]["valid"] is True, approved.json()

    # 资源版本变更（获准工具升版本）⇒ 候选摘要变化 ⇒ 旧评测不可放行
    tool = (
        await dbSession.execute(
            select(AgentToolConfig).where(AgentToolConfig.name == READONLY_TOOL)
        )
    ).scalars().one()
    tool.version = int(tool.version) + 1
    await dbSession.commit()

    changed = dict(base)
    changed["evaluationReportId"] = reportId
    after = await client.post(
        f"{DESIGNER}/preview",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": changed},
    )
    assert after.status_code == 200, after.text
    body = after.json()
    assert body["candidateDigest"] != digestV1, "资源版本变更必须改变候选摘要"
    reasons = {(item["field"], item["reason"]) for item in body["validation"]["errors"]}
    assert (
        "evaluationReports.items[0].reportId",
        "EVAL_REPORT_CANDIDATE_MISMATCH",
    ) in reasons, body["validation"]["errors"]
    assert body["validation"]["valid"] is False


# ---------------------------------------------------------------------------
# 重复保存不重复发布（幂等）
# ---------------------------------------------------------------------------


async def test_repeated_save_does_not_duplicate_versions_or_publish(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await _createProcApp(client)
    selections = procSelections(world)
    first = await client.post(
        f"{DESIGNER}/drafts",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": selections},
    )
    assert first.status_code == 201, first.text
    for _ in range(3):
        again = await client.post(
            f"{DESIGNER}/drafts",
            headers=ADMIN_HEADERS,
            json={"appKey": PROC_APP, "selections": selections},
        )
        assert again.status_code == 201, again.text
        assert again.json()["versionNo"] == first.json()["versionNo"]

    rows = await versionRows(dbSession, PROC_APP)
    assert len(rows) == 1
    assert rows[0].status == "DRAFT"
    assert await publishAuditCount(client, PROC_APP) == 0
    total = (
        await dbSession.execute(select(func.count()).select_from(AiApplicationVersion))
    ).scalar_one()
    assert int(total) == 1


# ---------------------------------------------------------------------------
# 需求 2 · 「还没填」不阻断推进（INCOMPLETE），「填错了」仍然 422（INVALID）
# ---------------------------------------------------------------------------


async def test_preview_allows_incomplete_selections_and_lists_pending_items(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """只填第 1 步 ⇒ 预览 **200**（不再 422），待维护项列入 ``validation.errors``。"""
    await _createProcApp(client)
    resp = await client.post(
        f"{DESIGNER}/preview",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": {"step": "BASIC"}},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    errors = body["validation"]["errors"]
    assert errors, "只填第 1 步必须列出待维护项"

    pending = {item["field"]: item for item in errors}
    assert "query.kind" in pending, errors
    assert "query.dataset" in pending, errors
    assert pending["query.kind"]["message"], errors
    assert pending["query.kind"]["fixEntry"], errors
    # 「还没填」一律是待维护（INCOMPLETE）⇒ 不得有硬错误
    assert all(item["severity"] == "INCOMPLETE" for item in errors), errors
    # 清单里同时带上待维护项（发布闸门据此拦住未填完的草稿）
    pendingIssues = body["manifest"]["design"]["pendingIssues"]
    assert {item["field"] for item in pendingIssues} >= {"query.kind", "query.dataset"}


async def test_draft_with_only_first_step_saves_but_publish_is_blocked(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """只填第 1 步 ⇒ 草稿 **201**；但发布闸门拦住（清单零生效版本）。"""
    await _createProcApp(client)
    saved = await client.post(
        f"{DESIGNER}/drafts",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": {"step": "BASIC"}},
    )
    assert saved.status_code == 201, saved.text
    versionNo = saved.json()["versionNo"]

    validated = await client.post(
        f"{BASE}/{PROC_APP}/versions/{versionNo}/validate", headers=ADMIN_HEADERS
    )
    assert validated.status_code == 200, validated.text
    assert validated.json()["valid"] is False, validated.json()
    reasons = {(item["field"], item["severity"]) for item in validated.json()["errors"]}
    assert ("query.kind", "INCOMPLETE") in reasons, validated.json()

    app = await appRow(dbSession, PROC_APP)
    published = await client.post(
        f"{BASE}/{PROC_APP}/versions/{versionNo}/publish",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": app.revision},
    )
    assert published.status_code == 409, published.text
    assert published.json()["details"]["code"] == "VERSION_NOT_VALIDATED", published.text
    assert await publishedCount(dbSession, PROC_APP) == 0


async def test_update_application_rejects_non_admin_and_unknown_app(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """新端点：admin-only + 未知应用 404（不扩权）。"""
    await _createProcApp(client)

    forbidden = await client.put(
        f"{BASE}/{PROC_APP}",
        headers=NONE_HEADERS,
        json={"owner": "p108-proc"},
    )
    assert forbidden.status_code == 403, forbidden.text

    missing = await client.put(
        f"{BASE}/not-exist-app",
        headers=ADMIN_HEADERS,
        json={"owner": "p108-proc"},
    )
    assert missing.status_code == 404, missing.text


async def test_update_application_keeps_unprovided_fields_and_clears_on_explicit_null(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """未提供的字段保持原值；**显式 null** ⇒ 清空（不是「没传」）。"""
    await _createProcApp(client)

    updated = await client.put(
        f"{BASE}/{PROC_APP}",
        headers=ADMIN_HEADERS,
        json={"owner": "p108-proc", "organizationScope": "PLANT"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["owner"] == "p108-proc"
    assert updated.json()["organizationScope"] == "PLANT"

    # 未提供 organizationScope ⇒ 保持原值（不被清空）
    onlyOwner = await client.put(
        f"{BASE}/{PROC_APP}",
        headers=ADMIN_HEADERS,
        json={"owner": "p108-prod"},
    )
    assert onlyOwner.status_code == 200, onlyOwner.text
    assert onlyOwner.json()["owner"] == "p108-prod"
    assert onlyOwner.json()["organizationScope"] == "PLANT", onlyOwner.text

    # 显式 null ⇒ 清空
    cleared = await client.put(
        f"{BASE}/{PROC_APP}",
        headers=ADMIN_HEADERS,
        json={"organizationScope": None},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["organizationScope"] is None, cleared.text
    app = await appRow(dbSession, PROC_APP)
    assert app.organization_scope is None


async def test_update_application_revision_conflict_is_rejected(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """乐观锁：期望修订号不符 ⇒ 409（不覆盖他人改动）。"""
    await _createProcApp(client)
    app = await appRow(dbSession, PROC_APP)

    conflict = await client.put(
        f"{BASE}/{PROC_APP}",
        headers=ADMIN_HEADERS,
        json={"owner": "p108-proc", "expectedRevision": app.revision + 5},
    )
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["details"]["code"] == "REVISION_CONFLICT", conflict.text
    after = await appRow(dbSession, PROC_APP)
    assert after.owner != "p108-proc", "冲突时不得写入"
    assert after.revision == app.revision, "冲突时不得递增修订号"


async def test_only_missing_query_kind_is_pending_and_blocks_publish(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """**只缺 query.kind**（其余全填）⇒ 待维护项仍在、发布仍被拦住。

    ⚠️ 这是「清单层自己就能发现缺口」的承重场景：待维护清单可被客户端整份
    manifest 覆盖剥离 ⇒ 发布闸门不能只依赖它。
    """
    await _createProcApp(client)
    selections = procSelections(world)
    selections["queryKind"] = None

    preview = await client.post(
        f"{DESIGNER}/preview",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": selections},
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    reasons = {(item["field"], item["severity"]) for item in body["validation"]["errors"]}
    assert ("query.kind", "INCOMPLETE") in reasons, body["validation"]["errors"]

    saved = await client.post(
        f"{DESIGNER}/drafts",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": selections},
    )
    assert saved.status_code == 201, saved.text
    versionNo = saved.json()["versionNo"]

    validated = await client.post(
        f"{BASE}/{PROC_APP}/versions/{versionNo}/validate", headers=ADMIN_HEADERS
    )
    assert validated.status_code == 200, validated.text
    assert validated.json()["valid"] is False, validated.json()
    fields = {item["field"] for item in validated.json()["errors"]}
    assert "query.kind" in fields, validated.json()

    app = await appRow(dbSession, PROC_APP)
    published = await client.post(
        f"{BASE}/{PROC_APP}/versions/{versionNo}/publish",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": app.revision},
    )
    assert published.status_code == 409, published.text
    assert await publishedCount(dbSession, PROC_APP) == 0


async def test_update_application_maintains_owner_and_organization_scope(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """已创建的应用可补维护负责人 / 组织范围；组织不存在 ⇒ 422。"""
    await _createProcApp(client)

    updated = await client.put(
        f"{BASE}/{PROC_APP}",
        headers=ADMIN_HEADERS,
        json={"owner": "p108-proc", "organizationScope": "PLANT"},
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["owner"] == "p108-proc", body
    assert body["organizationScope"] == "PLANT", body

    app = await appRow(dbSession, PROC_APP)
    assert app.owner == "p108-proc"
    assert app.organization_scope == "PLANT"

    missing = await client.put(
        f"{BASE}/{PROC_APP}",
        headers=ADMIN_HEADERS,
        json={"organizationScope": "NOT_EXIST_ORG"},
    )
    assert missing.status_code == 422, missing.text
    after = await appRow(dbSession, PROC_APP)
    assert after.organization_scope == "PLANT", "校验失败不得写入"


# ---------------------------------------------------------------------------
# Δ（V1.5.2 A4）· 真实已发布决策表联调：目录 → 预检 → 落草稿
# ---------------------------------------------------------------------------


async def _newProcAppWithScope(client: AsyncClient, world) -> int:
    """新建应用 → 填负责人与组织范围 → 存一份草稿 ⇒ 返回版本号。"""
    await _createProcApp(client)
    scoped = await client.put(
        f"{BASE}/{PROC_APP}",
        headers=ADMIN_HEADERS,
        json={"owner": "p108-proc", "organizationScope": "A"},
    )
    assert scoped.status_code == 200, scoped.text
    selections = procSelections(world)
    selections["step"] = "OBJECTS"
    saved = await client.post(
        f"{DESIGNER}/drafts",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": selections, "changeReason": "中途保存"},
    )
    assert saved.status_code == 201, saved.text
    return saved.json()["versionNo"]


async def _resumedEnvelope(client: AsyncClient, appKey: str, versionNo: int) -> dict:
    """读取草稿的**选择键信封** ``{appKey, versionNo, selections}``。"""
    resp = await client.get(
        f"{DESIGNER}/selections",
        headers=ADMIN_HEADERS,
        params={"appKey": appKey, "versionNo": versionNo},
    )
    assert resp.status_code == 200, resp.text
    envelope = resp.json()
    assert {"appKey", "versionNo", "selections"} <= set(envelope.keys()), envelope
    return envelope



async def test_delta_real_published_rule_is_listed_and_saved_into_manifest(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """**真实已发布规则集**可被选中并落进应用清单（跨 B2 RULE-01 联调）。

    - 规则经**真实 REST 链路**发布（建草稿 → 四眼审批 → 发布），不是夹具直写；
    - 定义 = 生产模板 ⇒ 摘要等于 B2 交接件的稳定版号摘要；
    - 目录里带中文状态所需的**有效期标记**；
    - 预检通过 ⇒ 清单里带 ``rules.items[{code, version}]``。
    """
    await seedSecondAdmin(dbSession)
    rule = await publishRealProcurementRule(client)
    assert rule["digest"] == B2_STABLE_RULE_DIGEST, rule

    # 目录：已发布规则可见，且带有效期标记（界面据此给中文说明并禁用不可选项）
    catalog = await client.get(f"{DESIGNER}/catalog", headers=ADMIN_HEADERS)
    assert catalog.status_code == 200, catalog.text
    rules = {f"{item['code']}@{item['version']}": item for item in catalog.json()["rules"]}
    key = f"{PROCUREMENT_RULE_CODE}@1"
    assert key in rules, catalog.json()
    assert rules[key]["status"] == "PUBLISHED"
    assert rules[key]["expired"] is False
    assert rules[key]["notYetEffective"] is False
    assert rules[key]["retired"] is False

    # 预检：选了这条规则 ⇒ 清单里带引用，且校验通过
    await _createProcApp(client)
    selections = ruleSelections(world)
    preview = await client.post(
        f"{DESIGNER}/preview",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": selections},
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["validation"]["valid"] is True, body
    assert body["manifest"]["rules"]["items"] == [
        {"code": PROCUREMENT_RULE_CODE, "version": 1}
    ], body["manifest"]["rules"]

    # 落草稿：清单里确实带着规则引用（可回读）
    saved = await client.post(
        f"{DESIGNER}/drafts",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": selections},
    )
    assert saved.status_code == 201, saved.text
    rows = await versionRows(dbSession, PROC_APP)
    assert rows[-1].manifest["rules"]["items"] == [
        {"code": PROCUREMENT_RULE_CODE, "version": 1}
    ], rows[-1].manifest["rules"]


async def test_delta_no_rule_path_still_publishes(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """**无规则路径先验**：不引用决策表的应用照常预检 / 落草稿（空集带说明）。"""
    await _createProcApp(client)
    selections = procSelections(world)
    assert selections.get("ruleCode") is None
    preview = await client.post(
        f"{DESIGNER}/preview",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": selections},
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["validation"]["valid"] is True, body
    assert body["manifest"]["rules"]["items"] == []
    assert body["manifest"]["rules"]["emptyReason"], "空集必须带说明（空集不代表全量）"


async def test_delta_resumed_draft_neither_422s_next_step_nor_loses_owner_scope(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """恢复草稿 ⇒ **下一步与重新保存都不因响应外层字段报 422**；非法字段仍被拒。

    本批（V1.5.2 第 3 批 A4）退出条件。#309 的前端修复已在 main
    （客户端取信封里的 ``selections``）⇒ 这里钉住**后端契约侧**：

    - 读取响应是**信封** ``{appKey, versionNo, selections}``；
    - 只把 ``selections`` 回传 ⇒ 预检 200、重新保存 201（且不新建版本）；
    - **整个信封原样回传** ⇒ 必须 422（``extra="forbid"`` 没被放松）；
    - 负责人 / 组织范围不因恢复而丢失。
    """
    versionNo = await _newProcAppWithScope(client, world)
    envelope = await _resumedEnvelope(client, PROC_APP, versionNo)
    restored = envelope["selections"]
    assert "appKey" not in restored and "versionNo" not in restored, restored

    # 下一步（预检）⇒ 不 422
    preview = await client.post(
        f"{DESIGNER}/preview",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": restored},
    )
    assert preview.status_code == 200, preview.text

    # 重新保存 ⇒ 不 422，且幂等（不新建版本）
    again = await client.post(
        f"{DESIGNER}/drafts",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": restored},
    )
    assert again.status_code == 201, again.text
    assert again.json()["versionNo"] == versionNo

    # 整个信封原样回传 ⇒ 必须 422（extra=forbid 仍在）
    forbidden = await client.post(
        f"{DESIGNER}/drafts",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": envelope},
    )
    assert forbidden.status_code == 422, forbidden.text

    # 负责人 / 组织范围不因恢复而丢失
    app = await appRow(dbSession, PROC_APP)
    assert app.owner == "p108-proc"
    assert app.organization_scope == "A"
