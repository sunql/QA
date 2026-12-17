"""DB-backed Feature Rule 注册表（spec §6.1）。

- warmUp: lifespan 调用，bulk-load enabled=True + 阈值档（整快照原子替换）
- getEnabledRules(scope_tuple): sync 快路径；未 warmed → RuntimeError
- invalidate(rule_id|None): 写时失效（sync，不查 DB）；按规则 ID 精确移除
- reloadOne(session, rule_id): async，asyncio.Lock 防并发 reloadOne 竞态；
  跨分组合并（按 ID 从所有桶移除旧版本后入新桶）
- isReady(): 未 warmed 或已降级 → False；消费方据此返回「不可评估」，
  不得当作正常空命中（B04.03 / FIX-02 V3）

FIX-02 V3（2026-12-17）失效语义修复：
- v1 缺陷：invalidate() 与 reloadOne 的禁用分支都清空**整个**索引 → 删除/禁用
  一条无关规则后，其余规则的判定从 HIGH 漂移为 LOW（no_match）。
- 修复：任何失效只按规则 ID 移除目标规则（跨所有桶，含改分组的旧桶残影）；
  全清仅保留给 rule_id=None 的显式全量失效。
- 重载失败：旧快照保留（不清空、不半写）+ 标记降级（isReady=False）+ 告警日志；
  下一次成功的 warmUp / reloadOne 解除降级。
- 跨进程：写事务内 pg_notify（提交才广播，回滚不广播），监听端见
  feature_rule_cache_monitor（收到通知整快照原子重载）。
"""
from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import FeatureRule

logger = logging.getLogger(__name__)

#: 跨进程失效通知频道（pg_notify）。载荷只含 reason / rule_id，不含业务数据。
NOTIFY_CHANNEL = "feature_rule_registry"


@dataclass(frozen=True)
class FeatureRuleReady:
    """Registry 内部就绪结构（避免 ORM 持有 session）。"""
    id: int
    code: str
    data_object: str
    data_layer: str
    target_level: str
    feature_name: str
    enabled: bool
    priority: int
    thresholds: tuple  # tuple[FeatureThresholdReady, ...]


@dataclass(frozen=True)
class FeatureThresholdReady:
    severity: str
    operator: str
    threshold_value: object  # Decimal
    unit: str | None
    threshold_order: int


def _toDecimal(value: object) -> Decimal:
    """阈值统一为 Decimal（JSONB 反序列化的 float 需经 str 取十进制字面量）。"""
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return value  # type: ignore[return-value]  # 非数值交由 evaluator 报错


