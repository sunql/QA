#!/usr/bin/env bash
# B03-QA 本地四分片诊断运行器（不改 ci.yml；按 ci.yml 原清单/排序/分片/超时/采集格式）。
#
# 用法：run_full_shard.sh <round> <group> [shard...]
#   group: A(full/false) B(selective/false) C(full/true) D(selective/true)
# 环境：每个 shard 使用独立 PG 库、独立 Neo4j、独立 MinIO、独立 Milvus 逻辑库。
set -euo pipefail

if [[ $# -lt 2 ]]; then
  echo "usage: $0 <round> <group> [shard...]" >&2
  exit 2
fi

ROUND="$1"
GROUP="$2"
shift 2
SHARDS=("$@")
if [[ ${#SHARDS[@]} -eq 0 ]]; then
  SHARDS=(0 1 2 3)
fi

ROOT="/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system"
WT="$ROOT/.worktrees/v14-b03-qa-eval"
QA="${B03_QA_DIR:-$ROOT/Harness/changes/2026-12-18-v14-b03-qa/full}"
CANDIDATE="$(cat "$QA/manifest/candidate_sha.txt")"

case "$GROUP" in
  A) PG_MODE="full"; MV_FLAG="false" ;;
  B) PG_MODE="selective"; MV_FLAG="false" ;;
  C) PG_MODE="full"; MV_FLAG="true" ;;
  D) PG_MODE="selective"; MV_FLAG="true" ;;
  *) echo "unknown group: $GROUP" >&2; exit 2 ;;
esac

RUN_ID="local-r${ROUND}-${GROUP}"
BASE_OUT="$QA/runs/${CANDIDATE}/${RUN_ID}/1"
mkdir -p "$BASE_OUT"

run_shard() {
  local shard="$1"
  local out="$BASE_OUT/${shard}"
  local t0 t1 rc
  mkdir -p "$out"
  cp "$QA/manifest/shards/shard_${shard}/files.txt" "$out/files.txt"
  cp "$QA/manifest/shards/shard_${shard}/files.nul" "$out/files.nul"
  mapfile -d '' -t shard_files < "$out/files.nul"

  export GITHUB_SHA="$CANDIDATE"
  export GITHUB_RUN_ID="$RUN_ID"
  export GITHUB_RUN_ATTEMPT="1"
  export QA_SHARD_INDEX="$shard"
  export QA_PHASE_LOG="$out/phases.jsonl"
  export QA_OPS_LOG="$out/operations.jsonl"
  export QA_SESSION_LOG="$out/session.json"
  export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:ci-postgres-only@127.0.0.1:$((5437 + shard))/qa_metadata_test"
  export DATABASE_URL="$TEST_DATABASE_URL"
  export TEST_NEO4J_URI="bolt://127.0.0.1:$((17688 + shard))"
  export NEO4J_PASSWORD="ci-neo4j-only"
  export MILVUS_URI="http://127.0.0.1:19531"
  export MILVUS_TEST_DB_NAME="qa_test_b03_s${shard}"
  export MINIO_ENDPOINT="127.0.0.1:$((9002 + shard))"
  export MINIO_ROOT_USER="ci-minio-only"
  export MINIO_ROOT_PASSWORD="ci-minio-password-only"
  export WIKI_VECTOR_SYNC_ENABLED="true"
  export QA_TEST_PG_RESET="$PG_MODE"
  export WIKI_BATCH_VECTOR_DELETE_ENABLED="$MV_FLAG"
  export PYTHONDONTWRITEBYTECODE="1"
  export PYTHONPATH="$WT/backend"
  export UV_NO_SYNC="1"

  t0="$(python3 -c 'import time; print(time.time())')"
  rc=0
  (
    cd "$WT/backend"
    ./.venv/bin/pytest "${shard_files[@]}" -q -p no:randomly -p ci_phase_times \
      --durations=50 --durations-min=1 --junitxml="$out/results.xml" \
      > "$out/pytest.log" 2>&1
  ) || rc=$?
  t1="$(python3 -c 'import time; print(time.time())')"
  printf '%s\n' "$rc" > "$out/exit-code.txt"
  python3 -c "import json; print(json.dumps({'wall_s': round($t1 - $t0, 3)}))" > "$out/wall.json"
  printf '[%s] round=%s group=%s shard=%s rc=%s wall=%s\n' \
    "$(date +%H:%M:%S)" "$ROUND" "$GROUP" "$shard" "$rc" "$(cat "$out/wall.json")"
}

for shard in "${SHARDS[@]}"; do
  run_shard "$shard" &
done

wait

echo "done round=$ROUND group=$GROUP ($PG_MODE / $MV_FLAG) -> $BASE_OUT"
