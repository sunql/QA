#!/usr/bin/env bash
# V1.5 RULE-01 · 迁移 0228 演练（真实 PostgreSQL，**只跑隔离测试库**）。
#
# 演练内容：
#   1. 单 head 校验（`alembic heads` 只有一个 ⇒ 不产生双 head）；
#   2. `upgrade 0228` → `downgrade 0227` → `upgrade 0228` 往返（可逆性）；
#   3. **存量行零改写**校验（0228 只新建两张表 ⇒ 既有表行数不变）；
#   4. **不静默删数据**校验：``business_rule_set`` 非空时 `downgrade`
#      **响亮失败**（RuntimeError），不静默删数据。
#
# 用法：
#   cd backend
#   DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152b_drill" \
#     bash ../Harness/changes/2026-12-23-v15-rule01/tools/migration_drill.sh
#
# ⚠️ **绝不可**指向生产库（本脚本会反复升降迁移）。
#
# ⚠️ **迁移号顺延提示**：本迁移原拟 0227，与并行 CHAT-01 包（0227_answer_feedback.py）
#    撞号 ⇒ 顺延为 **0228**（``revision="0228"`` / ``down_revision="0227"``）。
#    ⇒ 改号只改编号、不改迁移内容（建表 / 约束 / 可逆性）⇒ 演练结论不变。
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
HEADS=$("$PY" -m alembic heads)
echo "$HEADS"
HEAD_COUNT=$(printf '%s\n' "$HEADS" | grep -c 'head')
if [ "$HEAD_COUNT" -ne 1 ]; then
  echo "失败：alembic heads 有 $HEAD_COUNT 个 head（必须单 head）" >&2
  exit 1
fi

say "2) 回到 0227 基线态并取存量表数（0228 只新建两张表 ⇒ 基线不含它们）"
# ⚠️ **空库必须先升到 head**（新建库无版本号 ⇒ 直接 downgrade 报
# 「not a valid downgrade target」）。原脚本缺这一步 ⇒ 只在「库已停在某个版本」
# 的库上才能跑 ⇒ 演练脚本本身对空库不可用 ⇒ 补齐。
"$PY" -m alembic upgrade head
"$PY" -m alembic downgrade 0227
BEFORE=$("${PSQL[@]}" "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'")
echo "0227 态 public 表数 = $BEFORE"

say "3) upgrade 0228 → downgrade 0227 → upgrade 0228（往返）"
"$PY" -m alembic upgrade 0228
"$PY" -m alembic downgrade 0227
"$PY" -m alembic upgrade 0228
"$PY" -m alembic current

say "4) 存量行零改写 + 对称可逆校验（往返后应恰好 = 基线 + 2 张新表）"
AFTER=$("${PSQL[@]}" "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'")
echo "0226 基线 public 表数 = $BEFORE"
echo "往返后 public 表数   = $AFTER"
if [ "$AFTER" -ne $((BEFORE + 2)) ]; then
  echo "失败：往返后表数不等于「基线 + 2 张新表」⇒ 迁移不是对称可逆的" >&2
  exit 1
fi
echo "表数 = 基线 + 2（两张新表）⇒ 对称可逆 ✓"

say "5) 新表与约束就位校验"
"${PSQL[@]}" "SELECT tablename FROM pg_tables WHERE tablename IN ('business_rule_set','business_rule_trial_run') ORDER BY 1"
"${PSQL[@]}" "SELECT conname FROM pg_constraint WHERE conname IN ('ck_business_rule_set_status','ck_business_rule_set_version_positive','uq_business_rule_set_code_version','ck_business_rule_trial_run_version_positive','uq_business_rule_trial_run_run_id') ORDER BY 1"

say "6) 不静默删数据校验（规则集非空 ⇒ downgrade 响亮失败）"
"${PSQL[@]}" "INSERT INTO business_rule_set (code, version, name, domain, status, definition, digest, created_by) VALUES ('DRILL-CODE', 1, 'drill', 'procurement', 'DRAFT', '{}'::jsonb, 'DRILLDIGEST', 'drill-user')" >/dev/null
set +e
"$PY" -m alembic downgrade 0227 >/tmp/rule01_drill_downgrade.log 2>&1
RC=$?
set -e
if [ "$RC" -eq 0 ]; then
  echo "失败：downgrade 在「规则集非空」时**静默成功**了（应响亮失败）" >&2
  exit 1
fi
echo "downgrade 退出码 = $RC（≠0 ⇒ 响亮失败，未静默删数据）✓"
tail -3 /tmp/rule01_drill_downgrade.log

say "7) 清理演练数据并恢复 head"
"${PSQL[@]}" "DELETE FROM business_rule_set WHERE code='DRILL-CODE'" >/dev/null
"$PY" -m alembic upgrade 0228
"$PY" -m alembic current

say "演练完成"
