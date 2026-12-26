#!/usr/bin/env bash
# V1.5.2 INT-02 · 复跑脚本（隔离库；同机串行锁）。
# 用法：TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_c1' \
#   bash Harness/changes/2026-12-27-v152-int-02/tools/run_v152_int02_checks.sh <worktree-root>
set -euo pipefail
ROOT="${1:?worktree root}"
: "${TEST_DATABASE_URL:?必须显式给出 TEST_DATABASE_URL（隔离测试库 qa_metadata_test*；禁止 5433）}"
cd "$ROOT/backend"
export APP_ENV=test
export TEST_NEO4J_URI="${TEST_NEO4J_URI:-bolt://localhost:7688}"
export MILVUS_TEST_DB_NAME="${MILVUS_TEST_DB_NAME:-qa_v152_c1}"
export MILVUS_URI="${MILVUS_URI:-http://localhost:19530}"
export WIKI_VECTOR_SYNC_ENABLED=0
export V152_C1_EVIDENCE_DIR="$ROOT/Harness/changes/2026-12-27-v152-int-02"

python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v15_int02_draft.py \
  app/tests/integration/test_v152_int02_semantic_draft.py \
  app/tests/integration/test_v152_int02_projection.py \
  app/tests/unit/test_v15_int02_draft.py \
  app/tests/integration/test_p0_02_v13_real_milvus.py
