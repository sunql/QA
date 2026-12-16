"""P0-01 · 存量调度执行身份核对**演练**（D01.03 · V1.3）。

用途
----
在**隔离测试库**里造一份「生产形状」的调度副本，真实跑一遍
``scripts.p0_01_schedule_identity_audit`` 的只读核对，再把结果落成
``identity-audit.csv``（逐条调度台账）与 ``identity-audit-summary.json``
（计数与对账），供 D05（撤权）/ D07（跨线验收）消费。

⚠️ **生产数未知**：本脚本只跑隔离副本。生产启用任务缺执行身份的真实数量
**未知**，不得写零；生产只输出**只读核对步骤**（见 ``--production-steps``）。

## 为什么还要跑「资产歧义」

任务书 D01.03 要求「核对总数与资产歧义」：
- **总数对账** = 调度总数 = 各状态之和；启用 + 停用 = 总数；
- **资产歧义** = 同一数据源上**同名跨 owner** 的表（``multi_match``）与
  **目录里根本没有**的表（``zero_match``）—— 这两类是旧裸名授权的歧义源，
  与调度身份一样都属于「放行前必须清零/人工确认」的存量问题。
  这里复用 ``scripts.p0_01_asset_key_backfill`` 的**只读**计划构建。

## 用法（在 ``backend/`` 下）

```bash
# 隔离副本演练（造数 → 核对 → 落盘 → 清场）
DATABASE_URL=postgresql+asyncpg://.../qa_metadata_test_v13d01 \
python -m scripts.p0_01_schedule_identity_drill run \
  --evidence-dir ../Harness/changes/2026-12-16-v13-d01-p0-01

# 只打印生产只读核对步骤（不连库）
python -m scripts.p0_01_schedule_identity_drill production-steps
```

退出码：0 成功 / 1 运行失败 / 3 护栏拒绝。
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import logging
import re
from dataclasses import asdict
from pathlib import Path
from typing import Any

from sqlalchemy.engine import make_url

logger = logging.getLogger(__name__)

_BACKEND_ROOT = Path(__file__).resolve().parent.parent
_TEST_DB_PATTERN = re.compile(r"^qa_metadata_test($|_)")

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_REFUSED = 3

#: 隔离副本的固定形状（与生产常见形态对齐：启用多数、身份缺失若干）。
_DRILL_USERS = (
    # (username, enabled, 说明)
    ("drill-ok", True, "有效身份"),
    ("drill-owner", True, "另一个启用用户（来源冲突用）"),
    ("drill-disabled", False, "已停用用户（失效身份用）"),
)

_DRILL_AGENTS = (
    # (agent_code, owner, 说明)
    ("DRILL_ORG_OWNER", "PROCUREMENT_DEPT", "owner 是组织 code（不是用户名）"),
    ("DRILL_USER_OWNER", "drill-owner", "owner 恰为另一个启用用户名"),
)

#: (agent_code, user_id 指向, is_active, 说明)
#: ``user_id`` 为 ``None`` ⇒ 缺失身份；指向停用用户 ⇒ 失效身份；
#: 指向启用用户但 agent.owner 是另一个启用用户名 ⇒ 来源冲突。
_DRILL_SCHEDULES = (
    ("DRILL_ORG_OWNER", "drill-ok", True, "有效"),
    ("DRILL_ORG_OWNER", None, True, "缺失身份（待补录）"),
    ("DRILL_ORG_OWNER", "drill-disabled", True, "失效身份（用户停用）"),
    ("DRILL_USER_OWNER", "drill-ok", True, "来源冲突（agent.owner 是另一个启用用户）"),
    ("DRILL_ORG_OWNER", "drill-ok", False, "停用调度 · 有效"),
    ("DRILL_USER_OWNER", None, False, "停用调度 · 缺失身份"),
)

#: 旧裸名授权（用于资产歧义核对）。
_DRILL_LEGACY_GRANTS = (
    # (table_name, 说明)
    ("ORDER_DETAIL", "同名跨 owner ⇒ multi_match"),
    ("GHOST_TABLE", "目录里没有 ⇒ zero_match"),
)


def _loadLocalEnv() -> None:
    """加载 ``backend/.env``（不覆盖已存在的环境变量）。"""
    envPath = _BACKEND_ROOT / ".env"
    if envPath.is_file():
        from dotenv import load_dotenv

        load_dotenv(envPath, override=False)
    import os

    if os.environ.get("TEST_DATABASE_URL"):
        os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
        try:
            from app.config import getSettings

            getSettings.cache_clear()
        except Exception:  # noqa: BLE001 - 环境未就绪时由后续步骤 fail-fast
            pass


def _assertTestTarget() -> str:
    """护栏：只允许在 ``qa_metadata_test*`` 库上演练。"""
    from app.config import getSettings

    url = getSettings().databaseUrl
    dbName = make_url(url).database or ""
    if not _TEST_DB_PATTERN.match(dbName):
        raise PermissionError(
            f"拒绝在非测试库 {dbName!r} 上跑演练（会造数）；"
            "请把 DATABASE_URL 指向 qa_metadata_test* 库"
        )
    return dbName


# ---------------------------------------------------------------------------
# 隔离副本造数
# ---------------------------------------------------------------------------


async def _purgeDrillRows(session) -> int:
    """清掉**演练标记**的行（幂等，可重复调用）。

    标记：用户 ``username LIKE 'drill%'``、Agent ``agent_code LIKE 'DRILL%'``、
    数据源 ``name = 'drill-ds'``。删序按外键依赖排（子表先删）。

    Returns:
        删掉的行数（各表之和）。
    """
    from sqlalchemy import text

    statements = (
        "DELETE FROM agent_run_log WHERE schedule_id IN ("
        "SELECT id FROM agent_schedule WHERE agent_id IN ("
        "SELECT id FROM agent_definition WHERE agent_code LIKE 'DRILL%'))",
        "DELETE FROM agent_schedule WHERE agent_id IN ("
        "SELECT id FROM agent_definition WHERE agent_code LIKE 'DRILL%')",
        "DELETE FROM agent_definition WHERE agent_code LIKE 'DRILL%'",
        "DELETE FROM data_permission_asset_grant WHERE datasource_id IN ("
        "SELECT id FROM data_source WHERE name = 'drill-ds')",
        "DELETE FROM data_permission_grant WHERE datasource_id IN ("
        "SELECT id FROM data_source WHERE name = 'drill-ds')",
        "DELETE FROM schema_cache WHERE datasource_id IN ("
        "SELECT id FROM data_source WHERE name = 'drill-ds')",
        "DELETE FROM data_source WHERE name = 'drill-ds'",
        "DELETE FROM users WHERE username LIKE 'drill%'",
    )
    deleted = 0
    for statement in statements:
        result = await session.execute(text(statement))
        deleted += int(result.rowcount or 0)
    await session.commit()
    return deleted


async def _seedIsolatedCopy(session) -> dict[str, Any]:
    """造出「生产形状」的调度副本（幂等：先清掉上一轮的演练行）。"""
    from app.domain.models import (
        AgentDefinition,
        AgentSchedule,
        DataPermissionGrant,
        DataSource,
        SchemaCache,
        User,
    )

    await _purgeDrillRows(session)

    created: dict[str, Any] = {
        "users": [],
        "agents": [],
        "schedules": [],
        "datasources": [],
    }

    for username, enabled, _note in _DRILL_USERS:
        user = User(username=username, display_name=username, enabled=enabled)
        session.add(user)
        await session.flush()
        created["users"].append(user.id)

    agentIds: dict[str, int] = {}
    for agentCode, owner, _note in _DRILL_AGENTS:
        agent = AgentDefinition(
            agent_code=agentCode,
            agent_name=agentCode,
            owner=owner,
            status="active",
            tool_name="execute_sql",
        )
        session.add(agent)
        await session.flush()
        agentIds[agentCode] = agent.id
        created["agents"].append(agent.id)

    userIdByName = {
        username: userId
        for (username, _enabled, _note), userId in zip(
            _DRILL_USERS, created["users"], strict=True
        )
    }

    for agentCode, username, isActive, _note in _DRILL_SCHEDULES:
        schedule = AgentSchedule(
            agent_id=agentIds[agentCode],
            cron_expression="0 3 * * *",
            params={"input": "drill"},
            is_active=isActive,
            user_id=userIdByName.get(username) if username else None,
        )
        session.add(schedule)
        await session.flush()
        created["schedules"].append(schedule.id)

    # 旧裸名授权 + 同名跨 owner 的目录（制造资产歧义）。
    datasource = DataSource(
        name="drill-ds",
        type="oracle",
        host="drill.invalid",
        port=1521,
        database_name="THBI",
        # ⚠️ 演练用占位账号：**不得**用生产连接账号（守卫
        # test_no_script_hardcodes_production_account 会拦；且生产账号轮换后会变
        # 「用旧账号的定时炸弹」）。本行是隔离副本里造的假数据源，永不会被连。
        username="drill_account",
        password_encrypted="drill-placeholder",
        is_active=True,
        table_acl_enabled=True,
        table_acl_asset_mode="legacy",
    )
    session.add(datasource)
    await session.flush()
    created["datasources"].append(datasource.id)
    session.add(
        SchemaCache(
            datasource_id=datasource.id,
            schema_name="PURCHASE",
            schema_data=[
                {
                    "table_name": "ORDER_DETAIL",
                    "owner": "PURCHASE",
                    "columns": [{"column_name": "ID"}],
                }
            ],
            schema_version="drill",
        )
    )
    session.add(
        SchemaCache(
            datasource_id=datasource.id,
            schema_name="FINANCE",
            schema_data=[
                {
                    "table_name": "ORDER_DETAIL",
                    "owner": "FINANCE",
                    "columns": [{"column_name": "ID"}],
                }
            ],
            schema_version="drill",
        )
    )
    for tableName, _note in _DRILL_LEGACY_GRANTS:
        session.add(
            DataPermissionGrant(
                subject_type="USER",
                subject_id=created["users"][0],
                datasource_id=datasource.id,
                table_name=tableName,
            )
        )
    await session.commit()
    return created


async def _cleanupIsolatedCopy(session, created: dict[str, Any]) -> None:
    """清掉演练造出来的行（幂等）。"""
    try:
        await _purgeDrillRows(session)
    except Exception:  # noqa: BLE001 - 清场失败不掩盖核对结论
        await session.rollback()
        logger.warning("演练行清理失败", exc_info=True)


# ---------------------------------------------------------------------------
# 核对
# ---------------------------------------------------------------------------


async def _auditIdentities(session) -> Any:
    """跑既有只读核对（``p0_01_schedule_identity_audit``）。"""
    from scripts.p0_01_schedule_identity_audit import _audit

    return await _audit(session)


async def _auditAssetAmbiguity(session) -> dict[str, Any]:
    """跑既有只读迁移计划，统计**资产歧义**。"""
    from scripts.p0_01_asset_key_backfill import _buildPlan

    plan = await _buildPlan(session, datasourceId=None)
    counts: dict[str, int] = {}
    for row in plan.rows:
        counts[row.resolution] = counts.get(row.resolution, 0) + 1
    return {
        "total": len(plan.rows),
        "byResolution": counts,
        "ambiguous": counts.get("zero_match", 0) + counts.get("multi_match", 0),
        "rows": [
            {
                "datasourceId": row.datasourceId,
                "subjectType": row.subjectType,
                "subjectId": row.subjectId,
                "legacyName": row.legacyName,
                "resolution": row.resolution,
                "owner": row.owner,
                "candidates": list(row.candidates),
            }
            for row in plan.rows
        ],
    }


# ---------------------------------------------------------------------------
# 落盘
# ---------------------------------------------------------------------------


def _writeCsv(path: Path, header: list[str], rows: list[list[Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        # lineterminator="\n"：默认的 "\r\n" 会被 git diff --check 判成行尾空白。
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        for row in rows:
            writer.writerow(row)


PRODUCTION_STEPS = """\
# 生产只读核对步骤（D01.03 —— 不得在生产执行写操作）

