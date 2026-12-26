"""OPS-02 · 服务健康 / 容量 / 恢复监控的单测（V1.5.1 D 线）。

覆盖验收矩阵的**纯逻辑**部分：

- C01 五态可区分 + 可选组件停用不误判全站故障；
- C02 单项探针阻断 ⇒ 仅目标降级、其余仍更新；
- C05 连续三次异常后恢复两次 ⇒ 一个故障周期 + 一次恢复 + 未批准外发为零；
- C06 / C09 采样过期 ⇒ 未知/陈旧，**不显示正常**；缺数据不当恢复；
- 告警正文无密码 / 连接串 / 敏感正文；恢复通知不重复。

⚠️ 本文件**不连数据库**：只测纯函数与探针运行器（探针实现用替身）。
真实 PG 链路的断言在 ``app/tests/integration/test_v15_ops_02_health_api.py``。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.services.ops_health import episodes as episodesModule
from app.services.ops_health import notifications as notificationsModule
from app.services.ops_health import probes as probesModule
from app.services.ops_health import sanitize
from app.services.ops_health.catalog import (
    ADVISORY_SOURCE,
    OPTIONAL_PROBE_KEYS,
    PROBE_BY_KEY,
    PROBE_CATALOG,
    REQUIRED_PROBE_KEYS,
)
from app.services.ops_health.episodes import applyStatus
from app.services.ops_health.outcome import ProbeContext, ProbeOutcome
from app.services.ops_health.probes import runProbes
from app.services.ops_health.vocabulary import (
    HEALTH_STATUSES,
    STATUS_ABNORMAL,
    STATUS_DISABLED,
    STATUS_NORMAL,
    STATUS_NOT_CONFIGURED,
    STATUS_UNKNOWN,
    degradedOptionalKeys,
    rollUpSiteStatus,
)

# =============================================================================
# C01 · 五态词汇表
# =============================================================================


def test_health_statuses_are_exactly_five() -> None:
    """五态齐备且顺序固定。"""
    assert HEALTH_STATUSES == (
        "normal",
        "abnormal",
        "unknown",
        "not_configured",
        "disabled",
    )


def test_site_rollup_unknown_never_becomes_normal() -> None:
    """required 探针出现 unknown ⇒ 全站 unknown（**不显示正常**）。"""
    status = rollUpSiteStatus(
        statuses=[("postgresql", STATUS_NORMAL), ("milvus", STATUS_UNKNOWN)],
        required=REQUIRED_PROBE_KEYS,
    )
    assert status == STATUS_UNKNOWN


def test_site_rollup_abnormal_wins_over_unknown() -> None:
    """abnormal 优先于 unknown。"""
    status = rollUpSiteStatus(
        statuses=[("postgresql", STATUS_ABNORMAL), ("milvus", STATUS_UNKNOWN)],
        required=REQUIRED_PROBE_KEYS,
    )
    assert status == STATUS_ABNORMAL


def test_site_rollup_ignores_disabled_optional_component() -> None:
    """可选组件停用 ⇒ 不误判全站故障（C01）。"""
    status = rollUpSiteStatus(
        statuses=[
            ("postgresql", STATUS_NORMAL),
            ("neo4j", STATUS_DISABLED),
            ("backup", STATUS_NOT_CONFIGURED),
        ],
        required=REQUIRED_PROBE_KEYS,
    )
    assert status == STATUS_NORMAL


def test_degraded_optional_lists_abnormal_optional_only() -> None:
    """可选组件异常要被看见，但不进全站判定。"""
    degraded = degradedOptionalKeys(
        statuses=[
            ("postgresql", STATUS_NORMAL),
            ("neo4j", STATUS_ABNORMAL),
            ("llm", STATUS_ABNORMAL),
        ],
        required=REQUIRED_PROBE_KEYS,
    )
    assert degraded == ["llm", "neo4j"]


def test_site_rollup_without_required_probe_is_unknown() -> None:
    """没有 required 探针 ⇒ unknown（不猜）。"""
    assert rollUpSiteStatus(statuses=[], required=REQUIRED_PROBE_KEYS) == STATUS_UNKNOWN


# =============================================================================
# 探针清单登记完整性（T02）
# =============================================================================


def test_catalog_covers_required_scope() -> None:
    """探针清单覆盖任务书「建设顺序」列出的组件。"""
    expected = {
        "postgresql",
        "milvus",
        "minio",
        "neo4j",
        "external_datasource",
        "llm",
        "embedding",
        "document_queue",
        "index_latency",
        "background_task",
        "backup",
        "migration",
        "service_version",
    }
    assert set(PROBE_BY_KEY) == expected


def test_every_probe_registers_source_remediation_and_owner() -> None:
    """每项探针都要有来源、处置建议与责任人。"""
    for probe in PROBE_CATALOG:
        assert probe.thresholdSource == ADVISORY_SOURCE, probe.key
        assert probe.remediation.strip(), probe.key
        assert probe.owner.strip(), probe.key
        assert probe.timeoutSeconds > 0, probe.key
        assert probe.staleAfterSeconds > 0, probe.key


def test_required_and_optional_partition_is_disjoint() -> None:
    """required / optional 两集合不相交且并集为全集。"""
    assert not set(REQUIRED_PROBE_KEYS) & set(OPTIONAL_PROBE_KEYS)
    assert set(REQUIRED_PROBE_KEYS) | set(OPTIONAL_PROBE_KEYS) == set(PROBE_BY_KEY)


def test_threshold_source_is_not_presented_as_confirmed() -> None:
    """阈值来源必须标成「建议值（待确认）」，不得冒充已确认。"""
    for probe in PROBE_CATALOG:
        assert "待确认" in probe.thresholdSource, probe.key
        assert "已确认" not in probe.thresholdSource, probe.key


def test_advisory_threshold_values_match_thresholds_deliverable() -> None:
    """阈值数值与 `deliverables/thresholds.md` 逐项一致（签署前不得静默漂移）。"""
    assert PROBE_BY_KEY["document_queue"].threshold == 900.0
    assert PROBE_BY_KEY["index_latency"].threshold == 60000.0
    assert PROBE_BY_KEY["background_task"].threshold == 0.0
    assert PROBE_BY_KEY["backup"].threshold == 86400.0
    for key in (
        "postgresql",
        "milvus",
        "minio",
        "neo4j",
        "external_datasource",
        "llm",
        "embedding",
        "migration",
        "service_version",
    ):
        assert PROBE_BY_KEY[key].threshold is None, key


# =============================================================================
# C05 · 故障周期去重与恢复通知
# =============================================================================


def test_three_abnormal_then_two_normal_is_one_episode_and_one_recovery() -> None:
    """连续三次异常后恢复两次 ⇒ 一个故障周期 + 一次恢复。"""
    now = datetime.now(UTC)
    state = None
    alerts = 0
    recoveries = 0
    for _ in range(3):
        transition = applyStatus(
            state, probeKey="milvus", status=STATUS_ABNORMAL, detail="down", now=now
        )
        state = transition.state
        alerts += int(transition.shouldNotifyAlert)
        recoveries += int(transition.shouldNotifyRecovery)
    assert alerts == 1, "周期内只告警一次"
    assert state is not None and state.isOpen
    assert state.alertCount == 1

    for _ in range(2):
        transition = applyStatus(
            state, probeKey="milvus", status=STATUS_NORMAL, detail="up", now=now
        )
        state = transition.state
        alerts += int(transition.shouldNotifyAlert)
        recoveries += int(transition.shouldNotifyRecovery)
    assert recoveries == 1, "恢复只通知一次"
    assert state is not None and not state.isOpen
    assert state.recoveryCount == 1


def test_new_abnormal_after_recovery_opens_new_episode() -> None:
    """恢复后再次异常 ⇒ 新周期（episode_no + 1）并再次告警一次。"""
    now = datetime.now(UTC)
    first = applyStatus(
        None, probeKey="milvus", status=STATUS_ABNORMAL, detail="down", now=now
    )
    assert first.shouldNotifyAlert
    recovered = applyStatus(
        first.state, probeKey="milvus", status=STATUS_NORMAL, detail="up", now=now
    )
    assert recovered.shouldNotifyRecovery
    again = applyStatus(
        recovered.state, probeKey="milvus", status=STATUS_ABNORMAL, detail="down", now=now
    )
    assert again.shouldNotifyAlert
    assert again.state.episodeNo == 2
    assert again.state.isOpen


def test_unknown_does_not_close_episode() -> None:
    """缺数据（unknown）**不当恢复**（C09）。"""
    now = datetime.now(UTC)
    opened = applyStatus(
        None, probeKey="milvus", status=STATUS_ABNORMAL, detail="down", now=now
    )
    degraded = applyStatus(
        opened.state, probeKey="milvus", status=STATUS_UNKNOWN, detail="无采样", now=now
    )
    assert degraded.state.isOpen, "unknown 不得关闭周期"
    assert not degraded.shouldNotifyRecovery


def test_not_configured_does_not_close_episode() -> None:
    """未配置同样不关闭周期。"""
    now = datetime.now(UTC)
    opened = applyStatus(
        None, probeKey="milvus", status=STATUS_ABNORMAL, detail="down", now=now
    )
    degraded = applyStatus(
        opened.state,
        probeKey="milvus",
        status=STATUS_NOT_CONFIGURED,
        detail="未配置",
        now=now,
    )
    assert degraded.state.isOpen
    assert not degraded.shouldNotifyRecovery


def test_disabled_does_not_close_episode() -> None:
    """停用同样不关闭周期。"""
    now = datetime.now(UTC)
    opened = applyStatus(
        None, probeKey="milvus", status=STATUS_ABNORMAL, detail="down", now=now
    )
    degraded = applyStatus(
        opened.state, probeKey="milvus", status=STATUS_DISABLED, detail="停用", now=now
    )
    assert degraded.state.isOpen
    assert not degraded.shouldNotifyRecovery


# =============================================================================
# 外发闸门与告警正文脱敏
# =============================================================================


def test_no_external_channel_is_approved(monkeypatch: pytest.MonkeyPatch) -> None:
    """未获准外发 ⇒ 允许名单为空（结构上为零）。"""
    monkeypatch.setenv(notificationsModule.CHANNELS_ENV_NAME, "email,sms,dingtalk")
    assert notificationsModule.approvedChannelNames() == ()
    outcome = notificationsModule.dispatch(
        event="alert", probeKey="milvus", status=STATUS_ABNORMAL, detail="x", threshold=None
    )
    assert outcome.deliveredChannels == ()
    assert outcome.externalDeliveryCount == 0


def test_external_channel_names_are_empty() -> None:
    """已实现的外发通道名清单为空（未获准 ⇒ 不实现）。"""
    assert notificationsModule.EXTERNAL_CHANNEL_NAMES == ()


def test_alert_payload_has_no_secret_or_connection_string() -> None:
    """告警正文不含密码 / 连接串 / Bearer 令牌。"""
    outcome = notificationsModule.dispatch(
        event="alert",
        probeKey="postgresql",
        status=STATUS_ABNORMAL,
        detail=(
            "connect failed postgresql://qa_user:hunter2@10.0.0.5:5432/qa "
            "password=hunter2 Authorization: Bearer sk-abcdef123456"
        ),
        threshold="900 秒",
    )
    payload = outcome.payload
    assert "hunter2" not in payload
    assert "sk-abcdef123456" not in payload
    assert not sanitize.containsSecretLike(payload), payload


def test_sanitize_endpoint_strips_userinfo_and_query() -> None:
    """端点脱敏：剥 userinfo 与查询串。"""
    assert sanitize.sanitizeEndpoint("http://user:pass@host:19530/v1") == "http://host:19530/v1"
    assert sanitize.sanitizeEndpoint("user:pass@host:19530") == "host:19530"
    assert sanitize.sanitizeEndpoint("http://host:11434/v1?api_key=secret#frag") == "http://host:11434/v1"


def test_sanitize_text_masks_key_value_pairs() -> None:
    """key=value 形态的密钥被替换。"""
    masked = sanitize.sanitizeText("password=abc123 token=zzz")
    assert "abc123" not in masked
    assert "zzz" not in masked


def test_sanitize_text_masks_connection_string() -> None:
    """连接串整体作废。"""
    masked = sanitize.sanitizeText("dsn=postgresql://u:p@h:5432/db")
    assert "u:p@h" not in masked


def test_summarize_truncates_long_text() -> None:
    """超长正文只留摘要。"""
    summary = sanitize.summarize("x" * 500, maxLength=32)
    assert len(summary) <= 33


# =============================================================================
# C02 · 探针运行器：单项失败不拖垮整体
# =============================================================================


@pytest.fixture()
def _restoreImpls() -> object:
    original = dict(probesModule.PROBE_IMPLS)
    yield
    probesModule.PROBE_IMPLS.clear()
    probesModule.PROBE_IMPLS.update(original)


async def test_blocked_probe_only_degrades_itself(
    monkeypatch: pytest.MonkeyPatch, _restoreImpls: object
) -> None:
    """隔离环境阻断单项探针 ⇒ 仅目标降级，其他组件仍更新（C02）。"""
    monkeypatch.setitem(
        probesModule.PROBE_IMPLS,
        "milvus",
        _raisingProbe("milvus is unreachable"),
    )
    monkeypatch.setitem(
        probesModule.PROBE_IMPLS, "postgresql", _okProbe("pg ok")
    )
    ctx = ProbeContext(now=datetime.now(UTC))
    outcomes = await runProbes(ctx, [PROBE_BY_KEY["milvus"], PROBE_BY_KEY["postgresql"]])
    assert outcomes["milvus"].status == STATUS_ABNORMAL
    assert outcomes["postgresql"].status == STATUS_NORMAL


async def test_probe_timeout_is_abnormal_not_unknown(
    monkeypatch: pytest.MonkeyPatch, _restoreImpls: object
) -> None:
    """探针超时 ⇒ 异常（超时是已知的失败，不是未知）。"""
    monkeypatch.setitem(probesModule.PROBE_IMPLS, "minio", _slowProbe())
    definition = PROBE_BY_KEY["minio"]
    original = definition.timeoutSeconds
    object.__setattr__(definition, "timeoutSeconds", 0.05)
    try:
        outcomes = await runProbes(ProbeContext(now=datetime.now(UTC)), [definition])
    finally:
        object.__setattr__(definition, "timeoutSeconds", original)
    assert outcomes["minio"].status == STATUS_ABNORMAL
    assert outcomes["minio"].detail == "探测超时"


def _okProbe(detail: str):
    async def _probe(ctx: ProbeContext) -> ProbeOutcome:
        return ProbeOutcome.normal(detail)

    return _probe


def _raisingProbe(detail: str):
    async def _probe(ctx: ProbeContext) -> ProbeOutcome:
        raise RuntimeError(detail)

    return _probe


def _slowProbe():
    import asyncio

    async def _probe(ctx: ProbeContext) -> ProbeOutcome:
        await asyncio.sleep(5)
        return ProbeOutcome.normal("never")

    return _probe


# =============================================================================
# C06 / C09 · 采样过期 ⇒ 未知（陈旧），不显示正常
# =============================================================================


def test_snapshot_marks_stale_sample_as_unknown() -> None:
    """超过 staleAfterSeconds 的采样 ⇒ unknown（不继续显示实时正常）。"""
    from app.services.ops_health.service import OpsHealthService

    service = OpsHealthService(sessionFactory=None)  # type: ignore[arg-type]
    now = datetime.now(UTC)
    outcomes = {
        "postgresql": ProbeOutcome(status=STATUS_NORMAL),
        "milvus": ProbeOutcome(status=STATUS_UNKNOWN, detail="采样已过期（无法判定，不显示正常）"),
    }
    report = service._buildReport(
        mode="snapshot",
        generatedAt=now,
        outcomes=outcomes,
        safeDetails={"postgresql": "pg ok", "milvus": "采样已过期（无法判定，不显示正常）"},
        lastSuccess={"postgresql": now - timedelta(hours=5)},
        episodes=[],
        sampleAges={"postgresql": 10, "milvus": 99999},
        staleKeys=frozenset({"milvus"}),
    )
    milvus = next(p for p in report["probes"] if p["key"] == "milvus")
    assert milvus["status"] == STATUS_UNKNOWN
    assert milvus["is_stale"] is True
    assert milvus["last_success_at"] is None, "从未正常过 ⇒ 没有最近成功时间"


def test_episode_module_has_no_external_side_effects() -> None:
    """周期模块是纯逻辑：无 IO、无外发（结构断言）。"""
    from pathlib import Path

    text = Path(episodesModule.__file__).read_text(encoding="utf-8")
    assert "import requests" not in text
    assert "httpx" not in text


# =============================================================================
# V1.5.2 增量 · 停用对所有探针生效（OPS_HEALTH_DISABLED_PROBES）
# =============================================================================


async def test_all_probes_honor_disabled_env(
    monkeypatch: pytest.MonkeyPatch, _restoreImpls: object
) -> None:
    """OPS_HEALTH_DISABLED_PROBES 对清单里的**每一项**探针生效（不只依赖类）。

    回归点：运行器此前只让 4 个依赖类探针自行检查 ``ctx.disabledProbes``
    ⇒ ``OPS_HEALTH_DISABLED_PROBES=milvus`` 实际拦不住 Milvus 探针。
    """
    called: list[str] = []

    def _record(key: str):
        async def _probe(ctx: ProbeContext) -> ProbeOutcome:
            called.append(key)
            return ProbeOutcome.normal("should not run")

        return _probe

    for probe in PROBE_CATALOG:
        monkeypatch.setitem(probesModule.PROBE_IMPLS, probe.key, _record(probe.key))

    ctx = ProbeContext(
        now=datetime.now(UTC),
        disabledProbes=frozenset(probe.key for probe in PROBE_CATALOG),
    )
    outcomes = await runProbes(ctx)

    assert all(outcome.status == STATUS_DISABLED for outcome in outcomes.values())
    assert called == [], "被停用的探针不得实际执行"


def test_disabled_probe_keys_parses_env_and_ignores_unknown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """停用名单解析：去空白、忽略未知键。"""
    monkeypatch.setenv(
        probesModule.DISABLED_PROBES_ENV_NAME, "milvus, neo4j , not-a-probe"
    )
    assert probesModule.disabledProbeKeys() == frozenset({"milvus", "neo4j"})


# =============================================================================
# C01 · 真实 Neo4j 探针：未配置 / 停用 / 异常可区分
# =============================================================================


async def test_neo4j_probe_distinguishes_not_configured_disabled_and_abnormal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """真实探针实现上三种状态互不等同（不只靠替身）。"""
    from types import SimpleNamespace

    from app.services.ops_health import probes_dependency as dependencyModule

    monkeypatch.setattr(
        dependencyModule, "getSettings", lambda: SimpleNamespace(neo4jUri="")
    )
    unconfigured = await dependencyModule.probeNeo4j(ProbeContext())
    assert unconfigured.status == STATUS_NOT_CONFIGURED

    monkeypatch.setattr(
        dependencyModule,
        "getSettings",
        lambda: SimpleNamespace(neo4jUri="bolt://neo4j-test:7687"),
    )
    disabled = await dependencyModule.probeNeo4j(
        ProbeContext(disabledProbes=frozenset({"neo4j"}))
    )
    assert disabled.status == STATUS_DISABLED
    assert disabled.status != unconfigured.status

    def _failingPing() -> None:
        raise RuntimeError("neo4j unreachable")

    monkeypatch.setattr(dependencyModule, "_pingNeo4j", _failingPing)
    abnormal = await dependencyModule.probeNeo4j(ProbeContext())
    assert abnormal.status == STATUS_ABNORMAL
    assert abnormal.status not in {unconfigured.status, disabled.status}
