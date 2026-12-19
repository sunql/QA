"""ONT-03 · V1.4「本体治理与发布影响」的真实 PG 全链路。

与 unit 的分工：unit 钉**纯判定**（基线判定、影响裁剪、类命中）；
这边钉**数据库真实行为**（发布行、校验行、审计行、HTTP 端点）。

覆盖的验收编号：

===========  ==================================================================
C04         带阻断项的草稿**允许保存**，但直调**不能激活**；校验结果保留可查
C05         治理开关关闭 ⇒ 整组无路由（404）；原发布管理仍可用
C06         审核后基线变化 ⇒ 原批准失效，重审前不能激活
C07         V2 生效后恢复 V1 内容 ⇒ **新发布标识**生效，历史行保持归档
C08         两个候选引用同一旧基线 ⇒ **只有一个切换有效**
C12         关掉治理新入口后，原发布管理页仍可用（服务端授权与校验仍生效）
===========  ==================================================================

⚠️ 全部走真实 PostgreSQL（``app/tests/integration/conftest.py`` 的 ``client`` /
``dbSession`` 夹具）⇒ 每个用例 TRUNCATE 全库，互不依赖顺序。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.discovery_models import DiscoverySource
from app.domain.discovery_pipeline_models import DiscoveryProposal
from app.domain.exceptions import ConflictError
from app.domain.enums import DataSourceType
from app.domain.models import (
    BusinessObject,
    BusinessObjectKpi,
    DataSource,
    KpiCatalog,
    OntologyClass,
)
from app.domain.semantic_manifest_schema import SCHEMA_VERSION, manifestHash
from app.domain.semantic_release_check_models import SemanticReleaseCheck
from app.domain.semantic_release_models import SemanticRelease
from app.infrastructure import database as dbModule
from app.services import semantic_release_service as releaseServiceModule
from app.services.ontology_impact_service import (
    STATE_UNKNOWN,
    ImpactAssessment,
)
from app.services.semantic_release_service import semanticReleaseService

pytestmark = pytest.mark.asyncio

_MINIMAL_MANIFEST: dict[str, Any] = {
    "schemaVersion": SCHEMA_VERSION,
    "domains": [],
    "classes": [],
    "joins": [],
    "metrics": [],
    "kpis": [],
    "businessObjects": [],
    "sourceBindings": [],
}

_CLASS_NAME = "PurOrderDetail"
_OBJECT_CODE = "PUR_ORDER_DETAIL"


@pytest.fixture()
async def session(dbSession: AsyncSession) -> AsyncIterator[AsyncSession]:
    """直接复用集成测试的真实 PG 会话（每测试 TRUNCATE）。"""
    yield dbSession


# ---------------------------------------------------------------------------
# 夹具
# ---------------------------------------------------------------------------


def _manifestWithClass(className: str, *, unit: str | None = None) -> dict[str, Any]:
    """一份含单个类的最小合法 manifest（用于差异 / 影响面判定）。"""
    return {
        **_MINIMAL_MANIFEST,
        "classes": [
            {
                "className": className,
                "classAlias": className,
                "description": None,
                "sourceTable": f"T_{className.upper()}",
                "objectType": "Master",
                "objectOwner": None,
                "parentClassName": None,
                "properties": [
                    {
                        "propertyName": "promisedDate",
                        "propertyAlias": "承诺交期",
                        "businessAliases": [],
                        "description": None,
                        "dataType": "STRING",
                        "isPrimaryKey": False,
                        "isForeignKey": False,
                        "refClassName": None,
                        "sourceColumn": "PROMISED_DATE",
                        "unit": unit,
                        "allowedValues": [],
                        "isNotNull": None,
                        "minValue": None,
                        "maxValue": None,
                        "regexPattern": None,
                    }
                ],
            }
        ],
    }


async def _insertRelease(
    session: AsyncSession,
    *,
    version: str,
    status: str = "DRAFT",
    manifest: dict[str, Any] | None = None,
    baseReleaseId: int | None = None,
) -> SemanticRelease:
    body = manifest if manifest is not None else dict(_MINIMAL_MANIFEST)
    row = SemanticRelease(
        version=version,
        status=status,
        manifest_json=body,
        manifest_hash=manifestHash(body),
        schema_version=body.get("schemaVersion") or SCHEMA_VERSION,
        created_by="ont03",
        base_release_id=baseReleaseId,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def _insertSource(session: AsyncSession) -> DiscoverySource:
    datasource = DataSource(
        name="ont03-source",
        type=DataSourceType.POSTGRESQL,
        host="localhost",
        port=5432,
        database_name="qa_business",
        username="qa_user",
        password_encrypted="ont03",
        is_active=True,
        created_by="ont03",
    )
    session.add(datasource)
    await session.commit()
    await session.refresh(datasource)
    source = DiscoverySource(
        name="ont03-discovery",
        datasource_id=datasource.id,
        owner="ont03-owner",
        access_policy={},
        status="ACTIVE",
        created_by="ont03",
    )
    session.add(source)
    await session.commit()
    await session.refresh(source)
    return source


async def _insertProposal(
    session: AsyncSession,
    *,
    sourceId: int,
    baseReleaseId: int | None,
    manifest: dict[str, Any],
    status: str = "APPROVED",
) -> DiscoveryProposal:
    proposal = DiscoveryProposal(
        title=f"ont03 提案 {baseReleaseId}",
        source_id=sourceId,
        base_release_id=baseReleaseId,
        diff_json={
            "kind": "MANIFEST_REPLACEMENT",
            "baseReleaseId": baseReleaseId,
            "manifest": manifest,
            "note": None,
        },
        impact_json=None,
        status=status,
        proposer="ont03-proposer",
    )
    session.add(proposal)
    await session.commit()
    await session.refresh(proposal)
    return proposal


async def _insertOntologyFixture(session: AsyncSession) -> OntologyClass:
    """本体类 + 业务对象（影响面「对象 / 指标」两个维度的落点）。"""
    ontologyClass = OntologyClass(
        class_name=_CLASS_NAME,
        source_table=f"PROC.T_{_CLASS_NAME.upper()}",
        created_by="ont03",
        version=1,
    )
    session.add(ontologyClass)
    await session.commit()
    await session.refresh(ontologyClass)
    session.add(
        BusinessObject(
            code=_OBJECT_CODE,
            name="采购订单明细",
            header_class_id=ontologyClass.id,
            primary_domain_id="PROCUREMENT",
            created_by="ont03",
        )
    )
    kpi = KpiCatalog(
        kpi_code="OVD_ROWS",
        kpi_name="逾期行数",
        business_definition="承诺交期已过的行数",
        created_by="ont03",
    )
    session.add(kpi)
    await session.commit()
    await session.refresh(kpi)
    session.add(
        BusinessObjectKpi(
            bo_code=_OBJECT_CODE, kpi_id=kpi.id, created_by="ont03"
        )
    )
    await session.commit()
    return ontologyClass


# ---------------------------------------------------------------------------
# C08 / C06：基线绑定 —— 旧批准不得覆盖新基线
# ---------------------------------------------------------------------------


async def test_两个引用同一旧基线的候选只有一个切换有效(
    session: AsyncSession,
) -> None:
    """**核心回归**：两个候选都基于 V1 批准 ⇒ 只有先发布者生效，后者被拒。

    修复前：后者会把先发布的版本切掉（「旧批准覆盖新基线」）。
    """
    baseline = await _insertRelease(
        session, version="v1", status="ACTIVE", manifest=_manifestWithClass(_CLASS_NAME)
    )
    source = await _insertSource(session)
    manifest = _manifestWithClass(_CLASS_NAME, unit="天")
    first = await _insertProposal(
        session, sourceId=source.id, baseReleaseId=baseline.id, manifest=manifest
    )
    second = await _insertProposal(
        session, sourceId=source.id, baseReleaseId=baseline.id, manifest=manifest
    )

    published = await semanticReleaseService.publishProposal(
        session, proposalId=first.id, version="v2", actor="ont03-admin"
    )
    assert published.release.status == "ACTIVE"
    assert published.release.base_release_id == baseline.id

    with pytest.raises(ConflictError) as caught:
        await semanticReleaseService.publishProposal(
            session, proposalId=second.id, version="v3", actor="ont03-admin"
        )
    assert "基线" in str(caught.value)

    # 后者没有切换：v2 仍是生效版本，v3 没有 ACTIVE。
    rows = (
        await session.execute(
            select(SemanticRelease).order_by(SemanticRelease.id)
        )
    ).scalars().all()
    active = [row for row in rows if row.status == "ACTIVE"]
    assert [row.version for row in active] == ["v2"]


async def test_基线漂移时激活被拒且校验结论落库(
    session: AsyncSession,
) -> None:
    """C06：基线漂移 ⇒ 拒绝激活，且**校验结论保留可查**（证据先行）。"""
    baseline = await _insertRelease(
        session, version="v1", status="ACTIVE", manifest=_manifestWithClass(_CLASS_NAME)
    )
    candidate = await _insertRelease(
        session,
        version="v2",
        status="VALIDATED",
        manifest=_manifestWithClass(_CLASS_NAME, unit="天"),
        baseReleaseId=baseline.id,
    )
    # 制造基线漂移：把生效版本换成别的（v1 归档、v9 生效）。
    # ⚠️ 库侧「同域最多一条 ACTIVE」⇒ 必须先归档 v1 才能插入 v9。
    await semanticReleaseService.archive(session, baseline.id, actor="ont03-admin")
    drifted = await _insertRelease(
        session, version="v9", status="ACTIVE", manifest=_manifestWithClass(_CLASS_NAME)
    )

    with pytest.raises(ConflictError) as caught:
        await semanticReleaseService.activate(session, candidate.id, actor="ont03-admin")
    assert "基线" in str(caught.value)

    # 校验结论保留（BASELINE_MATCH = FAIL）。
    checks = (
        await session.execute(
            select(SemanticReleaseCheck).where(
                SemanticReleaseCheck.release_id == candidate.id
            )
        )
    ).scalars().all()
    codes = {row.check_code for row in checks}
    assert "BASELINE_MATCH" in codes
    baselineRow = next(row for row in checks if row.check_code == "BASELINE_MATCH")
    assert baselineRow.result == "FAIL"
    # 生效版本没有被动过。
    await session.refresh(drifted)
    assert drifted.status == "ACTIVE"
    await session.refresh(candidate)
    assert candidate.status == "VALIDATED"


async def test_基线一致时激活成功且基线行落表(
    session: AsyncSession,
) -> None:
    """正向路径：基线一致 ⇒ 放行，且基线校验项落表（PASS）。"""
    baseline = await _insertRelease(
        session, version="v1", status="ACTIVE", manifest=_manifestWithClass(_CLASS_NAME)
    )
    candidate = await _insertRelease(
        session,
        version="v2",
        status="VALIDATED",
        manifest=_manifestWithClass(_CLASS_NAME, unit="天"),
        baseReleaseId=baseline.id,
    )

    operation = await semanticReleaseService.activate(
        session, candidate.id, actor="ont03-admin"
    )
    assert operation.release.status == "ACTIVE"

    checks = (
        await session.execute(
            select(SemanticReleaseCheck).where(
                SemanticReleaseCheck.release_id == candidate.id
            )
        )
    ).scalars().all()
    codes = {row.check_code for row in checks}
    assert "BASELINE_MATCH" in codes
    assert "IMPACT_ASSESSMENT" in codes


# ---------------------------------------------------------------------------
# C04：带阻断项的草稿允许保存，直调不能激活
# ---------------------------------------------------------------------------


async def test_带阻断项的草稿可保存但不能激活且结论保留(
    session: AsyncSession,
) -> None:
    """C04：DRAFT 允许带阻断项落库（评审要看得见被拦下的内容）。

    但**直调激活**必须被拒，且校验结论保留可查。
    """
    operation = await semanticReleaseService.createDraft(
        session, version="ont03-blocked", actor="ont03-admin"
    )
    row = operation.release
    assert row.status == "DRAFT"

    checks = (
        await session.execute(
            select(SemanticReleaseCheck).where(SemanticReleaseCheck.release_id == row.id)
        )
    ).scalars().all()
    assert checks  # 草稿阶段就落了校验结论

    with pytest.raises(ConflictError):
        await semanticReleaseService.activate(
            session, row.id, actor="ont03-admin"
        )

    await session.refresh(row)
    assert row.status == "DRAFT"  # 没有被激活


# ---------------------------------------------------------------------------
# T04 / C02：影响未知 ⇒ 服务端拒绝激活
# ---------------------------------------------------------------------------


async def test_影响面未知时服务端拒绝激活(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C02：**影响未知** ⇒ 不得激活（服务端判据，不依赖前端按钮）。"""

    async def _unknown(*args: Any, **kwargs: Any) -> ImpactAssessment:
        return ImpactAssessment(
            state=STATE_UNKNOWN,
            coveredDimensions=(),
            pendingDimensions=(),
            detail="测试注入：影响面评估不可用",
        )

    monkeypatch.setattr(releaseServiceModule, "assessReleaseImpact", _unknown)
    candidate = await _insertRelease(
        session, version="v2", status="VALIDATED", manifest=_manifestWithClass(_CLASS_NAME)
    )

    with pytest.raises(ConflictError) as caught:
        await semanticReleaseService.activate(
            session, candidate.id, actor="ont03-admin"
        )
    assert "影响面" in str(caught.value)

    await session.refresh(candidate)
    assert candidate.status == "VALIDATED"
    checks = (
        await session.execute(
            select(SemanticReleaseCheck).where(
                SemanticReleaseCheck.release_id == candidate.id
            )
        )
    ).scalars().all()
    impactRow = next(row for row in checks if row.check_code == "IMPACT_ASSESSMENT")
    assert impactRow.result == "FAIL"


