"""PDF 导出文件名生成：年月日-4 位流水，每天从 0001 起（用户需求 2026-12-10）。

流水号由 ``pdf_export_seq`` 表（0203）承载，``INSERT .. ON CONFLICT DO UPDATE ..
RETURNING`` 单语句原子取号 —— 并发导出不会撞号，新的一天自然从 0001 起
（新日期 = 新行）。

调用方负责 commit（与仓库「caller 负责 commit」惯例一致）：导出端点在返回
Response 前提交。
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def nextExportFilename(session: AsyncSession) -> str:
    """取下一个文件名 ``YYYYMMDD-NNNN.pdf``（NNNN 为当天递增流水，4 位零填充）。

    当天流水超过 9999 ⇒ 自然扩到 5 位（格式化是 ``:04d`` 不是截断）——
    单日导出量极低，这个分支只是防御性的。
    """
    today = date.today()
    row = await session.execute(
        text(
            "INSERT INTO pdf_export_seq (seq_date, last_seq) VALUES (:d, 1) "
            "ON CONFLICT (seq_date) DO UPDATE SET last_seq = pdf_export_seq.last_seq + 1 "
            "RETURNING last_seq"
        ),
        {"d": today},
    )
    seq = row.scalar_one()
    return f"{today:%Y%m%d}-{seq:04d}.pdf"
