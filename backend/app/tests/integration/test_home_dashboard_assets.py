"""批 6 T3：首页聚合 service 集成测试（真实 PostgreSQL，禁 sqlite）。

覆盖六块统计的**真库**行为：
- 本体资产归属（含未归属桶 / 合计行）与两条裁决（脏值过滤 / 多 owner 并集）；
- 可见数据源判定（角色 + 停用源）；
- 文档数（密级范围）、质量问题两类分列、近期提问两源合并、流程待办降级。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import (
    DataQualityViolationSample,
    DataSource,
    DocumentCatalog,
    EvaluationReport,
    KpiCatalog,
    OntologyClass,
    OntologyJoin,
    OntologyProperty,
    OntologyRelation,
    SchemaCache,
    SessionMessage,
)
from app.domain.procurement_copilot_models import (
    ProcurementCopilotConversation,
    ProcurementCopilotTurn,
)
from app.services.home_dashboard_service import (
    collectDocumentCount,
    collectOntologyAssets,
    collectPendingApprovals,
    collectQualityIssueCounts,
    collectRecentQuestions,
    resolveVisibleDatasourceIds,
)
from app.services.home_dashboard_sql import selectClassSetCounts

# ---------------------------------------------------------------------------
# 造数辅助
# ---------------------------------------------------------------------------


async def _seedDatasource(
    db: AsyncSession,
    *,
    name: str,
    visibleRoles: str | None = None,
    isActive: bool = True,
) -> DataSource:
    ds = DataSource(
        name=name,
        type="mysql",
        host="h",
        port=3306,
        database_name="d",
        username="u",
        password_encrypted="x",
        is_active=isActive,
        visible_roles=visibleRoles,
    )
    db.add(ds)
    await db.flush()
    return ds


async def _seedSchemaCache(
    db: AsyncSession,
    *,
    datasourceId: int,
    schemaName: str,
    schemaData: list,
) -> SchemaCache:
    row = SchemaCache(
        datasource_id=datasourceId,
        schema_name=schemaName,
        schema_data=schemaData,
        schema_version="v1",
    )
    db.add(row)
    await db.flush()
    return row


async def _seedClass(
    db: AsyncSession, *, className: str, sourceTable: str | None
) -> OntologyClass:
    cls = OntologyClass(class_name=className, source_table=sourceTable)
    db.add(cls)
    await db.flush()
    return cls


async def _seedProperty(
    db: AsyncSession, *, classId: int, propertyName: str
) -> OntologyProperty:
    prop = OntologyProperty(
        class_id=classId,
        property_name=propertyName,
        data_type="STRING",
    )
    db.add(prop)
    await db.flush()
    return prop


def _table(name: str, owner: str = "", columns: list | None = None) -> dict:
    return {
        "table_name": name,
        "owner": owner,
        "columns": columns if columns is not None else [{"column_name": "C1"}],
    }


# ---------------------------------------------------------------------------
# 本体资产归属
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_collects_assets_per_datasource_and_unbound(
    dbSession: AsyncSession,
) -> None:
    """本体按 schema_cache 表名归属到数据源；未命中者进 unbound 桶。"""
    ds = await _seedDatasource(dbSession, name="home-test-ds")
    await _seedSchemaCache(
        dbSession,
        datasourceId=ds.id,
        schemaName="",
        schemaData=[_table("T1")],
    )
    cls = await _seedClass(dbSession, className="HomeTestClass", sourceTable="t1")
    await _seedProperty(dbSession, classId=cls.id, propertyName="p1")
    await dbSession.commit()

    assets = await collectOntologyAssets(dbSession, datasourceIds=[ds.id])

    row = next(r for r in assets["rows"] if r["datasourceId"] == ds.id)
    assert row["classCount"] == 1
    assert row["propertyCount"] == 1
    assert row["datasourceName"] == "home-test-ds"
    assert row["attribution"] == "SCHEMA_MATCH"
    assert assets["totals"]["classCount"] >= 1


@pytest.mark.asyncio
async def test_unbound_bucket_excludes_entities_of_other_datasources(
    dbSession: AsyncSession,
) -> None:
    """未归属桶 = 全部有效类 − ∪(所有**存在**数据源的 C(ds))。

    ⇒ 绑定在**不可见**数据源 / **停用**数据源上的类**不进**未归属桶
    （未归属桶对所有用户口径一致，且不含不可见数据源的计数）。
    """
    # 基线（种子已写入若干本体类 ⇒ 断言一律用**增量**，不写死绝对值）。
    baseline = await collectOntologyAssets(dbSession, datasourceIds=[])

    visible = await _seedDatasource(dbSession, name="home-scope-visible")
    invisible = await _seedDatasource(dbSession, name="home-scope-invisible")
    inactive = await _seedDatasource(
        dbSession, name="home-scope-inactive", isActive=False
    )
    for datasource, table in (
        (visible, "HOME_SCOPE_VISIBLE"),
        (invisible, "HOME_SCOPE_INVISIBLE"),
        (inactive, "HOME_SCOPE_INACTIVE"),
    ):
        await _seedSchemaCache(
            dbSession,
            datasourceId=datasource.id,
            schemaName="",
            schemaData=[_table(table)],
        )
    await _seedClass(
        dbSession, className="HomeScopeVisible", sourceTable="home_scope_visible"
    )
    await _seedClass(
        dbSession, className="HomeScopeInvisible", sourceTable="home_scope_invisible"
    )
    await _seedClass(
        dbSession, className="HomeScopeInactive", sourceTable="home_scope_inactive"
    )
    await _seedClass(dbSession, className="HomeScopeOrphan", sourceTable=None)
    await dbSession.commit()

    assets = await collectOntologyAssets(dbSession, datasourceIds=[visible.id])

    rows = assets["rows"]
    assert [row["datasourceId"] for row in rows] == [visible.id]
    assert rows[0]["classCount"] == 1
    # 未归属桶只装「没绑到任何存在数据源」的类（增量 = 1：source_table 为空那个）。
    assert assets["unbound"]["classCount"] - baseline["unbound"]["classCount"] == 1
    assert assets["totals"]["classCount"] - baseline["totals"]["classCount"] == 4
    # 增量口径（**不依赖种子的绝对状态**）：不可见 / 停用数据源带走的实体数 = 2。
    rowSum = sum(row["classCount"] for row in rows)
    deltaTotals = assets["totals"]["classCount"] - baseline["totals"]["classCount"]
    deltaUnbound = (
        assets["unbound"]["classCount"] - baseline["unbound"]["classCount"]
    )
    assert deltaTotals - (rowSum + deltaUnbound) == 2


@pytest.mark.asyncio
async def test_same_physical_table_in_two_datasources_is_counted_per_row(
    dbSession: AsyncSession,
) -> None:
    """两个可见数据源有**同名物理表** ⇒ 同一个类在**两行各记一次**。

    ⚠️ 这是「各行之和」与「合计行」**不可相加**的原因（生产实证：THBI / ZJTH
    都有 ``PRECEIPT``）：``Σrows.classCount`` 可以 **>** ``totals.classCount``。
    未归属桶仍是「真·未归属」（该类已绑定 ⇒ 不进未归属桶）。
    """
    baseline = await collectOntologyAssets(dbSession, datasourceIds=[])

    first = await _seedDatasource(dbSession, name="home-same-table-1")
    second = await _seedDatasource(dbSession, name="home-same-table-2")
    for datasource in (first, second):
        await _seedSchemaCache(
            dbSession,
            datasourceId=datasource.id,
            schemaName="",
            schemaData=[_table("HOME_SAME_TABLE")],
        )
    await _seedClass(
        dbSession, className="HomeSameTableClass", sourceTable="home_same_table"
    )
    await dbSession.commit()

    assets = await collectOntologyAssets(dbSession, datasourceIds=[first.id, second.id])

    assert [row["classCount"] for row in assets["rows"]] == [1, 1]
    # 已绑定 ⇒ 不进未归属桶（增量 0）。
    assert assets["unbound"]["classCount"] - baseline["unbound"]["classCount"] == 0
    # 全库只多了一个类。
    assert assets["totals"]["classCount"] - baseline["totals"]["classCount"] == 1
    # ⚠️ 各行之和（增量 2）**大于**合计行（增量 1）—— 同一个类在两行各记一次。
    # ⇒ 「各行之和 / 未归属 / 合计」三者**不可相加**当合计（T8 须标注口径）。
    rowSum = sum(row["classCount"] for row in assets["rows"])
    assert rowSum == 2
    assert rowSum - (assets["totals"]["classCount"] - baseline["totals"]["classCount"]) == 1


@pytest.mark.asyncio
async def test_inactive_datasource_id_does_not_produce_a_row(
    dbSession: AsyncSession,
) -> None:
    """MINOR-4：函数内再兜一层 ``is_active`` ⇒ 传入停用源 id 时该源**不出行**。"""
    active = await _seedDatasource(dbSession, name="home-active-ds")
    inactive = await _seedDatasource(
        dbSession, name="home-passed-inactive", isActive=False
    )
    await dbSession.commit()

    assets = await collectOntologyAssets(
        dbSession, datasourceIds=[active.id, inactive.id]
    )

    assert [row["datasourceId"] for row in assets["rows"]] == [active.id]


@pytest.mark.asyncio
async def test_class_set_counts_bind_parameter_count_is_class_count_independent(
    dbSession: AsyncSession,
) -> None:
    """IMPORTANT-2：类 id 集合用**单个数组参数** ⇒ 6000 个 id 也不炸。

    旧实现用 ``in_(ids)``（展开成 N 个占位符 × 6 处 ⇒ 6N 个参数）⇒ asyncpg
    单查询参数上限 32767 ⇒ 类数 > 5461 时首页聚合 500。
    """
    # ⚠️ 用**高位 id 区间**（10^12 起）：class id 是 serial（实际 < 10^6）⇒ 绝无可能
    # 与种子行相撞 ⇒ 计数恒 0 的断言**不依赖种子的绝对状态**。
    fakeIds = list(range(10**12, 10**12 + 6001))
    statement = selectClassSetCounts(fakeIds)
    # 一个占位符 ⇒ 参数数与类数无关。
    assert len(statement.compile().params) == 1

    row = (await dbSession.execute(statement)).one()
    assert int(row.property_count) == 0
    assert int(row.metric_count) == 0
    assert int(row.join_count) == 0
    assert int(row.relation_count) == 0


@pytest.mark.asyncio
async def test_multi_owner_schema_rows_are_unioned(
    dbSession: AsyncSession,
) -> None:
    """裁决 2：一个数据源的**多个 owner 缓存行**取并集 ⇒ 限定名类也能归属。"""
    ds = await _seedDatasource(dbSession, name="home-multi-owner-ds")
    await _seedSchemaCache(
        dbSession,
        datasourceId=ds.id,
        schemaName="OWNER_A",
        schemaData=[_table("T_A", owner="OWNER_A")],
    )
    await _seedSchemaCache(
        dbSession,
        datasourceId=ds.id,
        schemaName="OWNER_B",
        schemaData=[_table("T_B", owner="OWNER_B")],
    )
    await _seedClass(dbSession, className="HomeOwnerBClass", sourceTable="OWNER_B.T_B")
    await dbSession.commit()

    assets = await collectOntologyAssets(dbSession, datasourceIds=[ds.id])

    row = next(r for r in assets["rows"] if r["datasourceId"] == ds.id)
    assert row["classCount"] == 1


@pytest.mark.asyncio
async def test_dirty_schema_data_does_not_break_aggregation(
    dbSession: AsyncSession,
) -> None:
    """裁决 1：脏 JSONB 行（非 dict 表条目 / 非 dict 列 / 非 str 列名）不得炸首页。"""
    ds = await _seedDatasource(dbSession, name="home-dirty-ds")
    await _seedSchemaCache(
        dbSession,
        datasourceId=ds.id,
        schemaName="",
        schemaData=[
            "not-a-dict",
            42,
            None,
            {"table_name": 123, "columns": []},
            {"table_name": "T_DIRTY", "columns": ["oops", 7, {"column_name": 999}]},
            _table("T_CLEAN"),
        ],
    )
    await _seedClass(dbSession, className="HomeDirtyClass", sourceTable="t_clean")
    await dbSession.commit()

    assets = await collectOntologyAssets(dbSession, datasourceIds=[ds.id])

    row = next(r for r in assets["rows"] if r["datasourceId"] == ds.id)
    assert row["classCount"] == 1


@pytest.mark.asyncio
async def test_asset_rows_include_join_relation_and_kpi_counts(
    dbSession: AsyncSession,
) -> None:
    """关联 / 语义关系 / KPI 三档计数都要真算（不是占位 0）。"""
    ds = await _seedDatasource(dbSession, name="home-join-ds")
    await _seedSchemaCache(
        dbSession,
        datasourceId=ds.id,
        schemaName="",
        schemaData=[_table("T_JOIN")],
    )
    clsA = await _seedClass(dbSession, className="HomeJoinA", sourceTable="t_join")
    clsB = await _seedClass(dbSession, className="HomeJoinB", sourceTable="t_join")
    dbSession.add(
        OntologyJoin(
            source_class_id=clsA.id,
            source_columns=["K1"],
            target_class_id=clsB.id,
            target_columns=["ID"],
            join_key="home-join-1",
        )
    )
    dbSession.add(
        OntologyRelation(
            source_class_id=clsA.id,
            target_class_id=clsB.id,
            relation_type="RELATED_TO",
        )
    )
    dbSession.add(
        KpiCatalog(kpi_code="HOME-KPI-1", kpi_name="home kpi", datasource_id=ds.id)
    )
    await dbSession.commit()

    assets = await collectOntologyAssets(dbSession, datasourceIds=[ds.id])

    row = next(r for r in assets["rows"] if r["datasourceId"] == ds.id)
    assert row["classCount"] == 2
    assert row["joinCount"] == 1
    assert row["relationCount"] == 1
    assert row["kpiCount"] == 1
    assert assets["totals"]["kpiCount"] >= 1


# ---------------------------------------------------------------------------
# 可见数据源判定
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_resolve_visible_datasource_ids_applies_role_and_active_filters(
    dbSession: AsyncSession,
) -> None:
    """空 visible_roles ⇒ 全员可见；角色命中 ⇒ 可见；停用源 ⇒ 恒不可见。"""
    everyone = await _seedDatasource(dbSession, name="home-visible-all")
    buyer = await _seedDatasource(
        dbSession, name="home-visible-buyer", visibleRoles="buyer"
    )
    other = await _seedDatasource(
        dbSession, name="home-visible-other", visibleRoles="auditor"
    )
    await _seedDatasource(
        dbSession, name="home-inactive", visibleRoles="buyer", isActive=False
    )
    await dbSession.commit()

    visible = await resolveVisibleDatasourceIds(
        dbSession, roleCodes=["buyer"], isAdmin=False
    )
    assert set(visible) == {everyone.id, buyer.id}

    adminVisible = await resolveVisibleDatasourceIds(
        dbSession, roleCodes=["buyer"], isAdmin=True
    )
    # admin 恒可见全部**活跃**数据源（停用源对 admin 同样不可见）。
    assert set(adminVisible) == {everyone.id, buyer.id, other.id}


# ---------------------------------------------------------------------------
# 文档数 / 质量问题 / 近期提问 / 待办
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_collect_document_count_respects_clearance_levels(
    dbSession: AsyncSession,
) -> None:
    """文档数按密级范围计数；空密级列表 ⇒ 0。"""
    for index, level in enumerate(("L1", "L2")):
        dbSession.add(
            DocumentCatalog(
                document_id=f"HOME-DOC-{index}",
                document_name=f"doc-{index}",
                document_type="CONTRACT",
                security_level=level,
            )
        )
    await dbSession.commit()

    assert await collectDocumentCount(dbSession, clearanceLevels=[]) == 0
    assert await collectDocumentCount(dbSession, clearanceLevels=["L1"]) == 1
    assert await collectDocumentCount(dbSession, clearanceLevels=["L1", "L2"]) == 2


@pytest.mark.asyncio
async def test_collect_quality_issue_counts_splits_two_kinds(
    dbSession: AsyncSession,
) -> None:
    """质量问题两类分列 + 合计。"""
    now = datetime.now(UTC)
    report = EvaluationReport(
        name="home-dq-report",
        time_window_start=now - timedelta(days=1),
        time_window_end=now,
        created_by="home-test",
        # 显式给全 JSONB 列：ORM 声明了 server_default ⇒ 省略即不进 INSERT，
        # 而真实库该列没有默认值（ORM⇄迁移漂移，**不在本任务范围**）⇒ 必须显式填。
        class_ids=[],
        rule_ids=[],
        tags=[],
        snapshot={},
        snapshot_version=1,
        status="PUBLISHED",
    )
    dbSession.add(report)
    await dbSession.flush()
    dbSession.add(
        DataQualityViolationSample(
            report_id=report.id,
            rule_id=1,
            datasource_id=1,
            target_table="T1",
            total_violations=3,
            sample_size=10,
        )
    )
    await dbSession.commit()

    counts = await collectQualityIssueCounts(dbSession)

    assert counts["dqViolationCount"] == 3
    assert counts["workbookIssueCount"] == 0
    assert counts["total"] == 3


@pytest.mark.asyncio
async def test_collect_recent_questions_merges_chat_and_copilot(
    dbSession: AsyncSession,
) -> None:
    """两源合并；本人行可见；历史无主（user_id IS NULL）与他人行排除。"""
    now = datetime.now(UTC)
    dbSession.add(
        SessionMessage(
            session_id="s1",
            role="user",
            content="我的问题",
            channel="chat",
            user_id="home-user",
            created_time=now,
        )
    )
    dbSession.add(
        SessionMessage(
            session_id="s2",
            role="user",
            content="公共区问题",
            channel="doc_qa",
            user_id=None,
            created_time=now - timedelta(minutes=1),
        )
    )
    dbSession.add(
        SessionMessage(
            session_id="s3",
            role="user",
            content="别人的问题",
            channel="chat",
            user_id="other-user",
            created_time=now,
        )
    )
    dbSession.add(
        SessionMessage(
            session_id="s4",
            role="user",
            content="wiki 渠道问题",
            channel="wiki_qa",
            user_id="home-user",
            created_time=now,
        )
    )
    conversationId = uuid.uuid4()
    dbSession.add(
        ProcurementCopilotConversation(
            conversation_id=conversationId,
            created_by="home-user",
            agent_code="home-agent",
            model_config_id=1,
        )
    )
    await dbSession.flush()
    dbSession.add(
        ProcurementCopilotTurn(
            conversation_id=conversationId,
            seq=1,
            question="催货问题",
            run_id=str(uuid.uuid4()),
            created_time=now,
        )
    )
    await dbSession.commit()

    items = await collectRecentQuestions(dbSession, userId="home-user", limit=10)

    questions = {item["question"] for item in items}
    assert "我的问题" in questions
    # P0-08：历史无主（NULL 归属）不再作为「公共区」呈现
    assert "公共区问题" not in questions
    assert "催货问题" in questions
    assert "别人的问题" not in questions
    assert "wiki 渠道问题" not in questions
    sources = {item["source"] for item in items}
    assert sources == {"CHAT", "COPILOT"}
    for item in items:
        assert set(item) == {
            "source",
            "question",
            "askedAt",
            "conversationId",
            "linkUrl",
        }


@pytest.mark.asyncio
async def test_collect_pending_approvals_degrades_without_verified_identity(
    dbSession: AsyncSession,
) -> None:
    """未实名 ⇒ 降级不抛异常（首页不展示待办，而不是 500）。"""
    result = await collectPendingApprovals(
        dbSession,
        actor="home-user",
        roles=["buyer"],
        isRealIdentity=False,
        limit=5,
    )
    assert result == {"items": [], "total": 0, "available": False}


@pytest.mark.asyncio
async def test_collect_pending_approvals_with_verified_identity_returns_shape(
    dbSession: AsyncSession,
) -> None:
    """已实名 ⇒ available=True，条目形状固定（无待办时 items 为空）。"""
    result = await collectPendingApprovals(
        dbSession,
        actor="home-user",
        roles=["buyer"],
        isRealIdentity=True,
        limit=5,
    )
    assert result["available"] is True
    assert result["total"] >= 0
    for item in result["items"]:
        assert set(item) == {"id", "title", "dueAt", "linkUrl", "type"}
        assert item["type"] == "APPROVAL"
        assert item["linkUrl"] == "/workflow/approvals"


@pytest.mark.asyncio
async def test_home_dashboard_service_never_writes(
    dbSession: AsyncSession,
) -> None:
    """只读保证：聚合前后本体类行数不变（本模块不写任何表）。"""
    before = (
        await dbSession.execute(sa.select(sa.func.count()).select_from(OntologyClass))
    ).scalar_one()
    ds = await _seedDatasource(dbSession, name="home-readonly-ds")
    await _seedSchemaCache(
        dbSession,
        datasourceId=ds.id,
        schemaName="",
        schemaData=[_table("T_RO")],
    )
    await dbSession.commit()

    await collectOntologyAssets(dbSession, datasourceIds=[ds.id])
    await collectQualityIssueCounts(dbSession)
    await collectDocumentCount(dbSession, clearanceLevels=["L1"])

    after = (
        await dbSession.execute(sa.select(sa.func.count()).select_from(OntologyClass))
    ).scalar_one()
    assert after == before
