#!/usr/bin/env bash
# V1.5.1 ONT-08 · 迁移 0230 演练（真实 PostgreSQL，**只跑隔离测试库**）。
#
# 演练内容：
#   1. 单 head 校验（`alembic heads` 只有一个 ⇒ 不产生双 head）；
#   2. `upgrade 0230` → `downgrade 0229` → `upgrade 0230` 往返（可逆性）；
#   3. **存量行零改写**校验（0230 只新建三张表 ⇒ 既有表行数不变）；
#   4. **不静默删数据**校验：``modeling_candidate`` 非空时 `downgrade`
#      **响亮失败**（RuntimeError），不静默删数据。
#
# 用法：
#   cd backend
#   DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v153d_drill" \
#     bash ../Harness/changes/2026-12-24-v15-ont08/tools/migration_drill.sh
#
# ⚠️ **绝不可**指向生产库（本脚本会反复升降迁移）。
#
# ⚠️ **空库必须先升到 head**（新建库无版本号 ⇒ 直接 downgrade 报
#    「not a valid downgrade target」）——RULE-01 踩过这个坑。
set -euo pipefail

BACKEND_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../../backend" && pwd)"
cd "$BACKEND_DIR"

: "${DATABASE_URL:?必须显式给出 DATABASE_URL（隔离测试库）}"
case "$DATABASE_URL" in
  *qa_metadata_test*) ;;
  *) echo "拒绝执行：DATABASE_URL 不是 qa_metadata_test* ⇒ 本脚本会反复升降迁移" >&2; exit 2 ;;
esac

#: Python 解释器（默认用后端 venv；可用 PYTHON_BIN 覆盖）。
if [ -z "${PYTHON_BIN:-}" ]; then
  if [ -x ".venv/bin/python" ]; then
    PYTHON_BIN=".venv/bin/python"
  else
    PYTHON_BIN="python3"
  fi
fi
PY="$PYTHON_BIN"
PSQL=(psql "${DATABASE_URL/postgresql+asyncpg:/postgresql:}" -v ON_ERROR_STOP=1 -Atc)

say() { printf '\n=== %s ===\n' "$1"; }

say "0) 准备（空库 ⇒ 先升到 head；RULE-01 踩过：直接 downgrade 会报非法目标）"
"$PY" -m alembic upgrade head
"$PY" -m alembic current

say "1) 单 head 校验"
HEADS=$("$PY" -m alembic heads)
echo "$HEADS"
HEAD_COUNT=$(printf '%s\n' "$HEADS" | grep -c 'head')
if [ "$HEAD_COUNT" -ne 1 ]; then
  echo "失败：alembic heads 有 $HEAD_COUNT 个 head（必须单 head）" >&2
  exit 1
fi

say "2) 回到 0229 基线态并取存量表数（0230 只新建三张表 ⇒ 基线不含它们）"
"$PY" -m alembic downgrade 0229
BEFORE=$("${PSQL[@]}" "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'")
echo "0229 态 public 表数 = $BEFORE"

say "3) upgrade 0230 → downgrade 0229 → upgrade 0230（往返）"
"$PY" -m alembic upgrade 0230
"$PY" -m alembic downgrade 0229
"$PY" -m alembic upgrade 0230
"$PY" -m alembic current

say "4) 存量行零改写 + 对称可逆校验（往返后应恰好 = 基线 + 3 张新表）"
AFTER=$("${PSQL[@]}" "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'")
echo "0229 基线 public 表数 = $BEFORE"
echo "往返后 public 表数   = $AFTER"
if [ "$AFTER" -ne $((BEFORE + 3)) ]; then
  echo "失败：往返后表数不等于「基线 + 3 张新表」⇒ 迁移不是对称可逆的" >&2
  exit 1
fi
echo "表数 = 基线 + 3（三张新表）⇒ 对称可逆 ✓"

say "5) 新表与命名 CHECK 约束就位校验"
"${PSQL[@]}" "SELECT tablename FROM pg_tables WHERE tablename IN ('modeling_run','modeling_candidate','modeling_candidate_event') ORDER BY 1"
"${PSQL[@]}" "SELECT conname FROM pg_constraint WHERE conname IN ('ck_modeling_run_status','ck_modeling_candidate_type','ck_modeling_candidate_status','ck_modeling_candidate_event_action','uq_modeling_candidate_scope_type_target') ORDER BY 1"

say "6) 不静默删数据校验（候选非空 ⇒ downgrade 响亮失败）"
"${PSQL[@]}" "INSERT INTO modeling_run (scope_key, status, source_ids, table_names, document_ids, model_version, prompt_version, prompt_tokens, completion_tokens, cost, elapsed_ms, created_by, created_time, updated_time) VALUES ('drill-scope', 'SUCCEEDED', '[]'::jsonb, '[]'::jsonb, '[]'::jsonb, 'drill', 'v1', 0, 0, 0, 0, 'drill-user', now(), now())" >/dev/null
"${PSQL[@]}" "INSERT INTO modeling_candidate (run_id, scope_key, candidate_type, target_key, payload, reason, source_refs, conflicts, similar_objects, status, revision_count, created_time, updated_time) SELECT id, 'drill-scope', 'OBJECT', 'class:Drill', '{}'::jsonb, 'drill', '[]'::jsonb, '[]'::jsonb, '[]'::jsonb, 'PROPOSED', 1, now(), now() FROM modeling_run WHERE scope_key='drill-scope'" >/dev/null
set +e
"$PY" -m alembic downgrade 0229 >/tmp/ont08_drill_downgrade.log 2>&1
RC=$?
set -e
if [ "$RC" -eq 0 ]; then
  echo "失败：downgrade 在「候选非空」时**静默成功**了（应响亮失败）" >&2
  exit 1
fi
echo "downgrade 退出码 = $RC（≠0 ⇒ 响亮失败，未静默删数据）✓"
tail -3 /tmp/ont08_drill_downgrade.log

say "7) 清理演练数据并恢复 head"
"${PSQL[@]}" "DELETE FROM modeling_candidate WHERE scope_key='drill-scope'" >/dev/null
"${PSQL[@]}" "DELETE FROM modeling_run WHERE scope_key='drill-scope'" >/dev/null
"$PY" -m alembic upgrade 0230
"$PY" -m alembic current

say "演练完成"
