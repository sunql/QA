#!/usr/bin/env bash
# Q4-C07 · 隔离核验栈启动脚本（本包专用）。
#
# 为什么起自己的栈：共享栈（8000/5173）连的是 5433/qa_metadata，其 admin 口令
# 非默认值且本批无授权重置他人口令 ⇒ 无法取得可登录身份。本包按任务书「测试用你的
# 专用库」在 5434/qa_metadata_test_q4c07（5433 的**只读克隆**）上起同一份后端代码
# 与前端页面，避免对 5433 做任何写入。
#
# 硬约束：
# - DATABASE_URL 必须指向 qa_metadata_test_（脚本断言），否则拒绝启动；
# - 不启动任何容器（只用本机 uvicorn / vite），不占用共享栈端口 8000/5173/5433。
#
# 用法：  bash tools/q4c07_run_stack.sh backend|frontend
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${HERE}/../../../.." && pwd)"
BACKEND_PORT="${Q4C07_BACKEND_PORT:-8017}"
FRONTEND_PORT="${Q4C07_FRONTEND_PORT:-5177}"

MODE="${1:-}"

assert_test_dsn() {
  case "${DATABASE_URL}" in
    *qa_metadata_test_*) : ;;
    *) echo "拒绝启动：DATABASE_URL 未指向测试库" >&2; exit 2 ;;
  esac
}

start_backend() {
  cd "${ROOT}/backend"
  export DATABASE_URL="${DATABASE_URL:-postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_q4c07}"
  assert_test_dsn
  export ENABLE_NAV_CENTERS="${Q4C07_ENABLE_NAV_CENTERS:-true}"
  export ENABLE_AI_APPLICATIONS=true
  export ENABLE_AI_APP_DESIGNER=true
  export ENABLE_AGENT_ORCHESTRATION=true
  export ENABLE_SEMANTIC_RELEASE=true
  export ENABLE_WORKFLOW=true
  export AUTH_MODE=real
  export JWT_SECRET="${Q4C07_JWT_SECRET:-q4c07-isolated-jwt-secret-0123456789abcdef}"
  export RATE_LIMIT_ENABLED=false
  export WIKI_VECTOR_SYNC_ENABLED=false
  export KNOWLEDGE_VECTOR_SYNC_ENABLED=false
  export DOCS_EMBEDDING_ENABLED=false
  export SECRET_KEY="${SECRET_KEY:-KO9d4_ynyXQEHhg2_NB9QPdc9IG5ACnvrdUB9s4LYeM=}"
  export CORS_ORIGINS="http://127.0.0.1:${FRONTEND_PORT},http://localhost:${FRONTEND_PORT},http://127.0.0.1:5173,http://localhost:5173"
  exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port "${BACKEND_PORT}" --log-level info
}

start_frontend() {
  cd "${ROOT}/frontend"
  # 前端 API 基址直接指向隔离后端（跨域）⇒ 后端 CORS 需放行本端口（见 backend 段）
  export VITE_API_BASE_URL="http://127.0.0.1:${BACKEND_PORT}/api/v1"
  exec npx vite --host 127.0.0.1 --port "${FRONTEND_PORT}" --strictPort
}

case "${MODE}" in
  backend) start_backend ;;
  frontend) start_frontend ;;
  *) echo "用法: $0 backend|frontend" >&2; exit 2 ;;
esac
