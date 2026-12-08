"""Dump Oracle business DB schema for the 8 core tables (+ ROUOPE).

Reads table columns and foreign-key constraints from ZJTH schema,
writes a structured report to /tmp/oracle_schema_output.txt.
"""
import asyncio
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import oracledb

from app.infrastructure.database import getSessionFactory
from scripts.oracle_conn import loadOracleConnParams

#: 数据源 id（Oracle THBI）。用 --datasource-id 覆盖。
DEFAULT_DATASOURCE_ID = 1


def _datasourceIdFromArgs() -> int:
    if "--datasource-id" in sys.argv:
        return int(sys.argv[sys.argv.index("--datasource-id") + 1])
    return DEFAULT_DATASOURCE_ID


async def _openConn():
    """连接参数**从 data_source 行取**（含解密后的口令）。

    刻意不再硬编码账号、也不从 env 读口令：口令在库里是 Fernet 密文，解密即当前
    生效值 ⇒ 账号轮换后自动跟上；写死账号 + 手工 export 旧口令 = 用错口令连生产库
    ⇒ 连续失败登录锁死账号（2026-12-08 事故形态）。
    """
    factory = getSessionFactory()
    async with factory() as session:
        params = await loadOracleConnParams(session, _datasourceIdFromArgs())
    return oracledb.connect(
        user=params.username, password=params.password, dsn=params.dsn
    )


def _connect():
    """同步入口（脚本主体是同步代码，这里用 asyncio.run 跑一次取参数）。"""
    return asyncio.run(_openConn())

TABLES = [
    "ITMMASTER",   # 物料/产品表
    "BPCUSTOMER",  # 客户表
    "BPARTNER",    # 合作伙伴表
    "BPSUPPLIER",  # 供应商表
    "BOM",         # BOM表
    "BOMD",        # BOM明细表
    "ITMFACILIT",  # 物料地点表
    "FACILITY",    # 地点信息表
    "ROUOPE",      # 工艺路线
    "ATEXTRA",     # 文本/字典
]


out = open("/tmp/oracle_schema_output.txt", "w", encoding="utf-8")

def p(*a):
    print(*a, file=out)

try:
    conn = _connect()
except Exception as e:
    print(f"CONNECT FAILED: {e}", file=sys.stderr)
    sys.exit(1)

cur = conn.cursor()

p("=" * 70)
p("ORACLE SCHEMA DUMP — ZJTH")
p("=" * 70)

# 1. Columns per table
for t in TABLES:
    try:
        cur.execute(
            """
            SELECT COLUMN_NAME, DATA_TYPE, DATA_LENGTH, NULLABLE
            FROM ALL_TAB_COLUMNS
            WHERE OWNER = 'ZJTH' AND TABLE_NAME = :t
            ORDER BY COLUMN_ID
            """,
            t=t,
        )
        rows = cur.fetchall()
    except Exception as e:
        p(f"\n### {t}: QUERY ERROR {e}")
        continue
    p(f"\n### {t}  ({len(rows)} columns)")
    p("-" * 60)
    for col_name, dtype, dlen, nullable in rows:
        p(f"  {col_name:28s} {dtype:18s} ({dlen:>5}) {'NULL' if nullable == 'Y' else 'NOT NULL'}")

# 2. Row counts (skip ATEXTRA - huge)
p("\n" + "=" * 70)
p("ROW COUNTS")
p("=" * 70)
for t in TABLES:
    if t == "ATEXTRA":
        continue
    try:
        cur.execute(f"SELECT COUNT(*) FROM ZJTH.{t}")
        n = cur.fetchone()[0]
        p(f"  {t:15s} {n:>10,} rows")
    except Exception as e:
        p(f"  {t:15s} ERROR {e}")

# 3. Foreign-key constraints declared in DB
p("\n" + "=" * 70)
p("DECLARED FOREIGN KEYS (constraint_type='R')")
p("=" * 70)
try:
    cur.execute(
        """
        SELECT a.TABLE_NAME, c.COLUMN_NAME,
               r.TABLE_NAME AS REF_TABLE, rc.COLUMN_NAME AS REF_COLUMN,
               c.CONSTRAINT_NAME
        FROM ALL_CONSTRAINTS c
        JOIN ALL_CONS_COLUMNS a  ON c.OWNER=a.OWNER AND c.CONSTRAINT_NAME=a.CONSTRAINT_NAME
        JOIN ALL_CONSTRAINTS r   ON c.R_OWNER=r.OWNER AND c.R_CONSTRAINT_NAME=r.CONSTRAINT_NAME
        JOIN ALL_CONS_COLUMNS rc ON r.OWNER=rc.OWNER AND r.CONSTRAINT_NAME=rc.CONSTRAINT_NAME
        WHERE c.OWNER='ZJTH' AND c.CONSTRAINT_TYPE='R'
          AND a.POSITION=rc.POSITION
          AND a.TABLE_NAME IN (:1,:2,:3,:4,:5,:6,:7,:8,:9)
        ORDER BY a.TABLE_NAME, c.CONSTRAINT_NAME, a.POSITION
        """,
        *TABLES[:9],
    )
    rows = cur.fetchall()
    p(f"  ({len(rows)} declared FKs)")
    for r in rows:
        p(f"  {r[0]}.{r[1]}  ->  {r[2]}.{r[3]}   [{r[4]}]")
except Exception as e:
    p(f"  FK QUERY ERROR: {e}")

# 4. Primary keys
p("\n" + "=" * 70)
p("PRIMARY KEYS")
p("=" * 70)
for t in TABLES:
    try:
        cur.execute(
            """
            SELECT cc.COLUMN_NAME
            FROM ALL_CONSTRAINTS c
            JOIN ALL_CONS_COLUMNS cc
              ON c.OWNER=cc.OWNER AND c.CONSTRAINT_NAME=cc.CONSTRAINT_NAME
            WHERE c.OWNER='ZJTH' AND c.TABLE_NAME=:t AND c.CONSTRAINT_TYPE='P'
            ORDER BY cc.POSITION
            """,
            t=t,
        )
        pks = [r[0] for r in cur.fetchall()]
        p(f"  {t:15s} PK = ({', '.join(pks) if pks else 'NONE'})")
    except Exception as e:
        p(f"  {t}: PK ERROR {e}")

out.close()
conn.close()
print("OK — wrote /tmp/oracle_schema_output.txt")
