#!/usr/bin/env bash
# B01 · 迁移证据采集（隔离库 qa_metadata_test_b01 @ 5434）。
#
# 采集：alembic heads / current / upgrade head / downgrade 0233 / upgrade head 的
# **真实命令 + 退出码 + 原始日志**。写到 stdout，调用方重定向进证据文件。
#
# ⚠️ 只碰 5434 的 qa_metadata_test_b01（自建库）；**绝不**碰 5433。
set -uo pipefail

export DATABASE_URL="postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_b01"
export SECRET_KEY="${SECRET_KEY:-b01-local-only-not-a-production-secret}"
cd "$(dirname "$0")"

run() {
  echo "### \$ $*"
  "$@"
  local rc=$?
  echo "### exit=$rc"
  echo
  return 0
}

run .venv/bin/python -m alembic heads
run .venv/bin/python -m alembic current
run .venv/bin/python -m alembic upgrade head
run .venv/bin/python -m alembic downgrade 0233
run .venv/bin/python -m alembic current
run .venv/bin/python -m alembic upgrade head
run .venv/bin/python -m alembic current
echo "### 库对象现状（0234 形态）"
docker exec qa-pg-a1 psql -U qa_user -d qa_metadata_test_b01 -c \
  "SELECT version_num FROM alembic_version;" \
  -c "SELECT column_name, data_type, is_nullable, column_default FROM information_schema.columns WHERE table_name='business_object' AND column_name='published_release_id';" \
  -c "SELECT conname, confdeltype FROM pg_constraint WHERE conname='fk_business_object_published_release';" \
  -c "SELECT indexname FROM pg_indexes WHERE tablename='business_object' AND indexname='ix_business_object_published_release';" \
  -c "SELECT count(*) AS business_object_rows, count(published_release_id) AS non_null_pointers FROM business_object;"
echo "### exit=$?"
