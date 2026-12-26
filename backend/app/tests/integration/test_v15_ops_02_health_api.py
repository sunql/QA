"""OPS-02 · 服务健康 / 容量 / 恢复监控的集成测试（V1.5.1 D 线）。

**真实 PostgreSQL + 完整 API 链路**（``client`` 夹具 ⇒ 真 PG + 真实
``document_processing_job`` / ``system_config`` / ``alembic_version`` 对象），
不用 sqlite 内存库、不直接调 service。

覆盖验收矩阵：

- C01 五态可区分 + 可选组件停用不误判全站故障；
- C02 单项探针阻断 ⇒ 仅目标降级、其他组件仍更新；
- C03 积压 + 过期租约 + 活跃执行同时存在 ⇒ 定位到积压与过期项，监控不重领任务；
- C04 过期备份 / 版本偏差 ⇒ 提示处置；有备份 ≠ 恢复成功；
- C05 连续三次异常后恢复两次 ⇒ 一个故障周期 + 一次恢复 + 未批准外发为零；
- C06 / C09 失联 / 采样过期 ⇒ 未知或陈旧，不继续显示实时正常；
- C07 权限不足 ⇒ 拒绝，不扩权。
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app.domain.schemas import ServiceStatus
from app.infrastructure.database import getSessionFactory
from app.services import service_status_service as serviceStatusModule
from app.services.ops_health import probes as probesModule
from app.services.ops_health import probes_platform as probesPlatformModule
from app.services.ops_health.catalog import PROBE_CATALOG
from app.services.ops_health.outcome import ProbeOutcome
from app.services.ops_health.vocabulary import (
    HEALTH_STATUSES,
    STATUS_ABNORMAL,
    STATUS_DISABLED,
    STATUS_NORMAL,
    STATUS_NOT_CONFIGURED,
    STATUS_UNKNOWN,
)


def _codeHeadRevision() -> str:
    """**代码里的迁移 head**（单 head）。

    ⚠️ 不在测试里硬编码版本号 —— 每加一个迁移都会让硬编码断言失效
    （本批就因此红过一次：0229 → 0230/0231）。
    """
    from pathlib import Path

    from alembic.config import Config
    from alembic.script import ScriptDirectory

    backendRoot = Path(__file__).resolve().parents[3]
    config = Config(str(backendRoot / "alembic.ini"))
    heads = ScriptDirectory.from_config(config).get_heads()
    assert len(heads) == 1, f"代码侧应恰好一个迁移 head，实际 {heads}"
    return heads[0]


pytestmark = pytest.mark.integration

ADMIN = {"X-User-Id": "ops-admin", "X-User-Roles": "admin"}
VIEWER = {"X-User-Id": "ops-viewer", "X-User-Roles": "viewer"}

_REPORT_URL = "/api/v1/ops-health/report"
_PROBES_URL = "/api/v1/ops-health/probes"
_ALERTS_URL = "/api/v1/ops-health/alerts"


def _okProbe(detail: str = "ok"):
    async def _probe(ctx):  # noqa: ANN001, ANN202
        return ProbeOutcome.normal(detail)

    return _probe


def _statusProbe(status: str, detail: str = "simulated"):
    async def _probe(ctx):  # noqa: ANN001, ANN202
        return ProbeOutcome(status=status, detail=detail)

    return _probe


def _probesByKey(body: dict) -> dict[str, dict]:
    return {probe["key"]: probe for probe in body["probes"]}


# =============================================================================
# C07 · 权限
# =============================================================================


async def test_report_requires_admin(client) -> None:  # noqa: ANN001
    """非 admin ⇒ 403（不扩权）。"""
    resp = await client.get(_REPORT_URL, headers=VIEWER)
    assert resp.status_code == 403


async def test_probes_and_alerts_require_admin(client) -> None:  # noqa: ANN001
    """探针清单与告警列表同样 admin-only。"""
    assert (await client.get(_PROBES_URL, headers=VIEWER)).status_code == 403
    assert (await client.get(_ALERTS_URL, headers=VIEWER)).status_code == 403
    assert (
        await client.get(f"{_REPORT_URL}?mode=snapshot", headers=VIEWER)
    ).status_code == 403


async def test_admin_can_read_report(client) -> None:  # noqa: ANN001
    """admin 可读报告，且探针清单齐备。"""
    resp = await client.get(_REPORT_URL, headers=ADMIN)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["mode"] == "live"
    assert len(body["probes"]) == len(PROBE_CATALOG)
    for probe in body["probes"]:
        assert probe["status"] in HEALTH_STATUSES, probe
        assert probe["remediation"], probe
        assert probe["owner"], probe
        assert "待确认" in probe["thresholdSource"], probe


async def test_probe_catalog_exposes_threshold_source(client) -> None:  # noqa: ANN001
    """探针清单交付：来源、时限、阈值、处置建议、责任人。"""
    resp = await client.get(_PROBES_URL, headers=ADMIN)
    assert resp.status_code == 200, resp.text
    items = resp.json()
    assert len(items) == len(PROBE_CATALOG)
    for item in items:
        assert item["timeoutSeconds"] > 0
        assert item["staleAfterSeconds"] > 0
        assert item["remediation"]
        assert item["owner"]
        assert item["thresholdSource"] == "建议值（待确认）"


# =============================================================================
# C06 / C09 · 未知不显示正常
# =============================================================================


async def test_snapshot_without_samples_is_unknown_not_normal(client) -> None:  # noqa: ANN001
    """没有任何采样 ⇒ 全部 unknown，**绝不显示正常**（缺数据当健康 ⇒ 拒绝）。"""
    resp = await client.get(f"{_REPORT_URL}?mode=snapshot", headers=ADMIN)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["mode"] == "snapshot"
    for probe in body["probes"]:
        assert probe["status"] == STATUS_UNKNOWN, probe
        assert probe["isStale"] is False, "从未采样 ⇒ 不是过期，是从未有过"
        assert probe["lastSuccessAt"] is None
    assert body["siteStatus"] == STATUS_UNKNOWN


async def test_all_probes_unknown_gives_unknown_site_status(  # noqa: ANN001
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """全部探针 unknown ⇒ 全站 unknown（不是 normal）。"""
    for probe in PROBE_CATALOG:
        monkeypatch.setitem(
            probesModule.PROBE_IMPLS, probe.key, _statusProbe(STATUS_UNKNOWN)
        )
    resp = await client.get(_REPORT_URL, headers=ADMIN)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["siteStatus"] == STATUS_UNKNOWN
    assert all(probe["status"] == STATUS_UNKNOWN for probe in body["probes"])


# =============================================================================
# C01 · 可选组件停用不误判全站故障
# =============================================================================


async def test_disabled_optional_component_does_not_fail_site(  # noqa: ANN001
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Neo4j 停用 + 其余正常 ⇒ 全站正常（可选组件不误判全站故障）。"""
    for probe in PROBE_CATALOG:
        if probe.required:
            monkeypatch.setitem(probesModule.PROBE_IMPLS, probe.key, _okProbe())
        else:
            monkeypatch.setitem(
                probesModule.PROBE_IMPLS,
                probe.key,
                _statusProbe(STATUS_DISABLED, "主动停用"),
            )
    resp = await client.get(_REPORT_URL, headers=ADMIN)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["siteStatus"] == STATUS_NORMAL
    assert body["degradedOptional"] == []


