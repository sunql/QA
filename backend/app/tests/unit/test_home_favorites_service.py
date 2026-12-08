"""批 6 T5：收藏纯函数（默认组回落 + 可见性过滤）。

⚠️ 本仓 unit/ 作用域**统一走真实 PostgreSQL**（``app/tests/unit/conftest.py``），
本文件只测纯函数，仍会经过该夹具链（TRUNCATE + seed）。
"""

from __future__ import annotations

from app.services.home_favorites_service import (
    DEFAULT_FAVORITE_CODES,
    MENU_CODE_CLEARED_SENTINEL,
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


def test_cleared_sentinel_yields_empty_not_default_group() -> None:
    """读到哨兵 ⇒ 用户显式清空 ⇒ ``[]``（**不再**回落默认组）。"""
    visible = {"item.home", "item.chat", "item.documents", "item.opsDashboard"}
    assert resolveEffectiveFavorites([MENU_CODE_CLEARED_SENTINEL], visible) == []


def test_cleared_sentinel_wins_over_other_stored_rows() -> None:
    """哨兵存在即视为清空（防御历史脏数据 / 并发写入残留）。"""
    visible = {"item.chat", "item.documents"}
    assert (
        resolveEffectiveFavorites(
            [MENU_CODE_CLEARED_SENTINEL, "item.chat"], visible
        )
        == []
    )


def test_cleared_sentinel_constant_is_stable() -> None:
    """哨兵值 = 前端/存量不可见的内部约定（改名会让已清空用户回弹默认组）。"""
    assert MENU_CODE_CLEARED_SENTINEL == "__cleared__"
