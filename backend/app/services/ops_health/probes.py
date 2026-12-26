"""探针**运行器**与注册表（OPS-02）。

- 每项探针**独立超时**（时限来自 :mod:`app.services.ops_health.catalog`）；
- 单项失败/超时**不拖垮整体**（其余探针照常更新 ⇒ 验收 C02）；
- 超时 ⇒ ``abnormal``（不是 ``unknown``：超时是**已知的失败**）；
- 停用名单来自环境变量 ``OPS_HEALTH_DISABLED_PROBES``（逗号分隔的探针键）；
  **停用由运行器统一裁决**（在调用实现之前返回 ``disabled``）⇒ 清单里的
  13 项探针行为一致，不会出现「列进停用名单却仍在探测」的缺口。
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from collections.abc import Awaitable, Callable, Iterable

from app.services.ops_health.catalog import PROBE_CATALOG, ProbeDefinition
from app.services.ops_health.outcome import ProbeContext, ProbeOutcome
from app.services.ops_health.probes_dependency import (
    probeEmbedding,
    probeExternalDatasource,
    probeLlm,
    probeMilvus,
    probeMinio,
    probeNeo4j,
    probePostgres,
)
from app.services.ops_health.probes_platform import (
    probeBackgroundTask,
    probeBackup,
    probeDocumentQueue,
    probeIndexLatency,
    probeMigration,
    probeServiceVersion,
)
from app.services.ops_health.vocabulary import STATUS_ABNORMAL, STATUS_DISABLED

logger = logging.getLogger(__name__)

#: 停用名单的环境变量名（可选组件主动关闭）。
DISABLED_PROBES_ENV_NAME = "OPS_HEALTH_DISABLED_PROBES"

ProbeImpl = Callable[[ProbeContext], Awaitable[ProbeOutcome]]

#: 探针键 → 实现。
PROBE_IMPLS: dict[str, ProbeImpl] = {
    "postgresql": probePostgres,
    "milvus": probeMilvus,
    "minio": probeMinio,
    "neo4j": probeNeo4j,
    "external_datasource": probeExternalDatasource,
    "llm": probeLlm,
    "embedding": probeEmbedding,
    "document_queue": probeDocumentQueue,
    "index_latency": probeIndexLatency,
    "background_task": probeBackgroundTask,
    "backup": probeBackup,
    "migration": probeMigration,
    "service_version": probeServiceVersion,
}


def disabledProbeKeys() -> frozenset[str]:
    """当前被主动停用的探针键集合。"""
    raw = os.environ.get(DISABLED_PROBES_ENV_NAME, "")
    keys = {part.strip() for part in raw.split(",") if part.strip()}
    return frozenset(key for key in keys if key in PROBE_IMPLS)


async def _runOne(definition: ProbeDefinition, ctx: ProbeContext) -> ProbeOutcome:
    """跑单项探针：停用优先；异常/超时都收敛成 ``abnormal``。"""
    if definition.key in ctx.disabledProbes:
        return ProbeOutcome(
            status=STATUS_DISABLED,
            detail="已主动停用（OPS_HEALTH_DISABLED_PROBES）",
        )
    impl = PROBE_IMPLS.get(definition.key)
    if impl is None:
        return ProbeOutcome(status=STATUS_ABNORMAL, detail="探针未实现")
    started = time.perf_counter()
    try:
        outcome = await asyncio.wait_for(
            impl(ctx), timeout=definition.timeoutSeconds
        )
    except TimeoutError:
        logger.warning("probe %s timed out after %ss", definition.key, definition.timeoutSeconds)
        return ProbeOutcome(
            status=STATUS_ABNORMAL,
            detail="探测超时",
            latencyMs=max(0, round((time.perf_counter() - started) * 1000)),
        )
    except Exception as exc:  # noqa: BLE001 - 探测语义：任何异常都算异常态
        logger.warning("probe %s failed: %s", definition.key, exc)
        return ProbeOutcome(
            status=STATUS_ABNORMAL,
            detail="探测失败（详见服务端日志）",
            latencyMs=max(0, round((time.perf_counter() - started) * 1000)),
        )
    return outcome


async def runProbes(
    ctx: ProbeContext,
    definitions: Iterable[ProbeDefinition] = PROBE_CATALOG,
) -> dict[str, ProbeOutcome]:
    """并发跑全部探针，返回 ``探针键 → 结果``。

    单项失败只影响该项；其余照常返回（验收 C02「仅目标降级，其他组件仍更新」）。
    """
    defs = list(definitions)
    results = await asyncio.gather(
        *(_runOne(definition, ctx) for definition in defs),
        return_exceptions=False,
    )
    return {definition.key: outcome for definition, outcome in zip(defs, results, strict=True)}
