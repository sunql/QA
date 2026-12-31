#!/usr/bin/env python3
"""Q4-C04 · 隔离库准备（专用库 5434/qa_metadata_test_q4c04）。

只写本包专用库（断言库名含 `qa_metadata_test_`），**不碰 5433**。

做什么
------
1. 创建本包核验身份（口令只从环境变量 `Q4C04_PASSWORD` 读取，不落盘/不进产物）：
   - `q4c04_admin`     角色 admin（超管旁路）
   - `q4c04_data`      角色 user；数据中心业务+技术叶 + 全数据源资产授权（双视角）
   - `q4c04_biz`       角色 user；仅业务视角叶
   - `q4c04_tech`      角色 user；仅技术视角叶
   - `q4c04_po_run`    角色 user；仅采购运行子页（Copilot/智能体目录/待到货）
   - `q4c04_po_chase`  角色 user；仅催货（V70「仅催货权限另截」）
   - `q4c04_po_design` 角色 user；仅设计（item.aiApplications）
   - `q4c04_noauth`    角色 user；无授权
2. 数据可见性资产授权（仅 q4c04_data：全数据源全表）。
3. V31 复拍用合成对象（仅隔离测试库、脱敏）：
   - `Q4C04LONG` 长名对象（长中文名）
   - `Q4C04MULTI` 多域对象（主域 PROCUREMENT + 附域 QUALITY/LOGISTICS）
4. 幂等：可重复执行。
"""
from __future__ import annotations

import asyncio
import os
import sys

import asyncpg
import bcrypt

DSN = os.environ.get(
    "Q4C04_DSN",
    f"postgresql://qa_user:{os.environ.get('Q4C04_PG_PASSWORD', '')}@localhost:5434/qa_metadata_test_q4c04",
)
PASSWORD = os.environ.get("Q4C04_PASSWORD")
ROUNDS = 12

BUSINESS_ONLY = [
    "item.dataDomains",
    "item.businessObjects",
    "item.kpiCatalog",
    "item.objectWorkbench",
]
TECHNICAL_ONLY = [
    "item.localImport",
    "item.discoveryReview",
    "item.semanticRelease",
    "item.features",
    "item.entityMapping",
    "item.lineage",
    "item.dataQuality",
]
DATA_DUAL = ["item.home"] + BUSINESS_ONLY + TECHNICAL_ONLY + [
    "item.ontology",
    "item.ontologyProperties",
]
PO_RUN = [
    "item.procurementCopilot",
    "item.procurementAgents",
    "item.procurementPendingDelivery",
]
PO_CHASE = ["item.procurementChase"]
PO_DESIGN = ["item.aiApplications"]

IDENTITIES: dict[str, tuple[str, list[str]]] = {
    "q4c04_admin": ("admin", []),
    "q4c04_data": ("user", DATA_DUAL),
    "q4c04_biz": ("user", BUSINESS_ONLY),
    "q4c04_tech": ("user", TECHNICAL_ONLY),
    "q4c04_po_run": ("user", PO_RUN),
    "q4c04_po_chase": ("user", PO_CHASE),
    "q4c04_po_design": ("user", PO_DESIGN),
    "q4c04_noauth": ("user", []),
}

# 合成对象（长名 / 多域）——仅隔离库，脱敏
SYNTH_CLASSES = [
    ("Q4C04_LONG_CLS", "Q4C04 长名对象头类", "DIM_SUPPLIER", "procurement", "CG004"),
    ("Q4C04_MULTI_CLS", "Q4C04 多域对象头类", "DIM_SUPPLIER", "quality", None),
]
SYNTH_OBJECTS = [
    (
        "Q4C04LONG",
        "华东区域采购订单到货与供应商履约综合跟踪超长名称业务对象（用于窄屏与长文本回归验证）",
        "Q4C04_LONG_CLS",
        "采购部门·华东区域供应链计划与交付履约联合治理超长责任部门名称",
        "超长责任人名称·采购计划与交付履约联合治理专员（测试）",
        "PROCUREMENT",
        [],
    ),
    (
        "Q4C04MULTI",
        "多域对象（采购+质量+物流）",
        "Q4C04_MULTI_CLS",
        "采购部门",
        None,
        "PROCUREMENT",
        ["QUALITY", "LOGISTICS"],
    ),
]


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
        f"Q4-C04 {username}",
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


