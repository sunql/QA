#!/usr/bin/env bash
# 1208-docpipe01 —— 生产 compose 合入 document-worker / parse-engine 两个服务段
# 幂等（重复执行自动跳过）；失败自动还原备份。
set -euo pipefail

DOCKER_DIR=/opt/qa-system/docker
COMPOSE=$DOCKER_DIR/docker-compose.centos7.yml
TS=$(date +%Y%m%d_%H%M)
BLOCKS=/tmp/qa-1208-docpipe01-service-blocks.yml

qa_compose() {
  docker-compose -p qa-system --env-file "$DOCKER_DIR/.env" -f "$COMPOSE" "$@"
}

# Docker 19.03 不支持 extra_hosts 的 host-gateway 关键字（20.10+ 才有）⇒ 用真实网关 IP
HOST_GW=$(docker network inspect qa-system_default --format '{{(index .IPAM.Config 0).Gateway}}' 2>/dev/null || echo '172.18.0.1')

# ① 生成两个服务段（extra_hosts 占位符 __HOST_GW__ 由下方 sed 换成真实网关 IP）
cat > "$BLOCKS" <<'EOF'

  # ===== document-worker（1208-docpipe01 新增：异步文档处理 Worker，与 backend 同镜像）=====
  # 三件套缺一报错都不直白：seccomp 缺 ⇒ 线程 EPERM；certs 缺 ⇒ LLM/embedding Errno 2；
  # MINIO 三键缺 ⇒ 每个任务 readSourceBytes 失败重试至 FAILED。
  document-worker:
    profiles:
      - document
    image: qa-backend:offline
    command: ["python", "-m", "app.workers.document_worker"]
    container_name: qa-document-worker
    restart: unless-stopped
    security_opt:
      - seccomp=unconfined
    env_file:
      - .env
    environment:
      MINIO_ENDPOINT: qa-objects:9000
      MINIO_ROOT_USER: ${MINIO_ROOT_USER:?MINIO_ROOT_USER 必须显式配置}
      MINIO_ROOT_PASSWORD: ${MINIO_ROOT_PASSWORD:?MINIO_ROOT_PASSWORD 必须显式配置}
    volumes:
      - /opt/qa-system/docker/certs:/etc/qa-certs:ro
      - ./fonts:/app/fonts:ro,z
    extra_hosts:
      - "host.docker.internal:__HOST_GW__"

  # ===== parse-engine（1208-docpipe01 新增：PDF/OCR sidecar，独立镜像）=====
  # 有意不挂 env_file：无鉴权服务不接秘密（与仓库 compose 同口径）。
  # seccomp 必须放开：CentOS7 内核 3.10，torch/paddle 建线程必需。
  parse-engine:
    profiles:
      - parse-engine
    platform: linux/amd64
    image: qa-parse-engine:latest
    container_name: qa-parse-engine
    restart: unless-stopped
    security_opt:
      - seccomp=unconfined
    environment:
      PARSE_PAGE_TIMEOUT_S: ${PARSE_PAGE_TIMEOUT_S:-20}
      PARSE_DOC_TIMEOUT_S: ${PARSE_DOC_TIMEOUT_S:-600}
      PARSE_MAX_PAGES: ${PARSE_MAX_PAGES:-400}
      PARSE_DPI: ${PARSE_DPI:-150}
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8100/health"]
      interval: 30s
      timeout: 10s
      retries: 5
      start_period: 30s
EOF
sed -i "s/__HOST_GW__/${HOST_GW}/" "$BLOCKS"

# ② 备份 + 合入（紧贴 services: 键之后插入 —— 顶层 version:/networks: 等任何布局都合法）
if grep -q '^  document-worker:' "$COMPOSE" && grep -q '^  parse-engine:' "$COMPOSE"; then
  echo "[merge] 两段已存在，跳过"
  exit 0
fi

if ! grep -q '^services:' "$COMPOSE"; then
  echo "[merge] ⛔ compose 里找不到顶层 services: 键 —— 停，人工检查文件结构"
  exit 1
fi

cp "$COMPOSE" "$COMPOSE.bak_$TS"
echo "[merge] 备份：$COMPOSE.bak_$TS"

awk -v blocksfile="$BLOCKS" 'BEGIN{inserted=0}
  inserted==0 && /^services:/ { print; while ((getline line < blocksfile) > 0) print line; inserted=1; next }
  { print }
  END { if (inserted==0) exit 1 }
' "$COMPOSE" > "$COMPOSE.new" || { echo "[merge] ⛔ 未找到 services: 插入点"; rm -f "$COMPOSE.new"; exit 1; }

mv "$COMPOSE.new" "$COMPOSE"

# ③ 校验；失败还原
if qa_compose config --quiet; then
  echo "[merge] COMPOSE_OK（合入后插值校验通过）"
  grep -n '^  document-worker:\|^  parse-engine:' "$COMPOSE" | sed 's/^/[merge]   /'
else
  echo "[merge] ⛔ 合入后 config 校验失败 —— 还原备份"
  cp "$COMPOSE.bak_$TS" "$COMPOSE"
  exit 1
fi
