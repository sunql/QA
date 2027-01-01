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
import json
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.models import (
    DataPermissionAssetGrant,
    DataSource,
    KpiCatalog,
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


def _stripTimestamps(value: Any) -> Any:
    """递归去掉时间戳字段（``createdAt`` / ``updatedAt``）。

    ⚠️ 断言「响应文本不含 140」不能直接扫原文本：时间戳的微秒小数位
    （如 ``...T23:13:27.140109Z``）可能偶然含 ``140`` ⇒ 时间相关的假红
    （2027-01-01 CI integration shard 0 实测）。去掉时间戳后再核数值不泄漏。
    """
    if isinstance(value, dict):
        return {
            key: _stripTimestamps(item)
            for key, item in value.items()
            if key not in ("createdAt", "updatedAt")
        }
    if isinstance(value, list):
        return [_stripTimestamps(item) for item in value]
    return value


def _payloadText(response: Any) -> str:
    """响应的载荷文本（已去时间戳，供「不含 140」类断言用）。"""
    return json.dumps(
        _stripTimestamps(response.json()), ensure_ascii=False, default=str
    )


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
    assert "140" not in _payloadText(opened)

    # 列表里同样没有 140（收藏**只存定义**，不含旧汇总）
    listed = await _get(analysisClient, "/favorites", world.userABHeaders)
    assert listed.status_code == 200, listed.text
    assert "140" not in _payloadText(listed)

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


# ---------------------------------------------------------------------------
# CHAT-02 V1.5.2（A3）· 分析目标（analysisTarget）供给 / 运行号绑定 / 恢复
# ---------------------------------------------------------------------------


async def _seedApplicationRun(
    dbSession: AsyncSession,
    *,
    runId: str,
    executionId: str,
    principal: str,
    objectCode: str = OBJECT_CODE,
    metricCode: str = KPI_CODE,
    orgs: tuple[str, ...] = ("A",),
    supplier_keys: tuple[str, ...] = (),
    status: str = "SUCCEEDED",
    withContract: bool = True,
    kind: str = "OVERDUE_OPEN_LINES",
):
    """seed 一条 A1 运行快照（ai_application / version / run，真实 PG 行）。"""
    import uuid as _uuid
    from datetime import UTC
    from datetime import datetime as _dt

    from app.domain.ai_application_models import (
        AiApplication,
        AiApplicationGrant,
        AiApplicationRun,
        AiApplicationVersion,
    )

    now = _dt.now(UTC)
    appKey = f"chat02-app-{_uuid.uuid4().hex[:8]}"
    app = AiApplication(app_key=appKey, name="chat02-run-app", owner=principal)
    dbSession.add(app)
    await dbSession.flush()
    # 分析面重鉴权（D-Q4D06-02 修复）：现行应用授权 = 授权行 ∩ 清单 rolePolicy。
    # 运行号绑定的分析请求必须能通过当前授权，否则撤授权后仍可读到受限内容。
    dbSession.add(
        AiApplicationGrant(
            application_id=app.id,
            subject_type="USER",
            subject_key=principal,
            permission="READ",
        )
    )
    version = AiApplicationVersion(
        application_id=app.id,
        version_no=1,
        manifest={
            "appKey": appKey,
            "rolePolicy": {"allowedRoles": ["user"]},
        },
        manifest_digest="0" * 64,
        created_by=principal,
    )
    dbSession.add(version)
    await dbSession.flush()
    result: dict = {
        "kind": kind,
        "status": "OK",
        "organizationCodes": list(orgs),
        "filters": {
            "organizationCodes": list(orgs),
            "supplierKeys": list(supplier_keys),
        },
        "overdueLines": 2,
        "overdueQty": 60,
    }
    if withContract:
        result["runContract"] = {
            "contractVersion": "int04-run-contract-v1",
            "unknown": False,
            "objectCode": objectCode,
            "metricKey": metricCode,
            "metricVersion": "v1",
            "businessTime": {
                "asOfDate": "2026-12-14",
                "period": None,
                "timezone": None,
            },
            "authorizationScope": {
                "organizations": list(orgs),
                "effectiveRoles": ["user"],
                "organizationScope": None,
            },
            "sourceVersions": [],
            "snapshotIds": [],
            "datasetSnapshot": {
                "datasetKey": "procurement_src_v1",
                "runNo": 1,
                "sourceTable": "v15_int04_src.proc_src",
                "sourceVersion": "src-1",
                "sourceDigest": "a" * 64,
                "refreshedAt": "2026-12-26T17:17:57Z",
            },
            "rowKeysDigest": "b" * 64,
            "rowCount": 2,
            "semanticReleaseVersion": "2026.12.1",
            "resultStatus": "OK",
            "degradation": {
                "degraded": True,
                "reasons": ["UNIFIED_QUERY_NOT_BOUND"],
                "known": True,
            },
        }
    run = AiApplicationRun(
        run_id=runId,
        execution_id=executionId,
        session_id=None,
        application_id=app.id,
        app_key=appKey,
        version_id=version.id,
        version_no=1,
        manifest_digest="0" * 64,
        principal=principal,
        roles_snapshot=["user"],
        org_scope=list(orgs),
        question="截至 12 月 14 日，逾期未交还有多少件",
        parameters={
            "filters": {
                "organizationCodes": list(orgs),
                "supplierKeys": list(supplier_keys),
            },
            "parameters": {},
        },
        status=status,
        result=result,
        evidence_locator={},
        created_time=now,
        finished_time=now,
    )
    dbSession.add(run)
    await dbSession.commit()
    return run


async def test_delta_analysis_target_bound_from_run_snapshot_and_rewrite_rejected(
    analysisClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """Δ/T03：服务端据运行号重建对象/筛选/快照；客户端改写目标或筛选 ⇒ 409。

    - 成功：runId 下钻 ⇒ A 的 D1/D6 两行 60 件；响应带 `chat02-target/v1` 目标；
    - 拒绝：改 objectCode / metricCode / filters ⇒ 409（不返回任何行）；
    - 隔离：他人 runId ⇒ 404；历史运行缺契约 ⇒ 409 `ANALYSIS_TARGET_UNAVAILABLE`；
      未成功运行 ⇒ 409 `RUN_NOT_SUCCEEDED`。
    """
    world = await seedOnt04World(dbSession)
    await _seedApplicationRun(
        dbSession,
        runId="run-v152-a3-001",
        executionId="exec-v152-a3-001",
        principal=str(world.userAHeaders["X-User-Id"]),
    )
    await _seedApplicationRun(
        dbSession,
        runId="run-v152-a3-legacy",
        executionId="exec-v152-a3-legacy",
        principal=str(world.userAHeaders["X-User-Id"]),
        withContract=False,
    )
    await _seedApplicationRun(
        dbSession,
        runId="run-v152-a3-failed",
        executionId="exec-v152-a3-failed",
        principal=str(world.userAHeaders["X-User-Id"]),
        status="FAILED",
    )

    ok = await _post(
        analysisClient,
        "/drilldown",
        world.userAHeaders,
        {"runId": "run-v152-a3-001", "filters": {}},
    )
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["state"] == "READY"
    assert body["total"] == 2
    assert float(body["summary"]["overdueQty"]) == 60.0
    # 服务端重建的筛选（组织 A + 仅逾期）保留在响应里
    assert body["filters"]["orgCodes"] == ["A"]
    assert body["filters"]["overdueOnly"] is True
    target = body["analysisTarget"]
    assert target["protocolVersion"] == "chat02-target/v1"
    assert target["source"] == "APPLICATION_RUN"
    assert target["objectCode"] == OBJECT_CODE
    assert target["metricCode"] == KPI_CODE
    assert target["runId"] == "run-v152-a3-001"
    assert target["executionId"] == "exec-v152-a3-001"
    assert target["authorizationScope"]["organizations"] == ["A"]

    # 改写对象 ⇒ 409 且不返回任何明细
    rewriteObj = await _post(
        analysisClient,
        "/drilldown",
        world.userAHeaders,
        {"runId": "run-v152-a3-001", "objectCode": "OTHER_OBJECT", "filters": {}},
    )
    assert rewriteObj.status_code == 409, rewriteObj.text
    assert rewriteObj.json()["details"]["code"] == "ANALYSIS_TARGET_MISMATCH"
    assert "PO01" not in rewriteObj.text and "overdueQty" not in rewriteObj.text

    # 改写指标 ⇒ 409
    rewriteMetric = await _post(
        analysisClient,
        "/drilldown",
        world.userAHeaders,
        {"runId": "run-v152-a3-001", "metricCode": "OTHER_METRIC", "filters": {}},
    )
    assert rewriteMetric.status_code == 409, rewriteMetric.text
    assert rewriteMetric.json()["details"]["code"] == "ANALYSIS_TARGET_MISMATCH"

    # 改写筛选（扩大组织到 A+B）⇒ 409
    rewriteFilter = await _post(
        analysisClient,
        "/drilldown",
        world.userAHeaders,
        {
            "runId": "run-v152-a3-001",
            "filters": {"orgCodes": ["A", "B"], "overdueOnly": True},
        },
    )
    assert rewriteFilter.status_code == 409, rewriteFilter.text
    assert rewriteFilter.json()["details"]["code"] == "ANALYSIS_TARGET_FILTER_MISMATCH"
    assert "PO01" not in rewriteFilter.text and "140" not in rewriteFilter.text

    # 他人运行号 ⇒ 404（不泄露存在性）
    other = await _post(
        analysisClient,
        "/drilldown",
        world.userABHeaders,
        {"runId": "run-v152-a3-001", "filters": {}},
    )
    assert other.status_code == 404, other.text
    assert other.json()["details"]["code"] == "ANALYSIS_TARGET_NOT_FOUND"

    # 历史运行缺契约 ⇒ 409（显式不可用，不猜对象）
    legacy = await _post(
        analysisClient,
        "/drilldown",
        world.userAHeaders,
        {"runId": "run-v152-a3-legacy", "filters": {}},
    )
    assert legacy.status_code == 409, legacy.text
    assert legacy.json()["details"]["code"] == "ANALYSIS_TARGET_UNAVAILABLE"
    assert legacy.json()["details"]["reason"] == "LEGACY_RUN_MISSING_CONTRACT"

    # 未成功运行 ⇒ 409
    failed = await _post(
        analysisClient,
        "/drilldown",
        world.userAHeaders,
        {"runId": "run-v152-a3-failed", "filters": {}},
    )
    assert failed.status_code == 409, failed.text
    assert failed.json()["details"]["reason"] == "RUN_NOT_SUCCEEDED"


async def test_c06_report_retry_bound_to_original_operation_and_no_duplicate_link(
    analysisClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """C06/T03：报告生成中断后重试绑定原操作；幂等键回放同一件、不重复发放链接。

    - 依赖不可用 ⇒ 409 且不留半成品；
    - 恢复后同幂等键重试 ⇒ 201 生成一次；同键重复投递 ⇒ 200 同一 id；
    - 同键异内容 ⇒ 409 `IDEMPOTENCY_KEY_REUSED`；
    - 库内只有 1 条分析件（无重复链接）；下载按当前权限重建（2 行 60 件）。
    """
    world = await seedOnt04World(dbSession)
    await _seedApplicationRun(
        dbSession,
        runId="run-v152-a3-export",
        executionId="exec-v152-a3-export",
        principal=str(world.userAHeaders["X-User-Id"]),
    )
    payload = {
        "question": "A 组织逾期未交明细",
        "runId": "run-v152-a3-export",
        "filters": {},
        "format": "report",
    }
    headers = {**world.userAHeaders, "Idempotency-Key": "exp-v152-a3-key-1"}

    ds = (
        await dbSession.execute(
            select(DataSource).where(DataSource.id == world.datasourceId)
        )
    ).scalar_one()
    ds.is_active = False
    await dbSession.commit()
    interrupted = await _post(analysisClient, "/exports", headers, payload)
    assert interrupted.status_code in (409, 503), interrupted.text
    rows = (
        await dbSession.execute(
            select(ReportInstance).where(
                ReportInstance.template_code == EXPORT_TEMPLATE_CODE
            )
        )
    ).scalars().all()
    assert rows == [], "中断的生成不得留下半成品"

    ds.is_active = True
    await dbSession.commit()
    first = await _post(analysisClient, "/exports", headers, payload)
    assert first.status_code == 201, first.text
    exportId = first.json()["id"]
    assert first.json()["snapshot"]["totalRows"] == 2
    assert first.json()["snapshot"]["exportedRows"] == 2

    replay = await _post(analysisClient, "/exports", headers, payload)
    assert replay.status_code == 200, replay.text
    assert replay.json()["id"] == exportId
    assert replay.json()["downloadPath"] == first.json()["downloadPath"]

    # 同键异内容 ⇒ 409（拒绝用同一操作键覆盖成另一次请求）
    conflict = await _post(
        analysisClient,
        "/exports",
        headers,
        {**payload, "question": "另一个问题"},
    )
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["detail"]["code"] == "IDEMPOTENCY_KEY_REUSED"

    rows = (
        await dbSession.execute(
            select(ReportInstance).where(
                ReportInstance.template_code == EXPORT_TEMPLATE_CODE
            )
        )
    ).scalars().all()
    assert len(rows) == 1, "幂等重试不得生成第二件（不重复发放链接）"

    download = await _get(
        analysisClient, f"/exports/{exportId}/download", world.userAHeaders
    )
    assert download.status_code == 200, download.text
    reportText = download.content.decode("utf-8")
    assert "## 证据缺口" in reportText
    assert "不补造" in reportText

    # 分享链接不是公开地址：接收人无权 ⇒ 403 / 409 且不含明细分行；不跨用户泄漏
    shared = await analysisClient.post(
        f"{BASE}/exports/{exportId}/share", headers=world.userAHeaders
    )
    assert shared.status_code == 200, shared.text
    sharePath = shared.json()["sharePath"]
    denied = await analysisClient.get(
        sharePath, headers=world.revokedHeaders
    )
    assert denied.status_code in (403, 409), denied.text
    assert "PO01" not in denied.text and "PO04" not in denied.text
    # 撤销后链接失效（410）
    revoked = await analysisClient.post(
        f"{BASE}/exports/{exportId}/revoke", headers=world.userAHeaders
    )
    assert revoked.status_code == 204, revoked.text
    after = await _get(
        analysisClient, f"/exports/{exportId}/download", world.userAHeaders
    )
    assert after.status_code == 410, after.text


async def test_history_restores_analysis_target_and_diagnoses_missing_target(
    analysisClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """T02/T03：历史恢复（刷新 / 旧会话）给出同一目标；缺目标给显式原因。

    真实 PG 行：session_message（assistant 行带执行号 + 权限快照）+
    evidence（METRIC_RESULT 带 metric_code）⇒ 服务端重建 `chat02-target/v1`。
    另覆盖：缺指标证据（NO_METRIC_EVIDENCE）、存量 L1 无执行号
    （LEGACY_MESSAGE_NO_EXECUTION）、普通 NL2SQL 行（无对象级目标 ⇒ null）。
    """
    import uuid as _uuid
    from datetime import UTC
    from datetime import datetime as _dt

    from app.domain.models import SessionMessage
    from app.domain.wiki_models import Evidence

    world = await seedOnt04World(dbSession)
    owner = str(world.userAHeaders["X-User-Id"])
    now = _dt.now(UTC)
    targetExec = _uuid.uuid4()
    noEvidenceExec = _uuid.uuid4()
    sessionId = "sess-v152-a3-history"
    dbSession.add_all(
        [
            SessionMessage(
                session_id=sessionId,
                role="user",
                content="截至 12 月 14 日，逾期未交还有多少件",
                question="截至 12 月 14 日，逾期未交还有多少件",
                user_id=owner,
                created_time=now,
            ),
            SessionMessage(
                session_id=sessionId,
                role="assistant",
                content="指标「逾期行数」：60",
                routing_layer="L1",
                user_id=owner,
                execution_id=targetExec,
                policy_fingerprint="fp-v152-a3",
                policy_version=7,
                policy_assets=["thbi.dwd_purchase_order_dtl"],
                created_time=now,
            ),
            SessionMessage(
                session_id=sessionId,
                role="assistant",
                content="指标「无证据」：—",
                routing_layer="L1",
                user_id=owner,
                execution_id=noEvidenceExec,
                created_time=now,
            ),
            SessionMessage(
                session_id=sessionId,
                role="assistant",
                content="存量 L1 回答（无执行号）",
                routing_layer="L1",
                user_id=owner,
                created_time=now,
            ),
            SessionMessage(
                session_id=sessionId,
                role="assistant",
                content="普通 NL2SQL 回答",
                routing_layer="L2",
                user_id=owner,
                created_time=now,
            ),
            Evidence(
                claim_id=None,
                source_type="METRIC_RESULT",
                payload={"metric_code": KPI_CODE, "row_count": 2},
                session_id=sessionId,
                execution_id=targetExec,
            ),
        ]
    )
    await dbSession.commit()

    resp = await analysisClient.get(
        f"/api/v1/sessions/{sessionId}/messages", headers=world.userAHeaders
    )
    assert resp.status_code == 200, resp.text
    assistants = [m for m in resp.json()["messages"] if m["role"] == "assistant"]
    assert len(assistants) == 4

    restored = assistants[0]["analysisTarget"]
    assert restored is not None
    assert restored["protocolVersion"] == "chat02-target/v1"
    assert restored["source"] == "CHAT_KPI"
    assert restored["objectCode"] == OBJECT_CODE
    assert restored["metricCode"] == KPI_CODE
    assert restored["executionId"] == str(targetExec)
    assert restored["filters"]["overdueOnly"] is True
    assert restored["authorizationScope"]["policyFingerprint"] == "fp-v152-a3"
    assert restored["authorizationScope"]["policyVersion"] == 7

    assert assistants[1]["analysisTarget"]["unavailableReason"] == "NO_METRIC_EVIDENCE"
    assert assistants[2]["analysisTarget"]["unavailableReason"] == (
        "LEGACY_MESSAGE_NO_EXECUTION"
    )
    assert assistants[3]["analysisTarget"] is None

    # 历史恢复后的目标可直接下钻（带 executionId 绑定到服务端快照）
    drilled = await _post(
        analysisClient,
        "/drilldown",
        world.userAHeaders,
        {
            "executionId": str(targetExec),
            "filters": restored["filters"],
        },
    )
    assert drilled.status_code == 200, drilled.text
    assert drilled.json()["total"] == 2
    assert float(drilled.json()["summary"]["overdueQty"]) == 60.0


async def test_realtime_and_stream_kpi_answer_carry_analysis_target(
    analysisClient: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T02：消息生成（同步）与流结束（SSE done）都传递同一 `chat02-target/v1` 目标。

    真实 L1 KPI 链路（0 LLM）：question 含 KPI code ⇒ 精确 alias 命中 ⇒
    analysisTarget 由服务端（指标键反查 BusinessObjectKpi）给出；流式 done 帧
    带同形字段；刷新后历史恢复同目标（执行号 + METRIC_RESULT 证据）。
    """
    import asyncio
    import json as _json

    from app.domain.models import FeatureDefinition
    from app.services import evidence_record_service as ers
    from app.services.kpi_match_cache import kpi_match_cache

    world = await seedOnt04World(dbSession)
    kpi = (
        await dbSession.execute(
            select(KpiCatalog).where(KpiCatalog.kpi_code == KPI_CODE)
        )
    ).scalar_one()
    formula = "SELECT 2 AS overdue_lines"
    kpi.formula = formula
    dbSession.add(
        FeatureDefinition(
            feature_name="chat02-overdue-lines",
            entity_type=OBJECT_CODE,
            feature_definition=formula,
            calculation_logic=formula,
            datasource_id=world.datasourceId,
            is_enabled=True,
        )
    )
    await dbSession.commit()
    kpi_match_cache.onKpiChanged()
    await kpi_match_cache.warmUp(dbSession)

    import app.api.v1.chat as chat_module

    class _Scalar:
        async def execute_read_only(self, sql: str) -> list[dict]:
            return [{"overdue_lines": 2}]

    monkeypatch.setattr(
        chat_module._service, "_adapterProvider", lambda dsId, ds: _Scalar()
    )

    # 1) 同步响应（消息生成）
    syncResp = await analysisClient.post(
        "/api/v1/chat",
        json={
            "sessionId": "sess-v152-a3-sync",
            "question": f"{KPI_CODE} 这个指标是多少",
            "datasourceId": world.datasourceId,
        },
        headers=world.userAHeaders,
    )
    assert syncResp.status_code == 200, syncResp.text
    syncBody = syncResp.json()
    assert syncBody["intent"] == "l1_match"
    target = syncBody["analysisTarget"]
    assert target["protocolVersion"] == "chat02-target/v1"
    assert target["source"] == "CHAT_KPI"
    assert target["objectCode"] == OBJECT_CODE
    assert target["metricCode"] == KPI_CODE
    assert target["executionId"] == syncBody["executionId"]
    assert target["filters"]["overdueOnly"] is True

    # 2) 流式 done（流结束）
    async with analysisClient.stream(
        "POST",
        "/api/v1/chat/stream",
        json={
            "sessionId": "sess-v152-a3-stream",
            "question": f"{KPI_CODE} 这个指标是多少",
            "datasourceId": world.datasourceId,
        },
        headers=world.userAHeaders,
    ) as stream:
        streamText = "".join([chunk async for chunk in stream.aiter_text()])
    doneFrames = []
    for block in streamText.split("\n\n"):
        if "event: done" not in block:
            continue
        dataLine = next(
            (ln for ln in block.splitlines() if ln.startswith("data:")), None
        )
        if dataLine:
            doneFrames.append(_json.loads(dataLine[len("data:") :].strip()))
    assert doneFrames, streamText[:300]
    streamTarget = doneFrames[-1].get("analysisTarget")
    assert streamTarget is not None
    assert streamTarget["protocolVersion"] == "chat02-target/v1"
    assert streamTarget["objectCode"] == OBJECT_CODE
    assert streamTarget["metricCode"] == KPI_CODE
    assert streamTarget["executionId"] == doneFrames[-1].get("executionId")

    # 3) 刷新 / 历史恢复（执行号 + METRIC_RESULT 证据重建同一目标）
    pending = list(ers._PENDING_EVIDENCE_TASKS)
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)
    # 会话绑定到数据源（真实会话在提问前已选定数据源；历史可见性对「图表/表格型
    # 回答」按会话级数据源绑定复核，缺少绑定会被既有策略隔离）。
    from app.domain.models import SessionQueryState

    for sid in ("sess-v152-a3-sync", "sess-v152-a3-stream"):
        dbSession.add(
            SessionQueryState(
                session_id=sid,
                datasource_id=world.datasourceId,
                user_id=world.userAId,
                turn_count=0,
                is_stub=False,
            )
        )
    await dbSession.commit()
    for sessionId in ("sess-v152-a3-sync", "sess-v152-a3-stream"):
        history = await analysisClient.get(
            f"/api/v1/sessions/{sessionId}/messages", headers=world.userAHeaders
        )
        assert history.status_code == 200, history.text
        assistants = [
            m for m in history.json()["messages"] if m["role"] == "assistant"
        ]
        assert assistants, sessionId
        restored = assistants[-1]["analysisTarget"]
        assert restored is not None, history.text
        assert restored["protocolVersion"] == "chat02-target/v1"
        assert restored["objectCode"] == OBJECT_CODE
        assert restored["metricCode"] == KPI_CODE
        assert isinstance(restored["executionId"], str)
        assert restored["executionId"]
        assert restored["unavailableReason"] is None


async def test_analysis_target_unavailable_is_diagnosed_not_guessed(
    analysisClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """缺目标可诊断：指标未挂对象 ⇒ unavailableReason=METRIC_NOT_MOUNTED（不猜对象）。"""
    from app.services.chat_analysis_target import chatKpiTarget

    await seedOnt04World(dbSession)
    target = await chatKpiTarget(dbSession, metricCode="UNKNOWN_KPI_CODE")
    assert target["protocolVersion"] == "chat02-target/v1"
    assert target["objectCode"] is None
    assert target["metricCode"] == "UNKNOWN_KPI_CODE"
    assert target["unavailableReason"] == "METRIC_NOT_MOUNTED"


async def test_r2_run_read_drilldown_sequence_switch_back_and_revoke_delivery(
    analysisClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """R2：真实运行 → 下钻目标（60 / 甲 30 / 重置 60 / A+B 140 切回 A 无 B 残留）+ 撤权重开。

    - 60 件点击出现 D1、D6 两行；筛甲 1 行 30 件；重置回 2 行 60 件；
    - A+B 140 ⇒ 切回 A 后两行 60、无 B 行与 140 残留；
    - 撤 B 后收藏重开（只存定义、按当前权限重查）与报告取件（按当前权限重建）
      均不返回 140 / B 明细。
    """
    world = await seedOnt04World(dbSession)
    owner = str(world.userABHeaders["X-User-Id"])
    await _seedApplicationRun(
        dbSession,
        runId="run-r2-a",
        executionId="exec-r2-a",
        principal=owner,
        orgs=("A",),
    )
    await _seedApplicationRun(
        dbSession,
        runId="run-r2-ja",
        executionId="exec-r2-ja",
        principal=owner,
        orgs=("A",),
        supplier_keys=("JIA",),
    )
    await _seedApplicationRun(
        dbSession,
        runId="run-r2-ab",
        executionId="exec-r2-ab",
        principal=owner,
        orgs=("A", "B"),
    )

    async def drill(runId: str) -> dict:
        resp = await _post(
            analysisClient,
            "/drilldown",
            world.userABHeaders,
            {"runId": runId, "filters": {}},
        )
        assert resp.status_code == 200, resp.text
        return resp.json()

    # 60 件点击 ⇒ D1、D6 两行
    a = await drill("run-r2-a")
    assert a["total"] == 2
    assert float(a["summary"]["overdueQty"]) == 60.0
    assert {row["rowKey"] for row in a["rows"]} == {"A:PO01:10", "A:PO04:10"}
    assert {row["supplierCode"] for row in a["rows"]} == {"JIA", "YI"}

    # 筛甲 ⇒ 1 行 30 件（D1）
    ja = await drill("run-r2-ja")
    assert ja["total"] == 1
    assert float(ja["summary"]["overdueQty"]) == 30.0
    assert [row["rowKey"] for row in ja["rows"]] == ["A:PO01:10"]
    assert ja["filters"]["supplierKeys"] == ["JIA"]

    # 重置回 A ⇒ 2 行 60 件
    reset = await drill("run-r2-a")
    assert reset["total"] == 2
    assert float(reset["summary"]["overdueQty"]) == 60.0

    # 扩大至授权 A+B ⇒ 3 行 140 件（含 B 的 PO01-10 / D5）
    ab = await drill("run-r2-ab")
    assert ab["total"] == 3
    assert float(ab["summary"]["overdueQty"]) == 140.0
    assert "B:PO01:10" in {row["rowKey"] for row in ab["rows"]}

    # 切回 A ⇒ 不得残留 B 行（第 2 行/第 3 行不得来自 B）
    back = await drill("run-r2-a")
    assert back["total"] == 2
    assert float(back["summary"]["overdueQty"]) == 60.0
    assert {row["orgCode"] for row in back["rows"]} == {"A"}
    assert "B:PO01:10" not in {row["rowKey"] for row in back["rows"]}
    assert float(back["summary"]["overdueQty"]) == 60.0

    # 撤 B 前：收藏仅存定义（来自 runId），报告从 runId 生成
    fav = await _post(
        analysisClient,
        "/favorites",
        world.userABHeaders,
        {
            "title": "R2 A+B 逾期明细",
            "question": "A+B 逾期未交明细",
            "runId": "run-r2-ab",
            "filters": {},
        },
    )
    assert fav.status_code == 201, fav.text
    favoriteId = fav.json()["id"]
    for key in ("total", "summary", "rows", "overdueQty", "unit"):
        assert key not in fav.json(), key
    created = await _post(
        analysisClient,
        "/exports",
        world.userABHeaders,
        {
            "title": "R2 A+B 报告",
            "question": "A+B 逾期未交明细",
            "runId": "run-r2-ab",
            "filters": {},
            "format": "report",
        },
    )
    assert created.status_code == 201, created.text
    exportId = created.json()["id"]
    assert created.json()["snapshot"]["totalRows"] == 3

    # 撤 B（行级授权 A,B → A + 权限版本推进）
    await _narrowGrantToOrgA(dbSession, world)

    # 收藏重开：按当前权限重查 ⇒ 2 行 60，无 140 / B 明细
    opened = await _post(
        analysisClient, f"/favorites/{favoriteId}/open", world.userABHeaders, {}
    )
    assert opened.status_code == 200, opened.text
    drillAfter = opened.json()["drilldown"]
    assert drillAfter["total"] == 2
    assert float(drillAfter["summary"]["overdueQty"]) == 60.0
    assert "B:PO01:10" not in {row["rowKey"] for row in drillAfter["rows"]}

    # 报告取件：按当前权限重建 ⇒ 2 行 60、仅 A 组织、无 B 明细
    download = await _get(
        analysisClient, f"/exports/{exportId}/download", world.userABHeaders
    )
    assert download.status_code == 200, download.text
    reportText = download.content.decode("utf-8")
    assert "逾期数量 140" not in reportText
    assert "逾期数量 60" in reportText
    assert "| B |" not in reportText
    assert "PO01" in reportText and "PO04" in reportText


async def test_revoked_application_grant_blocks_old_analysis_surface(
    analysisClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """D-Q4D06-02：撤应用授权后旧下钻/收藏重开/报告下载/复制均拒（不再按数据权限 200）。

    复现 2027-01-01 第 21 行：删除应用 ROLE 授权行后，应用面 403/404，
    但 chat-analysis 的旧 runId 下钻 / 收藏重开 / 报告下载 / 复制仍 200 返回受限内容。
    修复口径：分析面凡绑定运行号（runId）的入口，按**现行应用授权**（授权行 ∩
    清单 rolePolicy）重新鉴权；撤授权 ⇒ 403 ``APPLICATION_NOT_AUTHORIZED``。
    """
    import uuid as _uuid

    from sqlalchemy import delete

    from app.domain.ai_application_models import (
        AiApplicationGrant,
        AiApplicationRun,
    )

    world = await seedOnt04World(dbSession)
    owner = str(world.userABHeaders["X-User-Id"])
    runId = f"run-d06-02-{_uuid.uuid4().hex[:8]}"
    await _seedApplicationRun(
        dbSession,
        runId=runId,
        executionId=f"exec-{runId}",
        principal=owner,
        orgs=("A",),
    )

    # 撤授权前：四个入口均可正常读取（前置对照）
    preDrill = await _post(
        analysisClient, "/drilldown", world.userABHeaders, {"runId": runId, "filters": {}}
    )
    assert preDrill.status_code == 200, preDrill.text
    assert preDrill.json()["total"] == 2
    fav = await _post(
        analysisClient,
        "/favorites",
        world.userABHeaders,
        {
            "title": "D06 收藏",
            "question": "A 组织逾期未交明细",
            "runId": runId,
            "filters": {},
        },
    )
    assert fav.status_code == 201, fav.text
    favoriteId = fav.json()["id"]
    exp = await _post(
        analysisClient,
        "/exports",
        world.userABHeaders,
        {
            "title": "D06 报告",
            "question": "A 组织逾期未交明细",
            "runId": runId,
            "filters": {},
            "format": "report",
        },
    )
    assert exp.status_code == 201, exp.text
    exportId = exp.json()["id"]

    # 撤应用授权（删除该应用的授权行）
    run = (
        await dbSession.execute(
            select(AiApplicationRun).where(AiApplicationRun.run_id == runId)
        )
    ).scalars().one()
    await dbSession.execute(
        delete(AiApplicationGrant).where(
            AiApplicationGrant.application_id == run.application_id
        )
    )
    await dbSession.commit()

    drill = await _post(
        analysisClient, "/drilldown", world.userABHeaders, {"runId": runId, "filters": {}}
    )
    assert drill.status_code == 403, drill.text
    assert drill.json()["details"]["code"] == "APPLICATION_NOT_AUTHORIZED"

    opened = await _post(
        analysisClient, f"/favorites/{favoriteId}/open", world.userABHeaders, {}
    )
    assert opened.status_code == 403, opened.text

    download = await _get(
        analysisClient, f"/exports/{exportId}/download", world.userABHeaders
    )
    assert download.status_code == 403, download.text

    copied = await _post(
        analysisClient, f"/exports/{exportId}/copy", world.userABHeaders, {}
    )
    assert copied.status_code == 403, copied.text
