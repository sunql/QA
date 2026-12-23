"""V1.5 B 线 · RULE-01 · 决策表**版本注册表**（进程内缓存 + 跨进程失效）。

机制（复用 ``feature_rule_registry`` 的既有模式）
--------------------------------------------------
- ``warmUp``：整快照原子替换（先读全量、锁内整体替换）；
- ``invalidate(code)``：按 **code** 精确失效（⇒ 只清该规则，不影响其它规则）；
- ``reloadCode(session, code)``：按 code 重载（锁内替换该 code 的全部版本）；
- 跨进程：写事务内 ``pg_notify``（提交才广播，回滚不广播），监听端
  ``rule_cache_monitor`` 收到通知后按 code 重载；
- 降级：重载失败 ⇒ **保留旧快照** + ``isReady()=False`` ⇒ 消费方返回
  「不可评估」，**不得**把空规则当正常「无命中」。

版本语义
--------
缓存按 ``(code, version)`` 存放；``resolve(code, at)`` 按**有效期区间**
（左闭右开）挑出生效版本 ⇒ 版本切换后不同实例给出**同一版本 + 同一结论**。
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import date
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.business_rule_models import (
    STATUS_PUBLISHED,
    BusinessRuleSet,
)
from app.services.business_rule.rule_model import RuleTable, parseTable

logger = logging.getLogger(__name__)

#: 跨进程失效通知频道（pg_notify）。载荷只含 reason / code / version，不含业务数据。
NOTIFY_CHANNEL = "business_rule_registry"


class BusinessRuleRegistry:
    """已发布决策表的进程内快照。"""

    def __init__(self) -> None:
        self._tables: dict[str, dict[int, RuleTable]] = {}
        self._loaded: bool = False
        self._degraded: bool = False
        self._lock = asyncio.Lock()

    # -- 读取 ---------------------------------------------------------------

    def isReady(self) -> bool:
        """``True`` ⇒ 快照可信任；``False`` ⇒ 消费方必须返回「不可评估」。"""
        return self._loaded and not self._degraded

    def getVersion(self, code: str, version: int) -> RuleTable | None:
        """取指定版本（未命中 ⇒ ``None``）。"""
        return self._tables.get(code, {}).get(version)

    def resolve(self, code: str, at: date) -> RuleTable | None:
        """取在 ``at`` 时刻生效的版本（有效期区间左闭右开）。"""
        candidates = list(self._tables.get(code, {}).values())
        if not candidates:
            return None
        effective = [
            table
            for table in candidates
            if (table.effectiveFrom is None or at >= table.effectiveFrom)
            and (table.effectiveTo is None or at < table.effectiveTo)
        ]
        if not effective:
            return None
        return max(effective, key=lambda table: table.version)

    def codes(self) -> tuple[str, ...]:
        return tuple(sorted(self._tables))

    # -- 写入 ---------------------------------------------------------------

    async def warmUp(self, session: AsyncSession) -> None:
        """整快照原子重载。"""
        try:
            rows = (
                await session.execute(
                    select(BusinessRuleSet).where(
                        BusinessRuleSet.status == STATUS_PUBLISHED
                    )
                )
            ).scalars().all()
            snapshot = _buildSnapshot(rows)
        except Exception:
            self._degraded = True
            logger.exception(
                "event=BUSINESS_RULE_REGISTRY_WARMUP_FAILED 已保留旧快照并标记降级"
            )
            raise
        async with self._lock:
            self._tables = snapshot
            self._loaded = True
            self._degraded = False
        logger.info(
            "event=BUSINESS_RULE_REGISTRY_WARMED codes=%d",
            len(self._tables),
        )

    def invalidate(self, code: str | None = None) -> None:
        """按 code 精确失效（``None`` ⇒ 全量失效）。"""
        if not self._loaded:
            return
        if code is None:
            self._tables = {}
            return
        self._tables.pop(code, None)

    async def reloadCode(self, session: AsyncSession, code: str) -> None:
        """按 code 重载（锁内替换该 code 的全部已发布版本）。"""
        try:
            async with self._lock:
                rows = (
                    await session.execute(
                        select(BusinessRuleSet).where(
                            BusinessRuleSet.code == code,
                            BusinessRuleSet.status == STATUS_PUBLISHED,
                        )
                    )
                ).scalars().all()
                snapshot = _buildSnapshot(rows)
                current = dict(self._tables)
                if snapshot:
                    current[code] = snapshot[code]
                else:
                    current.pop(code, None)
                self._tables = current
                self._degraded = False
        except Exception:
            self._degraded = True
            logger.exception(
                "event=BUSINESS_RULE_REGISTRY_RELOAD_FAILED code=%s 已保留旧快照并标记降级",
                code,
            )
            raise


def _buildSnapshot(rows: Any) -> dict[str, dict[int, RuleTable]]:
    """把 ORM 行解析成 ``{code: {version: RuleTable}}``（解析失败的行跳过并告警）。"""
    snapshot: dict[str, dict[int, RuleTable]] = {}
    for row in rows:
        table, report = parseTable(
            row.definition,
            version=int(row.version),
            effectiveFrom=row.effective_from,
            effectiveTo=row.effective_to,
        )
        if table is None or report.hasBlocking:
            logger.error(
                "event=BUSINESS_RULE_REGISTRY_ROW_INVALID code=%s version=%s issues=%s",
                row.code,
                row.version,
                [issue.code for issue in report.blockingIssues],
            )
            continue
        snapshot.setdefault(row.code, {})[int(row.version)] = table
    return snapshot


async def notifyRuleChanged(
    session: AsyncSession, *, code: str, version: int, reason: str
) -> None:
    """写事务内广播规则变更（事务性 pg_notify：提交才广播，回滚不广播）。"""
    payload = json.dumps(
        {"code": code, "reason": reason, "version": int(version)},
        ensure_ascii=False,
    )
    await session.execute(
        text("SELECT pg_notify(:channel, :payload)"),
        {"channel": NOTIFY_CHANNEL, "payload": payload},
    )
    logger.info(
        "event=BUSINESS_RULE_REGISTRY_NOTIFY_QUEUED reason=%s code=%s version=%s",
        reason,
        code,
        version,
    )


#: 进程级单例。
business_rule_registry = BusinessRuleRegistry()
