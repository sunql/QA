#!/usr/bin/env bash
# 本地发版：V1.2 批次 1（8 包已并入 main）—— 重建镜像 + 重启本地栈 + 自检。
#
# 用法（仓库根目录）：
#     ./scripts/local_release_v12_batch1.sh
#
# 步骤（与 memory qa-system-batch1-v12-merge-status 一致）：
#   1. 重建后端镜像（arm64 本地）；重建前端镜像；
#   2. ★ document-worker 用的是 **qa-backend:offline**（compose 显式钉的离线名）
#      ⇒ 构建完必须 docker tag qa-system-backend:latest qa-backend:offline，
#      否则 worker 仍跑旧镜像（编排类功能会出现「假超时」）；
#   3. 按 profile 重启：backend / frontend / agent-orchestration-worker / document-worker；
#   4. 自检：容器状态、镜像 ID 一致性、后端健康、新端点可达、迁移版本。
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

RED=$'\033[31m'; GREEN=$'\033[32m'; CYAN=$'\033[36m'; NC=$'\033[0m'
log() { echo -e "${CYAN}[release]${NC} $*"; }
ok()  { echo -e "${GREEN}[release]${NC} $*"; }
err() { echo -e "${RED}[release]${NC} $*" >&2; }

# ── 0. 前置：Docker 在跑 ────────────────────────────────────────────────
docker info >/dev/null 2>&1 || { err "Docker 未运行"; exit 1; }

# ── 1. 构建 ───────────────────────────────────────────────────────────
log "构建后端镜像（arm64 本地）…"
./scripts/build_backend_images.sh --skip-base
log "构建前端镜像…"
./scripts/build_frontend_image.sh

# ── 2. ★ worker 镜像名对齐（离线名 ≠ compose 引用名）────────────────────
log "对齐 document-worker 的离线镜像名：qa-system-backend:latest → qa-backend:offline"
docker tag qa-system-backend:latest qa-backend:offline

BACKEND_ID="$(docker image inspect qa-system-backend:latest --format '{{.Id}}')"
FRONTEND_ID="$(docker image inspect qa-system-frontend:latest --format '{{.Id}}')"
log "后端镜像 ${BACKEND_ID:0:12} / 前端镜像 ${FRONTEND_ID:0:12}"

# ── 3. 重启本地栈 ──────────────────────────────────────────────────────
log "重启 backend / frontend…"
docker compose -f docker/docker-compose.yml up -d --no-build --no-deps \
  --force-recreate backend frontend

log "重启 agent-orchestration-worker（profile agent-orchestration）…"
docker compose -f docker/docker-compose.yml --profile agent-orchestration \
  up -d --no-build --no-deps --force-recreate agent-orchestration-worker

log "重启 document-worker（profile document）…"
docker compose -f docker/docker-compose.yml --profile document \
  up -d --no-build --no-deps --force-recreate document-worker

# ── 4. 自检 ───────────────────────────────────────────────────────────
log "自检：容器状态…"
docker ps --format '{{.Names}}\t{{.Image}}\t{{.Status}}' | grep -E '^qa-(backend|frontend|agent-orchestration-worker|document-worker)'

log "自检：镜像 ID 一致性（worker 必须 == backend）…"
for svc in qa-backend qa-agent-orchestration-worker qa-document-worker; do
  running="$(docker inspect "$svc" --format '{{.Image}}')"
  built="$(docker image inspect qa-system-backend:latest --format '{{.Id}}')"
  if [ "$running" != "$built" ]; then
    err "$svc 仍跑旧镜像（$running != $built）"
    exit 1
  fi
  ok "$svc 镜像一致（${built:0:12}）"
done

log "自检：后端健康 + 迁移版本…"
for _ in $(seq 1 40); do
  if curl -fsS http://localhost:8000/api/v1/health >/dev/null 2>&1; then break; fi
  sleep 2
done
curl -fsS http://localhost:8000/api/v1/health && echo
docker exec qa-backend alembic current 2>/dev/null | tail -1

log "自检：V1.2 批次 1 的新端点/新模块在镜像内…"
docker exec qa-backend sh -c '
  set -e
  for m in \
    app/services/data_permission_object_scope.py \
    app/services/policy_decision_recorder.py \
    app/services/export_delivery_recheck.py \
    app/services/data_table_keys.py \
    app/services/session_fork_service.py \
    app/services/document_index_publish_service.py \
    scripts/eval/validate_cases.py \
    scripts/eval/fusion/schema.py \
    scripts/eval/fusion/procurement_fixture.py ; do
    test -f "/app/$m" || { echo "缺文件: $m"; exit 1; }
  done
  grep -q "deriveObjectScope" /app/app/services/data_permission_object_scope.py
  grep -q "stepDependencyScope" /app/app/services/policy_decision_recorder.py
  grep -q "recheckExportDelivery" /app/app/services/export_delivery_recheck.py
  grep -q "_ownershipMatches" /app/app/services/document_index_publish_service.py
  echo "镜像内模块与标记自检通过"
'

log "自检：镜像内离线校验器可跑（题库 40 题）…"
docker exec qa-backend python -m scripts.eval.validate_cases \
  --input scripts/eval/fixtures/fusion/cases.jsonl --expected-count 40 \
  --plans scripts/eval/fixtures/fusion/plans.jsonl \
  --roster scripts/eval/fixtures/fusion/roster.jsonl | tail -3

ok "本地发版完成（后端 ${BACKEND_ID:0:12} / 前端 ${FRONTEND_ID:0:12}）"
