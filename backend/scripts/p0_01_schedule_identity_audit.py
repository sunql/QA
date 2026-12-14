"""P0-01 存量调度执行身份核对 CLI（§T02）。

用法（在 ``backend/`` 下）：

    # 只读核对（默认；任何库都可跑）
    python -m scripts.p0_01_schedule_identity_audit audit

    # 补录预演（输出建议的补录值，**不写**）
    python -m scripts.p0_01_schedule_identity_audit plan

    # 落库补录（默认拒绝非测试库）
    python -m scripts.p0_01_schedule_identity_audit apply --operator ops --i-understand

## 核对什么（任务书 §T02）

0202 给 ``agent_schedule`` 加了 ``user_id``（执行身份）。存量调度的回填在生产
**匹配不到行**（``agent_definition.owner`` 实为**组织/部门 code**，不是 username）
⇒ 存量调度 ``user_id`` 全为 NULL ⇒ 部署后首次执行被**跳过**（fail-closed）。

本脚本盘点：

- **有效**（``user_id`` 指向 enabled 用户）⇒ 可正常执行；
- **空值**（``user_id IS NULL``）⇒ 会被跳过，需补录；
- **失效**（``user_id`` 指向已删除/停用用户）⇒ 会被跳过，需补录；
- **新建**（无回填历史、创建后才有）⇒ 默认落创建者，无需处理。

⚠️ **组织编码不能当用户名**：候选映射只接受**确实存在且 enabled 的用户**；
组织 code 匹配不到用户 ⇒ 落 ``unresolved``（**不**猜）。

## 安全护栏

- ``audit`` / ``plan`` 只读；
- ``apply`` 是写操作：默认只允许库名形如 ``qa_metadata_test*`` 的测试库；
- 输出只含**结构信息**（调度 id、agent code、状态计数），**不含**用户名、
  正文或连接串。

退出码：0 成功 / 1 运行失败 / 3 护栏拒绝。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from sqlalchemy.engine import make_url

logger = logging.getLogger(__name__)

_BACKEND_ROOT = Path(__file__).resolve().parent.parent
_TEST_DB_PATTERN = re.compile(r"^qa_metadata_test($|_)")

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_REFUSED = 3

#: 调度执行身份的状态分类。
STATUS_OK = "ok"
STATUS_NULL = "null_identity"
STATUS_INVALID = "invalid_user"
#: 来源冲突：调度已绑定有效 user_id，但 agent.owner 恰好也是另一个 enabled 用户名
STATUS_CONFLICT = "source_conflict"


def _loadLocalEnv() -> None:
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


def _assertWritableTarget(args: argparse.Namespace) -> None:
    """apply 的写目标护栏。"""
    from app.config import getSettings

    url = getSettings().databaseUrl
    dbName = make_url(url).database or ""
    isTestDb = bool(_TEST_DB_PATTERN.match(dbName))
    if not args.i_understand:
        raise PermissionError("写操作必须显式加 --i-understand")
    if not isTestDb and not args.allow_non_test:
        raise PermissionError(
            f"拒绝在非测试库 {dbName!r} 上执行补录写操作；"
            "确需执行请同时提供 --allow-non-test（生产补录不在 P0-01 执行范围）"
        )


@dataclass(frozen=True)
class ScheduleRow:
    """一条调度的身份核对结论（**结构信息**，不含用户名）。"""

    scheduleId: int
    agentCode: str
    status: str
    ownerCode: str
    isActive: bool


@dataclass(frozen=True)
class AuditReport:
    """整体核对结果。"""

    rows: tuple[ScheduleRow, ...]

    @property
    def okCount(self) -> int:
        return sum(1 for row in self.rows if row.status == STATUS_OK)

    @property
    def nullCount(self) -> int:
        return sum(1 for row in self.rows if row.status == STATUS_NULL)

    @property
    def invalidCount(self) -> int:
        return sum(1 for row in self.rows if row.status == STATUS_INVALID)

    @property
    def conflictCount(self) -> int:
        return sum(1 for row in self.rows if row.status == STATUS_CONFLICT)

    @property
    def pendingCount(self) -> int:
        """需补录的总数（空值 + 失效）—— 放行门槛：必须为 0。"""
        return self.nullCount + self.invalidCount

    def countsByActive(self) -> dict[str, dict[str, int]]:
        """按启用状态分组统计（有效/缺失/停用/来源冲突/待补录）。"""
        out: dict[str, dict[str, int]] = {}
        for key, flag in (("active", True), ("inactive", False)):
            subset = [row for row in self.rows if row.isActive is flag]
            nullCount = sum(1 for row in subset if row.status == STATUS_NULL)
            invalidCount = sum(1 for row in subset if row.status == STATUS_INVALID)
            out[key] = {
                "total": len(subset),
                "ok": sum(1 for row in subset if row.status == STATUS_OK),
                "nullIdentity": nullCount,
                "invalidUser": invalidCount,
                "sourceConflict": sum(
                    1 for row in subset if row.status == STATUS_CONFLICT
                ),
                "pending": nullCount + invalidCount,
            }
        return out


async def _audit(session) -> AuditReport:
    """只读盘点所有调度的执行身份。"""
    from sqlalchemy import select

    from app.domain.models import AgentDefinition, AgentSchedule, User

    rows = (
        (
            await session.execute(
                select(AgentSchedule, AgentDefinition.agent_code, AgentDefinition.owner)
                .join(AgentDefinition, AgentDefinition.id == AgentSchedule.agent_id)
                .order_by(AgentSchedule.id)
            )
        )
        .all()
    )
    userRows = (
        await session.execute(select(User.id, User.username, User.enabled))
    ).all()
    enabledUsers = {userId for userId, _username, enabled in userRows if enabled}
    allUserIds = {userId for userId, _username, _enabled in userRows}
    enabledIdByUsername = {
        username: userId
        for userId, username, enabled in userRows
        if enabled and username
    }

    results: list[ScheduleRow] = []
    for schedule, agentCode, owner in rows:
        if schedule.user_id is None:
            status = STATUS_NULL
        elif schedule.user_id not in allUserIds or schedule.user_id not in enabledUsers:
            status = STATUS_INVALID
        else:
            ownerUserId = enabledIdByUsername.get((owner or "").strip())
            if ownerUserId is not None and ownerUserId != schedule.user_id:
                status = STATUS_CONFLICT
            else:
                status = STATUS_OK
        results.append(
            ScheduleRow(
                scheduleId=schedule.id,
                agentCode=agentCode,
                status=status,
                ownerCode=owner or "",
                isActive=bool(schedule.is_active),
            )
        )
    return AuditReport(rows=tuple(results))


async def _applyBackfill(session, report: AuditReport) -> dict[str, int]:
    """补录：把能唯一解析的调度落到**真实存在且 enabled 的用户**。

    ⚠️ **组织编码不能当用户名**：``agent_definition.owner`` 是组织/部门 code ⇒
    匹配不到用户 ⇒ **不补录**（保持 NULL ⇒ 该调度被跳过 ⇒ fail-closed），
    交由责任人确认后手工指定。

    ⇒ 本脚本**只**能补「owner 恰好就是某个 enabled 用户名」的情况；
    组织 code 的情形一律留给人工（这是 0202 终审 I1 的诚实结论）。
    """
    from sqlalchemy import select

    from app.domain.models import AgentSchedule, User

    updated = 0
    unresolved = 0
    for row in report.rows:
        if row.status == STATUS_OK:
            continue
        schedule = await session.get(AgentSchedule, row.scheduleId)
        if schedule is None or schedule.user_id is not None:
            continue
        owner = row.ownerCode.strip()
        if not owner:
            unresolved += 1
            continue
        candidate = (
            await session.execute(
                select(User.id).where(User.username == owner, User.enabled.is_(True))
            )
        ).scalars().first()
        if candidate is None:
            # 组织 code ≠ username ⇒ 不猜，保持 NULL（该调度会被跳过）
            unresolved += 1
            continue
        schedule.user_id = candidate
        updated += 1
    await session.commit()
    return {"updated": updated, "unresolved": unresolved}


def _buildParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="P0-01 存量调度执行身份核对")
    sub = parser.add_subparsers(dest="command", required=True)

    audit = sub.add_parser("audit", help="只读核对")
    audit.add_argument("--output", type=str, default=None)

    plan = sub.add_parser("plan", help="补录预演（不写）")
    plan.add_argument("--output", type=str, default=None)

    applyP = sub.add_parser("apply", help="落库补录")
    applyP.add_argument("--operator", type=str, default=None)
    applyP.add_argument("--i-understand", action="store_true")
    applyP.add_argument("--allow-non-test", action="store_true")
    applyP.add_argument("--output", type=str, default=None)
    return parser


async def _run(args: argparse.Namespace) -> int:
    from app.infrastructure.database import getSessionFactory

    factory = getSessionFactory()
    async with factory() as session:
        report = await _audit(session)
        payload: dict[str, object] = {
            "mode": args.command,
            "total": len(report.rows),
            "ok": report.okCount,
            "nullIdentity": report.nullCount,
            "invalidUser": report.invalidCount,
            "sourceConflict": report.conflictCount,
            "pending": report.pendingCount,
            "byActive": report.countsByActive(),
        }
        if args.command == "apply":
            counts = await _applyBackfill(session, report)
            payload.update(counts)
        else:
            payload["rows"] = [asdict(row) for row in report.rows]
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    print(text)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    _loadLocalEnv()
    args = _buildParser().parse_args(argv)
    try:
        if args.command == "apply":
            _assertWritableTarget(args)
        return asyncio.run(_run(args))
    except PermissionError as exc:
        print(f"拒绝执行：{exc}")
        return EXIT_REFUSED
    except Exception as exc:  # noqa: BLE001 - CLI 顶层：失败即非零退出
        logger.error("执行失败：%s", exc, exc_info=True)
        return EXIT_FAILED


if __name__ == "__main__":
    raise SystemExit(main())