class FeatureRuleRegistry:
    def __init__(self) -> None:
        self._rules: dict[tuple[str, str, str], list[FeatureRuleReady]] = {}
        self._loaded: bool = False
        self._degraded: bool = False
        self._lock = asyncio.Lock()

    async def warmUp(self, session: AsyncSession) -> None:
        try:
            rows = (
                await session.execute(
                    select(FeatureRule).where(FeatureRule.enabled.is_(True))
                )
            ).scalars().all()
            # 防御：mock 测试可能绕过 SQL filter；client-side 再 filter 一遍
            rows = [r for r in rows if r.enabled]
            rule_ids = [r.id for r in rows]
            thresholds_by_rule: dict[int, list[FeatureThresholdReady]] = {}
            if rule_ids:
                from app.domain.models import FeatureRuleThreshold
                t_rows = (
                    await session.execute(
                        select(FeatureRuleThreshold).where(
                            FeatureRuleThreshold.rule_id.in_(rule_ids)
                        )
                    )
                ).scalars().all()
                for t in t_rows:
                    thresholds_by_rule.setdefault(t.rule_id, []).append(FeatureThresholdReady(
                        severity=t.severity,
                        operator=t.operator,
                        # JSONB 阈值反序列化为 float（0.8 的二进制 ≈ 0.8000000000000000444），
                        # 与 DB NUMERIC 的 Decimal 值比较会在边界值上翻转（0.8000 < 0.8000…0444
                        # = True → MEDIUM 误判）。统一 Decimal(str(f)) 取十进制字面量。
                        threshold_value=_toDecimal(t.threshold_value),
                        unit=t.unit,
                        threshold_order=t.threshold_order,
                    ))

            newRules: dict[tuple[str, str, str], list[FeatureRuleReady]] = {}
            for r in rows:
                key = (r.data_object, r.data_layer, r.target_level)
                ready = FeatureRuleReady(
                    id=r.id, code=r.code, data_object=r.data_object,
                    data_layer=r.data_layer, target_level=r.target_level,
                    feature_name=r.feature_name, enabled=r.enabled,
                    priority=r.priority,
                    thresholds=tuple(thresholds_by_rule.get(r.id, [])),
                )
                newRules.setdefault(key, []).append(ready)
        except Exception:
            # DB 读失败：旧快照保留（尚未替换），标记降级 —— 过期快照不得被当作
            # 「正常空命中」（B04.03），消费方返回不可评估并告警。
            self._degraded = True
            logger.exception("FeatureRuleRegistry warmUp 失败，保留旧快照并标记降级")
            raise
        async with self._lock:
            self._rules = newRules  # 整快照原子替换
            self._loaded = True
            self._degraded = False
        logger.info("FeatureRuleRegistry warmed up: %d rules", sum(len(v) for v in self._rules.values()))

    def isReady(self) -> bool:
        """``True`` ⇒ 快照可信任（已 warmUp 且未降级）。

        ``False`` ⇒ 消费方必须返回「不可评估」，不得把空规则当正常 no_match。
        """
        return self._loaded and not self._degraded

    def getEnabledRules(
        self, data_object: str, data_layer: str, target_level: str
    ) -> list[FeatureRuleReady]:
        if not self._loaded:
            raise RuntimeError("FeatureRuleRegistry 未 warmUp（lifespan bug）")
        return list(self._rules.get((data_object, data_layer, target_level), []))

    def _removeRuleById(self, rule_id: int) -> None:
        """按规则 ID 从**所有**桶移除（改分组时旧桶也有旧版本）。"""
        for key in list(self._rules.keys()):
            remaining = [r for r in self._rules[key] if r.id != rule_id]
            if remaining:
                self._rules[key] = remaining
            else:
                del self._rules[key]

    def invalidate(self, rule_id: int | None = None) -> None:
        """写时失效（同步快路径）。未 warmed 时为 no-op。

        FIX-02 V3：按规则 ID 精确移除（删除前分组可能已被改过，故扫所有桶）；
        ``rule_id=None`` 保留为显式全量失效。不再「任何失效清空整个索引」。
        """
        if not self._loaded:
            return
        if rule_id is None:
            self._rules.clear()
            return
        self._removeRuleById(rule_id)

    async def reloadOne(self, session: AsyncSession, rule_id: int) -> None:
        try:
            async with self._lock:
                row = (
                    await session.execute(
                        select(FeatureRule).where(FeatureRule.id == rule_id)
                    )
                ).scalar_one_or_none()
                if row is None or not row.enabled:
                    # 规则已删除/禁用：只移除该规则（v1 缺陷：这里清空了整个索引，
                    # 禁用一条规则导致其余全部规则判定漂移）。
                    self._removeRuleById(rule_id)
                    self._degraded = False
                    return
                # Fetch thresholds for this one rule only; inline the single-rule merge.
                from app.domain.models import FeatureRuleThreshold
                t_rows = (
                    await session.execute(
                        select(FeatureRuleThreshold).where(
                            FeatureRuleThreshold.rule_id == rule_id
                        )
                    )
                ).scalars().all()
                thresholds = tuple(FeatureThresholdReady(
                    severity=t.severity, operator=t.operator,
                    threshold_value=_toDecimal(t.threshold_value), unit=t.unit,
                    threshold_order=t.threshold_order,
                ) for t in t_rows)
                ready = FeatureRuleReady(
                    id=row.id, code=row.code, data_object=row.data_object,
                    data_layer=row.data_layer, target_level=row.target_level,
                    feature_name=row.feature_name, enabled=row.enabled,
                    priority=row.priority, thresholds=thresholds,
                )
                # 先按 ID 从所有桶移除旧版本（处理改分组：旧桶残影），再入新桶。
                self._removeRuleById(rule_id)
                key = (row.data_object, row.data_layer, row.target_level)
                self._rules.setdefault(key, []).append(ready)
                self._degraded = False
        except Exception:
            # 重载失败：快照保留（锁内未做任何替换），标记降级 + 告警。
            # 消费方（supplier_risk_service）据此返回不可评估，不计为 LOW。
            self._degraded = True
            logger.exception(
                "event=FEATURE_RULE_RELOAD_FAILED rule_id=%s，已标记降级（风险判定将返回不可评估）",
                rule_id,
            )
            raise


async def notifyRegistryChanged(
    session: AsyncSession, *, rule_id: int | None, reason: str
) -> None:
    """写事务内广播注册表变更（事务性 pg_notify：提交才广播，回滚不广播）。

    必须在**调用方 commit 之前**执行；载荷只含 reason / rule_id，不含业务数据。
    监听端：feature_rule_cache_monitor（第二进程整快照原子重载）。
    """
    payload = json.dumps({"reason": reason, "rule_id": rule_id}, ensure_ascii=False)
    await session.execute(
        text("SELECT pg_notify(:channel, :payload)"),
        {"channel": NOTIFY_CHANNEL, "payload": payload},
    )
    logger.info(
        "event=FEATURE_RULE_REGISTRY_NOTIFY_QUEUED reason=%s rule_id=%s（事务提交后送达）",
        reason,
        rule_id,
    )


feature_rule_registry = FeatureRuleRegistry()
