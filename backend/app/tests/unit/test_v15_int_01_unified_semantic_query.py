"""INT-01 统一语义查询服务纯函数 / 逐入口开关单测（不碰数据库）。"""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from app.config import getSettings
from app.domain.controlled_query_schemas import C4_CONTRACT_VERSION
from app.services.unified_semantic_query import (
    UNIFIED_QUERY_ENTRIES,
    UnifiedQueryRequest,
    _cacheKey,
    _queryHash,
    _unitOf,
    clearUnifiedQueryCache,
    unifiedQueryEnabled,
    unifiedQueryEntries,
)


class _User:
    userId = "u1"
    roles = ("user",)


def test_entries_parsing_and_per_entry_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    assert "workbench_drilldown" in UNIFIED_QUERY_ENTRIES
    assert "workbench_summary" in UNIFIED_QUERY_ENTRIES

    monkeypatch.setenv("UNIFIED_SEMANTIC_QUERY_ENTRIES", "")
    getSettings.cache_clear()
    assert unifiedQueryEntries() == ()
    assert unifiedQueryEnabled("workbench_drilldown") is False

    monkeypatch.setenv(
        "UNIFIED_SEMANTIC_QUERY_ENTRIES", " workbench_drilldown , chat ,,"
    )
    getSettings.cache_clear()
    assert unifiedQueryEntries() == ("workbench_drilldown", "chat")
    assert unifiedQueryEnabled("workbench_drilldown") is True
    assert unifiedQueryEnabled("workbench_summary") is False
    getSettings.cache_clear()


def test_unit_of_single_mixed_and_empty() -> None:
    assert _unitOf([]) == (None, False)
    assert _unitOf([{"UNIT": "件", "OPEN_QTY": 0}]) == ("件", False)
    assert _unitOf(
        [{"UNIT": "件", "OPEN_QTY": 3}, {"UNIT": "吨", "OPEN_QTY": 0}]
    ) == ("件", False)
    assert _unitOf(
        [{"UNIT": "件", "OPEN_QTY": 3}, {"UNIT": "吨", "OPEN_QTY": 2}]
    ) == (None, True)


def test_query_hash_and_cache_key_are_deterministic_and_sensitive() -> None:
    req = UnifiedQueryRequest(objectCode="PUR_ORDER_DETAIL", orgCodes=("A",))
    today = date(2026, 12, 14)
    h1 = _queryHash(req, today=today, semanticVersion=None)
    assert h1 == _queryHash(req, today=today, semanticVersion=None)
    assert h1 != _queryHash(req, today=today, semanticVersion="v1")
    assert h1 != _queryHash(
        UnifiedQueryRequest(objectCode="PUR_ORDER_DETAIL", orgCodes=("B",)),
        today=today,
        semanticVersion=None,
    )

    base = _cacheKey(
        kind="instances",
        request=req,
        user=_User(),
        today=today,
        dataStamp="s1",
        semanticVersion=None,
        policyVersion=1,
        withLines=True,
    )
    assert base != _cacheKey(
        kind="instances",
        request=req,
        user=_User(),
        today=today,
        dataStamp="s1",
        semanticVersion=None,
        policyVersion=1,
        withLines=False,
    )
    assert base != _cacheKey(
        kind="instances",
        request=req,
        user=_User(),
        today=today,
        dataStamp="s2",
        semanticVersion=None,
        policyVersion=1,
        withLines=True,
    )


def test_outcome_defaults_and_cache_clear() -> None:
    from app.services.unified_semantic_query import UnifiedQueryOutcome

    outcome = UnifiedQueryOutcome(state="EMPTY")
    assert outcome.contractVersion == C4_CONTRACT_VERSION
    assert outcome.state == "EMPTY"
    clearUnifiedQueryCache()


def test_validity_at_and_release_id_isolate_cache_and_hash() -> None:
    """V1.5.2 INT-01：版本 / 时点进入缓存隔离与 queryHash（组织/数据戳已有）。"""
    req = UnifiedQueryRequest(
        objectCode="PUR_ORDER_DETAIL",
        orgCodes=("A",),
        validityAt=datetime(2026, 12, 14, 4, 0, tzinfo=UTC),
    )
    today = date(2026, 12, 14)
    h1 = _queryHash(req, today=today, semanticVersion="v1")
    h2 = _queryHash(
        UnifiedQueryRequest(
            objectCode="PUR_ORDER_DETAIL",
            orgCodes=("A",),
            validityAt=datetime(2026, 12, 14, 5, 0, tzinfo=UTC),
        ),
        today=today,
        semanticVersion="v1",
    )
    assert h1 != h2, "业务时点变化 ⇒ queryHash 变化"

    base = _cacheKey(
        kind="instances",
        request=req,
        user=_User(),
        today=today,
        dataStamp="s1",
        semanticVersion="v1",
        policyVersion=1,
        withLines=True,
        validityAt=req.validityAt,
    )
    assert base != _cacheKey(
        kind="instances",
        request=req,
        user=_User(),
        today=today,
        dataStamp="s1",
        semanticVersion="v1",
        policyVersion=1,
        withLines=True,
        validityAt=datetime(2026, 12, 14, 5, 0, tzinfo=UTC),
    ), "时点不同 ⇒ 缓存键不得复用"
    assert base != _cacheKey(
        kind="instances",
        request=req,
        user=_User(),
        today=today,
        dataStamp="s1",
        semanticVersion="v1",
        policyVersion=1,
        withLines=True,
        validityAt=req.validityAt,
        semanticReleaseId=7,
    ), "解析后的发布号不同 ⇒ 缓存键不得复用"
    assert base == _cacheKey(
        kind="instances",
        request=req,
        user=_User(),
        today=today,
        dataStamp="s1",
        semanticVersion="v1",
        policyVersion=1,
        withLines=True,
        validityAt=req.validityAt,
    ), "同权同时点同快照 ⇒ 缓存键可命中"
