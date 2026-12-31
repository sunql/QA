#!/usr/bin/env python3
"""Q4-C07 · 存量导航口径漂移核算（DRIFT-Q4D02-02 复核）。

做什么
------
用**产品代码本身**（``app.services.menu_visibility`` / ``nav_metadata``）在隔离克隆库上
逐叶核算 68 个 nav_config 叶的「有效/排除」判定，输出：
- 存量有效叶（admin）清单与数量；
- 每个被排除叶的**具体原因**（自身/祖先 visible=false、缺 path、未知 flag、开关关闭）；
- 与 03 表基线口径（静态隐藏 7 码）的差异清单。

只读：不写库。
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[4] / "backend"
sys.path.insert(0, str(BACKEND))

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_q4c07",
)
os.environ.setdefault("ENABLE_NAV_CENTERS", "true")
os.environ.setdefault("ENABLE_AI_APPLICATIONS", "true")
os.environ.setdefault("ENABLE_AGENT_ORCHESTRATION", "true")
os.environ.setdefault("ENABLE_AI_APP_DESIGNER", "true")

from app.config import getSettings  # noqa: E402
from app.infrastructure.database import getSessionFactory  # noqa: E402
from app.services.menu_visibility import loadMenuStructure  # noqa: E402
from app.services.nav_metadata import flagPolicy, loadNavConfig  # noqa: E402


async def main() -> int:
    outPath = sys.argv[1] if len(sys.argv) > 1 else "nav-drift.json"
    settings = getSettings()
    meta = loadNavConfig()
    factory = getSessionFactory()
    async with factory() as session:
        structure = await loadMenuStructure(session)

    rows = []
    effective = []
    excluded = []
    for code, leaf in meta.leaves.items():
        row = structure.unique_by_code.get(code)
        reasons = []
        if row is None:
            reasons.append("NO_MENU_CONFIG_ROW")
        else:
            if row.path is None:
                reasons.append("NO_PATH")
            if not structure.is_visible_chain(row.id):
                reasons.append("VISIBLE_CHAIN_FALSE")
        policy = flagPolicy(leaf.flag, settings)
        if policy == "disabled":
            reasons.append(f"FLAG_DISABLED:{leaf.flag}")
        elif policy == "unknown":
            reasons.append(f"FLAG_UNKNOWN:{leaf.flag}")
        entry = {
            "code": code,
            "path": row.path if row is not None else None,
            "visible": row.visible if row is not None else None,
            "flag": leaf.flag,
            "placement": leaf.placement,
            "perspectives": sorted(
                {p.perspective for p in leaf.presentations if p.perspective}
            ),
            "effective": not reasons,
            "exclusionReasons": reasons,
        }
        rows.append(entry)
        (effective if not reasons else excluded).append(entry)

    seedHidden = {
        "item.wikiConflicts",
        "item.wikiSuggestions",
        "item.wikiCoverage",
        "item.procurementRfq",
        "item.procurementBindings",
        "item.procurementKnowledge",
        "item.changePassword",
    }
    actualHidden = {r["code"] for r in excluded}
    payload = {
        "dbUrl": os.environ["DATABASE_URL"].split("@")[-1],
        "navConfigVersion": meta.config_version,
        "navLeafTotal": len(meta.leaves),
        "effectiveCount": len(effective),
        "excludedCount": len(excluded),
        "seedHiddenBaselineCount": len(seedHidden),
        "seedHiddenBaseline": sorted(seedHidden),
        "actualHiddenCount": len(actualHidden),
        "actualHidden": sorted(actualHidden),
        "hiddenOnlyInActual": sorted(actualHidden - seedHidden),
        "hiddenOnlyInSeed": sorted(seedHidden - actualHidden),
        "effectiveLeafCodes": sorted(r["code"] for r in effective),
        "rows": sorted(rows, key=lambda r: r["code"]),
    }
    with open(outPath, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in payload.items() if k != "rows"}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
