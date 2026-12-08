"""查询采购收货 4 张表的列结构，补充本体建模依据。

表：
  YPRECEIPT   到货单表
  YPRECEIPTD  到货明细表
  PRECEIPT    收货单表
  PRECEIPTD   收货单明细表
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from scripts.oracle_conn import openOracleConnByName


def _connect():
    """连接参数**从 data_source 行取**（含解密后的口令）。

    刻意不再硬编码账号、也不从 env 读口令：口令在库里是 Fernet 密文，解密即当前
    生效值 ⇒ 账号轮换后自动跟上；写死账号 + 手工 export 旧口令 = 用错口令连生产库
    ⇒ 连续失败登录锁死账号（2026-12-08 事故形态）。
    """
    return openOracleConnByName()

TABLES = ["YPRECEIPT", "YPRECEIPTD", "PRECEIPT", "PRECEIPTD"]

conn = _connect()
cur = conn.cursor()

out = open("/tmp/receipt_schema.txt", "w", encoding="utf-8")
for t in TABLES:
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
    print(f"\n### {t}  ({len(rows)} columns)", file=out)
    print("-" * 60, file=out)
    for cn, dt, dl, nl in rows:
        print(f"  {cn:28s} {dt:18s} ({dl:>5}) {'NULL' if nl=='Y' else 'NOT NULL'}", file=out)
    # 行数
    cur.execute(f"SELECT COUNT(*) FROM ZJTH.{t}")
    n = cur.fetchone()[0]
    print(f"  >>> rows: {n:,}", file=out)

out.close()
conn.close()
print("OK -> /tmp/receipt_schema.txt")
