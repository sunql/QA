"""ONT-03 真实数据验证脚本（V1.4 · 第五批）。

**用途**：按 [开发流程规范 §真实数据验证](../../Harness/rules/开发流程规范.md) 的要求，
给本包的**真实 SQL / DB 改动**（迁移 `0219` + 基线绑定 + 影响面）一个
**幂等、可复跑**的验证入口。

**它验什么**（三段）

1. **基线绑定**：两个候选引用同一旧基线 ⇒ 第二个候选被拒（旧批准不得覆盖新基线）；
2. **影响面**：改动类的字段 ⇒ 命中该类所挂的**业务对象**与**业务指标**；
3. **裁剪**：非管理员视角 ⇒ 不可见条目被**裁掉并计数**（状态不变）。

**安全边界**

- ⚠️ **只允许连测试库**：复用 `app.tests._pg_support.assertTestDatabase`
  （库名白名单 `qa_metadata_test*` + 回环主机白名单）⇒ 误配到生产库会**直接拒绝**；
- ⚠️ **只写自己造的夹具**（`ONT03_REALDATA_*` 前缀的对象 / 类 / 发布行），
  **不删、不改**任何既有行；重复跑**幂等**（每次跑完清掉自己造的夹具）；
- **不触碰** Milvus / Neo4j / 业务库；**不**发任何外部请求。

**跑法**

```bash
cd backend
TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14ont03 \
  uv run python scripts/ont03_realdata.py
```

退出码：0 = 三段全部符合预期；1 = 至少一段不符合（脚本会打印差异）。
"""

from __future__ import annotations

import asyncio
import sys
from typing import Any

from sqlalchemy import delete, select

from app.domain.exceptions import ConflictError
from app.domain.models import (
    BusinessObject,
    BusinessObjectKpi,
    DataDomain,
    KpiCatalog,
    OntologyClass,
)
from app.domain.semantic_manifest_schema import SCHEMA_VERSION, manifestHash
from app.domain.semantic_release_models import SemanticRelease
from app.services.ontology_impact_service import (
    STATE_IMPACTED,
    assessReleaseImpact,
    redactForActor,
)
from app.services.semantic_release_baseline import decideBaseline
from app.services.semantic_release_service import semanticReleaseService
from app.tests._pg_support import assertTestDatabase, resolveTestDatabaseUrl

#: 夹具前缀（幂等清理的依据）。
_PREFIX = "ONT03_REALDATA"
_CLASS_NAME = f"{_PREFIX}_CLASS"
_OBJECT_CODE = f"{_PREFIX}_OBJ"
_KPI_CODE = f"{_PREFIX}_KPI"
_DOMAIN_CODE = f"{_PREFIX}_DOM"


