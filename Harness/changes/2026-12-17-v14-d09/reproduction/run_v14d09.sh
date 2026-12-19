#!/usr/bin/env bash
# D09 · V1.4 复现脚本（启动校验与路由去重）
#
# 用法：
#   bash run_v14d09.sh [worktree_backend_dir]
#
# ⚠️ 只读：本脚本只构建 app、枚举路由表、发本地 HTTP 请求探针；
#    不写业务库、不连生产、不发外部请求。
set -euo pipefail

BACKEND_DIR="${1:-}"
if [[ -z "${BACKEND_DIR}" ]]; then
  BACKEND_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)/backend"
fi
cd "${BACKEND_DIR}"

OUT_DIR="${OUT_DIR:-/tmp/d09-repro}"
mkdir -p "${OUT_DIR}"

# ⚠️ 专用测试库（**只**指本包自己的库；换库名时必须同步改这里）
export TEST_DATABASE_URL="${TEST_DATABASE_URL:-postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v14d09}"
export DATABASE_URL="${DATABASE_URL:-${TEST_DATABASE_URL}}"
export TEST_NEO4J_URI="${TEST_NEO4J_URI:-bolt://localhost:7688}"
export NEO4J_URI="${NEO4J_URI:-bolt://localhost:7688}"
export MILVUS_TEST_DB_NAME="${MILVUS_TEST_DB_NAME:-qa_v14d09}"
export APP_ENV="${APP_ENV:-development}"

PY="./.venv/bin/python"
[[ -x "${PY}" ]] || PY="python3"

echo "=== 1/4 路由清单（当前状态）→ ${OUT_DIR}/route.csv ==="
"${PY}" -m scripts.route_inventory \
  --out "${OUT_DIR}/route.csv" --check-duplicates
echo "route_inventory 退出码=$? （0=无重复 / 1=有重复 / 2=环境错误）"

echo
echo "=== 2/4 OpenAPI 重复 operation id ==="
"${PY}" - <<'PY'
import warnings
from app.main import createApp

app = createApp()
with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    schema = app.openapi()
print(f"openapi path count = {len(schema.get('paths', {}))}")
print(f"duplicate operation id warnings = {len(caught)}")
for w in caught:
    print("  ", w.category.__name__, str(w.message)[:160])
PY

echo
echo "=== 3/4 认证端点限流探针（连打 6 次，期望第 4 次起 429） ==="
RATE_LIMIT_ENABLED=true RATE_LIMIT_REQUESTS=3 RATE_LIMIT_WINDOW=minute \
"${PY}" - <<'PY'
import asyncio

from httpx import ASGITransport, AsyncClient

from app.main import createApp


async def main() -> None:
    app = createApp()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        for index in range(1, 7):
            resp = await ac.post("/api/v1/auth/login", json={"username": "nobody", "password": "x"})
            print(f"  {index} -> {resp.status_code}")


asyncio.run(main())
PY

echo
echo "=== 4/4 定向守卫套件 ==="
"${PY}" -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_d09_route_dedup.py \
  app/tests/unit/test_v14_d09_startup_validation.py \
  app/tests/integration/test_app_wiring.py \
  app/tests/integration/test_route_auth_guard.py \
  app/tests/integration/test_startup_gate.py \
  app/tests/unit/test_production_auth_guard.py

echo
echo "产物目录：${OUT_DIR}"
