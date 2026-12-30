#!/usr/bin/env bash
# B01 · 业务对象发布与责任信息回归（V1.0 收口）本地跑测入口。
#
# 隔离纪律：
#   - 测试库 qa_metadata_test_b01（**专属可销毁**），端口 5434（测试库 SSOT）；
#     绝不写 5433（dev/prod 同体库），也不复用他人专用库
#     （qa_metadata_test_ui06 / dev12 / dev1820）。
#   - Neo4j 独立实例 7688（生产是 7687 ⇒ 绝不可混）；本包不写图谱。
#   - Milvus 独立库 qa_v14b01（共享实例，库名隔离）；本包不写向量。
#   - 同机串行（fcntl 锁），避免与其它线抢同一个库。
set -euo pipefail

export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_b01"
export DATABASE_URL="$TEST_DATABASE_URL"
export TEST_NEO4J_URI="bolt://localhost:7688"
export NEO4J_USER=neo4j
export NEO4J_PASSWORD=qa_neo4j_dev_2026
export MILVUS_TEST_DB_NAME=qa_v14b01
# worktree 无 .env ⇒ 补一个**测试用** SECRET_KEY（不用于任何生产路径）。
export SECRET_KEY="${SECRET_KEY:-b01-local-only-not-a-production-secret}"

exec python3 "$HOME/.qa-tools/qa_pytest_lock.py" .venv/bin/python -m pytest -p no:randomly "$@"