async def test_abnormal_optional_component_is_listed_but_not_site_failure(  # noqa: ANN001
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """可选组件异常要被看见，但不把全站判成故障。"""
    for probe in PROBE_CATALOG:
        if probe.required:
            monkeypatch.setitem(probesModule.PROBE_IMPLS, probe.key, _okProbe())
        else:
            monkeypatch.setitem(
                probesModule.PROBE_IMPLS, probe.key, _statusProbe(STATUS_ABNORMAL)
            )
    resp = await client.get(_REPORT_URL, headers=ADMIN)
    body = resp.json()
    assert body["siteStatus"] == STATUS_NORMAL
    assert "neo4j" in body["degradedOptional"]


async def test_not_configured_is_distinguishable_from_disabled(  # noqa: ANN001
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """未配置与停用是两个不同状态（C01「状态可区分」）。"""
    monkeypatch.setitem(
        probesModule.PROBE_IMPLS, "neo4j", _statusProbe(STATUS_NOT_CONFIGURED)
    )
    monkeypatch.setitem(
        probesModule.PROBE_IMPLS, "llm", _statusProbe(STATUS_DISABLED)
    )
    resp = await client.get(_REPORT_URL, headers=ADMIN)
    probes = _probesByKey(resp.json())
    assert probes["neo4j"]["status"] == STATUS_NOT_CONFIGURED
    assert probes["llm"]["status"] == STATUS_DISABLED


# =============================================================================
# C02 · 单项探针阻断 ⇒ 仅目标降级
# =============================================================================


async def test_blocked_probe_only_degrades_itself(  # noqa: ANN001
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """隔离环境阻断单项探针 ⇒ 仅目标降级，其他组件仍更新，响应无连接串。"""

    async def _blocked(ctx):  # noqa: ANN001, ANN202
        raise RuntimeError("connect failed postgresql://qa_user:hunter2@10.0.0.5:5432/qa")

    for probe in PROBE_CATALOG:
        monkeypatch.setitem(probesModule.PROBE_IMPLS, probe.key, _okProbe())
    monkeypatch.setitem(probesModule.PROBE_IMPLS, "milvus", _blocked)

    resp = await client.get(_REPORT_URL, headers=ADMIN)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    probes = _probesByKey(body)
    assert probes["milvus"]["status"] == STATUS_ABNORMAL
    assert probes["postgresql"]["status"] == STATUS_NORMAL
    assert body["siteStatus"] == STATUS_ABNORMAL

    raw = resp.text
    assert "hunter2" not in raw
    assert "qa_user" not in raw
    assert "postgresql://" not in raw


# =============================================================================
# C05 · 告警去重与恢复通知（不重复）
# =============================================================================


async def test_three_abnormal_then_two_normal_is_one_episode(  # noqa: ANN001
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """连续三次异常后恢复两次 ⇒ 一个故障周期 + 一次恢复 + 未批准外发为零。"""
    for probe in PROBE_CATALOG:
        monkeypatch.setitem(probesModule.PROBE_IMPLS, probe.key, _okProbe())
    monkeypatch.setitem(
        probesModule.PROBE_IMPLS, "milvus", _statusProbe(STATUS_ABNORMAL, "向量库不可达")
    )

    for _ in range(3):
        resp = await client.get(_REPORT_URL, headers=ADMIN)
        assert resp.status_code == 200, resp.text

    resp = await client.get(_ALERTS_URL, headers=ADMIN)
    assert resp.status_code == 200, resp.text
    episodes = [e for e in resp.json() if e["probeKey"] == "milvus"]
    assert len(episodes) == 1, "周期内只开一个故障周期"
    assert episodes[0]["isOpen"] is True
    assert episodes[0]["alertCount"] == 1, "周期内只告警一次"
    assert episodes[0]["recoveryCount"] == 0
    assert episodes[0]["externalDeliveryCount"] == 0, "未批准外发为零"

    monkeypatch.setitem(
        probesModule.PROBE_IMPLS, "milvus", _statusProbe(STATUS_NORMAL, "向量库恢复")
    )
    for _ in range(2):
        resp = await client.get(_REPORT_URL, headers=ADMIN)
        assert resp.status_code == 200, resp.text

    resp = await client.get(_ALERTS_URL, headers=ADMIN)
    episodes = [e for e in resp.json() if e["probeKey"] == "milvus"]
    assert len(episodes) == 1
    assert episodes[0]["isOpen"] is False
    assert episodes[0]["recoveryCount"] == 1, "恢复通知只发一次"
    assert episodes[0]["alertCount"] == 1
    assert episodes[0]["externalDeliveryCount"] == 0
    assert episodes[0]["closedAt"] is not None
    assert episodes[0]["recoveryNotifiedAt"] is not None


async def test_unknown_does_not_close_open_episode(  # noqa: ANN001
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """缺数据（unknown）**不当恢复**（C09）。"""
    for probe in PROBE_CATALOG:
        monkeypatch.setitem(probesModule.PROBE_IMPLS, probe.key, _okProbe())
    monkeypatch.setitem(
        probesModule.PROBE_IMPLS, "milvus", _statusProbe(STATUS_ABNORMAL, "不可达")
    )
    await client.get(_REPORT_URL, headers=ADMIN)

    monkeypatch.setitem(
        probesModule.PROBE_IMPLS, "milvus", _statusProbe(STATUS_UNKNOWN, "无采样")
    )
    await client.get(_REPORT_URL, headers=ADMIN)

    resp = await client.get(_ALERTS_URL, headers=ADMIN)
    episodes = [e for e in resp.json() if e["probeKey"] == "milvus"]
    assert len(episodes) == 1
    assert episodes[0]["isOpen"] is True, "unknown 不得关闭周期"
    assert episodes[0]["recoveryCount"] == 0


# =============================================================================
# C03 · 积压 / 过期租约 / 活跃执行同时存在
# =============================================================================


async def _seedJobs(client) -> None:  # noqa: ANN001
    """种入「排队 + 过期租约 + 活跃执行」三类任务。

    ⚠️ ``uq_document_job_active_catalog`` 是**每 catalog 至多一个活动 job**的
    部分唯一索引 ⇒ 三类任务必须分属三个 catalog。
    """
    factory = getSessionFactory()
    now = datetime.now(UTC)
    async with factory() as session:
        catalogIds: list[int] = []
        for suffix in ("A", "B", "C"):
            result = await session.execute(
                text(
                    """
                    INSERT INTO document_catalog
                        (document_id, document_name, document_type, version, status,
                         security_level, ai_context_enabled, created_time, updated_time)
                    VALUES
                        (:documentId, :documentId, 'CONTRACT', 'v1.0', 'ACTIVE',
                         'L1', true, :now, :now)
                    RETURNING id
                    """
                ),
                {"documentId": f"OPS02-DOC-{suffix}", "now": now},
            )
            catalogIds.append(int(result.scalar_one()))
        rows = [
            # 排队（很老 ⇒ 积压）
            (catalogIds[0], "PARSE", "FULL", "QUEUED", 0, now - timedelta(hours=3), None),
            # 租约已过期（心跳停了）
            (catalogIds[1], "PARSE", "FULL", "LEASED", 1, now - timedelta(hours=2), now - timedelta(hours=1)),
            # 活跃执行（心跳正常）
            (catalogIds[2], "INDEX", "FULL", "RUNNING", 1, now - timedelta(minutes=5), now + timedelta(minutes=5)),
        ]
        for catalogId, stage, kind, state, attempt, created, leaseUntil in rows:
            await session.execute(
                text(
                    """
                    INSERT INTO document_processing_job
                        (catalog_id, stage, kind, state, attempt, priority,
                         next_run_at, lease_until, created_time, updated_time)
                    VALUES
                        (:catalogId, :stage, :kind, :state, :attempt, 0,
                         :created, :leaseUntil, :created, :created)
                    """
                ),
                {
                    "catalogId": catalogId,
                    "stage": stage,
                    "kind": kind,
                    "state": state,
                    "attempt": attempt,
                    "created": created,
                    "leaseUntil": leaseUntil,
                },
            )
        await session.commit()


async def test_backlog_and_expired_lease_are_located_without_reclaiming(  # noqa: ANN001
    client,
) -> None:
    """积压 + 过期心跳 + 活跃执行同时存在 ⇒ 定位到积压与过期项，且不重领任务。"""
    await _seedJobs(client)
    factory = getSessionFactory()
    async with factory() as session:
        before = await session.execute(
            text(
                "SELECT id, state, attempt, lease_until FROM document_processing_job "
                "ORDER BY id"
            )
        )
        rowsBefore = [tuple(row) for row in before.all()]

    resp = await client.get(_REPORT_URL, headers=ADMIN)
    assert resp.status_code == 200, resp.text
    probes = _probesByKey(resp.json())

    queue = probes["document_queue"]
    assert queue["status"] == STATUS_ABNORMAL, "老排队任务 ⇒ 积压"
    assert "积压" in (queue["detail"] or "")

    background = probes["background_task"]
    assert background["status"] == STATUS_ABNORMAL, "过期租约 ⇒ 异常"
    assert "过期租约" in (background["detail"] or "")
    assert "活跃执行 2 个" in (background["detail"] or "")

    async with factory() as session:
        after = await session.execute(
            text(
                "SELECT id, state, attempt, lease_until FROM document_processing_job "
                "ORDER BY id"
            )
        )
        rowsAfter = [tuple(row) for row in after.all()]
    assert rowsAfter == rowsBefore, "监控**不得**重领任务或改租约"


# =============================================================================
# C04 · 备份与版本偏差
# =============================================================================


async def test_backup_without_record_is_unknown_not_normal(client) -> None:  # noqa: ANN001
    """没有备份记录 ⇒ unknown（有备份不等于恢复成功，更不等于正常）。"""
    factory = getSessionFactory()
    async with factory() as session:
        await session.execute(
            text("DELETE FROM system_config WHERE key LIKE 'OPS_BACKUP_%'")
        )
        await session.commit()
    resp = await client.get(_REPORT_URL, headers=ADMIN)
    probes = _probesByKey(resp.json())
    assert probes["backup"]["status"] == STATUS_UNKNOWN


async def test_backup_record_without_restore_drill_is_flagged(client) -> None:  # noqa: ANN001
    """有备份记录但无恢复演练 ⇒ 明说「无恢复演练记录」（不把有备份当恢复成功）。"""
    factory = getSessionFactory()
    now = datetime.now(UTC)
    async with factory() as session:
        await session.execute(
            text("DELETE FROM system_config WHERE key LIKE 'OPS_BACKUP_%'")
        )
        await session.execute(
            text(
                "INSERT INTO system_config (key, value, updated_time) "
                "VALUES ('OPS_BACKUP_LAST_SUCCESS_AT', :value, :now) "
                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, "
                "updated_time = EXCLUDED.updated_time"
            ),
            {"value": now.isoformat(), "now": now},
        )
        await session.commit()
    resp = await client.get(_REPORT_URL, headers=ADMIN)
    probes = _probesByKey(resp.json())
    backup = probes["backup"]
    assert backup["status"] == STATUS_NORMAL
    assert "无恢复演练记录" in (backup["detail"] or "")


async def test_expired_backup_is_abnormal_with_remediation(client) -> None:  # noqa: ANN001
    """过期备份 ⇒ 异常 + 处置建议。"""
    factory = getSessionFactory()
    stale = datetime.now(UTC) - timedelta(days=3)
    async with factory() as session:
        await session.execute(
            text("DELETE FROM system_config WHERE key LIKE 'OPS_BACKUP_%'")
        )
        await session.execute(
            text(
                "INSERT INTO system_config (key, value, updated_time) "
                "VALUES ('OPS_BACKUP_LAST_SUCCESS_AT', :value, :now) "
                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, "
                "updated_time = EXCLUDED.updated_time"
            ),
            {"value": stale.isoformat(), "now": stale},
        )
        await session.commit()
    resp = await client.get(_REPORT_URL, headers=ADMIN)
    probes = _probesByKey(resp.json())
    backup = probes["backup"]
    assert backup["status"] == STATUS_ABNORMAL
    assert "备份已过期" in (backup["detail"] or "")
    assert backup["remediation"]


async def test_migration_probe_reports_version(client) -> None:  # noqa: ANN001
    """迁移版本探针给出版本信息（真实库 ⇒ 与代码 head 一致）。"""
    resp = await client.get(_REPORT_URL, headers=ADMIN)
    probes = _probesByKey(resp.json())
    migration = probes["migration"]
    assert migration["status"] == STATUS_NORMAL, migration
    # ⚠️ **不硬编码迁移版本号**：本批新增迁移（ONT-08 0230 / GOV-01 0231）后，
    # 写死 "0229" 会让**任何**后续迁移都红 ⇒ 改为「探针报的版本 == 代码 head」。
    assert _codeHeadRevision() in (migration["detail"] or ""), migration


# =============================================================================
# 报告形状与最近成功时间
# =============================================================================


async def test_report_records_last_success_time(client) -> None:  # noqa: ANN001
    """报告带「最近成功时间」（正常探针 ⇒ 有；从未正常过 ⇒ 无）。"""
    await client.get(_REPORT_URL, headers=ADMIN)
    resp = await client.get(_REPORT_URL, headers=ADMIN)
    probes = _probesByKey(resp.json())
    normal = [p for p in probes.values() if p["status"] == STATUS_NORMAL]
    for probe in normal:
        assert probe["lastSuccessAt"] is not None, probe
    # 备份探针在本库没有任何记录 ⇒ 未知且**从未成功过** ⇒ 没有最近成功时间。
    assert probes["backup"]["status"] == STATUS_UNKNOWN
    assert probes["backup"]["lastSuccessAt"] is None


async def test_notification_gate_reports_zero_external_delivery(client) -> None:  # noqa: ANN001
    """未获准外发 ⇒ approvedChannels 为空、外发计数为 0。"""
    resp = await client.get(_REPORT_URL, headers=ADMIN)
    body = resp.json()
    assert body["notification"]["approvedChannels"] == []
    assert body["notification"]["externalDeliveryCount"] == 0


# =============================================================================
# V1.5.2 增量：停用名单 / 过期采样 / 版本偏差 / 恢复隔离 / 并发重复上报 / 停轮询
# =============================================================================


async def _insertSample(
    probeKey: str, status: str, *, minutesAgo: int, detail: str | None = None
) -> None:
    """向服务健康采样表追加一条记录（用于快照过期判定）。"""
    checkedAt = datetime.now(UTC) - timedelta(minutes=minutesAgo)
    async with getSessionFactory()() as session:
        await session.execute(
            text(
                "INSERT INTO service_health_probe_sample "
                "(probe_key, status, latency_ms, value, detail, checked_at) "
                "VALUES (:probeKey, :status, NULL, NULL, :detail, :checkedAt)"
            ),
            {"probeKey": probeKey, "status": status, "detail": detail, "checkedAt": checkedAt},
        )
        await session.commit()


async def _auditCounts() -> tuple[int, int]:
    """（采样行数, 告警周期行数）—— 审计与副作用对账用。"""
    async with getSessionFactory()() as session:
        samples = (
            await session.execute(text("SELECT count(*) FROM service_health_probe_sample"))
        ).scalar_one()
        episodes = (
            await session.execute(text("SELECT count(*) FROM service_health_alert_episode"))
        ).scalar_one()
    return int(samples), int(episodes)


async def _jobRows() -> list[tuple]:
    """后台任务队列表的逐字快照（监控不得改写）。"""
    async with getSessionFactory()() as session:
        result = await session.execute(
            text("SELECT id, state, attempt, lease_until FROM document_processing_job ORDER BY id")
        )
        return [tuple(row) for row in result.all()]


async def _episodesFor(client, probeKey: str) -> list[dict]:  # noqa: ANN001
    """按探针过滤告警周期列表。"""
    resp = await client.get(_ALERTS_URL, headers=ADMIN)
    assert resp.status_code == 200, resp.text
    return [e for e in resp.json() if e["probeKey"] == probeKey]


async def _stubLegacyStatusProbes(monkeypatch: pytest.MonkeyPatch) -> None:
    """旧健康端点的外部依赖替身（PG 仍走真实引擎）。"""

    async def _neo4j() -> ServiceStatus:
        return ServiceStatus(
            name="neo4j", status="up", latency_ms=1, endpoint="bolt://localhost:7687"
        )

    async def _milvus() -> ServiceStatus:
        return ServiceStatus(name="milvus", status="down", latency_ms=2, detail="milvus unreachable")

    async def _embedding() -> ServiceStatus:
        return ServiceStatus(name="embedding", status="not_configured", latency_ms=3)

    monkeypatch.setattr(serviceStatusModule, "_checkNeo4j", _neo4j)
    monkeypatch.setattr(serviceStatusModule, "_checkMilvus", _milvus)
    monkeypatch.setattr(serviceStatusModule, "_checkEmbedding", _embedding)


async def test_disabled_probes_env_marks_probes_disabled_without_probing(  # noqa: ANN001
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`OPS_HEALTH_DISABLED_PROBES` 对 required 与 optional 探针统一生效。"""
    monkeypatch.setenv("OPS_HEALTH_DISABLED_PROBES", "milvus,neo4j")
    for probe in PROBE_CATALOG:
        monkeypatch.setitem(probesModule.PROBE_IMPLS, probe.key, _okProbe())

    async def _mustNotRun(ctx):  # noqa: ANN001, ANN202
        raise AssertionError("被停用的探针不应被执行")

    monkeypatch.setitem(probesModule.PROBE_IMPLS, "milvus", _mustNotRun)
    monkeypatch.setitem(probesModule.PROBE_IMPLS, "neo4j", _mustNotRun)
    resp = await client.get(_REPORT_URL, headers=ADMIN)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    probes = _probesByKey(body)
    assert probes["milvus"]["status"] == STATUS_DISABLED
    assert probes["neo4j"]["status"] == STATUS_DISABLED
    assert "停用" in (probes["milvus"]["detail"] or "")
    assert body["siteStatus"] == STATUS_NORMAL, "required 探针停用不误判全站故障"


async def test_snapshot_marks_stale_unknown_and_keeps_not_configured_distinct(  # noqa: ANN001
    client,
) -> None:
    """历史探针过期 ⇒ unknown/陈旧；未配置（新鲜）保持 not_configured（C06/C09）。"""
    await _insertSample("postgresql", STATUS_NORMAL, minutesAgo=120, detail="pg ok")
    await _insertSample("neo4j", STATUS_NOT_CONFIGURED, minutesAgo=0, detail="未配置 NEO4J_URI")
    await _insertSample("llm", STATUS_NOT_CONFIGURED, minutesAgo=60, detail="未配置 LLM")
    resp = await client.get(f"{_REPORT_URL}?mode=snapshot", headers=ADMIN)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    probes = _probesByKey(body)
    assert probes["postgresql"]["status"] == STATUS_UNKNOWN
    assert probes["postgresql"]["isStale"] is True
    assert "过期" in (probes["postgresql"]["detail"] or "")
    assert probes["postgresql"]["sampleAgeSeconds"] > 300
    assert probes["llm"]["status"] == STATUS_UNKNOWN
    assert probes["llm"]["isStale"] is True
    assert probes["neo4j"]["status"] == STATUS_NOT_CONFIGURED
    assert probes["neo4j"]["isStale"] is False
    assert body["siteStatus"] == STATUS_UNKNOWN, "采样过期不得误报健康"

    # 新鲜正常采样 ⇒ 该探针恢复 normal；其他从未采样的 required 仍令全站未知
    await _insertSample("postgresql", STATUS_NORMAL, minutesAgo=0, detail="pg ok fresh")
    resp2 = await client.get(f"{_REPORT_URL}?mode=snapshot", headers=ADMIN)
    probes2 = _probesByKey(resp2.json())
    assert probes2["postgresql"]["status"] == STATUS_NORMAL
    assert probes2["postgresql"]["isStale"] is False
    assert resp2.json()["siteStatus"] == STATUS_UNKNOWN, "缺数据不当健康"


async def test_migration_version_drift_is_abnormal_with_remediation(  # noqa: ANN001
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """迁移版本与代码 head 偏差 ⇒ abnormal + 处置建议（C04）。"""
    monkeypatch.setattr(probesPlatformModule, "codeHeadRevision", lambda: "9999_future_head")
    resp = await client.get(_REPORT_URL, headers=ADMIN)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    migration = _probesByKey(body)["migration"]
    assert migration["status"] == STATUS_ABNORMAL
    assert "不一致" in (migration["detail"] or "")
    assert "9999_future_head" in (migration["detail"] or "")
    assert migration["remediation"]
    assert body["siteStatus"] == STATUS_ABNORMAL


async def test_recovery_closes_only_its_own_episode_and_does_not_repeat(  # noqa: ANN001
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """恢复只关闭对应探针的周期；重复正常上报不重复计恢复（C09/退出条件）。"""
    for probe in PROBE_CATALOG:
        monkeypatch.setitem(probesModule.PROBE_IMPLS, probe.key, _okProbe())
    monkeypatch.setitem(probesModule.PROBE_IMPLS, "milvus", _statusProbe(STATUS_ABNORMAL, "不可达"))
    monkeypatch.setitem(probesModule.PROBE_IMPLS, "backup", _statusProbe(STATUS_ABNORMAL, "备份过期"))
    assert (await client.get(_REPORT_URL, headers=ADMIN)).status_code == 200

    monkeypatch.setitem(probesModule.PROBE_IMPLS, "milvus", _statusProbe(STATUS_NORMAL, "恢复"))
    for _ in range(3):
        assert (await client.get(_REPORT_URL, headers=ADMIN)).status_code == 200

    resp = await client.get(_ALERTS_URL, headers=ADMIN)
    assert resp.status_code == 200, resp.text
    byKey = {episode["probeKey"]: episode for episode in resp.json()}
    assert set(byKey) == {"milvus", "backup"}
    assert byKey["milvus"]["isOpen"] is False
    assert byKey["milvus"]["recoveryCount"] == 1
    assert byKey["milvus"]["alertCount"] == 1
    assert byKey["backup"]["isOpen"] is True, "恢复不得关闭其他探针的周期"
    assert byKey["backup"]["recoveryCount"] == 0
    assert byKey["backup"]["alertCount"] == 1
    assert all(e["externalDeliveryCount"] == 0 for e in byKey.values())


async def test_concurrent_duplicate_reports_open_one_episode_and_one_recovery(  # noqa: ANN001
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """并发重复上报（多实例）⇒ 仍只有一个周期、一次告警、一次恢复。"""
    for probe in PROBE_CATALOG:
        monkeypatch.setitem(probesModule.PROBE_IMPLS, probe.key, _okProbe())
    monkeypatch.setitem(probesModule.PROBE_IMPLS, "milvus", _statusProbe(STATUS_ABNORMAL, "不可达"))
    firstWave = await asyncio.gather(
        client.get(_REPORT_URL, headers=ADMIN), client.get(_REPORT_URL, headers=ADMIN)
    )
    assert all(resp.status_code == 200 for resp in firstWave)

    monkeypatch.setitem(probesModule.PROBE_IMPLS, "milvus", _statusProbe(STATUS_NORMAL, "恢复"))
    secondWave = await asyncio.gather(
        client.get(_REPORT_URL, headers=ADMIN), client.get(_REPORT_URL, headers=ADMIN)
    )
    assert all(resp.status_code == 200 for resp in secondWave)

    episodes = await _episodesFor(client, "milvus")
    assert len(episodes) == 1, "重复上报不得开出多个周期"
    assert episodes[0]["alertCount"] == 1
    assert episodes[0]["recoveryCount"] == 1
    assert episodes[0]["isOpen"] is False
    assert episodes[0]["externalDeliveryCount"] == 0


async def test_stopping_live_polling_preserves_legacy_endpoint_queue_and_audit(  # noqa: ANN001
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """停新轮询后旧健康端点/任务队列/历史审计保留；恢复后正反例可重跑（C08）。"""
    await _seedJobs(client)
    await _stubLegacyStatusProbes(monkeypatch)
    for probe in PROBE_CATALOG:
        monkeypatch.setitem(probesModule.PROBE_IMPLS, probe.key, _okProbe())
    monkeypatch.setitem(probesModule.PROBE_IMPLS, "milvus", _statusProbe(STATUS_ABNORMAL, "不可达"))
    jobsBefore = await _jobRows()
    assert (await client.get(_REPORT_URL, headers=ADMIN)).status_code == 200
    auditAfterLive = await _auditCounts()
    assert auditAfterLive == (len(PROBE_CATALOG), 1)

    # 停新轮询：只取只读快照，不得新增采样或推进周期
    for _ in range(2):
        snapshot = await client.get(f"{_REPORT_URL}?mode=snapshot", headers=ADMIN)
        assert snapshot.status_code == 200
        assert snapshot.json()["mode"] == "snapshot"
    assert await _auditCounts() == auditAfterLive, "停轮询后不得新增审计写入"

    legacy = await client.get("/api/v1/system/status")
    assert legacy.status_code == 200
    legacyBody = legacy.json()
    assert "success" not in legacyBody
    assert {s["name"] for s in legacyBody["services"]} == {
        "postgresql", "neo4j", "milvus", "embedding",
    }
    assert await _jobRows() == jobsBefore, "监控不得改写任务队列"
    assert (await client.get(_REPORT_URL, headers=VIEWER)).status_code == 403
    assert (await client.get(f"{_REPORT_URL}?mode=snapshot", headers=VIEWER)).status_code == 403

    # 恢复后重跑关键正反例：恢复关闭周期，再次异常开新周期
    monkeypatch.setitem(probesModule.PROBE_IMPLS, "milvus", _statusProbe(STATUS_NORMAL, "恢复"))
    assert (await client.get(_REPORT_URL, headers=ADMIN)).status_code == 200
    episodes = await _episodesFor(client, "milvus")
    assert len(episodes) == 1
    assert episodes[0]["isOpen"] is False and episodes[0]["recoveryCount"] == 1

    monkeypatch.setitem(probesModule.PROBE_IMPLS, "milvus", _statusProbe(STATUS_ABNORMAL, "再次不可达"))
    assert (await client.get(_REPORT_URL, headers=ADMIN)).status_code == 200
    episodes = await _episodesFor(client, "milvus")
    assert len(episodes) == 2
    assert any(e["isOpen"] for e in episodes)
    assert await _jobRows() == jobsBefore
