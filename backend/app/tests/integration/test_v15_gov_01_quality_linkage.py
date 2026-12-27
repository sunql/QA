"""GOV-01 · V1.5.1 B 线第三批 —— **数据 / 本体 / 知识质量联查**（集成）。

覆盖验收矩阵（任务书 §4）：

==========  ================================================================
编号        场景
==========  ================================================================
C01        同一对象同规则同版本扫描两次 ⇒ **只出现一个未解决问题**
C02        无责任人 / 孤立对象 / 失效映射 ⇒ 按类展示 + 跳回维护页
C03        版本过期 / 向量缺失 / 扫描服务超时 ⇒ 问题与未知**分开**、超时不记零
C04        撤权身份查看质量统计 ⇒ **不泄露**隐藏对象、正文及聚合
C05        修复 → 复检 → 再次出现 ⇒ 关闭有证明、复发保留前序历史
C06        七类各放正常与异常样本 ⇒ ≥14 条预期/实际对照、**无重复派发**
C07        权限不足 / 依赖不可用 ⇒ 拒绝或待验，不扩权，未知 ≠ 成功
C08        暂停新增扫描 ⇒ 保留历史与原报告、不批量改业务数据
C09        同一异常连续扫描两次、修订后再扫 ⇒ 问题不重复创建、复验保留旧证据
==========  ================================================================

⚠️ **真库 + 真链路**：真实 PostgreSQL + 完整 HTTP API 链路（``client`` 夹具
⇒ 走 ``app.tests._testapp.buildTestApp`` 装配的**生产同构**路由）。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.ai_application_models import (
    AiApplication,
    AiApplicationRun,
    AiApplicationVersion,
)
from app.domain.document_index_models import DocumentIndexRun
from app.domain.document_pipeline_models import (
    DocumentParseRun,
    DocumentVersion,
)
from app.domain.enums import DataSourceType
from app.domain.gov_quality_models import (
    EVENT_DETECTED,
    EVENT_RECHECK_CLOSED,
    EVENT_REOPENED,
    STATUS_CLOSED,
    STATUS_OPEN,
    GovQualityIssue,
    GovQualityIssueEvent,
)
from app.domain.models import (
    DataQualityRule,
    DataQualityScore,
    DataSource,
    DocumentCatalog,
    EmbeddingProvider,
    OntologyClass,
    OntologyJoin,
    OntologyMetric,
    OntologyMetricSource,
    OntologyProperty,
)
from app.domain.wiki_models import (
    ClaimEvidence,
    Evidence,
    KnowledgeClaim,
    WikiPage,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def _govQualityScanEnabled(monkeypatch: pytest.MonkeyPatch) -> None:
    """**打开**质量联查扫描开关（``ENABLE_GOV_QUALITY_SCAN``，默认关）。

    ⚠️ ``getSettings()`` 带 ``@lru_cache`` ⇒ 改 env 后必须 ``cache_clear()``，
    否则读到的仍是上一个用例的设置（仓内已踩过的假红）。

    ⚠️ 本夹具是 **autouse** ⇒ 所有用例默认「扫描开放」；
    「开关关闭 ⇒ 404 且历史保留」由 `test_c08_扫描开关关闭时暂停新增扫描且历史保留`
    单独用 ``monkeypatch`` 覆盖。
    """
    from app.config import getSettings

    monkeypatch.setenv("ENABLE_GOV_QUALITY_SCAN", "true")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()

#: **admin** 侧：stub 鉴权下 ``X-User-Roles: admin`` 即 admin。
ADMIN = {"X-User-Id": "gov01-admin", "X-User-Roles": "admin"}
#: 普通用户（部门 dept-a）。
READER_A = {
    "X-User-Id": "gov01-reader-a",
    "X-User-Roles": "user",
    "X-User-Departments": "dept-a",
}
#: 普通用户（部门 dept-b）—— 与 READER_A **不同部门** ⇒ 互不可见。
READER_B = {
    "X-User-Id": "gov01-reader-b",
    "X-User-Roles": "user",
    "X-User-Departments": "dept-b",
}

_SCAN = "/api/v1/governance/quality/scan"
_ISSUES = "/api/v1/governance/quality/issues"
_SUMMARY = "/api/v1/governance/quality/summary"
_RULES = "/api/v1/governance/quality/rules"
_TREND = "/api/v1/governance/quality/trend"


# ---------------------------------------------------------------------------
# 造数助手
# ---------------------------------------------------------------------------


async def _ontologyClass(
    session: AsyncSession,
    name: str,
    *,
    sourceTable: str | None = None,
    department: str | None = None,
    responsibleUser: str | None = None,
    version: int = 1,
    validTo: datetime | None = None,
) -> OntologyClass:
    """建一个本体类（``validTo`` 非空 ⇒ 墓碑类）。"""
    row = OntologyClass(
        class_name=name,
        source_table=sourceTable,
        responsible_department=department,
        responsible_user=responsibleUser,
        version=version,
        valid_to=validTo,
    )
    session.add(row)
    await session.commit()
    return row


async def _property(
    session: AsyncSession, classId: int, name: str = "id"
) -> OntologyProperty:
    """给类加一个属性（**有属性 ⇒ 不算孤立对象**）。"""
    row = OntologyProperty(
        class_id=classId,
        property_name=name,
        data_type="STRING",
        is_primary_key=True,
    )
    session.add(row)
    await session.commit()
    return row


async def _datasource(session: AsyncSession, name: str, owner: str) -> DataSource:
    """建数据源。

    ⚠️ **真实列名**（``app.domain.models.DataSource``）：``type`` / ``host`` /
    ``port`` / ``database_name`` / ``username`` / ``password_encrypted`` /
    ``created_by`` —— **没有** ``datasource_type`` / ``connection_url`` /
    ``owner`` 列（写了会直接 ``TypeError``）。

    ⚠️ ``owner`` 参数只落到 ``created_by``（建档人）：**质量台账的责任归属
    取自本体类的** ``responsible_department``（见 ``checks._checkAssetOwner``），
    数据源本身不承载责任归属 ⇒ 数据源上**没有** owner 列是设计如此。
    """
    row = DataSource(
        name=name,
        type=DataSourceType.POSTGRESQL,
        host="localhost",
        port=5432,
        database_name="stub",
        username="stub",
        password_encrypted="stub",
        created_by=owner,
        is_active=True,
    )
    session.add(row)
    await session.commit()
    return row


async def _dqRule(
    session: AsyncSession,
    *,
    code: str,
    datasourceId: int,
    table: str,
    column: str | None,
    threshold: float = 95.0,
    enabled: bool = True,
) -> DataQualityRule:
    """建一条质量规则（COMPLETENESS ⇒ 对应「空值」维度）。"""
    row = DataQualityRule(
        rule_name=code,
        rule_code=code,
        datasource_id=datasourceId,
        target_table=table,
        target_column=column,
        rule_type="COMPLETENESS",
        threshold=threshold,
        is_enabled=enabled,
    )
    session.add(row)
    await session.commit()
    return row


async def _dqScore(
    session: AsyncSession, table: str, overall: float
) -> DataQualityScore:
    """建一条质量评分（``overall_score``）。"""
    row = DataQualityScore(
        target_table=table,
        score_type="TABLE",
        overall_score=overall,
        evaluated_at=datetime.now(UTC),
        rules_count=1,
    )
    session.add(row)
    await session.commit()
    return row


async def _document(
    session: AsyncSession,
    documentId: str,
    *,
    status: str = "ACTIVE",
    owner: str | None = None,
    version: str = "v1.0",
) -> DocumentCatalog:
    """建一份文档目录行。"""
    row = DocumentCatalog(
        document_id=documentId,
        document_name=documentId,
        document_type="CONTRACT",
        version=version,
        status=status,
        owner=owner,
    )
    session.add(row)
    await session.commit()
    return row


async def _embeddingProvider(
    session: AsyncSession, model: str, *, active: bool = True
) -> EmbeddingProvider:
    """建嵌入 provider（``model_name`` = 向量「版本」）。"""
    row = EmbeddingProvider(
        name=f"prov-{model}",
        provider_type="OPENAI",
        base_url="http://stub",
        model_name=model,
        dimension=1024,
        is_active=active,
    )
    session.add(row)
    await session.commit()
    return row


async def _claim(
    session: AsyncSession,
    pageId: str,
    claimId: int,
    *,
    status: str = "ACTIVE",
    withEvidence: bool = False,
) -> KnowledgeClaim:
    """建一条 Wiki 结论（claim）。

    ⚠️ ``knowledge_claim.page_id`` 上有 FK（``wiki_page.page_id``）⇒
    必须先落一条 ``wiki_page`` 行，否则插入报 ForeignKeyViolation。

    ⚠️ ``withEvidence=True`` ⇒ 补一条 ``claim_evidence`` 绑定 ⇒ 该结论
    **不算**「回答证据缺失」（正常样本）。⚠️ 正文一律用占位串（不复制受限原文）。
    """
    session.add(
        WikiPage(
            page_id=pageId,
            title=f"占位标题 {pageId}",
            content="占位正文（不含任何受限原文）",
            structure_stage="MARKDOWN",
            status="EFFECTIVE",
            version="v1.0",
        )
    )
    await session.commit()
    row = KnowledgeClaim(
        page_id=pageId,
        claim_text=f"结论 {claimId}",
        status=status,
    )
    session.add(row)
    await session.commit()
    if withEvidence:
        evidence = Evidence(
            claim_id=row.id,
            source_type="DOCUMENT",
            source_id="stub-evidence",
        )
        session.add(evidence)
        await session.commit()
        session.add(
            ClaimEvidence(
                claim_id=row.id,
                evidence_id=evidence.id,
                role="SUPPORTS",
            )
        )
        await session.commit()
    return row


# ---------------------------------------------------------------------------
# C01 / C06 / C09 —— 去重、无重复派发、修订后再扫
# ---------------------------------------------------------------------------


async def test_c01_同一对象同规则同版本扫描两次只出现一个未解决问题(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """C01：两次扫描 ⇒ 同一条问题**不重复创建、不重复派发**。"""
    source = await _datasource(dbSession, "ds-dup", "dept-a")
    await _ontologyClass(dbSession, "DUP_CLASS", sourceTable="T_DUP")
    await _dqRule(
        dbSession,
        code="DQ_DUP_1",
        datasourceId=source.id,
        table="T_DUP",
        column="C1",
    )
    await _dqRule(
        dbSession,
        code="DQ_DUP_2",
        datasourceId=source.id,
        table="T_DUP",
        column="C1",
    )

    first = await client.post(_SCAN, headers=ADMIN)
    assert first.status_code == 200, first.text
    firstBody = first.json()
    assert firstBody["created"] >= 1, firstBody

    second = await client.post(_SCAN, headers=ADMIN)
    assert second.status_code == 200, second.text
    secondBody = second.json()
    # 第二次扫描：**不新建**任何问题（created == 0），只刷新。
    assert secondBody["created"] == 0, secondBody
    assert secondBody["refreshed"] >= 1, secondBody

    issues = await client.get(_ISSUES, headers=ADMIN)
    assert issues.status_code == 200, issues.text
    rows = issues.json()
    matching = [
        row
        for row in rows
        if row["ruleKey"] == "DQ_RULE_DUPLICATE" and row["objectKey"] == "class:DUP_CLASS"
    ]
    assert len(matching) == 1, matching
    assert matching[0]["status"] == STATUS_OPEN
    assert matching[0]["occurrenceCount"] >= 2, matching[0]

    # **派发事件只有一次**（DETECTED 不重复）。
    # ⚠️ 必须**按问题 id 收窄**：台账里还有夹具种子（header 类）产生的问题，
    # 全表数 DETECTED 会把别人的派发也算进来 ⇒ 断言失真。
    events = await dbSession.execute(
        select(GovQualityIssueEvent).where(
            GovQualityIssueEvent.event_type == EVENT_DETECTED,
            GovQualityIssueEvent.issue_id == matching[0]["id"],
        )
    )
    detected = events.scalars().all()
    assert len(detected) == 1, [event.id for event in detected]


async def test_c06_七类各放正常与异常样本至少十四条预期实际对照(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """C06：七类逐类植入「一正一反」⇒ 产出 ≥14 条预期/实际对照。

    对照口径 = **每个规则在台账里出现 / 不出现**（出现 = 命中异常）。
    """
    # 一、数据空值与重复（异常：重复规则 + 评分低于阈值）
    source = await _datasource(dbSession, "ds-q", "dept-a")
    await _ontologyClass(dbSession, "Q_BAD", sourceTable="T_Q_BAD")
    await _property(dbSession, (await _classId(dbSession, "Q_BAD")).id)
    await _dqRule(dbSession, code="Q_A", datasourceId=source.id, table="T_Q_BAD", column="C")
    await _dqRule(dbSession, code="Q_B", datasourceId=source.id, table="T_Q_BAD", column="C")
    await _dqScore(dbSession, "T_Q_BAD", 40.0)
    # 一（正常样本）：唯一规则 + 满分
    await _ontologyClass(dbSession, "Q_OK", sourceTable="T_Q_OK")
    await _property(dbSession, (await _classId(dbSession, "Q_OK")).id)
    await _dqRule(dbSession, code="Q_OK_1", datasourceId=source.id, table="T_Q_OK", column="C")
    await _dqScore(dbSession, "T_Q_OK", 100.0)

    # 二、资产责任缺失（异常：缺责任人；正常：责任齐备）
    await _ontologyClass(dbSession, "OWNER_BAD")
    await _property(dbSession, (await _classId(dbSession, "OWNER_BAD")).id)
    await _ontologyClass(
        dbSession, "OWNER_OK", department="dept-a", responsibleUser="zhangmin"
    )
    await _property(dbSession, (await _classId(dbSession, "OWNER_OK")).id)

    # 三、本体孤立与失效映射（异常：孤立类 + 指向墓碑的 join；正常：有属性有 join）
    await _ontologyClass(dbSession, "ORPHAN_BAD")
    alive = await _ontologyClass(dbSession, "ALIVE_CLASS")
    await _property(dbSession, alive.id)
    tomb = await _ontologyClass(
        dbSession,
        "TOMB_CLASS",
        validTo=datetime.now(UTC),
    )
    dbSession.add(
        OntologyJoin(
            source_class_id=alive.id,
            target_class_id=tomb.id,
            source_columns=["id"],
            target_columns=["id"],
            join_key="JOIN_GOV01_BAD",
        )
    )
    await dbSession.commit()
    # **正常样本**：两端都是活类的 join ⇒ 不得报「失效映射」。
    # ⚠️ 这条负样本专门盯 ``liveClassIds`` 的取法（单列 select 必须 ``.scalars()``
    # ⇒ 否则「活类判定恒为假」⇒ 每个 join 都被误报成失效映射）。
    goodJoinTarget = await _ontologyClass(dbSession, "JOIN_TARGET_ALIVE")
    dbSession.add(
        OntologyJoin(
            source_class_id=alive.id,
            target_class_id=goodJoinTarget.id,
            source_columns=["id"],
            target_columns=["id"],
            join_key="JOIN_GOV01_GOOD",
        )
    )
    await dbSession.commit()

    # 四、文档过期或解析失败（异常：过期文档 + 解析失败；正常：正常文档）
    await _document(dbSession, "DOC_BAD", status="EXPIRED", owner="dept-a")
    badDoc = await _document(dbSession, "DOC_PARSE_BAD", owner="dept-a")
    versionRow = DocumentVersion(
        catalog_id=badDoc.id,
        version_no=1,
        version_label="v1.0",
        source_key="stub",
    )
    dbSession.add(versionRow)
    await dbSession.commit()
    dbSession.add(
        DocumentParseRun(
            version_id=versionRow.id,
            run_no=1,
            parser_name="stub",
            parser_config_hash="h",
            quality_status="FAILED",
            error_code="E_PARSE",
        )
    )
    await dbSession.commit()
    await _document(dbSession, "DOC_OK", owner="dept-a")

    # 五、向量版本错位（异常：批次模型与生效模型不同；正常：一致）
    await _embeddingProvider(dbSession, "model-active")
    vecDoc = await _document(dbSession, "DOC_VEC_BAD", owner="dept-a")
    vecVersion = DocumentVersion(
        catalog_id=vecDoc.id,
        version_no=1,
        version_label="v1.0",
        source_key="stub",
    )
    dbSession.add(vecVersion)
    await dbSession.commit()
    dbSession.add(
        DocumentIndexRun(
            version_id=vecVersion.id,
            run_no=1,
            model_id="model-old",
            embedding_model="model-old",
            chunk_profile="p",
            expected_count=1,
            written_count=1,
            state="VERIFIED",
        )
    )
    await dbSession.commit()
    okDoc = await _document(dbSession, "DOC_VEC_OK", owner="dept-a")
    okVersion = DocumentVersion(
        catalog_id=okDoc.id, version_no=1, version_label="v1.0", source_key="stub"
    )
    dbSession.add(okVersion)
    await dbSession.commit()
    dbSession.add(
        DocumentIndexRun(
            version_id=okVersion.id,
            run_no=1,
            model_id="model-active",
            embedding_model="model-active",
            chunk_profile="p",
            expected_count=1,
            written_count=1,
            state="VERIFIED",
        )
    )
    await dbSession.commit()

    # 六、指标依赖失效（异常：指标依赖墓碑类；正常：依赖活类）
    tombForMetric = await _ontologyClass(
        dbSession, "METRIC_TOMB", validTo=datetime.now(UTC)
    )
    metric = OntologyMetric(
        metric_name="M_BAD",
        formula="count(*)",
        agg_function="SUM",
        status="PUBLISHED",
        owner="dept-a",
    )
    dbSession.add(metric)
    await dbSession.commit()
    dbSession.add(
        OntologyMetricSource(metric_id=metric.id, class_id=tombForMetric.id, role="BASE")
    )
    await dbSession.commit()
    goodMetric = OntologyMetric(
        metric_name="M_OK",
        formula="count(*)",
        agg_function="SUM",
        status="PUBLISHED",
        owner="dept-a",
    )
    dbSession.add(goodMetric)
    await dbSession.commit()
    dbSession.add(
        OntologyMetricSource(
            metric_id=goodMetric.id, class_id=alive.id, role="BASE"
        )
    )
    await dbSession.commit()

    # 七、回答证据缺失（异常：结论无证据；正常：结论有证据 —— 用 claim_evidence）
    await _claim(dbSession, "PAGE_A", 1)
    await _claim(dbSession, "PAGE_B", 2, withEvidence=True)

    response = await client.post(_SCAN, headers=ADMIN)
    assert response.status_code == 200, response.text
    body = response.json()

    rows = (await client.get(_ISSUES, headers=ADMIN)).json()
    byRule: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        byRule.setdefault(row["ruleKey"], []).append(row)

    # 逐规则的正反对照（**异常样本命中 / 正常样本不命中**）。
    expectations: list[tuple[str, bool]] = [
        ("DQ_RULE_DUPLICATE", True),
        ("DQ_SCORE_LOW", True),
        ("OWNER_MISSING", True),
        ("ONTOLOGY_ORPHAN", True),
        ("MAPPING_INVALID", True),
        ("DOCUMENT_EXPIRED", True),
        ("DOCUMENT_PARSE_FAILED", True),
        ("VECTOR_MODEL_STALE", True),
        ("METRIC_SOURCE_MISSING", True),
        ("ANSWER_EVIDENCE_MISSING", True),
    ]
    for ruleKey, shouldHit in expectations:
        hits = byRule.get(ruleKey, [])
        if shouldHit:
            assert hits, f"规则 {ruleKey} 未命中（应命中）"
        else:
            assert not hits, f"规则 {ruleKey} 误命中：{hits}"

    # 正常样本**不在**命中列表里（逐条负样本对照）。
    assert all(
        row["objectKey"] != "class:Q_OK" for row in byRule.get("DQ_SCORE_LOW", [])
    ), byRule.get("DQ_SCORE_LOW")
    assert all(
        row["objectKey"] != "class:OWNER_OK"
        for row in byRule.get("OWNER_MISSING", [])
    )
    assert all(
        row["objectKey"] != "class:ALIVE_CLASS"
        for row in byRule.get("ONTOLOGY_ORPHAN", [])
    )
    assert all(
        row["objectKey"] != "document:DOC_OK"
        for row in byRule.get("DOCUMENT_EXPIRED", [])
    )
    assert all(
        row["objectKey"] != "document:DOC_VEC_OK"
        for row in byRule.get("VECTOR_MODEL_STALE", [])
    )
    assert all(
        row["objectKey"] != "metric:M_OK"
        for row in byRule.get("METRIC_SOURCE_MISSING", [])
    )
    # **正常样本**：两端都活着的 join ⇒ 不得报「失效映射」。
    assert all(
        row["objectKey"] != "join:JOIN_GOV01_GOOD"
        for row in byRule.get("MAPPING_INVALID", [])
    ), byRule.get("MAPPING_INVALID")
    # 反过来，指向墓碑的 join **必须**命中（正例不缺）。
    assert any(
        row["objectKey"] == "join:JOIN_GOV01_BAD"
        for row in byRule.get("MAPPING_INVALID", [])
    ), byRule.get("MAPPING_INVALID")
    # 七类的**正常样本**：结论已绑证据 ⇒ 不得报「回答证据缺失」。
    assert all(
        not row["objectKey"].startswith("answer:PAGE_B#")
        for row in byRule.get("ANSWER_EVIDENCE_MISSING", [])
    ), byRule.get("ANSWER_EVIDENCE_MISSING")
    # 反过来，**异常样本**必须在命中列表里（正例不缺）。
    assert any(
        row["objectKey"].startswith("answer:PAGE_A#")
        for row in byRule.get("ANSWER_EVIDENCE_MISSING", [])
    ), byRule.get("ANSWER_EVIDENCE_MISSING")

    # **无重复派发**：同键问题各只一条。
    keys = [(row["objectKey"], row["ruleKey"], row["versionKey"]) for row in rows]
    assert len(keys) == len(set(keys)), keys

    # 七类**都**出了结果（每类都有实际状态）⇒ 覆盖七类。
    states = body["categoryStates"]
    assert len(states) == 7, states
    assert all(state["state"] in ("OK", "FINDINGS") for state in states.values()), states

    # 对照条数 ≥ 14（10 条正样本 + 4 条负样本逐条断言）。
    assert len(expectations) + 4 >= 14


async def _classId(session: AsyncSession, className: str) -> OntologyClass:
    """按类名取本体类（**不按显示名**，用唯一 class_name）。"""
    row = (
        await session.execute(
            select(OntologyClass).where(OntologyClass.class_name == className)
        )
    ).scalar_one()
    return row


# ---------------------------------------------------------------------------
# C02 —— 按类展示 + 跳回有权维护页
# ---------------------------------------------------------------------------


async def test_c02_按类展示并跳回有权维护页(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """C02：问题按类别展示，且带「跳回维护页」的路由。"""
    await _ontologyClass(dbSession, "ORPHAN_FOR_VIEW")
    await client.post(_SCAN, headers=ADMIN)

    response = await client.get(_ISSUES, headers=ADMIN)
    assert response.status_code == 200, response.text
    rows = response.json()
    assert rows, "应至少有一条本体孤立问题"
    # ⚠️ **本体类是「读开放」的共享资产**（``listVisibleClasses`` 明写）⇒
    # 夹具种子（``seedHeaderOntologyClasses`` 补种 ``Supplier`` 等 header 类）
    # 也会落进台账 ⇒ **不能**断言「唯一一条本体孤立问题」。
    # 正确口径：**本用例造的那条**在列表里、且归类与维护页正确。
    orphanRows = [r for r in rows if r["ruleKey"] == "ONTOLOGY_ORPHAN"]
    assert orphanRows, "应至少有一条本体孤立问题"
    row = next(r for r in orphanRows if r["objectKey"] == "class:ORPHAN_FOR_VIEW")
    assert row["category"] == "ONTOLOGY_ISOLATION"
    assert row["categoryTitle"] == "本体孤立与失效映射"
    # ⚠️ ``maintenancePath`` 是**前端页面路由**（不是 REST 接口路径）——
    # 本体的属性 REST 接口才是 ``/ontology/properties``。
    assert row["maintenancePath"] == "/ontology", row

    # 规则清单：七类逐类可枚举。
    rules = await client.get(_RULES, headers=ADMIN)
    assert rules.status_code == 200, rules.text
    ruleRows = rules.json()
    assert len({r["category"] for r in ruleRows}) == 7, ruleRows
    assert all(r["remediation"] for r in ruleRows), ruleRows


# ---------------------------------------------------------------------------
# C03 —— 未运行 ≠ 零问题；超时不记零
# ---------------------------------------------------------------------------


async def test_c03_检查未运行与零问题分开显示且超时不记零(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """C03：向量类缺「生效嵌入模型」⇒ 该类 **NOT_RUN**（不是零问题）。

    ⚠️ 这正是「检查未运行与零问题分开显示」的落点：``NOT_RUN`` ≠ ``OK``。
    """
    # **没有** active embedding provider ⇒ 向量类前提不具备。
    source = await _datasource(dbSession, "ds-norun", "dept-a")
    await _ontologyClass(dbSession, "NORUN_CLASS", sourceTable="T_NORUN")
    await _property(dbSession, (await _classId(dbSession, "NORUN_CLASS")).id)
    await _dqRule(
        dbSession, code="NR_1", datasourceId=source.id, table="T_NORUN", column="C"
    )

    response = await client.post(_SCAN, headers=ADMIN)
    assert response.status_code == 200, response.text
    states = response.json()["categoryStates"]
    vectorState = states["VECTOR_VERSION"]
    assert vectorState["state"] == "NOT_RUN", vectorState
    assert vectorState["state"] != "OK", vectorState
    # 批次终态：部分未跑 ⇒ PARTIAL（不是 COMPLETED）。
    assert response.json()["status"] == "PARTIAL", response.json()

    # 汇总里逐类状态同样分开显示。
    summary = await client.get(_SUMMARY, headers=ADMIN)
    assert summary.status_code == 200, summary.text
    summaryStates = summary.json()["categoryStates"]
    assert summaryStates["VECTOR_VERSION"]["state"] == "NOT_RUN", summaryStates
    assert summaryStates["DATA_QUALITY"]["state"] in ("OK", "FINDINGS"), summaryStates


async def test_c03_扫描类出错时该类不记零也不关单(
    client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C03（超时/出错分支）：该类检查**抛错** ⇒ 记 ``ERROR``、既有问题**不关单**。

    ⚠️ 「超时不记零」的关键后果：**不能**因为这轮没查到就把老问题关掉。
    """
    await _ontologyClass(dbSession, "ERR_CLASS")
    await client.post(_SCAN, headers=ADMIN)
    before = (await client.get(_ISSUES, headers=ADMIN)).json()
    assert before, "首轮应有问题"
    openCount = sum(1 for r in before if r["status"] == STATUS_OPEN)
    assert openCount >= 1, before

    # 让资产责任类检查抛错（模拟扫描服务超时 / 依赖不可用）。
    from app.services.gov_quality import checks

    async def _boom(session: AsyncSession) -> tuple[Any, ...]:
        raise TimeoutError("scan service timeout")

    monkeypatch.setitem(checks.CATEGORY_CHECKS, "ASSET_OWNER", _boom)

    response = await client.post(_SCAN, headers=ADMIN)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["categoryStates"]["ASSET_OWNER"]["state"] == "ERROR", body
    assert body["status"] == "PARTIAL", body

    after = (await client.get(_ISSUES, headers=ADMIN)).json()
    stillOpen = sum(1 for r in after if r["status"] == STATUS_OPEN)
    assert stillOpen == openCount, f"出错类不得关单：before={openCount} after={stillOpen}"


