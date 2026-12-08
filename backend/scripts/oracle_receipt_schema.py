"""查询采购收货 4 张表的列结构，补充本体建模依据。

表：
  YPRECEIPT   到货单表
  YPRECEIPTD  到货明细表
  PRECEIPT    收货单表
  PRECEIPTD   收货单明细表
"""
import asyncio
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from scripts.oracle_conn import openOracleConn

#: 数据源名（默认按名字查，避免「id=1 未必是那条 Oracle 行」）。用 --datasource-id 覆盖。
DEFAULT_DATASOURCE_NAME = "THBI Oracle"


def _datasourceIdFromArgs() -> int:
    """--datasource-id 覆盖；否则按**名字**查（0 条/多条都报错，不猜）。"""
    if "--datasource-id" in sys.argv:
        idx = sys.argv.index("--datasource-id")
        if idx + 1 >= len(sys.argv):
            sys.exit("--datasource-id 需要一个值")
        try:
            return int(sys.argv[idx + 1])
        except ValueError:
            sys.exit(f"--datasource-id 必须是整数，收到 {sys.argv[idx + 1]!r}")
    return _datasourceIdByName(DEFAULT_DATASOURCE_NAME)


def _datasourceIdByName(name: str) -> int:
    from sqlalchemy import select

    from app.domain.models import DataSource
    from app.infrastructure.database import getSessionFactory

    async def _query() -> list[int]:
        factory = getSessionFactory()
        try:
            async with factory() as session:
                rows = (
                    await session.execute(
                        select(DataSource.id).where(DataSource.name == name)
                    )
                ).scalars().all()
                return list(rows)
        finally:
            from app.infrastructure.database import disposeEngine
            await disposeEngine()

    ids = asyncio.run(_query())
    if not ids:
        sys.exit(f"找不到名为 {name!r} 的数据源（用 --datasource-id 显式指定）")
    if len(ids) > 1:
        sys.exit(f"名为 {name!r} 的数据源有 {len(ids)} 条：{ids}；用 --datasource-id 指定")
    return ids[0]


def _connect():
    """连接参数**从 data_source 行取**（含解密后的口令）。

    刻意不再硬编码账号、也不从 env 读口令：口令在库里是 Fernet 密文，解密即当前
    生效值 ⇒ 账号轮换后自动跟上；写死账号 + 手工 export 旧口令 = 用错口令连生产库
    ⇒ 连续失败登录锁死账号（2026-12-08 事故形态）。
    """
    return asyncio.run(openOracleConn(_datasourceIdFromArgs()))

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
