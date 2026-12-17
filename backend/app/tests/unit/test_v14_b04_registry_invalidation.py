"""B04 · FIX-02 · V3：FeatureRuleRegistry 失效语义（单元层复现与回归）。

复现矩阵（Harness V1.4 B04 任务书 §1/§3/§4）：
- L1 隔离函数层：先前实验已复现「无关规则被清空后 HIGH 变 LOW」；本文件把它钉成
  可重复执行的用例：
  - invalidate(rule_id) / reloadOne(disabled|missing) 必须**只移除目标规则**，
    不得清空整个索引（task book B04.02：按规则 ID 移除旧桶及旧分组）。
  - 改分组（reloadOne 返回新 target_level）必须同时清掉旧桶残影。
- 重载失败不得当作正常空命中：标记降级（isReady=False）+ 保留旧快照，
  由消费方返回「不可评估」（见 supplier_risk_service）。

RED 用例（修复前失败）：c02b（旧桶残影）、c03b（降级语义缺失）。
回归守卫：其余用例修复前后均应绿。
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.services.feature_rule_registry import (
    FeatureRuleRegistry,
    feature_rule_registry,
)


def _rule(*, id: int, code: str, target_level: str = "RISK", enabled: bool = True):
    return {
        "id": id,
        "code": code,
        "data_object": "SUPPLIER",
        "data_layer": "FEATURE",
        "target_level": target_level,
        "feature_name": f"F_{code}",
        "enabled": enabled,
        "priority": 100,
        "thresholds": [],
    }


def _mockRow(d: dict):
    return SimpleRow(**d)


class SimpleRow:
    def __init__(self, **kw) -> None:
        self.__dict__.update(kw)


def _okSession(row: dict | None, thresholds: list | None = None):
    session = AsyncMock()
    if row is None:
        session.execute.return_value = MagicMock(
            scalar_one_or_none=MagicMock(return_value=None)
        )
    else:
        session.execute.side_effect = [
            MagicMock(scalar_one_or_none=MagicMock(return_value=SimpleRow(**row))),
            MagicMock(
                scalars=MagicMock(
                    return_value=MagicMock(all=MagicMock(return_value=thresholds or []))
                )
            ),
        ]
    return session


async def _warmTwo(reg: FeatureRuleRegistry) -> None:
    """warmUp 甲组两条（RISK）+ 乙组一条（QUALITY_SCORE），返回后 reg 就绪。"""
    rule_a = SimpleRow(**_rule(id=1, code="rule_a"))
    rule_b = SimpleRow(**_rule(id=2, code="rule_b"))
    rule_c = SimpleRow(**_rule(id=3, code="rule_c", target_level="QUALITY_SCORE"))
    session = AsyncMock()
    session.execute.side_effect = [
        MagicMock(
            scalars=MagicMock(
                return_value=MagicMock(all=MagicMock(return_value=[rule_a, rule_b, rule_c]))
            )
        ),
        MagicMock(scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))),
    ]
    await reg.warmUp(session)
    # 夹具自检：warmUp 确实落桶（mock 形状错误会静默空表 → 假绿）
    assert {r.code for r in reg.getEnabledRules("SUPPLIER", "FEATURE", "RISK")} == {
        "rule_a",
        "rule_b",
    }
    assert {
        r.code for r in reg.getEnabledRules("SUPPLIER", "FEATURE", "QUALITY_SCORE")
    } == {"rule_c"}


# ---------------------------------------------------------------------------
# invalidate 语义
# ---------------------------------------------------------------------------


async def test_c01_invalidate_by_id_only_removes_target_rule() -> None:
    """按 ID 失效只移除目标规则，甲组其余规则保留（B04-C01）。"""
    reg = FeatureRuleRegistry()
    await _warmTwo(reg)
    reg.invalidate(3)  # 乙组无关规则删除
    risk = reg.getEnabledRules("SUPPLIER", "FEATURE", "RISK")
    assert {r.code for r in risk} == {"rule_a", "rule_b"}
    quality = reg.getEnabledRules("SUPPLIER", "FEATURE", "QUALITY_SCORE")
    assert quality == []


async def test_c01b_invalidate_none_clears_all() -> None:
    """rule_id=None 保留全清语义（显式全量失效）。"""
    reg = FeatureRuleRegistry()
    await _warmTwo(reg)
    reg.invalidate(None)
    assert reg.getEnabledRules("SUPPLIER", "FEATURE", "RISK") == []


# ---------------------------------------------------------------------------
# reloadOne 语义
# ---------------------------------------------------------------------------


async def test_c02_reload_disabled_only_removes_target_rule() -> None:
    """禁用规则 reloadOne 只移除该规则；甲组规则不受影响（B04-C02）。"""
    reg = FeatureRuleRegistry()
    await _warmTwo(reg)
    await reg.reloadOne(_okSession(None), 3)  # 规则已删除/禁用（查无启用行）
    assert {r.code for r in reg.getEnabledRules("SUPPLIER", "FEATURE", "RISK")} == {
        "rule_a",
        "rule_b",
    }


async def test_c02b_reload_after_group_change_removes_old_bucket_ghost() -> None:
    """改分组后旧桶不得残留旧版本（B04-C02：旧桶无残影）。

    reloadOne 用**新分组 key** 找桶替换 —— 旧分组桶里的旧版本原样残留
    （幽灵规则继续参与判定）。修复要求：按规则 ID 从**所有**桶移除后再入新桶。
    """
    reg = FeatureRuleRegistry()
    await _warmTwo(reg)
    moved = _rule(id=3, code="rule_c", target_level="RISK")  # QUALITY_SCORE → RISK
    await reg.reloadOne(_okSession(moved), 3)
    # 新桶有
    risk_codes = {r.code for r in reg.getEnabledRules("SUPPLIER", "FEATURE", "RISK")}
    assert "rule_c" in risk_codes
    # 旧桶无残影（RED：当前实现旧 QUALITY_SCORE 桶仍含 rule_c）
    assert reg.getEnabledRules("SUPPLIER", "FEATURE", "QUALITY_SCORE") == []


async def test_c02c_reload_same_group_replaces_old_version() -> None:
    """同组更新：旧版本被替换，不重复（既有语义回归守卫）。"""
    reg = FeatureRuleRegistry()
    await _warmTwo(reg)
    updated = _rule(id=1, code="rule_a_v2")
    await reg.reloadOne(_okSession(updated), 1)
    risk = reg.getEnabledRules("SUPPLIER", "FEATURE", "RISK")
    assert {r.code for r in risk} == {"rule_a_v2", "rule_b"}


# ---------------------------------------------------------------------------
# 降级语义（B04.03：重载失败不得当作正常空命中）
# ---------------------------------------------------------------------------


async def test_c03a_unwarmed_registry_is_not_ready() -> None:
    """未 warmUp ⇒ isReady()=False（消费方返回不可评估，而非空命中）。"""
    reg = FeatureRuleRegistry()
    assert reg.isReady() is False
    await _warmTwo(reg)
    assert reg.isReady() is True


async def test_c03b_reload_failure_degrades_and_keeps_snapshot() -> None:
    """reloadOne 抛错 ⇒ 快照保留（不清空、不半写）+ 降级标记 + 异常上抛。

    RED：当前实现无降级概念；且 reloadOne 的 DB 异常发生在 lock 内，
    快照虽保留但调用方无从区分「旧快照可信」与「已过期」。
    """
    reg = FeatureRuleRegistry()
    await _warmTwo(reg)

    broken = AsyncMock()
    broken.execute.side_effect = RuntimeError("db down")
    with pytest.raises(RuntimeError, match="db down"):
        await reg.reloadOne(broken, 1)

    # 快照保留（不清空 → 不会被当空命中）
    assert {r.code for r in reg.getEnabledRules("SUPPLIER", "FEATURE", "RISK")} == {
        "rule_a",
        "rule_b",
    }
    # 降级：消费方必须能识别「不可评估」
    assert reg.isReady() is False

    # 恢复：成功 reloadOne 解除降级
    await reg.reloadOne(_okSession(_rule(id=1, code="rule_a_v2")), 1)
    assert reg.isReady() is True
    assert {r.code for r in reg.getEnabledRules("SUPPLIER", "FEATURE", "RISK")} == {
        "rule_a_v2",
        "rule_b",
    }


async def test_c03c_warmup_failure_leaves_old_snapshot_and_degrades() -> None:
    """warmUp 失败：旧快照保留 + 降级（B04.03 过期不得当作正常）。"""
    reg = FeatureRuleRegistry()
    await _warmTwo(reg)
    broken = AsyncMock()
    broken.execute.side_effect = RuntimeError("db down")
    with pytest.raises(RuntimeError, match="db down"):
        await reg.warmUp(broken)
    assert reg.getEnabledRules("SUPPLIER", "FEATURE", "RISK") != []
    assert reg.isReady() is False


def test_module_singleton_is_ready_after_warmup_semantics_only() -> None:
    """模块单例存在且暴露 isReady（消费方契约）。"""
    assert hasattr(feature_rule_registry, "isReady")
