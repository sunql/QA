#!/usr/bin/env bash
# Q4-C05 · 隔离核验栈启动脚本（本包专用）。
#
# 端口独占：backend 8062 / frontend 5212（避开共享栈 8000/5173 与 C04 的 8061/5211）。
# 数据库：5434/qa_metadata_test_q4c05（本包专用测试库，由 5433 存量 0235 只读克隆 + 本包种子组成）。
# 硬约束：DATABASE_URL 必须含 qa_metadata_test_，否则拒绝启动；不写 5433。
#
# 用法：  bash tools/q4c05_run_stack.sh backend|frontend
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${HERE}/../../../.." && pwd)"
BACKEND_PORT="${Q4C05_BACKEND_PORT:-8062}"
FRONTEND_PORT="${Q4C05_FRONTEND_PORT:-5212}"

MODE="${1:-}"

assert_test_dsn() {
  case "${DATABASE_URL}" in
    *qa_metadata_test_*) : ;;
    *) echo "拒绝启动：DATABASE_URL 未指向测试库" >&2; exit 2 ;;
  esac
}

start_backend() {
  cd "${ROOT}/backend"
  export DATABASE_URL="${DATABASE_URL:-postgresql+asyncpg://qa_user:${Q4C05_PG_PASSWORD:-}@localhost:5434/qa_metadata_test_q4c05}"
  assert_test_dsn
  export ENABLE_NAV_CENTERS="${Q4C05_ENABLE_NAV_CENTERS:-true}"
  export ENABLE_AI_APPLICATIONS=true
  export ENABLE_AI_APP_DESIGNER=true
  export ENABLE_AGENT_ORCHESTRATION=true
  export ENABLE_SEMANTIC_RELEASE=true
  export ENABLE_WORKFLOW=true
  # 与共享栈 K 冻结镜像一致的其余灰度开关（只列非密钥项；见容器 env 只读核对）
  export ENABLE_KNOWLEDGE_FACADE=true
  export ENABLE_KNOWLEDGE_DRAFT=true
  export ENABLE_OBJECT_KNOWLEDGE=true
  export ENABLE_ONTOLOGY_MODELING=true
  export ENABLE_ONTOLOGY_GOVERNANCE=true
  export ENABLE_ANSWER_SAMPLES=true
  export ENABLE_CHAT_ANALYSIS=true
  export ENABLE_GOV_QUALITY_SCAN=true
  export ENABLE_OPEN_API_DOMAIN_PORT=true
  export ENABLE_OPS_METRICS=true
  export ENABLE_SEMANTIC_REGISTRY_NL2SQL=true
  export ENABLE_SEMANTIC_REGISTRY_RAG=true
  export AUTH_MODE=real
  export JWT_SECRET="${Q4C05_JWT_SECRET:-q4c05-isolated-jwt-secret-0123456789abcdef}"
  export RATE_LIMIT_ENABLED=false
  export WIKI_VECTOR_SYNC_ENABLED=false
  export KNOWLEDGE_VECTOR_SYNC_ENABLED=false
  export DOCS_EMBEDDING_ENABLED=false
  export CORS_ORIGINS="http://127.0.0.1:${FRONTEND_PORT},http://localhost:${FRONTEND_PORT}"
  exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port "${BACKEND_PORT}" --log-level info
}

start_frontend() {
  cd "${ROOT}/frontend"
  export VITE_API_BASE_URL="http://127.0.0.1:${BACKEND_PORT}/api/v1"
  exec npx vite --host 127.0.0.1 --port "${FRONTEND_PORT}" --strictPort
}

case "${MODE}" in
  backend) start_backend ;;
  frontend) start_frontend ;;
  *) echo "用法: $0 backend|frontend" >&2; exit 2 ;;
esac
