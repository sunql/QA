"""查询关键表.md 中未建模的表，确认实际表名并导出列结构。

候选表（来自 关键表.md）：
  PREQUISD    采购需求明细
  PREQUISO    采购请求头（与采购请求关联）
  PPRICFICH   供应商价格（记录）
  PPRICLIST   供应商价格明细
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

conn = _connect()
cur = conn.cursor()

# 1) 先模糊查找可能的表名，确认实际存在
cur.execute(
    """
    SELECT TABLE_NAME FROM ALL_TABLES
    WHERE OWNER='ZJTH'
      AND (TABLE_NAME LIKE 'PREQUIS%'
        OR TABLE_NAME LIKE 'PORDER%'
        OR TABLE_NAME LIKE 'PPRIC%'
        OR TABLE_NAME LIKE 'PORDERH%'
        OR TABLE_NAME LIKE 'PINVOICE%')
    ORDER BY TABLE_NAME
    """
)
found = [r[0] for r in cur.fetchall()]
print("=== matched tables ===")
for t in found:
    print(" ", t)

# 2) 导出候选表的列结构 + 行数
CANDIDATES = ["PREQUISD", "PREQUISO", "PPRICFICH", "PPRICLIST"]
out = open("/tmp/keytable_schema.txt", "w", encoding="utf-8")
for t in CANDIDATES:
    cur.execute(
        """
        SELECT COLUMN_NAME, DATA_TYPE, DATA_LENGTH, NULLABLE
        FROM ALL_TAB_COLUMNS
        WHERE OWNER='ZJTH' AND TABLE_NAME=:t
        ORDER BY COLUMN_ID
        """,
        t=t,
    )
    rows = cur.fetchall()
    if not rows:
        print(f"\n### {t}  (NOT FOUND)", file=out)
        continue
    print(f"\n### {t}  ({len(rows)} columns)", file=out)
    print("-" * 60, file=out)
    for cn, dt, dl, nl in rows:
        print(f"  {cn:28s} {dt:18s} ({dl:>5}) {'NULL' if nl=='Y' else 'NOT NULL'}", file=out)
    try:
        cur.execute(f"SELECT COUNT(*) FROM ZJTH.{t}")
        n = cur.fetchone()[0]
        print(f"  >>> rows: {n:,}", file=out)
    except Exception as e:
        print(f"  >>> count error: {e}", file=out)

out.close()
conn.close()
print("OK -> /tmp/keytable_schema.txt")
