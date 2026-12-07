"""批 5c T3：历史终态任务的时间戳回填（一次性维护脚本）。

**为什么需要**：批 5c T1（迁移 0197）才给 ``document_processing_job`` 加了
``finished_at`` 列。加列之前的终态行（``SUCCEEDED`` / 终态 ``FAILED``）该列为
NULL，而运行看板的统计窗口按 ``finished_at`` 落窗 ⇒ 这些历史行会**从看板消失**。
本脚本把它们的 ``finished_at`` 近似为 ``updated_time``（终态写入时
``updated_time`` 被 ``onupdate`` 刷到那一刻，是最接近真实结束时间的存量证据）。

**只回填 `finished_at`**：
- ``first_started_at`` / ``attempt_started_at`` **不回填** —— 历史行没有可靠
  取值，用 ``updated_time`` 冒充会污染「队列等待 / 阶段耗时」口径；看板对这两项
  以 ``dataNotes`` 计数缺样本，而不是猜。新行由 Worker（T2）真实写入。

**幂等**：只命中 ``finished_at IS NULL`` 的终态行，跑完即不再命中；可重复执行。

用法（``DATABASE_URL`` 由 compose/环境注入，脚本不硬编码口令）::

    python -m scripts.backfill_job_timestamps --dry-run   # 只统计，不写库
    python -m scripts.backfill_job_timestamps             # 落库

退出码：0 正常；数据库错误按异常向上抛（由运维看到 traceback）。
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import DocumentProcessingJob
from app.infrastructure.database import getSessionFactory

#: 视为「终态」的任务状态（与 CHECK 约束 ``ck_document_job_state`` 的终态取值一致）
TERMINAL_STATES: tuple[str, ...] = ("SUCCEEDED", "FAILED")


def _terminalWithoutFinish() -> tuple:
    """历史终态但缺少关闭时间的行谓词（回填与统计**同一口径**）。"""
    return (
        DocumentProcessingJob.state.in_(TERMINAL_STATES),
        DocumentProcessingJob.finished_at.is_(None),
    )


async def backfillJobTimestamps(session: AsyncSession, *, dry_run: bool = False) -> int:
    """把历史终态行的 ``finished_at`` 回填为 ``updated_time``；返回受影响行数。

    ``dry_run=True`` 只统计候选行数，不写库、不提交。非 dry-run 时用单条 Core
    ``UPDATE``（避开 ORM identity map 的旧值缓存）并提交。
    """
    if dry_run:
        return int(
            (
                await session.execute(
                    select(func.count())
                    .select_from(DocumentProcessingJob)
                    .where(*_terminalWithoutFinish())
                )
            ).scalar_one()
        )

    # ⚠️ 必须**显式**把 updated_time 也赋值成自身：ORM 列级 ``onupdate`` 会对
    # 未出现在 SET 里的 updated_time 自动刷成 now() ⇒ 同一语句里
    # ``finish_at = 旧 updated_time`` 与新 updated_time 差几毫秒，
    # 「finished_at == updated_time」契约不成立，且维护脚本会篡改历史时间。
    result = await session.execute(
        update(DocumentProcessingJob)
        .where(*_terminalWithoutFinish())
        .values(
            finished_at=DocumentProcessingJob.updated_time,
            updated_time=DocumentProcessingJob.updated_time,
        )
    )
    await session.commit()
    return int(result.rowcount or 0)


async def main(*, dry_run: bool) -> int:
    async with getSessionFactory()() as session:
        affected = await backfillJobTimestamps(session, dry_run=dry_run)

    if dry_run:
        print(f"[dry-run] 将回填 {affected} 行：finished_at = updated_time（未写库）")
    else:
        print(f"已回填 {affected} 行：finished_at = updated_time")
    return 0


def _parseArgs(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="回填历史终态 document_processing_job.finished_at = updated_time"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只统计候选行数，不写库",
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    sys.exit(asyncio.run(main(dry_run=_parseArgs(sys.argv[1:]).dry_run)))