def _manifest(*, unit: str | None = None) -> dict[str, Any]:
    """含单个类的最小合法 manifest。"""
    return {
        "schemaVersion": SCHEMA_VERSION,
        "domains": [],
        "classes": [
            {
                "className": _CLASS_NAME,
                "classAlias": _CLASS_NAME,
                "description": None,
                "sourceTable": f"T_{_CLASS_NAME}",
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
        "joins": [],
        "metrics": [],
        "kpis": [],
        "businessObjects": [],
        "sourceBindings": [],
    }


async def _cleanup(session: Any) -> None:
    """清掉本脚本自己造的夹具（幂等）。"""
    await session.execute(
        delete(SemanticRelease).where(
            SemanticRelease.version.like(f"{_PREFIX}%"),
        )
    )
    await session.execute(
        delete(BusinessObjectKpi).where(BusinessObjectKpi.bo_code == _OBJECT_CODE)
    )
    await session.execute(
        delete(KpiCatalog).where(KpiCatalog.kpi_code == _KPI_CODE)
    )
    await session.execute(
        delete(BusinessObject).where(BusinessObject.code == _OBJECT_CODE)
    )
    await session.execute(
        delete(OntologyClass).where(OntologyClass.class_name == _CLASS_NAME)
    )
    await session.commit()


async def _resolveDomain(session: Any) -> str:
    """夹具发布行的**域作用域**。

    ⚠️ 为什么要用域作用域：库侧 ``uq_semantic_release_one_active`` 是
    **按作用域**唯一的（全局 / 按域各一条）⇒ 若用全局作用域，脚本会与
    库里**别人留下的**生效发布撞唯一索引 ⇒ 脚本变成「破坏既有行」的脚本。

    ⇒ 用一个**真实存在的域**（优先）⇒ 作用域与全局互不影响 ⇒
    脚本只写自己的夹具，不动任何既有行。
    """
    existing = (
        await session.execute(select(DataDomain.code).order_by(DataDomain.code))
    ).scalars().first()
    if existing is not None:
        return str(existing)
    domain = DataDomain(
        code=_DOMAIN_CODE,
        name="ONT-03 验证域",
        enabled=True,
        created_by=_PREFIX,
    )
    session.add(domain)
    await session.commit()
    return _DOMAIN_CODE


async def _seed(session: Any) -> tuple[int, int]:
    """造夹具：本体类 + 业务对象 + 业务指标；返回 (类 id, KPI id)。"""
    ontologyClass = OntologyClass(
        class_name=_CLASS_NAME,
        source_table=f"PROC.T_{_CLASS_NAME}",
        created_by=_PREFIX,
        version=1,
    )
    session.add(ontologyClass)
    await session.commit()
    await session.refresh(ontologyClass)
    session.add(
        BusinessObject(
            code=_OBJECT_CODE,
            name="ONT-03 验证对象",
            header_class_id=ontologyClass.id,
            primary_domain_id="PROCUREMENT",
            created_by=_PREFIX,
        )
    )
    kpi = KpiCatalog(
        kpi_code=_KPI_CODE,
        kpi_name="逾期行数（验证）",
        business_definition="承诺交期已过的行数",
        created_by=_PREFIX,
    )
    session.add(kpi)
    await session.commit()
    await session.refresh(kpi)
    session.add(
        BusinessObjectKpi(
            bo_code=_OBJECT_CODE, kpi_id=kpi.id, created_by=_PREFIX
        )
    )
    await session.commit()
    return ontologyClass.id, kpi.id


async def _insertRelease(
    session: Any, version: str, status: str, body: dict[str, Any], domainCode: str
) -> int:
    row = SemanticRelease(
        version=version,
        domain_code=domainCode,
        status=status,
        manifest_json=body,
        manifest_hash=manifestHash(body),
        schema_version=body.get("schemaVersion") or SCHEMA_VERSION,
        created_by=_PREFIX,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row.id


async def main() -> int:
    url = resolveTestDatabaseUrl()
    assertTestDatabase(url)
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

    engine = create_async_engine(url)
    factory = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    failures: list[str] = []
    try:
        async with factory() as session:
            await _cleanup(session)
            await _seed(session)
            domainCode = await _resolveDomain(session)
            print(f"[0] 夹具域作用域：domain_code={domainCode}")

            # ---- ① 基线绑定 --------------------------------------------
            baselineId = await _insertRelease(
                session, f"{_PREFIX}_V1", "ACTIVE", _manifest(), domainCode
            )
            decision = decideBaseline(
                boundBaseReleaseId=baselineId, currentActiveReleaseId=baselineId
            )
            print(f"[1] 基线绑定：state={decision.state} ok={decision.ok}")
            if not decision.ok:
                failures.append("基线一致时判定为漂移")

            drifted = decideBaseline(
                boundBaseReleaseId=baselineId, currentActiveReleaseId=baselineId + 999
            )
            print(f"[1] 基线漂移：state={drifted.state} ok={drifted.ok}")
            if drifted.ok:
                failures.append("基线漂移时未阻断")

            # 第二个候选（绑定同一旧基线）⇒ 激活被拒
            candidateId = await _insertRelease(
                session, f"{_PREFIX}_V2", "VALIDATED", _manifest(unit="天"), domainCode
            )
            await session.execute(
                SemanticRelease.__table__.update()
                .where(SemanticRelease.id == candidateId)
                .values(base_release_id=baselineId)
            )
            await session.commit()
            try:
                await semanticReleaseService.activate(
                    session, candidateId, actor="ont03-realdata"
                )
                failures.append("绑定旧基线的候选竟然激活成功")
                print("[1] 旧基线候选激活：未拒绝（预期 409）")
            except ConflictError as exc:
                print(f"[1] 旧基线候选激活：已拒绝（{type(exc).__name__}）")

            # ---- ② 影响面 ----------------------------------------------
            assessment = await assessReleaseImpact(
                session,
                baselineManifest=_manifest(),
                candidateManifest=_manifest(unit="天"),
            )
            print(
                f"[2] 影响面：state={assessment.state} "
                f"covered={list(assessment.coveredDimensions)} "
                f"pending={list(assessment.pendingDimensions)} "
                f"items={len(assessment.items)}"
            )
            if assessment.state != STATE_IMPACTED:
                failures.append(f"影响面状态不是 IMPACTED（{assessment.state}）")
            kinds = {item.kind for item in assessment.items}
            if "OBJECT" not in kinds:
                failures.append("影响面未命中业务对象")
            if "METRIC" not in kinds:
                failures.append("影响面未命中业务指标")

            # ---- ③ 裁剪 ------------------------------------------------
            visible, redacted = redactForActor(
                assessment, visibleObjectCodes=frozenset()
            )
            print(
                f"[3] 裁剪：items={len(visible.items)} redacted={redacted} "
                f"state={visible.state}"
            )
            if redacted == 0:
                failures.append("不可见视角未裁剪任何条目")
            if visible.state != assessment.state:
                failures.append("裁剪改变了结论状态（不得把「有但不可见」说成「无影响」）")

            await _cleanup(session)
    finally:
        await engine.dispose()

    if failures:
        print("\n=== 未达预期 ===")
        for item in failures:
            print(f"  ✗ {item}")
        return 1
    print("\n=== 三段全部符合预期 ===")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
