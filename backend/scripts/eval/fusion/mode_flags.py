"""A05.03 四模式 ↔ 开关映射（实际生效开关的唯一口径）。

## 模式位与开关（任务书 §3 固定样本约定）

``CHAT_DOC_CONTEXT`` 控制答案，``CHAT_DOC_CONTEXT_SQL`` 控制计划：

| 模式 | 第一位（答案增强） | 第二位（计划增强） | CHAT_DOC_CONTEXT | CHAT_DOC_CONTEXT_SQL |
|---|---|---|---|---|
| ``00`` | 关 | 关 | 0 | 0 |
| ``10`` | 开 | 关 | 1 | 0 |
| ``01`` | 关 | 开 | 0 | 1 |
| ``11`` | 开 | 开 | 1 | 1 |

``CHAT_DOC_CONTEXT_UNIFIED``（A01 统一检索旁路）独立于模式位：本轮 00 冒烟
显式置 0 并在主记录 ``unified_adapter_engaged=false`` 如实登记。

## 隔离纪律（总控 §4：严禁跨模式复用回答缓存）

- 每模式独立会话：``sessionIdForMode`` 把模式编进会话号 ⇒ 四模式会话键不同；
- 缓存键含模式：``cacheKeyFor``（题号 × 模式 × 快照哈希）⇒ 结构上不可能跨模式命中。
"""

from __future__ import annotations

from scripts.eval.fusion.schema import MODES

__all__ = [
    "FLAG_ANSWER",
    "FLAG_SQL",
    "FLAG_UNIFIED",
    "MODE_FLAG_MAP",
    "flagsForMode",
    "sessionIdForMode",
    "cacheKeyFor",
]

#: 答案阶段主开关（chat_document_context 既有）。
FLAG_ANSWER = "CHAT_DOC_CONTEXT"

#: 计划阶段独立开关（P2 注入口径）。
FLAG_SQL = "CHAT_DOC_CONTEXT_SQL"

#: 统一检索旁路开关（A01，独立于模式位）。
FLAG_UNIFIED = "CHAT_DOC_CONTEXT_UNIFIED"

#: 模式 → 实际生效开关（bit1=答案，bit2=计划；0=关 1=开）。
MODE_FLAG_MAP: dict[str, dict[str, str]] = {
    "00": {FLAG_ANSWER: "0", FLAG_SQL: "0"},
    "10": {FLAG_ANSWER: "1", FLAG_SQL: "0"},
    "01": {FLAG_ANSWER: "0", FLAG_SQL: "1"},
    "11": {FLAG_ANSWER: "1", FLAG_SQL: "1"},
}

assert set(MODE_FLAG_MAP) == set(MODES), "MODE_FLAG_MAP 必须覆盖全部四模式"


def flagsForMode(mode: str, *, unified: str = "0") -> dict[str, str]:
    """该模式的实际生效开关（含统一检索旁路的实际值）。"""
    if mode not in MODE_FLAG_MAP:
        raise ValueError(f"模式编号非法：{mode!r}（允许 {MODES}）")
    if unified not in ("0", "1"):
        raise ValueError(f"统一检索旁路开关取值非法：{unified!r}")
    flags = dict(MODE_FLAG_MAP[mode])
    flags[FLAG_UNIFIED] = unified
    return flags


def isUnifiedEngaged(flags: dict[str, str]) -> bool:
    """统一适配器是否真正走预期服务（开关为 1 才可能命中）。"""
    return flags.get(FLAG_UNIFIED) == "1"


def sessionIdForMode(batch: str, questionId: str, mode: str) -> str:
    """每模式独立会话号（模式编进会话键 ⇒ 会话隔离）。"""
    return f"v14a05::{batch}::{questionId}::{mode}"


def cacheKeyFor(questionId: str, mode: str, snapshotHash: str) -> str:
    """回答缓存键（含模式 ⇒ 严禁跨模式复用在结构上不可表达）。"""
    return f"fusion:{questionId}#{mode}@{snapshotHash}"
