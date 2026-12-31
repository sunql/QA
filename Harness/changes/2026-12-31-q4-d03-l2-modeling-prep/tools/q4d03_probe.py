"""Q4-D03 · L2 真实建模与规则联验准备 · 只读事实探针。

用途：把本包引用的每一条数据库事实固化成可复核脚本（只读 SELECT，不写任何库）。

运行：
    cd backend
    .venv/bin/python ../Harness/changes/2026-12-31-q4-d03-l2-modeling-prep/tools/q4d03_probe.py

环境：
    5434 qa_metadata_test_q4d03 —— 本包专用隔离库（alembic 0235）
    5433 qa_metadata            —— 共享库（dev/prod 同库）**只读**

⚠️ 硬规则：不写 5433；口令从环境注入，不落本文件。
"""

from __future__ import annotations

import asyncio
import json
import os
import sys

import asyncpg

# 共享库（只读）与本包隔离库
SHARED_PORT = int(os.environ.get("Q4D03_SHARED_PORT", "5433"))
TEST_PORT = int(os.environ.get("Q4D03_TEST_PORT", "5434"))
SHARED_DB = os.environ.get("Q4D03_SHARED_DB", "qa_metadata")
TEST_DB = os.environ.get("Q4D03_TEST_DB", "qa_metadata_test_q4d03")
USER = os.environ.get("Q4D03_DB_USER", "qa_user")
PASSWORD = os.environ.get("Q4D03_DB_PASSWORD", "")

# 5433 建模运行 scope 的 20 张表（run#1.table_names）
SCOPE_TABLES = [
    "ADS_COST_REDUCE_MONTHLY",
    "ADS_PO_COMPLETE_RATE_PROD",
    "CUSTOMER_STORE_FACTORY",
    "DIM_DATE",
    "DIM_FACILITY",
    "DIM_IMATERIAL",
    "DIM_SUPPLIER",
    "DWD_AP_INVOICE_DTL",
    "DWD_ARRIVAL_NOTICE",
    "DWD_ARRIVAL_NOTICE_LINE",
    "DWD_ARRIVAL_ORDER_DTL",
    "DWD_BOM",
    "DWD_BOM_DETAIL",
    "DWD_BUSINESS_PARTNER",
    "DWD_CARRIER",
    "DWD_COST_REDUCE_DTL",
    "DWD_COST_REDUCE_INV_DTL",
    "DWD_COST_REDUCE_RCV_DTL",
    "DWD_CUSTOMER",
    "DWD_GOODS_RECEIPT",
]


def _dsn(port: int, db: str) -> str:
    return f"postgresql://{USER}:{PASSWORD}@localhost:{port}/{db}"


