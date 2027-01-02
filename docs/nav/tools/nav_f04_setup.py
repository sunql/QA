#!/usr/bin/env python3
"""NAV-F04 · 隔离库准备（专用库 5434/qa_metadata_test_navf04）。

只写本包专用库（断言库名含 `qa_metadata_test_navf04`），**不碰 5433**。
用途：仅为本包真实浏览器取证准备一个合成 admin 身份（口令只从环境变量
`NAVF04_PASSWORD` 读取，不落盘/不进产物；证据中只写「合成 admin」）。
"""
from __future__ import annotations

import asyncio
import os
import sys

import asyncpg
import bcrypt

DSN = os.environ.get(
    "NAVF04_DSN",
    f"postgresql://qa_user:{os.environ.get('NAVF04_PG_PASSWORD', '')}@localhost:5434/qa_metadata_test_navf04",
)
PASSWORD = os.environ.get("NAVF04_PASSWORD")
ROUNDS = 12
USERNAME = "navf04_admin"


def _assert_test_dsn() -> None:
    if "qa_metadata_test_navf04" not in DSN:
        raise SystemExit(
            "拒绝执行：DSN 未指向本包专用测试库（必须含 qa_metadata_test_navf04）。"
            f" 当前={DSN.split('@')[-1]}"
        )


async def main() -> int:
    _assert_test_dsn()
    if not PASSWORD:
        raise SystemExit("缺少环境变量 NAVF04_PASSWORD")

    pwd_hash = bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt(rounds=ROUNDS)).decode()
    conn = await asyncpg.connect(DSN)
    try:
        await conn.execute(
            """
            insert into users (username, display_name, enabled, password_hash,
                               must_change_password, restricted_access)
            values ($1, $2, true, $3, false, false)
            on conflict (username) do update
               set password_hash = excluded.password_hash,
                   enabled = true,
                   must_change_password = false
            """,
            USERNAME,
            "NAV-F04 合成管理员",
            pwd_hash,
        )
        user_id = await conn.fetchval("select id from users where username=$1", USERNAME)
        role_id = await conn.fetchval("select id from roles where code='admin'")
        if role_id is None:
            raise SystemExit("角色码 admin 不存在")
        await conn.execute("delete from user_roles where user_id=$1", user_id)
        await conn.execute(
            "insert into user_roles (user_id, role_id) values ($1, $2) on conflict do nothing",
            user_id,
            role_id,
        )
        menu_cnt = await conn.fetchval("select count(*) from menu_config")
        hidden_cnt = await conn.fetchval("select count(*) from menu_config where visible=false")
        role_cnt = await conn.fetchval("select count(*) from roles")
        ver = await conn.fetchval("select version_num from alembic_version limit 1")
        print(f"ok {USERNAME} id={user_id} menu={menu_cnt} hidden={hidden_cnt} roles={role_cnt} alembic={ver}")
    finally:
        await conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
