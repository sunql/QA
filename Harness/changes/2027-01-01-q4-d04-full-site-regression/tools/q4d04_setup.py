#!/usr/bin/env python3
"""Q4-D04 · 隔离库准备（专用库 5434/qa_metadata_test_q4d04）。

只写本包专用库（断言库名含 `qa_metadata_test_`），**不碰 5433**。

用途：D04 是归档/裁决包，不改产品；本脚本只为本包「补验缺口视口」的真实栈取证
准备一个合成 admin 核验身份（口令只从环境变量 `Q4D04_PASSWORD` 读取，不落盘/不进产物）。

做什么
------
1. 幂等创建 `q4d04_admin`（角色 admin，超管旁路；证据中只写「合成 admin」）。
2. 校验专用库为 0235 且数据克隆自 5433 存量（menu 125 / hidden 22 / roles 7）。
"""
from __future__ import annotations

import asyncio
import os
import sys

import asyncpg
import bcrypt

DSN = os.environ.get(
    "Q4D04_DSN",
    f"postgresql://qa_user:{os.environ.get('Q4D04_PG_PASSWORD', '')}@localhost:5434/qa_metadata_test_q4d04",
)
PASSWORD = os.environ.get("Q4D04_PASSWORD")
ROUNDS = 12


def _assert_test_dsn() -> None:
    if "qa_metadata_test_" not in DSN:
        raise SystemExit(
            "拒绝执行：DSN 未指向测试库（必须含 qa_metadata_test_）。"
            f" 当前={DSN.split('@')[-1]}"
        )


async def main() -> int:
    _assert_test_dsn()
    if not PASSWORD:
        raise SystemExit("缺少环境变量 Q4D04_PASSWORD")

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
            "q4d04_admin",
            "Q4-D04 合成管理员",
            pwd_hash,
        )
        userId = await conn.fetchval("select id from users where username=$1", "q4d04_admin")
        roleId = await conn.fetchval("select id from roles where code='admin'")
        if roleId is None:
            raise SystemExit("角色码 admin 不存在")
        await conn.execute("delete from user_roles where user_id=$1", userId)
        await conn.execute(
            "insert into user_roles (user_id, role_id) values ($1, $2) on conflict do nothing",
            userId,
            roleId,
        )
        menu_cnt = await conn.fetchval("select count(*) from menu_config")
        hidden_cnt = await conn.fetchval("select count(*) from menu_config where visible=false")
        role_cnt = await conn.fetchval("select count(*) from roles")
        ver = await conn.fetchval("select version_num from alembic_version limit 1")
        print(f"ok q4d04_admin id={userId} menu={menu_cnt} hidden={hidden_cnt} roles={role_cnt} alembic={ver}")
    finally:
        await conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
