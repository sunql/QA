#!/usr/bin/env bash
# 本地发版：V1.2 批次 2（5 包已合入 main）—— 重建镜像 + 重启本地栈 + 自检。
#
# 用法（仓库根目录）：
#     ./scripts/local_release_v12_batch2.sh
#
# 与批次 1 脚本的差异（批次 2 新增）：
#   ① 新增迁移 **0214**（llm_config.capability_type 等三列）与
#      **0215**（business_object_metric 对象↔指标关联表）⇒ alembic head 期望 0215；
#   ② 新增后端模块自检（model_gateway / object_workbench / pdf_region / knowledge unified / excel）；
#   ③ 新增前端页面自检（object-workbench 页与卡片组件在 bundle 内）。
#
# 步骤（与批次 1 同款）：
#   1. 重建后端镜像（arm64 本地）+ 前端镜像；
#   2. ★ document-worker 用的是 **qa-backend:offline**（compose 显式钉的离线名）
#      ⇒ 构建完必须 docker tag qa-system-backend:latest qa-backend:offline，
#      否则 worker 仍跑旧镜像（编排类功能会出现「假超时」）；
#   3. 按 profile 重启：backend / frontend / agent-orchestration-worker / document-worker；
#   4. 自检：容器状态、镜像 ID 一致性、后端健康、alembic 版本、新模块/新文案在镜像内。
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

RED=$'\033[31m'; GREEN=$'\033[32m'; CYAN=$'\033[36m'; NC=$'\033[0m'
log() { echo -e "${CYAN}[release]${NC} $*"; }
ok()  { echo -e "${GREEN}[release]${NC} $*"; }
err() { echo -e "${RED}[release]${NC} $*" >&2; }

# ── 0. 前置：Docker 在跑 ────────────────────────────────────────────────
docker info >/dev/null 2>&1 || { err "Docker 未运行"; exit 1; }

# ── 1. 构建 ────────────────────────────────────────────────────────────
SKIP_BUILD=0
if [ "${1:-}" = "--skip-build" ]; then SKIP_BUILD=1; fi

if [ "$SKIP_BUILD" -eq 0 ]; then
  log "构建后端镜像（arm64 本地）…"
  ./scripts/build_backend_images.sh --skip-base
  log "构建前端镜像…"
  ./scripts/build_frontend_image.sh
else
  log "跳过构建（--skip-build）：直接重建容器并自检"
fi

# ── 2. ★ worker 镜像名对齐（离线名 ≠ compose 引用名）────────────────────
log "对齐 worker 镜像名："
log "  document-worker 用离线名 qa-backend:offline（compose 显式钉的）"
docker tag qa-system-backend:latest qa-backend:offline
log "  agent-orchestration-worker 由 compose build: 派生名 ⇒ 必须显式 tag，否则跑旧镜像"
docker tag qa-system-backend:latest qa-system-agent-orchestration-worker:latest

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

# ── 4. 自检 ────────────────────────────────────────────────────────────
log "自检：容器状态…"
docker ps --format '{{.Names}}\t{{.Image}}\t{{.Status}}' | grep -E '^qa-(backend|frontend|agent-orchestration-worker|document-worker)'

log "自检：镜像 ID 一致性（worker 必须 == backend）…"
for svc in qa-backend qa-agent-orchestration-worker qa-document-worker; do
  running="$(docker inspect "$svc" --format '{{.Image}}')"
  built="$(docker image inspect qa-system-backend:latest --format '{{.Id}}')"
  if [ "$running" != "$built" ]; then
    err "$svc 仍跑旧镜像（${running} != ${built}）"
    exit 1
  fi
  ok "$svc 镜像一致（${built:0:12}）"
done

log "自检：后端健康 + 迁移版本（批次 2 新增 0214 / 0215）…"
for _ in $(seq 1 40); do
  if curl -fsS http://localhost:8000/api/v1/health >/dev/null 2>&1; then break; fi
  sleep 2
done
curl -fsS http://localhost:8000/api/v1/health && echo
CURRENT_HEAD="$(docker exec qa-backend alembic current 2>/dev/null | tail -1)"
echo "alembic: ${CURRENT_HEAD}"
case "$CURRENT_HEAD" in
  # 0216 = 本体类责任部门/责任人（V1.2 §3.1 类卡片视图）
  *0216*) ok "迁移已到 0216（本体类责任部门/责任人 + 0215 对象↔指标关联）" ;;
  *0215*) ok "迁移已到 0215（批次 2 新增：0214 能力类型 + 0215 对象↔指标关联）" ;;
  *0214*) ok "迁移已到 0214（0215 未部署：本地库落后一版 —— 指标挂载不可用）" ;;
  *) err "迁移未到 0214/0215/0216（实际：${CURRENT_HEAD}）"; exit 1 ;;
esac

log "自检：批次 2 新模块在镜像内…"
docker exec qa-backend sh -c '
  set -e
  for m in \
    app/services/model_gateway/capability.py \
    app/services/model_gateway/sensitivity.py \
    app/services/model_gateway/embedding_identity.py \
    app/services/object_workbench_service.py \
    app/services/object_workbench_access.py \
    app/api/v1/object_workbench.py \
    app/services/pdf_region_router.py \
    app/services/pdf_region_crop.py \
    app/services/document_region_service.py \
    app/services/knowledge/unified_retrieval.py \
    app/services/knowledge/goldset.py \
    app/services/knowledge/budget.py \
    app/services/excel_cell_semantics.py \
    alembic/versions/0214_model_gateway_capability.py \
    scripts/eval/pdf_region_corpus.py ; do
    test -f "/app/$m" || { echo "缺文件: $m"; exit 1; }
  done
  grep -q "capability_type" /app/app/services/model_gateway/capability.py
  grep -q "stepDependencyScope" /app/app/services/policy_decision_recorder.py
  grep -q "recheckExportDelivery" /app/app/services/export_delivery_recheck.py
  grep -q "_ownershipMatches" /app/app/services/document_index_publish_service.py
  grep -q "recheckExportDelivery" /app/app/services/export_delivery_recheck.py
  echo "镜像内模块与标记自检通过"
'

log "自检：前端 bundle 含批次 2 新页面（object-workbench）…"
docker exec qa-frontend sh -c '
  set -e
  BUNDLE=$(ls /usr/share/nginx/html/assets/index-*.js | head -1)
  echo "  bundle=$(basename "$BUNDLE")"
  grep -qF "ont02" "$BUNDLE" || grep -qF "object-workbench" "$BUNDLE" || { echo "缺 object-workbench 页面标记"; exit 1; }
  echo "前端 bundle 自检通过"
'

log "自检：镜像内离线校验器可跑（P1-09 题库 40 题）…"
docker exec qa-backend python -m scripts.eval.validate_cases \
  --input scripts/eval/fixtures/fusion/cases.jsonl --expected-count 40 \
  --plans scripts/eval/fixtures/fusion/plans.jsonl \
  --roster scripts/eval/fixtures/fusion/roster.jsonl | tail -3

ok "本地发版完成（后端 ${BACKEND_ID:0:12} / 前端 ${FRONTEND_ID:0:12}，迁移 ${CURRENT_HEAD}）"
echo "提醒：受控数据源（table_acl_enabled=true）默认拒绝未授权外部模型 ⇒"
echo "      本地 THBI 需把本地模型加入 system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS（见本地发版说明）。"