async def _probe(conn: asyncpg.Connection, out: dict) -> None:
    """把本包引用的全部只读事实写入 out。"""

    async def scalar(label: str, sql: str):
        try:
            row = await conn.fetchrow(sql)
        except Exception as exc:  # noqa: BLE001 - 只读探针，异常即记录
            out.setdefault("errors", []).append(f"{label}: {type(exc).__name__}: {exc}")
            return None
        return row[0] if row else None

    async def rows(label: str, sql: str, *args):
        try:
            result = await conn.fetch(sql, *args)
        except Exception as exc:  # noqa: BLE001
            out.setdefault("errors", []).append(f"{label}: {type(exc).__name__}: {exc}")
            return []
        out[label] = [dict(r) for r in result]
        return out[label]

    out["alembic_version"] = await scalar("alembic_version", "select version_num from alembic_version")
    out["public_table_count"] = await scalar(
        "public_table_count",
        "select count(*) from information_schema.tables where table_schema='public'",
    )

    # --- 规则链 -----------------------------------------------------------------
    out["business_rule_set_rows"] = await scalar(
        "business_rule_set_rows", "select count(*) from business_rule_set"
    )
    out["business_rule_set_columns"] = await rows(
        "business_rule_set_columns",
        "select column_name from information_schema.columns "
        "where table_name='business_rule_set' order by ordinal_position",
    )
    out["semantic_release"] = await rows(
        "semantic_release",
        "select id, status, created_by, activated_time from semantic_release order by id",
    )
    out["semantic_release_columns"] = await rows(
        "semantic_release_columns",
        "select column_name from information_schema.columns "
        "where table_name='semantic_release' order by ordinal_position",
    )
    out["approval_task_count"] = await scalar(
        "approval_task_count", "select count(*) from approval_task"
    )
    out["approval_task_subject_types"] = await rows(
        "approval_task_subject_types",
        "select subject_type, count(*) as c from approval_task group by subject_type",
    )

    # --- 身份与授权 -------------------------------------------------------------
    out["roles"] = await rows("roles", "select id, code, name from roles order by id")
    out["user_roles"] = await rows(
        "user_roles",
        "select u.username, r.code from user_roles ur "
        "join users u on u.id = ur.user_id join roles r on r.id = ur.role_id "
        "order by r.code, u.username",
    )
    out["l3_acl_rows"] = await scalar("l3_acl_rows", "select count(*) from l3_acl")
    out["restricted_access_users"] = await rows(
        "restricted_access_users",
        "select id, username from users where coalesce(restricted_access,false) order by id",
    )
    out["users_total"] = await scalar("users_total", "select count(*) from users")

    # --- 建模 -------------------------------------------------------------------
    out["modeling_run"] = await rows(
        "modeling_run",
        "select id, status, created_by, model_version, prompt_version, "
        "created_time, table_names, source_ids from modeling_run order by id",
    )
    out["modeling_candidate_status"] = await rows(
        "modeling_candidate_status",
        "select status, count(*) as c from modeling_candidate group by status",
    )
    out["modeling_candidates"] = await rows(
        "modeling_candidates",
        "select id, run_id, candidate_type, target_key, status, invalid_reason, draft_ref "
        "from modeling_candidate order by id",
    )
    out["metadata_snapshot_7"] = await rows(
        "metadata_snapshot_7",
        "select id, source_id, schema_hash, table_count, column_count, captured_at "
        "from metadata_snapshot where id = 7",
    )

    # --- 数据表授权 -------------------------------------------------------------
    out["scope_tables"] = SCOPE_TABLES
    out["scope_grants"] = await rows(
        "scope_grants",
        "select subject_id, table_name from data_permission_grant "
        "where table_name = any($1::text[])",
        SCOPE_TABLES,
    )

    # --- 发布语义 ----------------------------------------------------------------
    out["business_object"] = await rows(
        "business_object",
        "select code, name, primary_domain_id, published_release_id from business_object order by code",
    )
    out["business_object_release_publication_rows"] = await scalar(
        "business_object_release_publication_rows",
        "select count(*) from business_object_release_publication",
    )

    # --- 文档与密级 --------------------------------------------------------------
    out["document_catalog_levels"] = await rows(
        "document_catalog_levels",
        "select security_level, count(*) as c from document_catalog group by security_level order by 1",
    )
    out["document_catalog_l2_l3"] = await rows(
        "document_catalog_l2_l3",
        "select id, document_name, status, security_level from document_catalog "
        "where security_level in ('L2','L3') order by id",
    )
    out["knowledge_draft_change_rows"] = await scalar(
        "knowledge_draft_change_rows", "select count(*) from knowledge_draft_change"
    )
    out["ai_application"] = await rows(
        "ai_application", "select id, app_key, name, active_version_id from ai_application order by id"
    )
    out["ai_application_grant_rows"] = await scalar(
        "ai_application_grant_rows", "select count(*) from ai_application_grant"
    )


async def main() -> int:
    if not PASSWORD:
        print("缺少 Q4D03_DB_PASSWORD 环境变量（不回显、不落盘）", file=sys.stderr)
        return 2

    for port, db, label in ((TEST_PORT, TEST_DB, "TEST-5434"), (SHARED_PORT, SHARED_DB, "SHARED-5433")):
        try:
            conn = await asyncpg.connect(_dsn(port, db), timeout=10)
        except Exception as exc:  # noqa: BLE001
            print(f"# {label} 连接失败：{type(exc).__name__}: {exc}")
            continue
        out: dict = {"target": label, "port": port, "database": db}
        await _probe(conn, out)
        await conn.close()
        print(f"# ===== {label} ({db}@{port}) =====")
        print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
