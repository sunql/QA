"""服务健康 / 容量 / 恢复监控只读端点（OPS-02 · V1.5.1 D 线）。

端点（**全部 admin-only**，只读）：

- ``GET /api/v1/ops-health/report``   健康报告（``mode=live|snapshot``）；
- ``GET /api/v1/ops-health/probes``   探针清单（来源/时限/阈值/处置建议/责任人）；
- ``GET /api/v1/ops-health/alerts``   告警周期与恢复记录。

⚠️ **不改旧端点**：``GET /api/v1/system/status`` 保持原样（三态、单次探测），
本包是**增量**；回退时只需停用本组端点，旧健康端点与任务队列不受影响。

⚠️ admin-only 的理由：报告含基础设施端点、构建版本、迁移版本 ⇒ 不应给
普通登录用户（C07「权限不足 ⇒ 拒绝，不扩权」）。
"""

# ruff: noqa: B008 -- 全仓 API 层统一使用 FastAPI 的 Depends 默认参数写法。

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from app.dependencies import CurrentUser, requireAdmin
from app.domain.ops_health_schemas import (
    OpsHealthEpisodeRead,
    OpsHealthProbeCatalogRead,
    OpsHealthReportRead,
)
from app.infrastructure.database import getSessionFactory
from app.services.ops_health.catalog import PROBE_CATALOG
from app.services.ops_health.repository import allEpisodes
from app.services.ops_health.service import MODE_LIVE, MODE_SNAPSHOT, OpsHealthService

router = APIRouter(prefix="/ops-health", tags=["ops-health"])


@router.get("/report", response_model=OpsHealthReportRead)
async def readOpsHealthReport(
    mode: Annotated[Literal["live", "snapshot"], Query()] = MODE_LIVE,
    _admin: CurrentUser = Depends(requireAdmin),
) -> OpsHealthReportRead:
    """服务健康报告。

    - ``mode=live``（默认）：实时探测一次，落采样并推进告警周期；
    - ``mode=snapshot``：只读最近采样（**不发起探测**）。采样过期 ⇒ 该探针
      显示 ``unknown``（陈旧），不会继续显示实时正常。
    """
    service = OpsHealthService(getSessionFactory())
    if mode == MODE_SNAPSHOT:
        payload = await service.snapshot()
    else:
        payload = await service.collect()
    return OpsHealthReportRead.model_validate(payload)


@router.get("/probes", response_model=list[OpsHealthProbeCatalogRead])
async def readOpsHealthProbes(
    _admin: CurrentUser = Depends(requireAdmin),
) -> list[OpsHealthProbeCatalogRead]:
    """探针清单（交付物：探针清单 + 阈值来源 + 处置建议 + 责任人）。"""
    return [
        OpsHealthProbeCatalogRead(
            key=probe.key,
            group=probe.group,
            required=probe.required,
            timeout_seconds=probe.timeoutSeconds,
            stale_after_seconds=probe.staleAfterSeconds,
            threshold=probe.threshold,
            threshold_unit=probe.thresholdUnit,
            threshold_source=probe.thresholdSource,
            remediation=probe.remediation,
            owner=probe.owner,
            description=probe.description,
        )
        for probe in PROBE_CATALOG
    ]


@router.get("/alerts", response_model=list[OpsHealthEpisodeRead])
async def readOpsHealthAlerts(
    _admin: CurrentUser = Depends(requireAdmin),
) -> list[OpsHealthEpisodeRead]:
    """告警周期与恢复记录（按开启时间倒序）。"""
    factory = getSessionFactory()
    async with factory() as session:
        episodes = await allEpisodes(session)
    return [OpsHealthEpisodeRead.model_validate(episode) for episode in episodes]
