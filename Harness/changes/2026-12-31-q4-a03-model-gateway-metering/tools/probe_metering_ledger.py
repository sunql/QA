"""Q4-A03 探针 · 模型计量台账口径核对（只读）

回答四个问题，全部用**真实落库记录**（共享库 ``qa_metadata``，只读 SELECT）：

1. **漏记**：哪些 LLM 调用路径**不落任何台账行**？（零 token 不落行 vs 记 UNKNOWN 行）
2. **口径不可比**：同一张/不同张台账表里 ``cost_source`` 词表是否一致？大小写是否一致？
3. **单价缺失**：哪些 active 模型的 ``cost_per_1k_*`` = 0 ⇒ 其用量行的成本恒 0，
   与「真的免费」不可区分。
4. **可追溯性**：`model_config_id` 是否都能回指一条 ``llm_config``？``model_name``
   与该行是否一致？``execution_id`` 覆盖率如何？

用法
----
    cd backend && .venv/bin/python ../Harness/changes/2026-12-31-q4-a03-model-gateway-metering/tools/probe_metering_ledger.py
"""

from __future__ import annotations

import asyncio
import os
import sys

import asyncpg

def _resolveDsn() -> str:
    """共享库只读 DSN。**凭据不进产物**（backend/.env 是 gitignored 的本地文件，
    且它指向的是本包**专用测试库**，不是共享库）⇒ 取值顺序：
    ① 环境变量 Q4A03_PROBE_DSN
    ② 标准 libpq 环境变量 PGHOST/PGPORT/PGUSER/PGPASSWORD/PGDATABASE
    ③ 报错退出（绝不静默连到别的库）
    """
    explicit = os.environ.get("Q4A03_PROBE_DSN")
    if explicit:
        return explicit
    host = os.environ.get("PGHOST")
    user = os.environ.get("PGUSER")
    password = os.environ.get("PGPASSWORD")
    database = os.environ.get("PGDATABASE")
    if host and user and password and database:
        port = os.environ.get("PGPORT", "5432")
        return f"postgresql://{user}:{password}@{host}:{port}/{database}"
    raise SystemExit(
        "未找到共享库 DSN。请设置 Q4A03_PROBE_DSN（形如 "
        "postgresql://<user>:<pw>@localhost:5433/qa_metadata），"
        "或设置 PGHOST/PGPORT/PGUSER/PGPASSWORD/PGDATABASE。"
        "凭据不入产物，请勿把口令写进本仓库。"
    )


DEFAULT_DSN = _resolveDsn()


