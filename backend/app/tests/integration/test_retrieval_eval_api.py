"""A5 检索评估只读 API（列表 / 详情 / 对比）+ 双注册（真实 PostgreSQL）。

覆盖 brief 的六类用例：

1. 列表：run_at 倒序、``limit`` 生效、camelCase 字段齐全（不含 failures）；
2. 详情：同上 + ``failures``；不存在的 id ⇒ 404；
3. 对比：``deltas`` 的方向为 ``b - a``（正 = 改善），a/b 两侧快照齐全；
4. 对比：任一 id 不存在 ⇒ 404（不因另一侧存在而放行）；
5. 空表 ⇒ ``[]``（不是 404）；
6. 未认证（无效 Bearer）⇒ 401。

数据按 Task 1 的同一 ORM 模型直插（``RetrievalEvalRun``），不经 run_eval；
检索/语料/前端均不在本任务范围内。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import RetrievalEvalRun

_BASE = "/api/v1/retrieval-evals"

#: stub 认证头（dev/test）；只读端点不区分角色，admin 仅用于贴近页面使用方。
ADMIN = {"X-User-Id": "retrieval-eval-admin", "X-User-Roles": "admin"}


def _metrics(**overrides: float | None) -> dict:
    """五项指标 + sampleCount 的完整快照（比对只取 METRIC_KEYS 五项）。"""
    base: dict[str, float | None] = {
        "hitAt3": 0.5,
        "hitAt5": 0.5,
        "mrr": 0.5,
        "pageHitRate": 0.5,
        "negativeRejectRate": 0.5,
        "sampleCount": 10,
    }
    base.update(overrides)
    return base


def _run(
    *,
    run_at: datetime,
    golden_version: int = 7,
    metrics: dict | None = None,
    passed: bool = True,
    failures: dict | None = None,
    duration_ms: int = 1234,
) -> RetrievalEvalRun:
    return RetrievalEvalRun(
        run_at=run_at,
        golden_version=golden_version,
        git_sha=None,
        case_count=12,
        corpus_doc_count=3,
        metrics=metrics or _metrics(),
        passed=passed,
        failures=failures,
        duration_ms=duration_ms,
    )


async def _seed(session: AsyncSession, *runs: RetrievalEvalRun) -> list[int]:
    session.add_all(runs)
    await session.commit()
    return [run.id for run in runs]


def _runAt(offsetMinutes: int) -> datetime:
    return datetime(2026, 11, 29, 8, 0, tzinfo=UTC) + timedelta(
        minutes=offsetMinutes
    )


# ---------------------------------------------------------------------------
# 列表
# ---------------------------------------------------------------------------


async def test_list_runs_desc_order_and_limit(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    # Arrange：三行，run_at 依次递增
    older = _run(run_at=_runAt(0), duration_ms=100)
    middle = _run(run_at=_runAt(10), duration_ms=200)
    newest = _run(run_at=_runAt(20), duration_ms=300)
    await _seed(dbSession, older, middle, newest)

    # Act
    resp = await client.get(_BASE, headers=ADMIN)

    # Assert：run_at 倒序 + 字段集（列表不含 failures）
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert [row["durationMs"] for row in body] == [300, 200, 100]
    first = body[0]
    assert set(first) == {
        "id",
        "runAt",
        "goldenVersion",
        "gitSha",
        "caseCount",
        "corpusDocCount",
        "metrics",
        "passed",
        "durationMs",
    }
    assert first["runAt"] == _runAt(20).isoformat()
    assert first["metrics"]["hitAt3"] == 0.5
    assert first["passed"] is True

    # Act：limit 截断
    limited = await client.get(_BASE, params={"limit": 2}, headers=ADMIN)

    # Assert
    assert limited.status_code == 200, limited.text
    assert [row["durationMs"] for row in limited.json()] == [300, 200]


async def test_list_empty_table_returns_empty_list(
    client: AsyncClient,
) -> None:
    resp = await client.get(_BASE, headers=ADMIN)

    assert resp.status_code == 200, resp.text
    assert resp.json() == []


async def test_list_limit_out_of_range_is_422(
    client: AsyncClient,
) -> None:
    resp = await client.get(_BASE, params={"limit": 201}, headers=ADMIN)

    assert resp.status_code == 422, resp.text


# ---------------------------------------------------------------------------
# 详情
# ---------------------------------------------------------------------------


async def test_detail_includes_failures(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    # Arrange
    failures = {
        "metrics": {"mrr": {"actual": 0.4, "threshold": 0.6}},
        "cases": ["DOC-EVAL-T9"],
    }
    run = _run(run_at=_runAt(0), passed=False, failures=failures)
    [runId] = await _seed(dbSession, run)

    # Act
    resp = await client.get(f"{_BASE}/{runId}", headers=ADMIN)

    # Assert
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["id"] == runId
    assert body["passed"] is False
    assert body["failures"] == failures
    assert body["runAt"] == _runAt(0).isoformat()


async def test_detail_missing_id_404(
    client: AsyncClient,
) -> None:
    resp = await client.get(f"{_BASE}/987654321", headers=ADMIN)

    assert resp.status_code == 404, resp.text


# ---------------------------------------------------------------------------
# 对比
# ---------------------------------------------------------------------------


async def test_compare_delta_is_b_minus_a(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    # Arrange：a 较差、b 较好 ⇒ hitAt3 的 delta 应为 +0.2
    runA = _run(run_at=_runAt(0), metrics=_metrics(hitAt3=0.5, mrr=0.4))
    runB = _run(run_at=_runAt(10), metrics=_metrics(hitAt3=0.7, mrr=0.6))
    aId, bId = await _seed(dbSession, runA, runB)

    # Act
    resp = await client.get(_BASE + "/compare", params={"a": aId, "b": bId}, headers=ADMIN)

    # Assert
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["a"]["id"] == aId
    assert body["b"]["id"] == bId
    deltas = {row["metric"]: row for row in body["deltas"]}
    assert deltas["hitAt3"]["a"] == 0.5
    assert deltas["hitAt3"]["b"] == 0.7
    assert deltas["hitAt3"]["delta"] == pytest.approx(0.2)
    assert deltas["mrr"]["delta"] == pytest.approx(0.2)
    # 未变化的指标 delta 为 0
    assert deltas["hitAt5"]["delta"] == 0.0


async def test_compare_missing_either_run_404(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    # Arrange：只有 a 存在
    runA = _run(run_at=_runAt(0))
    [aId] = await _seed(dbSession, runA)
    missingId = 987654321

    # Act：b 不存在
    missingB = await client.get(
        _BASE + "/compare", params={"a": aId, "b": missingId}, headers=ADMIN
    )
    # Act：a 不存在
    missingA = await client.get(
        _BASE + "/compare", params={"a": missingId, "b": aId}, headers=ADMIN
    )

    # Assert：任一缺失都 404（不因另一侧存在而放行）
    assert missingB.status_code == 404, missingB.text
    assert missingA.status_code == 404, missingA.text


# ---------------------------------------------------------------------------
# 鉴权
# ---------------------------------------------------------------------------


async def test_invalid_bearer_token_401(
    client: AsyncClient,
) -> None:
    """无法确认身份的凭据 ⇒ 401（只读端点也要求登录）。"""
    resp = await client.get(
        _BASE, headers={"Authorization": "Bearer not-a-real-token"}
    )

    assert resp.status_code == 401, resp.text
