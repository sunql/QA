#!/usr/bin/env python3
"""Q4-B08 只读矩阵预检探针（不启动任何服务、不执行任何测试）。

复用 scripts/ci/b03_experiment_guard.py 与 scripts/ci/int08_group_runner.py
（resolveGroupMatrix 是 runner 的真实前置闸），逐场景记录「拒绝原因 + 退出码」。

只读：不连库、不建库、不删数据、不起容器、不跑 pytest。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO / "scripts" / "ci"))

import os  # noqa: E402

# ⚠️ 凭据一律从环境变量读取（2026-12-31：原实现硬编码了本地 dev 明文口令，已移除）。
# 用法：export Q4B08_PG_USER=qa_user Q4B08_PG_PASSWORD='<口令>'
# 未设置时用占位符 ⇒ 连接会失败，但本探针是**只读预检**（不连库），不影响判定结果。
_PG_USER = os.environ.get("Q4B08_PG_USER", "qa_user")
_PG_PASSWORD = os.environ.get("Q4B08_PG_PASSWORD", "<从环境变量 Q4B08_PG_PASSWORD 注入>")
_PG_DSN = f"postgresql+asyncpg://{_PG_USER}:{_PG_PASSWORD}"


import b03_experiment_guard as guard  # noqa: E402
from int08_group_runner import resolveGroupMatrix  # noqa: E402
from int08_group_matrix import GROUP_ORDER  # noqa: E402

LOCAL_PG = {
    g: f"{_PG_DSN}@localhost:5434/qa_metadata_test_q4b08_{g.lower()}"
    for g in GROUP_ORDER
}
SYNTHETIC = {
    "A": (5437, 19601, 17688),
    "B": (5438, 19602, 17689),
    "C": (5439, 19603, 17690),
    "D": (5440, 19604, 17691),
}
SWITCH = {"A": ("full", "false"), "B": ("selective", "false"),
          "C": ("full", "true"), "D": ("selective", "true")}


def env_for(group, pg_url, milvus_port, neo4j_port, milvus_db,
            pg_mode=None, wiki_batch=None, extra=None):
    mode, batch = SWITCH[group]
    env = {
        "TEST_DATABASE_URL": pg_url,
        "MILVUS_URI": f"http://127.0.0.1:{milvus_port}",
        "MILVUS_TEST_DB_NAME": milvus_db,
        "TEST_NEO4J_URI": f"bolt://127.0.0.1:{neo4j_port}",
        "QA_TEST_PG_RESET": pg_mode or mode,
        "WIKI_BATCH_VECTOR_DELETE_ENABLED": wiki_batch or batch,
        "WIKI_VECTOR_SYNC_ENABLED": "true",
    }
    if extra:
        env.update(extra)
    return env


def scenario(name, note, envs, duplicate=None):
    try:
        resolved = resolveGroupMatrix(envs)          # runner 真实前置闸
        snapshots = [resolved[g] for g in GROUP_ORDER]
        if duplicate:
            snapshots = snapshots + [resolved[duplicate]]
        report = guard.validateMatrix(snapshots)
    except Exception as exc:                        # noqa: BLE001 —— 守卫/编排器统一 ValueError
        return {"scenario": name, "note": note, "verdict": "REJECT", "exit": 2,
                "message": str(exc)}
    return {
        "scenario": name, "note": note, "verdict": "ACCEPT", "exit": 0,
        "environmentIds": report["environmentIds"],
        "runtimeFingerprint": report["runtimeFingerprint"],
        "imageDigest": report["imageDigest"],
        "isolation": report["isolation"],
    }


def one_group(name, note, group, env):
    try:
        snap = guard.resolveGroupEnv(group, env)
    except guard.ExperimentGuardError as exc:
        return {"scenario": name, "note": note, "verdict": "REJECT", "exit": 2,
                "message": str(exc)}
    return {"scenario": name, "note": note, "verdict": "ACCEPT", "exit": 0,
            "environmentId": snap.environmentId,
            "pgIdentity": snap.pgIdentity, "pgService": snap.pgService,
            "milvusIdentity": snap.milvusIdentity, "milvusService": snap.milvusService,
            "neo4jIdentity": snap.neo4jIdentity}


def main() -> int:
    allow19530 = {"B03_ALLOWED_MILVUS_PORTS": "19530"}
    local = {g: env_for(g, LOCAL_PG[g], 19530, 7688, f"qa_v152_r20_{g.lower()}",
                         extra=allow19530)
             for g in GROUP_ORDER}
    results = [
        scenario("S1-local-shared-instance",
                 "本机真实资源：四组共用 PG 5434 / Milvus 19530 / Neo4j 7688（4 库名 + 4 逻辑库）",
                 local),
        scenario("S2-missing-group", "只给 A/B/C 三组（缺 D）",
                 {g: local[g] for g in ("A", "B", "C")}),
        scenario("S3-duplicate-group", "A/B/C/D + 额外重复 A（validateMatrix 重复组）",
                 local, duplicate="A"),
        scenario("S4-synthetic-isolated",
                 "R20 isolated-synthetic 快照集（5437-5440 / 19601-19604 / 17688-17691）",
                 {g: env_for(g,
                             f"{_PG_DSN}@127.0.0.1:{p[0]}/qa_metadata_test_q4b08_{g.lower()}",
                             p[1], p[2], f"qa_v152_r20_{g.lower()}",
                             extra={"B03_ALLOWED_MILVUS_PORTS": "19601,19602,19603,19604"})
                  for g, p in SYNTHETIC.items()}),
    ]
    bad = dict(local)
    bad["A"] = env_for("A", LOCAL_PG["A"], 19530, 7688, "qa_v152_r20_a", pg_mode="selective")
    results.append(scenario("S5-switch-mismatch", "A 组 QA_TEST_PG_RESET=selective（应 full）", bad))

    # 单组解析：本包 .env 口径
    results.append(one_group(
        "S6-single-group-envfile",
        "本包 backend/.env 口径解析 A 组（TEST_DATABASE_URL 缺失 / TEST_NEO4J_URI 未设）",
        "A", {"QA_TEST_PG_RESET": "full", "WIKI_BATCH_VECTOR_DELETE_ENABLED": "false",
              "WIKI_VECTOR_SYNC_ENABLED": "true"}))
    results.append(one_group(
        "S7-single-group-bad-dbname",
        "TEST_DATABASE_URL 指向库 q4b08（不匹配 qa_metadata_test* 守卫口径）",
        "A", {"TEST_DATABASE_URL": f"{_PG_DSN}@localhost:5434/q4b08",
              "MILVUS_URI": "http://localhost:19530", "MILVUS_TEST_DB_NAME": "q4b08",
              "TEST_NEO4J_URI": "bolt://localhost:7688",
              "QA_TEST_PG_RESET": "full", "WIKI_BATCH_VECTOR_DELETE_ENABLED": "false",
              "WIKI_VECTOR_SYNC_ENABLED": "true", "B03_ALLOWED_MILVUS_PORTS": "19530"}))
    results.append(one_group(
        "S8-single-group-milvus-19530-nocilist",
        "Milvus 19530 且未设 B03_ALLOWED_MILVUS_PORTS / CI=true",
        "A", {"TEST_DATABASE_URL": f"{_PG_DSN}@localhost:5434/qa_metadata_test_q4b08_a",
              "MILVUS_URI": "http://localhost:19530", "MILVUS_TEST_DB_NAME": "q4b08",
              "TEST_NEO4J_URI": "bolt://localhost:7688",
              "QA_TEST_PG_RESET": "full", "WIKI_BATCH_VECTOR_DELETE_ENABLED": "false",
              "WIKI_VECTOR_SYNC_ENABLED": "true"}))

    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
