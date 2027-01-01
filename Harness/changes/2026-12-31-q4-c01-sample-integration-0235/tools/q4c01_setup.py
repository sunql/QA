#!/usr/bin/env python3
"""Q4-C01 · 隔离库准备（专用库 5434/qa_metadata_test_q4c01）。

只写本包专用库（断言库名含 `qa_metadata_test_`），**不碰 5433**。

做什么
------
1. 建 3 个可登录合成身份（口令只从环境变量 `Q4C01_PASSWORD` 读取，不落盘）：
   - `q4c01_admin`（角色 admin，超管旁路）
   - `q4c01_user`（角色 user；直授：数据中心业务+技术视角叶码；资产授权：全数据源全表）
   - `q4c01_noauth`（角色 user；无菜单直授、无资产授权；另直授 1 个存量隐藏叶用于「授权隐藏」核验）
2. 写入 B02 承接对象 `B02OBJ01/02/03`（全局 + 双域作用域承载对象）：
   - B02OBJ01 主域 PROCUREMENT + 附域 QUALITY
   - B02OBJ02 主域 PROCUREMENT（仅全局覆盖）
   - B02OBJ03 主域 QUALITY（无覆盖 ⇒ 「未知」）
   头表类责任元数据：A 部门+责任人齐全 / B 全空 / C 仅部门（验证独立展示与「未维护」）。
3. 幂等：可重复执行。
"""
from __future__ import annotations

import asyncio
import os
import sys

import asyncpg
import bcrypt

DSN = os.environ.get(
    "Q4C01_DSN",
    f"postgresql://qa_user:{os.environ.get('Q4C01_PG_PASSWORD', '')}@localhost:5434/qa_metadata_test_q4c01",
)
PASSWORD = os.environ.get("Q4C01_PASSWORD")
ROUNDS = 12

# 数据中心（业务 + 技术）叶码：用于导航 / 唯一视角 / 过滤核验。
USER_GRANTS = [
    "item.home",
    "item.dataDomains",
    "item.businessObjects",
    "item.kpiCatalog",
    "item.kpiGovernance",
    "item.objectWorkbench",
    "item.localImport",
    "item.discoveryReview",
    "item.ontology",
    "item.ontologyProperties",
    "item.semanticRelease",
    "item.features",
]

# 存量隐藏叶（5433 存量实测隐藏；直授后仍不应出现在导航里）⇒ 用于 UI-V03 授权隐藏核验。
NOAUTH_GRANTS = ["item.dataQualityReport"]

# B02 承接对象（与 B02 verification §4 的真实编号/状态矩阵对应）。
B02_CLASSES = [
    # (class_name, class_alias, source_table, object_type, resp_dept, resp_user, parent_class_name)
    ("B02HeaderA", "B02 头表类一", "DIM_SUPPLIER", "Master", "procurement", "CG004", None),
    ("B02HeaderB", "B02 头表类二", "DWD_PURCHASE_ORDER_DTL", "Transaction", None, None, "B02HeaderA"),
    ("B02HeaderC", "B02 头表类三", "DWD_GOODS_RECEIPT_DTL", "Transaction", "procurement", None, None),
]

B02_OBJECTS = [
    # (code, name, header_class_name, primary_domain, attached_domains)
    ("B02OBJ01", "B02 对象一", "B02HeaderA", "PROCUREMENT", ["QUALITY"]),
    ("B02OBJ02", "B02 对象二", "B02HeaderB", "PROCUREMENT", []),
    ("B02OBJ03", "B02 对象三", "B02HeaderC", "QUALITY", []),
]


def _assert_test_dsn() -> None:
    if "qa_metadata_test_" not in DSN:
        raise SystemExit(
            "拒绝执行：DSN 未指向测试库（必须含 qa_metadata_test_）。"
            f" 当前={DSN.split('@')[-1]}"
        )


