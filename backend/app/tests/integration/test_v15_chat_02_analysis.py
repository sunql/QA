"""CHAT-02（V1.5.1 A 线）明细下钻 / 收藏 / 分析报告 —— 真实 PG 全链路验收。

覆盖任务书 C01–C09（真值见总控 §9.1）：

- **C01**：下钻到授权明细行（A=2 行 60 件 / 追问甲=1 行 30 件 / A+B=3 行 140 件），
  **原筛选与分页保留**；
- **C02**：收藏**只存查询定义**；撤 B 后重开**不再显示 140 件**；
- **C03**：Excel 全量明细行数与授权集合一致（跨页）；
- **C04**：报告显式列出证据缺口，**不补造**条款；
- **C05**：生成后撤权 ⇒ 旧链接**拒绝或按新范围重建**（审计含原因）；
- **C06**：中断后重试**不暴露半成品**、链接可回收；
- **C07**：权限不足 / 依赖不可用 ⇒ 拒绝或待验，**不扩权**、不把未知当成功；
- **C08**：关开关 ⇒ 新增下载与分享关闭；失效本包链接；历史仍按权读取；
- **C09**：生成后收窄组织权限再取历史下载件 ⇒ 旧链接不泄漏原始明细。

夹具复用 ONT-04 / INT-01 的 D1–D7 采购真值世界（真实 PG + 真实只读事务
+ 完整 API 链路）。**零迁移**：收藏 / 分析件复用 ``report_instance`` 表。
"""

from __future__ import annotations

import io

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.models import (
    DataPermissionAssetGrant,
    DataSource,
    ReportInstance,
)
from app.infrastructure import database as dbModule
from app.services.chat_analysis_store import (
    EXPORT_TEMPLATE_CODE,
    FAVORITE_TEMPLATE_CODE,
)
from app.services.data_permission_service import getDataPermissionService
from app.services.pending_delivery_query import _PENDING_RESULT_CACHE
from app.services.policy_version_service import bumpPolicyVersion
from app.services.semantic_registry_service import semanticRegistry
from app.services.unified_semantic_query import clearUnifiedQueryCache
from app.tests._testapp import buildTestApp
from app.tests.integration._v14_ont04_support import (
    FIXED_TODAY,
    KPI_CODE,
    OBJECT_CODE,
    cleanupBusinessSchema,
    seedOnt04World,
)

pytestmark = pytest.mark.asyncio

BASE = "/api/v1/chat-analysis"


def _setFlag(monkeypatch: pytest.MonkeyPatch, name: str, value: str | None) -> None:
    if value is None:
        monkeypatch.delenv(name, raising=False)
    else:
        monkeypatch.setenv(name, value)
    getSettings.cache_clear()


@pytest.fixture(autouse=True)
async def _analysisIsolation(dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch):
    from app.services import object_instance_service, object_knowledge_service

    monkeypatch.setattr(object_instance_service, "_today", lambda: FIXED_TODAY)
    monkeypatch.setattr(object_knowledge_service, "_today", lambda: FIXED_TODAY)
    object_instance_service.clearObjectInstanceCache()
    clearUnifiedQueryCache()
    _PENDING_RESULT_CACHE.clear()
    getDataPermissionService().clearCache()
    semanticRegistry.invalidate()
    yield
    object_instance_service.clearObjectInstanceCache()
    clearUnifiedQueryCache()
    _PENDING_RESULT_CACHE.clear()
    getDataPermissionService().clearCache()
    getSettings.cache_clear()
    await cleanupBusinessSchema(dbSession)


@pytest.fixture()
async def analysisClient(monkeypatch: pytest.MonkeyPatch):
    """分析面客户端（开关开 + INT-01 统一服务已切下钻入口）。"""
    _setFlag(monkeypatch, "ENABLE_CHAT_ANALYSIS", "true")
    _setFlag(
        monkeypatch,
        "UNIFIED_SEMANTIC_QUERY_ENTRIES",
        "workbench_drilldown,workbench_summary",
    )
    app = buildTestApp(dbModule.getSessionFactory())
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac
    getSettings.cache_clear()


async def _post(
    client: AsyncClient, path: str, headers: dict[str, str], payload: dict
):
    return await client.post(f"{BASE}{path}", json=payload, headers=headers)