> 生产启用任务缺执行身份的真实数量**未知**；本包**不**给出任何生产数字，
> 也**不得**把「未核对」写成 0。

1. 只读核对（维护窗口 / 生产恢复副本）：

   DATABASE_URL=<生产只读连接> \\
   python -m scripts.p0_01_schedule_identity_audit audit --output evidence/prod-schedule-audit.json

2. 补录预演（只读，不写）：

   DATABASE_URL=<生产只读连接> \\
   python -m scripts.p0_01_schedule_identity_audit plan --output evidence/prod-schedule-plan.json

3. 资产歧义核对（只读）：

   DATABASE_URL=<生产只读连接> \\
   python -m scripts.p0_01_asset_key_backfill dry-run --output evidence/prod-asset-dry-run.json

4. 判据：
   - `byActive.active.pending`（= null_identity + invalid_user）**必须为 0** 才可建议开放；
   - `byActive.active.sourceConflict` 必须由责任人逐条确认（不得自动补录）；
   - `dry-run` 的 `zero_match` / `multi_match` 必须清零或转人工认领；
   - 以上任一项**未取得可信证据** ⇒ 结论写「未核对」，不写 0，不放行。

5. 补录写操作（`apply`）需**单独审批 + 备份**，不在 P0-01 执行范围。
"""


def _printProductionSteps() -> int:
    print(PRODUCTION_STEPS)
    return EXIT_OK


async def _run(args: argparse.Namespace) -> int:
    from app.infrastructure.database import getSessionFactory

    dbName = _assertTestTarget()
    evidenceDir = Path(args.evidence_dir)
    evidenceDir.mkdir(parents=True, exist_ok=True)

    factory = getSessionFactory()
    async with factory() as session:
        created = await _seedIsolatedCopy(session)
        try:
            report = await _auditIdentities(session)
            ambiguity = await _auditAssetAmbiguity(session)
        finally:
            if not args.keep:
                await _cleanupIsolatedCopy(session, created)

        byActive = report.countsByActive()
        total = len(report.rows)
        statusSum = (
            report.okCount
            + report.nullCount
            + report.invalidCount
            + report.conflictCount
        )
        reconciliation = {
            "totalSchedules": total,
            "statusSum": statusSum,
            "totalMatchesStatusSum": total == statusSum,
            "activeTotal": byActive["active"]["total"],
            "inactiveTotal": byActive["inactive"]["total"],
            "activePlusInactiveEqualsTotal": (
                byActive["active"]["total"] + byActive["inactive"]["total"] == total
            ),
            "activePending": byActive["active"]["pending"],
            "releaseGate": (
                "BLOCK" if byActive["active"]["pending"] > 0 else "PASS"
            ),
            "note": (
                "启用任务 pending>0 ⇒ 不放行；本数字来自**隔离副本**，"
                "生产数字未知（未核对）"
            ),
        }

        header = [
            "schedule_id",
            "agent_code",
            "owner_code",
            "is_active",
            "status",
            "status_label",
            "needs_backfill",
            "counted_in_pending",
        ]
        statusLabels = {
            "ok": "有效",
            "null_identity": "缺失",
            "invalid_user": "失效",
            "source_conflict": "来源冲突",
        }
        rows: list[list[Any]] = []
        for row in report.rows:
            rows.append(
                [
                    row.scheduleId,
                    row.agentCode,
                    row.ownerCode,
                    "active" if row.isActive else "inactive",
                    row.status,
                    statusLabels.get(row.status, row.status),
                    "yes" if row.status in ("null_identity", "invalid_user") else "no",
                    "yes" if row.status in ("null_identity", "invalid_user") else "no",
                ]
            )
        _writeCsv(evidenceDir / "identity-audit.csv", header, rows)

        summary = {
            "mode": "isolated-copy-drill",
            "database": dbName,
            "total": total,
            "ok": report.okCount,
            "nullIdentity": report.nullCount,
            "invalidUser": report.invalidCount,
            "sourceConflict": report.conflictCount,
            "pending": report.pendingCount,
            "byActive": byActive,
            "reconciliation": reconciliation,
            "assetAmbiguity": ambiguity,
            "rows": [asdict(row) for row in report.rows],
            "production": {
                "status": "not_reconciled",
                "note": "生产启用任务缺身份数**未知**（不得写零）；只读步骤见 production-steps",
            },
        }
        (evidenceDir / "evidence" / "identity-audit-summary.json").parent.mkdir(
            parents=True, exist_ok=True
        )
        (evidenceDir / "evidence" / "identity-audit-summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return EXIT_OK


def _buildParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="P0-01 调度执行身份核对演练（隔离副本）"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="造隔离副本 → 核对 → 落盘 → 清场")
    run.add_argument("--evidence-dir", type=str, required=True)
    run.add_argument(
        "--keep",
        action="store_true",
        help="保留造出来的行（默认清场）",
    )
    sub.add_parser("production-steps", help="只打印生产只读核对步骤")
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    _loadLocalEnv()
    args = _buildParser().parse_args(argv)
    try:
        if args.command == "production-steps":
            return _printProductionSteps()
        return asyncio.run(_run(args))
    except PermissionError as exc:
        print(f"拒绝执行：{exc}")
        return EXIT_REFUSED
    except Exception as exc:  # noqa: BLE001 - CLI 顶层：失败即非零退出
        logger.error("执行失败：%s", exc, exc_info=True)
        return EXIT_FAILED


if __name__ == "__main__":
    raise SystemExit(main())