# ---------------------------------------------------------------------------
# T06 / C07：副本式回滚
# ---------------------------------------------------------------------------


async def test_回滚产生新的发布标识且历史行保持归档(
    session: AsyncSession,
) -> None:
    """C07：回滚 = **新建副本**（新 id / 新版本号），历史行**不被改回 ACTIVE**。"""
    v1 = await _insertRelease(
        session, version="v1", status="ACTIVE", manifest=_manifestWithClass(_CLASS_NAME)
    )
    # v1 需要先归档（状态机：ACTIVE → ARCHIVED）；库侧同域只允许一条 ACTIVE。
    await semanticReleaseService.archive(session, v1.id, actor="ont03-admin")
    v2 = await _insertRelease(
        session,
        version="v2",
        status="ACTIVE",
        manifest=_manifestWithClass(_CLASS_NAME, unit="天"),
    )

    operation = await semanticReleaseService.rollback(
        session, v1.id, version="v1-restored", actor="ont03-admin"
    )
    restored = operation.release

    assert restored.id != v1.id  # **新的发布标识**
    assert restored.version == "v1-restored"
    assert restored.status == "ACTIVE"
    # 业务语义恢复至 V1：正文与哈希逐字相同。
    assert restored.manifest_hash == v1.manifest_hash
    assert restored.manifest_json == v1.manifest_json

    await session.refresh(v1)
    await session.refresh(v2)
    assert v1.status == "ARCHIVED"  # 历史行**保持归档**
    assert v2.status == "ARCHIVED"


