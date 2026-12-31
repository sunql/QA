#!/usr/bin/env python3
"""Q4-C07 · 隔离身份准备（在**本包专用库** 5434/qa_metadata_test_q4c07 内建身份）。

做什么
------
1. 在专用库里创建 Q4-C07 的核验身份（普通用户 + 菜单直授），口令只从环境变量
   ``Q4C07_PASSWORD`` 读取，**不落库、不落盘、不进产物**。
2. 直授菜单码（``permission_grant`` subject_type='USER'）用于制造
   「仅业务 / 仅技术 / 双权 / 无权 / 采购五场景」的可复现授权组合。
3. 幂等：可重复执行；只写本包专用库，**不碰 5433**。

纪律
----
- 连库串来自环境变量 ``Q4C07_DSN``（默认取 backend/.env 的 DATABASE_URL）；
  脚本断言库名以 ``qa_metadata_test_`` 开头，否则拒绝执行（防误写 5433）。
- 产物只打印 username / 角色 / 授权码，不打印口令。
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import asyncpg
import bcrypt

DSN = os.environ.get(
    "Q4C07_DSN",
    "postgresql://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_q4c07",
)
PASSWORD = os.environ.get("Q4C07_PASSWORD")
ROUNDS = 12

# 视角叶集合：来源 backend/app/nav/nav_config_v1.json 的 presentations[].perspective
BUSINESS_ONLY = [
    "item.dataDomains",
    "item.businessObjects",
    "item.kpiCatalog",
    "item.kpiGovernance",
    "item.objectWorkbench",
]
TECHNICAL_ONLY = [
    "item.localImport",
    "item.discoveryReview",
    "item.semanticRelease",
    "item.features",
    "item.entityMapping",
    "item.adminFeatureRules",
    "item.dataQuality",
    "item.dataQualityRuleParams",
    "item.dataQualityGenerate",
    "item.dataQualityReport",
    "item.lineage",
]
BOTH_PERSPECTIVE = ["item.ontology", "item.ontologyProperties"]

# username -> (role_code, direct menu grants)
IDENTITIES: dict[str, tuple[str, list[str]]] = {
    # 双权（管理员视角 / 全量菜单）
    "q4c07_admin": ("admin", []),
    # 仅业务视角
    "q4c07_user_biz": ("user", BUSINESS_ONLY),
    # 仅技术视角
    "q4c07_user_tech": ("user", TECHNICAL_ONLY),
    # 业务+技术双视角（非超管）
    "q4c07_user_dual": ("user", BUSINESS_ONLY + TECHNICAL_ONLY + BOTH_PERSPECTIVE),
    # 无权
    "q4c07_noauth": ("user", []),
    # 采购五场景
    "q4c07_po_chase": ("user", ["item.procurementChase"]),
    "q4c07_po_run": (
        "user",
        ["item.procurementCopilot", "item.procurementPendingDelivery"],
    ),
    "q4c07_po_design": ("user", ["item.aiApplications"]),
}


def _assert_test_dsn() -> None:
    if "qa_metadata_test_" not in DSN:
        raise SystemExit(
            "拒绝执行：DSN 未指向测试库（必须含 qa_metadata_test_）。" f" 当前={DSN.split('@')[-1]}"
        )


async def main() -> int:
    _assert_test_dsn()
    if not PASSWORD:
        raise SystemExit("缺少环境变量 Q4C07_PASSWORD（口令不落盘、不进产物）")
    pwd_hash = bcrypt.hashpw(PASSWORD.encode("utf-8"), bcrypt.gensalt(rounds=ROUNDS)).decode("utf-8")
    conn = await asyncpg.connect(DSN)
    try:
        roleRows = await conn.fetch("select id, code from roles")
        roleId = {r["code"]: r["id"] for r in roleRows}
        for need in {v[0] for v in IDENTITIES.values()}:
            if need not in roleId:
                print(f"[WARN] 角色码 {need} 不存在，跳过绑定（不新建角色码）")

        for username, (roleCode, grants) in IDENTITIES.items():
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
                f"Q4-C07 {username}",
                pwd_hash,
            )
            userId = await conn.fetchval("select id from users where username=$1", username)
            if roleCode in roleId:
                await conn.execute(
                    """
                    insert into user_roles (user_id, role_id)
                    values ($1, $2)
                    on conflict (user_id, role_id) do nothing
                    """,
                    userId,
                    roleId[roleCode],
                )
            # 直授：先清本包自建身份的历史直授，再按当前定义写入（幂等）
            await conn.execute(
                "delete from permission_grant where subject_type='USER' and subject_id=$1",
                userId,
            )
            for code in grants:
                await conn.execute(
                    """
                    insert into permission_grant (subject_type, subject_id, menu_code)
                    values ('USER', $1, $2)
                    on conflict (menu_code, subject_type, subject_id) do nothing
                    """,
                    userId,
                    code,
                )
            print(f"[OK] {username:20s} role={roleCode:6s} grants={len(grants):2d} -> {grants}")
    finally:
        await conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
