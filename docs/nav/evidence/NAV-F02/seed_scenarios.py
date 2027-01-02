#!/usr/bin/env python3
"""NAV-F02 · 场景合成数据（仅写专用库 qa_metadata_test_navf02_scn）。

用途：为 NAV-F02 交互/场景覆盖准备可重复的合成数据（不写 5433、不改共享栈）：
  - 202701020001 无明细（0 行、0 决策）⇒ ChaseLine / ChaseDecision 空态；
  - 202701020002 长供应商（entity_mapping 合成名）+ 2 行长物料描述；
  - 202701020003 READY_TO_SEND（2 行 + 2 决策）⇒ 详情两表有数据、决策意见弹层
    （点「取 消」打开，不提交/不发送催货）；
  - 202701020101..202701020116 额外 16 张 ⇒ 合计 29 行 > pageSize 20（分页 2 页）。

口令只从环境变量 NAVF02_PASSWORD / NAVF02_PG_PASSWORD 读取，不落盘、不进日志。
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone

import asyncpg
import bcrypt

DB = "qa_metadata_test_navf02_scn"
DSN = os.environ.get(
    "NAVF02_SCN_DSN",
    f"postgresql://qa_user:{os.environ.get('NAVF02_PG_PASSWORD', '')}@localhost:5434/{DB}",
)
PASSWORD = os.environ.get("NAVF02_PASSWORD")

LONG_SUPPLIER_CODE = "NAVF02LONG"
LONG_SUPPLIER_KEY = 999900000000002
LONG_SUPPLIER_NAME = (
    "浙江台州超长名称汽车零部件制造股份有限公司华东区域第二分公司（合成测试供应商）"
)

SCENARIO_IDS = [
    "f0200001-0000-4000-8000-000000000001",
    "f0200002-0000-4000-8000-000000000002",
    "f0200003-0000-4000-8000-000000000003",
]


def payload_hash(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def line_dict(po_no: str, po_line: str, material_code: str, material_desc: str,
              open_qty: float = 100.0, overdue_days: int = 5, is_dirty: bool = False) -> dict:
    return {
        "poNo": po_no,
        "poLine": po_line,
        "isDirty": is_dirty,
        "openQty": open_qty,
        "orderedQty": open_qty + 50.0,
        "overdueDays": overdue_days,
        "receivedQty": 50.0,
        "expectedDate": "2026-12-20 00:00:00",
        "materialCode": material_code,
        "materialDesc": material_desc,
    }


async def upsert_admin(conn: asyncpg.Connection) -> None:
    if not PASSWORD:
        return
    pwd_hash = bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt(rounds=12)).decode()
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
        "navf02_admin",
        "NAV-F02 合成管理员",
        pwd_hash,
    )
    uid = await conn.fetchval("select id from users where username=$1", "navf02_admin")
    rid = await conn.fetchval("select id from roles where code='admin'")
    if rid is None:
        raise SystemExit("角色码 admin 不存在")
    await conn.execute("delete from user_roles where user_id=$1", uid)
    await conn.execute(
        "insert into user_roles (user_id, role_id) values ($1, $2) on conflict do nothing",
        uid,
        rid,
    )


async def insert_draft(conn: asyncpg.Connection, *, draft_id: str, chase_no: str,
                       status: str, supplier_code: str, supplier_key: int,
                       request_no: str, lines: list[dict],
                       decisions: list[tuple[str, str, str]] | None = None,
                       created_by: str = "navf02_admin") -> None:
    draft_uuid = draft_id
    payload = {
        "lines": lines,
        "notes": None,
        "supplierCode": supplier_code,
        "expectedReplyDeadline": (datetime.now(timezone.utc) + timedelta(days=3)).isoformat(),
        "supplierEnterpriseKey": supplier_key,
    }
    deadline = datetime.now(timezone.utc) + timedelta(days=3)
    await conn.execute(
        """
        insert into procurement_chase_draft
          (chase_draft_id, version, status, request_id, supplier_enterprise_key,
           supplier_code, expected_reply_deadline, notes, payload_json, payload_hash,
           idempotency_key, created_by, created_time, updated_time, chase_no, request_no)
        values ($1, 1, $2, $3, $4, $5, $6, null, $7::jsonb, $8, $9, $10, now(), now(), $11, $12)
        """,
        draft_uuid,
        status,
        f"CHASE-{chase_no}",
        supplier_key,
        supplier_code,
        deadline,
        json.dumps(payload, ensure_ascii=False),
        payload_hash(payload),
        f"navf02-idem-{chase_no}",
        created_by,
        chase_no,
        request_no,
    )
    for line in lines:
        await conn.execute(
            """
            insert into procurement_chase_line
              (chase_draft_id, po_no, po_line_no, material_code, material_desc,
               ordered_qty, received_qty, open_qty, expected_date, overdue_days, is_dirty)
            values ($1::uuid, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
            """,
            draft_uuid,
            line["poNo"],
            line["poLine"],
            line["materialCode"],
            line["materialDesc"],
            line["orderedQty"],
            line["receivedQty"],
            line["openQty"],
            date.fromisoformat(line["expectedDate"][:10]),
            line["overdueDays"],
            line["isDirty"],
        )
    for decision, actor, note in decisions or []:
        await conn.execute(
            """
            insert into procurement_chase_decision
              (chase_draft_id, decision, actor, note, decided_time, created_time, updated_time)
            values ($1::uuid, $2, $3, $4, now() - interval '1 hour', now(), now())
            """,
            draft_uuid,
            decision,
            actor,
            note,
        )


async def main() -> int:
    if DB not in DSN:
        raise SystemExit(f"拒绝执行：DSN 未指向 {DB}")
    conn = await asyncpg.connect(DSN)
    try:
        await upsert_admin(conn)

        # 幂等清理本脚本合成数据
        await conn.execute(
            "delete from procurement_chase_decision where chase_draft_id = any($1::uuid[])",
            SCENARIO_IDS,
        )
        await conn.execute(
            "delete from procurement_chase_line where chase_draft_id = any($1::uuid[])",
            SCENARIO_IDS,
        )
        await conn.execute(
            "delete from procurement_chase_draft where chase_draft_id = any($1::uuid[])",
            SCENARIO_IDS,
        )
        await conn.execute(
            "delete from procurement_chase_decision where chase_draft_id in "
            "(select chase_draft_id from procurement_chase_draft where chase_no like '2027010201%')"
        )
        await conn.execute(
            "delete from procurement_chase_line where chase_draft_id in "
            "(select chase_draft_id from procurement_chase_draft where chase_no like '2027010201%')"
        )
        await conn.execute(
            "delete from procurement_chase_draft where chase_no like '2027010201%'"
        )
        await conn.execute(
            "delete from entity_mapping where entity_type='SUPPLIER' and enterprise_code=$1",
            LONG_SUPPLIER_CODE,
        )

        # 长供应商 MDM 合成映射
        await conn.execute(
            """
            insert into entity_mapping
              (entity_type, enterprise_key, enterprise_code, source_system, source_key,
               source_code, match_rule, created_time, updated_time, owner, name)
            values ('SUPPLIER', $1, $2, 'ERP', $2, $2, 'MAPPING', now(), now(), 'nav-f02', $3)
            """,
            LONG_SUPPLIER_KEY,
            LONG_SUPPLIER_CODE,
            LONG_SUPPLIER_NAME,
        )

        # 1) 无明细（0 行 + 0 决策）
        await insert_draft(
            conn,
            draft_id=SCENARIO_IDS[0],
            chase_no="202701020001",
            status="DRAFT",
            supplier_code="B170",
            supplier_key=1,
            request_no="P20270102120000001",
            lines=[],
        )

        # 2) 长供应商（2 行长物料描述）
        long_lines = [
            line_dict(
                "PO-NAVF02-0001", "1", "M-LONG-001",
                "超长物料描述：高精度不锈钢紧固件组件（合成测试用超长文本，用于验证窄屏换行与局部横滚不撑开工作区）",
            ),
            line_dict("PO-NAVF02-0002", "2", "M-LONG-002", "组合件·左前门内饰板总成（合成）", open_qty=200.0),
        ]
        await insert_draft(
            conn,
            draft_id=SCENARIO_IDS[1],
            chase_no="202701020002",
            status="DRAFT",
            supplier_code=LONG_SUPPLIER_CODE,
            supplier_key=LONG_SUPPLIER_KEY,
            request_no="P20270102120000002",
            lines=long_lines,
        )

        # 3) READY_TO_SEND：2 行 + 2 决策（详情两表 + 意见弹层）
        ready_lines = [
            line_dict("PO-NAVF02-0003", "1", "M-READY-001", "制动踏板底部轴套（合成）"),
            line_dict("PO-NAVF02-0003", "2", "M-READY-002", "回转轴总成（合成）", is_dirty=True, open_qty=1500000.0),
        ]
        await insert_draft(
            conn,
            draft_id=SCENARIO_IDS[2],
            chase_no="202701020003",
            status="READY_TO_SEND",
            supplier_code="B161",
            supplier_key=2,
            request_no="P20270102120000003",
            lines=ready_lines,
            decisions=[
                ("SUBMIT", "navf02_admin", "提交审批（合成数据）"),
                ("APPROVE", "navf02_admin", "审批通过（合成数据，未发送）"),
            ],
        )

        # 4) 额外 16 张（分页用，合计 29 行 > 20/页）
        codes = ["B170", "B161", "B034", "B019", "Q1787"]
        for i in range(1, 17):
            draft_id = f"f02001{i:02d}-0000-4000-8000-{i:012d}"
            no = f"2027010201{i:02d}"
            code = codes[(i - 1) % len(codes)]
            line = line_dict(f"PO-PAGE-{i:04d}", "1", f"M-PAGE-{i:03d}", f"分页合成物料 {i}")
            await insert_draft(
                conn,
                draft_id=draft_id,
                chase_no=no,
                status="DRAFT",
                supplier_code=code,
                supplier_key=i,
                request_no=f"P2027010212000{i:02d}",
                lines=[line],
            )

        counts = await conn.fetchrow(
            """
            select
              (select count(*) from procurement_chase_draft) as drafts,
              (select count(*) from procurement_chase_draft where chase_no like '202701020%') as synthetic,
              (select count(*) from users) as users
            """
        )
        print(f"ok seeded {DB}: drafts={counts['drafts']} synthetic={counts['synthetic']} users={counts['users']}")
    finally:
        await conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
