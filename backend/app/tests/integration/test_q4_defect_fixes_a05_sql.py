"""Q4 第四批缺陷修复集成验收（A05 · 正式驱动数据题 SQL 已注入并真实执行）。

真实 PostgreSQL + 采购夹具表（`v14a05_proc.proc_order_line`，只读守卫执行）。
不调用模型：只证明 `fusionSampleFromCase` 派生 SQL 在真实库读出与夹具期望一致的
可见行（D-Q4A05-01 的「数据面接线」证据）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.tests._pg_support import resolveTestDatabaseUrl
from scripts.eval.fusion.procurement_db_fixture import seedProcurementFixture
from scripts.eval.fusion.v15_runner_docs import _executeSampleSql
from scripts.eval.fusion.v152_formal_run import fusionSampleFromCase

pytestmark = pytest.mark.asyncio

_CASES = (
    Path(__file__).resolve().parents[3]
    / "scripts"
    / "eval"
    / "fixtures"
    / "fusion"
    / "cases.jsonl"
)


def _case(caseId: str) -> dict:
    for line in _CASES.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        payload = json.loads(line)
        if payload.get("case_id") == caseId:
            return payload
    raise AssertionError(caseId)


async def test_formal_data_sql_executes_and_matches_fixture_scope() -> None:
    url = resolveTestDatabaseUrl()
    await seedProcurementFixture(url)
    expectations = (
        ("FUSION-001", 2, 60),  # A 组织：D1 + D6
        ("FUSION-003", 3, 140),  # A+B：再含 D5
        ("FUSION-012", 1, 30),  # 采购员甲可见：仅 D1
    )
    for caseId, rowCount, units in expectations:
        sample = fusionSampleFromCase(_case(caseId))
        assert sample.hasDataQuery is True, caseId
        rows = await _executeSampleSql(url, sample)
        overdue = [row for row in rows if row.get("is_overdue")]
        assert len(overdue) == rowCount, (caseId, rows)
        assert sum(int(row["net_open"]) for row in overdue) == units, caseId

    for caseId in ("FUSION-013", "FUSION-027", "FUSION-040"):
        assert fusionSampleFromCase(_case(caseId)).hasDataQuery is False, caseId
