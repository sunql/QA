#!/usr/bin/env python3
"""Q4-C05 · 隔离库准备（专用库 5434/qa_metadata_test_q4c05）。

只写本包专用库（断言库名含 `qa_metadata_test_`），**不碰 5433**。

做什么
------
1. 创建本包核验身份（口令只从环境变量 `Q4C05_PASSWORD` 读取，不落盘/不进产物）：
   - `q4c05_admin`     角色 admin（超管旁路）
   - `q4c05_know`      角色 user；C05 可见叶直授（智能问答 / 企业知识）
   - `q4c05_noauth`    角色 user；无授权
2. 幂等：可重复执行。
"""
from __future__ import annotations

import asyncio
import os
import sys

import asyncpg
import bcrypt

DSN = os.environ.get(
    "Q4C05_DSN",
    f"postgresql://qa_user:{os.environ.get('Q4C05_PG_PASSWORD', '')}@localhost:5434/qa_metadata_test_q4c05",
)
PASSWORD = os.environ.get("Q4C05_PASSWORD")
ROUNDS = 12

KNOW_GRANTS = [
    "item.chat",
    "item.home",
    "item.documents",
    "item.wikiChat",
    "item.wikiCategories",
    "item.wikiLinks",
    "item.documentRelationReview",
    "item.contractClauses",
]

IDENTITIES: dict[str, tuple[str, list[str]]] = {
    "q4c05_admin": ("admin", []),
    "q4c05_know": ("user", KNOW_GRANTS),
    "q4c05_noauth": ("user", []),
}


def _assert_test_dsn() -> None:
    if "qa_metadata_test_" not in DSN:
        raise SystemExit(
            "拒绝执行：DSN 未指向测试库（必须含 qa_metadata_test_）。"
            f" 当前={DSN.split('@')[-1]}"
        )


async def _ensure_user(
    conn: asyncpg.Connection,
    username: str,
    role_code: str,
    pwd_hash: str,
    grants: list[str],
) -> int:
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
        username,
        f"Q4-C05 {username}",
        pwd_hash,
    )
    userId = await conn.fetchval("select id from users where username=$1", username)
    roleId = await conn.fetchval("select id from roles where code=$1", role_code)
    if roleId is None:
        raise SystemExit(f"角色码 {role_code} 不存在")
    await conn.execute("delete from user_roles where user_id=$1", userId)
    await conn.execute(
        "insert into user_roles (user_id, role_id) values ($1, $2) on conflict do nothing",
        userId,
        roleId,
    )
    await conn.execute(
        "delete from permission_grant where subject_type='USER' and subject_id=$1",
        userId,
    )
    for code in grants:
        exists = await conn.fetchval("select 1 from menu_config where code=$1", code)
        if not exists:
            print(f"[WARN] 菜单码不存在，跳过直授: {code} ({username})")
            continue
        await conn.execute(
            """
            insert into permission_grant (subject_type, subject_id, menu_code)
            values ('USER', $1, $2)
            on conflict (menu_code, subject_type, subject_id) do nothing
            """,
            userId,
            code,
        )
    return userId


async def main() -> int:
    _assert_test_dsn()
    if not PASSWORD:
        raise SystemExit("缺少环境变量 Q4C05_PASSWORD（口令不落盘、不进产物）")
    pwd_hash = bcrypt.hashpw(
        PASSWORD.encode("utf-8"), bcrypt.gensalt(rounds=ROUNDS)
    ).decode("utf-8")
    conn = await asyncpg.connect(DSN)
    try:
        for username, (role_code, grants) in IDENTITIES.items():
            uid = await _ensure_user(conn, username, role_code, pwd_hash, grants)
            print(f"[OK] {username:16s} id={uid} role={role_code:5s} grants={len(grants)}")
        print("[OK] identities:", await conn.fetch(
            "select username, id from users where username like 'q4c05_%' order by username"
        ))
    finally:
        await conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