async def _safe_exec(conn: asyncpg.Connection, sql: str, *args: object) -> None:
    """幂等写：容忍重复（仅用于隔离库内可重放的对象种子）。"""
    try:
        await conn.execute(sql, *args)
    except asyncpg.UniqueViolationError:
        pass


async def main() -> int:
    _assert_test_dsn()
    if not PASSWORD:
        raise SystemExit("缺少环境变量 Q4C04_PASSWORD（口令不落盘、不进产物）")
    pwd_hash = bcrypt.hashpw(
        PASSWORD.encode("utf-8"), bcrypt.gensalt(rounds=ROUNDS)
    ).decode("utf-8")
    conn = await asyncpg.connect(DSN)
    try:
        for username, (role_code, grants) in IDENTITIES.items():
            uid = await _ensure_user(conn, username, role_code, pwd_hash, grants)
            print(f"[OK] {username:18s} id={uid} role={role_code:5s} grants={len(grants)}")

        dataId = await conn.fetchval("select id from users where username='q4c04_data'")
        # 全数据源全表资产授权（asset_key IS NULL ⇒ fullAccess）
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
                dataId,
                row["id"],
            )
        print("[OK] data user full asset grants:", await conn.fetchval(
            "select count(*) from data_permission_asset_grant where subject_id=$1", dataId
        ))

        # 合成头表类
        classIds: dict[str, int] = {}
        for name, alias, sourceTable, dept, user in SYNTH_CLASSES:
            existing = await conn.fetchval(
                "select id from ontology_class where class_name=$1 and version=1", name
            )
            if existing is None:
                cid = await conn.fetchval(
                    """
                    insert into ontology_class
                      (class_name, class_alias, source_table, created_by, created_time,
                       updated_time, version, valid_from, object_type,
                       responsible_department, responsible_user)
                    values ($1, $2, $3, 'q4-c04', now(), now(), 1, now(), 'Master', $4, $5)
                    returning id
                    """,
                    name, alias, sourceTable, dept, user,
                )
            else:
                cid = existing
                await conn.execute(
                    """
                    update ontology_class
                       set class_alias=$2, source_table=$3, responsible_department=$4,
                           responsible_user=$5, updated_time=now(), valid_to=null
                     where id=$1
                    """,
                    cid, alias, sourceTable, dept, user,
                )
            classIds[name] = cid

        # 合成业务对象
        for code, name, clsName, dept, user, primary, attached in SYNTH_OBJECTS:
            clsId = classIds[clsName]
            await conn.execute(
                """
                insert into business_object
                  (code, name, header_class_id, graph_label, description,
                   created_by, created_time, updated_time, primary_domain_id)
                values ($1, $2, $3, $4, $5, 'q4-c04', now(), now(), $6)
                on conflict (code) do update
                   set name = excluded.name,
                       header_class_id = excluded.header_class_id,
                       primary_domain_id = excluded.primary_domain_id,
                       description = excluded.description,
                       updated_time = now()
                """,
                code, name, clsId, clsName, "Q4-C04 隔离库合成对象（脱敏）", primary,
            )
            # 头表类责任元数据（V31 责任归属两行）
            await conn.execute(
                """
                update ontology_class
                   set responsible_department=$2, responsible_user=$3, updated_time=now()
                 where id=$1
                """,
                clsId, dept, user,
            )
            await conn.execute("delete from business_object_domain where bo_code=$1", code)
            for domain in attached:
                await conn.execute(
                    "insert into business_object_domain (bo_code, domain_id) values ($1, $2) on conflict do nothing",
                    code, domain,
                )
            print(f"[OK] object {code} cls={clsName} primary={primary} attached={attached}")

        print("[OK] identities:", await conn.fetch(
            "select username, id from users where username like 'q4c04_%' order by username"
        ))
    finally:
        await conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
