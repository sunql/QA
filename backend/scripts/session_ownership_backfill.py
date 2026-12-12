"""P0-08 会话归属回填 / 回退 CLI。

用法（在 ``backend/`` 下）：

    # 只读预演（不写任何表）
    python -m scripts.session_ownership_backfill dry-run

    # 落库（默认拒绝非测试库；生产回填必须显式确认，见 P0-08 停止条件）
    python -m scripts.session_ownership_backfill apply --operator ops --i-understand
    python -m scripts.session_ownership_backfill rollback --batch-id <uuid> --operator ops --i-understand

安全护栏：
- ``dry-run`` 只读，可在任意库执行；
- ``apply`` / ``rollback`` 是写操作：默认只允许库名形如 ``qa_metadata_test*``
  的测试库；非测试库必须同时给 ``--i-understand`` 与 ``--allow-non-test``；
- 输出只含脱敏 sessionId / 计数，不含用户名、正文或连接串。

退出码：0 成功 / 1 运行失败 / 3 护栏拒绝。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import re
from pathlib import Path

from sqlalchemy.engine import make_url

logger = logging.getLogger(__name__)

_BACKEND_ROOT = Path(__file__).resolve().parent.parent
_TEST_DB_PATTERN = re.compile(r"^qa_metadata_test($|_)")

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_REFUSED = 3


def _loadLocalEnv() -> None:
    envPath = _BACKEND_ROOT / ".env"
    if envPath.is_file():
        from dotenv import load_dotenv

        load_dotenv(envPath, override=False)
    # 与测试 conftest 同构：显式给 TEST_DATABASE_URL 时让 DATABASE_URL 对齐，
    # 避免「以为在演练测试库，实际打到 .env 里的开发/生产库」。
    import os

    if os.environ.get("TEST_DATABASE_URL"):
        os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
        try:
            from app.config import getSettings

            getSettings.cache_clear()
        except Exception:  # noqa: BLE001 - 环境未就绪时由后续步骤 fail-fast
            pass


def _assertWritableTarget(args: argparse.Namespace) -> None:
    """apply/rollback 的写目标护栏（不配合就不写库）。"""
    from app.config import getSettings

    url = getSettings().databaseUrl
    dbName = make_url(url).database or ""
    isTestDb = bool(_TEST_DB_PATTERN.match(dbName))
    if not args.i_understand:
        raise PermissionError("写操作必须显式加 --i-understand")
    if not isTestDb and not args.allow_non_test:
        raise PermissionError(
            f"拒绝在非测试库 {dbName!r} 上执行回填写操作；"
            "确需执行请同时提供 --allow-non-test（生产回填不在 P0-08 执行范围）"
        )


def _buildParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="P0-08 会话归属回填 / 回退")
    sub = parser.add_subparsers(dest="command", required=True)

    dry = sub.add_parser("dry-run", help="只读预演：分类计数，不写库")
    dry.add_argument("--output", type=str, default=None, help="把脱敏 JSON 写入文件")

    applyP = sub.add_parser("apply", help="按唯一可信归属回填")
    applyP.add_argument("--operator", type=str, default=None)
    applyP.add_argument("--i-understand", action="store_true")
    applyP.add_argument("--allow-non-test", action="store_true")
    applyP.add_argument(
        "--authorize-organization",
        action="store_true",
        help="组织归属需成员授权；未授权时只登记不落库",
    )

    rollbackP = sub.add_parser("rollback", help="按批次回退本批写入")
    rollbackP.add_argument("--batch-id", required=True)
    rollbackP.add_argument("--operator", type=str, default=None)
    rollbackP.add_argument("--i-understand", action="store_true")
    rollbackP.add_argument("--allow-non-test", action="store_true")
    return parser


async def _run(args: argparse.Namespace) -> int:
    from app.infrastructure.database import getSessionFactory
    from app.services import session_ownership_backfill_service as svc

    factory = getSessionFactory()
    async with factory() as session:
        if args.command == "dry-run":
            report = await svc.dryRun(session)
            payload = report.toEvidence()
            text = json.dumps(payload, ensure_ascii=False, indent=2)
            print(text)
            if args.output:
                Path(args.output).write_text(text, encoding="utf-8")
            return EXIT_OK

        _assertWritableTarget(args)
        if args.command == "apply":
            result = await svc.apply(
                session,
                operator=args.operator,
                authorizeOrganization=args.authorize_organization,
            )
        else:
            result = await svc.rollback(
                session, batchId=args.batch_id, operator=args.operator
            )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    _loadLocalEnv()
    args = _buildParser().parse_args(argv)
    try:
        return asyncio.run(_run(args))
    except PermissionError as exc:
        print(f"REFUSED: {exc}")
        return EXIT_REFUSED
    except Exception:  # noqa: BLE001 - CLI 边界：留完整栈，返回非零退出码
        logger.exception("会话归属回填失败")
        return EXIT_FAILED


if __name__ == "__main__":
    raise SystemExit(main())
