#!/usr/bin/env python3
"""Q4-B09 隔离夹具克隆（5433 只读 → 5434 专用库可写）。

用途
----
本包要在**真实后端**上做菜单管理 / 授权写路径验收（NAV-04、NAV-R06）。
5433 `qa_metadata` 是 dev/prod 同体库 ⇒ **禁止写入**。
本脚本把 5433 的菜单与 RBAC 现状（只读 SELECT）克隆到本包专用库
`qa_metadata_test_q4b09`（5434），作为写路径验收的隔离现场，并导出
「初始树 / 角色授权 / 收藏摘要」快照供恢复后比对。

约束
----
* **对 5433 只跑 SELECT**：脚本内 5433 连接只用于 `select`；不执行任何
  INSERT/UPDATE/DELETE/DDL。
* 对目标库（5434 本包专用）**只写本包 8 张表**：menu_config / roles / users /
  user_roles / organizations / user_organizations / permission_grant /
  user_menu_favorite。**不动**其它表。
* 口径：口令/连接串一律经环境变量传入，脚本不打印、不落盘凭据。

用法
----
    SRC_DSN='postgresql://qa_user:***@localhost:5433/qa_metadata' \
    DST_DSN='postgresql://qa_user:***@localhost:5434/qa_metadata_test_q4b09' \
      python3 -I tools/clone_menu_rbac_fixture.py \
        --snapshot-out evidence/fixture_snapshot_before.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

#: 源库 → 目标库 的表与列（显式列名，避免依赖列序）。
TABLES: dict[str, tuple[str, ...]] = {
    "roles": ("id", "code", "name", "description"),
    "organizations": ("id", "code", "name", "parent_id"),
    "users": (
        "id",
        "username",
        "display_name",
        "email",
        "enabled",
        "created_time",
        "updated_time",
        "password_hash",
        "must_change_password",
        "last_login_at",
        "last_login_ip",
        "restricted_access",
    ),
    "user_roles": ("user_id", "role_id"),
    "user_organizations": ("user_id", "organization_id"),
    "menu_config": (
        "id",
        "code",
        "parent_id",
        "label_key",
        "path",
        "icon_code",
        "sort_order",
        "permission_code",
        "roles",
        "visible",
        "created_time",
        "updated_time",
    ),
    "permission_grant": (
        "id",
        "subject_type",
        "subject_id",
        "menu_code",
        "created_time",
        "updated_time",
    ),
    "user_menu_favorite": (
        "id",
        "user_id",
        "menu_code",
        "created_time",
        "updated_time",
    ),
}

SEQUENCES: dict[str, str] = {
    "roles": "roles_id_seq",
    "organizations": "organizations_id_seq",
    "users": "users_id_seq",
    "menu_config": "menu_config_id_seq",
    "permission_grant": "permission_grant_id_seq",
    "user_menu_favorite": "user_menu_favorite_id_seq",
}


async def clone(srcDsn: str, dstDsn: str, snapshotOut: Path) -> None:
    import asyncpg

    src = await asyncpg.connect(srcDsn)
    dst = await asyncpg.connect(dstDsn)
    try:
        print(f"SRC db={await src.fetchval('select current_database()')}")
        print(f"DST db={await dst.fetchval('select current_database()')}")

        # ---------- 1) 清空目标库本包的 8 张表（仅本包专用库） ----------
        for table in (
            "permission_grant",
            "user_menu_favorite",
            "user_roles",
            "user_organizations",
            "menu_config",
            "users",
            "organizations",
            "roles",
        ):
            await dst.execute(f"delete from {table}")
        print("OK   目标库 8 张表已清空")

        # ---------- 2) 逐表只读抽取 + 写入 ----------
        for table, cols in TABLES.items():
            colList = ", ".join(cols)
            rows = await src.fetch(f"select {colList} from {table}")
            if not rows:
                print(f"SKIP {table}: 源库无数据")
                continue
            placeholders = ", ".join(f"${i + 1}" for i in range(len(cols)))
            stmt = (
                f"insert into {table} ({colList}) values ({placeholders}) "
                "on conflict do nothing"
            )
            # menu_config 有自引用外键（parent_id → menu_config.id，即时校验）：
            # 插入阶段一律置 NULL，插入完成后按 §3 两段式回填。
            parentIdx = cols.index("parent_id") if "parent_id" in cols else None
            for row in rows:
                values = [row[c] for c in cols]
                if parentIdx is not None:
                    values[parentIdx] = None
                await dst.execute(stmt, *values)
            print(f"OK   {table}: {len(rows)} 行")

        # ---------- 3) menu_config 自引用外键：parent_id 两段式回填 ----------
        # 第一段插入时 parent_id 置 NULL（避免父行未插���触发即时外键校验），
        # 第二段按源库 id 映射回填真实父 id。
        parentRows = await src.fetch(
            "select id, parent_id from menu_config where parent_id is not null"
        )
        for row in parentRows:
            await dst.execute(
                "update menu_config set parent_id = $1 where id = $2",
                row["parent_id"],
                row["id"],
            )
        print(f"OK   menu_config.parent_id 回填 {len(parentRows)} 行")

        # ---------- 4) 序列对齐 ----------
        for table, seq in SEQUENCES.items():
            maxId = await dst.fetchval(f"select coalesce(max(id), 0) from {table}")
            await dst.execute(
                "select setval($1, $2, true)",
                seq,
                max(maxId, 1),
            )
        print("OK   序列已对齐")

        # ---------- 5) 导出初始快照（初始树 / 角色授权 / 收藏摘要） ----------
        snapshot = await buildSnapshot(dst)
        snapshotOut.parent.mkdir(parents=True, exist_ok=True)
        snapshotOut.write_text(
            json.dumps(snapshot, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        print(f"OK   初始快照已写出：{snapshotOut}")
        print(
            "     摘要：menu_rows={menuRows} leaves={leaves} centers={centers} "
            "groups={groups} grants={grants} favorites={favorites}".format(**snapshot["summary"])
        )
    finally:
        await src.close()
        await dst.close()


async def buildSnapshot(conn) -> dict:
    """导出可复核的初始摘要（树结构 + 授权 + 收藏）。"""
    menuRows = await conn.fetch(
        "select id, code, parent_id, path, visible, sort_order, label_key "
        "from menu_config order by id"
    )
    grants = await conn.fetch(
        "select subject_type, subject_id, menu_code from permission_grant "
        "order by subject_type, subject_id, menu_code"
    )
    favorites = await conn.fetch(
        "select user_id, menu_code from user_menu_favorite "
        "order by user_id, menu_code"
    )
    userRoles = await conn.fetch(
        "select u.username, r.code as role_code from user_roles ur "
        "join users u on u.id = ur.user_id join roles r on r.id = ur.role_id "
        "order by u.username, r.code"
    )
    byId = {r["id"]: r for r in menuRows}

    def effectiveHidden(row) -> bool:
        cur = row
        while cur is not None:
            if cur["visible"] is False:
                return True
            cur = byId.get(cur["parent_id"]) if cur["parent_id"] else None
        return False

    leaves = [r for r in menuRows if r["path"]]
    tree = [
        {
            "code": r["code"],
            "parent_code": byId[r["parent_id"]]["code"] if r["parent_id"] else None,
            "path": r["path"],
            "visible": r["visible"],
            "sort_order": r["sort_order"],
            "effective_hidden": effectiveHidden(r),
        }
        for r in menuRows
    ]
    return {
        "summary": {
            "menuRows": len(menuRows),
            "leaves": len(leaves),
            "centers": sum(1 for r in menuRows if r["code"].startswith("center.")),
            "groups": sum(1 for r in menuRows if r["code"].startswith("group.")),
            "legacyRoots": sum(
                1
                for r in menuRows
                if r["path"] is None
                and r["parent_id"] is None
                and not r["code"].startswith("center.")
            ),
            "grants": len(grants),
            "favorites": len(favorites),
            "effectiveHiddenLeaves": sum(1 for r in leaves if effectiveHidden(r)),
        },
        "tree": tree,
        "grants": [
            {
                "subject_type": g["subject_type"],
                "subject_id": g["subject_id"],
                "menu_code": g["menu_code"],
            }
            for g in grants
        ],
        "favorites": [
            {"user_id": f["user_id"], "menu_code": f["menu_code"]} for f in favorites
        ],
        "user_roles": [
            {"username": u["username"], "role_code": u["role_code"]} for u in userRoles
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--src-dsn-env", default="SRC_DSN")
    parser.add_argument("--dst-dsn-env", default="DST_DSN")
    parser.add_argument(
        "--snapshot-out",
        default=str(Path(__file__).resolve().parents[1] / "evidence" / "fixture_snapshot_before.json"),
    )
    args = parser.parse_args()

    srcDsn = os.environ.get(args.src_dsn_env, "").replace("postgresql+asyncpg://", "postgresql://")
    dstDsn = os.environ.get(args.dst_dsn_env, "").replace("postgresql+asyncpg://", "postgresql://")
    if not srcDsn or not dstDsn:
        print("FAIL 需要 SRC_DSN / DST_DSN 环境变量（连接串不落盘）")
        return 2

    try:
        asyncio.run(clone(srcDsn, dstDsn, Path(args.snapshot_out)))
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL 克隆失败：{type(exc).__name__}: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