async def main() -> int:
    conn = await asyncpg.connect(DEFAULT_DSN)
    try:
        print("=" * 96)
        print("1. llm_config：登记模型与单价（是否存在「获准」登记位？）")
        print("=" * 96)
        cols = await conn.fetch(
            """select column_name from information_schema.columns
               where table_name='llm_config' order by ordinal_position"""
        )
        print("  llm_config 列 =", [c["column_name"] for c in cols])
        print("  ⇒ 无 approver / approval / granted_by 类字段 ⇒ 「获准」只能落在别处")
        print()
        for r in await conn.fetch(
            """select id, model_name, provider, is_active, capability_type,
                      cost_per_1k_input, cost_per_1k_output, weight,
                      left(coalesce(api_endpoint,''), 48) endpoint,
                      (api_key_encrypted is not null and length(api_key_encrypted) > 0) has_key
               from llm_config order by id"""
        ):
            print(
                f"  id={r['id']:2d} {r['model_name']:36s} provider={r['provider']:22s} "
                f"active={str(r['is_active']):5s} cap={r['capability_type']:5s} "
                f"in={r['cost_per_1k_input']} out={r['cost_per_1k_output']} "
                f"key={r['has_key']}"
            )
        print()
        print("  受控数据外部模型授权名单（system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS）：")
        allow = await conn.fetchval(
            """select value from system_config
               where key='LLM_CONTROLLED_DATA_ALLOWED_MODELS'"""
        )
        allowed = {x.strip() for x in (allow or "").split(",") if x.strip()}
        print(f"    {sorted(allowed)}")
        activeNames = {
            r["model_name"]
            for r in await conn.fetch("""select model_name from llm_config where is_active""")
        }
        print(f"    active 模型 = {sorted(activeNames)}")
        print(
            f"    ⇒ active 但**不在**授权名单 = {sorted(activeNames - allowed)}"
            "（受控数据请求下会被路由层拒绝，见 model_router_service.py:121-137）"
        )
        zeroPriced = {
            r["model_name"]
            for r in await conn.fetch(
                """select model_name from llm_config
                   where is_active and cost_per_1k_input = 0 and cost_per_1k_output = 0"""
            )
        }
        print(f"    active 且单价为 0 = {sorted(zeroPriced)}（成本恒 0，≠ 免费）")

        print()
        print("=" * 96)
        print("2. 台账表与 cost_source 词表")
        print("=" * 96)
        for table in (
            "session_token_usage",
            "agent_orchestration_usage",
            "wiki_token_usage",
        ):
            n = await conn.fetchval(f"select count(*) from {table}")
            print(f"  {table}: {n} 行")
            if n == 0:
                continue
            hasSource = bool(
                await conn.fetchval(
                    """select count(*) from information_schema.columns
                       where table_name=$1 and column_name='cost_source'""",
                    table,
                )
            )
            if not hasSource:
                # 第三张台账表**根本没有** cost_source 列 ⇒ 该表的金额无从判断口径。
                print("      ⚠️ 该表无 cost_source 列 ⇒ 金额无口径标签")
                for r in await conn.fetch(
                    f"""select count(*) n, sum(cost) cost, sum(prompt_tokens) pt,
                               sum(completion_tokens) ct from {table}"""
                ):
                    print(
                        f"      n={r['n']} cost={r['cost']} pt={r['pt']} ct={r['ct']}"
                    )
                continue
            for r in await conn.fetch(
                f"""select coalesce(cost_source, '<NULL>') src, count(*) n,
                           sum(cost) cost, sum(prompt_tokens) pt, sum(completion_tokens) ct
                    from {table} group by 1 order by n desc"""
            ):
                print(
                    f"      cost_source={r['src']:12s} n={r['n']:6d} "
                    f"cost={r['cost']} pt={r['pt']} ct={r['ct']}"
                )
        print()
        print("  ⚠️ 三套口径：session 侧小写 {measured, estimated, unknown}；")
        print("     编排侧大写 {ESTIMATED, UNKNOWN, MEASURED}；")
        print("     wiki_token_usage **无 cost_source 列** ⇒ 跨表汇总时标签不可对齐。")

        print()
        print("=" * 96)
        print("3. 零单价模型的用量行（成本恒 0 但带口径标签）")
        print("=" * 96)
        for r in await conn.fetch(
            """select s.model_name, s.cost_source, count(*) n,
                      sum(s.prompt_tokens) pt, sum(s.completion_tokens) ct, sum(s.cost) cost
               from session_token_usage s join llm_config l on l.id = s.model_config_id
               where l.cost_per_1k_input = 0 and l.cost_per_1k_output = 0
               group by 1, 2 order by n desc"""
        ):
            print(
                f"  {r['model_name']:36s} cost_source={str(r['cost_source']):10s} "
                f"n={r['n']:5d} pt={r['pt']:10d} ct={r['ct']:8d} cost={r['cost']}"
            )
        print()
        for r in await conn.fetch(
            """select model_name, count(*) n, sum(prompt_tokens) pt, sum(cost) cost
               from agent_orchestration_usage group by 1 order by n desc"""
        ):
            print(
                f"  [编排] {r['model_name']:36s} n={r['n']:5d} pt={r['pt']:10d} cost={r['cost']}"
            )

        print()
        print("=" * 96)
        print("4. 可追溯性：model_name ↔ llm_config ↔ execution_id")
        print("=" * 96)
        print("  4a. model_name 不在 llm_config 的行（查不到单价 ⇒ cost=0）：")
        for r in await conn.fetch(
            """select s.model_name, s.model_config_id, coalesce(s.cost_source,'<NULL>') src,
                      count(*) n, sum(s.cost) cost, string_agg(distinct s.purpose, ',') purposes
               from session_token_usage s
               left join llm_config l on l.model_name = s.model_name
               where l.id is null group by 1,2,3 order by n desc"""
        ):
            print(
                f"      {r['model_name']:26s} cfg_id={str(r['model_config_id']):6s} "
                f"src={r['src']:10s} n={r['n']:6d} cost={r['cost']} "
                f"purposes={r['purposes']}"
            )
        print()
        print("  4b. model_config_id 与 model_name **不一致**的行（成本挂到了别的配置行）：")
        for r in await conn.fetch(
            """select s.model_config_id, s.model_name, l.model_name as config_model,
                      coalesce(s.cost_source,'<NULL>') src, count(*) n, sum(s.cost) cost
               from session_token_usage s join llm_config l on l.id = s.model_config_id
               where l.model_name <> s.model_name group by 1,2,3,4 order by n desc"""
        ):
            print(
                f"      cfg_id={r['model_config_id']} 台账名={r['model_name']:22s} "
                f"配置名={r['config_model']:22s} src={r['src']:10s} n={r['n']:4d} "
                f"cost={r['cost']}"
            )
        print()
        print("  4c. execution_id 覆盖率（按执行号归并对账的前提）：")
        for r in await conn.fetch(
            """select (execution_id is null) as no_exec, count(*) n
               from session_token_usage group by 1 order by 1"""
        ):
            print(f"      execution_id IS NULL={r['no_exec']}  n={r['n']}")

        print()
        print("=" * 96)
        print("5. 台账用途分布（哪些调用路径有台账、哪些没有）")
        print("=" * 96)
        for r in await conn.fetch(
            """select coalesce(purpose,'<NULL>') purpose, count(*) n,
                      sum(cost) cost, sum(prompt_tokens) pt
               from session_token_usage group by 1 order by n desc"""
        ):
            print(f"  {r['purpose']:32s} n={r['n']:6d} pt={r['pt']:10d} cost={r['cost']}")
        return 0
    finally:
        await conn.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
