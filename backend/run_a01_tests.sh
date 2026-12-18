#!/usr/bin/env bash
# A01 · V1.4 本地跑测入口（串行 + 隔离环境变量）。
#
# 用法（在 backend/ 下）：
#   ./run_a01_tests.sh app/tests/unit/test_v14_a01_entry_consumption.py
#   ./run_a01_tests.sh -k "v14_a01" app/tests
#
# 隔离纪律：
#   - 测试库 qa_metadata_test_v14a01（**专属可销毁**），端口 5434（测试库 SSOT）；
#   - Neo4j 独立实例 7688（生产是 7687 ⇒ 绝不可混）；
#   - Milvus 独立库 qa_v14a01（共享实例，库名隔离）；本包**不写向量**；
#   - 同机串行（fcntl 锁），避免与其它线抢同一个库。
set -euo pipefail

export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v14a01"
export DATABASE_URL="$TEST_DATABASE_URL"
export TEST_NEO4J_URI="bolt://localhost:7688"
export NEO4J_USER=neo4j
export NEO4J_PASSWORD=qa_neo4j_dev_2026
export MILVUS_TEST_DB_NAME=qa_v14a01
# worktree 无 .env ⇒ 补一个**测试用** SECRET_KEY（不用于任何生产路径）。
export SECRET_KEY="${SECRET_KEY:-v14a01-local-only-not-a-production-secret}"

exec python3 /tmp/qa_pytest_lock.py uv run pytest -p no:randomly "$@"
