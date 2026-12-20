"""P1-04 · V1.4「运行态语义编译」C06 / C07 单测（纯逻辑，不连库）。

- C06 确定性 KPI 编译（重复编译 SQL 一致、只读 / 分母守卫、方言差异）
- C07 多步计划与步骤号 / 执行号对齐（A02 上下文 + A03 stepExecutionScope）

真实 PostgreSQL 执行（C06）/ 多步落库（C07）见
``app/tests/integration/test_v14_p104_contract_api.py``。
"""

from __future__ import annotations

import ast
import uuid
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from app.services.execution_context import (
    ENTRY_CHAT_SYNC,
    currentExecutionContext,
    executionScope,
    newExecutionContext,
    stepExecutionScope,
)
from app.services.kpi_sql_compiler import compileMetricSql
from app.services.multi_step_persist_hooks import stepDependencyId
from app.services.nl2sql_semantic_guard import (
    checkShareInvariants,
    findShareDenominatorIssues,
)
from app.services.step_query_planner import StepQueryPlanner

# C06：确定性 KPI 编译 + 方言差异（真实 PG 执行见集成）
# ---------------------------------------------------------------------------


def _metricRows():
    from app.domain.models import OntologyClass, OntologyJoin, OntologyMetric, OntologyMetricSource

    metric = OntologyMetric(
        id=1,
        metric_name="overdue_open_qty",
        formula="SUM(OPEN_QTY)",
        metric_type="MEASURE",
        numerator_measure={
            "agg": "SUM",
            "expr": "OPEN_QTY",
            "filter": None,
            "class_id": 10,
        },
        target_class_id=10,
        execution_source="COMPILED",
        time_column="ORDER_DATE",
    )
    classes = [
        OntologyClass(id=10, class_name="PurchaseOrderLine", source_table="po_line"),
    ]
    sources = [OntologyMetricSource(metric_id=1, class_id=10, role="BASE")]
    joins: list[OntologyJoin] = []
    return metric, classes, sources, joins


def test_c04_c06_kpi_sql_compile_is_deterministic_and_read_only() -> None:
    from app.infrastructure.business_db_pool import _assert_read_only

    metric, classes, sources, joins = _metricRows()
    kwargs = dict(
        sources=sources,
        classes=classes,
        joins=joins,
        datasourceType="postgresql",
    )
    first = compileMetricSql(metric, **kwargs)
    second = compileMetricSql(metric, **kwargs)

    assert first.ok and second.ok
    assert first.sql == second.sql
    assert first.sql.startswith("SELECT ")
    _assert_read_only(first.sql)
    assert findShareDenominatorIssues(first.sql) == ()
    assert checkShareInvariants(None, [{"value": 1}]).violations == ()

    # 时间口径当前仅 oracle 支持确定性渲染（P4a D4；其余方言 fail-closed）
    scope = SimpleNamespace(
        matched="2026年1月",
        start=date(2026, 1, 1),
        end=date(2026, 2, 1),
        label="2026年1月",
        granularity="month",
    )
    oracleScope = compileMetricSql(
        metric,
        sources=sources,
        classes=classes,
        joins=joins,
        datasourceType="oracle",
        timeScope=scope,
    )
    pgScope = compileMetricSql(
        metric,
        sources=sources,
        classes=classes,
        joins=joins,
        datasourceType="postgresql",
        timeScope=scope,
    )
    assert oracleScope.ok and "DATE '2026-01-01'" in oracleScope.sql
    assert pgScope.ok is False
    assert pgScope.reason == "compiled_time_scope_unsupported"


def test_c06_dialect_compilation_differs_as_expected() -> None:
    metric, classes, sources, joins = _metricRows()
    pg = compileMetricSql(
        metric, sources=sources, classes=classes, joins=joins, datasourceType="postgresql"
    )
    mysql = compileMetricSql(
        metric, sources=sources, classes=classes, joins=joins, datasourceType="mysql"
    )
    oracle = compileMetricSql(
        metric, sources=sources, classes=classes, joins=joins, datasourceType="oracle"
    )
    unknown = compileMetricSql(
        metric, sources=sources, classes=classes, joins=joins, datasourceType="sqlite"
    )

    assert pg.ok and mysql.ok and oracle.ok
    assert '"OPEN_QTY"' in pg.sql
    assert "`OPEN_QTY`" in mysql.sql
    assert '"OPEN_QTY"' in oracle.sql
    assert unknown.ok is False
    assert unknown.reason == "compiled_dialect_unsupported"


# ---------------------------------------------------------------------------
# C07：多步计划与步骤号 / 执行号对齐（A02 上下文 + A03 stepExecutionScope）
# ---------------------------------------------------------------------------


def test_c07_multistep_plan_step_ids_align_with_execution_context() -> None:
    plan = StepQueryPlanner().rule_based_split(
        "第一步统计逾期未交数量，第二步按供应商汇总"
    )
    assert plan is not None
    assert [step.index for step in plan.steps] == [0, 1, 2]
    assert [step.aggregation_only for step in plan.steps] == [False, False, True]
    dataSteps = list(plan.data_steps)
    assert [step.index for step in dataSteps] == [0, 1]

    executionId = uuid.uuid4()
    stepRows = {
        0: SimpleNamespace(id=uuid.uuid4()),
        1: SimpleNamespace(id=uuid.uuid4()),
    }
    depIds = [
        stepDependencyId(str(executionId), stepRows.get(step.index), step.index)
        for step in dataSteps
    ]
    assert depIds == [str(stepRows[0].id), str(stepRows[1].id)]
    assert len(set(depIds)) == 2

    ctx = newExecutionContext(
        entry=ENTRY_CHAT_SYNC,
        sessionId="s-p104",
        executionId=executionId,
    )
    with executionScope(ctx):
        for stepId in depIds:
            with stepExecutionScope(stepId):
                current = currentExecutionContext()
                assert current is not None
                assert current.executionId == executionId  # 执行号不变（A02）
                assert current.stepId == stepId  # 步骤号可定位（A03）
        assert currentExecutionContext().stepId is None


def test_c07_both_multistep_entrypoints_wire_step_scope_and_dependency() -> None:
    """生产两条多步入口都把 stepDependencyScope / stepExecutionScope 接进步骤循环。"""
    servicesDir = Path(__file__).resolve().parents[2] / "services"
    for filename in ("chat_multistep.py", "chat_stream_multistep.py"):
        tree = ast.parse(
            (servicesDir / filename).read_text(encoding="utf-8"),
            filename=filename,
        )
        called = {
            node.func.id
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }
        assert {"stepDependencyId", "stepDependencyScope", "stepExecutionScope"} <= called, (
            filename,
            called,
        )
        # stepExecutionScope 必须由一个条件表达式守卫（默认 legacy 时零行为变化）
        guarded = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.IfExp)
            and isinstance(node.body, ast.Call)
            and isinstance(node.body.func, ast.Name)
            and node.body.func.id == "stepExecutionScope"
        ]
        assert guarded, f"{filename} 的 stepExecutionScope 未受开关守卫"
