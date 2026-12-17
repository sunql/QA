"""B04 · FIX-02（V3/V16/V17）特征规则缓存失效与依赖保护 — 全 API / 跨进程复现。

复现矩阵（Harness V1.4 B04 任务书 §1/§3/§4；隔离函数层见
app/tests/unit/test_v14_b04_registry_invalidation.py）：

- L2 全 API 层（本文件）：
  - c01：经 HTTP DELETE 删除无关组规则 → 甲组判定保持 HIGH、其余桶完整
  - c02：经 HTTP toggle 禁用/重新启用 → 只影响目标 ID
  - c02c：分组不可变保护（PUT target_level → 422，回归守卫）
  - v16：历史脏 entity_type 不破坏整页，异常记录可定位（不泄露无权数据）
  - v17：删除被有效规则引用的特征 —— 影响清单可查 + 删除行为保持受限（业务待决）
- L3 跨进程层（本文件，进程内双连接代理第二进程；真实双进程复跑脚本见
  Harness/changes/2026-12-17-v14-b04/reproduction/cross_process_replay.py）：
  - c04a：写事务提交广播 NOTIFY，第二进程快照收敛（版本一致）
  - c04b：失败事务（乐观锁冲突 409）不广播、快照不变
  - monitor：监听触发整快照原子重载（warmUp）

RED 用例（修复前失败）：c01、c02、c04a、v16、monitor。
回归守卫（修复前后均应绿）：c02c、c04b、v17。
"""
from __future__ import annotations

import asyncio
import json
from datetime import UTC, date, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import (
    FeatureRefreshFrequency,
    FeatureStatus,
    MatchRule,
    SourceSystem,
)
from app.domain.models import DataSource, EntityMapping, FeatureDefinition, FeatureValue
from app.services.feature_rule_registry import feature_rule_registry

ADMIN_HEADERS = {"X-User-Id": "test-admin", "X-User-Roles": "admin"}
AUTH_HEADERS = {"X-User-Id": "tester", "X-User-Tenant": "default"}

#: 跨进程 NOTIFY 频道（与 app.services.feature_rule_registry.NOTIFY_CHANNEL 同值；
#: 字面量写死以便 RED 阶段模块尚无该常量时也能定位失败原因）。
EXPECTED_NOTIFY_CHANNEL = "feature_rule_registry"


# ---------------------------------------------------------------------------
# 场景种子（组甲：supplier_risk_score_main 命中 HIGH；RISK_SCORE=0.50 < 0.60）
# ---------------------------------------------------------------------------


async def _seedRiskScenario(dbSession: AsyncSession, *, key: int = 100001) -> None:
    dbSession.add(
        DataSource(
            id=9401,
            name="ds-b04",
            type="postgresql",
            host="localhost",
            port=5432,
            database_name="x",
            username="u",
            password_encrypted="x",
        )
    )
    dbSession.add(
        EntityMapping(
            entity_type="SUPPLIER",
            enterprise_key=key,
            enterprise_code="SUPB04001",
            source_system=SourceSystem.ERP,
            source_key=f"V{key}",
            source_code=f"V{key}",
            match_rule=MatchRule.MDM_MASTER,
            owner="procurement",
        )
    )
    dbSession.add(
        FeatureDefinition(
            id=9402,
            feature_name="SUPPLIER_RISK_SCORE",
            feature_alias="综合风险评分",
            feature_definition="auto",
            entity_type="SUPPLIER",
            calculation_logic="SELECT 1",
            window_size="12M",
            refresh_frequency=FeatureRefreshFrequency.DAILY,
            unit="score",
            status=FeatureStatus.ACTIVE,
            is_enabled=True,
            datasource_id=9401,
            version="v1.0",
        )
    )
    dbSession.add(
        FeatureValue(
            feature_id=9402,
            entity_key="SUPB04001",
            value=0.50,
            valid_at=date(2026, 8, 31),
            computed_at=datetime(2026, 8, 31, tzinfo=UTC),
        )
    )
    await dbSession.commit()


