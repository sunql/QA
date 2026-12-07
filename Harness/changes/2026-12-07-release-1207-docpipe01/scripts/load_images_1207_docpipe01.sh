#!/usr/bin/env bash
# 1207-docpipe01 Phase 2 —— sha256 比对 → docker load → tag 成 compose 引用名 → Image ID 核对
# 前置：三个 tar.gz 已 scp 到 /tmp；Phase 1 锚点已就位。
set -euo pipefail

DOCKER_DIR=/opt/qa-system/docker
ENV_FILE=$DOCKER_DIR/.env
COMPOSE=$DOCKER_DIR/docker-compose.centos7.yml
TAG=1207-docpipe01

qa_compose() {
  docker-compose -p qa-system --env-file "$ENV_FILE" -f "$COMPOSE" "$@"
}

# ① sha256 比对（与 runbook §1 逐字节一致，不一致 exit 1）
cat > /tmp/qa-1207-docpipe01.sha256 <<'EOF'
b421f039f39d36fcb60fabb2dcf1604c4aae70fcd68400f33b2ac34b32eef46a  /tmp/qa-backend-amd64-1207-docpipe01.tar.gz
2df48d6d98dced08d360ff52c47647460577eb5c0f31f1c6bb722cedab484f4d  /tmp/qa-frontend-amd64-1207-docpipe01.tar.gz
179eb53dcd8be433b81ccc0f28ccb9a2af69c47bca62656569aee38fcab5e47e  /tmp/qa-parse-engine-amd64-1207-docpipe01.tar.gz
EOF
( cd / && sha256sum -c /tmp/qa-1207-docpipe01.sha256 ) || { echo "[load] ⛔ sha256 不一致 —— 重传对应 tar"; exit 1; }

# ② load
docker load -i /tmp/qa-backend-amd64-1207-docpipe01.tar.gz
docker load -i /tmp/qa-frontend-amd64-1207-docpipe01.tar.gz
docker load -i /tmp/qa-parse-engine-amd64-1207-docpipe01.tar.gz

# ③ tag 成 compose 引用名
#    backend 镜像一份 tag 同时覆盖三个引用者：backend / agent-orchestration-worker /
#    document-worker（发版口径：三者同用 qa-backend:offline；下方④核对 worker 实际引用名）
docker tag qa-system-backend:amd64-$TAG   qa-backend:offline
docker tag qa-system-frontend:amd64-$TAG  qa-system_frontend
docker tag qa-parse-engine:amd64-$TAG     qa-parse-engine:latest

# ④ worker 实际引用名核对（以 config 输出为准；若与 qa-backend:offline 不同则补 tag）
BACKEND_IMG=$(docker inspect qa-backend --format '{{.Config.Image}}' 2>/dev/null || echo 'qa-backend:offline')
echo "[load] 现役 backend 引用名 = $BACKEND_IMG"
for SVC in agent-orchestration-worker document-worker; do
  REF=$(qa_compose config 2>/dev/null | awk -v svc="$SVC" '
    /^  [a-zA-Z0-9_-]+:$/ { insvc = ($0 ~ "^  " svc ":$") }
    insvc && /^ *image: / { print $2; exit }')
  REF=${REF:-qa-system-$SVC:latest}
  if [ "$REF" = "qa-backend:offline" ]; then
    echo "[load] $SVC 引用名 = qa-backend:offline（已覆盖）"
  elif qa_compose config 2>/dev/null | grep -q "^  $SVC:"; then
    echo "[load] $SVC 引用名 = $REF（compose 尚无该服务段或引用名不同 → 补 tag）"
    docker tag qa-system-backend:amd64-$TAG "$REF"
  else
    echo "[load] $SVC 尚未进 compose（setup 脚本合入后引用名 = qa-backend:offline，已覆盖）"
  fi
done

# ⑤ Image ID 核对（与 runbook §1 一致）
echo "[load] ⑤ 镜像清单（Image ID 应为 45acd7411a88 / 9a619539461a / bace67904733）："
docker images --format '{{.Repository}}:{{.Tag}} {{.ID}}' | grep -E 'qa-backend:offline|qa-system_frontend:|qa-parse-engine:latest|amd64-1207-docpipe01'
echo "[load] ✅ Phase 2 完成；可以执行 setup_1207_docpipe01.sh"
