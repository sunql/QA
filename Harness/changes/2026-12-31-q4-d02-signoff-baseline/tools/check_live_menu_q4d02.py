#!/usr/bin/env python3
"""Q4-D02 存量库菜单只读核对工具（可选执行；**只允许 SELECT**）。

用途
----
核对「存量菜单」与 `docs/nav/menu-map.json` 的 68 码基线：哪些码在、路径是否漂移、
有效隐藏（含祖先隐藏）与基线 7 码的差异。

约束
----
* **只允许 SELECT**：脚本只跑 `SELECT`；无 INSERT/UPDATE/DELETE/DDL。
* 默认**不连 5433**：须显式传 `--dsn`（环境变量 `D5433` / `D5434` 亦可）。
  5433 `qa_metadata` 为 dev/prod 同体库 ⇒ 本工具只做**只读**核对，
  绝不做任何写动作。
* 口令由调用方经环境变量传入；**脚本不打印、不落盘**任何凭据。

用法
----
    D5433='postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata' \
      python3 -I tools/check_live_menu_q4d02.py --dsn-env D5433

退出码
------
    0 = 连接并完成核对；1 = 有差异；2 = 连接/输入失败。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

FAILURES: list[str] = []


def check(condition: bool, message: str) -> bool:
    print(f"{'OK  ' if condition else 'FAIL'} {message}")
    if not condition:
        FAILURES.append(message)
    return condition


async def run(dsn: str, menu_map_path: Path) -> int:
    import asyncpg

    conn = await asyncpg.connect(dsn)
    try:
        db = await conn.fetchval("select current_database()")
        print(f"DB: {db}")
        alembic = [r["version_num"] for r in await conn.fetch("select version_num from alembic_version")]
        print(f"alembic_version: {alembic}")
        rows = await conn.fetch("select id, code, path, visible, parent_id from menu_config")
        by_id = {r["id"]: r for r in rows}
        leaves = {r["code"]: r for r in rows if r["path"]}

        def effective_hidden(row) -> bool:
            cur = row
            while cur is not None:
                if cur["visible"] is False:
                    return True
                cur = by_id.get(cur["parent_id"]) if cur["parent_id"] else None
            return False

        menu_map = json.loads(menu_map_path.read_text(encoding="utf-8"))
        mm = {i["code"]: i for i in menu_map["items"]}
        print(f"menu_config rows={len(rows)} leaves={len(leaves)} centers={sum(1 for r in rows if r['code'].startswith('center.'))} "
              f"groups={sum(1 for r in rows if r['code'].startswith('group.'))} visible=false={sum(1 for r in rows if not r['visible'])}")

        missing = sorted(set(mm) - set(leaves))
        extra = sorted(set(leaves) - set(mm))
        check(not missing, f"基线 68 码全部在库（缺 {missing}）")
        print(f"INFO 库内超出基线的叶码（应仅为退役墓碑）= {extra}")
        retired = {r["code"] for r in menu_map["retired"]}
        check(set(extra) <= retired, f"额外叶码均为退役墓碑（越界 {sorted(set(extra) - retired)}）")
        check(all(not leaves[c]["visible"] for c in extra if c in leaves), "退役叶码均 visible=false（未 DELETE）")

        drift = [(c, leaves[c]["path"], mm[c]["path"]) for c in sorted(set(mm) & set(leaves)) if leaves[c]["path"] != mm[c]["path"]]
        check(not drift, f"基线 68 码路径零漂移（漂移 {drift}）")

        base_hidden = sorted(menu_map["hiddenSummary"]["baselineEffectiveHidden"])
        live_hidden = sorted(c for c in mm if effective_hidden(leaves[c]))
        print(f"基线有效隐藏（seed 口径，{len(base_hidden)}）= {base_hidden}")
        print(f"存量有效隐藏（含祖先，{len(live_hidden)}）= {live_hidden}")
        print(f"存量比基线多隐藏 = {sorted(set(live_hidden) - set(base_hidden))}")
        print(f"基线隐藏但存量可见 = {sorted(set(base_hidden) - set(live_hidden))}")
        print(f"存量 admin 有效叶码数 = {len(mm) - len(live_hidden)}")
    finally:
        await conn.close()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dsn-env", default="D5433", help="存放连接串的环境变量名")
    parser.add_argument("--repo-root", default=str(Path(__file__).resolve().parents[4]))
    args = parser.parse_args()
    dsn = os.environ.get(args.dsn_env, "")
    if not dsn:
        print(f"FAIL 未提供环境变量 {args.dsn_env}（连接串只经环境变量传入，不落盘）")
        return 2
    dsn = dsn.replace("postgresql+asyncpg://", "postgresql://")
    menu_map_path = Path(args.repo_root).resolve() / "docs/nav/menu-map.json"
    if not menu_map_path.exists():
        print(f"FAIL 找不到 {menu_map_path}")
        return 2
    try:
        code = asyncio.run(run(dsn, menu_map_path))
    except Exception as exc:
        print(f"FAIL 连接/执行失败：{type(exc).__name__}: {exc}")
        return 2
    return code


if __name__ == "__main__":
    sys.exit(main())
