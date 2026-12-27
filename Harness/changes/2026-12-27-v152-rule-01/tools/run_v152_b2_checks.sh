#!/usr/bin/env bash
# V1.5.2 B2 · RULE-01 定向复跑脚本（隔离 PG；同机 pytest 串行锁）。
#
# 用法：
#   bash Harness/changes/2026-12-27-v152-rule-01/tools/run_v152_b2_checks.sh
# 前置：
#   - 专用测试库 qa_metadata_test_v152_b2 已建/可重建（绝不碰 5433 qa_metadata）
#   - TEST_DATABASE_URL 显式导出（见下）；TEST_NEO4J_URI 指向隔离 7688
set -euo pipefail

WORKTREE="$(cd "$(dirname "$0")/../../../.." && pwd)"
cd "$WORKTREE/backend"

export TEST_NEO4J_URI="${TEST_NEO4J_URI:-bolt://localhost:7688}"
export TEST_DATABASE_URL="${TEST_DATABASE_URL:-postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v152_b2}"
export MILVUS_TEST_DB_NAME="${MILVUS_TEST_DB_NAME:-qa_v152_b2}"

PY="${PY:-.venv/bin/python}"
LOCK="${LOCK:-/tmp/qa_pytest_lock.py}"

runSuite() {
  local label="$1"
  shift
  echo "=== ${label} ==="
  python3 "$LOCK" "$PY" -m pytest -q -p no:randomly "$@"
  echo "EXIT[$label]=$?"
}

runSuite unit-rule01 app/tests/unit/test_v15_rule_01_decision_table.py
runSuite integ-rule01-legacy app/tests/integration/test_v15_rule_01_rule_lifecycle.py
runSuite integ-rule01-ai-review app/tests/integration/test_v152_rule_01_ai_review.py
runSuite route-auth-guard app/tests/integration/test_governance_write_route_auth.py app/tests/integration/test_route_auth_guard.py
