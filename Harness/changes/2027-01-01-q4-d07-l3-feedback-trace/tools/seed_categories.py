"""Q4-D07 · 七类各一正一反样本 + 可见性/复测/复发种子（仅写隔离库 5434 业务表）。

说明：本脚本只向**业务表**植入正常 / 异常样本（数据世界），**不写 gov_quality_* 台账**；
质量问题由真实的 `POST /api/v1/governance/quality/scan` 机制产生（见 run_row06）。
"""

from __future__ import annotations

import asyncio
import json
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import d07_env as E  # noqa: E402

ACTIVE_EMBEDDING = "bge-m3-mlx-8bit"  # 隔离库现有 active provider 的 model_name
OLD_EMBEDDING = "d07-model-old"


async def main() -> int:
    from sqlalchemy import select, text

    from app.domain.document_index_models import DocumentIndexRun
    from app.domain.document_pipeline_models import DocumentParseRun, DocumentVersion
    from app.domain.enums import DataSourceType
    from app.domain.models import (
        DataQualityRule,
        DataQualityScore,
        DataSource,
        DocumentCatalog,
        KnowledgeClaim,
        OntologyClass,
        OntologyJoin,
        OntologyMetric,
        OntologyMetricSource,
        OntologyProperty,
    )
    from app.domain.wiki_models import ClaimEvidence, Evidence, WikiPage

    now = datetime.now(UTC)
    seeded: dict[str, Any] = {}

    async with E.dbSession() as session:
        async def classByName(name: str) -> OntologyClass | None:
            return (
                await session.execute(
                    select(OntologyClass).where(OntologyClass.class_name == name).order_by(OntologyClass.id.desc())
                )
            ).scalars().first()

        async def ensureClass(
            name: str,
            *,
            sourceTable: str | None = None,
            department: str | None = None,
            responsibleUser: str | None = None,
            validTo: datetime | None = None,
            withProperty: bool = False,
        ) -> OntologyClass:
            existing = await classByName(name)
            if existing is not None and (existing.valid_to is None or validTo is not None):
                return existing
            row = OntologyClass(
                class_name=name,
                source_table=sourceTable,
                responsible_department=department,
                responsible_user=responsibleUser,
                version=1,
                valid_to=validTo,
                created_by="d07-seed",
            )
            session.add(row)
            await session.flush()
            if withProperty:
                session.add(
                    OntologyProperty(
                        class_id=row.id,
                        property_name="id",
                        data_type="STRING",
                        is_primary_key=True,
                    )
                )
                await session.flush()
            return row

        # 一、数据空值与重复
        ds = (
            await session.execute(select(DataSource).where(DataSource.name == "d07-seed-ds"))
        ).scalars().first()
        if ds is None:
            ds = DataSource(
                name="d07-seed-ds",
                type=DataSourceType.POSTGRESQL,
                host="localhost",
                port=5432,
                database_name="stub",
                username="stub",
                password_encrypted="stub",
                created_by="d07-seed",
                is_active=True,
            )
            session.add(ds)
            await session.flush()
        qBad = await ensureClass("D07-Q-BAD", sourceTable="T_D07_Q_BAD", department="A", withProperty=True)
        qOk = await ensureClass("D07-Q-OK", sourceTable="T_D07_Q_OK", department="A", withProperty=True)
        qRecur = await ensureClass(
            "D07-Q-RECUR", sourceTable="T_D07_Q_RECUR", department="A", withProperty=True
        )

        async def ensureRule(code: str, table: str, column: str) -> None:
            exists = (
                await session.execute(select(DataQualityRule.id).where(DataQualityRule.rule_code == code))
            ).first()
            if exists is None:
                session.add(
                    DataQualityRule(
                        rule_name=code,
                        rule_code=code,
                        datasource_id=ds.id,
                        target_table=table,
                        target_column=column,
                        rule_type="COMPLETENESS",
                        threshold=95.0,
                        is_enabled=True,
                    )
                )

        await ensureRule("D07_Q_A", "T_D07_Q_BAD", "C")
        await ensureRule("D07_Q_B", "T_D07_Q_BAD", "C")
        await ensureRule("D07_Q_OK_1", "T_D07_Q_OK", "C")
        await ensureRule("D07_Q_RECUR_1", "T_D07_Q_RECUR", "C")

        async def ensureScore(table: str, overall: float, scoreType: str = "TABLE") -> None:
            exists = (
                await session.execute(
                    select(DataQualityScore.id).where(
                        DataQualityScore.target_table == table,
                        DataQualityScore.score_type == scoreType,
                    )
                )
            ).first()
            if exists is None:
                session.add(
                    DataQualityScore(
                        target_table=table,
                        score_type=scoreType,
                        overall_score=overall,
                        evaluated_at=now,
                        rules_count=1,
                    )
                )

        await ensureScore("T_D07_Q_BAD", 40.0)
        await ensureScore("T_D07_Q_OK", 100.0)
        await ensureScore("T_D07_Q_RECUR", 40.0)

        # 二、资产责任缺失
        await ensureClass("D07-OWNER-BAD", withProperty=True)  # owner NULL（J07 无主历史样本）
        await ensureClass(
            "D07-OWNER-OK", department="A", responsibleUser="d07-maint-ontology", withProperty=True
        )

        # 三、本体孤立与失效映射
        await ensureClass("D07-ORPHAN-BAD", department="A")
        await ensureClass("D07-B-ORPHAN", department="B")
        await ensureClass("D07-ALIVE-1", department="A", withProperty=True)
        await ensureClass("D07-JOIN-TARGET-OK", department="A", withProperty=True)
        await ensureClass("D07-TOMB-1", department="A", validTo=now)

        alive = await classByName("D07-ALIVE-1")
        goodTarget = await classByName("D07-JOIN-TARGET-OK")
        tomb = await classByName("D07-TOMB-1")
        assert alive and goodTarget and tomb

        async def ensureJoin(joinKey: str, sourceId: int, targetId: int) -> None:
            exists = (
                await session.execute(select(OntologyJoin.id).where(OntologyJoin.join_key == joinKey))
            ).first()
            if exists is None:
                session.add(
                    OntologyJoin(
                        source_class_id=sourceId,
                        target_class_id=targetId,
                        source_columns=["id"],
                        target_columns=["id"],
                        join_key=joinKey,
                    )
                )

        await ensureJoin("D07-JOIN-BAD", alive.id, tomb.id)
        await ensureJoin("D07-JOIN-GOOD", alive.id, goodTarget.id)

        # 四、文档过期或解析失败
        async def ensureDocument(documentId: str, *, status: str = "ACTIVE", owner: str | None = "A") -> DocumentCatalog:
            row = (
                await session.execute(
                    select(DocumentCatalog).where(DocumentCatalog.document_id == documentId)
                )
            ).scalars().first()
            if row is None:
                row = DocumentCatalog(
                    document_id=documentId,
                    document_name=documentId,
                    document_type="CONTRACT",
                    version="v1.0",
                    status=status,
                    owner=owner,
                )
                session.add(row)
                await session.flush()
            return row

        await ensureDocument("D07-DOC-EXPIRED", status="EXPIRED", owner="A")
        await ensureDocument("D07-DOC-OK", status="ACTIVE", owner="A")
        parseDoc = await ensureDocument("D07-DOC-PARSE-BAD", status="ACTIVE", owner="A")
        pv = (
            await session.execute(
                select(DocumentVersion).where(DocumentVersion.catalog_id == parseDoc.id)
            )
        ).scalars().first()
        if pv is None:
            pv = DocumentVersion(
                catalog_id=parseDoc.id, version_no=1, version_label="v1.0", source_key="d07-stub"
            )
            session.add(pv)
            await session.flush()
        parseRun = (
            await session.execute(
                select(DocumentParseRun).where(DocumentParseRun.version_id == pv.id)
            )
        ).scalars().first()
        if parseRun is None:
            session.add(
                DocumentParseRun(
                    version_id=pv.id,
                    run_no=1,
                    parser_name="d07-stub",
                    parser_config_hash="h",
                    quality_status="FAILED",
                    error_code="E_D07_PARSE",
                )
            )

        # 五、向量版本错位
        vecBad = await ensureDocument("D07-DOC-VEC-BAD", owner="A")
        vecOk = await ensureDocument("D07-DOC-VEC-OK", owner="A")

        async def ensureIndexRun(doc: DocumentCatalog, model: str) -> None:
            ver = (
                await session.execute(
                    select(DocumentVersion).where(DocumentVersion.catalog_id == doc.id)
                )
            ).scalars().first()
            if ver is None:
                ver = DocumentVersion(
                    catalog_id=doc.id, version_no=1, version_label="v1.0", source_key="d07-stub"
                )
                session.add(ver)
                await session.flush()
            run = (
                await session.execute(
                    select(DocumentIndexRun).where(DocumentIndexRun.version_id == ver.id)
                )
            ).scalars().first()
            if run is None:
                session.add(
                    DocumentIndexRun(
                        version_id=ver.id,
                        run_no=1,
                        model_id=model,
                        embedding_model=model,
                        chunk_profile="p",
                        expected_count=1,
                        written_count=1,
                        state="VERIFIED",
                    )
                )

        await ensureIndexRun(vecBad, OLD_EMBEDDING)
        await ensureIndexRun(vecOk, ACTIVE_EMBEDDING)

        # 六、指标依赖失效
        async def ensureMetric(name: str, classId: int) -> None:
            existing = (
                await session.execute(select(OntologyMetric).where(OntologyMetric.metric_name == name))
            ).scalars().first()
            if existing is not None:
                return
            metric = OntologyMetric(
                metric_name=name,
                formula="count(*)",
                agg_function="SUM",
                status="PUBLISHED",
                owner="A",
            )
            session.add(metric)
            await session.flush()
            session.add(
                OntologyMetricSource(metric_id=metric.id, class_id=classId, role="BASE")
            )

        await ensureMetric("D07_M_BAD", tomb.id)
        await ensureMetric("D07_M_OK", alive.id)

        # 七、回答证据缺失（Wiki 结论；与 gov_quality 的 answer:<pageId>#<claimId> 同口径）
        async def ensureClaim(pageId: str, *, withEvidence: bool, department: str = "A") -> int:
            page = (
                await session.execute(select(WikiPage).where(WikiPage.page_id == pageId))
            ).scalars().first()
            if page is None:
                session.add(
                    WikiPage(
                        page_id=pageId,
                        title=f"D07 占位标题 {pageId}",
                        content="D07 占位正文（不含受限原文）",
                        structure_stage="MARKDOWN",
                        status="EFFECTIVE",
                        version="v1.0",
                    )
                )
                await session.flush()
            claim = (
                await session.execute(
                    select(KnowledgeClaim).where(KnowledgeClaim.page_id == pageId)
                )
            ).scalars().first()
            if claim is None:
                claim = KnowledgeClaim(
                    page_id=pageId,
                    claim_text=f"D07 结论 {pageId}",
                    status="ACTIVE",
                    authority_department=department,
                )
                session.add(claim)
                await session.flush()
                if withEvidence:
                    evidence = Evidence(
                        claim_id=claim.id, source_type="DOCUMENT", source_id="d07-stub-evidence"
                    )
                    session.add(evidence)
                    await session.flush()
                    session.add(
                        ClaimEvidence(claim_id=claim.id, evidence_id=evidence.id, role="SUPPORTS")
                    )
            return int(claim.id)

        badClaimId = await ensureClaim("D07-PAGE-A", withEvidence=False, department="A")
        await ensureClaim("D07-PAGE-B", withEvidence=True, department="A")

        # 复测用：无责任人的类（OWNER_MISSING；owner NULL，admin-only）
        await ensureClass("D07-RETEST-CLASS", withProperty=True)

        await session.commit()

        seeded = {
            "embeddingActiveModel": ACTIVE_EMBEDDING,
            "datasourceId": int(ds.id),
            "classes": {
                "Q_BAD": int(qBad.id),
                "Q_OK": int(qOk.id),
                "Q_RECUR": int(qRecur.id),
                "OWNER_BAD": int((await classByName("D07-OWNER-BAD")).id),
                "OWNER_OK": int((await classByName("D07-OWNER-OK")).id),
                "ORPHAN_BAD": int((await classByName("D07-ORPHAN-BAD")).id),
                "B_ORPHAN": int((await classByName("D07-B-ORPHAN")).id),
                "RETEST": int((await classByName("D07-RETEST-CLASS")).id),
                "TOMB": int(tomb.id),
                "ALIVE": int(alive.id),
            },
            "answerClaim": {"pageId": "D07-PAGE-A", "claimId": badClaimId, "objectKey": f"answer:D07-PAGE-A#{badClaimId}"},
            "documents": {
                "EXPIRED": "D07-DOC-EXPIRED",
                "PARSE_BAD": "D07-DOC-PARSE-BAD",
                "VEC_BAD": "D07-DOC-VEC-BAD",
                "VEC_OK": "D07-DOC-VEC-OK",
                "OK": "D07-DOC-OK",
            },
            "joins": ["D07-JOIN-BAD", "D07-JOIN-GOOD"],
            "metrics": ["D07_M_BAD", "D07_M_OK"],
        }
        E.writeEvidence("seed_categories.json", seeded)
        print(json.dumps(seeded, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