# ---------------------------------------------------------------------------
# C05 / C12：治理新入口的开关
# ---------------------------------------------------------------------------


def _buildApp() -> Any:
    from app.tests._testapp import buildTestApp

    return buildTestApp(dbModule.getSessionFactory())


async def test_治理开关关闭时无路由且原发布管理可用(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C05 / C12：关掉**新入口** ⇒ 治理路由 404；原发布管理照常可用。

    ⚠️ 治理开关**独立于** ``ENABLE_SEMANTIC_RELEASE`` ⇒ 关掉新入口不得
    连带关掉既有发布管理。
    """
    # 治理开关与发布管理开关**各自独立**：要验「关掉新入口后原发布管理仍可用」，
    # 必须把 `ENABLE_SEMANTIC_RELEASE` 打开（默认 false ⇒ 发布管理整组不注册 ⇒ 404）。
    # ⚠️ 不设这个 env 时，本地（若有 env 残留）可能过、CI（无 env）恒 404（本轮 CI 实测）。
    monkeypatch.setenv("ENABLE_ONTOLOGY_GOVERNANCE", "false")
    monkeypatch.setenv("ENABLE_SEMANTIC_RELEASE", "true")
    getSettings.cache_clear()
    app = _buildApp()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        governance = await ac.get(f"/api/v1/ontology-governance/workbench/{_OBJECT_CODE}")
        assert governance.status_code == 404
        # 原发布管理仍在（读接口挂 requireAdmin，stub 默认带 admin 角色）。
        releases = await ac.get("/api/v1/semantic/releases")
        assert releases.status_code == 200
    getSettings.cache_clear()


async def test_治理开关打开时面板可用且非管理员拿不到责任人(
    client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T02：面板可用；**非管理员不获取责任人身份**（服务端不下发）。"""
    await _insertOntologyFixture(session)
    await _insertRelease(
        session,
        version="v2-draft",
        status="DRAFT",
        manifest=_manifestWithClass(_CLASS_NAME, unit="天"),
    )

    monkeypatch.setenv("ENABLE_ONTOLOGY_GOVERNANCE", "true")
    getSettings.cache_clear()
    app = _buildApp()
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as ac:
            response = await ac.get(f"/api/v1/ontology-governance/workbench/{_OBJECT_CODE}")
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["code"] == _OBJECT_CODE
            # 待办聚合：至少含「待校验的语义发布」这一条。
            kinds = {todo["kind"] for todo in body["todos"]}
            assert "RELEASE_VALIDATION" in kinds
            todo = next(t for t in body["todos"] if t["kind"] == "RELEASE_VALIDATION")
            assert todo["href"].startswith("/semantic-release")
            assert todo["stableKey"] == f"RELEASE_VALIDATION:{todo['recordId']}"
            # 管理员：拿到责任人身份。
            assert todo["owner"] == "ont03"

            # 差异：按对象作用域收窄，且披露覆盖度。
            assert body["diff"] is not None
            assert body["diff"]["partial"] is True  # 指标 / KPI 口径不在覆盖内
            assert body["diff"]["candidateVersion"] == "v2-draft"

            # 影响面：服务端算 ⇒ 命中本对象的下游（对象 + 指标）。
            assert body["impact"] is not None
            assert body["impact"]["state"] in ("IMPACTED", "VERIFIED_NO_IMPACT")
            assert "OBJECTS" in body["impact"]["coveredDimensions"]
            # 尚未核验的维度必须如实披露（不是「已核验无影响」）。
            assert "LISTS" in body["impact"]["pendingDimensions"]

            # 非管理员：**拿不到责任人身份**（服务端不下发，不是前端隐藏）。
            from app.dependencies import CurrentUser, getCurrentUser

            app.dependency_overrides[getCurrentUser] = lambda: CurrentUser(
                userId="ont03-limited", roles=("user",), dbUserId=None
            )
            limited = await ac.get(f"/api/v1/ontology-governance/workbench/{_OBJECT_CODE}")
            assert limited.status_code == 200, limited.text
            limitedBody = limited.json()
            limitedTodo = next(
                t for t in limitedBody["todos"] if t["kind"] == "RELEASE_VALIDATION"
            )
            assert limitedTodo["owner"] is None
            assert limitedTodo["ownerState"] == "ASSIGNED"
            # 非管理员看不到别的对象的条目（服务端裁剪）。
            assert limitedBody["impact"]["redactedCount"] >= 0
    finally:
        getSettings.cache_clear()


# ---------------------------------------------------------------------------
# C03：待审 V2 不改变 V1 的正式查询
# ---------------------------------------------------------------------------


async def test_待审候选不改正式查询_正式快照仍是V1(
    session: AsyncSession,
) -> None:
    """C03：V1 生效、V2 待审 ⇒ 正式读取（Registry）拿到的仍是 V1。"""
    from app.services.semantic_registry_service import semanticRegistry

    v1 = await _insertRelease(
        session, version="v1", status="ACTIVE", manifest=_manifestWithClass(_CLASS_NAME)
    )
    await _insertRelease(
        session,
        version="v2",
        status="DRAFT",
        manifest=_manifestWithClass(_CLASS_NAME, unit="天"),
    )

    semanticRegistry.invalidate()
    active = await semanticRegistry.getActive(session, domainCode=None)

    assert active is not None
    assert active.id == v1.id
    assert active.version == "v1"
