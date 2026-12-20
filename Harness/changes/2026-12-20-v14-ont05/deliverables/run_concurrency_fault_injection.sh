#!/usr/bin/env bash
# ONT-05 并发与故障注入复跑脚本（串行、专用隔离库；禁止 5433 / Neo4j 7687 / drop default Milvus）
set -euo pipefail

BACKEND="${BACKEND:-$(cd "$(dirname "$0")/../../../../backend" && pwd)}"
cd "$BACKEND"

export TEST_DATABASE_URL="${TEST_DATABASE_URL:-postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v14ont05}"
export TEST_NEO4J_URI="${TEST_NEO4J_URI:-bolt://localhost:7688}"
export MILVUS_TEST_DB_NAME="${MILVUS_TEST_DB_NAME:-qa_v14ont05}"
export MILVUS_URI="${MILVUS_URI:-http://127.0.0.1:19531}"

# 串行由 /tmp/qa_pytest_lock.py（flock 独占）保证；这里只提示同机其它线的 pytest。
pgrep -fl pytest >/dev/null 2>&1 && echo "[info] 检测到同机其它 pytest；将按锁串行执行" >&2 || true

NODES=(
  "app/tests/integration/test_v14_ont05_idempotency.py::test_c07_两会话同意图并发只产生一条结果且处理器仅调用一次"
  "app/tests/integration/test_v14_ont05_idempotency.py::test_c08_提交后丢响应换requestId查回原结果不重复执行"
  "app/tests/integration/test_v14_ont05_idempotency.py::test_c10_抢占后中断再禁用动作恢复时不执行且可核查"
  "app/tests/integration/test_v14_ont05_idempotency.py::test_c10_抢占后状态不可证明时冻结待核查不盲重试"
)

python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -vv -p no:randomly "${NODES[@]}"
