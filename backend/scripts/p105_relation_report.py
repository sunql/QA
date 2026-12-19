"""P1-05 · 关联融合交付物导出 CLI。

产出任务书 §6「专项交付」要求的五件套：

===========================  ==========================================
文件                          内容
===========================  ==========================================
``relation-map.csv``         关系盘点（按来源分组的计数 + 逐行键形态）
``C3-contract.json``         C3 影响分析契约（输出结构 + 本次结果）
``impact-paths.csv``         逐条影响路径
``graph-replay.csv``         权威库 ↔ 图投影对账明细（补偿计划）
``authorized-relations.csv`` 授权关联查询结果（对象权限 ∩ 文档权限）
===========================  ==========================================

用法（**只读**，不改任何数据；``--replay-dry-run`` 默认开）::

    DATABASE_URL=postgresql+asyncpg://... \\
      python -m scripts.p105_relation_report --out-dir ./p105-report

⚠️ 本脚本**只读**：不改任何数据，也不写图（``graph-replay.csv`` 只是
**对账计划**，真正补边由运维走 ``relation_reconcile.replayDocumentRelations``
的增量路径 ⇒ **不**全量清库重建）。

⚠️ **产物敏感度**：本脚本导出的 CSV/JSON 含**文档编号 / 供应商编码 / 本体键**
（属业务元数据）⇒ 文件以 **0600** 权限写出，且**不要**提交进 git 或外发
（安全评审 L3）。
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
from dataclasses import asdict
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

#: 关系盘点的 CSV 列。
RELATION_MAP_COLUMNS: tuple[str, ...] = (
    "documentId",
    "entityType",
    "entityKey",
    "relationType",
    "source",
    "sourceProven",
    "keyForm",
    "anomalies",
)

#: 影响路径的 CSV 列。
IMPACT_PATH_COLUMNS: tuple[str, ...] = (
    "pathId",
    "impactKind",
    "targetId",
    "targetLabel",
    "visibility",
    "edgeSource",
    "revision",
    "steps",
    "note",
)

#: 图对账的 CSV 列。
GRAPH_REPLAY_COLUMNS: tuple[str, ...] = (
    "documentId",
    "entityType",
    "entityKey",
    "state",
    "note",
)

#: 授权关联的 CSV 列。
AUTHORIZED_COLUMNS: tuple[str, ...] = (
    "id",
    "documentId",
    "entityType",
    "entityKey",
    "relationType",
)


def _writeCsv(path: Path, columns: tuple[str, ...], rows: list[dict[str, Any]]) -> None:
    """写 CSV（**0600**：产物含业务元数据，不应被同机其他用户读到）。"""
    with path.open("w", newline="", encoding="utf-8") as handle:
        os.chmod(path, 0o600)
        writer = csv.DictWriter(handle, fieldnames=list(columns))
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in columns})


async def _run(args: argparse.Namespace) -> int:
    from app.services.knowledge.relation_access import (
        deriveRelationAccessScope,
        listAuthorizedRelations,
    )
    from app.services.knowledge.relation_impact import analyzeImpact
    from app.services.knowledge.relation_inventory import buildRelationInventory
    from app.services.knowledge.relation_reconcile import (
        buildProjectionPlan,
    )

    databaseUrl = os.environ.get("DATABASE_URL", "")
    if not databaseUrl.startswith("postgresql"):
        print(
            "拒绝执行：DATABASE_URL 未指向 PostgreSQL（禁止非真实库导出）",
            flush=True,
        )
        return 2

    outDir = Path(args.out_dir)
    outDir.mkdir(parents=True, exist_ok=True)

    engine = create_async_engine(databaseUrl, echo=False)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with factory() as session:
            # ---- 1. 关系盘点 -------------------------------------------------
            inventory = await buildRelationInventory(session)
            _writeCsv(
                outDir / "relation-map.csv",
                RELATION_MAP_COLUMNS,
                [
                    {
                        **asdict(row),
                        "anomalies": "|".join(row.anomalies),
                    }
                    for row in inventory.rows
                ],
            )

            # ---- 2/3. C3 影响分析 -------------------------------------------
            impactPayload: dict[str, Any] = {
                "contract": "p105-c3-impact-v1",
                "input": {
                    "entityType": args.entity_type,
                    "entityKey": args.entity_key,
                    "changedField": args.changed_field,
                    "baseline": args.baseline,
                    "candidate": args.candidate,
                },
                "output": {},
            }
            impactRows: list[dict[str, Any]] = []
            if args.entity_type and args.entity_key:
                analysis = await analyzeImpact(
                    session,
                    entityType=args.entity_type,
                    entityKey=args.entity_key,
                    changedField=args.changed_field,
                    baseline=args.baseline,
                    candidate=args.candidate,
                )
                impactPayload["output"] = {
                    "checkpointAt": analysis.checkpointAt,
                    "completeness": analysis.completeness,
                    "blockingReasons": list(analysis.blockingReasons),
                    "revisionSet": list(analysis.revisionSet),
                    "recheckToken": analysis.recheckToken,
                    "verifiedZeroImpact": analysis.verifiedZeroImpact,
                    "visitedNodes": analysis.visitedNodes,
                    "paths": [
                        {
                            "pathId": path.pathId,
                            "impactKind": path.impactKind,
                            "targetId": path.targetId,
                            "targetLabel": path.targetLabel,
                            "visibility": path.visibility,
                            "edgeSource": path.edgeSource,
                            "revision": path.revision,
                            "steps": list(path.steps),
                            "note": path.note,
                        }
                        for path in analysis.paths
                    ],
                }
                impactRows = list(impactPayload["output"]["paths"])
            contractPath = outDir / "C3-contract.json"
            contractPath.write_text(
                json.dumps(impactPayload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            os.chmod(contractPath, 0o600)
            _writeCsv(
                outDir / "impact-paths.csv",
                IMPACT_PATH_COLUMNS,
                [
                    {
                        **row,
                        "steps": " > ".join(row.get("steps") or []),
                    }
                    for row in impactRows
                ],
            )

            # ---- 4. 图投影对账 -----------------------------------------------
            plan = await buildProjectionPlan(session)
            _writeCsv(
                outDir / "graph-replay.csv",
                GRAPH_REPLAY_COLUMNS,
                [asdict(row) for row in plan],
            )

            # ---- 5. 授权关联查询 ---------------------------------------------
            scope = await deriveRelationAccessScope(session, _cliUser())
            authorized = await listAuthorizedRelations(
                session, scope=scope, limit=1000, offset=0
            )
            _writeCsv(
                outDir / "authorized-relations.csv",
                AUTHORIZED_COLUMNS,
                [
                    {
                        "id": row.id,
                        "documentId": row.document_id,
                        "entityType": row.entity_type,
                        "entityKey": row.entity_key,
                        "relationType": str(row.relation_type),
                    }
                    for row in authorized
                ],
            )

            # ---- 汇总（写 stdout，供人工对账） -------------------------------
            summary = {
                "effectiveRelations": inventory.effectiveTotal,
                "countsBySource": inventory.countsBySource,
                "candidateCounts": inventory.candidateCounts,
                "candidateTotal": inventory.candidateTotal,
                "anomalyKinds": list(inventory.anomalyKinds()),
                "anomalyTotal": len(inventory.anomalies),
                "graphPlanStates": _countBy(plan, lambda row: row.state),
                "authorizedRelations": len(authorized),
                "impactCompleteness": impactPayload["output"].get("completeness"),
                "impactVisiblePaths": len(impactRows),
            }
            print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
            return 0
    finally:
        await engine.dispose()


def _countBy(rows: Any, key: Any) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        value = key(row)
        counts[value] = counts.get(value, 0) + 1
    return counts


def _cliUser() -> Any:
    """CLI 身份：admin（导出是运维/审计动作，读全量）。

    ⚠️ **不**写任何数据 ⇒ 不构成越权面；如需受限口径，另加参数。
    """
    from app.dependencies import CurrentUser

    return CurrentUser(
        userId="p105-cli", tenantId="default", roles=("admin",), departments=()
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="P1-05 关联融合交付物导出")
    parser.add_argument("--out-dir", default="./p105-report", help="输出目录")
    parser.add_argument("--entity-type", default="", help="C3 起点实体类型")
    parser.add_argument("--entity-key", default="", help="C3 起点实体键")
    parser.add_argument("--changed-field", default="", help="C3 变更字段")
    parser.add_argument("--baseline", default="", help="C3 基线")
    parser.add_argument("--candidate", default="", help="C3 候选")
    args = parser.parse_args()
    return asyncio.run(_run(args))


if __name__ == "__main__":
    raise SystemExit(main())
