"""**依赖类**探针实现（OPS-02）：PG / Milvus / MinIO / Neo4j / 外部数据源 / LLM / Embedding。

约定：

- 每个探针**只读**、**自带异常收敛**（不把异常抛给运行器）；
- 阻塞 SDK（Neo4j / Milvus / MinIO）走线程池，避免占满事件循环；
- 端点与异常详情一律脱敏（:mod:`app.services.ops_health.sanitize`）；
- **不发起真实 LLM 调用**（不消耗 Token）、**不连接业务库**（采购只读）。
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import text

from app.config import getSettings
from app.infrastructure import database, milvus_client, neo4j_client
from app.infrastructure.llm.embedding_provider_factory import getActiveEmbeddingClient
from app.services.ops_health.outcome import ProbeContext, ProbeOutcome
from app.services.ops_health.sanitize import sanitizeHost
from app.services.ops_health.vocabulary import (
    STATUS_ABNORMAL,
    STATUS_DISABLED,
    STATUS_NOT_CONFIGURED,
    STATUS_UNKNOWN,
)

logger = logging.getLogger(__name__)

#: 阻塞型 SDK 探测专用线程池（与既有 health-probe 池同思路，隔离挂死的探测线程）。
_PROBE_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="ops-health-probe")


async def _inThread(fn) -> None:
    """在专用线程池执行阻塞探测（调用方负责超时约束）。"""
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(_PROBE_EXECUTOR, fn)


def _elapsedMs(start: float) -> int:
    return max(0, round((time.perf_counter() - start) * 1000))


def _abnormal(detail: str, *, latencyMs: int | None = None) -> ProbeOutcome:
    return ProbeOutcome(status=STATUS_ABNORMAL, latencyMs=latencyMs, detail=detail)


def _notConfigured(detail: str) -> ProbeOutcome:
    return ProbeOutcome(status=STATUS_NOT_CONFIGURED, detail=detail)


def _disabled(detail: str) -> ProbeOutcome:
    return ProbeOutcome(status=STATUS_DISABLED, detail=detail)


def _isDisabled(ctx: ProbeContext, key: str) -> bool:
    """探针是否被**主动停用**（可选组件）。"""
    return key in ctx.disabledProbes


# ---------------------------------------------------------------------------
# PostgreSQL
# ---------------------------------------------------------------------------


async def probePostgres(ctx: ProbeContext) -> ProbeOutcome:
    """元数据库连通性（SELECT 1）。"""
    start = time.perf_counter()
    engine = database.getEngine()
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001 - 探测语义：任何异常都算异常态
        logger.warning("postgresql probe failed: %s", exc)
        return _abnormal("元数据库不可达", latencyMs=_elapsedMs(start))
    endpoint = engine.url.render_as_string(hide_password=True)
    return ProbeOutcome.normal(
        sanitizeHost(endpoint), latencyMs=_elapsedMs(start)
    )


# ---------------------------------------------------------------------------
# Milvus
# ---------------------------------------------------------------------------


async def probeMilvus(ctx: ProbeContext) -> ProbeOutcome:
    """向量库连通性（checkHealth）。"""
    start = time.perf_counter()
    endpoint = sanitizeHost(getSettings().milvusUri)
    try:
        await _inThread(milvus_client.checkHealth)
    except Exception as exc:  # noqa: BLE001
        logger.warning("milvus probe failed: %s", exc)
        return _abnormal("向量库不可达", latencyMs=_elapsedMs(start))
    return ProbeOutcome.normal(endpoint, latencyMs=_elapsedMs(start))


# ---------------------------------------------------------------------------
# MinIO（对象存储）
# ---------------------------------------------------------------------------


def _minioConfigured() -> bool:
    return bool(
        os.environ.get("MINIO_ENDPOINT")
        and os.environ.get("MINIO_ROOT_USER")
        and os.environ.get("MINIO_ROOT_PASSWORD")
    )


def _checkMinioBucket() -> None:
    from app.infrastructure import object_storage

    client = object_storage._getClient()  # noqa: SLF001 - 复用既有客户端构造
    if not client.bucket_exists(object_storage.DEFAULT_BUCKET):
        raise RuntimeError("bucket missing")


async def probeMinio(ctx: ProbeContext) -> ProbeOutcome:
    """对象存储连通性（桶存在性）。未配置 ⇒ not_configured。"""
    if not _minioConfigured():
        return _notConfigured("未配置对象存储（MINIO_ENDPOINT / 账号）")
    start = time.perf_counter()
    endpoint = sanitizeHost(os.environ.get("MINIO_ENDPOINT", ""))
    try:
        await _inThread(_checkMinioBucket)
    except Exception as exc:  # noqa: BLE001
        logger.warning("minio probe failed: %s", exc)
        return _abnormal("对象存储不可达或桶缺失", latencyMs=_elapsedMs(start))
    return ProbeOutcome.normal(endpoint, latencyMs=_elapsedMs(start))


# ---------------------------------------------------------------------------
# Neo4j（可选）
# ---------------------------------------------------------------------------


def _pingNeo4j() -> None:
    neo4j_client.getDriver().verify_connectivity()


async def probeNeo4j(ctx: ProbeContext) -> ProbeOutcome:
    """图库连通性（可选组件）。"""
    if _isDisabled(ctx, "neo4j"):
        return _disabled("Neo4j 已主动停用（可选组件）")
    settings = getSettings()
    if not settings.neo4jUri:
        return _notConfigured("未配置 NEO4J_URI")
    start = time.perf_counter()
    endpoint = sanitizeHost(settings.neo4jUri)
    try:
        await _inThread(_pingNeo4j)
    except Exception as exc:  # noqa: BLE001
        logger.warning("neo4j probe failed: %s", exc)
        return _abnormal("图库不可达", latencyMs=_elapsedMs(start))
    return ProbeOutcome.normal(endpoint, latencyMs=_elapsedMs(start))


# ---------------------------------------------------------------------------
# 外部业务数据源（只读配置核对，不连业务库）
# ---------------------------------------------------------------------------

_EXTERNAL_DATASOURCE_SQL = (
    "SELECT count(*) FROM data_source WHERE is_active = true"
)


async def probeExternalDatasource(ctx: ProbeContext) -> ProbeOutcome:
    """外部数据源**配置**可用性。

    ⚠️ 只读计数，**不发起业务库连接**（采购只读 + 业务网与生产 DMZ 隔离）。
    端到端连通性由「数据源 → 连接测试」管理员动作负责。
    """
    if _isDisabled(ctx, "external_datasource"):
        return _disabled("外部数据源监控已停用")
    if ctx.sessionFactory is None:
        return ProbeOutcome(
            status=STATUS_UNKNOWN, detail="未提供会话，无法核对外部数据源"
        )
    start = time.perf_counter()
    try:
        async with ctx.sessionFactory() as session:
            result = await session.execute(text(_EXTERNAL_DATASOURCE_SQL))
            activeCount = int(result.scalar_one())
    except Exception as exc:  # noqa: BLE001
        logger.warning("external datasource probe failed: %s", exc)
        return _abnormal("数据源配置不可读", latencyMs=_elapsedMs(start))
    if activeCount == 0:
        return _notConfigured("没有启用的外部数据源")
    return ProbeOutcome.normal(
        f"启用中的数据源 {activeCount} 个（未发起业务库连接）",
        latencyMs=_elapsedMs(start),
        value=float(activeCount),
    )


# ---------------------------------------------------------------------------
# LLM（配置可用性；不发起真实调用）
# ---------------------------------------------------------------------------

_ACTIVE_LLM_SQL = (
    "SELECT count(*) FROM llm_config WHERE is_active = true "
    "AND api_key_encrypted IS NOT NULL"
)


async def probeLlm(ctx: ProbeContext) -> ProbeOutcome:
    """LLM 模型配置可用性。

    ⚠️ **不发起真实调用** ⇒ 不消耗 Token、不产生调用记录。只核对「是否存在
    可被路由选中的已配置模型」。上游可达性不在本探针的判定范围内。
    """
    if _isDisabled(ctx, "llm"):
        return _disabled("LLM 监控已停用")
    if ctx.sessionFactory is None:
        return ProbeOutcome(status=STATUS_UNKNOWN, detail="未提供会话，无法核对 LLM 配置")
    start = time.perf_counter()
    try:
        async with ctx.sessionFactory() as session:
            result = await session.execute(text(_ACTIVE_LLM_SQL))
            activeCount = int(result.scalar_one())
    except Exception as exc:  # noqa: BLE001
        logger.warning("llm probe failed: %s", exc)
        return _abnormal("LLM 配置不可读", latencyMs=_elapsedMs(start))
    if activeCount == 0:
        return _notConfigured("没有启用且凭据完整的 LLM 模型")
    return ProbeOutcome.normal(
        f"可用模型 {activeCount} 个（未发起真实调用）",
        latencyMs=_elapsedMs(start),
        value=float(activeCount),
    )


# ---------------------------------------------------------------------------
# Embedding
# ---------------------------------------------------------------------------


async def probeEmbedding(ctx: ProbeContext) -> ProbeOutcome:
    """Embedding 服务连通性（GET /models，不消耗 Token）。"""
    if _isDisabled(ctx, "embedding"):
        return _disabled("Embedding 监控已停用")
    start = time.perf_counter()
    try:
        client = await getActiveEmbeddingClient()
    except Exception as exc:  # noqa: BLE001
        logger.warning("embedding probe failed: %s", exc)
        return _abnormal("Embedding 客户端不可用", latencyMs=_elapsedMs(start))
    if not client.apiBase:
        return _notConfigured("未配置 Embedding 端点")
    endpoint = sanitizeHost(client.apiBase)
    try:
        await client.checkHealth()
    except Exception as exc:  # noqa: BLE001
        logger.warning("embedding health check failed: %s", exc)
        return _abnormal("Embedding 服务不可达", latencyMs=_elapsedMs(start))
    return ProbeOutcome.normal(endpoint, latencyMs=_elapsedMs(start))