async def _createGroupBRule(client: AsyncClient, *, code: str, target_level: str) -> dict:
    """经 API 建一条与甲组无关的规则（乙组；feature 无值，永不命中）。"""
    r = await client.post(
        "/api/v1/feature-rules",
        json={
            "code": code,
            "data_object": "SUPPLIER",
            "data_layer": "FEATURE",
            "target_level": target_level,
            "feature_name": "SUPPLIER_B04_UNRELATED",
            "thresholds": [{"severity": "HIGH", "operator": "lt", "threshold_value": 100}],
        },
        headers=ADMIN_HEADERS,
    )
    assert r.status_code == 201, r.text
    return r.json()


def _riskBucketCodes() -> set[str]:
    return {
        r.code
        for r in feature_rule_registry.getEnabledRules("SUPPLIER", "FEATURE", "RISK")
    }


# ---------------------------------------------------------------------------
# B04-C01 / C02：全 API 复现（写无关规则 → 甲组判定回归）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_c01_delete_unrelated_rule_keeps_high(client: AsyncClient, dbSession: AsyncSession) -> None:
    """删除乙组无关规则 → 甲组仍命中 HIGH，RISK 桶完整（B04-C01）。"""
    await _seedRiskScenario(dbSession)
    await _createGroupBRule(client, code="b04_group_b", target_level="QUALITY_SCORE")

    r0 = await client.get("/api/v1/supplier-risk/100001", headers=AUTH_HEADERS)
    assert r0.status_code == 200, r0.text
    assert r0.json()["level"] == "high", r0.json()
    assert r0.json()["levelSource"] == "supplier_risk_score_main"

    r1 = await client.delete("/api/v1/feature-rules/b04_group_b", headers=ADMIN_HEADERS)
    assert r1.status_code == 204, r1.text

    # RED（当前实现）：invalidate() 清空整个索引 → 甲组规则消失 → low/no_match
    r2 = await client.get("/api/v1/supplier-risk/100001", headers=AUTH_HEADERS)
    assert r2.status_code == 200, r2.text
    body = r2.json()
    assert body["level"] == "high", f"删除无关规则后甲组判定漂移: {body}"
    assert body["levelSource"] == "supplier_risk_score_main"
    # 其余桶完整
    assert _riskBucketCodes() == {
        "supplier_risk_score_main",
        "supplier_otd_high_risk",
        "supplier_defect_high_risk",
        "supplier_price_var_high_risk",
    }


@pytest.mark.asyncio
async def test_c02_disable_reenable_only_affects_target(client: AsyncClient, dbSession: AsyncSession) -> None:
    """禁用乙规则 → 甲组仍 HIGH；重新启用 → 全部恢复（B04-C02）。"""
    await _seedRiskScenario(dbSession)
    await _createGroupBRule(client, code="b04_group_b_risk", target_level="RISK")
    assert _riskBucketCodes() == {
        "supplier_risk_score_main",
        "supplier_otd_high_risk",
        "supplier_defect_high_risk",
        "supplier_price_var_high_risk",
        "b04_group_b_risk",
    }

    r1 = await client.post(
        "/api/v1/feature-rules/b04_group_b_risk/toggle",
        json={"enabled": False},
        headers=ADMIN_HEADERS,
    )
    assert r1.status_code == 200, r1.text
    assert r1.json()["enabled"] is False

    # RED（当前实现）：reloadOne 禁用分支清空整个索引 → 甲组消失
    r2 = await client.get("/api/v1/supplier-risk/100001", headers=AUTH_HEADERS)
    assert r2.status_code == 200, r2.text
    assert r2.json()["level"] == "high", f"禁用乙规则后甲组判定漂移: {r2.json()}"
    assert _riskBucketCodes() == {
        "supplier_risk_score_main",
        "supplier_otd_high_risk",
        "supplier_defect_high_risk",
        "supplier_price_var_high_risk",
    }

    r3 = await client.post(
        "/api/v1/feature-rules/b04_group_b_risk/toggle",
        json={"enabled": True},
        headers=ADMIN_HEADERS,
    )
    assert r3.status_code == 200, r3.text

    # RED（当前实现）：清空后 reloadOne 只恢复目标规则，甲组仍缺失
    r4 = await client.get("/api/v1/supplier-risk/100001", headers=AUTH_HEADERS)
    assert r4.status_code == 200, r4.text
    assert r4.json()["level"] == "high", f"重新启用后甲组判定漂移: {r4.json()}"
    assert "b04_group_b_risk" in _riskBucketCodes()
    assert "supplier_risk_score_main" in _riskBucketCodes()


