"""OPS-01 · V1.5.1 D 线 —— 运营指标聚合（纯单元，不触库）。

覆盖验收矩阵 C01（问答量去重 / Token 逐次计量 / 取消独立统计）、
C02（零分母无数据 / 分类与明细可复算）的口径断言。
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.services.ops_metrics.aggregate import (
    aggregate,
    classifyExecution,
    executionDetail,
)
from app.services.ops_metrics.facts import (
    AttemptFact,
    ExecutionFact,
    explicitDegradation,
    percentile,
)
from app.services.ops_metrics.service import buildExecutionList, buildSummary
from app.services.ops_metrics.vocabulary import (
    CLASS_ANSWERED,
    CLASS_CANCELLED,
    CLASS_DEGRADED,
    CLASS_NO_ANSWER,
    CLASS_REJECTED,
    CLASS_UNKNOWN,
    DIMENSION_MODEL,
    DIMENSION_NONE,
    DIMENSION_PERIOD,
    METRIC_DEFINITIONS,
    METRIC_STATE_NO_DATA,
    metricDictionary,
)

NOW = datetime(2026, 12, 24, 8, 0, tzinfo=UTC)


def _attempt(model: str = "m1", tokens: int = 100, cost: str = "0.01") -> AttemptFact:
    return AttemptFact(
        model_name=model,
        model_config_id=1,
        total_tokens=tokens,
        cost=Decimal(cost),
        cost_source="measured",
        purpose="answer",
        request_time=NOW,
    )


def _fact(
    execution_id: str,
    *,
    attempts: tuple[AttemptFact, ...] = (),
    answered: bool = True,
    has_content: bool = True,
    interrupted: bool = False,
    has_sql: bool = False,
    has_citations: bool = False,
    semantic_release_id: int | None = 7,
    latency_ms: int | None = 100,
    user_id: str | None = "u1",
    app_key: str | None = "APP",
    version_no: int | None = 3,
    occurred_at: datetime | None = NOW,
    model_names: tuple[str, ...] = (),
    degradation_known: bool = False,
    degradation_degraded: bool = False,
    degradation_reasons: tuple[str, ...] = (),
) -> ExecutionFact:
    return ExecutionFact(
        execution_id=execution_id,
        session_id="s1",
        user_id=user_id,
        occurred_at=occurred_at,
        latency_ms=latency_ms,
        answered=answered,
        has_content=has_content,
        interrupted=interrupted,
        has_sql=has_sql,
        has_citations=has_citations,
        semantic_release_id=semantic_release_id,
        application_id=1 if app_key else None,
        app_key=app_key,
        version_no=version_no,
        degradation_known=degradation_known,
        degradation_degraded=degradation_degraded,
        degradation_reasons=degradation_reasons,
        attempts=attempts,
    )


def _metric(groups, key: str):
    entries = {entry["key"]: entry for entry in groups[0]["metrics"]}
    return entries[key]


# ---------------------------------------------------------------------------
# C01：同一次回答多次实际调用及一次取消
# ---------------------------------------------------------------------------


def test_同一次回答多次模型调用只计一次问答量() -> None:
    """一次执行 3 次真实调用 ⇒ 问答量 1，模型调用 3，Token 逐次累加。"""
    fact = _fact(
        "e1",
        attempts=(_attempt(tokens=100), _attempt(tokens=200), _attempt(tokens=300)),
    )
    summary = buildSummary([fact])
    assert summary["executionCount"] == 1
    assert _metric(summary["groups"], "questionCount")["value"] == 1.0
    assert _metric(summary["groups"], "modelCallCount")["value"] == 3.0
    assert _metric(summary["groups"], "totalTokens")["value"] == 600.0


def test_取消独立统计且不计入已回答() -> None:
    """interrupted ⇒ CANCELLED；取消独立计数，不混进已回答。"""
    fact = _fact("e1", interrupted=True, attempts=(_attempt(),))
    assert classifyExecution(fact) == CLASS_CANCELLED
    summary = buildSummary([fact])
    assert _metric(summary["groups"], "cancelledCount")["value"] == 1.0
    assert _metric(summary["groups"], "answeredCount")["value"] == 0.0


def test_有调用无回答记为拒绝() -> None:
    """消耗了模型调用但没有交付回答 ⇒ REJECTED。"""
    fact = _fact("e1", answered=False, has_content=False, attempts=(_attempt(),))
    assert classifyExecution(fact) == CLASS_REJECTED
    summary = buildSummary([fact])
    assert _metric(summary["groups"], "rejectedCount")["value"] == 1.0
    assert _metric(summary["groups"], "modelCallCount")["value"] == 1.0


def test_无正文记为无答案() -> None:
    fact = _fact("e1", has_content=False, attempts=(_attempt(),))
    assert classifyExecution(fact) == CLASS_NO_ANSWER


def test_产出SQL但未绑定发布不再推断为降级而是历史未知() -> None:
    """V1.5.2：缺显式降级契约 ⇒ 不误报降级；单列降级状态未知。"""
    fact = _fact("e1", has_sql=True, semantic_release_id=None, attempts=(_attempt(),))
    assert classifyExecution(fact) == CLASS_ANSWERED
    summary = buildSummary([fact])
    assert _metric(summary["groups"], "degradedCount")["value"] == 0.0
    assert _metric(summary["groups"], "degradationKnownCount")["value"] == 0.0
    assert _metric(summary["groups"], "degradationUnknownCount")["value"] == 1.0
    detail = buildExecutionList([fact])["rows"][0]
    assert detail["degradationKnown"] is False
    assert detail["degraded"] is None
    assert detail["degradationReasons"] == []


def test_显式降级契约才记为降级() -> None:
    """显式 ``degradation.known=true`` 且 ``degraded=true`` ⇒ DEGRADED。"""
    fact = _fact(
        "e1",
        has_sql=True,
        semantic_release_id=None,
        degradation_known=True,
        degradation_degraded=True,
        degradation_reasons=("UNIFIED_QUERY_NOT_BOUND",),
        attempts=(_attempt(),),
    )
    assert classifyExecution(fact) == CLASS_DEGRADED
    summary = buildSummary([fact])
    assert _metric(summary["groups"], "degradedCount")["value"] == 1.0
    assert _metric(summary["groups"], "degradationKnownCount")["value"] == 1.0
    assert _metric(summary["groups"], "degradationUnknownCount")["value"] == 0.0
    detail = buildExecutionList([fact])["rows"][0]
    assert detail["degraded"] is True
    assert detail["degradationReasons"] == ["UNIFIED_QUERY_NOT_BOUND"]


def test_显式未降级不计入降级() -> None:
    fact = _fact(
        "e1",
        has_sql=True,
        semantic_release_id=None,
        degradation_known=True,
        degradation_degraded=False,
        attempts=(_attempt(),),
    )
    assert classifyExecution(fact) == CLASS_ANSWERED
    summary = buildSummary([fact])
    assert _metric(summary["groups"], "degradedCount")["value"] == 0.0
    assert _metric(summary["groups"], "degradationKnownCount")["value"] == 1.0


def test_正常回答归为已回答() -> None:
    fact = _fact("e1", attempts=(_attempt(),))
    assert classifyExecution(fact) == CLASS_ANSWERED


def test_既无回答也无调用归为未知() -> None:
    fact = _fact("e1", answered=False, has_content=False, attempts=())
    assert classifyExecution(fact) == CLASS_UNKNOWN


# ---------------------------------------------------------------------------
# C02：空期间 / 拒绝 / 无答案 / 检索未命中
# ---------------------------------------------------------------------------


def test_零分母时比率为无数据而不是零() -> None:
    """空范围 ⇒ state=NO_DATA，比率 value 为 None（不是 0）。"""
    summary = buildSummary([])
    assert summary["state"] == METRIC_STATE_NO_DATA
    assert summary["reason"] == "NO_EXECUTION_IN_SCOPE"
    retrieval = _metric(summary["groups"], "retrievalHitRate")
    sql = _metric(summary["groups"], "sqlSuccessRate")
    assert retrieval["value"] is None
    assert retrieval["state"] == METRIC_STATE_NO_DATA
    assert sql["value"] is None
    assert sql["state"] == METRIC_STATE_NO_DATA


def test_检索未命中时分母为零则无数据() -> None:
    """没有任何引用 ⇒ 命中率为 0/1（分母是执行数，非 0）；SQL 未产出 ⇒ 无数据。"""
    fact = _fact("e1", attempts=(_attempt(),))
    summary = buildSummary([fact])
    retrieval = _metric(summary["groups"], "retrievalHitRate")
    assert retrieval["denominator"] == 1
    assert retrieval["value"] == 0.0
    sql = _metric(summary["groups"], "sqlSuccessRate")
    assert sql["denominator"] == 0
    assert sql["value"] is None
    assert sql["state"] == METRIC_STATE_NO_DATA


def test_无耗时样本时分位数为无数据() -> None:
    fact = _fact("e1", latency_ms=None, attempts=(_attempt(),))
    summary = buildSummary([fact])
    p50 = _metric(summary["groups"], "responseTimeP50Ms")
    assert p50["value"] is None
    assert p50["state"] == METRIC_STATE_NO_DATA


def test_分类与明细可复算() -> None:
    """明细里的分类计数与汇总里的分类计数一致。"""
    facts = [
        _fact("e1", attempts=(_attempt(),)),
        _fact("e2", has_content=False, attempts=(_attempt(),)),
        _fact("e3", interrupted=True, attempts=(_attempt(),)),
        _fact("e4", answered=False, has_content=False, attempts=(_attempt(),)),
    ]
    summary = buildSummary(facts)
    detail = buildExecutionList(facts)
    counts: dict[str, int] = {}
    for row in detail["rows"]:
        counts[row["classification"]] = counts.get(row["classification"], 0) + 1
    assert counts[CLASS_ANSWERED] == 1
    assert counts[CLASS_NO_ANSWER] == 1
    assert counts[CLASS_CANCELLED] == 1
    assert counts[CLASS_REJECTED] == 1
    assert (
        _metric(summary["groups"], "answeredCount")["value"]
        + _metric(summary["groups"], "noAnswerCount")["value"]
        + _metric(summary["groups"], "cancelledCount")["value"]
        + _metric(summary["groups"], "rejectedCount")["value"]
        == summary["executionCount"]
    )


def test_按模型分组的执行数之和等于总执行数() -> None:
    """归属模型唯一 ⇒ 分组可复算。"""
    facts = [
        _fact("e1", attempts=(_attempt("m1"), _attempt("m2"))),
        _fact("e2", attempts=(_attempt("m2"),)),
    ]
    groups = aggregate(facts, dimension=DIMENSION_MODEL)
    total = sum(group.execution_count for group in groups)
    assert total == 2
    assert {group.dimension_value for group in groups} == {"m1", "m2"}


def test_归属模型取调用次数最多者并列时取名称最小() -> None:
    fact = _fact("e1", attempts=(_attempt("b"), _attempt("a"), _attempt("b")))
    assert fact.primary_model == "b"
    tie = _fact("e2", attempts=(_attempt("b"), _attempt("a")))
    assert tie.primary_model == "a"


def test_按期间分组按自然日() -> None:
    facts = [
        _fact("e1", occurred_at=datetime(2026, 12, 24, 1, 0, tzinfo=UTC)),
        _fact("e2", occurred_at=datetime(2026, 12, 25, 1, 0, tzinfo=UTC)),
    ]
    groups = aggregate(facts, dimension=DIMENSION_PERIOD)
    assert {group.dimension_value for group in groups} == {"2026-12-24", "2026-12-25"}


def test_维度缺失归入unknown而不是编造() -> None:
    fact = _fact("e1", app_key=None, version_no=None)
    groups = aggregate([fact], dimension=DIMENSION_NONE)
    assert groups[0].dimension_value is None


# ---------------------------------------------------------------------------
# 脱敏与字典
# ---------------------------------------------------------------------------


def test_明细不含任何正文字段() -> None:
    """运营视图默认脱敏：明细里没有 question / content / comment。"""
    fact = _fact("e1", attempts=(_attempt(),))
    row = executionDetail(fact, classification=classifyExecution(fact))
    forbidden = {"question", "content", "comment", "answer", "text"}
    assert forbidden.isdisjoint(set(row))
    payload = buildExecutionList([fact])["rows"][0]
    assert forbidden.isdisjoint(set(payload))


def test_指标字典与聚合输出一致() -> None:
    """字典里的每个 key 都必须出现在聚合结果里（防新增指标忘下发）。"""
    summary = buildSummary([_fact("e1", attempts=(_attempt(),))])
    produced = {entry["key"] for entry in summary["groups"][0]["metrics"]}
    assert produced == {definition.key for definition in METRIC_DEFINITIONS}
    assert {item["key"] for item in metricDictionary()} == produced


def test_分页切分不改变总量() -> None:
    facts = [_fact(f"e{index}", attempts=(_attempt(),)) for index in range(5)]
    page = buildExecutionList(facts, offset=0, limit=2)
    assert page["total"] == 5
    assert len(page["rows"]) == 2


def test_导出CSV与明细同源同口径且不含正文() -> None:
    """导出复用明细（脱敏 + 显式降级列），行尾用 \\n（非 CRLF）。"""
    from app.services.ops_metrics.service import buildExecutionCsv

    fact = _fact(
        "e1",
        has_sql=True,
        degradation_known=True,
        degradation_degraded=True,
        degradation_reasons=("STATIC_DATASET_NO_REFRESH",),
        attempts=(_attempt(),),
    )
    text = buildExecutionCsv([fact], scopeLabel="admin")
    assert "\r" not in text
    lines = text.strip().split("\n")
    assert lines[0] == "scope,admin"
    assert "degradationKnown" in lines[1]
    assert "e1" in lines[2]
    assert "DEGRADED" in lines[2]
    assert "STATIC_DATASET_NO_REFRESH" in lines[2]
    for forbidden in ("content", "question", "comment"):
        assert forbidden not in lines[1]


def test_percentile口径稳定() -> None:
    assert percentile([], 0.5) is None
    assert percentile([10], 0.95) == 10.0
    assert percentile([0, 10], 0.5) == 5.0
    assert percentile([0, 10], 0.95) == pytest.approx(9.5)


# ---------------------------------------------------------------------------
# V1.5.2：显式降级契约读取（A1 runContract.degradation）
# ---------------------------------------------------------------------------


def test_explicitDegradation读取显式契约并区分历史未知() -> None:
    explicit = {
        "runContract": {
            "unknown": False,
            "degradation": {
                "known": True,
                "degraded": True,
                "reasons": ["UNIFIED_QUERY_NOT_BOUND", "ANSWER_LLM_UNAVAILABLE"],
            },
        }
    }
    assert explicitDegradation(explicit) == (
        True,
        True,
        ("UNIFIED_QUERY_NOT_BOUND", "ANSWER_LLM_UNAVAILABLE"),
    )
    notDegraded = {
        "runContract": {
            "unknown": False,
            "degradation": {"known": True, "degraded": False, "reasons": []},
        }
    }
    assert explicitDegradation(notDegraded) == (True, False, ())
    legacy = {"runContract": {"unknown": True, "degradation": {"known": False}}}
    assert explicitDegradation(legacy) == (False, False, ())
    # 缺契约 / 非 dict / None ⇒ 历史未知（不推断）。
    assert explicitDegradation({"status": "OK"}) == (False, False, ())
    assert explicitDegradation(None) == (False, False, ())
    assert explicitDegradation("not-a-dict") == (False, False, ())
    # known=true 但 degraded 不是布尔（契约残缺）⇒ 仍按未知，不冒充未降级。
    malformed = {"runContract": {"degradation": {"known": True, "degraded": None}}}
    assert explicitDegradation(malformed) == (False, False, ())