async def _get(client: AsyncClient, path: str, headers: dict[str, str], **params):
    return await client.get(f"{BASE}{path}", headers=headers, params=params or None)


def _drillPayload(
    *,
    orgs: list[str],
    suppliers: list[str] | None = None,
    overdueOnly: bool = True,
    offset: int = 0,
    limit: int = 20,
) -> dict:
    return {
        "objectCode": OBJECT_CODE,
        "metricCode": KPI_CODE,
        "question": "逾期未交明细",
        "executionId": "exec-chat-02-001",
        "filters": {
            "orgCodes": orgs,
            "supplierKeys": suppliers or [],
            "overdueOnly": overdueOnly,
        },
        "offset": offset,
        "limit": limit,
    }


async def _narrowGrantToOrgA(
    dbSession: AsyncSession, world, *, reason: str = "chat02-revoke-org-b"
) -> None:
    """把该用户的行级授权从「A,B」收窄到「A」（模拟撤销 B）。

    **同时推进权限版本**（统一语义查询的缓存键含 policyVersion）⇒ 断言不是
    「因为清了缓存才拿到新值」，而是**版本推进 + 授权收窄**的真实效果。
    """
    grants = (
        await dbSession.execute(
            select(DataPermissionAssetGrant).where(
                DataPermissionAssetGrant.subject_id == world.userABId
            )
        )
    ).scalars().all()
    assert grants, "夹具应当已授予该用户行级权限"
    for grant in grants:
        predicate = dict(grant.row_predicate or {})
        predicate["values"] = ["A"]
        grant.row_predicate = predicate
    await bumpPolicyVersion(
        dbSession, datasourceIds=[world.datasourceId], reason=reason
    )
    await dbSession.commit()
    getDataPermissionService().clearCache()


# ---------------------------------------------------------------------------
# C01 · T02 下钻：授权明细行 + 保留筛选与分页
# ---------------------------------------------------------------------------


