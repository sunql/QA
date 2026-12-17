"""feature_rule_impact.py — 特征 × 规则引用影响清单（FIX-02 · B04.05 / V17）。

产出 ``feature-impact.csv``（交付物 → D07）：每个 FeatureDefinition 及引用它的
全部 FeatureRule（含禁用）。FeatureRule.feature_name 是字符串引用（无外键），
删除/改名特征前必须先核对本清单。

V17 引用删除策略属业务确认事项（00_总控 §4）：本脚本只读，不阻止、不级联；
未获业务批准前，FeatureDefinition 删除行为保持现状（受限行为）。

用法（backend/ 下）：
    uv run python -m scripts.feature_rule_impact --out feature-impact.csv

只读：仅 SELECT，不写库。
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import logging

from sqlalchemy import select

from app.domain.models import FeatureDefinition, FeatureRule

logger = logging.getLogger(__name__)

CSV_HEADER = [
    "feature_id",
    "feature_name",
    "entity_type",
    "feature_enabled",
    "rule_id",
    "rule_code",
    "rule_enabled",
    "rule_version",
]


async def buildImpactRows(session) -> list[dict]:
    """全量特征 × 引用规则行（无引用的特征也输出一行，rule_* 列为空）。"""
    features = (
        await session.execute(
            select(FeatureDefinition).order_by(FeatureDefinition.id)
        )
    ).scalars().all()
    rules = (
        await session.execute(select(FeatureRule).order_by(FeatureRule.code))
    ).scalars().all()
    byName: dict[str, list] = {}
    for r in rules:
        byName.setdefault(r.feature_name, []).append(r)
    rows: list[dict] = []
    for f in features:
        refs = byName.get(f.feature_name, [])
        if not refs:
            rows.append(
                {
                    "feature_id": f.id,
                    "feature_name": f.feature_name,
                    "entity_type": f.entity_type,
                    "feature_enabled": bool(f.is_enabled),
                    "rule_id": "",
                    "rule_code": "",
                    "rule_enabled": "",
                    "rule_version": "",
                }
            )
            continue
        for r in refs:
            rows.append(
                {
                    "feature_id": f.id,
                    "feature_name": f.feature_name,
                    "entity_type": f.entity_type,
                    "feature_enabled": bool(f.is_enabled),
                    "rule_id": r.id,
                    "rule_code": r.code,
                    "rule_enabled": bool(r.enabled),
                    "rule_version": int(r.version or 0),
                }
            )
    return rows


async def main(outPath: str) -> int:
    from app.infrastructure.database import getSessionFactory

    factory = getSessionFactory()
    async with factory() as session:
        rows = await buildImpactRows(session)
    with open(outPath, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_HEADER)
        writer.writeheader()
        writer.writerows(rows)
    referenced = sum(1 for r in rows if r["rule_id"] != "")
    logger.info("feature-impact: %d rows (%d referenced), out=%s", len(rows), referenced, outPath)
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="特征 × 规则引用影响清单（只读）")
    parser.add_argument("--out", default="feature-impact.csv", help="输出 CSV 路径")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(asyncio.run(main(args.out)))
