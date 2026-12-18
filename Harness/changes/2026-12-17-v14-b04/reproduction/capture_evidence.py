"""capture_evidence.py — 生成 deliverables/registry-versions.json + feature-impact.csv。

在专用库（qa_metadata_test_v14b04）上：seed 内置 4 规则 + 4 条特征定义 →
导出规则版本快照（ID/版本/分组/启用）与特征 × 规则引用清单。
只读业务样例；写入仅限测试库 fixture 行。

用法（backend/ 下，DATABASE_URL 指向专用库）：
    uv run python ../../Harness/changes/2026-12-17-v14-b04/reproduction/capture_evidence.py
"""
from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[4] / "backend"
sys.path.insert(0, str(BACKEND))

OUT_DIR = Path(__file__).resolve().parents[1] / "deliverables"


async def main() -> int:
    from sqlalchemy import text

    from app.domain.enums import FeatureRefreshFrequency, FeatureStatus
    from app.domain.models import DataSource, FeatureDefinition
    from app.infrastructure.database import getSessionFactory
    from scripts.feature_rule_impact import buildImpactRows
    from scripts.seed_feature_rules import seedFeatureRules

    factory = getSessionFactory()
    async with factory() as session:
        db = await session.execute(text("SELECT current_database(), version()"))
        dbName, pgVersion = db.fetchone()
        await seedFeatureRules(session)
        await session.commit()

        # fixture 特征定义：与 4 条内置规则的 feature_name 一一对应（幂等 id 9401+）
        ds = session.add(
            DataSource(
                id=9401, name="ds-b04-evidence", type="postgresql", host="localhost",
                port=5432, database_name="x", username="u", password_encrypted="x",
            )
        )
        names = ["SUPPLIER_RISK_SCORE", "SUPPLIER_OTD_3M", "SUPPLIER_DEFECT_RATE_3M", "SUPPLIER_PRICE_VARIANCE_3M"]
        for i, name in enumerate(names):
            exists = await session.get(FeatureDefinition, 9410 + i)
            if exists is None:
                session.add(
                    FeatureDefinition(
                        id=9410 + i, feature_name=name, feature_alias=name,
                        feature_definition="b04 evidence fixture", entity_type="SUPPLIER",
                        calculation_logic="SELECT 1", refresh_frequency=FeatureRefreshFrequency.DAILY,
                        status=FeatureStatus.ACTIVE, is_enabled=True, datasource_id=9401,
                        version="v1.0",
                    )
                )
        await session.commit()

        rules = (
            await session.execute(
                text("SELECT id, code, data_object, data_layer, target_level, feature_name, enabled, version "
                     "FROM feature_rule ORDER BY id")
            )
        ).mappings().all()
        ruleRows = [dict(r) for r in rules]
        ruleRows = [
            {**r, "enabled": bool(r["enabled"]), "version": int(r["version"])} for r in ruleRows
        ]
        impactRows = await buildImpactRows(session)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    registry = {
        "generated_at": datetime.now(UTC).isoformat(),
        "database": dbName,
        "pg_version_line": pgVersion,
        "fixture": "scripts/seed_feature_rules.py (4 built-in rules) + 4 feature_definition rows id=9410..9413",
        "rules": ruleRows,
    }
    (OUT_DIR / "registry-versions.json").write_text(
        json.dumps(registry, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    import csv

    header = [
        "feature_id", "feature_name", "entity_type", "feature_enabled",
        "rule_id", "rule_code", "rule_enabled", "rule_version",
    ]
    with open(OUT_DIR / "feature-impact.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=header)
        writer.writeheader()
        writer.writerows(impactRows)

    print(json.dumps({"database": dbName, "rules": len(ruleRows), "impactRows": len(impactRows)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