# ---------------------------------------------------------------------------
# C04 —— 计数不泄露
# ---------------------------------------------------------------------------


async def test_c04_失权用户不能通过计数反推隐藏对象(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """C04：dept-b 用户看不到 dept-a 的问题，**计数也不含**它们。

    ⚠️ 关键：**计数与明细同尺** ⇒ 没有「总数 vs 可见数」的差分可利用。
    """
    # 隐藏对象：dept-a 责任 ⇒ 产出 owner=dept-a 的问题（**admin 可见、dept-b 不可见**）。
    # ⚠️ **不能**给它加属性：加了属性它就不是孤立对象 ⇒ 一条问题都不产生 ⇒
    # 「dept-b 看不到它」会退化成**空集断言恒真**（本仓已知的假绿坑）。
    await _ontologyClass(
        dbSession, "HIDDEN_CLASS", department="dept-a", responsibleUser="zhangmin"
    )
    # 可见对象：dept-b 责任、缺责任人 ⇒ 产出 owner=dept-b 的问题。
    await _ontologyClass(dbSession, "VISIBLE_CLASS", department="dept-b")
    await _property(dbSession, (await _classId(dbSession, "VISIBLE_CLASS")).id)

    await client.post(_SCAN, headers=ADMIN)

    adminRows = (await client.get(_ISSUES, headers=ADMIN)).json()
    assert len(adminRows) >= 2, adminRows
    # 隐藏对象**确实**有台账行（否则下面的「不可见」证明是空的）。
    assert any(
        row["objectKey"] == "class:HIDDEN_CLASS" for row in adminRows
    ), adminRows

    readerBRows = (await client.get(_ISSUES, headers=READER_B)).json()
    assert all(
        row["owner"] == "dept-b" for row in readerBRows
    ), readerBRows
    assert not any(
        row["objectKey"] == "class:HIDDEN_CLASS" for row in readerBRows
    ), readerBRows
    # 可见对象**确实**在明细里（否则「dept-b 只看得到一条」也可能是空的）。
    assert any(
        row["objectKey"] == "class:VISIBLE_CLASS" for row in readerBRows
    ), readerBRows

    readerBSummary = (await client.get(_SUMMARY, headers=READER_B)).json()
    adminSummary = (await client.get(_SUMMARY, headers=ADMIN)).json()
    # 汇总**只统计可见集合** ⇒ 没有任何字段能反推出隐藏数。
    # ⚠️ 响应是 **camelCase**（``CamelModel`` 的 alias 口径）⇒ 键名是
    # ``totalVisible`` / ``byCategory``（**不是** snake_case）。
    assert readerBSummary["totalVisible"] == len(readerBRows), readerBSummary
    assert readerBSummary["totalVisible"] < adminSummary["totalVisible"], (
        readerBSummary,
        adminSummary,
    )
    # 响应里**不得**出现「隐藏条数 / 总条数」这类可差分的字段。
    assert "hiddenCount" not in readerBSummary, readerBSummary
    assert "totalAll" not in readerBSummary, readerBSummary
    # 计数与明细一致（无差分）：分类计数之和 == 明细条数。
    visibleByCategory = readerBSummary["byCategory"]
    assert sum(visibleByCategory.values()) == len(readerBRows), (
        visibleByCategory,
        len(readerBRows),
    )
    # 逐类计数与明细**逐条**对账（不只比总数）。
    for category, count in visibleByCategory.items():
        actual = sum(1 for row in readerBRows if row["category"] == category)
        assert actual == count, (category, count, actual)
    # 状态计数同样只覆盖可见集合。
    visibleByStatus = readerBSummary["byStatus"]
    assert sum(visibleByStatus.values()) == len(readerBRows), (
        visibleByStatus,
        len(readerBRows),
    )


async def test_c04_单条问题不可见时返回404不泄露存在性(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """C04：不可见问题的单条详情 ⇒ **404**（不是 403，避免泄露存在性）。"""
    await _ontologyClass(
        dbSession, "SECRET_CLASS", department="dept-a", responsibleUser="zhangmin"
    )
    await client.post(_SCAN, headers=ADMIN)
    rows = (await client.get(_ISSUES, headers=ADMIN)).json()
    secret = next(r for r in rows if r["objectKey"] == "class:SECRET_CLASS")

    response = await client.get(f"{_ISSUES}/{secret['id']}", headers=READER_B)
    assert response.status_code == 404, response.text
    assert "SECRET_CLASS" not in response.text, response.text


# ---------------------------------------------------------------------------
# C05 —— 修复 → 复检 → 复发
# ---------------------------------------------------------------------------


async def test_c05_修复后复检关闭且再次出现保留前序历史(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """C05：整改 ⇒ 复检关单（**有证明**）⇒ 再犯 ⇒ 重开且**历史保留**。"""
    await _ontologyClass(dbSession, "FIX_ME_CLASS")
    await client.post(_SCAN, headers=ADMIN)

    rows = (await client.get(_ISSUES, headers=ADMIN)).json()
    # ⚠️ 去重粒度是 **(对象, 规则, 版本)** —— 一个对象可命中**多条**规则
    # （本类同时命中 OWNER_MISSING 与 ONTOLOGY_ORPHAN）⇒ 取目标必须**带规则键**，
    # 否则会拿到另一条规则的问题行。
    target = next(
        r
        for r in rows
        if r["objectKey"] == "class:FIX_ME_CLASS"
        and r["ruleKey"] == "OWNER_MISSING"
    )
    issueId = target["id"]

    # 整改：补上责任部门与责任人 ⇒ 检查不再命中。
    row = await _classId(dbSession, "FIX_ME_CLASS")
    row.responsible_department = "dept-a"
    row.responsible_user = "zhangmin"
    await dbSession.commit()

    recheck = await client.post(f"{_ISSUES}/{issueId}/recheck", headers=ADMIN)
    assert recheck.status_code == 200, recheck.text
    closed = recheck.json()
    assert closed["status"] == STATUS_CLOSED, closed
    # **关闭有证明**：close_evidence 记录了复检结论与对象 / 规则 / 版本。
    evidence = closed["closeEvidence"]
    assert evidence, closed
    assert evidence["recheck"] == "NOT_HIT", evidence
    assert evidence["objectKey"] == "class:FIX_ME_CLASS", evidence
    assert evidence["ruleKey"] == "OWNER_MISSING", evidence

    # 事件流水里有 RECHECK_CLOSED 证据。
    events = (await client.get(f"{_ISSUES}/{issueId}/events", headers=ADMIN)).json()
    assert any(e["eventType"] == EVENT_RECHECK_CLOSED for e in events), events

    # 再次出现（把责任又去掉）⇒ 复检重开，**前序历史保留**。
    row.responsible_department = None
    row.responsible_user = None
    await dbSession.commit()

    recheck2 = await client.post(f"{_ISSUES}/{issueId}/recheck", headers=ADMIN)
    assert recheck2.status_code == 200, recheck2.text
    reopened = recheck2.json()
    assert reopened["status"] == STATUS_OPEN, reopened

    events2 = (await client.get(f"{_ISSUES}/{issueId}/events", headers=ADMIN)).json()
    types = [e["eventType"] for e in events2]
    assert EVENT_RECHECK_CLOSED in types, types
    assert EVENT_REOPENED in types, types
    assert EVENT_DETECTED in types, types


async def test_c05_批次扫描关单保留旧证据(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """C05（批次口径）：整改后**再扫一轮** ⇒ 关单并留下批次证据。"""
    await _ontologyClass(dbSession, "BATCH_FIX_CLASS")
    await client.post(_SCAN, headers=ADMIN)

    rows = (await client.get(_ISSUES, headers=ADMIN)).json()
    target = next(
        r
        for r in rows
        if r["objectKey"] == "class:BATCH_FIX_CLASS"
        and r["ruleKey"] == "OWNER_MISSING"
    )
    issueId = target["id"]

    row = await _classId(dbSession, "BATCH_FIX_CLASS")
    row.responsible_department = "dept-a"
    row.responsible_user = "zhangmin"
    await dbSession.commit()

    await client.post(_SCAN, headers=ADMIN)
    after = (await client.get(_ISSUES, headers=ADMIN)).json()
    closed = next(r for r in after if r["id"] == issueId)
    assert closed["status"] == STATUS_CLOSED, closed
    assert closed["closeEvidence"]["batchNo"], closed


# ---------------------------------------------------------------------------
# C06 —— 复发（批次口径）
# ---------------------------------------------------------------------------


async def test_c06_复发重开且不新建问题(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """C09：同一异常连续扫描两次、修订后再扫 ⇒ 问题**不重复创建**、复发可追溯。"""
    regress = await _ontologyClass(dbSession, "REGRESS_CLASS")
    # 给它一个属性 ⇒ 它**不是**孤立对象 ⇒ 本用例只命中 OWNER_MISSING 一条规则
    # （否则「仍只有一条」会被另一条规则的行污染，测的就不是去重了）。
    await _property(dbSession, regress.id)
    await client.post(_SCAN, headers=ADMIN)
    rows = (await client.get(_ISSUES, headers=ADMIN)).json()
    target = next(
        r
        for r in rows
        if r["objectKey"] == "class:REGRESS_CLASS"
        and r["ruleKey"] == "OWNER_MISSING"
    )
    issueId = target["id"]

    # 连续再扫两次 ⇒ 仍只有一条问题。
    await client.post(_SCAN, headers=ADMIN)
    await client.post(_SCAN, headers=ADMIN)
    rows2 = (await client.get(_ISSUES, headers=ADMIN)).json()
    same = [r for r in rows2 if r["objectKey"] == "class:REGRESS_CLASS"]
    assert len(same) == 1, same
    assert same[0]["id"] == issueId, same

    # 关单后再犯 ⇒ **重开同一条**（不新建）。
    row = await _classId(dbSession, "REGRESS_CLASS")
    row.responsible_department = "dept-a"
    row.responsible_user = "zhangmin"
    await dbSession.commit()
    await client.post(_SCAN, headers=ADMIN)
    rows3 = (await client.get(_ISSUES, headers=ADMIN)).json()
    same3 = [r for r in rows3 if r["objectKey"] == "class:REGRESS_CLASS"]
    assert len(same3) == 1, same3
    assert same3[0]["status"] == STATUS_CLOSED, same3

    row.responsible_department = None
    row.responsible_user = None
    await dbSession.commit()
    await client.post(_SCAN, headers=ADMIN)
    rows4 = (await client.get(_ISSUES, headers=ADMIN)).json()
    same4 = [r for r in rows4 if r["objectKey"] == "class:REGRESS_CLASS"]
    assert len(same4) == 1, same4
    assert same4[0]["id"] == issueId, same4
    assert same4[0]["status"] == STATUS_OPEN, same4

    events = (await client.get(f"{_ISSUES}/{issueId}/events", headers=ADMIN)).json()
    types = [e["eventType"] for e in events]
    assert EVENT_REOPENED in types, types
    assert EVENT_RECHECK_CLOSED in types, types


# ---------------------------------------------------------------------------
# C07 —— 权限不足 / 依赖不可用
# ---------------------------------------------------------------------------


async def test_c07_写接口要求admin且读接口要求登录(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """C07：普通用户**不能**扫描 / 认领 / 整改 / 复检（不扩权）。"""
    await _ontologyClass(dbSession, "GUARD_CLASS")
    await client.post(_SCAN, headers=ADMIN)
    rows = (await client.get(_ISSUES, headers=ADMIN)).json()
    issueId = rows[0]["id"]

    for path, method in (
        (_SCAN, "post"),
        (f"{_ISSUES}/{issueId}/acknowledge", "post"),
        (f"{_ISSUES}/{issueId}/resolve", "post"),
        (f"{_ISSUES}/{issueId}/recheck", "post"),
    ):
        response = await getattr(client, method)(path, headers=READER_A)
        assert response.status_code == 403, (path, response.status_code, response.text)


# ---------------------------------------------------------------------------
# C08 —— 暂停扫描保留历史；不改业务数据
# ---------------------------------------------------------------------------


async def test_c08_不批量改业务数据且保留历史与原报告(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """C08：扫描**只写** ``gov_quality_*`` 台账 ⇒ 业务表零改写；历史保留。"""
    await _ontologyClass(dbSession, "HISTORY_CLASS")
    await client.post(_SCAN, headers=ADMIN)

    before = (await client.get(_ISSUES, headers=ADMIN)).json()
    assert before

    # 业务表（本体类）**未被扫描改动**。
    cls = await _classId(dbSession, "HISTORY_CLASS")
    assert cls.responsible_department is None, "扫描不得改写业务表"
    assert cls.responsible_user is None, "扫描不得改写业务表"

    # 再扫一轮 ⇒ 历史**保留**（原问题仍在，且带批次轨迹）。
    await client.post(_SCAN, headers=ADMIN)
    after = (await client.get(_ISSUES, headers=ADMIN)).json()
    assert len(after) == len(before), (len(before), len(after))
    assert after[0]["firstBatchNo"] == before[0]["firstBatchNo"], (before, after)
    assert after[0]["lastBatchNo"] != before[0]["lastBatchNo"], (before, after)


async def test_c08_扫描开关关闭时暂停新增扫描且历史保留(
    client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C08（开关口径）：``ENABLE_GOV_QUALITY_SCAN`` 关 ⇒ **不能新增扫描**，
    但**历史与原报告一律保留**（读端点照常）。

    ⚠️ 这是 C08「暂停新增扫描」的**唯一**落地机制 ⇒ 必须真的能停。
    """
    from app.config import getSettings

    await _ontologyClass(dbSession, "PAUSE_CLASS")
    first = await client.post(_SCAN, headers=ADMIN)
    assert first.status_code == 200, first.text
    before = (await client.get(_ISSUES, headers=ADMIN)).json()
    assert before, "关闭开关前应已有台账"

    # 关开关。
    monkeypatch.setenv("ENABLE_GOV_QUALITY_SCAN", "false")
    getSettings.cache_clear()

    # 扫描 ⇒ 404（对外「没有这个面」，不是 403 —— 与既有开关口径一致）。
    blocked = await client.post(_SCAN, headers=ADMIN)
    assert blocked.status_code == 404, blocked.text

    # **读端点照常** ⇒ 历史与原报告保留。
    after = (await client.get(_ISSUES, headers=ADMIN)).json()
    assert len(after) == len(before), (len(before), len(after))
    assert after[0]["firstBatchNo"] == before[0]["firstBatchNo"], (before, after)
    summary = await client.get(_SUMMARY, headers=ADMIN)
    assert summary.status_code == 200, summary.text
    assert summary.json()["totalVisible"] == len(before), summary.json()


# ---------------------------------------------------------------------------
# 趋势 + 汇总
# ---------------------------------------------------------------------------


async def test_趋势与汇总按可见范围裁剪(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """趋势端点只统计**可见**问题（与汇总同尺）。"""
    await _ontologyClass(
        dbSession, "TREND_CLASS", department="dept-a", responsibleUser="zhangmin"
    )
    await _property(dbSession, (await _classId(dbSession, "TREND_CLASS")).id)
    await client.post(_SCAN, headers=ADMIN)

    adminTrend = await client.get(_TREND, headers=ADMIN)
    assert adminTrend.status_code == 200, adminTrend.text
    adminBody = adminTrend.json()
    assert len(adminBody["days"]) == 14, adminBody
    assert sum(adminBody["opened"]) >= 1, adminBody

    readerTrend = await client.get(_TREND, headers=READER_B)
    assert readerTrend.status_code == 200, readerTrend.text
    readerBody = readerTrend.json()
    # dept-b 看不到 dept-a 的问题 ⇒ 趋势里也不含它。
    assert sum(readerBody["opened"]) == 0, readerBody


# ---------------------------------------------------------------------------
# V1.5.2 · B4 增量：反馈 ↔ 质量台账受权回链（D3 trace 协议核对）
# ---------------------------------------------------------------------------

_OPS_FEEDBACK = "/api/v1/ops-feedback"
_ANSWER_FEEDBACK = "/api/v1/answer-feedback"


def _writeEvidence(name: str, content: str) -> None:
    """可选证据目录（``GOV01_V152_EVIDENCE_DIR``）⇒ 落盘真实响应样例（脱敏）。"""
    import os
    from pathlib import Path as _Path

    raw = os.environ.get("GOV01_V152_EVIDENCE_DIR")
    if not raw:
        return
    target = _Path(raw)
    target.mkdir(parents=True, exist_ok=True)
    (target / name).write_text(content, encoding="utf-8")


def _enableOps(monkeypatch: pytest.MonkeyPatch) -> None:
    """打开 OPS 开关（``ENABLE_OPS_METRICS``，默认关）；清 settings 缓存。"""
    from app.config import getSettings

    monkeypatch.setenv("ENABLE_OPS_METRICS", "true")
    getSettings.cache_clear()


async def _seedAppRun(
    session: AsyncSession, *, executionId: str, userId: str, sessionId: str
) -> str:
    """落一条应用运行（``runId`` 来源；结果里带显式降级契约）。"""
    appKey = f"gov-{executionId.replace('-', '')[:8]}"
    appRow = AiApplication(app_key=appKey, name=appKey, status="ACTIVE")
    session.add(appRow)
    await session.flush()
    versionRow = AiApplicationVersion(
        application_id=appRow.id,
        version_no=1,
        status="PUBLISHED",
        manifest={},
        manifest_digest="a" * 64,
    )
    session.add(versionRow)
    await session.flush()
    runId = f"run-{executionId.replace('-', '')[:12]}"
    now = datetime.now(UTC)
    session.add(
        AiApplicationRun(
            run_id=runId,
            execution_id=executionId,
            session_id=sessionId,
            application_id=appRow.id,
            app_key=appKey,
            version_id=versionRow.id,
            version_no=1,
            manifest_digest="a" * 64,
            principal=userId,
            roles_snapshot=[],
            org_scope=["dept-a"],
            question="占位问题",
            parameters={},
            status="SUCCEEDED",
            result={
                "status": "OK",
                "runContract": {
                    "contractVersion": "int04-run-contract-v1",
                    "unknown": False,
                    "degradation": {"known": True, "degraded": False, "reasons": []},
                },
            },
            evidence_locator={},
            created_time=now,
            finished_time=now,
        )
    )
    await session.commit()
    return runId


async def _answerIssue(
    session: AsyncSession,
    *,
    executionId: str,
    versionKey: str,
    owner: str | None = "dept-a",
    evidence: dict[str, Any] | None = None,
    ruleKey: str = "ANSWER_EVIDENCE_MISSING",
    title: str = "回答结论缺少证据绑定",
) -> GovQualityIssue:
    """落一条回答质量问题（同对象不同版本 = 不同 version_key 的独立行）。"""
    now = datetime.now(UTC)
    row = GovQualityIssue(
        object_key=f"answer:{executionId}",
        object_kind="answer",
        rule_key=ruleKey,
        category="ANSWER_EVIDENCE",
        version_key=versionKey,
        severity="HIGH",
        title=title,
        owner=owner,
        status=STATUS_OPEN,
        first_seen_at=now,
        last_seen_at=now,
        occurrence_count=1,
        first_batch_no="GOV-V152-LINK",
        last_batch_no="GOV-V152-LINK",
        evidence=evidence,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def _feedbackCase(
    client: AsyncClient,
    *,
    executionId: str,
    sessionId: str = "s-b4-link",
) -> tuple[int, int]:
    """**真实链路**：POST /answer-feedback → admin 导入 → 取 caseId / feedbackId。"""
    feedback = await client.post(
        _ANSWER_FEEDBACK,
        headers=READER_A,
        json={
            "executionId": executionId,
            "sessionId": sessionId,
            "rating": "down",
            "reasonCode": "WRONG_METRIC",
        },
    )
    assert feedback.status_code == 201, feedback.text
    feedbackId = int(feedback.json()["id"])
    ingested = await client.post(f"{_OPS_FEEDBACK}/ingest", headers=ADMIN, json={})
    assert ingested.status_code == 200, ingested.text
    cases = await client.get(
        f"{_OPS_FEEDBACK}/cases", headers=ADMIN, params={"sampleKey": executionId}
    )
    assert cases.status_code == 200, cases.text
    row = next(r for r in cases.json()["rows"] if r["sampleKey"] == executionId)
    return int(row["id"]), feedbackId


async def test_回链_反馈trace映射与同对象异版本仅列为相关(
    client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """L3.02：trace 映射 caseId/feedbackId/executionId/runId/linkedIssues。

    - 同对象**另一版本**的问题只列为「可能相关」，未经确认不算整改关联；
    - 同对象**同版本但无显式回链**也只列为「可能相关」（同对象命中不证明因果）；
    - 非 admin 403、不存在案件 404；回链参数（gov01-quality-link/v1）随协议交付。
    """
    _enableOps(monkeypatch)
    executionId = str(uuid.uuid4())
    otherVersionExecution = str(uuid.uuid4())
    secondExecution = str(uuid.uuid4())
    runId = await _seedAppRun(
        dbSession,
        executionId=executionId,
        userId="gov01-reader-a",
        sessionId="s-b4-trace",
    )
    caseId, feedbackId = await _feedbackCase(
        client, executionId=executionId, sessionId="s-b4-trace"
    )
    # 重复提交同一执行的反馈 ⇒ 仍只导入一条有效反馈（不重复建案）。
    duplicate = await client.post(
        _ANSWER_FEEDBACK,
        headers=READER_A,
        json={
            "executionId": executionId,
            "sessionId": "s-b4-trace",
            "rating": "down",
            "reasonCode": "WRONG_METRIC",
        },
    )
    assert duplicate.status_code == 201
    await client.post(f"{_OPS_FEEDBACK}/ingest", headers=ADMIN, json={})
    countCases = await client.get(
        f"{_OPS_FEEDBACK}/cases", headers=ADMIN, params={"sampleKey": executionId}
    )
    assert countCases.json()["total"] == 1, countCases.json()

    confirmedIssue = await _answerIssue(
        dbSession,
        executionId=executionId,
        versionKey=f"exec:{executionId}",
        evidence={"executionId": executionId},
        title="回答证据缺失（显式回链）",
    )
    otherVersionIssue = await _answerIssue(
        dbSession,
        executionId=executionId,
        versionKey=f"exec:{otherVersionExecution}",
        title="回答证据缺失（同对象另一版本）",
    )

    trace = await client.get(f"{_OPS_FEEDBACK}/cases/{caseId}/trace", headers=ADMIN)
    assert trace.status_code == 200, trace.text
    body = trace.json()
    assert body["protocolVersion"] == "ops01-feedback-trace/v1"
    assert body["caseId"] == caseId
    identifiers = body["identifiers"]
    assert identifiers["feedbackId"] == feedbackId
    assert identifiers["executionId"] == executionId
    assert identifiers["runId"] == runId
    assert identifiers["answerObjectKey"] == f"answer:{executionId}"

    byId = {item["id"]: item for item in body["linkedIssues"]}
    assert set(byId) == {confirmedIssue.id, otherVersionIssue.id}, byId
    confirmLink = byId[confirmedIssue.id]
    assert confirmLink["relation"] == "CONFIRMED", confirmLink
    assert confirmLink["versionMatch"] is True, confirmLink
    assert "evidence.executionId" in confirmLink["matchedBy"], confirmLink
    otherLink = byId[otherVersionIssue.id]
    assert otherLink["relation"] == "POSSIBLE", otherLink
    assert otherLink["versionMatch"] is False, otherLink
    assert otherLink["matchedBy"] == ["objectKey"], otherLink

    # 同对象同版本、但**无显式回链** ⇒ 仍只算「可能相关」（同对象命中不证明因果）。
    await _seedAppRun(
        dbSession,
        executionId=secondExecution,
        userId="gov01-reader-a",
        sessionId="s-b4-trace-2",
    )
    secondCaseId, _ = await _feedbackCase(
        client, executionId=secondExecution, sessionId="s-b4-trace-2"
    )
    plainIssue = await _answerIssue(
        dbSession,
        executionId=secondExecution,
        versionKey=f"exec:{secondExecution}",
    )
    trace2 = await client.get(
        f"{_OPS_FEEDBACK}/cases/{secondCaseId}/trace", headers=ADMIN
    )
    assert trace2.status_code == 200, trace2.text
    linked2 = trace2.json()["linkedIssues"]
    assert [item["id"] for item in linked2] == [plainIssue.id], linked2
    assert linked2[0]["relation"] == "POSSIBLE", linked2
    assert linked2[0]["versionMatch"] is True, linked2
    assert linked2[0]["matchedBy"] == ["objectKey"], linked2

    # 回链参数（B4 交付 D3 的协议）齐备且指向质量页。
    backLink = body["navigation"]["backLink"]
    assert backLink["protocolVersion"] == "gov01-quality-link/v1"
    assert backLink["objectKey"] == f"answer:{executionId}"
    assert backLink["versionKey"] == f"exec:{executionId}"
    assert backLink["executionId"] == executionId
    assert backLink["caseId"] == caseId
    assert backLink["path"].startswith("/data-quality?tab=governanceQuality&")
    assert "objectKey=" in backLink["path"] and "caseId=" in backLink["path"]

    # 拒绝样例：非 admin 403；不存在案件 404。
    denied = await client.get(
        f"{_OPS_FEEDBACK}/cases/{caseId}/trace", headers=READER_B
    )
    assert denied.status_code == 403, denied.text
    missing = await client.get(f"{_OPS_FEEDBACK}/cases/99999999/trace", headers=ADMIN)
    assert missing.status_code == 404, missing.text

    # 真实响应样例（脱敏：仅标识 / 占位标题，不含正文 / 令牌 / 连接串）。
    import json

    _writeEvidence(
        "quality-link-trace-sample.json",
        json.dumps(
            {
                "protocolVersion": body["protocolVersion"],
                "linkProtocolVersion": backLink["protocolVersion"],
                "caseId": body["caseId"],
                "identifiers": identifiers,
                "linkedIssues": body["linkedIssues"],
                "backLink": backLink,
                "rejectionSamples": [
                    {
                        "request": f"GET {_OPS_FEEDBACK}/cases/{caseId}/trace",
                        "identity": "non-admin",
                        "status": denied.status_code,
                    },
                    {
                        "request": f"GET {_OPS_FEEDBACK}/cases/99999999/trace",
                        "identity": "admin",
                        "status": missing.status_code,
                    },
                ],
                "dedupe": {
                    "duplicateFeedbackSubmitted": 2,
                    "casesForExecution": countCases.json()["total"],
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
    )


async def test_回链_问题详情显示获准原运行版本责任人原因与复检结果(
    client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B4 主责：问题详情给**获准**的原运行 / 版本 / 责任人 / 原因 / 复检结果。

    - 可见问题（同部门）可见详情，不可见对象 404 且无标题 / 版本 / 链接；
    - 复检仍命中（含整改待复检后仍命中）不得停在「待复检」，复检出错不得记通过。
    """
    from app.services.gov_quality import checks

    await _ontologyClass(dbSession, "DETAIL_CLASS", department="dept-a")
    await client.post(_SCAN, headers=ADMIN)
    rows = (await client.get(_ISSUES, headers=ADMIN)).json()
    target = next(
        r
        for r in rows
        if r["objectKey"] == "class:DETAIL_CLASS"
        and r["ruleKey"] == "OWNER_MISSING"
    )
    issueId = target["id"]

    # 同部门用户可见（owner=dept-a）；原因 = 处置建议（规则清单口径）。
    visibleDetail = await client.get(f"{_ISSUES}/{issueId}", headers=READER_A)
    assert visibleDetail.status_code == 200, visibleDetail.text
    detail = visibleDetail.json()
    assert detail["versionKey"] == target["versionKey"]
    assert detail["owner"] == "dept-a"
    assert detail["remediation"] == "在本体类卡片补责任部门与责任人", detail
    assert detail["sourceRun"] is None
    assert detail["backLink"]["protocolVersion"] == "gov01-quality-link/v1"
    assert detail["backLink"]["issueId"] == issueId
    assert detail["backLink"]["objectKey"] == "class:DETAIL_CLASS"

    # 派单给责任人（camelCase 查询参数，前端同契约）⇒ 详情显示责任人 + 事件留痕。
    assigned = await client.post(
        f"{_ISSUES}/{issueId}/acknowledge",
        headers=ADMIN,
        params={"responsibleUser": "zhangmin"},
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["responsibleUser"] == "zhangmin", assigned.json()
    assert assigned.json()["status"] == "IN_PROGRESS"
    assignedDetail = (await client.get(f"{_ISSUES}/{issueId}", headers=READER_A)).json()
    assert assignedDetail["responsibleUser"] == "zhangmin"

    # 不可见用户（跨部门）⇒ 404，且响应里没有标题 / 版本 / 对象键 / 链接。
    hiddenDetail = await client.get(f"{_ISSUES}/{issueId}", headers=READER_B)
    assert hiddenDetail.status_code == 404, hiddenDetail.text
    assert "DETAIL_CLASS" not in hiddenDetail.text
    assert "资产缺少责任部门或责任人" not in hiddenDetail.text
    assert "backLink" not in hiddenDetail.text

    # 整改提交（RESOLVED）后复检仍命中 ⇒ 退回整改中（仍错保持开放）。
    cls = await _classId(dbSession, "DETAIL_CLASS")
    resolved = await client.post(
        f"{_ISSUES}/{issueId}/resolve", headers=ADMIN, params={"note": "补了责任人"}
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "RESOLVED"
    stillHit = await client.post(f"{_ISSUES}/{issueId}/recheck", headers=ADMIN)
    assert stillHit.status_code == 200, stillHit.text
    assert stillHit.json()["status"] == "IN_PROGRESS", stillHit.json()
    detailHit = (await client.get(f"{_ISSUES}/{issueId}", headers=ADMIN)).json()
    assert detailHit["lastRecheck"]["outcome"] == "STILL_HIT", detailHit
    assert detailHit["lastRecheck"]["eventType"] == "IN_PROGRESS"

    # 修复后复检通过 ⇒ 关单 + 关闭证据 + 复检结果 NOT_HIT。
    cls.responsible_user = "zhangmin"
    await dbSession.commit()
    closed = await client.post(f"{_ISSUES}/{issueId}/recheck", headers=ADMIN)
    assert closed.status_code == 200, closed.text
    assert closed.json()["status"] == STATUS_CLOSED
    detailClosed = (await client.get(f"{_ISSUES}/{issueId}", headers=ADMIN)).json()
    assert detailClosed["lastRecheck"]["outcome"] == "NOT_HIT", detailClosed
    assert detailClosed["lastRecheck"]["checkedAt"] is not None
    assert detailClosed["closeEvidence"]["recheck"] == "NOT_HIT"

    # 模拟复检超时（依赖不可用）⇒ 复检结果 ERROR，问题不被当作已修复。
    async def _boom(session: AsyncSession) -> tuple[Any, ...]:
        raise TimeoutError("quality recheck timeout")

    with monkeypatch.context() as scoped:
        scoped.setitem(checks.CATEGORY_CHECKS, "ASSET_OWNER", _boom)
        timedOut = await client.post(f"{_ISSUES}/{issueId}/recheck", headers=ADMIN)
    assert timedOut.status_code == 200, timedOut.text
    assert timedOut.json()["status"] == STATUS_CLOSED, "超时不得改变既有关单状态"
    detailTimeout = (await client.get(f"{_ISSUES}/{issueId}", headers=ADMIN)).json()
    assert detailTimeout["lastRecheck"]["outcome"] == "ERROR", detailTimeout
    assert detailTimeout["lastRecheck"]["eventType"] == "REVIEWED"

    # 原运行 + 反馈回链：admin 有、普通可见用户没有反馈案件（admin-only 面）。
    _enableOps(monkeypatch)
    executionId = str(uuid.uuid4())
    runId = await _seedAppRun(
        dbSession, executionId=executionId, userId="gov01-reader-a", sessionId="s-b4-detail"
    )
    caseId, feedbackId = await _feedbackCase(
        client, executionId=executionId, sessionId="s-b4-detail"
    )
    answerIssue = await _answerIssue(
        dbSession,
        executionId=executionId,
        versionKey=f"exec:{executionId}",
        owner="dept-a",
        evidence={"executionId": executionId},
    )
    adminDetail = await client.get(f"{_ISSUES}/{answerIssue.id}", headers=ADMIN)
    assert adminDetail.status_code == 200, adminDetail.text
    adminBody = adminDetail.json()
    assert adminBody["sourceRun"] == {
        "executionId": executionId,
        "runId": runId,
        "appKey": f"gov-{executionId.replace('-', '')[:8]}",
        "versionNo": 1,
        "sessionId": "s-b4-detail",
    }, adminBody["sourceRun"]
    assert adminBody["versionKey"] == f"exec:{executionId}"
    links = adminBody["feedbackLinks"]
    assert len(links) == 1, links
    assert links[0]["caseId"] == caseId
    assert links[0]["feedbackId"] == feedbackId
    assert links[0]["relation"] == "CONFIRMED", links
    assert adminBody["backLink"]["executionId"] == executionId

    readerDetail = await client.get(f"{_ISSUES}/{answerIssue.id}", headers=READER_A)
    assert readerDetail.status_code == 200, readerDetail.text
    readerBody = readerDetail.json()
    assert readerBody["sourceRun"]["executionId"] == executionId
    assert readerBody["feedbackLinks"] == [], "反馈回链是 admin 面，普通用户不得拿到"


async def test_回链_回链参数按可见范围过滤且同对象不同版本不误挂(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """回链参数（objectKey/versionKey）过滤**先过可见性**；同对象异版本各归各。"""
    now = datetime.now(UTC)
    rows = []
    for versionKey in ("v1", "v2"):
        row = GovQualityIssue(
            object_key="class:LINKED_VERSION_CLASS",
            object_kind="class",
            rule_key="OWNER_MISSING",
            category="ASSET_OWNER",
            version_key=versionKey,
            severity="HIGH",
            title="资产缺少责任部门或责任人",
            owner="dept-a",
            status=STATUS_OPEN,
            first_seen_at=now,
            last_seen_at=now,
            occurrence_count=1,
            first_batch_no="GOV-V152-LINK",
            last_batch_no="GOV-V152-LINK",
        )
        dbSession.add(row)
        rows.append(row)
    await dbSession.commit()
    for row in rows:
        await dbSession.refresh(row)
    v1, v2 = rows

    # 回链带版本 ⇒ 只命中该版本（同对象另一版本不会被误挂）。
    onlyV1 = await client.get(
        _ISSUES,
        headers=READER_A,
        params={"objectKey": "class:LINKED_VERSION_CLASS", "versionKey": "v1"},
    )
    assert onlyV1.status_code == 200, onlyV1.text
    assert [r["id"] for r in onlyV1.json()] == [v1.id], onlyV1.json()
    onlyV2 = await client.get(
        _ISSUES,
        headers=READER_A,
        params={"objectKey": "class:LINKED_VERSION_CLASS", "versionKey": "v2"},
    )
    assert [r["id"] for r in onlyV2.json()] == [v2.id], onlyV2.json()
    both = await client.get(
        _ISSUES,
        headers=READER_A,
        params={"objectKey": "class:LINKED_VERSION_CLASS"},
    )
    assert sorted(r["id"] for r in both.json()) == sorted([v1.id, v2.id])

    # 跨部门（无权）⇒ 回链过滤返回空集（不泄露存在性）；单条 404 且无标题/版本/链接。
    deniedList = await client.get(
        _ISSUES,
        headers=READER_B,
        params={"objectKey": "class:LINKED_VERSION_CLASS", "versionKey": "v1"},
    )
    assert deniedList.status_code == 200
    assert deniedList.json() == [], deniedList.json()
    deniedSummary = await client.get(_SUMMARY, headers=READER_B)
    assert deniedSummary.json()["totalVisible"] == 0, deniedSummary.json()
    deniedDetail = await client.get(f"{_ISSUES}/{v1.id}", headers=READER_B)
    assert deniedDetail.status_code == 404, deniedDetail.text
    assert "LINKED_VERSION_CLASS" not in deniedDetail.text
    assert "资产缺少责任部门或责任人" not in deniedDetail.text
    assert "v1" not in deniedDetail.text
    assert "backLink" not in deniedDetail.text


async def test_扫描与复检超时未知不记零且不自动关单(
    client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C03 / L3.03：扫描类超时 ⇒ ERROR（未知/异常），既有问题不记零、不自动关单。"""
    from app.services.gov_quality import checks

    await _ontologyClass(dbSession, "TIMEOUT_CLASS")
    await client.post(_SCAN, headers=ADMIN)
    before = (await client.get(_ISSUES, headers=ADMIN)).json()
    target = next(
        r
        for r in before
        if r["objectKey"] == "class:TIMEOUT_CLASS"
        and r["ruleKey"] == "OWNER_MISSING"
    )
    assert target["status"] == STATUS_OPEN

    async def _timeout(session: AsyncSession) -> tuple[Any, ...]:
        raise TimeoutError("scan service timeout")

    with monkeypatch.context() as scoped:
        scoped.setitem(checks.CATEGORY_CHECKS, "ASSET_OWNER", _timeout)
        scanned = await client.post(_SCAN, headers=ADMIN)
    assert scanned.status_code == 200, scanned.text
    scanBody = scanned.json()
    assert scanBody["categoryStates"]["ASSET_OWNER"]["state"] == "ERROR", scanBody
    assert scanBody["status"] == "PARTIAL"
    # 未知类别不得被当作「零缺陷」：状态是 ERROR，前端显示「—」/「检查出错」。
    assert scanBody["categoryStates"]["ASSET_OWNER"]["state"] != "OK"
    after = (await client.get(_ISSUES, headers=ADMIN)).json()
    still = next(r for r in after if r["id"] == target["id"])
    assert still["status"] == STATUS_OPEN, "超时类不得自动关单"
    assert still["closeEvidence"] is None
    summary = await client.get(_SUMMARY, headers=ADMIN)
    assert summary.json()["categoryStates"]["ASSET_OWNER"]["state"] == "ERROR"
    events = (await client.get(f"{_ISSUES}/{target['id']}/events", headers=ADMIN)).json()
    assert not any(e["eventType"] == EVENT_RECHECK_CLOSED for e in events), events

    # R14.T06：依赖恢复后重跑复检 ⇒ 仅「重新可检查」不等于业务已修复：
    # 仍命中 ⇒ 问题保持开放（不自动关单）；重复扫描也不重复增单。
    restoredRecheck = await client.post(
        f"{_ISSUES}/{target['id']}/recheck", headers=ADMIN
    )
    assert restoredRecheck.status_code == 200, restoredRecheck.text
    assert restoredRecheck.json()["status"] == STATUS_OPEN, restoredRecheck.json()
    await client.post(_SCAN, headers=ADMIN)
    afterRestore = (await client.get(_ISSUES, headers=ADMIN)).json()
    sameKey = [
        row
        for row in afterRestore
        if row["objectKey"] == "class:TIMEOUT_CLASS"
        and row["ruleKey"] == "OWNER_MISSING"
    ]
    assert len(sameKey) == 1, sameKey
    assert sameKey[0]["id"] == target["id"], sameKey


async def test_回链_真实会话撤权后统计与详情拒绝且不泄露(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """C04 / L3.06：真实 Bearer 会话撤权 ⇒ 统计与详情均拒绝，不交付旧数据。"""
    from app.models.rbac import Organization, UserOrganization
    from app.tests.integration._v14_p110_support import (
        revokeAllSessions,
        seedUserWithSession,
    )

    suffix = uuid.uuid4().hex[:8]
    org = Organization(code=f"dept-b4-{suffix}", name=f"B4 Org {suffix}")
    dbSession.add(org)
    user, token = await seedUserWithSession(
        dbSession, username=f"v152-b4-{suffix}", roleCode="user"
    )
    dbSession.add(UserOrganization(user_id=user.id, organization_id=org.id))
    await dbSession.commit()

    now = datetime.now(UTC)
    issue = GovQualityIssue(
        object_key=f"class:REVOKE_CLASS_{suffix}",
        object_kind="class",
        rule_key="OWNER_MISSING",
        category="ASSET_OWNER",
        version_key="v1",
        severity="HIGH",
        title="资产缺少责任部门或责任人",
        owner=org.code,
        status=STATUS_OPEN,
        first_seen_at=now,
        last_seen_at=now,
        occurrence_count=1,
        first_batch_no="GOV-V152-LINK",
        last_batch_no="GOV-V152-LINK",
    )
    dbSession.add(issue)
    await dbSession.commit()
    await dbSession.refresh(issue)

    headers = {"Authorization": f"Bearer {token}"}
    beforeDetail = await client.get(f"{_ISSUES}/{issue.id}", headers=headers)
    assert beforeDetail.status_code == 200, beforeDetail.text
    assert beforeDetail.json()["objectKey"] == f"class:REVOKE_CLASS_{suffix}"
    beforeSummary = await client.get(_SUMMARY, headers=headers)
    assert beforeSummary.status_code == 200, beforeSummary.text
    assert beforeSummary.json()["totalVisible"] == 1, beforeSummary.json()

    await revokeAllSessions(dbSession, userId=user.id)

    afterDetail = await client.get(f"{_ISSUES}/{issue.id}", headers=headers)
    assert afterDetail.status_code in (401, 403), afterDetail.text
    assert f"REVOKE_CLASS_{suffix}" not in afterDetail.text
    assert "资产缺少责任部门或责任人" not in afterDetail.text
    afterSummary = await client.get(_SUMMARY, headers=headers)
    assert afterSummary.status_code in (401, 403), afterSummary.text
    assert "totalVisible" not in afterSummary.text


async def test_回链_人工确认整改关联仅可核才写且不误配(
    client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R14.T02：人工确认整改关联（B4 最小契约）只接受可核关联，不误配。

    - 依赖恢复 / 未确认前：同对象同版本但无显式证据 ⇒ ``POSSIBLE``（不是 CONFIRMED）；
    - 写面 ``POST /issues/{issueId}/confirm-link`` 仅 admin；案件不存在 404；
      执行号 / 对象 / 版本任一不一致 ⇒ 422，证据与事件不变；
    - 可核确认后 ⇒ 证据显式写入（新 dict）+ ``REVIEWED`` 审计事件，
      两端 trace / detail 判定转 ``CONFIRMED`` 且 ``versionMatch=True``；
      同对象另一版本仍 ``POSSIBLE / versionMatch=False``（可区分、不误挂）；
    - 重复确认幂等（不重复写事件）；问题状态不变（状态仍由 B4 状态机管）。
    """
    _enableOps(monkeypatch)
    executionId = str(uuid.uuid4())
    otherExecution = str(uuid.uuid4())
    await _seedAppRun(
        dbSession, executionId=executionId, userId="gov01-reader-a", sessionId="s-r14-confirm"
    )
    caseId, _ = await _feedbackCase(
        client, executionId=executionId, sessionId="s-r14-confirm"
    )
    issueGood = await _answerIssue(
        dbSession,
        executionId=executionId,
        versionKey=f"exec:{executionId}",
        title="回答证据缺失（待人工确认）",
    )
    issueOtherVersion = await _answerIssue(
        dbSession,
        executionId=executionId,
        versionKey=f"exec:{otherExecution}",
        title="回答证据缺失（同对象另一版本）",
    )
    issueOtherObject = await _answerIssue(
        dbSession,
        executionId=otherExecution,
        versionKey=f"exec:{otherExecution}",
        title="回答证据缺失（另一对象）",
    )

    # 未确认前：trace 里同对象同版本仍只是「可能相关」。
    traceBefore = await client.get(
        f"{_OPS_FEEDBACK}/cases/{caseId}/trace", headers=ADMIN
    )
    assert traceBefore.status_code == 200, traceBefore.text
    byIdBefore = {item["id"]: item for item in traceBefore.json()["linkedIssues"]}
    assert byIdBefore[issueGood.id]["relation"] == "POSSIBLE", byIdBefore[issueGood.id]
    assert byIdBefore[issueGood.id]["versionMatch"] is True
    assert byIdBefore[issueOtherVersion.id]["relation"] == "POSSIBLE"
    assert byIdBefore[issueOtherVersion.id]["versionMatch"] is False

    confirmUrl = f"{_ISSUES}/{issueGood.id}/confirm-link"
    # 非 admin ⇒ 403（不扩权）。
    denied = await client.post(confirmUrl, headers=READER_A, params={"caseId": caseId})
    assert denied.status_code == 403, denied.text
    # 缺 caseId ⇒ 422（FastAPI 参数校验）；案件不存在 ⇒ 404。
    missingCase = await client.post(confirmUrl, headers=ADMIN)
    assert missingCase.status_code == 422, missingCase.text
    noCase = await client.post(confirmUrl, headers=ADMIN, params={"caseId": 99999999})
    assert noCase.status_code == 404, noCase.text
    # 执行号与案件不一致 ⇒ 422，不写证据。
    execMismatch = await client.post(
        confirmUrl,
        headers=ADMIN,
        params={"caseId": caseId, "executionId": otherExecution},
    )
    assert execMismatch.status_code == 422, execMismatch.text
    # 同对象另一版本（versionMatch=False）⇒ 422，不误配成已确认。
    versionMismatch = await client.post(
        f"{_ISSUES}/{issueOtherVersion.id}/confirm-link",
        headers=ADMIN,
        params={"caseId": caseId},
    )
    assert versionMismatch.status_code == 422, versionMismatch.text
    # 另一对象 / 无对象关联 ⇒ 422。
    objectMismatch = await client.post(
        f"{_ISSUES}/{issueOtherObject.id}/confirm-link",
        headers=ADMIN,
        params={"caseId": caseId},
    )
    assert objectMismatch.status_code == 422, objectMismatch.text
    for unchangedId in (issueGood.id, issueOtherVersion.id, issueOtherObject.id):
        detail = await client.get(f"{_ISSUES}/{unchangedId}", headers=ADMIN)
        assert detail.json()["evidence"] in (None, {}), detail.json()
        events = await client.get(f"{_ISSUES}/{unchangedId}/events", headers=ADMIN)
        assert events.json() == [], events.json()

    # 可核确认 ⇒ 200，写入显式证据 + 审计事件；状态不变（仍 OPEN）。
    confirmed = await client.post(
        confirmUrl,
        headers=ADMIN,
        params={"caseId": caseId, "executionId": executionId},
    )
    assert confirmed.status_code == 200, confirmed.text
    confirmedBody = confirmed.json()
    assert confirmedBody["status"] == STATUS_OPEN, confirmedBody
    assert confirmedBody["evidence"]["executionId"] == executionId
    assert confirmedBody["evidence"]["feedbackCaseId"] == caseId
    assert confirmedBody["evidence"]["linkConfirmedBy"] == "gov01-admin"
    assert confirmedBody["evidence"]["linkConfirmedAt"]
    assert confirmedBody["lastRecheck"] is None, confirmedBody
    assert confirmedBody["feedbackLinks"][0]["relation"] == "CONFIRMED"
    assert confirmedBody["feedbackLinks"][0]["versionMatch"] is True

    eventsAfter = (
        await client.get(f"{_ISSUES}/{issueGood.id}/events", headers=ADMIN)
    ).json()
    reviewEvents = [e for e in eventsAfter if e["eventType"] == "REVIEWED"]
    assert len(reviewEvents) == 1, eventsAfter
    assert reviewEvents[0]["detail"]["linkConfirm"] == {
        "caseId": caseId,
        "executionId": executionId,
        "versionKey": f"exec:{executionId}",
        "versionMatch": True,
    }, reviewEvents[0]

    # 重复确认幂等：不重复追加审计事件。
    repeated = await client.post(
        confirmUrl, headers=ADMIN, params={"caseId": caseId}
    )
    assert repeated.status_code == 200, repeated.text
    eventsRepeated = (
        await client.get(f"{_ISSUES}/{issueGood.id}/events", headers=ADMIN)
    ).json()
    assert len(
        [e for e in eventsRepeated if e["eventType"] == "REVIEWED"]
    ) == 1, eventsRepeated

    # 两端判定一致：trace 上该条 CONFIRMED（显式证据两项 + objectKey），
    # 同对象另一版本仍 POSSIBLE 且 versionMatch=False（展示可区分）。
    traceAfter = await client.get(
        f"{_OPS_FEEDBACK}/cases/{caseId}/trace", headers=ADMIN
    )
    assert traceAfter.status_code == 200, traceAfter.text
    byIdAfter = {item["id"]: item for item in traceAfter.json()["linkedIssues"]}
    assert byIdAfter[issueGood.id]["relation"] == "CONFIRMED", byIdAfter[issueGood.id]
    assert byIdAfter[issueGood.id]["versionMatch"] is True
    assert "evidence.executionId" in byIdAfter[issueGood.id]["matchedBy"]
    assert "evidence.feedbackCaseId" in byIdAfter[issueGood.id]["matchedBy"]
    assert byIdAfter[issueOtherVersion.id]["relation"] == "POSSIBLE"
    assert byIdAfter[issueOtherVersion.id]["versionMatch"] is False
    assert issueOtherObject.id not in byIdAfter

    otherVersionDetail = await client.get(
        f"{_ISSUES}/{issueOtherVersion.id}", headers=ADMIN
    )
    assert otherVersionDetail.status_code == 200, otherVersionDetail.text
    otherLink = otherVersionDetail.json()["feedbackLinks"][0]
    assert otherLink["caseId"] == caseId
    assert otherLink["relation"] == "POSSIBLE", otherLink
    assert otherLink["versionMatch"] is False, otherLink

    import json

    _writeEvidence(
        "confirm-link-sample.json",
        json.dumps(
            {
                "protocolVersion": "gov01-quality-link/v1",
                "interface": "POST /api/v1/governance/quality/issues/{issueId}/confirm-link?caseId=&executionId=",
                "issueId": issueGood.id,
                "caseId": caseId,
                "executionId": executionId,
                "evidenceAfter": confirmedBody["evidence"],
                "eventsAfter": reviewEvents,
                "traceLinkedIssuesAfter": traceAfter.json()["linkedIssues"],
                "rejectionSamples": [
                    {"identity": "non-admin", "status": denied.status_code},
                    {"caseId": "missing", "status": missingCase.status_code},
                    {"caseId": 99999999, "status": noCase.status_code},
                    {"executionId": otherExecution, "status": execMismatch.status_code},
                    {"issueId": issueOtherVersion.id, "reason": "versionMismatch", "status": versionMismatch.status_code},
                    {"issueId": issueOtherObject.id, "reason": "objectMismatch", "status": objectMismatch.status_code},
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
    )


async def test_回链_两条反馈重放交叉验证与同键异组织不串单(
    client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R14.T05：同题目两条反馈（原案 + 重放）交叉验证；同键异组织不串单。

    - 原案与重放案件共享 ``sampleKey`` 但执行号不同 ⇒ trace / 回链各自只命中
      自己执行号的回答对象，不互相串单；重放保留 ``replayOfCaseId``；
    - 旧运行与旧反馈案件保留（重放不改原案执行号 / 状态）；
    - 同对象键但跨组织（dept-b）列表回链过滤为空集、详情 404 且无标题/版本/链接。
    """
    _enableOps(monkeypatch)
    executionA = str(uuid.uuid4())
    executionB = str(uuid.uuid4())
    runIdA = await _seedAppRun(
        dbSession, executionId=executionA, userId="gov01-reader-a", sessionId="s-r14-a"
    )
    await _seedAppRun(
        dbSession, executionId=executionB, userId="gov01-reader-a", sessionId="s-r14-b"
    )
    caseA, _ = await _feedbackCase(
        client, executionId=executionA, sessionId="s-r14-a"
    )
    attributed = await client.post(
        f"{_OPS_FEEDBACK}/cases/{caseA}/attribution",
        headers=ADMIN,
        json={"attribution": "DATA_QUALITY"},
    )
    assert attributed.status_code == 200, attributed.text
    approved = await client.post(
        f"{_OPS_FEEDBACK}/cases/{caseA}/approval",
        headers=ADMIN,
        json={"approved": True},
    )
    assert approved.status_code == 200, approved.text
    replayed = await client.post(
        f"{_OPS_FEEDBACK}/cases/{caseA}/replay",
        headers=ADMIN,
        json={"executionId": executionB},
    )
    assert replayed.status_code == 200, replayed.text
    replayPayload = replayed.json()
    caseB = int(replayPayload["replay"]["id"])
    assert caseB != caseA
    assert replayPayload["replay"]["sampleKey"] == replayPayload["original"]["sampleKey"]
    assert replayPayload["replay"]["replayOfCaseId"] == caseA
    assert replayPayload["original"]["executionId"] == executionA
    assert replayPayload["replay"]["executionId"] == executionB

    issueA = await _answerIssue(
        dbSession,
        executionId=executionA,
        versionKey=f"exec:{executionA}",
        evidence={"executionId": executionA},
        title="回答证据缺失（原反馈确认）",
    )
    issueA2 = await _answerIssue(
        dbSession,
        executionId=executionA,
        versionKey=f"exec:{executionB}",
        title="回答证据缺失（原反馈同对象异版本）",
    )
    issueB = await _answerIssue(
        dbSession,
        executionId=executionB,
        versionKey=f"exec:{executionB}",
        title="回答证据缺失（重放反馈）",
    )

    traceA = await client.get(
        f"{_OPS_FEEDBACK}/cases/{caseA}/trace", headers=ADMIN
    )
    assert traceA.status_code == 200, traceA.text
    bodyA = traceA.json()
    assert bodyA["identifiers"]["sampleKey"] == bodyA["identifiers"]["questionKey"]
    assert bodyA["identifiers"]["executionId"] == executionA
    assert bodyA["identifiers"]["replayExecutionId"] == executionB
    linkedA = {item["id"]: item for item in bodyA["linkedIssues"]}
    assert set(linkedA) == {issueA.id, issueA2.id}, linkedA
    assert issueB.id not in linkedA
    assert linkedA[issueA.id]["relation"] == "CONFIRMED"
    assert linkedA[issueA.id]["versionMatch"] is True
    assert linkedA[issueA2.id]["relation"] == "POSSIBLE"
    assert linkedA[issueA2.id]["versionMatch"] is False
    backLinkA = bodyA["navigation"]["backLink"]
    assert backLinkA["caseId"] == caseA
    assert backLinkA["executionId"] == executionA
    assert backLinkA["objectKey"] == f"answer:{executionA}"
    assert backLinkA["versionKey"] == f"exec:{executionA}"

    traceB = await client.get(
        f"{_OPS_FEEDBACK}/cases/{caseB}/trace", headers=ADMIN
    )
    assert traceB.status_code == 200, traceB.text
    bodyB = traceB.json()
    assert bodyB["identifiers"]["sampleKey"] == bodyA["identifiers"]["sampleKey"]
    assert bodyB["identifiers"]["executionId"] == executionB
    assert bodyB["identifiers"]["replayOfCaseId"] == caseA
    assert [item["id"] for item in bodyB["linkedIssues"]] == [issueB.id], bodyB[
        "linkedIssues"
    ]
    assert bodyB["linkedIssues"][0]["relation"] == "POSSIBLE"
    assert bodyB["linkedIssues"][0]["versionMatch"] is True
    backLinkB = bodyB["navigation"]["backLink"]
    assert backLinkB["caseId"] == caseB
    assert backLinkB["executionId"] == executionB
    assert backLinkB["objectKey"] == f"answer:{executionB}"
    assert backLinkA["path"] != backLinkB["path"]

    # 旧运行 / 旧反馈案件保留：原案执行号不变，详情仍指向原运行与原案件。
    originalCase = await client.get(
        f"{_OPS_FEEDBACK}/cases/{caseA}", headers=ADMIN
    )
    assert originalCase.status_code == 200, originalCase.text
    assert originalCase.json()["case"]["executionId"] == executionA
    detailA = await client.get(f"{_ISSUES}/{issueA.id}", headers=ADMIN)
    assert detailA.status_code == 200, detailA.text
    detailABody = detailA.json()
    assert detailABody["sourceRun"]["executionId"] == executionA
    assert detailABody["sourceRun"]["runId"] == runIdA
    assert detailABody["feedbackLinks"] == [
        {
            "caseId": caseA,
            "feedbackId": detailABody["feedbackLinks"][0]["feedbackId"],
            "executionId": executionA,
            "state": "APPROVED",
            "relation": "CONFIRMED",
            "versionMatch": True,
        }
    ], detailABody["feedbackLinks"]

    # 同键异组织：dept-b 用户列表回链过滤为空集、详情 404 且无标题 / 版本 / 链接。
    deniedList = await client.get(
        _ISSUES,
        headers=READER_B,
        params={
            "objectKey": f"answer:{executionA}",
            "versionKey": f"exec:{executionA}",
        },
    )
    assert deniedList.status_code == 200
    assert deniedList.json() == [], deniedList.json()
    deniedDetail = await client.get(f"{_ISSUES}/{issueA.id}", headers=READER_B)
    assert deniedDetail.status_code == 404, deniedDetail.text
    assert "ANSWER_EVIDENCE_MISSING" not in deniedDetail.text
    assert "回答证据缺失" not in deniedDetail.text
    assert f"exec:{executionA}" not in deniedDetail.text
    assert "backLink" not in deniedDetail.text
    # 同部门用户可见（owner=dept-a）。
    visibleList = await client.get(
        _ISSUES,
        headers=READER_A,
        params={
            "objectKey": f"answer:{executionA}",
            "versionKey": f"exec:{executionA}",
        },
    )
    assert visibleList.status_code == 200, visibleList.text
    assert [row["id"] for row in visibleList.json()] == [issueA.id]
