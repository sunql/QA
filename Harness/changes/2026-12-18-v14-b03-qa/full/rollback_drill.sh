#!/usr/bin/env bash
# B03-QA Q5 回退演练：D → C → B → A，每步新进程（等价重启）并核对有效开关。
set -euo pipefail

ROOT="/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system"
WT="$ROOT/.worktrees/v14-b03-qa-eval"
OUT="$ROOT/Harness/changes/2026-12-18-v14-b03-qa/full/rollback"
mkdir -p "$OUT"

export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:ci-postgres-only@127.0.0.1:5436/qa_metadata_test"
export DATABASE_URL="$TEST_DATABASE_URL"
export TEST_NEO4J_URI="bolt://127.0.0.1:17689"
export NEO4J_PASSWORD="ci-neo4j-only"
export MILVUS_URI="http://127.0.0.1:19531"
export MILVUS_TEST_DB_NAME="qa_test_b03_mv"
export MINIO_ENDPOINT="127.0.0.1:9003"
export MINIO_ROOT_USER="ci-minio-only"
export MINIO_ROOT_PASSWORD="ci-minio-password-only"
export WIKI_VECTOR_SYNC_ENABLED="true"
export PYTHONDONTWRITEBYTECODE="1"
export PYTHONPATH="$WT/backend"
export UV_NO_SYNC="1"

TESTS=(
  "app/tests/integration/test_b03_pg_reset.py::test_pg03_nextPrimaryKeyMatchesFullAfterApiCreate"
  "app/tests/integration/test_b03_pg_reset.py::test_pg06_lockConflictFailsBoundedWithoutPartialCleanup"
  "app/tests/integration/test_b03_wiki_vector_delete.py::test_search_guard_orphan_vector_never_leaks_snapshot_content"
  "app/tests/integration/test_b03_wiki_vector_delete.py::test_search_guard_pg_verification_failure_maps_503"
  "app/tests/integration/test_b03_wiki_vector_delete.py::test_mv01_all_missing_does_not_create_collection"
  "app/tests/integration/test_b03_wiki_vector_delete.py::test_mv02_actual_hit_chunking_and_flush_counts"
  "app/tests/integration/test_b03_wiki_vector_delete.py::test_mv05_master_switch_off_zero_calls"
  "app/tests/integration/test_b03_wiki_vector_delete.py::test_mv05_sub_switch_off_keeps_per_page_path"
  "app/tests/integration/test_b03_wiki_vector_delete.py::test_mv06_flush_timeout_reconciled_without_blind_redelete"
  "app/tests/integration/test_b03_wiki_vector_delete.py::test_mv06_middle_chunk_failure_still_200_and_audited"
  "app/tests/integration/test_b03_wiki_vector_delete.py::test_mv07_interleaved_requests_and_rebuild_not_auto_deleted"
  "app/tests/integration/test_wiki_batch_delete_api.py::test_batch_delete_removes_all_requested_pages"
  "app/tests/integration/test_wiki_batch_delete_api.py::test_batch_delete_writes_one_audit_row_per_deleted_page"
  "app/tests/integration/test_wiki_batch_delete_api.py::test_single_delete_writes_audit_row"
  "app/tests/integration/test_wiki_batch_delete_api.py::test_batch_delete_cascades_relations_and_claims"
)

run_state() {
  local name="$1" pgMode="$2" mvFlag="$3"
  local log="$OUT/${name}.log" json="$OUT/${name}.json"
  export QA_TEST_PG_RESET="$pgMode"
  export WIKI_BATCH_VECTOR_DELETE_ENABLED="$mvFlag"
  (
    cd "$WT/backend"
    ./.venv/bin/python - <<PY
import json
from app.config import getSettings
from app.tests._pg_reset import resolveResetMode
s = getSettings()
print(json.dumps({
    "state": "$name",
    "QA_TEST_PG_RESET": "$pgMode",
    "effectivePgReset": resolveResetMode(),
    "WIKI_BATCH_VECTOR_DELETE_ENABLED": "$mvFlag",
    "effectiveWikiBatchDelete": s.wikiBatchVectorDeleteEnabled,
    "effectiveWikiVectorSync": s.wikiVectorSyncEnabled,
}))
PY
  ) > "$json"
  local rc=0
  (
    cd "$WT/backend"
    ./.venv/bin/pytest -q -p no:randomly "${TESTS[@]}" \
      > "$log" 2>&1
  ) || rc=$?
  printf '%s\n' "$rc" > "$OUT/${name}.exit"
  printf '[%s] %s pg=%s mv=%s rc=%s %s\n' \
    "$(date +%H:%M:%S)" "$name" "$pgMode" "$mvFlag" "$rc" "$(tail -n 1 "$log")"
}

# 从 D 开始，依次关闭 Wiki 优化、关闭 PG 优化、同时保留原路径
run_state "D" "selective" "true"
run_state "C" "full" "true"
run_state "B" "selective" "false"
run_state "A" "full" "false"

# 未知删除只读对账（不执行删除）
(
  cd "$WT/backend"
  MILVUS_DB_NAME="$MILVUS_TEST_DB_NAME" \
    ./.venv/bin/python scripts/audit_wiki_vector_orphans.py --json
) > "$OUT/orphan-audit.json" 2> "$OUT/orphan-audit.err"
echo "rollback drill complete -> $OUT"
