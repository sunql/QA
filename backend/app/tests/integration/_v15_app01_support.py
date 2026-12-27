"""APP-01 · V1.5.1 A 线 · 设计器集成测试共享夹具（真实 PG + 完整 API 链路）。

被两个集成测试文件共用：
- ``test_v15_app_01_designer.py``（目录 / C01–C04 / 幂等保存）
- ``test_v15_app_01_designer_publish.py``（C05–C09：发布 / 停用恢复 / 权限 / 回退）

⚠️ 本模块只放**常量与辅助函数**（不定义 pytest 夹具）——
夹具（``client`` / ``world``）在两个测试文件里各自定义，避免 pytest 收集歧义。
"""

from __future__ import annotations

import copy
from datetime import date
from typing import Any

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.ai_application_models import AiApplication, AiApplicationVersion
from app.models.rbac import Role, User, UserRole
from app.services.business_rule.procurement_rules import (
    PROCUREMENT_RULE_CODE,
    PROCUREMENT_RULE_TEMPLATE,
)
from app.tests.integration._v14_p108_support import (
    ADMIN_HEADERS,
    BASE,
    NONE_HEADERS,
    PROC_DATASET,
    PROC_SNAPSHOT,
    READONLY_TOOL,
    ROLE_PROC,
    ROLE_PROD,
    WRITE_TOOL,
)

DESIGNER = f"{BASE}/designer"
ISO_APP = "app01-iso-readonly"
ISO2_APP = "app01-iso-production"
ADMIN2 = "app01-admin2"
ADMIN2_HEADERS = {"X-User-Id": ADMIN2}

PROC_METRIC = "PROCUREMENT_OVERDUE_LINES"
PROD_METRIC = "PRODUCTION_PLAN_ATTAINMENT"

#: RULE-01 的 REST 前缀（B 线）。
RULE_BASE = "/api/v1/business-rules"
#: B2 交接件里的**稳定版号摘要**（``a4-stable-version.json``）⇒ 跨包联验锚点。
B2_STABLE_RULE_DIGEST = (
    "d51192c962ff0bf04548f29f9983c2a2caf6fb35cdee786eb5d635261cedd2ef"
)

__all__ = [
    "ADMIN2",
    "ADMIN2_HEADERS",
    "ADMIN_HEADERS",
    "BASE",
    "B2_STABLE_RULE_DIGEST",
    "DESIGNER",
    "ISO2_APP",
    "ISO_APP",
    "NONE_HEADERS",
    "PROC_DATASET",
    "PROC_METRIC",
    "PROC_SNAPSHOT",
    "PROD_METRIC",
    "READONLY_TOOL",
    "ROLE_PROC",
    "ROLE_PROD",
    "RULE_BASE",
    "WRITE_TOOL",
    "appRow",
    "procSelections",
    "prodSelections",
    "publishAuditCount",
    "publishRealProcurementRule",
    "publishedCount",
    "ruleSelections",
    "seedSecondAdmin",
    "versionRows",
]


async def seedSecondAdmin(dbSession: AsyncSession) -> None:
    """第二个管理员（并发发布的冲突方）。"""
    adminRole = (
        await dbSession.execute(select(Role).where(Role.code == "admin"))
    ).scalars().first()
    user = (
        await dbSession.execute(select(User).where(User.username == ADMIN2))
    ).scalars().first()
    if user is None:
        user = User(username=ADMIN2, display_name="管理员二", enabled=True)
        dbSession.add(user)
        await dbSession.flush()
    existing = (
        await dbSession.execute(
            select(UserRole).where(
                UserRole.user_id == user.id, UserRole.role_id == adminRole.id
            )
        )
    ).scalars().first()
    if existing is None:
        dbSession.add(UserRole(user_id=user.id, role_id=adminRole.id))
    await dbSession.commit()


def procSelections(world: dict[str, Any]) -> dict[str, Any]:
    """采购只读样例的选择键（全部命中既有获准资源）。"""
    return {
        "releaseId": world["releaseItem"]["releaseId"],
        "objectCodes": ["PO"],
        "metrics": [{"metricCode": PROC_METRIC, "version": "v1.0"}],
        "snapshotIds": [PROC_SNAPSHOT],
        "modelConfigId": world["modelId"],
        "promptTemplateId": "app01-proc",
        "promptVersion": 1,
        "promptContent": "你是采购只读分析助手：只引用授权订单行与现行条款。",
        "toolNames": [READONLY_TOOL],
        "allowedRoles": [ROLE_PROC],
        "queryKind": "OVERDUE_OPEN_LINES",
        "dataset": PROC_DATASET,
        "defaultAsOfDate": "2026-12-14",
        "step": "TOOLS",
    }


