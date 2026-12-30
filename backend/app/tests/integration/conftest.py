"""integration 测试统一走真实 PostgreSQL + 完整 API 链路（强制规则：Harness/rules/测试规范.md）。

覆盖根 conftest 的 sqlite client/dbSession fixtures：
- client：真实 PG + 每测试 TRUNCATE + buildTestApp，从 HTTP 入口走完整链路
- dbSession：真实 PG 会话（与 client 同一引擎/工厂），供 Arrange 造数 / Assert 验库

每个测试独立引擎并在结束 dispose（pytest-asyncio 每测试独立事件循环，避免 loop 错配）。
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from httpx import AsyncClient
from neo4j import Driver, GraphDatabase
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.models import DataSource, KpiCatalog
from app.infrastructure import business_db_pool
from app.infrastructure import database as dbModule
from app.infrastructure.llm.embedding_provider_factory import resetEmbeddingClientCache
from app.infrastructure.security import crypto
from app.services.agent_binding_cache import agent_binding_cache
from app.services.agent_tool_config_registry import agent_tool_config_registry
from app.tests import _pg_support
from app.tests._neo4j_support import (
    assertAppNeo4jIsIsolated,
    installTestNeo4jEnv,
    resolveTestNeo4jUri,
)
from app.tests.milvus_isolation import dropOntologyCollectionsForTest
from app.utils.qa_perf_ops import timedOperation

logger = logging.getLogger(__name__)


@pytest.fixture(scope="session", autouse=True)
def isolateNeo4jEnv() -> None:
    """会话级把应用侧 Neo4j 配置钉到测试实例（2026-10-03 事故）。

    放在 fixture 而不是 conftest 导入期：导入期抛错会让 `pytest app/tests` 变成
    **整体收集错误**，连 unit 套件都跑不了 —— 爆炸半径过大。会话级 fixture 只让
    integration 变红（`pytest app/tests/unit` 根本不加载本 conftest），这才是
    期望的规模：宁可 integration 红，也不能让破坏性清理落到生产图谱上。

    会话级早于任何函数级夹具实例化，故 `neo4jCleanDriver` 生效时配置已就位；
    同时 `closeDriver()` 会丢弃被 `isNeo4jAvailable()` 探测时缓存的生产 driver。
    """
    installTestNeo4jEnv()


@pytest.fixture(autouse=True)
def enableGraphCleanup(monkeypatch: pytest.MonkeyPatch) -> None:
    """本作用域**打开**「删文档 ⇒ 清业务图孤儿」的开关（根 conftest 默认关）。

    与 `isolateNeo4jEnv`（会话级把 app 侧 URI 钉到测试实例）配套：只有当
    被测代码连的确实是**测试实例**时，写图才安全 ⇒ 这里才允许打开。
    per-test monkeypatch ⇒ 只在本作用域的用例期间生效，退出即还原
    （根 conftest 的「关」是进程级的兜底）。
    """
    monkeypatch.setenv("DOCUMENT_GRAPH_CLEANUP_ENABLED", "1")


@pytest.fixture()
async def client() -> AsyncIterator[AsyncClient]:
    """完整 API 链路客户端：真实 PG（覆盖根 conftest 的 sqlite 内存库 client）。"""
    getSettings.cache_clear()
    crypto.resetFernet()
    resetEmbeddingClientCache()  # embedding provider 缓存跨测试清理（seed 数据会被 TRUNCATE）
    # 业务数据源适配器缓存跨测试清理（**同一 id 会复用**）：
    # business_db_pool._adapters 是**进程级**注册表、键只有 datasourceId；集成夹具每用例
    # TRUNCATE ... RESTART IDENTITY CASCADE ⇒ data_source 自增序列复位 ⇒ 后一个用例新建的
    # 数据源会**复用同一个 id** ⇒ get_adapter(同 id) 直接取到前一个用例留下的适配器
    # （可能指向别的主机，例如 Oracle 占位 DSN）⇒ 真实查询时去连错误主机 / 触发
    # conftest 的「测试不得发起真实 Oracle 连接」守卫（2026-12-29 CI run 52565514842：
    # integration shard 1 因此 11 例净新增失败）。
    # 逐个文件补 releaseAdapterForRecycledId（#352 的做法）只治已知的几个文件 ⇒
    # 任何新增/换序的文件都会再次踩到 ⇒ 这里在夹具层**每用例清空**（根治）。
    # 只**摘掉缓存条目**、不 dispose 引擎：引擎绑定在各自的事件循环上（pytest-asyncio
    # 每用例新循环）⇒ 跨循环 dispose 会挂起（实测 5 分钟超时）⇒ 引擎交给 GC / 各自夹具 teardown。
    business_db_pool.clear_adapter_cache()
    async for ac in _pg_support.pgApiClient():
        yield ac


@pytest.fixture()
async def dbSession(client: AsyncClient) -> AsyncIterator[AsyncSession]:
    """真实 PG 会话：依赖 client 确保 pgApiClient 已替换全局会话工厂。"""
    factory = dbModule.getSessionFactory()
    async with factory() as session:
        yield session


# ---------------------------------------------------------------------------
# Neo4j fixtures（M0 Unified ID：从 conftest_neo4j.py 合并）
# 约定：
#   - 清空 Class / Property / Metric 三类节点发生在**测试结束后**（teardown，`yield` 之后），
#     **不是启动前** ⇒ 同一分片里更早文件留下的残留会进入首个用到本夹具的用例
#     （CI 分片按 `find ... | sort` 下标 mod 4 切分 ⇒ 哪些文件同分片会随目录变动而变，
#     详见 Harness/changes/fix-schema-ssot-alignment/summary.md §8.9）
#   - **连接目标必须来自 TEST_NEO4J_URI**（独立测试实例），未配置即 fail-fast ——
#     见 _neo4j_support.py。2026-10-03 事故：此夹具用 settings.neo4jUri 的默认值
#     bolt://localhost:7687（= 生产容器）执行了 DETACH DELETE，清空线上图谱。
#   - 不 mock 外部 driver（直接连独立测试实例）
#   - 不用 lifespan_context（与 _testapp 启动分离，避免反复重启）
#   - 通过 getSettings() 读凭据，与生产代码走同一配置源；**只有 URI 强制隔离**
# ---------------------------------------------------------------------------


@pytest.fixture
async def neo4jCleanDriver() -> AsyncIterator[Driver]:
    """返回已连接的 Neo4j driver，测试结束自动清空 Class/Property/Metric。

    用同步 GraphDatabase.driver 仍 async 兼容：driver 仅持有连接池，实际
    session 操作由 pytest-asyncio 在事件循环里调度；session.run 是同步阻塞
    调用，对每测试 < 100 个节点的清仓足够快。

    未设 `TEST_NEO4J_URI` 时在**建立连接之前**抛 RuntimeError：清空动作是破坏性的，
    宁可这个套件全红，也不能静默落到生产实例上。
    """
    settings = getSettings()
    driver: Driver = GraphDatabase.driver(
        resolveTestNeo4jUri(),
        auth=(settings.neo4jUser, settings.neo4jPassword),
    )
    yield driver
    assertAppNeo4jIsIsolated()  # 清理前复查配置未漂移
    with (
        timedOperation("neo4j", "neo4j.cleanup", collectionAlias="graph"),
        driver.session() as session,
    ):
        session.run(
            "MATCH (n) WHERE n:Class OR n:Property OR n:Metric "
            "OR n:ReleaseClass OR n:ReleaseProperty OR n:ReleaseMetric "
            "OR n:ReleaseKpiCatalog DETACH DELETE n"
        )
    driver.close()


@pytest.fixture
async def neo4jSeedClasses(neo4jCleanDriver: Driver) -> AsyncIterator[Driver]:
    """种入 3 个 Class 节点：1 个带 unified_id，2 个不带（待回填）。"""
    with (
        timedOperation("neo4j", "neo4j.seed", collectionAlias="graph"),
        neo4jCleanDriver.session() as session,
    ):
        session.run(
            "CREATE (c:Class {unified_id: 'obj:supplier:S001', name: '供应商'})"
        )
        session.run("CREATE (c:Class {id: 100, name: '物料'})")
        session.run("CREATE (c:Class {id: 101, name: '客户'})")
    yield neo4jCleanDriver


@pytest.fixture
def mockEmbeddingService():
    """EmbeddingService 的替身，模拟 generateEmbedding。

    向量是固定常数（不是真实 LLM 输出），但保证相同文本得到相同向量，
    这样 searchDocuments 能用相同 query 命中刚刚 ingest 的文档。
    """
    svc = AsyncMock()

    async def fake_embed(text: str, **_kw)-> list[float]:
        # 用文本长度作种子，让同一文本生成同一向量（保证 search 能命中）
        seed = sum(ord(c) for c in text) % 100
        return [float(seed) / 100.0 + 0.001 * i for i in range(1024)]

    svc.generateEmbedding = fake_embed
    return svc


@pytest.fixture
def fakeMinio(monkeypatch):
    """假 MinIO：不联网络，只记录调用。

    用 MagicMock 而不是替身函数：本用例只关心「写没写、写的是不是原始
    字节」，不该顺带把 putSourceObject 对 SDK 的调用形状（位置参还是
    关键字参）钉成测试契约 —— 那是 Task 4 单测的职责。
    """
    fake = MagicMock()
    fake.bucket_exists.return_value = True
    monkeypatch.setattr(
        "app.infrastructure.object_storage._getClient", lambda: fake
    )
    return fake


@pytest.fixture(autouse=True)
async def warmAgentCaches(dbSession: AsyncSession) -> AsyncIterator[None]:
    """每个测试前 warmUp agent_binding_cache + agent_tool_config_registry。

    集成测试无 lifespan（TestClient/TestApp 不触发 startup），原 in-memory
    registry 不需要 warmUp；DB-backed registry（feat-agent-tool-config-db）必须显式
    warmUp，否则 runtime 测试会因 'Registry 未 warmUp' 抛 RuntimeError。

    seed_agent_tool_configs（3 个内置工具 upsert）由 lifespan 完成；集成测试
    走 TRUNCATE+seed 路径，先 upsert 再 warmUp。
    """
    from scripts.seed_agent_tool_configs import seedAgentToolConfigs

    with timedOperation("postgres", "pg.seed_tool_configs", collectionAlias="agent_tool_config"):
        await seedAgentToolConfigs(dbSession)
        await dbSession.commit()
    # feat-data-domain-layer：域/层规则 seed 先行（BO seed 的 primary_domain_id
    # FK 依赖 PROCUREMENT 行；registry warmUp 供 DataDomainCodeType validator 用）
    from scripts.seed_data_domain import seedDataDomains, seedLayerRules

    with timedOperation("postgres", "pg.seed_data_domain", collectionAlias="data_domain"):
        await seedDataDomains(dbSession)
        await seedLayerRules(dbSession)
    # Seed business_object rows so FK targets exist for entity_mapping /
    # feature_definition / document_entity_relation tests (Task 8 FK constraint).
    # 0133 收紧 header NOT NULL：BO seed 需 ontology_class 解析 header，
    # 测试库 truncate 后补种最小 header 类集合
    from app.tests._pg_support import seedHeaderOntologyClasses
    from scripts.seed_business_objects import seedBusinessObjects

    with timedOperation("postgres", "pg.seed_business_objects", collectionAlias="business_object"):
        await seedHeaderOntologyClasses(dbSession)
        await seedBusinessObjects(dbSession)

    with timedOperation("postgres", "pg.registry_warmup", collectionAlias="registries"):
        agent_binding_cache.invalidate()
        await agent_binding_cache.warmUp(dbSession)
        agent_tool_config_registry.invalidate()
        await agent_tool_config_registry.warmUp(dbSession)
        # warmUp feature_rule_registry（feat-feature-rule-config）：集成测试无
        # lifespan，必须显式 warmUp，否则 runtime 测试会因 'Registry 未 warmUp'
        # 抛 RuntimeError。seedFeatureRules 先行确保运行时测试有规则可评估。
        from app.services.feature_rule_registry import feature_rule_registry
        from scripts.seed_feature_rules import seedFeatureRules

        await seedFeatureRules(dbSession)
        await dbSession.commit()
        feature_rule_registry.invalidate()
        await feature_rule_registry.warmUp(dbSession)
        # warmUp business_object_registry：DB-backed registry，集成测试无 lifespan
        # 必须显式 warmUp，否则 runtime 测试会因 'Registry 未 warmUp' 抛 RuntimeError。
        from app.services.business_object_registry import businessObjectRegistry

        businessObjectRegistry.invalidate()
        await businessObjectRegistry.warmUp(dbSession)
        # feat-data-domain-layer：域/层规则 registry（validator 同步快路径依赖）
        from app.services.data_domain_registry import dataDomainRegistry
        from app.services.layer_rule_registry import layerRuleRegistry

        dataDomainRegistry.invalidate()
        await dataDomainRegistry.warmUp(dbSession)
        layerRuleRegistry.invalidate()
        await layerRuleRegistry.warmUp(dbSession)
        # Phase 1.4：warmUp kpi_match_cache（L1 匹配依赖）
        from app.services.kpi_match_cache import kpi_match_cache
        kpi_match_cache.onKpiChanged()
        await kpi_match_cache.warmUp(dbSession)
        # feat-semantic-release P1b：Registry 是进程级缓存（DB 每次 TRUNCATE 重建），
        # 不清会跨用例拿到上一个用例的快照。写路径上线后这里也是测试间的失效兜底。
        from app.services.semantic_registry_service import semanticRegistry

        semanticRegistry.invalidate()
    # 文档类型字典（0187）：12 项种子。
    # **为什么这里要补种**：迁移 0187 的种子只在 `alembic upgrade head` 之后存在，
    # 而本夹具链的 `client` 每个用例都 TRUNCATE 全库 ⇒ 迁移种子随表一起没了。
    # 用可重跑的幂等 seed 脚本（与迁移共用同一份 SSOT 常量）补种 ⇒
    # 任何集成用例（含字典 API 用例）都能拿到 12 行文档类型。
    from scripts.seed_document_type_dictionary import seed_document_type_dictionary

    with timedOperation(
        "postgres", "pg.seed_document_type_dictionary", collectionAlias="document_type"
    ):
        await seed_document_type_dictionary(dbSession)
    # 关掉 warmUp SELECT 留下的隐式事务：否则 dbSession 持有 AccessShareLock，
    # 阻塞后续 pgSession/engine B 的 TRUNCATE（feat-agent-tool-config-db 教训）
    await dbSession.commit()
    yield
    agent_binding_cache.invalidate()
    agent_tool_config_registry.invalidate()
    feature_rule_registry.invalidate()
    businessObjectRegistry.invalidate()
    from app.services.data_domain_registry import dataDomainRegistry
    from app.services.layer_rule_registry import layerRuleRegistry

    dataDomainRegistry.invalidate()
    layerRuleRegistry.invalidate()
    from app.services.kpi_match_cache import kpi_match_cache
    kpi_match_cache.onKpiChanged()
    from app.services.semantic_registry_service import semanticRegistry

    semanticRegistry.invalidate()


# ---------------------------------------------------------------------------
# Milvus fixtures（M0 Unified ID：3-collection 重构）
# 约定：
#   - sync fixtures（Milvus client 本身是 sync API，不是 asyncio）
#   - 真实 Milvus 容器 qa-milvus:19530，不 mock
#   - embedding 维度恒为 1024（_DIM），与 bge-m3 模型一致
#   - Task M2 落地后需扩展 _dropOntologyCollections 以 drop 3 个新集合
# ---------------------------------------------------------------------------

_EMBEDDING_DIM = 1024


# 隔离策略与闸门实现搬到 app/tests/milvus_isolation.py：那里能被单元测试直接
# 调用。写在 conftest 里就只能靠「跑一次 integration」验证，而把闸门调用删掉
# 同样会让 integration 全绿 —— 正是要堵的回归类（见该模块 docstring）。
_dropOntologyCollections = dropOntologyCollectionsForTest


@pytest.fixture
def milvusCleanClient():
    """真实 Milvus 清空夹具：测试前后各 drop 一次 ontology_embeddings。

    后置 drop 保证下一轮测试拿到干净状态。
    """
    _dropOntologyCollections()
    yield
    _dropOntologyCollections()


@pytest.fixture
def milvusSeedOntology(milvusCleanClient):
    """种入 3 条 ontology 行（type='class'）：供应商 / 物料 / 客户。"""
    from app.infrastructure.milvus_client import insertEmbeddings

    insertEmbeddings([
        {"ontology_id": 1001, "type": "class", "name": "供应商", "alias": "supplier", "description": "", "embedding": [0.0] * _EMBEDDING_DIM},
        {"ontology_id": 1002, "type": "class", "name": "物料", "alias": "material", "description": "", "embedding": [0.0] * _EMBEDDING_DIM},
        {"ontology_id": 1003, "type": "class", "name": "客户", "alias": "customer", "description": "", "embedding": [0.0] * _EMBEDDING_DIM},
    ])
    return {"seeded": 3}


@pytest.fixture
def milvusSeedAllTypes(milvusCleanClient):
    """种入 3 条跨类型 ontology 行：1 class + 1 property + 1 metric。

    用于验证类型过滤（typeFilter=class/property/metric）的检索收敛。
    """
    from app.infrastructure.milvus_client import insertEmbeddings

    insertEmbeddings([
        {"ontology_id": 2001, "type": "class", "name": "Class1", "alias": "", "description": "", "embedding": [0.1] * _EMBEDDING_DIM},
        {"ontology_id": 2002, "type": "property", "name": "Property1", "alias": "", "description": "", "embedding": [0.2] * _EMBEDDING_DIM},
        {"ontology_id": 2003, "type": "metric", "name": "Metric1", "alias": "", "description": "", "embedding": [0.3] * _EMBEDDING_DIM},
    ])
    return {"seeded": 3}


@pytest.fixture
def milvusSeedExternalId(milvusCleanClient):
    """种入 3 条 ontology 行（1 class + 1 property + 1 metric），每行 external_id
    已预填为可解析的 unified_id 形式，方便 reconcile 校验。

    Reuses insertEmbeddingsDual (Task M3) which writes to BOTH old + new collections.
    The new collections' external_id fields carry the unified_id values used for
    reconcile matching.
    """
    from app.infrastructure.milvus_client import insertEmbeddingsDual

    insertEmbeddingsDual([
        {"ontology_id": 5001, "type": "class", "name": "ClassS001",
         "alias": "", "description": "",
         "embedding": [0.5] * _EMBEDDING_DIM,
         "external_id": "obj:class:5001"},
        {"ontology_id": 5002, "type": "property", "name": "PropP001",
         "alias": "", "description": "",
         "embedding": [0.6] * _EMBEDDING_DIM,
         "external_id": "obj:property:5002"},
        {"ontology_id": 5003, "type": "metric", "name": "MetricM001",
         "alias": "", "description": "",
         "embedding": [0.7] * _EMBEDDING_DIM,
         "external_id": "obj:metric:5003"},
    ])
    return {"seeded": 3, "external_ids": ["obj:class:5001", "obj:property:5002", "obj:metric:5003"]}


@pytest.fixture
def milvusSeedEmptyExternalId(milvusCleanClient):
    """种入 3 条「backfill 之前」的本体行：external_id 为空串。

    生产本体写入路径（`ontology_service` 同步 embedding）**不传** external_id
    ⇒ 落库为空串，随后由 `scripts/backfill_milvus_external_id` 回填。本夹具
    如实复刻该状态 ⇒ **不要**为了「方便对账」在这里预填 external_id。

    回归来历（2026-11-13）：`_insertIntoNewCollection` 从「external_id 一律写空」
    改为「透传记录上的 external_id」（KPI 行需要 kpi_code）后，旧夹具预填的值
    真的落了库 ⇒ backfill 扫不到待回填行 ⇒ 3 条 backfill 用例在 CI 全红
    （`expected 3 rows backfilled, got 0`）。夹具尾部的自检就是为了让这种
    「前提不成立」在夹具处直接失败，而不是让用例以 `written == 0` 间接失败。
    """
    from app.infrastructure.milvus_client import (
        insertEmbeddingsDual,
        queryClassEmbeddings,
    )

    insertEmbeddingsDual([
        {"ontology_id": 5001, "type": "class", "name": "ClassS001",
         "alias": "", "description": "",
         "embedding": [0.5] * _EMBEDDING_DIM},
        {"ontology_id": 5002, "type": "property", "name": "PropP001",
         "alias": "", "description": "",
         "embedding": [0.6] * _EMBEDDING_DIM},
        {"ontology_id": 5003, "type": "metric", "name": "MetricM001",
         "alias": "", "description": "",
         "embedding": [0.7] * _EMBEDDING_DIM},
    ])

    # 自检（fixture 前置条件，不是用例断言）：确实种出了 external_id 为空的行
    seeded = [r for r in queryClassEmbeddings() if r.get("ontology_id") == 5001]
    assert seeded, "5001 未种入 ontology_class_embeddings"
    assert seeded[0].get("external_id") == "", (
        "夹具应种出 external_id 为空的行（backfill 的前提），实得 "
        f"{seeded[0].get('external_id')!r}"
    )
    return {"seeded": 3}


# ---------------------------------------------------------------------------
# KPI Catalog + DataSource fixtures (F2 §5.4)
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def seed_data_source(dbSession: AsyncSession) -> DataSource:
    """F2 §5.4: 默认 is_active=true 的 DataSource fixture。"""
    ds = DataSource(
        name="TEST_DS_DEFAULT",
        type="mysql",
        host="x", port=3306,
        database_name="x", username="x",
        password_encrypted="x",
        is_active=True,
    )
    dbSession.add(ds)
    await dbSession.commit()
    await dbSession.refresh(ds)
    return ds


@pytest_asyncio.fixture
async def seed_inactive_data_source(dbSession: AsyncSession) -> DataSource:
    """F2 I2: is_active=false 的 DataSource fixture。"""
    ds = DataSource(
        name="INACTIVE_TEST_DS",
        type="mysql",
        host="x", port=3306,
        database_name="x", username="x",
        password_encrypted="x",
        is_active=False,
    )
    dbSession.add(ds)
    await dbSession.commit()
    await dbSession.refresh(ds)
    return ds


@pytest_asyncio.fixture
async def sample_kpi(dbSession: AsyncSession, seed_data_source: DataSource) -> KpiCatalog:
    """F2 I3: 绑定了 seed_data_source 的 KpiCatalog。"""
    kpi = KpiCatalog(
        kpi_code="SAMPLE_KPI_FIXTURE",
        kpi_name="sample",
        business_definition="d",
        formula="SUM(x)",
        numerator="x",
        denominator=None,
        grain="g",
        unit="u",
        data_source="legacy_text",
        owner="o",
        version="1",  # model: Mapped[str]，不是 int
        # status 默认 KpiStatus.DRAFT（server_default 也是 DRAFT.value），不传
        metric_id=None,
        created_by="u",
        semantic_keywords=[],
        match_threshold=Decimal("0.5"),  # Numeric(3,2) → 必须 Decimal
        datasource_id=seed_data_source.id,
    )
    dbSession.add(kpi)
    await dbSession.commit()
    await dbSession.refresh(kpi)
    return kpi
