#!/usr/bin/env python3
"""Q4-C07 · 撤权 / 复权（仅在本包隔离克隆库内）。

用途
----
NAV-R05 §4.4 场景⑤「撤权后直达显示 procurement-workspace-out-of-scope，当前项与收藏
不残留越权入口」需要在**同一登录会话中**撤掉授权后由浏览器复看。

做法
----
1. ``revoke``：删除 ``q4c07_po_chase`` 的 ``item.procurementChase`` 直授，并清掉其
   ``user_menu_favorite`` 里的 ``item.procurementChase`` 收藏（收藏项不残留越权入口）；
2. ``restore``：把直授与收藏写回（收尾恢复）。

口令/口令哈希不出现在产物里。
"""
from __future__ import annotations

import asyncio
import os
import sys

import asyncpg

DSN = os.environ.get(
    "Q4C07_DSN",
    "postgresql://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_q4c07",
)
USERNAME = os.environ.get("Q4C07_REVOKE_USER", "q4c07_po_chase")
MENU_CODE = os.environ.get("Q4C07_REVOKE_MENU", "item.procurementChase")


async def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "revoke"
    if "qa_metadata_test_" not in DSN:
        raise SystemExit("拒绝执行：DSN 未指向测试库")
    conn = await asyncpg.connect(DSN)
    try:
        userId = await conn.fetchval("select id from users where username=$1", USERNAME)
        if userId is None:
            raise SystemExit(f"用户不存在：{USERNAME}")
        if mode == "revoke":
            deleted = await conn.execute(
                "delete from permission_grant where subject_type='USER' and subject_id=$1 and menu_code=$2",
                userId,
                MENU_CODE,
            )
            fav = await conn.execute(
                "delete from user_menu_favorite where user_id=$1 and menu_code=$2",
                USERNAME,
                MENU_CODE,
            )
            print(f"revoke: {deleted.strip()} | favorites {fav.strip()}")
        elif mode == "restore":
            await conn.execute(
                """
                insert into permission_grant (subject_type, subject_id, menu_code)
                values ('USER', $1, $2)
                on conflict (menu_code, subject_type, subject_id) do nothing
                """,
                userId,
                MENU_CODE,
            )
            await conn.execute(
                """
                insert into user_menu_favorite (user_id, menu_code)
                values ($1, $2)
                on conflict (user_id, menu_code) do nothing
                """,
                USERNAME,
                MENU_CODE,
            )
            print("restore: 授权 + 收藏已写回")
        else:
            raise SystemExit("用法: revoke|restore（身份/菜单码见 Q4C07_REVOKE_USER / Q4C07_REVOKE_MENU）")
    finally:
        await conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
