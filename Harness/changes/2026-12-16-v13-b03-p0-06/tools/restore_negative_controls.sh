#!/usr/bin/env bash
# B03 · P0-06 备份恢复对账的**负例注入**（防「对账恒绿」）。
#
# 为什么要负例：一份对账脚本「跑完是绿的」本身不构成证据 —— 必须在**故意制造差异**
# 的恢复库上重跑，确认它**真的判红**（每条判据都要有对应的红例）。
#
# 覆盖四条判据：
#   NC-1 会话归属（session_ownership）被改   → O-01 / H-session_ownership 判红
#   NC-2 证据（evidence）被删                 → C-evidence / H-evidence / E-01 判红
#   NC-3 发布指针（published_index_run_id）被清 → P-01 / H-document_catalog 判红
#   NC-4 向量被删（Milvus）                   → V-02 判红
#
# 用法（隔离环境变量已导出时，仓库根目录）：
#   bash Harness/changes/2026-12-16-v13-b03-p0-06/tools/restore_negative_controls.sh
#
# ⚠️ 只动**恢复库** `qa_metadata_test_v13b03_restore`（可随时重建），
#    源库 `qa_metadata_test_v13b03` 全程只读。
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../../../.." && pwd)"
SRC_DB="qa_metadata_test_v13b03"
TARGET_DB="qa_metadata_test_v13b03_restore"
OUT_DIR="${1:-$REPO_ROOT/Harness/changes/2026-12-16-v13-b03-p0-06/evidence}"
SCRIPT="$REPO_ROOT/scripts/verify_backup_restore.sh"
mkdir -p "$OUT_DIR"

PW="${QAPW:-}"
if [ -z "$PW" ]; then
  echo "❌ 需要 QAPW（PG 口令）环境变量" >&2
  exit 2
fi
export PGHOST=localhost PGPORT=5433 PGUSER=qa_user PGPASSWORD="$PW"
Q() { psql -h localhost -p 5433 -U qa_user -d "$1" -tAc "$2"; }

# 恢复库重建（从源库重新恢复一次，保证每次负例都在同一基线上）
restore_baseline() {
  bash "$SCRIPT" "$DATABASE_URL" "$TARGET_DB" "" >/dev/null 2>&1
}

fail_count=0
run_case() {
  local caseId="$1" expectIds="$2" note="$3"
  shift 3
  echo "== ${caseId} / ${note}"
  restore_baseline
  "$@"   # 注入差异
  local out
  local csv="$OUT_DIR/negative-${caseId}.csv"
  out="$(SKIP_RESTORE=1 bash "$SCRIPT" "$DATABASE_URL" "$TARGET_DB" "$csv" 2>&1)"
  local code=$?
  printf '%s\n' "$out" > "$OUT_DIR/negative-${caseId}.log"
  local ok=1
  if [ "$code" -eq 0 ]; then
    echo "   ❌ 对账在有差异时仍然判绿（假绿）"
    ok=0
  fi
  for id in $expectIds; do
    if ! grep -q "^${id}," "$csv" 2>/dev/null || ! grep "^${id}," "$csv" | grep -q "FAIL"; then
      echo "   ❌ 预期判红的判据没报红：${id}"
      ok=0
    fi
  done
  if [ "$ok" = 1 ]; then
    echo "   ✅ 差异被检出（退出码 ${code}）"
  else
    fail_count=$((fail_count + 1))
  fi
}

inject_ownership() {
  Q "$TARGET_DB" "update session_ownership set user_id = 'tampered-owner' where session_id = 'b03-restore-session-0001'" >/dev/null
}
inject_evidence() {
  Q "$TARGET_DB" "delete from claim_evidence" >/dev/null
  Q "$TARGET_DB" "delete from evidence" >/dev/null
}
inject_pointer() {
  Q "$TARGET_DB" "update document_catalog set published_index_run_id = null" >/dev/null
}
inject_vectors() {
  cd "$REPO_ROOT/backend" && "$REPO_ROOT/backend/.venv/bin/python" - <<'PY'
import os
import sys
sys.path.insert(0, os.path.abspath("."))
import app.infrastructure.milvus_client  # noqa: F401
from app.infrastructure.milvus_document_search import ensureDocumentCollection

collection = ensureDocumentCollection()
collection.delete('document_id == "B03-DOC-001"')
collection.flush(timeout=30)
print("milvus vectors deleted")
PY
}

run_case "NC-1" "O-01 H-session_ownership" "会话归属被篡改" inject_ownership
run_case "NC-2" "C-evidence H-evidence E-01" "证据被删除" inject_evidence
run_case "NC-3" "P-01 H-document_catalog" "发布指针被清空" inject_pointer
run_case "NC-4" "V-02" "向量被删除" inject_vectors

# 负例结束后把恢复库恢复成基线（避免留脏状态给下游）。
restore_baseline
# ⚠️ NC-4 删的是 **Milvus 向量**（不在 pg_dump 内）⇒ 恢复库恢复了还不够，
#    必须把向量重新播回去，否则下游会拿到「指针在、向量没了」的脏状态。
cd "$REPO_ROOT" && DATABASE_URL="${DATABASE_URL}" \
  "$REPO_ROOT/backend/.venv/bin/python" \
  "$REPO_ROOT/Harness/changes/2026-12-16-v13-b03-p0-06/tools/seed_restore_fixture.py" \
  >"$OUT_DIR/reseed-after-negatives.log" 2>&1 || {
    echo "❌ 负例后重新播种失败（见 $OUT_DIR/reseed-after-negatives.log）"
    fail_count=$((fail_count + 1))
  }
if [ "$fail_count" -eq 0 ]; then
  echo "✅ 四条负例全部被检出（对账不是恒绿）"
  exit 0
fi
echo "❌ 有 ${fail_count} 条负例未被检出"
exit 1
