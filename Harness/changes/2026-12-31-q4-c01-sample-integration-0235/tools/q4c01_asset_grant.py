#!/usr/bin/env python3
"""Q4-C01 · 资产授权撤权/复权（仅本包专用库）。

用法：
  q4c01_asset_grant.py revoke <username>   # 删除该用户所有结构化资产授权 ⇒ 目录不可见 / 详情 403
  q4c01_asset_grant.py grant  <username>   # 恢复全数据源全表授权（asset_key IS NULL）
"""
from __future__ import annotations

import asyncio
import os
import sys

import asyncpg

DSN = os.environ.get(
    "Q4C01_DSN",
    f"postgresql://qa_user:{os.environ.get('Q4C01_PG_PASSWORD', '')}@localhost:5434/qa_metadata_test_q4c01",
)


async def main() -> int:
    if "qa_metadata_test_" not in DSN:
        raise SystemExit("拒绝执行：DSN 未指向测试库")
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    username = sys.argv[2] if len(sys.argv) > 2 else ""
    if cmd not in {"revoke", "grant"} or not username:
        raise SystemExit("用法: q4c01_asset_grant.py revoke|grant <username>")
    conn = await asyncpg.connect(DSN)
    try:
        userId = await conn.fetchval("select id from users where username=$1", username)
        if userId is None:
            raise SystemExit(f"用户不存在: {username}")
        if cmd == "revoke":
            deleted = await conn.fetchval(
                "with d as (delete from data_permission_asset_grant "
                "where subject_type='USER' and subject_id=$1 returning 1) "
                "select count(*) from d",
                userId,
            )
            print(f"[OK] revoked {deleted} asset grant rows for {username} (id={userId})")
        else:
            for row in await conn.fetch("select id from data_source order by id"):
                await conn.execute(
                    """
                    insert into data_permission_asset_grant
                      (subject_type, subject_id, datasource_id, asset_key, object_type,
                       owner_name, object_name)
                    values ('USER', $1, $2, NULL, 'UNKNOWN', '', '')
                    on conflict (subject_type, subject_id, datasource_id)
                      where asset_key is null do nothing
                    """,
                    userId,
                    row["id"],
                )
            total = await conn.fetchval(
                "select count(*) from data_permission_asset_grant "
                "where subject_type='USER' and subject_id=$1",
                userId,
            )
            print(f"[OK] granted full access rows={total} for {username} (id={userId})")
    finally:
        await conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