async def _ensure_user(conn: asyncpg.Connection, username: str, role_code: str, pwd_hash: str, grants: list[str]) -> int:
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
        f"Q4-C01 {username}",
        pwd_hash,
    )
    userId = await conn.fetchval("select id from users where username=$1", username)
    roleId = await conn.fetchval("select id from roles where code=$1", role_code)
    if roleId is None:
        raise SystemExit(f"角色码 {role_code} 不存在")
    await conn.execute(
        "delete from user_roles where user_id=$1", userId
    )
    await conn.execute(
        "insert into user_roles (user_id, role_id) values ($1, $2) on conflict do nothing",
        userId,
        roleId,
    )
    await conn.execute(
        "delete from permission_grant where subject_type='USER' and subject_id=$1", userId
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
        raise SystemExit("缺少环境变量 Q4C01_PASSWORD（口令不落盘、不进产物）")
    pwd_hash = bcrypt.hashpw(PASSWORD.encode("utf-8"), bcrypt.gensalt(rounds=ROUNDS)).decode("utf-8")
    conn = await asyncpg.connect(DSN)
    try:
        adminId = await _ensure_user(conn, "q4c01_admin", "admin", pwd_hash, [])
        userId = await _ensure_user(conn, "q4c01_user", "user", pwd_hash, USER_GRANTS)
        noauthId = await _ensure_user(conn, "q4c01_noauth", "user", pwd_hash, NOAUTH_GRANTS)

        # q4c01_user 全数据源全表授权（asset_key IS NULL ⇒ fullAccess）
        for row in await conn.fetch("select id from data_source order by id"):
            dsId = row["id"]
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
                dsId,
            )

        # B02 头表类（幂等：按 class_name/version=1 upsert）
        classIdByName: dict[str, int] = {}
        # 先建无父类的，再建带父类的
        ordered = sorted(B02_CLASSES, key=lambda item: item[6] is not None)
        for name, alias, sourceTable, objType, dept, user, parentName in ordered:
            parentId = classIdByName.get(parentName) if parentName else None
            existing = await conn.fetchval(
                "select id from ontology_class where class_name=$1 and version=1", name
            )
            if existing is None:
                clsId = await conn.fetchval(
                    """
                    insert into ontology_class
                      (class_name, class_alias, source_table, parent_class_id, created_by,
                       created_time, updated_time, version, valid_from, object_type,
                       responsible_department, responsible_user)
                    values ($1, $2, $3, $4, 'q4-c01', now(), now(), 1, now(), $5, $6, $7)
                    returning id
                    """,
                    name,
                    alias,
                    sourceTable,
                    parentId,
                    objType,
                    dept,
                    user,
                )
            else:
                clsId = existing
                await conn.execute(
                    """
                    update ontology_class
                       set class_alias=$2, source_table=$3, parent_class_id=$4,
                           object_type=$5, responsible_department=$6,
                           responsible_user=$7, updated_time=now(), valid_to=null
                     where id=$1
                    """,
                    clsId,
                    alias,
                    sourceTable,
                    parentId,
                    objType,
                    dept,
                    user,
                )
            classIdByName[name] = clsId

        for code, name, headerClass, primaryDomain, attached in B02_OBJECTS:
            clsId = classIdByName[headerClass]
            existing = await conn.fetchval("select 1 from business_object where code=$1", code)
            if existing is None:
                await conn.execute(
                    """
                    insert into business_object
                      (code, name, header_class_id, graph_label, description,
                       created_by, created_time, updated_time, primary_domain_id)
                    values ($1, $2, $3, $4, $5, 'q4-c01', now(), now(), $6)
                    """,
                    code,
                    name,
                    clsId,
                    headerClass,
                    "Q4-C01 承接 B02 的多作用域发布状态核验对象（仅隔离测试库）",
                    primaryDomain,
                )
            else:
                await conn.execute(
                    """
                    update business_object
                       set name=$2, header_class_id=$3, graph_label=$4,
                           primary_domain_id=$5, updated_time=now()
                     where code=$1
                    """,
                    code,
                    name,
                    clsId,
                    headerClass,
                    primaryDomain,
                )
            await conn.execute("delete from business_object_domain where bo_code=$1", code)
            for domain in attached:
                await conn.execute(
                    "insert into business_object_domain (bo_code, domain_id) values ($1, $2) on conflict do nothing",
                    code,
                    domain,
                )

        print(f"[OK] admin id={adminId} user id={userId} noauth id={noauthId}")
        print(f"[OK] grants(user)={len(USER_GRANTS)} grants(noauth)={NOAUTH_GRANTS}")
        print("[OK] B02 objects:", await conn.fetch(
            "select code, name, primary_domain_id from business_object where code like 'B02OBJ%' order by code"
        ))
    finally:
        await conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
