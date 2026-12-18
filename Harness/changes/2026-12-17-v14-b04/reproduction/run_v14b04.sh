#!/usr/bin/env bash
# B04 · FIX-02 复现/复跑夹具（给 D05）——专用库串行复跑。
#
# 用法（先导出专用库 URL，或复制主检出 backend/.env 的 qa_user 口径替换 <密码>）：
#   export DATABASE_URL='postgresql+asyncpg://qa_user:<密码>@localhost:5433/qa_metadata_test_v14b04'
#   export TEST_DATABASE_URL="$DATABASE_URL"
#   bash reproduction/run_v14b04.sh
#
# 隔离纪律：
# - 只允许指向 qa_metadata_test_v14b04（脚本有库名断言，其他库直接退出）；
# - 绝不连/清 qa_metadata、qa_metadata_test 或其他线的 qa_metadata_test_v14*；
# - Neo4j 7688、Milvus 用 MILVUS_TEST_DB_NAME=qa_v14b04（root conftest 会把
#   MILVUS_DB_NAME 覆写成 qa_test，必须用 MILVUS_TEST_DB_NAME）；
# - pytest 走 /tmp/qa_pytest_lock.py 串行锁，禁止无锁直跑。
set -euo pipefail

REPO="${REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)}"   # worktree 根（reproduction → 变更目录 → changes → Harness → 根）
BACKEND="$REPO/backend"

: "${DATABASE_URL:?必须导出 DATABASE_URL（专用库 qa_metadata_test_v14b04）}"
: "${TEST_DATABASE_URL:?必须导出 TEST_DATABASE_URL（与 DATABASE_URL 同值）}"

case "$TEST_DATABASE_URL" in
  *qa_metadata_test_v14b04) ;;
  *) echo "拒绝：TEST_DATABASE_URL 必须指向 qa_metadata_test_v14b04（隔离纪律）" >&2; exit 2 ;;
esac

export TEST_NEO4J_URI="${TEST_NEO4J_URI:-bolt://localhost:7688}"
export MILVUS_TEST_DB_NAME="${MILVUS_TEST_DB_NAME:-qa_v14b04}"

cd "$BACKEND"
uv sync --frozen --extra dev
uv run alembic upgrade head   # 幂等；v14b04 专用库

echo "== [1/3] 复现夹具（L1 注册表语义 + L2 全 API + L3 进程内双连接跨进程）=="
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_b04_registry_invalidation.py \
  app/tests/integration/test_v14_b04_feature_rule_cache.py

echo "== [2/3] 真实双 OS 进程复跑（writer/reader 子进程，scenario 汇总判定）=="
.venv/bin/python -m scripts.feature_rule_cross_process_replay --role scenario

echo "== [3/3] 证据采集（seed fixture → registry-versions.json + feature-impact.csv）=="
# pytest 每测试 TRUNCATE ⇒ 先补 fixture 再导出；产物直接写归档 deliverables/
.venv/bin/python ../Harness/changes/2026-12-17-v14-b04/reproduction/capture_evidence.py

echo "全部完成。判定口径见 ../verification.md。"
