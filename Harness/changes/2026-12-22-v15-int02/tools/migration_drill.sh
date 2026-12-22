#!/usr/bin/env bash
# V1.5 INT-02 · 迁移 0226 演练（真实 PostgreSQL，**只跑隔离测试库**）。
#
# 演练内容：
#   1. 单 head 校验（`alembic heads` 只有一个）；
#   2. `upgrade head` → `downgrade 0225` → `upgrade head` 往返；
#   3. **存量行零改写**校验（`document_entity_relation` 的行数与两列取值不变）；
#   4. **不静默删数据**校验：存在「同一键多条关联」时 `downgrade` **响亮失败**。
#
# 用法：
#   cd backend
#   DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v15c" \
#     bash ../Harness/changes/2026-12-22-v15-int02/tools/migration_drill.sh
#
# ⚠️ **绝不可**指向生产库（本脚本会反复升降迁移）。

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

say "2) 存量基线（关联行数 / 两列取值）"
# 播一条**存量形态**的行（两列皆空 = 无期限约束 = 恒有效）⇒ 让「零改写」有非空样本。
"${PSQL[@]}" "INSERT INTO document_entity_relation (document_id, entity_type, entity_key, relation_type, created_time) VALUES ('DRILL-SEED','SUPPLIER','DRILL-SEED-SUP','CONTRACT', now())" >/dev/null
BEFORE=$("${PSQL[@]}" "SELECT count(*) || '|' || count(*) FILTER (WHERE valid_from IS NULL AND valid_to IS NULL) FROM document_entity_relation")
echo "行数|无期限行数 = $BEFORE"

say "3) upgrade head → downgrade 0225 → upgrade head"
"$PY" -m alembic upgrade head
"$PY" -m alembic downgrade 0225
"$PY" -m alembic upgrade head

say "4) 存量行零改写校验"
AFTER=$("${PSQL[@]}" "SELECT count(*) || '|' || count(*) FILTER (WHERE valid_from IS NULL AND valid_to IS NULL) FROM document_entity_relation")
echo "迁移前 = $BEFORE"
echo "迁移后 = $AFTER"
if [ "$BEFORE" != "$AFTER" ]; then
  echo "失败：存量行被改写（违反「存量行零改写」）" >&2
  exit 1
fi

say "5) 新表与索引就位校验"
"${PSQL[@]}" "SELECT tablename FROM pg_tables WHERE tablename IN ('knowledge_draft_change','release_projection_state') ORDER BY 1"
"${PSQL[@]}" "SELECT indexname FROM pg_indexes WHERE tablename='document_entity_relation' AND indexname IN ('uq_doc_rel_document_entity','ix_doc_rel_document_entity','uq_doc_rel_unbounded') ORDER BY 1"

say "6) 不静默删数据校验（多版本冲突 ⇒ downgrade 响亮失败）"
"${PSQL[@]}" "INSERT INTO document_entity_relation (document_id, entity_type, entity_key, relation_type, valid_from, valid_to, created_time) VALUES ('DRILL-DOC','SUPPLIER','DRILL-SUP','CONTRACT','2026-01-01T00:00:00+00:00','2026-06-01T00:00:00+00:00', now())" >/dev/null
"${PSQL[@]}" "INSERT INTO document_entity_relation (document_id, entity_type, entity_key, relation_type, valid_from, valid_to, created_time) VALUES ('DRILL-DOC','SUPPLIER','DRILL-SUP','CONTRACT','2026-06-01T00:00:00+00:00','2026-12-01T00:00:00+00:00', now())" >/dev/null
set +e
"$PY" -m alembic downgrade 0225 >/tmp/int02_drill_downgrade.log 2>&1
RC=$?
set -e
if [ "$RC" -eq 0 ]; then
  echo "失败：downgrade 在「同一键多条关联」时**静默成功**了（应响亮失败）" >&2
  exit 1
fi
echo "downgrade 退出码 = $RC（≠0 ⇒ 响亮失败，未静默删数据）✓"
tail -3 /tmp/int02_drill_downgrade.log

say "7) 清理演练数据并恢复 head"
"${PSQL[@]}" "DELETE FROM document_entity_relation WHERE document_id IN ('DRILL-DOC','DRILL-SEED')" >/dev/null
"$PY" -m alembic upgrade head
"$PY" -m alembic current

say "演练完成"