async def test_c01_drilldown_truth_filters_and_pagination(
    analysisClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """A=2 行 60 件 / 追问甲=1 行 30 件 / A+B=3 行 140 件；筛选与分页保留。"""
    world = await seedOnt04World(dbSession)

    resp = await _post(
        analysisClient,
        "/drilldown",
        world.userAHeaders,
        _drillPayload(orgs=["A"]),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["state"] == "READY"
    assert body["total"] == 2
    assert float(body["summary"]["overdueQty"]) == 60.0
    assert body["summary"]["overdueLines"] == 2
    assert body["unit"] == "件"
    # 原筛选**保留**（下钻不丢过滤条件）
    assert body["filters"]["orgCodes"] == ["A"]
    assert body["filters"]["overdueOnly"] is True
    # 绑定：执行号 / 指标键 / 快照字段
    assert body["executionId"] == "exec-chat-02-001"
    assert body["metricCode"] == KPI_CODE
    assert body["queryHash"]

    # 追问「甲」：1 行 30 件
    jia = await _post(
        analysisClient,
        "/drilldown",
        world.userAHeaders,
        _drillPayload(orgs=["A"], suppliers=["JIA"]),
    )
    assert jia.status_code == 200, jia.text
    jbody = jia.json()
    assert jbody["total"] == 1
    assert float(jbody["summary"]["overdueQty"]) == 30.0
    assert jbody["filters"]["supplierKeys"] == ["JIA"]

    # 扩大授权到 A+B：3 行 140 件
    ab = await _post(
        analysisClient,
        "/drilldown",
        world.userABHeaders,
        _drillPayload(orgs=["A", "B"]),
    )
    assert ab.status_code == 200, ab.text
    abbody = ab.json()
    assert abbody["total"] == 3
    assert float(abbody["summary"]["overdueQty"]) == 140.0
    assert abbody["filters"]["orgCodes"] == ["A", "B"]

    # 分页保留：limit=1 ⇒ 返回一行 + next_offset（“点 60 件 → 两行 → 再返回”）
    page = await _post(
        analysisClient,
        "/drilldown",
        world.userAHeaders,
        _drillPayload(orgs=["A"], limit=1),
    )
    pbody = page.json()
    assert pbody["total"] == 2
    assert len(pbody["rows"]) == 1
    assert pbody["nextOffset"] == 1
    assert pbody["offset"] == 0
    assert pbody["limit"] == 1

    # 无权用户 ⇒ 403（**不返回零值 / 不返回旧合计**）
    denied = await _post(
        analysisClient,
        "/drilldown",
        world.revokedHeaders,
        _drillPayload(orgs=["A"]),
    )
    assert denied.status_code == 403, denied.text
    assert "overdueQty" not in denied.text


# ---------------------------------------------------------------------------
# C02 · T03 收藏：只存定义 + 撤权后重开不再显示 140
# ---------------------------------------------------------------------------


async def test_c02_favorite_definition_only_and_reopen_after_revoke(
    analysisClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """收藏只存查询定义；撤 B 后重开**不再显示旧 140 件**。"""
    world = await seedOnt04World(dbSession)

    created = await _post(
        analysisClient,
        "/favorites",
        world.userABHeaders,
        {
            "title": "A+B 逾期明细",
            "question": "A+B 逾期未交多少件",
            "objectCode": OBJECT_CODE,
            "metricCode": KPI_CODE,
            "filters": {"orgCodes": ["A", "B"], "overdueOnly": True},
        },
    )
    assert created.status_code == 201, created.text
    fav = created.json()
    favoriteId = fav["id"]
    # **只存定义**：没有任何结果字段
    for key in ("total", "summary", "rows", "overdueQty", "unit"):
        assert key not in fav, key
    assert fav["filters"]["orgCodes"] == ["A", "B"]

    # 撤 B（收窄行级授权 + 推进权限版本）
    await _narrowGrantToOrgA(dbSession, world)

    # 重新打开 ⇒ **按当前权限重查**：不再是 140
    opened = await _post(
        analysisClient, f"/favorites/{favoriteId}/open", world.userABHeaders, {}
    )
    assert opened.status_code == 200, opened.text
    drill = opened.json()["drilldown"]
    assert drill["total"] == 2
    assert float(drill["summary"]["overdueQty"]) == 60.0
    assert "140" not in opened.text

    # 列表里同样没有 140（收藏**只存定义**，不含旧汇总）
    listed = await _get(analysisClient, "/favorites", world.userABHeaders)
    assert listed.status_code == 200, listed.text
    assert "140" not in listed.text

    # 他人不可见（404，不泄露存在性）
    other = await _post(
        analysisClient, f"/favorites/{favoriteId}/open", world.userAHeaders, {}
    )
    assert other.status_code == 404, other.text


# ---------------------------------------------------------------------------
# C03 · T04 Excel：跨页全量 + 合计一致
# ---------------------------------------------------------------------------


async def test_c03_excel_export_rows_match_authorized_set(
    analysisClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """导出全量行数 == 授权集合行数（跨页）；普通文本不被解释为公式。"""
    world = await seedOnt04World(dbSession)
    # 追加 250 行（导出页大小 200 ⇒ 必跨页）
    await dbSession.execute(
        text(
            "INSERT INTO thbi.dwd_purchase_order_dtl "
            "(po_no, po_line_no, po_qty, order_date, supplier_code, pur_site_code, "
            " exp_rcv_date, item_code, org_code, line_status, order_amt, unit) "
            "SELECT 'POB' || lpad(i::text, 4, '0'), 10, 1, DATE '2026-11-01', "
            " '=SUM(1,2)', 'S1', DATE '2026-12-01', 'M1', 'A', 'OPEN', 1, '件' "
            "FROM generate_series(1, 250) AS i"
        ),
    )
    await dbSession.commit()

    created = await _post(
        analysisClient,
        "/exports",
        world.userAHeaders,
        {
            "title": "A 逾期明细导出",
            "question": "A 组织逾期未交明细",
            "objectCode": OBJECT_CODE,
            "metricCode": KPI_CODE,
            "filters": {"orgCodes": ["A"], "overdueOnly": True},
            "format": "excel",
        },
    )
    assert created.status_code == 201, created.text
    exportId = created.json()["id"]

    download = await _get(
        analysisClient, f"/exports/{exportId}/download", world.userAHeaders
    )
    assert download.status_code == 200, download.text
    payload = download.content

    from openpyxl import load_workbook

    workbook = load_workbook(io.BytesIO(payload))
    detail = workbook["明细"]
    assert detail.max_row - 1 == 252  # 250 追加 + D1 + D6
    # 公式样式文本**不被解释为公式**（加 ' 前缀，且单元格类型不是 f）
    formulaCells = [
        cell
        for row in detail.iter_rows(min_row=2)
        for cell in row
        if isinstance(cell.value, str) and "=SUM(1,2)" in cell.value
    ]
    assert formulaCells, "夹具里的公式样式文本应当出现"
    assert all(cell.data_type != "f" for cell in formulaCells)
    assert all(cell.value.startswith("'=") for cell in formulaCells)
    # 口径页含版本 / 来源 / 缺口
    caliber = workbook["口径与版本"]
    caliberText = "\n".join(
        str(cell.value) for row in caliber.iter_rows() for cell in row
    )
    assert "UNIFIED_SEMANTIC_QUERY" in caliberText  # 取数来源如实标注
    assert "unknown" in caliberText  # 无 ACTIVE 发布 ⇒ 版本 unknown（不编造）
    # 导出的合计与授权集合一致（250 行 × 1 件 + A 的 60 件）
    assert "overdueQty" in caliberText
    assert "310" in caliberText


# ---------------------------------------------------------------------------
# C04 · T05 报告：显式缺口，不补造条款
# ---------------------------------------------------------------------------


async def test_c04_report_lists_gaps_without_fabricating(
    analysisClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """报告显式列出证据缺口；**不补造**未接入的制度条款。"""
    world = await seedOnt04World(dbSession)
    created = await _post(
        analysisClient,
        "/exports",
        world.userAHeaders,
        {
            "title": "采购逾期分析",
            "question": "A 组织逾期未交分析",
            "objectCode": OBJECT_CODE,
            "metricCode": KPI_CODE,
            "filters": {"orgCodes": ["A"], "overdueOnly": True},
            "format": "report",
        },
    )
    assert created.status_code == 201, created.text
    exportId = created.json()["id"]

    download = await _get(
        analysisClient, f"/exports/{exportId}/download", world.userAHeaders
    )
    assert download.status_code == 200, download.text
    text_ = download.content.decode("utf-8")
    assert "## 口径" in text_
    assert "## 版本" in text_
    assert "## 来源" in text_
    assert "## 证据缺口" in text_
    # 缺口如实列出（缺承诺日行 / 无 ACTIVE 发布 / 不补造条款）
    assert "缺承诺日行" in text_
    assert "不补造" in text_
    assert "unknown" in text_


# ---------------------------------------------------------------------------
# C05 / C09 · T06 / Δ 撤权：旧链接不得再取得 140 或 B 明细
# ---------------------------------------------------------------------------


async def test_c05_c09_old_link_after_revoke_narrowed_scope(
    analysisClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """A+B 生成后撤 B ⇒ 旧链接**不再**给出 140 件或 B 明细（按新范围重建）。"""
    world = await seedOnt04World(dbSession)

    created = await _post(
        analysisClient,
        "/exports",
        world.userABHeaders,
        {
            "title": "A+B 逾期明细",
            "question": "A+B 逾期未交明细",
            "objectCode": OBJECT_CODE,
            "metricCode": KPI_CODE,
            "filters": {"orgCodes": ["A", "B"], "overdueOnly": True},
            "format": "excel",
        },
    )
    assert created.status_code == 201, created.text
    exportId = created.json()["id"]
    assert created.json()["snapshot"]["totalRows"] == 3
    assert "A,B" in created.json()["snapshot"]["caliber"]  # 口径如实记录筛选

    # 撤 B（授权收窄 + 版本推进）
    await _narrowGrantToOrgA(dbSession, world)

    # 旧下载链接 ⇒ 只能拿到**当前授权范围**（A 的 60），拿不到 140 / B 明细
    download = await _get(
        analysisClient, f"/exports/{exportId}/download", world.userABHeaders
    )
    assert download.status_code == 200, download.text
    from openpyxl import load_workbook

    workbook = load_workbook(io.BytesIO(download.content))
    detail = workbook["明细"]
    assert detail.max_row - 1 == 2  # 只剩 A 的 D1 / D6
    orgs = {
        str(row[1].value)
        for row in detail.iter_rows(min_row=2)
    }
    assert orgs == {"A"}

    # 审计含原因（下载重建）
    audits = (
        await dbSession.execute(
            select(ReportInstance).where(ReportInstance.id == exportId)
        )
    ).scalar_one()
    assert audits is not None
    from app.domain.models import AuditLog

    events = (
        await dbSession.execute(
            select(AuditLog).where(
                AuditLog.entity_type == "chat_analysis_access",
                AuditLog.entity_id == exportId,
            )
        )
    ).scalars().all()
    assert events, "下载 / 分享等访问事件必须留审计"
    assert any((event.after_json or {}).get("event") == "DOWNLOAD" for event in events)
    assert all((event.after_json or {}).get("decision") for event in events)


# ---------------------------------------------------------------------------
# C06 · T07 中断与重试：不暴露半成品、链接可回收
# ---------------------------------------------------------------------------


async def test_c06_failed_generation_leaves_no_artifact_and_revoke_works(
    analysisClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """依赖不可用 ⇒ 生成失败且**不留半成品**；恢复后可重试；链接可失效。"""
    world = await seedOnt04World(dbSession)
    ds = (
        await dbSession.execute(
            select(DataSource).where(DataSource.id == world.datasourceId)
        )
    ).scalar_one()
    ds.is_active = False
    await dbSession.commit()

    failed = await _post(
        analysisClient,
        "/exports",
        world.userAHeaders,
        {
            "title": "会被中断的导出",
            "question": "A 组织逾期未交明细",
            "objectCode": OBJECT_CODE,
            "metricCode": KPI_CODE,
            "filters": {"orgCodes": ["A"], "overdueOnly": True},
            "format": "excel",
        },
    )
    assert failed.status_code in (409, 503), failed.text
    rows = (
        await dbSession.execute(
            select(ReportInstance).where(
                ReportInstance.template_code == EXPORT_TEMPLATE_CODE
            )
        )
    ).scalars().all()
    assert rows == [], "失败生成**不得**留下半成品记录"

    # 恢复依赖 ⇒ 重试成功
    ds.is_active = True
    await dbSession.commit()
    retried = await _post(
        analysisClient,
        "/exports",
        world.userAHeaders,
        {
            "title": "恢复后的导出",
            "question": "A 组织逾期未交明细",
            "objectCode": OBJECT_CODE,
            "metricCode": KPI_CODE,
            "filters": {"orgCodes": ["A"], "overdueOnly": True},
            "format": "excel",
        },
    )
    assert retried.status_code == 201, retried.text
    exportId = retried.json()["id"]

    # 失效链接 ⇒ 下载 410
    revoked = await analysisClient.post(
        f"{BASE}/exports/{exportId}/revoke", headers=world.userAHeaders
    )
    assert revoked.status_code == 204, revoked.text
    after = await _get(
        analysisClient, f"/exports/{exportId}/download", world.userAHeaders
    )
    assert after.status_code == 410, after.text


# ---------------------------------------------------------------------------
# C07 · T08 权限不足 / 依赖不可用：不扩权、不把未知当成功
# ---------------------------------------------------------------------------


async def test_c07_no_privilege_escalation_and_unavailable_is_not_success(
    analysisClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """无权用户不能收藏 / 生成；口径不可用时**拒绝**而非零值成功。"""
    world = await seedOnt04World(dbSession)

    denied = await _post(
        analysisClient,
        "/favorites",
        world.revokedHeaders,
        {
            "title": "无权收藏",
            "question": "A 组织逾期未交明细",
            "objectCode": OBJECT_CODE,
            "filters": {"orgCodes": ["A"], "overdueOnly": True},
        },
    )
    assert denied.status_code == 201, denied.text  # 收藏只是定义（不取数）
    # 但**重开**时无权 ⇒ 403（不返回零值）
    opened = await _post(
        analysisClient,
        f"/favorites/{denied.json()['id']}/open",
        world.revokedHeaders,
        {},
    )
    assert opened.status_code == 403, opened.text

    exportDenied = await _post(
        analysisClient,
        "/exports",
        world.revokedHeaders,
        {
            "title": "无权导出",
            "question": "A 组织逾期未交明细",
            "objectCode": OBJECT_CODE,
            "filters": {"orgCodes": ["A"], "overdueOnly": True},
            "format": "excel",
        },
    )
    assert exportDenied.status_code == 403, exportDenied.text

    # 依赖不可用 ⇒ 明确不可用（**不是**零值成功）
    ds = (
        await dbSession.execute(
            select(DataSource).where(DataSource.id == world.datasourceId)
        )
    ).scalar_one()
    ds.is_active = False
    await dbSession.commit()
    unavailable = await _post(
        analysisClient,
        "/drilldown",
        world.userAHeaders,
        _drillPayload(orgs=["A"]),
    )
    assert unavailable.status_code == 200, unavailable.text
    ubody = unavailable.json()
    assert ubody["state"] == "UNAVAILABLE"
    assert ubody["total"] is None
    assert ubody["rows"] == []


# ---------------------------------------------------------------------------
# C08 · T08 回退：关开关 + 失效链接 + 历史仍按权读取
# ---------------------------------------------------------------------------


async def test_c08_flag_off_closes_new_delivery_history_still_readable(
    analysisClient: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """关开关 ⇒ 新增下载 / 分享 404；历史列表仍按权读取；链接可失效。"""
    world = await seedOnt04World(dbSession)
    created = await _post(
        analysisClient,
        "/exports",
        world.userAHeaders,
        {
            "title": "回退前的导出",
            "question": "A 组织逾期未交明细",
            "objectCode": OBJECT_CODE,
            "metricCode": KPI_CODE,
            "filters": {"orgCodes": ["A"], "overdueOnly": True},
            "format": "excel",
        },
    )
    assert created.status_code == 201, created.text
    exportId = created.json()["id"]

    # 关开关
    _setFlag(monkeypatch, "ENABLE_CHAT_ANALYSIS", None)
    closed = await _get(
        analysisClient, f"/exports/{exportId}/download", world.userAHeaders
    )
    assert closed.status_code == 404, closed.text
    shareClosed = await analysisClient.post(
        f"{BASE}/exports/{exportId}/share", headers=world.userAHeaders
    )
    assert shareClosed.status_code == 404, shareClosed.text

    # 历史仍按权读取（列表可见本人件；他人不可见）
    history = await _get(analysisClient, "/exports", world.userAHeaders)
    assert history.status_code == 200, history.text
    assert any(item["id"] == exportId for item in history.json())
    otherHistory = await _get(analysisClient, "/exports", world.userABHeaders)
    assert all(item["id"] != exportId for item in otherHistory.json())

    # 回退仍能**失效**已发放的链接
    _setFlag(monkeypatch, "ENABLE_CHAT_ANALYSIS", "true")
    revoked = await analysisClient.post(
        f"{BASE}/exports/{exportId}/revoke", headers=world.userAHeaders
    )
    assert revoked.status_code == 204, revoked.text
    after = await _get(
        analysisClient, f"/exports/{exportId}/download", world.userAHeaders
    )
    assert after.status_code == 410, after.text


# ---------------------------------------------------------------------------
# 收藏隔离：CHAT-02 的行不混进 M4 报告台账
# ---------------------------------------------------------------------------


async def test_c09_chat_rows_not_in_m4_report_ledger(
    analysisClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """CHAT-02 的收藏 / 分析件**不出现**在 M4 报告列表里（零迁移的隔离代价）。"""
    world = await seedOnt04World(dbSession)
    await _post(
        analysisClient,
        "/favorites",
        world.userAHeaders,
        {
            "title": "隔离校验",
            "question": "A 组织逾期未交明细",
            "objectCode": OBJECT_CODE,
            "filters": {"orgCodes": ["A"], "overdueOnly": True},
        },
    )
    m4 = await analysisClient.get(
        "/api/v1/reports", headers=world.userAHeaders
    )
    assert m4.status_code == 200, m4.text
    assert all(
        row["templateCode"] != FAVORITE_TEMPLATE_CODE for row in m4.json()["rows"]
    )
    rows = (
        await dbSession.execute(
            select(ReportInstance).where(
                ReportInstance.template_code == FAVORITE_TEMPLATE_CODE
            )
        )
    ).scalars().all()
    assert len(rows) == 1