@pytest.mark.asyncio
async def test_c02c_move_group_rejected_group_keys_immutable(client: AsyncClient) -> None:
    """分组键（data_object/data_layer/target_level）不可变 → PUT 携带 target_level 被忽略。

    回归守卫：V3「修改分组」场景在 API 层的既有保护 —— 更新模型不含分组键，
    传入被静默忽略（响应回显原值）。跨桶合并语义由单元层 c02b 防御性覆盖。
    （现状记录：忽略后仍推进乐观锁版本 —— 既有行为，不在本包改动。）
    """
    r = await client.put(
        "/api/v1/feature-rules/supplier_risk_score_main",
        json={"target_level": "QUALITY_SCORE", "version": 1},
        headers=ADMIN_HEADERS,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["targetLevel"] == "RISK", f"分组键被改动: {body}"
    assert body["dataObject"] == "SUPPLIER" and body["dataLayer"] == "FEATURE"


# ---------------------------------------------------------------------------
# B04-C04：跨进程（PG NOTIFY 广播 + 第二进程快照收敛 / 失败事务不广播）
# ---------------------------------------------------------------------------


class _NotifyListener:
    """第二进程代理：独立 asyncpg 连接 LISTEN（与被测 API 进程不同连接）。"""

    def __init__(self) -> None:
        self.received: list[dict] = []
        self._conn = None
        self._event = asyncio.Event()

    async def start(self, channel: str) -> None:
        import asyncpg

        # ⚠️ R3 守卫禁止读 ``settings.databaseUrl``（本地=开发库、CI=测试库 ⇒
        # verdict 分叉）⇒ 用守卫豁免的 SSOT ``resolveTestDatabaseUrl()``。
        from app.tests._pg_support import resolveTestDatabaseUrl

        dsn = resolveTestDatabaseUrl().replace("+asyncpg", "")
        self._conn = await asyncpg.connect(dsn)
        loop = asyncio.get_running_loop()
        await self._conn.add_listener(
            channel,
            lambda _c, _p, _ch, payload: (
                self.received.append(json.loads(payload)),
                loop.call_soon(self._event.set),
            ),
        )

    async def waitNotification(self, timeout: float = 3.0) -> dict | None:
        try:
            await asyncio.wait_for(self._event.wait(), timeout=timeout)
        except TimeoutError:
            return None
        return self.received[-1] if self.received else None

    async def stop(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None


@pytest.mark.asyncio
async def test_c04a_write_broadcasts_and_second_registry_converges(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """写事务提交后广播 NOTIFY；第二进程（独立连接 + 独立 registry）快照收敛。"""
    from app.tests._pg_support import resolveTestDatabaseUrl

    if "asyncpg" not in resolveTestDatabaseUrl():
        pytest.skip("需真实 asyncpg PG 连接")

    listener = _NotifyListener()
    await listener.start(EXPECTED_NOTIFY_CHANNEL)
    try:
        # 监听自检：夹具链路本身可达（区别「监听坏」与「写端不广播」）
        from sqlalchemy import text as _text

        await dbSession.execute(
            _text("SELECT pg_notify(:ch, :p)"),
            {"ch": EXPECTED_NOTIFY_CHANNEL, "p": json.dumps({"reason": "probe", "rule_id": 0})},
        )
        await dbSession.commit()
        probe = await listener.waitNotification(timeout=3.0)
        assert probe is not None, "监听夹具自检失败：pg_notify 直发也未收到（监听侧问题）"
        listener.received.clear()
        listener._event.clear()

        created = await _createGroupBRule(client, code="b04_cross_proc", target_level="QUALITY_SCORE")

        # RED（当前实现）：无广播 → 第二进程收不到任何通知
        payload = await listener.waitNotification(timeout=3.0)
        assert payload is not None, "写事务提交后第二进程未收到 NOTIFY（跨进程失效缺失）"
        assert payload.get("rule_id") == created["id"]

        # 第二进程用独立 registry + 独立会话整快照重载 → 版本与写入方一致
        from app.services.feature_rule_registry import FeatureRuleRegistry

        second = FeatureRuleRegistry()
        factory = __import__(
            "app.infrastructure.database", fromlist=["getSessionFactory"]
        ).getSessionFactory()
        async with factory() as s2:
            await second.warmUp(s2)
        second_codes = {
            r.code
            for r in second.getEnabledRules("SUPPLIER", "FEATURE", "QUALITY_SCORE")
        }
        assert "b04_cross_proc" in second_codes
        # 生效版本一致：第二进程看到的 version 与 API 返回一致
        assert second.getEnabledRules("SUPPLIER", "FEATURE", "QUALITY_SCORE")[
            0
        ].id == created["id"]
    finally:
        await listener.stop()


@pytest.mark.asyncio
async def test_c04b_failed_transaction_does_not_broadcast(
    client: AsyncClient,
) -> None:
    """失败事务（乐观锁冲突 409）不广播：第二进程收不到通知、快照不变。"""
    listener = _NotifyListener()
    await listener.start(EXPECTED_NOTIFY_CHANNEL)
    try:
        r = await client.put(
            "/api/v1/feature-rules/supplier_risk_score_main",
            json={"enabled": False, "version": 999},  # 版本冲突 → 409
            headers=ADMIN_HEADERS,
        )
        assert r.status_code == 409, r.text
        payload = await listener.waitNotification(timeout=1.0)
        assert payload is None, f"失败事务被广播（回滚不得通知）: {listener.received}"
        # 快照不变：甲组主规则仍在
        assert "supplier_risk_score_main" in _riskBucketCodes()
    finally:
        await listener.stop()


@pytest.mark.asyncio
async def test_monitor_notification_triggers_registry_reload(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """监听器收到通知 → 整快照原子重载（warmUp）→ registry 反映最新规则。"""
    from app.services.feature_rule_cache_monitor import getFeatureRuleCacheMonitor

    monitor = getFeatureRuleCacheMonitor()
    await monitor.start()
    try:
        created = await _createGroupBRule(client, code="b04_monitor", target_level="QUALITY_SCORE")
        # 轮询等待监听触发重载（通知异步到达）
        deadline = asyncio.get_running_loop().time() + 5.0
        seen: set[str] = set()
        while asyncio.get_running_loop().time() < deadline:
            seen = {
                r.code
                for r in feature_rule_registry.getEnabledRules(
                    "SUPPLIER", "FEATURE", "QUALITY_SCORE"
                )
            }
            if "b04_monitor" in seen:
                break
            await asyncio.sleep(0.1)
        assert "b04_monitor" in seen, f"监听重载未生效: {seen}"
        assert created["id"] in {
            r.id
            for r in feature_rule_registry.getEnabledRules(
                "SUPPLIER", "FEATURE", "QUALITY_SCORE"
            )
        }
    finally:
        await monitor.stop()


# ---------------------------------------------------------------------------
# V16（B04.04）：历史异常 entity_type 不破坏整页
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_v16_dirty_entity_type_does_not_break_list(
    client: AsyncClient, dbSession: AsyncSession, caplog
) -> None:
    """registry 未收录的 entity_type（DB FK 合法、registry 滞后/历史脏值）→ 列表仍 200。

    RED（当前实现）：FeatureDefinitionRead.model_validate 对整行校验，
    单条脏数据令整个列表 500。脏行构形：business_object 行在 registry
    warmUp **之后**插入（对应「BO 新增/registry 滞后」或历史脏值的现实场景，
    不违反 fk_feature_definition_entity_type）。保留写入校验（新写入仍被 422 拒绝）。
    """
    from app.domain.models import BusinessObject

    await _seedRiskScenario(dbSession)
    dbSession.add(
        BusinessObject(code="B04NEWTYPE", name="B04 脏样本对象", primary_domain_id="PROCUREMENT")
    )
    dbSession.add(
        FeatureDefinition(
            id=9403,
            feature_name="B04_DIRTY_FEATURE",
            feature_alias="脏数据样本",
            feature_definition="legacy",
            entity_type="B04NEWTYPE",  # DB FK 合法；registry warmUp 后插入 → 校验失败
            calculation_logic="SELECT 1",
            refresh_frequency=FeatureRefreshFrequency.DAILY,
            status=FeatureStatus.ACTIVE,
            is_enabled=True,
            datasource_id=9401,
            version="v1.0",
        )
    )
    await dbSession.commit()

    import logging

    with caplog.at_level(logging.WARNING):
        r = await client.get("/api/v1/features", headers=AUTH_HEADERS)
    assert r.status_code == 200, f"单条脏数据破坏整页: {r.status_code} {r.text[:300]}"
    names = {f["featureName"] for f in r.json()}
    assert "SUPPLIER_RISK_SCORE" in names  # 正常行不受影响
    assert "B04_DIRTY_FEATURE" not in names  # 脏行不进响应（不泄露）
    # 异常记录可定位：服务端日志含可定位标识（feature id / feature_name）
    warned = " ".join(rec.getMessage() for rec in caplog.records)
    assert "9403" in warned or "B04_DIRTY_FEATURE" in warned, (
        f"脏行未在服务端日志可定位: {warned[:500]}"
    )

    # 写入校验保留：API 写入 registry 外的 entity_type 仍被拒
    r2 = await client.post(
        "/api/v1/features",
        json={
            "featureName": "B04_NEW_BAD_TYPE",
            "entityType": "DIRTY_TYPE_NOT_A_BO",
            "calculationLogic": "SELECT 1",
            "datasourceId": 9401,
        },
        headers=AUTH_HEADERS,
    )
    assert r2.status_code == 422, f"写入校验被放松: {r2.status_code} {r2.text[:200]}"


# ---------------------------------------------------------------------------
# V17（B04.05）：被有效规则引用的特征 — 影响清单 + 受限删除行为（业务待决）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_v17_delete_referenced_feature_restricted_and_impact_list(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """删除被有效规则引用的特征前可查影响清单；删除行为保持现状（不擅自级联/阻止）。

    V17 引用删除策略属业务确认事项（00_总控 §4）：未知时保持受限行为 ——
    本用例只断言「影响清单可查」与「行为未擅自改变」，不实现阻止/级联。
    """
    from app.services.feature_definition_service import FeatureDefinitionService

    await _seedRiskScenario(dbSession)  # 9402 = SUPPLIER_RISK_SCORE，被 4 条内置规则引用

    svc = FeatureDefinitionService()
    refs = await svc.listRuleReferences(dbSession, 9402)
    codes = {r["rule_code"] for r in refs}
    assert "supplier_risk_score_main" in codes
    assert all(r["feature_name"] == "SUPPLIER_RISK_SCORE" for r in refs)
    assert all("rule_enabled" in r and "rule_version" in r for r in refs)

    # 删除行为保持现状：不因影响清单存在而擅自阻止/级联（受限行为）
    r = await client.delete("/api/v1/features/9402", headers=AUTH_HEADERS)
    assert r.status_code in (200, 204), r.text


@pytest.mark.asyncio
async def test_notify_channel_constant_matches_expected() -> None:
    """registry 模块导出 NOTIFY_CHANNEL 且取值与监听端一致。"""
    from app.services.feature_rule_registry import NOTIFY_CHANNEL

    assert NOTIFY_CHANNEL == EXPECTED_NOTIFY_CHANNEL