def prodSelections(world: dict[str, Any]) -> dict[str, Any]:
    """生产比例样例的选择键（**无规则分支**：不引用决策表）。"""
    return {
        "releaseId": world["releaseItem"]["releaseId"],
        "objectCodes": ["PRODUCTION_PLAN"],
        "metrics": [{"metricCode": PROD_METRIC, "version": "v1.0"}],
        "snapshotIds": ["prod-plan-policy-v1"],
        "modelConfigId": world["modelId"],
        "promptTemplateId": "app01-prod",
        "promptVersion": 1,
        "promptContent": "只按清单指标配置展示计划达成率与证据。",
        "toolNames": [],
        "allowedRoles": [ROLE_PROD],
        "queryKind": "RATIO_AGGREGATE",
        "queryMetricCode": PROD_METRIC,
        "dataset": "production_plan_demo_v1",
        "numeratorMetric": "completed_qty",
        "denominatorMetric": "plan_qty",
        "step": "TOOLS",
    }


async def appRow(dbSession: AsyncSession, appKey: str) -> AiApplication:
    dbSession.expire_all()
    return (
        await dbSession.execute(
            select(AiApplication).where(AiApplication.app_key == appKey)
        )
    ).scalars().one()


async def versionRows(
    dbSession: AsyncSession, appKey: str
) -> list[AiApplicationVersion]:
    dbSession.expire_all()
    app = await appRow(dbSession, appKey)
    rows = (
        await dbSession.execute(
            select(AiApplicationVersion)
            .where(AiApplicationVersion.application_id == app.id)
            .order_by(AiApplicationVersion.version_no)
        )
    ).scalars().all()
    return list(rows)


async def publishedCount(dbSession: AsyncSession, appKey: str) -> int:
    rows = await versionRows(dbSession, appKey)
    return len([row for row in rows if row.status == "PUBLISHED"])


async def publishAuditCount(client: AsyncClient, appKey: str) -> int:
    resp = await client.get(f"{BASE}/{appKey}/history", headers=ADMIN_HEADERS)
    assert resp.status_code == 200, resp.text
    return len([row for row in resp.json() if row["action"] == "published"])


async def publishRealProcurementRule(
    client: AsyncClient,
    *,
    code: str = PROCUREMENT_RULE_CODE,
    effectiveFrom: date | None = None,
    effectiveTo: date | None = None,
) -> dict[str, Any]:
    """经**真实 REST 链路**发布一张已发布决策表（建草稿 → 四眼审批 → 发布）。

    - 定义用生产模块的 ``PROCUREMENT_RULE_TEMPLATE``
      （= B2 交接件 ``rule-review.json`` 的 ``samples.validRuleDefinition``，
      摘要 ``d51192c9…d2ef``）⇒ 本包联调的是**真实已发布规则集**，不是夹具；
    - 审批人 = 第二个管理员（``app01-admin2``）⇒ 满足四眼。

    ⚠️ 只走 HTTP：不直接写规则表。
    """
    definition = copy.deepcopy(PROCUREMENT_RULE_TEMPLATE)
    definition["code"] = code
    created = await client.post(
        RULE_BASE, headers=ADMIN_HEADERS, json={"definition": definition}
    )
    assert created.status_code == 201, created.text
    approved = await client.post(f"{RULE_BASE}/{code}/approve", headers=ADMIN2_HEADERS)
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
    body = published.json()
    assert body["status"] == "PUBLISHED", body
    return body


def ruleSelections(
    world: dict[str, Any],
    *,
    code: str = PROCUREMENT_RULE_CODE,
    version: int = 1,
) -> dict[str, Any]:
    """带**已发布决策表**的采购只读样例选择键（其余与 ``procSelections`` 一致）。"""
    selections = procSelections(world)
    selections["ruleCode"] = code
    selections["ruleVersion"] = version
    return selections
