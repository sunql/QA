"""批 6 T5：收藏纯函数（默认组回落 + 可见性过滤）。

⚠️ 本仓 unit/ 作用域**统一走真实 PostgreSQL**（``app/tests/unit/conftest.py``），
本文件只测纯函数，仍会经过该夹具链（TRUNCATE + seed）。
"""

from __future__ import annotations

from app.services.home_favorites_service import (
    DEFAULT_FAVORITE_CODES,
    resolveEffectiveFavorites,
)


def test_empty_stored_falls_back_to_default_group() -> None:
    visible = {"item.home", "item.chat", "item.documents"}
    assert resolveEffectiveFavorites([], visible) == [
        "item.home",
        "item.chat",
        "item.documents",
    ]


def test_stored_codes_filtered_by_visibility() -> None:
    visible = {"item.chat"}
    assert resolveEffectiveFavorites(["item.chat", "item.adminUsers"], visible) == [
        "item.chat"
    ]


def test_non_empty_stored_does_not_merge_default() -> None:
    visible = {"item.home", "item.chat"}
    assert resolveEffectiveFavorites(["item.chat"], visible) == ["item.chat"]


def test_default_group_only_keeps_visible_codes() -> None:
    """默认组 ∩ 可见集合（默认组里不可见的码被丢掉）。"""
    visible = {"item.chat", "item.opsDashboard"}
    assert resolveEffectiveFavorites([], visible) == ["item.chat", "item.opsDashboard"]


def test_duplicates_are_removed_keeping_first_occurrence() -> None:
    """重复码只保留第一次（幂等 + 保序）。"""
    visible = {"item.chat", "item.documents"}
    assert resolveEffectiveFavorites(
        ["item.chat", "item.documents", "item.chat"], visible
    ) == ["item.chat", "item.documents"]


def test_default_group_constant_is_frozen_tuple() -> None:
    """默认组常量：不可变元组，四项固定（设计稿 §2.3）。"""
    assert isinstance(DEFAULT_FAVORITE_CODES, tuple)
    assert DEFAULT_FAVORITE_CODES == (
        "item.home",
        "item.chat",
        "item.documents",
        "item.opsDashboard",
    )
