#!/usr/bin/env bash
# V1.5.2 INT-02 · 迁移 0233 演练（真实 PostgreSQL，**只跑隔离测试库**）。
#
# 演练内容：
#   1. 单 head（0233）；
#   2. 降回 0232 播旧形态数据（草稿 CLASS / 投影目标 GRAPH）→ 升级 0233：
#      存量行零改写、新列可空、旧 CHECK 仍生效；
#   3. 新值可用：SEMANTIC_RELATION / REVOKED / release_id / 投影 SEMANTIC_RELATION；
#   4. 不静默删数据：存在新值行时 downgrade 0232 **响亮失败**；
#   5. 清理新值行后 downgrade 0232 成功（新列/新目标消失），再 upgrade 0233。
#
# 用法（隔离库，**绝不可指向生产**）：
#   cd backend
#   DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_c1_drill" \
#     bash ../Harness/changes/2026-12-27-v152-int-02/tools/migration_drill_0233.sh
#
# ⚠️ 本脚本会反复升降迁移 ⇒ **不得与 pytest 共库并跑**。

set -euo pipefail

BACKEND_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../../backend" && pwd)"
cd "$BACKEND_DIR"

: "${DATABASE_URL:?必须显式给出 DATABASE_URL（隔离测试库）}"
case "$DATABASE_URL" in
  *qa_metadata_test*) ;;
  *) echo "拒绝执行：DATABASE_URL 不是 qa_metadata_test* ⇒ 本脚本会反复升降迁移" >&2; exit 2 ;;
esac

PY=".venv/bin/python"
PSQL=(psql "${DATABASE_URL/postgresql+asyncpg:/postgresql:}" -v ON_ERROR_STOP=1 -Atc)

say() { printf '\n=== %s ===\n' "$1"; }

say "1) 单 head 校验"
"$PY" -m alembic heads

say "2) 到 0233（基线）→ 降回 0232 播旧形态数据 → 升级 0233"
"$PY" -m alembic upgrade head
"$PY" -m alembic downgrade 0232
"${PSQL[@]}" "INSERT INTO semantic_release (version, status, schema_version, manifest_json, manifest_hash, created_by) VALUES ('drill-v1','DRAFT','v1','{}'::jsonb, repeat('a', 64), 'drill')" >/dev/null
REL_ID=$("${PSQL[@]}" "SELECT id FROM semantic_release WHERE version='drill-v1'")
echo "seeded semantic_release id=$REL_ID"
"${PSQL[@]}" "INSERT INTO knowledge_draft_change (draft_key, item_order, target_kind, target_id, operation, payload, base_digest, status, created_by) VALUES ('drill-1', 1, 'CLASS', 1, 'UPDATE', '{}'::jsonb, repeat('b', 64), 'DRAFT', 'drill')" >/dev/null
"${PSQL[@]}" "INSERT INTO release_projection_state (release_id, target, manifest_hash, status, attempts) VALUES ($REL_ID, 'GRAPH', repeat('a', 64), 'PENDING', 0)" >/dev/null
BEFORE=$("${PSQL[@]}" "SELECT (SELECT count(*) FROM knowledge_draft_change WHERE draft_key='drill-1') || '|' || (SELECT count(*) FROM release_projection_state WHERE release_id=$REL_ID)")
"$PY" -m alembic upgrade head
AFTER=$("${PSQL[@]}" "SELECT (SELECT count(*) FROM knowledge_draft_change WHERE draft_key='drill-1') || '|' || (SELECT count(*) FROM release_projection_state WHERE release_id=$REL_ID)")
echo "迁移前|后 行数 = $BEFORE | $AFTER"
if [ "$BEFORE" != "$AFTER" ] || [ "$AFTER" != "1|1" ]; then
  echo "失败：存量行被改写或丢失" >&2
  exit 1
fi
"${PSQL[@]}" "SELECT count(*) FROM knowledge_draft_change WHERE draft_key='drill-1' AND release_id IS NULL AND status='DRAFT'"
"${PSQL[@]}" "SELECT count(*) FROM release_projection_state WHERE release_id=$REL_ID AND source_digest IS NULL AND object_keys IS NULL"

say "3) 新值可用（SEMANTIC_RELATION / REVOKED / release_id / 投影 SEMANTIC_RELATION）"
"${PSQL[@]}" "INSERT INTO knowledge_draft_change (draft_key, item_order, target_kind, target_id, operation, payload, base_digest, status, created_by, release_id) VALUES ('drill-new', 1, 'SEMANTIC_RELATION', NULL, 'CREATE', '{\"sourceClassName\":\"A\"}'::jsonb, repeat('c', 64), 'REVOKED', 'drill', $REL_ID)" >/dev/null
"${PSQL[@]}" "INSERT INTO release_projection_state (release_id, target, manifest_hash, status, attempts, source_digest, object_keys) VALUES ($REL_ID, 'SEMANTIC_RELATION', repeat('a', 64), 'OK', 1, repeat('d', 64), '[\"semantic_relation:A->B:SUPPLIES\"]'::jsonb)" >/dev/null
echo "new rows = $("${PSQL[@]}" "SELECT count(*) FROM knowledge_draft_change WHERE draft_key='drill-new'")|$("${PSQL[@]}" "SELECT count(*) FROM release_projection_state WHERE release_id=$REL_ID AND target='SEMANTIC_RELATION'")"

say "4) 不静默删数据：新值行在场 ⇒ downgrade 0232 响亮失败"
set +e
"$PY" -m alembic downgrade 0232 >/tmp/v152c1_drill_downgrade.log 2>&1
RC=$?
set -e
if [ "$RC" -eq 0 ]; then
  echo "失败：downgrade 在有新值行时静默成功了（应响亮失败）" >&2
  exit 1
fi
echo "downgrade 退出码 = $RC（≠0 ⇒ 响亮失败）✓"
tail -3 /tmp/v152c1_drill_downgrade.log
# 失败可能把 alembic_version 留在 0233 或事务回滚；清掉新值行
"${PSQL[@]}" "DELETE FROM release_projection_state WHERE release_id=$REL_ID AND target='SEMANTIC_RELATION'" >/dev/null
"${PSQL[@]}" "DELETE FROM knowledge_draft_change WHERE draft_key='drill-new'" >/dev/null

say "5) 清理新值行后 downgrade 0232 成功 → 再 upgrade 0233"
"$PY" -m alembic downgrade 0232
"${PSQL[@]}" "SELECT count(*) FROM information_schema.columns WHERE table_name='release_projection_state' AND column_name IN ('source_digest','object_keys')"
"${PSQL[@]}" "SELECT count(*) FROM information_schema.columns WHERE table_name='knowledge_draft_change' AND column_name='release_id'"
"$PY" -m alembic upgrade head

say "6) 清理演练数据并回到 head"
"${PSQL[@]}" "DELETE FROM release_projection_state WHERE release_id=$REL_ID" >/dev/null
"${PSQL[@]}" "DELETE FROM knowledge_draft_change WHERE draft_key IN ('drill-1','drill-new')" >/dev/null
"${PSQL[@]}" "DELETE FROM semantic_release WHERE version='drill-v1'" >/dev/null
"$PY" -m alembic current

say "演练完成"
